"""Tur 10: Elmalılı tefsiri ayrıştırma yardımcıları ve tefsir araçları (sentetik veri; PDF gerekmez)."""
from __future__ import annotations

import pytest

from etl.elmalili_load import Bolum, _paragraflar, _satir_metni, ayet_araliklari
from hadis_mcp import db
from hadis_mcp.normalize import normalize_meal
from hadis_mcp.tools.tefsir import get_tafsir, search_tafsir


def _span(text, x0, x1, font="AGaramondPro-Regular", size=12.0):
    return {"text": text, "bbox": (x0, 0, x1, 10), "font": font, "size": size}


def test_satir_metni_bosluk_ve_isaretler():
    # dipnot işareti atılınca bitişik kalan kelime yapışık kalır; aradaki boşluk x farkından gelir
    assert _satir_metni([_span("Semâ çatladığı", 0, 50), _span("vakit", 52, 70), _span("(1)", 71.5, 80)]) == \
        "Semâ çatladığı vakit (1)"
    assert _satir_metni([_span("gayrı buyûta", 0, 40), _span("A", 42, 48, font="Simgeler-Regular"),
                         _span("evlerinizin", 50, 80)]) == "gayrı buyûta — evlerinizin"
    assert _satir_metni([_span("bak", 0, 10), _span("ِّóُ×ْĤ", 12, 20, font="TraditionalNaskh")]) == "bak [Arapça ibare]"


def test_paragraflar_tire_birlestirme():
    assert _paragraflar(["Ho-", "rasan’da ve", "Konya’da", "\n", "Yeni paragraf"]) == "Horasan’da ve Konya’da\nYeni paragraf"


def _b(tur, sira, ilk=None, meal="", metin="x"):
    b = Bolum(tur, sira, "S", 1, 10)
    b.ilk_ayet = ilk
    b.meal = [meal] if meal else []
    b.metin = [metin]
    return b


def test_ayet_araliklari():
    bol = [
        _b("giris", 1, metin="giriş"),
        _b("grup", 1, 1, "Hamd (1) ..."),
        _b("grup", 1, 5, "(5)"),
        _b("grup", 1, 3, "(3) geri giden"),   # öncekine katılır
        _b("giris", 2), _b("grup", 2, 2, "(2)"),  # ilk grup 1'e genişletilir
    ]
    kay, uyari = ayet_araliklari(bol, {1: 7, 2: 4})
    assert [(k["sure"], k["ayet_bas"], k["ayet_son"]) for k in kay] == [(1, 0, 0), (1, 1, 4), (1, 5, 7), (2, 0, 0), (2, 1, 4)]
    assert any("öncekine katıldı" in u for u in uyari) and any("1'e genişletildi" in u for u in uyari)


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init_schema(c)
    c.execute("INSERT INTO sure (no, ad_ar, ayet_sayisi, kaynak) VALUES (24, 'النور', 64, 't')")
    c.execute("INSERT INTO tefsir_kaynak (tefsir_id, ad, muellif, kaynak, lisans) VALUES "
              "('elmalili', 'Hak Dini Kur''an Dili', 'Elmalılı', 'yek_elmalili', 'belirsiz — yalnızca yerel kullanım')")
    uzun = "Giriş paragrafı.\n" + "lafız " * 3000 + "\nBurada istînâs edip selâm vermedikçe girmeyiniz."
    for bas, son, metin in [(0, 0, "Nûr sûresi girişi."), (27, 31, uzun), (32, 34, "Nikâh emri.")]:
        c.execute("INSERT INTO tefsir (tefsir_id, sure, ayet_bas, ayet_son, meal, metin, metin_norm, cilt, "
                  "sayfa_bas, sayfa_son, orijinal_sayfa) VALUES ('elmalili', 24, ?, ?, 'meal', ?, ?, 4, 235, 248, '3497-3509')",
                  (bas, son, metin, normalize_meal(metin)))
    c.execute("INSERT INTO tefsir_fts(tefsir_fts) VALUES('rebuild')")
    c.commit()
    yield c
    c.close()


def test_get_tafsir_sayfalama(conn):
    r = get_tafsir(24, 31, uzunluk=1000, conn=conn)
    assert r["ayet_grubu"] == "24:27-31" and r["meal"] == "meal" and len(r["metin"]) == 1000
    assert r["onceki_grup"] is None and r["sonraki_grup"] == "24:32"
    r2 = get_tafsir(24, 31, baslangic=r["sonraki_baslangic"], uzunluk=30000, conn=conn)
    assert r2["meal"] is None and r2["sonraki_baslangic"] is None and r2["metin"].endswith("girmeyiniz.")
    assert get_tafsir(24, conn=conn)["ayet_grubu"] == "sure girişi"
    assert "lisans" in r["kaynak"]
    assert get_tafsir(24, 31, tefsir="yok", conn=conn)["kaynak"] == "veri_yok"


def test_search_tafsir_alinti(conn):
    r = search_tafsir("ISTINAS", conn=conn)
    assert [x["ayet_grubu"] for x in r["sonuclar"]] == ["24:27-31"]
    assert "istînâs" in r["sonuclar"][0]["alinti"]
    assert search_tafsir("bulunmayan kelime", conn=conn)["toplam"] == 0
