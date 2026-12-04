"""İsnad metnini sıralı ravi halkalarına ve sîgalara ayıran kural tabanlı araç.

Sözleşme (AGENTS.md):
    parse_isnad(isnad: str) -> {
        "halkalar": [{"sira": int, "ham_ad": str, "sigha": str | None}],
        "zincirler": [[{"sira": int, "ham_ad": str, "sigha": str | None}], ...],
        "tahvil_sayisi": int,
        "kaynak": "kural_seti",
    }
    sira 0 = musannifin hocası (isnadın başı), artarak sahabeye doğru.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from hadis_mcp.normalize import normalize, normalize_name
from hadis_mcp.sigha import SIGHALAR, TAHVIL, canonical_sigha, classify_sigha

# Token başı/sonu noktalama ve ayraç temizliği (orijinal harekeleri korur)
_EDGE_PUNCT = re.compile(r"^[\s،,.;:؛!؟?\"'«»()\[\]{}ـ\-—–_]+|[\s،,.;:؛!؟?\"'«»()\[\]{}ـ\-—–_]+$")
_SPLIT_WS = re.compile(r"\s+")
# "ـ" (tatvil) tek başına ayraç olarak kullanıldığında (ör. "ـ رضى الله عنه ـ")
_DASH_SEP = re.compile(r"(?:^|\s)[ـ\-—–]+(?:\s|$)")

# Normalize edilmiş dua kalıpları (en uzundan en kısaya sıralanır)
_PRAYER_PHRASES_RAW: list[str] = [
    "صلى الله عليه وآله وصحبه وسلم",
    "صلى الله عليه وعلى آله وسلم",
    "صلى الله عليه وآله وسلم",
    "صلى الله عليه وسلم تسليما",
    "صلى الله عليه وسلم",
    "صلى الله تعالى عليه وسلم",
    "عليه الصلاة والسلام",
    "عليه أفضل الصلاة والسلام",
    "رضي الله تعالى عنهم أجمعين",
    "رضي الله عنهم أجمعين",
    "رضي الله تعالى عنهما",
    "رضي الله تعالى عنها",
    "رضي الله تعالى عنهم",
    "رضي الله تعالى عنه",
    "رضي الله عنهما",
    "رضي الله عنها",
    "رضي الله عنهم",
    "رضي الله عنه",
    "رحمة الله تعالى عليه",
    "رحمة الله عليه",
    "رحمه الله تعالى",
    "رحمهم الله تعالى",
    "رحمه الله",
    "رحمها الله",
    "رحمهم الله",
    "رحمهما الله",
    "عليه السلام",
    "عليها السلام",
    "عليهما السلام",
    "عليهم السلام",
    "كرم الله وجهه",
    "تبارك وتعالى",
    "سبحانه وتعالى",
    "عز وجل",
    "جل جلاله",
    "صلعم",
]

_PRAYER_PHRASES: list[list[str]] = sorted(
    [normalize(p).split() for p in _PRAYER_PHRASES_RAW],
    key=len,
    reverse=True,
)

# Çok kelimeli sîga kalıpları (normalize token listesi -> kanonik sîga)
_MULTIWORD_SIGHAS: list[tuple[list[str], str]] = []
for _entry in SIGHALAR:
    _parts = _entry["norm"].split()
    if len(_parts) > 1:
        _MULTIWORD_SIGHAS.append((_parts, _entry["sigha"]))
    for _kn in _entry["kisaltmalar_norm"]:
        _kparts = _kn.split()
        if len(_kparts) > 1:
            _MULTIWORD_SIGHAS.append((_kparts, _entry["sigha"]))
_MULTIWORD_SIGHAS.sort(key=lambda x: len(x[0]), reverse=True)

# Tek kelimeli ek çekimli sîga biçimleri (SIGHALAR'da olmayan 3. şahıs/müennes/mef'ûl çekimler)
_EXTRA_SINGLE_SIGHAS: dict[str, str] = {
    normalize("أخبرته"): "أخبره",
    normalize("أخبرتها"): "أخبره",
    normalize("أخبرهم"): "أخبره",
    normalize("أخبرتني"): "أخبرني",
    normalize("أخبرتنا"): "أخبرنا",
    normalize("أخبرناه"): "أخبرنا",
    normalize("أخبرنيه"): "أخبرني",
    normalize("حدثتني"): "حدثني",
    normalize("حدثته"): "حدثه",
    normalize("حدثتها"): "حدثه",
    normalize("حدثتنا"): "حدثنا",
    normalize("حدثناه"): "حدثنا",
    normalize("حدثنيه"): "حدثني",
    normalize("حدثناهم"): "حدثنا",
    normalize("سمعته"): "سمعت",
    normalize("سمعتها"): "سمعت",
    normalize("سمعتهم"): "سمعت",
    normalize("سمعه"): "سمع",
    normalize("سمعها"): "سمع",
    normalize("سمعهم"): "سمع",
    normalize("أنبأته"): "أنبأه",
    normalize("أنبأناه"): "أنبأنا",
    normalize("أنبأنيه"): "أنبأني",
    normalize("عنها"): "عن",
    normalize("عنه"): "عن",
}

# Bağlaç/geçiş kelimeleri: sîgadan önce gelirse yutulur, isim baş/sonundaysa atılır
_CONNECTORS: set[str] = {
    normalize(w)
    for w in [
        "و",
        "ف",
        "أيضا",
        "قال",
        "قالت",
        "قالا",
        "قالوا",
        "يقول",
        "يقولا",
        "تقول",
        "يقولان",
        "يقولون",
        "يخبر",
        "يحدث",
        "يروي",
        "يذكر",
        "أراه",
        "أظنه",
        "أنه",
        "أنها",
        "أنهما",
        "أنهم",
        "إنه",
        "إنها",
        "كلاهما",
        "كلهم",
        "كل",
        "هؤلاء",
        "جميعهم",
        "جميعا",
        "جميع",
        "به",
        "بها",
        "فيه",
        "في حديثه",
        "فقال",
        "وقال",
        "فقالت",
        "وقالت",
        "وقالا",
        "فقالا",
        "وقالوا",
        "فقالوا",
        "وهو",
        "وهي",
    ]
}

# "قال" tek başına sîga olabilir (ta'lîk / kavl), ama başka bir sîgadan hemen önce gelirse bağlaçtır
_QALA_NORMS: set[str] = {
    normalize(w) for w in ["قال", "قالت", "قالا", "قالوا", "وقال", "فقال", "وقالا", "فقالا", "وقالوا", "فقالوا"]
}

# Tahvîl birleşme işaretçileri
_DUAL_MERGE_CUES: set[str] = {normalize(w) for w in ["كلاهما", "قالا", "وقالا", "فقالا"]}
_PLURAL_MERGE_CUES: set[str] = {normalize(w) for w in ["كلهم", "جميعهم", "جميعا", "هؤلاء", "قالوا", "وقالوا", "فقالوا"]}
_STRONG_MERGE_CUES: set[str] = {normalize(w) for w in ["كلاهما", "كلهم", "جميعهم", "هؤلاء"]}
_ALL_MERGE_CUES: set[str] = _DUAL_MERGE_CUES | _PLURAL_MERGE_CUES

# İsim sonunda kalan kısa rivayet/lafız notları (yalnızca öncesinde isim kalıyorsa temizlenir)
_TRAILING_NOTE_PHRASES: list[list[str]] = sorted(
    [
        normalize(p).split()
        for p in [
            "في حديثه",
            "في روايته",
            "في كتابه",
            "واللفظ له",
            "واللفظ لفلان",
            "وهذا حديثه",
            "وهذا لفظه",
            "بمثل ذلك",
            "بمثله سواء",
            "بمثله",
            "بنحوه",
            "نحوه",
            "مثله",
            "بهذا الإسناد",
            "في هذا الإسناد",
            "بإسناده",
            "بإسنادهم",
            "سواء",
        ]
    ],
    key=len,
    reverse=True,
)

# İki zincirin aynı ravide birleştiğini tespit etmek için Sahîhayn'da sık geçen
# bilinen yüzey biçimi eşdeğerlikleri (yalnızca aynı tahvîl isnadının dallarını hizalamak için)
_MERGE_EQUIV_GROUPS: tuple[frozenset[str], ...] = tuple(
    frozenset(normalize_name(x) for x in grp)
    for grp in (
        ("الزهري", "ابن شهاب", "محمد بن مسلم", "محمد بن مسلم بن شهاب", "محمد بن شهاب"),
        ("الأعمش", "سليمان", "سليمان بن مهران", "سليمان الأعمش"),
        ("أبو وائل", "شقيق", "شقيق بن سلمة"),
        ("ابن عيينة", "سفيان بن عيينة"),
        ("الثوري", "سفيان الثوري"),
        ("ابن جريج", "عبد الملك بن جريج", "عبد الملك"),
        ("أبو معاوية", "محمد بن خازم"),
        ("أبو أسامة", "حماد بن أسامة"),
        ("غندر", "محمد بن جعفر"),
        ("ابن علية", "إسماعيل بن علية", "إسمعيل بن علية", "إسماعيل بن إبراهيم", "إسمعيل بن إبراهيم"),
        ("ابن أبي عروبة", "سعيد بن أبي عروبة"),
        ("ابن نمير", "عبد الله بن نمير"),
        ("ابن المبارك", "عبد الله بن المبارك"),
        ("القطان", "يحيى القطان", "يحيى بن سعيد القطان"),
        ("أم المؤمنين", "عائشة", "عائشة أم المؤمنين"),
        ("أبو هريرة", "عبد الرحمن بن صخر"),
        ("أبو بكر بن أبي شيبة", "ابن أبي شيبة"),
        ("الشيباني", "أبو إسحاق الشيباني", "أبو إسحق الشيباني", "أبو إسحاق", "أبو إسحق"),
    )
)

_WAW_SINGLE_NAMES: frozenset[str] = frozenset(
    normalize_name(w)
    for w in (
        "وكيع", "وهب", "وقاص", "وائل", "واسع", "وليد", "ورقاء", "واصل",
        "وهيب", "وداعة", "ورق", "واقد", "وبرة", "وراد", "ورقاء",
    )
)

# Zinciri sonlandıran peygamber (ﷺ) anımları
_PROPHET_PREFIXES: list[list[str]] = [
    normalize("رسول الله").split(),
    normalize("نبي الله").split(),
    normalize("النبي").split(),
]


@dataclass
class _Token:
    raw: str
    norm: str
    is_prayer_break: bool = False


def _tokenize(text: str) -> list[_Token]:
    """Metni orijinal harekeleri koruyarak tokenlara ayırır ve duaları işaretleyip çıkarır."""
    # Bağımsız tatvil/tire ayraçlarını boşluğa çevir
    cleaned = _DASH_SEP.sub(" ", text)
    raw_parts = _SPLIT_WS.split(cleaned.strip())
    tokens: list[_Token] = []
    for part in raw_parts:
        stripped = _EDGE_PUNCT.sub("", part)
        if not stripped:
            continue
        norm = normalize(stripped)
        if not norm:
            continue
        tokens.append(_Token(raw=stripped, norm=norm))

    # Dua kalıplarını çıkar; dua çıkarılan yere is_prayer_break işaretçisi koy
    out: list[_Token] = []
    i = 0
    n = len(tokens)
    while i < n:
        matched_len = 0
        for phrase in _PRAYER_PHRASES:
            plen = len(phrase)
            if i + plen <= n and all(tokens[i + j].norm == phrase[j] for j in range(plen)):
                matched_len = plen
                break
        if matched_len:
            out.append(_Token(raw="", norm="", is_prayer_break=True))
            i += matched_len
        else:
            out.append(tokens[i])
            i += 1
    return out


def _split_tahvil(tokens: list[_Token]) -> list[list[_Token]]:
    """Bağımsız tahvîl 'ح' işaretinden zincirleri böler."""
    tahvil_norm = TAHVIL["norm"]
    chains: list[list[_Token]] = []
    current: list[_Token] = []
    for tok in tokens:
        if not tok.is_prayer_break and tok.norm == tahvil_norm:
            if current:
                chains.append(current)
                current = []
        else:
            current.append(tok)
    if current:
        chains.append(current)
    return chains


def _match_sigha_at(tokens: list[_Token], idx: int) -> tuple[str | None, int]:
    """tokens[idx:] konumunda sîga varsa (kanonik_sigha, tuketilen_token_sayisi) döndürür."""
    tok = tokens[idx]
    if tok.is_prayer_break:
        return None, 0

    # Önce çok kelimeli sîgalar (ör. كتب إلي، قرأت على)
    n = len(tokens)
    for parts, canon in _MULTIWORD_SIGHAS:
        plen = len(parts)
        if idx + plen <= n:
            if all((not tokens[idx + j].is_prayer_break) and tokens[idx + j].norm == parts[j] for j in range(plen)):
                return canon, plen

    # Tek kelimeli sîgalar
    norm = tok.norm
    # "قال" ayrı yönetilir (bağlaç mı sîga mı bağlama göre karar verilir)
    if norm in _QALA_NORMS:
        return None, 0

    entry = classify_sigha(norm)
    if entry is not None:
        return entry["sigha"], 1

    if norm in _EXTRA_SINGLE_SIGHAS:
        return _EXTRA_SINGLE_SIGHAS[norm], 1

    # Baştaki 'و' / 'ف' bağlaçlı tek kelimeli ek çekimler (ör. وأخبرته، فسمعته)
    if len(norm) > 2 and norm[0] in ("و", "ف") and norm[1:] in _EXTRA_SINGLE_SIGHAS:
        return _EXTRA_SINGLE_SIGHAS[norm[1:]], 1

    return None, 0


def _is_prophet_mention(name_tokens: list[_Token]) -> bool:
    norms = [t.norm for t in name_tokens if not t.is_prayer_break]
    if not norms:
        return False
    for pref in _PROPHET_PREFIXES:
        if len(norms) >= len(pref) and norms[: len(pref)] == pref:
            return True
    return False


def _clean_name_tokens(name_tokens: list[_Token]) -> list[_Token]:
    """Ravi adı tokenlarından dua sonrası hal/zarf cümlelerini ve kenar bağlaçları temizler."""
    if not name_tokens:
        return []

    # Dua işaretinden (ör. "رضى الله عنه") sonra gelen hal/mekân ifadelerini at (ör. "على المنبر")
    cleaned: list[_Token] = []
    for tok in name_tokens:
        if tok.is_prayer_break:
            if cleaned:
                break
            continue
        cleaned.append(tok)

    # Baştaki ve sondaki artık bağlaçları temizle (ör. "قال", "يقول", "أنه", "كلاهما", "و")
    while cleaned and cleaned[0].norm in _CONNECTORS:
        cleaned.pop(0)
    while cleaned and cleaned[-1].norm in _CONNECTORS:
        cleaned.pop()

    # "في حديثه" / "واللفظ له" / "وهذا حديثه" / "بمثله" / "نحوه" gibi sondaki kısa not kalıpları
    changed = True
    while changed and len(cleaned) >= 2:
        changed = False
        # "واللفظ ل<isim>" veya "وهذا حديث <isim>" (2-4 token)
        for cut_idx in range(1, len(cleaned)):
            if cleaned[cut_idx].norm == normalize("واللفظ") and cut_idx + 1 < len(cleaned):
                cleaned = cleaned[:cut_idx]
                changed = True
                break
            if (
                cleaned[cut_idx].norm == normalize("وهذا")
                and cut_idx + 1 < len(cleaned)
                and cleaned[cut_idx + 1].norm in {normalize("حديث"), normalize("حديثه"), normalize("لفظه"), normalize("لفظ")}
            ):
                cleaned = cleaned[:cut_idx]
                changed = True
                break
            if (
                cleaned[cut_idx].norm == normalize("و")
                and cut_idx + 1 < len(cleaned)
                and cleaned[cut_idx + 1].norm in {normalize("اللفظ"), normalize("هذا")}
            ):
                cleaned = cleaned[:cut_idx]
                changed = True
                break
        if changed:
            while cleaned and cleaned[-1].norm in _CONNECTORS:
                cleaned.pop()
            continue

        for phrase in _TRAILING_NOTE_PHRASES:
            plen = len(phrase)
            if len(cleaned) > plen and all(cleaned[-plen + k].norm == phrase[k] for k in range(plen)):
                cleaned = cleaned[:-plen]
                while cleaned and cleaned[-1].norm in _CONNECTORS:
                    cleaned.pop()
                changed = True
                break

    return cleaned


def _is_compound_narrator(ham_ad: str) -> bool:
    """Bir halkada 'و' ile birleşmiş birden çok ravi var mı (ör. 'أبو بكر وأبو كريب')?"""
    toks = normalize_name(ham_ad).split()
    if len(toks) < 2:
        return False
    skip_prev = {"بن", "ابن", "ابو", "ابي", "ابا", "ام", "ذو", "ذي"}
    for idx in range(1, len(toks)):
        t = toks[idx]
        if toks[idx - 1] in skip_prev:
            continue
        if t == "و":
            return True
        if t.startswith("و") and len(t) >= 3 and t not in _WAW_SINGLE_NAMES:
            rest = t[1:]
            if rest in {"ابن", "ابو", "ابي", "ابا", "ام"} or rest.startswith("ال") or len(rest) >= 3:
                # "وهو ابن ..." / "وهي ..." açıklama ifadesi, ikinci ravi değil
                if t in {"وهو", "وهي", "ويقال"}:
                    continue
                return True
    return False


def _canon_merge_token(tok: str) -> str:
    """Tahvîl birleşme karşılaştırması için tek kelimelik i'râb/imla sadeleştirmesi."""
    if tok in {"ابو", "ابي", "ابا"}:
        return "ابو"
    if tok in {"اخو", "اخي", "اخا"}:
        return "اخو"
    if tok in {"اسمعيل", "اسماعيل"}:
        return "اسماعيل"
    if tok in {"اسحق", "اسحاق"}:
        return "اسحاق"
    if tok in {"ابرهيم", "ابراهيم"}:
        return "ابراهيم"
    if tok == "عمرا":
        return "عمرو"
    if tok == "بن":
        return "ابن"
    # Mansûb tenvin elifi (ör. مسروقا -> مسروق، عليا -> علي، قيسا -> قيس)
    if len(tok) >= 4 and tok.endswith("ا") and tok not in {"زكريا", "يحيا"}:
        return tok[:-1]
    return tok


