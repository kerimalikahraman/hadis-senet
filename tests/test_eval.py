"""Değerlendirme altyapısı testleri (şemalar, örnekleme, metrikler, halüsinasyon kontrolü)."""
from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from eval import hallucination_check, run_eval, sample_isnads
from hadis_mcp import db
from hadis_mcp.normalize import normalize, normalize_name
from tests.fixtures import build_fixture_db

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = ROOT / "eval" / "schemas"


# ---------------------------------------------------------------------------
# Yardımcı stub araçlar (AGENTS.md Faz 1 imzalarına birebir uyumlu)
# ---------------------------------------------------------------------------


def _stub_parse_isnad_from_fixture(isnad: str) -> dict[str, Any]:
    """Fikstürdeki Buhârî 1 isnadı için sabit kural tabanlı ayrıştırıcı."""
    norm = normalize(isnad)
    if "الحميدي" in norm and "علقمه" in norm:
        return {
            "halkalar": [
                {"sira": 0, "ham_ad": "الحميدي عبد الله بن الزبير", "sigha": "حدثنا"},
                {"sira": 1, "ham_ad": "سفيان", "sigha": "حدثنا"},
                {"sira": 2, "ham_ad": "يحيى بن سعيد الأنصاري", "sigha": "حدثنا"},
                {"sira": 3, "ham_ad": "محمد بن إبراهيم التيمي", "sigha": "أخبرني"},
                {"sira": 4, "ham_ad": "علقمة بن وقاص الليثي", "sigha": "سمع"},
                {"sira": 5, "ham_ad": "عمر بن الخطاب", "sigha": "سمعت"},
            ],
            "kaynak": "test_stub",
        }
    return {
        "halkalar": [{"sira": 0, "ham_ad": "سفيان", "sigha": "حدثنا"}],
        "kaynak": "test_stub",
    }


