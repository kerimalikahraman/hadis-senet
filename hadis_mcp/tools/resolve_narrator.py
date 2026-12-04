"""İsnaddaki ham ravi adını veri tabanındaki ravi_id adaylarıyla eşleyen araç.

Sözleşme (AGENTS.md):
    resolve_narrator(ham_ad: str, onceki: str|int|None = None, sonraki: str|int|None = None, conn=None)
      -> {
          "adaylar": [{"ravi_id": int, "tam_ad": str, "skor": float, "gerekce": str, ...}],
          "kesin": bool,
          "kaynak": str,
      }

Sızıntı yasağı:
    Takrîb rumuzu (narrator.dis_kimlik.rumuz), hadith.kitap ve isnad_link bu modülde
    ASLA okunmaz ve özellik olarak kullanılmaz.

Not:
    isnad sırası 0 = musannifin hocası -> artarak sahabeye doğru.
    Bu nedenle bir halka için:
      - onceki (sira - 1) = bu raviden rivayet eden TALEBE (teacher_student.talebe_id)
      - sonraki (sira + 1) = bu ravinin rivayet ettiği HOCA (teacher_student.hoca_id)
"""
from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass
from rapidfuzz import fuzz

from hadis_mcp import db
from hadis_mcp.normalize import normalize_name

# ---------------------------------------------------------------------------
# Sabitler ve Arapça isim yapısı sözlükleri
# ---------------------------------------------------------------------------

# Klasik hadis imlası (defective alif) -> standart yazım eşlemeleri
_DEFECTIVE_SPELLING: dict[str, str] = {
    "اسحق": "اسحاق",
    "اسمعيل": "اسماعيل",
    "ابرهيم": "ابراهيم",
    "سليمن": "سليمان",
    "هرون": "هارون",
    "عثمن": "عثمان",
    "معويه": "معاويه",
    "سفين": "سفيان",
}

# `parse_isnad` çıktısında ravi adı olmayan bağlaç/artık belirteçler
_NON_NAME_QUERIES: set[str] = {
    normalize_name(t)
    for t in [
        "و", "أو", "عن", "أن", "إن", "قال", "قالت", "قالوا", "يقول",
        "الآخران", "الآخرون", "الآخر", "هذا ما", "جميعا", "كلاهما", "كلهم",
    ]
}

# İki kelimelik birleşik Arapça özel adların (إضافة) ikinci kelimeleri: "عبد X"
_ABD_PREFIX = "عبد"

# Künye başlangıçları
_KUNYA_STARTERS: set[str] = {"ابو", "ابي", "ابا", "ام"}

# Nesep ayırıcıları
_NASAB_SEPS: set[str] = {"بن", "ابن", "بنت", "ابنه"}

# Takrîb tam_ad sonundaki biyografik ilişki/açıklama kalıpları (token 0 dışındayken kesilir)
_BIO_TAIL_SINGLE: set[str] = {
    "عن", "سمع", "روي", "يروي", "شيخ", "زوج", "زوجه", "اخو", "اخت",
    "جد", "جده", "والد", "والده", "امراه", "صاحب", "صحب", "غلام",
    "كاتب", "خادم", "نسيب", "سبط", "ولد", "وقع", "قيل", "ويقال",
    "يقال", "اسمه", "لقبه", "مشهور", "المعروف", "يعرف", "صلي", "صلی",
    "كان", "وكان", "مات", "استشهد", "قتل", "بقي", "نزل", "سكن",
    "اصله", "وهو", "وقد", "وعن", "في",
}
_BIO_TAIL_BIGRAMS: set[tuple[str, str]] = {
    ("بن", "عم"),
    ("ابن", "عم"),
    ("بن", "اخت"),
    ("بن", "اخي"),
    ("بن", "بنت"),
    ("ام", "ولد"),
    ("قال", "ابو"),
    ("قال", "ابن"),
    ("مولي", "بني"),
}

# Takrîb harf/imla açıklamalarında geçen gürültü kelimeleri (isim içinde atlanır)
_GLOSS_WORDS: set[str] = {
    "بمهملتين", "بمهمله", "بمعجمه", "بمعجمتين", "بموحده", "بمثناه", "بمثلثه",
    "بتحتانيه", "بتحتانيتين", "بفوقانيه", "بالتخفيف", "والتخفيف", "بالتشديد",
    "والتشديد", "بتشديد", "مصغرا", "مصغر", "مكبرا", "مخففا", "ثقيله",
    "خفيفه", "بالفتح", "بالضم", "بالكسر", "بفتح", "بضم", "بكسر",
    "والفاء", "والزاي", "والراء", "والنون", "والواو", "والجيم", "والقاف",
    "بالجيم", "بالقاف", "بالنون", "بالراء", "بالزاي", "بالسين", "بالشين",
    "بالصاد", "بالضاد", "بالطاء", "بالعين", "بالغين", "بالفاء", "بالكاف",
    "باللام", "بالميم", "بالهاء", "بالواو", "بالياء", "بالدال", "بالذال",
    "بنون", "براء", "بزاي", "بسكون", "بلام", "بميم", "بقاف", "بعين",
    "بسين", "بشين", "بحاء", "بخاء", "بدال", "بذال", "بصاد", "بضاد",
    "بطاء", "بظاء", "بغين", "بفاء", "بكاف", "بياء", "بهاء",
    "المهمله", "والمهمله", "المعجمه", "والمعجمه", "مفتوح", "مكسور", "مضموم",
    "ساكنه", "الاول", "الثاني", "واخره", "وهمزه", "وبعدها", "بعدها",
    "بينهما", "ثم", "قاف", "راء", "زاي", "نون", "ميم", "واو", "ياء",
    "الدال", "القاف", "الراء", "الزاي", "النون", "الحاء", "العين", "الفاء",
}

# SQL ön filtrelemede aşırı genel olan Arapça isim parçaları
_GENERIC_TOKENS: set[str] = {
    normalize_name(t)
    for t in ["بن", "ابن", "بنت", "أبو", "أبي", "أبا", "أم", "عبد", "الله", "الرحمن", "الدين"]
}

# Hareke-duyarlı mansûb tenvin elifi (ör. عَلِيًّا -> عَلِيّ)
_ACCUSATIVE_TANWIN_RE = re.compile(r"([\u064b]\u0651?|\u0651\u064b)ا(?=\s|$)")

# İsnad içi açıklama kalıpları: "حماد هو ابن زيد" -> "حماد بن زيد"
_INLINE_APPOSITION_RE = re.compile(r"\b(?:هو|هي|يعني)\s+(?:ابن|بن)\b")
_INLINE_YANI_RE = re.compile(r"\bيعني\s+")
# "كريب مولى ابن عباس" -> "كريب" (önünde ad varken)
_TRAILING_MAWLA_RE = re.compile(r"\s+مولي\s+.+$")
# Takrîb tam_ad içinden lakap çıkarımı ("الملقب عبدان", "لقبه رسته", "المعروف بأبي الزناد")
_TAM_AD_LAKAP_RE = re.compile(r"\b(?:الملقب|لقبه)\s+([^\s]+(?:\s+[^\s]+)?)")
_TAM_AD_MARUF_RE = re.compile(r"\bالمعروف\s+ب([^\s]+(?:\s+[^\s]+)?)")

_MIN_NAME_SCORE = 0.60
_KESIN_MIN_SCORE = 0.80
_KESIN_MIN_MARGIN = 0.12
# İsimden tek aday ve isim skoru bu eşiğin üstündeyse kimlik kesin sayılır (bağlam uyumsuzluğu ayrıca işaretlenir)
_TEK_ADAY_ISIM_ESIGI = 0.95
_FULL_SCAN_ALIAS_LIMIT = 5000
# Meşhurluk önceliği: yalnızca teacher_student derecesinden (döngüsüz, rumuzsuz) hesaplanır
_POP_MAX_BONUS = 0.055
_POP_REF_DEGREE = 300.0
_STUB_PENALTY = 0.12


# ---------------------------------------------------------------------------
# Yapısal isim ayrıştırma ve bağlantı önbelleği
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class ParsedName:
    raw_norm: str
    tokens: tuple[str, ...]
    kind: str  # 'single_ism' | 'single_nisbe' | 'kunya' | 'patronymic' | 'full'
    ism: str  # kendi ilk adı (ör. 'عبد الله', 'مالك', 'ابو هريره')
    nasab: tuple[str, ...]  # baba, dede, ... adları sırayla
    nisbes: tuple[str, ...]  # الـ ile başlayan nisbe/lakap belirteçleri
    kunya: str | None  # tespit edilen künye (nominatif 'ابو X' / 'ام X')


@dataclass(slots=True)
class NarratorMeta:
    ravi_id: int
    tam_ad: str
    tam_norm: str
    clean_norm: str
    parsed: ParsedName
    kunye_norm: str
    nisbe_tokens: frozenset[str]
    lakap_norm: str
    vefat: int | None
    tabaka: int | None
    sehir: str | None
    kaynak: str


