"""Elle inceleme listelerini ikinci bir Takrîb nüshasıyla karşılaştırır (veriyi değiştirmez).

Ana metin: OpenITI JK000121 (Avvâme tahkiki). Karşılaştırma: OpenITI Shamela0008609 (aynı madde
numaralaması; muhakkik ekleri [..] içinde ve çıkarılır). Aynı ayrıştırıcı (etl.takrib_parse) kullanılır.

Çıktılar (data/processed/):
  manual_review_tarih_nusha_kontrol.csv  : manual_review_tarih.csv + nusha2_vefat, db_vefat, durum
  manual_review_rumuz_nusha_kontrol.csv  : manual_review_rumuz.csv + nusha2_rumuz, durum

durum değerleri:
  kapandi_nusha_uyumlu      iki nüsha aynı yılı veriyor ve DB'deki değer bu
  kapandi_takribde_yil_yok  iki nüshada da çözülebilir yıl yok; NULL doğru
  kapandi_rumuz_yok         iki nüshada da rumuz yok
  kapandi_aralik_kurali_guncellendi  yalnız Kaggle; tabaka-1 hicret öncesi yıl kuralıyla DB'ye yazıldı
  kapandi_rumuz_uyumlu      iki nüsha aynı rumuzu veriyor (Kaggle çelişkisi Kaggle'dadır)
  acik_<neden>              uzman/matbu nüsha kontrolü gerekiyor

Kullanım: .venv/bin/python -m etl.takrib_nusha_kontrol [data/processed/hadis.db]
"""
from __future__ import annotations

import collections
import csv
import re
import sqlite3
import sys
from pathlib import Path

from etl.narrator_load import _is_in_tabaka_range
from etl.takrib_parse import parse_takrib_entry, parse_takrib_file

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
NUSHA2 = ROOT / "data" / "raw" / "openiti_takrib_alt" / "Shamela0008609-ara1"


def load_shamela(path: Path = NUSHA2) -> dict[int, dict]:
    txt = path.read_text(encoding="utf-8")
    out: dict[int, dict] = {}
    for m in re.finditer(r"### \| (\d+)-\s*\n((?:(?:# |~~).*\n?)+)", txt):
        t = re.split(r"\n# \[", m.group(2))[0]   # '# []' = numarasız sonraki madde
        t = re.sub(r"PageV\d+P\d+|ms\d+", " ", t)
        t = re.sub(r"^(# |~~)", "", t, flags=re.M)
        t = re.sub(r"\[[^\]]*\]", " ", t)   # muhakkik ekleri
        t = re.sub(r"\(\d+\)", " ", t)      # dipnot işaretleri
        t = re.sub(r"\bابن\b", "بن", re.sub(r"\s+", " ", t).strip())
        out.setdefault(int(m.group(1)), parse_takrib_entry(f"{m.group(1)} {t}"))
    return out


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def kontrol(db_path: Path) -> dict[str, collections.Counter]:
    jk, _ = parse_takrib_file()
    jk_by: dict[int, list[dict]] = collections.defaultdict(list)
    for e in jk:
        jk_by[e["madde_no"]].append(e)
    sh = load_shamela()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

    def db_vefat(rid: str):
        r = conn.execute("SELECT vefat FROM narrator WHERE ravi_id=?", (int(rid),)).fetchone()
        return None if r is None else r[0]

    tarih = []
    for r in _read(PROC / "manual_review_tarih.csv"):
        no = int(r["takrib_no"]) if r["takrib_no"] else None
        j = jk_by[no][0] if no in jk_by and len(jk_by[no]) == 1 else None
        s = sh.get(no) if no else None
        dbv = db_vefat(r["ravi_id"])
        if no is None:
            g = r["gerekce"].split("_")
            tab = int(g[2]) if r["gerekce"].startswith("kaggle_tabaka_") else None
            kv = int(r["kaggle_degeri"]) if r["kaggle_degeri"] else None
            if kv is not None and _is_in_tabaka_range(kv, tab) and dbv == kv:
                durum = "kapandi_aralik_kurali_guncellendi"
            else:
                durum = "acik_yalniz_kaggle"
        elif j is None or s is None:
            durum = "acik_ikinci_nushada_karsilik_yok"
        elif j["vefat"] is not None and j["vefat"] == s["vefat"]:
            durum = "kapandi_nusha_uyumlu" if dbv == j["vefat"] else "acik_db_nusha_farkli"
        elif j["vefat"] is None and s["vefat"] is None and j["vefat_ham"] is not None and dbv is None:
            durum = "acik_yuzyil_belirsiz"
        elif j["vefat"] is None and s["vefat"] is None:
            durum = "kapandi_takribde_yil_yok" if dbv is None else "acik_yuzyil_kaggle_tabakasindan"
        else:
            durum = "acik_nusha_farki"
        tarih.append({**r, "nusha2_vefat": "" if not s or s["vefat"] is None else s["vefat"],
                      "db_vefat": "" if dbv is None else dbv, "durum": durum})
    _write(PROC / "manual_review_tarih_nusha_kontrol.csv", tarih)

    rumuz = []
    for r in _read(PROC / "manual_review_rumuz.csv"):
        no = int(r["takrib_no"])
        j = jk_by[no][0] if len(jk_by.get(no, [])) == 1 else None
        s = sh.get(no)
        if j is None or s is None:
            durum = "acik_ikinci_nushada_karsilik_yok"
        elif r["gerekce"].startswith("kaynak_nusha_farki"):
            durum = "acik_kaynak_nusha_farki"
        elif not j["rumuz"] and not s["rumuz"]:
            durum = "kapandi_rumuz_yok"
        elif j["rumuz"] == s["rumuz"]:
            durum = "kapandi_rumuz_uyumlu"
        else:
            durum = "acik_nusha_farki"
        rumuz.append({**r, "nusha2_rumuz": " ".join(s["rumuz"]) if s else "", "durum": durum})
    _write(PROC / "manual_review_rumuz_nusha_kontrol.csv", rumuz)
    conn.close()
    return {"tarih": collections.Counter(x["durum"] for x in tarih),
            "rumuz": collections.Counter(x["durum"] for x in rumuz)}


def main() -> None:
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else PROC / "hadis.db"
    for ad, c in kontrol(db_path).items():
        print(ad, sum(c.values()), dict(c.most_common()))


if __name__ == "__main__":
    main()
