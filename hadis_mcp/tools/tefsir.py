"""Tefsir araçları (Tur 10): get_tafsir (ayetin tefsiri) ve search_tafsir (tefsir metninde arama).

Şu an tek tefsir: 'elmalili' — Elmalılı Hamdi Yazır, Hak Dini Kur'an Dili (Türkiye Yazma Eserler Kurumu
tenkitli neşri). Tefsir ayet grupları hâlinde saklanır; bir ayetin tefsiri, onu içeren grubun metnidir.
Uzun gruplar (Fâtiha ~180 bin karakter) parça parça döner: baslangic/uzunluk ile sayfalanır.
"""
from __future__ import annotations

import sqlite3

from hadis_mcp import db
from hadis_mcp.normalize import normalize_meal

VARSAYILAN_TEFSIR = "elmalili"
_AZAMI_PARCA = 30000


def _tablo_var(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name='tefsir'").fetchone() is not None


def _kaynak(conn, tefsir_id: str) -> dict | None:
    r = conn.execute("SELECT * FROM tefsir_kaynak WHERE tefsir_id = ?", (tefsir_id,)).fetchone()
    return dict(r) if r else None


def get_tafsir(
    sure: int,
    ayet: int | None = None,
    tefsir: str = VARSAYILAN_TEFSIR,
    baslangic: int = 0,
    uzunluk: int = 8000,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """ayet verilmezse ya da 0 ise surenin giriş metni döner."""
    own = conn is None
    if own:
        conn = db.connect()
    try:
        if not _tablo_var(conn):
            return {"hata": "tefsir tablosu yok", "kaynak": "veri_yok"}
        kay = _kaynak(conn, tefsir)
        if kay is None:
            mevcut = [r[0] for r in conn.execute("SELECT tefsir_id FROM tefsir_kaynak")]
            return {"hata": f"tefsir yok: {tefsir}", "mevcut_tefsirler": mevcut, "kaynak": "veri_yok"}
        a = int(ayet or 0)
        r = conn.execute(
            "SELECT * FROM tefsir WHERE tefsir_id = ? AND sure = ? AND ? BETWEEN ayet_bas AND ayet_son "
            "ORDER BY ayet_bas LIMIT 1",
            (tefsir, int(sure), a),
        ).fetchone()
        if r is None:
            return {"hata": f"{sure}:{a} için tefsir kaydı yok", "kaynak": "veri_yok"}
        metin = r["metin"]
        bas = max(0, int(baslangic))
        uz = max(500, min(int(uzunluk), _AZAMI_PARCA))
        parca = metin[bas:bas + uz]
        son = bas + len(parca)
        gruplar = conn.execute(
            "SELECT ayet_bas, ayet_son FROM tefsir WHERE tefsir_id = ? AND sure = ? AND (ayet_bas > 0) = ? "
            "ORDER BY ayet_bas",
            (tefsir, int(sure), int(r["ayet_bas"] > 0)),
        ).fetchall()
        idx = [tuple(g) for g in gruplar].index((r["ayet_bas"], r["ayet_son"]))
        return {
            "tefsir": {"tefsir_id": tefsir, "ad": kay["ad"], "muellif": kay["muellif"], "nesir": kay["nesir"]},
            "sure": r["sure"],
            "ayet_grubu": "sure girişi" if r["ayet_bas"] == 0 else f"{r['sure']}:{r['ayet_bas']}-{r['ayet_son']}",
            "ayet_bas": r["ayet_bas"],
            "ayet_son": r["ayet_son"],
            "meal": r["meal"] if bas == 0 else None,
            "metin": parca,
            "toplam_karakter": len(metin),
            "baslangic": bas,
            "sonraki_baslangic": son if son < len(metin) else None,
            "onceki_grup": (f"{r['sure']}:{gruplar[idx - 1]['ayet_bas']}" if idx > 0 else None),
            "sonraki_grup": (f"{r['sure']}:{gruplar[idx + 1]['ayet_bas']}" if idx + 1 < len(gruplar) else None),
            "cilt": r["cilt"],
            "sayfa": f"{r['sayfa_bas']}-{r['sayfa_son']}",
            "orijinal_sayfa": r["orijinal_sayfa"],
            "kaynak": f"{kay['kaynak']} (cilt {r['cilt']}, s. {r['sayfa_bas']}-{r['sayfa_son']}); lisans: {kay['lisans']}",
        }
    finally:
        if own:
            conn.close()


def _alinti(metin: str, q: str, once: int = 200, sonra: int = 400) -> tuple[int, str]:
    """Eşleşmeyi içeren paragrafı bulup çevresinden alıntı verir (normalize metinde konum eşlemesi yerine
    paragraf + paragraf içi orantı: uzun metinlerde kaymayı önler)."""
    anahtarlar = [q] + [t for t in q.split() if len(t) >= 3]
    ofset = 0
    for paragraf in metin.split("\n"):
        pn = normalize_meal(paragraf)
        for a in anahtarlar:
            i = pn.find(a)
            if i >= 0:
                k = ofset + int(i * len(paragraf) / max(1, len(pn)))
                bas = max(0, k - once)
                return k, ("…" if bas > 0 else "") + metin[bas:k + sonra] + "…"
        ofset += len(paragraf) + 1
    return 0, metin[: once + sonra] + "…"


def search_tafsir(
    sorgu: str,
    sure: int | None = None,
    tefsir: str = VARSAYILAN_TEFSIR,
    limit: int = 10,
    conn: sqlite3.Connection | None = None,
) -> dict:
    q = normalize_meal(sorgu)
    own = conn is None
    if own:
        conn = db.connect()
    try:
        if not q or not _tablo_var(conn):
            return {"sorgu_norm": q, "toplam": 0, "sonuclar": [], "kaynak": "veri_yok"}
        eff = max(1, min(int(limit), 50))
        sure_sql, sure_par = ("", []) if sure is None else (" AND t.sure = ?", [int(sure)])
        if len(q) < 3:
            rows = conn.execute(
                f"SELECT t.* FROM tefsir t WHERE t.metin_norm LIKE ? AND t.tefsir_id = ?{sure_sql} "
                "ORDER BY t.sure, t.ayet_bas LIMIT ?", [f"%{q}%", tefsir, *sure_par, eff]).fetchall()
        else:
            ifade = '"' + q.replace('"', '""') + '"'
            rows = conn.execute(
                f"SELECT t.* FROM tefsir_fts f JOIN tefsir t ON t.id = f.rowid WHERE tefsir_fts MATCH ? "
                f"AND t.tefsir_id = ?{sure_sql} ORDER BY bm25(tefsir_fts), t.sure, t.ayet_bas LIMIT ?",
                [ifade, tefsir, *sure_par, eff]).fetchall()
            if not rows and len(q.split()) > 1:
                ve = " AND ".join('"' + t.replace('"', '""') + '"' for t in q.split() if len(t) >= 3)
                if ve:
                    rows = conn.execute(
                        f"SELECT t.* FROM tefsir_fts f JOIN tefsir t ON t.id = f.rowid WHERE tefsir_fts MATCH ? "
                        f"AND t.tefsir_id = ?{sure_sql} ORDER BY bm25(tefsir_fts), t.sure, t.ayet_bas LIMIT ?",
                        [ve, tefsir, *sure_par, eff]).fetchall()
        sonuclar = []
        for r in rows:
            k, alinti = _alinti(r["metin"], q)
            sonuclar.append({
                "sure": r["sure"],
                "ayet_grubu": "sure girişi" if r["ayet_bas"] == 0 else f"{r['sure']}:{r['ayet_bas']}-{r['ayet_son']}",
                "ayet_bas": r["ayet_bas"],
                "ayet_son": r["ayet_son"],
                "alinti": alinti,
                "konum": k,
                "cilt": r["cilt"],
                "sayfa": f"{r['sayfa_bas']}-{r['sayfa_son']}",
            })
        return {
            "sorgu_norm": q,
            "tefsir_id": tefsir,
            "toplam": len(sonuclar),
            "sonuclar": sonuclar,
            "kaynak": "yek_elmalili" if sonuclar else "veri_yok",
        }
    finally:
        if own:
            conn.close()


def register(mcp) -> None:
    def get_tafsir_tool(sure: int, ayet: int | None = None, baslangic: int = 0, uzunluk: int = 8000) -> dict:
        return get_tafsir(sure=sure, ayet=ayet, baslangic=baslangic, uzunluk=uzunluk)

    def search_tafsir_tool(sorgu: str, sure: int | None = None, limit: int = 10) -> dict:
        return search_tafsir(sorgu=sorgu, sure=sure, limit=limit)

    mcp.tool(
        name="get_tafsir",
        description=(
            "Elmalılı Hamdi Yazır'ın Hak Dini Kur'an Dili tefsirinden (tam metin, Türkiye Yazma Eserler Kurumu "
            "tenkitli neşri) bir ayetin tefsirini getirir. Tefsir ayet grupları hâlindedir; ayeti içeren grubun "
            "meali ve tefsir metni döner. ayet verilmez ya da 0 ise surenin giriş metni döner. Uzun metinler "
            "parça parça gelir: devamı için 'baslangic' = önceki yanıttaki 'sonraki_baslangic'. Cilt, sayfa ve "
            "ilk basımın sayfa aralığı da döner."
        ),
    )(get_tafsir_tool)
    mcp.tool(
        name="search_tafsir",
        description=(
            "Elmalılı tefsirinin tam metninde arama yapar (büyük/küçük harf, şapka ve Türkçe harf farkı "
            "gözetmeden). Eşleşen ayet grupları ve eşleşmenin çevresinden bir alıntı döner; tamamı için "
            "get_tafsir. İsteğe bağlı 'sure' ile sınırlanır."
        ),
    )(search_tafsir_tool)
