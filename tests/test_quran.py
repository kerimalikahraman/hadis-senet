"""Tur 7: Kur'an yükleyici ve araçları (sentetik mini Tanzil dosyalarıyla)."""
from __future__ import annotations

import sqlite3

import pytest

from etl.quran_load import load_quran
from hadis_mcp.normalize import normalize_latin
from hadis_mcp.tools.get_ayah import get_ayah
from hadis_mcp.tools.search_quran import search_quran

META = """<?xml version="1.0" encoding="utf-8" ?>
<quran type="metadata">
  <suras>
    <sura index="1" ayas="2" start="0" name="الفاتحة" tname="Al-Faatiha" ename="The Opening" type="Meccan" order="5" />
    <sura index="2" ayas="3" start="2" name="البقرة" tname="Al-Baqara" ename="The Cow" type="Medinan" order="87" />
  </suras>
  <juzs><juz index="1" sura="1" aya="1" /><juz index="2" sura="2" aya="3" /></juzs>
  <pages><page index="1" sura="1" aya="1" /><page index="2" sura="2" aya="1" /></pages>
  <sajdas><sajda index="1" sura="2" aya="2" type="recommended" /></sajdas>
</quran>
"""
OSMANI = """1|1|بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ
1|2|ٱلْحَمْدُ لِلَّهِ رَبِّ ٱلْعَٰلَمِينَ
2|1|الٓمٓ
2|2|ذَٰلِكَ ٱلْكِتَٰبُ لَا رَيْبَ ۛ فِيهِ ۛ هُدًى لِّلْمُتَّقِينَ
2|3|ٱلَّذِينَ يُؤْمِنُونَ بِٱلْغَيْبِ

# Tanzil telif bloğu
"""
SADE = """1|1|بسم الله الرحمن الرحيم
1|2|الحمد لله رب العالمين
2|1|الم
2|2|ذلك الكتاب لا ريب فيه هدى للمتقين
2|3|الذين يؤمنون بالغيب
"""
MEAL = """1|1|Rahman ve Rahim olan Allah'ın adıyla:
1|2|Hamd, Alemlerin Rabbi Allah'a mahsustur.
2|1|Elif Lam Mim.
2|2|Bu, kendisinde şüphe olmayan Kitap'tır.
2|3|Onlar gayba inanırlar.
"""


MEAL_EN = """1|1|In the name of Allah, the Entirely Merciful, the Especially Merciful.
1|2|[All] praise is [due] to Allah, Lord of the worlds -
2|1|Alif, Lam, Meem.
2|2|This is the Book about which there is no doubt, a guidance for those conscious of Allah -
2|3|Who believe in the unseen.
"""


@pytest.fixture()
def qdb(tmp_path):
    raw = tmp_path / "tanzil"
    raw.mkdir()
    (raw / "quran-data.xml").write_text(META, encoding="utf-8")
    (raw / "quran-uthmani.txt").write_text(OSMANI, encoding="utf-8")
    (raw / "quran-simple-clean.txt").write_text(SADE, encoding="utf-8")
    (raw / "tr.diyanet.txt").write_text(MEAL, encoding="utf-8")  # eski yerleşim: kökte
    (raw / "meal").mkdir()
    (raw / "meal" / "en.sahih.txt").write_text(MEAL_EN, encoding="utf-8")
    (raw / "meal" / "meal_listesi.tsv").write_text(
        "meal_id\tdil\tdil_adi\tad\tmutercim\nen.sahih\ten\tEnglish\tSaheeh International\tSaheeh International *\n",
        encoding="utf-8")
    db_path = tmp_path / "q.db"
    stats = load_quran(db_path, raw)
    assert stats == {"sure": 2, "ayet": 5, "meal": "tanzil:tr.diyanet", "meal_sayisi": 2, "secde": 1}
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def test_yukleme_cuz_sayfa_secde(qdb):
    rows = qdb.execute("SELECT sure, ayet, cuz, sayfa, secde, kaynak FROM ayet ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [
        (1, 1, 1, 1, None, "tanzil_quran"),
        (1, 2, 1, 1, None, "tanzil_quran"),
        (2, 1, 1, 2, None, "tanzil_quran"),
        (2, 2, 1, 2, "recommended", "tanzil_quran"),
        (2, 3, 2, 2, None, "tanzil_quran"),
    ]
    # orijinal Osmânî metin saklanır
    assert "ٱلْكِتَٰبُ" in qdb.execute("SELECT metin_ham FROM ayet WHERE sure=2 AND ayet=2").fetchone()[0]


