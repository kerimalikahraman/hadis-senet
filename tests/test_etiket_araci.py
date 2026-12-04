"""eval/etiket_araci yerel etiketleme aracı test paketi.

Test kapsamı:
- Fikstür DB (salt okunur mode=ro) ve geçici gold dosyasıyla 127.0.0.1 sunucusu
- API uçlarıyla kayıt listeleme, detay, ravi arama (normalize_name), etiketleme
- Ön-doldurma alanlarının korunması ve takrib_no / tam_ad zenginleştirmesi
- Atomik yazma, zaman damgalı yedek, şema doğrulama (jsonschema + yerleşik doğrulayıcı)
- Eşzamanlı iki sekmede sürüm çakışması (HTTP 409)
- eval/run_eval.py ile üretilen dosyanın sorunsuz okunması
- Çevrimdışı statik örnek ekran (ornek_ekran.html) kontrolü
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from eval.etiket_araci.dogrulama import dogrula_kayit
from eval.etiket_araci.ornek_uret import ORNEK_HTML_YOLU
from eval.etiket_araci.sunucu import ARAYUZ_HTML_YOLU, sunucu_olustur
from eval.etiket_araci.veritabani import SaltOkunurVeritabani
from eval.run_eval import run_eval
from hadis_mcp.sigha import SIGHALAR
from tests.fixtures import HADITH, build_fixture_db


def _http_istek(
    base_url: str,
    yol: str,
    *,
    method: str = "GET",
    govde: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    url = f"{base_url}{yol}"
    data = json.dumps(govde, ensure_ascii=False).encode("utf-8") if govde is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            ct = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "application/json" in ct else raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


@pytest.fixture()
def etiket_ortami(tmp_path: Path):
    """Fikstür DB (takrib_no'lu dis_kimlik ekli) + geçici gold JSONL + canlı 127.0.0.1 sunucu."""
    db_path = tmp_path / "fikstur.db"
    conn = build_fixture_db(db_path)
    # Test fikstürüne dis_kimlik (takrib_no) ve cilt/sayfa ekleyerek gerçek DB davranışını test et
    takrib_nolar = {1: 4931, 2: 4687, 3: 5684, 4: 7559, 5: 2451, 6: 3328, 7: 3327}
    for rid, tno in takrib_nolar.items():
        conn.execute(
            "UPDATE narrator SET dis_kimlik = ? WHERE ravi_id = ?",
            (json.dumps({"takrib_no": tno, "kaggle_id": 1000 + rid, "rumuz": ["ع"]}), rid),
        )
        conn.execute(
            "UPDATE grading SET cilt = '1', sayfa = ? WHERE ravi_id = ?",
            (str(100 + rid), rid),
        )
    conn.commit()
    conn.close()

    gold_path = tmp_path / "isnad_gold_test.jsonl"
    taslak_kayitlar = [
        {
            "hadith_id": 1,
            "kitap": "bukhari",
            "no": "1",
            "isnad_ham": HADITH[0][4],
            "durum": "etiketlenmedi",
            "tahvil_var_mi": False,
            "tabaka_grubu": "bukhari:uzun",
            "beklenen_halkalar": [
                {
                    "sira": 0,
                    "ham_ad": "الحميدي عبد الله بن الزبير",
                    "sigha": "حدثنا",
                    "ravi_id": 7,  # Kasıtlı yanlış ön-doldurma (uzman 6'ya düzeltecek)
                    "emin_mi": False,
                    "aday_ravi_idler": [7, 6],
                    "on_doldurma_skor": 0.88,
                },
                {
                    "sira": 1,
                    "ham_ad": "سفيان",
                    "sigha": "حدثنا",
                    "ravi_id": 5,
                    "emin_mi": False,
                    "aday_ravi_idler": [5],
                    "on_doldurma_skor": 0.99,
                },
                {
                    "sira": 2,
                    "ham_ad": "يحيى بن سعيد الأنصاري",
                    "sigha": "حدثنا",
                    "ravi_id": 4,
                    "emin_mi": False,
                    "aday_ravi_idler": [4],
                    "on_doldurma_skor": 1.0,
                },
                {
                    "sira": 3,
                    "ham_ad": "محمد بن إبراهيم التيمي",
                    "sigha": "أخبرني",
                    "ravi_id": 3,
                    "emin_mi": False,
                    "aday_ravi_idler": [3],
                    "on_doldurma_skor": 1.0,
                },
                {
                    "sira": 4,
                    "ham_ad": "علقمة بن وقاص الليثي",
                    "sigha": "سمع",
                    "ravi_id": 2,
                    "emin_mi": False,
                    "aday_ravi_idler": [2],
                    "on_doldurma_skor": 1.0,
                },
                {
                    "sira": 5,
                    "ham_ad": "عمر بن الخطاب",
                    "sigha": "سمعت",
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
        "\n".join(json.dumps(k, ensure_ascii=False) for k in taslak_kayitlar) + "\n",
        encoding="utf-8",
    )

    yedek_dir = tmp_path / "yedek"
    sunucu = sunucu_olustur(
        gold_path,
        db_path,
        port=0,
        etiketleyen="Dr. Uzman",
        yedek_dir=yedek_dir,
    )
    thread = threading.Thread(target=sunucu.serve_forever, daemon=True)
    thread.start()
    host, port = sunucu.server_address
    base_url = f"http://{host}:{port}"
    try:
        yield {
            "base_url": base_url,
            "host": host,
            "port": port,
            "db_path": db_path,
            "gold_path": gold_path,
            "yedek_dir": yedek_dir,
            "sunucu": sunucu,
        }
    finally:
        sunucu.shutdown()
        sunucu.server_close()
        thread.join(timeout=3)


def test_sunucu_localhost_ve_salt_okunur_db(etiket_ortami):
    """Sunucu yalnızca 127.0.0.1'e bağlanır ve DB kesinlikle salt okunur açılır."""
    assert etiket_ortami["host"] == "127.0.0.1"

    db = SaltOkunurVeritabani(etiket_ortami["db_path"])
    assert "mode=ro" in db.uri
    with db.baglan() as conn:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM narrator WHERE ravi_id = 1")

    # Arayüz HTML ve meta uçları
    code, html = _http_istek(etiket_ortami["base_url"], "/")
    assert code == 200
    assert "Hadis İsnad Etiketleme Aracı" in html
    assert 'dir="rtl"' in html or "direction: rtl" in html

    code, meta = _http_istek(etiket_ortami["base_url"], "/api/meta")
    assert code == 200
    assert len(meta["sighalar"]) == len(SIGHALAR)
    assert meta["varsayilan_etiketleyen"] == "Dr. Uzman"


def test_cevrimdisi_html_harici_baglanti_yok():
    """Ne arayuz.html ne de ornek_ekran.html dış CDN/URL referansı içermez."""
    for path in (ARAYUZ_HTML_YOLU, ORNEK_HTML_YOLU):
        assert path.exists(), f"Dosya eksik: {path}"
        icerik = path.read_text(encoding="utf-8")
        # http:// veya https:// harici link/script/css yüklemesi olmamalı
        assert not re.search(r'(?:src|href|url)\s*[=(]\s*["\']?https?://', icerik, re.I)
        assert "cdn." not in icerik.lower()
        assert "fonts.googleapis.com" not in icerik.lower()

    # Statik örnek ekran fikstür verisini taşımalı
    ornek = ORNEK_HTML_YOLU.read_text(encoding="utf-8")
    assert "__STATIC_DATA__" in ornek
    assert "الْحُمَيْدِيُّ" in ornek
    assert "TEST_FIXTURE" in ornek


def test_ravi_arama_normalize_ve_hoca_talebe(etiket_ortami):
    """narrator_alias araması normalize_name ile çalışır ve kaynak + derece bilgisini döndürür."""
    # Harekeli ve farklı elif yazılışıyla arama
    q = urllib.parse.quote("سُفْيَانُ بْنُ عُيَيْنَةَ")
    code, res = _http_istek(
        etiket_ortami["base_url"],
        f"/api/ravi/ara?q={q}&onceki_id=6&sonraki_id=4",
    )
    assert code == 200
    assert res["kaynak"] == "narrator_alias"
    assert len(res["sonuclar"]) >= 1
    ilk = res["sonuclar"][0]
    assert ilk["ravi_id"] == 5
    assert ilk["takrib_no"] == 2451
    assert ilk["kaynak"] == "TEST_FIXTURE"
    assert ilk["dereceler"][0]["lafz"] == "ثقة حافظ فقيه إمام حجة"
    assert ilk["dereceler"][0]["cilt"] == "1"
    assert ilk["dereceler"][0]["sayfa"] == "105"
    assert ilk["hoca_talebe_uyumu"]["oncekinin_hocasi"] is True
    assert ilk["hoca_talebe_uyumu"]["sonrakinin_talebesi"] is True

    # takrib_no ile doğrudan arama
    code2, res2 = _http_istek(etiket_ortami["base_url"], "/api/ravi/ara?q=%233328")
    assert code2 == 200
    assert any(r["ravi_id"] == 6 for r in res2["sonuclar"])


def test_kayit_etiketleme_on_doldurma_koruma_ve_run_eval(etiket_ortami):
    """API ile etiketleme: takrib_no/tam_ad yazılır, ön-doldurma korunur, run_eval sorunsuz okur."""
    base = etiket_ortami["base_url"]
    gold_path: Path = etiket_ortami["gold_path"]
    yedek_dir: Path = etiket_ortami["yedek_dir"]

    # 1. Liste kontrolü
    code, liste = _http_istek(base, "/api/kayitlar")
    assert code == 200
    assert liste["toplam"] == 2
    assert liste["ozet_durumlar"]["etiketlenmedi"] == 2

    # 2. Kayıt 1'i çek
    code, detay = _http_istek(base, "/api/kayit/1")
    assert code == 200
    assert detay["surum"] == 1
    assert detay["hadis"]["metin_ham"].startswith("إِنَّمَا الأَعْمَالُ")
    assert "6" in detay["raviler"] and "7" in detay["raviler"]

    # 3. Uzman düzeltmesi: 0. halkayı 7'den 6'ya (Humeydî) çevir, tüm halkaları emin_mi=True yap
    kayit = detay["kayit"]
    kayit["durum"] = "etiketlendi"
    kayit["not"] = "Buhârî 1 uzman onayı"
    for h in kayit["beklenen_halkalar"]:
        h["emin_mi"] = True
    kayit["beklenen_halkalar"][0]["ravi_id"] = 6
    # Ön-doldurma alanını kasıtlı bozmaya çalışsak bile depo orijinal ön-doldurmayı korumalı
    kayit["beklenen_halkalar"][0]["aday_ravi_idler"] = [999]
    kayit["beklenen_halkalar"][0]["on_doldurma_skor"] = 0.01

    code, cevap = _http_istek(
        base,
        "/api/kayit/1",
        method="PUT",
        govde={"surum": detay["surum"], "kayit": kayit},
    )
    assert code == 200
    assert cevap["basarili"] is True
    assert cevap["surum"] == 2

    kaydedilen = cevap["kayit"]
    assert kaydedilen["durum"] == "etiketlendi"
    assert kaydedilen["etiketleyen"] == "Dr. Uzman"
    assert kaydedilen["tarih"] == date.today().isoformat()

    # Ön-doldurma değişmeden saklandı mı?
    h0 = kaydedilen["beklenen_halkalar"][0]
    assert h0["ravi_id"] == 6
    assert h0["aday_ravi_idler"] == [7, 6]
    assert h0["on_doldurma_skor"] == 0.88
    # Yeni kurtarılabilirlik alanları yazıldı mı?
    assert h0["takrib_no"] == 3328
    assert h0["tam_ad"] == "عبد الله بن الزبير بن عيسى الحميدي"

    # Yedek dosyası oluştu ve eski hâli içeriyor mu?
    yedekler = list(yedek_dir.glob("*.jsonl"))
    assert len(yedekler) == 1
    ilk_yedek_satir0 = json.loads(yedekler[0].read_text(encoding="utf-8").splitlines()[0])
    assert ilk_yedek_satir0["durum"] == "etiketlenmedi"

    # Atomik yazma sonrası geçici .tmp dosyası kalmamış olmalı
    assert list(gold_path.parent.glob("*.tmp")) == []

    # Diskteki dosya eval/run_eval.py tarafından sorunsuz okunup değerlendirilebilmeli
    rapor = run_eval(
        etiket_ortami["db_path"],
        gold_path,
        faz="faz1",
        results_path=None,
    )
    assert rapor["etiketli_kayit"] == 1
    assert rapor["atlanan_kayit"] == 1
    assert rapor["ravi_sayisi"]["degerlendirilen"] == 6
    assert "halka_siniri_dogrulugu" in rapor["metrikler"]
    assert "ravi_esleme_ilk1" in rapor["metrikler"]
    assert "ravi_esleme_ilk3" in rapor["metrikler"]


def test_surum_cakismasi_iki_sekme(etiket_ortami):
    """Eşzamanlı iki sekmeden ikincisi eski sürümle kaydetmeye çalışırsa HTTP 409 alır."""
    base = etiket_ortami["base_url"]

    # Sekme A ve Sekme B aynı kaydı sürüm=1 ile okur
    _, sekme_a = _http_istek(base, "/api/kayit/2")
    _, sekme_b = _http_istek(base, "/api/kayit/2")
    assert sekme_a["surum"] == 1
    assert sekme_b["surum"] == 1

    # Sekme A kaydeder -> 200 OK, yeni sürüm 2
    kayit_a = sekme_a["kayit"]
    kayit_a["durum"] = "taslak_inceleniyor"
    kayit_a["not"] = "Sekme A düzenlemesi"
    code_a, res_a = _http_istek(
        base,
        "/api/kayit/2",
        method="PUT",
        govde={"surum": 1, "kayit": kayit_a},
    )
    assert code_a == 200
    assert res_a["surum"] == 2

    # Sekme B eski sürüm=1 ile kaydetmeye çalışır -> 409 Conflict
    kayit_b = sekme_b["kayit"]
    kayit_b["durum"] = "atlandi"
    kayit_b["not"] = "Sekme B çakışan düzenleme"
    code_b, res_b = _http_istek(
        base,
        "/api/kayit/2",
        method="PUT",
        govde={"surum": 1, "kayit": kayit_b},
    )
    assert code_b == 409
    assert res_b["kod"] == "SURUM_CAKISMASI"
    assert res_b["guncel_surum"] == 2

    # Diskte Sekme A'nın kaydı korunmuş olmalı
    satirlar = etiket_ortami["gold_path"].read_text(encoding="utf-8").splitlines()
    disk_kayit2 = json.loads(satirlar[1])
    assert disk_kayit2["not"] == "Sekme A düzenlemesi"
    assert disk_kayit2["durum"] == "taslak_inceleniyor"


def test_sema_dogrulama_gecersiz_kayit_reddedilir_ve_mubhem_destegi(etiket_ortami):
    """Geçersiz kayıt kaydedilmez (400); mübhem ravi (ravi_id=null) ve yedek doğrulayıcı çalışır."""
    base = etiket_ortami["base_url"]
    yedek_dir: Path = etiket_ortami["yedek_dir"]

    _, detay = _http_istek(base, "/api/kayit/2")
    bozuk = detay["kayit"]
    bozuk["durum"] = "gecersiz_durum"

    code, res = _http_istek(
        base,
        "/api/kayit/2",
        method="PUT",
        govde={"surum": detay["surum"], "kayit": bozuk},
    )
    assert code == 400
    assert res["kod"] == "DOGRULAMA_HATASI"
    assert len(res["hatalar"]) >= 1
    assert list(yedek_dir.glob("*.jsonl")) == []

    # Veri tabanında olmayan ravi_id de reddedilmeli
    _, detay2 = _http_istek(base, "/api/kayit/2")
    bozuk_ravi = detay2["kayit"]
    bozuk_ravi["beklenen_halkalar"][0]["ravi_id"] = 999999
    code2, res2 = _http_istek(
        base,
        "/api/kayit/2",
        method="PUT",
        govde={"surum": detay2["surum"], "kayit": bozuk_ravi},
    )
    assert code2 == 400
    assert any("999999" in h for h in res2["hatalar"])

    # Mübhem ravi (ravi_id=None, mubhem_mi=True) + gerekçe başarıyla kaydedilmeli
    _, detay3 = _http_istek(base, "/api/kayit/2")
    mubhem_kayit = detay3["kayit"]
    mubhem_kayit["durum"] = "taslak_inceleniyor"
    mubhem_kayit["beklenen_halkalar"].append(
        {
            "sira": 3,
            "ham_ad": "رجل",
            "sigha": "عن",
            "ravi_id": None,
            "emin_mi": True,
            "mubhem_mi": True,
            "not": "mübhem ravi örneği",
        }
    )
    code3, res3 = _http_istek(
        base,
        "/api/kayit/2",
        method="PUT",
        govde={"surum": detay3["surum"], "kayit": mubhem_kayit},
    )
    assert code3 == 200
    son_halka = res3["kayit"]["beklenen_halkalar"][-1]
    assert son_halka["ravi_id"] is None
    assert son_halka["takrib_no"] is None
    assert son_halka["tam_ad"] is None
    assert son_halka["mubhem_mi"] is True

    # Hem jsonschema hem yerleşik basit doğrulayıcı aynı kaydı onaylamalı
    assert dogrula_kayit(res3["kayit"], basit_zorla=False) == []
    assert dogrula_kayit(res3["kayit"], basit_zorla=True) == []

    # Yerleşik basit doğrulayıcı şema dışı alanı reddetmeli
    gecersiz = dict(res3["kayit"])
    gecersiz["uydurma_alan"] = 123
    assert dogrula_kayit(gecersiz, basit_zorla=True) != []
    assert dogrula_kayit(gecersiz, basit_zorla=False) != []
