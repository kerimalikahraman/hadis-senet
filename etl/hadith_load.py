"""Hadis kitaplarını SQLite veri tabanına yükler.

Kaynaklar:
* Open Hadith Data CSV (``data/raw/open_hadith``): Kütüb-i Sitte, Muvatta', Müsned, Dârimî.
* OpenITI mARkdown (``data/raw/openiti_hadis``): diğer musannefler, müsnedler, sünenler,
  mu'cemler (bkz. ``etl/hadith_openiti.py``).

Kitaplar ``BOOK_FILES`` sırasıyla yüklenir; yeni kitaplar sona eklenir, böylece
boş bir veri tabanında mevcut kitapların hadith_id'leri değişmez.

Kullanım:
    .venv/bin/python etl/hadith_load.py [hedef_db]
    .venv/bin/python -m etl.hadith_load [hedef_db]

Varsayılan hedef veri tabanı: data/processed/hadith_only.db
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.hadith_openiti import iter_openiti_rows, split_openiti
from etl.hadith_split import clean_raw_text, split_hadith
from hadis_mcp import db
from hadis_mcp.normalize import normalize, normalize_name
from hadis_mcp.tools.parse_isnad import (
    complete_chain_with_reference,
    format_chain_isnad_ham,
    parse_isnad,
)

DEFAULT_RAW_DIR = ROOT / "data" / "raw" / "open_hadith"
DEFAULT_TARGET_DB = ROOT / "data" / "processed" / "hadith_only.db"
KAYNAK_ID = "open_hadith"
OPENITI_KAYNAK_ID = "openiti_hadis"
OPENITI_SUBDIR = "openiti_hadis"

# Musannif / nüsha râvisi önekleri (normalize_name kelimeleri). İsnadın 0. halkası
# musannifin hocası olmalı; bu önekler tam_ham'da kalır, isnad_ham'a girmez.
_P_MUVATTA = (
    ("قال", "حدثني", "الليثي", "عن", "مالك"),
    ("و", "حدثني", "يحيي", "عن", "مالك"),
    ("وحدثني", "يحيي", "عن", "مالك"),
    ("حدثني", "يحيي", "عن", "مالك"),
    ("و", "حدثني", "عن", "مالك"),
    ("وحدثني", "عن", "مالك"),
    ("حدثني", "عن", "مالك"),
    ("و", "حدثني", "مالك"),
    ("وحدثني", "مالك"),
    ("حدثني", "مالك"),
)
_P_ABDURREZZAK = (("عبد", "الرزاق"), ("اخبرنا", "عبد", "الرزاق"))
_P_HUMEYDI = (("حدثنا", "الحميدي"),)
_P_IBNHUZEYME = tuple(
    ("اخبرنا", "ابو", "طاهر", s1, "ابو", "بكر") for s1 in ("نا", "ثنا", "حدثنا", "اخبرنا")
) + (("نا", "ابو", "بكر"), ("حدثنا", "ابو", "بكر"))
_P_TAYALISI = (
    ("حدثنا", "يونس", "قال", "حدثنا", "ابو", "داود", "قال"),
    ("حدثنا", "يونس", "قال", "حدثنا", "ابو", "داود"),
    ("حدثنا", "ابو", "داود", "قال"),
    ("حدثنا", "ابو", "داود"),
    ("ثنا", "ابو", "داود"),
)


@dataclass(frozen=True)
class BookSource:
    kitap: str
    dosya: str
    bicim: str = "csv"            # "csv" (Open Hadith Data) | "openiti"
    onekler: tuple[tuple[str, ...], ...] = ()

    @property
    def kaynak_id(self) -> str:
        return KAYNAK_ID if self.bicim == "csv" else OPENITI_KAYNAK_ID


BOOK_FILES: tuple[BookSource, ...] = (
    BookSource("bukhari", "sahih_al-bukhari_ahadith_mushakkala_mufassala.utf8.csv"),
    BookSource("muslim", "sahih_muslim_ahadith_mushakkala_mufassala.utf8.csv"),
    BookSource("abudavud", "sunan_abu-dawud_ahadith_mushakkala_mufassala.utf8.csv"),
    BookSource("tirmizi", "sunan_al-tirmidhi_ahadith_mushakkala_mufassala.utf8.csv"),
    BookSource("nesai", "sunan_al-nasai_ahadith_mushakkala_mufassala.utf8.csv"),
    BookSource("ibnmace", "sunan_ibn-maja_ahadith_mushakkala_mufassala.utf8.csv"),
    # Tur 6: Kütüb-i Tis'a'nın kalanı (Open Hadith Data, aynı commit)
    BookSource("muvatta", "maliks_muwataa_ahadith_mushakkala_mufassala.utf8.csv", onekler=_P_MUVATTA),
    BookSource("ahmed", "musnad_ahmad_ibn-hanbal_ahadith_mushakkala.utf8.csv"),
    BookSource("darimi", "sunan_al-darimi_ahadith_mushakkala_mufassala.utf8.csv"),
    # Tur 6: OpenITI
    BookSource("tayalisi", "0204AbuDawudTayalisi.Musnad.JK000470-ara1", "openiti", _P_TAYALISI),
    BookSource("abdurrezzak", "0211CabdRazzaqSancani.Musannaf.JK000785-ara1.completed", "openiti", _P_ABDURREZZAK),
    BookSource("humeydi", "0219IbnZubayrHumaydi.Musnad.JK000473-ara1", "openiti", _P_HUMEYDI),
    BookSource("ibnebiseybe", "0235IbnAbiShayba.Musannaf.JK000786-ara1.completed", "openiti"),
    BookSource("bezzar", "0292AbuBakrBazzar.BahrZakhkhar.JK000783-ara1", "openiti"),
    BookSource("nesai_kubra", "0303Nasai.SunanKubra.JK000475-ara1.mARkdown", "openiti"),
    BookSource("ebuyala", "0307AbuYaclaMawsili.Musnad.JK000485-ara1", "openiti"),
    BookSource("ibnhuzeyme", "0311IbnKhuzaymaNaysaburi.Sahih.JK000132-ara1", "openiti", _P_IBNHUZEYME),
    BookSource("ibnhibban", "0739CalaDinIbnBalban.Ihsan.Sham19Y0001729-ara1", "openiti"),
    BookSource("taberani_kebir", "0360Tabarani.MucjamKabir.JK000474-ara1", "openiti"),
    BookSource("taberani_evsat", "0360Tabarani.MucjamAwsat.JK000883-ara1", "openiti"),
    BookSource("taberani_sagir", "0360Tabarani.MucjamSaghir.JK000476-ara1", "openiti"),
    BookSource("darekutni", "0385Daraqutni.Sunan.JK000477-ara1.completed", "openiti"),
    BookSource("hakim", "0405HakimNaysaburi.Mustadrak.JK000467-ara1", "openiti"),
    BookSource("beyhaki", "0458Bayhaqi.SunanKubra.JK000484-ara1", "openiti"),
)

ZORUNLU_KITAPLAR = frozenset({"bukhari", "muslim"})

_UPSERT_SQL = """
INSERT INTO hadith (
    kitap, bab, no, isnad_ham, metin_ham, metin_norm, isnad_norm, tam_ham, kaynak
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(kitap, no) DO UPDATE SET
    bab        = excluded.bab,
    isnad_ham  = excluded.isnad_ham,
    metin_ham  = excluded.metin_ham,
    metin_norm = excluded.metin_norm,
    isnad_norm = excluded.isnad_norm,
    tam_ham    = excluded.tam_ham,
    kaynak     = excluded.kaynak
"""

_INSERT_ZINCIR_SQL = """
INSERT INTO hadith_zincir (
    hadith_id, zincir_no, tur, isnad_ham, not_ham, kaynak
) VALUES (?, ?, ?, ?, ?, ?)
"""


def _has_isnad_reference(not_ham: str | None) -> bool:
    """Mütâbaat notunda 'بهذا الإسناد / في هذا الإسناد / بإسناده / بإسناد <ravi>' atfı var mı?"""
    if not not_ham:
        return False
    norm = normalize_name(not_ham)
    for phrase in (
        "بهذا الاسناد",
        "في هذا الاسناد",
        "بهذا السند",
        "في هذا السند",
        "باسناده",
        "باسنادهم",
        "بمثل هذا الاسناد",
    ):
        if phrase in norm:
            return True
    toks = norm.split()
    return "باسناد" in toks or "وباسناد" in toks


def _build_zincir_rows(hadith_id: int, res, kaynak_id: str = KAYNAK_ID) -> list[tuple]:
    """Bir SplitResult'tan hadith_zincir satırlarını (ana, tahvil, mutabaat) üretir."""
    if res.isnad_ham is None:
        return []

    rows: list[tuple] = []
    parsed_main = parse_isnad(res.isnad_ham)
    main_chains = parsed_main.get("zincirler") or []
    ref_chain = main_chains[0] if main_chains else []

    if len(main_chains) <= 1:
        rows.append((hadith_id, 0, "ana", res.isnad_ham, None, kaynak_id))
        next_no = 1
    else:
        rows.append((hadith_id, 0, "ana", format_chain_isnad_ham(main_chains[0]), None, kaynak_id))
        next_no = 1
        for ch in main_chains[1:]:
            fmt = format_chain_isnad_ham(ch)
            if fmt:
                rows.append((hadith_id, next_no, "tahvil", fmt, None, kaynak_id))
                next_no += 1

    for block in res.mutabaat:
        parsed_mut = parse_isnad(block.isnad_ham)
        mut_chains = parsed_mut.get("zincirler") or []
        is_ref = _has_isnad_reference(block.not_ham)

        if not mut_chains:
            rows.append((hadith_id, next_no, "mutabaat", block.isnad_ham, block.not_ham, kaynak_id))
            next_no += 1
            continue

        for mc in mut_chains:
            completed = complete_chain_with_reference(mc, ref_chain) if (is_ref and ref_chain) else mc
            if len(mut_chains) == 1 and len(completed) == len(mc):
                isnad_str = block.isnad_ham
            else:
                isnad_str = format_chain_isnad_ham(completed) or block.isnad_ham
            rows.append((hadith_id, next_no, "mutabaat", isnad_str, block.not_ham, kaynak_id))
            next_no += 1

    return rows


def _iter_csv_rows(csv_path: Path):
    """UTF-8 CSV satırlarını (no, tam_ham, bab) olarak okur.

    Open Hadith Data mushakkala_mufassala dosyasında 3 sütun vardır:
      0: hadis no, 1: harekeli hadis metni, 2: şerh/tafsîl (Fethu'l-Bârî / Nevevî).
    Bâb sütunu bulunmadığından bab=None döndürülür.
    """
    csv.field_size_limit(sys.maxsize)
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or len(row) < 2:
                continue
            no = row[0].strip()
            raw_text = row[1]
            if not no or not raw_text.strip():
                continue
            yield no, clean_raw_text(raw_text), None


def _split_with_prefix(tam_ham: str, onekler: tuple[tuple[str, ...], ...]):
    """CSV kitapları için: önek varsa öneksiz kısımdan ayırır (kelimeler değişmez)."""
    if not onekler:
        return split_hadith(tam_ham)
    return split_openiti(tam_ham, onekler)


def load_hadiths(
    target_db: str | Path = DEFAULT_TARGET_DB,
    raw_dir: str | Path = DEFAULT_RAW_DIR,
    openiti_dir: str | Path | None = None,
    kitaplar: set[str] | None = None,
) -> dict[str, object]:
    """Kitapları ayırıp hedef SQLite veri tabanına yükler ve FTS5 kurar.

    openiti_dir verilmezse ``<raw_dir>/../openiti_hadis`` kullanılır. Dosyası olmayan
    (Buhârî/Müslim dışı) kitaplar uyarıyla atlanır. ``kitaplar`` verilirse yalnızca
    onlar yüklenir.
    """
    raw_path = Path(raw_dir)
    openiti_path = Path(openiti_dir) if openiti_dir else raw_path.parent / OPENITI_SUBDIR
    conn = db.connect(target_db)
    try:
        db.init_schema(conn)
        stats: dict[str, object] = {
            "target_db": str(target_db),
            "books": {},
            "total": 0,
            "split_total": 0,
            "unsplit_total": 0,
            "zincir": {"ana": 0, "tahvil": 0, "mutabaat": 0, "total": 0},
        }

        for src in BOOK_FILES:
            kitap = src.kitap
            if kitaplar is not None and kitap not in kitaplar:
                continue
            csv_file = (raw_path if src.bicim == "csv" else openiti_path) / src.dosya
            if not csv_file.exists():
                if kitap in ZORUNLU_KITAPLAR:
                    raise FileNotFoundError(f"Kaynak CSV bulunamadı: {csv_file}")
                print(f"UYARI: {kitap} atlandı, dosya yok: {csv_file}", file=sys.stderr)
                continue

            batch: list[tuple] = []
            split_results: dict[str, object] = {}
            rules: Counter[str] = Counter()
            book_total = 0
            book_split = 0
            book_unsplit = 0
            book_mut_hadith = 0

            if src.bicim == "csv":
                row_iter = _iter_csv_rows(csv_file)
            else:
                row_iter = iter_openiti_rows(csv_file)
            for no, tam_ham, bab in row_iter:
                if src.bicim == "csv":
                    res = _split_with_prefix(tam_ham, src.onekler)
                else:
                    res = split_openiti(tam_ham, src.onekler)
                rules[res.rule] += 1
                book_total += 1
                if res.isnad_ham is not None:
                    book_split += 1
                    isnad_norm = normalize(res.isnad_ham)
                else:
                    book_unsplit += 1
                    isnad_norm = None
                if res.mutabaat:
                    book_mut_hadith += 1
                metin_norm = normalize(res.metin_ham)
                batch.append((
                    kitap,
                    bab,
                    no,
                    res.isnad_ham,
                    res.metin_ham,
                    metin_norm,
                    isnad_norm,
                    tam_ham,
                    src.kaynak_id,
                ))
                split_results[no] = res

            conn.executemany(_UPSERT_SQL, batch)
            conn.commit()

            # Bu kitaba ait hadith_zincir satırlarını idempotent biçimde yeniden yaz
            id_rows = conn.execute(
                "SELECT id, no FROM hadith WHERE kitap = ?", (kitap,)
            ).fetchall()
            no_to_id = {r["no"]: r["id"] for r in id_rows}
            conn.execute(
                "DELETE FROM hadith_zincir WHERE hadith_id IN (SELECT id FROM hadith WHERE kitap = ?)",
                (kitap,),
            )

            zincir_batch: list[tuple] = []
            book_zincir: Counter[str] = Counter()
            for no, res in split_results.items():
                hid = no_to_id.get(no)
                if hid is None:
                    continue
                zrows = _build_zincir_rows(hid, res, src.kaynak_id)
                zincir_batch.extend(zrows)
                for zr in zrows:
                    book_zincir[zr[2]] += 1

            conn.executemany(_INSERT_ZINCIR_SQL, zincir_batch)
            conn.commit()

            stats["books"][kitap] = {
                "total": book_total,
                "split": book_split,
                "unsplit": book_unsplit,
                "mutabaat_hadith": book_mut_hadith,
                "zincir": {
                    "ana": book_zincir["ana"],
                    "tahvil": book_zincir["tahvil"],
                    "mutabaat": book_zincir["mutabaat"],
                    "total": len(zincir_batch),
                },
                "rules": dict(rules),
            }
            stats["total"] = int(stats["total"]) + book_total
            stats["split_total"] = int(stats["split_total"]) + book_split
            stats["unsplit_total"] = int(stats["unsplit_total"]) + book_unsplit
            for tur in ("ana", "tahvil", "mutabaat"):
                stats["zincir"][tur] += book_zincir[tur]
            stats["zincir"]["total"] += len(zincir_batch)

        db.rebuild_fts(conn)
        return stats
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Open Hadith Data (Kütüb-i Sitte) kayıtlarını SQLite veri tabanına yükler."
    )
    parser.add_argument(
        "target_db",
        nargs="?",
        default=str(DEFAULT_TARGET_DB),
        help=f"Hedef SQLite veri tabanı yolu (varsayılan: {DEFAULT_TARGET_DB})",
    )
    parser.add_argument(
        "--raw-dir",
        default=str(DEFAULT_RAW_DIR),
        help=f"Ham CSV klasörü (varsayılan: {DEFAULT_RAW_DIR})",
    )
    parser.add_argument("--openiti-dir", default=None, help="OpenITI metin klasörü (varsayılan: <raw-dir>/../openiti_hadis)")
    parser.add_argument("--kitap", action="append", default=None, help="Yalnızca bu kitap(lar)ı yükle (tekrarlanabilir)")
    args = parser.parse_args(argv)
    stats = load_hadiths(
        target_db=args.target_db,
        raw_dir=args.raw_dir,
        openiti_dir=args.openiti_dir,
        kitaplar=set(args.kitap) if args.kitap else None,
    )
    print(f"Hedef DB: {stats['target_db']}")
    for kitap, bstat in stats["books"].items():
        pct = (100.0 * bstat["split"] / bstat["total"]) if bstat["total"] else 0.0
        bz = bstat["zincir"]
        print(
            f"  {kitap:14s}: toplam={bstat['total']}, ayrılan={bstat['split']} ({pct:.2f}%), "
            f"ayrılamayan={bstat['unsplit']} | zincir: ana={bz['ana']}, tahvil={bz['tahvil']}, "
            f"mutabaat={bz['mutabaat']} (toplam={bz['total']})"
        )
    tot = stats["total"]
    sp = stats["split_total"]
    un = stats["unsplit_total"]
    zs = stats["zincir"]
    pct_all = (100.0 * sp / tot) if tot else 0.0
    print(f"Toplam: {tot} | Ayrılan: {sp} ({pct_all:.2f}%) | Ayrılamayan: {un}")
    print(
        f"Zincirler: toplam={zs['total']} (ana={zs['ana']}, tahvil={zs['tahvil']}, mutabaat={zs['mutabaat']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
