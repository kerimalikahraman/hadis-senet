"""Altın set üzerinde isnad çözümleme ve ravi eşleme değerlendirmesi yapar.

Kullanım:
    .venv/bin/python eval/run_eval.py <db> <gold.jsonl> [--faz faz1] [--results eval/results.csv]

Yalnızca `durum == "etiketlendi"` kayıtları değerlendirilir.
Ölçülen metrikler (PLAN.md hedefleri):
- halka_siniri_dogrulugu: >= 0.95 (normalize edilmiş ham_ad dizileri üzerinde sıralı LCS F1)
- ravi_esleme_ilk1:       >= 0.85 (emin_mi=True ve ravi_id!=None halkalarda top-1)
- ravi_esleme_ilk3:       >= 0.95 (emin_mi=True ve ravi_id!=None halkalarda top-3)

Sonuçlar `eval/results.csv` dosyasına satır olarak EKLENİR (eski kayıtlar korunur).
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.sample_isnads import SampleError, load_faz1_tools  # noqa: E402
from hadis_mcp.normalize import normalize_name  # noqa: E402

DEFAULT_RESULTS = ROOT / "eval" / "results.csv"

RESULTS_COLUMNS = [
    "tarih",
    "faz",
    "git_commit",
    "metrik",
    "deger",
    "hedef",
    "gecti_mi",
    "n",
]

TARGETS = {
    "halka_siniri_dogrulugu": 0.95,
    "ravi_esleme_ilk1": 0.85,
    "ravi_esleme_ilk3": 0.95,
}


class EvalError(RuntimeError):
    """Değerlendirme sırasında oluşan hata."""


def lcs_length(seq_a: list[str], seq_b: list[str]) -> int:
    """İki dizi arasındaki en uzun ortak alt dizinin (LCS) uzunluğunu hesaplar."""
    m, n = len(seq_a), len(seq_b)
    if m == 0 or n == 0:
        return 0
    prev = [0] * (n + 1)
    for item_a in seq_a:
        curr = [0] * (n + 1)
        for j, item_b in enumerate(seq_b, 1):
            if item_a == item_b:
                curr[j] = prev[j - 1] + 1
            else:
                curr[j] = prev[j] if prev[j] >= curr[j - 1] else curr[j - 1]
        prev = curr
    return prev[n]


def get_git_commit(cwd: Path = ROOT) -> str:
    """Git deposu ve commit varsa kısa SHA döndürür; yoksa boş string."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def load_gold_jsonl(gold_path: str | Path) -> list[dict[str, Any]]:
    """JSONL altın set dosyasını okur; satır hatalarını açıkça bildirir."""
    path = Path(gold_path)
    if not path.exists():
        raise EvalError(f"Altın set dosyası bulunamadı: {path}")
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise EvalError(
                    f"Altın set JSON ayrıştırma hatası ({path}:{line_no}): {exc}"
                ) from exc
            if not isinstance(obj, dict):
                raise EvalError(f"Satır {line_no} JSON nesnesi olmalıdır: {path}")
            records.append(obj)
    return records


def append_results_csv(
    rows: list[dict[str, Any]],
    results_path: str | Path = DEFAULT_RESULTS,
) -> Path:
    """Metrik satırlarını `eval/results.csv` dosyasına ekler (başlık yoksa yazar)."""
    path = Path(results_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    need_header = (not path.exists()) or (path.stat().st_size == 0)
    with path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=RESULTS_COLUMNS)
        if need_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in RESULTS_COLUMNS})
    return path


