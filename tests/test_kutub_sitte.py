"""Kütüb-i Sitte yüklemesi (gerçek veri; hadis.db yoksa atlanır)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "processed" / "hadis.db"
BEKLENEN = {"bukhari": 7008, "muslim": 5362, "abudavud": 4590, "tirmizi": 3891, "nesai": 5662, "ibnmace": 4332}


@pytest.fixture(scope="module")
def conn():
    if not REAL_DB.exists():
        pytest.skip("gerçek veri tabanı yok")
    c = sqlite3.connect(f"file:{REAL_DB}?mode=ro", uri=True)
    yield c
    c.close()


def test_alti_kitap_yuklu(conn):
    sayilar = dict(conn.execute("SELECT kitap, COUNT(*) FROM hadith GROUP BY kitap").fetchall())
    # Tur 6'dan beri başka kitaplar da var; Kütüb-i Sitte sayıları değişmemeli.
    assert {k: sayilar.get(k) for k in BEKLENEN} == BEKLENEN


def test_buhari_muslim_hadith_id_degismedi(conn):
    # Taslak altın set ve etiketleme aracı hadith_id kullanır: Buhârî 1..7008, Müslim 7009..12370.
    assert conn.execute("SELECT kitap, no FROM hadith WHERE id = 1").fetchone() == ("bukhari", "1")
    assert conn.execute("SELECT kitap FROM hadith WHERE id = 12370").fetchone() == ("muslim",)
    assert conn.execute("SELECT MIN(id) FROM hadith WHERE kitap NOT IN ('bukhari','muslim')").fetchone()[0] > 12370


def test_her_kitapta_isnad_link_var(conn):
    rows = dict(conn.execute(
        "SELECT h.kitap, COUNT(DISTINCT l.hadith_id) FROM isnad_link l JOIN hadith h ON h.id = l.hadith_id GROUP BY h.kitap"
    ).fetchall())
    for kitap, n in BEKLENEN.items():
        assert rows.get(kitap, 0) >= 0.98 * n, kitap
