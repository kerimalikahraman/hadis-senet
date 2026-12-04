"""Entegrasyon testleri (orkestratör): Faz 1 + Faz 2 araçlarının birlikte davranışı."""
from __future__ import annotations

from hadis_mcp.tools.analyze_isnad import analyze_isnad
from hadis_mcp.tools.resolve_narrator import resolve_narrator
from tests.fixtures import build_fixture_db


def _isnad(conn, hid):
    return conn.execute("SELECT isnad_ham FROM hadith WHERE id = ?", (hid,)).fetchone()[0]


def test_ham_metinde_kopukluk_belirsiz_esleme_sayilmaz(tmp_path):
    """Süfyân → Ömer: kimlik kesin, bağlantı kopuk. Eşleme belirsizliği olarak görünmemeli."""
    conn = build_fixture_db(tmp_path / "t.db")
    r = analyze_isnad(isnad=_isnad(conn, 2), conn=conn)
    assert [(k["talebe_id"], k["hoca_id"]) for k in r["kopuk_baglantilar"]] == [(5, 1)]
    assert r["belirsiz_halkalar"] == []


def test_ham_metinde_sahih_zincir_temiz(tmp_path):
    conn = build_fixture_db(tmp_path / "t.db")
    r = analyze_isnad(isnad=_isnad(conn, 1), conn=conn)
    assert r["kopuk_baglantilar"] == []
    assert r["belirsiz_halkalar"] == []


def test_tek_aday_baglam_uyumsuz_isaretlenir(tmp_path):
    conn = build_fixture_db(tmp_path / "t.db")
    res = resolve_narrator("عمر بن الخطاب", onceki=5, conn=conn)  # talebe: Süfyân b. Uyeyne
    assert res["kesin"] is True
    assert res["adaylar"][0]["ravi_id"] == 1
    assert res["adaylar"][0]["baglam_uyumsuz"] is True


def test_esadli_ravide_tek_sonuc_uydurulmaz(tmp_path):
    """Plan kuralı: emin değilse aday listesi döner."""
    conn = build_fixture_db(tmp_path / "t.db")
    res = resolve_narrator("عبد الله بن الزبير", conn=conn)
    assert res["kesin"] is False
    assert {a["ravi_id"] for a in res["adaylar"]} >= {6, 7}
