"""OpenITI mARkdown hadis kitaplarını (no, tam_ham, bab) satırlarına ayırır.

OpenITI metinleri tek parça kitap metnidir; rivayet sınırı kitaptaki hadis
numarasından çıkarılır.

Satır biçimi:

* ``# <no> ...`` (JK nüshaları) veya ``# <no> - ...`` (Sham19Y nüshaları) yeni
  rivayet adayıdır.
* ``~~`` ile başlayan satırlar ve numarasız ``# `` paragrafları önceki rivayetin
  devamıdır.
* ``### |`` başlıkları kitap/bâb başlığıdır; en son görülen başlık ``bab`` olur.
  ``# <no> باب ...`` satırları da bâb başlığı sayılır (Beyhakî).

Numara dizisi (``_select_starts``): bir aday ancak dizinin devamıysa rivayet
başlatır (önceki < no ≤ önceki + 60, ya da sonraki iki aday no'yu tutarlı biçimde
izliyorsa daha büyük sıçrama). Böylece dipnot numaraları (``# 1 - ...``) ve sayfa
sonunda tekrarlanan numara (aynı no iki kez) yeni rivayet sayılmaz, önceki
rivayetin devamı olur. ``492492`` gibi yapışık tekrar ``492`` olarak okunur.
Numara 1'e dönüp tutarlı biçimde devam ederse (Dârekutnî'de bâb bazında
numaralama, Taberânî el-Kebîr'in bazı ciltleri) yeni bölüm başlar ve no
``<bölüm>:<no>`` olarak yazılır. Numara uydurulmaz.

Temizlenen işaretler (metin içeriği değildir): ``PageVxxPyyy`` sayfa işaretleri,
``msNNNN`` kilometre taşları, ``@ NN`` atıfları, dipnot numaraları, İbn Balbân
nüshasındaki ``[65:2]`` takâsîm atıfları, JK nüshalarının isnad/metin ayıracı
``*``, ``\\`` ve köşeli parantezler (içerik korunur). Latin rakamları hadis
metninde yer almaz (Arapça sayılar kelimeyle yazılır) ve silinir.
"""
from __future__ import annotations

import re
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.hadith_split import SplitResult, MutabaatBlock, clean_raw_text, split_hadith
from hadis_mcp.normalize import normalize_name

_HEADER_END = "#META#Header#End#"

_START = re.compile(r"^# (\d+)(?:\s*-\s*|\s+|$)")
_DUP_BRACKET = re.compile(r"^# \[\d+\]")  # İhsân nüshasında tekrar eden numara satırı
_BAB_AFTER_NO = re.compile(r"^(?:باب|كتاب|جماع أبواب|أبواب)\b")

_PAGE = re.compile(r"PageV\d+P\d+")
_MS = re.compile(r"\bms\d+\b")
_AT_REF = re.compile(r"@ ?\d+")
_TAQASIM = re.compile(r"\[\d+:\d+\]")
_FOOTNOTE_PAREN = re.compile(r"\(\s*\d+\s*\)")
_DIGITS = re.compile(r"\d+\.?")
_HEADING = re.compile(r"^###\s*\|+\s*(?:AUTO\s+)?(.*)$")
_WS = re.compile(r"\s+")

MAX_STEP = 60


def _clean_fragment(text: str) -> str:
    text = _PAGE.sub(" ", text)
    text = _MS.sub(" ", text)
    text = _FOOTNOTE_PAREN.sub(" ", text)
    text = _AT_REF.sub(" ", text)
    text = _TAQASIM.sub(" ", text)
    text = _DIGITS.sub(" ", text)
    for ch in "*[]\\|&":
        text = text.replace(ch, " ")
    text = text.replace("( )", " ")
    return _WS.sub(" ", text).strip()


def _clean_heading(text: str) -> str | None:
    text = _clean_fragment(text).strip(" ()-|")
    if not text or text.upper().startswith("PARATEXT"):
        return None
    return text


_INLINE_HEADING = re.compile(r"\|\s*\(?\s*(?=(?:باب|كتاب|أبواب|جماع)\b)")


