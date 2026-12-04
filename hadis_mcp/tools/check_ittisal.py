"""İki ravi arasında ittisal (kesintisiz rivayet) kontrolü.

Yön sözleşmesi (isnad sırasına göre):
    - ``ravi_a`` = talebe (rivayeti alan / isnadda daha küçük ``sira``)
    - ``ravi_b`` = hoca   (rivayeti veren / isnadda daha büyük ``sira``)

Örnek: Buhârî 1 zincirinde ``Humeydî (sira=0) -> Süfyân (sira=1)`` çiftinde
``ravi_a = Humeydî`` (talebe), ``ravi_b = Süfyân`` (hoca) olarak çağrılır.

İlkeler:
    - Tüm bilgi veri tabanından okunur; ezberden tarih/ilişki üretilmez.
    - Eksik veride asla ``"uygun"`` denmez; ``"şüpheli"`` (``"şüpheli — veri yok"``) döndürülür.
    - Hiçbir nihai hadis hükmü (sahih/zayıf) üretilmez; yalnızca ittisal kanıtları döndürülür.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from hadis_mcp import db
from hadis_mcp.normalize import normalize_name

# ---------------------------------------------------------------------------
# Adlandırılmış ittisal eşikleri (gerekçelerde kural adlarıyla raporlanır)
# ---------------------------------------------------------------------------
# Talebenin hocadan rivayet alabilmesi için en düşük tahammül (semâ') yaşı (yıl).
MIN_TAHAMMUL_YASI: int = 5
# Makul / şüphe uyandırmayan en düşük tahammül yaşı (yıl).
MAKUL_TAHAMMUL_YASI: int = 10
# Doğum yılı bilinmiyorsa tahmini doğum hesabı için varsayılan ömür (yıl).
VARSAYILAN_OMUR_YIL: int = 70
# Doğum yılı bilinmediğinde vefat farkının (vefat_a - vefat_b) makul üst sınırı (yıl).
MAKS_VEFAT_FARKI_UYGUN: int = 75
# Doğum yılı bilinmediğinde bu değerin üzerindeki vefat farkı (vefat_a - vefat_b)
# muâsaratı imkânsız kabul eder -> kopuk (yıl).
MAKS_VEFAT_FARKI_KOPUK: int = 100
# Talebe hocadan önce vefat etmişse (ekâbir ani'l-esâgir) kopuk alt sınırı (vefat_a - vefat_b).
MIN_VEFAT_FARKI_KOPUK: int = -80
# Talebe - hoca tabaka farkı (tabaka_a - tabaka_b) eşikleri.
MAKS_TABAKA_FARKI_UYGUN: int = 3
MAKS_TABAKA_FARKI_SUPHELI: int = 4
TABAKA_FARKI_KOPUK: int = 5
MIN_TABAKA_FARKI_UYGUN: int = -1
MIN_TABAKA_FARKI_KOPUK: int = -4

VERI_YOK_ETIKETI = "şüpheli — veri yok"


def _fetch_narrator(conn: sqlite3.Connection, ravi_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT ravi_id, tam_ad, kunye, nisbe, lakap, dogum, vefat, tabaka, sehir, kaynak
        FROM narrator
        WHERE ravi_id = ?
        """,
        (ravi_id,),
    ).fetchone()
    return dict(row) if row else None


def _fetch_teacher_student(
    conn: sqlite3.Connection, hoca_id: int, talebe_id: int
) -> list[str]:
    rows = conn.execute(
        "SELECT kaynak FROM teacher_student WHERE hoca_id = ? AND talebe_id = ?",
        (hoca_id, talebe_id),
    ).fetchall()
    return [r["kaynak"] for r in rows if r["kaynak"]]


