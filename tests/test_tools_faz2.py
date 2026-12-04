"""Faz 2 analiz araçları birim ve entegrasyon testleri.

Kapsam:
    - ``hadis_mcp.tools.check_ittisal``
    - ``hadis_mcp.tools.analyze_isnad``
    - ``hadis_mcp.graph`` ve ``hadis_mcp.tools.build_tarik_tree``
    - ``MCPServer`` kayıt doğrulaması

Tüm testler ``tests/fixtures.py`` üzerindeki ``build_fixture_db()`` ile geçici
SQLite veri tabanlarında çalışır; ``tests/fixtures.py`` değiştirilmez.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from mcp.server.mcpserver import MCPServer

from hadis_mcp import db
from hadis_mcp.graph import build_tarik_digraph, find_medar_candidates, to_dot, to_mermaid
from hadis_mcp.normalize import normalize
from hadis_mcp.tools import analyze_isnad as analyze_mod
from hadis_mcp.tools import build_tarik_tree as tarik_mod
from hadis_mcp.tools import check_ittisal as ittisal_mod
from hadis_mcp.tools.analyze_isnad import NOT_METNI, analyze_isnad
from hadis_mcp.tools.build_tarik_tree import build_tarik_tree
from hadis_mcp.tools.check_ittisal import (
    MAKUL_TAHAMMUL_YASI,
    MIN_TAHAMMUL_YASI,
    VERI_YOK_ETIKETI,
    check_ittisal,
)
from tests.fixtures import build_fixture_db


@pytest.fixture()
def fixture_conn(tmp_path: Path):
    conn = build_fixture_db(tmp_path / "fixture.db")
    try:
        yield conn
    finally:
        conn.close()


# ===========================================================================
# 1. check_ittisal testleri
# ===========================================================================


def test_check_ittisal_fixture_chain1_all_uygun(fixture_conn):
    """Buhârî 1 zincirindeki tüm ardışık (talebe -> hoca) halkaları 'uygun' olmalıdır."""
    # sira 0..5: 6 -> 5 -> 4 -> 3 -> 2 -> 1
    pairs = [(6, 5), (5, 4), (4, 3), (3, 2), (2, 1)]
    for talebe_id, hoca_id in pairs:
        res = check_ittisal(talebe_id, hoca_id, conn=fixture_conn)
        assert res["durum"] == "uygun", f"Beklenen uygun ({talebe_id}->{hoca_id}): {res}"
        assert res["ozet"] == "uygun"
        assert res["kaynak"], "kaynak alanı boş olamaz"
        assert res["gerekceler"], "gerekceler boş olamaz"
        assert "TEACHER_STUDENT_DOGRULANDI" in res["tetiklenen_kurallar"]
        # Fikstürde dogum=None olduğu için kronoloji tahmin olarak işaretlenmeli
        assert res["kanitlar"]["kronoloji"]["tahmini"] is True
        assert any("tahmin" in g.lower() for g in res["gerekceler"])
        # JSON serileştirilebilirlik
        json.dumps(res, ensure_ascii=False)


def test_check_ittisal_fixture_chain2_sufyan_omer_kopuk(fixture_conn):
    """2. kayıt (sentetik kopuk zincir): Süfyân b. Uyeyne (5) -> Ömer (1) 'kopuk' olmalıdır."""
    res_ok = check_ittisal(6, 5, conn=fixture_conn)
    assert res_ok["durum"] == "uygun"

    res_kopuk = check_ittisal(5, 1, conn=fixture_conn)
    assert res_kopuk["durum"] == "kopuk"
    assert "VEFAT_FARKI_KOPUK" in res_kopuk["tetiklenen_kurallar"]
    assert "TABAKA_FARKI_KOPUK" in res_kopuk["tetiklenen_kurallar"]
    assert res_kopuk["kaynak"]
    assert res_kopuk["kanitlar"]["kronoloji"]["vefat_farki"] == 175
    assert res_kopuk["kanitlar"]["tabaka"]["tabaka_farki"] == 7


def test_check_ittisal_reverse_teacher_student_detected(fixture_conn):
    """teacher_student ters yönde kayıtlıysa tespit edilmeli ve 'uygun' denmemelidir."""
    # Fikstürde hoca=1 (Ömer), talebe=2 (Alkame); ters çevirerek çağırıyoruz (a=1 talebe, b=2 hoca)
    res = check_ittisal(1, 2, conn=fixture_conn)
    assert res["durum"] != "uygun"
    assert "TEACHER_STUDENT_TERS_YON" in res["tetiklenen_kurallar"]
    assert res["kanitlar"]["teacher_student"]["durum"] == "ters_yon"
    assert res["kanitlar"]["teacher_student"]["ters_yon_kaynak"]


def test_check_ittisal_missing_data_is_supheli_veri_yok(fixture_conn):
    """Tarih/tabaka/hoca verisi eksikse asla 'uygun' denmez; 'şüpheli — veri yok' döner."""
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (901, "راوي مجهول الأول", None, None, None, None, "SYNTH"),
    )
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (902, "راوي مجهول الثاني", None, None, None, None, "SYNTH"),
    )
    fixture_conn.commit()

    res = check_ittisal(901, 902, conn=fixture_conn)
    assert res["durum"] == "şüpheli"
    assert res["ozet"] == VERI_YOK_ETIKETI
    assert any(VERI_YOK_ETIKETI in g for g in res["gerekceler"])

    # Veri tabanında olmayan ravi_id
    res_missing = check_ittisal(9998, 9999, conn=fixture_conn)
    assert res_missing["durum"] == "şüpheli"
    assert res_missing["ozet"] == VERI_YOK_ETIKETI
    assert "RAVI_BULUNAMADI" in res_missing["tetiklenen_kurallar"]


def test_check_ittisal_exact_birth_death_thresholds(fixture_conn):
    """Doğum ve vefat yılları bilindiğinde tahammül yaşı eşikleri doğru tetiklenmelidir."""
    # Hoca: d. 50, v. 120, tabaka 4, Medine
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (800, "الشيخ الافتراضي", 50, 120, 4, "المدينة", "SYNTH"),
    )
    # Talebe 1: d. 125 (hocanın vefatından sonra doğmuş) -> kopuk
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (801, "التلميذ المتأخر", 125, 195, 7, "المدينة", "SYNTH"),
    )
    # Talebe 2: d. 117 (hoca vefatında 3 yaşında < MIN_TAHAMMUL_YASI=5) -> kopuk
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (802, "التلميذ الصغير جدا", 117, 190, 7, "المدينة", "SYNTH"),
    )
    # Talebe 3: d. 113 (hoca vefatında 7 yaşında: 5 <= 7 < 10) -> şüpheli
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (803, "التلميذ الصغير", 113, 185, 6, "المدينة", "SYNTH"),
    )
    # Talebe 4: d. 100 (hoca vefatında 20 yaşında >= 10, aynı şehir, tabaka farkı=2) -> uygun
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,dogum,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?)",
        (804, "التلميذ المعاصر", 100, 175, 6, "المدينة", "SYNTH"),
    )
    fixture_conn.commit()

    r1 = check_ittisal(801, 800, conn=fixture_conn)
    assert r1["durum"] == "kopuk"
    assert "DOGUM_VEFAT_IMKANSIZ" in r1["tetiklenen_kurallar"]

    r2 = check_ittisal(802, 800, conn=fixture_conn)
    assert r2["durum"] == "kopuk"
    assert "TAHAMMUL_YASI_YETERSIZ" in r2["tetiklenen_kurallar"]
    assert r2["kanitlar"]["kronoloji"]["talebenin_hoca_vefatindaki_yasi"] < MIN_TAHAMMUL_YASI

    r3 = check_ittisal(803, 800, conn=fixture_conn)
    assert r3["durum"] == "şüpheli"
    assert "TAHAMMUL_YASI_KUCUK" in r3["tetiklenen_kurallar"]
    assert MIN_TAHAMMUL_YASI <= r3["kanitlar"]["kronoloji"]["talebenin_hoca_vefatindaki_yasi"] < MAKUL_TAHAMMUL_YASI

    r4 = check_ittisal(804, 800, conn=fixture_conn)
    assert r4["durum"] == "uygun"
    assert "DOGUM_VEFAT_UYGUN" in r4["tetiklenen_kurallar"]
    assert r4["kanitlar"]["kronoloji"]["tahmini"] is False


def test_check_ittisal_same_narrator_kopuk(fixture_conn):
    res = check_ittisal(5, 5, conn=fixture_conn)
    assert res["durum"] == "kopuk"
    assert "AYNI_RAVI" in res["tetiklenen_kurallar"]


# ===========================================================================
# 2. analyze_isnad testleri
# ===========================================================================


def test_analyze_isnad_fixture_hadith1_clean(fixture_conn):
    """Fikstür 1 (Buhârî 1): tüm ittisaller 'uygun', en zayıf halka doğru, hüküm yok."""
    res = analyze_isnad(hadith_id=1, conn=fixture_conn)

    assert res["girdi_turu"] == "isnad_link"
    assert res["not"] == NOT_METNI
    assert "hukum" not in res
    assert res["kaynak"]
    assert len(res["zincir"]) == 6
    assert [h["ravi_id"] for h in res["zincir"]] == [6, 5, 4, 3, 2, 1]

    # Her halkada Takrîb orijinal lafız ve derece_kodu bulunmalı
    for h in res["zincir"]:
        assert h["takrib_derecesi"] is not None
        assert h["takrib_derecesi"]["lafz"]
        assert isinstance(h["takrib_derecesi"]["derece_kodu"], int)

    # Tüm 5 bağlantı 'uygun'
    assert len(res["ittisal"]) == 5
    assert all(it["durum"] == "uygun" for it in res["ittisal"])
    assert res["kopuk_baglantilar"] == []
    assert res["supheli_baglantilar"] == []
    assert res["cozulemeyen_halkalar"] == []
    assert res["belirsiz_halkalar"] == []

    # En yüksek derece_kodu = 3 (Muhammed b. İbrahim et-Teymî, ravi_id=3)
    ez = res["en_zayif_halka"]
    assert ez is not None
    assert ez["ravi_id"] == 3
    assert ez["derece_kodu"] == 3
    assert ez["lafz"] == "ثقة له أفراد"
    assert ez["belirsiz_esleme"] is False
    assert ez["zincirde_belirsiz_esleme_var"] is False
    assert ez["zincirde_cozulemeyen_var"] is False

    json.dumps(res, ensure_ascii=False)


def test_analyze_isnad_fixture_hadith2_kopuk(fixture_conn):
    """Fikstür 2: Humeydî->Süfyân 'uygun', Süfyân->Ömer 'kopuk' olmalıdır."""
    res = analyze_isnad(hadith_id=2, conn=fixture_conn)
    assert res["not"] == NOT_METNI
    assert len(res["zincir"]) == 3
    assert len(res["ittisal"]) == 2
    assert res["ittisal"][0]["durum"] == "uygun"
    assert res["ittisal"][1]["durum"] == "kopuk"
    assert res["ittisal"][1]["talebe_id"] == 5
    assert res["ittisal"][1]["hoca_id"] == 1
    assert res["ittisal"][1]["sigha"] == "عن"
    assert len(res["kopuk_baglantilar"]) == 1


def test_analyze_isnad_ambiguous_and_unresolved_links(fixture_conn):
    """Belirsiz eşleme (düşük guven_skoru) ve çözülemeyen halka (ravi_id=NULL) işaretlenmelidir."""
    fixture_conn.execute(
        "INSERT INTO narrator(ravi_id,tam_ad,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?)",
        (701, "راوي ضعيف افتراضي", 170, 7, "الكوفة", "SYNTH"),
    )
    fixture_conn.execute(
        "INSERT INTO grading(ravi_id,munekkid,lafz,derece_kodu,kaynak,cilt,sayfa) VALUES (?,?,?,?,?,?,?)",
        (701, "ابن حجر", "ضعيف", 8, "takrib", "1", "250"),
    )
    fixture_conn.execute(
        "INSERT INTO hadith(id,kitap,bab,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (50, "synthetic", None, "AMB-1", "إسناد اختباري", "متن اختباري", normalize("متن اختباري"), normalize("إسناد اختباري"), "إسناد اختباري متن اختباري", "SYNTH"),
    )
    fixture_conn.executemany(
        "INSERT INTO isnad_link(hadith_id,sira,ham_ad,ravi_id,sigha,guven_skoru) VALUES (?,?,?,?,?,?)",
        [
            (50, 0, "الحميدي", 6, "حدثنا", 1.0),
            (50, 1, "راوي ضعيف", 701, "حدثنا", 0.60),  # belirsiz eşleme (< 0.85)
            (50, 2, "فلان غير معروف", None, "عن", None),  # çözülemeyen halka
            (50, 3, "عمر بن الخطاب", 1, "عن", 1.0),
        ],
    )
    fixture_conn.commit()

    res = analyze_isnad(hadith_id=50, conn=fixture_conn)
    assert res["not"] == NOT_METNI
    assert len(res["cozulemeyen_halkalar"]) == 1
    assert res["cozulemeyen_halkalar"][0]["sira"] == 2
    assert len(res["belirsiz_halkalar"]) == 1
    assert res["belirsiz_halkalar"][0]["ravi_id"] == 701

    ez = res["en_zayif_halka"]
    assert ez is not None
    assert ez["ravi_id"] == 701
    assert ez["derece_kodu"] == 8
    assert ez["lafz"] == "ضعيف"
    assert ez["belirsiz_esleme"] is True
    assert ez["zincirde_belirsiz_esleme_var"] is True
    assert ez["zincirde_cozulemeyen_var"] is True
    assert ez["uyari"]

    # Çözülemeyen halkaya komşu ittisal bağlantıları 'şüpheli — veri yok' olmalı
    assert res["ittisal"][1]["durum"] == "şüpheli"
    assert res["ittisal"][1]["ozet"] == VERI_YOK_ETIKETI
    assert res["ittisal"][2]["durum"] == "şüpheli"
    assert res["ittisal"][2]["ozet"] == VERI_YOK_ETIKETI


def test_analyze_isnad_raw_text_missing_faz1_graceful(fixture_conn, monkeypatch):
    """Faz 1 modülleri yoksa ham metin yolu kontrollü hata sözlüğü döndürmelidir."""
    monkeypatch.setattr(analyze_mod, "_optional_import", lambda *_args, **_kwargs: None)
    res = analyze_isnad(isnad="حدثنا الحميدي قال حدثنا سفيان", conn=fixture_conn)
    assert "hata" in res
    assert res["not"] == NOT_METNI
    json.dumps(res, ensure_ascii=False)


def test_analyze_isnad_raw_text_with_faz1_if_available(fixture_conn):
    """Faz 1 parse_isnad ve resolve_narrator mevcutsa ham isnad metni yolu çalışmalıdır."""
    pytest.importorskip("hadis_mcp.tools.parse_isnad")
    pytest.importorskip("hadis_mcp.tools.resolve_narrator")

    isnad_ham_1 = fixture_conn.execute(
        "SELECT isnad_ham FROM hadith WHERE id = 1"
    ).fetchone()["isnad_ham"]
    res1 = analyze_isnad(isnad=isnad_ham_1, conn=fixture_conn)
    assert res1["girdi_turu"] == "ham_isnad"
    assert res1["not"] == NOT_METNI
    assert [h["ravi_id"] for h in res1["zincir"]] == [6, 5, 4, 3, 2, 1]
    assert all(it["durum"] == "uygun" for it in res1["ittisal"])
    json.dumps(res1, ensure_ascii=False)

    isnad_ham_2 = fixture_conn.execute(
        "SELECT isnad_ham FROM hadith WHERE id = 2"
    ).fetchone()["isnad_ham"]
    res2 = analyze_isnad(isnad=isnad_ham_2, conn=fixture_conn)
    assert res2["girdi_turu"] == "ham_isnad"
    assert res2["not"] == NOT_METNI
    # Kopuk zincirde ham metin yolu asla tüm bağlantıları 'uygun' olarak işaretlememeli:
    # ya ittisal kopuk yakalar ya da resolve_narrator bağlam uyumsuzluğundan belirsiz işaretler.
    assert not all(it["durum"] == "uygun" for it in res2["ittisal"])
    assert res2["kopuk_baglantilar"] or res2["belirsiz_halkalar"]


def test_env_hadis_db_default_connection(tmp_path: Path, monkeypatch):
    """conn=None verildiğinde tüm Faz 2 araçları HADIS_DB ortam değişkeninden bağlanmalıdır."""
    db_file = tmp_path / "env_test.db"
    conn = build_fixture_db(db_file)
    conn.close()
    monkeypatch.setenv("HADIS_DB", str(db_file))

    it = check_ittisal(6, 5)
    assert it["durum"] == "uygun"

    an = analyze_isnad(hadith_id=1)
    assert len(an["zincir"]) == 6

    tr = build_tarik_tree(hadith_id=1)
    assert tr["hadith_id"] == 1
    assert tr["mermaid"].startswith("flowchart TD")


def test_analyze_isnad_requires_input_and_handles_missing_id(fixture_conn):
    with pytest.raises(ValueError):
        analyze_isnad(conn=fixture_conn)

    res = analyze_isnad(hadith_id=99999, conn=fixture_conn)
    assert "hata" in res
    assert res["not"] == NOT_METNI


# ===========================================================================
# 3. graph.py ve build_tarik_tree testleri (medâr + Mermaid + DOT)
# ===========================================================================


def _add_synthetic_tariks_for_medar(conn) -> None:
    """Geçici test DB'sine Yahyâ b. Saîd (ravi_id=4) merkezli ek tarikler ve alakasız hadis ekler."""
    extra_narrators = [
        (101, "مالك بن أنس الأصبحي", 179, 7, "المدينة"),
        (102, "عبد الله بن مسلمة القعنبي", 221, 9, "المدينة"),
        (103, "حماد بن زيد بن درهم", 179, 8, "البصرة"),
        (104, "سليمان بن حرب الواشحي", 224, 9, "البصرة"),
        (105, "مسدد بن مسرهد البصري", 228, 10, "البصرة"),
    ]
    for rid, ad, vefat, tabaka, sehir in extra_narrators:
        conn.execute(
            "INSERT INTO narrator(ravi_id,tam_ad,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?)",
            (rid, ad, vefat, tabaka, sehir, "SYNTH_TARIK"),
        )

    # Tarik 3 (Müslim benzeri, hafif lafız farkıyla): Kaanebî -> Mâlik -> Yahyâ -> Muhammed -> Alkame -> Ömer
    matn3 = "إِنَّمَا الأَعْمَالُ بِالنِّيَّةِ، وَإِنَّمَا لِكُلِّ امْرِئٍ مَا نَوَى"
    conn.execute(
        "INSERT INTO hadith(id,kitap,bab,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (3, "muslim", "الإمارة", "1907-a", "حدثنا القعنبي عن مالك عن يحيى بن سعيد", matn3, normalize(matn3), "حدثنا القعنبي", matn3, "SYNTH_TARIK"),
    )
    conn.executemany(
        "INSERT INTO isnad_link(hadith_id,sira,ham_ad,ravi_id,sigha,guven_skoru) VALUES (?,?,?,?,?,1.0)",
        [
            (3, 0, "عبد الله بن مسلمة القعنبي", 102, "حدثنا"),
            (3, 1, "مالك بن أنس", 101, "عن"),
            (3, 2, "يحيى بن سعيد الأنصاري", 4, "عن"),
            (3, 3, "محمد بن إبراهيم التيمي", 3, "عن"),
            (3, 4, "علقمة بن وقاص الليثي", 2, "عن"),
            (3, 5, "عمر بن الخطاب", 1, "عن"),
        ],
    )

    # Tarik 4 (Buhârî 2. tarik benzeri): Süleyman b. Harb -> Hammâd b. Zeyd -> Yahyâ -> Muhammed -> Alkame -> Ömer
    matn4 = "إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ، وَإِنَّمَا لِامْرِئٍ مَا نَوَى"
    conn.execute(
        "INSERT INTO hadith(id,kitap,bab,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (4, "bukhari", "الإيمان", "54", "حدثنا سليمان بن حرب قال حدثنا حماد بن زيد عن يحيى بن سعيد", matn4, normalize(matn4), "حدثنا سليمان بن حرب", matn4, "SYNTH_TARIK"),
    )
    conn.executemany(
        "INSERT INTO isnad_link(hadith_id,sira,ham_ad,ravi_id,sigha,guven_skoru) VALUES (?,?,?,?,?,1.0)",
        [
            (4, 0, "سليمان بن حرب", 104, "حدثنا"),
            (4, 1, "حماد بن زيد", 103, "حدثنا"),
            (4, 2, "يحيى بن سعيد الأنصاري", 4, "عن"),
            (4, 3, "محمد بن إبراهيم التيمي", 3, "عن"),
            (4, 4, "علقمة بن وقاص الليثي", 2, "عن"),
            (4, 5, "عمر بن الخطاب", 1, "عن"),
        ],
    )

    # Tarik 5 (alakasız başka bir hadis — eşleşmemeli!)
    matn_unrelated = "بُنِيَ الإِسْلامُ عَلَى خَمْسٍ شَهَادَةِ أَنْ لا إِلَهَ إِلاَّ اللَّهُ وَإِقَامِ الصَّلاةِ"
    conn.execute(
        "INSERT INTO hadith(id,kitap,bab,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (5, "bukhari", "الإيمان", "8", "حدثنا مسدد", matn_unrelated, normalize(matn_unrelated), "حدثنا مسدد", matn_unrelated, "SYNTH_TARIK"),
    )
    conn.executemany(
        "INSERT INTO isnad_link(hadith_id,sira,ham_ad,ravi_id,sigha,guven_skoru) VALUES (?,?,?,?,?,1.0)",
        [
            (5, 0, "مسدد", 105, "حدثنا"),
            (5, 1, "يحيى بن سعيد الأنصاري", 4, "حدثنا"),
        ],
    )
    conn.commit()
    db.rebuild_fts(conn)


