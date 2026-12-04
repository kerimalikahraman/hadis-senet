"""Takrîb ayrıştırma, Kaggle-Takrîb eşleştirme ve SQLite yükleme ETL testleri."""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from etl.narrator_load import DEFAULT_NARRATORS_DB, generate_aliases, load_narrators_to_db
from etl.narrator_match import extract_kaggle_arabic_parts, match_narrators, parse_kaggle_row
from etl.takrib_parse import arabic_indic_to_ascii, parse_takrib_entry
from hadis_mcp import db
from hadis_mcp.derece import lafz_to_kod
from hadis_mcp.normalize import normalize_name

# OpenITI JK000121 Takrîbü't-Tehzîb'den 18 gerçek satır (farklı tabaka, mertebe, cinsiyet ve ölüm biçimleri)
REAL_TAKRIB_SAMPLES = [
    (
        "1 أحمد بن إبراهيم بن خالد الموصلي أبو علي نزيل بغداد صدوق من العاشرة مات سنة ست وثلاثين د فق",
        {"madde_no": 1, "kunye": "أبو علي", "tabaka": 10, "vefat": 236, "kod": 4, "rumuz": ["د", "فق"]},
    ),
    (
        "3 أحمد بن إبراهيم بن كثير بن زيد الدورقي النكري بضم النون البغدادي ثقة حافظ من العاشرة مات سنة ست وأربعين م د ت ق",
        {"madde_no": 3, "tabaka": 10, "vefat": 246, "kod": 2, "rumuz": ["م", "د", "ت", "ق"]},
    ),
    (
        "6 أحمد بن إسحاق بن الحصين بن جابر السلمي أبو إسحاق السرماري بضم المهملة وبفتحها وحكي كسرها واسكان الراء صدوق من الحادية عشرة مات سنة اثنتين وأربعين خ",
        {"madde_no": 6, "kunye": "أبو إسحاق", "tabaka": 11, "vefat": 242, "kod": 4, "rumuz": ["خ"]},
    ),
    (
        "7 أحمد بن إسحاق بن زيد بن عبد الله بن أبي إسحاق الحضرمي أبو إسحاق البصري ثقة كان يحفظ من التاسعة مات سنة إحدى عشرة م د ت س",
        {"madde_no": 7, "tabaka": 9, "vefat": 211, "kod": 3, "rumuz": ["م", "د", "ت", "س"]},
    ),
    (
        "12 أحمد بن بديل بن قريش أبو جعفر اليامي بالتحتانية قاضي الكوفة صدوق له أوهام من العاشرة مات سنة ثمان وخمسين ت ق",
        {"madde_no": 12, "kunye": "أبو جعفر", "tabaka": 10, "vefat": 258, "kod": 5, "rumuz": ["ت", "ق"]},
    ),
    (
        "13 أحمد بن بشير المخزومي مولى عمرو بن حريث أبو بكر الكوفي صدوق له أوهام من التاسعة مات سنة 197 خ ت ق",
        {"madde_no": 13, "kunye": "أبو بكر", "tabaka": 9, "vefat": 197, "kod": 5, "rumuz": ["خ", "ت", "ق"]},
    ),
    (
        "14 أحمد بن بشير البغدادي آخر متروك خلطه عثمان الدارمي بالذي قبله وفرق بينهما الخطيب فأصاب من العاشرة تمييز",
        {"madde_no": 14, "tabaka": 10, "vefat": None, "kod": 10, "rumuz": ["تمييز"]},
    ),
    (
        "34 أحمد بن الخليل بن حرب القومسي نسبه أبو حاتم إلى الكذب من الحادية عشرة مات سنة ثلاث وأربعين تمييز",
        {"madde_no": 34, "tabaka": 11, "vefat": 243, "kod": 11, "rumuz": ["تمييز"]},
    ),
    (
        "96 أحمد بن محمد بن حنبل بن هلال بن أسد الشيباني المروزي نزيل بغداد أبو عبد الله أحد الأئمة ثقة حافظ فقيه حجة وهو رأس الطبقة العاشرة مات سنة إحدى وأربعين وله سبع وسبعون ع",
        {"madde_no": 96, "kunye": "أبو عبد الله", "tabaka": 10, "vefat": 241, "kod": 2, "rumuz": ["ع"]},
    ),
    (
        "141 أبان بن عثمان بن عفان الأموي أبو سعيد وقيل أبو عبد الله مدني ثقة من الثالثة مات سنة خمس ومائة بخ م 4",
        {"madde_no": 141, "tabaka": 3, "vefat": 105, "kod": 3, "rumuz": ["بخ", "م", "4"]},
    ),
    (
        "316 أسامة بن زيد بن حارثة بن شراحيل الكلبي الأمير أبو محمد وأبو زيد صحابي مشهور مات سنة أربع وخمسين وهو بن خمس وسبعين بالمدينة ع",
        {"madde_no": 316, "tabaka": 1, "vefat": 54, "kod": 1, "rumuz": ["ع"]},
    ),
    (
        "508 الأسود بن هلال المحاربي أبو سلام الكوفي مخضرم ثقة من الثانية مات سنة أربع وثمانين خ م د س",
        {"madde_no": 508, "tabaka": 2, "vefat": 84, "kod": 3, "rumuz": ["خ", "م", "د", "س"]},
    ),
    (
        "3320 عبد الله بن الزبير بن عيسى القرشي الأسدي الحميدي المكي أبو بكر ثقة حافظ فقيه أجل أصحاب بن عيينة من العاشرة مات بمكة سنة تسع عشرة وقيل بعدها خ م د ت س",
        {"madde_no": 3320, "kunye": "أبو بكر", "tabaka": 10, "vefat": 219, "kod": 2, "rumuz": ["خ", "م", "د", "ت", "س"]},
    ),
    (
        "5727 محمد بن إسماعيل بن إبراهيم بن المغيرة الجعفي أبو عبد الله البخاري جبل الحفظ وإمام الدنيا في فقه الحديث من الحادية عشرة مات سنة ست وخمسين في شوال خ",
        {"madde_no": 5727, "kunye": "أبو عبد الله", "tabaka": 11, "vefat": 256, "kod": 2, "rumuz": ["خ"]},
    ),
    (
        "6425 مالك بن أنس بن مالك بن أبي عامر بن عمرو الأصبحي أبو عبد الله المدني الفقيه إمام دار الهجرة رأس المتقنين وكبير المتثبتين من السابعة مات سنة تسع وسبعين ع",
        {"madde_no": 6425, "kunye": "أبو عبد الله", "tabaka": 7, "vefat": 179, "kod": 2, "rumuz": ["ع"]},
    ),
    (
        "8525 أسماء بنت أبي بكر الصديق زوج الزبير بن العوام من كبار الصحابة عاشت مائة سنة وماتت سنة ثلاث أو أربع وسبعين ع",
        {"madde_no": 8525, "tabaka": 1, "vefat": 73, "kod": 1, "rumuz": ["ع"]},
    ),
    (
        "8529 أسماء بنت عابس بن ربيعة لا يعرف حالها من السادسة ق",
        {"madde_no": 8529, "tabaka": 6, "vefat": None, "kod": 7, "rumuz": ["ق"]},
    ),
    (
        "8633 عائشة بنت أبي بكر الصديق أم المؤمنين أفقه النساء مطلقا وأفضل أزواج النبي صلى الله عليه وسلم ماتت سنة سبع وخمسين على الصحيح ع",
        {"madde_no": 8633, "tabaka": 1, "vefat": 57, "kod": 1, "rumuz": ["ع"]},
    ),
]


