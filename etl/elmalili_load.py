"""Tur 10: Elmalılı Hamdi Yazır, Hak Dini Kur'an Dili — tam tefsir (Türkiye Yazma Eserler Kurumu neşri).

Girdi: data/raw/yek_elmalili/cilt1..6.pdf (ekitap.yek.gov.tr; tenkitli neşir, A. C. Köksal – M. Kaya Özgün).
Lisans: belirsiz — yalnızca yerel kullanım (bkz. data/raw/yek_elmalili/SOURCE.txt).

Ayrıştırma PDF yazı tipi bilgisine dayanır (PyMuPDF):
  - gövde 12 pt (tutulur), meal italik 12 pt (ayrı alana), satır içi Arapça 12 pt (tutulur);
  - "Meâl-i Şerîfi" kalın başlığı bir ayet grubu açar; "X SÛRESİ" kalın 13 pt başlığı bir sure açar;
  - dipnot metni (~8 pt), dipnot işaretleri (~6 pt), sayfa başlığı/numarası (9 pt) ve büyük punto
    ayet blokları (>=13 pt Arapça) atılır. Orijinal baskının sayfa işaretleri ([206]) metinde kalır.
Ayet aralığı: grubun ilk ayeti mealdeki ilk (n); son ayeti aynı suredeki bir sonraki grubun ilk ayetinden
bir eksik ya da surenin son ayeti. Sure başlığı ile ilk meal arasındaki giriş metni ayet_bas = ayet_son = 0
olarak saklanır.

Çalıştırma:
  .venv/bin/python -m etl.elmalili_load data/processed/hadis.db [--raw-dir data/raw/yek_elmalili]
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

from hadis_mcp import db
from hadis_mcp.normalize import normalize_meal

TEFSIR_ID = "elmalili"
KAYNAK = "yek_elmalili"
CILT_SAYISI = 6

_MEAL_BASLIK = re.compile(r"^(?:\[\d+\]\s*)?Meâl-i Şerîfi\s*$")
_SURE_BASLIK = re.compile(r"^(?:\[\d+\]\s*)?(.+?) SÛRESİ\s*$")
_AYET_NO = re.compile(r"\((\d{1,3})\)")
_ARAP = re.compile(r"[؀-ۿﭐ-﻿]")
_BOZUK_ARAP = re.compile(r"[\u00C0-\u017F\u00D7\u00F7]")
_BIDI = re.compile(r"[‎‏‪-‮⁦-⁩﻿]")


@dataclass
class Bolum:
    tur: str                      # 'giris' | 'grup'
    sure_sira: int                # kaçıncı sure başlığı (1..114)
    sure_adi: str
    cilt: int
    sayfa_bas: int
    sayfa_son: int = 0
    meal: list[str] = field(default_factory=list)
    metin: list[str] = field(default_factory=list)
    ilk_ayet: int | None = None


def _govde_mi(span: dict) -> bool:
    return 11.0 <= span["size"] <= 12.6


def _satir_metni(spans: list[dict]) -> str:
    """Span'ları x boşluğuna göre birleştir (dipnot işareti atılmış kelimeleri yapıştırır)."""
    out = ""
    onceki_x1 = None
    for s in spans:
        t = _BIDI.sub("", s["text"])
        if _ARAP.search(t) and _BOZUK_ARAP.search(t):
            # bazı Arapça yazı tiplerinin (çoğunlukla TraditionalNaskh) PDF'teki karakter eşlemesi bozuk:
            # okunamayan ibare yerine işaret konur (gövde metninin ~%2,4'ü)
            t = " [Arapça ibare] "
        elif "Simgeler" in s["font"]:
            # neşrin sembol yazı tipindeki 'A' glifi: açıklanan ibare ile açıklamasını ayıran işaret
            t = t.replace("A", "—")
        if not t:
            continue
        x0, x1 = s["bbox"][0], s["bbox"][2]
        if out and onceki_x1 is not None and x0 - onceki_x1 > 0.8 and not out.endswith(" ") and not t.startswith(" "):
            out += " "
        out += t
        onceki_x1 = x1
    out = re.sub(r"(?:\s*\[Arapça ibare\]\s*)+", " [Arapça ibare] ", out)
    return re.sub(r"\s+", " ", out).strip()


def _paragraflar(satirlar: list[str]) -> str:
    """Satırları paragraf metnine çevir: satır sonu tirelerini birleştir."""
    metin = ""
    for s in satirlar:
        if s == "\n":
            metin = metin.rstrip() + "\n"
            continue
        if not metin or metin.endswith("\n"):
            metin += s
        elif metin.endswith("-") and s[:1].islower():
            metin = metin[:-1] + s
        else:
            metin += " " + s
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", metin)).strip()


