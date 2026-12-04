"""TEST FİKSTÜRÜ — kaynak veri DEĞİLDİR, raporlarda kullanılmaz.

Faz 1/2 araçları gerçek ETL bitmeden bu küçük veri tabanıyla geliştirilir ve test edilir.
Zincir: Buhârî 1 (İnneme'l-a'mâlü bi'n-niyyât). 2. kayıt kasıtlı KOPUK sentetik bir zincirdir.
Kullanım: tests içinde `conn = build_fixture_db(tmp_path / "t.db")`.
"""
from __future__ import annotations

from pathlib import Path

from hadis_mcp import db
from hadis_mcp.normalize import normalize, normalize_name

SRC = "TEST_FIXTURE"

# ravi_id, tam_ad, kunye, nisbe, vefat, tabaka, sehir, takrib_lafz, derece_kodu, varyantlar
NARRATORS = [
    (1, "عمر بن الخطاب", "أبو حفص", "العدوي", 23, 1, "المدينة", "صحابي", 1,
     ["عمر بن الخطاب", "عمر", "أمير المؤمنين عمر"]),
    (2, "علقمة بن وقاص الليثي", None, "الليثي", 80, 2, "المدينة", "ثقة ثبت", 2,
     ["علقمة بن وقاص الليثي", "علقمة بن وقاص", "علقمة"]),
    (3, "محمد بن إبراهيم بن الحارث التيمي", "أبو عبد الله", "التيمي", 120, 4, "المدينة", "ثقة له أفراد", 3,
     ["محمد بن إبراهيم التيمي", "محمد بن إبراهيم"]),
    (4, "يحيى بن سعيد بن قيس الأنصاري", "أبو سعيد", "الأنصاري", 144, 5, "المدينة", "ثقة ثبت", 2,
     ["يحيى بن سعيد الأنصاري", "يحيى بن سعيد"]),
    (5, "سفيان بن عيينة بن أبي عمران الهلالي", "أبو محمد", "الهلالي", 198, 8, "مكة", "ثقة حافظ فقيه إمام حجة", 2,
     ["سفيان بن عيينة", "سفيان", "ابن عيينة"]),
    (6, "عبد الله بن الزبير بن عيسى الحميدي", "أبو بكر", "الحميدي", 219, 10, "مكة", "ثقة حافظ فقيه", 2,
     ["الحميدي عبد الله بن الزبير", "الحميدي", "عبد الله بن الزبير"]),
    # Aynı isimli farklı ravi: eşleme belirsizliği testi için (sahabi Abdullah b. ez-Zübeyr)
    (7, "عبد الله بن الزبير بن العوام", "أبو بكر", "الأسدي", 73, 1, "مكة", "صحابي", 1,
     ["عبد الله بن الزبير", "ابن الزبير"]),
]

# (hoca_id, talebe_id)
TEACHER_STUDENT = [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6)]

HADITH = [
    (1, "bukhari", "بدء الوحي", "1",
     "حَدَّثَنَا الْحُمَيْدِيُّ عَبْدُ اللَّهِ بْنُ الزُّبَيْرِ، قَالَ حَدَّثَنَا سُفْيَانُ، قَالَ حَدَّثَنَا يَحْيَى بْنُ سَعِيدٍ الأَنْصَارِيُّ، قَالَ أَخْبَرَنِي مُحَمَّدُ بْنُ إِبْرَاهِيمَ التَّيْمِيُّ، أَنَّهُ سَمِعَ عَلْقَمَةَ بْنَ وَقَّاصٍ اللَّيْثِيَّ، يَقُولُ سَمِعْتُ عُمَرَ بْنَ الْخَطَّابِ ـ رضى الله عنه ـ عَلَى الْمِنْبَرِ قَالَ سَمِعْتُ رَسُولَ اللَّهِ صلى الله عليه وسلم يَقُولُ",
     "إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ، وَإِنَّمَا لِكُلِّ امْرِئٍ مَا نَوَى"),
    (2, "synthetic", None, "KOPUK-1",
     "حَدَّثَنَا الْحُمَيْدِيُّ، قَالَ حَدَّثَنَا سُفْيَانُ، عَنْ عُمَرَ بْنِ الْخَطَّابِ، قَالَ سَمِعْتُ رَسُولَ اللَّهِ صلى الله عليه وسلم يَقُولُ",
     "إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ"),
]

# hadith_id, sira, ham_ad, ravi_id, sigha  (sira 0 = musannifin hocası)
ISNAD_LINKS = [
    (1, 0, "الحميدي عبد الله بن الزبير", 6, "حدثنا"),
    (1, 1, "سفيان", 5, "حدثنا"),
    (1, 2, "يحيى بن سعيد الأنصاري", 4, "حدثنا"),
    (1, 3, "محمد بن إبراهيم التيمي", 3, "أخبرني"),
    (1, 4, "علقمة بن وقاص الليثي", 2, "سمع"),
    (1, 5, "عمر بن الخطاب", 1, "سمعت"),
    (2, 0, "الحميدي", 6, "حدثنا"),
    (2, 1, "سفيان", 5, "حدثنا"),
    (2, 2, "عمر بن الخطاب", 1, "عن"),
]


def build_fixture_db(path: str | Path):
    conn = db.connect(path)
    db.init_schema(conn)
    for rid, ad, kunye, nisbe, vefat, tabaka, sehir, lafz, kod, variants in NARRATORS:
        conn.execute(
            "INSERT INTO narrator(ravi_id,tam_ad,kunye,nisbe,vefat,tabaka,sehir,kaynak) VALUES (?,?,?,?,?,?,?,?)",
            (rid, ad, kunye, nisbe, vefat, tabaka, sehir, SRC),
        )
        for v in variants:
            conn.execute(
                "INSERT OR IGNORE INTO narrator_alias VALUES (?,?,?,?)", (rid, v, normalize_name(v), SRC)
            )
        conn.execute(
            "INSERT INTO grading(ravi_id,munekkid,lafz,derece_kodu,kaynak,cilt,sayfa) VALUES (?,?,?,?,?,?,?)",
            (rid, "ابن حجر", lafz, kod, SRC, None, None),
        )
    conn.executemany("INSERT INTO teacher_student VALUES (?,?,?)", [(h, t, SRC) for h, t in TEACHER_STUDENT])
    for hid, kitap, bab, no, isnad, metin in HADITH:
        conn.execute(
            "INSERT INTO hadith(id,kitap,bab,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (hid, kitap, bab, no, isnad, metin, normalize(metin), normalize(isnad), isnad + " " + metin, SRC),
        )
    conn.executemany(
        "INSERT INTO isnad_link(hadith_id,sira,ham_ad,ravi_id,sigha,guven_skoru) VALUES (?,?,?,?,?,1.0)", ISNAD_LINKS
    )
    conn.commit()
    db.rebuild_fts(conn)
    return conn