def _canon_merge_name(ham_ad: str) -> list[str]:
    """Birleşme noktası eşleştirmesi için ravi adından çekirdek token listesi üretir."""
    toks = normalize_name(ham_ad).split()
    # 'يعني ...' / 'وهو ...' gibi şerh eklerini eşleştirmede hem öncesi hem sonrası için ayırabilmek adına sadeleştir
    core: list[str] = []
    for t in toks:
        if t in {"يعني", "وهو", "وهي", "يقال"}:
            break
        core.append(_canon_merge_token(t))
    return core


def _implied_father_tokens(prev_ham_ad: str | None) -> list[str] | None:
    """'أبي / أبيه / أباه' halkası için önceki halkadaki 'X بن Y' yapısından Y'yi çıkarır."""
    if not prev_ham_ad:
        return None
    toks = _canon_merge_name(prev_ham_ad)
    for idx, t in enumerate(toks):
        if t == "ابن" and idx + 1 < len(toks):
            return toks[idx + 1 :]
    return None


def _names_match_for_merge(
    name_a: str,
    name_b: str,
    prev_a: str | None = None,
    prev_b: str | None = None,
) -> bool:
    """İki tahvîl dalındaki iki halkanın aynı raviyi (birleşme noktasını) gösterip göstermediğini kontrol eder."""
    ta = _canon_merge_name(name_a)
    tb = _canon_merge_name(name_b)
    if not ta or not tb:
        return False

    # 'أبي / أبيه / أباه' baba referansını önceki halkadan çöz
    father_words = {"ابو", "ابيه", "اباه", "ابوه"}
    if len(ta) == 1 and normalize_name(name_a) in {"ابي", "ابيه", "اباه", "ابوه"}:
        imp = _implied_father_tokens(prev_a)
        if imp:
            ta = imp
    if len(tb) == 1 and normalize_name(name_b) in {"ابي", "ابيه", "اباه", "ابوه"}:
        imp = _implied_father_tokens(prev_b)
        if imp:
            tb = imp

    sa = " ".join(ta)
    sb = " ".join(tb)
    if sa == sb:
        return True

    # Bilinen yüzey biçimi eşdeğerlik grupları (الزهري <-> ابن شهاب vb.)
    na_raw = " ".join(_canon_merge_token(t) for t in normalize_name(name_a).split())
    nb_raw = " ".join(_canon_merge_token(t) for t in normalize_name(name_b).split())
    for grp in _MERGE_EQUIV_GROUPS:
        canon_grp = {" ".join(_canon_merge_token(t) for t in g.split()) for g in grp}
        if (sa in canon_grp or na_raw in canon_grp) and (sb in canon_grp or nb_raw in canon_grp):
            return True
        # Bir taraf grubun elemanını başlangıç/bitiş olarak içeriyorsa (ör. 'عائشه ام المؤمنين' vs 'ام المؤمنين')
        a_in = any(g == sa or sa.startswith(g + " ") or sa.endswith(" " + g) for g in canon_grp if len(g) >= 5)
        b_in = any(g == sb or sb.startswith(g + " ") or sb.endswith(" " + g) for g in canon_grp if len(g) >= 5)
        if a_in and b_in:
            return True

    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    generic = {"ابو", "ابن", "عبد", "الله", "ام", "بنت"}

    # Kısa ad uzun adın başlangıcı (ör. 'سعيد' in 'سعيد ابن ابو عروبه', 'انس' in 'انس ابن مالك', 'ابو سلمه' in 'ابو سلمه ابن عبد الرحمن')
    if long_[: len(short)] == short:
        if len(short) >= 2 or (len(short[0]) >= 3 and short[0] not in generic):
            return True

    # Kısa ad 'ابن X' biçiminde ve uzun adın içinde geçiyor (ör. 'ابن عمر' in 'عبد الله ابن عمر')
    if len(short) >= 2 and short[0] == "ابن":
        for i in range(len(long_) - len(short) + 1):
            if long_[i : i + len(short)] == short:
                return True

    # Tek kelimelik ayırt edici isim/nisbe (ör. 'الزهري' in 'محمد ابن مسلم الزهري', 'ليث' vs 'الليث')
    # NOT: 'X بن Y' yapısındaki Y (baba adı) ile eşleştirme! (ör. 'فليح' != 'محمد بن فليح')
    if len(short) == 1 and len(short[0]) >= 3 and short[0] not in generic:
        w = short[0]
        w_noal = w[2:] if w.startswith("ال") and len(w) >= 5 else w
        l0_noal = long_[0][2:] if long_[0].startswith("ال") and len(long_[0]) >= 5 else long_[0]
        if w_noal == l0_noal:
            return True
        last_is_patronymic = len(long_) >= 2 and long_[-2] == "ابن"
        if not last_is_patronymic and len(w_noal) >= 4:
            ll_noal = long_[-1][2:] if long_[-1].startswith("ال") and len(long_[-1]) >= 5 else long_[-1]
            if w_noal == ll_noal:
                return True

    # Bileşik halka ('أبي ووكيع' gibi 'X وY' -> son bileşen Y diğer halkayla eşleşiyor mu?)
    for comp_toks, other_toks in ((ta, tb), (tb, ta)):
        if len(comp_toks) >= 2 and comp_toks[-1].startswith("و") and len(comp_toks[-1]) >= 4:
            tail_w = comp_toks[-1][1:]
            tail_noal = tail_w[2:] if tail_w.startswith("ال") and len(tail_w) >= 5 else tail_w
            o0_noal = other_toks[0][2:] if other_toks[0].startswith("ال") and len(other_toks[0]) >= 5 else other_toks[0]
            if tail_noal == o0_noal and tail_noal not in generic:
                return True

    # 2+ kelimelik kısa adın 'ابن' hariç tüm kelimeleri uzun adda geçiyorsa
    # (ancak kısa ad yalnızca uzun adın 'ابن ...' baba kısmında kalıyorsa eşleştirme: 'أبو بكرة' != 'عبد الرحمن بن أبي بكرة')
    if len(short) >= 2:
        s_content = [t for t in short if t != "ابن"]
        # Uzun adın ilk 'ابن' öncesindeki kısmı ile örtüşme ara (kısa ad 'ابن' ile başlamıyorsa)
        if short[0] != "ابن" and "ابن" in long_:
            head_end = long_.index("ابن")
            long_head = set(long_[:head_end])
            if not any(t in long_head for t in s_content if t not in generic):
                return False
        l_set = set(long_)
        if s_content and all(t in l_set for t in s_content) and any(t not in generic for t in s_content):
            return True

    return False