def _assert_valid_mermaid(mermaid: str) -> None:
    """Mermaid flowchart TD sözdiziminin geçerliliğini denetler."""
    lines = [ln.strip() for ln in mermaid.strip().splitlines() if ln.strip()]
    assert lines, "Mermaid çıktısı boş olamaz"
    assert lines[0] == "flowchart TD", f"Geçersiz başlık: {lines[0]}"

    node_re = re.compile(r'^[A-Za-z][A-Za-z0-9_]*\["[^"\n<>]+"\]$')
    edge_labeled_re = re.compile(
        r'^[A-Za-z][A-Za-z0-9_]* -->\|"[^"\n<>]+"\| [A-Za-z][A-Za-z0-9_]*$'
    )
    edge_plain_re = re.compile(r'^[A-Za-z][A-Za-z0-9_]* --> [A-Za-z][A-Za-z0-9_]*$')
    classdef_re = re.compile(r'^classDef [A-Za-z0-9_]+ [^;]+;$')
    class_re = re.compile(r'^class [A-Za-z0-9_,]+ [A-Za-z0-9_]+;$')

    for ln in lines[1:]:
        assert (
            node_re.match(ln)
            or edge_labeled_re.match(ln)
            or edge_plain_re.match(ln)
            or classdef_re.match(ln)
            or class_re.match(ln)
        ), f"Geçersiz Mermaid satırı: {ln}"