def _evaluate_chronology(
    talebe: dict[str, Any], hoca: dict[str, Any]
) -> tuple[str, list[str], list[str], dict[str, Any]]:
    """Doğum/vefat yıllarından kronolojik ittisal kanıtı üretir.

    Döner: (sinyal, gerekceler, kurallar, detay)
        sinyal ∈ {"uygun", "şüpheli", "kopuk", "veri_yok"}
    """
    dogum_a, vefat_a = talebe["dogum"], talebe["vefat"]
    dogum_b, vefat_b = hoca["dogum"], hoca["vefat"]
    tabaka_a, tabaka_b = talebe["tabaka"], hoca["tabaka"]

    gerekceler: list[str] = []
    kurallar: list[str] = []
    detay: dict[str, Any] = {
        "talebe_dogum": dogum_a,
        "talebe_vefat": vefat_a,
        "hoca_dogum": dogum_b,
        "hoca_vefat": vefat_b,
        "tahmini": False,
    }

    # 1) Kesin kontrol: talebe doğum + hoca vefat biliniyorsa
    if dogum_a is not None and vefat_b is not None:
        yas = vefat_b - dogum_a
        detay["talebenin_hoca_vefatindaki_yasi"] = yas
        if yas < 0:
            kurallar.append("DOGUM_VEFAT_IMKANSIZ")
            gerekceler.append(
                f"[DOGUM_VEFAT_IMKANSIZ] Talebe (d. {dogum_a}), hoca (v. {vefat_b}) "
                f"vefat ettikten {-yas} yıl sonra doğmuş; karşılaşma imkânsız."
            )
            return "kopuk", gerekceler, kurallar, detay
        if yas < MIN_TAHAMMUL_YASI:
            kurallar.append("TAHAMMUL_YASI_YETERSIZ")
            gerekceler.append(
                f"[TAHAMMUL_YASI_YETERSIZ] Hoca vefat ettiğinde (v. {vefat_b}) talebe "
                f"(d. {dogum_a}) yalnızca {yas} yaşındaydı (eşik MIN_TAHAMMUL_YASI={MIN_TAHAMMUL_YASI})."
            )
            return "kopuk", gerekceler, kurallar, detay
        if yas < MAKUL_TAHAMMUL_YASI:
            kurallar.append("TAHAMMUL_YASI_KUCUK")
            gerekceler.append(
                f"[TAHAMMUL_YASI_KUCUK] Hoca vefat ettiğinde (v. {vefat_b}) talebe "
                f"(d. {dogum_a}) {yas} yaşındaydı (MAKUL_TAHAMMUL_YASI={MAKUL_TAHAMMUL_YASI} altı)."
            )
            sinyal = "şüpheli"
        else:
            kurallar.append("DOGUM_VEFAT_UYGUN")
            gerekceler.append(
                f"[DOGUM_VEFAT_UYGUN] Hoca vefat ettiğinde (v. {vefat_b}) talebe "
                f"(d. {dogum_a}) {yas} yaşındaydı (makul tahammül yaşı >= {MAKUL_TAHAMMUL_YASI})."
            )
            sinyal = "uygun"

        # Hoca doğum + talebe vefat çapraz kontrolü (ekâbir ani'l-esâgir imkânsızlığı)
        if dogum_b is not None and vefat_a is not None:
            hoca_yasi = vefat_a - dogum_b
            detay["hocanin_talebe_vefatindaki_yasi"] = hoca_yasi
            if hoca_yasi < MIN_TAHAMMUL_YASI:
                kurallar.append("HOCA_DOGUM_SONRA")
                gerekceler.append(
                    f"[HOCA_DOGUM_SONRA] Talebe vefat ettiğinde (v. {vefat_a}) hoca "
                    f"(d. {dogum_b}) {hoca_yasi} yaşındaydı (MIN_TAHAMMUL_YASI={MIN_TAHAMMUL_YASI} altı)."
                )
                return "kopuk", gerekceler, kurallar, detay
        return sinyal, gerekceler, kurallar, detay

    # 2) Hoca doğum + talebe vefat biliniyorsa ters imkânsızlık kontrolü
    if dogum_b is not None and vefat_a is not None:
        hoca_yasi = vefat_a - dogum_b
        detay["hocanin_talebe_vefatindaki_yasi"] = hoca_yasi
        if hoca_yasi < MIN_TAHAMMUL_YASI:
            kurallar.append("HOCA_DOGUM_SONRA")
            gerekceler.append(
                f"[HOCA_DOGUM_SONRA] Talebe (v. {vefat_a}) vefat ettiğinde hoca "
                f"(d. {dogum_b}) {hoca_yasi} yaşındaydı; rivayet imkânsız."
            )
            return "kopuk", gerekceler, kurallar, detay

    # 3) Doğum yılı yok; her iki vefat yılı biliniyorsa vefat + tabaka farkından tahmin
    if vefat_a is not None and vefat_b is not None:
        vefat_farki = vefat_a - vefat_b
        tahmini_dogum_a = vefat_a - VARSAYILAN_OMUR_YIL
        tahmini_yas = vefat_b - tahmini_dogum_a  # = VARSAYILAN_OMUR_YIL - vefat_farki
        detay["vefat_farki"] = vefat_farki
        detay["tahmini"] = True
        detay["tahmini_talebe_dogum"] = tahmini_dogum_a
        detay["tahmini_karsilasma_yasi"] = tahmini_yas

        tabaka_notu = ""
        if tabaka_a is not None and tabaka_b is not None:
            tabaka_notu = f", tabaka farkı={tabaka_a - tabaka_b}"

        if vefat_farki > MAKS_VEFAT_FARKI_KOPUK:
            kurallar.append("VEFAT_FARKI_KOPUK")
            gerekceler.append(
                f"[VEFAT_FARKI_KOPUK] Doğum yılı yok (tahmin: varsayılan ömür {VARSAYILAN_OMUR_YIL} yıl, "
                f"tahmini doğum ~{tahmini_dogum_a}{tabaka_notu}); vefat farkı {vefat_farki} yıl "
                f"(talebe v. {vefat_a} - hoca v. {vefat_b} > MAKS_VEFAT_FARKI_KOPUK={MAKS_VEFAT_FARKI_KOPUK}). "
                f"Karşılaşma kronolojik olarak imkânsız."
            )
            return "kopuk", gerekceler, kurallar, detay

        if vefat_farki < MIN_VEFAT_FARKI_KOPUK:
            kurallar.append("VEFAT_FARKI_TERS_KOPUK")
            gerekceler.append(
                f"[VEFAT_FARKI_TERS_KOPUK] Doğum yılı yok (tahmin); talebe (v. {vefat_a}), "
                f"hocadan (v. {vefat_b}) {-vefat_farki} yıl önce vefat etmiş "
                f"(vefat farkı {vefat_farki} < MIN_VEFAT_FARKI_KOPUK={MIN_VEFAT_FARKI_KOPUK})."
            )
            return "kopuk", gerekceler, kurallar, detay

        if vefat_farki > MAKS_VEFAT_FARKI_UYGUN:
            kurallar.append("VEFAT_FARKI_SUPHELI")
            gerekceler.append(
                f"[VEFAT_FARKI_SUPHELI] Doğum yılı yok (tahmin: varsayılan ömür {VARSAYILAN_OMUR_YIL} yıl, "
                f"tahmini doğum ~{tahmini_dogum_a}{tabaka_notu}); vefat farkı {vefat_farki} yıl "
                f"(MAKS_VEFAT_FARKI_UYGUN={MAKS_VEFAT_FARKI_UYGUN} ile "
                f"MAKS_VEFAT_FARKI_KOPUK={MAKS_VEFAT_FARKI_KOPUK} arasında). Muammer ömür varsayımı gerekir."
            )
            return "şüpheli", gerekceler, kurallar, detay

        if vefat_farki < 0:
            kurallar.append("VEFAT_FARKI_TERS_SUPHELI")
            gerekceler.append(
                f"[VEFAT_FARKI_TERS_SUPHELI] Doğum yılı yok (tahmin{tabaka_notu}); talebe (v. {vefat_a}) "
                f"hocadan (v. {vefat_b}) {-vefat_farki} yıl önce vefat etmiş (ekâbir ani'l-esâgir olasılığı)."
            )
            return "şüpheli", gerekceler, kurallar, detay

        kurallar.append("VEFAT_FARKI_TAHMINI_UYGUN")
        gerekceler.append(
            f"[VEFAT_FARKI_TAHMINI_UYGUN] Doğum yılı bilinmediği için vefat yılı ve tabaka farkından "
            f"tahmin edilmiştir (varsayılan ömür {VARSAYILAN_OMUR_YIL} yıl, tahmini doğum ~{tahmini_dogum_a}, "
            f"hoca vefatında tahmini yaş ~{tahmini_yas}{tabaka_notu}); vefat farkı {vefat_farki} yıl "
            f"(<= MAKS_VEFAT_FARKI_UYGUN={MAKS_VEFAT_FARKI_UYGUN})."
        )
        return "uygun", gerekceler, kurallar, detay

    # 4) Yeterli tarih verisi yok
    kurallar.append("TARIH_VERI_YOK")
    gerekceler.append(
        "[TARIH_VERI_YOK] Doğum/vefat tarihi eksik olduğu için kronolojik ittisal hesaplanamadı (veri yok)."
    )
    return "veri_yok", gerekceler, kurallar, detay


