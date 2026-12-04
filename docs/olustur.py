"""GitHub Pages tanıtım sayfasını (docs/index.html) veri tabanındaki gerçek çıktıyla üretir.

Sayfadaki isnad örneği ve rakamlar elle yazılmaz: analyze_isnad(1) (Buhârî 1) ve tablo sayımlarından gelir.
Çalıştırma:  .venv/bin/python -m docs.olustur   (HADIS_DB ya da data/processed/hadis.db)
"""
from __future__ import annotations

import json
from pathlib import Path

from hadis_mcp import db
from hadis_mcp.tools.analyze_isnad import analyze_isnad

DOCS = Path(__file__).resolve().parent


def veri(conn) -> dict:
    hid = conn.execute("SELECT id FROM hadith WHERE kitap = 'bukhari' AND no = '1'").fetchone()[0]
    r = analyze_isnad(hid, conn=conn)
    halkalar = []
    for h in r["zincir"]:
        v, d = h["ravi"] or {}, h["takrib_derecesi"] or {}
        halkalar.append({
            "sira": h["sira"], "ham_ad": h["ham_ad"], "sigha": h["sigha"], "ravi_id": v.get("ravi_id"),
            "tam_ad": v.get("tam_ad"), "kunye": v.get("kunye"), "vefat": v.get("vefat"), "dogum": v.get("dogum"),
            "tabaka": v.get("tabaka"), "sehir": v.get("sehir"), "lafz": d.get("lafz"), "derece_kodu": d.get("derece_kodu"),
            "mertebe": d.get("mertebe"), "cilt": d.get("cilt"), "sayfa": d.get("sayfa"), "guven": h["guven_skoru"],
        })
    baglar = [{"talebe": x["sira_talebe"], "hoca": x["sira_hoca"], "sigha": x["sigha"], "durum": x["durum"],
               "kurallar": x["tetiklenen_kurallar"], "gerekceler": x["gerekceler"]} for x in r["ittisal"]]
    q = lambda s: conn.execute(s).fetchone()[0]
    stat = {"rivayet": q("SELECT count(*) FROM hadith"), "kitap": q("SELECT count(DISTINCT kitap) FROM hadith"),
            "ravi": q("SELECT count(*) FROM narrator"), "halka": q("SELECT count(*) FROM isnad_link"),
            "ayet": q("SELECT count(*) FROM ayet"), "meal": q("SELECT count(*) FROM meal_kaynak")}
    return {"hadis": {"kitap": "bukhari", "no": "1", "isnad_ham": r["zincirler_ozeti"][0]["isnad_ham"]},
            "halkalar": halkalar, "baglar": baglar, "kaynak": r["kaynak"], "not": r["not"], "stat": stat}


_ARAP_HAREKE = "".join(chr(c) for c in range(0x064B, 0x0653)) + "\u0670"


def _sade(s: str) -> str:
    return "".join(ch for ch in s if ch not in _ARAP_HAREKE)


