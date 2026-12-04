"""Hadis tam metnini isnad + metin (matn) olarak ayıran kural seti.

İlkeler (AGENTS.md):
- Bölme orijinal (harekeli) metin üzerinde yapılır; diacritics/harekeler korunur.
- Tüm arama/eşleme `hadis_mcp.normalize` üzerinden yapılır (kendi normalizasyonumuz yok).
- Ayrılamayan kayıtlarda `isnad_ham=None`, `metin_ham=tam_ham` döndürülür.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from hadis_mcp.normalize import normalize, normalize_name

# Open Hadith Data mushakkala dosyalarındaki yönlendirme işaretlerini temizlemek için
_BIDI_MARKS = re.compile(r"[\u200e\u200f\u061c\u202a-\u202e]")
_WS = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"\S+")

# Bir ravi halkası + niteleyiciler (künye, nisbe, lafız notu, birden çok hoca) için azami pencere
MAX_NARRATOR_SPAN = 32

# Güçlü rivayet sîgaları (tek kelime, normalize_name çıktısı)
STRONG_SIGHAS: frozenset[str] = frozenset({
    # tahdîs
    "حدثنا", "حدثني", "حدثناه", "حدثنيه", "حدثه", "حدثها", "حدثهم",
    "حدثتنا", "حدثتني", "حدثته", "حدثتها", "حدثت", "حدثتكم", "حدث",
    "يحدثنا", "يحدثني", "يحدثه", "يحدث",
    "وحدثنا", "وحدثني", "وحدثناه", "وحدثنيه", "وحدثه", "وحدثتني", "وحدثت",
    "فحدثنا", "فحدثني", "فحدثه", "فحدثتني", "فحدثت", "فحدثته",
    # ihbâr
    "اخبرنا", "اخبرني", "اخبرناه", "اخبرنيه", "اخبره", "اخبرها", "اخبرهم",
    "اخبرتنا", "اخبرتني", "اخبرته", "اخبرتها", "اخبروني", "اخبر",
    "يخبرنا", "يخبرني", "يخبره", "يخبر",
    "واخبرنا", "واخبرني", "واخبره", "واخبرتنا", "واخبرتني",
    "فاخبرنا", "فاخبرني", "فاخبره", "فاخبرتني", "فاخبرته",
    # inbâ
    "انبانا", "انباني", "انباه", "انبئنا", "انبئني", "نبانا", "نباني",
    "وانبانا", "وانباني", "فانبانا", "فانباني",
    # semâ'
    "سمعت", "سمع", "سمعنا", "سمعا", "سمعوا", "سمعته", "سمعتها", "سمعه",
    "سمعتهم", "يسمع", "وسمعت", "وسمع", "فسمعت",
    # diğer edâ lafızları
    "ناولني", "ناولنا", "ذاكرني",
})

# İki kelimelik güçlü sîgalar (normalize_name çıktısı)
TWO_WORD_SIGHAS: frozenset[tuple[str, str]] = frozenset({
    ("قرات", "علي"),
    ("قرا", "علي"),
    ("قرئ", "علي"),
    ("وقرات", "علي"),
    ("كتب", "الي"),
    ("كتب", "الينا"),
    ("وكتب", "الي"),
    ("حدث", "عن"),
    ("يروي", "عن"),
    ("روي", "عن"),
})

# Başlangıçta isnad açabilecek güçlü sîgalar
OPENING_SIGHAS: frozenset[str] = STRONG_SIGHAS | frozenset({"عن", "وعن"})

# Metin geçiş / söz aktarım fiilleri
SPEECH_VERBS: frozenset[str] = frozenset({
    "قال", "قالت", "قالا", "قالوا", "يقول", "يقولا", "تقول", "يقولون",
    "فقال", "فقالت", "وقال", "وقالت", "وقالا", "وقالوا",
    "يحدث", "تحدث",
})

# Ravi adının parçası/niteleyicisi olup "رسول الله / النبي" öncesinde geldiğinde
# bunun metin geçişi değil ravi sıfatı olduğunu gösteren kelimeler
PROPHET_APPOSITIVE_PREFIXES: frozenset[str] = frozenset({
    "صاحب", "صاحبه", "اصحاب", "زوج", "ازواج", "امراه", "خادم", "مولي",
    "مولاه", "عم", "ابن", "بنت", "ابنه", "ام", "اخت", "اخو", "كاتب",
    "حاجب", "مؤذن", "غلام", "جاريه", "منبر", "مسجد", "بيت", "دار",
    "صهر", "ختن", "حواري", "ربيبه", "ربيب", "حاضنه", "مرضعه", "خاله",
    "عمه", "ابن عم", "شاعر", "صاحبي",
})

# Metin içinde geçen genel isimler (قَالَ قَالَ <genel isim> durumunu sahabi halkası sanmamak için)
GENERIC_MATN_SUBJECTS: frozenset[str] = frozenset({
    "رجل", "اعرابي", "امراه", "يهودي", "نصراني", "قائل", "ناس", "الناس",
    "بعضهم", "قوم", "غلام", "جاريه", "شاب", "شيخ", "الملك", "الله", "ربنا",
    "جبريل", "موسي", "عيسي", "ابراهيم", "آدم", "نوح", "الشيطان", "ابليس",
    "المنافقون", "قريش", "اليهود", "المشركون", "احدهم", "احدكم", "سائل",
    "مناد", "صاحب", "اصحابه",
})

# Teraddî / rahmet kalıpları
TARADDI_3: frozenset[tuple[str, str, str]] = frozenset({
    ("رضي", "الله", "عنه"),
    ("رضي", "الله", "عنها"),
    ("رضي", "الله", "عنهما"),
    ("رضي", "الله", "عنهم"),
    ("رضي", "الله", "عنهن"),
})
TARADDI_2: frozenset[tuple[str, str]] = frozenset({
    ("رحمه", "الله"),
    ("رحمهم", "الله"),
    ("عليه", "السلام"),
    ("عليها", "السلام"),
    ("عليهما", "السلام"),
    ("عليهم", "السلام"),
})

# "أَنَّ <ravi> <edâ fiili>" kalıbındaki sîgalar (3. şahıs nakil fiilleri; 'سمعت' 1. şahıstır)
AN_REPORT_VERBS: frozenset[str] = frozenset({
    "اخبره", "اخبرها", "اخبرهم", "اخبرته", "اخبرتها", "اخبرني", "اخبرنا",
    "حدثه", "حدثها", "حدثهم", "حدثته", "حدثتها", "حدثني", "حدثنا",
    "سمع", "سمعه", "سمعها", "سمعته", "سمعتها",
    "انباه", "انباته",
})

# Ravi adından sonra قَالَ olmadan doğrudan metni başlatan anlatım/olay fiilleri ve zarfları
# (ör. "عَنْ رَافِعِ بْنِ خَدِيجٍ قُلْتُ ...", "عَنْ عَائِشَةَ كَانَ النَّبِيُّ ...", "سَمِعْتُ ابْنَ عَبَّاسٍ سُئِلَ عَنْ ...")
# Not: 'صلي' burada yok çünkü 'صلي الله عليه وسلم' salavatı ile çakışır; ayrıca kontrol edilir.
DIRECT_MATN_STARTERS: frozenset[str] = frozenset({
    "قلت", "قلنا", "شهدت", "شهدنا", "كنت", "كنا", "رايت", "راينا", "راي",
    "سالت", "سالنا", "سالته", "اتيت", "اتينا", "جئت", "دخلت", "خرجت",
    "صليت", "صمنا", "غزوت", "غزونا", "حججت", "حججنا", "بايعت", "بايعنا",
    "انزلت", "نزلت", "انزل", "نزل", "لما", "بينا", "بينما",
    "كان", "كانت", "كانوا", "سئل", "يسال", "تسال",
    "نهي", "نهينا", "نهيت", "ينهي", "ننهي",
    "دخل", "خرج", "جاء", "جاءت", "امرنا", "امرت", "خطب",
    "بعث", "توضا", "توفي", "فرض", "لعن", "ارسل", "قدم",
})

# "قَالَ سَمِعْتُ ..." gibi değil, doğrudan metni açan fiiller (أَنَّ رَسُولَ اللَّهِ ﷺ <fiil>)
PROPHETIC_SPEECH_AFTER_SAW: frozenset[str] = frozenset({
    "قال", "يقول", "يقولا", "فقال", "قالت",
})

# Mütâbaat bloğu açabilecek musannif-düzeyi tahdîs/ihbâr sîgaları
MUTABAAT_OPEN_VERBS: frozenset[str] = frozenset({
    "حدثنا", "حدثني", "حدثناه", "حدثنيه", "حدثناهم",
    "اخبرنا", "اخبرني", "اخبرناه", "اخبرنيه",
})
MUTABAAT_WAW_OPEN_VERBS: frozenset[str] = frozenset({"و" + v for v in MUTABAAT_OPEN_VERBS})

# Mütâbaat açılışından hemen önce geldiğinde bunun metin içi söz olduğunu gösteren edatlar
_MUTABAAT_BAD_PREV: frozenset[str] = frozenset({
    "ما", "لم", "لا", "لن", "قد", "لقد",
    "ان", "انه", "انها", "اني", "فانه", "فانها",
    "الذي", "التي", "الذين", "اذ", "اذا", "حين", "لما",
    "بما", "كما", "حتي", "او", "ام", "بل", "لكن",
    "هل", "كيف", "متي", "اين", "فيه", "فيها",
})

# Mütâbaat açılış fiilinden hemen sonra geldiğinde bunun ravi adı değil metin sözü olduğunu gösteren kelimeler
# NOT: 'علي' burada OLMAMALI çünkü 'عَلِيٌّ' (ravi adı) ve 'عَلَى' aynı normalize forma düşer!
_MUTABAAT_BAD_NEXT: frozenset[str] = frozenset({
    "عن", "به", "بها", "بهذا", "بذلك", "احد", "رسول", "النبي", "نبي", "الله",
    "شيء", "ان", "انه", "انها", "الناس", "رجل", "امراه", "بعض",
    "كيف", "متي", "اين", "هل", "ما", "من", "في", "الي",
    "انك", "انهم", "بما", "بحديث", "ذلك",
})

# Mütâbaat isnadının bitip not/lafız farkı kısmının (not_ham) başladığını gösteren tek kelimelik kalıplar
_MUTABAAT_NOTE_SINGLE: frozenset[str] = frozenset({
    "بمثله", "بنحوه", "نحوه", "مثله", "بمعناه",
    "باسناده", "باسنادهم", "وباسناده",
    "وزاد", "وزادني", "وزادوا", "وساق", "واقتص",
    "فذكر", "بحديثه", "بحديثهم", "سواء",
})


@dataclass(frozen=True)
class MutabaatBlock:
    ham: str
    isnad_ham: str
    not_ham: str | None
    rule: str = ""


@dataclass(frozen=True)
class SplitResult:
    isnad_ham: str | None
    metin_ham: str
    rule: str  # hangi kuralın uygulandığını izlemek için (teşhis/değerlendirme)
    mutabaat: tuple[MutabaatBlock, ...] = ()


def clean_raw_text(text: str) -> str:
    """Ham CSV metnindeki yönlendirme karakterlerini (RLM/LRM) ve fazla boşlukları temizler.

    Orijinal Arapça harflere, harekelere ve noktalama işaretlerine dokunmaz.
    """
    cleaned = _BIDI_MARKS.sub(" ", text)
    return _WS.sub(" ", cleaned).strip()


def _match_taraddi(ctoks: list[str], i: int) -> int:
    """i konumunda teraddî / rahmet ifadesi varsa bitiş indeksini, yoksa i'yi döndürür."""
    n = len(ctoks)
    if i + 3 <= n and (ctoks[i], ctoks[i + 1], ctoks[i + 2]) in TARADDI_3:
        return i + 3
    if i + 2 <= n and (ctoks[i], ctoks[i + 1]) in TARADDI_2:
        return i + 2
    return i


