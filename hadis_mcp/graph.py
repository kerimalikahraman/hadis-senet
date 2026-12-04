"""Tarik ağacı (isnad çizgesi), medâr analizi ve Mermaid / Graphviz DOT üretimi.

Çizge yön sözleşmesi:
    - Düğümler: çözülmüş raviler için ``ravi_id`` (``int``); çözülememiş halkalar için
      ``"unresolved:<hadith_id>:<sira>"`` (``str``).
    - Kenarlar: rivayet akış yönünde ``hoca -> talebe`` (``sira+1 -> sira``).
      Bu yönde medâr (birden çok tarikin dallandığı ortak ravi) ``out_degree >= 2``
      özelliğiyle doğal biçimde ortaya çıkar ve Mermaid ``flowchart TD`` yukarıdan
      aşağıya sahabeden musannifin hocasına doğru okunur.
"""
from __future__ import annotations

from typing import Any

import networkx as nx


def _safe_node_token(node: int | str) -> str:
    """Mermaid ve DOT için güvenli ASCII düğüm tanımlayıcısı üretir."""
    if isinstance(node, int):
        return f"R{node}"
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in str(node))
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"N_{cleaned}"
    return cleaned


def _sanitize_mermaid_label(text: str) -> str:
    return (
        text.replace('"', "'")
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("<", "(")
        .replace(">", ")")
        .strip()
    )


def _escape_dot_label(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "")


def _node_sort_key(node: int | str) -> tuple[int, int, str]:
    if isinstance(node, int):
        return (0, node, "")
    return (1, 0, str(node))


def build_tarik_digraph(
    tarik_chains: list[dict[str, Any]],
    narrator_meta: dict[int, dict[str, Any]] | None = None,
) -> nx.DiGraph:
    """Birden çok hadis rivayetinin ``isnad_link`` zincirlerini NetworkX DiGraph'ta birleştirir.

    Parametreler:
        tarik_chains: Her biri ``hadith_id`` ve ``sira`` artan ``halkalar`` listesi taşıyan kayıtlar.
            Halka biçimi: ``{"sira": int, "ravi_id": int | None, "ham_ad": str, "sigha": str | None}``.
        narrator_meta: ``ravi_id -> {tam_ad, vefat, tabaka, sehir, kaynak}`` sözlüğü.

    Döner:
        Yönü ``hoca -> talebe`` olan ``nx.DiGraph``.
    """
    meta = narrator_meta or {}
    graph = nx.DiGraph()

    for chain in tarik_chains:
        hadith_id = chain["hadith_id"]
        zincir_no = int(chain.get("zincir_no", 0))
        tarik_key = (hadith_id, zincir_no)
        halkalar = sorted(chain.get("halkalar") or [], key=lambda h: h["sira"])
        if not halkalar:
            continue

        node_keys: list[int | str] = []
        for h in halkalar:
            ravi_id = h.get("ravi_id")
            if ravi_id is not None:
                key: int | str = int(ravi_id)
                info = meta.get(int(ravi_id), {})
                tam_ad = info.get("tam_ad") or h.get("ham_ad") or f"Ravi {ravi_id}"
                cozulmus = True
            else:
                key = (
                    f"unresolved:{hadith_id}:{h['sira']}"
                    if zincir_no == 0
                    else f"unresolved:{hadith_id}:{zincir_no}:{h['sira']}"
                )
                info = {}
                tam_ad = h.get("ham_ad") or "Çözülemeyen halka"
                cozulmus = False

            node_keys.append(key)

            if not graph.has_node(key):
                graph.add_node(
                    key,
                    ravi_id=int(ravi_id) if ravi_id is not None else None,
                    tam_ad=tam_ad,
                    vefat=info.get("vefat"),
                    tabaka=info.get("tabaka"),
                    sehir=info.get("sehir"),
                    kaynak=info.get("kaynak"),
                    cozulmus=cozulmus,
                    hadith_ids={hadith_id},
                    tarik_keys={tarik_key},
                    siralar=[h["sira"]],
                )
            else:
                nd = graph.nodes[key]
                nd["hadith_ids"].add(hadith_id)
                nd["tarik_keys"].add(tarik_key)
                nd["siralar"].append(h["sira"])

        # Kenarlar: hoca (sira i+1) -> talebe (sira i)
        for i in range(len(halkalar) - 1):
            talebe_node = node_keys[i]
            hoca_node = node_keys[i + 1]
            if hoca_node == talebe_node:
                continue
            sigha = halkalar[i + 1].get("sigha")

            if not graph.has_edge(hoca_node, talebe_node):
                graph.add_edge(
                    hoca_node,
                    talebe_node,
                    hadith_ids={hadith_id},
                    tarik_keys={tarik_key},
                    sighalar=[sigha] if sigha else [],
                    agirlik=1,
                )
            else:
                ed = graph.edges[hoca_node, talebe_node]
                ed["hadith_ids"].add(hadith_id)
                ed["tarik_keys"].add(tarik_key)
                if sigha and sigha not in ed["sighalar"]:
                    ed["sighalar"].append(sigha)
                ed["agirlik"] = len(ed["tarik_keys"])

    return graph