def _assert_valid_dot(dot: str) -> None:
    """Graphviz DOT sözdiziminin temel geçerliliğini denetler."""
    stripped = dot.strip()
    assert stripped.startswith("digraph tarik_tree {")
    assert stripped.endswith("}")
    assert stripped.count("{") == stripped.count("}")
    assert "->" in stripped


def test_build_tarik_tree_medar_yahya_and_filters_unrelated(fixture_conn):
    """3 tarikin Yahyâ b. Saîd (ravi_id=4) üzerinde birleşip dallandığı senaryoda medâr doğru bulunmalı."""
    _add_synthetic_tariks_for_medar(fixture_conn)
    # Kasıtlı kopuk 2. kaydı bu testte ayırıp saf 3-tarik medâr testini yapalım
    fixture_conn.execute("DELETE FROM isnad_link WHERE hadith_id = 2")
    fixture_conn.execute("DELETE FROM hadith WHERE id = 2")
    fixture_conn.commit()
    db.rebuild_fts(fixture_conn)

    res = build_tarik_tree(hadith_id=1, conn=fixture_conn)

    matched_ids = {t["hadith_id"] for t in res["tarikler"]}
    assert matched_ids == {1, 3, 4}, f"Beklenen {{1,3,4}}, gelen: {matched_ids}"
    assert 5 not in matched_ids, "Alakasız hadis tarik ağacına dahil edilmemeli!"

    # Tek ana medâr: Yahyâ b. Saîd (ravi_id=4) — 3 tarik, 3 farklı talebe (Süfyân, Mâlik, Hammâd)
    assert len(res["medar_adaylari"]) == 1
    medar = res["medar_adaylari"][0]
    assert medar["ravi_id"] == 4
    assert medar["tur"] == "ana_medar"
    assert medar["tarik_sayisi"] == 3
    assert medar["talebe_sayisi"] == 3
    assert medar["gerekce"]

    # Yön: hoca -> talebe (Yahyâ=4 -> Süfyân=5, Mâlik=101, Hammâd=103)
    assert res["yon"] == "hoca -> talebe"
    yahya_edges = {(e["hoca_id"], e["talebe_id"]) for e in res["kenarlar"] if e["hoca_id"] == 4}
    assert yahya_edges == {(4, 5), (4, 101), (4, 103)}

    # Mermaid & DOT geçerliliği ve medâr vurgusu
    _assert_valid_mermaid(res["mermaid"])
    assert "R4[" in res["mermaid"]
    assert "[MEDAR]" in res["mermaid"]
    assert "class R4 medar;" in res["mermaid"]

    _assert_valid_dot(res["dot"])
    assert "R4 [" in res["dot"]
    assert "R4 -> R5" in res["dot"]

    assert res["kaynak"]
    assert res["not"] == NOT_METNI
    json.dumps(res, ensure_ascii=False)


