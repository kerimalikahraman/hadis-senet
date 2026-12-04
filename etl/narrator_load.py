"""Ravi verilerini (Takrîbü't-Tehzîb + Kaggle Hadith Narrators) SQLite veri tabanına yükler.

Tablolar:
  - narrator
  - narrator_alias (ad_norm = hadis_mcp.normalize.normalize_name)
  - grading (munekkid='ابن حجر', kaynak='takrib')
  - teacher_student (Kaggle hoca/talebe ilişkileri, ravi_id'ye çevrilmiş)

Kalıcı kimlik ve elle inceleme dosyaları:
  - data/processed/ravi_id_map.csv
  - data/processed/manual_review_derece.csv
  - data/processed/manual_review_ravi.csv
  - data/processed/manual_review_tarih.csv
  - data/processed/manual_review_ravi_id.csv
  - data/processed/manual_review_rumuz.csv

Kullanım:
  .venv/bin/python -m etl.narrator_load [hedef_db]
  .venv/bin/python -m etl.narrator_load --export-map data/processed/hadis.db [ravi_id_map.csv]
  Varsayılan hedef_db: data/processed/narrators_only.db
"""
from __future__ import annotations

import collections
import csv
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from etl.narrator_match import (
    DEFAULT_KAGGLE_PATH,
    DEFAULT_MANUAL_REVIEW_RAVI,
    _father_key,
    _first_name_key,
    load_kaggle_rawis,
    match_narrators,
    write_manual_review_csv,
)
from etl.takrib_parse import DEFAULT_TAKRIB_PATH, _apply_century_rule, parse_takrib_file
from hadis_mcp import db
from hadis_mcp.derece import lafz_to_kod
from hadis_mcp.normalize import normalize, normalize_name

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NARRATORS_DB = ROOT / "data" / "processed" / "narrators_only.db"
DEFAULT_RAVI_ID_MAP = ROOT / "data" / "processed" / "ravi_id_map.csv"
DEFAULT_MANUAL_REVIEW_DERECE = ROOT / "data" / "processed" / "manual_review_derece.csv"
DEFAULT_MANUAL_REVIEW_TARIH = ROOT / "data" / "processed" / "manual_review_tarih.csv"
DEFAULT_MANUAL_REVIEW_RAVI_ID = ROOT / "data" / "processed" / "manual_review_ravi_id.csv"
DEFAULT_MANUAL_REVIEW_RUMUZ = ROOT / "data" / "processed" / "manual_review_rumuz.csv"

# Kaynak nüsha farkı şüphesi olan Takrîb maddeleri (madde_no → gerekçe). Veri DEĞİŞTİRİLMEZ;
# kayıt yalnızca manual_review_rumuz.csv'ye düşer. Kanıt metinden ve veri tabanından gelir:
# 7456 الوليد بن مسلم: OpenITI JK000121 metninde rumuz yalnızca "4"; tur 3 hadis.db'de bu ravi
# Buhârî isnadlarında 36, Müslim isnadlarında 47 halkada eşleşiyor. Matbu nüshayla karşılaştırılmalı.
_KAYNAK_NUSHA_FARKI: dict[int, str] = {
    7456: "kaynak_nusha_farki_matbu_nushayla_karsilastirilmali (JK000121, ShamAY0034607, Shamela0008609: '4'; Shia003326Vols #7483: 'ع' + dipnot, dipnot metni yok; isnad_link: buhari 36, muslim 47)",
}

# Tabakaya göre makul hicrî vefat yılı aralıkları (yüzyıl düşmesi / Kaggle yer tutucu tespiti için)
EXPECTED_TABAKA_VEFAT_RANGE: dict[int, tuple[int, int]] = {
    # Tabaka 1 (sahâbe): hicretten önce vefat edenler negatif hicrî yılla gelir (Kaggle 'BH'),
    # davetin başlangıcı hicretten ~13 yıl öncedir.
    1: (-13, 115),
    2: (20, 125),
    3: (55, 150),
    4: (70, 165),
    5: (90, 180),
    6: (100, 190),
    7: (120, 210),
    8: (140, 225),
    9: (150, 250),
    10: (180, 280),
    11: (200, 310),
    12: (230, 380),
}


