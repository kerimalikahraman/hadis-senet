"""Buhârî ve Müslim'den tabakalı rastgele 100 isnad seçip taslak altın set üretir.

Kullanım:
    .venv/bin/python eval/sample_isnads.py <db> [--out eval/gold/isnad_gold_TASLAK.jsonl] [--n 100] [--seed 42]

Özellikler:
- Sabit tohumla (varsayılan 42) tekrarlanabilir seçim.
- İki kitap (bukhari / muslim) arasında dengeli dağılım.
- Her kitap içinde tahvîlli (`ح`), kısa ve uzun isnad tabakaları.
- Mevcut `parse_isnad` ve `resolve_narrator` araçlarıyla halkaları ön-doldurur;
  ancak her kayıtta `"durum": "etiketlenmedi"` ve her halkada `"emin_mi": false` bırakır.
- Veri tabanı veya Faz 1 araçları yoksa açık ve anlaşılır hata verir.
"""
from __future__ import annotations

import argparse
import importlib
import json
import random
import re
import sqlite3
import statistics
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hadis_mcp.normalize import normalize  # noqa: E402

DEFAULT_OUT = ROOT / "eval" / "gold" / "isnad_gold_TASLAK.jsonl"
DEFAULT_BOOKS = ("bukhari", "muslim")

# Normalize edilmiş metinde tek başına duran tahvîl harfi (ح)
_TAHVIL_RE = re.compile(r"(?:^|[\s،,.:؛\-–—()\[\]])ح(?:$|[\s،,.:؛\-–—()\[\]])")


class SampleError(RuntimeError):
    """Örnekleme sırasında oluşan kullanıcıya dönük hata."""


class ToolsUnavailableError(SampleError):
    """Faz 1 araçları (parse_isnad / resolve_narrator) henüz mevcut değil."""


def has_tahvil(isnad_ham: str) -> bool:
    """İsnadda tahvîl (`ح`) geçişi olup olmadığını normalizasyon üzerinden kontrol eder."""
    norm = normalize(isnad_ham)
    return bool(_TAHVIL_RE.search(norm))


def word_count(isnad_ham: str) -> int:
    """Normalize edilmiş isnad kelime sayısı."""
    norm = normalize(isnad_ham)
    return len(norm.split()) if norm else 0


def load_faz1_tools() -> tuple[Callable[..., dict[str, Any]], Callable[..., dict[str, Any]]]:
    """`hadis_mcp.tools.parse_isnad` ve `resolve_narrator` fonksiyonlarını yükler."""
    missing: list[str] = []
    parse_fn = None
    resolve_fn = None

    for mod_name, fn_name in (
        ("hadis_mcp.tools.parse_isnad", "parse_isnad"),
        ("hadis_mcp.tools.resolve_narrator", "resolve_narrator"),
    ):
        try:
            mod = importlib.import_module(mod_name)
        except ModuleNotFoundError as exc:
            if exc.name == mod_name or (exc.name and mod_name.startswith(exc.name)):
                missing.append(mod_name)
                continue
            raise
        fn = getattr(mod, fn_name, None)
        if not callable(fn):
            missing.append(f"{mod_name}.{fn_name}")
            continue
        if fn_name == "parse_isnad":
            parse_fn = fn
        else:
            resolve_fn = fn

    if missing or parse_fn is None or resolve_fn is None:
        raise ToolsUnavailableError(
            "Ön-doldurma için gerekli Faz 1 araçları bulunamadı: "
            + ", ".join(missing)
            + ". Önce `araclar-faz1` modüllerini kurun veya entegre edin."
        )
    return parse_fn, resolve_fn