def _stub_resolve_from_db(
    ham_ad: str,
    onceki: str | int | None = None,
    sonraki: str | int | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Fikstür DB `narrator_alias` tablosu üzerinden basit eşleyici (AGENTS.md imzası)."""
    assert conn is not None
    key = normalize_name(ham_ad)
    rows = conn.execute(
        """
        SELECT n.ravi_id, n.tam_ad
        FROM narrator_alias a
        JOIN narrator n ON n.ravi_id = a.ravi_id
        WHERE a.ad_norm = ?
        ORDER BY n.ravi_id
        """,
        (key,),
    ).fetchall()
    adaylar = [
        {
            "ravi_id": int(r["ravi_id"]),
            "tam_ad": str(r["tam_ad"]),
            "skor": 0.95 if len(rows) == 1 else 0.70,
            "gerekce": "alias_exact",
        }
        for r in rows
    ]
    return {"adaylar": adaylar, "kesin": len(adaylar) == 1, "kaynak": "test_stub"}


# ---------------------------------------------------------------------------
# 1. JSON Schema doğrulama testleri
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "schema_name",
    [
        "isnad_gold.schema.json",
        "ittisal_gold.schema.json",
        "rag_gold.schema.json",
        "hallucination_gold.schema.json",
        "tool_call_log.schema.json",
    ],
)
def test_schemas_are_valid_draft_2020_12(schema_name: str) -> None:
    schema = json.loads((SCHEMAS_DIR / schema_name).read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)


def test_schema_examples_validate_and_reject_invalid() -> None:
    ittisal_schema = json.loads((SCHEMAS_DIR / "ittisal_gold.schema.json").read_text(encoding="utf-8"))
    valid_ittisal = {
        "kayit_id": "ITT-001",
        "hadith_id": 2,
        "durum": "etiketlenmedi",
        "beklenen_medar_ravi_id": None,
        "beklenen_kopukluklar": [
            {
                "talebe_ravi_id": 5,
                "hoca_ravi_id": 1,
                "beklenen_durum": "kopuk",
                "kopukluk_turu": "inkita",
                "gerekce": "Vefat tarihleri uyumsuz (sentetik test)",
            }
        ],
        "etiketleyen": None,
        "tarih": None,
        "not": None,
    }
    jsonschema.validate(valid_ittisal, ittisal_schema)

    invalid_ittisal = dict(valid_ittisal, durum="gecersiz_durum")
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(invalid_ittisal, ittisal_schema)

    rag_schema = json.loads((SCHEMAS_DIR / "rag_gold.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(
        {
            "soru_id": "RAG-001",
            "arac": "search_rical",
            "ravi_id": 5,
            "soru": "سفيان بن عيينة hakkında cerh-ta'dîl",
            "durum": "etiketlenmedi",
            "beklenen_pasajlar": [
                {"kaynak_kitap": "tehzibul_kemal", "anahtar_alinti": "ثقة حافظ"}
            ],
            "etiketleyen": None,
            "tarih": None,
            "not": None,
        },
        rag_schema,
    )

    hal_schema = json.loads((SCHEMAS_DIR / "hallucination_gold.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(
        {
            "rapor_id": "HAL-001",
            "hadith_id": 1,
            "rapor_yolu": "eval/reports/HAL-001.md",
            "arac_kayit_yolu": "eval/reports/HAL-001.tools.jsonl",
            "durum": "etiketlenmedi",
            "beklenen_uydurma_iddialar": [],
            "etiketleyen": None,
            "tarih": None,
            "not": None,
        },
        hal_schema,
    )

    tool_schema = json.loads((SCHEMAS_DIR / "tool_call_log.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(
        {
            "sira": 0,
            "arac": "parse_isnad",
            "girdi": {"isnad": "حدثنا سفيان"},
            "cikti": {"halkalar": [{"sira": 0, "ham_ad": "سفيان", "sigha": "حدثنا"}], "kaynak": "kural_seti"},
        },
        tool_schema,
    )


# ---------------------------------------------------------------------------
# 2. sample_isnads.py testleri
# ---------------------------------------------------------------------------


def test_sample_isnads_with_fixture_db(tmp_path: Path) -> None:
    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    conn.close()

    out_file = tmp_path / "isnad_gold_TASLAK.jsonl"
    summary = sample_isnads.sample_isnads(
        db_file,
        out_path=out_file,
        n=10,
        seed=42,
        parse_fn=_stub_parse_isnad_from_fixture,
        resolve_fn=_stub_resolve_from_db,
    )

    # Fikstürde yalnızca 1 adet bukhari kaydı var (2. kayıt 'synthetic')
    assert summary["secilen"] == 1
    assert summary["kitap_dagilimi"] == {"bukhari": 1}
    assert summary["uyari"] is not None

    lines = out_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])

    # Şema doğrulaması
    isnad_schema = json.loads((SCHEMAS_DIR / "isnad_gold.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(rec, isnad_schema)

    # Ön-doldurma ve etiketlenmedi garantileri
    assert rec["hadith_id"] == 1
    assert rec["durum"] == "etiketlenmedi"
    assert rec["etiketleyen"] is None
    assert rec["tarih"] is None
    assert len(rec["beklenen_halkalar"]) == 6
    assert all(h["emin_mi"] is False for h in rec["beklenen_halkalar"])
    assert rec["beklenen_halkalar"][0]["ravi_id"] == 6
    assert rec["beklenen_halkalar"][5]["ravi_id"] == 1


def test_sample_isnads_with_real_faz1_tools_on_fixture(tmp_path: Path) -> None:
    """Gerçek Faz 1 araçları (parse_isnad/resolve_narrator) mevcutsa uçtan uca fikstür testi."""
    pytest.importorskip("hadis_mcp.tools.parse_isnad")
    pytest.importorskip("hadis_mcp.tools.resolve_narrator")

    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    conn.close()

    out_file = tmp_path / "isnad_gold_TASLAK.jsonl"
    summary = sample_isnads.sample_isnads(db_file, out_path=out_file, n=5, seed=42)
    assert summary["secilen"] == 1

    rec = json.loads(out_file.read_text(encoding="utf-8").strip())
    isnad_schema = json.loads((SCHEMAS_DIR / "isnad_gold.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(rec, isnad_schema)
    assert rec["durum"] == "etiketlenmedi"
    assert len(rec["beklenen_halkalar"]) >= 5
    assert all(h["emin_mi"] is False for h in rec["beklenen_halkalar"])


def test_sample_isnads_stratified_balance_and_reproducibility(tmp_path: Path) -> None:
    """Buhârî+Müslim'den dengeli, tahvîlli/kısa/uzun tabakalı ve sabit tohumlu seçim."""
    db_file = tmp_path / "multi.db"
    conn = db.connect(db_file)
    db.init_schema(conn)

    hid = 1
    for kitap in ("bukhari", "muslim"):
        # 10 tahvîlli, 20 kısa, 20 uzun isnad
        for i in range(10):
            isnad = f"حدثنا سفيان عن عمر، ح وحدثنا يحيى عن مالك رقم {i}"
            conn.execute(
                "INSERT INTO hadith(id,kitap,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) VALUES (?,?,?,?,?,?,?,?,?)",
                (hid, kitap, f"t-{i}", isnad, "متن", "متن", normalize(isnad), isnad, "TEST"),
            )
            hid += 1
        for i in range(20):
            isnad = f"حدثنا سفيان عن عمر رقم {i}"
            conn.execute(
                "INSERT INTO hadith(id,kitap,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) VALUES (?,?,?,?,?,?,?,?,?)",
                (hid, kitap, f"k-{i}", isnad, "متن", "متن", normalize(isnad), isnad, "TEST"),
            )
            hid += 1
        for i in range(20):
            isnad = f"حدثنا الحميدي عبد الله بن الزبير قال حدثنا سفيان بن عيينة قال حدثنا يحيى بن سعيد الأنصاري عن محمد بن إبراهيم عن علقمة عن عمر رقم {i}"
            conn.execute(
                "INSERT INTO hadith(id,kitap,no,isnad_ham,metin_ham,metin_norm,isnad_norm,tam_ham,kaynak) VALUES (?,?,?,?,?,?,?,?,?)",
                (hid, kitap, f"u-{i}", isnad, "متن", "متن", normalize(isnad), isnad, "TEST"),
            )
            hid += 1
    conn.commit()
    conn.close()

    out1 = tmp_path / "out1.jsonl"
    out2 = tmp_path / "out2.jsonl"
    s1 = sample_isnads.sample_isnads(
        db_file,
        out_path=out1,
        n=20,
        seed=42,
        parse_fn=_stub_parse_isnad_from_fixture,
        resolve_fn=_stub_resolve_from_db,
    )
    s2 = sample_isnads.sample_isnads(
        db_file,
        out_path=out2,
        n=20,
        seed=42,
        parse_fn=_stub_parse_isnad_from_fixture,
        resolve_fn=_stub_resolve_from_db,
    )

    assert s1["secilen"] == 20
    assert s1["kitap_dagilimi"] == {"bukhari": 10, "muslim": 10}
    # Her kitapta tahvîlli, kısa ve uzun temsil edilmeli
    for kitap in ("bukhari", "muslim"):
        assert s1["tabaka_dagilimi"][f"{kitap}:tahvilli"] == 2
        assert s1["tabaka_dagilimi"][f"{kitap}:kisa"] == 4
        assert s1["tabaka_dagilimi"][f"{kitap}:uzun"] == 4
    # Aynı tohumla birebir aynı çıktı
    assert out1.read_text(encoding="utf-8") == out2.read_text(encoding="utf-8")
    assert s1["tabaka_dagilimi"] == s2["tabaka_dagilimi"]


def test_sample_isnads_graceful_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Olmayan DB
    with pytest.raises(sample_isnads.SampleError, match="bulunamadı"):
        sample_isnads.sample_isnads(
            tmp_path / "yok.db",
            out_path=tmp_path / "out.jsonl",
            parse_fn=_stub_parse_isnad_from_fixture,
            resolve_fn=_stub_resolve_from_db,
        )

    # CLI çıkış kodu kontrolü
    assert sample_isnads.main([str(tmp_path / "yok.db")]) == 1

    # 2. Faz 1 araçları yoksa düzgün hata
    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    conn.close()

    def _raise_missing(name: str, *_args: Any, **_kwargs: Any) -> Any:
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)

    monkeypatch.setattr(sample_isnads.importlib, "import_module", _raise_missing)
    with pytest.raises(sample_isnads.ToolsUnavailableError, match="Faz 1 araçları bulunamadı"):
        sample_isnads.sample_isnads(db_file, out_path=tmp_path / "out.jsonl")
    assert sample_isnads.main([str(db_file), "--out", str(tmp_path / "out.jsonl")]) == 1


