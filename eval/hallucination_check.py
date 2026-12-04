"""Analiz raporlarında halüsinasyon (araç çıktısına bağlanamayan iddia) kontrolü.

Kullanım:
    .venv/bin/python eval/hallucination_check.py <rapor.md> <arac_kaydi.jsonl> [--json]
    .venv/bin/python eval/hallucination_check.py <rapor.md> <arac_kaydi.jsonl> --results eval/results.csv --faz faz1

Kontrol edilenler:
1. Rapordaki tüm Arapça ravi adları (neseb `بن/ابن/بنت`, künye `أبو/أبي/أبا/أم`, tablo hücreleri).
2. Rapordaki tüm cerh-ta'dîl alıntıları (tırnaklı Arapça alıntılar ve derece/lafız tablo sütunları).

Her çıkarılan iddia `hadis_mcp/normalize.py` ile normalize edilerek yalnızca araç
çağrı kayıtlarının `cikti` alanlarındaki kayıtlara bağlanmaya çalışılır.
Hedef: %100 bağlı (0 bağlanamayan iddia).

Çıkış kodları:
    0: Tüm iddialar araç çıktılarına bağlı (%100).
    1: En az bir bağlanamayan (potansiyel halüsinasyon) iddia bulundu.
    2: Girdi/dosya/biçim hatası.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.run_eval import DEFAULT_RESULTS, append_results_csv, get_git_commit  # noqa: E402
from hadis_mcp.derece import DERECELER  # noqa: E402
from hadis_mcp.normalize import normalize, normalize_name  # noqa: E402


class HallucinationCheckError(RuntimeError):
    """Halüsinasyon kontrolü girdi/biçim hatası."""


# --- Araç çıktısından kanıt toplama alanları ---
_NARRATOR_KEYS = frozenset(
    {
        "tam_ad",
        "ham_ad",
        "ad",
        "ad_varyanti",
        "kunye",
        "nisbe",
        "lakap",
        "ravi_ad",
        "medar_ad",
        "munekkid",
        "soz_sahibi",
    }
)
_NARRATOR_LIST_KEYS = frozenset({"varyantlar", "aliases", "ad_varyantlari"})
_CERH_KEYS = frozenset({"lafz", "derece", "derece_lafz", "pasaj", "alinti"})
_HADIS_TEXT_KEYS = frozenset({"metin_ham", "metin_norm", "isnad_ham", "isnad_norm"})

# --- Arapça kelime ve isim kalıpları ---
_DIAC = r"[\u064B-\u065F\u0670\u0640]*"
_AR_LETTER = r"[\u0621-\u064A]"
_AR_WORD = rf"(?:{_AR_LETTER}{_DIAC})+"
_HAS_ARABIC_RE = re.compile(_AR_LETTER)


def _ar_lit(word: str) -> str:
    """Arapça sabit kelimeyi hareke ve elif/ya/te varyantlarına esnek regex'e çevirir."""
    parts: list[str] = []
    for ch in word:
        if ch in "اأإآٱ":
            parts.append("[اأإآٱ]")
        elif ch in "يى":
            parts.append("[يى]")
        elif ch in "ةه":
            parts.append("[ةه]")
        else:
            parts.append(re.escape(ch))
        parts.append(_DIAC)
    return "".join(parts)


_BN = rf"(?:{_ar_lit('بن')}|{_ar_lit('ابن')}|{_ar_lit('بنت')})"
_IBN = _ar_lit("ابن")
_KUNYA_PREFIX = rf"(?:{_ar_lit('أبو')}|{_ar_lit('أبي')}|{_ar_lit('أبا')}|{_ar_lit('أم')})"
_ABD = _ar_lit("عبد")
_AL_WORD = rf"{_ar_lit('ال')}(?:{_AR_LETTER}{_DIAC})+"
_NAME_PART = rf"(?:{_ABD}\s+{_AR_WORD}|{_KUNYA_PREFIX}\s+{_AR_WORD}|{_AR_WORD})"