def test_arapca_arama_harekesiz_sorgu(qdb):
    r = search_quran("لا ريب فيه", conn=qdb)
    assert [(x["sure"], x["ayet"]) for x in r["sonuclar"]] == [(2, 2)]
    assert r["alan"] == "ayet_metni" and r["kaynak"] == "tanzil_quran"
    assert r["sonuclar"][0]["sure_adi"] == "البقرة"


def test_meal_arama_turkce_katlama(qdb):
    r = search_quran("ŞÜPHE", conn=qdb)
    assert [(x["sure"], x["ayet"]) for x in r["sonuclar"]] == [(2, 2)]
    r = search_quran("allahin", conn=qdb)
    assert {(x["sure"], x["ayet"]) for x in r["sonuclar"]} == {(1, 1)}
    assert search_quran("gayba", sure=1, conn=qdb)["toplam"] == 0


def test_get_ayah_numara_ad_aralik(qdb):
    r = get_ayah(2, 2, conn=qdb)
    assert r["ayetler"][0]["meal"].startswith("Bu, kendisinde")
    assert get_ayah("Bakara", 1, 3, conn=qdb)["sure"]["no"] == 2
    assert len(get_ayah("البقرة", 1, 3, conn=qdb)["ayetler"]) == 3
    assert len(get_ayah("Fatiha", conn=qdb)["ayetler"]) == 2
    assert get_ayah("sure 1", 1, conn=qdb)["sure"]["no"] == 1
    assert "hata" in get_ayah(2, 9, conn=qdb)
    assert "hata" in get_ayah(115, 1, conn=qdb)


def test_normalize_latin():
    assert normalize_latin("İBLİS, Allah'ın ŞEYTANI; ıslah Âdem’e") == "iblis allahin seytani islah ademe"


def test_hadis_db_yoksa_tablo_yok(tmp_path):
    conn = sqlite3.connect(tmp_path / "bos.db")
    conn.row_factory = sqlite3.Row
    assert search_quran("الله", conn=conn)["arama_yontemi"] == "tablo_yok"
    assert get_ayah(1, 1, conn=conn)["kaynak"] == "veri_yok"


def test_cok_dilli_meal(qdb):
    from hadis_mcp.tools.search_quran import list_meals

    r = search_quran("NO DOUBT", conn=qdb)
    assert [(x["sure"], x["ayet"]) for x in r["sonuclar"]] == [(2, 2)]
    assert r["sonuclar"][0]["eslesen_meal"]["meal_id"] == "en.sahih"
    assert r["sonuclar"][0]["meal_id"] == "tr.diyanet"  # varsayılan meal (bu mini veride Elmalılı yok)
    assert search_quran("doubt", dil="tr", conn=qdb)["toplam"] == 0
    assert search_quran("doubt", meal="zz", conn=qdb)["arama_yontemi"] == "meal_yok"
    a = get_ayah(2, 2, meal="en,tr", conn=qdb)["ayetler"][0]
    assert [m["meal_id"] for m in a["mealler"]] == ["en.sahih", "tr.diyanet"]
    mealler = list_meals(conn=qdb)["mealler"]
    assert {m["meal_id"]: m["varsayilan"] for m in mealler} == {"en.sahih": False, "tr.diyanet": True}
    assert next(m for m in mealler if m["meal_id"] == "en.sahih")["mutercim"] == "Saheeh International"
