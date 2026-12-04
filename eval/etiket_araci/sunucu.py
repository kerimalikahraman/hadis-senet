"""Hadis isnad etiketleme yerel HTTP sunucusu (yalnızca Python standart kütüphanesi).

Kullanım:
    .venv/bin/python -m eval.etiket_araci.sunucu \
        --gold eval/gold/isnad_gold_TASLAK.jsonl \
        --db data/processed/hadis.db \
        [--port 8765] [--etiketleyen "Ad"]
"""
from __future__ import annotations

import argparse
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.etiket_araci.depo import (  # noqa: E402
    AltinSetDeposu,
    KayitBulunamadiHatasi,
    SurumCakismasiHatasi,
)
from eval.etiket_araci.dogrulama import DEFAULT_SCHEMA_PATH, DogrulamaHatasi  # noqa: E402
from eval.etiket_araci.veritabani import SaltOkunurVeritabani  # noqa: E402
from hadis_mcp.sigha import SIGHALAR, TAHVIL  # noqa: E402

ARAYUZ_HTML_YOLU = Path(__file__).resolve().parent / "arayuz.html"
BIND_HOST = "127.0.0.1"
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MB


class EtiketSunucusu(ThreadingHTTPServer):
    """Bağlam (depo, salt okunur DB, ayarlar) taşıyan yerel HTTP sunucusu."""

    allow_reuse_address = True

    def __init__(
        self,
        port: int,
        depo: AltinSetDeposu,
        db: SaltOkunurVeritabani,
        *,
        arayuz_html_yolu: Path = ARAYUZ_HTML_YOLU,
    ) -> None:
        self.depo = depo
        self.db = db
        self.arayuz_html_yolu = arayuz_html_yolu
        super().__init__((BIND_HOST, int(port)), EtiketIstekIsleyici)


