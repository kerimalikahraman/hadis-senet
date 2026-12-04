"""Sure/ayet numarasıyla (veya sure adıyla) ayet getirir."""
from __future__ import annotations

import re
import sqlite3

from rapidfuzz import fuzz

from hadis_mcp import db
from hadis_mcp.normalize import normalize, normalize_latin
from hadis_mcp.tools.search_quran import _SELECT, _ayet_dict, meal_sec

_AZAMI_AYET = 300  # en uzun sure (Bakara) 286 ayet


def _latin_anahtar(ad: str, dh: str = "z") -> str:
    """Transliterasyon farklarını katlar: 'Al-Baqara' ~ 'Bakara', 'An-Noor' ~ 'Nur', 'Yaseen' ~ 'Yasin'.
    dh: Tanzil'in 'dh' yazımı Türkçede ذ için z (Zâriyât), ض için d (Duhâ) olur; ikisi de denenir."""
    t = normalize_latin(ad)
    t = re.sub(r"\bsure(si)?\b", " ", t).strip()
    t = re.sub(r"^(aal i|al i|ali|aal|ash|a[lnstdrz])\s+", "", t)  # harf-i tarif / Âl-i
    t = t.replace(" ", "")
    for x, y in (("oo", "u"), ("ee", "i"), ("kh", "h"), ("gh", "g"), ("sh", "s"), ("dh", dh),
                 ("q", "k"), ("w", "v"), ("j", "c"), ("ou", "u")):
        t = t.replace(x, y)
    return re.sub(r"(.)\1+", r"\1", t)  # ikiz harfler


