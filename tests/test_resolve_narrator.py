"""resolve_narrator kapsamlı birim ve gerçek veri tabanı testleri (eslem)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from hadis_mcp import db
from hadis_mcp.normalize import normalize_name
from hadis_mcp.tools import resolve_narrator as rn_mod
from hadis_mcp.tools.parse_isnad import parse_isnad
from hadis_mcp.tools.resolve_narrator import resolve_narrator
from tests.fixtures import build_fixture_db

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "processed" / "hadis.db"


def _make_custom_db(path: Path) -> sqlite3.Connection:
    """Yapısal eşleme, dede/torun, künye i'rabı, lakap ve akrabalık atfı testleri için sentetik DB."""
    conn = db.connect(path)
    db.init_schema(conn)
    src = "UNIT_SYNTH"

    narrators = [
        # Dede (Mâlik b. Ebî Âmir) vs Torun (Mâlik b. Enes) + boş stub
        (10, "مالك بن أبي عامر الأصبحي سمع من عمر", None, "الأصبحي", None, 74, 2, "المدينة"),
        (11, "مالك بن أنس بن مالك بن أبي عامر الأصبحي", "أبو عبد الله", "الأصبحي المدني", None, 179, 7, "المدينة"),
        (12, "مالك", None, None, None, None, None, None),
        (13, "أنس بن مالك الأنصاري", "أبو حمزة", "الأنصاري", None, 92, 1, "البصرة"),
        # Talebe ve hoca (Mâlik b. Enes için)
        (14, "عبد الله بن مسلمة بن قعنب القعنبي", "أبو عبد الرحمن", "القعنبي", None, 221, 9, "المدينة"),
        (15, "يحيى بن سعيد بن قيس الأنصاري", "أبو سعيد", "الأنصاري", None, 144, 5, "المدينة"),
        # Baba-oğul ters çevirme testi: يحيى بن قزعة vs قزعة بن يحيى
        (20, "يحيى بن قزعة القرشي", None, "القرشي", None, 200, 10, "مكة"),
        (21, "قزعة بن يحيى البصري", None, "البصري", None, 95, 3, "البصرة"),
        # Künye i'rabı ve biyografi kuyruğu testi (أبو هريرة vs بن عم أبي هريرة)
        (30, "أبو هريرة الدوسي", "أبو هريرة", "الدوسي", None, 57, 1, "المدينة"),
        (31, "عبد الرحمن بن الصامت الدوسي بن عم أبي هريرة", None, "الدوسي", None, 90, 3, "المدينة"),
        # Klasik imla (إسحق / إسمعيل) + yüzyılı düşmüş vefat (tabaka 11, vefat=38)
        (40, "إسحاق بن إبراهيم بن مخلد الحنظلي", "أبو محمد", "الحنظلي", None, 38, 11, "مرو"),
        (41, "وكيع بن الجراح الرؤاسي أبو سفيان", "أبو سفيان", "الرؤاسي", None, 197, 9, "الكوفة"),
        # Dedeye nisbet + lakap (عثمان بن أبي شيبة, عبدان, أبو الزناد)
        (50, "عثمان بن محمد بن إبراهيم بن عثمان العبسي أبو الحسن بن أبي شيبة الكوفي", "أبو الحسن", "العبسي الكوفي", None, 239, 10, "الكوفة"),
        (51, "محمد بن عثمان بن أبي صفوان الثقفي", None, "الثقفي", None, 240, 10, "مكة"),
        (52, "عبد الله بن عثمان بن جبلة المروزي الملقب عبدان", "أبو عبد الرحمن", "المروزي", None, 221, 10, "مرو"),
        (53, "عبد الله بن ذكوان القرشي المدني المعروف بأبي الزناد", "أبو عبد الرحمن", "القرشي المدني", "أبي الزناد", 130, 5, "المدينة"),
        # Akrabalık atfı ("أبيه"): هشام بن عروة -> عروة بن الزبير -> عائشة
        (60, "هشام بن عروة بن الزبير الأسدي", "أبو المنذر", "الأسدي", None, 146, 5, "المدينة"),
        (61, "عروة بن الزبير بن العوام الأسدي", "أبو عبد الله", "الأسدي", None, 94, 3, "المدينة"),
        (62, "عائشة بنت أبي بكر الصديق", "أم عبد الله", "التيمية", None, 58, 1, "المدينة"),
        (63, "طلحة عن أبيه عن جده", None, None, None, None, 4, None),
        # Mansûb tenvin elifi + kısa ad çakışma koruması (علي, عامر vs عمر)
        (70, "علي بن أبي طالب الهاشمي", "أبو الحسن", "الهاشمي", None, 40, 1, "الكوفة"),
        (71, "عامر بن سعد بن أبي وقاص الزهري", None, "الزهري", None, 104, 3, "المدينة"),
        (72, "عمر بن سعد بن أبي وقاص المدني", None, "المدني", None, 66, 3, "المدينة"),
        # İki belgeli adaş (komşu olmadan belirsiz kalmalı)
        (80, "يحيى بن سعيد القطان التميمي", "أبو سعيد", "القطان التميمي", None, 198, 9, "البصرة"),
    ]
    for rid, ad, kunye, nisbe, lakap, vefat, tabaka, sehir in narrators:
        conn.execute(
            "INSERT INTO narrator(ravi_id,tam_ad,kunye,nisbe,lakap,vefat,tabaka,sehir,kaynak) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (rid, ad, kunye, nisbe, lakap, vefat, tabaka, sehir, src),
        )
        conn.execute(
            "INSERT OR IGNORE INTO narrator_alias VALUES (?,?,?,?)",
            (rid, ad, normalize_name(ad), src),
        )
        if kunye:
            conn.execute(
                "INSERT OR IGNORE INTO narrator_alias VALUES (?,?,?,?)",
                (rid, kunye, normalize_name(kunye), src),
            )

    # Kasıtlı kirli alias'lar (gerçek verideki Takrîb artıkları)
    dirty_aliases = [
        (31, "أبي هريرة"),
        (12, "مالك"),
        (41, "أبو سفيان"),
        (63, "أبيه"),
    ]
    for rid, al in dirty_aliases:
        conn.execute(
            "INSERT OR IGNORE INTO narrator_alias VALUES (?,?,?,?)",
            (rid, al, normalize_name(al), src),
        )

    # teacher_student (hoca_id, talebe_id)
    ts = [
        (15, 11),  # Yahya b. Said -> Malik b. Anas
        (11, 14),  # Malik b. Anas -> al-Qa'nabi
        (41, 40),  # Waki' -> Ibn Rahuye
        (62, 61),  # Aisha -> Urwa
        (61, 60),  # Urwa -> Hisham b. Urwa
    ]
    conn.executemany("INSERT INTO teacher_student VALUES (?,?,?)", [(h, t, src) for h, t in ts])
    conn.commit()
    return conn


