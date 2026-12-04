"""Altın set JSONL deposu: atomik yazma, zaman damgalı yedek ve kayıt başına sürüm denetimi."""
from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

from eval.etiket_araci.dogrulama import DEFAULT_SCHEMA_PATH, DogrulamaHatasi, dogrula_kayit
from eval.etiket_araci.veritabani import SaltOkunurVeritabani


class SurumCakismasiHatasi(RuntimeError):
    """Aynı kayıt başka bir sekmede güncellendiğinde fırlatılır (HTTP 409)."""

    def __init__(self, hadith_id: int, beklenen: int, guncel: int) -> None:
        self.hadith_id = hadith_id
        self.beklenen = beklenen
        self.guncel = guncel
        super().__init__(
            f"Sürüm çakışması (hadith_id={hadith_id}): kayıt başka bir sekmede güncellenmiş "
            f"(gönderilen sürüm: {beklenen}, güncel sürüm: {guncel}). Lütfen kaydı yenileyin."
        )


class KayitBulunamadiHatasi(KeyError):
    """İstenen hadith_id altın set dosyasında bulunamadı."""


class AltinSetDeposu:
    """JSONL altın set dosyasını bellek içi sürüm haritasıyla güvenle yönetir."""

    def __init__(
        self,
        gold_path: str | Path,
        db: SaltOkunurVeritabani,
        *,
        yedek_dir: str | Path | None = None,
        schema_path: str | Path = DEFAULT_SCHEMA_PATH,
        varsayilan_etiketleyen: str | None = None,
    ) -> None:
        self.gold_path = Path(gold_path).resolve()
        if not self.gold_path.exists():
            raise FileNotFoundError(f"Altın set dosyası bulunamadı: {self.gold_path}")
        self.db = db
        self.yedek_dir = Path(yedek_dir).resolve() if yedek_dir else (self.gold_path.parent / "yedek")
        self.schema_path = Path(schema_path).resolve()
        self.varsayilan_etiketleyen = (varsayilan_etiketleyen or "").strip() or None

        self._lock = threading.RLock()
        self._kayitlar: list[dict[str, Any]] = []
        self._indeks: dict[int, int] = {}
        self._surumler: dict[int, int] = {}
        # Ön-doldurma alanlarını başlangıçtaki hâliyle koruyabilmek için referans haritası
        self._ilk_on_doldurma: dict[int, list[dict[str, Any]]] = {}
        self._yedek_sayac = 0
        self._yukle()

    def _yukle(self) -> None:
        kayitlar: list[dict[str, Any]] = []
        indeks: dict[int, int] = {}
        surumler: dict[int, int] = {}
        ilk_od: dict[int, list[dict[str, Any]]] = {}

        with self.gold_path.open("r", encoding="utf-8") as fh:
            for satir_no, ham in enumerate(fh, 1):
                s = ham.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"JSONL ayrıştırma hatası ({self.gold_path}:{satir_no}): {exc}"
                    ) from exc
                if not isinstance(obj, dict) or "hadith_id" not in obj:
                    raise ValueError(
                        f"Geçersiz JSONL satırı ({self.gold_path}:{satir_no}): 'hadith_id' eksik"
                    )
                hid = int(obj["hadith_id"])
                indeks[hid] = len(kayitlar)
                kayitlar.append(obj)
                surumler[hid] = 1
                ilk_od[hid] = [
                    {
                        "sira": h.get("sira"),
                        "ham_ad": h.get("ham_ad"),
                        "aday_ravi_idler": copy.deepcopy(h.get("aday_ravi_idler")),
                        "on_doldurma_skor": h.get("on_doldurma_skor"),
                    }
                    for h in obj.get("beklenen_halkalar", [])
                    if isinstance(h, dict)
                ]

        self._kayitlar = kayitlar
        self._indeks = indeks
        self._surumler = surumler
        self._ilk_on_doldurma = ilk_od

    def listele(self) -> dict[str, Any]:
        """Liste görünümü için tüm kayıt özetlerini ve durum sayaçlarını döndürür."""
        with self._lock:
            ozet_durumlar = {
                "etiketlenmedi": 0,
                "taslak_inceleniyor": 0,
                "etiketlendi": 0,
                "atlandi": 0,
            }
            satirlar: list[dict[str, Any]] = []
            for idx, k in enumerate(self._kayitlar):
                durum = k.get("durum", "etiketlenmedi")
                ozet_durumlar[durum] = ozet_durumlar.get(durum, 0) + 1
                hid = int(k["hadith_id"])
                isnad = str(k.get("isnad_ham") or "")
                satirlar.append(
                    {
                        "sira_no": idx + 1,
                        "hadith_id": hid,
                        "kitap": k.get("kitap"),
                        "no": k.get("no"),
                        "durum": durum,
                        "tahvil_var_mi": bool(k.get("tahvil_var_mi", False)),
                        "tabaka_grubu": k.get("tabaka_grubu"),
                        "halka_sayisi": len(k.get("beklenen_halkalar", [])),
                        "etiketleyen": k.get("etiketleyen"),
                        "tarih": k.get("tarih"),
                        "not": k.get("not"),
                        "surum": self._surumler[hid],
                        "isnad_ozet": isnad[:120] + ("…" if len(isnad) > 120 else ""),
                    }
                )
            return {
                "toplam": len(self._kayitlar),
                "ozet_durumlar": ozet_durumlar,
                "kayitlar": satirlar,
            }

    def getir(self, hadith_id: int) -> tuple[int, int, dict[str, Any]]:
        """(sira_no (1 tabanlı), surum, kayit_kopyasi) döndürür."""
        with self._lock:
            idx = self._indeks.get(int(hadith_id))
            if idx is None:
                raise KayitBulunamadiHatasi(f"hadith_id={hadith_id} bulunamadı")
            hid = int(hadith_id)
            return idx + 1, self._surumler[hid], copy.deepcopy(self._kayitlar[idx])

    def _yedek_al(self) -> Path:
        self.yedek_dir.mkdir(parents=True, exist_ok=True)
        self._yedek_sayac += 1
        damga = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        yedek_ad = f"{self.gold_path.stem}_{damga}_{self._yedek_sayac:03d}{self.gold_path.suffix}"
        yedek_yolu = self.yedek_dir / yedek_ad
        shutil.copy2(self.gold_path, yedek_yolu)
        return yedek_yolu

    def _atomik_yaz(self, kayitlar: list[dict[str, Any]]) -> None:
        icerik = "\n".join(json.dumps(k, ensure_ascii=False) for k in kayitlar) + "\n"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self.gold_path.parent),
                prefix=f".{self.gold_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = tmp.name
                tmp.write(icerik)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_path, self.gold_path)
            tmp_path = None
        finally:
            if tmp_path is not None and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def _hazirla_kayit(
        self,
        mevcut: dict[str, Any],
        gelen: dict[str, Any],
    ) -> dict[str, Any]:
        """Gelen kaydı hazırlar: ön-doldurma alanlarını korur, takrib_no/tam_ad ekler, tarih/etiketleyen günceller."""
        hazir = copy.deepcopy(gelen)

        # Sabit kimlik alanları bozulmasın
        hazir["hadith_id"] = int(mevcut["hadith_id"])
        if "kitap" not in hazir and "kitap" in mevcut:
            hazir["kitap"] = mevcut["kitap"]
        if "no" not in hazir and "no" in mevcut:
            hazir["no"] = mevcut["no"]
        if "tabaka_grubu" not in hazir and "tabaka_grubu" in mevcut:
            hazir["tabaka_grubu"] = mevcut["tabaka_grubu"]

        durum = hazir.get("durum")
        etiketleyen = hazir.get("etiketleyen")
        if isinstance(etiketleyen, str):
            etiketleyen = etiketleyen.strip() or None
        if etiketleyen is None and durum != "etiketlenmedi" and self.varsayilan_etiketleyen:
            etiketleyen = self.varsayilan_etiketleyen
        hazir["etiketleyen"] = etiketleyen

        # Tarih alanı ISO (YYYY-AA-GG) olarak güncellenir
        if durum == "etiketlenmedi":
            tarih = hazir.get("tarih")
            if isinstance(tarih, str) and not tarih.strip():
                tarih = None
            hazir["tarih"] = tarih
        else:
            hazir["tarih"] = date.today().isoformat()

        if "not" not in hazir:
            hazir["not"] = None
        elif isinstance(hazir["not"], str) and not hazir["not"].strip():
            hazir["not"] = None

        # Halkaları işle: ravi_id -> takrib_no & tam_ad zenginleştirme
        halkalar = hazir.get("beklenen_halkalar")
        if not isinstance(halkalar, list):
            return hazir

        ravi_id_listesi: list[int] = []
        for h in halkalar:
            if isinstance(h, dict):
                rid = h.get("ravi_id")
                if isinstance(rid, int) and not isinstance(rid, bool):
                    ravi_id_listesi.append(rid)

        ravi_haritasi = self.db.get_raviler_toplu(ravi_id_listesi)
        ravi_hatalari: list[str] = []
        hid = int(mevcut["hadith_id"])
        orig_od = self._ilk_on_doldurma.get(hid, [])
        same_len = len(halkalar) == len(orig_od)

        for idx, h in enumerate(halkalar):
            if not isinstance(h, dict):
                continue
            # Ön-doldurma alanlarını koru (model-uzman karşılaştırması için değiştirilmez)
            if idx < len(orig_od):
                orig_h = orig_od[idx]
                eslesti = same_len or (h.get("ham_ad") == orig_h.get("ham_ad"))
                if eslesti:
                    if orig_h.get("aday_ravi_idler") is not None:
                        h["aday_ravi_idler"] = copy.deepcopy(orig_h["aday_ravi_idler"])
                    if orig_h.get("on_doldurma_skor") is not None:
                        h["on_doldurma_skor"] = orig_h["on_doldurma_skor"]

            # Boş metinleri null'a çevir (sîga ve not için)
            if isinstance(h.get("sigha"), str) and not h["sigha"].strip():
                h["sigha"] = None
            if "not" in h and isinstance(h["not"], str) and not h["not"].strip():
                h["not"] = None

            rid = h.get("ravi_id")
            if rid is None:
                h["takrib_no"] = None
                h["tam_ad"] = None
            elif isinstance(rid, int) and not isinstance(rid, bool):
                detay = ravi_haritasi.get(str(rid))
                if detay is None:
                    ravi_hatalari.append(
                        f"beklenen_halkalar[{idx}].ravi_id: {rid} veri tabanında bulunamadı"
                    )
                else:
                    h["takrib_no"] = detay.get("takrib_no")
                    h["tam_ad"] = detay.get("tam_ad")

        if ravi_hatalari:
            raise DogrulamaHatasi(ravi_hatalari)

        return hazir

    def kaydet(
        self,
        hadith_id: int,
        gelen_kayit: dict[str, Any],
        beklenen_surum: int,
    ) -> tuple[int, dict[str, Any], Path]:
        """Kaydı doğrular, yedek alır, atomik yazar ve yeni sürümü döndürür."""
        hid = int(hadith_id)
        with self._lock:
            idx = self._indeks.get(hid)
            if idx is None:
                raise KayitBulunamadiHatasi(f"hadith_id={hid} bulunamadı")

            guncel_surum = self._surumler[hid]
            if not isinstance(beklenen_surum, int) or isinstance(beklenen_surum, bool):
                raise DogrulamaHatasi(["surum: geçerli bir tam sayı olmalıdır"])
            if beklenen_surum != guncel_surum:
                raise SurumCakismasiHatasi(hid, beklenen_surum, guncel_surum)

            mevcut = self._kayitlar[idx]
            hazir = self._hazirla_kayit(mevcut, gelen_kayit)

            hatalar = dogrula_kayit(hazir, schema_path=self.schema_path)
            if hatalar:
                raise DogrulamaHatasi(hatalar)

            yeni_liste = list(self._kayitlar)
            yeni_liste[idx] = hazir

            yedek_yolu = self._yedek_al()
            self._atomik_yaz(yeni_liste)

            self._kayitlar[idx] = hazir
            self._surumler[hid] = guncel_surum + 1
            return self._surumler[hid], copy.deepcopy(hazir), yedek_yolu
