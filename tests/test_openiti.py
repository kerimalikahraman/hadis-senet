"""Tur 6: OpenITI hadis kitapları ayrıştırıcısı ve yükleyici testleri (sentetik metin)."""
from __future__ import annotations

import csv
import sqlite3

from etl.hadith_load import BOOK_FILES, load_hadiths
from etl.hadith_openiti import (
    _collapse_repeat,
    _select_starts,
    iter_openiti_rows,
    split_openiti,
)

HEADER = "######OpenITI#\n#META# 000.BookURI\t:: x\n#META#Header#End#\n"


def _write(tmp_path, body: str, name: str = "kitap-ara1"):
    p = tmp_path / name
    p.write_text(HEADER + body, encoding="utf-8")
    return p


def test_satirlar_ve_bab(tmp_path):
    body = (
        "### | ( 1 كتاب الطهارة )\n"
        "### || باب الوضوء\n"
        "# 1 حدثنا الحميدي ثنا سفيان عن الزهري عن سالم عن أبيه قال * كان\n"
        "~~رسول الله صلى الله عليه وسلم يتوضأ PageV01P002\n"
        "# 2 حدثنا الحميدي ثنا سفيان ms0003 عن عمرو عن جابر قال ( 1 ) خرجنا\n"
        "# 2 فقال لنا كذا\n"  # sayfa sonu numara tekrarı: devam
        "# 3 حدثنا الحميدي ثنا سفيان عن أبي الزناد عن الأعرج عن أبي هريرة قال قال رسول الله صلى الله عليه وسلم إذا قام\n"
    )
    rows = list(iter_openiti_rows(_write(tmp_path, body)))
    assert [r[0] for r in rows] == ["1", "2", "3"]
    assert rows[0][2] == "باب الوضوء"
    assert "PageV" not in rows[0][1] and "*" not in rows[0][1]
    assert "ms0003" not in rows[1][1] and "( 1 )" not in rows[1][1]
    assert rows[1][1].endswith("فقال لنا كذا")


def test_dipnot_numarasi_rivayet_sayilmaz(tmp_path):
    body = (
        "# 10 - أخبرنا أبو يعلى قال حدثنا أبو خيثمة عن سفيان عن الزهري\n"
        "# 1 - في الأصل كذا\n"
        "~~وهو تصحيف\n"
        "# 11 - أخبرنا عمران قال حدثنا هشام عن قتادة عن أنس\n"
    )
    rows = list(iter_openiti_rows(_write(tmp_path, body)))
    assert [r[0] for r in rows] == ["10", "11"]
    assert "تصحيف" not in rows[0][1]


def test_bolum_bazli_numaralama():
    cands = [(i, n) for i, n in enumerate([1, 2, 3, 4, 1, 2, 3])]
    starts = _select_starts(cands)
    assert [starts[i] for i in range(7)] == [(0, 1), (0, 2), (0, 3), (0, 4), (1, 1), (1, 2), (1, 3)]


def test_yapisik_numara():
    assert _collapse_repeat("492492") == 492
    assert _collapse_repeat("1239") == 1239


def test_satir_ici_bab(tmp_path):
    body = (
        "# 5 نا محمد بن يحيى نا عبد الرزاق عن معمر عن الزهري قال كذا\n"
        "~~وكذا | ( باب الغسل )\n"
        "# 6 نا يونس نا بن وهب عن مالك عن نافع عن بن عمر قال كذا\n"
    )
    rows = list(iter_openiti_rows(_write(tmp_path, body)))
    assert "باب" not in rows[0][1]
    assert rows[1][2] == "باب الغسل"


def test_kisaltmali_sigalar_ve_onek_orijinal_kalir():
    tam = "عبد الرزاق عن معمر عن الزهري عن سالم عن أبيه قال قال رسول الله صلى الله عليه وسلم لا يحل"
    res = split_openiti(tam, (("عبد", "الرزاق"),))
    assert res.isnad_ham.startswith("عن معمر")
    assert "عبد الرزاق" not in res.isnad_ham
    assert "لا يحل" in res.metin_ham

    tam2 = "أخبرنا أبو بكر ثنا أحمد بن منصور أنا عبد الرزاق أنبأ معمر عن الزهري عن أنس قال كان النبي صلى الله عليه وسلم يقول أنا أول"
    res2 = split_openiti(tam2)
    assert res2.isnad_ham is not None
    # saklanan isnad orijinal kısaltmaları taşır
    assert "ثنا" in res2.isnad_ham.split() and "أنبأ" in res2.isnad_ham.split()
    assert res2.isnad_ham in tam2
    # metindeki "أنا" (ben) açılmaz
    assert "أنا أول" in res2.metin_ham


def test_kutub_sitte_sirasi_degismedi():
    assert [b.kitap for b in BOOK_FILES[:6]] == [
        "bukhari", "muslim", "abudavud", "tirmizi", "nesai", "ibnmace",
    ]
    kitaplar = [b.kitap for b in BOOK_FILES]
    assert len(kitaplar) == len(set(kitaplar)) == 24


def test_yukleyici_openiti_kitabi(tmp_path):
    raw = tmp_path / "open_hadith"
    raw.mkdir()
    with (raw / "sahih_al-bukhari_ahadith_mushakkala_mufassala.utf8.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(["1", "حَدَّثَنَا الْحُمَيْدِيُّ قَالَ حَدَّثَنَا سُفْيَانُ عَنْ يَحْيَى قَالَ إِنَّمَا الْأَعْمَالُ بِالنِّيَّاتِ", ""])
    with (raw / "sahih_muslim_ahadith_mushakkala_mufassala.utf8.csv").open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(["1", "حَدَّثَنَا قُتَيْبَةُ حَدَّثَنَا لَيْثٌ عَنْ نَافِعٍ عَنِ ابْنِ عُمَرَ قَالَ كَذَا", ""])
    oi = tmp_path / "openiti_hadis"
    oi.mkdir()
    hakim = next(b for b in BOOK_FILES if b.kitap == "hakim")
    (oi / hakim.dosya).write_text(
        HEADER
        + "### || باب\n# 1 أخبرنا أبو بكر ثنا محمد عن سفيان عن الزهري عن أنس قال قال رسول الله صلى الله عليه وسلم كذا\n"
        + "# 2 حدثنا أبو العباس ثنا الربيع أنا الشافعي أنا مالك عن نافع عن بن عمر قال كذا\n",
        encoding="utf-8",
    )
    db = tmp_path / "t.db"
    stats = load_hadiths(target_db=db, raw_dir=raw)
    assert stats["books"]["hakim"]["total"] == 2
    assert stats["books"]["hakim"]["split"] == 2
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute("SELECT kitap, no, kaynak FROM hadith ORDER BY id").fetchall()
        assert rows[0][0] == "bukhari" and rows[1][0] == "muslim"
        assert rows[2] == ("hakim", "1", "openiti_hadis")
        z = conn.execute(
            "SELECT kaynak FROM hadith_zincir WHERE hadith_id = (SELECT id FROM hadith WHERE kitap='hakim' AND no='1')"
        ).fetchone()
        assert z[0] == "openiti_hadis"
    finally:
        conn.close()
