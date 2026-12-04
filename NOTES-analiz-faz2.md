# NOTES-analiz-faz2

## Ne yapıldı

Faz 2 analiz araçları ve çizge motoru uygulandı, MCP sunucusuna kayıt sözleşmeleri eklendi ve fikstür + sentetik senaryolarla test edildi:

1. **`hadis_mcp/tools/check_ittisal.py`** — `check_ittisal(ravi_a, ravi_b, conn=None)` + `register(mcp)`
   - **Yön sözleşmesi:** `ravi_a` = talebe (isnadda daha küçük `sira`, rivayeti alan), `ravi_b` = hoca (isnadda daha büyük `sira`, rivayeti veren).
   - **Kanıt katmanları:** `teacher_student` (her iki yönde: doğrudan + ters yön / müdebbeç), doğum/vefat kronolojisi (doğum yılı yoksa `VARSAYILAN_OMUR_YIL=70` ve tabaka farkından tahmin yapılır ve gerekçede tahmin olduğu açıkça belirtilir), Takrîb tabaka farkı, şehir karşılaştırması (`hadis_mcp.normalize.normalize_name`).
   - **Adlandırılmış eşikler:** `MIN_TAHAMMUL_YASI=5`, `MAKUL_TAHAMMUL_YASI=10`, `VARSAYILAN_OMUR_YIL=70`, `MAKS_VEFAT_FARKI_UYGUN=75`, `MAKS_VEFAT_FARKI_KOPUK=100`, `MIN_VEFAT_FARKI_KOPUK=-80`, `MAKS_TABAKA_FARKI_UYGUN=3`, `MAKS_TABAKA_FARKI_SUPHELI=4`, `TABAKA_FARKI_KOPUK=5`, `MIN_TABAKA_FARKI_UYGUN=-1`, `MIN_TABAKA_FARKI_KOPUK=-4`.
   - **Eksik veri kuralı:** Tarih/hoca/tabaka verisi eksikse veya ravi veri tabanında yoksa asla `"uygun"` denmez; `durum="şüpheli"`, `ozet="şüpheli — veri yok"` döndürülür.
   - Her çıktı `kaynak`, `gerekceler` ve `tetiklenen_kurallar` alanlarını taşır.

2. **`hadis_mcp/tools/analyze_isnad.py`** — `analyze_isnad(hadith_id=None, isnad=None, conn=None)` + `register(mcp)`
   - **Birincil yol (`hadith_id`):** `isnad_link` tablosunu `sira ASC` sırasıyla okur; `get_narrator` modülü varsa onu, yoksa doğrudan SQL ile `narrator` + `grading` sorgular.
   - **Opsiyonel ham-metin yolu (`isnad` veya `isnad_link` boşsa):** `parse_isnad` ve `resolve_narrator` modüllerini yalnızca mevcutsa AGENTS.md imzalarıyla çağırır; modüller yoksa kontrollü hata sözlüğü döner.
   - **Çıktı:** `zincir` (ravi kimliği + Takrîb orijinal lafzı + `derece_kodu`), ardışık `ittisal` sonuçları, `en_zayif_halka` (en yüksek `derece_kodu`; `belirsiz_esleme`, `zincirde_belirsiz_esleme_var`, `zincirde_cozulemeyen_var` bayrakları ve `uyari`), `cozulemeyen_halkalar`, `belirsiz_halkalar`, `derecesiz_halkalar`, `kopuk_baglantilar`, `supheli_baglantilar`, `kaynak`.
   - Hüküm (sahih/hasen/zayıf) üretmez; her çıktıda `"not": "Bu bir hüküm değildir; kanıt özetidir."` bulunur.

3. **`hadis_mcp/graph.py` + `hadis_mcp/tools/build_tarik_tree.py`** — `build_tarik_tree(hadith_id, conn=None)` + `register(mcp)`
   - **Benzer metin tarama:** `hadith_fts` (FTS5 trigram, `metin_norm` sütunu) ile aday rivayetleri çeker, `hadis_mcp.normalize.normalize_name` + `rapidfuzz.fuzz.WRatio` (`METIN_BENZERLIK_ESIGI=75.0`) ile süzer.
   - **Çizge:** `build_tarik_digraph()` tüm eşleşen rivayetlerin `isnad_link` zincirlerini `hoca -> talebe` yönlü NetworkX `DiGraph` üzerinde birleştirir (çözülmüş düğüm anahtarı = `ravi_id`).
   - **Medâr analizi:** `find_medar_candidates()` en az 2 tarikin birleşip farklı talebelere dallandığı (`out_degree >= 2`) en yakın ortak ravileri (`ana_medar` / `feri_medar`) gerekçesiyle sıralar; dallanma yoksa birleşim/ortak ravi yedeğine düşer.
   - **Görselleştirme:** `to_mermaid()` (geçerli `flowchart TD`, tırnaklı etiketler, `classDef medar`) ve `to_dot()` (geçerli Graphviz `digraph`).

4. **`tests/test_tools_faz2.py`**
   - Fikstür 1 tüm halkalar `"uygun"`, Fikstür 2 Süfyân→Ömer `"kopuk"`, ters `teacher_student`, eksik veri (`şüpheli — veri yok`), kesin doğum/vefat tahammül eşikleri, belirsiz eşleme + çözülemeyen halka, koşullu (`pytest.importorskip`) Faz 1 ham-metin entegrasyonu, geçici DB üzerinde Yahyâ b. Saîd merkezli 3-tarik medâr testi + alakasız hadis eleme, Mermaid & DOT sözdizimi doğrulaması, `HADIS_DB` varsayılan bağlantı ve `MCPServer` kayıt testi.

