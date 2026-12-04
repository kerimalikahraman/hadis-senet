"""ravi_id ile ravi kimliği, tarihleri, tabakası ve cerh-ta'dîl derecelerini getiren araç.

Sözleşme (AGENTS.md):
    get_narrator(ravi_id: int, conn=None) -> {
        "ravi_id": int,
        "tam_ad": str | None,
        ...,
        "dereceler": [{"munekkid", "lafz", "derece_kodu", "kaynak", "cilt", "sayfa"}],
        "kaynak": str,
    }
"""
from __future__ import annotations

import sqlite3

from hadis_mcp import db


def get_narrator(ravi_id: int, conn: sqlite3.Connection | None = None) -> dict:
    """Veri tabanından ravi_id kaydını ve bağlı cerh-ta'dîl derecelerini döndürür.

    Kayıt yoksa bilgi uydurmaz; bulundu=False ve 'veri yok' mesajı döndürür.
    """
    own_conn = conn is None
    if own_conn:
        conn = db.connect()

    try:
        row = conn.execute(
            """
            SELECT ravi_id, tam_ad, kunye, nisbe, lakap, dogum, vefat, tabaka, sehir, kaynak, dis_kimlik
            FROM narrator
            WHERE ravi_id = ?
            """,
            (ravi_id,),
        ).fetchone()

        if row is None:
            return {
                "bulundu": False,
                "ravi_id": ravi_id,
                "tam_ad": None,
                "kunye": None,
                "nisbe": None,
                "lakap": None,
                "dogum": None,
                "vefat": None,
                "tabaka": None,
                "sehir": None,
                "dis_kimlik": None,
                "varyantlar": [],
                "dereceler": [],
                "hoca_sayisi": 0,
                "talebe_sayisi": 0,
                "mesaj": "veri yok",
                "kaynak": "veri_yok",
            }

        grading_rows = conn.execute(
            """
            SELECT munekkid, lafz, derece_kodu, kaynak, cilt, sayfa
            FROM grading
            WHERE ravi_id = ?
            ORDER BY derece_kodu IS NULL, derece_kodu ASC, kaynak ASC
            """,
            (ravi_id,),
        ).fetchall()

        alias_rows = conn.execute(
            "SELECT ad_varyanti FROM narrator_alias WHERE ravi_id = ? ORDER BY ad_varyanti",
            (ravi_id,),
        ).fetchall()

        hoca_sayisi = conn.execute(
            "SELECT COUNT(DISTINCT hoca_id) FROM teacher_student WHERE talebe_id = ?",
            (ravi_id,),
        ).fetchone()[0]

        talebe_sayisi = conn.execute(
            "SELECT COUNT(DISTINCT talebe_id) FROM teacher_student WHERE hoca_id = ?",
            (ravi_id,),
        ).fetchone()[0]

        dereceler = [
            {
                "munekkid": g["munekkid"],
                "lafz": g["lafz"],
                "derece_kodu": g["derece_kodu"],
                "kaynak": g["kaynak"],
                "cilt": g["cilt"],
                "sayfa": g["sayfa"],
            }
            for g in grading_rows
        ]

        return {
            "bulundu": True,
            "ravi_id": int(row["ravi_id"]),
            "tam_ad": row["tam_ad"],
            "kunye": row["kunye"],
            "nisbe": row["nisbe"],
            "lakap": row["lakap"],
            "dogum": row["dogum"],
            "vefat": row["vefat"],
            "tabaka": row["tabaka"],
            "sehir": row["sehir"],
            "dis_kimlik": row["dis_kimlik"],
            "varyantlar": [a["ad_varyanti"] for a in alias_rows],
            "dereceler": dereceler,
            "hoca_sayisi": int(hoca_sayisi),
            "talebe_sayisi": int(talebe_sayisi),
            "kaynak": row["kaynak"],
        }
    finally:
        if own_conn:
            conn.close()


def register(mcp) -> None:
    """get_narrator aracını MCP sunucusuna kaydeder."""

    def get_narrator_tool(ravi_id: int) -> dict:
        return get_narrator(ravi_id=ravi_id)

    mcp.tool(
        name="get_narrator",
        description=(
            "Verilen ravi_id için veri tabanındaki ravi kimlik bilgilerini "
            "(tam_ad, künye, nisbe, doğum/vefat hicrî yılları, Takrîb tabakası, şehir), "
            "bilinen isim varyantlarını ve cerh-ta'dîl (الجرح والتعديل) derecelerini "
            "kaynak/cilt/sayfa bilgisiyle döndürür. Sahih/zayıf hükmü vermez, yalnızca veri tabanı kanıtı sunar."
        ),
    )(get_narrator_tool)
