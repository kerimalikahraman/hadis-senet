"""Tur 7: Kur'ân-ı Kerîm yükleyici (Tanzil).

Girdi (data/raw/tanzil_quran/):
  quran-uthmani.txt       sure|ayet|metin   Osmânî hat, harekeli -> ayet.metin_ham
  quran-simple-clean.txt  sure|ayet|metin   harekesiz            -> ayet.metin_sade, metin_norm
  meal/<meal_id>.txt      sure|ayet|meal    Tanzil çevirileri    -> meal tablosu (ayet.meal = varsayılan)
  meal/meal_listesi.tsv   meal_id, dil, dil_adi, ad, mutercim
  <meal_id>.txt           (eski yerleşim; kökte tek meal dosyası da kabul edilir)
  quran-data.xml          sure adları, cüz, sayfa, secde

Mevcut hadis tablolarına dokunmaz; yalnızca sure/ayet/ayet_fts tablolarını yeniden yazar.

Çalıştırma:
  .venv/bin/python -m etl.quran_load data/processed/hadis.db [--raw-dir data/raw/tanzil_quran]
"""
from __future__ import annotations

import argparse
import re
import bisect
import xml.etree.ElementTree as ET
from pathlib import Path

from hadis_mcp import db
from hadis_mcp.normalize import normalize, normalize_meal

KAYNAK = "tanzil_quran"
VARSAYILAN_MEAL = "tr.yazir"  # Elmalılı Hamdi Yazır
_MEAL_DOSYA = re.compile(r"^([a-z]{2})\.[a-z0-9_]+$")
TOPLAM_AYET = 6236


def read_txt2(path: Path) -> dict[tuple[int, int], str]:
    """Tanzil 'txt-2' biçimi: sure|ayet|metin. '#' ile başlayan ve boş satırlar atlanır."""
    out: dict[tuple[int, int], str] = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n").lstrip("﻿")
            if not line.strip() or line.startswith("#"):
                continue
            s, a, metin = line.split("|", 2)
            out[(int(s), int(a))] = metin.strip()
    return out


def read_metadata(path: Path) -> dict:
    root = ET.parse(path).getroot()
    sureler = [
        {
            "no": int(e.get("index")),
            "ad_ar": e.get("name"),
            "ad_latin": e.get("tname"),
            "ad_en": e.get("ename"),
            "ayet_sayisi": int(e.get("ayas")),
            "nuzul": e.get("type"),
            "nuzul_sirasi": int(e.get("order")) if e.get("order") else None,
        }
        for e in root.iter("sura")
    ]

    def starts(tag: str) -> list[tuple[int, int, int]]:
        return sorted((int(e.get("sura")), int(e.get("aya")), int(e.get("index"))) for e in root.iter(tag))

    secdeler = {(int(e.get("sura")), int(e.get("aya"))): e.get("type") for e in root.iter("sajda")}
    return {"sureler": sureler, "cuzler": starts("juz"), "sayfalar": starts("page"), "secdeler": secdeler}


def _bolum(baslangiclar: list[tuple[int, int, int]], sure: int, ayet: int) -> int | None:
    """(sure, ayet) konumunun düştüğü bölümün (cüz/sayfa) numarası."""
    if not baslangiclar:
        return None
    i = bisect.bisect_right(baslangiclar, (sure, ayet, 10**9)) - 1
    return baslangiclar[i][2] if i >= 0 else None


