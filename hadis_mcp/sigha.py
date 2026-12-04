"""Hadis rivayet sîgaları (ألفاظ الأداء والتحمل) ve tahvîl işareti sözlüğü.

ORTAK SÖZLEŞME — Sahibi: araclar-faz1.
Okuyanlar: parse_isnad, resources (MCP kaynağı), check_ittisal (Faz 2).
Tüm normalizasyon işlemleri hadis_mcp.normalize.normalize() ile yapılır.
"""
from __future__ import annotations

from hadis_mcp.normalize import normalize

TAHVIL: dict = {
    "isaret": "ح",
    "norm": normalize("ح"),
    "ad": "tahvîl",
    "ad_ar": "تحويل الإسناد",
    "aciklama": "Bir isnad zincirinden (tarikten) diğerine geçişi gösteren kısaltma işareti.",
}

# Her sîga için kanonik biçim, normalize biçim, tür (TR/AR), kısaltmalar ve tasrîh-i semâ bayrağı.
_RAW_SIGHALAR: list[dict] = [
    {
        "sigha": "حدثنا",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": ["ثنا", "نا", "دنا"],
        "aciklama": "Bize tahdîs etti / anlattı (doğrudan işitme, cemaatle).",
    },
    {
        "sigha": "حدثني",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": ["ثني", "ني"],
        "aciklama": "Bana tahdîs etti / anlattı (doğrudan işitme, tek başına).",
    },
    {
        "sigha": "حدثه",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Ona tahdîs etti / anlattı (üçüncü şahıs aktarımıyla doğrudan işitme).",
    },
    {
        "sigha": "حدثهم",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Onlara tahdîs etti.",
    },
    {
        "sigha": "أخبرنا",
        "tur": "ihbar",
        "tur_ar": "إخبار",
        "tasrih": True,
        "kisaltmalar": ["أنا", "أرنا", "أخ"],
        "aciklama": "Bize haber verdi (genellikle hocaya okuma / arz yoluyla).",
    },
    {
        "sigha": "أخبرني",
        "tur": "ihbar",
        "tur_ar": "إخبار",
        "tasrih": True,
        "kisaltmalar": ["أني"],
        "aciklama": "Bana haber verdi (arz veya doğrudan semâ).",
    },
    {
        "sigha": "أخبره",
        "tur": "ihbar",
        "tur_ar": "إخبار",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Ona haber verdi.",
    },
    {
        "sigha": "أنبأنا",
        "tur": "inba",
        "tur_ar": "إنباء",
        "tasrih": True,
        "kisaltmalar": ["أبنا"],
        "aciklama": "Bize bildirdi (mütekaddimînde ihbar, müteahhirînde çoğunlukla icâzet).",
    },
    {
        "sigha": "أنبأني",
        "tur": "inba",
        "tur_ar": "إنباء",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Bana bildirdi.",
    },
    {
        "sigha": "أنبأه",
        "tur": "inba",
        "tur_ar": "إنباء",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Ona bildirdi.",
    },
    {
        "sigha": "نبأنا",
        "tur": "inba",
        "tur_ar": "إنباء",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Bize bildirdi (أنبأنا ile eş anlamlı).",
    },
    {
        "sigha": "نبأني",
        "tur": "inba",
        "tur_ar": "إنباء",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "Bana bildirdi.",
    },
    {
        "sigha": "سمعت",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "İşittim (en açık doğrudan semâ sîgası).",
    },
    {
        "sigha": "سمع",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "İşitti (üçüncü şahıs doğrudan semâ bildirimi).",
    },
    {
        "sigha": "سمعنا",
        "tur": "sema",
        "tur_ar": "سماع",
        "tasrih": True,
        "kisaltmalar": [],
        "aciklama": "İşittik.",
    },
    {
        "sigha": "عن",
        "tur": "an'ane",
        "tur_ar": "عنعنة",
        "tasrih": False,
        "kisaltmalar": [],
        "aciklama": "'...den' (muhtemel ittisal; müdellis ravide doğrudan semâ kesinleştirmez).",
    },
    {
        "sigha": "أن",
        "tur": "enne",
        "tur_ar": "أننة",
        "tasrih": False,
        "kisaltmalar": [],
        "aciklama": "'...nın şöyle dediğini' (an'ane hükmünde, tasrîh-i semâ içermez).",
    },
    {
        "sigha": "قال",
        "tur": "kavl",
        "tur_ar": "قول",
        "tasrih": False,
        "kisaltmalar": [],
        "aciklama": "Dedi (bağlama göre semâ veya ta'lîk / münkatı olabilir).",
    },
    {
        "sigha": "ذكر",
        "tur": "kavl",
        "tur_ar": "قول",
        "tasrih": False,
        "kisaltmalar": [],
        "aciklama": "Zikretti / anlattı.",
    },
    {
        "sigha": "كتب إلي",
        "tur": "mukatebe",
        "tur_ar": "مكاتبة",
        "tasrih": False,
        "kisaltmalar": ["كتب إلينا", "كتب إليه"],
        "aciklama": "Bana/bize/ona yazdı (mükâtebe yoluyla rivayet).",
    },
    {
        "sigha": "ناولني",
        "tur": "munavele",
        "tur_ar": "مناولة",
        "tasrih": False,
        "kisaltmalar": ["ناولنا"],
        "aciklama": "Bana/bize elden verdi (münâvele).",
    },
    {
        "sigha": "أجاز لي",
        "tur": "icaze",
        "tur_ar": "إجازة",
        "tasrih": False,
        "kisaltmalar": ["أجاز لنا", "إجازة"],
        "aciklama": "İcâzet verdi (rivayet izni).",
    },
    {
        "sigha": "قرأت على",
        "tur": "arz",
        "tur_ar": "عرض",
        "tasrih": True,
        "kisaltmalar": ["قرئ على"],
        "aciklama": "Huzurunda okudum / okundu (kırâat ale'ş-şeyh / arz).",
    },
    {
        "sigha": "بلغني",
        "tur": "belag",
        "tur_ar": "بلاغ",
        "tasrih": False,
        "kisaltmalar": ["بلغنا", "بلغه"],
        "aciklama": "Bana ulaştı (belâğ; arada düşen ravi bulunabilir).",
    },
]

