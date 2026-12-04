"""Takrîbü't-Tehzîb'in 12 mertebesi → derece_kodu. ORTAK SÖZLEŞME.

Sahibi: veri-ravi agentı (lafız listelerini Takrîb mukaddimesine göre genişletir).
Okuyanlar: ETL (lafız → kod), MCP resources (derece sözlüğü), analyze_isnad (en zayıf halka).
Arayüz değişmez: DERECELER listesi ve lafz_to_kod() fonksiyonu.
Hesaplamalar kodla, raporlar orijinal lafızla yapılır.
"""
from __future__ import annotations

import re

from hadis_mcp.normalize import normalize

DERECELER: list[dict] = [
    {
        "kod": 1,
        "mertebe": "الصحابة",
        "lafizlar": [
            "صحابي",
            "صحابية",
            "الصحابي",
            "الصحابية",
            "له صحبة",
            "لها صحبة",
            "وله صحبة",
            "له ولأبيه صحبة",
            "له ولأبويه صحبة",
            "له ولابنه صحبة",
            "له ولأبيه ولجده صحبة",
            "له رؤية",
            "لها رؤية",
            "وله رؤية",
            "فله رؤية",
            "رأى النبي",
            "معدود في الصحابة",
            "مذكور في الصحابة",
            "ذكر في الصحابة",
            "فعد في الصحابة",
            "من كبار الصحابة",
            "من صغار الصحابة",
            "من فضلاء الصحابة",
            "من أعيان الصحابة",
            "أحد العشرة",
            "أحد السابقين",
            "أحد المكثرين من الصحابة",
            "خليفة رسول الله",
            "أمير المؤمنين مشهور",
            "من السابقين الأولين",
            "من السابقين إلى الإسلام",
            "من مسلمة الفتح",
            "أسلم يوم الفتح",
            "أسلم عام خيبر",
            "أسلم قديما",
            "بدري",
            "البدري",
            "من أهل بدر",
            "شهد بدرا",
            "شهد أحدا",
            "شهد بيعة الرضوان",
            "أول مشاهده",
            "أول مولود في الإسلام",
            "خادم رسول الله",
            "شاعر رسول الله",
            "سبط رسول الله",
            "مولى النبي",
            "مولى رسول الله",
            "عم النبي",
            "بن عم رسول الله",
            "بنت رسول الله",
            "ربيبة النبي",
            "أم المؤمنين",
            "زوج النبي",
            "من أزواج النبي",
        ],
    },
    {
        "kod": 2,
        "mertebe": "من أكد مدحه",
        "lafizlar": [
            "أوثق الناس",
            "أثبت الناس",
            "أحفظ الناس",
            "أعلم الناس",
            "أحد الأئمة",
            "جبل الحفظ",
            "إمام دار الهجرة",
            "رأس المتقنين",
            "متفق على جلالته",
            "أحد العلماء الأثبات",
            "أحد الفقهاء السبعة",
            "أحد الحفاظ",
            "ثقة ثقة",
            "ثقة ثبت",
            "ثقة حافظ",
            "ثقة متقن",
            "ثقة حجة",
            "ثقة إمام",
            "ثقة مأمون",
            "ثقة ضابط",
            "ثقة فقيه",
            "ثقة نبيل",
            "ثقة جليل",
            "ثقة عالم",
            "ثقة كبير",
            "ثقة مشهور",
            "ثبت حافظ",
            "ثبت حجة",
            "ثبت متقن",
            "متقن ثبت",
            "إمام حافظ",
            "حافظ حجة",
            "حافظ فقيه",
            "الحافظ صاحب السنن",
        ],
    },
    {
        "kod": 3,
        "mertebe": "ثقة",
        "lafizlar": [
            "ثقة",
            "فثقة",
            "متقن",
            "ثبت",
            "عدل",
            "مأمون",
            "حجة",
            "حافظ",
            "وثقه العجلي",
            "وثقه النسائي",
            "وثقه بن حبان",
            "وثقه ابن حبان",
            "وثقه بن معين",
            "وثقه ابن معين",
            "وثقه أحمد",
            "وثقه أبو داود",
            "وثقه الدارقطني",
            "وثقه يعقوب",
        ],
    },
    {
        "kod": 4,
        "mertebe": "صدوق",
        "lafizlar": [
            "صدوق",
            "لا بأس به",
            "لا بأس بها",
            "ما به بأس",
            "ما بها بأس",
            "ليس به بأس",
            "ليس بها بأس",
            "مستقيم الحديث",
            "صالح الحديث",
            "مقارب الحديث",
        ],
    },
    {
        "kod": 5,
        "mertebe": "صدوق يهم",
        "lafizlar": [
            "صدوق سيئ الحفظ",
            "صدوق سيء الحفظ",
            "صدوق يهم",
            "صدوق له أوهام",
            "صدوق يخطئ",
            "صدوق يخطىء",
            "صدوق ربما وهم",
            "صدوق ربما أخطأ",
            "صدوق ربما خالف",
            "صدوق يغرب",
            "صدوق فيه لين",
            "صدوق تغير بأخرة",
            "صدوق تغير",
            "صدوق اختلط",
            "صدوق يغلط",
            "صدوق كثير الخطأ",
            "صدوق كثير الغلط",
            "صدوق له أغلاط",
            "صدوق له مناكير",
            "صدوق رمي بالتشيع",
            "صدوق رمي بالقدر",
            "صدوق رمي بالإرجاء",
            "صدوق رمي بالنصب",
            "صدوق رمي بالخوارج",
            "صدوق يتشيع",
            "صدوق في حفظه شيء",
            "صدوق في حفظه لين",
            "لا بأس به يهم",
            "لا بأس به له أوهام",
            "لا بأس به يخطئ",
            "لا بأس به يخطىء",
            "تغير بأخرة",
            "اختلط بأخرة",
            "سيئ الحفظ",
            "سيء الحفظ",
            "حافظ له أوهام",
        ],
    },
    {
        "kod": 6,
        "mertebe": "مقبول",
        "lafizlar": [
            "مقبول",
            "مقبولة",
            "لين الحديث",
            "فيه لين",
            "لين",
        ],
    },
    {
        "kod": 7,
        "mertebe": "مستور",
        "lafizlar": [
            "مستور",
            "مستورة",
            "مجهول الحال",
            "مجهولة الحال",
            "لا يعرف حاله",
            "لا يعرف حالها",
        ],
    },
    {
        "kod": 8,
        "mertebe": "ضعيف",
        "lafizlar": [
            "ضعيف",
            "ضعيفة",
            "ضعيف الحديث",
            "ضعيف جدا",
            "فيه ضعف",
            "ليس بالقوي",
            "ليس بقوي",
            "ضعفوه",
            "ضعفه",
            "منكر الحديث",
            "مضطرب الحديث",
        ],
    },
    {
        "kod": 9,
        "mertebe": "مجهول",
        "lafizlar": [
            "مجهول",
            "مجهولة",
            "لا يعرف",
            "لا تعرف",
            "لم يسم",
        ],
    },
    {
        "kod": 10,
        "mertebe": "متروك",
        "lafizlar": [
            "متروك",
            "متروكة",
            "متروك الحديث",
            "واهي الحديث",
            "واه",
            "ساقط",
            "هالك",
            "ذاهب الحديث",
            "تركوه",
            "تركه الدارقطني",
            "تركه النسائي",
            "تركه أحمد",
            "تركه يحيى",
            "ليس بثقة",
            "غير ثقة",
        ],
    },
    {
        "kod": 11,
        "mertebe": "متهم",
        "lafizlar": [
            "متهم بالكذب",
            "متهم بالوضع",
            "متهم",
            "اتهم بالكذب",
            "اتهم بالوضع",
            "رمي بالكذب",
            "رمي بالوضع",
            "نسبه إلى الكذب",
        ],
    },
    {
        "kod": 12,
        "mertebe": "كذاب",
        "lafizlar": [
            "كذاب",
            "وضاع",
            "كذبوه",
            "كذبه",
            "يضع الحديث",
            "كان يضع",
            "أكذب الناس",
            "دجال",
        ],
    },
]