def test_build_tarik_tree_with_fixture_kopuk_record(fixture_conn):
    """Fikstürün kendi 2 kaydıyla (1 ve 2) çalıştığında her iki tarik de bulunur ve geçerli grafik üretilir."""
    res = build_tarik_tree(hadith_id=1, conn=fixture_conn)
    matched_ids = {t["hadith_id"] for t in res["tarikler"]}
    assert matched_ids == {1, 2}
    # Ömer (1) iki farklı talebeye (Alkame=2, Süfyân=5) dallanıyor
    assert any(m["ravi_id"] == 1 for m in res["medar_adaylari"])
    _assert_valid_mermaid(res["mermaid"])
    _assert_valid_dot(res["dot"])


def test_build_tarik_tree_single_tarik_no_medar(fixture_conn):
    """Başka tariki olmayan tek rivayette medâr adayı boş olmalı, Mermaid yine geçerli olmalıdır."""
    _add_synthetic_tariks_for_medar(fixture_conn)
    res = build_tarik_tree(hadith_id=5, conn=fixture_conn)
    assert [t["hadith_id"] for t in res["tarikler"]] == [5]
    assert res["medar_adaylari"] == []
    _assert_valid_mermaid(res["mermaid"])
    _assert_valid_dot(res["dot"])


def test_build_tarik_tree_missing_hadith_id(fixture_conn):
    res = build_tarik_tree(hadith_id=99999, conn=fixture_conn)
    assert "hata" in res
    assert res["tarikler"] == []
    assert res["medar_adaylari"] == []
    assert res["not"] == NOT_METNI
    _assert_valid_mermaid(res["mermaid"])


