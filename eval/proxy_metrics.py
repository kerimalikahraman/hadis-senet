"""Bağımsız vekil ölçü betiği: sabit tohumla seçilen 1.000 isnadda parse_isnad + resolve_narrator.

Amaç:
    Uzman etiketli altın set olmadan, `resolve_narrator` değişikliklerinin etkisini
    doğrudan ve bağımsız bir ölçüyle (Takrîb rumuz tutarlılığı + hoca-talebe kaydı oranı)
    takip etmek.

ÖNEMLİ — Sızıntı yasağı:
    Takrîb rumuzu (`narrator.dis_kimlik` JSON'undaki `rumuz` alanı) yalnızca bu ölçüm
    betiğinde değerlendirme metriği olarak kullanılır; `resolve_narrator` içinde asla
    özellik/puan olarak kullanılmaz.

Kullanım:
    .venv/bin/python eval/proxy_metrics.py data/processed/hadis.db [--etiket baseline]
    .venv/bin/python eval/proxy_metrics.py data/processed/hadis.db --n 1000 --seed 42 --jobs 8
"""
from __future__ import annotations

import argparse
import csv
import json
import multiprocessing as mp
import random
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hadis_mcp.tools.parse_isnad import parse_isnad  # noqa: E402
from hadis_mcp.tools.resolve_narrator import resolve_narrator  # noqa: E402

DEFAULT_RESULTS_CSV = ROOT / "eval" / "proxy_results.csv"

EXPECTED_RUMUZ: dict[str, set[str]] = {
    "bukhari": {"خ", "ع"},
    "muslim": {"م", "ع"},
    "abudavud": {"د", "4", "ع"},
    "tirmizi": {"ت", "4", "ع"},
    "nesai": {"س", "4", "ع"},
    "ibnmace": {"ق", "4", "ع"},
}

SPECIAL_RUMUZ: tuple[str, ...] = ("خت", "مق", "بخ")

CSV_COLUMNS: list[str] = [
    "tarih",
    "etiket",
    "git_commit",
    "seed",
    "n_isnad",
    "toplam_halka",
    "kesin_orani",
    "cozulemeyen_orani",
    "rumuz_kesin_tumu",
    "rumuz_kesin_bukhari",
    "rumuz_kesin_muslim",
    "rumuz_belirsiz_tumu",
    "rumuz_belirsiz_bukhari",
    "rumuz_belirsiz_muslim",
    "rumuz_tumu",
    "rumuz_tumu_bukhari",
    "rumuz_tumu_muslim",
    "rumuzsuz_orani",
    "ts_orani",
    "rumuz_ht_n",
    "rumuz_mq_n",
    "rumuz_bh_n",
    "sure_sn",
]

_worker_conn: sqlite3.Connection | None = None


def _connect_readonly(db_path: str | Path) -> sqlite3.Connection:
    p = Path(db_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"Veri tabanı bulunamadı: {p}")
    conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _init_worker(db_path: str) -> None:
    global _worker_conn
    _worker_conn = _connect_readonly(db_path)


def _git_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_rumuz(dis_kimlik: str | None) -> set[str]:
    """narrator.dis_kimlik JSON'undan rumuz kümesini çıkarır."""
    if not dis_kimlik:
        return set()
    try:
        payload = json.loads(dis_kimlik)
    except (json.JSONDecodeError, TypeError):
        return set()
    raw = payload.get("rumuz")
    if isinstance(raw, list):
        return {str(x).strip() for x in raw if str(x).strip()}
    if isinstance(raw, str) and raw.strip():
        return {tok.strip() for tok in raw.split() if tok.strip()}
    return set()