class _DBIndex:
    """Bağlantı başına tembel olarak oluşturulan salt-okunur yardımcı indeks.

    Sızıntı yasağı gereği narrator.dis_kimlik, hadith ve isnad_link tabloları
    burada kesinlikle okunmaz.
    """

    def __init__(self, conn: sqlite3.Connection, counts: tuple[int, int, int]) -> None:
        self.counts = counts
        self.total_narrators, self.total_aliases, self.total_ts = counts
        self.narrators: dict[int, NarratorMeta] = {}
        self.ts_hoca_of: dict[int, set[int]] = {}
        self.ts_talebe_of: dict[int, set[int]] = {}
        self.ts_sources: dict[tuple[int, int], set[str]] = {}
        self.ts_degree: dict[int, int] = {}
        self.kunya_index: dict[str, list[int]] = {}
        self.nisbe_index: dict[str, list[int]] = {}
        self.lakap_index: dict[str, list[int]] = {}
        self._load(conn)

    def _load(self, conn: sqlite3.Connection) -> None:
        for r in conn.execute(
            "SELECT ravi_id, tam_ad, kunye, nisbe, lakap, vefat, tabaka, sehir, kaynak FROM narrator"
        ):
            rid = int(r["ravi_id"])
            tam_ad = r["tam_ad"] or ""
            tam_norm = normalize_name(tam_ad)
            clean_norm = _strip_bio_tail(tam_norm)
            parsed = _parse_arabic_name(clean_norm)
            kunye_norm = _normalize_kunya_leading(normalize_name(r["kunye"])) if r["kunye"] else ""
            nisbe_raw = normalize_name(r["nisbe"]) if r["nisbe"] else ""
            nisbe_tokens = frozenset(t for t in nisbe_raw.split() if len(t) >= 2)
            lakap_norm = normalize_name(r["lakap"]) if r["lakap"] else ""

            # tam_ad içindeki "الملقب X", "لقبه X", "المعروف بX" lakaplarını çıkar
            extracted_lakaps: set[str] = set()
            if lakap_norm:
                extracted_lakaps.add(lakap_norm)
                extracted_lakaps.add(_normalize_kunya_leading(lakap_norm))
            for m_lak in _TAM_AD_LAKAP_RE.finditer(tam_norm):
                phrase = m_lak.group(1).strip()
                first_w = phrase.split()[0]
                if first_w in _KUNYA_STARTERS and len(phrase.split()) >= 2:
                    extracted_lakaps.add(_normalize_kunya_leading(phrase))
                elif first_w not in _GLOSS_WORDS and first_w not in _BIO_TAIL_SINGLE and len(first_w) >= 3:
                    extracted_lakaps.add(first_w)
            for m_mar in _TAM_AD_MARUF_RE.finditer(tam_norm):
                phrase = m_mar.group(1).strip()
                toks_m = phrase.split()
                if toks_m[0] in _KUNYA_STARTERS and len(toks_m) >= 2:
                    extracted_lakaps.add(_normalize_kunya_leading(f"{toks_m[0]} {toks_m[1]}"))
                elif toks_m[0] in ("ابن", "بن") and len(toks_m) >= 2:
                    extracted_lakaps.add(f"ابن {toks_m[1]}")
                elif len(toks_m[0]) >= 3 and toks_m[0] not in _GLOSS_WORDS:
                    extracted_lakaps.add(toks_m[0])

            if not lakap_norm and extracted_lakaps:
                lakap_norm = sorted(extracted_lakaps)[0]

            meta = NarratorMeta(
                ravi_id=rid,
                tam_ad=tam_ad,
                tam_norm=tam_norm,
                clean_norm=clean_norm,
                parsed=parsed,
                kunye_norm=kunye_norm,
                nisbe_tokens=nisbe_tokens,
                lakap_norm=lakap_norm,
                vefat=r["vefat"],
                tabaka=r["tabaka"],
                sehir=r["sehir"],
                kaynak=r["kaynak"] or "",
            )
            self.narrators[rid] = meta

            # Künye indeksi (kendi künyesi + künye biçimli lakaplar, ör. أبو الزناد)
            k_keys: set[str] = set()
            if kunye_norm:
                k_keys.add(kunye_norm)
            if parsed.kunya:
                k_keys.add(parsed.kunya)
            for lk in extracted_lakaps:
                lk_k = _normalize_kunya_leading(lk)
                if lk_k.startswith(("ابو ", "ام ")):
                    k_keys.add(lk_k)
                elif " " not in lk and len(lk) >= 3:
                    self.lakap_index.setdefault(lk, []).append(rid)
                    if lk.startswith("ال") and len(lk) >= 5:
                        self.lakap_index.setdefault(lk[2:], []).append(rid)
            for kk in k_keys:
                self.kunya_index.setdefault(kk, []).append(rid)

            # Nisbe ve lakap indeksi
            n_keys = set(nisbe_tokens) | set(parsed.nisbes)
            for lk in extracted_lakaps:
                n_keys.add(lk)
                for tok in lk.split():
                    if tok.startswith("ال") and len(tok) >= 4:
                        n_keys.add(tok)
            for nk in n_keys:
                if nk.startswith("ال") and len(nk) >= 4:
                    self.nisbe_index.setdefault(nk, []).append(rid)

        for r in conn.execute("SELECT hoca_id, talebe_id, kaynak FROM teacher_student"):
            h = int(r["hoca_id"])
            t = int(r["talebe_id"])
            self.ts_hoca_of.setdefault(t, set()).add(h)
            self.ts_talebe_of.setdefault(h, set()).add(t)
            if r["kaynak"]:
                self.ts_sources.setdefault((h, t), set()).add(r["kaynak"])

        for rid in self.narrators:
            deg = len(self.ts_hoca_of.get(rid, ())) + len(self.ts_talebe_of.get(rid, ()))
            if deg:
                self.ts_degree[rid] = deg


_INDEX_CACHE: dict[tuple[str, int, int, int], _DBIndex] = {}
_MAX_INDEX_CACHE = 4


def _get_index(conn: sqlite3.Connection) -> _DBIndex:
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM narrator), "
        "(SELECT COUNT(*) FROM narrator_alias), "
        "(SELECT COUNT(*) FROM teacher_student)"
    ).fetchone()
    counts = (int(row[0]), int(row[1]), int(row[2]))
    # Küçük test veri tabanlarında doğrudan taze indeks kur (<1 ms)
    if counts[0] <= 1000:
        return _DBIndex(conn, counts)

    db_file = ""
    for drow in conn.execute("PRAGMA database_list").fetchall():
        if drow[1] == "main":
            db_file = str(drow[2] or "")
            break

    key = (db_file, counts[0], counts[1], counts[2])
    if db_file and key in _INDEX_CACHE:
        return _INDEX_CACHE[key]

    idx = _DBIndex(conn, counts)
    if db_file:
        if len(_INDEX_CACHE) >= _MAX_INDEX_CACHE:
            _INDEX_CACHE.pop(next(iter(_INDEX_CACHE)))
        _INDEX_CACHE[key] = idx
    return idx


# ---------------------------------------------------------------------------
# Metin ön işleme ve yapısal ayrıştırma yardımcıları
# ---------------------------------------------------------------------------

def _normalize_kunya_leading(norm_text: str) -> str:
    """Başlangıçtaki i'rablı künye öneki (ابي / ابا) -> nominatif (ابو)."""
    if not norm_text:
        return ""
    toks = norm_text.split()
    if len(toks) >= 2 and toks[0] in ("ابي", "ابا"):
        toks[0] = "ابو"
        return " ".join(toks)
    return norm_text


def _fix_defective_spelling(norm_text: str) -> str:
    if not norm_text:
        return ""
    toks = [_DEFECTIVE_SPELLING.get(t, t) for t in norm_text.split()]
    return " ".join(toks)