def test_graph_unit_sub_medar_and_special_chars():
    """Ana medâr + fer'î medâr sıralaması ve özel karakter kaçışı (Mermaid/DOT)."""
    chains = [
        {
            "hadith_id": 1,
            "halkalar": [
                {"sira": 0, "ravi_id": 10, "ham_ad": 'طالب "أ"', "sigha": "حدثنا"},
                {"sira": 1, "ravi_id": 5, "ham_ad": "فرعي (أ)", "sigha": "حدثنا"},
                {"sira": 2, "ravi_id": 4, "ham_ad": "مدار رئيسي", "sigha": "عن"},
                {"sira": 3, "ravi_id": 1, "ham_ad": "صحابي", "sigha": "سمعت"},
            ],
        },
        {
            "hadith_id": 2,
            "halkalar": [
                {"sira": 0, "ravi_id": 11, "ham_ad": "طالب ب", "sigha": "حدثنا"},
                {"sira": 1, "ravi_id": 5, "ham_ad": "فرعي (أ)", "sigha": "أخبرنا"},
                {"sira": 2, "ravi_id": 4, "ham_ad": "مدار رئيسي", "sigha": "عن"},
                {"sira": 3, "ravi_id": 1, "ham_ad": "صحابي", "sigha": "سمعت"},
            ],
        },
        {
            "hadith_id": 3,
            "halkalar": [
                {"sira": 0, "ravi_id": 12, "ham_ad": "طالب ج", "sigha": "حدثنا"},
                {"sira": 1, "ravi_id": 6, "ham_ad": "فرعي ب", "sigha": "عن"},
                {"sira": 2, "ravi_id": 4, "ham_ad": "مدار رئيسي", "sigha": "عن"},
                {"sira": 3, "ravi_id": 1, "ham_ad": "صحابي", "sigha": "سمعت"},
            ],
        },
    ]
    g = build_tarik_digraph(chains)
    medars = find_medar_candidates(g)
    assert [m["ravi_id"] for m in medars] == [4, 5]
    assert medars[0]["tur"] == "ana_medar"
    assert medars[1]["tur"] == "feri_medar"

    mmd = to_mermaid(g, medar_ids={4, 5})
    _assert_valid_mermaid(mmd)
    dot = to_dot(g, medar_ids={4, 5})
    _assert_valid_dot(dot)


# ===========================================================================
# 4. MCP kayıt testi
# ===========================================================================


def test_mcp_register_faz2_tools():
    """Üç Faz 2 aracı MCPServer'a hatasız kayıt olabilmelidir."""
    server = MCPServer("test-faz2")
    ittisal_mod.register(server)
    analyze_mod.register(server)
    tarik_mod.register(server)

    # mcp 2.x dahili araç yöneticisinde kayıtlı adları doğrula
    registered_names = {t.name for t in server._tool_manager.list_tools()}
    assert {"check_ittisal", "analyze_isnad", "build_tarik_tree"}.issubset(registered_names)
