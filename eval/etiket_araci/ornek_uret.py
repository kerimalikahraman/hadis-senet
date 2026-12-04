"""Fikstür veri tabanıyla doldurulmuş statik örnek ekran (`ornek_ekran.html`) üretici.

Kullanım:
    .venv/bin/python -m eval.etiket_araci.ornek_uret
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.etiket_araci.depo import AltinSetDeposu  # noqa: E402
from eval.etiket_araci.sunucu import ARAYUZ_HTML_YOLU  # noqa: E402
from eval.etiket_araci.veritabani import SaltOkunurVeritabani  # noqa: E402
from hadis_mcp.sigha import SIGHALAR, TAHVIL  # noqa: E402
from tests.fixtures import HADITH, build_fixture_db  # noqa: E402

ORNEK_HTML_YOLU = Path(__file__).resolve().parent / "ornek_ekran.html"


def ornek_ekran_uret(hedef: Path = ORNEK_HTML_YOLU) -> Path:
    """`tests/fixtures.py` fikstür DB'si ile dolu statik HTML örneği oluşturur."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        db_path = tmp / "fikstur.db"
        conn = build_fixture_db(db_path)
        conn.close()

        gold_path = tmp / "fikstur_taslak.jsonl"
        kayitlar = [
            {
                "hadith_id": 1,
                "kitap": "bukhari",
                "no": "1",
                "isnad_ham": HADITH[0][4],
                "durum": "taslak_inceleniyor",
                "tahvil_var_mi": False,
                "tabaka_grubu": "bukhari:uzun",
                "beklenen_halkalar": [
                    {
                        "sira": 0,
                        "ham_ad": "الحميدي عبد الله بن الزبير",
                        "sigha": "حدثنا",
                        "ravi_id": 6,
                        "takrib_no": None,
                        "tam_ad": "عبد الله بن الزبير بن عيسى الحميدي",
                        "emin_mi": True,
                        "aday_ravi_idler": [6, 7],
                        "on_doldurma_skor": 0.94,
                        "not": None,
                    },
                    {
                        "sira": 1,
                        "ham_ad": "سفيان",
                        "sigha": "حدثنا",
                        "ravi_id": 5,
                        "takrib_no": None,
                        "tam_ad": "سفيان بن عيينة بن أبي عمران الهلالي",
                        "emin_mi": True,
                        "aday_ravi_idler": [5],
                        "on_doldurma_skor": 0.98,
                        "not": None,
                    },
                    {
                        "sira": 2,
                        "ham_ad": "يحيى بن سعيد الأنصاري",
                        "sigha": "حدثنا",
                        "ravi_id": 4,
                        "takrib_no": None,
                        "tam_ad": "يحيى بن سعيد بن قيس الأنصاري",
                        "emin_mi": True,
                        "aday_ravi_idler": [4],
                        "on_doldurma_skor": 1.0,
                        "not": None,
                    },
                    {
                        "sira": 3,
                        "ham_ad": "محمد بن إبراهيم التيمي",
                        "sigha": "أخبرني",
                        "ravi_id": 3,
                        "takrib_no": None,
                        "tam_ad": "محمد بن إبراهيم بن الحارث التيمي",
                        "emin_mi": True,
                        "aday_ravi_idler": [3],
                        "on_doldurma_skor": 1.0,
                        "not": None,
                    },
                    {
                        "sira": 4,
                        "ham_ad": "علقمة بن وقاص الليثي",
                        "sigha": "سمع",
                        "ravi_id": 2,
                        "takrib_no": None,
                        "tam_ad": "علقمة بن وقاص الليثي",
                        "emin_mi": True,
                        "aday_ravi_idler": [2],
                        "on_doldurma_skor": 1.0,
                        "not": None,
                    },
                    {
                        "sira": 5,
                        "ham_ad": "عمر بن الخطاب",
                        "sigha": "سمعت",
                        "ravi_id": 1,
                        "takrib_no": None,
                        "tam_ad": "عمر بن الخطاب",
                        "emin_mi": True,
                        "aday_ravi_idler": [1],
                        "on_doldurma_skor": 1.0,
                        "not": None,
                    },
                ],
                "etiketleyen": "Örnek Uzman",
                "tarih": "2026-12-03",
                "not": "TEST_FIXTURE statik örnek kaydı (Buhârî 1).",
            },
            {
                "hadith_id": 2,
                "kitap": "synthetic",
                "no": "KOPUK-1",
                "isnad_ham": HADITH[1][4],
                "durum": "etiketlenmedi",
                "tahvil_var_mi": False,
                "tabaka_grubu": "synthetic:kisa",
                "beklenen_halkalar": [
                    {
                        "sira": 0,
                        "ham_ad": "الحميدي",
                        "sigha": "حدثنا",
                        "ravi_id": 6,
                        "emin_mi": False,
                        "aday_ravi_idler": [6, 7],
                        "on_doldurma_skor": 0.91,
                    },
                    {
                        "sira": 1,
                        "ham_ad": "سفيان",
                        "sigha": "حدثنا",
                        "ravi_id": 5,
                        "emin_mi": False,
                        "aday_ravi_idler": [5],
                        "on_doldurma_skor": 0.95,
                    },
                    {
                        "sira": 2,
                        "ham_ad": "عمر بن الخطاب",
                        "sigha": "عن",
                        "ravi_id": 1,
                        "emin_mi": False,
                        "aday_ravi_idler": [1],
                        "on_doldurma_skor": 1.0,
                    },
                ],
                "etiketleyen": None,
                "tarih": None,
                "not": None,
            },
        ]
        gold_path.write_text(
            "\n".join(json.dumps(k, ensure_ascii=False) for k in kayitlar) + "\n",
            encoding="utf-8",
        )

        db = SaltOkunurVeritabani(db_path)
        depo = AltinSetDeposu(gold_path, db, varsayilan_etiketleyen="Örnek Uzman")
        liste = depo.listele()
        sira_no, surum, kayit = depo.getir(1)
        hadis = db.get_hadith(1)
        raviler = db.get_raviler_toplu([1, 2, 3, 4, 5, 6, 7])
        komsu = db.komsu_iliskileri([(6, 5), (5, 4), (4, 3), (3, 2), (2, 1)])

        static_payload = {
            "meta": {
                "sighalar": SIGHALAR,
                "tahvil": TAHVIL,
                "durumlar": ["etiketlenmedi", "taslak_inceleniyor", "etiketlendi", "atlandi"],
                "varsayilan_etiketleyen": "Örnek Uzman",
                "gold_dosya": "fikstur_taslak.jsonl (statik örnek)",
                "db_dosya": "TEST_FIXTURE",
            },
            "liste": liste,
            "kayitDetay": {
                "sira_no": sira_no,
                "surum": surum,
                "kayit": kayit,
                "hadis": hadis,
                "raviler": raviler,
                "komsu_baglantilar": komsu,
            },
        }

    sablon = ARAYUZ_HTML_YOLU.read_text(encoding="utf-8")
    # </script> kaçışı için güvenli JSON serileştirme
    json_metin = json.dumps(static_payload, ensure_ascii=False).replace("</", "<\\/")
    bootstrap = f"<script>window.__STATIC_DATA__ = {json_metin};</script>"
    cikti = sablon.replace("<!--__STATIC_BOOTSTRAP__-->", bootstrap)
    hedef.write_text(cikti, encoding="utf-8")
    return hedef


if __name__ == "__main__":
    p = ornek_ekran_uret()
    print(f"Statik örnek ekran oluşturuldu: {p}")