# ---------------------------------------------------------------------------
# 1. Sızıntı yasağı (statik doğrulama) ve çıktı sözleşmesi
# ---------------------------------------------------------------------------


def test_no_rumuz_or_leakage_in_resolve_narrator_source():
    """Sızıntı yasağı: resolve_narrator.py içinde dis_kimlik / rumuz / isnad_link okunmaz."""
    src = Path(rn_mod.__file__).read_text(encoding="utf-8")
    # Yalnızca kod satırlarını (docstring/yorum hariç) kontrol et
    code_lines = []
    in_doc = False
    for line in src.splitlines():
        s = line.strip()
        if s.startswith('"""') or s.startswith("'''"):
            if s.count('"""') == 1 or s.count("'''") == 1:
                in_doc = not in_doc
            continue
        if in_doc or s.startswith("#"):
            continue
        code_lines.append(line)
    code_only = "\n".join(code_lines)
    for forbidden in ("dis_kimlik", "rumuz", "isnad_link", "hadith"):
        assert forbidden not in code_only, f"Sızıntı yasağı ihlali: '{forbidden}' kodda geçiyor!"


def test_output_contract_and_json_serializable(tmp_path):
    conn = build_fixture_db(tmp_path / "f.db")
    try:
        res = resolve_narrator("يحيى بن سعيد الأنصاري", onceki="سفيان", sonraki="محمد بن إبراهيم التيمي", conn=conn)
        assert set(res.keys()) >= {"adaylar", "kesin", "kaynak"}
        assert isinstance(res["kesin"], bool)
        assert res["kesin"] is True
        top = res["adaylar"][0]
        assert set(top.keys()) >= {
            "ravi_id", "tam_ad", "skor", "isim_skoru", "baglam_uyumsuz", "gerekce", "kaynak"
        }
        assert top["ravi_id"] == 4
        assert top["baglam_uyumsuz"] is False
        json.dumps(res, ensure_ascii=False)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 2. Yapısal Arapça isim kuralları ve dede/torun ayrımı
