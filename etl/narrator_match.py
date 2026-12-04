"""Kaggle Hadith Narrators (muslimscholars.info) ↔ Takrîbü't-Tehzîb ravi eşleştirme.

Kullanım:
  .venv/bin/python -m etl.narrator_match
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from etl.takrib_parse import DEFAULT_TAKRIB_PATH, _JOINED_RUMUZ_MAP, parse_takrib_file
from hadis_mcp.derece import lafz_to_kod
from hadis_mcp.normalize import normalize_name

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KAGGLE_PATH = ROOT / "data" / "raw" / "hadith_narrators" / "all_rawis.csv"
DEFAULT_MANUAL_REVIEW_RAVI = ROOT / "data" / "processed" / "manual_review_ravi.csv"

# Eşleme eşikleri (ham puan 0..145 arası olabilir; 100'e kırpılmadan sıralanır)
HIGH_CONF_THRESHOLD = 80.0
LOW_CONF_THRESHOLD = 62.0

_GEN_RE = re.compile(r"\[(\d+)(?:st|nd|rd|th)\s+[Gg]eneration\]")
_RUMUZ_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_HONORIFIC_RE = re.compile(r"\(\s*رضي\s+الله\s+عن[هه]م?ا?\s*\)?")

_RUMUZ_EXPAND: dict[str, set[str]] = {
    "ع": {"خ", "م", "د", "ت", "س", "ق"},
    "4": {"د", "ت", "س", "ق"},
    "٤": {"د", "ت", "س", "ق"},
}

_STOP_PREFIX_END = frozenset({"بن", "بنت", "عبد", "ابو", "ابي", "ام"})


def _expand_rumuz(rumuz: list[str] | set[str]) -> set[str]:
    out: set[str] = set()
    for r in rumuz:
        if r in _RUMUZ_EXPAND:
            out.update(_RUMUZ_EXPAND[r])
        elif r and r != "تمييز":
            out.add(r)
    return out


def _canon_tokens(norm_name: str) -> list[str]:
    """normalize_name çıktısından eşleme için kanonik token listesi (ابن → بن)."""
    toks = norm_name.split()
    out: list[str] = []
    for t in toks:
        if t == "ابن":
            out.append("بن")
        elif t == "ابنه":
            out.append("بنت")
        else:
            out.append(t)
    return out


def _canon_str(norm_name: str) -> str:
    return " ".join(_canon_tokens(norm_name))


def _first_name_key(toks: list[str]) -> str:
    """Bileşik ilk isimleri (عبد الله، أبو بكر، أم سلمة) tek anahtar yapar."""
    if not toks:
        return ""
    if toks[0] in ("عبد", "ابو", "ابي", "ام") and len(toks) >= 2:
        return f"{toks[0]} {toks[1]}"
    return toks[0]


def _father_key(toks: list[str]) -> str:
    """'بن' / 'بنت' sonrasındaki baba adını (bileşikse iki kelime) döndürür."""
    for i, t in enumerate(toks):
        if t in ("بن", "بنت") and i + 1 < len(toks):
            if toks[i + 1] in ("عبد", "ابو", "ابي") and i + 2 < len(toks):
                return f"{toks[i + 1]} {toks[i + 2]}"
            return toks[i + 1]
    return ""


def _lineage_names(toks: list[str]) -> set[str]:
    """Neseb zincirindeki tüm baba/dede adlarını döndürür (بن/بنت sonrasındaki isimler)."""
    out: set[str] = set()
    for i, t in enumerate(toks):
        if t in ("بن", "بنت") and i + 1 < len(toks):
            out.add(toks[i + 1])
            if toks[i + 1] in ("عبد", "ابو", "ابي") and i + 2 < len(toks):
                out.add(f"{toks[i + 1]} {toks[i + 2]}")
    return out


def _is_female_tokens(toks: list[str], text: str = "") -> bool:
    if not toks:
        return False
    if toks[0] == "ام":
        return True
    if len(toks) >= 2 and toks[1] == "بنت":
        return True
    if len(toks) >= 3 and toks[0] == "امه" and toks[2] == "بنت":
        return True
    if "بنت" in toks[:4]:
        return True
    if "صحابية" in text or "مقبولة" in text or "رضي الله عنها" in text:
        return True
    return False


def extract_kaggle_arabic_parts(raw_name: str) -> tuple[str, list[str]]:
    """Kaggle 'name' sütunundan ana Arapça ad ve ek varyantları çıkarır."""
    s = _HONORIFIC_RE.sub("", raw_name or "")
    segs = re.findall(r"[\u0600-\u06ff][\u0600-\u06ff\s،,\-]*[\u0600-\u06ff]|[\u0600-\u06ff]+", s)
    if not segs:
        return "", []
    joined = " ".join(x.strip(" ،,-") for x in segs if x.strip(" ،,-"))
    joined = re.sub(r"\s*رضي\s+الله\s+عن[هه]م?ا?\s*$", "", joined).strip()
    parts = [p.strip() for p in re.split(r"\s*[,،]\s*|\s+-\s+", joined) if p.strip()]
    if len(parts) >= 2:
        main = max(parts, key=lambda x: len(x.split()))
        variants = [p for p in parts if p != main]
        full_clean = re.sub(r"\s*[,،\-]\s*", " ", joined).strip()
        if full_clean != main and full_clean not in variants:
            variants.append(full_clean)
        return main, variants
    return joined, []


def _parse_hijri_int(val: str | None, context: str = "") -> int | None:
    if not val or val.strip() in ("", "NA", "None"):
        return None
    m = re.search(r"-?\d+", val.strip())
    if not m:
        return None
    yr = int(m.group(0))
    if "BH" in (context or "") and yr > 0:
        yr = -yr
    return yr


def _parse_id_list(val: str | None) -> list[int]:
    if not val or val.strip() in ("", "NA", "None"):
        return []
    return [int(tok.strip()) for tok in val.split(",") if tok.strip().isdigit()]


def parse_kaggle_row(row: dict[str, str]) -> dict[str, Any]:
    """all_rawis.csv satırını yapılandırılmış sözlüğe çevirir."""
    scholar_indx = int(row["scholar_indx"])
    raw_name = row.get("name") or ""
    ar_name, ar_variants = extract_kaggle_arabic_parts(raw_name)

    grade = row.get("grade") or ""
    m_gen = _GEN_RE.search(grade)
    tabaka = int(m_gen.group(1)) if m_gen else None
    if tabaka is None and "Comp.(RA)" in grade:
        tabaka = 1

    aoi = row.get("area_of_interest") or ""
    rumuz: list[str] = []
    aoi_lafz: str | None = None
    for b in _RUMUZ_BRACKET_RE.findall(aoi):
        if "-" in b and not b.startswith("Grade:"):
            left, right = b.split("-", 1)
            raw_r = [t.strip() for t in left.split() if t.strip()]
            rumuz = []
            for tok in raw_r:
                if tok in _JOINED_RUMUZ_MAP:
                    rumuz.extend(_JOINED_RUMUZ_MAP[tok])
                else:
                    rumuz.append(tok)
            rumuz = list(dict.fromkeys(rumuz))
            aoi_lafz = right.strip() or None
            break

    dogum = _parse_hijri_int(row.get("birth_date_hijri"), row.get("birth_date") or row.get("birth_date_place") or "")
    vefat = _parse_hijri_int(row.get("death_date_hijri"), row.get("death_date_place") or "")
    if vefat == 0:
        vefat = None
    if dogum is not None and vefat is not None and dogum > vefat and dogum > 0:
        dogum = None

    places = (row.get("places_of_stay") or "").strip()
    sehir = None if places in ("", "NA") else places

    return {
        "scholar_indx": scholar_indx,
        "raw_name": raw_name,
        "ar_name": ar_name,
        "ar_variants": ar_variants,
        "tabaka": tabaka,
        "dogum": dogum,
        "vefat": vefat,
        "sehir": sehir,
        "rumuz": rumuz,
        "aoi_lafz": aoi_lafz,
        "grade": grade,
        "teachers_inds": _parse_id_list(row.get("teachers_inds")),
        "students_inds": _parse_id_list(row.get("students_inds")),
    }


def load_kaggle_rawis(path: str | Path = DEFAULT_KAGGLE_PATH) -> list[dict[str, Any]]:
    p = Path(path)
    with p.open(encoding="utf-8") as f:
        return [parse_kaggle_row(r) for r in csv.DictReader(f)]


def _meaningful_prefix_match(kt: list[str], tt: list[str]) -> float:
    """İki isim arasında yalnızca 'عبد الله بن' gibi genel ön-ek olmayan anlamlı önek uyumu."""
    min_len = min(len(kt), len(tt))
    if min_len < 2 or kt[:min_len] != tt[:min_len]:
        return 0.0
    # Kısa taraf 'بن'/'عبد'/'ابو' ile bitiyorsa veya sadece 'عبد الله' / 'عبد الرحمن' ise önek sayma
    if kt[min_len - 1] in _STOP_PREFIX_END:
        return 0.0
    if min_len == 2 and kt[0] in ("عبد", "ابو", "ابي", "ام"):
        return 0.0
    # En az ilk ad + baba/nisbe eşleştiyse yüksek puan
    if min_len >= 4:
        return 97.0
    if min_len == 3:
        return 95.0
    return 88.0


def _name_similarity(k_forms: list[str], t_forms: list[str]) -> float:
    """İki raviye ait kanonik isim biçimleri arasındaki en yüksek benzerlik (0..100)."""
    best = 0.0
    for kf in k_forms:
        if not kf:
            continue
        kt = kf.split()
        for tf in t_forms:
            if not tf:
                continue
            if kf == tf:
                return 100.0
            tt = tf.split()
            pref = _meaningful_prefix_match(kt, tt)
            if pref > 0:
                score = pref
            else:
                tsort = fuzz.token_sort_ratio(kf, tf)
                tset = fuzz.token_set_ratio(kf, tf)
                ratio = fuzz.ratio(kf, tf)
                min_len = min(len(kt), len(tt))
                if min_len == 1:
                    score = 0.70 * ratio + 0.30 * tsort
                else:
                    score = 0.45 * tset + 0.35 * tsort + 0.20 * ratio
            if score > best:
                best = score
    return best


def score_pair(k: dict[str, Any], t: dict[str, Any], k_meta: dict[str, Any], t_meta: dict[str, Any]) -> tuple[float, str]:
    """Kaggle ravisi ile Takrîb kaydı arasındaki ham eşleşme puanı ve gerekçesi."""
    if k_meta["female"] != t_meta["female"]:
        return 0.0, "cinsiyet_uyusmaz"

    name_score = _name_similarity(k_meta["forms"], t_meta["forms"])
    same_first = bool(k_meta["first"] and k_meta["first"] == t_meta["first"])
    same_kunye = bool(
        (k_meta["kunye_first"] and k_meta["kunye_first"] in (t_meta["first"], t_meta["kunye_first"]))
        or (t_meta["kunye_first"] and t_meta["kunye_first"] in (k_meta["first"], k_meta["kunye_first"]))
    )

    # İlk ad veya künye aynıysa (örn. "ثوبان مولى رسول الله" vs "ثوبان الهاشمي") daha düşük isim skoruna izin ver
    min_name = 38.0 if (same_first or same_kunye) else 58.0
    if name_score < min_name:
        return 0.0, "isim_dusuk"

    reasons = [f"isim={name_score:.1f}"]
    bonus = 0.0

    # İlk ad uyumu
    if same_first:
        bonus += 4.0
    elif same_kunye:
        bonus += 3.0
        reasons.append("kunye_eslesti")
    elif k_meta["first"] and t_meta["first"]:
        if fuzz.ratio(k_meta["first"], t_meta["first"]) < 75:
            bonus -= 22.0
            reasons.append("ilk_ad_farkli")

    # Baba / dede adı uyumu
    kf, tf = k_meta["father"], t_meta["father"]
    if kf and tf:
        if kf == tf:
            bonus += 8.0
            reasons.append("baba_eslesti")
        elif kf in t_meta["lineage"] or tf in k_meta["lineage"]:
            # Dedeye nispet (örn. "سلمة بن الأكوع" vs "سلمة بن عمرو بن الأكوع")
            bonus += 4.0
            reasons.append("dede_eslesti")
        elif fuzz.ratio(kf, tf) >= 82:
            bonus += 3.0
            reasons.append("baba_yakin")
        else:
            bonus -= 22.0
            reasons.append("baba_farkli")

    # Tabaka uyumu
    kt, tt = k.get("tabaka"), t.get("tabaka")
    if kt is not None and tt is not None:
        diff = abs(kt - tt)
        if diff == 0:
            bonus += 10.0
            reasons.append(f"tabaka={kt}")
        elif diff == 1:
            bonus += 2.0
            reasons.append(f"tabaka_yakin({kt}/{tt})")
        elif diff == 2:
            bonus -= 14.0
            reasons.append(f"tabaka_fark2({kt}/{tt})")
        else:
            bonus -= 32.0
            reasons.append(f"tabaka_uyusmaz({kt}/{tt})")

    # Vefat yılı uyumu
    kv, tv = k.get("vefat"), t.get("vefat")
    if kv is not None and tv is not None:
        vdiff = abs(kv - tv)
        if vdiff == 0:
            bonus += 18.0
            reasons.append(f"vefat={kv}")
        elif vdiff <= 2:
            bonus += 13.0
            reasons.append(f"vefat_yakin({kv}/{tv})")
        elif vdiff <= 5:
            bonus += 6.0
            reasons.append(f"vefat_yakin5({kv}/{tv})")
        elif vdiff <= 15:
            bonus -= 4.0
        else:
            bonus -= 28.0
            reasons.append(f"vefat_uyusmaz({kv}/{tv})")

    # Rumuz uyumu (Kütüb-i Sitte)
    kr, tr = k_meta["rumuz_exp"], t_meta["rumuz_exp"]
    if kr and tr:
        inter = kr & tr
        union = kr | tr
        jac = len(inter) / len(union)
        if jac >= 0.7:
            bonus += 12.0
            reasons.append("rumuz_uyumlu")
        elif inter:
            bonus += 5.0
            reasons.append("rumuz_kismi")
        else:
            bonus -= 14.0
            reasons.append("rumuz_ayrik")

    # Derece kodu uyumu
    if k_meta["kod"] is not None and t_meta["kod"] is not None:
        if k_meta["kod"] == t_meta["kod"]:
            bonus += 4.0
            reasons.append(f"kod={k_meta['kod']}")
        elif abs(k_meta["kod"] - t_meta["kod"]) >= 4:
            bonus -= 6.0

    # Ham puanı 100'e kırpma — böylece (isim=96 + baba + vefat + rumuz) > (isim=96) sıralanır!
    total = max(0.0, name_score + bonus)
    return total, "; ".join(reasons)


def _build_takrib_meta(t: dict[str, Any]) -> dict[str, Any]:
    tam_norm = _canon_str(normalize_name(t["tam_ad"]))
    forms = [tam_norm] if tam_norm else []
    kunye_norm = _canon_str(normalize_name(t["kunye"])) if t.get("kunye") else ""
    if kunye_norm and kunye_norm not in forms:
        forms.append(kunye_norm)
    toks = tam_norm.split()
    # İlk ad + baba adı biçimi ("أحمد بن إبراهيم", "عبد الله بن قيس") — asla "بن" ile bitmesin!
    fk = _first_name_key(toks)
    fat = _father_key(toks)
    if fk and fat:
        short_ff = f"{fk} بن {fat}" if "بنت" not in toks[:4] else f"{fk} بنت {fat}"
        if short_ff not in forms:
            forms.append(short_ff)
    return {
        "forms": forms,
        "toks": toks,
        "first": fk,
        "father": fat,
        "lineage": _lineage_names(toks),
        "kunye_first": _first_name_key(kunye_norm.split()) if kunye_norm else "",
        "female": _is_female_tokens(toks, t.get("ham_metin") or ""),
        "rumuz_exp": _expand_rumuz(t.get("rumuz") or []),
        "kod": lafz_to_kod(t["lafz"]) if t.get("lafz") else None,
    }


def _build_kaggle_meta(k: dict[str, Any]) -> dict[str, Any]:
    forms: list[str] = []
    if k["ar_name"]:
        c = _canon_str(normalize_name(k["ar_name"]))
        if c:
            forms.append(c)
    for v in k["ar_variants"]:
        cv = _canon_str(normalize_name(v))
        if cv and cv not in forms:
            forms.append(cv)
    toks = forms[0].split() if forms else []
    kunye_first = ""
    for f in forms:
        ft = f.split()
        if ft and ft[0] in ("ابو", "ابي", "ام"):
            kunye_first = _first_name_key(ft)
            break
    return {
        "forms": forms,
        "toks": toks,
        "first": _first_name_key(toks),
        "father": _father_key(toks),
        "lineage": _lineage_names(toks),
        "kunye_first": kunye_first,
        "female": _is_female_tokens(toks, k.get("raw_name") or ""),
        "rumuz_exp": _expand_rumuz(k.get("rumuz") or []),
        "kod": lafz_to_kod(k["aoi_lafz"]) if k.get("aoi_lafz") else None,
    }


def match_narrators(
    kaggle_rows: list[dict[str, Any]],
    takrib_entries: list[dict[str, Any]],
    *,
    high_threshold: float = HIGH_CONF_THRESHOLD,
    low_threshold: float = LOW_CONF_THRESHOLD,
) -> dict[str, Any]:
    """Kaggle ve Takrîb kayıtlarını bire-bir eşleştirir."""
    t_metas = [_build_takrib_meta(t) for t in takrib_entries]
    k_metas = [_build_kaggle_meta(k) for k in kaggle_rows]

    by_first_father: dict[tuple[str, str], list[int]] = defaultdict(list)
    by_first: dict[str, list[int]] = defaultdict(list)
    by_kunye: dict[str, list[int]] = defaultdict(list)
    by_vefat: dict[int, list[int]] = defaultdict(list)

    for ti, tm in enumerate(t_metas):
        if tm["first"]:
            by_first[tm["first"]].append(ti)
            if tm["father"]:
                by_first_father[(tm["first"], tm["father"])].append(ti)
            for anc in tm["lineage"]:
                by_first_father[(tm["first"], anc)].append(ti)
        if tm["kunye_first"]:
            by_kunye[tm["kunye_first"]].append(ti)
        v = takrib_entries[ti].get("vefat")
        if v is not None:
            by_vefat[v].append(ti)

    best_candidates: dict[int, list[tuple[float, int, str]]] = {}
    for ki, k in enumerate(kaggle_rows):
        km = k_metas[ki]
        if not km["forms"]:
            continue

        # 1. Aşama: dar yüksek-isabetli aday kümesi (ilk_ad+baba/dede, künye, vefat)
        narrow: set[int] = set()
        if km["first"] and km["father"]:
            narrow.update(by_first_father.get((km["first"], km["father"]), ()))
        if km["first"]:
            narrow.update(by_kunye.get(km["first"], ()))
        if km["kunye_first"]:
            narrow.update(by_kunye.get(km["kunye_first"], ()))
            narrow.update(by_first.get(km["kunye_first"], ()))
        for form in km["forms"][1:]:
            ft = form.split()
            fk = _first_name_key(ft)
            if fk:
                narrow.update(by_first.get(fk, ()))
                narrow.update(by_kunye.get(fk, ()))
        if k.get("vefat") is not None:
            for dv in (-1, 0, 1):
                narrow.update(by_vefat.get(k["vefat"] + dv, ()))

        scored: list[tuple[float, int, str]] = []
        for ti in narrow:
            sc, reason = score_pair(k, takrib_entries[ti], km, t_metas[ti])
            if sc >= low_threshold:
                scored.append((sc, ti, reason))

        # 2. Aşama: dar kümede güçlü aday (<92) bulunamadıysa by_first[first] tara
        best_narrow = max((s[0] for s in scored), default=0.0)
        if best_narrow < 92.0 and km["first"]:
            for ti in by_first.get(km["first"], ()):
                if ti in narrow:
                    continue
                sc, reason = score_pair(k, takrib_entries[ti], km, t_metas[ti])
                if sc >= low_threshold:
                    scored.append((sc, ti, reason))

        if scored:
            scored.sort(key=lambda x: x[0], reverse=True)
            best_candidates[ki] = scored[:8]

    # Bire-bir eşleme: Kütüb-i Sitte rumuzu taşıyan Kaggle kayıtları önce eşlenir.
    # Rumuzsuz (Kütüb-i Sitte dışı) Kaggle kayıtları yalnızca çok yüksek güvende (>=94 ve baba/ilk ad çelişkisiz)
    # eşleştirilir; böylece yanlış pozitif birleşmeler engellenir.
    ks_edges: list[tuple[float, int, int, str]] = []
    other_edges: list[tuple[float, int, int, str]] = []
    for ki, cands in best_candidates.items():
        has_rumuz = bool(kaggle_rows[ki]["rumuz"])
        for sc, ti, reason in cands:
            if has_rumuz:
                if sc >= high_threshold:
                    ks_edges.append((sc, ki, ti, reason))
            else:
                if (
                    sc >= 94.0
                    and "baba_farkli" not in reason
                    and "ilk_ad_farkli" not in reason
                    and ("tabaka=" in reason or "vefat=" in reason or "isim=100.0" in reason)
                ):
                    other_edges.append((sc, ki, ti, reason))

    ks_edges.sort(key=lambda x: x[0], reverse=True)
    other_edges.sort(key=lambda x: x[0], reverse=True)

    used_k: set[int] = set()
    used_t: set[int] = set()
    matched: list[tuple[int, int, float, str]] = []

    for edge_list in (ks_edges, other_edges):
        for sc, ki, ti, reason in edge_list:
            if ki in used_k or ti in used_t:
                continue
            used_k.add(ki)
            used_t.add(ti)
            matched.append((ki, ti, min(100.0, sc), reason))

    # İkinci tur: Kütüb-i Sitte rumuzu olan ve henüz eşleşmemiş kayıtlar için 68..80 arası
    # tabaka / rumuz / vefat destekli tekil eşleşmeler
    second_edges: list[tuple[float, int, int, str]] = []
    for ki, cands in best_candidates.items():
        if ki in used_k or not kaggle_rows[ki]["rumuz"]:
            continue
        for sc, ti, reason in cands:
            if ti in used_t:
                continue
            if 68.0 <= sc < high_threshold and (
                "tabaka=" in reason or "rumuz_uyumlu" in reason or "vefat=" in reason
            ):
                second_edges.append((sc, ki, ti, reason))
    second_edges.sort(key=lambda x: x[0], reverse=True)
    for sc, ki, ti, reason in second_edges:
        if ki in used_k or ti in used_t:
            continue
        used_k.add(ki)
        used_t.add(ti)
        matched.append((ki, ti, min(100.0, sc), reason + "; ikinci_tur"))

    # Manuel inceleme listesi
    manual_review: list[dict[str, Any]] = []
    for ki, k in enumerate(kaggle_rows):
        if ki in used_k:
            continue
        cands = best_candidates.get(ki, [])
        is_bm = bool(set(k["rumuz"]) & {"خ", "م", "ع"})
        is_ks = bool(k["rumuz"])
        if is_ks or cands:
            top = cands[0] if cands else None
            if top is not None:
                cand_t = takrib_entries[top[1]]
                cand_str = f"#{cand_t['madde_no']} {cand_t['tam_ad']} (tab={cand_t['tabaka']}, vefat={cand_t['vefat']})"
                gerekce = f"dusuk_guven ({min(100.0, top[0]):.1f}): {top[2]}"
                if top[1] in used_t:
                    gerekce += " [aday_baska_raviye_atandi]"
            else:
                cand_str = ""
                gerekce = "takrib_adayi_bulunamadi"
            if is_ks or (top is not None and top[0] >= 70.0):
                manual_review.append(
                    {
                        "kaynak_taraf": "kaggle",
                        "kaynak_id": k["scholar_indx"],
                        "ad": k["ar_name"] or k["raw_name"],
                        "tabaka": k["tabaka"],
                        "vefat": k["vefat"],
                        "rumuz": " ".join(k["rumuz"]),
                        "buhari_muslim": "evet" if is_bm else "hayir",
                        "aday": cand_str,
                        "skor": f"{min(100.0, top[0]):.1f}" if top else "",
                        "gerekce": gerekce,
                    }
                )

    for ti, t in enumerate(takrib_entries):
        if ti in used_t:
            continue
        is_bm = bool(set(t["rumuz"]) & {"خ", "م", "ع"})
        if is_bm:
            manual_review.append(
                {
                    "kaynak_taraf": "takrib",
                    "kaynak_id": t["madde_no"],
                    "ad": t["tam_ad"],
                    "tabaka": t["tabaka"],
                    "vefat": t["vefat"],
                    "rumuz": " ".join(t["rumuz"]),
                    "buhari_muslim": "evet",
                    "aday": "",
                    "skor": "",
                    "gerekce": "kaggle_eslesmesi_yok",
                }
            )

    k_bm_all = [i for i, k in enumerate(kaggle_rows) if set(k["rumuz"]) & {"خ", "م", "ع"}]
    k_bm_matched = [i for i in k_bm_all if i in used_k]
    k_ks_all = [i for i, k in enumerate(kaggle_rows) if k["rumuz"]]
    k_ks_matched = [i for i in k_ks_all if i in used_k]
    t_bm_all = [i for i, t in enumerate(takrib_entries) if set(t["rumuz"]) & {"خ", "م", "ع"}]
    t_bm_matched = [i for i in t_bm_all if i in used_t]

    stats = {
        "kaggle_toplam": len(kaggle_rows),
        "takrib_toplam": len(takrib_entries),
        "eslesen_toplam": len(matched),
        "kaggle_ks_toplam": len(k_ks_all),
        "kaggle_ks_eslesen": len(k_ks_matched),
        "kaggle_ks_oran": round(100.0 * len(k_ks_matched) / max(1, len(k_ks_all)), 2),
        "kaggle_bm_toplam": len(k_bm_all),
        "kaggle_bm_eslesen": len(k_bm_matched),
        "kaggle_bm_oran": round(100.0 * len(k_bm_matched) / max(1, len(k_bm_all)), 2),
        "takrib_bm_toplam": len(t_bm_all),
        "takrib_bm_eslesen": len(t_bm_matched),
        "takrib_bm_oran": round(100.0 * len(t_bm_matched) / max(1, len(t_bm_all)), 2),
        "manual_review_sayi": len(manual_review),
    }

    return {
        "matched": matched,
        "manual_review": manual_review,
        "stats": stats,
    }


def write_manual_review_csv(rows: list[dict[str, Any]], path: str | Path = DEFAULT_MANUAL_REVIEW_RAVI) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fields = ["kaynak_taraf", "kaynak_id", "ad", "tabaka", "vefat", "rumuz", "buhari_muslim", "aday", "skor", "gerekce"]
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> None:
    kaggle_rows = load_kaggle_rawis()
    takrib_entries, _ = parse_takrib_file(DEFAULT_TAKRIB_PATH)
    res = match_narrators(kaggle_rows, takrib_entries)
    write_manual_review_csv(res["manual_review"])
    print(json.dumps(res["stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