# Uzunluk öncelikli bileşik Arapça ravi adı kalıbı:
# 1) Neseb zinciri: İsim (بن/ابن/بنت İsim)+ [Nisbe]*
# 2) Müstakil "ابن X [Nisbe]*"
# 3) Künye: "أبو/أبي/أبا/أم X [Nisbe]*"
_NARRATOR_PATTERN = re.compile(
    rf"(?<!{_AR_LETTER})"
    rf"(?:"
    rf"{_NAME_PART}(?:\s+{_BN}\s+{_NAME_PART})+(?:\s+{_AL_WORD})*"
    rf"|{_IBN}\s+{_NAME_PART}(?:\s+{_AL_WORD})*"
    rf"|{_KUNYA_PREFIX}\s+{_NAME_PART}(?:\s+{_AL_WORD})*"
    rf")"
    rf"(?!{_AR_LETTER})"
)

# Tırnaklı alıntı kalıpları ("...", “...”, «...», '...', ‘...’)
_QUOTE_PATTERN = re.compile(
    r'"([^"\n]+)"|“([^”\n]+)”|«([^»\n]+)»|\'([^\'\n]+)\'|‘([^’\n]+)’'
)

# Saf sîga lafızları (cerh-ta'dîl alıntısı sayılmaz)
_PURE_SIGHAS = frozenset(
    normalize_name(s)
    for s in (
        "حدثنا",
        "حدثني",
        "أخبرنا",
        "أخبرني",
        "أنبأنا",
        "أنبأني",
        "سمعت",
        "سمع",
        "عن",
        "أن",
        "قال",
        "يقول",
        "ح",
        "قالا",
        "قرأت على",
        "كتب إلي",
    )
)

# Ravi veya cerh-ta'dîl sayılmayacak dini/kalıp ifadeler ve kitap adları
_STOP_PHRASES = frozenset(
    normalize_name(s)
    for s in (
        "رسول الله",
        "النبي",
        "صلى الله عليه وسلم",
        "رضي الله عنه",
        "رضي الله عنها",
        "رضي الله عنهم",
        "رحمه الله",
        "عليه السلام",
        "عز وجل",
        "سبحانه وتعالى",
        "أم المؤمنين",
        "أمير المؤمنين",
        "صحيح البخاري",
        "صحيح مسلم",
        "تقريب التهذيب",
        "تهذيب الكمال",
        "ميزان الاعتدال",
        "فتح الباري",
        "الجرح والتعديل",
    )
)

# Cerh-ta'dîl sözlüğündeki çekirdek terimler (hadis_mcp/derece.py + yaygın ricâl terimleri)
_CERH_KEYWORDS: frozenset[str] = frozenset(
    normalize_name(tok)
    for tok in (
        [l for d in DERECELER for l in d["lafizlar"]]
        + [
            "ثقة",
            "صدوق",
            "ضعيف",
            "متروك",
            "كذاب",
            "وضاع",
            "مجهول",
            "مقبول",
            "مستور",
            "صحابي",
            "حافظ",
            "ثبت",
            "حجة",
            "إمام",
            "فقيه",
            "متقن",
            "عدل",
            "لين",
            "يهم",
            "أوهام",
            "يخطئ",
            "سيئ الحفظ",
            "متهم",
            "ساقط",
            "واهي",
            "لا بأس",
            "ليس به بأس",
            "مدلس",
            "مختلط",
            "تغير",
            "منكر",
            "مضطرب",
            "شاذ",
            "لا يحتج به",
            "مناكير",
            "أفراد",
        ]
    )
    if normalize_name(tok)
)

_NARRATOR_COL_HEADERS = frozenset(
    {"ravi", "ravî", "ham isim", "ham ad", "tam ad", "isim", "halka", "medar", "medâr", "hoca", "talebe", "narrator"}
)
_CERH_COL_HEADERS = frozenset(
    {"derece", "lafz", "lafız", "cerh", "tadil", "ta'dil", "cerh-ta'dîl", "cerh-tadil", "takrib", "takrîb"}
)

# Neseb/künye kelimeleri (isim eşlemesinde yardımcı belirteç)
_CONNECTOR_TOKENS = frozenset({"بن", "ابن", "بنت"})
_LEADING_STOP_TOKENS = frozenset(
    normalize_name(w)
    for w in ("حدثنا", "حدثني", "أخبرنا", "أخبرني", "أنبأنا", "سمعت", "سمع", "عن", "أن", "قال", "يقول", "وحدثنا", "وأخبرنا", "وعن")
)


