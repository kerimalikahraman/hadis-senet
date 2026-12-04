"""Faz 1 MCP araçları, sîga sözlüğü ve MCP kayıt katmanı birim testleri."""
from __future__ import annotations

import asyncio
import json

import pytest

from hadis_mcp.derece import DERECELER
from hadis_mcp.normalize import normalize_name
from hadis_mcp.sigha import SIGHALAR, TAHVIL, canonical_sigha, classify_sigha, is_tasrih
from hadis_mcp.tools.get_narrator import get_narrator
from hadis_mcp.tools.parse_isnad import parse_isnad
from hadis_mcp.tools.resolve_narrator import resolve_narrator
from hadis_mcp.tools.resources import DERECE_URI, SIGHA_URI, get_derece_sozlugu, get_sigha_listesi
from hadis_mcp.tools.search_hadith import search_hadith
from tests.fixtures import HADITH, ISNAD_LINKS, build_fixture_db


@pytest.fixture()
def fixture_db(tmp_path):
    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    yield conn, db_file
    conn.close()


# ---------------------------------------------------------------------------
# 1. sigha.py
# ---------------------------------------------------------------------------


def test_sigha_definitions_and_abbreviations():
    names = {s["sigha"] for s in SIGHALAR}
    for required in ("حدثنا", "حدثني", "أخبرنا", "أخبرني", "أنبأنا", "سمعت", "سمع", "عن", "أن", "قال", "ذكر"):
        assert required in names

    assert TAHVIL["isaret"] == "ح"
    assert canonical_sigha("ثنا") == "حدثنا"
    assert canonical_sigha("نا") == "حدثنا"
    assert canonical_sigha("أنا") == "أخبرنا"
    assert canonical_sigha("ثني") == "حدثني"
    assert canonical_sigha("وحدثنا") == "حدثنا"
    assert canonical_sigha("حَدَّثَنَا") == "حدثنا"

    assert classify_sigha("عن")["tur"] == "an'ane"
    assert classify_sigha("عن")["tur_ar"] == "عنعنة"
    assert classify_sigha("أن")["tur"] == "enne"
    assert is_tasrih("حدثنا") is True
    assert is_tasrih("أخبرني") is True
    assert is_tasrih("سمعت") is True
    assert is_tasrih("عن") is False
    assert is_tasrih("أن") is False


# ---------------------------------------------------------------------------
# 2. parse_isnad
# ---------------------------------------------------------------------------


def test_parse_isnad_bukhari_1():
    isnad_ham = HADITH[0][4]
    res = parse_isnad(isnad_ham)

    assert res["kaynak"] == "kural_seti"
    assert res["tahvil_sayisi"] == 0
    assert len(res["zincirler"]) == 1
    assert res["halkalar"] == res["zincirler"][0]

    expected_links = [row for row in ISNAD_LINKS if row[0] == 1]
    assert len(res["halkalar"]) == len(expected_links)

    for actual, (_, exp_sira, exp_name, _, exp_sigha) in zip(res["halkalar"], expected_links):
        assert actual["sira"] == exp_sira
        assert normalize_name(actual["ham_ad"]) == normalize_name(exp_name)
        assert actual["sigha"] == exp_sigha

    # Dua ve Peygamber anımı isimlere karışmamış olmalı
    joined = " ".join(h["ham_ad"] for h in res["halkalar"])
    assert "رضى" not in joined
    assert "المنبر" not in joined
    assert "رسول" not in joined


def test_parse_isnad_kopuk_fixture():
    isnad_ham = HADITH[1][4]
    res = parse_isnad(isnad_ham)
    expected_links = [row for row in ISNAD_LINKS if row[0] == 2]

    assert len(res["halkalar"]) == len(expected_links)
    for actual, (_, exp_sira, exp_name, _, exp_sigha) in zip(res["halkalar"], expected_links):
        assert actual["sira"] == exp_sira
        assert normalize_name(actual["ham_ad"]) == normalize_name(exp_name)
        assert actual["sigha"] == exp_sigha


def test_parse_isnad_tahvil_and_abbreviations():
    isnad = (
        "حدثنا يحيى بن يحيى ثنا مالك عن نافع عن ابن عمر "
        "ح وحدثنا قتيبة بن سعيد أنا الليث عن نافع عن ابن عمر رضي الله عنهما"
    )
    res = parse_isnad(isnad)

    assert res["tahvil_sayisi"] == 1
    assert len(res["zincirler"]) == 2
    assert res["halkalar"] == res["zincirler"][0]

    z0, z1 = res["zincirler"]
    assert [normalize_name(h["ham_ad"]) for h in z0] == [
        normalize_name(x) for x in ["يحيى بن يحيى", "مالك", "نافع", "ابن عمر"]
    ]
    assert [h["sigha"] for h in z0] == ["حدثنا", "حدثنا", "عن", "عن"]

    assert [normalize_name(h["ham_ad"]) for h in z1] == [
        normalize_name(x) for x in ["قتيبة بن سعيد", "الليث", "نافع", "ابن عمر"]
    ]
    assert [h["sigha"] for h in z1] == ["حدثنا", "أخبرنا", "عن", "عن"]