@pytest.mark.parametrize("raw_line,exp", REAL_TAKRIB_SAMPLES)
def test_parse_real_takrib_samples(raw_line: str, exp: dict):
    rec = parse_takrib_entry(raw_line, cilt="1", sayfa="76")
    assert rec["parsed_ok"] is True
    assert rec["madde_no"] == exp["madde_no"]
    assert rec["tabaka"] == exp["tabaka"]
    assert rec["vefat"] == exp["vefat"]
    assert rec["rumuz"] == exp["rumuz"]
    assert rec["lafz"] is not None
    assert lafz_to_kod(rec["lafz"]) == exp["kod"]
    if "kunye" in exp:
        assert rec["kunye"] == exp["kunye"]


def test_arabic_indic_digits_vefat():
    assert arabic_indic_to_ascii("مات سنة ١٤٤") == "مات سنة 144"
    rec = parse_takrib_entry("٧٥٥٩ يحيى بن سعيد بن قيس الأنصاري أبو سعيد ثقة ثبت من الخامسة مات سنة ١٤٤ ع")
    assert rec["madde_no"] == 7559
    assert rec["vefat"] == 144
    assert rec["tabaka"] == 5
    assert lafz_to_kod(rec["lafz"]) == 2


def test_chained_waqila_death_year():
    rec = parse_takrib_entry(
        "8425 أبو هريرة الدوسي الصحابي الجليل حافظ الصحابة مات سنة سبع وقيل ثمان وقيل تسع وخمسين ع"
    )
    assert rec["tabaka"] == 1
    assert rec["vefat"] == 57
    assert lafz_to_kod(rec["lafz"]) == 1