def load_reference_tables(
    conn: sqlite3.Connection,
) -> tuple[dict[int, set[str]], dict[int, str], set[tuple[int, int]]]:
    """Rumuz sözlüğü, ravi tam adları ve teacher_student (hoca_id, talebe_id) kümesini yükler."""
    rumuz_map: dict[int, set[str]] = {}
    name_map: dict[int, str] = {}
    for row in conn.execute("SELECT ravi_id, tam_ad, dis_kimlik FROM narrator"):
        rid = int(row["ravi_id"])
        rumuz_map[rid] = parse_rumuz(row["dis_kimlik"])
        name_map[rid] = row["tam_ad"]

    ts_pairs: set[tuple[int, int]] = {
        (int(r["hoca_id"]), int(r["talebe_id"]))
        for r in conn.execute("SELECT hoca_id, talebe_id FROM teacher_student")
    }
    return rumuz_map, name_map, ts_pairs


def sample_hadiths(
    conn: sqlite3.Connection,
    n: int = 1000,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Sabit tohumla Buhârî ve Müslim'den dengeli olarak n adet isnad seçer."""
    rows_by_book: dict[str, list[dict[str, Any]]] = {"bukhari": [], "muslim": []}
    for row in conn.execute(
        """
        SELECT id, kitap, no, isnad_ham
        FROM hadith
        WHERE kitap IN ('bukhari', 'muslim')
          AND isnad_ham IS NOT NULL
          AND TRIM(isnad_ham) != ''
        ORDER BY id ASC
        """
    ):
        rows_by_book[row["kitap"]].append(dict(row))

    rng = random.Random(seed)
    for book in ("bukhari", "muslim"):
        rng.shuffle(rows_by_book[book])

    half_b = n // 2
    half_m = n - half_b
    picked_b = rows_by_book["bukhari"][:half_b]
    picked_m = rows_by_book["muslim"][:half_m]

    # Bir kitapta yeterli kayıt yoksa diğerinden tamamla
    deficit = n - (len(picked_b) + len(picked_m))
    if deficit > 0:
        extra_b = rows_by_book["bukhari"][len(picked_b) :]
        extra_m = rows_by_book["muslim"][len(picked_m) :]
        leftovers = extra_b + extra_m
        rng.shuffle(leftovers)
        picked_extra = leftovers[:deficit]
    else:
        picked_extra = []

    selected = picked_b + picked_m + picked_extra
    selected.sort(key=lambda r: int(r["id"]))
    return selected


def resolve_hadith_chain(
    item: dict[str, Any],
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    """Tek bir hadisin isnadını parse_isnad + resolve_narrator ile çözümler."""
    parsed = parse_isnad(item["isnad_ham"])
    halkalar = parsed.get("halkalar") or []

    resolved: list[dict[str, Any]] = []
    onceki: str | int | None = None

    for idx, h in enumerate(halkalar):
        ham_ad = h["ham_ad"]
        sonraki = halkalar[idx + 1]["ham_ad"] if idx + 1 < len(halkalar) else None
        res = resolve_narrator(ham_ad, onceki=onceki, sonraki=sonraki, conn=conn)
        adaylar = res.get("adaylar") or []
        kesin = bool(res.get("kesin"))

        if adaylar:
            top = adaylar[0]
            top_id = int(top["ravi_id"])
            top_skor = float(top["skor"])
            top_isim_skoru = float(top.get("isim_skoru", top_skor))
            top_ad = top["tam_ad"]
            top_gerekce = top.get("gerekce", "")
            baglam_uyumsuz = bool(top.get("baglam_uyumsuz", False))
            onceki = top_id if kesin else ham_ad
        else:
            top_id = None
            top_skor = None
            top_isim_skoru = None
            top_ad = None
            top_gerekce = ""
            baglam_uyumsuz = False
            onceki = ham_ad

        resolved.append(
            {
                "sira": int(h.get("sira", idx)),
                "ham_ad": ham_ad,
                "sigha": h.get("sigha"),
                "ravi_id": top_id,
                "tam_ad": top_ad,
                "kesin": kesin,
                "skor": top_skor,
                "isim_skoru": top_isim_skoru,
                "baglam_uyumsuz": baglam_uyumsuz,
                "aday_sayisi": len(adaylar),
                "gerekce": top_gerekce,
                "onceki_ham": halkalar[idx - 1]["ham_ad"] if idx > 0 else None,
                "sonraki_ham": sonraki,
            }
        )

    return {
        "hadith_id": int(item["id"]),
        "kitap": item["kitap"],
        "no": item["no"],
        "halkalar": resolved,
    }


def _worker_resolve(item: dict[str, Any]) -> dict[str, Any]:
    assert _worker_conn is not None
    return resolve_hadith_chain(item, _worker_conn)


def _safe_rate(num: int, den: int) -> float | None:
    if den == 0:
        return None
    return round(num / den, 4)


def compute_metrics(
    chains: list[dict[str, Any]],
    rumuz_map: dict[int, set[str]],
    ts_pairs: set[tuple[int, int]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Çözümlenmiş isnad listesi üzerinde vekil metrikleri ve hata örneklerini hesaplar."""
    per_book: dict[str, dict[str, Any]] = {}
    for key in ("tumu", "bukhari", "muslim"):
        per_book[key] = {
            "isnad": 0,
            "halka": 0,
            "cozulen": 0,
            "cozulemeyen": 0,
            "kesin": 0,
            "belirsiz": 0,
            "rumuzsuz": 0,
            "kesin_has_rm": 0,
            "kesin_rm_ok": 0,
            "belirsiz_has_rm": 0,
            "belirsiz_rm_ok": 0,
            "tumu_has_rm": 0,
            "tumu_rm_ok": 0,
            "cift_toplam": 0,
            "cift_ts_ok": 0,
            "ozel_rumuz": {r: 0 for r in SPECIAL_RUMUZ},
            "ozel_rumuz_uyumsuz_icinde": {r: 0 for r in SPECIAL_RUMUZ},
        }

    mismatches: list[dict[str, Any]] = []

    for ch in chains:
        kitap = ch["kitap"]
        expected = EXPECTED_RUMUZ.get(kitap, set())
        buckets = [per_book["tumu"]]
        if kitap in per_book:
            buckets.append(per_book[kitap])

        for b in buckets:
            b["isnad"] += 1

        halkalar = ch["halkalar"]
        for h in halkalar:
            rid = h["ravi_id"]
            kesin = h["kesin"]

            for b in buckets:
                b["halka"] += 1

            if rid is None:
                for b in buckets:
                    b["cozulemeyen"] += 1
                mismatches.append(
                    {
                        "tur": "cozulemeyen",
                        "hadith_id": ch["hadith_id"],
                        "kitap": kitap,
                        "no": ch["no"],
                        "sira": h["sira"],
                        "ham_ad": h["ham_ad"],
                        "onceki_ham": h["onceki_ham"],
                        "sonraki_ham": h["sonraki_ham"],
                        "ravi_id": None,
                        "tam_ad": None,
                        "kesin": False,
                        "skor": None,
                        "rumuz": [],
                        "gerekce": h["gerekce"],
                    }
                )
                continue

            rm = rumuz_map.get(rid, set())
            has_rm = bool(rm)
            rm_ok = bool(rm & expected) if has_rm else False

            for b in buckets:
                b["cozulen"] += 1
                if kesin:
                    b["kesin"] += 1
                else:
                    b["belirsiz"] += 1

                if not has_rm:
                    b["rumuzsuz"] += 1
                else:
                    b["tumu_has_rm"] += 1
                    if rm_ok:
                        b["tumu_rm_ok"] += 1
                    if kesin:
                        b["kesin_has_rm"] += 1
                        if rm_ok:
                            b["kesin_rm_ok"] += 1
                    else:
                        b["belirsiz_has_rm"] += 1
                        if rm_ok:
                            b["belirsiz_rm_ok"] += 1

                for sp in SPECIAL_RUMUZ:
                    if sp in rm:
                        b["ozel_rumuz"][sp] += 1
                        if not rm_ok:
                            b["ozel_rumuz_uyumsuz_icinde"][sp] += 1

            if (has_rm and not rm_ok) or (not has_rm):
                mismatches.append(
                    {
                        "tur": "rumuzsuz" if not has_rm else ("rumuz_uyumsuz_kesin" if kesin else "rumuz_uyumsuz_belirsiz"),
                        "hadith_id": ch["hadith_id"],
                        "kitap": kitap,
                        "no": ch["no"],
                        "sira": h["sira"],
                        "ham_ad": h["ham_ad"],
                        "onceki_ham": h["onceki_ham"],
                        "sonraki_ham": h["sonraki_ham"],
                        "ravi_id": rid,
                        "tam_ad": h["tam_ad"],
                        "kesin": kesin,
                        "skor": h["skor"],
                        "rumuz": sorted(rm),
                        "gerekce": h["gerekce"],
                    }
                )

        # Ardışık halkalar: sira i = talebe, sira i+1 = hoca -> teacher_student(hoca_id, talebe_id)
        for h_curr, h_next in zip(halkalar, halkalar[1:]):
            r_talebe = h_curr["ravi_id"]
            r_hoca = h_next["ravi_id"]
            if r_talebe is not None and r_hoca is not None:
                is_ts = (r_hoca, r_talebe) in ts_pairs
                for b in buckets:
                    b["cift_toplam"] += 1
                    if is_ts:
                        b["cift_ts_ok"] += 1

    def _summarize(b: dict[str, Any]) -> dict[str, Any]:
        return {
            **b,
            "kesin_orani": _safe_rate(b["kesin"], b["halka"]),
            "cozulemeyen_orani": _safe_rate(b["cozulemeyen"], b["halka"]),
            "rumuzsuz_orani": _safe_rate(b["rumuzsuz"], b["cozulen"]),
            "rumuz_kesin": _safe_rate(b["kesin_rm_ok"], b["kesin_has_rm"]),
            "rumuz_belirsiz": _safe_rate(b["belirsiz_rm_ok"], b["belirsiz_has_rm"]),
            "rumuz_tumu": _safe_rate(b["tumu_rm_ok"], b["tumu_has_rm"]),
            "ts_orani": _safe_rate(b["cift_ts_ok"], b["cift_toplam"]),
        }

    summary = {k: _summarize(v) for k, v in per_book.items()}
    return summary, mismatches


def evaluate_proxy(
    db_path: str | Path,
    n: int = 1000,
    seed: int = 42,
    jobs: int = 1,
) -> tuple[dict[str, Any], list[dict[str, Any]], float]:
    """Veri tabanından sabit tohumla n isnad seçer, çözümler ve vekil metrikleri döndürür."""
    t0 = time.perf_counter()
    conn = _connect_readonly(db_path)
    try:
        rumuz_map, _, ts_pairs = load_reference_tables(conn)
        sampled = sample_hadiths(conn, n=n, seed=seed)

        if jobs > 1 and len(sampled) > 20:
            with mp.Pool(jobs, initializer=_init_worker, initargs=(str(Path(db_path).resolve()),)) as pool:
                chains = list(pool.map(_worker_resolve, sampled, chunksize=10))
        else:
            chains = [resolve_hadith_chain(item, conn) for item in sampled]
    finally:
        conn.close()

    summary, mismatches = compute_metrics(chains, rumuz_map, ts_pairs)
    elapsed = round(time.perf_counter() - t0, 2)
    return summary, mismatches, elapsed


def append_proxy_csv(
    summary: dict[str, Any],
    *,
    etiket: str,
    seed: int,
    elapsed: float,
    csv_path: str | Path = DEFAULT_RESULTS_CSV,
) -> Path:
    """Özet sonucu eval/proxy_results.csv dosyasına tek satır olarak ekler."""
    t = summary["tumu"]
    b = summary["bukhari"]
    m = summary["muslim"]

    row = {
        "tarih": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "etiket": etiket,
        "git_commit": _git_commit(),
        "seed": seed,
        "n_isnad": t["isnad"],
        "toplam_halka": t["halka"],
        "kesin_orani": t["kesin_orani"],
        "cozulemeyen_orani": t["cozulemeyen_orani"],
        "rumuz_kesin_tumu": t["rumuz_kesin"],
        "rumuz_kesin_bukhari": b["rumuz_kesin"],
        "rumuz_kesin_muslim": m["rumuz_kesin"],
        "rumuz_belirsiz_tumu": t["rumuz_belirsiz"],
        "rumuz_belirsiz_bukhari": b["rumuz_belirsiz"],
        "rumuz_belirsiz_muslim": m["rumuz_belirsiz"],
        "rumuz_tumu": t["rumuz_tumu"],
        "rumuz_tumu_bukhari": b["rumuz_tumu"],
        "rumuz_tumu_muslim": m["rumuz_tumu"],
        "rumuzsuz_orani": t["rumuzsuz_orani"],
        "ts_orani": t["ts_orani"],
        "rumuz_ht_n": t["ozel_rumuz"]["خت"],
        "rumuz_mq_n": t["ozel_rumuz"]["مق"],
        "rumuz_bh_n": t["ozel_rumuz"]["بخ"],
        "sure_sn": elapsed,
    }

    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    need_header = (not path.exists()) or (path.stat().st_size == 0)
    with path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        if need_header:
            writer.writeheader()
        writer.writerow(row)
    return path


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "veri_yok"
    return f"{val * 100:.2f}%"


def format_report(summary: dict[str, Any], etiket: str, seed: int, elapsed: float) -> str:
    t = summary["tumu"]
    b = summary["bukhari"]
    m = summary["muslim"]
    lines = [
        f"=== Vekil Ölçü Raporu ({etiket}, seed={seed}, süre={elapsed:.1f} sn) ===",
        f"İsnad: {t['isnad']} (Buhârî: {b['isnad']}, Müslim: {m['isnad']}) | Toplam halka: {t['halka']}",
        f"Kesin oranı:       {_fmt_pct(t['kesin_orani'])} ({t['kesin']}/{t['halka']}) | "
        f"Buhârî: {_fmt_pct(b['kesin_orani'])}, Müslim: {_fmt_pct(m['kesin_orani'])}",
        f"Çözülemeyen oranı: {_fmt_pct(t['cozulemeyen_orani'])} ({t['cozulemeyen']}/{t['halka']}) | "
        f"Buhârî: {_fmt_pct(b['cozulemeyen_orani'])}, Müslim: {_fmt_pct(m['cozulemeyen_orani'])}",
        f"Rumuzsuz (Takrîb dışı) oranı (çözülenler içinde): {_fmt_pct(t['rumuzsuz_orani'])} ({t['rumuzsuz']}/{t['cozulen']})",
        "",
        "Rumuz tutarlılığı (Takrîb rumuzu bulunan çözümlenmiş halkalar):",
        f"  Kesin:    Tümü {_fmt_pct(t['rumuz_kesin'])} ({t['kesin_rm_ok']}/{t['kesin_has_rm']}) | "
        f"Buhârî {_fmt_pct(b['rumuz_kesin'])} ({b['kesin_rm_ok']}/{b['kesin_has_rm']}) | "
        f"Müslim {_fmt_pct(m['rumuz_kesin'])} ({m['kesin_rm_ok']}/{m['kesin_has_rm']})",
        f"  Belirsiz: Tümü {_fmt_pct(t['rumuz_belirsiz'])} ({t['belirsiz_rm_ok']}/{t['belirsiz_has_rm']}) | "
        f"Buhârî {_fmt_pct(b['rumuz_belirsiz'])} ({b['belirsiz_rm_ok']}/{b['belirsiz_has_rm']}) | "
        f"Müslim {_fmt_pct(m['rumuz_belirsiz'])} ({m['belirsiz_rm_ok']}/{m['belirsiz_has_rm']})",
        f"  Tümü:     Tümü {_fmt_pct(t['rumuz_tumu'])} ({t['tumu_rm_ok']}/{t['tumu_has_rm']}) | "
        f"Buhârî {_fmt_pct(b['rumuz_tumu'])} ({b['tumu_rm_ok']}/{b['tumu_has_rm']}) | "
        f"Müslim {_fmt_pct(m['rumuz_tumu'])} ({m['tumu_rm_ok']}/{m['tumu_has_rm']})",
        "",
        "Özel rumuzlar (toplam / uyumsuz eşlemeler içinde):",
        f"  خت (ta'lîk):            Tümü {t['ozel_rumuz']['خت']} ({t['ozel_rumuz_uyumsuz_icinde']['خت']}) | "
        f"Buhârî {b['ozel_rumuz']['خت']} ({b['ozel_rumuz_uyumsuz_icinde']['خت']})",
        f"  مق (Müslim mukaddime):  Tümü {t['ozel_rumuz']['مق']} ({t['ozel_rumuz_uyumsuz_icinde']['مق']}) | "
        f"Müslim {m['ozel_rumuz']['مق']} ({m['ozel_rumuz_uyumsuz_icinde']['مق']})",
        f"  بخ (el-Edebü'l-Müfred): Tümü {t['ozel_rumuz']['بخ']} ({t['ozel_rumuz_uyumsuz_icinde']['بخ']}) | "
        f"Buhârî {b['ozel_rumuz']['بخ']} ({b['ozel_rumuz_uyumsuz_icinde']['بخ']})",
        "",
        f"Ardışık halkalarda teacher_student kaydı oranı: {_fmt_pct(t['ts_orani'])} ({t['cift_ts_ok']}/{t['cift_toplam']}) | "
        f"Buhârî: {_fmt_pct(b['ts_orani'])}, Müslim: {_fmt_pct(m['ts_orani'])}",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Sabit tohumla 1.000 isnadda vekil ölçü çalıştırır.")
    ap.add_argument("db_path", help="SQLite veri tabanı yolu (salt okunur açılır)")
    ap.add_argument("--n", type=int, default=1000, help="Örneklenecek isnad sayısı (varsayılan: 1000)")
    ap.add_argument("--seed", type=int, default=42, help="Rastgele tohum (varsayılan: 42)")
    ap.add_argument("--etiket", default="run", help="CSV'ye yazılacak deney etiketi")
    ap.add_argument("--jobs", type=int, default=min(8, max(1, (mp.cpu_count() or 2) - 1)), help="Paralel işçi sayısı")
    ap.add_argument("--out", default=str(DEFAULT_RESULTS_CSV), help="CSV çıktı yolu")
    ap.add_argument("--no-csv", action="store_true", help="CSV'ye ekleme yapma")
    ap.add_argument("--dump-errors", default=None, help="Uyumsuz/çözülemeyen örnekleri JSONL olarak kaydet")
    args = ap.parse_args()

    summary, mismatches, elapsed = evaluate_proxy(
        args.db_path,
        n=args.n,
        seed=args.seed,
        jobs=args.jobs,
    )
    print(format_report(summary, args.etiket, args.seed, elapsed))

    if not args.no_csv:
        csv_path = append_proxy_csv(
            summary,
            etiket=args.etiket,
            seed=args.seed,
            elapsed=elapsed,
            csv_path=args.out,
        )
        print(f"\nCSV güncellendi: {csv_path}")

    if args.dump_errors:
        out_p = Path(args.dump_errors)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with out_p.open("w", encoding="utf-8") as fh:
            for item in mismatches:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"Hata örnekleri yazıldı: {out_p} ({len(mismatches)} kayıt)")


if __name__ == "__main__":
    main()