def generate_aliases(
    *,
    tam_ad: str | None = None,
    kunye: str | None = None,
    nisbe: str | None = None,
    lakap: str | None = None,
    extra_variants: list[str] | None = None,
    kaynak: str = "openiti_takrib",
) -> list[tuple[str, str, str]]:
    """Bir ravi için (ad_varyanti, ad_norm, kaynak) listesi üretir (ad_norm tekil)."""
    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []

    def _add(variant: str | None, src: str = kaynak) -> None:
        if not variant:
            return
        v = variant.strip()
        if not v:
            return
        norm = normalize_name(v)
        if not norm or norm in seen:
            return
        seen.add(norm)
        out.append((v, norm, src))

    _add(tam_ad, kaynak)
    if extra_variants:
        for ev in extra_variants:
            _add(ev, "hadith_narrators")

    if kunye:
        _add(kunye, kaynak)
    if lakap:
        _add(lakap, kaynak)

    # Kısa neseb biçimleri (isnadda sık kullanılan ad+baba, ad+baba+dede, ad+baba+nisbe, ابن <baba>)
    if tam_ad:
        raw_toks = tam_ad.split()
        norm_toks = normalize_name(tam_ad).split()
        if len(raw_toks) >= 3:
            # İlk 3 ve ilk 5 kelimeyi bağlaç (بن/بنت/عبد/أبو) ile bitmeyecek şekilde kes
            for cut in (3, 4, 5):
                if len(raw_toks) > cut:
                    cand_toks = raw_toks[:cut]
                    if cand_toks[-1] not in ("بن", "ابن", "بنت", "عبد", "أبو", "أبي", "أم"):
                        _add(" ".join(cand_toks), kaynak)

        fk = _first_name_key(norm_toks)
        fat = _father_key(norm_toks)
        sep = "بنت" if "بنت" in norm_toks[:4] else "بن"
        if fk and fat:
            short_ff = f"{fk} {sep} {fat}"
            _add(short_ff, kaynak)
            if sep == "بن" and fat not in ("ابي", "ابو", "عبد"):
                _add(f"ابن {fat}", kaynak)
                _add(f"بن {fat}", kaynak)
            if nisbe:
                for nt in nisbe.split():
                    _add(f"{short_ff} {nt}", kaynak)

    if nisbe:
        nisbe_toks = nisbe.split()
        if kunye and nisbe_toks:
            _add(f"{kunye} {nisbe_toks[0]}", kaynak)
        for nt in nisbe_toks:
            _add(nt, kaynak)

    return out


def export_ravi_id_map_from_db(
    source_db: str | Path,
    map_path: str | Path = DEFAULT_RAVI_ID_MAP,
) -> int:
    """Mevcut SQLite veri tabanından (salt okunur) kalıcı ravi_id_map.csv üretir."""
    src = Path(source_db).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Kaynak veri tabanı bulunamadı: {src}")

    conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT ravi_id, tam_ad, dis_kimlik FROM narrator ORDER BY ravi_id"
        ).fetchall()
    finally:
        conn.close()

    out_rows: list[dict[str, Any]] = []
    for r in rows:
        dk = json.loads(r["dis_kimlik"]) if r["dis_kimlik"] else {}
        tno = dk.get("takrib_no")
        kid = dk.get("kaggle_id")
        out_rows.append(
            {
                "ravi_id": int(r["ravi_id"]),
                "takrib_no": "" if tno is None else int(tno),
                "kaggle_id": "" if kid is None else int(kid),
                "tam_ad_norm": normalize_name(r["tam_ad"] or ""),
            }
        )

    save_ravi_id_map(out_rows, map_path)
    return len(out_rows)


def load_ravi_id_map(map_path: str | Path) -> list[dict[str, Any]]:
    """Kalıcı ravi_id_map.csv dosyasını okur; yoksa boş liste döndürür."""
    p = Path(map_path)
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    with p.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            rid = int(row["ravi_id"])
            tno_raw = (row.get("takrib_no") or "").strip()
            kid_raw = (row.get("kaggle_id") or "").strip()
            out.append(
                {
                    "ravi_id": rid,
                    "takrib_no": int(tno_raw) if tno_raw else None,
                    "kaggle_id": int(kid_raw) if kid_raw else None,
                    "tam_ad_norm": (row.get("tam_ad_norm") or "").strip(),
                }
            )
    return out


def save_ravi_id_map(rows: list[dict[str, Any]], map_path: str | Path) -> None:
    """Kalıcı ravi_id_map.csv dosyasını ravi_id sırasıyla yazar."""
    p = Path(map_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ravi_id", "takrib_no", "kaggle_id", "tam_ad_norm"]
    sorted_rows = sorted(rows, key=lambda r: int(r["ravi_id"]))
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in sorted_rows:
            w.writerow(
                {
                    "ravi_id": int(r["ravi_id"]),
                    "takrib_no": "" if r.get("takrib_no") in (None, "") else int(r["takrib_no"]),
                    "kaggle_id": "" if r.get("kaggle_id") in (None, "") else int(r["kaggle_id"]),
                    "tam_ad_norm": r.get("tam_ad_norm") or "",
                }
            )


def write_manual_review_derece(
    takrib_entries: list[dict[str, Any]],
    path: str | Path = DEFAULT_MANUAL_REVIEW_DERECE,
) -> int:
    """Kod atanamayan Takrîb lafızlarını CSV'ye yazar; benzersiz lafız sayısını döndürür."""
    unmapped = collections.Counter()
    example_no: dict[str, Any] = {}
    for e in takrib_entries:
        lafz = e.get("lafz")
        if not lafz:
            continue
        if lafz_to_kod(lafz) is None:
            unmapped[lafz] += 1
            example_no.setdefault(lafz, e.get("madde_no"))

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["lafz", "sayi", "ornek_madde_no", "not"])
        for lafz, cnt in unmapped.most_common():
            w.writerow([lafz, cnt, example_no[lafz], "kod_atanamadi_elle_inceleme"])
    return len(unmapped)