def _iskelet(anahtar: str) -> str:
    """Ünlüler (y dâhil) atılmış iskelet: 'kehf' ~ 'kahf', 'leyl' ~ 'lail'."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouy]", "", anahtar))


def _benzerlik(k: str, aday: str) -> float:
    return max(
        max(fuzz.ratio(k, ak), 0.95 * fuzz.ratio(_iskelet(k), _iskelet(ak)))
        for ak in {_latin_anahtar(aday, "z"), _latin_anahtar(aday, "d")}
    )


def _sure_bul(conn: sqlite3.Connection, sure: int | str) -> sqlite3.Row | list[sqlite3.Row] | None:
    """Tek eşleşmede satırı, belirsizlikte aday listesini, hiç yoksa None döndürür."""
    s = str(sure).strip()
    m = re.fullmatch(r"(?:sure|sura|surah)?\s*(\d+)", s, re.I)
    if m:
        return conn.execute("SELECT * FROM sure WHERE no = ?", (int(m.group(1)),)).fetchone()
    sureler = conn.execute("SELECT * FROM sure ORDER BY no").fetchall()
    ar = normalize(s)
    ar_tarifsiz = ar[2:] if ar.startswith("ال") else ar
    for r in sureler:
        n = normalize(r["ad_ar"])
        if n == ar or (n.startswith("ال") and n[2:] == ar_tarifsiz):
            return r
    k = _latin_anahtar(s)
    if not k:
        return None
    puanli = sorted(((_benzerlik(k, r["ad_latin"] or ""), r) for r in sureler), key=lambda x: -x[0])
    (p1, r1), (p2, _) = puanli[0], puanli[1]
    if p1 >= 99 or (p1 >= 80 and p1 - p2 >= 12):
        return r1
    adaylar = [r for p, r in puanli[:3] if p >= 60]
    return adaylar or None


def get_ayah(
    sure: int | str,
    ayet: int | None = None,
    bitis: int | None = None,
    meal: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """sure: numara (1-114) ya da ad (Arapça, Tanzil transliterasyonu ya da Türkçe yazım).
    ayet verilmezse surenin tamamı; bitis verilirse ayet..bitis aralığı döner.
    meal: ek mealler (meal_id, dil kodu, virgüllü liste ya da 'hepsi')."""
    own = conn is None
    if own:
        conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='sure'").fetchone():
            return {"hata": "Kur'an tabloları yok", "kaynak": "veri_yok"}
        s = _sure_bul(conn, sure)
        if s is None:
            return {"hata": f"sure bulunamadı: {sure}", "kaynak": "veri_yok"}
        if isinstance(s, list):
            return {
                "hata": f"sure adı belirsiz: {sure}",
                "adaylar": [{"no": r["no"], "ad_ar": r["ad_ar"], "ad_latin": r["ad_latin"]} for r in s],
                "kaynak": "tanzil_quran",
            }
        bas = 1 if ayet is None else int(ayet)
        son = s["ayet_sayisi"] if ayet is None else int(bitis if bitis is not None else ayet)
        son = min(son, s["ayet_sayisi"], bas + _AZAMI_AYET - 1)
        if bas < 1 or bas > s["ayet_sayisi"] or son < bas:
            return {"hata": f"{s['no']}. surede {s['ayet_sayisi']} ayet var; istenen {bas}-{son}", "kaynak": "veri_yok"}
        rows = conn.execute(_SELECT + " WHERE a.sure = ? AND a.ayet BETWEEN ? AND ? ORDER BY a.ayet",
                            (s["no"], bas, son)).fetchall()
        ayetler = [_ayet_dict(r) for r in rows]
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='ayet_hadis'").fetchone():
            sayim = dict(conn.execute(
                "SELECT ayet, COUNT(DISTINCT hadith_id) FROM ayet_hadis WHERE sure = ? AND ayet BETWEEN ? AND ? "
                "AND guven IN ('yuksek','orta') GROUP BY ayet",
                (s["no"], bas, son),
            ).fetchall())
            for a in ayetler:
                a["hadis_bag_sayisi"] = sayim.get(a["ayet"], 0)  # ayah_hadiths ile ayrıntı
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='tefsir'").fetchone():
            tg = conn.execute(
                "SELECT tefsir_id, ayet_bas, ayet_son, length(metin) FROM tefsir WHERE sure = ? AND ayet_bas > 0 "
                "AND ayet_son >= ? AND ayet_bas <= ? ORDER BY tefsir_id, ayet_bas", (s["no"], bas, son)).fetchall()
            for a in ayetler:
                a["tefsir"] = [  # ayrıntı: get_tafsir
                    {"tefsir_id": t[0], "ayet_grubu": f"{s['no']}:{t[1]}-{t[2]}", "karakter": t[3]}
                    for t in tg if t[1] <= a["ayet"] <= t[2]
                ]
        if meal:
            secim = meal_sec(conn, meal)
            if not secim:
                return {"hata": f"meal/dil bulunamadı: {meal}", "kaynak": "veri_yok",
                        "mevcut_mealler": [r[0] for r in conn.execute("SELECT meal_id FROM meal_kaynak ORDER BY 1")]}
            ek = conn.execute(
                f"""SELECT m.ayet_id, m.meal_id, k.dil, k.ad, m.metin FROM meal m JOIN meal_kaynak k USING (meal_id)
                    WHERE m.ayet_id BETWEEN ? AND ? AND m.meal_id IN ({','.join('?' * len(secim))})
                    ORDER BY k.dil, m.meal_id""",
                (ayetler[0]["ayet_id"], ayetler[-1]["ayet_id"], *secim),
            ).fetchall()
            for a in ayetler:
                a["mealler"] = [{"meal_id": r["meal_id"], "dil": r["dil"], "ad": r["ad"], "metin": r["metin"]}
                                for r in ek if r["ayet_id"] == a["ayet_id"]]
        return {
            "sure": {
                "no": s["no"], "ad_ar": s["ad_ar"], "ad_latin": s["ad_latin"], "ad_en": s["ad_en"],
                "ayet_sayisi": s["ayet_sayisi"], "nuzul": s["nuzul"], "nuzul_sirasi": s["nuzul_sirasi"],
            },
            "ayetler": ayetler,
            "kaynak": "tanzil_quran",
        }
    finally:
        if own:
            conn.close()


def register(mcp) -> None:
    def get_ayah_tool(sure: str, ayet: int | None = None, bitis: int | None = None, meal: str | None = None) -> dict:
        return get_ayah(sure=sure, ayet=ayet, bitis=bitis, meal=meal)

    mcp.tool(
        name="get_ayah",
        description=(
            "Kur'ân-ı Kerîm'den ayet getirir. 'sure' numara (1-114) veya ad olabilir (Arapça 'البقرة' ya da "
            "Tanzil transliterasyonu 'Al-Baqara'). 'ayet' verilmezse surenin tamamı, 'bitis' verilirse aralık döner. "
            "Osmânî hat harekeli metin, varsayılan meal (Elmalılı Hamdi Yazır), cüz, sayfa, secde, bağlı hadis sayısı "
            "ve sure künyesi (nüzul yeri/sırası) döner. Başka mealler için 'meal': meal_id ('en.sahih'), dil kodu "
            "('en', 'de', 'tr'), virgüllü liste ya da 'hepsi' (liste: list_meals). "
            "Kaynak: Tanzil (tanzil.net)."
        ),
    )(get_ayah_tool)
