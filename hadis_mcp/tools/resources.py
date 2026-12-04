"""MCP kaynakları (resources): Takrîb derece sözlüğü ve rivayet sîgaları listesi.

Model bu kaynakları okuyarak cerh-ta'dîl mertebelerini ve tahammül/edâ sîgalarını
tutarlı ve doğru terminolojiyle kullanır.
"""
from __future__ import annotations

import json

from hadis_mcp import derece, sigha

DERECE_URI = "hadis://sozluk/dereceler"
SIGHA_URI = "hadis://sozluk/sighalar"


def get_derece_sozlugu() -> dict:
    """Takrîbü't-Tehzîb 12 mertebe derece sözlüğünü döndürür."""
    return {
        "ad": "Takrîbü't-Tehzîb Derece Sözlüğü (مراتب الجرح والتعديل)",
        "aciklama": (
            "İbn Hacer el-Askalânî'nin Takrîbü't-Tehzîb mukaddimesindeki 12 mertebe ölçeği "
            "(1 = Sahabe … 12 = Kezzâb/Vaddâ'). Hesaplamalar derece_kodu ile, raporlar "
            "veri tabanındaki orijinal Arapça lafızla yapılır."
        ),
        "dereceler": derece.DERECELER,
        "kaynak": "hadis_mcp.derece",
    }


def get_sigha_listesi() -> dict:
    """Hadis rivayet sîgaları (ألفاظ الأداء والتحمل) ve tahvîl ('ح') sözlüğünü döndürür."""
    return {
        "ad": "Hadis Rivayet Sîgaları Sözlüğü (صيغ الأداء والتحمل)",
        "aciklama": (
            "İsnad halkaları arasındaki rivayet sîgaları, türleri (semâ/ihbar/inbâ/an'ane/enne vb.), "
            "kısaltmaları (ثنا، نا، أنا vb.) ve tahvîl ('ح') işareti."
        ),
        "sighalar": sigha.SIGHALAR,
        "tahvil": sigha.TAHVIL,
        "kaynak": "hadis_mcp.sigha",
    }


def register(mcp) -> None:
    """Derece sözlüğü ve sîga listesini MCP resources olarak kaydeder."""

    @mcp.resource(
        DERECE_URI,
        name="derece_sozlugu",
        title="Takrîb Derece Sözlüğü",
        description=(
            "Takrîbü't-Tehzîb 12 mertebe cerh-ta'dîl (الجرح والتعديل) derece sözlüğü "
            "(1=Sahabe .. 12=Kezzâb/Vaddâ') ve örnek Arapça lafızlar."
        ),
        mime_type="application/json",
    )
    def derece_sozlugu_resource() -> str:
        return json.dumps(get_derece_sozlugu(), ensure_ascii=False, indent=2)

    @mcp.resource(
        SIGHA_URI,
        name="sigha_listesi",
        title="Rivayet Sîgaları ve Tahvîl Sözlüğü",
        description=(
            "Hadis rivayet sîgaları (حدثنا، أخبرنا، سمعت، عن، أن vb.), türleri "
            "(سماع/إخبار/عنعنة/أننة), kısaltmaları (ثنا، نا، أنا) ve tahvîl ('ح') işareti."
        ),
        mime_type="application/json",
    )
    def sigha_listesi_resource() -> str:
        return json.dumps(get_sigha_listesi(), ensure_ascii=False, indent=2)