def _match_salawat(ctoks: list[str], i: int) -> int:
    """i konumunda 'صلي الله عليه وسلم' vb. varsa bitiş indeksini, yoksa i'yi döndürür."""
    n = len(ctoks)
    if i + 4 <= n and (ctoks[i], ctoks[i + 1], ctoks[i + 2], ctoks[i + 3]) == (
        "صلي", "الله", "عليه", "وسلم"
    ):
        return i + 4
    if i + 5 <= n and (ctoks[i], ctoks[i + 1], ctoks[i + 2], ctoks[i + 3], ctoks[i + 4]) == (
        "صلي", "الله", "عليه", "و", "سلم"
    ):
        return i + 5
    if i + 2 <= n and (ctoks[i], ctoks[i + 1]) == ("عليه", "السلام"):
        return i + 2
    if i + 3 <= n and (ctoks[i], ctoks[i + 1], ctoks[i + 2]) == ("عليه", "الصلاه", "والسلام"):
        return i + 3
    return i


def _match_prophet_phrase(ctoks: list[str], i: int) -> tuple[int, bool]:
    """i konumunda Hz. Peygamber'i anan ifade varsa (bitiş_indeksi, salavat_var_mi) döndürür.

    Eğer i-1 konumunda 'صاحب/زوج/منبر...' gibi bir sıfat/izafet varsa eşleşmez.
    """
    n = len(ctoks)
    if i >= n:
        return i, False
    if i > 0 and ctoks[i - 1] in PROPHET_APPOSITIVE_PREFIXES:
        return i, False

    end = i
    if ctoks[i] in {"النبي", "للنبي", "بالنبي"}:
        end = i + 1
    elif i + 1 < n and (ctoks[i], ctoks[i + 1]) in {
        ("رسول", "الله"),
        ("نبي", "الله"),
        ("ابا", "القاسم"),
        ("ابي", "القاسم"),
        ("ابو", "القاسم"),
    }:
        end = i + 2
    else:
        return i, False

    sal_end = _match_salawat(ctoks, end)
    return sal_end, sal_end > end


def _match_strong_sigha(ctoks: list[str], i: int) -> int:
    """i konumunda güçlü bir tahammül/edâ sîgası varsa bitiş indeksini, yoksa 0 döndürür."""
    n = len(ctoks)
    if i >= n:
        return 0
    j = i
    if ctoks[j] == "و" and j + 1 < n:
        j += 1
    if ctoks[j] in STRONG_SIGHAS:
        return j + 1
    if j + 1 < n and (ctoks[j], ctoks[j + 1]) in TWO_WORD_SIGHAS:
        return j + 2
    return 0


def _match_ref_isnad(ctoks: list[str], i: int) -> int:
    """'وباسناده' / 'وبهذا الاسناد' / 'بمثله' gibi atıf isnad açılışını eşler."""
    n = len(ctoks)
    if i >= n:
        return 0
    j = i + 1 if (ctoks[i] == "و" and i + 1 < n) else i
    if ctoks[j] in {"وباسناده", "باسناده", "وباسنادهما", "باسنادهما"}:
        return j + 1
    if j + 1 < n and ctoks[j] in {"وبهذا", "بهذا"} and ctoks[j + 1] in {"الاسناد", "السند"}:
        return j + 2
    return 0