def _strip_leading_sigha(raw: str) -> str:
    """Metin içinde `حدثنا سفيان بن عيينة` gibi yakalanan baştaki edâ lafzını temizler."""
    tokens = raw.strip().split()
    while len(tokens) > 2 and normalize_name(tokens[0]) in _LEADING_STOP_TOKENS:
        tokens.pop(0)
    return " ".join(tokens)


def load_tool_calls(path: str | Path) -> list[dict[str, Any]]:
    """JSONL araç çağrı kaydını okur ve normalize biçime getirir."""
    file_path = Path(path)
    if not file_path.exists():
        raise HallucinationCheckError(f"Araç çağrı kaydı bulunamadı: {file_path}")

    calls: list[dict[str, Any]] = []
    with file_path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise HallucinationCheckError(
                    f"Araç kaydı JSON hatası ({file_path}:{line_no}): {exc}"
                ) from exc
            if not isinstance(obj, dict):
                raise HallucinationCheckError(
                    f"Araç kaydı satır {line_no} JSON nesnesi olmalıdır: {file_path}"
                )
            arac = obj.get("arac") or obj.get("tool") or obj.get("name")
            girdi = obj.get("girdi") if "girdi" in obj else (obj.get("input") or obj.get("arguments") or {})
            cikti = obj.get("cikti") if "cikti" in obj else (obj.get("output") if "output" in obj else obj.get("result"))
            if not arac or cikti is None:
                raise HallucinationCheckError(
                    f"Araç kaydı satır {line_no} eksik alan içeriyor ('arac' ve 'cikti' zorunlu): {file_path}"
                )
            calls.append(
                {
                    "sira": obj.get("sira", line_no - 1),
                    "arac": str(arac),
                    "girdi": girdi,
                    "cikti": cikti,
                }
            )
    return calls


