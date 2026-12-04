"""Kur'ân-ı Kerîm'de arama: Arapça metinde ya da herhangi bir dildeki mealde.

- Arap harfli sorgu (meal/dil verilmemişse): ayet metninde (normalize, harekesiz) aranır; sonuç yoksa
  Arap yazılı meallerde (Farsça, Urduca) aranır.
- Diğer sorgular: meallerde aranır. 'meal' (ör. 'tr.yazir', 'en.sahih' ya da virgüllü liste) veya
  'dil' (ör. 'tr', 'en', 'de') ile sınırlanabilir; verilmezse tüm meallerde.
FTS5 trigram; 3 karakterden kısa sorguda LIKE. Her sonuçta Osmânî hat metin, varsayılan meal
(Elmalılı) ve eşleşen meal döner.
"""
from __future__ import annotations

import re
import sqlite3

from hadis_mcp import db
from hadis_mcp.normalize import normalize, normalize_meal

_ARABIC = re.compile(r"[؀-ۿ]")


def _phrase(t: str) -> str:
    return '"' + t.replace('"', '""') + '"'


def _ayet_dict(row: sqlite3.Row) -> dict:
    return {
        "ayet_id": int(row["id"]),
        "sure": int(row["sure"]),
        "sure_adi": row["ad_ar"],
        "sure_adi_latin": row["ad_latin"],
        "ayet": int(row["ayet"]),
        "metin": row["metin_ham"],
        "meal": row["meal"],
        "meal_id": (row["meal_kaynak"] or "").removeprefix("tanzil:") or None,
        "cuz": row["cuz"],
        "sayfa": row["sayfa"],
        "secde": row["secde"],
        "kaynak": row["kaynak"] + (f"; meal: {row['meal_kaynak']}" if row["meal_kaynak"] else ""),
    }


_SELECT = """
    SELECT a.id, a.sure, a.ayet, a.metin_ham, a.meal, a.meal_kaynak, a.cuz, a.sayfa, a.secde, a.kaynak,
           s.ad_ar, s.ad_latin
    FROM ayet a JOIN sure s ON s.no = a.sure
"""