def _match_raf_phrase(ctoks: list[str], i: int) -> int:
    """'يرفعه' / 'يبلغ به' / 'رفعه الي' / 'يرفع الحديث' gibi ref' kalıplarını eşler."""
    n = len(ctoks)
    if i >= n:
        return 0
    if ctoks[i] in {"يرفعه", "رفعه", "يرويه"}:
        end = i + 1
        if end < n and ctoks[end] in {"الي", "عن"}:
            end += 1
        return end
    if i + 1 < n and (ctoks[i], ctoks[i + 1]) in {
        ("يبلغ", "به"),
        ("بلغ", "به"),
        ("يرفع", "الحديث"),
        ("رفع", "الحديث"),
    }:
        end = i + 2
        if end < n and ctoks[end] == "الي":
            end += 1
        return end
    return 0


def _consume_after_prophet_speech(ctoks: list[str], after_prophet: int) -> int:
    """Hz. Peygamber ifadesinden sonraki isteğe bağlı 'قال / يقول / انه قال' kısmını tüketir."""
    n = len(ctoks)
    k = after_prophet
    if k >= n:
        return k
    if ctoks[k] in PROPHETIC_SPEECH_AFTER_SAW:
        return k + 1
    if k + 1 < n and ctoks[k] == "انه" and ctoks[k + 1] in {"قال", "يقول", "يقولا"}:
        return k + 2
    # "سَمِعْتُ رَسُولَ اللَّهِ ﷺ عَلَى الْمِنْبَرِ يَقُولُ" / "يَخْطُبُ يَقُولُ"
    for offset in range(1, 5):
        if k + offset < n and ctoks[k + offset] in {"يقول", "يقولا", "قال"}:
            # Sadece kısa hal/mekân zarfı varsa (على المنبر / يخطب / يوم كذا)
            mid = ctoks[k : k + offset]
            if any(w in mid for w in {"المنبر", "يخطب", "خطب", "قائما", "جالسا"}):
                return k + offset + 1
            break
    return k


def _check_prophet_termination(ctoks: list[str], i: int) -> tuple[int, str] | None:
    """i konumunda Hz. Peygamber'e ulaşan merfû sınırını kontrol eder.

    Dönüş: (split_idx, rule_name) -> isnad tokens[0..split_idx] (inclusive), metin tokens[split_idx+1..]
    veya None.
    """
    n = len(ctoks)
    if i >= n:
        return None

    # 1) عَنْ النَّبِيِّ ﷺ [قال/يقول] / يَرْفَعُهُ إِلَى النَّبِيِّ ﷺ [قال]
    raf_end = _match_raf_phrase(ctoks, i)
    if raf_end:
        p_end, has_sal = _match_prophet_phrase(ctoks, raf_end)
        if p_end > raf_end and has_sal:
            end = _consume_after_prophet_speech(ctoks, p_end)
            if end < n:
                return end - 1, "prophet_raf"
        # "يَرْفَعُهُ قَالَ <matn>" (Peygamber açıkça anılmadan)
        if raf_end < n and ctoks[raf_end] in {"قال", "يقول"} and raf_end + 1 < n:
            return raf_end, "prophet_raf_implicit"

    if ctoks[i] in {"عن", "وعن"}:
        p_end, has_sal = _match_prophet_phrase(ctoks, i + 1)
        if p_end > i + 1 and (has_sal or ctoks[i + 1] == "النبي"):
            end = _consume_after_prophet_speech(ctoks, p_end)
            if end < n:
                return end - 1, "prophet_an"

    # 2) قَالَ/سَمِعْتُ/حَدَّثَنِي/أَخْبَرَنِي/ذَكَرَ رَسُولُ اللَّهِ ﷺ [قَالَ/يَقُولُ]
    if ctoks[i] in {
        "قال", "قالت", "يقول", "يقولا", "فقال", "وقال",
        "سمعت", "سمع", "سمعنا", "وسمعت",
        "حدثني", "حدثنا", "اخبرني", "اخبرنا",
        "ذكر",
    }:
        p_end, has_sal = _match_prophet_phrase(ctoks, i + 1)
        if p_end > i + 1 and has_sal:
            end = _consume_after_prophet_speech(ctoks, p_end)
            if end < n:
                return end - 1, "prophet_direct_speech"

    # 3) أَنَّ رَسُولَ اللَّهِ ﷺ قَالَ/يَقُولُ  vs  أَنَّ رَسُولَ اللَّهِ ﷺ <eylem fiili>
    if ctoks[i] in {"ان", "بان"}:
        p_end, has_sal = _match_prophet_phrase(ctoks, i + 1)
        if p_end > i + 1 and has_sal:
            if p_end < n and ctoks[p_end] in PROPHETIC_SPEECH_AFTER_SAW and p_end + 1 < n:
                return p_end, "prophet_anna_qala"
            if p_end + 1 < n and ctoks[p_end] == "كان" and ctoks[p_end + 1] in {"يقول", "يقولا"}:
                # "أَنَّ رَسُولَ اللَّهِ ﷺ كَانَ يَقُولُ" — metnin bütünlüğü için أَنَّ öncesinden ayır
                if i > 0:
                    return i - 1, "prophet_anna_action"
            # Eylem fiili (نهى / صلى / دخل / كان ...): أَنَّ öncesinden ayır ki metin tam cümle olsun
            if i > 0:
                return i - 1, "prophet_anna_action"

    # 4) أَنَّهُ سَمِعَ رَسُولَ اللَّهِ ﷺ [يَقُولُ] / أَنَّهَا سَمِعَتْ رَسُولَ اللَّهِ ﷺ
    if i + 1 < n and ctoks[i] in {"انه", "انها", "انهم"} and ctoks[i + 1] in {"سمع", "سمعت", "سمعوا", "قال", "قالت"}:
        sub = _check_prophet_termination(ctoks, i + 1)
        if sub is not None:
            return sub

    return None