# ---------------------------------------------------------------------------
# 3. run_eval.py metrik hesaplama ve results.csv testleri
# ---------------------------------------------------------------------------


def test_run_eval_metrics_and_filtering(tmp_path: Path) -> None:
    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    conn.close()

    # 3 satır: 2'si etiketlendi, 1'i etiketlenmedi (yok sayılmalı!)
    gold_records = [
        {
            "hadith_id": 1,
            "isnad_ham": "isnad-1",
            "durum": "etiketlendi",
            "beklenen_halkalar": [
                {"sira": 0, "ham_ad": "الحميدي عبد الله بن الزبير", "sigha": "حدثنا", "ravi_id": 6, "emin_mi": True},
                {"sira": 1, "ham_ad": "سفيان", "sigha": "حدثنا", "ravi_id": 5, "emin_mi": True},
                {"sira": 2, "ham_ad": "يحيى بن سعيد الأنصاري", "sigha": "حدثنا", "ravi_id": 4, "emin_mi": True},
                # Belirsiz halka -> halka sınırına girer, ravi eşleme paydasına GİRMEZ
                {"sira": 3, "ham_ad": "رجل", "sigha": "عن", "ravi_id": None, "emin_mi": True},
            ],
            "etiketleyen": "test-uzman",
            "tarih": "2026-12-03",
            "not": None,
        },
        {
            "hadith_id": 2,
            "isnad_ham": "isnad-2",
            "durum": "etiketlendi",
            "beklenen_halkalar": [
                {"sira": 0, "ham_ad": "محمد بن إبراهيم التيمي", "sigha": "حدثنا", "ravi_id": 3, "emin_mi": True},
                {"sira": 1, "ham_ad": "عمر بن الخطاب", "sigha": "عن", "ravi_id": 1, "emin_mi": True},
                # emin_mi=False -> ravi eşleme paydasına GİRMEZ
                {"sira": 2, "ham_ad": "عبد الله بن الزبير", "sigha": "عن", "ravi_id": 7, "emin_mi": False},
            ],
            "etiketleyen": "test-uzman",
            "tarih": "2026-12-03",
            "not": None,
        },
        {
            "hadith_id": 99,
            "isnad_ham": "isnad-draft",
            "durum": "etiketlenmedi",
            "beklenen_halkalar": [
                {"sira": 0, "ham_ad": "بو قيد يوق صايلمالي", "sigha": None, "ravi_id": 999, "emin_mi": True},
            ],
            "etiketleyen": None,
            "tarih": None,
            "not": None,
        },
    ]
    gold_file = tmp_path / "gold.jsonl"
    gold_file.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in gold_records) + "\n",
        encoding="utf-8",
    )

    # Sentetik parse_isnad:
    # isnad-1: 4/4 tam eşleşme (hareke farkı ile — normalizasyon testi!)
    # isnad-2: 2/3 eşleşme (3. halka eksik) -> toplam gold=7, pred=6, matched=6 -> F1 = 12/13
    def fake_parse(isnad: str) -> dict[str, Any]:
        if isnad == "isnad-1":
            return {
                "halkalar": [
                    {"sira": 0, "ham_ad": "الْحُمَيْدِيُّ عَبْدُ اللَّهِ بْنُ الزُّبَيْرِ", "sigha": "حدثنا"},
                    {"sira": 1, "ham_ad": "سُفْيَانُ", "sigha": "حدثنا"},
                    {"sira": 2, "ham_ad": "يَحْيَى بْنُ سَعِيدٍ الانصاري", "sigha": "حدثنا"},
                    {"sira": 3, "ham_ad": "رجل", "sigha": "عن"},
                ],
                "kaynak": "fake",
            }
        return {
            "halkalar": [
                {"sira": 0, "ham_ad": "محمد بن ابراهيم التيمي", "sigha": "حدثنا"},
                {"sira": 1, "ham_ad": "عمر بن الخطاب", "sigha": "عن"},
            ],
            "kaynak": "fake",
        }

    # Sentetik resolve_narrator (5 kesin halka değerlendirilir: 6, 5, 4, 3, 1):
    # - 6 -> [6] (top-1 ve top-3)
    # - 5 -> [5, 2] (top-1 ve top-3)
    # - 4 -> [2, 4, 3] (top-1 YANLIŞ, top-3 DOĞRU)
    # - 3 -> [3] (top-1 ve top-3)
    # - 1 -> [7, 2, 5, 1] (top-1 YANLIŞ, top-3 YANLIŞ)
    # Sonuç: top-1 = 3/5 = 0.60, top-3 = 4/5 = 0.80
    resolved_map = {
        normalize_name("الحميدي عبد الله بن الزبير"): ([6], True),
        normalize_name("سفيان"): ([5, 2], True),
        normalize_name("يحيى بن سعيد الأنصاري"): ([2, 4, 3], False),
        normalize_name("رجل"): ([], False),
        normalize_name("محمد بن إبراهيم التيمي"): ([3], True),
        normalize_name("عمر بن الخطاب"): ([7, 2, 5, 1], False),
        normalize_name("عبد الله بن الزبير"): ([6, 7], False),
    }

    def fake_resolve(
        ham_ad: str,
        onceki: str | int | None = None,
        sonraki: str | int | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        ids, kesin = resolved_map[normalize_name(ham_ad)]
        return {
            "adaylar": [{"ravi_id": rid, "tam_ad": f"ravi-{rid}", "skor": 0.9, "gerekce": "test"} for rid in ids],
            "kesin": kesin,
            "kaynak": "fake",
        }

    results_csv = tmp_path / "results.csv"
    report = run_eval.run_eval(
        db_file,
        gold_file,
        faz="faz1",
        results_path=results_csv,
        parse_fn=fake_parse,
        resolve_fn=fake_resolve,
    )

    assert report["etiketli_kayit"] == 2
    assert report["atlanan_kayit"] == 1
    assert report["ravi_sayisi"]["degerlendirilen"] == 5
    assert report["ravi_sayisi"]["atlanan_belirsiz_veya_bos"] == 2

    m = report["metrikler"]
    assert m["halka_siniri_dogrulugu"]["deger"] == pytest.approx(12 / 13, abs=1e-4)
    assert m["halka_siniri_dogrulugu"]["gecti_mi"] is False
    assert m["halka_siniri_dogrulugu"]["n"] == 7

    assert m["ravi_esleme_ilk1"]["deger"] == pytest.approx(3 / 5, abs=1e-4)
    assert m["ravi_esleme_ilk1"]["gecti_mi"] is False
    assert m["ravi_esleme_ilk1"]["n"] == 5

    assert m["ravi_esleme_ilk3"]["deger"] == pytest.approx(4 / 5, abs=1e-4)
    assert m["ravi_esleme_ilk3"]["gecti_mi"] is False
    assert m["ravi_esleme_ilk3"]["n"] == 5

    # İkinci koşuda results.csv üzerine yazmamalı, EKLEMELİ (3 + 3 = 6 satır)
    run_eval.run_eval(
        db_file,
        gold_file,
        faz="faz2",
        results_path=results_csv,
        parse_fn=fake_parse,
        resolve_fn=fake_resolve,
    )
    with results_csv.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 6
    assert list(rows[0].keys()) == run_eval.RESULTS_COLUMNS
    assert [r["faz"] for r in rows] == ["faz1", "faz1", "faz1", "faz2", "faz2", "faz2"]


def test_run_eval_rejects_unlabeled_only_file(tmp_path: Path) -> None:
    db_file = tmp_path / "fixture.db"
    conn = build_fixture_db(db_file)
    conn.close()

    gold_file = tmp_path / "draft.jsonl"
    gold_file.write_text(
        json.dumps(
            {
                "hadith_id": 1,
                "isnad_ham": "حدثنا سفيان",
                "durum": "etiketlenmedi",
                "beklenen_halkalar": [],
                "etiketleyen": None,
                "tarih": None,
                "not": None,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    results_csv = tmp_path / "results.csv"
    with pytest.raises(run_eval.EvalError, match='durum == "etiketlendi"'):
        run_eval.run_eval(
            db_file,
            gold_file,
            results_path=results_csv,
            parse_fn=_stub_parse_isnad_from_fixture,
            resolve_fn=_stub_resolve_from_db,
        )
    assert not results_csv.exists()


# ---------------------------------------------------------------------------
# 4. hallucination_check.py testleri
# ---------------------------------------------------------------------------


def _sample_tool_calls() -> list[dict[str, Any]]:
    return [
        {
            "sira": 0,
            "arac": "parse_isnad",
            "girdi": {"isnad": "حَدَّثَنَا سُفْيَانُ عَنْ يَحْيَى بْنِ سَعِيدٍ الأَنْصَارِيِّ"},
            "cikti": {
                "halkalar": [
                    {"sira": 0, "ham_ad": "سفيان", "sigha": "حدثنا"},
                    {"sira": 1, "ham_ad": "يحيى بن سعيد الأنصاري", "sigha": "عن"},
                ],
                "kaynak": "kural_seti",
            },
        },
        {
            "sira": 1,
            "arac": "get_narrator",
            "girdi": {"ravi_id": 4},
            "cikti": {
                "ravi_id": 4,
                "tam_ad": "يحيى بن سعيد بن قيس الأنصاري",
                "kunye": "أبو سعيد",
                "nisbe": "الأنصاري",
                "dereceler": [
                    {
                        "munekkid": "ابن حجر",
                        "lafz": "ثقة ثبت",
                        "derece_kodu": 2,
                        "kaynak": "takrib",
                        "cilt": "1",
                        "sayfa": "591",
                    }
                ],
                "kaynak": "takrib",
            },
        },
        # Modelin uydurma bir isim için yaptığı ama boş dönen çağrı: girdi kanıt SAYILMAMALI!
        {
            "sira": 2,
            "arac": "resolve_narrator",
            "girdi": {"ham_ad": "أبو هريرة"},
            "cikti": {"adaylar": [], "kesin": False, "kaynak": "narrator_alias"},
        },
    ]


def test_hallucination_check_detects_grounded_and_fabricated_narrator(tmp_path: Path) -> None:
    """Bir bağlı ravi + bir uydurma ravi içeren sentetik rapor testi."""
    report_md = """# İsnad Analiz Raporu

- **يَحْيَى بْنُ سَعِيدٍ الأَنْصَارِيُّ**: İbn Hacer (ابن حجر) bu ravi için "ثِقَةٌ ثَبْتٌ" (Takrîb, 1/591) demiştir.
- **محمد بن شهاب الزهري**: Bu ravi isnadda geçmektedir (UYDURMA).
"""
    tool_calls = _sample_tool_calls()

    res = hallucination_check.check_hallucinations(report_md, tool_calls)

    assert res["gecti_mi"] is False
    assert res["baglanamayan_sayisi"] == 1
    assert res["baglanamayan"][0]["tur"] == "ravi"
    assert normalize_name(res["baglanamayan"][0]["metin"]) == normalize_name("محمد بن شهاب الزهري")

    bagli_norms = {(item["tur"], item["norm"]) for item in res["bagli"]}
    assert ("ravi", normalize_name("يحيى بن سعيد الأنصاري")) in bagli_norms
    assert ("ravi", normalize_name("ابن حجر")) in bagli_norms
    assert ("cerh_tadil", normalize_name("ثقة ثبت")) in bagli_norms
    assert res["bagli_orani"] == pytest.approx(3 / 4, abs=1e-4)

    # CLI üzerinden dosya bazlı çalışma ve çıkış kodu 1 kontrolü
    rep_file = tmp_path / "rapor.md"
    log_file = tmp_path / "tools.jsonl"
    rep_file.write_text(report_md, encoding="utf-8")
    log_file.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in tool_calls) + "\n",
        encoding="utf-8",
    )
    assert hallucination_check.main([str(rep_file), str(log_file), "--json"]) == 1


def test_hallucination_check_detects_fabricated_quote_and_ignores_tool_input() -> None:
    """Uydurma cerh-ta'dîl alıntısı ve yalnızca araç girdisinde geçen ravi yakalanmalı."""
    report_md = """## Özet

- **يحيى بن سعيد الأنصاري** hakkında «ضعيف متروك» denilmiştir.
- Ayrıca **أبو هريرة** bu zincirde yer alır.
"""
    res = hallucination_check.check_hallucinations(report_md, _sample_tool_calls())

    assert res["gecti_mi"] is False
    ungrounded = {(u["tur"], u["norm"]) for u in res["baglanamayan"]}
    assert ("cerh_tadil", normalize_name("ضعيف متروك")) in ungrounded
    # أبو هريرة yalnızca resolve_narrator girdisinde geçti, çıktısı boştu -> halüsinasyon!
    assert ("ravi", normalize_name("أبو هريرة")) in ungrounded


def test_hallucination_check_passes_100_percent_grounded_report(tmp_path: Path) -> None:
    """Tamamen araç çıktılarına dayanan tablo + metin raporu %100 geçmeli."""
    report_md = """## İsnad Zinciri

| Sıra | Ham İsim | Tam Ad | Derece | Kaynak |
| --- | --- | --- | --- | --- |
| 0 | سفيان | سفيان | - | kural_seti |
| 1 | يحيى بن سعيد الأنصاري | يحيى بن سعيد بن قيس الأنصاري | "ثقة ثبت" | Takrîb 1/591 |

**İttisal ve Değerlendirme:**
İmam يحيى بن سعيد الأنصاري (أبو سعيد) hakkında ابن حجر «ثقة ثبت» lafzını kullanmıştır.
Sîga olarak "حدثنا" ve "عن" geçmektedir (رسول الله صلى الله عليه وسلم).
"""
    rep_file = tmp_path / "clean.md"
    log_file = tmp_path / "tools.jsonl"
    csv_file = tmp_path / "results.csv"

    rep_file.write_text(report_md, encoding="utf-8")
    log_file.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in _sample_tool_calls()) + "\n",
        encoding="utf-8",
    )

    rc = hallucination_check.main(
        [str(rep_file), str(log_file), "--results", str(csv_file), "--faz", "faz1"]
    )
    assert rc == 0

    res = hallucination_check.check_hallucinations_files(rep_file, log_file)
    assert res["gecti_mi"] is True
    assert res["bagli_orani"] == 1.0
    assert res["baglanamayan"] == []
    assert res["toplam_iddia"] >= 4

    with csv_file.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["metrik"] == "halusinasyon_bagli_orani"
    assert rows[0]["gecti_mi"] == "true"