def write_manual_review_tarih(
    rows: list[dict[str, Any]],
    path: str | Path = DEFAULT_MANUAL_REVIEW_TARIH,
) -> int:
    """Tarih çelişkileri ve yüzyılı belirsiz kayıtları manual_review_tarih.csv'ye yazar."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ravi_id", "takrib_no", "takrib_ifadesi", "kaggle_degeri", "secilen", "gerekce"]
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return len(rows)


def write_manual_review_ravi_id(
    rows: list[dict[str, Any]],
    path: str | Path = DEFAULT_MANUAL_REVIEW_RAVI_ID,
) -> int:
    """Mevcut ravi_id haritasıyla çelişen birleşme/bölünme önerilerini yazar."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "islem",
        "eski_ravi_id",
        "eski_takrib_no",
        "eski_kaggle_id",
        "yeni_takrib_no",
        "yeni_kaggle_id",
        "eski_ad",
        "yeni_ad",
        "gerekce",
    ]
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return len(rows)


def write_manual_review_rumuz(
    rows: list[dict[str, Any]],
    path: str | Path = DEFAULT_MANUAL_REVIEW_RUMUZ,
) -> int:
    """Boş veya şüpheli rumuzlu Takrîb kayıtlarını manual_review_rumuz.csv'ye yazar."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ravi_id", "takrib_no", "tam_ad", "takrib_rumuz", "kaggle_rumuz", "gerekce"]
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return len(rows)


def _apply_ravi_id_map(
    kaggle_rows: list[dict[str, Any]],
    takrib_entries: list[dict[str, Any]],
    match_res: dict[str, Any],
    existing_map: list[dict[str, Any]],
) -> tuple[
    list[tuple[int, int, int, float, str]],
    list[tuple[int, int]],
    list[tuple[int, int]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Kalıcı ravi_id haritasını uygular.

    Döndürür:
      - matched_with_rid: [(ravi_id, ki, ti, skor, gerekce), ...]
      - takrib_only_with_rid: [(ravi_id, ti), ...]
      - kaggle_only_with_rid: [(ravi_id, ki), ...]
      - updated_map_rows: güncel ravi_id_map satırları
      - review_ravi_id_rows: sessizce değiştirilmeyen birleşme/bölünme önerileri
    """
    if not existing_map:
        matched_out: list[tuple[int, int, int, float, str]] = []
        takrib_only: list[tuple[int, int]] = []
        kaggle_only: list[tuple[int, int]] = []
        map_rows: list[dict[str, Any]] = []
        matched_k = set()
        matched_t = set()
        next_rid = 1

        for ki, ti, sc, reason in match_res["matched"]:
            rid = next_rid
            next_rid += 1
            matched_k.add(ki)
            matched_t.add(ti)
            matched_out.append((rid, ki, ti, sc, reason))
            t = takrib_entries[ti]
            k = kaggle_rows[ki]
            tam_ad = t["tam_ad"] or k["ar_name"] or k["raw_name"]
            map_rows.append(
                {
                    "ravi_id": rid,
                    "takrib_no": t["madde_no"],
                    "kaggle_id": k["scholar_indx"],
                    "tam_ad_norm": normalize_name(tam_ad),
                }
            )
        for ti, t in enumerate(takrib_entries):
            if ti in matched_t:
                continue
            rid = next_rid
            next_rid += 1
            takrib_only.append((rid, ti))
            tam_ad = t["tam_ad"] or f"تقريب #{t['madde_no']}"
            map_rows.append(
                {
                    "ravi_id": rid,
                    "takrib_no": t["madde_no"],
                    "kaggle_id": None,
                    "tam_ad_norm": normalize_name(tam_ad),
                }
            )
        for ki, k in enumerate(kaggle_rows):
            if ki in matched_k:
                continue
            rid = next_rid
            next_rid += 1
            kaggle_only.append((rid, ki))
            tam_ad = k["ar_name"] or k["raw_name"]
            map_rows.append(
                {
                    "ravi_id": rid,
                    "takrib_no": None,
                    "kaggle_id": k["scholar_indx"],
                    "tam_ad_norm": normalize_name(tam_ad),
                }
            )
        return matched_out, takrib_only, kaggle_only, map_rows, []

    # Mevcut harita indeksleri
    k_idx_by_kid: dict[int, int] = {k["scholar_indx"]: ki for ki, k in enumerate(kaggle_rows)}
    t_idxs_by_tno: dict[int, list[int]] = collections.defaultdict(list)
    for ti, t in enumerate(takrib_entries):
        if t["madde_no"] is not None:
            t_idxs_by_tno[t["madde_no"]].append(ti)

    # Yeni match_narrators önerilerini indeksle (karşılaştırma ve skor almak için)
    proposed_by_k: dict[int, tuple[int, float, str]] = {}
    proposed_by_t: dict[int, tuple[int, float, str]] = {}
    for ki, ti, sc, reason in match_res["matched"]:
        proposed_by_k[ki] = (ti, sc, reason)
        proposed_by_t[ti] = (ki, sc, reason)

    def _pick_takrib_index(tno: int, tam_ad_norm: str, used_ti: set[int]) -> int | None:
        cands = [ti for ti in t_idxs_by_tno.get(tno, []) if ti not in used_ti]
        if not cands:
            return None
        if len(cands) == 1:
            return cands[0]
        # Mükerrer madde_no (JK000121'de 4 adet: 622, 2518, 4391, 6508) için ad eşleşmesi
        for ti in cands:
            if normalize_name(takrib_entries[ti]["tam_ad"]) == tam_ad_norm:
                return ti
        # Önek benzerliği yedek
        for ti in cands:
            tn = normalize_name(takrib_entries[ti]["tam_ad"])
            if tn and tam_ad_norm and (tn.startswith(tam_ad_norm[:12]) or tam_ad_norm.startswith(tn[:12])):
                return ti
        return cands[0]

    used_k: set[int] = set()
    used_t: set[int] = set()
    matched_out = []
    takrib_only = []
    kaggle_only = []
    review_ravi_id: list[dict[str, Any]] = []
    updated_map: list[dict[str, Any]] = list(existing_map)
    next_rid = max(r["ravi_id"] for r in existing_map) + 1

    # 1) Mevcut haritadaki tüm kayıtları ravi_id'lerini koruyarak bağla
    # Önce çiftleri (takrib_no + kaggle_id) bağla ki mükerrer takrib_no'da eşli olan önce yerleşsin
    ordered_existing = sorted(
        existing_map,
        key=lambda r: (0 if (r["takrib_no"] is not None and r["kaggle_id"] is not None) else 1, r["ravi_id"]),
    )
    for mrow in ordered_existing:
        rid = mrow["ravi_id"]
        tno = mrow["takrib_no"]
        kid = mrow["kaggle_id"]
        tam_norm = mrow["tam_ad_norm"]

        ti = _pick_takrib_index(tno, tam_norm, used_t) if tno is not None else None
        ki = k_idx_by_kid.get(kid) if (kid is not None and k_idx_by_kid.get(kid) not in used_k) else None

        if tno is not None and kid is not None:
            if ti is not None and ki is not None:
                used_t.add(ti)
                used_k.add(ki)
                prop = proposed_by_k.get(ki)
                if prop is not None and prop[0] == ti:
                    sc, reason = prop[1], prop[2]
                else:
                    sc, reason = 100.0, "ravi_id_map_korundu"
                    prop_t_new = takrib_entries[prop[0]]["madde_no"] if prop is not None else ""
                    prop_k_for_t = proposed_by_t.get(ti)
                    prop_k_new = kaggle_rows[prop_k_for_t[0]]["scholar_indx"] if prop_k_for_t is not None else ""
                    review_ravi_id.append(
                        {
                            "islem": "eslesme_degisikligi_engellendi",
                            "eski_ravi_id": rid,
                            "eski_takrib_no": tno,
                            "eski_kaggle_id": kid,
                            "yeni_takrib_no": prop_t_new,
                            "yeni_kaggle_id": prop_k_new,
                            "eski_ad": takrib_entries[ti]["tam_ad"],
                            "yeni_ad": takrib_entries[prop[0]]["tam_ad"] if prop is not None else "",
                            "gerekce": "yeni_eslestirme_mevcut_ravi_id_ciftini_boluyor_veya_degistiriyor",
                        }
                    )
                matched_out.append((rid, ki, ti, sc, reason))
            elif ti is not None:
                used_t.add(ti)
                takrib_only.append((rid, ti))
            elif ki is not None:
                used_k.add(ki)
                kaggle_only.append((rid, ki))
        elif tno is not None:
            if ti is not None:
                used_t.add(ti)
                takrib_only.append((rid, ti))
                if ti in proposed_by_t:
                    prop_ki, prop_sc, prop_reason = proposed_by_t[ti]
                    review_ravi_id.append(
                        {
                            "islem": "birlesme_onerisi_engellendi",
                            "eski_ravi_id": rid,
                            "eski_takrib_no": tno,
                            "eski_kaggle_id": "",
                            "yeni_takrib_no": tno,
                            "yeni_kaggle_id": kaggle_rows[prop_ki]["scholar_indx"],
                            "eski_ad": takrib_entries[ti]["tam_ad"],
                            "yeni_ad": kaggle_rows[prop_ki]["ar_name"] or kaggle_rows[prop_ki]["raw_name"],
                            "gerekce": f"skor={prop_sc:.1f}; {prop_reason}",
                        }
                    )
        elif kid is not None:
            if ki is not None:
                used_k.add(ki)
                kaggle_only.append((rid, ki))
                if ki in proposed_by_k:
                    prop_ti, prop_sc, prop_reason = proposed_by_k[ki]
                    review_ravi_id.append(
                        {
                            "islem": "birlesme_onerisi_engellendi",
                            "eski_ravi_id": rid,
                            "eski_takrib_no": "",
                            "eski_kaggle_id": kid,
                            "yeni_takrib_no": takrib_entries[prop_ti]["madde_no"],
                            "yeni_kaggle_id": kid,
                            "eski_ad": kaggle_rows[ki]["ar_name"] or kaggle_rows[ki]["raw_name"],
                            "yeni_ad": takrib_entries[prop_ti]["tam_ad"],
                            "gerekce": f"skor={prop_sc:.1f}; {prop_reason}",
                        }
                    )

    # 2) Haritada bulunmayan yeni kayıtlar max+1'den numara alır
    for ki, ti, sc, reason in match_res["matched"]:
        if ki in used_k or ti in used_t:
            continue
        rid = next_rid
        next_rid += 1
        used_k.add(ki)
        used_t.add(ti)
        matched_out.append((rid, ki, ti, sc, reason))
        t = takrib_entries[ti]
        k = kaggle_rows[ki]
        tam_ad = t["tam_ad"] or k["ar_name"] or k["raw_name"]
        updated_map.append(
            {
                "ravi_id": rid,
                "takrib_no": t["madde_no"],
                "kaggle_id": k["scholar_indx"],
                "tam_ad_norm": normalize_name(tam_ad),
            }
        )

    for ti, t in enumerate(takrib_entries):
        if ti in used_t:
            continue
        rid = next_rid
        next_rid += 1
        used_t.add(ti)
        takrib_only.append((rid, ti))
        tam_ad = t["tam_ad"] or f"تقريب #{t['madde_no']}"
        updated_map.append(
            {
                "ravi_id": rid,
                "takrib_no": t["madde_no"],
                "kaggle_id": None,
                "tam_ad_norm": normalize_name(tam_ad),
            }
        )

    for ki, k in enumerate(kaggle_rows):
        if ki in used_k:
            continue
        rid = next_rid
        next_rid += 1
        used_k.add(ki)
        kaggle_only.append((rid, ki))
        tam_ad = k["ar_name"] or k["raw_name"]
        updated_map.append(
            {
                "ravi_id": rid,
                "takrib_no": None,
                "kaggle_id": k["scholar_indx"],
                "tam_ad_norm": normalize_name(tam_ad),
            }
        )

    return matched_out, takrib_only, kaggle_only, updated_map, review_ravi_id