def _preprocess_query(ham_ad: str) -> tuple[str, list[str]]:
    """Ham adı `hadis_mcp.normalize.normalize_name` ile temizler ve imla varyantları üretir."""
    # Yalnızca açık fathatan + elif (عَلِيًّا -> عَلِيّ) durumunda sondaki mansûb elifi kaldır
    pre = _ACCUSATIVE_TANWIN_RE.sub("", ham_ad)
    q_norm = normalize_name(pre)
    if not q_norm:
        return "", []

    # İsnad içi açıklama kalıpları ("حماد هو ابن زيد" -> "حماد بن زيد")
    q_clean = _INLINE_APPOSITION_RE.sub("بن", q_norm)
    q_clean = _INLINE_YANI_RE.sub("", q_clean)
    # Baştaki "لنا " artığı ("لنا أبو نعيم" -> "أبو نعيم")
    if q_clean.startswith("لنا ") and len(q_clean) > 5:
        q_clean = q_clean[4:].strip()
    # Sondaki "مولى ..." ilişkisi ("كريب مولى ابن عباس" -> "كريب")
    if " مولي " in q_clean:
        m_stripped = _TRAILING_MAWLA_RE.sub("", q_clean).strip()
        if m_stripped:
            q_clean = m_stripped
    # "عبد الله" vb. içinde değilse ortadaki " ابن " -> " بن "
    toks = q_clean.split()
    if len(toks) >= 3:
        toks = [toks[0]] + ["بن" if t == "ابن" else t for t in toks[1:]]
        q_clean = " ".join(toks)

    # Klasik imla (اسحق -> اسحاق) ve baştaki künye i'rabı (ابي -> ابو)
    q_primary = _normalize_kunya_leading(_fix_defective_spelling(q_clean))

    variants: list[str] = []
    seen: set[str] = set()

    def _add(v: str) -> None:
        v = v.strip()
        if v and v not in seen:
            seen.add(v)
            variants.append(v)

    _add(q_primary)
    _add(_fix_defective_spelling(q_clean))
    _add(q_clean)
    _add(q_norm)

    # Başlangıçta ابن <-> بن
    ptoks = q_primary.split()
    if len(ptoks) >= 2 and ptoks[0] == "ابن":
        _add("بن " + " ".join(ptoks[1:]))
    elif len(ptoks) >= 2 and ptoks[0] == "بن":
        _add("ابن " + " ".join(ptoks[1:]))

    # Tek kelimelik isimlerde isteğe bağlı "ال" (ليث <-> الليث, حسن <-> الحسن)
    if len(ptoks) == 1 and len(ptoks[0]) >= 3:
        w = ptoks[0]
        if w.startswith("ال") and len(w) >= 5:
            _add(w[2:])
        elif not w.startswith("ال"):
            _add("ال" + w)

    return q_primary, variants


def _strip_bio_tail(norm_text: str) -> str:
    """Takrîb tam_ad içindeki biyografik ilişki kuyruğunu ve harf açıklamalarını temizler."""
    if not norm_text:
        return ""
    toks = norm_text.split()
    out: list[str] = []
    n = len(toks)
    i = 0
    while i < n:
        t = toks[i]
        # Token 0 (veya künye/عبد ilk parçası) asla biyografi kuyruğu olarak kesilmez
        if i >= 1:
            if t in _BIO_TAIL_SINGLE:
                # "الحارث بن عبد ... في" veya "عن ..." -> buradan sonrasını kes
                # İstisna: "ابو الوليد" gibi künye içinde değil, tekil anahtar kelime
                break
            if i + 1 < n and (t, toks[i + 1]) in _BIO_TAIL_BIGRAMS:
                break
        if t in _GLOSS_WORDS and i >= 1:
            i += 1
            continue
        out.append(t)
        i += 1
    return " ".join(out) if out else norm_text


def _consume_compound_name(toks: list[str], pos: int) -> tuple[str, int]:
    """pos konumundan başlayan tek bir kişi adını (عبد الله, ابو بكر, ام سلمة veya tek kelime) okur."""
    n = len(toks)
    if pos >= n:
        return "", pos
    t = toks[pos]
    if t == _ABD_PREFIX and pos + 1 < n:
        return f"{t} {toks[pos + 1]}", pos + 2
    if t in _KUNYA_STARTERS and pos + 1 < n:
        if toks[pos + 1] == _ABD_PREFIX and pos + 2 < n:
            return f"{t} {toks[pos + 1]} {toks[pos + 2]}", pos + 3
        return f"{t} {toks[pos + 1]}", pos + 2
    return t, pos + 1


def _parse_arabic_name(norm_text: str) -> ParsedName:
    """Normalize Arapça ravi adını yapısal bileşenlerine (ism, nesep, nisbe, künye) ayırır."""
    if not norm_text:
        return ParsedName("", (), "single_ism", "", (), (), None)

    toks = norm_text.split()
    n = len(toks)
    if n == 1:
        w = toks[0]
        kind = "single_nisbe" if (w.startswith("ال") and len(w) >= 4) else "single_ism"
        return ParsedName(
            raw_norm=norm_text,
            tokens=(w,),
            kind=kind,
            ism="" if kind == "single_nisbe" else w,
            nasab=(),
            nisbes=(w,) if kind == "single_nisbe" else (),
            kunya=None,
        )

    # Künye ile başlayan: "ابو هريره", "ابو سعيد الخدري", "ابو بكر بن ابي شيبه"
    if toks[0] in _KUNYA_STARTERS:
        k_raw, idx = _consume_compound_name(toks, 0)
        k_norm = _normalize_kunya_leading(k_raw)
        nasab: list[str] = []
        nisbes: list[str] = []
        while idx < n:
            if toks[idx] in _NASAB_SEPS and idx + 1 < n:
                anc, idx = _consume_compound_name(toks, idx + 1)
                if anc:
                    nasab.append(anc)
            else:
                if toks[idx].startswith("ال") and len(toks[idx]) >= 4:
                    nisbes.append(toks[idx])
                idx += 1
        return ParsedName(
            raw_norm=norm_text,
            tokens=tuple(toks),
            kind="kunya",
            ism=k_norm,
            nasab=tuple(nasab),
            nisbes=tuple(nisbes),
            kunya=k_norm,
        )

    # Patronymic ile başlayan: "ابن عمر", "ابن شهاب", "ابن ابي ذئب"
    if toks[0] in ("ابن", "بن"):
        nasab = []
        nisbes = []
        idx = 1
        first_anc, idx = _consume_compound_name(toks, idx)
        if first_anc:
            nasab.append(first_anc)
        while idx < n:
            if toks[idx] in _NASAB_SEPS and idx + 1 < n:
                anc, idx = _consume_compound_name(toks, idx + 1)
                if anc:
                    nasab.append(anc)
            else:
                if toks[idx].startswith("ال") and len(toks[idx]) >= 4:
                    nisbes.append(toks[idx])
                idx += 1
        return ParsedName(
            raw_norm=norm_text,
            tokens=tuple(toks),
            kind="patronymic",
            ism="",
            nasab=tuple(nasab),
            nisbes=tuple(nisbes),
            kunya=None,
        )

    # Nisbe önde gelen tam ad: "الحميدي عبد الله بن الزبير", "الاعمش سليمان بن مهران"
    leading_nisbes: list[str] = []
    start = 0
    if (
        toks[0].startswith("ال")
        and len(toks[0]) >= 4
        and n >= 3
        and toks[1] not in _NASAB_SEPS
        and any(t in _NASAB_SEPS for t in toks[2:])
    ):
        leading_nisbes.append(toks[0])
        start = 1

    ism, idx = _consume_compound_name(toks, start)
    nasab = []
    nisbes = list(leading_nisbes)
    kunya: str | None = None

    while idx < n:
        t = toks[idx]
        if t in _NASAB_SEPS and idx + 1 < n:
            anc, idx = _consume_compound_name(toks, idx + 1)
            if anc:
                nasab.append(anc)
        elif t in ("ابو", "ام") and idx + 1 < n:
            k_part, idx = _consume_compound_name(toks, idx)
            if kunya is None:
                kunya = _normalize_kunya_leading(k_part)
        else:
            if t.startswith("ال") and len(t) >= 4:
                nisbes.append(t)
            idx += 1

    return ParsedName(
        raw_norm=norm_text,
        tokens=tuple(toks),
        kind="full",
        ism=ism,
        nasab=tuple(nasab),
        nisbes=tuple(nisbes),
        kunya=kunya,
    )


def _strip_al(tok: str) -> str:
    return tok[2:] if tok.startswith("ال") and len(tok) >= 4 else tok


def _token_sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if _strip_al(a) == _strip_al(b):
        return 0.96
    # Birleşik ön ekli adlarda (عبد X, ابو X, ابي X, ام X) ortak ön ek benzerliği şişirmesin
    at, bt = a.split(), b.split()
    if len(at) >= 2 and len(bt) >= 2 and at[0] == bt[0] and at[0] in (_ABD_PREFIX, "ابو", "ابي", "ابا", "ام"):
        a_rest = " ".join(at[1:])
        b_rest = " ".join(bt[1:])
        if _strip_al(a_rest) == _strip_al(b_rest):
            return 0.96
        return fuzz.ratio(a_rest, b_rest) / 100.0
    return fuzz.ratio(a, b) / 100.0


