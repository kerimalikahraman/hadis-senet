"""ravi_id kararlılığı (tur 3): uzman etiketleri ravi_id'ye dayandığı için numaralar
yeniden yüklemede değişmemeli. ravi_id kalıcı data/processed/ravi_id_map.csv ile atanır."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from etl.narrator_load import (
    DEFAULT_RAVI_ID_MAP,
    _apply_ravi_id_map,
    load_ravi_id_map,
    save_ravi_id_map,
)

ROOT = Path(__file__).resolve().parent.parent
REAL_DB = ROOT / "data" / "processed" / "hadis.db"


def _t(no, ad):
    return {"madde_no": no, "tam_ad": ad}


def _k(kid, ad):
    return {"scholar_indx": kid, "ar_name": ad, "raw_name": ad}


def _map(rid, tno, kid, ad=""):
    return {"ravi_id": rid, "takrib_no": tno, "kaggle_id": kid, "tam_ad_norm": ad}


def test_harita_yoksa_sirali_numara():
    t = [_t(10, "الف"), _t(11, "باء")]
    k = [_k(500, "الف")]
    matched, t_only, k_only, rows, review = _apply_ravi_id_map(
        k, t, {"matched": [(0, 0, 95.0, "isim")]}, []
    )
    assert matched == [(1, 0, 0, 95.0, "isim")]
    assert t_only == [(2, 1)]
    assert k_only == []
    assert review == []
    assert {r["ravi_id"] for r in rows} == {1, 2}


def test_harita_varken_mevcut_numaralar_korunur_yeniler_max_arti_bir():
    # Kaynak sırası değişse bile haritadaki ravi_id'ler korunmalı.
    t = [_t(11, "باء"), _t(10, "الف"), _t(12, "جيم")]  # 12 yeni
    k = [_k(500, "الف"), _k(600, "دال")]                # 600 yeni
    existing = [_map(40, 10, 500), _map(7, 11, None)]
    res = {"matched": [(0, 1, 95.0, "isim")]}
    matched, t_only, k_only, rows, review = _apply_ravi_id_map(k, t, res, existing)

    assert (40, 0, 1) in [(m[0], m[1], m[2]) for m in matched]
    assert (7, 0) in t_only
    yeni = {r["ravi_id"]: r for r in rows if r["ravi_id"] > 40}
    assert set(yeni) == {41, 42}
    assert {r["takrib_no"] for r in yeni.values()} == {12, None}
    assert {r["kaggle_id"] for r in yeni.values()} == {None, 600}
    assert review == []


def test_eslesme_degisikligi_sessizce_uygulanmaz():
    # Haritada (10, 500) çifti var; yeni eşleştirici 500'ü 11'e bağlamak istiyor.
    t = [_t(10, "الف"), _t(11, "الف اخر")]
    k = [_k(500, "الف")]
    existing = [_map(3, 10, 500), _map(4, 11, None)]
    res = {"matched": [(0, 1, 90.0, "isim")]}
    matched, t_only, _k_only, _rows, review = _apply_ravi_id_map(k, t, res, existing)

    assert [(m[0], m[1], m[2]) for m in matched] == [(3, 0, 0)]  # eski çift korunur
    assert (4, 1) in t_only
    assert any(r["islem"] == "eslesme_degisikligi_engellendi" and r["eski_ravi_id"] == 3 for r in review)


def test_birlesme_onerisi_engellenir():
    # İki ayrı kayıt (yalnız Takrîb 10 ve yalnız Kaggle 500) yeni eşleştirmede birleşmek istiyor.
    t = [_t(10, "الف")]
    k = [_k(500, "الف")]
    existing = [_map(1, 10, None), _map(2, None, 500)]
    res = {"matched": [(0, 0, 92.0, "isim")]}
    matched, t_only, k_only, _rows, review = _apply_ravi_id_map(k, t, res, existing)

    assert matched == []
    assert t_only == [(1, 0)] and k_only == [(2, 0)]
    assert {r["islem"] for r in review} == {"birlesme_onerisi_engellendi"}


def test_harita_dosyasi_gidis_donus(tmp_path):
    p = tmp_path / "m.csv"
    rows = [_map(2, None, 9, "ب"), _map(1, 5, None, "ا")]
    save_ravi_id_map(rows, p)
    back = load_ravi_id_map(p)
    assert [r["ravi_id"] for r in back] == [1, 2]
    assert back[0]["takrib_no"] == 5 and back[0]["kaggle_id"] is None
    assert back[1]["takrib_no"] is None and back[1]["kaggle_id"] == 9
    assert load_ravi_id_map(tmp_path / "yok.csv") == []


def test_gercek_db_harita_ile_tutarli():
    """Yüklenen hadis.db'deki her ravi, haritadaki ravi_id'sini taşımalı."""
    if not REAL_DB.exists() or not Path(DEFAULT_RAVI_ID_MAP).exists():
        pytest.skip("gerçek veri tabanı veya ravi_id_map.csv yok")
    harita = {r["ravi_id"]: r for r in load_ravi_id_map(DEFAULT_RAVI_ID_MAP)}
    conn = sqlite3.connect(f"file:{REAL_DB}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT ravi_id, dis_kimlik FROM narrator").fetchall()
    finally:
        conn.close()
    assert rows, "narrator tablosu boş"
    uyumsuz = []
    for rid, dk_json in rows:
        dk = json.loads(dk_json) if dk_json else {}
        m = harita.get(rid)
        if m is None or m["takrib_no"] != dk.get("takrib_no") or m["kaggle_id"] != dk.get("kaggle_id"):
            uyumsuz.append(rid)
    assert not uyumsuz, f"{len(uyumsuz)} ravi haritayla uyumsuz, ör. {uyumsuz[:5]}"
    # Harita numaraları tekil
    assert len(harita) == len(load_ravi_id_map(DEFAULT_RAVI_ID_MAP))
