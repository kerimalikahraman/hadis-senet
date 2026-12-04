"""Tur 8: ayet–hadis bağları (sentetik mini veri)."""
from __future__ import annotations

import pytest

from etl.ayet_hadis_link import build_links
from hadis_mcp import db
from hadis_mcp.normalize import normalize
from hadis_mcp.tools.ayet_hadis import ayah_hadiths, hadith_ayahs

AYETLER = [
    # (id, sure, ayet, sade)
    (1, 1, 1, "بسم الله الرحمن الرحيم"),
    (2, 1, 2, "الحمد لله رب العالمين"),
    (3, 2, 1, "بسم الله الرحمن الرحيم الم"),
    (4, 2, 2, "ذلك الكتاب لا ريب فيه هدى للمتقين"),
    (5, 2, 3, "الذين يؤمنون بالغيب ويقيمون الصلاة ومما رزقناهم ينفقون"),
    (6, 24, 31, "وقل للمؤمنات يغضضن من أبصارهن ويحفظن فروجهن ولا يبدين زينتهن إلا ما ظهر منها وليضربن بخمرهن على جيوبهن"),
]
HADISLER = [
    # (id, kitap, no, metin, bab)
    (1, "bukhari", "1", "قال النبي ثم قرأ { ذلك الكتاب لا ريب فيه هدى للمتقين }", None),                     # tam, işaretli
    (2, "bukhari", "2", "كان يقول في دعائه الحمد لله رب العالمين ثم يسلم", None),                              # kısa, işaretsiz
    (3, "bukhari", "3", "بسم الله الرحمن الرحيم من محمد رسول الله إلى هرقل", None),                            # besmele: bağ yok
    (4, "bukhari", "4", "يرحم الله نساء المهاجرات لما أنزل الله وليضربن بخمرهن على جيوبهن شققن مروطهن", None),  # kısa kesit, işaretli
    (5, "ahmed", "5", "من قرأ سورة البقرة في ليلة", None),                                                     # sure adı
    (6, "nesai_kubra", "6", "حدثنا فلان", "باب قوله الذين يؤمنون بالغيب ويقيمون الصلاة"),                       # bab
    (7, "bukhari", "7", "الذين يؤمنون بالغيب ويقيمون الصلاة ومما قوم صالحون", None),                            # kısmi 6, işaretsiz -> dusuk
    (8, "bukhari", "8", "الذين يؤمنون بالغيب ويقيمون الصلاة قوم صالحون", None),                                 # 5 kelime, işaretsiz -> bağ yok
]


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init_schema(c)
    c.executemany("INSERT INTO sure (no, ad_ar, ad_latin, ayet_sayisi, kaynak) VALUES (?,?,?,?, 't')",
                  [(1, "الفاتحة", "Al-Faatiha", 7), (2, "البقرة", "Al-Baqara", 286), (24, "النور", "An-Noor", 64)])
    c.executemany("INSERT INTO ayet (id, sure, ayet, metin_ham, metin_sade, metin_norm, kaynak) VALUES (?,?,?,?,?,?, 't')",
                  [(i, s, a, t, t, normalize(t)) for i, s, a, t in AYETLER])
    c.executemany("INSERT INTO hadith (id, kitap, no, metin_ham, metin_norm, bab, kaynak) VALUES (?,?,?,?,?,?, 'open_hadith')",
                  [(i, k, n, m, normalize(m), b) for i, k, n, m, b in HADISLER])
    c.commit()
    build_links(tmp_path / "t.db")
    yield c
    c.close()


def _bag(conn, hid):
    return {(r["sure"], r["ayet"], r["tur"]): (r["guc"], r["guven"])
            for r in conn.execute("SELECT * FROM ayet_hadis WHERE hadith_id = ?", (hid,))}


def test_turler_ve_guven(conn):
    assert _bag(conn, 1) == {(2, 2, "iktibas"): ("tam", "yuksek")}
    assert _bag(conn, 2) == {(1, 2, "iktibas"): ("kisa", "dusuk")}
    assert _bag(conn, 3) == {}  # besmele bağlanmaz
    assert _bag(conn, 4) == {(24, 31, "iktibas"): ("kisa_kesit", "orta")}
    assert _bag(conn, 5) == {(2, 0, "sure_adi"): (None, "yuksek")}
    assert _bag(conn, 6) == {(2, 3, "bab"): ("kisa_kesit", "yuksek")}
    assert _bag(conn, 7) == {(2, 3, "iktibas"): ("kismi", "dusuk")}
    assert _bag(conn, 8) == {}


def test_ayah_hadiths_guven_suzgeci(conn):
    r = ayah_hadiths(2, 3, conn=conn)
    assert [x["hadith_id"] for x in r["sonuclar"]] == [6]
    assert r["hadis_sayisi_guvene_gore"] == {"yuksek": 1, "dusuk": 1}
    r = ayah_hadiths(2, 3, min_guven="dusuk", conn=conn)
    assert [x["hadith_id"] for x in r["sonuclar"]] == [6, 7]
    r = ayah_hadiths(2, conn=conn)  # sure geneli: sure adı bağı da gelir
    assert {x["hadith_id"] for x in r["sonuclar"]} == {1, 5, 6}


def test_hadith_ayahs(conn):
    r = hadith_ayahs(4, conn=conn)
    assert r["toplam"] == 1 and r["ayetler"][0]["sure"] == 24 and r["ayetler"][0]["ayet"] == 31
    assert r["ayetler"][0]["bag"]["alinti_isareti"] is True
    assert hadith_ayahs(999, conn=conn)["kaynak"] == "veri_yok"