def _isnad_continuation_after_speech(ctoks: list[str], i: int) -> int:
    """i konumundaki قَالَ/يَقُولُ/... fiilinin isnad içi devam olup olmadığını kontrol eder.

    Devamsa bir sonraki ravi başlangıcını (indeks), değilse 0 döndürür.
    """
    n = len(ctoks)
    nxt = i + 1
    if nxt >= n:
        return 0

    # قَالَ ح  /  قَالَ و ح
    if ctoks[nxt] == "ح":
        return nxt
    if nxt + 1 < n and ctoks[nxt] == "و" and ctoks[nxt + 1] == "ح":
        return nxt + 1

    # قَالَ حَدَّثَنَا / أَخْبَرَنَا / سَمِعْتُ (Peygamber değilse!)
    sig_end = _match_strong_sigha(ctoks, nxt)
    if sig_end:
        if _check_prophet_termination(ctoks, nxt) is None:
            return sig_end
        return 0

    # قَالَ عَنْ (Peygamber değilse!)
    if ctoks[nxt] in {"عن", "وعن"}:
        if _check_prophet_termination(ctoks, nxt) is None:
            return nxt + 1
        return 0

    # قَالَ وَأَخْبَرَنِي / قَالَ فَحَدَّثَنِي ... zaten _match_strong_sigha'da yakalanır.
    # قَالَ لِي / قَالَ لَنَا <kısa isim> <sîga / عن / ح>
    if ctoks[nxt] in {"لي", "لنا"}:
        for k in range(nxt + 1, min(n, nxt + 8)):
            if ctoks[k] == "ح":
                return k
            se = _match_strong_sigha(ctoks, k)
            if se and _check_prophet_termination(ctoks, k) is None:
                return se
            if ctoks[k] in {"عن", "وعن"} and _check_prophet_termination(ctoks, k) is None:
                return k + 1

    # Müslim ve Buhârî'de lafız/tarik açıklaması:
    # "قَالَ عُثْمَانُ حَدَّثَنَا جَرِيرٌ" / "قَالَ ابْنُ رَافِعٍ حَدَّثَنَا وَقَالَ عَبْدٌ أَخْبَرَنَا"
    # "قَالَ أَبُو عَبْدِ اللَّهِ وَقَالَ لَنَا ..." / "قَالَ يَعْقُوبُ وَقَالَ الْقَعْقَاعُ بْنُ حَكِيمٍ عَنْ ..."
    if (
        ctoks[nxt] not in GENERIC_MATN_SUBJECTS
        and ctoks[nxt] not in DIRECT_MATN_STARTERS
        and ctoks[nxt] not in {"رسول", "النبي", "نبي", "لا", "ما", "لم", "لن", "قد", "لقد", "ان", "اذا", "من", "في", "علي", "يا", "ايها"}
    ):
        for k in range(nxt + 1, min(n, nxt + 6)):
            if ctoks[k] in DIRECT_MATN_STARTERS:
                break
            if ctoks[k] == "ح":
                return k
            se = _match_strong_sigha(ctoks, k)
            if se and _check_prophet_termination(ctoks, k) is None:
                return se
            if ctoks[k] in {"عن", "وعن"} and ctoks[k - 1] not in DIRECT_MATN_STARTERS and _check_prophet_termination(ctoks, k) is None:
                return k + 1
            # "قَالَ أَبُو عَبْدِ اللَّهِ وَقَالَ لَنَا ..."
            if ctoks[k] in {"وقال", "قال"} and k + 1 < n and ctoks[k + 1] in {"لي", "لنا"}:
                return k
            if ctoks[k] in {"قال", "قالت"} and k + 1 < n and _match_strong_sigha(ctoks, k + 1):
                return k

    return 0


def _find_opening(ctoks: list[str]) -> tuple[int, int, str]:
    """Metnin başında geçerli bir isnad açılışı arar.

    Dönüş: (isnad_start_tok, first_narrator_pos, mode)
    mode == '' ise isnad yok.
    """
    n = len(ctoks)
    if n < 3:
        return 0, 0, ""

    start = 0
    # Buhârî'deki 40 kayıtta metin başında kalan artık "بَاب حَدَّثَنَا ..." öneki
    if ctoks[0] == "باب" and _match_strong_sigha(ctoks, 1):
        start = 1

    # 1) Atıf isnad: "وَبِإِسْنَادِهِ" / "وَبِهَذَا الْإِسْنَادِ"
    ref_end = _match_ref_isnad(ctoks, start)
    if ref_end:
        return start, ref_end, "ref"

    # 2) Güçlü sîga veya "عَنْ / وَعَنْ" ile açılış
    sig_end = _match_strong_sigha(ctoks, start)
    if sig_end:
        return start, sig_end, "standard"

    j = start + 1 if (ctoks[start] == "و" and start + 1 < n) else start
    if j < n and ctoks[j] in {"عن", "وعن"}:
        return start, j + 1, "standard"

    # 3) Muallak / devam açılışı: "قَالَ / وَقَالَ / قَالَتْ / قَالَا / و قَالَ"
    if j < n and ctoks[j] in {"قال", "وقال", "قالت", "وقالت", "قالا", "وقالا"}:
        # "قَالَ أَبُو عَبْدِ اللَّهِ ..." veya "قَالَ الزُّهْرِيُّ فَأَخْبَرَنِي ..." veya "وَقَالَ لَنَا ..."
        cont = _isnad_continuation_after_speech(ctoks, j)
        if cont:
            return start, cont, "muallaq_chain"
        # "قَالَا وَقَالَ أَبُو هُرَيْرَةَ رَضِيَ اللَّهُ عَنْهُ ..." / "قَالَتْ زَيْنَبُ سَمِعْتُ ..."
        # İlk 10 kelimede güçlü sîga, عن, رضي الله عنه veya صلي الله عليه وسلم var mı?
        # (Buhârî #124 gibi önce tam metin sonra 'حدثنا' gelen kayıtları ayıklamak için
        # sadece ravi adı uzunluğundaki ilk 7 kelimede kontrol et)
        for k in range(j + 1, min(n, j + 8)):
            if _match_strong_sigha(ctoks, k) or ctoks[k] in {"عن", "وعن"}:
                return start, j + 1, "muallaq_chain"
            if _match_taraddi(ctoks, k) > k:
                return start, j + 1, "muallaq_short"
            p_end, has_sal = _match_prophet_phrase(ctoks, k)
            if p_end > k and has_sal:
                return start, j + 1, "muallaq_short"

    return 0, 0, ""


def _tahwil_after(ctoks: list[str], split_tok: int) -> int:
    """Aday kesme noktasından hemen sonra tahvîl ('ح' veya 'و ح') geliyorsa yeni pos döndürür."""
    n = len(ctoks)
    nxt = split_tok + 1
    if nxt < n and ctoks[nxt] == "ح":
        after_h = nxt + 1
        sig = _match_strong_sigha(ctoks, after_h)
        return sig if sig else after_h
    if nxt + 1 < n and ctoks[nxt] == "و" and ctoks[nxt + 1] == "ح":
        after_h = nxt + 2
        sig = _match_strong_sigha(ctoks, after_h)
        return sig if sig else after_h
    return 0


def _match_mutabaat_note_start(ctoks: list[str], j: int) -> bool:
    """j konumunda mütâbaat isnadını sonlandıran not/atıf ifadesi ('بمثله', 'بهذا الإسناد', 'غير أنه' vb.) var mı?"""
    n = len(ctoks)
    if j >= n:
        return False
    w = ctoks[j]
    if w in _MUTABAAT_NOTE_SINGLE:
        return True
    if j + 1 < n and w in {"بهذا", "بهذه", "وبهذا"} and ctoks[j + 1] in {"الاسناد", "السند"}:
        return True
    if j + 2 < n and w == "في" and ctoks[j + 1] == "هذا" and ctoks[j + 2] in {"الاسناد", "السند"}:
        return True
    if j + 1 < n and w in {"بمثل", "بنحو", "نحو", "مثل", "بمعني"} and ctoks[j + 1] in {
        "ذلك", "هذا", "حديث", "حديثه", "حديثهم", "ما", "الاسناد", "اسناده",
    }:
        return True
    if j + 1 < n and w in {"غير", "الا"} and ctoks[j + 1] in {"انه", "انها", "ان", "انهم"}:
        return True
    if j + 1 < n and w == "ولم" and ctoks[j + 1] in {"يذكر", "يقل", "يذكرا", "يذكروا"}:
        return True
    if j + 1 < n and w == "ثم" and ctoks[j + 1] in {"ذكر", "ساق", "قال"}:
        return True
    if j + 1 < n and w in {"في", "وفي"} and ctoks[j + 1] in {"حديث", "حديثه", "روايه", "روايته"}:
        return True
    if j + 1 < n and w == "باسناد" and ctoks[j + 1] not in {"عن"}:
        return True
    return False


