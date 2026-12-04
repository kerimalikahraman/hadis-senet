Sen "araclar-faz1" agentısın. Önce `AGENTS.md` ve `PLAN.md`'yi (özellikle "MCP araçları", "Başarı ölçütleri") oku; kurallara, dosya sahipliğine ve AGENTS.md'deki fonksiyon imzalarına birebir uy (analiz-faz2 agentı bu imzalara paralel olarak kod yazıyor).

Gerçek veri henüz yüklenmedi; geliştirme ve testleri `tests/fixtures.py`'deki `build_fixture_db()` ile yap. Kod gerçek veriyle de çalışmalı (aynı şema).

Görev — Faz 1 MCP araçları:
1. `hadis_mcp/sigha.py`: `SIGHALAR` — sîga listesi (حدثنا، حدثني، أخبرنا، أخبرني، أنبأنا، سمعت، سمع، عن، أن، قال، ذكر، ...) her biri için tür (sema/ihbar/an'ane/enne/...), normalize biçimi ve kısaltmaları (ثنا، نا، أنا، أخبرنا→أنا vb.). Tahvîl "ح" işaretini de tanımla.
2. `hadis_mcp/tools/parse_isnad.py`: isnad metni → sıralı halkalar (ham isim + sîga). Kural seti; "قال"/"أنه سمع"/"يقول" gibi bağlaçları isimden ayır; "رضى الله عنه" gibi duaları at; "ح" tahvîl durumunda birden çok zincir döndür (çıktıya `"zincirler"` ekleyebilirsin ama `"halkalar"` ilk zinciri vermeye devam etmeli). pyHadith 3.14'te çalışıyorsa yardımcı olarak kullanabilirsin.
3. `hadis_mcp/tools/resolve_narrator.py`: `narrator_alias.ad_norm` üzerinde tam + bulanık eşleme (rapidfuzz), sonra komşu halkalarla filtre/yeniden puanlama: teacher_student kaydı, vefat yılı/tabaka uyumu. Aday listesi + 0..1 skor + okunur gerekçe. `kesin` yalnızca tek güçlü aday ve belirgin skor farkı varsa True. Fikstürdeki "عبد الله بن الزبير" iki kişiye gider (Humeydî ve sahabî): komşu "سفيان" ise Humeydî öne çıkmalı — bunu test et.
4. `hadis_mcp/tools/get_narrator.py`, `hadis_mcp/tools/search_hadith.py` (FTS5 trigram; girdi normalize edilir; 3 harften kısa sorguda LIKE'a düş; kitap/no/isnad/metin ön izlemesi ve kaynak döndür).
5. `hadis_mcp/tools/resources.py`: MCP resources olarak derece sözlüğü (`hadis_mcp.derece.DERECELER`) ve sîga listesi; `register(mcp)` içinde `mcp.resource(...)` ile.
6. Her araç için `register(mcp)`; açıklamalar modelin doğru kullanacağı şekilde Türkçe+Arapça terimlerle. `.venv/bin/python -c "import hadis_mcp.server"` hatasız çalışmalı ve araçlar listelenmeli (mcp 2.x API'sini site-packages'tan oku).
7. `tests/test_tools_faz1.py`: her araç için birim testleri, MCP katmanı için de araçların kayıtlı olduğunu doğrulayan bir test.
8. `README.md`: kurulum, sunucuyu çalıştırma, Claude Desktop / Claude Code'a MCP sunucusu olarak ekleme (stdio, `.venv/bin/python -m hadis_mcp.server`, `HADIS_DB` ortam değişkeni), MCP Inspector ile deneme.

Bitince pytest çalıştır ve `NOTES-araclar-faz1.md`'yi doldur.
