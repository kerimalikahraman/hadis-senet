"""MCP sunucusu (mcp 2.x MCPServer, eski adıyla FastMCP) giriş noktası. ORTAK DOSYA — yalnızca entegrasyon adımında düzenlenir.

Her araç hadis_mcp/tools/<ad>.py içinde `register(mcp)` fonksiyonu tanımlar;
burada import edilip çağrılır. Modül henüz yoksa atlanır.

Çalıştırma: .venv/bin/python -m hadis_mcp.server
"""
from __future__ import annotations

import importlib
import logging

from mcp.server.mcpserver import MCPServer  # mcp 2.x (eski adı FastMCP)

mcp = MCPServer("hadis-senet")

TOOL_MODULES = [
    # Faz 1
    "search_hadith",
    "parse_isnad",
    "resolve_narrator",
    "get_narrator",
    # Faz 2
    "check_ittisal",
    "analyze_isnad",
    "build_tarik_tree",
    # Kur'ân-ı Kerîm (Tur 7)
    "search_quran",
    "get_ayah",
    "ayet_hadis",  # ayah_hadiths + hadith_ayahs (Tur 8)
    "tefsir",      # get_tafsir + search_tafsir (Tur 10, Elmalılı)
    # MCP resources (derece sözlüğü, sîga listesi)
    "resources",
]

for name in TOOL_MODULES:
    try:
        mod = importlib.import_module(f"hadis_mcp.tools.{name}")
    except ModuleNotFoundError as e:
        if e.name == f"hadis_mcp.tools.{name}":
            logging.warning("araç modülü yok, atlandı: %s", name)
            continue
        raise
    mod.register(mcp)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