def ayristir(raw_dir: Path) -> list[Bolum]:
    import pymupdf  # isteğe bağlı bağımlılık: yalnız bu ETL kullanır

    bolumler: list[Bolum] = []
    sure_sira = 0
    sure_adi = ""
    cur: Bolum | None = None
    for cilt in range(1, CILT_SAYISI + 1):
        doc = pymupdf.open(raw_dir / f"cilt{cilt}.pdf")
        for pno, page in enumerate(doc, start=1):
            for blok in page.get_text("dict")["blocks"]:
                blok_satirlari = []
                for line in blok.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    buyuk = [s for s in spans if s["size"] >= 9.5]  # dipnot işaretleri (~6 pt) hariç
                    kalin = bool(buyuk) and all("Bold" in s["font"] for s in buyuk)
                    duz = _satir_metni(buyuk)
                    # başlıklar: kalın 13 pt "X SÛRESİ" ya da önünde orijinal sayfa işareti olan "[146] X SÛRESİ"
                    # (içindekiler satırları 10.5 pt kalın ve işaretsizdir)
                    sure_bas = _SURE_BASLIK.match(duz) and not _ARAP.search(duz) and (
                        (kalin and 12.5 <= buyuk[0]["size"] <= 14.5) or re.match(r"^\[\d+\]\s", duz))
                    if sure_bas:
                        if cur is not None:
                            cur.sayfa_son = pno
                        sure_sira += 1
                        sure_adi = _SURE_BASLIK.match(duz).group(1).strip()
                        cur = Bolum("giris", sure_sira, sure_adi, cilt, pno)
                        bolumler.append(cur)
                        continue
                    govde = [s for s in spans if _govde_mi(s)]
                    if not govde or cur is None:
                        continue
                    gduz = _satir_metni(govde)
                    if _MEAL_BASLIK.match(gduz) and any("Bold" in s["font"] for s in govde):
                        cur.sayfa_son = pno
                        cur = Bolum("grup", sure_sira, sure_adi, cilt, pno)
                        bolumler.append(cur)
                        continue
                    # meal: grubun başındaki italik satırlar (metin henüz başlamadıysa)
                    italik = sum(len(s["text"]) for s in govde if "It" in s["font"]) >= 0.6 * sum(len(s["text"]) for s in govde)
                    if cur.tur == "grup" and not cur.metin and italik:
                        cur.meal.append(gduz)
                    else:
                        blok_satirlari.append(gduz)
                if blok_satirlari and cur is not None:
                    cur.metin.extend(blok_satirlari)
                    cur.metin.append("\n")
                    cur.sayfa_son = pno
        doc.close()
    for b in bolumler:
        if b.tur == "grup":
            nums = _AYET_NO.findall(" ".join(b.meal))
            b.ilk_ayet = int(nums[0]) if nums else None
    return bolumler


def ayet_araliklari(bolumler: list[Bolum], ayet_sayisi: dict[int, int]) -> tuple[list[dict], list[str]]:
    """Bölümleri (sure, ayet_bas, ayet_son) kayıtlarına çevirir; tutarsızlıkları uyarı olarak döndürür."""
    uyarilar: list[str] = []
    kayitlar: list[dict] = []
    sureye_gore: dict[int, list[Bolum]] = {}
    for b in bolumler:
        sureye_gore.setdefault(b.sure_sira, []).append(b)
    for s, bl in sureye_gore.items():
        if s not in ayet_sayisi:
            uyarilar.append(f"sure sırası {s} ({bl[0].sure_adi}) 114'ü aşıyor")
            continue
        gruplar = [b for b in bl if b.tur == "grup"]
        # ilk ayeti olmayan ya da geriye giden grubu bir öncekine kat
        temiz: list[Bolum] = []
        for g in gruplar:
            if g.ilk_ayet is None or (temiz and g.ilk_ayet <= temiz[-1].ilk_ayet) or g.ilk_ayet > ayet_sayisi[s]:
                if temiz:
                    uyarilar.append(f"{s}: ilk ayeti {g.ilk_ayet} olan grup öncekine katıldı (cilt {g.cilt} s. {g.sayfa_bas})")
                    temiz[-1].metin.extend(["\n", *g.meal, "\n", *g.metin])
                    temiz[-1].meal.extend(g.meal)
                    temiz[-1].sayfa_son = g.sayfa_son
                    continue
                g.ilk_ayet = 1
            temiz.append(g)
        if not temiz:
            uyarilar.append(f"{s} ({bl[0].sure_adi}): hiç ayet grubu yok")
        if temiz and temiz[0].ilk_ayet != 1:
            uyarilar.append(f"{s}: ilk grup {temiz[0].ilk_ayet}. ayetten başlıyor; 1'e genişletildi")
            temiz[0].ilk_ayet = 1
        for b in bl:
            if b.tur == "giris":
                metin = _paragraflar(b.metin)
                if metin:
                    kayitlar.append(_kayit(s, 0, 0, b, "", metin))
        for i, g in enumerate(temiz):
            son = temiz[i + 1].ilk_ayet - 1 if i + 1 < len(temiz) else ayet_sayisi[s]
            kayitlar.append(_kayit(s, g.ilk_ayet, son, g, _paragraflar(g.meal), _paragraflar(g.metin)))
    return kayitlar, uyarilar