def _allocate_within_book(
    rows: list[dict[str, Any]],
    quota: int,
    rng: random.Random,
    tahvil_ratio: float = 0.20,
) -> list[tuple[dict[str, Any], str]]:
    """Tek bir kitap içinden tahvîlli / kısa / uzun tabakalarına göre `quota` kayıt seçer."""
    if quota <= 0 or not rows:
        return []

    ordered = sorted(rows, key=lambda r: r["id"])
    tahvilli = [r for r in ordered if r["tahvil_var_mi"]]
    diger = [r for r in ordered if not r["tahvil_var_mi"]]

    if diger:
        lengths = [r["kelime_sayisi"] for r in diger]
        median_len = statistics.median(lengths)
        kisa = [r for r in diger if r["kelime_sayisi"] <= median_len]
        uzun = [r for r in diger if r["kelime_sayisi"] > median_len]
        # Tüm uzunluklar eşitse yarıya böl
        if not uzun and len(kisa) > 1:
            half = len(kisa) // 2
            kisa, uzun = kisa[:half], kisa[half:]
    else:
        kisa, uzun = [], []

    # Deterministik karıştırma
    rng.shuffle(tahvilli)
    rng.shuffle(kisa)
    rng.shuffle(uzun)

    target_tahvil = min(len(tahvilli), round(quota * tahvil_ratio))
    rem = quota - target_tahvil
    target_kisa = min(len(kisa), rem // 2)
    target_uzun = min(len(uzun), rem - target_kisa)

    chosen_tahvil = tahvilli[:target_tahvil]
    chosen_kisa = kisa[:target_kisa]
    chosen_uzun = uzun[:target_uzun]

    # Eksik kalan kota varsa diğer tabakalardan tamamla
    deficit = quota - (len(chosen_tahvil) + len(chosen_kisa) + len(chosen_uzun))
    if deficit > 0:
        leftovers: list[tuple[dict[str, Any], str]] = (
            [(r, "kisa") for r in kisa[target_kisa:]]
            + [(r, "uzun") for r in uzun[target_uzun:]]
            + [(r, "tahvilli") for r in tahvilli[target_tahvil:]]
        )
        rng.shuffle(leftovers)
        extra = leftovers[:deficit]
    else:
        extra = []

    result: list[tuple[dict[str, Any], str]] = (
        [(r, "tahvilli") for r in chosen_tahvil]
        + [(r, "kisa") for r in chosen_kisa]
        + [(r, "uzun") for r in chosen_uzun]
        + extra
    )
    return result


def stratified_select(
    rows: list[dict[str, Any]],
    n: int = 100,
    seed: int = 42,
    books: tuple[str, ...] = DEFAULT_BOOKS,
) -> list[tuple[dict[str, Any], str]]:
    """Kitaplar arası dengeli ve her kitapta tahvîlli/kısa/uzun tabakalı seçim yapar."""
    rng = random.Random(seed)
    by_book: dict[str, list[dict[str, Any]]] = {b: [] for b in books}
    for r in rows:
        if r["kitap"] in by_book:
            by_book[r["kitap"]].append(r)

    # Kitap kotalarını dengeli dağıt; bir kitapta eksik varsa diğerine aktar
    available_total = sum(len(v) for v in by_book.values())
    target_total = min(n, available_total)
    if target_total == 0:
        return []

    active_books = [b for b in books if by_book[b]]
    quotas: dict[str, int] = {b: 0 for b in books}
    remaining = target_total

    while remaining > 0 and active_books:
        share = max(1, remaining // len(active_books))
        next_active: list[str] = []
        for b in active_books:
            if remaining <= 0:
                break
            cap = len(by_book[b]) - quotas[b]
            take = min(share, cap, remaining)
            quotas[b] += take
            remaining -= take
            if len(by_book[b]) - quotas[b] > 0:
                next_active.append(b)
        active_books = next_active

    selected: list[tuple[dict[str, Any], str]] = []
    for b in books:
        book_picked = _allocate_within_book(by_book[b], quotas[b], rng)
        for row, stratum in book_picked:
            selected.append((row, f"{b}:{stratum}"))

    # Çıktıyı kitap ve hadis id'sine göre düzenli sırala
    selected.sort(key=lambda pair: (pair[0]["kitap"], pair[0]["id"]))
    return selected


def _clamp_score(skor: Any) -> float | None:
    if skor is None:
        return None
    try:
        val = float(skor)
    except (TypeError, ValueError):
        return None
    if val > 1.0 and val <= 100.0:
        val = val / 100.0
    return max(0.0, min(1.0, round(val, 4)))


def prefill_record(
    row: dict[str, Any],
    tabaka_grubu: str,
    conn: sqlite3.Connection,
    parse_fn: Callable[..., dict[str, Any]],
    resolve_fn: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Tek bir hadis için `parse_isnad` + `resolve_narrator` çıktısıyla taslak kaydı oluşturur."""
    parsed = parse_fn(row["isnad_ham"])
    raw_halkalar = parsed.get("halkalar", []) if isinstance(parsed, dict) else []

    beklenen_halkalar: list[dict[str, Any]] = []
    prev_resolved_id: int | None = None
    prev_ham_ad: str | None = None

    for idx, halka in enumerate(raw_halkalar):
        ham_ad = str(halka.get("ham_ad", "")).strip()
        if not ham_ad:
            continue
        sigha = halka.get("sigha")
        sira = int(halka.get("sira", idx))

        onceki: str | int | None = prev_resolved_id if prev_resolved_id is not None else prev_ham_ad
        sonraki: str | None = None
        if idx + 1 < len(raw_halkalar):
            nxt = str(raw_halkalar[idx + 1].get("ham_ad", "")).strip()
            sonraki = nxt or None

        res = resolve_fn(ham_ad, onceki=onceki, sonraki=sonraki, conn=conn)
        adaylar = res.get("adaylar", []) if isinstance(res, dict) else []
        top = adaylar[0] if adaylar else None
        top_id = int(top["ravi_id"]) if top and top.get("ravi_id") is not None else None
        top_score = _clamp_score(top.get("skor")) if top else None
        aday_ids = [
            int(a["ravi_id"]) for a in adaylar[:3] if isinstance(a, dict) and a.get("ravi_id") is not None
        ]

        beklenen_halkalar.append(
            {
                "sira": sira,
                "ham_ad": ham_ad,
                "sigha": sigha,
                "ravi_id": top_id,
                "emin_mi": False,
                "aday_ravi_idler": aday_ids,
                "on_doldurma_skor": top_score,
            }
        )

        prev_ham_ad = ham_ad
        prev_resolved_id = top_id if (isinstance(res, dict) and res.get("kesin") and top_id is not None) else None

    return {
        "hadith_id": int(row["id"]),
        "kitap": str(row["kitap"]),
        "no": str(row["no"]),
        "isnad_ham": str(row["isnad_ham"]),
        "durum": "etiketlenmedi",
        "tahvil_var_mi": bool(row["tahvil_var_mi"]),
        "tabaka_grubu": tabaka_grubu,
        "beklenen_halkalar": beklenen_halkalar,
        "etiketleyen": None,
        "tarih": None,
        "not": None,
    }


def sample_isnads(
    db_path: str | Path,
    out_path: str | Path = DEFAULT_OUT,
    n: int = 100,
    seed: int = 42,
    books: tuple[str, ...] = DEFAULT_BOOKS,
    parse_fn: Callable[..., dict[str, Any]] | None = None,
    resolve_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Veri tabanından tabakalı isnad seçer, ön-doldurur ve JSONL taslağı yazar."""
    db_file = Path(db_path)
    if not db_file.exists():
        raise SampleError(f"Veri tabanı dosyası bulunamadı: {db_file}")
    if not db_file.is_file():
        raise SampleError(f"Geçersiz veri tabanı yolu (dosya değil): {db_file}")
    if n <= 0:
        raise SampleError(f"Örnek sayısı pozitif olmalıdır (verilen: {n}).")

    if parse_fn is None or resolve_fn is None:
        loaded_parse, loaded_resolve = load_faz1_tools()
        parse_fn = parse_fn or loaded_parse
        resolve_fn = resolve_fn or loaded_resolve

    try:
        conn = sqlite3.connect(f"{db_file.resolve().as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        raise SampleError(f"Veri tabanı açılamadı ({db_file}): {exc}") from exc

    try:
        placeholders = ",".join("?" for _ in books)
        try:
            cur = conn.execute(
                f"""
                SELECT id, kitap, no, isnad_ham
                FROM hadith
                WHERE kitap IN ({placeholders})
                  AND isnad_ham IS NOT NULL
                  AND TRIM(isnad_ham) != ''
                ORDER BY id
                """,
                books,
            )
            db_rows = cur.fetchall()
        except sqlite3.OperationalError as exc:
            raise SampleError(
                f"Veri tabanında `hadith` tablosu okunamadı ({db_file}): {exc}"
            ) from exc

        if not db_rows:
            raise SampleError(
                f"Veri tabanında {books} kitaplarına ait boş olmayan `isnad_ham` kaydı bulunamadı."
            )

        candidates = [
            {
                "id": int(r["id"]),
                "kitap": str(r["kitap"]),
                "no": str(r["no"]),
                "isnad_ham": str(r["isnad_ham"]),
                "tahvil_var_mi": has_tahvil(str(r["isnad_ham"])),
                "kelime_sayisi": word_count(str(r["isnad_ham"])),
            }
            for r in db_rows
        ]

        picked = stratified_select(candidates, n=n, seed=seed, books=books)
        records = [
            prefill_record(row, tabaka, conn, parse_fn, resolve_fn)
            for row, tabaka in picked
        ]
    finally:
        conn.close()

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    stratum_counts: dict[str, int] = {}
    book_counts: dict[str, int] = {}
    for rec in records:
        stratum_counts[rec["tabaka_grubu"]] = stratum_counts.get(rec["tabaka_grubu"], 0) + 1
        book_counts[rec["kitap"]] = book_counts.get(rec["kitap"], 0) + 1

    warning = None
    if len(records) < n:
        warning = (
            f"Uyarı: İstenen {n} kayıt yerine veri tabanında bulunan "
            f"{len(records)} uygun kayıt seçildi."
        )

    return {
        "out_path": str(out_file),
        "istenen": n,
        "secilen": len(records),
        "tohum": seed,
        "kitap_dagilimi": book_counts,
        "tabaka_dagilimi": stratum_counts,
        "uyari": warning,
        "kaynak": str(db_file),
    }


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Buhârî+Müslim'den tabakalı rastgele isnad seçip taslak altın set üretir."
    )
    p.add_argument("db", help="SQLite veri tabanı yolu (ör. data/processed/hadis.db)")
    p.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help=f"Çıktı JSONL yolu (varsayılan: {DEFAULT_OUT})",
    )
    p.add_argument("--n", type=int, default=100, help="Seçilecek isnad sayısı (varsayılan: 100)")
    p.add_argument("--seed", type=int, default=42, help="Sabit rastgele tohum (varsayılan: 42)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        summary = sample_isnads(args.db, out_path=args.out, n=args.n, seed=args.seed)
    except SampleError as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1

    if summary["uyari"]:
        print(summary["uyari"], file=sys.stderr)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