class EtiketIstekIsleyici(BaseHTTPRequestHandler):
    """REST API ve tek sayfalık HTML arayüz istek işleyicisi."""

    server: EtiketSunucusu  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Test ve terminal çıktısını temiz tut; istenirse alt sınıfta açılabilir
        return

    def _json_gonder(self, durum: int, veri: Any) -> None:
        govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(durum)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(govde)

    def _html_gonder(self, html_metin: str) -> None:
        govde = html_metin.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(govde)

    def _json_oku(self) -> dict[str, Any]:
        uzunluk = int(self.headers.get("Content-Length", "0") or 0)
        if uzunluk <= 0:
            raise ValueError("İstek gövdesi boş")
        if uzunluk > MAX_BODY_BYTES:
            raise ValueError("İstek gövdesi izin verilen sınırı aşıyor")
        ham = self.rfile.read(uzunluk)
        veri = json.loads(ham.decode("utf-8"))
        if not isinstance(veri, dict):
            raise ValueError("JSON gövdesi nesne olmalıdır")
        return veri

    def _kayit_detay_paketi(self, hadith_id: int) -> dict[str, Any]:
        sira_no, surum, kayit = self.server.depo.getir(hadith_id)
        hadis = self.server.db.get_hadith(hadith_id)

        ravi_idler: list[int] = []
        secili_zincir: list[int | None] = []
        for h in kayit.get("beklenen_halkalar", []):
            rid = h.get("ravi_id")
            if isinstance(rid, int) and not isinstance(rid, bool):
                ravi_idler.append(rid)
                secili_zincir.append(rid)
            else:
                secili_zincir.append(None)
            for aid in h.get("aday_ravi_idler") or []:
                if isinstance(aid, int) and not isinstance(aid, bool):
                    ravi_idler.append(aid)

        raviler = self.server.db.get_raviler_toplu(ravi_idler)

        ciftler: list[tuple[int, int]] = []
        for i in range(len(secili_zincir) - 1):
            alt_id = secili_zincir[i]
            ust_id = secili_zincir[i + 1]
            if alt_id is not None and ust_id is not None:
                ciftler.append((alt_id, ust_id))
        komsu_baglantilar = self.server.db.komsu_iliskileri(ciftler)

        return {
            "sira_no": sira_no,
            "surum": surum,
            "kayit": kayit,
            "hadis": hadis,
            "raviler": raviler,
            "komsu_baglantilar": komsu_baglantilar,
        }

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        yol = parsed.path
        sorgu = parse_qs(parsed.query)

        if yol in ("/", "/index.html"):
            if not self.server.arayuz_html_yolu.exists():
                self._json_gonder(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"hata": "Arayüz dosyası bulunamadı"},
                )
                return
            self._html_gonder(self.server.arayuz_html_yolu.read_text(encoding="utf-8"))
            return

        if yol == "/api/meta":
            self._json_gonder(
                HTTPStatus.OK,
                {
                    "sighalar": SIGHALAR,
                    "tahvil": TAHVIL,
                    "durumlar": [
                        "etiketlenmedi",
                        "taslak_inceleniyor",
                        "etiketlendi",
                        "atlandi",
                    ],
                    "varsayilan_etiketleyen": self.server.depo.varsayilan_etiketleyen,
                    "gold_dosya": self.server.depo.gold_path.name,
                    "db_dosya": self.server.db.db_path.name,
                },
            )
            return

        if yol == "/api/kayitlar":
            self._json_gonder(HTTPStatus.OK, self.server.depo.listele())
            return

        if yol.startswith("/api/kayit/"):
            parca = yol[len("/api/kayit/"):].strip("/")
            if not parca.isdigit():
                self._json_gonder(HTTPStatus.BAD_REQUEST, {"hata": "Geçersiz hadith_id"})
                return
            try:
                paket = self._kayit_detay_paketi(int(parca))
            except KayitBulunamadiHatasi as exc:
                self._json_gonder(HTTPStatus.NOT_FOUND, {"hata": str(exc)})
                return
            self._json_gonder(HTTPStatus.OK, paket)
            return

        if yol == "/api/ravi/ara":
            q = (sorgu.get("q") or [""])[0]
            limit_str = (sorgu.get("limit") or ["25"])[0]
            onceki_str = (sorgu.get("onceki_id") or [""])[0]
            sonraki_str = (sorgu.get("sonraki_id") or [""])[0]
            try:
                limit = int(limit_str) if limit_str else 25
            except ValueError:
                limit = 25
            onceki_id = int(onceki_str) if onceki_str.isdigit() else None
            sonraki_id = int(sonraki_str) if sonraki_str.isdigit() else None
            sonuc = self.server.db.ara_ravi(
                q,
                limit=limit,
                onceki_id=onceki_id,
                sonraki_id=sonraki_id,
            )
            self._json_gonder(HTTPStatus.OK, sonuc)
            return

        if yol.startswith("/api/ravi/"):
            parca = yol[len("/api/ravi/"):].strip("/")
            if not parca.isdigit():
                self._json_gonder(HTTPStatus.BAD_REQUEST, {"hata": "Geçersiz ravi_id"})
                return
            detay = self.server.db.get_ravi(int(parca))
            if detay is None:
                self._json_gonder(
                    HTTPStatus.NOT_FOUND,
                    {"bulundu": False, "ravi_id": int(parca), "mesaj": "veri yok"},
                )
                return
            self._json_gonder(HTTPStatus.OK, detay)
            return

        self._json_gonder(HTTPStatus.NOT_FOUND, {"hata": f"Bilinmeyen uç nokta: {yol}"})

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        yol = parsed.path

        if not yol.startswith("/api/kayit/"):
            self._json_gonder(HTTPStatus.NOT_FOUND, {"hata": f"Bilinmeyen uç nokta: {yol}"})
            return

        parca = yol[len("/api/kayit/"):].strip("/")
        if not parca.isdigit():
            self._json_gonder(HTTPStatus.BAD_REQUEST, {"hata": "Geçersiz hadith_id"})
            return

        try:
            govde = self._json_oku()
        except (ValueError, json.JSONDecodeError) as exc:
            self._json_gonder(HTTPStatus.BAD_REQUEST, {"hata": f"Geçersiz JSON: {exc}"})
            return

        if "surum" not in govde or "kayit" not in govde or not isinstance(govde["kayit"], dict):
            self._json_gonder(
                HTTPStatus.BAD_REQUEST,
                {"hata": "İstek gövdesinde 'surum' ve 'kayit' nesnesi bulunmalıdır"},
            )
            return

        hid = int(parca)
        try:
            yeni_surum, kaydedilen, yedek_yolu = self.server.depo.kaydet(
                hid,
                govde["kayit"],
                govde["surum"],
            )
        except KayitBulunamadiHatasi as exc:
            self._json_gonder(HTTPStatus.NOT_FOUND, {"hata": str(exc)})
            return
        except SurumCakismasiHatasi as exc:
            self._json_gonder(
                HTTPStatus.CONFLICT,
                {
                    "hata": str(exc),
                    "kod": "SURUM_CAKISMASI",
                    "beklenen_surum": exc.beklenen,
                    "guncel_surum": exc.guncel,
                },
            )
            return
        except DogrulamaHatasi as exc:
            self._json_gonder(
                HTTPStatus.BAD_REQUEST,
                {
                    "hata": "Şema doğrulaması başarısız; kayıt kaydedilmedi.",
                    "kod": "DOGRULAMA_HATASI",
                    "hatalar": exc.hatalar,
                },
            )
            return

        paket = self._kayit_detay_paketi(hid)
        paket["basarili"] = True
        paket["surum"] = yeni_surum
        paket["kayit"] = kaydedilen
        paket["yedek_dosya"] = yedek_yolu.name
        self._json_gonder(HTTPStatus.OK, paket)