def _node_tarik_keys(nd: dict[str, Any]) -> set[tuple[int, int]]:
    tkeys = nd.get("tarik_keys")
    if tkeys is not None:
        return set(tkeys)
    return {(int(hid), 0) for hid in (nd.get("hadith_ids") or ())}


def find_medar_candidates(graph: nx.DiGraph) -> list[dict[str, Any]]:
    """Birden çok tarikin birleştiği/dallandığı en yakın ortak ravi (medâr) adaylarını hesaplar.

    Aynı rivayetin farklı zincirleri (tahvîl / mütâbaat; farklı ``(hadith_id, zincir_no)``)
    ayrı tarik sayılır.

    Öncelik kuralı:
        1. Birincil (klasik *medârü'l-hadîs*): ``tarik_sayisi >= 2`` ve ``out_degree >= 2``
           (birden çok tarik bu raviden farklı talebelere dallanıyor). Sıralama:
           daha çok tarik -> daha çok farklı talebe -> musannife daha yakın (küçük ``min_sira``).
        2. İkincil (dallanan düğüm yoksa): ``tarik_sayisi >= 2`` olan ortak düğümler içinde
           önce ``in_degree >= 2`` (farklı hocalardan birleşim), yoksa musannife en yakın ortak ravi.
    """
    all_tariks: set[tuple[int, int]] = set()
    for _, nd in graph.nodes(data=True):
        all_tariks.update(_node_tarik_keys(nd))
    if len(all_tariks) < 2:
        return []

    branching: list[dict[str, Any]] = []
    shared_non_branching: list[dict[str, Any]] = []

    for node, nd in graph.nodes(data=True):
        if not nd.get("cozulmus") or nd.get("ravi_id") is None:
            continue
        tarik_keys = sorted(_node_tarik_keys(nd))
        tarik_sayisi = len(tarik_keys)
        if tarik_sayisi < 2:
            continue
        hadith_ids = sorted(nd.get("hadith_ids") or {h for h, _ in tarik_keys})

        out_deg = graph.out_degree(node)
        in_deg = graph.in_degree(node)
        siralar = nd.get("siralar") or [0]
        min_sira = min(siralar)

        item = {
            "ravi_id": nd["ravi_id"],
            "tam_ad": nd["tam_ad"],
            "vefat": nd.get("vefat"),
            "tabaka": nd.get("tabaka"),
            "tarik_sayisi": tarik_sayisi,
            "hadith_idler": hadith_ids,
            "tarik_anahtarlari": [{"hadith_id": h, "zincir_no": z} for h, z in tarik_keys],
            "talebe_sayisi": out_deg,
            "hoca_sayisi": in_deg,
            "min_sira": min_sira,
            "kaynak": nd.get("kaynak"),
        }
        if out_deg >= 2:
            branching.append(item)
        else:
            shared_non_branching.append(item)

    if branching:
        branching.sort(
            key=lambda x: (
                -x["tarik_sayisi"],
                -x["talebe_sayisi"],
                x["min_sira"],
                x["ravi_id"],
            )
        )
        results: list[dict[str, Any]] = []
        for idx, item in enumerate(branching):
            tur = "ana_medar" if idx == 0 else "feri_medar"
            gerekce = (
                f"{item['tarik_sayisi']} tarik bu ravide birleşip "
                f"{item['talebe_sayisi']} farklı talebeye dallanıyor "
                f"(en yakın ortak dallanma noktası, min_sira={item['min_sira']})."
            )
            results.append({**item, "tur": tur, "gerekce": gerekce})
        return results

    if not shared_non_branching:
        return []

    # Dallanma (out_degree >= 2) yoksa, birleşim (in_degree >= 2) veya en yakın ortak ravi
    converging = [x for x in shared_non_branching if x["hoca_sayisi"] >= 2]
    if converging:
        converging.sort(
            key=lambda x: (
                -x["tarik_sayisi"],
                -x["hoca_sayisi"],
                x["min_sira"],
                x["ravi_id"],
            )
        )
        return [
            {
                **item,
                "tur": "birlesim_noktasi",
                "gerekce": (
                    f"Farklı talebelere dallanan düğüm yok; {item['tarik_sayisi']} tarik "
                    f"{item['hoca_sayisi']} farklı hocadan bu ravide birleşiyor "
                    f"(min_sira={item['min_sira']})."
                ),
            }
            for item in converging
        ]

    shared_non_branching.sort(
        key=lambda x: (-x["tarik_sayisi"], x["min_sira"], x["ravi_id"])
    )
    top = shared_non_branching[0]
    return [
        {
            **top,
            "tur": "ortak_ravi",
            "gerekce": (
                f"Tarikler arasında dallanma tespit edilmedi; {top['tarik_sayisi']} tarikte "
                f"geçen musannife en yakın ortak ravi (min_sira={top['min_sira']})."
            ),
        }
    ]