def _kayit(s: int, bas: int, son: int, b: Bolum, meal: str, metin: str) -> dict:
    orj = re.findall(r"\[(\d{2,5})\]", meal + " " + metin)
    return {
        "sure": s, "ayet_bas": bas, "ayet_son": son, "meal": meal or None, "metin": metin,
        "cilt": b.cilt, "sayfa_bas": b.sayfa_bas, "sayfa_son": b.sayfa_son or b.sayfa_bas,
        "orijinal_sayfa": f"{orj[0]}-{orj[-1]}" if orj else None,
    }


def load_elmalili(target_db: str | Path, raw_dir: str | Path) -> dict:
    raw = Path(raw_dir)
    bolumler = ayristir(raw)
    conn = db.connect(target_db)
    try:
        db.init_schema(conn)
        ayet_sayisi = dict(conn.execute("SELECT no, ayet_sayisi FROM sure").fetchall())
        if not ayet_sayisi:
            raise RuntimeError("sure tablosu boş: önce etl.quran_load çalıştırın")
        kayitlar, uyarilar = ayet_araliklari(bolumler, ayet_sayisi)
        conn.execute("DELETE FROM tefsir WHERE tefsir_id = ?", (TEFSIR_ID,))
        conn.execute("DELETE FROM tefsir_kaynak WHERE tefsir_id = ?", (TEFSIR_ID,))
        conn.execute(
            "INSERT INTO tefsir_kaynak (tefsir_id, ad, muellif, nesir, dil, kaynak, lisans) VALUES (?,?,?,?,?,?,?)",
            (TEFSIR_ID, "Hak Dini Kur'an Dili", "Elmalılı Muhammed Hamdi Yazır (ö. 1942)",
             "Türkiye Yazma Eserler Kurumu, 2021-2023, tenkitli neşir: A. C. Köksal – M. Kaya Özgün, 6 cilt, "
             "ISBN 978-975-17-4868-3", "tr", KAYNAK, "belirsiz — yalnızca yerel kullanım"),
        )
        conn.executemany(
            "INSERT INTO tefsir (tefsir_id, sure, ayet_bas, ayet_son, meal, metin, metin_norm, cilt, sayfa_bas, "
            "sayfa_son, orijinal_sayfa) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(TEFSIR_ID, k["sure"], k["ayet_bas"], k["ayet_son"], k["meal"], k["metin"],
              normalize_meal(k["metin"]), k["cilt"], k["sayfa_bas"], k["sayfa_son"], k["orijinal_sayfa"])
             for k in kayitlar],
        )
        conn.commit()
        conn.execute("INSERT INTO tefsir_fts(tefsir_fts) VALUES('rebuild')")
        conn.commit()
        kapsanan = conn.execute(
            "SELECT COUNT(*) FROM ayet a WHERE EXISTS (SELECT 1 FROM tefsir t WHERE t.tefsir_id = ? AND "
            "t.sure = a.sure AND a.ayet BETWEEN t.ayet_bas AND t.ayet_son)", (TEFSIR_ID,)).fetchone()[0]
    finally:
        conn.close()
    return {
        "sure_basligi": max((b.sure_sira for b in bolumler), default=0),
        "kayit": len(kayitlar),
        "grup": sum(1 for k in kayitlar if k["ayet_bas"] > 0),
        "giris": sum(1 for k in kayitlar if k["ayet_bas"] == 0),
        "kapsanan_ayet": kapsanan,
        "karakter": sum(len(k["metin"]) for k in kayitlar),
        "uyarilar": uyarilar,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("target_db")
    ap.add_argument("--raw-dir", default=str(db.ROOT / "data" / "raw" / "yek_elmalili"))
    args = ap.parse_args()
    out = load_elmalili(args.target_db, args.raw_dir)
    for u in out.pop("uyarilar"):
        print("UYARI:", u)
    print(out)


if __name__ == "__main__":
    main()