def _split_inline_heading(body: str) -> tuple[str, str | None]:
    """'... | ( باب ... )' satır içi başlığını ayırır (İbn Huzeyme). Diğer '|' (Bezzâr'da
    matbu satır sonu) metinde kalır ve _clean_fragment tarafından boşluğa çevrilir."""
    m = _INLINE_HEADING.search(body)
    if not m:
        return body, None
    return body[: m.start()], _clean_heading(body[m.end():])


def _collapse_repeat(s: str) -> int:
    """'492492' -> 492, '36392392' gibi düzensizler olduğu gibi kalır."""
    for k in (2, 3):
        if len(s) % k == 0:
            part = s[: len(s) // k]
            if part * k == s:
                return int(part)
    return int(s)


def _select_starts(cands: list[tuple[int, str | int]]) -> dict[int, tuple[int, int]]:
    """Aday (satır, no) listesinden rivayet başlangıçlarını seçer: {satır: (bölüm, no)}.

    Önce yazılı numara denenir; diziye uymazsa yapışık tekrar okuması
    (``_collapse_repeat``) denenir.
    """
    out: dict[int, tuple[int, int]] = {}
    prev = 0
    seg = 0
    raw = [str(n) for _, n in cands]
    vals = [int(r) for r in raw]
    for j, (line_idx, _) in enumerate(cands):
        nxt = vals[j + 1 : j + 3]
        for n in dict.fromkeys((vals[j], _collapse_repeat(raw[j]))):
            consistent = len(nxt) == 2 and n < nxt[0] <= n + 5 and nxt[0] < nxt[1] <= nxt[0] + 5
            if prev < n <= prev + MAX_STEP or (n > prev and consistent):
                out[line_idx] = (seg, n)
                prev = n
                break
            if n <= 3 and n < prev and consistent:
                seg += 1
                out[line_idx] = (seg, n)
                prev = n
                break
    return out


def iter_openiti_rows(path: str | Path):
    """OpenITI dosyasından (no, tam_ham, bab) üretir."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    try:
        body_start = next(i for i, ln in enumerate(lines) if ln.startswith(_HEADER_END)) + 1
    except StopIteration:
        body_start = 0

    cands: list[tuple[int, int]] = []
    bab_lines: set[int] = set()
    for i in range(body_start, len(lines)):
        m = _START.match(lines[i])
        if not m:
            continue
        rest = lines[i][m.end():]
        if _BAB_AFTER_NO.match(rest):
            bab_lines.add(i)
            continue
        cands.append((i, m.group(1)))
    starts = _select_starts(cands)
    multi_seg = any(seg for seg, _ in starts.values())

    seen: dict[str, int] = {}
    cur_no: str | None = None
    cur_parts: list[str] = []
    cur_bab: str | None = None
    bab: str | None = None
    skipping_dup = False

    def flush():
        if cur_no is None:
            return None
        text = clean_raw_text(_clean_fragment(" ".join(cur_parts)))
        if not text:
            return None
        return cur_no, text, cur_bab

    for i in range(body_start, len(lines)):
        line = lines[i].rstrip()
        if not line:
            continue
        m_head = _HEADING.match(line)
        if m_head or i in bab_lines:
            skipping_dup = False
            h = _clean_heading(m_head.group(1) if m_head else _START.sub("", line))
            if h:
                bab = h
            continue
        if i in starts:
            row = flush()
            if row:
                yield row
            seg, n = starts[i]
            no = f"{seg + 1}:{n}" if multi_seg else str(n)
            seen[no] = seen.get(no, 0) + 1
            cur_no = no if seen[no] == 1 else f"{no}_{seen[no]}"
            cur_parts = [line[_START.match(line).end():]]
            cur_bab = bab
            skipping_dup = False
            continue
        if _DUP_BRACKET.match(line):
            skipping_dup = True
            continue
        if line.startswith("~~"):
            body, h = _split_inline_heading(line[2:])
            if h:
                bab = h
            if not skipping_dup and cur_no is not None:
                cur_parts.append(body)
            continue
        m = _START.match(line)
        if m:
            # Seçilmeyen numaralı satır. Aynı ya da yakın numara: sayfa sonunda
            # tekrarlanan numara, rivayetin devamı. Çok küçük numara: dipnot
            # paragrafı (İhsân), atlanır.
            n = int(m.group(1))
            cur_n = int(cur_no.split(":")[-1].split("_")[0]) if cur_no else 0
            if cur_no is not None and n >= cur_n:
                skipping_dup = False
                cur_parts.append(line[m.end():])
            else:
                skipping_dup = True
            continue
        if line.startswith("# "):
            skipping_dup = False
            body, h = _split_inline_heading(line[2:])
            if h:
                bab = h
            if cur_no is not None:
                cur_parts.append(body)
            continue
        if line.startswith("#"):
            continue
        if cur_no is not None and not skipping_dup:
            cur_parts.append(line)

    row = flush()
    if row:
        yield row


# ---------------------------------------------------------------------------
# İsnad/metin ayırma: kısaltmalı sîgalar ve musannif öneki
# ---------------------------------------------------------------------------

# Tek kelimelik kısaltmalar (normalize_name çıktısı) -> tam sîga. Yalnızca ayırma
# girdisinde kullanılır; saklanan metin orijinal kelimeleri taşır (1 kelime = 1 kelime).
_ABBREV_ALWAYS = {
    "ثنا": "حدثنا", "وثنا": "وحدثنا", "ثني": "حدثني", "وثني": "وحدثني",
    "انبا": "انبانا", "وانبا": "وانبانا", "ابنا": "انبانا", "وابنا": "وانبانا",
    "انبانا": "انبانا",
}
# "نا" ve "أنا" metinde de geçer ("أنا" = ben); yalnızca isnad bölgesinde açılır.
_ABBREV_ISNAD_ONLY = {"نا": "حدثنا", "ونا": "وحدثنا", "انا": "اخبرنا", "وانا": "واخبرنا"}
_ISNAD_REGION_END = {"رسول", "النبي", "نبي"}


def _expand_tokens(tokens: list[str]) -> list[str]:
    out: list[str] = []
    in_isnad = True
    for t in tokens:
        key = normalize_name(t)
        if key in _ISNAD_REGION_END:
            in_isnad = False
        if key in _ABBREV_ALWAYS:
            out.append(_ABBREV_ALWAYS[key])
        elif in_isnad and key in _ABBREV_ISNAD_ONLY:
            out.append(_ABBREV_ISNAD_ONLY[key])
        else:
            out.append(t)
    return out


def _strip_prefix(tokens: list[str], prefixes: tuple[tuple[str, ...], ...]) -> int:
    """Musannif/nüsha râvisi önekinin kelime sayısını döndürür (yoksa 0)."""
    norm = [normalize_name(t) for t in tokens[:12]]
    for p in prefixes:
        if tuple(norm[: len(p)]) == p:
            return len(p)
    return 0


def _map_back(s: str | None, exp: list[str], orig: list[str], hint: int = 0) -> tuple[str | None, int]:
    """Genişletilmiş kelime dizisindeki bir parçayı orijinal kelimelere geri çevirir."""
    if s is None:
        return None, hint
    toks = s.split()
    if not toks:
        return s, hint
    n = len(toks)
    for start in list(range(hint, len(exp) - n + 1)) + list(range(0, min(hint, len(exp) - n + 1))):
        if exp[start : start + n] == toks:
            return " ".join(orig[start : start + n]), start + n
    return s, hint


def split_openiti(tam_ham: str, prefixes: tuple[tuple[str, ...], ...] = ()) -> SplitResult:
    """OpenITI rivayetini ayırır. Saklanan isnad/metin orijinal kelimeleri taşır."""
    orig_all = tam_ham.split()
    skip = _strip_prefix(orig_all, prefixes) if prefixes else 0
    orig = orig_all[skip:]
    exp = _expand_tokens(orig)
    res = split_hadith(" ".join(exp))
    isnad, pos = _map_back(res.isnad_ham, exp, orig, 0)
    metin, pos = _map_back(res.metin_ham, exp, orig, pos)
    blocks = []
    for b in res.mutabaat:
        bh, _ = _map_back(b.ham, exp, orig, pos)
        bi, pos = _map_back(b.isnad_ham, exp, orig, pos)
        bn, pos = _map_back(b.not_ham, exp, orig, pos) if b.not_ham else (b.not_ham, pos)
        blocks.append(replace(b, ham=bh, isnad_ham=bi, not_ham=bn))
    return SplitResult(isnad, metin if metin is not None else " ".join(orig), res.rule, tuple(blocks))