def _match_mutabaat_opener(ctoks: list[str], i: int) -> tuple[int, bool, bool] | None:
    """i konumunda potansiyel bir mütâbaat açılış sîgası varsa (after_verb_idx, has_waw, has_hu) döndürür."""
    n = len(ctoks)
    if i < 2 or i >= n:
        return None
    if ctoks[i - 1] in _MUTABAAT_BAD_PREV:
        return None
    # Nidâ ('يا بلال حدثني ...') -> metin içi emir kipi
    if i >= 2 and ctoks[i - 2] in {"يا", "ايا"}:
        return None
    if i >= 3 and ctoks[i - 3] in {"يا", "ايا"} and ctoks[i - 2] in {"ابا", "ابن", "عبد", "ام"}:
        return None

    if ctoks[i] == "و" and i + 1 < n and ctoks[i + 1] in MUTABAAT_OPEN_VERBS:
        v = ctoks[i + 1]
        return i + 2, True, v.endswith("ه")
    if ctoks[i] in MUTABAAT_WAW_OPEN_VERBS:
        v = ctoks[i][1:]
        return i + 1, True, v.endswith("ه")
    if ctoks[i] in MUTABAAT_OPEN_VERBS:
        v = ctoks[i]
        return i + 1, False, v.endswith("ه")
    return None


def _is_valid_mutabaat_start(ctoks: list[str], i: int) -> bool:
    """i konumunun metin içi diyalog değil, gerçek bir mütâbaat bloğu başlangıcı olduğunu doğrular."""
    op = _match_mutabaat_opener(ctoks, i)
    if op is None:
        return False
    after_op, has_waw, has_hu = op
    n = len(ctoks)
    if after_op >= n or ctoks[after_op] in _MUTABAAT_BAD_NEXT:
        return False

    # Çıplak fiil (و ve -ه yok): hemen öncesinde diyalog girişi var mı?
    dialogue_prev = False
    if not has_waw and not has_hu:
        for back in range(1, min(4, i + 1)):
            if ctoks[i - back] in {"فقال", "فقالت", "فقلت", "قلت", "قال"}:
                dialogue_prev = True
                break

    # Açılıştan sonraki 18 tokenda gerçek zincir kanıtı ara
    # (Not: 'سمعت' tek başına 'فإني سمعت دف نعليك' gibi metin cümlelerinde geçebildiği için
    # yalnızca tahdîs/ihbâr/inbâ sîgalarını ikinci güçlü halka say.)
    tahdis_second = False
    has_an = False
    has_tahvil = False
    has_note_cue = False

    for k in range(after_op + 1, min(n, after_op + 18)):
        if _match_mutabaat_note_start(ctoks, k):
            has_note_cue = True
            break
        if ctoks[k] == "ح" and k + 1 < n:
            has_tahvil = True
            break
        if ctoks[k] in MUTABAAT_OPEN_VERBS or ctoks[k] in MUTABAAT_WAW_OPEN_VERBS or ctoks[k] in {
            "انبانا", "انباني", "نبانا", "نباني", "حدثتنا", "حدثتني", "اخبرتنا", "اخبرتني",
        }:
            if _check_prophet_termination(ctoks, k) is None:
                tahdis_second = True
                break
        if ctoks[k] == "و" and k + 1 < n and ctoks[k + 1] in MUTABAAT_OPEN_VERBS:
            if _check_prophet_termination(ctoks, k + 1) is None:
                tahdis_second = True
                break
        if ctoks[k] in {"عن", "وعن"} and _check_prophet_termination(ctoks, k) is None:
            has_an = True

    if not has_note_cue:
        for k in range(after_op + 1, min(n, after_op + 45)):
            if _match_mutabaat_note_start(ctoks, k):
                has_note_cue = True
                break

    if has_hu:
        return tahdis_second or has_tahvil or has_an or has_note_cue
    if has_waw:
        return tahdis_second or has_tahvil or has_note_cue or has_an
    if dialogue_prev:
        # Diyalog sonrası çıplak fiil: yalnızca gerçek çok halkalı tahdîs zinciri veya açık mütâbaat notu varsa kabul
        return tahdis_second or has_tahvil or has_note_cue
    return tahdis_second or has_tahvil or has_note_cue


def _walk_mutabaat_isnad_end(
    ctoks: list[str],
    ntoks: list[str],
    start_tok: int,
    pos: int,
) -> tuple[int, str]:
    """Bir mütâbaat bloğunun isnad bitiş token indeksini (inclusive) ve kural adını bulur."""
    n = len(ctoks)
    has_narrator_link = False
    just_finished_report = False

    while pos < n:
        limit = min(n, pos + MAX_NARRATOR_SPAN)
        advanced = False
        j = pos

        while j < limit:
            w = ctoks[j]
            at_or_after_narrator = (j > pos) or just_finished_report

            # 0) Tahvîl ("ح") — aynı mütâbaat bloğu içinde yeni tarik
            if w == "ح":
                has_narrator_link = True
                just_finished_report = False
                nxt = j + 1
                sig_end = _match_strong_sigha(ctoks, nxt)
                pos = sig_end if sig_end else nxt
                advanced = True
                break

            # 0b) Mütâbaat notu / atıf başlangıcı ('بهذا الإسناد', 'بمثله', 'بنحوه', 'غير أنه', 'وزاد' ...)
            if at_or_after_narrator and _match_mutabaat_note_start(ctoks, j):
                return j - 1, "mutabaat_note"

            # 1) Sıfat/izafet içi Hz. Peygamber zikri
            if w in PROPHET_APPOSITIVE_PREFIXES and j + 1 < n:
                if ctoks[j + 1] == "النبي":
                    j = _match_salawat(ctoks, j + 2)
                    continue
                if j + 2 < n and (ctoks[j + 1], ctoks[j + 2]) in {("رسول", "الله"), ("نبي", "الله")}:
                    j = _match_salawat(ctoks, j + 3)
                    continue

            # 2) Kur'an ayeti başlangıcı
            if ntoks[j].startswith("{") and at_or_after_narrator:
                return j - 1, "mutabaat_quran"

            # 3) Teraddî (رضي الله عنه ...)
            t_end = _match_taraddi(ctoks, j)
            if t_end > j:
                if t_end >= n:
                    return t_end - 1, "mutabaat_taraddi_eof"
                th = _tahwil_after(ctoks, t_end - 1)
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                if _match_mutabaat_note_start(ctoks, t_end):
                    return t_end - 1, "mutabaat_taraddi_note"
                peek = t_end
                if peek < n and (
                    ctoks[peek] in SPEECH_VERBS
                    or ctoks[peek] in {"عن", "وعن", "ح", "ان", "انه", "انها", "انهم", "بان", "يعني", "يعنون", "هو", "روايه"}
                    or _match_strong_sigha(ctoks, peek)
                    or _match_raf_phrase(ctoks, peek)
                ):
                    j = peek
                    continue
                return t_end - 1, "mutabaat_taraddi"

            # 4) Hz. Peygamber sınırı (EOF dahil!)
            pt = _check_prophet_termination(ctoks, j)
            if pt is not None:
                th = _tahwil_after(ctoks, pt[0])
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                return pt[0], f"mutabaat_{pt[1]}"
            # Metin sonuna kadar giden 'عن النبي ﷺ' (sonrasında not yoksa)
            if w in {"عن", "وعن"}:
                p_end, has_sal = _match_prophet_phrase(ctoks, j + 1)
                if p_end > j + 1 and (has_sal or (j + 1 < n and ctoks[j + 1] == "النبي")):
                    end = _consume_after_prophet_speech(ctoks, p_end)
                    th = _tahwil_after(ctoks, end - 1)
                    if th:
                        has_narrator_link = True
                        just_finished_report = False
                        pos = th
                        advanced = True
                        break
                    return end - 1, "mutabaat_prophet_eof"

            # 5) Güçlü tahammül sîgası
            sig_end = _match_strong_sigha(ctoks, j)
            if sig_end and at_or_after_narrator:
                has_narrator_link = True
                just_finished_report = False
                pos = sig_end
                advanced = True
                break

            # 6) "عَنْ / وَعَنْ"
            if w in {"عن", "وعن"} and (at_or_after_narrator or has_narrator_link):
                has_narrator_link = True
                just_finished_report = False
                pos = j + 1
                advanced = True
                break

            # 7) "أَنَّهُ سَمِعَ / أَخْبَرَهُ / حَدَّثَهُ"
            if w in {"انه", "انها", "انهم"} and j + 1 < n and ctoks[j + 1] in {
                "سمع", "سمعت", "سمعوا", "سمعه", "سمعها", "سمعته",
                "اخبره", "اخبرها", "اخبرته", "اخبرتها", "اخبرهم",
                "حدثه", "حدثها", "حدثته", "حدثتها", "حدثهم",
            }:
                if ctoks[j + 1] in {
                    "اخبره", "اخبرها", "اخبرته", "اخبرتها", "اخبرهم",
                    "حدثه", "حدثها", "حدثته", "حدثتها", "حدثهم",
                }:
                    has_narrator_link = True
                    just_finished_report = True
                    pos = j + 2
                    advanced = True
                    break
                if ctoks[j + 1] in {"سمعه", "سمعها", "سمعته"}:
                    end_idx = j + 1
                    if end_idx + 1 < n and ctoks[end_idx + 1] in {"يقول", "يقولا", "تقول"}:
                        end_idx += 1
                    return end_idx, "mutabaat_annahu_samiahu"
                has_narrator_link = True
                just_finished_report = False
                pos = j + 2
                advanced = True
                break

            # 8) "أَنَّهُ قَالَ / أَنَّهَا قَالَتْ"
            if w in {"انه", "انها", "انهم"} and j + 1 < n and ctoks[j + 1] in {
                "قال", "قالت", "قالا", "قالوا", "يقول", "يقولا", "تقول",
            }:
                cont = _isnad_continuation_after_speech(ctoks, j + 1)
                if cont:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = cont
                    advanced = True
                    break
                return j + 1, "mutabaat_annahu_qala"

            # 9) Söz aktarım fiilleri (قَالَ / يَقُولُ ...)
            if w in SPEECH_VERBS and at_or_after_narrator:
                cont = _isnad_continuation_after_speech(ctoks, j)
                if cont:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = cont
                    advanced = True
                    break
                if j + 1 < n:
                    pt_next = _check_prophet_termination(ctoks, j + 1)
                    if pt_next is not None:
                        th = _tahwil_after(ctoks, pt_next[0])
                        if th:
                            has_narrator_link = True
                            just_finished_report = False
                            pos = th
                            advanced = True
                            break
                        return pt_next[0], f"mutabaat_qala_{pt_next[1]}"
                th = _tahwil_after(ctoks, j)
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                return j, "mutabaat_speech"

            # 10) "أَنَّ <ravi> أَخْبَرَهُ/حَدَّثَهُ"
            if w in {"ان", "بان", "انه", "انها", "انهم"} and at_or_after_narrator:
                if w == "ان":
                    found_report = 0
                    for k in range(j + 1, min(n, j + 15)):
                        if ctoks[k] in AN_REPORT_VERBS:
                            found_report = k + 1
                            break
                        if ctoks[k] == "صلي" and k + 1 < n and ctoks[k + 1] == "الله":
                            continue
                        if ctoks[k] in {"صلي", "سال", "جاء", "دخل", "خرج"}:
                            break
                    if found_report:
                        has_narrator_link = True
                        just_finished_report = True
                        pos = found_report
                        advanced = True
                        break
                return j - 1, "mutabaat_before_anna"

            # 11) Doğrudan metin başlatan anlatım fiili
            if at_or_after_narrator and (
                w in DIRECT_MATN_STARTERS
                or (w == "صلي" and not (j + 1 < n and ctoks[j + 1] == "الله"))
            ):
                return j - 1, "mutabaat_direct_starter"

            j += 1

        if not advanced:
            if j >= n:
                return n - 1, "mutabaat_eof"
            break

    return min(n - 1, max(start_tok, pos - 1)), "mutabaat_fallback"


