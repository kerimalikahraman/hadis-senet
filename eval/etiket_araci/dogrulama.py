"""eval/schemas/isnad_gold.schema.json tabanlı kayıt doğrulayıcı.

Önemli:
- `eval/schemas/isnad_gold.schema.json` dosyası doğrudan okunur, değiştirilmez.
- Etiket kurtarılabilirliği için her halkaya eklenen `takrib_no` ve `tam_ad`
  alanları şemanın bellek içi kopyasına isteğe bağlı alan olarak eklenir
  (öneri NOTES-etiket-araci.md içinde belgelenmiştir).
- `jsonschema` kuruluysa kullanılır; kurulu değilse (veya `basit_zorla=True`
  ise) standart kütüphaneli yerleşik doğrulayıcı çalışır.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_SCHEMA_PATH = ROOT / "eval" / "schemas" / "isnad_gold.schema.json"

try:
    import jsonschema  # type: ignore
except ImportError:  # pragma: no cover - kurulu olmayan ortamlar için
    jsonschema = None

# Şemaya önerilen ek halka alanları (ravi_id değişse bile etiketi kurtarmak için)
ONERILEN_HALKA_ALANLARI: dict[str, dict[str, Any]] = {
    "takrib_no": {
        "type": ["integer", "string", "null"],
        "description": "narrator.dis_kimlik içindeki Takrîb madde numarası; yoksa null",
    },
    "tam_ad": {
        "type": ["string", "null"],
        "description": "Seçilen ravinin veri tabanındaki tam_ad değeri; ravi_id null ise null",
    },
}


class DogrulamaHatasi(ValueError):
    """Şema veya alan doğrulama hatası."""

    def __init__(self, hatalar: list[str]) -> None:
        self.hatalar = hatalar
        super().__init__("; ".join(hatalar))


def sema_yukle(schema_path: str | Path = DEFAULT_SCHEMA_PATH) -> dict[str, Any]:
    """`isnad_gold.schema.json` şemasını okur ve bellek içi genişletilmiş kopyasını döndürür."""
    path = Path(schema_path)
    if not path.exists():
        raise FileNotFoundError(f"Şema dosyası bulunamadı: {path}")
    ham_sema = json.loads(path.read_text(encoding="utf-8"))
    genis = copy.deepcopy(ham_sema)
    halka_props = (
        genis.get("properties", {})
        .get("beklenen_halkalar", {})
        .get("items", {})
        .get("properties")
    )
    if isinstance(halka_props, dict):
        for alan, tanim in ONERILEN_HALKA_ALANLARI.items():
            halka_props.setdefault(alan, copy.deepcopy(tanim))
    return genis


def _tip_uygun_mu(deger: Any, tip: str) -> bool:
    if tip == "null":
        return deger is None
    if tip == "boolean":
        return isinstance(deger, bool)
    if tip == "integer":
        return isinstance(deger, int) and not isinstance(deger, bool)
    if tip == "number":
        return isinstance(deger, (int, float)) and not isinstance(deger, bool)
    if tip == "string":
        return isinstance(deger, str)
    if tip == "array":
        return isinstance(deger, list)
    if tip == "object":
        return isinstance(deger, dict)
    return True


def _basit_dogrula_dugum(deger: Any, sema: dict[str, Any], yol: str, hatalar: list[str]) -> None:
    if "type" in sema:
        tipler = sema["type"] if isinstance(sema["type"], list) else [sema["type"]]
        if not any(_tip_uygun_mu(deger, t) for t in tipler):
            hatalar.append(
                f"{yol}: geçersiz tür (beklenen: {' | '.join(tipler)}, gelen: {type(deger).__name__})"
            )
            return

    if deger is None:
        return

    if "enum" in sema and deger not in sema["enum"]:
        hatalar.append(f"{yol}: izin verilmeyen değer {deger!r} (izin verilenler: {sema['enum']})")

    if isinstance(deger, str):
        if "minLength" in sema and len(deger) < sema["minLength"]:
            hatalar.append(f"{yol}: metin en az {sema['minLength']} karakter olmalıdır")
        if "pattern" in sema and not re.search(sema["pattern"], deger):
            hatalar.append(f"{yol}: biçim uyumsuz (beklenen kalıp: {sema['pattern']})")

    if isinstance(deger, (int, float)) and not isinstance(deger, bool):
        if "minimum" in sema and deger < sema["minimum"]:
            hatalar.append(f"{yol}: değer en az {sema['minimum']} olmalıdır (gelen: {deger})")
        if "maximum" in sema and deger > sema["maximum"]:
            hatalar.append(f"{yol}: değer en fazla {sema['maximum']} olmalıdır (gelen: {deger})")

    if isinstance(deger, list) and "items" in sema and isinstance(sema["items"], dict):
        for idx, oge in enumerate(deger):
            _basit_dogrula_dugum(oge, sema["items"], f"{yol}[{idx}]", hatalar)

    if isinstance(deger, dict):
        for zorunlu in sema.get("required", []):
            if zorunlu not in deger:
                hatalar.append(f"{yol}: zorunlu alan eksik: '{zorunlu}'")
        props = sema.get("properties", {})
        additional = sema.get("additionalProperties", True)
        for anahtar, alt_deger in deger.items():
            alt_yol = f"{yol}.{anahtar}" if yol else anahtar
            if anahtar in props:
                _basit_dogrula_dugum(alt_deger, props[anahtar], alt_yol, hatalar)
            elif additional is False:
                hatalar.append(f"{yol}: şemada tanımlı olmayan alan: '{anahtar}'")


def basit_dogrula(kayit: dict[str, Any], sema: dict[str, Any]) -> list[str]:
    """Harici kütüphane gerektirmeyen JSON Schema (Draft 2020-12 alt kümesi) doğrulayıcısı."""
    hatalar: list[str] = []
    _basit_dogrula_dugum(kayit, sema, "kayit", hatalar)
    return hatalar


def _alan_kurallari_dogrula(kayit: dict[str, Any]) -> list[str]:
    """Şemaya ek tutarlılık kontrolleri (sıra bütünlüğü vb.)."""
    hatalar: list[str] = []
    halkalar = kayit.get("beklenen_halkalar")
    if isinstance(halkalar, list) and halkalar:
        siralar = [h.get("sira") for h in halkalar if isinstance(h, dict)]
        beklenen = list(range(len(halkalar)))
        if siralar != beklenen:
            hatalar.append(
                f"beklenen_halkalar: 'sira' değerleri 0'dan başlayarak ardışık olmalıdır (gelen: {siralar})"
            )
    if kayit.get("durum") == "etiketlendi":
        if not kayit.get("etiketleyen"):
            hatalar.append("durum 'etiketlendi' iken 'etiketleyen' alanı boş olamaz")
        if not kayit.get("tarih"):
            hatalar.append("durum 'etiketlendi' iken 'tarih' alanı (YYYY-AA-GG) zorunludur")
    return hatalar


def dogrula_kayit(
    kayit: dict[str, Any],
    *,
    schema_path: str | Path = DEFAULT_SCHEMA_PATH,
    basit_zorla: bool = False,
) -> list[str]:
    """Kaydı şemaya ve tutarlılık kurallarına göre doğrular; hata listesi döndürür."""
    sema = sema_yukle(schema_path)
    hatalar: list[str] = []

    if jsonschema is not None and not basit_zorla:
        validator_cls = jsonschema.validators.validator_for(sema)
        validator = validator_cls(sema)
        for err in sorted(validator.iter_errors(kayit), key=lambda e: list(e.path)):
            yol = ".".join(str(p) for p in err.path) or "kayit"
            hatalar.append(f"{yol}: {err.message}")
    else:
        hatalar.extend(basit_dogrula(kayit, sema))

    if not hatalar:
        hatalar.extend(_alan_kurallari_dogrula(kayit))

    return hatalar