# İbn Hacer'in ana hükmünden sonra gelen şerh/reddiye/ikincil nakil başlangıçları
_COMMENTARY_SPLIT_RE = re.compile(
    r"(?:^|\s)(?:أفرط|افرط|أخطأ|اخطا|غلط|قال\s+|وقيل|ويقال|وذكره|وله\s+في|وما\s+له\s+في|وإنما|وانما|روى\s+عنه|روى\s+عن|تفرد|نزل\s+|سكن\s+|ومات|مات\s+)"
)

# Şüpheli sahabe ibareleri — tek başına kod 1 (sahabe) atanmaz
_DOUBTFUL_SAHABA_RE = re.compile(
    r"(?:مختلف\s+في\s+صحبت|يقال\s+ل[هه]ا?\s+صحبه|قيل\s+ل[هه]ا?\s+صحبه|لا\s+تصح\s+صحبت)"
)

# Olumsuzlanan 'ثقة' kalıpları
_NEGATED_THIQAH_RE = re.compile(r"(?:ليس\s+بثقه|غير\s+ثقه|لا\s+يوثق|لم\s+يوثق)")

# Mertebe 5 (صدوق + kusur/bid'at) belirleyicileri (normalize edilmiş)
_SADOOQ_5_MODS = [
    "يهم",
    "اوهام",
    "يخطئ",
    "يخطيء",
    "سيئ الحفظ",
    "سيء الحفظ",
    "ربما وهم",
    "ربما اخطا",
    "ربما خالف",
    "يغرب",
    "فيه لين",
    "تغير",
    "اختلط",
    "يغلط",
    "كثير الخطا",
    "كثير الغلط",
    "اغلاط",
    "مناكير",
    "في حفظه",
    "رمي بالتشيع",
    "رمي بالقدر",
    "رمي بالارجاء",
    "رمي بالنصب",
    "رمي بالخوارج",
    "رمي بالرفض",
    "يتشيع",
]

