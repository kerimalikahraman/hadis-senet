Sen "zincir" agentısın. Önce `AGENTS.md` (özellikle en alttaki "Tur 2" bölümü), `PLAN.md` ve `NOTES-entegrasyon.md`'yi oku. Kurallara ve dosya sahipliğine uy.

Sorunlar:
- (a) Tahvîl (ح) içeren 745 isnadın yalnızca ilk zinciri `isnad_link`'e yazılıyor.
- (b) Müslim'de ana metnin ardından gelen "و حدثنا ... بمثله / بنحوه" mütâbaat tarikleri `metin_ham` içinde kalıyor; ne zincir ne metin olarak ayrılıyor.

Şema hazır (`hadis_mcp/db.py`): `hadith_zincir` (hadith_id, zincir_no, tur: ana/tahvil/mutabaat, isnad_ham, not_ham, kaynak) ve `isnad_link.zincir_no`.

1. **Mütâbaat ayrıştırma** (`etl/hadith_split.py` + `etl/hadith_load.py`):
   - Metin sonundaki mütâbaat bloklarını ayır. `metin_ham` / `metin_norm` yalnızca ana metni tutsun; `tam_ham` değişmesin.
   - Her bloğun isnadını `hadith_zincir`'e `tur='mutabaat'` olarak yaz. "بمثله / بنحوه / وزاد / غير أنه قال" gibi notları `not_ham`'a koy.
   - Ana isnad `zincir_no=0, tur='ana'` olarak yazılsın.
   - Göz kontrolü: rastgele 30 Müslim kaydında ayırma doğruluğunu ölç ve rapor et.
2. **Tahvîl:**
   - `parse_isnad`'ın `zincirler` çıktısında, ح'den sonraki zincirin birleşme noktası sonrasını (ortak kısım) da içerip içermediğini kontrol et.
   - Her zincir musannifin hocasından sahabeye kadar TAM olmalı; ortak üst kısım her zincire eklenmeli. Gerekirse `parse_isnad`'ı düzelt. `halkalar` alanı ilk zinciri vermeye devam etmeli (imza sabit).
   - Tahvîl zincirlerini `hadith_zincir`'e `tur='tahvil'` olarak yaz.
3. **`etl/isnad_link_build.py`:**
   - `hadith_zincir`'deki tüm zincirleri işle ve `isnad_link`'e `zincir_no` ile yaz.
   - Mevcut belirsizlik ve kesinlik kurallarını koru (dosyanın docstring'i).
4. **`analyze_isnad` ve `build_tarik_tree`:**
   - `analyze_isnad(hadith_id=...)`: varsayılan olarak ana zinciri analiz et. Ek bir `zincir_no` parametresi, ya da tüm zincirlerin özetini döndüren bir alan ekle. Mevcut çıktı alanları değişmez.
   - `build_tarik_tree`: tahvîl ve mütâbaat zincirlerini de ağaca kat. Medâr hesabı aynı rivayetin farklı zincirlerini ayrı tarik saysın.
5. **Deneme veri tabanı:** `data/processed/zincir_dev.db`. Yükleme sırası:
   ```bash
   .venv/bin/python -m etl.hadith_load data/processed/zincir_dev.db
   .venv/bin/python -m etl.narrator_load data/processed/zincir_dev.db
   .venv/bin/python -m etl.isnad_link_build data/processed/zincir_dev.db --jobs 10
   ```
   Tam `isnad_link` yüklemesi ~25 dk sürer. Geliştirirken `--limit` kullan; en sonda bir kez tam çalıştır.
6. **Testler:** `tests/test_zincir.py`. Tahvîlli gerçek isnad örnekleri, mütâbaat ayırma örnekleri (en az 10 gerçek Müslim kaydı) ve şema değişikliği yüzünden bozulan mevcut testlerin düzeltilmesi. Tüm paket geçmeli.
7. **`NOTES-zincir.md`:** zincir sayıları (ana / tahvil / mutabaat), ayırma doğruluğu, Buhârî 1 ve bir tahvîlli Müslim hadisi için tarik ağacının önce/sonra karşılaştırması, bilinen sorunlar.

Not: `eslem` agentı paralel olarak `resolve_narrator.py` üzerinde çalışıyor. İmzası sabit; dosyasına dokunma.
