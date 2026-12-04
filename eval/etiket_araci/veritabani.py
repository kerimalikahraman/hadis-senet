"""Veri tabanına salt okunur (file:...?mode=ro) erişim katmanı.

Tüm ravi, hadis, derece ve hoca-talebe bilgileri yalnızca SQLite veri tabanından okunur;
eksik veri için bilgi uydurulmaz. Arama normalizasyonu hadis_mcp.normalize.normalize_name
ile yapılır.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from hadis_mcp.normalize import normalize_name


def parse_dis_kimlik(raw: str | None) -> dict[str, Any]:
    """`narrator.dis_kimlik` JSON sütununu güvenle ayrıştırır."""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


class SaltOkunurVeritabani:
    """SQLite veri tabanını yalnızca `mode=ro` URI ile açan yardımcı sınıf."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        if not self.db_path.exists():
            raise FileNotFoundError(f"Veri tabanı bulunamadı: {self.db_path}")
        self.uri = f"{self.db_path.as_uri()}?mode=ro"
        # Açılışta bağlantıyı doğrula
        with self.baglan() as conn:
            conn.execute("SELECT 1").fetchone()

    @contextmanager
    def baglan(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def get_hadith(self, hadith_id: int) -> dict[str, Any] | None:
        """Hadis ön izlemesini (isnad_ham, metin_ham, kitap, bab, no, kaynak, zincirler) döndürür."""
        with self.baglan() as conn:
            row = conn.execute(
                """
                SELECT id, kitap, bab, no, isnad_ham, metin_ham, tam_ham, kaynak
                FROM hadith
                WHERE id = ?
                """,
                (hadith_id,),
            ).fetchone()
            if row is None:
                return None

            zincirler: list[dict[str, Any]] = []
            try:
                z_rows = conn.execute(
                    """
                    SELECT zincir_no, tur, isnad_ham, not_ham, kaynak
                    FROM hadith_zincir
                    WHERE hadith_id = ?
                    ORDER BY zincir_no ASC
                    """,
                    (hadith_id,),
                ).fetchall()
                zincirler = [dict(z) for z in z_rows]
            except sqlite3.OperationalError:
                zincirler = []

            return {
                "hadith_id": int(row["id"]),
                "kitap": row["kitap"],
                "bab": row["bab"],
                "no": row["no"],
                "isnad_ham": row["isnad_ham"],
                "metin_ham": row["metin_ham"],
                "tam_ham": row["tam_ham"],
                "kaynak": row["kaynak"],
                "zincirler": zincirler,
            }

    def _hydrate_raviler(
        self,
        conn: sqlite3.Connection,
        ravi_ids: list[int],
    ) -> dict[int, dict[str, Any]]:
        unique_ids = sorted({int(r) for r in ravi_ids if r is not None})
        if not unique_ids:
            return {}

        placeholders = ",".join("?" for _ in unique_ids)
        rows = conn.execute(
            f"""
            SELECT ravi_id, tam_ad, kunye, nisbe, lakap, dogum, vefat, tabaka, sehir, kaynak, dis_kimlik
            FROM narrator
            WHERE ravi_id IN ({placeholders})
            """,
            unique_ids,
        ).fetchall()

        if not rows:
            return {}

        sonuc: dict[int, dict[str, Any]] = {}
        bulunan_idler: list[int] = []
        for row in rows:
            rid = int(row["ravi_id"])
            bulunan_idler.append(rid)
            dk = parse_dis_kimlik(row["dis_kimlik"])
            sonuc[rid] = {
                "bulundu": True,
                "ravi_id": rid,
                "tam_ad": row["tam_ad"],
                "kunye": row["kunye"],
                "nisbe": row["nisbe"],
                "lakap": row["lakap"],
                "dogum": row["dogum"],
                "vefat": row["vefat"],
                "tabaka": row["tabaka"],
                "sehir": row["sehir"],
                "kaynak": row["kaynak"],
                "takrib_no": dk.get("takrib_no"),
                "kaggle_id": dk.get("kaggle_id"),
                "rumuz": dk.get("rumuz", []),
                "dereceler": [],
                "varyantlar": [],
                "hoca_sayisi": 0,
                "talebe_sayisi": 0,
            }

        ph2 = ",".join("?" for _ in bulunan_idler)
        for g in conn.execute(
            f"""
            SELECT ravi_id, munekkid, lafz, derece_kodu, kaynak, cilt, sayfa
            FROM grading
            WHERE ravi_id IN ({ph2})
            ORDER BY derece_kodu IS NULL, derece_kodu ASC, kaynak ASC
            """,
            bulunan_idler,
        ).fetchall():
            sonuc[int(g["ravi_id"])]["dereceler"].append(
                {
                    "munekkid": g["munekkid"],
                    "lafz": g["lafz"],
                    "derece_kodu": g["derece_kodu"],
                    "kaynak": g["kaynak"],
                    "cilt": g["cilt"],
                    "sayfa": g["sayfa"],
                }
            )

        for a in conn.execute(
            f"""
            SELECT ravi_id, ad_varyanti
            FROM narrator_alias
            WHERE ravi_id IN ({ph2})
            ORDER BY LENGTH(ad_varyanti) ASC
            """,
            bulunan_idler,
        ).fetchall():
            lst = sonuc[int(a["ravi_id"])]["varyantlar"]
            if len(lst) < 12:
                lst.append(a["ad_varyanti"])

        for r in conn.execute(
            f"SELECT talebe_id, COUNT(DISTINCT hoca_id) AS c FROM teacher_student WHERE talebe_id IN ({ph2}) GROUP BY talebe_id",
            bulunan_idler,
        ).fetchall():
            sonuc[int(r["talebe_id"])]["hoca_sayisi"] = int(r["c"])

        for r in conn.execute(
            f"SELECT hoca_id, COUNT(DISTINCT talebe_id) AS c FROM teacher_student WHERE hoca_id IN ({ph2}) GROUP BY hoca_id",
            bulunan_idler,
        ).fetchall():
            sonuc[int(r["hoca_id"])]["talebe_sayisi"] = int(r["c"])

        return sonuc

    def get_ravi(self, ravi_id: int) -> dict[str, Any] | None:
        with self.baglan() as conn:
            res = self._hydrate_raviler(conn, [ravi_id])
            return res.get(int(ravi_id))

    def get_raviler_toplu(self, ravi_ids: list[int]) -> dict[str, dict[str, Any]]:
        with self.baglan() as conn:
            hydrated = self._hydrate_raviler(conn, ravi_ids)
            return {str(k): v for k, v in hydrated.items()}

    def komsu_iliskileri(self, ciftler: list[tuple[int, int]]) -> dict[str, dict[str, Any]]:
        """(talebe_id, hoca_id) çiftlerinin `teacher_student` tablosundaki durumunu döndürür."""
        if not ciftler:
            return {}
        sonuc: dict[str, dict[str, Any]] = {}
        with self.baglan() as conn:
            for talebe_id, hoca_id in ciftler:
                rows = conn.execute(
                    """
                    SELECT kaynak FROM teacher_student
                    WHERE talebe_id = ? AND hoca_id = ?
                    """,
                    (talebe_id, hoca_id),
                ).fetchall()
                anahtar = f"{talebe_id}->{hoca_id}"
                sonuc[anahtar] = {
                    "kayitli": bool(rows),
                    "kaynaklar": [r["kaynak"] for r in rows],
                }
        return sonuc

    def ara_ravi(
        self,
        sorgu: str,
        *,
        limit: int = 25,
        onceki_id: int | None = None,
        sonraki_id: int | None = None,
    ) -> dict[str, Any]:
        """`narrator_alias` üzerinde `normalize_name` ile ravi arar.

        Sayısal sorgularda doğrudan `ravi_id` ve `dis_kimlik.takrib_no` eşleşmesi de kontrol edilir.
        """
        ham = (sorgu or "").strip()
        norm = normalize_name(ham)
        limit = max(1, min(int(limit), 60))

        if not ham:
            return {
                "sorgu": ham,
                "sorgu_norm": norm,
                "sonuclar": [],
                "kaynak": "narrator_alias",
            }

        # ravi_id -> (tier, eslesen_varyant, ad_len)
        # tier 0: kimlik/tam eşleşme, 1: önek, 2: tüm kelimeler içerme
        aday_skor: dict[int, tuple[int, str, int]] = {}

        with self.baglan() as conn:
            # Sayısal arama: ravi_id veya takrib_no
            if ham.lstrip("#").isdigit():
                num = int(ham.lstrip("#"))
                r = conn.execute(
                    "SELECT ravi_id, tam_ad FROM narrator WHERE ravi_id = ?",
                    (num,),
                ).fetchone()
                if r is not None:
                    aday_skor[int(r["ravi_id"])] = (0, f"ravi_id={num}", 0)

                for r in conn.execute(
                    "SELECT ravi_id, tam_ad, dis_kimlik FROM narrator WHERE dis_kimlik LIKE ? LIMIT 10",
                    (f'%"takrib_no": {num}%',),
                ).fetchall():
                    dk = parse_dis_kimlik(r["dis_kimlik"])
                    if dk.get("takrib_no") == num:
                        rid = int(r["ravi_id"])
                        if rid not in aday_skor:
                            aday_skor[rid] = (0, f"takrib_no={num}", 1)

            if norm:
                # 1. Tam eşleşme (indeksli; yaygın nisbelerde kesmemek için yüksek üst sınır)
                for row in conn.execute(
                    """
                    SELECT ravi_id, ad_varyanti, LENGTH(ad_norm) AS u
                    FROM narrator_alias
                    WHERE ad_norm = ?
                    LIMIT 400
                    """,
                    (norm,),
                ).fetchall():
                    rid = int(row["ravi_id"])
                    mevcut = aday_skor.get(rid)
                    yeni = (0, row["ad_varyanti"], int(row["u"]))
                    if mevcut is None or yeni < mevcut:
                        aday_skor[rid] = yeni

                # 2. Önek eşleşmesi (her zaman kontrol edilir: ör. 'مالك' -> 'مالك بن أنس')
                for row in conn.execute(
                    """
                    SELECT ravi_id, ad_varyanti, LENGTH(ad_norm) AS u
                    FROM narrator_alias
                    WHERE ad_norm LIKE ?
                    ORDER BY LENGTH(ad_norm) ASC
                    LIMIT 300
                    """,
                    (f"{norm}%",),
                ).fetchall():
                    rid = int(row["ravi_id"])
                    yeni = (1, row["ad_varyanti"], int(row["u"]))
                    mevcut = aday_skor.get(rid)
                    if mevcut is None or yeni < mevcut:
                        aday_skor[rid] = yeni

                # 3. Çok kelimeli / alt dize eşleşmesi
                if len(aday_skor) < limit:
                    tokens = [t for t in norm.split() if t]
                    if tokens:
                        kosullar = " AND ".join("ad_norm LIKE ?" for _ in tokens)
                        paramlar = [f"%{t}%" for t in tokens]
                        for row in conn.execute(
                            f"""
                            SELECT ravi_id, ad_varyanti, LENGTH(ad_norm) AS u
                            FROM narrator_alias
                            WHERE {kosullar}
                            ORDER BY LENGTH(ad_norm) ASC
                            LIMIT 200
                            """,
                            paramlar,
                        ).fetchall():
                            rid = int(row["ravi_id"])
                            yeni = (2, row["ad_varyanti"], int(row["u"]))
                            mevcut = aday_skor.get(rid)
                            if mevcut is None or yeni < mevcut:
                                aday_skor[rid] = yeni

            if not aday_skor:
                return {
                    "sorgu": ham,
                    "sorgu_norm": norm,
                    "sonuclar": [],
                    "kaynak": "narrator_alias",
                }

            hydrated = self._hydrate_raviler(conn, list(aday_skor.keys()))

            # Komşu hoca-talebe kontrolü (salt veri tabanı kanıtı)
            onceki_hocalar: set[int] = set()
            sonraki_talebeler: set[int] = set()
            if onceki_id is not None:
                # onceki_id = talebe (isnadın daha alt halkası), aranan ravi onun hocası olmalı
                onceki_hocalar = {
                    int(r["hoca_id"])
                    for r in conn.execute(
                        "SELECT hoca_id FROM teacher_student WHERE talebe_id = ?",
                        (onceki_id,),
                    ).fetchall()
                }
            if sonraki_id is not None:
                # sonraki_id = hoca (isnadın daha üst halkası), aranan ravi onun talebesi olmalı
                sonraki_talebeler = {
                    int(r["talebe_id"])
                    for r in conn.execute(
                        "SELECT talebe_id FROM teacher_student WHERE hoca_id = ?",
                        (sonraki_id,),
                    ).fetchall()
                }

        sirali: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        for rid, (tier, varyant, ad_len) in aday_skor.items():
            detay = hydrated.get(rid)
            if detay is None:
                continue
            onceki_uyum = rid in onceki_hocalar
            sonraki_uyum = rid in sonraki_talebeler
            takrib_var = any(g.get("derece_kodu") is not None for g in detay["dereceler"])
            detay_kopya = dict(detay)
            detay_kopya["eslesen_varyant"] = varyant
            detay_kopya["eslesme_turu"] = ["tam", "onek", "icerme"][tier]
            detay_kopya["hoca_talebe_uyumu"] = {
                "oncekinin_hocasi": onceki_uyum,
                "sonrakinin_talebesi": sonraki_uyum,
            }
            baglanti_skoru = detay["hoca_sayisi"] + detay["talebe_sayisi"]
            siralama_anahtari = (
                0 if (onceki_uyum and sonraki_uyum) else (1 if (onceki_uyum or sonraki_uyum) else 2),
                0 if takrib_var else 1,
                tier,
                -baglanti_skoru,
                ad_len,
                rid,
            )
            sirali.append((siralama_anahtari, detay_kopya))

        sirali.sort(key=lambda x: x[0])
        return {
            "sorgu": ham,
            "sorgu_norm": norm,
            "sonuclar": [item for _, item in sirali[:limit]],
            "kaynak": "narrator_alias",
        }