def test_parse_isnad_edge_cases():
    # Başında sîga olmayan zincir
    res_no_lead = parse_isnad("مالك عن نافع عن ابن عمر")
    assert len(res_no_lead["halkalar"]) == 3
    assert res_no_lead["halkalar"][0]["sigha"] is None
    assert normalize_name(res_no_lead["halkalar"][0]["ham_ad"]) == normalize_name("مالك")

    # Tek başına "قال" sîgası (ta'lîk)
    res_qala = parse_isnad("قال مالك عن نافع عن علي بن أبي طالب رضي الله عنه")
    assert res_qala["halkalar"][0]["sigha"] == "قال"
    assert normalize_name(res_qala["halkalar"][2]["ham_ad"]) == normalize_name("علي بن أبي طالب")

    # Sahabeden sonra gelen "أنها قالت" / "قال كنا..." metin başlangıcı halka uydurmamalı
    res_matn_tail = parse_isnad(
        "حدثنا يحيى بن بكير قال حدثنا الليث عن عقيل عن ابن شهاب عن عروة بن الزبير "
        "عن عائشة أم المؤمنين أنها قالت أول ما بدئ به رسول الله صلى الله عليه وسلم"
    )
    assert len(res_matn_tail["halkalar"]) == 6
    assert normalize_name(res_matn_tail["halkalar"][-1]["ham_ad"]).startswith(normalize_name("عائشة"))

    # Boş girdi
    empty = parse_isnad("   ")
    assert empty["halkalar"] == []
    assert empty["zincirler"] == []
    assert empty["kaynak"] == "kural_seti"


# ---------------------------------------------------------------------------
# 3. resolve_narrator
# ---------------------------------------------------------------------------


def test_resolve_narrator_ambiguous_without_neighbor(fixture_db):
    conn, _ = fixture_db
    res = resolve_narrator("عبد الله بن الزبير", conn=conn)

    assert res["kesin"] is False
    ids = {a["ravi_id"] for a in res["adaylar"]}
    assert {6, 7}.issubset(ids)
    assert res["kaynak"] != "veri_yok"
    # JSON-serileştirilebilir olmalı
    json.dumps(res, ensure_ascii=False)


def test_resolve_narrator_disambiguates_humeydi_with_sufyan(fixture_db):
    conn, _ = fixture_db

    # Komşu ham ad ile ("سفيان" = sonraki/hoca)
    res_str = resolve_narrator("عبد الله بن الزبير", sonraki="سفيان", conn=conn)
    assert res_str["kesin"] is True
    assert res_str["adaylar"][0]["ravi_id"] == 6  # الحميدي
    assert res_str["adaylar"][0]["skor"] > res_str["adaylar"][1]["skor"]
    assert "hoca-talebe" in res_str["adaylar"][0]["gerekce"]

    # Komşu çözülmüş ravi_id ile (5 = سفيان بن عيينة)
    res_id = resolve_narrator("عبد الله بن الزبير", sonraki=5, conn=conn)
    assert res_id["kesin"] is True
    assert res_id["adaylar"][0]["ravi_id"] == 6


def test_resolve_narrator_with_onceki_and_fuzzy(fixture_db):
    conn, _ = fixture_db

    # onceki = الحميدي (talebe) -> سفيان (hoca) doğrulanır
    res = resolve_narrator("سفيان", onceki="الحميدي", conn=conn)
    assert res["kesin"] is True
    assert res["adaylar"][0]["ravi_id"] == 5
    assert "hoca-talebe" in res["adaylar"][0]["gerekce"]

    # Bulanık eşleme (küçük yazım farkı)
    res_fuzzy = resolve_narrator("علقمة بن وقاس الليثى", conn=conn)
    assert len(res_fuzzy["adaylar"]) >= 1
    assert res_fuzzy["adaylar"][0]["ravi_id"] == 2
    assert res_fuzzy["adaylar"][0]["skor"] >= 0.80

    # Veri tabanında olmayan ravi -> uydurma yok
    res_missing = resolve_narrator("فلان بن علان المجهول تماما", conn=conn)
    assert res_missing["adaylar"] == []
    assert res_missing["kesin"] is False
    assert res_missing["kaynak"] == "veri_yok"


# ---------------------------------------------------------------------------
# 4. get_narrator
# ---------------------------------------------------------------------------