SIGHALAR: list[dict] = [
    {
        **entry,
        "norm": normalize(entry["sigha"]),
        "kisaltmalar_norm": [normalize(k) for k in entry["kisaltmalar"]],
    }
    for entry in _RAW_SIGHALAR
]

# Hızlı eşleme sözlükleri: normalize biçim veya kısaltma -> SIGHALAR girdisi
_BY_NORM: dict[str, dict] = {}
for _entry in SIGHALAR:
    _BY_NORM[_entry["norm"]] = _entry
    for _kn in _entry["kisaltmalar_norm"]:
        if _kn and _kn not in _BY_NORM:
            _BY_NORM[_kn] = _entry


def classify_sigha(sigha: str | None) -> dict | None:
    """Verilen sîga veya kısaltmanın SIGHALAR kaydını döndürür; bilinmiyorsa None."""
    if not sigha:
        return None
    key = normalize(sigha)
    if key in _BY_NORM:
        return _BY_NORM[key]
    # Baştaki 'و' / 'ف' bağlaçlı yazımlar (ör. وحدثنا، فأخبرنا)
    if len(key) > 2 and key[0] in ("و", "ف") and key[1:] in _BY_NORM:
        return _BY_NORM[key[1:]]
    return None


def canonical_sigha(sigha: str | None) -> str | None:
    """Kısaltma veya harekeli sîgayı kanonik biçime çevirir (ör. ثنا -> حدثنا)."""
    entry = classify_sigha(sigha)
    return entry["sigha"] if entry else (sigha.strip() if sigha and sigha.strip() else None)


def is_tasrih(sigha: str | None) -> bool:
    """Sîga doğrudan semâ/ihbar tasrîhi içeriyor mu?"""
    entry = classify_sigha(sigha)
    return bool(entry and entry["tasrih"])