def _evaluate_tabaka(
    talebe: dict[str, Any], hoca: dict[str, Any]
) -> tuple[str, list[str], list[str], dict[str, Any]]:
    """Takrîb tabaka farkı kontrolü."""
    tabaka_a, tabaka_b = talebe["tabaka"], hoca["tabaka"]
    detay: dict[str, Any] = {"talebe_tabaka": tabaka_a, "hoca_tabaka": tabaka_b}
    if tabaka_a is None or tabaka_b is None:
        return (
            "veri_yok",
            ["[TABAKA_VERI_YOK] Ravilerden en az birinin tabaka bilgisi veri tabanında yok."],
            ["TABAKA_VERI_YOK"],
            detay,
        )

    fark = tabaka_a - tabaka_b
    detay["tabaka_farki"] = fark

    if fark >= TABAKA_FARKI_KOPUK:
        return (
            "kopuk",
            [
                f"[TABAKA_FARKI_KOPUK] Talebe tabaka {tabaka_a}, hoca tabaka {tabaka_b} "
                f"(fark={fark} >= TABAKA_FARKI_KOPUK={TABAKA_FARKI_KOPUK}); kuşak uçurumu çok büyük."
            ],
            ["TABAKA_FARKI_KOPUK"],
            detay,
        )
    if fark <= MIN_TABAKA_FARKI_KOPUK:
        return (
            "kopuk",
            [
                f"[TABAKA_FARKI_TERS_KOPUK] Talebe tabaka {tabaka_a}, hoca tabaka {tabaka_b} "
                f"(fark={fark} <= MIN_TABAKA_FARKI_KOPUK={MIN_TABAKA_FARKI_KOPUK}); ters kuşak farkı imkânsız."
            ],
            ["TABAKA_FARKI_TERS_KOPUK"],
            detay,
        )
    if fark > MAKS_TABAKA_FARKI_UYGUN:
        return (
            "şüpheli",
            [
                f"[TABAKA_FARKI_SUPHELI] Talebe tabaka {tabaka_a}, hoca tabaka {tabaka_b} "
                f"(fark={fark} > MAKS_TABAKA_FARKI_UYGUN={MAKS_TABAKA_FARKI_UYGUN})."
            ],
            ["TABAKA_FARKI_SUPHELI"],
            detay,
        )
    if fark < MIN_TABAKA_FARKI_UYGUN:
        return (
            "şüpheli",
            [
                f"[TABAKA_FARKI_TERS_SUPHELI] Talebe tabaka {tabaka_a}, hoca tabaka {tabaka_b} "
                f"(fark={fark} < MIN_TABAKA_FARKI_UYGUN={MIN_TABAKA_FARKI_UYGUN}); ters tabaka sırası."
            ],
            ["TABAKA_FARKI_TERS_SUPHELI"],
            detay,
        )
    return (
        "uygun",
        [
            f"[TABAKA_FARKI_UYGUN] Talebe tabaka {tabaka_a}, hoca tabaka {tabaka_b} "
            f"(fark={fark}, aralık [{MIN_TABAKA_FARKI_UYGUN}, {MAKS_TABAKA_FARKI_UYGUN}])."
        ],
        ["TABAKA_FARKI_UYGUN"],
        detay,
    )