def meal_sec(conn: sqlite3.Connection, meal: str | None = None, dil: str | None = None) -> list[str]:
    """meal: 'tr.yazir' | 'tr.yazir,en.sahih' | 'en' (dil kodu) | 'hepsi'; dil: 'tr,en'. Boşsa []: kısıt yok."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='meal_kaynak'").fetchone():
        return []
    tum = {r[0]: r[1] for r in conn.execute("SELECT meal_id, dil FROM meal_kaynak")}
    secim: list[str] = []
    for parca in [p.strip() for p in f"{meal or ''},{dil or ''}".split(",") if p.strip()]:
        if parca in ("hepsi", "tumu", "all", "*"):
            return sorted(tum)
        if parca in tum:
            secim.append(parca)
        else:
            secim.extend(sorted(m for m, d in tum.items() if d == parca))
    return list(dict.fromkeys(secim))


def search_quran(
    sorgu: str,
    sure: int | None = None,
    meal: str | None = None,
    dil: str | None = None,
    limit: int = 10,
    conn: sqlite3.Connection | None = None,
) -> dict:
    arapca = bool(_ARABIC.search(sorgu or ""))
    own = conn is None
    if own:
        conn = db.connect()
    try:
        bos = {"sorgu_norm": "", "alan": None, "arama_yontemi": "bos_sorgu", "toplam": 0, "sonuclar": [],
               "kaynak": "veri_yok"}
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='ayet'").fetchone():
            return {**bos, "arama_yontemi": "tablo_yok"}
        eff_limit = max(1, min(int(limit), 100))
        sure_sql, sure_par = ("", []) if sure is None else (" AND a.sure = ?", [int(sure)])
        mealler = meal_sec(conn, meal, dil)
        if (meal or dil) and not mealler:
            return {**bos, "arama_yontemi": "meal_yok", "hata": f"meal/dil bulunamadı: {meal or dil}",
                    "mevcut_mealler": [r[0] for r in conn.execute("SELECT meal_id FROM meal_kaynak ORDER BY meal_id")]}

        if arapca and not (meal or dil):
            q = normalize(sorgu)
            if not q:
                return bos
            rows, yontem = _ara(conn, q, "ayet", sure_sql, sure_par, [], eff_limit)
            if rows:
                return _sonuc(q, "ayet_metni", yontem, [_ayet_dict(r) for r in rows])
            # Farsça/Urduca gibi Arap yazılı meallerde dene
            mealler = [m for (m,) in conn.execute(
                "SELECT meal_id FROM meal_kaynak WHERE dil IN ('fa','ur','ar')")] if _tablo(conn, "meal") else []
            if not mealler:
                return _sonuc(q, "ayet_metni", yontem, [])

        q = normalize_meal(sorgu)
        if not q:
            return bos
        if not _tablo(conn, "meal"):
            return {**bos, "arama_yontemi": "tablo_yok"}
        rows, yontem = _ara(conn, q, "meal", sure_sql, sure_par, mealler, eff_limit * 5)
        sonuclar: dict[int, dict] = {}
        for r in rows:
            if r["id"] in sonuclar:
                sonuclar[r["id"]]["eslesen_mealler"].append(r["eslesen_meal_id"])
                continue
            if len(sonuclar) >= eff_limit:
                continue
            d = _ayet_dict(r)
            d["eslesen_meal"] = {"meal_id": r["eslesen_meal_id"], "metin": r["eslesen_metin"]}
            d["eslesen_mealler"] = [r["eslesen_meal_id"]]
            sonuclar[r["id"]] = d
        return _sonuc(q, "meal", yontem, list(sonuclar.values()), mealler)
    finally:
        if own:
            conn.close()


def _tablo(conn, ad: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (ad,)).fetchone() is not None


def _sonuc(q: str, alan: str, yontem: str, sonuclar: list[dict], mealler: list[str] | None = None) -> dict:
    out = {
        "sorgu_norm": q,
        "alan": alan,
        "arama_yontemi": yontem,
        "toplam": len(sonuclar),
        "sonuclar": sonuclar,
        "kaynak": "tanzil_quran" if sonuclar else "veri_yok",
    }
    if alan == "meal":
        out["aranan_mealler"] = mealler or "hepsi"
    return out


def _ara(conn, q: str, hedef: str, sure_sql: str, sure_par: list, mealler: list[str], limit: int):
    """hedef 'ayet': ayet_fts(metin_norm); 'meal': meal_fts. Önce bitişik öbek, sonra kelime-AND."""
    if hedef == "ayet":
        sec, fts, kol, join = _SELECT, "ayet_fts", "{metin_norm}: ", " JOIN ayet_fts f ON f.rowid = a.id"
        alan_like = "a.metin_norm"
        ek_sql, ek_par = "", []
    else:
        sec = _SELECT.replace(
            "SELECT a.id,", "SELECT m.meal_id AS eslesen_meal_id, m.metin AS eslesen_metin, a.id,"
        ).replace("FROM ayet a", "FROM meal m JOIN ayet a ON a.id = m.ayet_id")
        fts, kol, join = "meal_fts", "", " JOIN meal_fts f ON f.rowid = m.id"
        alan_like = "m.metin_norm"
        ek_sql = f" AND m.meal_id IN ({','.join('?' * len(mealler))})" if mealler else ""
        ek_par = list(mealler)
    if len(q) < 3:
        sql = sec + f" WHERE {alan_like} LIKE ?{ek_sql}{sure_sql} ORDER BY a.id LIMIT ?"
        return conn.execute(sql, [f"%{q}%", *ek_par, *sure_par, limit]).fetchall(), "like"
    sql = sec + join + f" WHERE {fts} MATCH ?{ek_sql}{sure_sql} ORDER BY bm25({fts}), a.id LIMIT ?"
    rows = conn.execute(sql, [kol + _phrase(q), *ek_par, *sure_par, limit]).fetchall()
    if rows:
        return rows, "fts5_trigram"
    tokens = q.split()
    uzun = [t for t in tokens if len(t) >= 3]
    kisa = [t for t in tokens if len(t) < 3]
    if len(tokens) > 1 and uzun:
        match = kol + "(" + " AND ".join(_phrase(t) for t in uzun) + ")"
        sql = sec + join + f" WHERE {fts} MATCH ?"
        par: list = [match]
        for t in kisa:
            sql += f" AND {alan_like} LIKE ?"
            par.append(f"%{t}%")
        sql += f"{ek_sql}{sure_sql} ORDER BY bm25({fts}), a.id LIMIT ?"
        return conn.execute(sql, [*par, *ek_par, *sure_par, limit]).fetchall(), "fts5_trigram_kelime"
    return [], "fts5_trigram"


def list_meals(conn: sqlite3.Connection | None = None) -> dict:
    own = conn is None
    if own:
        conn = db.connect()
    try:
        if not _tablo(conn, "meal_kaynak"):
            return {"mealler": [], "kaynak": "veri_yok"}
        rows = conn.execute(
            "SELECT meal_id, dil, dil_adi, ad, mutercim, varsayilan, kaynak FROM meal_kaynak ORDER BY dil, meal_id"
        ).fetchall()
        return {"mealler": [dict(r) | {"varsayilan": bool(r["varsayilan"])} for r in rows],
                "kaynak": "tanzil_quran (tanzil.net/trans; ticari olmayan kullanım)"}
    finally:
        if own:
            conn.close()


def register(mcp) -> None:
    def search_quran_tool(
        sorgu: str, sure: int | None = None, meal: str | None = None, dil: str | None = None, limit: int = 10
    ) -> dict:
        return search_quran(sorgu=sorgu, sure=sure, meal=meal, dil=dil, limit=limit)

    def list_meals_tool() -> dict:
        return list_meals()

    mcp.tool(
        name="search_quran",
        description=(
            "Kur'ân-ı Kerîm'de arama yapar; her dilde çalışır. Arapça sorgu ayet metninde (hareke ve elif/ye/"
            "te-i merbuta farkı gözetmeden) aranır. Diğer dillerdeki sorgular meallerde aranır (büyük/küçük harf "
            "ve aksan farkı gözetmeden): 'meal' (ör. 'tr.yazir', 'en.sahih', virgüllü liste) ya da 'dil' "
            "(ör. 'tr', 'en', 'de', 'fr', 'ru', 'fa', 'ur', 'id', 'bs', 'az') ile sınırlanabilir; verilmezse tüm "
            "meallerde aranır. Mevcut mealler için list_meals. İsteğe bağlı 'sure' (1-114). Sonuçta sure/ayet, "
            "Osmânî hat harekeli metin, varsayılan meal (Elmalılı), eşleşen meal, cüz, sayfa ve kaynak döner. "
            "Kaynak: Tanzil (tanzil.net)."
        ),
    )(search_quran_tool)
    mcp.tool(
        name="list_meals",
        description="Veri tabanındaki Kur'an meallerini (meal_id, dil, mütercim, varsayılan) listeler. Kaynak: Tanzil.",
    )(list_meals_tool)