def split_mutabaat(metin_ham: str) -> tuple[str, list[MutabaatBlock]]:
    """Ana metin sonundaki mütâbaat bloklarını ('و حدثنا ... بمثله / بنحوه / بهذا الإسناد ...') ayırır.

    Dönüş: (ana_metin_ham, mutabaat_bloklari).
    Mütâbaat bulunmazsa (metin_ham, []) döndürülür. Orijinal harekeler korunur.
    """
    text = clean_raw_text(metin_ham)
    if not text:
        return "", []

    tokens = [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]
    n = len(tokens)
    if n < 5:
        return text, []

    ntoks = [normalize(tok[0]) for tok in tokens]
    ctoks = [normalize_name(tok[0]) for tok in tokens]

    # 1) İlk geçerli mütâbaat açılışını bul
    first_mut: int | None = None
    for i in range(2, n):
        if _is_valid_mutabaat_start(ctoks, i):
            first_mut = i
            break

    if first_mut is None:
        return text, []

    # Ana metin: tokens[0..first_mut-1]
    # Eğer açılışta 'و' yoksa ve hemen öncesinde Buhârî ta'lîk kalıbı ('وَقَالَ النَّضْرُ أَخْبَرَنَا ...')
    # varsa onu da bloğa dahil et ('قِيلَ وَقَالَ ... و حَدَّثَنَا' gibi ifadeleri bozmamak için has_waw=False şartı)
    cur_first = first_mut
    first_op_info = _match_mutabaat_opener(ctoks, first_mut)
    if cur_first >= 3 and first_op_info is not None and not first_op_info[1]:
        for back in range(2, min(6, cur_first + 1)):
            if ctoks[cur_first - back] == "وقال":
                mid = ctoks[cur_first - back + 1 : cur_first]
                if mid and all(w not in DIRECT_MATN_STARTERS and w not in _MUTABAAT_BAD_PREV and w not in {"رسول", "النبي", "الله"} for w in mid):
                    cur_first = cur_first - back
                    break
            elif ctoks[cur_first - back] in DIRECT_MATN_STARTERS or ctoks[cur_first - back] in {"صلي", "وسلم", "قال", "فقال"}:
                break

    main_end = cur_first - 1
    while main_end >= 0 and ctoks[main_end] in {"ح"}:
        main_end -= 1
    if main_end < 1:
        return text, []

    ana_metin = text[: tokens[main_end][2]].strip()
    if not ana_metin:
        return text, []

    # 2) Ardışık mütâbaat bloklarını ileri yürüyerek ayır
    blocks: list[MutabaatBlock] = []
    cur_start = cur_first
    first_op_pos = first_mut
    while cur_start < n:
        op = _match_mutabaat_opener(ctoks, first_op_pos)
        if op is None:
            break
        after_op = op[0]
        isnad_end, rule = _walk_mutabaat_isnad_end(ctoks, ntoks, cur_start, after_op)
        if isnad_end < cur_start:
            isnad_end = cur_start

        # Bu bloğun notundan sonra gelen bir sonraki mütâbaat açılışını ara
        next_op = n
        for k in range(isnad_end + 1, n):
            if _is_valid_mutabaat_start(ctoks, k):
                next_op = k
                break

        next_start = next_op
        next_op_info = _match_mutabaat_opener(ctoks, next_op) if next_op < n else None
        if next_op < n and next_op >= isnad_end + 3 and next_op_info is not None and not next_op_info[1]:
            for back in range(2, min(6, next_op - isnad_end)):
                if ctoks[next_op - back] == "وقال":
                    mid = ctoks[next_op - back + 1 : next_op]
                    if mid and all(w not in DIRECT_MATN_STARTERS and w not in _MUTABAAT_BAD_PREV and w not in {"رسول", "النبي", "الله"} for w in mid):
                        next_start = next_op - back
                        break
                elif ctoks[next_op - back] in DIRECT_MATN_STARTERS or ctoks[next_op - back] in {"صلي", "وسلم", "قال", "فقال"}:
                    break

        block_end = next_start - 1
        # Sonraki bloktan önce artık 'ح' varsa bırakma
        while block_end > isnad_end and ctoks[block_end] == "ح":
            block_end -= 1

        ham = text[tokens[cur_start][1] : tokens[block_end][2]].strip()
        isnad_part = text[tokens[cur_start][1] : tokens[isnad_end][2]].strip()
        if isnad_end + 1 <= block_end:
            not_part: str | None = text[tokens[isnad_end + 1][1] : tokens[block_end][2]].strip() or None
        else:
            not_part = None

        if isnad_part:
            blocks.append(
                MutabaatBlock(
                    ham=ham,
                    isnad_ham=isnad_part,
                    not_ham=not_part,
                    rule=rule,
                )
            )
        if next_op >= n or next_op <= first_op_pos:
            break
        cur_start = next_start
        first_op_pos = next_op

    if not blocks:
        return text, []
    return ana_metin, blocks