def _score_parsed_against_narrator(
    q: ParsedName,
    meta: NarratorMeta,
    alias_hits: list[tuple[str, str, str]],
) -> tuple[float, str, str, str]:
    """Yapısal olarak ayrıştırılmış sorguyu bir ravi kaydıyla puanlar.

    Döner: (skor [0..1], gerekce, eslesen_ad, kaynak)
    """
    c = meta.parsed
    best_alias = meta.tam_ad
    best_src = meta.kaynak

    # Ravi için geçerli kendi künyeleri ve nisbeleri
    c_kunyas: set[str] = set()
    if meta.kunye_norm:
        c_kunyas.add(meta.kunye_norm)
    if c.kunya:
        c_kunyas.add(c.kunya)
    if c.kind == "kunya" and c.ism:
        c_kunyas.add(c.ism)
    if meta.lakap_norm:
        lk_k = _normalize_kunya_leading(meta.lakap_norm)
        if lk_k.startswith(("ابو ", "ام ")):
            c_kunyas.add(lk_k)

    c_nisbes: set[str] = set(meta.nisbe_tokens) | set(c.nisbes)
    if meta.lakap_norm:
        c_nisbes.add(meta.lakap_norm)
        for tok in meta.lakap_norm.split():
            if len(tok) >= 3:
                c_nisbes.add(tok)

    # 1) Tek kelimelik özel ad (ör. مالك، سفيان، شعبة، يحيى، نافع، أنس، عائشة، عمر، ليث، عبدان)
    if q.kind == "single_ism":
        qw = q.tokens[0]
        c_first = c.ism.split()[0] if c.ism else (c.tokens[0] if c.tokens else "")
        # Kendi ilk adı eşleşmeli (بن X veya أبو X asla eşleşmez!)
        if c.kind in ("full", "single_ism") and c_first:
            if qw == c_first or _strip_al(qw) == _strip_al(c_first):
                # Küçük veri tabanlarında/açık tam alias'lı belgeli kayıtlarda kesinlik tutarlılığı
                has_exact_alias = any(norm_a == qw for _, norm_a, _ in alias_hits)
                score = 0.95 if (has_exact_alias and meta.vefat is not None) else 0.90
                return score, "ilk ad eşleşmesi", meta.tam_ad, meta.kaynak
            # Lakap eşleşmesi (ör. "عبدان" -> الملقب عبدان, "أعمش" -> الأعمش)
            if meta.lakap_norm and (
                _strip_al(qw) == _strip_al(meta.lakap_norm)
                or qw in meta.lakap_norm.split()
            ):
                return 0.92, "lakap eşleşmesi", meta.tam_ad, meta.kaynak
            # İsteğe bağlı "ال" ile nisbe (ör. "ليث" -> "الليث", "زهري" -> "الزهري")
            if ("ال" + qw) in c_nisbes:
                return 0.86, "nisbe eşleşmesi", meta.tam_ad, meta.kaynak
        return 0.0, "", best_alias, best_src

    # 2) Tek kelimelik nisbe/lakap/الـ-isim (ör. الزهري، الأعمش، الشعبي، الليث، الحميدي، الحسن)
    if q.kind == "single_nisbe":
        qw = q.tokens[0]
        qw_bare = _strip_al(qw)
        c_first = c.ism.split()[0] if c.ism else (c.tokens[0] if c.tokens else "")
        # Kendi ilk adı (ör. الليث، الحسن، الحكم، القاسم، الأسود، الوليد)
        if c.kind in ("full", "single_ism") and c_first and (c_first == qw or _strip_al(c_first) == qw_bare):
            return 0.92, "ilk ad (ال) eşleşmesi", meta.tam_ad, meta.kaynak
        # Kendi nisbe / lakap (بن الأعمش gibi baba adı DEĞİL)
        if qw in c_nisbes or qw_bare in {_strip_al(x) for x in c_nisbes}:
            return 0.90, "nisbe/lakap eşleşmesi", meta.tam_ad, meta.kaynak
        # Temizlenmiş tam_ad içinde ama hemen öncesinde بن/ابن/بنت/أبو/أبي olmayan konumda
        ctoks = c.tokens
        for i, tok in enumerate(ctoks):
            if tok == qw and (i == 0 or ctoks[i - 1] not in (_NASAB_SEPS | _KUNYA_STARTERS)):
                return 0.88, "nisbe/lakap eşleşmesi (tam_ad)", meta.tam_ad, meta.kaynak
        return 0.0, "", best_alias, best_src

    # 3) Künye sorgusu (ör. أبو هريرة، أبي سعيد الخدري، أبو بكر بن أبي شيبة، أبو اليمان)
    if q.kind == "kunya":
        qk = q.kunya or q.ism
        # Kendi künyesi eşleşmeli (زوج أبي سعيد / جد أبي قلابة / بن عم أبي هريرة elenir!)
        kunya_match = False
        kunya_sim = 0.0
        for ck in c_kunyas:
            if ck == qk:
                kunya_match = True
                kunya_sim = 1.0
                break
            sim = fuzz.ratio(qk, ck) / 100.0
            if sim > kunya_sim:
                kunya_sim = sim
        if not kunya_match:
            # Temizlenmiş tam_ad'da başında veya بن/زوج vb. olmadan geçen künye kontrolü
            if meta.clean_norm.startswith(qk):
                kunya_match = True
                kunya_sim = 1.0
            else:
                # Kunya + nisbe/nasab kontrolü için tam eşleşen alias varsa ve bio-tail değilse
                ctoks = c.tokens
                qkt = qk.split()
                klen = len(qkt)
                for i in range(len(ctoks) - klen + 1):
                    if ctoks[i : i + klen] == tuple(qkt):
                        if i == 0 or ctoks[i - 1] not in (_NASAB_SEPS | _KUNYA_STARTERS):
                            kunya_match = True
                            kunya_sim = 1.0
                            break

        if not kunya_match and kunya_sim < 0.88:
            return 0.0, "", best_alias, best_src

        base = 0.92 if kunya_match else 0.85 * kunya_sim

        # Ek nesep varsa (ör. أبو بكر بن أبي شيبة -> nasab=('ابي شيبه',))
        if q.nasab:
            c_nasab_norm = [_normalize_kunya_leading(x) for x in c.nasab]
            c_clean_k = meta.clean_norm
            matched_n = 0
            for qn in q.nasab:
                qn_k = _normalize_kunya_leading(qn)
                if any(
                    qn == cn or qn_k == cnk or fuzz.ratio(qn, cn) >= 90
                    for cn, cnk in zip(c.nasab, c_nasab_norm)
                ) or (f"بن {qn}" in c_clean_k):
                    matched_n += 1
            if matched_n == len(q.nasab):
                base = min(1.0, base + 0.08)
            else:
                return 0.0, "", best_alias, best_src

        # Ek nisbe varsa (ör. أبو سعيد الخدري -> nisbes=('الخدري',))
        if q.nisbes:
            matched_nisbe = sum(
                1 for qni in q.nisbes if qni in c_nisbes or qni in meta.clean_norm
            )
            if matched_nisbe == len(q.nisbes):
                base = min(1.0, base + 0.08)
            elif matched_nisbe > 0:
                base = min(0.95, base + 0.02)
            else:
                base -= 0.22

        reason = "künye+nisbe/nesep tam eşleşmesi" if (q.nasab or q.nisbes) else "künye eşleşmesi"
        return round(max(0.0, min(1.0, base)), 4), reason, meta.tam_ad, meta.kaynak

    # 4) Patronymic sorgusu: "ابن عمر", "ابن عباس", "ابن شهاب", "ابن أبي ذئب", "ابن أبي عمر"
    if q.kind == "patronymic":
        if not q.nasab:
            return 0.0, "", best_alias, best_src
        q_anc = q.nasab[0]
        q_anc_k = _normalize_kunya_leading(q_anc)

        anc_level = -1  # 0 = doğrudan baba, >=1 = dede/üst nesep
        for i, cn in enumerate(c.nasab):
            if cn == q_anc or _normalize_kunya_leading(cn) == q_anc_k:
                anc_level = i
                break
        if anc_level == -1:
            # clean_norm içinde "بن <q_anc>" araması
            if f"بن {q_anc}" in meta.clean_norm or f"ابن {q_anc}" in meta.clean_norm:
                anc_level = 1

        if anc_level == -1:
            return 0.0, "", best_alias, best_src

        # Birden fazla nesep varsa (ör. "ابن أبي عمر العدني")
        extra_ok = True
        for q_extra in q.nasab[1:]:
            if not any(q_extra == cn or fuzz.ratio(q_extra, cn) >= 90 for cn in c.nasab):
                extra_ok = False
                break
        if not extra_ok:
            return 0.0, "", best_alias, best_src

        base = 0.92 if anc_level == 0 else 0.89
        if q.nisbes:
            matched_nisbe = sum(1 for qni in q.nisbes if qni in c_nisbes or qni in meta.clean_norm)
            if matched_nisbe == len(q.nisbes):
                base = min(1.0, base + 0.07)
            else:
                base -= 0.20

        reason = "baba adı (ابن X) eşleşmesi" if anc_level == 0 else "dede/nesep (ابن X) eşleşmesi"
        return round(max(0.0, min(1.0, base)), 4), reason, meta.tam_ad, meta.kaynak

    # 5) Tam / çok parçalı ad: "يحيى بن سعيد الأنصاري", "عثمان بن أبي شيبة", "الحميدي عبد الله بن الزبير"
    if not q.ism or not c.ism:
        # Yedek: alias tam eşleşmesi varsa
        for raw_a, norm_a, src_a in alias_hits:
            if norm_a == q.raw_norm:
                return 0.95, "tam ad eşleşmesi", raw_a, src_a
        return 0.0, "", best_alias, best_src

    # İlk ad eşleşmesi ZORUNLU (baba-oğul ters çevirme ve sonradan gelen isimleri eler!)
    ism_sim = _token_sim(q.ism, c.ism)
    # "عبد الله" vs "عبد الرحمن" asla eşleşmemeli!
    if q.ism.startswith("عبد ") and c.ism.startswith("عبد ") and q.ism != c.ism:
        q_second = q.ism.split()[1]
        c_second = c.ism.split()[1]
        if fuzz.ratio(q_second, c_second) < 86:
            return 0.0, "", best_alias, best_src
    # Kısa (<=4 harf) farklı Arapça isimlerin (عمر vs عامر, سعد vs سعيد, بكر vs بكير) çakışmasını önle
    if q.ism != c.ism and _strip_al(q.ism) != _strip_al(c.ism):
        if min(len(q.ism), len(c.ism)) <= 4 and ism_sim < 0.90:
            return 0.0, "", best_alias, best_src
    if ism_sim < 0.84:
        return 0.0, "", best_alias, best_src

    # Çoklu ravi / bozuk uzun string kontrolü: sorguda eşleşmeyen çok fazla kelime varsa cezalandır
    q_extra_non_nisbe = [
        t for t in q.tokens
        if t not in _NASAB_SEPS and t not in _KUNYA_STARTERS and t != _ABD_PREFIX
    ]

    # Nesep (baba / dede) eşleşmesi
    nasab_score = 0.0
    nasab_reason = ""
    if q.nasab:
        if not c.nasab:
            return 0.0, "", best_alias, best_src

        # İlk sorgu babası -> adayın babasında (0) veya üst nesebinde (dede, >=1)
        q0 = q.nasab[0]
        q0_k = _normalize_kunya_leading(q0)
        best_pos = -1
        best_fsim = 0.0
        for pos, cn in enumerate(c.nasab):
            sim = max(_token_sim(q0, cn), _token_sim(q0_k, _normalize_kunya_leading(cn)))
            if sim > best_fsim:
                best_fsim = sim
                best_pos = pos
                if sim == 1.0 and pos == 0:
                    break

        if best_fsim < 0.74:
            # İstisna: "حجاج بن الشاعر" gibi lakap/nisbeye "بن الـX" ile atıf (ör. حجاج بن يوسف الشاعر)
            if q0.startswith("ال") and (q0 in c_nisbes or q0 in meta.clean_norm):
                nasab_score = 0.90
                nasab_reason = "lakap/nisbeye nesep atfı"
            else:
                return 0.0, "", best_alias, best_src
        elif best_pos == 0:
            nasab_score = best_fsim
            nasab_reason = "tam nesep" if best_fsim >= 0.96 else "bulanık baba adı"
        else:
            # Dede/atasal nisbet ("عثمان بن أبي شيبة" -> "عثمان بن محمد بن إبراهيم ... بن أبي شيبة")
            nasab_score = 0.93 * best_fsim
            nasab_reason = "dedeye nisbet"

        # İkinci ve sonraki nesep halkaları (ör. "عبد الله بن مسلمة بن قعنب", "محمد بن إبراهيم بن الحارث")
        if len(q.nasab) >= 2:
            matched_deep = 0
            search_from = best_pos + 1
            for q_anc in q.nasab[1:]:
                q_anc_k = _normalize_kunya_leading(q_anc)
                found_sim = 0.0
                for cn in c.nasab[search_from:]:
                    s = max(_token_sim(q_anc, cn), _token_sim(q_anc_k, _normalize_kunya_leading(cn)))
                    if s > found_sim:
                        found_sim = s
                if found_sim >= 0.82:
                    matched_deep += 1
            if matched_deep == len(q.nasab) - 1:
                nasab_score = min(1.0, nasab_score + 0.04)
            else:
                nasab_score -= 0.25
                if nasab_score < 0.55:
                    return 0.0, "", best_alias, best_src

        base = 0.45 * ism_sim + 0.55 * nasab_score
    else:
        # "ism + nisbe/künye" (ör. "سفيان الثوري", "أبو بكر الصديق" değil ama "حماد الأزدي", "مالك الأصبحي")
        base = 0.86 * ism_sim
        nasab_reason = "ilk ad"

    # Nisbe eşleşmesi (sorguda nisbe varsa güçlü ayırıcı!)
    if q.nisbes:
        matched_nisbe = 0
        for qni in q.nisbes:
            qni_bare = _strip_al(qni)
            if (
                qni in c_nisbes
                or qni_bare in {_strip_al(x) for x in c_nisbes}
                or qni in meta.clean_norm
            ):
                matched_nisbe += 1
        if matched_nisbe == len(q.nisbes):
            base = min(1.0, base + 0.06 if q.nasab else 0.96 * ism_sim)
            nasab_reason += "+nisbe"
        elif matched_nisbe > 0:
            base = min(0.95, base)
        else:
            # Sorgu özellikle bir nisbe vermiş (ör. الأنصاري, الحنظلي) ama adayda yok!
            base -= 0.24
            nasab_reason += " (nisbe eksik)"

    # Sorguda fazladan tanınmayan kelimeler varsa (ör. birleşik iki ravi: "إسحق بن إبراهيم وعبد بن حميد")
    # Temizlenmiş aday metninde geçmeyen belirteç oranına göre ceza uygula
    if len(q_extra_non_nisbe) >= 4:
        c_tok_set = set(meta.clean_norm.split()) | set(meta.nisbe_tokens)
        unmatched = sum(
            1 for t in q_extra_non_nisbe
            if t not in c_tok_set and _strip_al(t) not in {_strip_al(x) for x in c_tok_set}
        )
        if unmatched >= 2:
            ratio_extra = unmatched / len(q_extra_non_nisbe)
            base -= 0.35 * ratio_extra

    # Tam alias eşleşmesi varsa küçük onayla 1.0'a tamamla
    if base >= 0.94:
        for raw_a, norm_a, src_a in alias_hits:
            if norm_a == q.raw_norm:
                best_alias = raw_a
                best_src = src_a
                if not q.nisbes or "(nisbe eksik)" not in nasab_reason:
                    base = max(base, 1.0)
                break

    score = round(max(0.0, min(1.0, base)), 4)
    if score < _MIN_NAME_SCORE:
        return 0.0, "", best_alias, best_src
    return score, f"yapısal ad eşleşmesi ({nasab_reason})", best_alias, best_src