def _renumber(chain: list[dict]) -> list[dict]:
    return [
        {"sira": idx, "ham_ad": h["ham_ad"], "sigha": h["sigha"]}
        for idx, h in enumerate(chain)
    ]


def _parse_single_chain_with_cues(tokens: list[_Token]) -> tuple[list[dict], list[tuple[int, str, bool]]]:
    """Tek bir tahvîlsiz isnad zincirini halkalara ayırır ve birleşme işaretçilerini kaydeder.

    Dönüş: (halkalar, cues)
    cues elemanı: (sonraki_halka_indeksi, cue_norm, onceki_halka_coklu_mu)
    """
    halkalar: list[dict] = []
    cues: list[tuple[int, str, bool]] = []
    n = len(tokens)
    i = 0

    current_sigha: str | None = None
    current_name: list[_Token] = []
    seen_any_sigha = False

    def flush_current() -> bool:
        """Mevcut birikmiş ismi halkalara ekler. Peygamber anımına ulaşıldıysa False döndürür."""
        nonlocal current_name, current_sigha
        cleaned = _clean_name_tokens(current_name)
        current_name = []
        if not cleaned:
            return True
        if _is_prophet_mention(cleaned):
            return False
        ham_ad = " ".join(t.raw for t in cleaned).strip()
        if ham_ad:
            halkalar.append(
                {
                    "sira": len(halkalar),
                    "ham_ad": ham_ad,
                    "sigha": canonical_sigha(current_sigha) if current_sigha else None,
                }
            )
        return True

    while i < n:
        tok = tokens[i]

        # 1) Doğrudan sîga eşleşmesi (حدثنا، أخبرني، عن، أن، سمعت، ثنا، أنا، ...)
        sigha, consumed = _match_sigha_at(tokens, i)
        if sigha is not None:
            if current_name:
                if not flush_current():
                    break
            current_sigha = sigha
            seen_any_sigha = True
            i += consumed
            # Sîgadan hemen sonra gelen "به" gibi edatları yut
            while i < n and not tokens[i].is_prayer_break and tokens[i].norm in {normalize("به"), normalize("بها")}:
                i += 1
            continue

        # 2) Bağlaç veya "قال" / "أنه" / "يقول" / "كلاهما" / "كلهم" / "جميعا"
        if not tok.is_prayer_break and (tok.norm in _CONNECTORS or tok.norm in _QALA_NORMS):
            # İleri bak: ardındaki bağlaçları atlayınca bir sîga geliyor mu?
            j = i + 1
            seen_cues: list[str] = []
            if tok.norm in _ALL_MERGE_CUES:
                seen_cues.append(tok.norm)
            while j < n and (
                tokens[j].is_prayer_break
                or tokens[j].norm in _CONNECTORS
                or tokens[j].norm in _QALA_NORMS
            ):
                if not tokens[j].is_prayer_break and tokens[j].norm in _ALL_MERGE_CUES:
                    seen_cues.append(tokens[j].norm)
                j += 1

            next_sigha, _ = _match_sigha_at(tokens, j) if j < n else (None, 0)
            if next_sigha is not None:
                # Önceki ismi kapat, bağlaç grubunu atla; bir sonraki adımda sîga işlenecek
                if current_name:
                    if not flush_current():
                        break
                if seen_cues and halkalar:
                    # En güçlü işaretçiyi seç (كلهم / كلاهما > جميعا > قالا / قالوا)
                    chosen_cue = next((c for c in seen_cues if c in _STRONG_MERGE_CUES), seen_cues[0])
                    prev_compound = _is_compound_narrator(halkalar[-1]["ham_ad"])
                    cues.append((len(halkalar), chosen_cue, prev_compound))
                i = j
                continue

            # İleri bakınca Peygamber anımı mı geliyor? (ör. "قال رسول الله ...")
            if j < n and _is_prophet_mention(tokens[j : j + 3]):
                if current_name:
                    flush_current()
                break

            # Metnin sonuna ulaşıldıysa (ör. "... يقول") bağlacı yut ve bitir
            if j >= n:
                if current_name:
                    flush_current()
                break

            # "قال" tek başına bir sîga mı, yoksa sahabenin sözünü (metni) başlatan fiil mi?
            if tok.norm in _QALA_NORMS or (
                tok.norm in {normalize("أنه"), normalize("أنها"), normalize("أنهما"), normalize("أنهم")}
                and i + 1 < n
                and tokens[i + 1].norm in _QALA_NORMS
            ):
                has_prior_narrator = bool(halkalar or current_name)
                has_later_sigha = any(_match_sigha_at(tokens, k)[0] is not None for k in range(j, n))
                if has_prior_narrator and not has_later_sigha:
                    if current_name:
                        flush_current()
                    break

                if tok.norm in _QALA_NORMS:
                    if current_name:
                        if not flush_current():
                            break
                    current_sigha = "قال"
                    seen_any_sigha = True
                    i += 1
                    continue

            # Diğer bağlaçlar (ör. "يقول", "كلاهما", "أنه" tek başına, "و"):
            if not current_name:
                i += 1
                continue
            current_name.append(tok)
            i += 1
            continue

        # 3) Normal ravi adı tokenı (veya dua işaretçisi)
        current_name.append(tok)
        i += 1

    # Döngü sonunda kalan son ismi ekle
    if current_name:
        flush_current()

    _ = seen_any_sigha
    return halkalar, cues