def evaluate_records(
    records: list[dict[str, Any]],
    conn: sqlite3.Connection,
    parse_fn: Callable[..., dict[str, Any]],
    resolve_fn: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Yalnızca `durum == 'etiketlendi'` kayıtları üzerinde tüm metrikleri hesaplar."""
    labeled = [r for r in records if r.get("durum") == "etiketlendi"]
    ignored = len(records) - len(labeled)

    if not labeled:
        raise EvalError(
            f"Değerlendirilecek `durum == \"etiketlendi\"` kayıt bulunamadı "
            f"(toplam satır: {len(records)}, atlanan/etiketlenmemiş: {ignored})."
        )

    total_gold_links = 0
    total_pred_links = 0
    total_matched_links = 0

    total_ravi_eval = 0
    skipped_ravi_links = 0
    top1_hits = 0
    top3_hits = 0

    per_record_details: list[dict[str, Any]] = []

    for rec in labeled:
        isnad_ham = str(rec.get("isnad_ham", ""))
        gold_halkalar = sorted(
            rec.get("beklenen_halkalar", []),
            key=lambda h: int(h.get("sira", 0)),
        )

        # 1. Halka sınırı değerlendirmesi (parse_isnad)
        parsed = parse_fn(isnad_ham)
        pred_halkalar = sorted(
            parsed.get("halkalar", []) if isinstance(parsed, dict) else [],
            key=lambda h: int(h.get("sira", 0)),
        )
        gold_names = [normalize_name(str(h.get("ham_ad", ""))) for h in gold_halkalar]
        pred_names = [normalize_name(str(h.get("ham_ad", ""))) for h in pred_halkalar]
        matched = lcs_length(gold_names, pred_names)

        total_gold_links += len(gold_names)
        total_pred_links += len(pred_names)
        total_matched_links += matched

        # 2. Ravi eşleme değerlendirmesi (resolve_narrator) — altın halkalar üzerinde,
        # komşu bağlam sızdırmadan (önceki tahmini veya ham_ad ile)
        prev_resolved_id: int | None = None
        prev_ham_ad: str | None = None
        rec_ravi_eval = 0
        rec_top1 = 0
        rec_top3 = 0

        for idx, halka in enumerate(gold_halkalar):
            ham_ad = str(halka.get("ham_ad", ""))
            onceki: str | int | None = prev_resolved_id if prev_resolved_id is not None else prev_ham_ad
            sonraki: str | None = (
                str(gold_halkalar[idx + 1].get("ham_ad", ""))
                if idx + 1 < len(gold_halkalar)
                else None
            )

            res = resolve_fn(ham_ad, onceki=onceki, sonraki=sonraki, conn=conn)
            adaylar = res.get("adaylar", []) if isinstance(res, dict) else []
            cand_ids = [
                int(a["ravi_id"])
                for a in adaylar
                if isinstance(a, dict) and a.get("ravi_id") is not None
            ]

            prev_ham_ad = ham_ad
            prev_resolved_id = (
                cand_ids[0] if (isinstance(res, dict) and res.get("kesin") and cand_ids) else None
            )

            gold_ravi_id = halka.get("ravi_id")
            emin_mi = halka.get("emin_mi", True)
            if gold_ravi_id is None or emin_mi is not True:
                skipped_ravi_links += 1
                continue

            gold_id = int(gold_ravi_id)
            total_ravi_eval += 1
            rec_ravi_eval += 1
            if cand_ids and cand_ids[0] == gold_id:
                top1_hits += 1
                rec_top1 += 1
            if gold_id in cand_ids[:3]:
                top3_hits += 1
                rec_top3 += 1

        denom = len(gold_names) + len(pred_names)
        per_record_details.append(
            {
                "hadith_id": rec.get("hadith_id"),
                "gold_halka": len(gold_names),
                "pred_halka": len(pred_names),
                "eslesen_halka": matched,
                "halka_f1": round((2 * matched / denom) if denom else 0.0, 4),
                "ravi_degerlendirilen": rec_ravi_eval,
                "ravi_ilk1": rec_top1,
                "ravi_ilk3": rec_top3,
            }
        )

    boundary_denom = total_gold_links + total_pred_links
    boundary_acc = (2 * total_matched_links / boundary_denom) if boundary_denom else 0.0
    boundary_precision = (total_matched_links / total_pred_links) if total_pred_links else 0.0
    boundary_recall = (total_matched_links / total_gold_links) if total_gold_links else 0.0

    top1_acc = (top1_hits / total_ravi_eval) if total_ravi_eval else 0.0
    top3_acc = (top3_hits / total_ravi_eval) if total_ravi_eval else 0.0

    return {
        "etiketli_kayit": len(labeled),
        "atlanan_kayit": ignored,
        "halka_sayisi": {
            "altin": total_gold_links,
            "tahmin": total_pred_links,
            "eslesen": total_matched_links,
            "kesinlik": round(boundary_precision, 4),
            "duyarlilik": round(boundary_recall, 4),
        },
        "ravi_sayisi": {
            "degerlendirilen": total_ravi_eval,
            "atlanan_belirsiz_veya_bos": skipped_ravi_links,
            "ilk1_dogru": top1_hits,
            "ilk3_dogru": top3_hits,
        },
        "metrikler": {
            "halka_siniri_dogrulugu": {
                "deger": round(boundary_acc, 4),
                "hedef": TARGETS["halka_siniri_dogrulugu"],
                "gecti_mi": boundary_acc >= TARGETS["halka_siniri_dogrulugu"],
                "n": total_gold_links,
            },
            "ravi_esleme_ilk1": {
                "deger": round(top1_acc, 4),
                "hedef": TARGETS["ravi_esleme_ilk1"],
                "gecti_mi": top1_acc >= TARGETS["ravi_esleme_ilk1"],
                "n": total_ravi_eval,
            },
            "ravi_esleme_ilk3": {
                "deger": round(top3_acc, 4),
                "hedef": TARGETS["ravi_esleme_ilk3"],
                "gecti_mi": top3_acc >= TARGETS["ravi_esleme_ilk3"],
                "n": total_ravi_eval,
            },
        },
        "detay": per_record_details,
    }


def run_eval(
    db_path: str | Path,
    gold_path: str | Path,
    faz: str = "faz1",
    results_path: str | Path | None = DEFAULT_RESULTS,
    parse_fn: Callable[..., dict[str, Any]] | None = None,
    resolve_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Tam değerlendirmeyi çalıştırır ve (results_path verilmişse) CSV'ye ekler."""
    db_file = Path(db_path)
    if not db_file.exists():
        raise EvalError(f"Veri tabanı dosyası bulunamadı: {db_file}")

    records = load_gold_jsonl(gold_path)

    if parse_fn is None or resolve_fn is None:
        try:
            loaded_parse, loaded_resolve = load_faz1_tools()
        except SampleError as exc:
            raise EvalError(str(exc)) from exc
        parse_fn = parse_fn or loaded_parse
        resolve_fn = resolve_fn or loaded_resolve

    try:
        conn = sqlite3.connect(f"{db_file.resolve().as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        raise EvalError(f"Veri tabanı açılamadı ({db_file}): {exc}") from exc

    try:
        report = evaluate_records(records, conn, parse_fn, resolve_fn)
    finally:
        conn.close()

    timestamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    commit = get_git_commit()
    csv_rows: list[dict[str, Any]] = []
    for metrik_adi in ("halka_siniri_dogrulugu", "ravi_esleme_ilk1", "ravi_esleme_ilk3"):
        m = report["metrikler"][metrik_adi]
        csv_rows.append(
            {
                "tarih": timestamp,
                "faz": faz,
                "git_commit": commit,
                "metrik": metrik_adi,
                "deger": f"{m['deger']:.4f}",
                "hedef": f"{m['hedef']:.4f}",
                "gecti_mi": "true" if m["gecti_mi"] else "false",
                "n": m["n"],
            }
        )

    if results_path is not None:
        append_results_csv(csv_rows, results_path)

    report["tarih"] = timestamp
    report["faz"] = faz
    report["git_commit"] = commit
    report["kaynak"] = str(gold_path)
    report["results_csv"] = str(results_path) if results_path is not None else None
    return report


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Etiketlenmiş altın set üzerinde isnad ve ravi eşleme metriklerini hesaplar."
    )
    p.add_argument("db", help="SQLite veri tabanı yolu")
    p.add_argument("gold", help="Altın set JSONL dosya yolu")
    p.add_argument("--faz", default="faz1", help="Faz etiketi (varsayılan: faz1)")
    p.add_argument(
        "--results",
        default=str(DEFAULT_RESULTS),
        help=f"Sonuçların ekleneceği CSV dosyası (varsayılan: {DEFAULT_RESULTS})",
    )
    p.add_argument(
        "--no-write",
        action="store_true",
        help="results.csv dosyasına yazmadan yalnızca ekrana yazdır",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    results_path = None if args.no_write else args.results
    try:
        report = run_eval(args.db, args.gold, faz=args.faz, results_path=results_path)
    except EvalError as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