def _slice_result(
    text: str,
    tokens: list[tuple[str, int, int]],
    start_tok: int,
    split_tok: int,
    rule: str,
) -> SplitResult:
    """tokens[start_tok..split_tok] (inclusive) isnad, tokens[split_tok+1..] metin."""
    if split_tok < start_tok or split_tok + 1 >= len(tokens):
        return SplitResult(None, text, "invalid_bounds")
    isnad_ham = text[tokens[start_tok][1] : tokens[split_tok][2]].strip()
    metin_ham = text[tokens[split_tok + 1][1] :].strip()
    if not isnad_ham or not metin_ham:
        return SplitResult(None, text, "empty_side")
    return SplitResult(isnad_ham, metin_ham, rule, ())


def split_hadith(tam_ham: str, extract_mutabaat: bool = True) -> SplitResult:
    """Orijinal (harekeli) hadis metnini isnad, ana metin (matn) ve varsa mütâbaat bloklarına ayırır.

    Dönüş: SplitResult(isnad_ham, metin_ham, rule, mutabaat).
    Ayırılamayan kayıtlarda isnad_ham=None, metin_ham=temizlenmiş tam metin olur.
    """
    res = _split_hadith_core(tam_ham)
    if not extract_mutabaat or res.isnad_ham is None or not res.metin_ham:
        return res
    ana_metin, mut_blocks = split_mutabaat(res.metin_ham)
    if mut_blocks and ana_metin:
        return SplitResult(res.isnad_ham, ana_metin, res.rule, tuple(mut_blocks))
    return res


