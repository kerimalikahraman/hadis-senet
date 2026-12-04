"""isnad_link tablosunu doldurur: hadith_zincir tablosundaki tüm zincirler (ana, tahvil, mutabaat)
parse_isnad ile halkalara ayrılır, her halka resolve_narrator ile komşu halkalar bağlamında
ravi_id'ye eşlenir ve (hadith_id, zincir_no, sira) birincil anahtarıyla isnad_link'e yazılır.

Kurallar:
- Aday yoksa ravi_id = NULL, guven_skoru = NULL.
- kesin=True ise guven_skoru en az BELIRSIZ_ESLEME_ESIGI olur (kimlik kesin; kronolojik
  uyumsuzluk ittisal analizinde kopukluk olarak görünür).
- resolve_narrator kesin=False döndürdüyse ilk aday yazılır ama guven_skoru,
  analyze_isnad.BELIRSIZ_ESLEME_ESIGI'nin altına çekilir; böylece halka analizde
  "belirsiz eşleme" olarak görünür (tek sonuç uydurulmaz).
- hadith_zincir boşsa (eski şema / test fikstürü) geriye dönük uyumluluk için hadith.isnad_ham
  zincir_no=0 olarak okunur.

Kullanım: .venv/bin/python -m etl.isnad_link_build data/processed/hadis.db [--jobs 10] [--limit N]
"""
from __future__ import annotations

import argparse
from collections import Counter
import multiprocessing as mp
import time
from pathlib import Path

from hadis_mcp import db
from hadis_mcp.tools.analyze_isnad import BELIRSIZ_ESLEME_ESIGI
from hadis_mcp.tools.parse_isnad import parse_isnad
from hadis_mcp.tools.resolve_narrator import resolve_narrator

BELIRSIZ_TAVAN = round(BELIRSIZ_ESLEME_ESIGI - 0.01, 2)

_conn = None


def _init(path: str) -> None:
    global _conn
    _conn = db.connect(path)
    _conn.execute("PRAGMA busy_timeout = 60000")


def resolve_chain(halkalar: list[dict], conn) -> list[tuple]:
    rows = []
    onceki = None  # talebe tarafı (sira-1): çözüldüyse ravi_id, değilse ham ad
    for i, h in enumerate(halkalar):
        sonraki = halkalar[i + 1]["ham_ad"] if i + 1 < len(halkalar) else None
        res = resolve_narrator(h["ham_ad"], onceki=onceki, sonraki=sonraki, conn=conn)
        adaylar = res.get("adaylar") or []
        if adaylar:
            top = adaylar[0]
            skor = float(top["skor"])
            if res.get("kesin"):
                # Kimlik kesin: skor kronolojik uyumsuzluk yüzünden düşmüş olabilir (olası kopukluk);
                # analyze_isnad bunu belirsiz eşleme saymasın diye eşiğe çekilir.
                skor = max(skor, BELIRSIZ_ESLEME_ESIGI)
            else:
                skor = min(skor, BELIRSIZ_TAVAN)
            rows.append((h["sira"], h["ham_ad"], top["ravi_id"], h.get("sigha"), round(skor, 4)))
            onceki = top["ravi_id"] if res.get("kesin") else h["ham_ad"]
        else:
            rows.append((h["sira"], h["ham_ad"], None, h.get("sigha"), None))
            onceki = h["ham_ad"]
    return rows


def _work(item: tuple[int, int, str, str]) -> tuple[int, int, str, list[tuple], bool]:
    hid, zincir_no, tur, isnad = item
    try:
        p = parse_isnad(isnad)
    except Exception:  # ayrıştırılamayan isnad: atla, say
        return hid, zincir_no, tur, [], False
    return hid, zincir_no, tur, resolve_chain(p["halkalar"], _conn), True


def _load_items(conn, limit: int | None = None) -> list[tuple[int, int, str, str]]:
    """hadith_zincir'deki (yoksa hadith'teki) işlenecek zincirleri döndürür."""
    cnt = conn.execute("SELECT COUNT(*) FROM hadith_zincir").fetchone()[0]
    if cnt > 0:
        if limit:
            q = (
                "SELECT hadith_id, zincir_no, tur, isnad_ham "
                "FROM hadith_zincir "
                "WHERE isnad_ham IS NOT NULL "
                "  AND hadith_id IN (SELECT DISTINCT hadith_id FROM hadith_zincir ORDER BY hadith_id LIMIT ?) "
                "ORDER BY hadith_id, zincir_no"
            )
            rows = conn.execute(q, (int(limit),)).fetchall()
        else:
            q = (
                "SELECT hadith_id, zincir_no, tur, isnad_ham "
                "FROM hadith_zincir "
                "WHERE isnad_ham IS NOT NULL "
                "ORDER BY hadith_id, zincir_no"
            )
            rows = conn.execute(q).fetchall()
        return [(r["hadith_id"], r["zincir_no"], r["tur"], r["isnad_ham"]) for r in rows]

    # Geriye dönük yedek: hadith_zincir boşsa hadith.isnad_ham (zincir_no=0)
    q = "SELECT id, isnad_ham FROM hadith WHERE isnad_ham IS NOT NULL ORDER BY id"
    if limit:
        q += f" LIMIT {int(limit)}"
    return [(r["id"], 0, "ana", r["isnad_ham"]) for r in conn.execute(q)]


