"""Ayet–hadis bağları (Tur 8): ayah_hadiths (ayetten hadislere) ve hadith_ayahs (hadisten ayetlere).

Bağlar etl/ayet_hadis_link.py ile otomatik metin eşleşmesinden üretilir; tefsir hükmü değil, kanıttır.
tur: iktibas (hadis metninde ayet kesiti geçiyor) | bab (bab başlığında geçiyor) | sure_adi (sure adıyla anılıyor)
guven: yuksek | orta | dusuk (kural: etl/ayet_hadis_link.guven_ata)
"""
from __future__ import annotations

import sqlite3

from hadis_mcp import db
from hadis_mcp.tools.search_hadith import _preview

GUVEN_SIRA = {"yuksek": 0, "orta": 1, "dusuk": 2}
_KUTUB_SITTE = ("bukhari", "muslim", "abudavud", "tirmizi", "nesai", "ibnmace")


def _tablo_var(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name='ayet_hadis'").fetchone() is not None


def _guven_kosul(min_guven: str) -> tuple[str, list]:
    esik = GUVEN_SIRA.get(min_guven, 1)
    izinli = [g for g, s in GUVEN_SIRA.items() if s <= esik]
    return f"l.guven IN ({','.join('?' * len(izinli))})", izinli


def ayah_hadiths(
    sure: int,
    ayet: int | None = None,
    min_guven: str = "orta",
    kitap: str | None = None,
    limit: int = 20,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """Bir ayete (ya da ayet verilmezse sureye) bağlı hadisler."""
    own = conn is None
    if own:
        conn = db.connect()
    try:
        if not _tablo_var(conn):
            return {"toplam": 0, "sonuclar": [], "kaynak": "veri_yok", "hata": "ayet_hadis tablosu yok"}
        kosul, par = _guven_kosul(min_guven)
        where = "l.sure = ?"
        wpar: list = [int(sure)]
        if ayet is not None:
            where += " AND l.ayet = ?"
            wpar.append(int(ayet))
        if kitap:
            where += " AND h.kitap = ?"
            wpar.append(kitap)
        dagilim = {
            r[0]: r[1]
            for r in conn.execute(
                f"SELECT l.guven, COUNT(DISTINCT l.hadith_id) FROM ayet_hadis l JOIN hadith h ON h.id = l.hadith_id "
                f"WHERE {where} GROUP BY l.guven",
                wpar,
            )
        }
        eff = max(1, min(int(limit), 200))
        ks = ",".join("?" * len(_KUTUB_SITTE))
        rows = conn.execute(
            f"""
            SELECT l.hadith_id, l.sure, l.ayet, l.tur, l.guc, l.kesit, l.ayet_kelime, l.isaret, l.esdeger, l.guven,
                   h.kitap, h.no, h.bab, h.isnad_ham, h.metin_ham, h.kaynak
            FROM ayet_hadis l JOIN hadith h ON h.id = l.hadith_id
            WHERE {where} AND {kosul}
            ORDER BY CASE l.guven WHEN 'yuksek' THEN 0 WHEN 'orta' THEN 1 ELSE 2 END,
                     CASE WHEN h.kitap IN ({ks}) THEN 0 ELSE 1 END,
                     COALESCE(l.kesit, 0) DESC, h.id
            LIMIT ?
            """,
            [*wpar, *par, *_KUTUB_SITTE, eff],
        ).fetchall()
        sonuclar = [
            {
                "hadith_id": r["hadith_id"],
                "kitap": r["kitap"],
                "no": r["no"],
                "bab": r["bab"],
                "ayet": f"{r['sure']}:{r['ayet']}" if r["ayet"] else f"{r['sure']} (sure geneli)",
                "bag": {
                    "tur": r["tur"], "guc": r["guc"], "kesit_kelime": r["kesit"], "ayet_kelime": r["ayet_kelime"],
                    "alinti_isareti": bool(r["isaret"]), "esdeger_ayet": r["esdeger"], "guven": r["guven"],
                },
                "isnad_onizleme": _preview(r["isnad_ham"]),
                "metin_onizleme": _preview(r["metin_ham"], 300),
                "kaynak": r["kaynak"],
            }
            for r in rows
        ]
        return {
            "sure": int(sure),
            "ayet": ayet,
            "min_guven": min_guven,
            "hadis_sayisi_guvene_gore": dagilim,
            "toplam": len(sonuclar),
            "sonuclar": sonuclar,
            "kaynak": "ayet_hadis (otomatik:ngram); hadis: " + (", ".join(sorted({s["kaynak"] for s in sonuclar})) or "veri_yok"),
        }
    finally:
        if own:
            conn.close()


def hadith_ayahs(
    hadith_id: int,
    min_guven: str = "dusuk",
    conn: sqlite3.Connection | None = None,
) -> dict:
    """Bir hadiste geçen / hadisin bağlı olduğu ayetler."""
    own = conn is None
    if own:
        conn = db.connect()
    try:
        if not _tablo_var(conn):
            return {"toplam": 0, "ayetler": [], "kaynak": "veri_yok", "hata": "ayet_hadis tablosu yok"}
        h = conn.execute("SELECT id, kitap, no, kaynak FROM hadith WHERE id = ?", (int(hadith_id),)).fetchone()
        if h is None:
            return {"toplam": 0, "ayetler": [], "kaynak": "veri_yok", "hata": f"hadis yok: {hadith_id}"}
        kosul, par = _guven_kosul(min_guven)
        rows = conn.execute(
            f"""
            SELECT l.sure, l.ayet, l.tur, l.guc, l.kesit, l.ayet_kelime, l.isaret, l.esdeger, l.guven,
                   s.ad_ar, s.ad_latin, a.metin_ham, a.meal, a.meal_kaynak
            FROM ayet_hadis l JOIN sure s ON s.no = l.sure LEFT JOIN ayet a ON a.id = l.ayet_id
            WHERE l.hadith_id = ? AND {kosul}
            ORDER BY CASE l.guven WHEN 'yuksek' THEN 0 WHEN 'orta' THEN 1 ELSE 2 END, l.sure, l.ayet
            """,
            [int(hadith_id), *par],
        ).fetchall()
        ayetler = [
            {
                "sure": r["sure"], "sure_adi": r["ad_ar"], "sure_adi_latin": r["ad_latin"],
                "ayet": r["ayet"] or None,
                "metin": r["metin_ham"], "meal": r["meal"],
                "bag": {
                    "tur": r["tur"], "guc": r["guc"], "kesit_kelime": r["kesit"], "ayet_kelime": r["ayet_kelime"],
                    "alinti_isareti": bool(r["isaret"]), "esdeger_ayet": r["esdeger"], "guven": r["guven"],
                },
            }
            for r in rows
        ]
        return {
            "hadis": {"id": h["id"], "kitap": h["kitap"], "no": h["no"], "kaynak": h["kaynak"]},
            "toplam": len(ayetler),
            "ayetler": ayetler,
            "kaynak": "ayet_hadis (otomatik:ngram); ayet: tanzil_quran" if ayetler else "veri_yok",
        }
    finally:
        if own:
            conn.close()


def register(mcp) -> None:
    def ayah_hadiths_tool(
        sure: int, ayet: int | None = None, min_guven: str = "orta", kitap: str | None = None, limit: int = 20
    ) -> dict:
        return ayah_hadiths(sure=sure, ayet=ayet, min_guven=min_guven, kitap=kitap, limit=limit)

    def hadith_ayahs_tool(hadith_id: int, min_guven: str = "dusuk") -> dict:
        return hadith_ayahs(hadith_id=hadith_id, min_guven=min_guven)

    aciklama_ortak = (
        "Bağlar otomatik metin eşleşmesidir (tefsir hükmü değil): tur 'iktibas' (hadis metninde ayet kesiti geçiyor), "
        "'bab' (musannif rivayeti ayetin geçtiği bab başlığı altına koymuş), 'sure_adi' (hadis sureyi adıyla anıyor). "
        "guven: 'yuksek' (ayetin tamamı, alıntı işaretli kesit ya da bab), 'orta', 'dusuk' (kısa/kalıp ifade; "
        "zikir ve dua kalıpları burada kalır). "
    )
    mcp.tool(
        name="ayah_hadiths",
        description=(
            "Bir ayete (sure + ayet) ya da ayet verilmezse sureye bağlı hadisleri getirir. " + aciklama_ortak
            + "Varsayılan min_guven='orta'; 'dusuk' ile tümü. kitap ile süzülebilir. Sonuçlar güvene, sonra "
            "Kütüb-i Sitte önceliğine göre sıralanır; güven düzeyine göre hadis sayıları da döner."
        ),
    )(ayah_hadiths_tool)
    mcp.tool(
        name="hadith_ayahs",
        description=(
            "Bir hadiste (hadith_id) geçen ya da hadisin bağlı olduğu ayetleri, Osmânî hat metin ve varsayılan "
            "meal (Elmalılı) ile getirir. " + aciklama_ortak + "Varsayılan min_guven='dusuk' (tümü)."
        ),
    )(hadith_ayahs_tool)