def _split_hadith_core(tam_ham: str) -> SplitResult:
    """Ana isnad / metin sınırını bulan iç fonksiyon (mütâbaat ayrıştırması öncesi)."""
    text = clean_raw_text(tam_ham)
    if not text:
        return SplitResult(None, "", "empty")

    tokens = [(m.group(0), m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]
    n = len(tokens)
    ntoks = [normalize(tok[0]) for tok in tokens]
    ctoks = [normalize_name(tok[0]) for tok in tokens]

    start_tok, pos, mode = _find_opening(ctoks)
    if not mode:
        return SplitResult(None, text, "no_isnad_opener")

    # Atıf isnad: "وَبِإِسْنَادِهِ [قَالَ/عَنْ النَّبِيِّ ﷺ قَالَ] <metin>"
    if mode == "ref":
        k = pos
        if k < n:
            pt = _check_prophet_termination(ctoks, k)
            if pt is not None:
                return _slice_result(text, tokens, start_tok, pt[0], f"ref_{pt[1]}")
            if ctoks[k] in SPEECH_VERBS:
                if k + 1 < n:
                    pt2 = _check_prophet_termination(ctoks, k + 1)
                    if pt2 is not None:
                        return _slice_result(text, tokens, start_tok, pt2[0], f"ref_speech_{pt2[1]}")
                    return _slice_result(text, tokens, start_tok, k, "ref_speech")
            if k < n:
                return _slice_result(text, tokens, start_tok, k - 1, "ref_direct")
        return SplitResult(None, text, "ref_too_short")

    # Ana isnad zincir yürüyüşü
    has_narrator_link = False
    just_finished_report = False
    while pos < n:
        limit = min(n, pos + MAX_NARRATOR_SPAN)
        advanced = False
        j = pos

        while j < limit:
            w = ctoks[j]
            at_or_after_narrator = (j > pos) or just_finished_report

            # 0) Tahvîl ("ح") — yeni tarike geçiş
            if w == "ح":
                has_narrator_link = True
                just_finished_report = False
                nxt = j + 1
                sig_end = _match_strong_sigha(ctoks, nxt)
                pos = sig_end if sig_end else nxt
                advanced = True
                break

            # 1) Sıfat/izafet içi Hz. Peygamber zikrini atla (ör. "صاحب رسول الله ﷺ")
            if w in PROPHET_APPOSITIVE_PREFIXES and j + 1 < n:
                if j + 1 < n and ctoks[j + 1] == "النبي":
                    j = _match_salawat(ctoks, j + 2)
                    continue
                if j + 2 < n and (ctoks[j + 1], ctoks[j + 2]) in {("رسول", "الله"), ("نبي", "الله")}:
                    j = _match_salawat(ctoks, j + 3)
                    continue

            # 2) Kur'an ayeti başlangıcı ("{") doğrudan ravi sonrası
            if ntoks[j].startswith("{") and at_or_after_narrator:
                return _slice_result(text, tokens, start_tok, j - 1, "quran_brace")

            # 3) Teraddî (رضي الله عنه / عنها / عنهما / عنهم)
            t_end = _match_taraddi(ctoks, j)
            if t_end > j:
                if t_end >= n:
                    return SplitResult(None, text, "ended_at_taraddi")
                # Teraddî sonrası doğrudan tahvîl ("ح") geliyorsa devam et
                th = _tahwil_after(ctoks, t_end - 1)
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                # Kısa hal/mekân zarfı ("على المنبر قال ..." / "يخطب قال ..." / "وهو يخطب يحدث ...")
                peek = t_end
                if peek + 2 < n and ctoks[peek] == "علي" and ctoks[peek + 1] == "المنبر":
                    peek += 2
                elif peek + 1 < n and ctoks[peek] == "وهو" and ctoks[peek + 1] in {"يخطب", "قائم", "جالس"}:
                    peek += 2
                elif peek + 2 < n and ctoks[peek] == "وهو" and ctoks[peek + 1] == "علي" and ctoks[peek + 2] == "المنبر":
                    peek += 3
                elif peek < n and ctoks[peek] in {"يخطب", "خطب"}:
                    peek += 1

                # Teraddî sonrası Peygamber, güçlü sîga, عن, ح, söz fiili, ravi açıklaması (يعني/هو) veya أَنَّ var mı?
                if peek < n and (
                    ctoks[peek] in SPEECH_VERBS
                    or ctoks[peek] in {"عن", "وعن", "ح", "ان", "انه", "انها", "انهم", "بان", "يعني", "يعنون", "هو", "روايه"}
                    or _match_strong_sigha(ctoks, peek)
                    or _match_raf_phrase(ctoks, peek)
                    or (ctoks[peek] == "و" and peek + 1 < n and (
                        ctoks[peek + 1] == "ح" or _match_strong_sigha(ctoks, peek)
                    ))
                ):
                    j = peek
                    continue
                return _slice_result(text, tokens, start_tok, t_end - 1, "after_taraddi")

            # 4) Merfû sınır: Hz. Peygamber ifadesi
            pt = _check_prophet_termination(ctoks, j)
            if pt is not None:
                th = _tahwil_after(ctoks, pt[0])
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                return _slice_result(text, tokens, start_tok, pt[0], pt[1])

            # 5) Güçlü tahammül sîgası (Peygamber değil, #4'te elendi)
            sig_end = _match_strong_sigha(ctoks, j)
            if sig_end and at_or_after_narrator:
                has_narrator_link = True
                just_finished_report = False
                pos = sig_end
                advanced = True
                break

            # 6) "عَنْ / وَعَنْ" (Peygamber değil, #4'te elendi)
            if w in {"عن", "وعن"} and (at_or_after_narrator or has_narrator_link):
                has_narrator_link = True
                just_finished_report = False
                pos = j + 1
                advanced = True
                break

            # 7) "أَنَّهُ سَمِعَ ..." / "أَنَّهُ أَخْبَرَهُ ..." / "أَنَّهُ حَدَّثَهُ ..." (isnad devamı)
            if w in {"انه", "انها", "انهم"} and j + 1 < n and ctoks[j + 1] in {
                "سمع", "سمعت", "سمعوا", "سمعه", "سمعها", "سمعته",
                "اخبره", "اخبرها", "اخبرته", "اخبرتها", "اخبرهم",
                "حدثه", "حدثها", "حدثته", "حدثتها", "حدثهم",
            }:
                if ctoks[j + 1] in {
                    "اخبره", "اخبرها", "اخبرته", "اخبرتها", "اخبرهم",
                    "حدثه", "حدثها", "حدثته", "حدثتها", "حدثهم",
                }:
                    has_narrator_link = True
                    just_finished_report = True
                    pos = j + 2
                    advanced = True
                    break
                if ctoks[j + 1] in {"سمعه", "سمعها", "سمعته"}:
                    end_idx = j + 1
                    if end_idx + 1 < n and ctoks[end_idx + 1] in {"يقول", "يقولا", "تقول"}:
                        end_idx += 1
                    th = _tahwil_after(ctoks, end_idx)
                    if th:
                        has_narrator_link = True
                        just_finished_report = False
                        pos = th
                        advanced = True
                        break
                    if end_idx + 1 < n:
                        pt_next = _check_prophet_termination(ctoks, end_idx + 1)
                        if pt_next is not None:
                            th2 = _tahwil_after(ctoks, pt_next[0])
                            if th2:
                                has_narrator_link = True
                                just_finished_report = False
                                pos = th2
                                advanced = True
                                break
                            return _slice_result(text, tokens, start_tok, pt_next[0], f"sami_hu_{pt_next[1]}")
                    return _slice_result(text, tokens, start_tok, end_idx, "annahu_samiahu")
                has_narrator_link = True
                just_finished_report = False
                pos = j + 2
                advanced = True
                break

            # 8) "أَنَّهُ قَالَ / أَنَّهَا قَالَتْ / أَنَّهُمْ قَالُوا"
            if w in {"انه", "انها", "انهم"} and j + 1 < n and ctoks[j + 1] in {"قال", "قالت", "قالا", "قالوا", "يقول", "يقولا", "تقول"}:
                cont = _isnad_continuation_after_speech(ctoks, j + 1)
                if cont:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = cont
                    advanced = True
                    break
                th = _tahwil_after(ctoks, j + 1)
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                if j + 2 < n:
                    pt_next = _check_prophet_termination(ctoks, j + 2)
                    if pt_next is not None:
                        th2 = _tahwil_after(ctoks, pt_next[0])
                        if th2:
                            has_narrator_link = True
                            just_finished_report = False
                            pos = th2
                            advanced = True
                            break
                        return _slice_result(text, tokens, start_tok, pt_next[0], f"annahu_qala_{pt_next[1]}")
                    return _slice_result(text, tokens, start_tok, j + 1, "annahu_qala")

            # 9) Söz aktarım fiilleri (قَالَ / قَالَتْ / يَقُولُ ...)
            if w in SPEECH_VERBS and at_or_after_narrator:
                # 9a) İsnad içi devam mı?
                cont = _isnad_continuation_after_speech(ctoks, j)
                if cont:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = cont
                    advanced = True
                    break

                # 9b) Hemen ardından Hz. Peygamber'e geçiş var mı?
                if j + 1 < n:
                    pt_next = _check_prophet_termination(ctoks, j + 1)
                    if pt_next is not None:
                        th = _tahwil_after(ctoks, pt_next[0])
                        if th:
                            has_narrator_link = True
                            just_finished_report = False
                            pos = th
                            advanced = True
                            break
                        return _slice_result(text, tokens, start_tok, pt_next[0], f"qala_{pt_next[1]}")

                # 9c) "قَالَ قَالَ <sahabi/ravi 1-3 kelime> [رضي الله عنه] (قَالَ|قَالَ رَسُولُ اللَّهِ ...)"
                if j + 2 < n and ctoks[j + 1] in {"قال", "قالت", "وقال", "وقالت"} and ctoks[j + 2] not in GENERIC_MATN_SUBJECTS:
                    found_inner = False
                    for k in range(j + 3, min(n, j + 8)):
                        if ctoks[k] in {"قال", "قالت", "يقول", "تقول"} or _match_taraddi(ctoks, k) > k:
                            found_inner = True
                            break
                        if _check_prophet_termination(ctoks, k) is not None:
                            found_inner = True
                            break
                    if found_inner:
                        has_narrator_link = True
                        just_finished_report = False
                        pos = j + 2
                        advanced = True
                        break

                th = _tahwil_after(ctoks, j)
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break

                # 9d) Değilse: bu ravi (sahabi/tabiî) metni başlatıyor!
                return _slice_result(text, tokens, start_tok, j, "narrator_speech")

            # 10) "أَنَّ" (isnad içi 'أَنَّ <ravi> أَخْبَرَهُ/حَدَّثَهُ' mi, yoksa metin başlangıcı mı?)
            if w in {"ان", "بان", "انه", "انها", "انهم"} and at_or_after_narrator:
                if w == "ان":
                    found_report = 0
                    for k in range(j + 1, min(n, j + 15)):
                        if ctoks[k] in AN_REPORT_VERBS:
                            found_report = k + 1
                            break
                        if ctoks[k] == "صلي" and k + 1 < n and ctoks[k + 1] == "الله":
                            continue
                        if ctoks[k] in {"صلي", "سال", "جاء", "دخل", "خرج"}:
                            break
                    if found_report:
                        has_narrator_link = True
                        just_finished_report = True
                        pos = found_report
                        advanced = True
                        break

                return _slice_result(text, tokens, start_tok, j - 1, "before_anna")

            # 11) "رِوَايَةً" (merfû işareti, ör. "عَنْ أَبِي هُرَيْرَةَ رِوَايَةً الْفِطْرَةُ خَمْسٌ")
            if w == "روايه" and at_or_after_narrator and j + 1 < n:
                th = _tahwil_after(ctoks, j)
                if th:
                    has_narrator_link = True
                    just_finished_report = False
                    pos = th
                    advanced = True
                    break
                return _slice_result(text, tokens, start_tok, j, "riwayatan")

            # 12) Ravi adından sonra قَالَ olmadan doğrudan metin başlatan anlatım fiili
            if at_or_after_narrator and (
                w in DIRECT_MATN_STARTERS
                or (w == "صلي" and not (j + 1 < n and ctoks[j + 1] == "الله"))
            ):
                return _slice_result(text, tokens, start_tok, j - 1, "direct_matn_starter")

            j += 1

        if not advanced:
            break

    return SplitResult(None, text, "no_boundary_found")