def build_isnad_links(
    db_path: str | Path = db.DEFAULT_DB,
    jobs: int | None = None,
    limit: int | None = None,
    verbose: bool = True,
) -> dict[str, object]:
    """hadith_zincir'deki tüm zincirleri çözümleyip isnad_link tablosuna yazar."""
    db_str = str(db_path)
    n_jobs = jobs if jobs is not None else max(1, mp.cpu_count() - 2)
    conn = db.connect(db_str)
    # WAL: işçiler okurken ana süreç yazabilsin (varsayılan kipte "database is locked" görüldü).
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 60000")
    try:
        items = _load_items(conn, limit=limit)
        conn.execute("DELETE FROM isnad_link")
        conn.commit()

        t0 = time.time()
        n_link = n_null = n_belirsiz = n_hata = 0
        tur_counts: Counter[str] = Counter()
        hadith_ids_seen: set[int] = set()

        def _insert_one(hid: int, zincir_no: int, tur: str, rows: list[tuple], ok: bool) -> None:
            nonlocal n_link, n_null, n_belirsiz, n_hata
            if not ok:
                n_hata += 1
                return
            hadith_ids_seen.add(hid)
            tur_counts[tur] += 1
            if rows:
                conn.executemany(
                    "INSERT INTO isnad_link(hadith_id,zincir_no,sira,ham_ad,ravi_id,sigha,guven_skoru) "
                    "VALUES (?,?,?,?,?,?,?)",
                    [(hid, zincir_no, *r) for r in rows],
                )
            n_link += len(rows)
            n_null += sum(r[2] is None for r in rows)
            n_belirsiz += sum(r[4] is not None and r[4] < BELIRSIZ_ESLEME_ESIGI for r in rows)

        if n_jobs <= 1:
            global _conn
            _conn = conn
            try:
                for k, item in enumerate(items, 1):
                    _insert_one(*_work(item))
                    if k % 500 == 0:
                        conn.commit()
                        if verbose:
                            print(f"{k}/{len(items)} zincir, {time.time() - t0:.0f} sn", flush=True)
            finally:
                _conn = None
        else:
            with mp.Pool(n_jobs, initializer=_init, initargs=(db_str,)) as pool:
                for k, res in enumerate(pool.imap_unordered(_work, items, chunksize=20), 1):
                    _insert_one(*res)
                    if k % 500 == 0:
                        conn.commit()
                        if verbose:
                            print(f"{k}/{len(items)} zincir, {time.time() - t0:.0f} sn", flush=True)

        conn.commit()
        elapsed = time.time() - t0
        stats: dict[str, object] = {
            "hadith_sayisi": len(hadith_ids_seen),
            "zincir_sayisi": len(items),
            "tur_dagilimi": dict(tur_counts),
            "halka_sayisi": n_link,
            "cozulemeyen": n_null,
            "belirsiz": n_belirsiz,
            "ayristirma_hatasi": n_hata,
            "sure_sn": round(elapsed, 2),
        }
        if verbose:
            print(
                f"Bitti: {len(hadith_ids_seen)} hadis, {len(items)} zincir "
                f"(ana={tur_counts['ana']}, tahvil={tur_counts['tahvil']}, mutabaat={tur_counts['mutabaat']}), "
                f"{n_link} halka; çözülemeyen={n_null}, "
                f"belirsiz (<{BELIRSIZ_ESLEME_ESIGI})={n_belirsiz}, "
                f"ayrıştırma hatası={n_hata}; süre {elapsed:.0f} sn"
            )
        return stats
    finally:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db_path", nargs="?", default=str(db.DEFAULT_DB))
    ap.add_argument("--jobs", type=int, default=max(1, mp.cpu_count() - 2))
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    build_isnad_links(db_path=a.db_path, jobs=a.jobs, limit=a.limit, verbose=True)


if __name__ == "__main__":
    main()
