"""Arapça normalizasyon. ORTAK SÖZLEŞME — tüm katmanlar (ETL, eşleme, arama) bunu kullanır.

Plan: hareke ve tatvil temizliği, أ إ آ → ا, ى → ي, ة → ه. Orijinal metin ayrı saklanır.
Ek (entegrasyon): yön işaretleri (RLM/LRM/ALM) ve sıfır genişlikli karakterler temizlenir.
Hemze (ئ ؤ ء) BİLEREK katlanmaz: ETL ve derece kodundaki normalize sabitler buna dayanır.
"""
from __future__ import annotations

import re
import unicodedata

# Harekeler, tenvin, şedde, sükûn, hançer elif, Kur'an işaretleri
_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")
_TATWEEL = "ـ"
_ALEF_VARIANTS = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه",
    "\u200e": None, "\u200f": None, "\u061c": None, "\u200b": None, "\u200c": None, "\u200d": None, "\ufeff": None,
})
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")


def strip_diacritics(text: str) -> str:
    return _DIACRITICS.sub("", text).replace(_TATWEEL, "")


def normalize(text: str | None) -> str:
    """Arama/indeksleme için normalize metin. Noktalama korunur, boşluk sadeleşir."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = strip_diacritics(t).translate(_ALEF_VARIANTS)
    return _WS.sub(" ", t).strip()


def normalize_name(name: str | None) -> str:
    """Ravi ismi eşleme anahtarı: normalize + noktalama silinir."""
    t = normalize(name)
    t = _PUNCT.sub(" ", t)
    return _WS.sub(" ", t).strip()


# Tur 7: Türkçe meal araması. Büyük/küçük harf ve Türkçe harf farkları katlanır
# (ı/i, ş/s, ğ/g, ç/c, ö/o, ü/u, â/a, î/i, û/u), kesme işareti ve noktalama silinir.
_LATIN_FOLD = str.maketrans({
    "ı": "i", "ş": "s", "ğ": "g", "ç": "c", "ö": "o", "ü": "u", "â": "a", "î": "i", "û": "u",
})


def normalize_latin(text: str | None) -> str:
    """Latin harfli (Türkçe) metin için arama anahtarı."""
    if not text:
        return ""
    t = text.replace("İ", "i").replace("I", "ı").lower().translate(_LATIN_FOLD)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"['’‘`]", "", t)  # Allah'ın -> allahin
    t = _PUNCT.sub(" ", t)
    return _WS.sub(" ", t).strip()


_ARAP_YAZISI = re.compile(r"[\u0600-\u06FF]")
_FARSCA = str.maketrans({"ی": "ي", "ک": "ك", "ۀ": "ه", "ە": "ه", "ہ": "ه", "ھ": "ه", "ے": "ي"})


def normalize_meal(text: str | None) -> str:
    """Her dilden meal/çeviri/tefsir için arama anahtarı; karışık yazılı metinde (Türkçe + Arapça alıntı) de
    çalışır: önce Arapça normalizasyonu (hareke, elif, sunum biçimleri; Farsça ی/ک katlanır), ardından
    Latin/Kiril katlaması (küçük harf, aksan, Türkçe harfler, kesme ve noktalama)."""
    if not text:
        return ""
    t = text
    if _ARAP_YAZISI.search(t) or any("\ufb50" <= c <= "\ufeff" for c in t):
        t = normalize(t).translate(_FARSCA)
    return normalize_latin(t)
