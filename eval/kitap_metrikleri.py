"""Tam veri vekil ölçüsü, kitap bazında (isnad_link üzerinden; resolve_narrator yeniden çalıştırılmaz).

- kesin: guven_skoru >= analyze_isnad.BELIRSIZ_ESLEME_ESIGI
- rumuz tutarlılığı: Takrîb rumuzu olan çözülmüş halkada ravinin rumuzu kitabın beklenen
  rumuzlarından birini içeriyor mu (proxy_metrics.EXPECTED_RUMUZ). Doğruluğun ÜST sınırıdır.
- hoca-talebe: aynı zincirde ardışık iki çözülmüş halka teacher_student tablosunda kayıtlı mı.

Kullanım: .venv/bin/python -m eval.kitap_metrikleri [data/processed/hadis.db]
"""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from eval.proxy_metrics import EXPECTED_RUMUZ
from hadis_mcp.tools.analyze_isnad import BELIRSIZ_ESLEME_ESIGI

ROOT = Path(__file__).resolve().parent.parent
# Kitap sırası yükleme sırasıyla aynı (etl/hadith_load.BOOK_FILES).
KITAP_SIRASI = (
    "bukhari", "muslim", "abudavud", "tirmizi", "nesai", "ibnmace",
    "muvatta", "ahmed", "darimi", "tayalisi", "abdurrezzak", "humeydi", "ibnebiseybe",
    "bezzar", "nesai_kubra", "ebuyala", "ibnhuzeyme", "ibnhibban", "taberani_kebir",
    "taberani_evsat", "taberani_sagir", "darekutni", "hakim", "beyhaki",
)


def hesapla(db_path: str | Path) -> dict[str, dict[str, float | int]]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rumuz = {}
    for rid, dk in conn.execute("SELECT ravi_id, dis_kimlik FROM narrator"):
        r = (json.loads(dk) if dk else {}).get("rumuz") or []
        rumuz[rid] = set(r)
    ts = set(conn.execute("SELECT hoca_id, talebe_id FROM teacher_student").fetchall())
    s: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    prev = None
    q = """SELECT h.kitap, l.hadith_id, l.zincir_no, l.sira, l.ravi_id, l.guven_skoru
           FROM isnad_link l JOIN hadith h ON h.id = l.hadith_id
           ORDER BY l.hadith_id, l.zincir_no, l.sira"""
    for kitap, hid, zn, sira, rid, skor in conn.execute(q):
        for k in (kitap, "tumu"):
            d = s[k]
            d["halka"] += 1
            if rid is None:
                d["cozulemeyen"] += 1
            else:
                kesin = skor is not None and skor >= BELIRSIZ_ESLEME_ESIGI
                d["kesin"] += kesin
                rm = rumuz.get(rid) or set()
                # Takrîb rumuzu yalnızca Kütüb-i Sitte için anlamlı; diğer kitaplarda ölçülmez.
                if rm and kitap in EXPECTED_RUMUZ:
                    ok = bool(rm & EXPECTED_RUMUZ[kitap])
                    d["rm_n"] += 1
                    d["rm_ok"] += ok
                    if kesin:
                        d["rm_kesin_n"] += 1
                        d["rm_kesin_ok"] += ok
        if prev and prev[0] == (hid, zn) and prev[1] is not None and rid is not None:
            for k in (kitap, "tumu"):
                s[k]["cift"] += 1
                s[k]["cift_ok"] += (rid, prev[1]) in ts
        prev = ((hid, zn), rid)
    conn.close()
    out = {}
    for k, d in s.items():
        out[k] = {
            "halka": d["halka"],
            "kesin_orani": d["kesin"] / d["halka"],
            "cozulemeyen_orani": d["cozulemeyen"] / d["halka"],
            "rumuz_kesin": d["rm_kesin_ok"] / d["rm_kesin_n"] if d["rm_kesin_n"] else None,
            "rumuz_tumu": d["rm_ok"] / d["rm_n"] if d["rm_n"] else None,
            "hoca_talebe": d["cift_ok"] / d["cift"] if d["cift"] else None,
        }
    return out


def main() -> None:
    db_path = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "data" / "processed" / "hadis.db")
    res = hesapla(db_path)
    pct = lambda v: "veri_yok" if v is None else f"{100 * v:.1f}%"
    print(f"{'kitap':14s} {'halka':>7s} {'kesin':>7s} {'cozulmz':>7s} {'rm_kesin':>8s} {'rm_tumu':>8s} {'hoca-tal':>8s}")
    for k in (*KITAP_SIRASI, "tumu"):
        if k in res:
            r = res[k]
            print(f"{k:14s} {r['halka']:7d} {pct(r['kesin_orani']):>7s} {pct(r['cozulemeyen_orani']):>7s} "
                  f"{pct(r['rumuz_kesin']):>8s} {pct(r['rumuz_tumu']):>8s} {pct(r['hoca_talebe']):>8s}")


if __name__ == "__main__":
    main()