# ---------------------------------------------------------------------------


def test_malik_dede_torun_and_stub_rejection(tmp_path):
    """Mâlik b. Enes (torun) vs Mâlik b. Ebî Âmir (dede) vs boş 'مالك' stub vs Enes b. Mâlik."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        res = resolve_narrator("مالك", onceki=14, sonraki=15, conn=conn)
        assert res["kesin"] is True
        assert res["adaylar"][0]["ravi_id"] == 11  # Mâlik b. Enes
        # 'أنس بن مالك' (ravi 13) tek başına 'مالك' sorgusuna uymamalı
        assert 13 not in {a["ravi_id"] for a in res["adaylar"]}
    finally:
        conn.close()


def test_father_son_order_preserved(tmp_path):
    """'يحيى بن قزعة' ters sıralı 'قزعة بن يحيى' ile eşleşmemeli."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        res = resolve_narrator("يحيى بن قزعة", conn=conn)
        assert res["kesin"] is True
        assert res["adaylar"][0]["ravi_id"] == 20
        assert 21 not in {a["ravi_id"] for a in res["adaylar"]}
    finally:
        conn.close()


def test_kunya_case_inflection_and_bio_tail_stripping(tmp_path):
    """'أبي هريرة' (mecrur) -> 'أبو هريرة الدوسي'; 'بن عم أبي هريرة' elenmeli."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        res = resolve_narrator("أَبِي هُرَيْرَةَ", conn=conn)
        assert res["kesin"] is True
        assert res["adaylar"][0]["ravi_id"] == 30
        assert 31 not in {a["ravi_id"] for a in res["adaylar"]}
    finally:
        conn.close()


def test_defective_spelling_and_corrupted_vefat_guard(tmp_path):
    """'إسحق بن إبراهيم' -> 'إسحاق بن إبراهيم' ve tabaka 11 + vefat=38 hatasına rağmen eşleşmeli."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        res = resolve_narrator("إِسْحَقُ بْنُ إِبْرَاهِيمَ", sonraki=41, conn=conn)
        assert res["kesin"] is True
        assert res["adaylar"][0]["ravi_id"] == 40
        assert res["adaylar"][0]["baglam_uyumsuz"] is False
    finally:
        conn.close()


def test_grandfather_attribution_and_laqab_extraction(tmp_path):
    """Dedeye nisbet ('عثمان بن أبي شيبة') ve lakaplar ('عبدان', 'أبي الزناد')."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        r_uth = resolve_narrator("عُثْمَانُ بْنُ أَبِي شَيْبَةَ", conn=conn)
        assert r_uth["kesin"] is True
        assert r_uth["adaylar"][0]["ravi_id"] == 50

        r_abd = resolve_narrator("عَبْدَانُ", conn=conn)
        assert r_abd["kesin"] is True
        assert r_abd["adaylar"][0]["ravi_id"] == 52

        r_zin = resolve_narrator("أَبِي الزِّنَادِ", conn=conn)
        assert r_zin["kesin"] is True
        assert r_zin["adaylar"][0]["ravi_id"] == 53
    finally:
        conn.close()


def test_father_reference_resolution_and_no_hallucination(tmp_path):
    """'أبيه' önceki halkanın nesebinden babaya çözülür; komşu yoksa 'طلحة عن أبيه' uydurmaz."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        res_ok = resolve_narrator("أَبِيهِ", onceki=60, sonraki=62, conn=conn)
        assert res_ok["kesin"] is True
        assert res_ok["adaylar"][0]["ravi_id"] == 61  # عروة بن الزبير

        res_no_ctx = resolve_narrator("أَبِيهِ", conn=conn)
        assert res_no_ctx["adaylar"] == []
        assert res_no_ctx["kesin"] is False
    finally:
        conn.close()


