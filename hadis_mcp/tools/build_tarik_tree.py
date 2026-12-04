"""Aynı metnin farklı tariklerini bulup NetworkX çizgesinde birleştiren MCP aracı.

Adımlar:
    1. Hedef ``hadith_id`` kaydının ``metin_norm`` metninden FTS5 trigram sorgusu ile
       aday rivayetler bulunur.
    2. Adaylar ``rapidfuzz.fuzz.token_set_ratio`` ile ``METIN_BENZERLIK_ESIGI`` üzerinden süzülür.
    3. Eşleşen rivayetlerin ``isnad_link`` zincirleri ``hadis_mcp.graph`` ile
       ``hoca -> talebe`` yönlü bir NetworkX ``DiGraph`` üzerinde birleştirilir.
    4. Medâr adayları (gerekçeleriyle), Mermaid ``flowchart TD`` ve Graphviz DOT
       çıktıları üretilir.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from rapidfuzz import fuzz

from hadis_mcp import db
from hadis_mcp.graph import (
    build_tarik_digraph,
    find_medar_candidates,
    to_dot,
    to_mermaid,
)
from hadis_mcp.normalize import normalize, normalize_name

# ---------------------------------------------------------------------------
# Adlandırılmış metin benzerlik eşikleri
# ---------------------------------------------------------------------------
# rapidfuzz token_set_ratio benzerlik alt eşiği (0..100).
# WRatio kısa/uzun metin farkında partial_ratio'ya geçip ilgisiz metinleri eşliyordu
# (Buhârî 1'de 138 aday, 2'si doğru). token_set_ratio + FTS rank sırası, 3 bilinen
# metinde (innemel-a'mâl, men kezebe, büniye'l-İslâm) bilinen tariklerin tamamını buldu.
METIN_BENZERLIK_ESIGI: float = 70.0
# FTS5 trigram OR sorgusunda kullanılacak en fazla ayırt edici kelime sayısı.
MAX_FTS_KELIME: int = 12
# FTS5'ten çekilip rapidfuzz ile puanlanacak en fazla aday rivayet sayısı.
MAX_FTS_ADAY: int = 200
# Çok kısa metinlerde tesadüfi yüksek skoru önlemek için minimum karakter uzunluğu.
MIN_METIN_UZUNLUK: int = 6

NOT_METNI: str = "Bu bir hüküm değildir; kanıt özetidir."


def _build_fts_trigram_query(clean_text: str) -> str | None:
    """FTS5 trigram ``metin_norm`` sütun sorgusu üretir (en uzun ayırt edici kelimelerle)."""
    words = [w for w in clean_text.split() if len(w) >= 3]
    if not words:
        return None
    # Tekrarları kaldır, uzun kelimeleri öne al (daha ayırt edici)
    unique_words = list(dict.fromkeys(words))
    unique_words.sort(key=lambda w: (-len(w), w))
    selected = unique_words[:MAX_FTS_KELIME]
    quoted = ['"' + w.replace('"', "") + '"' for w in selected if w.replace('"', "")]
    if not quoted:
        return None
    return "metin_norm : (" + " OR ".join(quoted) + ")"


def _find_similar_hadiths(
    conn: sqlite3.Connection,
    target: dict[str, Any],
    benzerlik_esigi: float,
) -> list[dict[str, Any]]:
    """FTS5 trigram aday üretimi + rapidfuzz puanlaması ile benzer metinli tarikleri bulur."""
    target_id = target["id"]
    target_norm = target["metin_norm"] or normalize(target["metin_ham"])
    target_clean = normalize_name(target_norm)

    matched: dict[int, dict[str, Any]] = {
        target_id: {
            "id": target_id,
            "kitap": target["kitap"],
            "bab": target["bab"],
            "no": target["no"],
            "metin_ham": target["metin_ham"],
            "metin_norm": target_norm,
            "kaynak": target["kaynak"],
            "benzerlik_skoru": 100.0,
        }
    }

    if len(target_clean) >= MIN_METIN_UZUNLUK:
        fts_query = _build_fts_trigram_query(target_clean)
        if fts_query:
            try:
                rows = conn.execute(
                    """
                    SELECT h.id, h.kitap, h.bab, h.no, h.metin_ham, h.metin_norm, h.kaynak
                    FROM hadith_fts f
                    JOIN hadith h ON h.id = f.rowid
                    WHERE hadith_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_query, MAX_FTS_ADAY),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []

            for r in rows:
                cid = r["id"]
                if cid == target_id:
                    continue
                cand_norm = r["metin_norm"] or normalize(r["metin_ham"])
                cand_clean = normalize_name(cand_norm)
                if len(cand_clean) < MIN_METIN_UZUNLUK:
                    continue
                score = float(fuzz.token_set_ratio(target_clean, cand_clean))
                if score >= benzerlik_esigi:
                    matched[cid] = {
                        "id": cid,
                        "kitap": r["kitap"],
                        "bab": r["bab"],
                        "no": r["no"],
                        "metin_ham": r["metin_ham"],
                        "metin_norm": cand_norm,
                        "kaynak": r["kaynak"],
                        "benzerlik_skoru": round(score, 2),
                    }

    ordered = sorted(
        matched.values(),
        key=lambda x: (0 if x["id"] == target_id else 1, -x["benzerlik_skoru"], x["id"]),
    )
    return ordered