def _parse_single_chain(tokens: list[_Token]) -> list[dict]:
    """Tek bir tahvîlsiz isnad zincirini halkalara ayırır."""
    halkalar, _ = _parse_single_chain_with_cues(tokens)
    return halkalar


def _find_match_index(
    target_chain: list[dict],
    needle_name: str,
    needle_prev: str | None = None,
) -> int | None:
    """target_chain içinde needle_name ile eşleşen ilk halkanın indeksini döndürür."""
    for idx, h in enumerate(target_chain):
        prev_b = target_chain[idx - 1]["ham_ad"] if idx > 0 else None
        if _names_match_for_merge(needle_name, h["ham_ad"], prev_a=needle_prev, prev_b=prev_b):
            return idx
    return None


def _merge_tahvil_chains(
    parsed_chains: list[list[dict]],
    chain_cues: list[list[tuple[int, str, bool]]],
) -> list[list[dict]]:
    """Tahvîl ('ح') ile ayrılmış zincirleri ortak birleşme noktasından tamamlar.

    Her zincir musannifin hocasından sahabeye kadar tam olacak biçimde tamamlanır:
    1. Sağdan sola geçiş: birleşme noktasında kesilen önceki zincire ortak üst kısım eklenir
       (önce doğrudan ravi adı eşleşmesi, yoksa 'كلاهما / كلهم / جميعا / قالا / قالوا' işaretçileri).
    2. Soldan sağa geçiş: orta halkadan dallanan ('قال الأعمش وحدثني ...') veya öncekinden kısa
       kalan sonraki zincirlere eksik alt önek veya eksik üst kuyruk eklenir.
    """
    m = len(parsed_chains)
    if m <= 1:
        return [_renumber(c) for c in parsed_chains]

    chains = [[dict(h) for h in c] for c in parsed_chains]
    # Her zincir için kalan kullanılabilir çapraz-zincir işaretçileri: [(halka_idx, cue_norm, is_plural)]
    available_cues: list[list[tuple[int, str, bool]]] = []
    for k in range(m):
        c_list: list[tuple[int, str, bool]] = []
        for idx, cue_norm, prev_compound in chain_cues[k]:
            if idx <= 0 or idx >= len(chains[k]):
                continue
            # Güçlü işaretçiler (كلاهما / كلهم / جميعهم) ve 3+ kişilik çoğul 'قالوا' her zaman;
            # قالا / جميعا ise yalnızca önceki halka tek raviyse çapraz-zincir birleşme işaretçisidir.
            is_plural_qalu = cue_norm in {normalize("قالوا"), normalize("وقالوا"), normalize("فقالوا")}
            if cue_norm in _STRONG_MERGE_CUES or is_plural_qalu or not prev_compound:
                is_plural = cue_norm in _PLURAL_MERGE_CUES
                c_list.append((idx, cue_norm, is_plural))
        available_cues.append(c_list)

    # 1) Sağdan sola geçiş: k = m-2 .. 0
    for k in range(m - 2, -1, -1):
        zk = chains[k]
        znext = chains[k + 1]
        if not zk or not znext:
            continue

        # 1a) Doğrudan isim eşleşmesi: zk'nın son ravisi znext içinde var mı?
        end_name = zk[-1]["ham_ad"]
        end_prev = zk[-2]["ham_ad"] if len(zk) >= 2 else None
        match_idx = _find_match_index(znext, end_name, needle_prev=end_prev)
        if match_idx is not None:
            if match_idx < len(znext) - 1:
                tail = [dict(h) for h in znext[match_idx + 1 :]]
                zk.extend(tail)
                # zk'nın orijinal işaretçileri korundu; artık zk de tamamlandı.
            continue

        # 1b) Çapraz-zincir birleşme işaretçisi (znext veya sonraki bir zincirden aktarılmış)
        # Önce znext'teki en erken kullanılabilir işaretçiyi tüket (ikil ise tüket, çoğul ise koru)
        cues_next = available_cues[k + 1]
        if cues_next:
            cue_idx, cue_norm, is_plural = cues_next[0]
            if cue_idx < len(znext):
                old_len = len(zk)
                tail = [dict(h) for h in znext[cue_idx:]]
                zk.extend(tail)
                if is_plural:
                    # Çoğul işaretçi (كلهم / جميعا / قالوا): daha soldaki zincirler de aynı kuyruğa bağlanabilir
                    available_cues[k].append((old_len, cue_norm, True))
                else:
                    # İkil işaretçi (قالا / كلاهما): bir önceki zinciri bağladı, tüket;
                    # znext'te daha ileride başka işaretçi varsa (ör. muslim:3227) soldaki zincire aktar!
                    cues_next.pop(0)
                    for rem_idx, rem_cue, rem_pl in cues_next:
                        shifted = old_len + (rem_idx - cue_idx)
                        if 0 < shifted < len(zk):
                            available_cues[k].append((shifted, rem_cue, rem_pl))
                continue

        # 1c) Daha sonraki herhangi bir zincirde (k+2 .. m-1) doğrudan isim eşleşmesi
        for j in range(k + 2, m):
            zj = chains[j]
            m_idx = _find_match_index(zj, end_name, needle_prev=end_prev)
            if m_idx is not None and m_idx < len(zj) - 1:
                zk.extend(dict(h) for h in zj[m_idx + 1 :])
                break

    # 2) Soldan sağa geçiş: k = 1 .. m-1
    #    - Orta halkadan başlayan tahvîl ('ح قال الأعمش وحدثني ...' -> alt öneki ekle)
    #    - Önceki zincirden kısa kalan ters kesim (ör. bukhari:1898 -> üst kuyruğu ekle)
    for k in range(1, m):
        zk = chains[k]
        zprev = chains[k - 1]
        if not zk or not zprev:
            continue

        # 2a) Orta halkadan başlama: zk[0] zprev'in iç halkalarından biriyle (idx >= 1) eşleşiyor
        # (yalnızca 'قال الأعمش ...' / 'عن سفيان ...' gibi orta dal açılışlarında; 'حدثنا/أخبرنا'
        # musannifin doğrudan hocasıdır ve önceki zincirin alt kısmını devralmaz)
        if zk[0].get("sigha") in (None, "قال", "عن"):
            start_idx = _find_match_index(zprev[1:], zk[0]["ham_ad"])
            if start_idx is not None:
                real_idx = start_idx + 1
                prefix = [dict(h) for h in zprev[:real_idx]]
                zk = prefix + zk
                chains[k] = zk

        # 2b) Ters kuyruk tamamlama: zk zaten zprev'in son ravisine ulaştıysa dokunma;
        # aksi halde zk'nın son ravisi zprev'in iç halkalarından biriyle eşleşiyorsa üst kuyruğu ekle
        end_name = zk[-1]["ham_ad"]
        end_prev = zk[-2]["ham_ad"] if len(zk) >= 2 else None
        prev_top_prev = zprev[-2]["ham_ad"] if len(zprev) >= 2 else None
        if not _names_match_for_merge(end_name, zprev[-1]["ham_ad"], prev_a=end_prev, prev_b=prev_top_prev):
            match_idx = _find_match_index(zprev, end_name, needle_prev=end_prev)
            if match_idx is not None and match_idx < len(zprev) - 1:
                zk.extend(dict(h) for h in zprev[match_idx + 1 :])

    return [_renumber(c) for c in chains]