def test_tanwin_accusative_short_name_and_non_name_tokens(tmp_path):
    """Mansûb tenvin elifi ('عَلِيًّا'), kısa ad ayrımı ('عامر' vs 'عمر') ve bağlaç filtresi."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        r_ali = resolve_narrator("عَلِيًّا", conn=conn)
        assert r_ali["adaylar"] and r_ali["adaylar"][0]["ravi_id"] == 70

        r_amir = resolve_narrator("عامر بن سعد بن أبي وقاص", conn=conn)
        assert r_amir["kesin"] is True
        assert r_amir["adaylar"][0]["ravi_id"] == 71
        assert 72 not in {a["ravi_id"] for a in r_amir["adaylar"]}

        for junk in ("", "   ", "و", "الآخران", "الآخرون"):
            rj = resolve_narrator(junk, conn=conn)
            assert rj["adaylar"] == []
            assert rj["kesin"] is False
            assert rj["kaynak"] == "veri_yok"
    finally:
        conn.close()


def test_nisbe_disambiguates_homonyms(tmp_path):
    """'يحيى بن سعيد' belirsizken 'يحيى بن سعيد الأنصاري' nisbeyle ayrışır."""
    conn = _make_custom_db(tmp_path / "c.db")
    try:
        r_amb = resolve_narrator("يحيى بن سعيد", conn=conn)
        assert r_amb["kesin"] is False
        assert {a["ravi_id"] for a in r_amb["adaylar"]} >= {15, 80}

        r_nis = resolve_narrator("يحيى بن سعيد الأنصاري", conn=conn)
        assert r_nis["kesin"] is True
        assert r_nis["adaylar"][0]["ravi_id"] == 15
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. Gerçek veri tabanı testleri (data/processed/hadis.db yoksa skip)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real_conn():
    if not REAL_DB.exists():
        pytest.skip(f"Gerçek veri tabanı mevcut değil: {REAL_DB}")
    conn = sqlite3.connect(f"file:{REAL_DB.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def test_real_db_bukhari_1_all_six_links_kesin(real_conn):
    isnad = real_conn.execute("SELECT isnad_ham FROM hadith WHERE kitap='bukhari' AND no='1'").fetchone()[0]
    halkalar = parse_isnad(isnad)["halkalar"]
    expected_ids = [1018, 1497, 1464, 479, 5745, 1629]
    onceki = None
    got_ids = []
    for i, h in enumerate(halkalar):
        sonraki = halkalar[i + 1]["ham_ad"] if i + 1 < len(halkalar) else None
        res = resolve_narrator(h["ham_ad"], onceki=onceki, sonraki=sonraki, conn=real_conn)
        assert res["kesin"] is True, f"Halka {i} ({h['ham_ad']}) kesin değil: {res}"
        top_id = res["adaylar"][0]["ravi_id"]
        got_ids.append(top_id)
        onceki = top_id
    assert got_ids == expected_ids


def test_real_db_bukhari_52_malik_is_malik_b_anas(real_conn):
    """Buhârî 1 tarikinde 'مالك' dedesi Mâlik b. Ebî Âmir (529) değil, Mâlik b. Enes (1686) olmalı."""
    res = resolve_narrator("مَالِكٌ", onceki="عَبْدُ اللَّهِ بْنُ مَسْلَمَةَ", sonraki="يَحْيَى بْنِ سَعِيدٍ", conn=real_conn)
    assert res["kesin"] is True
    assert res["adaylar"][0]["ravi_id"] == 1686
    assert "مالك بن أنس" in res["adaylar"][0]["tam_ad"]


def test_real_db_bukhari_3609_umar_not_malik_b_abi_amir(real_conn):
    """'عمر' sorgusu 'مالك بن أبي عامر ... سمع من عمر' (529) değil, Ömer b. el-Hattâb (1629) olmalı."""
    res = resolve_narrator("عُمَرَ", onceki=5745, sonraki=None, conn=real_conn)
    assert res["kesin"] is True
    assert res["adaylar"][0]["ravi_id"] == 1629


def test_real_db_famous_narrators_and_edge_cases(real_conn):
    # أَبِي هُرَيْرَةَ -> 2094 (8513 'بن عم أبي هريرة' değil!)
    r_ah = resolve_narrator("أَبِي هُرَيْرَةَ", onceki="أَبِي صَالِحٍ", conn=real_conn)
    assert r_ah["kesin"] is True
    assert r_ah["adaylar"][0]["ravi_id"] == 2094

    # ابْنِ شِهَابٍ (مالك -> ابن شهاب -> عروة) -> 7848 ez-Zührî
    r_z = resolve_narrator("ابْنِ شِهَابٍ", onceki=1686, sonraki="عُرْوَةَ بْنِ الزُّبَيْرِ", conn=real_conn)
    assert r_z["kesin"] is True
    assert r_z["adaylar"][0]["ravi_id"] == 7848

    # عُثْمَانُ بْنُ أَبِي شَيْبَةَ -> 1560 (dedeye nisbet)
    r_u = resolve_narrator("عُثْمَانُ بْنُ أَبِي شَيْبَةَ", sonraki="جَرِيرٌ", conn=real_conn)
    assert r_u["kesin"] is True
    assert r_u["adaylar"][0]["ravi_id"] == 1560

    # إِسْحَقُ بْنُ إِبْرَاهِيمَ -> klasik imla ('اسحق' -> 'اسحاق') + vefat=38 koruması
    # Abdürrezzâk'tan rivayet eden iki İshâk b. İbrâhîm (İbn Râhûye 8333 ve İbn Nasr 1572) adaylarda olmalı;
    # nisbe ('الحنظلي') eklendiğinde 8333 kesin=True ayrışmalı.
    r_i = resolve_narrator("إِسْحَقُ بْنُ إِبْرَاهِيمَ", sonraki="عَبْدُ الرَّزَّاقِ", conn=real_conn)
    assert {a["ravi_id"] for a in r_i["adaylar"][:2]} == {8333, 1572}
    r_ih = resolve_narrator("إِسْحَقُ بْنُ إِبْرَاهِيمَ الْحَنْظَلِيُّ", sonraki="عَبْدُ الرَّزَّاقِ", conn=real_conn)
    assert r_ih["kesin"] is True
    assert r_ih["adaylar"][0]["ravi_id"] == 8333

    # أَبِي الزِّنَادِ -> 7923
    r_az = resolve_narrator("أَبِي الزِّنَادِ", sonraki="الْأَعْرَجِ", conn=real_conn)
    assert r_az["kesin"] is True
    assert r_az["adaylar"][0]["ravi_id"] == 7923

    # عَبْدَانُ -> 264 (الملقب عبدان)
    r_ab = resolve_narrator("عَبْدَانُ", sonraki="عَبْدُ اللَّهِ بْنُ الْمُبَارَكِ", conn=real_conn)
    assert r_ab["kesin"] is True
    assert r_ab["adaylar"][0]["ravi_id"] == 264

    # أَبِيهِ (هشام بن عروة -> أبيه -> عائشة) -> 1863 Urve b. ez-Zübeyr
    r_fa = resolve_narrator("أَبِيهِ", onceki="هِشَامِ بْنِ عُرْوَةَ", sonraki="عَائِشَةَ", conn=real_conn)
    assert r_fa["kesin"] is True
    assert r_fa["adaylar"][0]["ravi_id"] == 1863