def _evaluate_sehir(
    talebe: dict[str, Any], hoca: dict[str, Any]
) -> tuple[str, list[str], list[str], dict[str, Any]]:
    """Şehir bilgisi karşılaştırması (rihle mümkün olduğundan tek başına kopukluk üretmez)."""
    sehir_a, sehir_b = talebe["sehir"], hoca["sehir"]
    detay: dict[str, Any] = {"talebe_sehir": sehir_a, "hoca_sehir": sehir_b}
    if not sehir_a or not sehir_b:
        return (
            "veri_yok",
            ["[SEHIR_VERI_YOK] Ravilerden en az birinin şehir bilgisi veri tabanında yok."],
            ["SEHIR_VERI_YOK"],
            detay,
        )

    if normalize_name(sehir_a) == normalize_name(sehir_b):
        return (
            "ayni",
            [f"[SEHIR_AYNI] Her iki ravi aynı şehirle kayıtlı ({sehir_a})."],
            ["SEHIR_AYNI"],
            detay,
        )
    return (
        "farkli",
        [
            f"[SEHIR_FARKLI] Farklı şehir kayıtları: talebe={sehir_a}, hoca={sehir_b} "
            f"(rihle ile görüşme mümkün olabilir)."
        ],
        ["SEHIR_FARKLI"],
        detay,
    )