def format_chain_isnad_ham(halkalar: list[dict]) -> str:
    """Bir halka listesini tekrar parse_isnad ile birebir çözülebilen ham isnad metnine çevirir."""
    parts: list[str] = []
    for h in halkalar:
        sigha = h.get("sigha")
        ham_ad = (h.get("ham_ad") or "").strip()
        if not ham_ad:
            continue
        if sigha:
            parts.append(f"{sigha} {ham_ad}")
        else:
            parts.append(ham_ad)
    return " ".join(parts)


def complete_chain_with_reference(
    halkalar: list[dict],
    ref_chain: list[dict],
) -> list[dict]:
    """'بهذا الإسناد / بإسناده' içeren bir mütâbaat zincirini referans (ana) zincirin üst kısmıyla tamamlar."""
    if not halkalar or not ref_chain:
        return _renumber(halkalar)
    end_name = halkalar[-1]["ham_ad"]
    end_prev = halkalar[-2]["ham_ad"] if len(halkalar) >= 2 else None
    match_idx = _find_match_index(ref_chain, end_name, needle_prev=end_prev)
    if match_idx is not None and match_idx < len(ref_chain) - 1:
        merged = [dict(h) for h in halkalar] + [dict(h) for h in ref_chain[match_idx + 1 :]]
        return _renumber(merged)
    return _renumber(halkalar)