## Nasıl çalıştırılır

```bash
# Faz 2 birim ve entegrasyon testleri
.venv/bin/python -m pytest tests/test_tools_faz2.py -q

# Tüm test paketi
.venv/bin/python -m pytest -q

# MCP sunucusundaki kayıtlı araçları doğrulama
.venv/bin/python -c "import hadis_mcp.server as s; print(sorted(t.name for t in s.mcp._tool_manager.list_tools()))"

# MCP sunucusunu başlatma (HADIS_DB ile)
HADIS_DB=data/processed/hadis.db .venv/bin/python -m hadis_mcp.server
```

## Test sonucu

- `tests/test_tools_faz2.py`: `19 passed in 0.47s`
- Tüm test paketi (`.venv/bin/python -m pytest -q`): `45 passed in 0.60s`
- Yeni harici paket gerekmedi (`requirements-analiz-faz2.txt` oluşturulmadı).

## Plan ölçütlerine göre ölçülen değerler

- **Fikstür doğrulaması (MVP geliştirme seti):**
  - Buhârî 1 zinciri (`hadith_id=1`): 6/6 halka çözüldü, 5/5 ittisal bağlantısı `"uygun"`, en zayıf halka doğru (`ravi_id=3`, `derece_kodu=3`, `"ثقة له أفراد"`).
  - Sentetik kopuk zincir (`hadith_id=2`): `Humeydî -> Süfyân` `"uygun"`, `Süfyân -> Ömer` `"kopuk"` (`vefat_farki=175`, `tabaka_farki=7`).
  - Sentetik 3-tarik medâr seti (Yahyâ b. Saîd merkezli + 1 alakasız hadis): 3/3 benzer tarik yakalandı, alakasız hadis elendi, ana medâr olarak `ravi_id=4` (Yahyâ b. Saîd, `tarik_sayisi=3`, `talebe_sayisi=3`) tek aday olarak tespit edildi; Mermaid ve DOT sözdizimi doğrulandı.
  - Kaynaklılık (halüsinasyon ölçütü): Tüm araç çıktıları yalnızca DB kayıtlarını kullanır ve `kaynak` alanı taşır (%100 DB bağlantılı); hiçbir araç hüküm üretmez.
- **Not:** Planın Faz 2 geçiş koşulu olan "20 bilinen hadiste uzman kontrolüyle medâr ve kopukluk" ölçümü gerçek Buhârî+Müslim verisi (`hadis.db`) birleştirildikten sonra `eval` aşamasında ölçülecektir.

## Bilinen sorunlar / engeller

1. **Gerçek veri henüz birleştirilmedi:** Tüm testler `tests/fixtures.py` ve geçici test DB'leri üzerinde yürütüldü. Gerçek `hadis.db` yüklendiğinde `METIN_BENZERLIK_ESIGI` (75.0) ve `MAX_FTS_ADAY` (200) değerlerinin büyük korpustaki (özellikle çok kısa veya çok uzun metinlerdeki) performansı/duyarlılığı `eval` setiyle kalibre edilmelidir.
2. **Kopuk zincirde ham-metin `resolve_narrator` etkileşimi:** Fikstür 2'nin ham isnad metni (`isnad=...`) ile çağrıldığında `resolve_narrator`, Süfyân–Ömer arasındaki vefat/tabaka uyumsuzluğu nedeniyle tek adaylı kayıtlarda dahi `skor`'u düşürüp `kesin=False` döndürmektedir. `analyze_isnad`, AGENTS.md ilke 4 gereği `kesin=False` olan raviyi zorla kesinleştirmediği için bu halkaları `belirsiz_halkalar` altında raporlar (`hadith_id=2` birincil `isnad_link` yolunda ise doğrudan `"kopuk"` yakalanır).

## Orkestratöre öneriler

1. **Gerçek DB entegrasyonu sonrası kalibrasyon:** `hadis.db` oluşturulduğunda `build_tarik_tree` için kısa metinler (3–5 kelimelik hadisler) ve uzun kıssa metinleri üzerinde `METIN_BENZERLIK_ESIGI` ve FTS5 aday limiti (`MAX_FTS_ADAY`) gözden geçirilmelidir.
2. **İsnad sırası vs. ham-metin kopukluk tespiti:** `resolve_narrator` tek benzersiz tam-isim adayı olduğunda (ör. `"عمر بن الخطاب"`), kronolojik uyumsuzluğun ravi kimliği belirsizliğinden değil gerçek isnad kopukluğundan kaynaklanabileceğini ayırt eden bir bayrak (ör. `baglam_uyumsuz: bool`) eklenmesi ham-metin yolunda kopukluk tespitini güçlendirecektir.
3. **Veri tabanı birleştirme notu:** `build_tarik_tree` FTS5 trigram tablosuna (`hadith_fts`) güvendiği için orkestratör `hadis.db`'yi birleştirdikten sonra mutlaka `hadis_mcp.db.rebuild_fts(conn)` çağırmalıdır.
