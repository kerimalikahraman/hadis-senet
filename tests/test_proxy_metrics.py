"""eval/proxy_metrics.py birim testleri (eslem)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from eval import proxy_metrics as pm
from hadis_mcp import db
from tests.fixtures import build_fixture_db


def test_parse_rumuz_handles_list_str_and_invalid():
    assert pm.parse_rumuz('{"rumuz": ["خ", "ع"]}') == {"خ", "ع"}
    assert pm.parse_rumuz('{"rumuz": "م خت"}') == {"م", "خت"}
    assert pm.parse_rumuz('{"rumuz": []}') == set()
    assert pm.parse_rumuz(None) == set()
    assert pm.parse_rumuz("bozuk-json") == set()


def test_compute_metrics_rumuz_special_and_ts():
    rumuz_map = {
        1: {"ع"},
        2: {"خ"},
        3: {"خت"},   # Buhârî ta'lîk (خ/ع değil -> uyumsuz + özel rapor)
        4: {"م"},
        5: {"مق"},   # Müslim mukaddime
        6: {"بخ"},   # el-Edebü'l-Müfred
        7: set(),    # rumuzsuz
    }
    ts_pairs = {(2, 1), (4, 3)}  # (hoca_id, talebe_id)

    chains = [
        {
            "hadith_id": 1,
            "kitap": "bukhari",
            "no": "1",
            "halkalar": [
                {"sira": 0, "ham_ad": "a", "ravi_id": 1, "tam_ad": "A", "kesin": True, "skor": 1.0, "gerekce": "", "onceki_ham": None, "sonraki_ham": "b"},
                {"sira": 1, "ham_ad": "b", "ravi_id": 2, "tam_ad": "B", "kesin": True, "skor": 1.0, "gerekce": "", "onceki_ham": "a", "sonraki_ham": "c"},
                {"sira": 2, "ham_ad": "c", "ravi_id": 3, "tam_ad": "C", "kesin": False, "skor": 0.7, "gerekce": "", "onceki_ham": "b", "sonraki_ham": "d"},
                {"sira": 3, "ham_ad": "d", "ravi_id": 6, "tam_ad": "D", "kesin": False, "skor": 0.7, "gerekce": "", "onceki_ham": "c", "sonraki_ham": None},
            ],
        },
        {
            "hadith_id": 2,
            "kitap": "muslim",
            "no": "1",
            "halkalar": [
                {"sira": 0, "ham_ad": "e", "ravi_id": 4, "tam_ad": "E", "kesin": True, "skor": 1.0, "gerekce": "", "onceki_ham": None, "sonraki_ham": "f"},
                {"sira": 1, "ham_ad": "f", "ravi_id": 5, "tam_ad": "F", "kesin": False, "skor": 0.7, "gerekce": "", "onceki_ham": "e", "sonraki_ham": "g"},
                {"sira": 2, "ham_ad": "g", "ravi_id": 7, "tam_ad": "G", "kesin": False, "skor": 0.6, "gerekce": "", "onceki_ham": "f", "sonraki_ham": "h"},
                {"sira": 3, "ham_ad": "h", "ravi_id": None, "tam_ad": None, "kesin": False, "skor": None, "gerekce": "", "onceki_ham": "g", "sonraki_ham": None},
            ],
        },
    ]

    summary, mismatches = pm.compute_metrics(chains, rumuz_map, ts_pairs)
    t = summary["tumu"]
    b = summary["bukhari"]
    m = summary["muslim"]

    assert t["halka"] == 8
    assert t["kesin"] == 3
    assert t["cozulemeyen"] == 1
    assert t["rumuzsuz"] == 1
    assert b["rumuz_kesin"] == 1.0       # 2/2 (ع, خ)
    assert b["rumuz_belirsiz"] == 0.0    # 0/2 (خت, بخ)
    assert m["rumuz_kesin"] == 1.0       # 1/1 (م)
    assert m["rumuz_belirsiz"] == 0.0    # 0/1 (مق)
    assert t["ozel_rumuz"]["خت"] == 1
    assert t["ozel_rumuz"]["مق"] == 1
    assert t["ozel_rumuz"]["بخ"] == 1
    # Ardışık çiftler: bukhari (1->2 ts OK, 2->3 no, 3->6 no) + muslim (4->5 no, 5->7 no) => 1/5 = 0.2
    assert t["cift_toplam"] == 5
    assert t["cift_ts_ok"] == 1
    assert t["ts_orani"] == 0.2
    assert len(mismatches) == 5  # 3 uyumsuz + 1 rumuzsuz + 1 cozulemeyen


def test_evaluate_proxy_and_csv_append_on_fixture(tmp_path: Path):
    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    # Fikstürdeki ravilere Takrîb rumuzu ekle
    for rid in range(1, 8):
        conn.execute(
            "UPDATE narrator SET dis_kimlik = ? WHERE ravi_id = ?",
            (json.dumps({"rumuz": ["ع"]}, ensure_ascii=False), rid),
        )
    conn.commit()
    conn.close()

    summary, mismatches, elapsed = pm.evaluate_proxy(db_file, n=10, seed=42, jobs=1)
    assert summary["tumu"]["isnad"] == 1  # fikstürde yalnız 1 bukhari hadisi var (diğeri 'synthetic')
    assert summary["bukhari"]["halka"] == 6
    assert summary["bukhari"]["kesin_orani"] == 1.0
    assert summary["bukhari"]["rumuz_kesin"] == 1.0
    assert summary["bukhari"]["ts_orani"] == 1.0
    assert mismatches == []
    assert elapsed >= 0.0

    csv_path = tmp_path / "proxy_results.csv"
    pm.append_proxy_csv(summary, etiket="t1", seed=42, elapsed=elapsed, csv_path=csv_path)
    pm.append_proxy_csv(summary, etiket="t2", seed=42, elapsed=elapsed, csv_path=csv_path)

    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert len(rows) == 2
    assert [r["etiket"] for r in rows] == ["t1", "t2"]
    assert float(rows[0]["rumuz_kesin_bukhari"]) == 1.0
