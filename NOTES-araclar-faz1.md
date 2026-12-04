# NOTES-araclar-faz1

## Ne Yapıldı

Faz 1 MCP araçları, sîga sözlüğü, MCP kaynakları (resources), birim testleri ve kullanıcı belgeleri geliştirildi:

1. **`hadis_mcp/sigha.py`**:
   - `SIGHALAR`: 24 rivayet sîgası (`حدثنا`, `حدثني`, `حدثه`, `أخبرنا`, `أخبرني`, `أنبأنا`, `سمعت`, `سمع`, `عن`, `أن`, `قال`, `ذكر`, `كتب إلي`, `ناولني`, `أجاز لي`, `قرأت على`, `بلغني` vb.); her biri için `sigha`, `norm` (`hadis_mcp.normalize.normalize`), `tur` (sema/ihbar/inba/an'ane/enne/kavl/mukatebe/munavele/icaze/arz/belag), `tur_ar`, `tasrih` (bool), `kisaltmalar` (`ثنا`, `نا`, `ثني`, `ني`, `أنا`, `أرنا`, `أبنا` vb.) ve `aciklama`.
   - `TAHVIL`: tahvîl (`ح`) işareti tanımı.
   - Yardımcılar: `classify_sigha()`, `canonical_sigha()`, `is_tasrih()`.
2. **`hadis_mcp/tools/parse_isnad.py`**:
   - Kural tabanlı isnad ayrıştırıcı (`parse_isnad(isnad: str)`), `AGENTS.md` sözleşmesine birebir uyumlu çıktı (`halkalar`, `kaynak="kural_seti"`) ve tahvîl (`ح`) durumunda çoklu zincir (`zincirler`, `tahvil_sayisi`; `halkalar` ilk zinciri döndürür).
   - Duaları (`رضي الله عنه`, `صلى الله عليه وسلم`, `رحمه الله` vb.) ve dua sonrası hal/mekân ifadelerini (`على المنبر` vb.) temizler; bileşik bağlaçları (`قال حدثنا`, `أنه سمع`, `يقول سمعت`, `كلاهما عن`) isimden ayırır; kısaltmaları kanonik sîgalara çevirir; peygamber (ﷺ) anımında veya sahabe sonrası metin başlangıcında (`أنها قالت ...`) zinciri durdurur.
   - Orijinal harekeleri `ham_ad` alanında korur; eşleme/ayrıştırma için yalnızca `hadis_mcp.normalize.normalize()` kullanır.
3. **`hadis_mcp/tools/resolve_narrator.py`**:
   - `resolve_narrator(ham_ad, onceki=None, sonraki=None, conn=None, limit=5)` — `narrator_alias.ad_norm` üzerinde tam + `rapidfuzz` bulanık eşleme (büyük DB'ler için SQL ön filtreli, ≤5000 satırda tam taramalı).
   - Komşu halkalar (`onceki` = talebe / `sira-1`, `sonraki` = hoca / `sira+1`, ham ad veya `ravi_id` olarak) ile `teacher_student`, vefat yılı ve tabaka uyumu üzerinden yeniden puanlama ve okunur `gerekce`.
   - Emin değilse `kesin=False` ile aday listesini döndürür; `kesin=True` yalnızca güçlü skor (`>= 0.80`) ve belirgin fark (`>= 0.12`) varsa verilir.
4. **`hadis_mcp/tools/get_narrator.py`**:
   - `get_narrator(ravi_id, conn=None)` — kimlik, tarihler, tabaka, şehir, varyantlar, hoca/talebe sayıları ve `dereceler` (`munekkid`, `lafz`, `derece_kodu`, `kaynak`, `cilt`, `sayfa`) döndürür; kayıt yoksa `"veri yok"` döner.
5. **`hadis_mcp/tools/search_hadith.py`**:
   - `search_hadith(sorgu, kitap=None, limit=10, conn=None)` — girdiyi `normalize()` ile normalize eder; 3+ karakterde SQLite FTS5 trigram (`hadith_fts`, bitişik öbek + çok kelimeli AND), <3 karakterde `LIKE` yedeğine düşer; harekeli `isnad_onizleme`, `metin_onizleme`, `kitap`, `no`, `kaynak` döndürür.
6. **`hadis_mcp/tools/resources.py`**:
   - `hadis://sozluk/dereceler` (`hadis_mcp.derece.DERECELER` dinamik okunur) ve `hadis://sozluk/sighalar` (`hadis_mcp.sigha.SIGHALAR` + `TAHVIL`) MCP kaynakları `mcp.resource(...)` ile kaydedildi.
7. **`tests/test_tools_faz1.py`**:
   - Tüm Faz 1 araçları, sîga sözlüğü, fikstür belirsizlik testi (`عبد الله بن الزبير` + `سفيان` → Humeydî), FTS5 + kısa sorgu LIKE testi ve MCP sunucu araç/kaynak kayıt doğrulama testi.
8. **`README.md`**:
   - Kurulum, `HADIS_DB`, stdio çalıştırma, Claude Desktop, Claude Code ve MCP Inspector yönergeleri.

## Nasıl Çalıştırılır

```bash
# Birim testleri (yalnızca Faz 1)
.venv/bin/python -m pytest tests/test_tools_faz1.py -q

# Tüm test paketi
.venv/bin/python -m pytest -q

# MCP sunucu import ve araç/kaynak listesi kontrolü
.venv/bin/python -c "import asyncio, hadis_mcp.server as s; print([t.name for t in asyncio.run(s.mcp.list_tools())]); print([str(r.uri) for r in asyncio.run(s.mcp.list_resources())])"

# MCP sunucusunu stdio ile çalıştırma
HADIS_DB="$(pwd)/data/processed/hadis.db" .venv/bin/python -m hadis_mcp.server
```

## Test Sonucu

`.venv/bin/python -m pytest tests/test_tools_faz1.py -q` son satırı:

```text
12 passed in 0.43s
```

## Plan Ölçütlerine Göre Ölçülen Değerler

- **Senet çözümleme (`parse_isnad`)**: Fikstürdeki Buhârî 1 (6/6 halka ve sîga) ve sentetik KOPUK-1 (3/3 halka ve sîga) %100 doğru; tahvîl (`ح`), kısaltmalar (`ثنا`, `نا`, `أنا`), dua temizliği ve metin sonu ayrımı doğrulandı. (100 isnadlık altın set `eval` agentı tamamlandığında ölçülecek.)
- **Ravi eşleme (`resolve_narrator`)**: Fikstürde belirsiz `"عبد الله بن الزبير"` komşusuz `kesin=False` (2 aday: Humeydî ve Sahabî); `sonraki="سفيان"` veya `sonraki=5` ile ilk adayda Humeydî (`ravi_id=6`, `kesin=True`, hoca-talebe + vefat + tabaka gerekçeli).
- **Halüsinasyon / kaynak kuralı**: Tüm araç çıktıları `kaynak` alanı taşır; veri tabanında olmayan kayıtlar için `"veri yok"` / `kesin=False` döner; hiçbir araç "sahih/zayıf" hükmü üretmez.
- **MCP entegrasyonu**: `import hadis_mcp.server` hatasız; `search_hadith`, `parse_isnad`, `resolve_narrator`, `get_narrator` araçları ve `hadis://sozluk/dereceler`, `hadis://sozluk/sighalar` kaynakları kayıtlı.

## Bilinen Sorunlar / Engeller

- `pyHadith` sanal ortamda kurulu değildi; ek dış bağımlılık eklemeden saf Python kural tabanlı ayrıştırıcı yazıldı (Python 3.14 ile tam uyumlu, hızlı ve deterministik).
- Gerçek Buhârî/Müslim ve Takrîb verileri henüz `hadis.db`'ye birleştirilmediğinden testler `tests/fixtures.py` ile yürütüldü. Büyük veri tabanında (~20 bin ravi) `resolve_narrator` SQL ön filtreleme yolu (>5000 alias eşiği) kodlandı ancak gerçek hacimde gecikme/isabet oranı birleştirme sonrası `eval` ile ayrıca ölçülmeli.
- Çok nadir olarak aynı isnad satırında birden fazla hocanın ortak anıldığı karmaşık Müslim kalıplarında (ör. `"قال إسحاق أخبرنا وقال زهير حدثنا"`) halka bölünmesi iyileştirilebilir; 100 isnadlık altın sette görülecek gerçek örneklere göre kural seti ince ayar yapılabilir.

## Orkestratöre Öneriler

- `hadis.db` birleştirildiğinde `db.rebuild_fts(conn)` çağrısının mutlaka yapıldığından emin olun (`search_hadith` FTS5 trigram indeksi buna dayanır).
- `hadis_mcp/tools/resources.py` doğrudan `hadis_mcp.derece.DERECELER` referansını okur; `veri-ravi` agentı `derece.py`'yi güncellediğinde ek değişiklik gerekmez.
- `analiz-faz2` ile ortak sözleşme imzaları (`parse_isnad`, `resolve_narrator`, `get_narrator`, `hadis_mcp.sigha.SIGHALAR`) birebir korundu; birleştirme sonrası tüm `pytest -q` paketini birlikte koşturmanız önerilir.