def meal_dosyalari(raw: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for d in (raw, raw / "meal"):
        if d.is_dir():
            for f in sorted(d.glob("*.txt")):
                if _MEAL_DOSYA.match(f.stem):
                    out[f.stem] = f
    return out


def meal_bilgileri(raw: Path) -> dict[str, dict]:
    tsv = raw / "meal" / "meal_listesi.tsv"
    out: dict[str, dict] = {}
    if tsv.exists():
        with tsv.open(encoding="utf-8") as f:
            next(f)
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 5:
                    out[p[0]] = {"dil": p[1], "dil_adi": p[2], "ad": p[3], "mutercim": p[4].rstrip(" *†").strip()}
    return out


def load_quran(target_db: str | Path, raw_dir: str | Path) -> dict:
    raw = Path(raw_dir)
    osmani = read_txt2(raw / "quran-uthmani.txt")
    sade = read_txt2(raw / "quran-simple-clean.txt")
    meta = read_metadata(raw / "quran-data.xml")
    bilgi = meal_bilgileri(raw)
    mealler = {mid: read_txt2(f) for mid, f in meal_dosyalari(raw).items()}

    if set(osmani) != set(sade):
        raise ValueError("Osmânî ve sade metinlerin ayet kümeleri farklı")
    beklenen = sum(s["ayet_sayisi"] for s in meta["sureler"])
    if len(osmani) != beklenen:
        raise ValueError(f"ayet sayısı {len(osmani)} != metadata {beklenen}")
    for mid, m in mealler.items():
        if set(m) != set(osmani):
            raise ValueError(f"meal {mid}: ayet kümesi metinle uyuşmuyor")
    varsayilan = VARSAYILAN_MEAL if VARSAYILAN_MEAL in mealler else next(
        (m for m in sorted(mealler) if m.startswith("tr.")), next(iter(sorted(mealler)), None))
    vm = mealler.get(varsayilan, {})

    conn = db.connect(target_db)
    try:
        db.init_schema(conn)
        # ayet_hadis bağları ayet/sure'ye bağlıdır: silinir, yüklemeden sonra yeniden kurulur
        baglar_vardi = conn.execute("SELECT EXISTS (SELECT 1 FROM ayet_hadis)").fetchone()[0]
        # Sure no (1-114) ve ayet id (mushaf sırası) her yüklemede aynıdır; tefsir gibi bağlı tablolar korunur.
        # Yeniden yazma süresince FK denetimi kapatılır, sonunda foreign_key_check ile doğrulanır.
        conn.execute("PRAGMA foreign_keys = OFF")
        for tablo in ("ayet_hadis", "meal", "meal_kaynak", "ayet", "sure"):
            conn.execute(f"DELETE FROM {tablo}")
        conn.executemany(
            "INSERT INTO sure (no, ad_ar, ad_latin, ad_en, ayet_sayisi, nuzul, nuzul_sirasi, kaynak) "
            "VALUES (:no, :ad_ar, :ad_latin, :ad_en, :ayet_sayisi, :nuzul, :nuzul_sirasi, :kaynak)",
            [{**s, "kaynak": KAYNAK} for s in meta["sureler"]],
        )
        rows = []
        ayet_id: dict[tuple[int, int], int] = {}
        for i, (s, a) in enumerate(sorted(osmani), start=1):
            ayet_id[(s, a)] = i
            m = vm.get((s, a))
            rows.append((
                i, s, a, osmani[(s, a)], sade[(s, a)], normalize(sade[(s, a)]),
                m, normalize_meal(m) if m else None, f"tanzil:{varsayilan}" if m else None,
                _bolum(meta["cuzler"], s, a), _bolum(meta["sayfalar"], s, a),
                meta["secdeler"].get((s, a)), KAYNAK,
            ))
        conn.executemany(
            "INSERT INTO ayet (id, sure, ayet, metin_ham, metin_sade, metin_norm, meal, meal_norm, meal_kaynak, "
            "cuz, sayfa, secde, kaynak) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
        for mid in sorted(mealler):
            b = bilgi.get(mid, {})
            conn.execute(
                "INSERT INTO meal_kaynak (meal_id, dil, dil_adi, ad, mutercim, varsayilan, kaynak) VALUES (?,?,?,?,?,?,?)",
                (mid, b.get("dil", mid.split(".")[0]), b.get("dil_adi"), b.get("ad", mid), b.get("mutercim"),
                 int(mid == varsayilan), f"tanzil:{mid}"),
            )
            conn.executemany(
                "INSERT INTO meal (ayet_id, meal_id, metin, metin_norm) VALUES (?,?,?,?)",
                [(ayet_id[k], mid, v, normalize_meal(v)) for k, v in sorted(mealler[mid].items())],
            )
        conn.commit()
        bozuk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if bozuk:
            raise RuntimeError(f"yabancı anahtar ihlali: {bozuk[:5]}")
        conn.execute("PRAGMA foreign_keys = ON")
        db.rebuild_ayet_fts(conn)
    finally:
        conn.close()
    bag_ozet = None
    if baglar_vardi:
        from etl.ayet_hadis_link import build_links  # döngüsel import olmasın diye burada

        bag_ozet = build_links(target_db)
    return {
        "sure": len(meta["sureler"]),
        "ayet": len(rows),
        "meal": f"tanzil:{varsayilan}" if varsayilan else None,
        "meal_sayisi": len(mealler),
        "secde": sum(1 for r in rows if r[11]),
        **({"ayet_hadis_yeniden": bag_ozet} if bag_ozet else {}),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("target_db")
    ap.add_argument("--raw-dir", default=str(db.ROOT / "data" / "raw" / "tanzil_quran"))
    args = ap.parse_args()
    print(load_quran(args.target_db, args.raw_dir))


if __name__ == "__main__":
    main()
