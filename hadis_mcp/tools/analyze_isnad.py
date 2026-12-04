"""İsnad zinciri analizi: ravi kimlikleri, Takrîb dereceleri, ittisal ve en zayıf halka.

Birincil yol:
    ``hadith_id`` verildiğinde veri tabanındaki ``isnad_link`` tablosunu (``sira`` artan:
    0 = musannifin hocası -> sahabe) kullanır.

İkincil / opsiyonel yol:
    ``isnad`` ham metni verildiğinde (veya ``hadith_id`` için ``isnad_link`` boşsa),
    Faz 1 araçları (``parse_isnad`` ve ``resolve_narrator``) mevcutsa AGENTS.md'deki
    sözleşme imzaları üzerinden çağrılır. Modüller henüz yoksa hata fırlatmak yerine
    açıklayıcı bir kanıt sözlüğü döndürülür.

İlkeler:
    - Hiçbir hadis hükmü (sahih/hasen/zayıf) üretilmez; çıktı her zaman
      ``"not": "Bu bir hüküm değildir; kanıt özetidir."`` alanını taşır.
    - Tüm ravi, tarih, derece ve ilişki kanıtları veri tabanından gelir.
    - Belirsiz eşlemeler ve çözülemeyen halkalar gizlenmez, ayrıca işaretlenir.
"""
from __future__ import annotations

import importlib
import sqlite3
from typing import Any

from hadis_mcp import db
from hadis_mcp.derece import DERECELER, lafz_to_kod
from hadis_mcp.tools.check_ittisal import VERI_YOK_ETIKETI, check_ittisal

NOT_METNI: str = "Bu bir hüküm değildir; kanıt özetidir."
# isnad_link.guven_skoru bu eşiğin altındaysa halka belirsiz eşleme olarak işaretlenir.
BELIRSIZ_ESLEME_ESIGI: float = 0.85

_KOD_TO_MERTEBE: dict[int, str] = {d["kod"]: d["mertebe"] for d in DERECELER}


def _optional_import(module_path: str, attr: str):
    """Faz 1 araçlarını yalnızca mevcutsa yükler; modül yoksa None döner."""
    try:
        mod = importlib.import_module(module_path)
    except ModuleNotFoundError as exc:
        if exc.name == module_path:
            return None
        raise
    return getattr(mod, attr, None)


def _fetch_narrator_info(conn: sqlite3.Connection, ravi_id: int) -> dict[str, Any] | None:
    """Ravi bilgisi ve derecelerini getirir (Faz 1 get_narrator varsa onu, yoksa SQL'i kullanır)."""
    get_narrator_fn = _optional_import("hadis_mcp.tools.get_narrator", "get_narrator")
    if callable(get_narrator_fn):
        res = get_narrator_fn(ravi_id, conn=conn)
        if res and res.get("ravi_id") is not None:
            return res

    row = conn.execute(
        """
        SELECT ravi_id, tam_ad, kunye, nisbe, lakap, dogum, vefat, tabaka, sehir, kaynak
        FROM narrator
        WHERE ravi_id = ?
        """,
        (ravi_id,),
    ).fetchone()
    if row is None:
        return None

    grading_rows = conn.execute(
        """
        SELECT munekkid, lafz, derece_kodu, kaynak, cilt, sayfa
        FROM grading
        WHERE ravi_id = ?
        ORDER BY CASE WHEN kaynak = 'takrib' THEN 0 ELSE 1 END, rowid ASC
        """,
        (ravi_id,),
    ).fetchall()

    dereceler = [dict(g) for g in grading_rows]
    data = dict(row)
    data["dereceler"] = dereceler
    return data