def check_ittisal(
    ravi_a: int,
    ravi_b: int,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """İki ravi arasında ittisal (kesintisiz rivayet) olasılığını veri tabanındaki kanıtlarla inceler.

    Parametreler:
        ravi_a: Talebe ravi_id (isnadda daha küçük ``sira``, rivayeti alan).
        ravi_b: Hoca ravi_id (isnadda daha büyük ``sira``, rivayeti veren).
        conn: İsteğe bağlı SQLite bağlantısı (None ise HADIS_DB üzerinden açılır).

    Dönen sözlük:
        - ``durum``: ``"uygun"`` | ``"şüpheli"`` | ``"kopuk"``
        - ``ozet``: Durum özeti (veri eksikliğinde ``"şüpheli — veri yok"``)
        - ``yon``: ``"ravi_a (talebe) <- ravi_b (hoca)"``
        - ``talebe`` / ``hoca``: Veri tabanındaki ravi özetleri
        - ``gerekceler``: Tetiklenen kurallarla birlikte açıklama listesi
        - ``tetiklenen_kurallar``: Kural adları listesi
        - ``kanitlar``: ``teacher_student``, ``kronoloji``, ``tabaka``, ``sehir`` ayrıntıları
        - ``kaynak``: Kullanılan veri tabanı kaynak kimlikleri listesi
    """
    owns_conn = conn is None
    if owns_conn:
        conn = db.connect()

    try:
        talebe = _fetch_narrator(conn, ravi_a)
        hoca = _fetch_narrator(conn, ravi_b)

        kaynaklar: list[str] = []
        if talebe and talebe["kaynak"]:
            kaynaklar.append(talebe["kaynak"])
        if hoca and hoca["kaynak"]:
            kaynaklar.append(hoca["kaynak"])

        if talebe is None or hoca is None:
            eksik = []
            if talebe is None:
                eksik.append(f"talebe ravi_id={ravi_a}")
            if hoca is None:
                eksik.append(f"hoca ravi_id={ravi_b}")
            return {
                "durum": "şüpheli",
                "ozet": VERI_YOK_ETIKETI,
                "yon": "ravi_a (talebe) <- ravi_b (hoca)",
                "talebe": {"ravi_id": ravi_a, "tam_ad": talebe["tam_ad"]} if talebe else None,
                "hoca": {"ravi_id": ravi_b, "tam_ad": hoca["tam_ad"]} if hoca else None,
                "gerekceler": [
                    f"[RAVI_BULUNAMADI] Veri tabanında kayıt yok: {', '.join(eksik)} ({VERI_YOK_ETIKETI})."
                ],
                "tetiklenen_kurallar": ["RAVI_BULUNAMADI"],
                "kanitlar": {
                    "teacher_student": {"durum": "veri_yok"},
                    "kronoloji": {"durum": "veri_yok"},
                    "tabaka": {"durum": "veri_yok"},
                    "sehir": {"durum": "veri_yok"},
                },
                "kaynak": sorted(set(kaynaklar)),
            }

        if ravi_a == ravi_b:
            return {
                "durum": "kopuk",
                "ozet": "kopuk",
                "yon": "ravi_a (talebe) <- ravi_b (hoca)",
                "talebe": {
                    "ravi_id": talebe["ravi_id"],
                    "tam_ad": talebe["tam_ad"],
                    "dogum": talebe["dogum"],
                    "vefat": talebe["vefat"],
                    "tabaka": talebe["tabaka"],
                    "sehir": talebe["sehir"],
                },
                "hoca": {
                    "ravi_id": hoca["ravi_id"],
                    "tam_ad": hoca["tam_ad"],
                    "dogum": hoca["dogum"],
                    "vefat": hoca["vefat"],
                    "tabaka": hoca["tabaka"],
                    "sehir": hoca["sehir"],
                },
                "gerekceler": [
                    f"[AYNI_RAVI] Talebe ve hoca aynı ravi (ravi_id={ravi_a}); kendi kendisinden rivayet geçersiz."
                ],
                "tetiklenen_kurallar": ["AYNI_RAVI"],
                "kanitlar": {},
                "kaynak": sorted(set(kaynaklar)),
            }

        gerekceler: list[str] = []
        kurallar: list[str] = []

        # 1) teacher_student kaydı (her iki yönde de bak)
        direct_ts = _fetch_teacher_student(conn, hoca_id=ravi_b, talebe_id=ravi_a)
        reverse_ts = _fetch_teacher_student(conn, hoca_id=ravi_a, talebe_id=ravi_b)
        kaynaklar.extend(direct_ts)
        kaynaklar.extend(reverse_ts)

        if direct_ts and reverse_ts:
            ts_sinyal = "dogrulandi"
            kurallar.append("TEACHER_STUDENT_KARSIKLIKLI")
            gerekceler.append(
                f"[TEACHER_STUDENT_KARSIKLIKLI] teacher_student tablosunda her iki yönde de "
                f"kayıt mevcut (müdebbeç / karşılıklı rivayet; kaynak: {', '.join(sorted(set(direct_ts + reverse_ts)))})."
            )
        elif direct_ts:
            ts_sinyal = "dogrulandi"
            kurallar.append("TEACHER_STUDENT_DOGRULANDI")
            gerekceler.append(
                f"[TEACHER_STUDENT_DOGRULANDI] teacher_student tablosunda "
                f"hoca({ravi_b}) -> talebe({ravi_a}) kaydı mevcut (kaynak: {', '.join(sorted(set(direct_ts)))})."
            )
        elif reverse_ts:
            ts_sinyal = "ters_yon"
            kurallar.append("TEACHER_STUDENT_TERS_YON")
            gerekceler.append(
                f"[TEACHER_STUDENT_TERS_YON] teacher_student tablosunda beklenen yönde kayıt yok; "
                f"ancak TERS yönde hoca({ravi_a}) -> talebe({ravi_b}) kaydı mevcut "
                f"(kaynak: {', '.join(sorted(set(reverse_ts)))})."
            )
        else:
            ts_sinyal = "kayit_yok"
            kurallar.append("TEACHER_STUDENT_KAYDI_YOK")
            gerekceler.append(
                "[TEACHER_STUDENT_KAYDI_YOK] teacher_student tablosunda iki ravi arasında kayıt bulunamadı."
            )

        # 2) Kronoloji (doğum / vefat + tabaka destekli tahmin)
        kron_sinyal, kron_ger, kron_kur, kron_detay = _evaluate_chronology(talebe, hoca)
        gerekceler.extend(kron_ger)
        kurallar.extend(kron_kur)

        # 3) Tabaka farkı
        tab_sinyal, tab_ger, tab_kur, tab_detay = _evaluate_tabaka(talebe, hoca)
        gerekceler.extend(tab_ger)
        kurallar.extend(tab_kur)

        # 4) Şehir bilgisi
        seh_sinyal, seh_ger, seh_kur, seh_detay = _evaluate_sehir(talebe, hoca)
        gerekceler.extend(seh_ger)
        kurallar.extend(seh_kur)

        # -------------------------------------------------------------------
        # Kanıtları birleştirerek durum belirleme
        # -------------------------------------------------------------------
        veri_eksik = False

        # Kesin kopukluklar:
        if kron_sinyal == "kopuk":
            durum = "kopuk"
        elif tab_sinyal == "kopuk" and ts_sinyal != "dogrulandi":
            durum = "kopuk"
        # Veri eksikliği: kronoloji verisi yoksa (vefat/doğum eksikse) "uygun" DENMEZ!
        elif kron_sinyal == "veri_yok" and tab_sinyal == "veri_yok" and ts_sinyal != "dogrulandi":
            durum = "şüpheli"
            veri_eksik = True
            kurallar.append("VERI_EKSIK")
            gerekceler.append(
                f"[VERI_EKSIK] teacher_student, tarih ve tabaka verileri eksik ({VERI_YOK_ETIKETI})."
            )
        elif kron_sinyal == "veri_yok":
            durum = "şüpheli"
            veri_eksik = True
            kurallar.append("TARIH_EKSIK_SUPHELI")
            gerekceler.append(
                f"[TARIH_EKSIK_SUPHELI] Tarih bilgisi eksik olduğu için ittisal kesinleştirilemedi ({VERI_YOK_ETIKETI})."
            )
        elif ts_sinyal == "ters_yon":
            durum = "şüpheli"
        elif kron_sinyal == "şüpheli" or tab_sinyal == "şüpheli" or tab_sinyal == "kopuk":
            durum = "şüpheli"
        elif ts_sinyal == "dogrulandi":
            # teacher_student doğrulanmış, kronoloji uygun, tabaka uygun veya veri_yok
            durum = "uygun"
        else:
            # teacher_student kaydı yok, kronoloji uygun; tabaka ve şehre bak
            if tab_sinyal == "uygun" and seh_sinyal == "ayni":
                durum = "uygun"
            elif tab_sinyal == "veri_yok":
                durum = "şüpheli"
                veri_eksik = True
                kurallar.append("VERI_EKSIK")
                gerekceler.append(
                    f"[VERI_EKSIK] teacher_student ve tabaka verisi eksik ({VERI_YOK_ETIKETI})."
                )
            else:
                durum = "şüpheli"
                kurallar.append("TS_VE_SEHIR_DOGRULANMADI")
                gerekceler.append(
                    "[TS_VE_SEHIR_DOGRULANMADI] Kronoloji ve tabaka uyumlu ancak teacher_student "
                    "kaydı yok ve şehir ortaklığı doğrulanamadı."
                )

        ozet = VERI_YOK_ETIKETI if veri_eksik else durum

        return {
            "durum": durum,
            "ozet": ozet,
            "yon": "ravi_a (talebe) <- ravi_b (hoca)",
            "talebe": {
                "ravi_id": talebe["ravi_id"],
                "tam_ad": talebe["tam_ad"],
                "dogum": talebe["dogum"],
                "vefat": talebe["vefat"],
                "tabaka": talebe["tabaka"],
                "sehir": talebe["sehir"],
            },
            "hoca": {
                "ravi_id": hoca["ravi_id"],
                "tam_ad": hoca["tam_ad"],
                "dogum": hoca["dogum"],
                "vefat": hoca["vefat"],
                "tabaka": hoca["tabaka"],
                "sehir": hoca["sehir"],
            },
            "gerekceler": gerekceler,
            "tetiklenen_kurallar": kurallar,
            "kanitlar": {
                "teacher_student": {
                    "durum": ts_sinyal,
                    "dogrudan_kaynak": sorted(set(direct_ts)),
                    "ters_yon_kaynak": sorted(set(reverse_ts)),
                },
                "kronoloji": {"durum": kron_sinyal, **kron_detay},
                "tabaka": {"durum": tab_sinyal, **tab_detay},
                "sehir": {"durum": seh_sinyal, **seh_detay},
            },
            "kaynak": sorted(set(kaynaklar)),
        }
    finally:
        if owns_conn:
            conn.close()


def register(mcp: Any) -> None:
    def check_ittisal_tool(ravi_a: int, ravi_b: int) -> dict[str, Any]:
        return check_ittisal(ravi_a=ravi_a, ravi_b=ravi_b)

    mcp.tool(
        name="check_ittisal",
        description=(
            "İki ravi arasında ittisal (kesintisiz rivayet) olasılığını veri tabanındaki "
            "teacher_student, doğum/vefat yılı, tabaka ve şehir kanıtlarıyla kontrol eder. "
            "Yön: ravi_a = talebe (rivayeti alan), ravi_b = hoca (rivayeti veren). "
            "Sonuç: uygun / şüpheli / kopuk + gerekçe listesi + kaynak."
        ),
    )(check_ittisal_tool)