def test_extract_kaggle_arabic_parts_and_bh():
    main, variants = extract_kaggle_arabic_parts(
        "K'ab bin 'Amr bin 'Ubbad ( أبو اليسر , كعب بن عمرو بن عباد ( رضي الله عنه"
    )
    assert main == "كعب بن عمرو بن عباد"
    assert "أبو اليسر" in variants

    row = parse_kaggle_row(
        {
            "scholar_indx": "2",
            "name": "Abu Bakr As-Siddique ( أبو بكر الصديق ( رضي الله عنه",
            "grade": "Comp.(RA) [1st Generation]",
            "area_of_interest": "Narrator [ ع  -  صحابة ]",
            "birth_date_hijri": "51",
            "birth_date": "['51 BH', '573 CE']",
            "death_date_hijri": "13",
            "death_date_place": "13 AH/634 CE",
            "places_of_stay": "Makkah, Medina",
            "teachers_inds": "1",
            "students_inds": "3, 4",
        }
    )
    assert row["dogum"] == -51
    assert row["vefat"] == 13
    assert row["tabaka"] == 1
    assert row["rumuz"] == ["ع"]
    assert row["teachers_inds"] == [1]
    assert row["students_inds"] == [3, 4]


def test_match_and_load_end_to_end(tmp_path: Path):
    takrib_txt = tmp_path / "mini_takrib.txt"
    takrib_txt.write_text(
        "\n".join(
            [
                "#META#Header#End#",
                "# PageV01P302",
                "### $ 3320 عبد الله بن الزبير بن عيسى القرشي الأسدي الحميدي المكي أبو بكر ثقة حافظ فقيه من العاشرة مات سنة تسع عشرة خ م د ت س",
                "# PageV01P244",
                "### $ 2451 سفيان بن عيينة بن أبي عمران الهلالي أبو محمد ثقة حافظ فقيه إمام حجة من الثامنة مات سنة ثمان وتسعين ع",
                "# PageV01P303",
                "### $ 3319 عبد الله بن الزبير بن العوام القرشي الأسدي أبو بكر صحابي مات سنة ثلاث وسبعين ع",
            ]
        ),
        encoding="utf-8",
    )

    kaggle_csv = tmp_path / "mini_rawis.csv"
    fieldnames = [
        "scholar_indx",
        "name",
        "grade",
        "birth_date_hijri",
        "birth_date",
        "birth_date_place",
        "death_date_hijri",
        "death_date_place",
        "places_of_stay",
        "area_of_interest",
        "teachers_inds",
        "students_inds",
    ]
    with kaggle_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerow(
            {
                "scholar_indx": "20005",
                "name": "Sufyan bin 'Uyaynah سفيان بن عيينة",
                "grade": "Succ. (Taba' Tabi') [8th generation]",
                "birth_date_hijri": "107",
                "birth_date": "107 AH",
                "birth_date_place": "Kufa",
                "death_date_hijri": "198",
                "death_date_place": "198 AH",
                "places_of_stay": "Kufa, Makkah",
                "area_of_interest": "Narrator[Grade:Thiqah Thiqah] [ ع - ثقة حافظ ]",
                "teachers_inds": "NA",
                "students_inds": "30006",
            }
        )
        w.writerow(
            {
                "scholar_indx": "30006",
                "name": "al-Humaydi عبد الله بن الزبير الحميدي",
                "grade": "3rd Century AH [10th generation]",
                "birth_date_hijri": "NA",
                "birth_date": "NA",
                "birth_date_place": "NA",
                "death_date_hijri": "219",
                "death_date_place": "219 AH",
                "places_of_stay": "Makkah",
                "area_of_interest": "Narrator[Grade:Thiqah Thiqah] [ خ م د ت س - ثقة حافظ ]",
                "teachers_inds": "20005",
                "students_inds": "NA",
            }
        )
        w.writerow(
            {
                "scholar_indx": "106",
                "name": "'Abdullah bin al-Zubayr عبد الله بن الزبير بن العوام",
                "grade": "Comp.(RA) [1st Generation]",
                "birth_date_hijri": "1",
                "birth_date": "1 AH",
                "birth_date_place": "Medina",
                "death_date_hijri": "73",
                "death_date_place": "73 AH",
                "places_of_stay": "Makkah",
                "area_of_interest": "Narrator [ ع - صحابي ]",
                "teachers_inds": "NA",
                "students_inds": "NA",
            }
        )

    target_db = tmp_path / "narrators.db"
    # Önceden hadith tablosunda kayıt varsa silinmemeli!
    pre_conn = db.connect(target_db)
    db.init_schema(pre_conn)
    pre_conn.execute(
        "INSERT INTO hadith(id,kitap,bab,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) "
        "VALUES (1,'bukhari','بدء','1','سند','متن','متن','سند','سند متن','TEST')"
    )
    pre_conn.commit()
    pre_conn.close()

    res = load_narrators_to_db(
        target_db,
        kaggle_path=kaggle_csv,
        takrib_path=takrib_txt,
        write_reviews=True,
        review_ravi_path=tmp_path / "rev_ravi.csv",
        review_derece_path=tmp_path / "rev_derece.csv",
    )

    assert res["match_stats"]["eslesen_toplam"] == 3
    assert res["match_stats"]["kaggle_bm_oran"] == 100.0
    assert res["db_counts"]["narrator"] == 3
    assert res["db_counts"]["grading"] == 3
    assert res["db_counts"]["teacher_student"] == 1

    conn = db.connect(target_db)
    # Mevcut hadis kaydı korunmuş olmalı
    assert conn.execute("SELECT COUNT(*) FROM hadith").fetchone()[0] == 1
    # İki aynı isimli Abdullah b. ez-Zübeyr doğru ayrışmış olmalı (tabaka 10 vs tabaka 1)
    hum = conn.execute(
        """SELECT n.ravi_id, n.vefat, n.tabaka, g.munekkid, g.kaynak, g.derece_kodu, g.cilt, g.sayfa
           FROM narrator_alias a JOIN narrator n ON n.ravi_id=a.ravi_id JOIN grading g ON g.ravi_id=n.ravi_id
           WHERE a.ad_norm = ?""",
        (normalize_name("عبد الله بن الزبير الحميدي"),),
    ).fetchone()
    assert hum is not None
    assert hum["vefat"] == 219
    assert hum["tabaka"] == 10
    assert hum["munekkid"] == "ابن حجر"
    assert hum["kaynak"] == "takrib"
    assert hum["derece_kodu"] == 2
    assert hum["cilt"] == "1" and hum["sayfa"] == "302"

    # Hoca-talebe bağı (Süfyan → Humeydi)
    suf = conn.execute(
        "SELECT ravi_id FROM narrator_alias WHERE ad_norm = ?",
        (normalize_name("سفيان بن عيينة"),),
    ).fetchone()
    assert suf is not None
    edge = conn.execute(
        "SELECT 1 FROM teacher_student WHERE hoca_id=? AND talebe_id=?",
        (suf["ravi_id"], hum["ravi_id"]),
    ).fetchone()
    assert edge is not None
    conn.close()


def test_generate_aliases_normalizes():
    aliases = generate_aliases(
        tam_ad="يحيى بن سعيد بن قيس الأنصاري",
        kunye="أبو سعيد",
        nisbe="الأنصاري المدني",
        kaynak="openiti_takrib",
    )
    norms = {n for _, n, _ in aliases}
    assert normalize_name("يحيى بن سعيد الأنصاري") in norms
    assert normalize_name("أبو سعيد") in norms
    assert normalize_name("يحيى بن سعيد") in norms


@pytest.mark.skipif(not DEFAULT_NARRATORS_DB.exists(), reason="narrators_only.db henüz üretilmedi")
def test_loaded_narrators_only_db_sanity():
    conn = db.connect(DEFAULT_NARRATORS_DB)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("SELECT COUNT(*) FROM narrator").fetchone()[0] > 20000
    assert conn.execute("SELECT COUNT(*) FROM grading WHERE kaynak='takrib'").fetchone()[0] > 8000
    assert conn.execute("SELECT COUNT(*) FROM teacher_student").fetchone()[0] > 50000
    assert conn.execute("SELECT COUNT(*) FROM narrator_alias").fetchone()[0] > 80000
    conn.close()