def sunucu_olustur(
    gold_path: str | Path,
    db_path: str | Path,
    *,
    port: int = 8765,
    etiketleyen: str | None = None,
    yedek_dir: str | Path | None = None,
    schema_path: str | Path = DEFAULT_SCHEMA_PATH,
) -> EtiketSunucusu:
    """Testler ve CLI için yapılandırılmış yerel sunucu örneği döndürür."""
    db = SaltOkunurVeritabani(db_path)
    depo = AltinSetDeposu(
        gold_path,
        db,
        yedek_dir=yedek_dir,
        schema_path=schema_path,
        varsayilan_etiketleyen=etiketleyen,
    )
    return EtiketSunucusu(port, depo, db)


def _arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Hadis isnad altın set etiketleme yerel web sunucusu (yalnızca 127.0.0.1)."
    )
    p.add_argument(
        "--gold",
        required=True,
        help="Etiketlenecek JSONL altın set dosyası (ör. eval/gold/isnad_gold_TASLAK.jsonl)",
    )
    p.add_argument(
        "--db",
        required=True,
        help="Salt okunur açılacak SQLite veri tabanı (ör. data/processed/hadis.db)",
    )
    p.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Dinlenecek yerel port (varsayılan: 8765)",
    )
    p.add_argument(
        "--etiketleyen",
        default=None,
        help="Varsayılan uzman adı/kodu (isteğe bağlı)",
    )
    p.add_argument(
        "--yedek-dizini",
        default=None,
        help="Yedeklerin yazılacağı klasör (varsayılan: <gold dizini>/yedek)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _arg_parser().parse_args(argv)
    try:
        sunucu = sunucu_olustur(
            args.gold,
            args.db,
            port=args.port,
            etiketleyen=args.etiketleyen,
            yedek_dir=args.yedek_dizini,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1

    host, port = sunucu.server_address
    print(f"Hadis İsnad Etiketleme Aracı başlatıldı: http://{host}:{port}/")
    print(f"  Altın set : {sunucu.depo.gold_path}")
    print(f"  Veri tabanı (salt okunur): {sunucu.db.db_path}")
    print(f"  Yedek dizini: {sunucu.depo.yedek_dir}")
    if sunucu.depo.varsayilan_etiketleyen:
        print(f"  Etiketleyen: {sunucu.depo.varsayilan_etiketleyen}")
    print("Durdurmak için Ctrl+C tuşlarına basın.")

    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatılıyor...")
    finally:
        sunucu.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