def parse_isnad(isnad: str) -> dict:
    """Arapça isnad metnini sıralı ravi halkalarına ayırır.

    - Duaları (رضي الله عنه، صلى الله عليه وسلم، رحمه الله vb.) temizler.
    - 'قال حدثنا'، 'أنه سمع'، 'يقول سمعت' gibi bileşik bağlaçları ravi adından ayırır.
    - 'ثنا'، 'نا'، 'أنا' gibi kısaltmaları kanonik sîgalara çevirir.
    - Tahvîl ('ح') varsa tüm zincirleri ortak üst kısım dahil tam olarak 'zincirler' alanında döndürür;
      'halkalar' ilk zinciri verir.
    """
    if not isnad or not isnad.strip():
        return {
            "halkalar": [],
            "zincirler": [],
            "tahvil_sayisi": 0,
            "kaynak": "kural_seti",
        }

    tokens = _tokenize(isnad)
    raw_chains = _split_tahvil(tokens)
    parsed_pairs = [_parse_single_chain_with_cues(c) for c in raw_chains]
    non_empty = [(ch, cues) for ch, cues in parsed_pairs if ch]
    if not non_empty:
        return {
            "halkalar": [],
            "zincirler": [],
            "tahvil_sayisi": max(0, len(raw_chains) - 1),
            "kaynak": "kural_seti",
        }

    zincirler = _merge_tahvil_chains(
        [ch for ch, _ in non_empty],
        [cues for _, cues in non_empty],
    )

    return {
        "halkalar": zincirler[0] if zincirler else [],
        "zincirler": zincirler,
        "tahvil_sayisi": max(0, len(raw_chains) - 1),
        "kaynak": "kural_seti",
    }


def register(mcp) -> None:
    """parse_isnad aracını MCP sunucusuna kaydeder."""

    def parse_isnad_tool(isnad: str) -> dict:
        return parse_isnad(isnad=isnad)

    mcp.tool(
        name="parse_isnad",
        description=(
            "Arapça hadis isnad metnini (سند) kural setiyle sıralı ravi halkalarına "
            "(ham_ad + sîga / صيغة التحمل) ayırır. "
            "Sıra 0 musannifin hocasıdır ve sahabeye doğru artar. "
            "Duaları (رضي الله عنه، صلى الله عليه وسلم) temizler, "
            "'ثنا/نا/أنا' kısaltmalarını açar ve tahvîl ('ح') varsa tüm tarik zincirlerini döndürür."
        ),
    )(parse_isnad_tool)