def test_get_narrator_found_and_not_found(fixture_db):
    conn, _ = fixture_db

    r = get_narrator(6, conn=conn)
    assert r["bulundu"] is True
    assert r["ravi_id"] == 6
    assert r["tam_ad"] == "عبد الله بن الزبير بن عيسى الحميدي"
    assert r["vefat"] == 219
    assert r["tabaka"] == 10
    assert r["hoca_sayisi"] == 1
    assert r["talebe_sayisi"] == 0
    assert r["kaynak"] == "TEST_FIXTURE"
    assert len(r["dereceler"]) == 1
    d = r["dereceler"][0]
    assert set(d.keys()) == {"munekkid", "lafz", "derece_kodu", "kaynak", "cilt", "sayfa"}
    assert d["derece_kodu"] == 2
    assert d["lafz"] == "ثقة حافظ فقيه"

    missing = get_narrator(99999, conn=conn)
    assert missing["bulundu"] is False
    assert missing["mesaj"] == "veri yok"
    assert missing["dereceler"] == []
    assert missing["kaynak"] == "veri_yok"


# ---------------------------------------------------------------------------
# 5. search_hadith
# ---------------------------------------------------------------------------


def test_search_hadith_fts5_and_short_query_like(fixture_db):
    conn, _ = fixture_db

    # Harekeli veya harekesiz 3+ harfli sorgu -> FTS5 trigram
    res = search_hadith("إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ", conn=conn)
    assert res["arama_yontemi"] == "fts5_trigram"
    assert res["toplam"] == 2
    assert res["kaynak"] == "TEST_FIXTURE"
    assert all(
        {"hadith_id", "kitap", "no", "isnad_onizleme", "metin_onizleme", "kaynak"}.issubset(item.keys())
        for item in res["sonuclar"]
    )

    # Kitap filtresi
    res_bukhari = search_hadith("الاعمال بالنيات", kitap="bukhari", conn=conn)
    assert res_bukhari["toplam"] == 1
    assert res_bukhari["sonuclar"][0]["kitap"] == "bukhari"
    assert res_bukhari["sonuclar"][0]["no"] == "1"

    # Bitişik olmayan çok kelimeli sorgu
    res_multi = search_hadith("الاعمال نوي", conn=conn)
    assert res_multi["toplam"] == 1
    assert res_multi["sonuclar"][0]["hadith_id"] == 1

    # 3 harften kısa sorgu -> LIKE yedeği
    res_short = search_hadith("ما", conn=conn)
    assert res_short["arama_yontemi"] == "like"
    assert res_short["toplam"] >= 1

    # İsnad içinde arama
    res_isnad = search_hadith("الحميدي", conn=conn)
    assert res_isnad["toplam"] == 2

    # Özel FTS5 karakterleri sözdizimi hatasına yol açmamalı
    res_special = search_hadith('"الاعمال" * (test)', conn=conn)
    assert res_special["toplam"] == 0
    assert res_special["kaynak"] == "veri_yok"

    # Boş sorgu
    res_empty = search_hadith("   ", conn=conn)
    assert res_empty["toplam"] == 0
    assert res_empty["kaynak"] == "veri_yok"


# ---------------------------------------------------------------------------
# 6. MCP resources & server registration
# ---------------------------------------------------------------------------


def test_resources_pure_helpers():
    d = get_derece_sozlugu()
    assert len(d["dereceler"]) == len(DERECELER) == 12
    assert d["kaynak"]

    s = get_sigha_listesi()
    assert len(s["sighalar"]) == len(SIGHALAR)
    assert s["tahvil"]["isaret"] == "ح"
    assert s["kaynak"]


def test_mcp_server_registers_faz1_tools_and_resources(fixture_db, monkeypatch):
    _, db_file = fixture_db
    monkeypatch.setenv("HADIS_DB", str(db_file))

    import hadis_mcp.server as srv

    async def _check():
        tools = await srv.mcp.list_tools()
        tool_map = {t.name: t for t in tools}
        for name in ("search_hadith", "parse_isnad", "resolve_narrator", "get_narrator"):
            assert name in tool_map
            assert tool_map[name].description

        resources = await srv.mcp.list_resources()
        uris = {str(r.uri) for r in resources}
        assert DERECE_URI in uris
        assert SIGHA_URI in uris

        derece_contents = await srv.mcp.read_resource(DERECE_URI)
        derece_payload = json.loads(derece_contents[0].content)
        assert len(derece_payload["dereceler"]) == 12

        sigha_contents = await srv.mcp.read_resource(SIGHA_URI)
        sigha_payload = json.loads(sigha_contents[0].content)
        assert sigha_payload["tahvil"]["isaret"] == "ح"

        # MCP üzerinden uçtan uca araç çağrısı doğrulaması (HADIS_DB ortam değişkeniyle)
        call_res = await srv.mcp.call_tool("get_narrator", {"ravi_id": 6})
        assert call_res is not None

    asyncio.run(_check())