def build_evidence_index(tool_calls: list[dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """Yalnızca araç çağrılarının `cikti` alanlarından doğrulanmış kanıt havuzu oluşturur."""
    narrators: list[dict[str, str]] = []
    cerh_items: list[dict[str, str]] = []
    hadis_texts: list[dict[str, str]] = []

    def add_narrator(val: str, arac: str) -> None:
        norm = normalize_name(val)
        if norm and _HAS_ARABIC_RE.search(val):
            narrators.append({"raw": val, "norm": norm, "arac": arac})

    def add_cerh(val: str, arac: str) -> None:
        norm = normalize_name(val)
        if norm and _HAS_ARABIC_RE.search(val):
            cerh_items.append({"raw": val, "norm": norm, "arac": arac})

    def add_hadis(val: str, arac: str) -> None:
        norm = normalize_name(val)
        if norm and _HAS_ARABIC_RE.search(val):
            hadis_texts.append({"raw": val, "norm": norm, "arac": arac})

    def walk(node: Any, arac: str) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item, arac)
            return
        if not isinstance(node, dict):
            return

        # Bir ravi nesnesinde tam_ad + kunye + nisbe + lakap birleşik profili oluştur
        if isinstance(node.get("tam_ad"), str):
            parts = [
                str(node[k]).strip()
                for k in ("tam_ad", "kunye", "nisbe", "lakap")
                if isinstance(node.get(k), str) and str(node[k]).strip()
            ]
            if len(parts) > 1:
                add_narrator(" ".join(parts), arac)

        for key, val in node.items():
            if isinstance(val, str):
                if key in _NARRATOR_KEYS:
                    add_narrator(val, arac)
                elif key in _CERH_KEYS or (key == "metin" and arac == "search_rical"):
                    add_cerh(val, arac)
                elif key in _HADIS_TEXT_KEYS:
                    add_hadis(val, arac)
            elif isinstance(val, list):
                if key in _NARRATOR_LIST_KEYS:
                    for elem in val:
                        if isinstance(elem, str):
                            add_narrator(elem, arac)
                        else:
                            walk(elem, arac)
                else:
                    walk(val, arac)
            elif isinstance(val, dict):
                walk(val, arac)

    for call in tool_calls:
        arac = str(call.get("arac") or call.get("tool") or call.get("name") or "unknown")
        cikti = call.get("cikti") if "cikti" in call else (call.get("output") if "output" in call else call.get("result"))
        if cikti is not None:
            walk(cikti, arac)

    return {
        "ravi": narrators,
        "cerh_tadil": cerh_items,
        "hadis_metin": hadis_texts,
    }


def _looks_like_cerh(text: str) -> bool:
    norm = normalize_name(text)
    if not norm:
        return False
    for kw in _CERH_KEYWORDS:
        if kw == norm or f" {kw} " in f" {norm} ":
            return True
    return False


def _looks_like_narrator(text: str) -> bool:
    return bool(_NARRATOR_PATTERN.search(text))


def _is_subsequence(needle: list[str], haystack: list[str]) -> bool:
    it = iter(haystack)
    return all(tok in it for tok in needle)


def _match_narrator(norm: str, evidence: list[dict[str, str]]) -> dict[str, str] | None:
    """Normalize ravi adını araç çıktısındaki ravi kayıtlarıyla eşler."""
    claim_tokens = [t for t in norm.split() if t not in _CONNECTOR_TOKENS]
    if not claim_tokens:
        return None

    for item in evidence:
        ev_norm = item["norm"]
        # 1. Tam eşleşme
        if norm == ev_norm:
            return item

        # 2. Çok kelimeli ravi adlarında sıralı kelime alt-dizisi eşleşmesi
        #    (ör. "يحيى بن سعيد الأنصاري" -> "يحيى بن سعيد بن قيس الأنصاري")
        if len(claim_tokens) >= 2:
            ev_tokens = [t for t in ev_norm.split() if t not in _CONNECTOR_TOKENS]
            if _is_subsequence(claim_tokens, ev_tokens):
                return item
    return None


def _match_cerh(norm: str, evidence: list[dict[str, str]]) -> dict[str, str] | None:
    """Normalize cerh-ta'dîl alıntısını araç çıktısındaki lafız/pasajlarla eşler."""
    for item in evidence:
        ev_norm = item["norm"]
        if norm == ev_norm:
            return item
        # Kelime sınırlarında birebir alt ifade (ör. uzun Takrîb/Tehzîb pasajından alıntı)
        if f" {norm} " in f" {ev_norm} ":
            return item
    return None


def _split_md_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_md_separator(line: str) -> bool:
    cells = _split_md_row(line)
    return bool(cells) and all(bool(re.fullmatch(r":?-{2,}:?", c)) for c in cells)


def _clean_md_cell(cell: str) -> str:
    cleaned = re.sub(r"[*_`~]", "", cell).strip()
    # Çevreleyen tırnakları temizle
    cleaned = cleaned.strip('"\'«»“”‘’').strip()
    return cleaned


def extract_claims(
    report_text: str,
    hadis_evidence: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Markdown rapordan tekilleştirilmiş ravi adlarını ve cerh-ta'dîl alıntılarını çıkarır."""
    hadis_ev = hadis_evidence or []
    seen: dict[tuple[str, str], dict[str, Any]] = {}

    def record_claim(tur: str, raw: str, line_no: int) -> None:
        raw_clean = raw.strip(" \t،,.:؛()[]*_`")
        if tur == "ravi":
            raw_clean = _strip_leading_sigha(raw_clean)
        norm = normalize_name(raw_clean)
        if not norm or not _HAS_ARABIC_RE.search(raw_clean):
            return
        if norm in _STOP_PHRASES or norm in _PURE_SIGHAS:
            return
        key = (tur, norm)
        if key not in seen:
            seen[key] = {
                "tur": tur,
                "metin": raw_clean,
                "norm": norm,
                "satir": line_no,
                "satirlar": [line_no],
            }
        elif line_no not in seen[key]["satirlar"]:
            seen[key]["satirlar"].append(line_no)

    lines = report_text.splitlines()
    in_code_block = False
    table_col_types: list[str | None] | None = None

    for idx, line in enumerate(lines):
        line_no = idx + 1
        stripped = line.strip()

        if stripped.startswith("```"):
            in_code_block = not in_code_block
            table_col_types = None
            continue
        if in_code_block:
            continue

        # Markdown tablo başlığı tespiti
        if "|" in stripped and idx + 1 < len(lines) and _is_md_separator(lines[idx + 1]):
            headers = [_clean_md_cell(h).lower() for h in _split_md_row(stripped)]
            table_col_types = []
            for h in headers:
                if h in _NARRATOR_COL_HEADERS or any(k in h for k in ("ravi", "ravî", "ham isim", "ham ad", "tam ad", "medar", "medâr")):
                    table_col_types.append("ravi")
                elif h in _CERH_COL_HEADERS or any(k in h for k in ("derece", "lafz", "lafız", "cerh", "tadil", "ta'dil")):
                    table_col_types.append("cerh_tadil")
                else:
                    table_col_types.append(None)
            continue

        if table_col_types is not None:
            if _is_md_separator(stripped):
                continue
            if "|" not in stripped:
                table_col_types = None
            else:
                cells = _split_md_row(stripped)
                for col_idx, cell in enumerate(cells):
                    col_type = table_col_types[col_idx] if col_idx < len(table_col_types) else None
                    clean_val = _clean_md_cell(cell)
                    if not clean_val or not _HAS_ARABIC_RE.search(clean_val):
                        continue
                    if col_type == "ravi":
                        if not _looks_like_cerh(clean_val):
                            record_claim("ravi", clean_val, line_no)
                    elif col_type == "cerh_tadil":
                        record_claim("cerh_tadil", clean_val, line_no)
                # Tablo satırında başka tırnaklı alıntılar da olabilir; aşağıda da taranır.

        # 1) Tırnaklı Arapça alıntılar
        quote_spans: list[tuple[int, int]] = []
        for m in _QUOTE_PATTERN.finditer(line):
            quoted = next((g for g in m.groups() if g is not None), "")
            if not _HAS_ARABIC_RE.search(quoted):
                continue
            quote_spans.append(m.span())
            q_norm = normalize_name(quoted)
            if not q_norm or q_norm in _PURE_SIGHAS or q_norm in _STOP_PHRASES:
                continue

            if _looks_like_cerh(quoted):
                record_claim("cerh_tadil", quoted, line_no)
            elif _looks_like_narrator(quoted):
                record_claim("ravi", quoted, line_no)
            elif _match_cerh(q_norm, hadis_ev) is not None:
                # Doğrulanmış hadis metni/isnad alıntısı — cerh-ta'dîl değil
                continue
            else:
                record_claim("cerh_tadil", quoted, line_no)

        # 2) Serbest metindeki Arapça ravi adı kalıpları (cerh-ta'dîl tırnakları hariç)
        for m in _NARRATOR_PATTERN.finditer(line):
            start, end = m.span()
            inside_quote = any(qs <= start and end <= qe for qs, qe in quote_spans)
            candidate = m.group(0)
            if inside_quote and _looks_like_cerh(candidate):
                continue
            record_claim("ravi", candidate, line_no)

    return list(seen.values())


def check_hallucinations(
    report_text: str,
    tool_calls: list[dict[str, Any]],
) -> dict[str, Any]:
    """Rapordaki ravi ve cerh-ta'dîl iddialarını araç çağrı çıktılarına karşı denetler."""
    evidence = build_evidence_index(tool_calls)
    claims = extract_claims(report_text, hadis_evidence=evidence["hadis_metin"])

    bagli: list[dict[str, Any]] = []
    baglanamayan: list[dict[str, Any]] = []
    ozet_tur = {
        "ravi": {"toplam": 0, "bagli": 0, "baglanamayan": 0},
        "cerh_tadil": {"toplam": 0, "bagli": 0, "baglanamayan": 0},
    }

    for claim in claims:
        tur = claim["tur"]
        norm = claim["norm"]
        ozet_tur[tur]["toplam"] += 1

        if tur == "ravi":
            hit = _match_narrator(norm, evidence["ravi"])
        else:
            hit = _match_cerh(norm, evidence["cerh_tadil"])

        if hit is not None:
            ozet_tur[tur]["bagli"] += 1
            bagli.append(
                {
                    "tur": tur,
                    "metin": claim["metin"],
                    "norm": norm,
                    "satir": claim["satir"],
                    "satirlar": claim["satirlar"],
                    "eslesen_arac": hit["arac"],
                    "eslesen_kayit": hit["raw"],
                }
            )
        else:
            ozet_tur[tur]["baglanamayan"] += 1
            neden = (
                "Araç çıktılarında eşleşen ravi kaydı bulunamadı."
                if tur == "ravi"
                else "Araç çıktılarında eşleşen cerh-ta'dîl lafzı veya pasajı bulunamadı."
            )
            baglanamayan.append(
                {
                    "tur": tur,
                    "metin": claim["metin"],
                    "norm": norm,
                    "satir": claim["satir"],
                    "satirlar": claim["satirlar"],
                    "neden": neden,
                }
            )

    toplam = len(claims)
    bagli_sayisi = len(bagli)
    baglanamayan_sayisi = len(baglanamayan)
    oran = 1.0 if toplam == 0 else bagli_sayisi / toplam

    return {
        "toplam_iddia": toplam,
        "bagli_sayisi": bagli_sayisi,
        "baglanamayan_sayisi": baglanamayan_sayisi,
        "bagli_orani": round(oran, 4),
        "hedef": 1.0,
        "gecti_mi": baglanamayan_sayisi == 0,
        "ozet_tur": ozet_tur,
        "bagli": bagli,
        "baglanamayan": baglanamayan,
        "kaynak": "hallucination_check",
    }


def check_hallucinations_files(
    report_path: str | Path,
    tool_log_path: str | Path,
    results_path: str | Path | None = None,
    faz: str = "faz1",
) -> dict[str, Any]:
    """Dosya yollarından raporu ve araç kaydını okuyup halüsinasyon kontrolü çalıştırır."""
    rpath = Path(report_path)
    if not rpath.exists():
        raise HallucinationCheckError(f"Rapor dosyası bulunamadı: {rpath}")
    report_text = rpath.read_text(encoding="utf-8")
    tool_calls = load_tool_calls(tool_log_path)
    result = check_hallucinations(report_text, tool_calls)
    result["rapor_yolu"] = str(rpath)
    result["arac_kayit_yolu"] = str(tool_log_path)

    if results_path is not None:
        timestamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        append_results_csv(
            [
                {
                    "tarih": timestamp,
                    "faz": faz,
                    "git_commit": get_git_commit(),
                    "metrik": "halusinasyon_bagli_orani",
                    "deger": f"{result['bagli_orani']:.4f}",
                    "hedef": "1.0000",
                    "gecti_mi": "true" if result["gecti_mi"] else "false",
                    "n": result["toplam_iddia"],
                }
            ],
            results_path,
        )
        result["results_csv"] = str(results_path)

    return result


def _format_human(result: dict[str, Any]) -> str:
    durum = "GEÇTİ (%100 bağlı)" if result["gecti_mi"] else "BAŞARISIZ (bağlanamayan iddia var)"
    lines = [
        f"Halüsinasyon Kontrolü: {durum}",
        f"Toplam iddia: {result['toplam_iddia']} | Bağlı: {result['bagli_sayisi']} | "
        f"Bağlanamayan: {result['baglanamayan_sayisi']} | Oran: {result['bagli_orani'] * 100:.2f}%",
        f"  - Ravi: {result['ozet_tur']['ravi']['bagli']}/{result['ozet_tur']['ravi']['toplam']} bağlı",
        f"  - Cerh-ta'dîl: {result['ozet_tur']['cerh_tadil']['bagli']}/{result['ozet_tur']['cerh_tadil']['toplam']} bağlı",
    ]
    if result["baglanamayan"]:
        lines.append("Bağlanamayan iddialar:")
        for item in result["baglanamayan"]:
            lines.append(
                f"  - [{item['tur']}] satır {item['satir']}: {item['metin']} ({item['neden']})"
            )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Rapordaki ravi adlarını ve cerh-ta'dîl alıntılarını araç çağrı kayıtlarına karşı denetler."
    )
    p.add_argument("report", help="Markdown rapor dosya yolu")
    p.add_argument("tool_log", help="JSONL araç çağrı kaydı dosya yolu")
    p.add_argument("--json", action="store_true", dest="as_json", help="JSON biçiminde yazdır")
    p.add_argument(
        "--results",
        default=None,
        help=f"İsteğe bağlı: sonucu CSV'ye ekle (ör. {DEFAULT_RESULTS})",
    )
    p.add_argument("--faz", default="faz1", help="CSV kaydı için faz etiketi (varsayılan: faz1)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = check_hallucinations_files(
            args.report,
            args.tool_log,
            results_path=args.results,
            faz=args.faz,
        )
    except HallucinationCheckError as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(_format_human(result))
    return 0 if result["gecti_mi"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