# Mertebe 2 (ثقة + pekiştirme) belirleyicileri (normalize edilmiş)
_THIQAH_2_MODS = [
    "ثبت",
    "حافظ",
    "متقن",
    "حجه",
    "امام",
    "مامون",
    "ضابط",
    "فقيه",
    "نبيل",
    "جليل",
    "عالم",
    "كبير",
    "مشهور",
    "ثقه",
]

# Derlenmiş (norm_lafz, kod, regex) tablosu
_COMPILED_PATTERNS: list[tuple[str, int, re.Pattern[str]]] = []
for _d in DERECELER:
    for _l in _d["lafizlar"]:
        _ln = normalize(_l)
        if _ln:
            _pat = re.compile(r"(?<!\w)" + re.escape(_ln) + r"(?!\w)")
            _COMPILED_PATTERNS.append((_ln, _d["kod"], _pat))
# En uzun lafız önce
_COMPILED_PATTERNS.sort(key=lambda x: len(x[0]), reverse=True)


def _best_match(text_norm: str, *, allow_sahaba: bool = True, allow_thiqah: bool = True) -> int | None:
    best: tuple[int, int, int] | None = None  # (start_bonus, length, kod)
    for ln, kod, pat in _COMPILED_PATTERNS:
        if kod == 1 and not allow_sahaba:
            continue
        if kod in (2, 3) and not allow_thiqah:
            continue
        m = pat.search(text_norm)
        if m:
            # Cümlenin başında geçen hüküm önceliklidir (start <= 2: başında veya "و" sonrası)
            start_bonus = 1 if m.start() <= 2 else 0
            cand = (start_bonus, len(ln), -kod)
            if best is None or cand > (best[0], best[1], -best[2]):
                best = (start_bonus, len(ln), kod)
    return best[2] if best else None


def lafz_to_kod(lafz: str) -> int | None:
    """Takrîb lafzından 1..12 mertebe kodu; belirsizse None döndürür (uydurmaz)."""
    if not lafz or not lafz.strip():
        return None

    full_norm = normalize(lafz)
    if not full_norm:
        return None

    # Şerh/reddiye kısmını (أفرط، أخطأ، قال، ...) keserek İbn Hacer'in ana hükmünü al
    primary = _COMMENTARY_SPLIT_RE.split(full_norm, maxsplit=1)[0].strip()
    if not primary:
        primary = full_norm

    # Şüpheli sahabe ibaresi: "مختلف في صحبته" veya "يقال/قيل له صحبة"
    if _DOUBTFUL_SAHABA_RE.search(primary):
        # Eğer devamında açıkça başka bir hüküm verildiyse (örn. "والصحيح أنه مخضرم ثقة" / "وقال أبو حاتم مجهول")
        # ama "ذكره بن حبان في ثقات التابعين" doğrudan İbn Hacer hükmü değil — uydurma, yalnızca açık hüküm varsa al
        m_explicit = re.search(
            r"(?:والصحيح\s+انه|الصواب\s+انه|الا\s+ف)(.+)",
            full_norm,
        )
        if m_explicit:
            return lafz_to_kod(m_explicit.group(1))
        return None

    negated_thiqah = bool(_NEGATED_THIQAH_RE.search(primary))

    # 1) "نسبه ... إلى الكذب" gibi araya isim giren kalıp (mertebe 11)
    if re.search(r"نسبه\s+\S+(?:\s+\S+)?\s+الي\s+الكذب", primary):
        return 11
    if re.search(r"اتهمه\s+\S+", primary) and not re.match(r"^(?:ضعيف|متروك|مقبول|صدوق|ثقه)\b", primary):
        return 11

    # 2) Başında "صدوق" veya "لا باس به/بها" varsa mertebe 4 vs 5 ayrımı
    if re.match(r"^(?:صدوق|لا\s+باس\s+ب[هه]ا?|ليس\s+ب[هه]ا?\s+باس)\b", primary):
        for mod in _SADOOQ_5_MODS:
            if re.search(r"(?<!\w)" + re.escape(mod) + r"(?!\w)", primary):
                return 5
        return 4

    # 3) Başında "ثقة" varsa mertebe 2 vs 3 ayrımı
    if re.match(r"^ثقه\b", primary) and not negated_thiqah:
        rest = primary[3:].strip()
        for mod in _THIQAH_2_MODS:
            if re.search(r"(?<!\w)" + re.escape(mod) + r"(?!\w)", rest):
                return 2
        return 3

    # 4) Ana hüküm kısmında en iyi eşleşme
    kod = _best_match(primary, allow_sahaba=True, allow_thiqah=not negated_thiqah)
    if kod is not None:
        return kod

    # 5) Eğer primary çok kısa/kesik kaldıysa tam metinde sadece güvenli başlangıç eşleşmesi dene
    # (ancak "أفرط ... فكذبه" / "أخطأ من زعم" gibi reddiyeleri tetikleme)
    if primary != full_norm and not re.search(r"(?:افرط|اخطا|غلط)", full_norm):
        return _best_match(full_norm, allow_sahaba=True, allow_thiqah=not negated_thiqah)

    return None