def to_mermaid(
    graph: nx.DiGraph,
    medar_ids: set[int] | None = None,
) -> str:
    """Tarik çizgesinden geçerli Mermaid ``flowchart TD`` diyagramı üretir."""
    medar_set = set(medar_ids or ())
    lines = ["flowchart TD"]

    if graph.number_of_nodes() == 0:
        lines.append('    EMPTY["Tarik zinciri bulunamadı"]')
        return "\n".join(lines)

    medar_tokens: list[str] = []
    for node in sorted(graph.nodes(), key=_node_sort_key):
        nd = graph.nodes[node]
        token = _safe_node_token(node)
        ad = _sanitize_mermaid_label(str(nd.get("tam_ad") or node))
        vefat = nd.get("vefat")
        etiket = f"{ad} (v. {vefat})" if vefat is not None else ad
        if nd.get("ravi_id") in medar_set:
            etiket = f"{etiket} [MEDAR]"
            medar_tokens.append(token)
        lines.append(f'    {token}["{etiket}"]')

    edges = sorted(
        graph.edges(data=True),
        key=lambda e: (_node_sort_key(e[0]), _node_sort_key(e[1])),
    )
    for u, v, ed in edges:
        u_tok = _safe_node_token(u)
        v_tok = _safe_node_token(v)
        sighalar = ed.get("sighalar") or []
        if sighalar:
            edge_label = _sanitize_mermaid_label(" / ".join(sighalar))
            lines.append(f'    {u_tok} -->|"{edge_label}"| {v_tok}')
        else:
            lines.append(f"    {u_tok} --> {v_tok}")

    if medar_tokens:
        lines.append("    classDef medar fill:#ffe082,stroke:#e65100,stroke-width:2px;")
        lines.append(f"    class {','.join(medar_tokens)} medar;")

    return "\n".join(lines)


def to_dot(
    graph: nx.DiGraph,
    medar_ids: set[int] | None = None,
) -> str:
    """Tarik çizgesinden geçerli Graphviz DOT (``digraph``) çıktısı üretir."""
    medar_set = set(medar_ids or ())
    lines = [
        "digraph tarik_tree {",
        "    rankdir=TB;",
        '    node [shape=box];',
    ]

    for node in sorted(graph.nodes(), key=_node_sort_key):
        nd = graph.nodes[node]
        token = _safe_node_token(node)
        ad = _escape_dot_label(str(nd.get("tam_ad") or node))
        vefat = nd.get("vefat")
        label = f"{ad}\\n(v. {vefat})" if vefat is not None else ad
        if nd.get("ravi_id") in medar_set:
            label = f"{label}\\n[MEDAR]"
            lines.append(
                f'    {token} [label="{label}", style="filled", fillcolor="#ffe082", penwidth=2];'
            )
        else:
            lines.append(f'    {token} [label="{label}"];')

    edges = sorted(
        graph.edges(data=True),
        key=lambda e: (_node_sort_key(e[0]), _node_sort_key(e[1])),
    )
    for u, v, ed in edges:
        u_tok = _safe_node_token(u)
        v_tok = _safe_node_token(v)
        sighalar = ed.get("sighalar") or []
        agirlik = ed.get("agirlik", 1)
        if sighalar:
            edge_label = _escape_dot_label(" / ".join(sighalar))
            lines.append(
                f'    {u_tok} -> {v_tok} [label="{edge_label}", penwidth={min(agirlik, 4)}];'
            )
        else:
            lines.append(f"    {u_tok} -> {v_tok} [penwidth={min(agirlik, 4)}];")

    lines.append("}")
    return "\n".join(lines)