# ---------------------------------------------------------------------------
# Aday toplama (indeksli, kesmesiz)
# ---------------------------------------------------------------------------

def _fetch_candidate_ids(
    conn: sqlite3.Connection,
    idx: _DBIndex,
    q_parsed: ParsedName,
    q_variants: list[str],
) -> tuple[set[int], dict[int, list[tuple[str, str, str]]]]:
    """narrator_alias (B-tree indeksli tam + önek) ve yapısal indekslerden aday ravi_id toplar."""
    cand_ids: set[int] = set()
    alias_hits: dict[int, list[tuple[str, str, str]]] = {}

    def _record_rows(rows) -> None:
        for r in rows:
            rid = int(r["ravi_id"])
            cand_ids.add(rid)
            alias_hits.setdefault(rid, []).append((r["ad_varyanti"], r["ad_norm"], r["kaynak"]))

    # Küçük veri tabanları (test fikstürü vb.) için tam tarama hızlı ve eksiksiz
    if idx.total_aliases <= _FULL_SCAN_ALIAS_LIMIT:
        for rid in idx.narrators:
            cand_ids.add(rid)
        _record_rows(
            conn.execute("SELECT ravi_id, ad_varyanti, ad_norm, kaynak FROM narrator_alias").fetchall()
        )
        return cand_ids, alias_hits

    # 1) Tüm varyantlar için tam eşleşme (ix_alias_norm B-tree)
    for v in q_variants:
        _record_rows(
            conn.execute(
                "SELECT ravi_id, ad_varyanti, ad_norm, kaynak FROM narrator_alias WHERE ad_norm = ?",
                (v,),
            ).fetchall()
        )

    # 2) Yapıya göre indeksli önek / künye / nisbe taraması (LIMIT 800 kesmesi YOK!)
    if q_parsed.kind == "single_ism":
        for v in q_variants:
            if " " not in v:
                prefix = v + " "
                _record_rows(
                    conn.execute(
                        "SELECT ravi_id, ad_varyanti, ad_norm, kaynak FROM narrator_alias "
                        "WHERE ad_norm >= ? AND ad_norm < ?",
                        (prefix, prefix + "\uffff"),
                    ).fetchall()
                )
                # Lakap indeksi (ör. "عبدان" -> الملقب عبدان)
                for rid in idx.lakap_index.get(v, ()):
                    cand_ids.add(rid)
                # Nisbe/lakap yedeği (ör. "ليث" -> "الليث")
                al_v = v if v.startswith("ال") else "ال" + v
                for rid in idx.nisbe_index.get(al_v, ()):
                    cand_ids.add(rid)

    elif q_parsed.kind == "single_nisbe":
        w = q_parsed.tokens[0]
        for rid in idx.nisbe_index.get(w, ()):
            cand_ids.add(rid)
        # "الليث" gibi ilk adlar için önek taraması
        for v in (w, _strip_al(w)):
            prefix = v + " "
            _record_rows(
                conn.execute(
                    "SELECT ravi_id, ad_varyanti, ad_norm, kaynak FROM narrator_alias "
                    "WHERE ad_norm >= ? AND ad_norm < ?",
                    (prefix, prefix + "\uffff"),
                ).fetchall()
            )

    elif q_parsed.kind == "kunya":
        qk = q_parsed.kunya or q_parsed.ism
        for rid in idx.kunya_index.get(qk, ()):
            cand_ids.add(rid)
        prefix = qk + " "
        _record_rows(
            conn.execute(
                "SELECT ravi_id, ad_varyanti, ad_norm, kaynak FROM narrator_alias "
                "WHERE ad_norm >= ? AND ad_norm < ?",
                (prefix, prefix + "\uffff"),
            ).fetchall()
        )

    elif q_parsed.kind == "patronymic":
        # "ابن شهاب", "ابن أبي عمر" gibi dede/nesep atıfları: exact zaten (1)'de çekildi.
        # Ek olarak clean_norm içinde "بن <anc>" geçenleri bul (tüm narrator bellek içinde, ~3 ms)
        if q_parsed.nasab:
            anc = q_parsed.nasab[0]
            pat1 = f"بن {anc}"
            pat2 = f"ابن {anc}"
            for rid, meta in idx.narrators.items():
                if pat1 in meta.clean_norm or pat2 in meta.clean_norm:
                    cand_ids.add(rid)

    else:  # 'full'
        # İlk ad + " بن " veya ilk ad öneki (B-tree indeksli)
        ism = q_parsed.ism
        if ism:
            if q_parsed.nasab:
                # Önce daha dar önek: "<ism> بن <baba>"
                narrow = f"{ism} بن {q_parsed.nasab[0]}"
                _record_rows(
                    conn.execute(
                        "SELECT ravi_id, ad_varyanti, ad_norm, kaynak FROM narrator_alias "
                        "WHERE ad_norm >= ? AND ad_norm < ?",
                        (narrow, narrow + "\uffff"),
                    ).fetchall()
                )
            # Geniş önek: "<ism> " (dedeye nisbet ve bulanık baba adı için: ör. عثمان بن أبي شيبة)
            # Bellek içi idx.narrators üzerinde ilk ad eşlemesi ~3 ms'de tüm dedeye nisbetleri yakalar!
            ism_bare = _strip_al(ism)
            q0 = q_parsed.nasab[0] if q_parsed.nasab else ""
            for rid, meta in idx.narrators.items():
                c_ism = meta.parsed.ism
                if not c_ism:
                    continue
                if c_ism == ism or _strip_al(c_ism) == ism_bare:
                    if not q0 or any(q0 == cn or fuzz.ratio(q0, cn) >= 74 for cn in meta.parsed.nasab) or (q0.startswith("ال") and q0 in meta.clean_norm):
                        cand_ids.add(rid)
                elif not cand_ids and fuzz.ratio(ism, c_ism) >= 86:
                    cand_ids.add(rid)

    return cand_ids, alias_hits


