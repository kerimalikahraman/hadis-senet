"""Takrîbü't-Tehzîb (OpenITI mARkdown / tek satır) ayrıştırıcı.

Çıktı alanları (her madde için):
  madde_no, tam_ad, kunye, nisbe, lakap, sehir, lafz, tabaka, vefat,
  rumuz, cilt, sayfa, ham_metin, parsed_ok

Kullanım:
  .venv/bin/python -m etl.takrib_parse [takrib_dosyasi] [cikti_jsonl]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from hadis_mcp.normalize import normalize

DEFAULT_TAKRIB_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "raw"
    / "openiti_takrib"
    / "0852IbnHajarCasqalani.TaqribTahdhib.JK000121-ara1.completed"
)

# Arapça-Hint ve Farsça rakamları → ASCII
_DIGIT_TRANS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def arabic_indic_to_ascii(text: str) -> str:
    return text.translate(_DIGIT_TRANS)


# Kütüb-i Sitte ve mülhakat rumuzları (Takrîb mukaddimesi + JK000121'de geçen Tehzîb rumuzları)
# Mukaddime (s. 74-75): خ، خت، بخ، عخ، ر، ي، م، د، مد، صد، خد، قد، ف، ل، كد، ت، تم، س، عس، كن، ق، فق، ع، 4، تمييز
# Metinde geçen ek Tehzîb rumuzları: مق (مقدمة مسلم), ص (خصائص علي للنسائي), سي (عمل اليوم والليلة للنسائي)
RUMUZ_TOKENS: frozenset[str] = frozenset(
    {
        "خ",
        "خت",
        "بخ",
        "عخ",
        "ر",
        "ي",
        "م",
        "مق",
        "د",
        "مد",
        "صد",
        "خد",
        "قد",
        "ف",
        "ل",
        "كد",
        "ت",
        "تم",
        "س",
        "عس",
        "كن",
        "ق",
        "فق",
        "ع",
        "4",
        "تمييز",
        "ص",
        "سي",
    }
)

# OpenITI JK000121'de bitişik yazılmış doğrulanmış rumuz dizileri (yalnızca madde sonu rumuz konumunda)
_JOINED_RUMUZ_MAP: dict[str, list[str]] = {
    "خدس": ["خد", "س"],
    "رم": ["ر", "م"],
    "رق": ["ر", "ق"],
    "مدت": ["مد", "ت"],
    "مدفق": ["مد", "فق"],
    "دعس": ["د", "عس"],
    "رت": ["ر", "ت"],
}

# Rumuzlardan sonra gelen İbn Hacer temyiz/ek notları (rumuzun satır ortasında kalması)
_POST_RUMUZ_NOTE_RE = re.compile(
    r"\s+(?:"
    r"وممن\s+(?:يقال\s+له|يسمى|يعرف)"
    r"|قلت\s+وممن\s+يعرف"
    r"|وفي\s+(?:الصحابة|الرواة|طبقته)"
    r"|ويلتبس\s+بهذين"
    r"|فأما\s+"
    r"|وأما\s+المتأخر"
    r"|ولهم(?:\s|$)"
    r"|وله\s+أخ"
    r"|ويحتمل\s+أن\s+يكون$"
    r"|ووهم\s+من\s+زعم\s+أنه$"
    r"|آخر\s+الأسماء\s+فرغت\s+منه"
    r"|وكان\s+لوهب\s+ثلاثة"
    r")"
)

# Tabaka sıralı eşleme (uzun olanlar önce!)
_TABAKA_WORDS: list[tuple[str, int]] = [
    ("الثانية عشرة", 12),
    ("الحادية عشرة", 11),
    ("الاولي", 1),
    ("الثانية", 2),
    ("الثالثة", 3),
    ("الرابعة", 4),
    ("الخامسة", 5),
    ("السادسة", 6),
    ("السابعة", 7),
    ("الثامنة", 8),
    ("التاسعة", 9),
    ("العاشرة", 10),
]
_TABAKA_MAP_NORM: dict[str, int] = {normalize(k): v for k, v in _TABAKA_WORDS}

_TABAKA_PAT = re.compile(
    r"(?:من\s+(?:الطبقه\s+|(?:كبار|صغار|اوساط|قدماء|اكابر|اواخر)\s+(?:الطبقه\s+)?|اهل\s+)?"
    r"|راس\s+الطبقه\s+|في\s+الطبقه\s+|الطبقه\s+)"
    r"(الثانيه\s+عشره|الحاديه\s+عشره|الاولي|الثانيه|الثالثه|الرابعه|الخامسه|السادسه|السابعه|الثامنه|التاسعه|العاشرة|العاشره)"
)

# Arapça sayı kelimeleri (normalize edilmiş)
_UNITS: dict[str, int] = {
    "احد": 1,
    "احدي": 1,
    "واحد": 1,
    "واحده": 1,
    "اثنان": 2,
    "اثنين": 2,
    "اثنتان": 2,
    "اثنتين": 2,
    "اثني": 2,
    "اثنتي": 2,
    "ثنتان": 2,
    "ثنتين": 2,
    "ثنتي": 2,
    "ثلاث": 3,
    "ثلاثه": 3,
    "اربع": 4,
    "اربعه": 4,
    "خمس": 5,
    "خمسه": 5,
    "ست": 6,
    "سته": 6,
    "سبع": 7,
    "سبعه": 7,
    "ثمان": 8,
    "ثماني": 8,
    "ثمانيه": 8,
    "تسع": 9,
    "تسعه": 9,
}
_TEN_WORDS = {"عشر", "عشره", "عسره", "عسر"}  # 'عسرة'/'عسر' JK000121 baskı hatası
_TENS: dict[str, int] = {
    "عشرين": 20,
    "عشرون": 20,
    "عسرين": 20,  # JK000121 baskı hatası (#3067)
    "ثلاثين": 30,
    "ثلاثون": 30,
    "اربعين": 40,
    "اربعون": 40,
    "خمسين": 50,
    "خمسون": 50,
    "ستين": 60,
    "ستون": 60,
    "سبعين": 70,
    "سبعون": 70,
    "ثمانين": 80,
    "ثمانون": 80,
    "تسعين": 90,
    "تسعون": 90,
}
_HUNDREDS: dict[str, int] = {
    "مائه": 100,
    "مئه": 100,
    "مائتين": 200,
    "مائتان": 200,
    "مئتين": 200,
    "مئتان": 200,
    "ثلاثمائه": 300,
    "ثلثمائه": 300,
    "ثلاثمئه": 300,
    "اربعمائه": 400,
    "اربعمائة": 400,
}

_DEATH_TRIGGER = re.compile(
    r"(?:^|\s)و?(?:مات|ماتت|توفي|توفيت|قتل|قتلت|استشهد|استشهدت|هلك|غرق)\s+"
)


def _apply_century_rule(
    year: int,
    tabaka: int | None,
    context_norm: str,
    full_norm: str = "",
) -> int | None:
    """İbn Hacer'in Takrîb mukaddimesindeki yüzyıl kısaltma kuralı.

    Açık yüzyıl ifadesi yoksa ve tabaka da bilinmiyorsa (None), yüzyıl
    uydurulmaz ve None döndürülür.
    """
    if year >= 100:
        return year
    if "قبل المائه" in context_norm or "قبل المئه" in context_norm:
        return year
    if "بعد المائتين" in context_norm or "بعد المئتين" in context_norm:
        return year + 200
    if "بعد المائه" in context_norm or "بعد المئه" in context_norm:
        return year + 100
    if tabaka is None:
        return None
    if tabaka in (1, 2):
        return year
    if tabaka == 3:
        return year + 100 if year < 55 else year
    if tabaka == 4:
        return year + 100 if year < 70 else year
    if tabaka == 5:
        return year + 100 if year < 80 else year
    if tabaka in (6, 7, 8):
        return year + 100
    if tabaka == 9:
        return year + 200 if year < 50 else year + 100
    if tabaka == 10:
        if year >= 80 and "كبار العاشره" in full_norm:
            return year + 100
        return year + 200
    if tabaka in (11, 12):
        return year + 200
    return None


def _parse_arabic_number_tokens(tokens: list[str]) -> tuple[int | None, bool]:
    """Arapça sayı kelimelerinden yıl ve açık yüzlük içerip içermediğini döndürür."""
    total = 0
    has_hundred = False
    consumed = 0
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        # Başındaki 'و' bağlacını ayır (örn. وثلاثين، ومائتين)
        raw_tok = tok
        if tok.startswith("و") and len(tok) > 2 and tok not in _UNITS and tok not in _TENS:
            cand = tok[1:]
            if cand in _UNITS or cand in _TENS or cand in _HUNDREDS or cand in _TEN_WORDS:
                tok = cand

        # Paylaşılan onluk/yüzlük bakışı:
        # "سنة سبع وقيل ثمان وقيل تسع وخمسين"
        # "سنة اثنتين ويقال سنة ثلاث وستين"
        # "آخر سنة أربع أو أول سنة خمس وتسعين"
        # "في آخر سنة ست وأول سنة سبع وتسعين"
        # "سنة إحدى أو اثنتي عشرة"
        # DİKKAT: total < 10 iken onluk paylaşılır; 11..19 (عشرة) asla tekrar onluk almaz!
        is_alt_start = raw_tok in ("او", "وقيل", "ويقال", "واول") or (
            raw_tok == "و" and i + 1 < n and tokens[i + 1] in ("اول", "اخر", "سنه")
        )
        if is_alt_start and consumed > 0:
            j = i
            alt_unit: int | None = None
            alt_is_teen = False
            while j < n:
                cur_t = tokens[j]
                if cur_t in ("او", "وقيل", "ويقال"):
                    j += 1
                elif cur_t == "واول":
                    j += 1
                elif cur_t == "و" and j + 1 < n and tokens[j + 1] in ("اول", "اخر", "سنه"):
                    j += 1
                else:
                    break
                while j < n and tokens[j] in ("سنه", "عام", "في", "اول", "اخر"):
                    j += 1
                if j < n and tokens[j] in _UNITS:
                    alt_unit = _UNITS[tokens[j]]
                    j += 1
                    if j < n and tokens[j] in _TEN_WORDS:
                        # Alternatif bir teen ("أو ثماني عشرة ومائة") veya paylaşılan "عشرة" ("إحدى أو اثنتي عشرة")
                        alt_is_teen = True
                        break
                else:
                    alt_unit = None
                    break

            if j < n and alt_unit is not None:
                cand_t = tokens[j][1:] if tokens[j].startswith("و") else tokens[j]
                if total < 10:
                    if alt_is_teen and cand_t in _TEN_WORDS:
                        # Paylaşılan "عشرة" (ör. "إحدى أو اثنتي عشرة" → 11, "سبع ويقال خمس عشرة" → 17)
                        # "ثمان وقيل ثلاث عشرة" (fark > 2) paylaşılan değil, 8 vs 13'tür.
                        if abs(total - alt_unit) <= 2:
                            total += 10
                            consumed += 1
                            i = j + 1
                            continue
                        # Paylaşılan yüzlük varsa ("سبع ويقال خمس عشرة ومائة") sadece yüzlüğü kontrol et
                        if j + 1 < n:
                            cand_h = tokens[j + 1][1:] if tokens[j + 1].startswith("و") else tokens[j + 1]
                            if cand_h in _HUNDREDS:
                                total += _HUNDREDS[cand_h]
                                has_hundred = True
                                consumed += 1
                                i = j + 2
                                continue
                        break
                    if cand_t in _TENS:
                        total += _TENS[cand_t]
                        consumed += 1
                        i = j + 1
                        continue
                    if cand_t in _HUNDREDS:
                        total += _HUNDREDS[cand_t]
                        has_hundred = True
                        consumed += 1
                        i = j + 1
                        continue
                elif 10 <= total < 20 and not has_hundred:
                    # Teen + alternatif teen + paylaşılan yüzlük ("سبع عشرة أو ثماني عشرة ومائة")
                    if alt_is_teen and j + 1 < n:
                        cand_h = tokens[j + 1][1:] if tokens[j + 1].startswith("و") else tokens[j + 1]
                        if cand_h in _HUNDREDS:
                            total += _HUNDREDS[cand_h]
                            has_hundred = True
                            consumed += 1
                            i = j + 2
                            continue
                    elif cand_t in _HUNDREDS:
                        total += _HUNDREDS[cand_t]
                        has_hundred = True
                        consumed += 1
                        i = j + 1
                        continue
            break

        # "ثلاث مائة" iki kelime
        if tok in ("ثلاث", "اربع") and i + 1 < n and tokens[i + 1] in ("مائه", "مئه"):
            total += _UNITS[tok] * 100
            has_hundred = True
            consumed += 1
            i += 2
            continue

        if tok in _HUNDREDS:
            total += _HUNDREDS[tok]
            has_hundred = True
            consumed += 1
            i += 1
            continue

        if tok in _TENS:
            total += _TENS[tok]
            consumed += 1
            i += 1
            continue

        if tok in _UNITS:
            # 11..19 (birim + عشر/عشرة)
            if i + 1 < n and tokens[i + 1] in _TEN_WORDS:
                total += _UNITS[tok] + 10
                consumed += 1
                i += 2
                continue
            total += _UNITS[tok]
            consumed += 1
            i += 1
            continue

        if tok in _TEN_WORDS:
            total += 10
            consumed += 1
            i += 1
            continue

        if raw_tok in ("و",):
            i += 1
            continue

        # Başka bir kelimeye geldik — sayı bitti
        if consumed > 0:
            break
        # Henüz sayı başlamadıysa ve "بضع" / "نيف" / "حدود" / "نحو" varsa kır
        break

    if consumed == 0 or total == 0:
        return None, False
    return total, has_hundred


_RAS_HUNDRED_RE = re.compile(
    r"(?:علي\s+)?راس\s+(المائه|المئه|المائتين|المئتين|الثلاثمائه|الثلثمائه)\b"
)
_RAS_MAP: dict[str, int] = {
    "المائه": 100,
    "المئه": 100,
    "المائتين": 200,
    "المئتين": 200,
    "الثلاثمائه": 300,
    "الثلثمائه": 300,
}


def parse_vefat_detail(
    text: str,
    tabaka: int | None = None,
) -> tuple[int | None, int | None, str | None]:
    """Takrîb metninden (vefat, vefat_ham, vefat_ifade) döndürür.

    - vefat: çözülmüş hicrî yıl veya belirsizse None.
    - vefat_ham: metinde açık yıl (<100) bulunduğu hâlde tabaka/yüzyıl eksikliği
      nedeniyle yüzyılı çözülemeyen ham sayı (aksi hâlde None).
    - vefat_ifade: ölüm tetikleyicisinden sonraki kısa ham ifade.
    """
    t_ascii = arabic_indic_to_ascii(text)
    t_norm = normalize(t_ascii)
    # Dizgi hatası: "سنة عشر بن" = "عشرين" (JK000121 #7620; Shamela nüshasında "عشرين").
    # Yıl ifadesinden sonra "بن" nesebi gelemeyeceği için yalnızca سنة/عام'dan sonra düzeltilir.
    t_norm = re.sub(r"(?<=(?:سنه|عام) )عشر بن(?= )", "عشرين", t_norm)

    m = _DEATH_TRIGGER.search(t_norm)
    if not m:
        return None, None, None
    pre_death = t_norm[: m.start()]
    raw_tail = t_norm[m.end() :]
    # Yaş, doğum ve uzun ömür bilgisini kes ("وله تسعون", "وهو بن أربع وتسعين", "وكان مولده سنة ...")
    tail = re.split(
        r"\b(?:وله|ولها|وهو\s+(?:بن|ابن)|وهي\s+(?:بنت|ابنه)|وقد\s+(?:نيف|قارب|جاوز|بلغ|جاز)|ومولده|وكان\s+مولده|وعاش)\b",
        raw_tail,
    )[0]
    ifade = t_norm[m.start() :].strip()
    if len(ifade) > 120:
        ifade = ifade[:120].rstrip()

    # 0) "على رأس المائة" / "على رأس المائتين" / "رأس المائة"
    m_ras = _RAS_HUNDRED_RE.search(tail)
    if m_ras and not re.search(r"\b(?:سنه|عام)\s+", tail[: m_ras.start()]):
        return _RAS_MAP[m_ras.group(1)], None, ifade

    # 1) "سنة <rakam>" (örn. مات سنة 144 / مات سنة 197 / مات سنة 46)
    m_num = re.search(r"(?:سنه|عام)\s+(\d{1,3})\b", tail)
    if m_num:
        # "كان عاملا ... سنة إحدى وعشرين" gibi ölüm dışı tarihleri atla (#4418)
        pre_sana = tail[: m_num.start()]
        if not re.search(r"\b(?:كان\s+عاملا|ولي\s+|ولاه\s+)\b", pre_sana):
            yr = int(m_num.group(1))
            if 1 <= yr <= 450:
                resolved = _apply_century_rule(yr, tabaka, tail, t_norm)
                if resolved is None and yr < 100:
                    return None, yr, ifade
                return resolved, None, ifade

    # 2) "سنة <Arapça sayı kelimeleri>" (örn. مات سنة ست وثلاثين / مات سنة ثلاث وثلاثمائة)
    m_sana = re.search(r"(?:سنه|عام)\s+(.+)", tail)
    if m_sana:
        pre_sana = tail[: m_sana.start()]
        if re.search(r"\b(?:كان\s+عاملا|ولي\s+|ولاه\s+)\b", pre_sana):
            return None, None, ifade
        sub = m_sana.group(1)
        toks = sub.split()[:12]
        yr, has_hundred = _parse_arabic_number_tokens(toks)
        if yr is not None and 1 <= yr <= 450:
            if has_hundred:
                return yr, None, ifade
            # "ولي الخلافة في آخر سنة أربع وستين ومات سنة خمس" (#6567) /
            # "ولي الخلافة سنة ستين ومات سنة أربع" (#7777):
            # Ölüm yılı tek basamaklı (1..9) ve öncesinde aynı onluğa ait "ولي ... سنة X" varsa onluğu devral
            if 1 <= yr <= 9 and "قبل المائه" not in sub and "بعد المائه" not in sub and "بعد المائتين" not in sub:
                m_prev = re.search(r"(?:ولي|ولاه)\s+[^.]{0,35}?(?:سنه|عام)\s+(.+)", pre_death)
                if m_prev:
                    prev_yr, _ = _parse_arabic_number_tokens(m_prev.group(1).split()[:6])
                    if prev_yr is not None and 20 <= prev_yr < 100:
                        cand = (prev_yr // 10) * 10 + yr
                        if prev_yr <= cand < prev_yr + 10:
                            yr = cand
            resolved = _apply_century_rule(yr, tabaka, sub, t_norm)
            if resolved is None and yr < 100:
                return None, yr, ifade
            return resolved, None, ifade

    return None, None, ifade


def parse_vefat(text: str, tabaka: int | None = None) -> int | None:
    """Takrîb metninden hicrî vefat yılını (int) çıkarır."""
    vefat, _ham, _ifade = parse_vefat_detail(text, tabaka=tabaka)
    return vefat


def parse_tabaka(text: str) -> int | None:
    """Takrîb metninden tabaka numarasını (1..12) çıkarır."""
    t_norm = normalize(text)
    m = _TABAKA_PAT.search(t_norm)
    if m:
        key = re.sub(r"\s+", " ", m.group(1)).strip()
        if key == "العاشرة":
            key = "العاشره"
        return _TABAKA_MAP_NORM.get(key)

    # Açık tabaka ibaresi yoksa mukaddime kuralları:
    # Sahabe = 1 (ancak "مختلف في صحبته" veya "لا تصح صحبته" tek başına kesin sahabe sayılmaz;
    # "والراجح ثبوتها" / "الصحيح أن له صحبة" gibi tercih ibaresi varsa sahabe kabul edilir)
    has_sahaba_doubt = bool(
        re.search(r"(?:مختلف\s+في\s+صحبت|لا\s+تصح\s+صحبت|قيل\s+ل[هه]ا?\s+صحبه|يقال\s+ل[هه]ا?\s+صحبه)", t_norm)
    ) and not bool(
        re.search(r"(?:الراجح\s+ثبوتها|الصحيح\s+ان\s+ل[هه]ا?\s+صحبه|اثبتها)", t_norm)
    )
    if not has_sahaba_doubt:
        if re.search(
            r"(?:^|\s)(?:صحابي|صحابيه|الصحابي|الصحابيه|[وف]?ل[هه]ا?\s+(?:ولابيه\s+|ولابويه\s+|ولابنه\s+|ولابيه\s+ولجده\s+)?صحبه"
            r"|معدود\s+في\s+الصحابه|مذكور\s+في\s+الصحابه|و?ذكر\s+في\s+الصحابه|فعد\s+في\s+الصحابه|من\s+(?:كبار|صغار|فضلاء|اعيان)\s+الصحابه"
            r"|احد\s+(?:العشره|السابقين|المكثرين\s+من\s+الصحابه)|خليفه\s+رسول\s+الله|امير\s+المؤمنين\s+مشهور"
            r"|[وف]?ل[هه]ا?\s+رؤيه|و?راي\s+النبي|بدري|البدري|من\s+اهل\s+بدر|و?شهد\s+(?:بدرا|احدا|بيعه\s+الرضوان)|اول\s+مشاهده"
            r"|من\s+السابقين\s+(?:الاولين|الي\s+الاسلام)|من\s+مسلمه\s+الفتح|و?اسلم\s+(?:يوم\s+الفتح|عام\s+خيبر|قديما)|تاخر\s+اسلامه\s+الي\s+قبيل\s+الفتح"
            r"|و?ل[هه]ا?\s+وفاده|اول\s+مولود\s+في\s+الاسلام|فسماه\s+النبي|و?ولد\s+(?:علي|في)\s+(?:عهد|حياه)\s+النبي|الراجح\s+ثبوتها"
            r"|خادم\s+رسول\s+الله|شاعر\s+رسول\s+الله|سبط\s+رسول\s+الله|مولي\s+(?:النبي|رسول\s+الله)"
            r"|عم\s+النبي|بن\s+عم\s+رسول\s+الله|بنت\s+رسول\s+الله|ربيبه\s+النبي"
            r"|زوج\s+النبي|من\s+ازواج\s+النبي|ام\s+المؤمنين|احدي\s+امهات\s+المؤمنين)(?:\s|$)",
            t_norm,
        ):
            return 1

    # Mukaddime: "الثانية: طبقة كبار التابعين ... فإن كان مخضرما صرحت بذلك"
    if re.search(r"(?:^|\s)(?:مخضرم(?:ه)?|(?:من|في)\s+كبار\s+(?:ثقات\s+)?التابعين)(?:\s|$)", t_norm):
        return 2

    # Mukaddime s. 74: "الخامسة: الطبقة الصغرى منهم ... كالأعمش"
    if re.search(r"\bمن\s+طبقه\s+الاعمش\b", t_norm):
        return 5

    return None


def _pop_trailing_rumuz(toks: list[str]) -> list[str]:
    """Token listesinin sonundaki rumuzları (bitişik yazılmışlar dâhil) çıkarır ve sıralı döndürür."""
    rumuz_rev: list[str] = []
    while toks:
        last = toks[-1]
        if last in RUMUZ_TOKENS:
            # #1697: "وآخرة لا م بخ م د س" ('لام' kelimesi bölünmüş) — 'لا' sonrasındaki 'م' rumuz değil!
            if last == "م" and len(toks) >= 2 and toks[-2] == "لا":
                break
            rumuz_rev.append(toks.pop())
        elif last in _JOINED_RUMUZ_MAP:
            toks.pop()
            for part in reversed(_JOINED_RUMUZ_MAP[last]):
                rumuz_rev.append(part)
        elif last == "صدوق" and not rumuz_rev:
            # #1428 ve #6554: tabaka/vefat sonrasındaki satır sonu 'صدوق' aslında 'صد ق' rumuzudur
            prefix_norm = normalize(" ".join(toks[:-1]))
            if _TABAKA_PAT.search(prefix_norm) or _DEATH_TRIGGER.search(prefix_norm):
                toks.pop()
                rumuz_rev.extend(["ق", "صد"])
                continue
            break
        else:
            break
    rumuz_rev.reverse()
    # Tekrarlı rumuzları (ör. #3357 'خ م د ت م س') sırasını koruyarak tekilleştir
    return list(dict.fromkeys(rumuz_rev))


def parse_rumuz(text: str) -> tuple[str, list[str]]:
    """Madde sonundaki (veya ek temyiz notu önündeki) Kütüb-i Sitte rumuzlarını ayırır."""
    t = arabic_indic_to_ascii(text).strip()
    toks = t.split()
    rumuz = _pop_trailing_rumuz(toks)
    if rumuz:
        return " ".join(toks), rumuz

    # Satır sonunda rumuz yoksa, rumuzdan sonra gelen İbn Hacer ek/temyiz notunu kontrol et
    m_note = _POST_RUMUZ_NOTE_RE.search(t)
    if m_note:
        pre_note = t[: m_note.start()].strip()
        pre_toks = pre_note.split()
        note_rumuz = _pop_trailing_rumuz(pre_toks)
        if note_rumuz:
            return " ".join(pre_toks), note_rumuz

    return t, []


# Cerh-ta'dîl başlangıç çapa kalıpları (isim+neseb ile hüküm sınırını belirler)
# NOT: 'صالح' tek başına isim olabileceğinden (أحمد بن صالح / أبو صالح) yalnızca 'صالح الحديث' alınır.
_GRADING_ANCHORS: list[str] = [
    r"نسبه\s+\S+(?:\s+\S+)?\s+إلى\s+الكذب",
    r"رمي\s+بالكذب",
    r"متهم\s+بالكذب",
    r"اتهم\s+بالكذب",
    r"اتهمه\s+\S+",
    r"كذبه\s+\S+",
    r"كذبوه",
    r"يضع\s+الحديث",
    r"كان\s+يضع",
    r"تركه\s+\S+",
    r"مختلف\s+في\s+صحبت[هه]ا?",
    r"يقال\s+ل[هه]ا?\s+صحبة",
    r"قيل\s+ل[هه]ا?\s+صحبة",
    r"معدود\s+في\s+الصحابة",
    r"مذكور\s+في\s+الصحابة",
    r"ذكر\s+في\s+الصحابة",
    r"من\s+(?:كبار|صغار|فضلاء|أعيان)\s+الصحابة",
    r"من\s+السابقين\s+(?:الأولين|إلى\s+الإسلام)",
    r"من\s+مسلمة\s+الفتح",
    r"أسلم\s+(?:يوم\s+الفتح|عام\s+خيبر|قديما)",
    r"أحد\s+العشرة",
    r"أحد\s+السابقين",
    r"أحد\s+المكثرين\s+من\s+الصحابة",
    r"خليفة\s+رسول\s+الله",
    r"أمير\s+المؤمنين",
    r"أم\s+المؤمنين",
    r"زوج\s+النبي",
    r"بنت\s+رسول\s+الله",
    r"ربيبة\s+النبي",
    r"سبط\s+رسول\s+الله",
    r"شاعر\s+رسول\s+الله",
    r"عم\s+النبي",
    r"بن\s+عم\s+رسول\s+الله",
    r"أول\s+مشاهده",
    r"أول\s+مولود\s+في\s+الإسلام",
    r"من\s+أهل\s+بدر",
    r"البدري",
    r"شهد\s+(?:بدرا|أحدا|بيعة\s+الرضوان)",
    r"وفد\s+(?:مع\s+\S+\s+)?على\s+النبي",
    r"[وف]?ل[هه]ا?\s+(?:ولأبيه\s+|ولأبويه\s+|ولابنه\s+|ولأبيه\s+ولجده\s+)?صحب[ةه]",
    r"[وف]?ل[هه]ا?\s+رؤية",
    r"و?رأى\s+النبي",
    r"ولد\s+(?:على|في)\s+(?:عهد|حياة)\s+النبي",
    r"الصحابي[ةه]?",
    r"صحابي[ةه]?",
    r"جبل\s+الحفظ",
    r"إمام\s+دار\s+الهجرة",
    r"رأس\s+المتقنين",
    r"متفق\s+على\s+جلالته",
    r"أحد\s+العلماء\s+الأثبات",
    r"أحد\s+الفقهاء\s+السبعة",
    r"أحد\s+الحفاظ",
    r"أحد\s+الأئمة",
    r"أوثق\s+الناس",
    r"أثبت\s+الناس",
    r"ف?ثقة",
    r"صدوق",
    r"لا\s+بأس\s+ب[هه]ا?",
    r"ما\s+ب[هه]ا?\s+بأس",
    r"ليس\s+ب[هه]ا?\s+بأس",
    r"مقبول[ةه]?",
    r"لين\s+الحديث",
    r"فيه\s+لين",
    r"لين",
    r"مستور[ةه]?",
    r"مجهول[ةه]?",
    r"لا\s+يعرف\s+حال[هه]ا?",
    r"لا\s+يعرف",
    r"لا\s+تعرف",
    r"لا\s+أعرف",
    r"ضعيف[ةه]?",
    r"ضعفه\s+\S+",
    r"ضعفوه",
    r"فيه\s+ضعف",
    r"ليس\s+بالقوي",
    r"ليس\s+بقوي",
    r"متروك[ةه]?",
    r"واهي\s+الحديث",
    r"واه",
    r"ساقط",
    r"هالك",
    r"ذاهب\s+الحديث",
    r"منكر\s+الحديث",
    r"كذاب",
    r"وضاع",
    r"متهم",
    r"متقن",
    r"ثبت",
    r"مستقيم\s+الحديث",
    r"صالح\s+الحديث",
    r"مقارب\s+الحديث",
    r"مضطرب\s+الحديث",
    r"سي[ئء]\s+الحفظ",
    r"حافظ\s+له\s+أوهام",
    r"سماعه\s+\S+\s+صحيح",
    r"محدث\s+مكثر",
    r"تكلموا\s+فيه",
    r"تكلم\s+فيه",
    r"يرسل\s+كثير",
    r"مخضرم[ةه]?",
    r"وثقه\s+\S+",
    r"ذكره\s+(?:ابن|بن)\s+حبان\s+في\s+الثقات",
    r"خادم\s+رسول\s+الله",
    r"مولى\s+(?:النبي|رسول\s+الله)",
    r"بدري",
    r"مقل",
    r"لم\s+يسم",
    r"لم\s+أقف\s+على",
]
_GRADING_ANCHOR_RE = re.compile(r"(?<!\S)(" + "|".join(_GRADING_ANCHORS) + r")(?!\S)")

# Tabaka / vefat başlangıcı (lafzın sağ sınırını kesmek için)
_TAIL_CUT_RE = re.compile(
    r"(?:^|\s)("
    r"من\s+(?:الطبقة\s+|كبار\s+|صغار\s+|أوساط\s+|أهل\s+)?"
    r"(?:الثانية\s+عشرة|الحادية\s+عشرة|الأولى|الثانية|الثالثة|الرابعة|الخامسة|السادسة|السابعة|الثامنة|التاسعة|العاشرة)"
    r"|وهو\s+رأس\s+الطبقة"
    r"|رأس\s+الطبقة"
    r"|و?(?:مات|ماتت|توفي|توفيت|قتل|قتلت|استشهد|استشهدت|بقي\s+إلى)\s+"
    r")"
)

# Künye, lakap, nisbe, şehir çıkarıcıları
_KUNYE_RE = re.compile(
    r"(?:يكنى\s+|تكنى\s+|كنيته\s+|كنيتها\s+)?((?:أبو|أبا|أبي|أم)\s+(?:عبد\s+\S+|أبي\s+\S+|\S+))"
)
_LAKAP_RE = re.compile(
    r"(?:يلقب\s+|تلقب\s+|لقبه\s+|لقبها\s+|يعرف\s+ب|المعروف\s+ب)(\S+(?:\s+\S+)?)"
)
_SEHIR_PATTERNS = [
    (r"نزيل\s+(\S+)", 1),
    (r"سكن\s+(\S+)", 1),
    (r"قاضي\s+(\S+)", 1),
    (r"\b(البغدادي|البصري|الكوفي|المدني|المكي|الدمشقي|الحمصي|المصري|الواسطي|النيسابوري|المروزي|الرازي|الأصبهاني|الحراني|العسقلاني|الشامي|اليماني|الخراساني|الطائفي|الجزري|الموصلي|الرقي|الأنطاكي|البلخي|الترمذي|البخاري|القزويني|الجرجاني|الصنعاني|اليمامي|البحراني|الأيلي|الإسكندراني)\b", 1),
]
_SEHIR_NISBE_MAP: dict[str, str] = {
    "البغدادي": "بغداد",
    "البصري": "البصرة",
    "الكوفي": "الكوفة",
    "المدني": "المدينة",
    "المكي": "مكة",
    "الدمشقي": "دمشق",
    "الحمصي": "حمص",
    "المصري": "مصر",
    "الواسطي": "واسط",
    "النيسابوري": "نيسابور",
    "المروزي": "مرو",
    "الرازي": "الري",
    "الأصبهاني": "أصبهان",
    "الحراني": "حران",
    "العسقلاني": "عسقلان",
    "الشامي": "الشام",
    "اليماني": "اليمن",
    "الخراساني": "خراسان",
    "الطائفي": "الطائف",
    "الجزري": "الجزيرة",
    "الموصلي": "الموصل",
    "الرقي": "الرقة",
    "الأنطاكي": "أنطاكية",
    "البلخي": "بلخ",
    "الترمذي": "ترمذ",
    "البخاري": "بخارى",
    "القزويني": "قزوين",
    "الجرجاني": "جرجان",
    "الصنعاني": "صنعاء",
    "اليمامي": "اليمامة",
    "الأيلي": "أيلة",
    "الإسكندراني": "الإسكندرية",
}

# Zabıt/hareke açıklamalarını tam_ad içinden sadeleştirmek için (ör. "بضم النون", "بفتح المعجمة بعدها مهملة")
_ORTHO_WORDS = (
    r"(?:الموحدة|المثناة|المثلثة|المعجمة|المهملة|التحتانية|التحتية|الفوقانية|المكسورة|المفتوحة|المضمومة|الساكنة|المشددة|المخففة|المصغرة"
    r"|الألف|الباء|التاء|الثاء|الجيم|الحاء|الخاء|الدال|الذال|الراء|الزاي|السين|الشين|الصاد|الضاد|الطاء|الظاء|العين|الغين|الفاء|القاف|الكاف|اللام|الميم|النون|الهاء|الواو|الياء|الهمزة"
    r"|أوله|ثانيه|ثالثه|آخره|معجمة|مهملة|موحدة|مثناة|مثلثة|تحتانية|مكسورة|مفتوحة|مضمومة|ساكنة|مشددة|مخففة|مصغرا|مصغرة|مصغر|بعدها|بعده|قبلها|قبله|بينهما|ثم|أو|وحكي|إسكان|واسكان|تشديد|وتشديد|تخفيف|وتخفيف|فتح|وفتح|ضم|وضم|كسر|وكسر|سكون|وسكون|بفتح|وبفتح|بضم|وبضم|بكسر|وبكسر|بسكون|وبسكون|بفتحها|وبفتحها|بكسرها|وبكسرها|بضمها|وبضمها|فتحها|كسرها|ضمها|فيهما|فيها)"
)
_ORTHO_NOTE_RE = re.compile(
    r"\s+(?:بضم|بفتح|بكسر|بسكون|بالتصغير|بالتشديد|بالتخفيف|بالمعجمة|بالمهملة|بالموحدة|بالمثناة|بالمثلثة|بالتحتانية|بالتحتية|بالتثقيل|بتقديم|بالمد|بالقصر|بغير|بموحدتين|بنونين|بلامين|براءين)"
    r"(?:\s+" + _ORTHO_WORDS + r")*"
)

# Nisbe: 'ال...' ile başlayıp 'ي' veya 'ية' ile biten kelimeler (genel unvan/sıfatlar hariç)
_NON_NISBE = {
    "النبي",
    "القاضي",
    "المفتي",
    "المقرئ",
    "الصحابي",
    "الصحابية",
    "التابعي",
    "الوالي",
    "الغازي",
    "الراوي",
    "الماضي",
    "الثاني",
    "الحادي",
    "الذي",
    "التي",
    "الأعرابي",
}


def _extract_kunye(name_part: str) -> str | None:
    # "بن أبي ..." babasının künyesidir; "روى أبو ..." / "عن أبي ..." başka ravinin künyesidir!
    cleaned = re.sub(r"(?:بن|ابن|بنت|عن|روى|روت|عنه|عنها)\s+(?:أبو|أبي|أم)\s+\S+", "", name_part)
    m = _KUNYE_RE.search(cleaned)
    if not m:
        return None
    k = m.group(1).strip()
    if k.startswith("أبا "):
        k = "أبو " + k[4:]
    return k


def _extract_nisbe(name_part: str) -> str | None:
    # Zabıt notlarını temizleyip nisbeleri topla
    cleaned = _ORTHO_NOTE_RE.sub(" ", name_part)
    nisbeler = []
    for tok in cleaned.split():
        if len(tok) >= 4 and tok.startswith("ال") and (tok.endswith("ي") or tok.endswith("ية")):
            if tok not in _NON_NISBE and tok not in nisbeler:
                nisbeler.append(tok)
    return " ".join(nisbeler) if nisbeler else None


def _extract_lakap(name_part: str) -> str | None:
    m = _LAKAP_RE.search(name_part)
    if not m:
        return None
    return m.group(1).strip().rstrip("،.")


def _extract_sehir(name_part: str) -> str | None:
    for pat, grp in _SEHIR_PATTERNS:
        m = re.search(pat, name_part)
        if m:
            val = m.group(grp).strip()
            return _SEHIR_NISBE_MAP.get(val, val)
    return None


def _clean_tam_ad(name_part: str) -> str:
    """Ham isim+tanıtım kısmından temiz tam_ad üretir (zabıt şerhleri çıkarılır)."""
    t = _ORTHO_NOTE_RE.sub(" ", name_part)
    # "واسم أبيه ..." / "واسمه ..." / "يكنى ..." / "نزيل ..." / "قاضي ..." gibi ikincil ibareleri buda
    t = re.split(
        r"\s+(?:يكنى|تكنى|كنيته|كنيتها|نزيل|سكن|قاضي|واسم\s+|باسم\s+|ويقال\s+له|وقيل\s+اسمه|مولى\s+|مولاهم|بالموحدة|بالمهملة|بالمعجمة|بالتصغير|بضم\s+|بفتح\s+|بكسر\s+)",
        t,
        maxsplit=1,
    )[0]
    t = re.sub(r"\s+", " ", t).strip(" ،.-:")
    return t if t else name_part.strip()


def parse_takrib_entry(
    raw_text: str,
    cilt: str | None = None,
    sayfa: str | None = None,
) -> dict[str, Any]:
    """Tek bir Takrîb maddesini yapılandırılmış sözlüğe ayrıştırır."""
    cleaned = re.sub(r"\bPageV\d+P\d+\b", "", raw_text)
    cleaned = re.sub(r"\bms\d+\b", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    madde_no: int | None = None
    body = cleaned
    m_no = re.match(r"^([\d٠-٩]+)\s+(.+)$", body)
    if m_no:
        madde_no = int(arabic_indic_to_ascii(m_no.group(1)))
        body = m_no.group(2).strip()

    body_no_rumuz, rumuz = parse_rumuz(body)
    tabaka = parse_tabaka(body_no_rumuz)
    vefat, vefat_ham, vefat_ifade = parse_vefat_detail(body_no_rumuz, tabaka=tabaka)

    # İsim ve lafz sınırını bul
    # Önce tabaka/vefat başlangıcından önceki bölgeyi belirle
    tail_m = _TAIL_CUT_RE.search(body_no_rumuz)
    pre_tail = body_no_rumuz[: tail_m.start()].strip() if tail_m else body_no_rumuz

    anchor_m = _GRADING_ANCHOR_RE.search(pre_tail)
    # Bazı kayıtlarda hüküm tabakadan sonra gelebilir (örn. "من الثانية وقد ذكر في الصحابة" veya "من الثالثة لا يعرف")
    if not anchor_m and tail_m:
        post_tail = body_no_rumuz[tail_m.start() :]
        post_anchor = _GRADING_ANCHOR_RE.search(post_tail)
        if post_anchor:
            name_part = pre_tail
            # lafz: post_anchor'dan vefat/sonraki tabakaya kadar
            lafz_cand = post_tail[post_anchor.start() :]
            cut2 = re.search(r"\s+(?:مات|ماتت|توفي|توفيت|قتل|استشهد)\s+", lafz_cand)
            lafz = (lafz_cand[: cut2.start()] if cut2 else lafz_cand).strip(" ،.")
        else:
            name_part = pre_tail
            lafz = None
    elif anchor_m:
        # Eğer çapa en başta (0. karakter) ise (örn. "أبو بكر ... صحابي" değil, isim yok) dikkat
        if anchor_m.start() == 0:
            name_part = pre_tail
            lafz = None
        else:
            name_part = pre_tail[: anchor_m.start()].strip(" ،.")
            lafz = pre_tail[anchor_m.start() :].strip(" ،.")
    else:
        name_part = pre_tail
        lafz = None

    tam_ad = _clean_tam_ad(name_part)
    kunye = _extract_kunye(name_part)
    nisbe = _extract_nisbe(name_part)
    lakap = _extract_lakap(name_part)
    sehir = _extract_sehir(name_part)

    # Ayrıştırma başarısı: tam_ad dolu ve en azından (lafz veya tabaka veya vefat) çıkarılmış olmalı
    parsed_ok = bool(tam_ad and (lafz is not None or tabaka is not None or vefat is not None))

    return {
        "madde_no": madde_no,
        "tam_ad": tam_ad,
        "kunye": kunye,
        "nisbe": nisbe,
        "lakap": lakap,
        "sehir": sehir,
        "lafz": lafz,
        "tabaka": tabaka,
        "vefat": vefat,
        "vefat_ham": vefat_ham,
        "vefat_ifade": vefat_ifade,
        "rumuz": rumuz,
        "cilt": cilt,
        "sayfa": sayfa,
        "ham_metin": cleaned,
        "parsed_ok": parsed_ok,
    }


_INCOMPLETE_END_RE = re.compile(r"(?:وكذبه|كذبه|وقال|قال|ضعفه|وثقه|تركه|اتهمه|وذكره)$")
_PREV_TABAKA_REF_RE = re.compile(
    r"(?:من\s+هذه\s+الطبقه|من\s+طبقته|في\s+طبقه\s+الذي\s+قبله|من\s+طبقه\s+الذي\s+قبله|من\s+الطبقه\s+المذكوره)"
)


def parse_takrib_file(path: str | Path = DEFAULT_TAKRIB_PATH) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """OpenITI Takrîb mARkdown dosyasındaki tüm numaralı maddeleri ayrıştırır.

    Döndürür: (tum_maddeler, ayristirilamayanlar)
    """
    p = Path(path)
    raw_entries: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    cilt: str | None = "1"
    sayfa: str | None = None

    with p.open(encoding="utf-8") as f:
        for line in f:
            pms = re.findall(r"PageV(\d+)P(\d+)", line)
            if line.startswith(("### $ ", "### $$ ", "### $DIC_NIS$ ")):
                if cur is not None:
                    raw_entries.append(cur)
                body = re.sub(r"^### \$(?:\$|DIC_NIS\$)?\s+", "", line).strip()
                cur = {"lines": [body], "cilt": cilt, "sayfa": sayfa}
                if pms:
                    cilt, sayfa = str(int(pms[-1][0])), str(int(pms[-1][1]))
                    if cur["sayfa"] is None:
                        cur["cilt"], cur["sayfa"] = cilt, sayfa
            elif line.startswith("~~") and cur is not None:
                cur["lines"].append(line[2:].strip())
                if pms:
                    cilt, sayfa = str(int(pms[-1][0])), str(int(pms[-1][1]))
            elif (
                line.startswith("### $$$ ")
                and cur is not None
                and _INCOMPLETE_END_RE.search(cur["lines"][-1].strip())
                and line[8:].strip().startswith(("بن ", "ابن "))
            ):
                # OpenITI otomatik etiketleme hatası (#4493: "... وكذبه" + "### $$$ بن معين ...")
                cur["lines"].append(line[8:].strip())
                if pms:
                    cilt, sayfa = str(int(pms[-1][0])), str(int(pms[-1][1]))
            else:
                if line.startswith("### ") and cur is not None:
                    raw_entries.append(cur)
                    cur = None
                if pms:
                    cilt, sayfa = str(int(pms[-1][0])), str(int(pms[-1][1]))
    if cur is not None:
        raw_entries.append(cur)

    all_parsed: list[dict[str, Any]] = []
    unparsed: list[dict[str, Any]] = []
    prev_tabaka: int | None = None
    for re_item in raw_entries:
        rec = parse_takrib_entry(" ".join(re_item["lines"]), cilt=re_item["cilt"], sayfa=re_item["sayfa"])
        # "من هذه الطبقة" / "في طبقة الذي قبله" gibi bir önceki maddeye atıfları çöz (#5715 vb.)
        if rec["tabaka"] is None and prev_tabaka is not None:
            if _PREV_TABAKA_REF_RE.search(normalize(rec["ham_metin"])):
                rec["tabaka"] = prev_tabaka
                body = re.sub(r"^[\d٠-٩]+\s+", "", rec["ham_metin"])
                body_no_rumuz, _ = parse_rumuz(body)
                vefat, vefat_ham, vefat_ifade = parse_vefat_detail(body_no_rumuz, tabaka=prev_tabaka)
                rec["vefat"] = vefat
                rec["vefat_ham"] = vefat_ham
                rec["vefat_ifade"] = vefat_ifade
                rec["parsed_ok"] = bool(
                    rec["tam_ad"]
                    and (rec["lafz"] is not None or rec["tabaka"] is not None or rec["vefat"] is not None)
                )
        if rec["tabaka"] is not None:
            prev_tabaka = rec["tabaka"]
        all_parsed.append(rec)
        if not rec["parsed_ok"]:
            unparsed.append(rec)

    return all_parsed, unparsed


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_TAKRIB_PATH
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    entries, unparsed = parse_takrib_file(src)
    has_lafz = sum(1 for e in entries if e["lafz"])
    has_tab = sum(1 for e in entries if e["tabaka"] is not None)
    has_vefat = sum(1 for e in entries if e["vefat"] is not None)
    has_kunye = sum(1 for e in entries if e["kunye"])
    has_nisbe = sum(1 for e in entries if e["nisbe"])
    print(
        f"Toplam: {len(entries)} | Ayrıştırılan: {len(entries) - len(unparsed)} "
        f"| Ayrıştırılamayan: {len(unparsed)} | lafz: {has_lafz} | tabaka: {has_tab} "
        f"| vefat: {has_vefat} | kunye: {has_kunye} | nisbe: {has_nisbe}"
    )
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        print(f"Yazıldı: {out}")


if __name__ == "__main__":
    main()
