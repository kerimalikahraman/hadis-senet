"""SQLite FTS5 trigram tabanlı hadis metni / isnadı arama aracı.

Girdi hadis_mcp.normalize.normalize() ile normalize edilir.
3 karakterden kısa sorgularda FTS5 trigram sonuç döndürmeyeceğinden LIKE aramasına düşer.
Orijinal (harekeli) isnad ve metin ön izlemesi ile kaynak bilgisi döndürür.
"""
from __future__ import annotations

import sqlite3

from hadis_mcp import db
from hadis_mcp.normalize import normalize

_PREVIEW_LEN = 220


def _preview(text: str | None, max_len: int = _PREVIEW_LEN) -> str:
    if not text:
        return ""
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def _escape_fts_phrase(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _format_rows(rows: list[sqlite3.Row]) -> tuple[list[dict], set[str]]:
    sonuclar: list[dict] = []
    sources: set[str] = set()
    for row in rows:
        src = row["kaynak"]
        if src:
            sources.add(src)
        sonuclar.append(
            {
                "hadith_id": int(row["id"]),
                "kitap": row["kitap"],
                "bab": row["bab"],
                "no": row["no"],
                "isnad_onizleme": _preview(row["isnad_ham"]),
                "metin_onizleme": _preview(row["metin_ham"]),
                "kaynak": src,
            }
        )
    return sonuclar, sources


def search_hadith(
    sorgu: str,
    kitap: str | None = None,
    limit: int = 10,
    conn: sqlite3.Connection | None = None,
) -> dict:
    """Hadis metni veya isnadında arama yapar (FTS5 trigram, <3 karakterde LIKE)."""
    q_norm = normalize(sorgu)
    if not q_norm:
        return {
            "sorgu_norm": "",
            "arama_yontemi": "bos_sorgu",
            "toplam": 0,
            "sonuclar": [],
            "kaynak": "veri_yok",
        }

    eff_limit = max(1, min(int(limit), 100))
    own_conn = conn is None
    if own_conn:
        conn = db.connect()

    try:
        kitap_filter = kitap.strip() if kitap and kitap.strip() else None

        if len(q_norm) < 3:
            # 3 harften kısa sorgular FTS5 trigram indeksinde çalışmaz -> LIKE yedeği
            like_pat = f"%{q_norm}%"
            sql = """
                SELECT id, kitap, bab, no, isnad_ham, metin_ham, kaynak
                FROM hadith
                WHERE (metin_norm LIKE ? OR isnad_norm LIKE ?)
            """
            params: list = [like_pat, like_pat]
            if kitap_filter:
                sql += " AND LOWER(kitap) = LOWER(?)"
                params.append(kitap_filter)
            sql += " ORDER BY id ASC LIMIT ?"
            params.append(eff_limit)

            rows = conn.execute(sql, params).fetchall()
            method = "like"
        else:
            # Önce tam normalize öbek için FTS5 trigram araması
            fts_query = _escape_fts_phrase(q_norm)
            sql = """
                SELECT h.id, h.kitap, h.bab, h.no, h.isnad_ham, h.metin_ham, h.kaynak
                FROM hadith_fts f
                JOIN hadith h ON h.id = f.rowid
                WHERE hadith_fts MATCH ?
            """
            params = [fts_query]
            if kitap_filter:
                sql += " AND LOWER(h.kitap) = LOWER(?)"
                params.append(kitap_filter)
            sql += " ORDER BY bm25(hadith_fts) ASC, h.id ASC LIMIT ?"
            params.append(eff_limit)

            rows = conn.execute(sql, params).fetchall()
            method = "fts5_trigram"

            # Bitişik öbek sonuç vermezse, çok kelimeli sorguda kelime-bazlı FTS5 AND dene
            tokens = q_norm.split()
            if not rows and len(tokens) > 1:
                long_tokens = [t for t in tokens if len(t) >= 3]
                short_tokens = [t for t in tokens if len(t) < 3]
                if long_tokens:
                    fts_and = " ".join(_escape_fts_phrase(t) for t in long_tokens)
                    sql_and = """
                        SELECT h.id, h.kitap, h.bab, h.no, h.isnad_ham, h.metin_ham, h.kaynak
                        FROM hadith_fts f
                        JOIN hadith h ON h.id = f.rowid
                        WHERE hadith_fts MATCH ?
                    """
                    params_and: list = [fts_and]
                    for st in short_tokens:
                        sql_and += " AND (h.metin_norm LIKE ? OR h.isnad_norm LIKE ?)"
                        params_and.extend([f"%{st}%", f"%{st}%"])
                    if kitap_filter:
                        sql_and += " AND LOWER(h.kitap) = LOWER(?)"
                        params_and.append(kitap_filter)
                    sql_and += " ORDER BY bm25(hadith_fts) ASC, h.id ASC LIMIT ?"
                    params_and.append(eff_limit)
                    rows = conn.execute(sql_and, params_and).fetchall()

        sonuclar, sources = _format_rows(rows)
        return {
            "sorgu_norm": q_norm,
            "arama_yontemi": method,
            "toplam": len(sonuclar),
            "sonuclar": sonuclar,
            "kaynak": ", ".join(sorted(sources)) if sources else "veri_yok",
        }
    finally:
        if own_conn:
            conn.close()


def register(mcp) -> None:
    """search_hadith aracını MCP sunucusuna kaydeder."""

    def search_hadith_tool(
        sorgu: str,
        kitap: str | None = None,
        limit: int = 10,
    ) -> dict:
        return search_hadith(sorgu=sorgu, kitap=kitap, limit=limit)

    mcp.tool(
        name="search_hadith",
        description=(
            "Hadis metni (متن) veya isnadında (سند) Arapça arama yapar. "
            "Sorgu otomatik normalize edilir (hareke/tatvil ve elif/ye/te-i merbuta birleştirmesi). "
            "SQLite FTS5 trigram indeksini kullanır; 3 harften kısa sorgularda LIKE aramasına düşer. "
            "İsteğe bağlı olarak kitap ile filtrelenebilir: Kütüb-i Sitte ('bukhari', 'muslim', 'abudavud', 'tirmizi', 'nesai', 'ibnmace'), "
            "'muvatta', 'ahmed', 'darimi', 'tayalisi', 'abdurrezzak', 'humeydi', 'ibnebiseybe', 'bezzar', 'nesai_kubra', "
            "'ebuyala', 'ibnhuzeyme', 'ibnhibban', 'taberani_kebir', 'taberani_evsat', 'taberani_sagir', 'darekutni', "
            "'hakim', 'beyhaki'. Kütüb-i Tis'a dışındaki kitaplar (kaynak: openiti_hadis) harekesizdir. "
            "Aday rivayetlerin hadith_id, kitap, bab, no, harekeli isnad/metin ön izlemesi ve kaynak bilgisini döndürür."
        ),
    )(search_hadith_tool)