def _match_by_name_only(
    conn: sqlite3.Connection,
    ham_ad: str,
    min_score: float = _MIN_NAME_SCORE,
    idx: _DBIndex | None = None,
) -> dict[int, dict]:
    """Yalnızca yapısal isim eşlemesine göre {ravi_id: bilgi} sözlüğü döndürür."""
    q_primary, q_variants = _preprocess_query(ham_ad)
    if not q_primary or q_primary in _NON_NAME_QUERIES or len(q_primary) <= 1:
        return {}

    if idx is None:
        idx = _get_index(conn)

    q_parsed = _parse_arabic_name(q_primary)
    cand_ids, alias_hits = _fetch_candidate_ids(conn, idx, q_parsed, q_variants)

    # Hâlâ hiç aday çıkmadıysa (ör. küçük yazım hatası: "علقمة بن وقاس الليثى") bellek içi ilk-ad yedek araması
    if not cand_ids and q_parsed.ism:
        ism = q_parsed.ism
        for rid, meta in idx.narrators.items():
            if meta.parsed.ism and fuzz.ratio(ism, meta.parsed.ism) >= 84:
                cand_ids.add(rid)

    best_per_ravi: dict[int, dict] = {}
    for rid in cand_ids:
        meta = idx.narrators.get(rid)
        if meta is None:
            continue
        score, reason, matched_alias, src = _score_parsed_against_narrator(
            q_parsed, meta, alias_hits.get(rid, ())
        )
        if score < min_score:
            continue
        best_per_ravi[rid] = {
            "ravi_id": rid,
            "name_score": score,
            "match_reason": reason,
            "matched_alias": matched_alias,
            "alias_kaynak": src,
        }

    return best_per_ravi


# ---------------------------------------------------------------------------
# Akrabalık atıfları ("أبيه", "أبي", "أبيه <اسم>") çözümleyici
# ---------------------------------------------------------------------------

_FATHER_REFS: set[str] = {"ابيه", "ابي"}


def _is_stub_narrator(idx: _DBIndex, meta: NarratorMeta) -> bool:
    """Biyografik tarih/tabaka ve hoca-talebe bağlantısı olmayan boş kayıt tespiti."""
    return (
        meta.vefat is None
        and meta.tabaka is None
        and idx.ts_degree.get(meta.ravi_id, 0) == 0
    )


def _popularity_bonus(idx: _DBIndex, meta: NarratorMeta) -> float:
    """teacher_student çizgesindeki dereceye (hoca + talebe sayısı) dayalı hafif meşhurluk önceliği.

    Döngüsel değildir (isnad_link kullanmaz) ve Takrîb rumuzu okumaz.
    """
    deg = idx.ts_degree.get(meta.ravi_id, 0)
    if deg <= 0:
        return 0.0
    # Peygamber (s.a.v.) kaydına ravi meşhurluk bonusu verme
    if "صلی" in meta.tam_ad or "صلى الله" in meta.tam_ad:
        return 0.0
    return _POP_MAX_BONUS * min(1.0, math.log1p(deg) / math.log1p(_POP_REF_DEGREE))


def _effective_vefat(meta: NarratorMeta) -> int | None:
    """Tabakasıyla açıkça çelişen (yüzyılı düşmüş, ör. tabaka 8 vefat=88 veya tabaka 11 vefat=38) hatalı vefatı eler."""
    v = meta.vefat
    if v is None:
        return None
    if meta.tabaka is not None and meta.tabaka >= 8 and v < 100:
        return None
    if meta.tabaka is not None and meta.tabaka >= 7 and v < 60:
        return None
    return v