def _select_takrib_derece(dereceler: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Ravi dereceleri arasından Takrîb (veya İbn Hacer / ilk kayıt) derecesini seçer."""
    if not dereceler:
        return None

    chosen = None
    for d in dereceler:
        kaynak = (d.get("kaynak") or "").lower()
        munekkid = d.get("munekkid") or ""
        if "takrib" in kaynak or "ابن حجر" in munekkid:
            chosen = d
            break
    if chosen is None:
        chosen = dereceler[0]

    lafz = chosen.get("lafz")
    kod = chosen.get("derece_kodu")
    if kod is None and lafz:
        kod = lafz_to_kod(lafz)

    return {
        "munekkid": chosen.get("munekkid"),
        "lafz": lafz,
        "derece_kodu": kod,
        "mertebe": _KOD_TO_MERTEBE.get(kod) if kod is not None else None,
        "kaynak": chosen.get("kaynak"),
        "cilt": chosen.get("cilt"),
        "sayfa": chosen.get("sayfa"),
    }


def _collect_kaynak(target: set[str], value: Any) -> None:
    if isinstance(value, str) and value.strip():
        target.add(value.strip())
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            _collect_kaynak(target, item)


def _links_from_db(
    conn: sqlite3.Connection, hadith_id: int, zincir_no: int = 0
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT sira, ham_ad, ravi_id, sigha, guven_skoru
        FROM isnad_link
        WHERE hadith_id = ? AND zincir_no = ?
        ORDER BY sira ASC
        """,
        (hadith_id, zincir_no),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for r in rows:
        skor = r["guven_skoru"]
        ravi_id = r["ravi_id"]
        belirsiz = ravi_id is not None and skor is not None and skor < BELIRSIZ_ESLEME_ESIGI
        result.append(
            {
                "sira": r["sira"],
                "ham_ad": r["ham_ad"],
                "sigha": r["sigha"],
                "ravi_id": ravi_id,
                "guven_skoru": skor,
                "belirsiz_esleme": belirsiz,
                "adaylar": [],
            }
        )
    return result


def _fetch_zincirler_ozeti(
    conn: sqlite3.Connection, hadith_id: int
) -> list[dict[str, Any]]:
    """Hadisin hadith_zincir (yoksa isnad_link) tablosundaki tüm zincirlerinin özetini döndürür."""
    link_counts = {
        int(r["zincir_no"]): int(r["cnt"])
        for r in conn.execute(
            "SELECT zincir_no, COUNT(*) AS cnt FROM isnad_link WHERE hadith_id = ? GROUP BY zincir_no",
            (hadith_id,),
        ).fetchall()
    }
    z_rows = conn.execute(
        """
        SELECT zincir_no, tur, isnad_ham, not_ham, kaynak
        FROM hadith_zincir
        WHERE hadith_id = ?
        ORDER BY zincir_no ASC
        """,
        (hadith_id,),
    ).fetchall()
    if z_rows:
        return [
            {
                "zincir_no": int(r["zincir_no"]),
                "tur": r["tur"],
                "halka_sayisi": link_counts.get(int(r["zincir_no"]), 0),
                "isnad_ham": r["isnad_ham"],
                "not_ham": r["not_ham"],
            }
            for r in z_rows
        ]
    # Geriye dönük uyumluluk: hadith_zincir boşsa isnad_link'teki zincir_no'lardan özet üret
    return [
        {
            "zincir_no": zno,
            "tur": "ana" if zno == 0 else "tahvil",
            "halka_sayisi": cnt,
            "isnad_ham": None,
            "not_ham": None,
        }
        for zno, cnt in sorted(link_counts.items())
    ]


def _links_from_raw_isnad(
    conn: sqlite3.Connection,
    isnad_text: str,
    kaynaklar: set[str],
    zincir_no: int = 0,
) -> tuple[list[dict[str, Any]] | None, str | None, list[dict[str, Any]]]:
    """Ham isnad metnini Faz 1 araçlarıyla (varsa) çözümleyip halka listesi üretir."""
    parse_isnad_fn = _optional_import("hadis_mcp.tools.parse_isnad", "parse_isnad")
    resolve_narrator_fn = _optional_import(
        "hadis_mcp.tools.resolve_narrator", "resolve_narrator"
    )
    if not callable(parse_isnad_fn) or not callable(resolve_narrator_fn):
        return (
            None,
            "Ham isnad metni çözümleme için Faz 1 modülleri (parse_isnad / resolve_narrator) mevcut değil.",
            [],
        )

    parsed = parse_isnad_fn(isnad_text)
    _collect_kaynak(kaynaklar, parsed.get("kaynak"))
    all_chains = parsed.get("zincirler") or (
        [parsed["halkalar"]] if parsed.get("halkalar") else []
    )
    ozet = [
        {
            "zincir_no": idx,
            "tur": "ana" if idx == 0 else "tahvil",
            "halka_sayisi": len(ch),
            "isnad_ham": None,
            "not_ham": None,
        }
        for idx, ch in enumerate(all_chains)
    ]
    if zincir_no < 0 or (all_chains and zincir_no >= len(all_chains)):
        return (
            None,
            f"Ham isnadda zincir_no={zincir_no} bulunamadı (toplam {len(all_chains)} zincir).",
            ozet,
        )
    raw_rings = all_chains[zincir_no] if all_chains else []

    resolved_rings: list[dict[str, Any]] = []
    prev_ctx: str | int | None = None

    for idx, ring in enumerate(raw_rings):
        ham_ad = ring["ham_ad"]
        sigha = ring.get("sigha")
        sira = ring.get("sira", idx)
        next_ctx = raw_rings[idx + 1]["ham_ad"] if idx + 1 < len(raw_rings) else None

        res = resolve_narrator_fn(ham_ad, onceki=prev_ctx, sonraki=next_ctx, conn=conn)
        _collect_kaynak(kaynaklar, res.get("kaynak"))
        adaylar = res.get("adaylar") or []
        kesin = bool(res.get("kesin"))

        if not adaylar:
            ravi_id = None
            skor = None
            belirsiz = False
            prev_ctx = ham_ad
        elif kesin:
            top = adaylar[0]
            ravi_id = top["ravi_id"]
            skor = top.get("skor")
            # Kimlik kararını resolve_narrator'ın 'kesin' alanı verir. Skor, komşu halkayla
            # kronolojik uyumsuzluk (olası kopukluk) yüzünden düşük olabilir; o durum ittisal
            # kontrolünde 'kopuk' olarak raporlanır, eşleme belirsizliği sayılmaz.
            belirsiz = False
            prev_ctx = ravi_id
        else:
            # Emin olunmayan eşlemede tek ravi uydurulmaz: aday listesi korunur, belirsiz işaretlenir.
            ravi_id = None
            skor = adaylar[0].get("skor")
            belirsiz = True
            prev_ctx = ham_ad

        resolved_rings.append(
            {
                "sira": sira,
                "ham_ad": ham_ad,
                "sigha": sigha,
                "ravi_id": ravi_id,
                "guven_skoru": skor,
                "belirsiz_esleme": belirsiz,
                "adaylar": adaylar if not kesin else [],
            }
        )

    return resolved_rings, None, ozet


def analyze_isnad(
    hadith_id: int | None = None,
    isnad: str | None = None,
    conn: sqlite3.Connection | None = None,
    zincir_no: int = 0,
) -> dict[str, Any]:
    """Bir hadisin isnad zincirini uçtan uca kanıt bazlı analiz eder.

    Parametreler:
        hadith_id: Veri tabanındaki ``hadith.id`` değeri (birincil yol; ``isnad_link`` kullanır).
        isnad: Ham Arapça isnad metni (opsiyonel yol; Faz 1 ``parse_isnad``/``resolve_narrator`` gerektirir).
        conn: İsteğe bağlı SQLite bağlantısı (None ise HADIS_DB üzerinden açılır).
        zincir_no: İncelenecek zincir numarası (varsayılan ``0`` = ana zincir; tahvîl/mütâbaat için >0).

    Dönen sözlük:
        - ``hadith``: Hadis kimlik bilgileri (``hadith_id`` verilmişse)
        - ``girdi_turu``: ``"isnad_link"`` | ``"ham_isnad"``
        - ``zincir_no``: Analiz edilen zincirin numarası (varsayılan 0)
        - ``zincirler_ozeti``: Hadise ait tüm zincirlerin (ana/tahvil/mutabaat) özeti
        - ``zincir``: Sıralı halkalar, ravi kimlikleri, Takrîb dereceleri (orijinal lafız + kod)
        - ``ittisal``: Ardışık halkalar arası ittisal sonuçları (``talebe -> hoca``)
        - ``en_zayif_halka``: En yüksek ``derece_kodu`` sahibi halka (belirsizlik bayraklarıyla)
        - ``cozulemeyen_halkalar``: ``ravi_id`` çözülemeyen halkalar
        - ``belirsiz_halkalar``: Eşleme güveni düşük veya çok adaylı halkalar
        - ``derecesiz_halkalar``: Çözülen ancak ``grading`` kaydı bulunmayan halkalar
        - ``kopuk_baglantilar`` / ``supheli_baglantilar``: İttisal özet listeleri
        - ``kaynak``: Kullanılan tüm veri tabanı kaynak kimlikleri
        - ``not``: ``"Bu bir hüküm değildir; kanıt özetidir."``
    """
    if hadith_id is None and not (isnad and isnad.strip()):
        raise ValueError("hadith_id veya isnad parametrelerinden en az biri verilmelidir.")

    owns_conn = conn is None
    if owns_conn:
        conn = db.connect()

    try:
        kaynaklar: set[str] = set()
        hadith_meta: dict[str, Any] | None = None
        girdi_turu = "isnad_link"
        raw_links: list[dict[str, Any]] = []
        zincirler_ozeti: list[dict[str, Any]] = []

        if hadith_id is not None:
            h_row = conn.execute(
                "SELECT id, kitap, bab, no, isnad_ham, metin_ham, kaynak FROM hadith WHERE id = ?",
                (hadith_id,),
            ).fetchone()
            if h_row is None:
                return {
                    "hata": f"hadith_id={hadith_id} veri tabanında bulunamadı.",
                    "hadith": None,
                    "zincir_no": zincir_no,
                    "zincirler_ozeti": [],
                    "zincir": [],
                    "ittisal": [],
                    "en_zayif_halka": None,
                    "cozulemeyen_halkalar": [],
                    "belirsiz_halkalar": [],
                    "derecesiz_halkalar": [],
                    "kopuk_baglantilar": [],
                    "supheli_baglantilar": [],
                    "kaynak": [],
                    "not": NOT_METNI,
                }
            hadith_meta = {
                "id": h_row["id"],
                "kitap": h_row["kitap"],
                "bab": h_row["bab"],
                "no": h_row["no"],
                "kaynak": h_row["kaynak"],
            }
            _collect_kaynak(kaynaklar, h_row["kaynak"])
            zincirler_ozeti = _fetch_zincirler_ozeti(conn, hadith_id)

            raw_links = _links_from_db(conn, hadith_id, zincir_no=zincir_no)
            if not raw_links:
                # İstenen zincir_no için hadith_zincir'de ham metin varsa onu kullan
                z_row = conn.execute(
                    "SELECT isnad_ham, kaynak FROM hadith_zincir WHERE hadith_id = ? AND zincir_no = ?",
                    (hadith_id, zincir_no),
                ).fetchone()
                fallback_text = None
                fallback_zno = 0
                if z_row is not None and z_row["isnad_ham"]:
                    _collect_kaynak(kaynaklar, z_row["kaynak"])
                    fallback_text = z_row["isnad_ham"]
                    fallback_zno = 0
                elif zincir_no == 0 and h_row["isnad_ham"]:
                    fallback_text = h_row["isnad_ham"]
                    fallback_zno = 0
                elif zincir_no > 0 and not zincirler_ozeti and h_row["isnad_ham"]:
                    # hadith_zincir boş ama hadith.isnad_ham tahvîl içeriyorsa ondan dene
                    fallback_text = h_row["isnad_ham"]
                    fallback_zno = zincir_no

                if fallback_text:
                    girdi_turu = "ham_isnad"
                    parsed_links, err, raw_ozet = _links_from_raw_isnad(
                        conn, fallback_text, kaynaklar, zincir_no=fallback_zno
                    )
                    if not zincirler_ozeti and raw_ozet:
                        zincirler_ozeti = raw_ozet
                    if err is not None:
                        return {
                            "hata": err,
                            "hadith": hadith_meta,
                            "girdi_turu": girdi_turu,
                            "zincir_no": zincir_no,
                            "zincirler_ozeti": zincirler_ozeti,
                            "zincir": [],
                            "ittisal": [],
                            "en_zayif_halka": None,
                            "cozulemeyen_halkalar": [],
                            "belirsiz_halkalar": [],
                            "derecesiz_halkalar": [],
                            "kopuk_baglantilar": [],
                            "supheli_baglantilar": [],
                            "kaynak": sorted(kaynaklar),
                            "not": NOT_METNI,
                        }
                    raw_links = parsed_links or []
                elif zincir_no != 0:
                    return {
                        "hata": f"hadith_id={hadith_id} için zincir_no={zincir_no} bulunamadı.",
                        "hadith": hadith_meta,
                        "girdi_turu": girdi_turu,
                        "zincir_no": zincir_no,
                        "zincirler_ozeti": zincirler_ozeti,
                        "zincir": [],
                        "ittisal": [],
                        "en_zayif_halka": None,
                        "cozulemeyen_halkalar": [],
                        "belirsiz_halkalar": [],
                        "derecesiz_halkalar": [],
                        "kopuk_baglantilar": [],
                        "supheli_baglantilar": [],
                        "kaynak": sorted(kaynaklar),
                        "not": NOT_METNI,
                    }
        else:
            girdi_turu = "ham_isnad"
            parsed_links, err, raw_ozet = _links_from_raw_isnad(
                conn, isnad or "", kaynaklar, zincir_no=zincir_no
            )
            zincirler_ozeti = raw_ozet
            if err is not None:
                return {
                    "hata": err,
                    "hadith": None,
                    "girdi_turu": girdi_turu,
                    "zincir_no": zincir_no,
                    "zincirler_ozeti": zincirler_ozeti,
                    "zincir": [],
                    "ittisal": [],
                    "en_zayif_halka": None,
                    "cozulemeyen_halkalar": [],
                    "belirsiz_halkalar": [],
                    "derecesiz_halkalar": [],
                    "kopuk_baglantilar": [],
                    "supheli_baglantilar": [],
                    "kaynak": sorted(kaynaklar),
                    "not": NOT_METNI,
                }
            raw_links = parsed_links or []

        # Halkaları ravi ve derece bilgileriyle zenginleştir
        zincir: list[dict[str, Any]] = []
        cozulemeyen_halkalar: list[dict[str, Any]] = []
        belirsiz_halkalar: list[dict[str, Any]] = []
        derecesiz_halkalar: list[dict[str, Any]] = []

        for link in raw_links:
            ravi_id = link["ravi_id"]
            ravi_bilgi = None
            dereceler: list[dict[str, Any]] = []
            takrib_derecesi = None

            if ravi_id is not None:
                info = _fetch_narrator_info(conn, ravi_id)
                if info is not None:
                    _collect_kaynak(kaynaklar, info.get("kaynak"))
                    dereceler = info.get("dereceler") or []
                    for d in dereceler:
                        _collect_kaynak(kaynaklar, d.get("kaynak"))
                    takrib_derecesi = _select_takrib_derece(dereceler)
                    ravi_bilgi = {
                        "ravi_id": info["ravi_id"],
                        "tam_ad": info.get("tam_ad"),
                        "kunye": info.get("kunye"),
                        "nisbe": info.get("nisbe"),
                        "lakap": info.get("lakap"),
                        "dogum": info.get("dogum"),
                        "vefat": info.get("vefat"),
                        "tabaka": info.get("tabaka"),
                        "sehir": info.get("sehir"),
                        "kaynak": info.get("kaynak"),
                    }
                    if takrib_derecesi is None:
                        derecesiz_halkalar.append(
                            {
                                "sira": link["sira"],
                                "ravi_id": ravi_id,
                                "tam_ad": info.get("tam_ad"),
                                "ham_ad": link["ham_ad"],
                            }
                        )
                else:
                    # isnad_link'teki ravi_id narrator tablosunda bulunamadıysa çözülemeyen sayılır
                    ravi_id = None

            halka = {
                "sira": link["sira"],
                "ham_ad": link["ham_ad"],
                "sigha": link["sigha"],
                "ravi_id": ravi_id,
                "guven_skoru": link["guven_skoru"],
                "belirsiz_esleme": bool(link["belirsiz_esleme"]),
                "adaylar": link["adaylar"],
                "ravi": ravi_bilgi,
                "takrib_derecesi": takrib_derecesi,
                "dereceler": dereceler,
            }
            zincir.append(halka)

            if ravi_id is None:
                cozulemeyen_halkalar.append(
                    {
                        "sira": link["sira"],
                        "ham_ad": link["ham_ad"],
                        "sigha": link["sigha"],
                        "belirsiz_esleme": bool(link["belirsiz_esleme"]),
                        "adaylar": link["adaylar"],
                    }
                )
            if link["belirsiz_esleme"]:
                belirsiz_halkalar.append(
                    {
                        "sira": link["sira"],
                        "ham_ad": link["ham_ad"],
                        "ravi_id": ravi_id,
                        "guven_skoru": link["guven_skoru"],
                        "adaylar": link["adaylar"],
                    }
                )

        # Ardışık halkalar arası ittisal kontrolü (sira i = talebe, sira i+1 = hoca)
        ittisal_listesi: list[dict[str, Any]] = []
        kopuk_baglantilar: list[dict[str, Any]] = []
        supheli_baglantilar: list[dict[str, Any]] = []

        for i in range(len(zincir) - 1):
            talebe_halka = zincir[i]
            hoca_halka = zincir[i + 1]
            # sira i+1'deki sigha, talebenin bu hocadan alma biçimidir (ör. Süfyân -> عن -> Ömer)
            baglanti_sighasi = hoca_halka["sigha"]

            if talebe_halka["ravi_id"] is not None and hoca_halka["ravi_id"] is not None:
                it = check_ittisal(
                    ravi_a=talebe_halka["ravi_id"],
                    ravi_b=hoca_halka["ravi_id"],
                    conn=conn,
                )
                _collect_kaynak(kaynaklar, it.get("kaynak"))
                kayit = {
                    "sira_talebe": talebe_halka["sira"],
                    "sira_hoca": hoca_halka["sira"],
                    "talebe_id": talebe_halka["ravi_id"],
                    "talebe_ad": (talebe_halka["ravi"] or {}).get("tam_ad") or talebe_halka["ham_ad"],
                    "hoca_id": hoca_halka["ravi_id"],
                    "hoca_ad": (hoca_halka["ravi"] or {}).get("tam_ad") or hoca_halka["ham_ad"],
                    "sigha": baglanti_sighasi,
                    "durum": it["durum"],
                    "ozet": it["ozet"],
                    "gerekceler": it["gerekceler"],
                    "tetiklenen_kurallar": it["tetiklenen_kurallar"],
                    "kaynak": it["kaynak"],
                }
            else:
                kayit = {
                    "sira_talebe": talebe_halka["sira"],
                    "sira_hoca": hoca_halka["sira"],
                    "talebe_id": talebe_halka["ravi_id"],
                    "talebe_ad": (talebe_halka["ravi"] or {}).get("tam_ad") or talebe_halka["ham_ad"],
                    "hoca_id": hoca_halka["ravi_id"],
                    "hoca_ad": (hoca_halka["ravi"] or {}).get("tam_ad") or hoca_halka["ham_ad"],
                    "sigha": baglanti_sighasi,
                    "durum": "şüpheli",
                    "ozet": VERI_YOK_ETIKETI,
                    "gerekceler": [
                        f"[COZULEMEYEN_HALKA] Ravilerden en az biri çözülemediği için ittisal "
                        f"kontrol edilemedi ({VERI_YOK_ETIKETI})."
                    ],
                    "tetiklenen_kurallar": ["COZULEMEYEN_HALKA"],
                    "kaynak": [],
                }

            ittisal_listesi.append(kayit)
            if kayit["durum"] == "kopuk":
                kopuk_baglantilar.append(kayit)
            elif kayit["durum"] == "şüpheli":
                supheli_baglantilar.append(kayit)

        # En zayıf halka: derece_kodu en yüksek olan çözülmüş halka(lar)
        dereceli_halkalar = [
            h
            for h in zincir
            if h["takrib_derecesi"] is not None
            and h["takrib_derecesi"].get("derece_kodu") is not None
        ]
        en_zayif_halka: dict[str, Any] | None = None
        if dereceli_halkalar:
            maks_kod = max(h["takrib_derecesi"]["derece_kodu"] for h in dereceli_halkalar)
            en_zayiflar = [
                h for h in dereceli_halkalar if h["takrib_derecesi"]["derece_kodu"] == maks_kod
            ]
            ilk = en_zayiflar[0]
            td = ilk["takrib_derecesi"]

            uyarilar: list[str] = []
            if ilk["belirsiz_esleme"]:
                uyarilar.append("En zayıf halka olarak işaretlenen ravinin eşlemesi belirsizdir.")
            if belirsiz_halkalar:
                uyarilar.append(
                    f"Zincirde {len(belirsiz_halkalar)} adet belirsiz ravi eşlemesi bulunmaktadır."
                )
            if cozulemeyen_halkalar:
                uyarilar.append(
                    f"Zincirde {len(cozulemeyen_halkalar)} adet çözülemeyen halka vardır; "
                    f"gerçek en zayıf halka bunlardan biri olabilir."
                )
            if derecesiz_halkalar:
                uyarilar.append(
                    f"Zincirde derece kaydı bulunmayan {len(derecesiz_halkalar)} ravi vardır."
                )

            en_zayif_halka = {
                "sira": ilk["sira"],
                "ravi_id": ilk["ravi_id"],
                "tam_ad": (ilk["ravi"] or {}).get("tam_ad") or ilk["ham_ad"],
                "lafz": td["lafz"],
                "derece_kodu": td["derece_kodu"],
                "mertebe": td["mertebe"],
                "munekkid": td["munekkid"],
                "kaynak": td["kaynak"],
                "cilt": td["cilt"],
                "sayfa": td["sayfa"],
                "belirsiz_esleme": ilk["belirsiz_esleme"],
                "zincirde_belirsiz_esleme_var": bool(belirsiz_halkalar),
                "zincirde_cozulemeyen_var": bool(cozulemeyen_halkalar),
                "esit_dereceliler": [
                    {
                        "sira": h["sira"],
                        "ravi_id": h["ravi_id"],
                        "tam_ad": (h["ravi"] or {}).get("tam_ad") or h["ham_ad"],
                        "lafz": h["takrib_derecesi"]["lafz"],
                        "derece_kodu": h["takrib_derecesi"]["derece_kodu"],
                        "belirsiz_esleme": h["belirsiz_esleme"],
                    }
                    for h in en_zayiflar
                ],
                "uyari": " ".join(uyarilar) if uyarilar else None,
            }

        return {
            "hadith": hadith_meta,
            "girdi_turu": girdi_turu,
            "zincir_no": zincir_no,
            "zincirler_ozeti": zincirler_ozeti,
            "zincir": zincir,
            "ittisal": ittisal_listesi,
            "en_zayif_halka": en_zayif_halka,
            "cozulemeyen_halkalar": cozulemeyen_halkalar,
            "belirsiz_halkalar": belirsiz_halkalar,
            "derecesiz_halkalar": derecesiz_halkalar,
            "kopuk_baglantilar": kopuk_baglantilar,
            "supheli_baglantilar": supheli_baglantilar,
            "kaynak": sorted(kaynaklar),
            "not": NOT_METNI,
        }
    finally:
        if owns_conn:
            conn.close()


def register(mcp: Any) -> None:
    def analyze_isnad_tool(
        hadith_id: int | None = None,
        isnad: str | None = None,
        zincir_no: int = 0,
    ) -> dict[str, Any]:
        return analyze_isnad(hadith_id=hadith_id, isnad=isnad, zincir_no=zincir_no)

    mcp.tool(
        name="analyze_isnad",
        description=(
            "Bir hadisin isnad zincirini analiz eder: her halkanın ravi bilgisi, "
            "Takrîb derecesi (orijinal lafız + kod), ardışık halkalar arası ittisal sonucu, "
            "en zayıf halka, belirsiz eşlemeler ve çözülemeyen halkalar. "
            "Varsayılan olarak ana zinciri (zincir_no=0) inceler; tahvîl/mütâbaat için "
            "zincir_no parametresi verilebilir ve zincirler_ozeti tüm zincirleri listeler. "
            "Nihai hüküm (sahih/zayıf) üretmez; yalnızca kanıt özeti döndürür."
        ),
    )(analyze_isnad_tool)