def _is_in_tabaka_range(vefat: int, tabaka: int | None) -> bool:
    if tabaka is None or tabaka not in EXPECTED_TABAKA_VEFAT_RANGE:
        return True
    if vefat == 0:  # Kaggle yer tutucu
        return False
    lo, hi = EXPECTED_TABAKA_VEFAT_RANGE[tabaka]
    return lo <= vefat <= hi


def _resolve_vefat_with_review(
    *,
    rid: int,
    t: dict[str, Any],
    k: dict[str, Any] | None,
    tabaka: int | None,
    tarih_reviews: list[dict[str, Any]],
) -> int | None:
    """Takrîb ve Kaggle vefat yıllarını kurallara göre birleştirir ve çelişkileri kaydeder.

    Kurallar:
    - Takrîb metninde açık vefat varsa Takrîb esas alınır; Kaggle ile çelişirse
      manual_review_tarih.csv'ye yazılır.
    - Takrîb'de yıl (<100) var ancak Takrîb tabakası yoksa, eşli Kaggle tabakası
      ile Takrîb mukaddimesi yüzyıl kuralı uygulanır; tabaka hiç yoksa NULL bırakılır
      ve manual_review_tarih.csv'ye yazılır.
    - Takrîb'de vefat yoksa ve Kaggle'da varsa: tabaka aralığıyla açıkça uyumsuz
      (ör. Kaggle yer tutucu 100 veya 100 yıl hatalı) değerler NULL bırakılır ve
      manual_review_tarih.csv'ye yazılır.
    """
    tno = t.get("madde_no")
    t_ifade = t.get("vefat_ifade") or ""
    k_vef = k.get("vefat") if k else None

    t_vef = t.get("vefat")
    if t_vef is None and t.get("vefat_ham") is not None:
        if tabaka is not None:
            t_vef = _apply_century_rule(
                t["vefat_ham"],
                tabaka,
                normalize(t_ifade),
                normalize(t.get("ham_metin") or ""),
            )
        if t_vef is None:
            tarih_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": "" if tno is None else tno,
                    "takrib_ifadesi": t_ifade,
                    "kaggle_degeri": "" if k_vef is None else k_vef,
                    "secilen": "",
                    "gerekce": "takrib_tabaka_yok_yuzyil_belirsiz",
                    "_sort_diff": 999,
                }
            )
            return None

    if t_vef is not None:
        in_range = _is_in_tabaka_range(t_vef, tabaka)
        if k_vef is not None and k_vef != t_vef:
            diff = abs(t_vef - k_vef)
            gerekce = f"takrib_esas_alindi (fark={diff})"
            if not in_range:
                gerekce += f"; tabaka_{tabaka}_aralik_disi"
            tarih_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": "" if tno is None else tno,
                    "takrib_ifadesi": t_ifade,
                    "kaggle_degeri": k_vef,
                    "secilen": t_vef,
                    "gerekce": gerekce,
                    "_sort_diff": diff,
                }
            )
        elif not in_range:
            tarih_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": "" if tno is None else tno,
                    "takrib_ifadesi": t_ifade,
                    "kaggle_degeri": "" if k_vef is None else k_vef,
                    "secilen": t_vef,
                    "gerekce": f"tabaka_{tabaka}_aralik_disi_metin_kontrol",
                    "_sort_diff": 500,
                }
            )
        return t_vef

    # Takrîb'de kesin vefat yok; Kaggle yedeğini tabaka tutarlılığıyla kontrol et
    if k_vef is not None:
        if not _is_in_tabaka_range(k_vef, tabaka):
            tarih_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": "" if tno is None else tno,
                    "takrib_ifadesi": t_ifade or "(takribde_kesin_yil_yok)",
                    "kaggle_degeri": k_vef,
                    "secilen": "",
                    "gerekce": f"kaggle_tabaka_{tabaka}_uyumsuz_null_birakildi",
                    "_sort_diff": 400,
                }
            )
            return None
        return k_vef

    return None