def _load_narrator_meta(
    conn: sqlite3.Connection, ravi_ids: set[int]
) -> dict[int, dict[str, Any]]:
    if not ravi_ids:
        return {}
    placeholders = ",".join("?" for _ in ravi_ids)
    rows = conn.execute(
        f"""
        SELECT ravi_id, tam_ad, vefat, tabaka, sehir, kaynak
        FROM narrator
        WHERE ravi_id IN ({placeholders})
        """,
        tuple(sorted(ravi_ids)),
    ).fetchall()
    return {int(r["ravi_id"]): dict(r) for r in rows}


def build_tarik_tree(
    hadith_id: int,
    conn: sqlite3.Connection | None = None,
    benzerlik_esigi: float = METIN_BENZERLIK_ESIGI,
) -> dict[str, Any]:
    """Bir hadisin metin benzerliğiyle diğer tariklerini bulup tarik ağacı ve medâr analizini üretir.

    Parametreler:
        hadith_id: Hedef ``hadith.id``.
        conn: İsteğe bağlı SQLite bağlantısı (None ise HADIS_DB üzerinden açılır).
        benzerlik_esigi: ``rapidfuzz.fuzz.token_set_ratio`` alt eşiği (varsayılan ``METIN_BENZERLIK_ESIGI``).

    Dönen sözlük:
        - ``hadith_id`` / ``hedef_hadis``: Hedef rivayet bilgileri
        - ``benzerlik_esigi``: Kullanılan eşik
        - ``yon``: ``"hoca -> talebe"``
        - ``tarikler``: Eşleşen rivayetler, benzerlik skorları ve ``isnad_link`` zincirleri
        - ``dugumler`` / ``kenarlar``: Birleştirilmiş çizge verileri
        - ``medar_adaylari``: Birden çok tarikin birleştiği/dallandığı ortak ravi adayları ve gerekçeleri
        - ``mermaid``: Geçerli Mermaid ``flowchart TD`` sözdizimi
        - ``dot``: Geçerli Graphviz DOT sözdizimi
        - ``kaynak``: Kullanılan veri tabanı kaynak kimlikleri
        - ``not``: ``"Bu bir hüküm değildir; kanıt özetidir."``
    """
    owns_conn = conn is None
    if owns_conn:
        conn = db.connect()

    try:
        target_row = conn.execute(
            "SELECT id, kitap, bab, no, metin_ham, metin_norm, kaynak FROM hadith WHERE id = ?",
            (hadith_id,),
        ).fetchone()
        if target_row is None:
            return {
                "hata": f"hadith_id={hadith_id} veri tabanında bulunamadı.",
                "hadith_id": hadith_id,
                "hedef_hadis": None,
                "benzerlik_esigi": benzerlik_esigi,
                "yon": "hoca -> talebe",
                "tarikler": [],
                "dugumler": [],
                "kenarlar": [],
                "medar_adaylari": [],
                "mermaid": 'flowchart TD\n    EMPTY["Hadis bulunamadı"]',
                "dot": 'digraph tarik_tree {\n    rankdir=TB;\n}',
                "kaynak": [],
                "not": NOT_METNI,
            }

        target = dict(target_row)
        similar = _find_similar_hadiths(conn, target, benzerlik_esigi=benzerlik_esigi)

        kaynaklar: set[str] = set()
        tarik_chains: list[dict[str, Any]] = []
        ravi_ids: set[int] = set()

        for h in similar:
            if h.get("kaynak"):
                kaynaklar.add(h["kaynak"])

            z_meta_rows = conn.execute(
                """
                SELECT zincir_no, tur, not_ham, kaynak
                FROM hadith_zincir
                WHERE hadith_id = ?
                ORDER BY zincir_no ASC
                """,
                (h["id"],),
            ).fetchall()
            z_meta = {int(r["zincir_no"]): dict(r) for r in z_meta_rows}
            for zm in z_meta.values():
                if zm.get("kaynak"):
                    kaynaklar.add(zm["kaynak"])

            link_rows = conn.execute(
                """
                SELECT zincir_no, sira, ham_ad, ravi_id, sigha, guven_skoru
                FROM isnad_link
                WHERE hadith_id = ?
                ORDER BY zincir_no ASC, sira ASC
                """,
                (h["id"],),
            ).fetchall()

            by_zincir: dict[int, list[dict[str, Any]]] = {}
            for r in link_rows:
                zno = int(r["zincir_no"])
                entry = {
                    "sira": r["sira"],
                    "ham_ad": r["ham_ad"],
                    "ravi_id": r["ravi_id"],
                    "sigha": r["sigha"],
                    "guven_skoru": r["guven_skoru"],
                }
                by_zincir.setdefault(zno, []).append(entry)
                if r["ravi_id"] is not None:
                    ravi_ids.add(int(r["ravi_id"]))

            if not by_zincir:
                zm0 = z_meta.get(0, {})
                tarik_chains.append(
                    {
                        "hadith_id": h["id"],
                        "zincir_no": 0,
                        "tur": zm0.get("tur", "ana"),
                        "not_ham": zm0.get("not_ham"),
                        "kitap": h["kitap"],
                        "no": h["no"],
                        "benzerlik_skoru": h["benzerlik_skoru"],
                        "kaynak": h["kaynak"],
                        "halka_sayisi": 0,
                        "halkalar": [],
                    }
                )
            else:
                for zno in sorted(by_zincir):
                    halkalar = by_zincir[zno]
                    zm = z_meta.get(zno, {})
                    tarik_chains.append(
                        {
                            "hadith_id": h["id"],
                            "zincir_no": zno,
                            "tur": zm.get("tur", "ana" if zno == 0 else "tahvil"),
                            "not_ham": zm.get("not_ham"),
                            "kitap": h["kitap"],
                            "no": h["no"],
                            "benzerlik_skoru": h["benzerlik_skoru"],
                            "kaynak": h["kaynak"],
                            "halka_sayisi": len(halkalar),
                            "halkalar": halkalar,
                        }
                    )

        narrator_meta = _load_narrator_meta(conn, ravi_ids)
        for info in narrator_meta.values():
            if info.get("kaynak"):
                kaynaklar.add(info["kaynak"])

        graph = build_tarik_digraph(tarik_chains, narrator_meta=narrator_meta)
        medar_adaylari = find_medar_candidates(graph)
        medar_id_set = {m["ravi_id"] for m in medar_adaylari}

        mermaid_str = to_mermaid(graph, medar_ids=medar_id_set)
        dot_str = to_dot(graph, medar_ids=medar_id_set)

        dugumler = []
        for node, nd in sorted(
            graph.nodes(data=True),
            key=lambda item: (0, item[0], "") if isinstance(item[0], int) else (1, 0, str(item[0])),
        ):
            tkeys = sorted(nd.get("tarik_keys") or {(hid, 0) for hid in nd["hadith_ids"]})
            dugumler.append(
                {
                    "id": node,
                    "ravi_id": nd["ravi_id"],
                    "tam_ad": nd["tam_ad"],
                    "vefat": nd["vefat"],
                    "tabaka": nd["tabaka"],
                    "sehir": nd["sehir"],
                    "cozulmus": nd["cozulmus"],
                    "tarik_sayisi": len(tkeys),
                    "hadith_idler": sorted(nd["hadith_ids"]),
                    "tarik_anahtarlari": [{"hadith_id": h, "zincir_no": z} for h, z in tkeys],
                    "hoca_sayisi": graph.in_degree(node),
                    "talebe_sayisi": graph.out_degree(node),
                    "medar_mi": nd["ravi_id"] in medar_id_set,
                    "kaynak": nd["kaynak"],
                }
            )

        kenarlar = []
        for u, v, ed in sorted(
            graph.edges(data=True),
            key=lambda e: (
                (0, e[0], "") if isinstance(e[0], int) else (1, 0, str(e[0])),
                (0, e[1], "") if isinstance(e[1], int) else (1, 0, str(e[1])),
            ),
        ):
            kenarlar.append(
                {
                    "hoca_id": u,
                    "talebe_id": v,
                    "sighalar": list(ed["sighalar"]),
                    "hadith_idler": sorted(ed["hadith_ids"]),
                    "agirlik": ed["agirlik"],
                }
            )

        return {
            "hadith_id": hadith_id,
            "hedef_hadis": {
                "id": target["id"],
                "kitap": target["kitap"],
                "bab": target["bab"],
                "no": target["no"],
                "metin_ham": target["metin_ham"],
                "kaynak": target["kaynak"],
            },
            "benzerlik_esigi": benzerlik_esigi,
            "yon": "hoca -> talebe",
            "tarikler": tarik_chains,
            "dugumler": dugumler,
            "kenarlar": kenarlar,
            "medar_adaylari": medar_adaylari,
            "mermaid": mermaid_str,
            "dot": dot_str,
            "kaynak": sorted(kaynaklar),
            "not": NOT_METNI,
        }
    finally:
        if owns_conn:
            conn.close()


def register(mcp: Any) -> None:
    def build_tarik_tree_tool(hadith_id: int) -> dict[str, Any]:
        return build_tarik_tree(hadith_id=hadith_id)

    mcp.tool(
        name="build_tarik_tree",
        description=(
            "Verilen hadis ile metin benzerliği (FTS5 trigram + rapidfuzz) taşıyan "
            "diğer rivayetleri bulur, isnad_link zincirlerini NetworkX çizgesinde "
            "(hoca -> talebe) birleştirir, medâr adaylarını gerekçesiyle hesaplar ve "
            "Mermaid ile Graphviz DOT çıktısı üretir."
        ),
    )(build_tarik_tree_tool)