def _x(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_DESEN = (
    '<pattern id="p" width="80" height="80" patternUnits="userSpaceOnUse"><g fill="none" stroke="#d9b45f" '
    'stroke-width=".8" opacity=".14"><path d="M40 4l10.4 15.2L68 16l-3.2 17.6L80 40l-15.2 6.4L68 64l-17.6-3.2L40 76 '
    '29.6 60.8 12 64l3.2-17.6L0 40l15.2-6.4L12 16l17.6 3.2z"/><path d="M40 20l6 14 14 6-14 6-6 14-6-14-14-6 14-6z"/>'
    '</g></pattern>'
)
_AR = "Amiri, 'Noto Naskh Arabic', 'Scheherazade New', 'Traditional Arabic', serif"
_SERIF = "Fraunces, Georgia, 'Times New Roman', serif"
_SANS = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"


def banner_svg(d: dict) -> str:
    s = d["stat"]
    tr = lambda n: f"{n:,}".replace(",", ".")
    rakamlar = [(tr(s["rivayet"]), "rivayet"), (str(s["kitap"]), "hadis kitabı"), (tr(s["ravi"]), "ravi"),
                (tr(s["ayet"]), "ayet"), (str(s["meal"]), "meal")]
    kutular = "".join(
        f'<text x="{90 + i * 150}" y="300" font-family="{_SERIF}" font-size="30" font-weight="700" fill="#d9b45f">{v}</text>'
        f'<text x="{90 + i * 150}" y="324" font-family="{_SANS}" font-size="14" fill="#a99f89">{l}</text>'
        for i, (v, l) in enumerate(rakamlar))
    zincir = ""
    for i, h in enumerate(d["halkalar"]):
        y = 58 + i * 46
        zincir += (f'<rect x="900" y="{y}" width="300" height="34" rx="8" fill="#10241f" stroke="#d9b45f" stroke-opacity=".35"/>'
                   f'<text x="1186" y="{y + 23}" text-anchor="end" font-family="{_AR}" font-size="18" fill="#f6f1e6">'
                   f'{_x(" ".join(_sade(h["ham_ad"]).split()[:3]))}</text>'
                   f'<text x="914" y="{y + 22}" font-family="monospace" font-size="11" fill="#d9b45f">ö. {h["vefat"]} · T{h["tabaka"]}</text>')
        if i < len(d["halkalar"]) - 1:
            zincir += f'<line x1="1050" y1="{y + 34}" x2="1050" y2="{y + 46}" stroke="#d9b45f" stroke-opacity=".6"/>'
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="380" viewBox="0 0 1280 380">
<defs>{_DESEN}<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#10241f"/><stop offset="1" stop-color="#1b3a32"/></linearGradient></defs>
<rect width="1280" height="380" rx="18" fill="url(#g)"/><rect width="1280" height="380" rx="18" fill="url(#p)"/>
<text x="90" y="88" font-family="{_AR}" font-size="30" fill="#d9b45f">علم الإسناد</text>
<text x="90" y="160" font-family="{_SERIF}" font-size="68" font-weight="700" fill="#f6f1e6">Hadis Senet</text>
<text x="90" y="204" font-family="{_SANS}" font-size="21" fill="#cfc6b2">İsnad analizi için MCP sunucusu · hüküm vermez, kanıtı kaynağıyla sunar</text>
<line x1="90" y1="244" x2="820" y2="244" stroke="#d9b45f" stroke-opacity=".3"/>
{kutular}
<rect x="884" y="40" width="332" height="300" rx="14" fill="#ffffff" fill-opacity=".04" stroke="#d9b45f" stroke-opacity=".25"/>
{zincir}
</svg>
"""


def isnad_svg(d: dict) -> str:
    H, B = d["halkalar"], d["baglar"]
    n = len(H) + 2  # musannif + halkalar + Resûlullah
    kw, ara, x0 = 132, 46, 24
    W = x0 * 2 + n * kw + (n - 1) * ara
    hucreler = [("البخاري", "musannif", None, "src")] + [
        (_sade(h["ham_ad"]), f'ö. {h["vefat"]} · tabaka {h["tabaka"]}', h["derece_kodu"], "ravi") for h in H
    ] + [("رسول الله", "isnadın sonu", None, "son")]
    sighalar = [H[0]["sigha"]] + [H[i + 1]["sigha"] for i in range(len(H) - 1)] + ["سمعت"]
    durumlar = [None] + [b["durum"] for b in B] + [None]
    parca = []
    kesik = ' stroke-dasharray="5 4"'
    for k, (ad, alt, mertebe, tur) in enumerate(hucreler):
        x = W - x0 - (k + 1) * kw - k * ara  # sağdan sola
        dolgu, cizgi, yazi = {"src": ("#fffdf8", "#dcd2bd", "#10241f"), "ravi": ("#f6f1e6", "#dcd2bd", "#10241f"),
                              "son": ("#10241f", "#10241f", "#d9b45f")}[tur]
        parca.append(f'<rect x="{x}" y="70" width="{kw}" height="118" rx="12" fill="{dolgu}" stroke="{cizgi}" stroke-width="1.5"'
                     f'{kesik if tur == "src" else ""}/>')
        kel = ad.split()
        yari = (len(kel) + 1) // 2
        satirlar = [" ".join(kel[:yari]), " ".join(kel[yari:])] if len(kel) > 2 else [ad]
        for j, s in enumerate(satirlar):
            parca.append(f'<text x="{x + kw / 2}" y="{108 + j * 24 - (12 if len(satirlar) > 1 else 0)}" text-anchor="middle" '
                         f'font-family="{_AR}" font-size="19" fill="{yazi}">{_x(s)}</text>')
        parca.append(f'<text x="{x + kw / 2}" y="150" text-anchor="middle" font-family="{_SANS}" font-size="11.5" '
                     f'fill="{"#a99f89" if tur == "son" else "#6a6355"}">{alt}</text>')
        if mertebe is not None:
            parca.append(f'<rect x="{x + kw / 2 - 38}" y="160" width="76" height="18" rx="9" fill="#e2efe8"/>'
                         f'<text x="{x + kw / 2}" y="173" text-anchor="middle" font-family="{_SANS}" font-size="10.5" '
                         f'font-weight="600" fill="#1f6b52">mertebe {mertebe}</text>')
            parca.append(f'<circle cx="{x + kw / 2}" cy="70" r="10" fill="#10241f"/><text x="{x + kw / 2}" y="74" '
                         f'text-anchor="middle" font-family="monospace" font-size="10" fill="#d9b45f">{k - 1}</text>')
        if k < n - 1:
            xa = x - ara
            renk = "#1f6b52" if durumlar[k] == "uygun" else ("#b5651d" if durumlar[k] else "#c9bfa8")
            parca.append(f'<line x1="{x - 3}" y1="129" x2="{xa + 6}" y2="129" stroke="{renk}" stroke-width="2"/>'
                         f'<path d="M{xa + 2} 129l6-4v8z" fill="{renk}"/>')
            parca.append(f'<text x="{x - ara / 2}" y="118" text-anchor="middle" font-family="{_AR}" '
                         f'font-size="14" fill="#1d3a33">{_x(sighalar[k])}</text>')
    uygun = sum(1 for b in B if b["durum"] == "uygun")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="236" viewBox="0 0 {W} 236">
<rect width="{W}" height="236" rx="16" fill="#fffdf8" stroke="#dcd2bd"/>
<text x="24" y="38" font-family="monospace" font-size="14" fill="#1f6b52" font-weight="700">analyze_isnad(hadith_id=1)</text>
<text x="262" y="38" font-family="{_SANS}" font-size="14" fill="#6a6355">Buhârî 1 · {uygun}/{len(B)} bağlantı uygun · {sum(1 for h in H if h["guven"] == 1)}/{len(H)} kesin eşleşme</text>
{"".join(parca)}
<text x="24" y="218" font-family="{_SANS}" font-size="12" fill="#6a6355">Kaynak: {_x(", ".join(d["kaynak"]))} · {_x(d["not"])}</text>
</svg>
"""


def main() -> None:
    conn = db.connect()
    try:
        d = veri(conn)
    finally:
        conn.close()
    sablon = (DOCS / "index.template.html").read_text(encoding="utf-8")
    js = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
    (DOCS / "index.html").write_text(sablon.replace("__ORNEK__", js), encoding="utf-8")
    (DOCS / "assets").mkdir(exist_ok=True)
    (DOCS / "assets" / "banner.svg").write_text(banner_svg(d), encoding="utf-8")
    (DOCS / "assets" / "isnad-ornegi.svg").write_text(isnad_svg(d), encoding="utf-8")
    print("docs/index.html ve docs/assets/*.svg yazıldı:", d["stat"])


if __name__ == "__main__":
    main()