def load_narrators_to_db(
    target_db: str | Path = DEFAULT_NARRATORS_DB,
    *,
    kaggle_path: str | Path = DEFAULT_KAGGLE_PATH,
    takrib_path: str | Path = DEFAULT_TAKRIB_PATH,
    write_reviews: bool = True,
    review_ravi_path: str | Path = DEFAULT_MANUAL_REVIEW_RAVI,
    review_derece_path: str | Path = DEFAULT_MANUAL_REVIEW_DERECE,
    review_tarih_path: str | Path | None = None,
    review_ravi_id_path: str | Path | None = None,
    review_rumuz_path: str | Path | None = None,
    ravi_id_map_path: str | Path | None = None,
    update_ravi_id_map: bool = True,
) -> dict[str, Any]:
    """Takrîb ve Kaggle verilerini eşleştirip hedef SQLite veri tabanına yükler."""
    is_default_inputs = (
        Path(kaggle_path).resolve() == DEFAULT_KAGGLE_PATH.resolve()
        and Path(takrib_path).resolve() == DEFAULT_TAKRIB_PATH.resolve()
    )
    if ravi_id_map_path is None and is_default_inputs:
        ravi_id_map_path = DEFAULT_RAVI_ID_MAP

    review_dir = Path(review_ravi_path).parent
    if review_tarih_path is None:
        review_tarih_path = DEFAULT_MANUAL_REVIEW_TARIH if is_default_inputs else (review_dir / "manual_review_tarih.csv")
    if review_ravi_id_path is None:
        review_ravi_id_path = (
            DEFAULT_MANUAL_REVIEW_RAVI_ID if is_default_inputs else (review_dir / "manual_review_ravi_id.csv")
        )
    if review_rumuz_path is None:
        review_rumuz_path = DEFAULT_MANUAL_REVIEW_RUMUZ if is_default_inputs else (review_dir / "manual_review_rumuz.csv")

    takrib_entries, unparsed_takrib = parse_takrib_file(takrib_path)
    kaggle_rows = load_kaggle_rawis(kaggle_path)
    match_res = match_narrators(kaggle_rows, takrib_entries)

    existing_map = load_ravi_id_map(ravi_id_map_path) if ravi_id_map_path is not None else []
    (
        matched_with_rid,
        takrib_only_with_rid,
        kaggle_only_with_rid,
        updated_map_rows,
        review_ravi_id_rows,
    ) = _apply_ravi_id_map(kaggle_rows, takrib_entries, match_res, existing_map)

    if ravi_id_map_path is not None and update_ravi_id_map:
        save_ravi_id_map(updated_map_rows, ravi_id_map_path)

    conn = db.connect(target_db)
    db.init_schema(conn)

    # Sadece ravi tablolarını temizle (hadith tablosu varsa dokunma!)
    conn.execute("DELETE FROM teacher_student")
    conn.execute("DELETE FROM grading")
    conn.execute("DELETE FROM narrator_alias")
    conn.execute("DELETE FROM narrator")

    kaggle_id_to_ravi_id: dict[int, int] = {}
    narrator_rows: list[tuple[Any, ...]] = []
    alias_rows: list[tuple[Any, ...]] = []
    grading_rows: list[tuple[Any, ...]] = []
    tarih_reviews: list[dict[str, Any]] = []
    rumuz_reviews: list[dict[str, Any]] = []

    # 1) Eşleşmiş (Kaggle + Takrîb) kayıtlar
    for rid, ki, ti, sc, _reason in matched_with_rid:
        k = kaggle_rows[ki]
        t = takrib_entries[ti]
        kaggle_id_to_ravi_id[k["scholar_indx"]] = rid

        tam_ad = t["tam_ad"] or k["ar_name"] or k["raw_name"]
        tabaka = t["tabaka"] if t["tabaka"] is not None else k["tabaka"]
        vefat = _resolve_vefat_with_review(
            rid=rid, t=t, k=k, tabaka=tabaka, tarih_reviews=tarih_reviews
        )
        sehir = t["sehir"] or k["sehir"]

        # Rumuz: Takrîb metninden çıkan rumuz öncelikli; Kaggle ile birleştirilir
        # (ancak Takrîb'de gerçek rumuz varken Kaggle'ın hatalı 'تمييز' etiketi karıştırılmaz)
        t_rumuz = list(t["rumuz"])
        k_rumuz = list(k["rumuz"])
        if t_rumuz and "تمييز" not in t_rumuz:
            k_rumuz_filtered = [r for r in k_rumuz if r != "تمييز"]
        else:
            k_rumuz_filtered = k_rumuz
        rumuz_merged = sorted(set(t_rumuz) | set(k_rumuz_filtered))

        if not t_rumuz and t.get("parsed_ok"):
            rumuz_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": t["madde_no"],
                    "tam_ad": tam_ad,
                    "takrib_rumuz": "",
                    "kaggle_rumuz": " ".join(k_rumuz),
                    "gerekce": "takrib_metninde_rumuz_yok",
                }
            )
        elif t["madde_no"] in _KAYNAK_NUSHA_FARKI:
            rumuz_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": t["madde_no"],
                    "tam_ad": tam_ad,
                    "takrib_rumuz": " ".join(t_rumuz),
                    "kaggle_rumuz": " ".join(k_rumuz),
                    "gerekce": _KAYNAK_NUSHA_FARKI[t["madde_no"]],
                }
            )
        elif t_rumuz == ["4"] and (set(k_rumuz) & {"خ", "م", "ع"}):
            rumuz_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": t["madde_no"],
                    "tam_ad": tam_ad,
                    "takrib_rumuz": " ".join(t_rumuz),
                    "kaggle_rumuz": " ".join(k_rumuz),
                    "gerekce": "takrib_yalniz_4_kaggle_buhari_muslim_celiskisi",
                }
            )

        dis_kimlik = json.dumps(
            {
                "takrib_no": t["madde_no"],
                "kaggle_id": k["scholar_indx"],
                "rumuz": rumuz_merged,
                "esleme_skoru": round(sc, 1),
            },
            ensure_ascii=False,
        )
        narrator_rows.append(
            (
                rid,
                tam_ad,
                t["kunye"],
                t["nisbe"],
                t["lakap"],
                k["dogum"],
                vefat,
                tabaka,
                sehir,
                "openiti_takrib+hadith_narrators",
                dis_kimlik,
            )
        )

        extra_vars = [k["ar_name"]] + list(k["ar_variants"]) if k["ar_name"] else list(k["ar_variants"])
        for v, vn, src in generate_aliases(
            tam_ad=tam_ad,
            kunye=t["kunye"],
            nisbe=t["nisbe"],
            lakap=t["lakap"],
            extra_variants=extra_vars,
            kaynak="openiti_takrib",
        ):
            alias_rows.append((rid, v, vn, src))

        if t["lafz"]:
            grading_rows.append(
                (rid, "ابن حجر", t["lafz"], lafz_to_kod(t["lafz"]), "takrib", t["cilt"], t["sayfa"])
            )

    # 2) Eşleşmemiş Takrîb kayıtları (hiçbir Takrîb kaydı kaybolmasın)
    for rid, ti in takrib_only_with_rid:
        t = takrib_entries[ti]
        tam_ad = t["tam_ad"] or f"تقريب #{t['madde_no']}"
        tabaka = t["tabaka"]
        vefat = _resolve_vefat_with_review(
            rid=rid, t=t, k=None, tabaka=tabaka, tarih_reviews=tarih_reviews
        )
        if not t["rumuz"] and t.get("parsed_ok"):
            rumuz_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": t["madde_no"],
                    "tam_ad": tam_ad,
                    "takrib_rumuz": "",
                    "kaggle_rumuz": "",
                    "gerekce": "takrib_metninde_rumuz_yok",
                }
            )
        dis_kimlik = json.dumps({"takrib_no": t["madde_no"], "rumuz": t["rumuz"]}, ensure_ascii=False)
        narrator_rows.append(
            (
                rid,
                tam_ad,
                t["kunye"],
                t["nisbe"],
                t["lakap"],
                None,
                vefat,
                tabaka,
                t["sehir"],
                "openiti_takrib",
                dis_kimlik,
            )
        )
        for v, vn, src in generate_aliases(
            tam_ad=tam_ad,
            kunye=t["kunye"],
            nisbe=t["nisbe"],
            lakap=t["lakap"],
            kaynak="openiti_takrib",
        ):
            alias_rows.append((rid, v, vn, src))
        if t["lafz"]:
            grading_rows.append(
                (rid, "ابن حجر", t["lafz"], lafz_to_kod(t["lafz"]), "takrib", t["cilt"], t["sayfa"])
            )

    # 3) Eşleşmemiş Kaggle kayıtları (hoca/talebe ağı için tüm düğümler korunur)
    for rid, ki in kaggle_only_with_rid:
        k = kaggle_rows[ki]
        kaggle_id_to_ravi_id[k["scholar_indx"]] = rid
        tam_ad = k["ar_name"] or k["raw_name"]
        k_vef = k["vefat"]
        if k_vef is not None and not _is_in_tabaka_range(k_vef, k["tabaka"]):
            tarih_reviews.append(
                {
                    "ravi_id": rid,
                    "takrib_no": "",
                    "takrib_ifadesi": "(yalniz_kaggle)",
                    "kaggle_degeri": k_vef,
                    "secilen": "",
                    "gerekce": f"kaggle_tabaka_{k['tabaka']}_uyumsuz_null_birakildi",
                    "_sort_diff": 350,
                }
            )
            k_vef = None
        dis_kimlik = json.dumps({"kaggle_id": k["scholar_indx"], "rumuz": k["rumuz"]}, ensure_ascii=False)
        narrator_rows.append(
            (
                rid,
                tam_ad,
                None,
                None,
                None,
                k["dogum"],
                k_vef,
                k["tabaka"],
                k["sehir"],
                "hadith_narrators",
                dis_kimlik,
            )
        )
        for v, vn, src in generate_aliases(
            tam_ad=tam_ad,
            extra_variants=k["ar_variants"],
            kaynak="hadith_narrators",
        ):
            alias_rows.append((rid, v, vn, src))

    # 4) Hoca-talebe ilişkileri (Kaggle teachers_inds ve students_inds → ravi_id)
    ts_set: set[tuple[int, int]] = set()
    for k in kaggle_rows:
        cur_rid = kaggle_id_to_ravi_id.get(k["scholar_indx"])
        if cur_rid is None:
            continue
        for t_kid in k["teachers_inds"]:
            hoca_rid = kaggle_id_to_ravi_id.get(t_kid)
            if hoca_rid is not None and hoca_rid != cur_rid:
                ts_set.add((hoca_rid, cur_rid))
        for s_kid in k["students_inds"]:
            talebe_rid = kaggle_id_to_ravi_id.get(s_kid)
            if talebe_rid is not None and talebe_rid != cur_rid:
                ts_set.add((cur_rid, talebe_rid))

    ts_rows = [(h, t, "hadith_narrators") for h, t in sorted(ts_set)]

    conn.executemany(
        "INSERT INTO narrator(ravi_id,tam_ad,kunye,nisbe,lakap,dogum,vefat,tabaka,sehir,kaynak,dis_kimlik) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        narrator_rows,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO narrator_alias(ravi_id,ad_varyanti,ad_norm,kaynak) VALUES (?,?,?,?)",
        alias_rows,
    )
    conn.executemany(
        "INSERT INTO grading(ravi_id,munekkid,lafz,derece_kodu,kaynak,cilt,sayfa) VALUES (?,?,?,?,?,?,?)",
        grading_rows,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO teacher_student(hoca_id,talebe_id,kaynak) VALUES (?,?,?)",
        ts_rows,
    )
    conn.commit()

    # Elle inceleme dosyalarını yaz
    tarih_reviews.sort(key=lambda r: (-int(r.get("_sort_diff", 0)), int(r["ravi_id"])))
    if write_reviews:
        write_manual_review_csv(match_res["manual_review"], review_ravi_path)
        write_manual_review_derece(takrib_entries, review_derece_path)
        write_manual_review_tarih(tarih_reviews, review_tarih_path)
        write_manual_review_ravi_id(review_ravi_id_rows, review_ravi_id_path)
        write_manual_review_rumuz(rumuz_reviews, review_rumuz_path)

    # Gerçek DB sayıları
    db_counts = {
        "narrator": conn.execute("SELECT COUNT(*) FROM narrator").fetchone()[0],
        "narrator_alias": conn.execute("SELECT COUNT(*) FROM narrator_alias").fetchone()[0],
        "grading": conn.execute("SELECT COUNT(*) FROM grading").fetchone()[0],
        "grading_kodlu": conn.execute("SELECT COUNT(*) FROM grading WHERE derece_kodu IS NOT NULL").fetchone()[0],
        "grading_kodsuz": conn.execute("SELECT COUNT(*) FROM grading WHERE derece_kodu IS NULL").fetchone()[0],
        "teacher_student": conn.execute("SELECT COUNT(*) FROM teacher_student").fetchone()[0],
    }
    conn.close()

    return {
        "target_db": str(target_db),
        "takrib_unparsed": len(unparsed_takrib),
        "match_stats": match_res["stats"],
        "ravi_id_map_used": bool(existing_map),
        "ravi_id_review_count": len(review_ravi_id_rows),
        "tarih_review_count": len(tarih_reviews),
        "rumuz_review_count": len(rumuz_reviews),
        "db_counts": db_counts,
    }


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--export-map":
        src_db = Path(sys.argv[2])
        out_map = Path(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_RAVI_ID_MAP
        n = export_ravi_id_map_from_db(src_db, out_map)
        print(f"Üretildi: {out_map} ({n} ravi)")
        return

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_NARRATORS_DB
    summary = load_narrators_to_db(target)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