def _resolve_father_reference(
    q_primary: str,
    onceki_rows: list[NarratorMeta],
    sonraki_rows: list[NarratorMeta],
    idx: _DBIndex,
) -> dict[int, dict]:
    """'أبيه' / 'أبي' / 'أبيه <اسم>' atfını önceki halkanın (oğlun) nesebinden çözer."""
    toks = q_primary.split()
    explicit_name = " ".join(toks[1:]) if len(toks) >= 2 and toks[0] == "ابيه" else ""
    if not onceki_rows:
        return {}

    sonraki_ids = {s.ravi_id for s in sonraki_rows}
    candidates: dict[int, dict] = {}

    for orow in onceki_rows[:5]:
        o_nasab = orow.parsed.nasab
        if not o_nasab and not explicit_name:
            continue

        father_ism = o_nasab[0] if o_nasab else explicit_name
        father_kunya = _normalize_kunya_leading(father_ism)
        grandfather = o_nasab[1] if len(o_nasab) >= 2 else ""

        # Eğer 'أبيه إبراهيم' gibi açık isim verilmişse baba adıyla uyumlu olsun
        if explicit_name and o_nasab:
            if _token_sim(explicit_name, father_ism) < 0.78:
                father_ism = explicit_name
                father_kunya = _normalize_kunya_leading(father_ism)

        def _match_father_meta(meta: NarratorMeta) -> tuple[float, str] | None:
            if meta.ravi_id == orow.ravi_id:
                return None
            c = meta.parsed
            # Baba ism veya künye eşleşmesi
            ism_ok = False
            if c.ism and (_token_sim(father_ism, c.ism) >= 0.88 or _token_sim(father_kunya, c.ism) >= 0.88):
                ism_ok = True
            elif father_kunya.startswith(("ابو ", "ام ")):
                c_kunyas = {meta.kunye_norm, c.kunya or "", c.ism if c.kind == "kunya" else ""}
                if father_kunya in c_kunyas:
                    ism_ok = True
            if not ism_ok:
                return None

            # Dede adı (babanın babası) da uyuyorsa çok güçlü doğrulama
            if grandfather and c.nasab:
                if any(_token_sim(grandfather, cn) >= 0.85 for cn in c.nasab[:2]):
                    return 0.96, f"baba atfı ({orow.tam_ad} -> {father_ism} بن {grandfather})"
                # Oğlun dedesi biliniyor ama adayın babası tamamen farklıysa (ve hoca kaydı da yoksa) zayıf
                return 0.76, f"baba atfı ({orow.tam_ad} -> {father_ism})"
            return 0.90, f"baba atfı ({orow.tam_ad} -> {father_ism})"

        # 1) Öncelik: oğlun teacher_student hocaları içinde baba eşleşmesi
        ts_hocas = idx.ts_hoca_of.get(orow.ravi_id, ())
        found_in_ts = False
        for hid in ts_hocas:
            hmeta = idx.narrators.get(hid)
            if hmeta is None:
                continue
            res = _match_father_meta(hmeta)
            if res is None:
                continue
            sc, rsn = res
            found_in_ts = True
            prev = candidates.get(hid)
            if prev is None or sc > prev["name_score"]:
                candidates[hid] = {
                    "ravi_id": hid,
                    "name_score": sc,
                    "match_reason": rsn,
                    "matched_alias": hmeta.tam_ad,
                    "alias_kaynak": hmeta.kaynak,
                }

        # 2) teacher_student'ta bulunmadıysa: dede adı veya sonraki hoca ile daraltılmış arama
        if not found_in_ts:
            sonraki_students: set[int] = set()
            for sid in sonraki_ids:
                sonraki_students.update(idx.ts_talebe_of.get(sid, ()))
            pool = sonraki_students if sonraki_students else idx.narrators.keys()
            for cid in pool:
                cmeta = idx.narrators.get(cid)
                if cmeta is None or _is_stub_narrator(idx, cmeta):
                    continue
                res = _match_father_meta(cmeta)
                if res is None:
                    continue
                sc, rsn = res
                # Dede uyuşmuyorsa ve sonraki hoca bağlantısı da yoksa gürültüyü önle
                if not sonraki_students and sc < 0.92:
                    continue
                prev = candidates.get(cid)
                if prev is None or sc > prev["name_score"]:
                    candidates[cid] = {
                        "ravi_id": cid,
                        "name_score": sc,
                        "match_reason": rsn,
                        "matched_alias": cmeta.tam_ad,
                        "alias_kaynak": cmeta.kaynak,
                    }

    return candidates


# ---------------------------------------------------------------------------
# Komşu değerlendirme (Iter 2: derece-sıralı komşu çözümü, komşu-ağı genişletme, kronoloji)
# ---------------------------------------------------------------------------

def _resolve_neighbor_rows(
    conn: sqlite3.Connection,
    neighbor: str | int | None,
    idx: _DBIndex,
) -> list[NarratorMeta]:
    if neighbor is None:
        return []
    if isinstance(neighbor, int):
        m = idx.narrators.get(neighbor)
        return [m] if m is not None else []
    if isinstance(neighbor, str):
        n_str = neighbor.strip()
        if not n_str:
            return []
        matches = _match_by_name_only(conn, n_str, min_score=0.75, idx=idx)
        if not matches:
            return []
        # Belgeli adaylar varsa boş stub kayıtları komşu havuzundan çıkar
        non_stubs = [
            m for m in matches.values()
            if m["ravi_id"] in idx.narrators and not _is_stub_narrator(idx, idx.narrators[m["ravi_id"]])
        ]
        pool = non_stubs if non_stubs else list(matches.values())
        # İsim skoru, ardından teacher_student derecesi (meşhurluk) ile sırala
        ordered = sorted(
            pool,
            key=lambda x: (
                -round(x["name_score"], 2),
                -idx.ts_degree.get(x["ravi_id"], 0),
                x["ravi_id"],
            ),
        )
        top_score = ordered[0]["name_score"]
        picked_ids = [
            m["ravi_id"]
            for m in ordered[:10]
            if (top_score >= 0.98 and m["name_score"] >= 0.95)
            or (top_score < 0.98 and m["name_score"] >= top_score - 0.08)
        ]
        return [idx.narrators[rid] for rid in picked_ids if rid in idx.narrators]
    return []


def _evaluate_neighbor_pair(
    idx: _DBIndex,
    hoca_row: NarratorMeta,
    talebe_row: NarratorMeta,
    role_label: str,
    neighbor_name: str,
) -> tuple[bool, float, bool, list[str], set[str]]:
    """(ts_confirmed, chrono_delta, is_incompatible, reasons, sources) döndürür."""
    ts_confirmed = False
    chrono_delta = 0.0
    incompatible = False
    reasons: list[str] = []
    sources: set[str] = set()

    if hoca_row.ravi_id in idx.ts_hoca_of.get(talebe_row.ravi_id, ()):
        ts_confirmed = True
        sources.update(idx.ts_sources.get((hoca_row.ravi_id, talebe_row.ravi_id), ()))
        reasons.append(f"{role_label} ({neighbor_name}) ile hoca-talebe kaydı doğrulandı")

    h_vefat = _effective_vefat(hoca_row)
    t_vefat = _effective_vefat(talebe_row)
    if h_vefat is not None and t_vefat is not None:
        diff = t_vefat - h_vefat
        if 10 <= diff <= 65:
            chrono_delta += 0.06
            reasons.append(f"{role_label} ile vefat yılı uyumlu (hoca: {h_vefat}, talebe: {t_vefat})")
        elif -5 <= diff < 10 or 65 < diff <= 85:
            chrono_delta += 0.03
            reasons.append(f"{role_label} ile vefat yılı uyumlu (hoca: {h_vefat}, talebe: {t_vefat})")
        elif -15 <= diff < -5 or 85 < diff <= 105:
            chrono_delta -= 0.04
            reasons.append(f"{role_label} ile vefat yılı sınırda (hoca: {h_vefat}, talebe: {t_vefat})")
        else:
            chrono_delta -= 0.35
            incompatible = True
            reasons.append(f"{role_label} ile vefat yılı uyumsuz (hoca: {h_vefat}, talebe: {t_vefat})")

    h_tab = hoca_row.tabaka
    t_tab = talebe_row.tabaka
    if h_tab is not None and t_tab is not None:
        tdiff = t_tab - h_tab
        if 1 <= tdiff <= 3:
            chrono_delta += 0.05
            reasons.append(f"{role_label} ile tabaka uyumlu ({h_tab} -> {t_tab})")
        elif tdiff == 0 or tdiff == 4:
            chrono_delta += 0.02
            reasons.append(f"{role_label} ile tabaka uyumlu ({h_tab} -> {t_tab})")
        elif tdiff == -1 or tdiff == 5:
            chrono_delta -= 0.07
            reasons.append(f"{role_label} ile tabaka uzak ({h_tab} -> {t_tab})")
        else:
            chrono_delta -= 0.22
            incompatible = True
            reasons.append(f"{role_label} ile tabaka uyumsuz ({h_tab} -> {t_tab})")

    return ts_confirmed, chrono_delta, incompatible, reasons, sources


def resolve_narrator(
    ham_ad: str,
    onceki: str | int | None = None,
    sonraki: str | int | None = None,
    conn: sqlite3.Connection | None = None,
    limit: int = 5,
) -> dict:
    """Ham ravi adını narrator/narrator_alias üzerinde eşler; komşu halkalarla yeniden puanlar.

    Emin değilse tek sonuç uydurmaz; aday listesi, 0..1 güven skoru ve gerekçe döndürür.
    """
    if not ham_ad or not ham_ad.strip():
        return {"adaylar": [], "kesin": False, "kaynak": "veri_yok"}

    own_conn = conn is None
    if own_conn:
        conn = db.connect()

    try:
        idx = _get_index(conn)
        q_primary, q_variants = _preprocess_query(ham_ad)
        if not q_primary or q_primary in _NON_NAME_QUERIES or len(q_primary) <= 1:
            return {"adaylar": [], "kesin": False, "kaynak": "veri_yok"}

        onceki_rows = _resolve_neighbor_rows(conn, onceki, idx)
        sonraki_rows = _resolve_neighbor_rows(conn, sonraki, idx)
        has_active_neighbor = bool(onceki_rows or sonraki_rows)

        # Akrabalık atfı ("أبيه", "أبي", "أبيه <اسم>") kontrolü
        q_first = q_primary.split()[0]
        is_father_ref = (q_primary in _FATHER_REFS) or (q_first == "ابيه")
        if is_father_ref:
            name_matches = _resolve_father_reference(q_primary, onceki_rows, sonraki_rows, idx)
            # "أبي" tek başına ve baba bulunamadıysa (ve sonraki yoksa) Übey b. Ka'b yedeği
            if not name_matches and q_primary == "ابي" and sonraki is None:
                name_matches = _match_by_name_only(conn, ham_ad, idx=idx)
            if not name_matches:
                return {"adaylar": [], "kesin": False, "kaynak": "veri_yok"}
        else:
            name_matches = _match_by_name_only(conn, ham_ad, idx=idx)

            # Komşu-ağı aday genişletme: onceki'nin bilinen hocaları ve sonraki'nin bilinen talebeleri
            # aday havuzuna eklenerek yapısal puanlayıcıyla değerlendirilir (ör. ابن شهاب، الأعمش، ابن أبي عمر)
            if has_active_neighbor:
                q_parsed = _parse_arabic_name(q_primary)
                graph_cands: set[int] = set()
                for orow in onceki_rows[:4]:
                    graph_cands.update(idx.ts_hoca_of.get(orow.ravi_id, ()))
                for srow in sonraki_rows[:4]:
                    graph_cands.update(idx.ts_talebe_of.get(srow.ravi_id, ()))
                for gid in graph_cands:
                    if gid in name_matches:
                        continue
                    gmeta = idx.narrators.get(gid)
                    if gmeta is None:
                        continue
                    sc, rsn, malias, msrc = _score_parsed_against_narrator(q_parsed, gmeta, ())
                    if sc >= _MIN_NAME_SCORE:
                        name_matches[gid] = {
                            "ravi_id": gid,
                            "name_score": sc,
                            "match_reason": rsn,
                            "matched_alias": malias,
                            "alias_kaynak": msrc,
                        }

            if not name_matches:
                return {"adaylar": [], "kesin": False, "kaynak": "veri_yok"}

        all_sources: set[str] = set()
        # (raw_score, ts_count, is_stub, item_dict)
        scored_items: list[tuple[float, int, bool, dict]] = []

        onceki_is_exact = isinstance(onceki, int) or len(onceki_rows) == 1
        sonraki_is_exact = isinstance(sonraki, int) or len(sonraki_rows) == 1
        has_documented_cand = any(
            rid in idx.narrators and not _is_stub_narrator(idx, idx.narrators[rid])
            for rid in name_matches
        )

        for rid, match_info in name_matches.items():
            nrow = idx.narrators.get(rid)
            if nrow is None:
                continue

            name_score = match_info["name_score"]
            reasons: list[str] = [f"{match_info['match_reason']} ('{match_info['matched_alias']}')"]
            cand_sources: set[str] = set()
            if nrow.kaynak:
                cand_sources.add(nrow.kaynak)
            if match_info["alias_kaynak"]:
                cand_sources.add(match_info["alias_kaynak"])

            baglam_uyumsuz = False
            is_stub = _is_stub_narrator(idx, nrow)
            pop = _popularity_bonus(idx, nrow)
            stub_pen = _STUB_PENALTY if (has_documented_cand and is_stub) else 0.0
            ts_count = 0

            if not has_active_neighbor:
                raw_score = 0.90 * name_score + pop - stub_pen
                final_score = round(max(0.0, min(1.0, raw_score)), 4)
                if onceki is not None or sonraki is not None:
                    reasons.append("komşu halka veri tabanında bulunamadı")
            else:
                ts_o = False
                ts_s = False
                chrono_deltas: list[float] = []

                if onceki_rows:
                    best_eval = None
                    best_key = None
                    for orow in onceki_rows:
                        ev = _evaluate_neighbor_pair(
                            idx,
                            hoca_row=nrow,
                            talebe_row=orow,
                            role_label="önceki halka (talebe)",
                            neighbor_name=orow.tam_ad,
                        )
                        key = (1 if ev[0] else 0, ev[1])
                        if best_key is None or key > best_key:
                            best_key = key
                            best_eval = ev
                    if best_eval is not None:
                        ts_o, cd, inc, rsns, srcs = best_eval
                        chrono_deltas.append(cd)
                        if inc:
                            baglam_uyumsuz = True
                        reasons.extend(rsns)
                        cand_sources.update(srcs)

                if sonraki_rows:
                    best_eval = None
                    best_key = None
                    for srow in sonraki_rows:
                        ev = _evaluate_neighbor_pair(
                            idx,
                            hoca_row=srow,
                            talebe_row=nrow,
                            role_label="sonraki halka (hoca)",
                            neighbor_name=srow.tam_ad,
                        )
                        key = (1 if ev[0] else 0, ev[1])
                        if best_key is None or key > best_key:
                            best_key = key
                            best_eval = ev
                    if best_eval is not None:
                        ts_s, cd, inc, rsns, srcs = best_eval
                        chrono_deltas.append(cd)
                        if inc:
                            baglam_uyumsuz = True
                        reasons.extend(rsns)
                        cand_sources.update(srcs)

                ts_count = int(ts_o) + int(ts_s)
                if ts_o and ts_s:
                    ts_bonus = 0.35
                elif ts_o:
                    ts_bonus = 0.21 if onceki_is_exact else 0.17
                elif ts_s:
                    ts_bonus = 0.21 if sonraki_is_exact else 0.17
                else:
                    ts_bonus = 0.0

                avg_chrono = sum(chrono_deltas) / len(chrono_deltas) if chrono_deltas else 0.0
                raw_score = 0.70 * name_score + ts_bonus + avg_chrono + pop - stub_pen
                final_score = round(max(0.0, min(1.0, raw_score)), 4)

            if pop >= 0.025:
                reasons.append(f"hoca-talebe ağı derecesi={idx.ts_degree.get(rid, 0)}")

            all_sources.update(cand_sources)
            item = {
                "ravi_id": rid,
                "tam_ad": nrow.tam_ad,
                "skor": final_score,
                "isim_skoru": round(name_score, 4),
                "baglam_uyumsuz": baglam_uyumsuz,
                "gerekce": "; ".join(reasons),
                "vefat": nrow.vefat,
                "tabaka": nrow.tabaka,
                "kaynak": ", ".join(sorted(cand_sources)) if cand_sources else "veri_yok",
            }
            scored_items.append((raw_score, ts_count, is_stub, item))

        scored_items.sort(key=lambda x: (-x[0], -x[1], -x[3]["skor"], x[3]["ravi_id"]))
        if limit > 0:
            top_items = scored_items[:limit]
        else:
            top_items = scored_items
        adaylar = [it for _, _, _, it in top_items]

        kesin = False
        if top_items:
            t_raw, t_ts, t_stub, t_item = top_items[0]
            if len(top_items) == 1:
                if t_item["skor"] >= _KESIN_MIN_SCORE:
                    kesin = True
                elif t_item["isim_skoru"] >= _TEK_ADAY_ISIM_ESIGI:
                    kesin = True
                    t_item["gerekce"] += "; isimden tek aday: kimlik kesin, bağlam uyumsuzluğu ittisal sorunudur"
            else:
                s_raw, s_ts, _, _ = top_items[1]
                margin = t_raw - s_raw
                if not t_stub:
                    # 1) Standart yüksek skor + net marj
                    if t_item["skor"] >= _KESIN_MIN_SCORE and margin >= _KESIN_MIN_MARGIN:
                        kesin = True
                    # 2) İki taraflı (hem talebe hem hoca) benzersiz hoca-talebe köprüsü
                    elif t_ts == 2 and s_ts < 2 and t_item["skor"] >= 0.85 and margin >= 0.08:
                        kesin = True
                    # 3) Tek taraflı benzersiz hoca-talebe onayı (ikinci adayda hoca-talebe kaydı yok)
                    elif t_ts >= 1 and s_ts == 0 and t_item["skor"] >= 0.78 and margin >= 0.10:
                        kesin = True

        return {
            "adaylar": adaylar,
            "kesin": kesin,
            "kaynak": ", ".join(sorted(all_sources)) if all_sources else "veri_yok",
        }
    finally:
        if own_conn:
            conn.close()


def register(mcp) -> None:
    """resolve_narrator aracını MCP sunucusuna kaydeder."""

    def resolve_narrator_tool(
        ham_ad: str,
        onceki: str | int | None = None,
        sonraki: str | int | None = None,
        limit: int = 5,
    ) -> dict:
        return resolve_narrator(ham_ad=ham_ad, onceki=onceki, sonraki=sonraki, limit=limit)

    mcp.tool(
        name="resolve_narrator",
        description=(
            "İsnaddaki ham ravi adını (اسم الراوي) veri tabanındaki narrator/narrator_alias kayıtlarıyla "
            "yapısal ve bulanık (rapidfuzz) eşleyerek ravi_id adayları döndürür. "
            "İsteğe bağlı olarak önceki (talebe / sira-1) ve sonraki (hoca / sira+1) komşu halkaların "
            "ham adı veya çözülmüş ravi_id'si verilerek hoca-talebe (teacher_student), vefat yılı ve "
            "tabaka uyumuyla yeniden puanlama yapılır. Emin değilse tek sonuç uydurmaz; "
            "aday listesi, 0..1 güven skoru, gerekçe ve kesin (bool) alanı döndürür."
        ),
    )(resolve_narrator_tool)
