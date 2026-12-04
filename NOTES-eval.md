# NOTES-eval — Değerlendirme Altyapısı ve Etiketleme Süreci

## Ne yapıldı

Altın set etiketleri **uydurulmadan**, hadis uzmanının etiketleme sürecini ve otomatik faz değerlendirmelerini yürütecek tüm altyapı kuruldu:

1. **Şemalar (`eval/SCHEMA.md` + `eval/schemas/*.schema.json`)**
   - `eval/schemas/isnad_gold.schema.json`: 100 isnadlık altın set JSONL şeması (`hadith_id`, `isnad_ham`, `durum`, `beklenen_halkalar[{sira, ham_ad, sigha, ravi_id, emin_mi, ...}]`, `etiketleyen`, `tarih`, `not`).
   - `eval/schemas/ittisal_gold.schema.json`: 20 bilinen hadis için medâr (`beklenen_medar_ravi_id`) ve kopukluklar (`beklenen_kopukluklar`) şeması (Faz 2).
   - `eval/schemas/rag_gold.schema.json`: 30 soruluk RAG seti şeması (Faz 3 için yalnızca şema).
   - `eval/schemas/hallucination_gold.schema.json`: 30 uçtan uca analiz raporunun halüsinasyon denetim şeması.
   - `eval/schemas/tool_call_log.schema.json`: `hallucination_check.py` girdisi olan MCP araç çağrı kaydı JSONL şeması (`arac`, `girdi`, `cikti`).
   - `eval/SCHEMA.md`: Tüm altın setler, araç çağrı kaydı ve `eval/results.csv` sütun tanımı.

2. **Tabakalı İsnad Örnekleyici (`eval/sample_isnads.py`)**
   - Buhârî ve Müslim'den sabit tohumla (`--seed 42`) dengeli 100 isnad seçer; her kitap içinde `tahvilli` (`ح`), `kisa` ve `uzun` tabakalarına böler.
   - `hadis_mcp.tools.parse_isnad` ve `hadis_mcp.tools.resolve_narrator` (AGENTS.md imzalarıyla) çıktılarını kullanarak `beklenen_halkalar` alanını ön-doldurur; her kayda `"durum": "etiketlenmedi"` ve her halkaya `"emin_mi": false` koyar.
   - Çıktıyı `eval/gold/isnad_gold_TASLAK.jsonl` dosyasına yazar. DB veya Faz 1 araçları eksikse açık Türkçe hata mesajıyla çıkış kodu `1` döndürür.

3. **Etiketleme Kılavuzu (`eval/ETIKETLEME.md`)**
   - Hadis uzmanı için Türkçe kılavuz: halka sınırı ve sıralama (`sira=0` musannifin hocası), sîga seçimi, tahvîl (`ح`) kolları, mübhem ravi ve akrabalık ifadeleri, müşterek isimlerde `ravi_id` ve emin olunmayan durumda (`emin_mi: false`) izlenecek yol, JSONL doğrulama komutu.

4. **Otomatik Değerlendirme Koşucusu (`eval/run_eval.py`)**
   - Yalnızca `durum == "etiketlendi"` kayıtlarını değerlendirir (`etiketlenmedi`, `taslak_inceleniyor`, `atlandi` yok sayılır).
   - Metrikler (`hadis_mcp/normalize.py` üzerinden):
     - `halka_siniri_dogrulugu`: normalize edilmiş `ham_ad` dizileri üzerinde sıralı LCS F1 (hedef `>= 0.95`).
     - `ravi_esleme_ilk1`: `emin_mi == true` ve `ravi_id != null` halkalarda top-1 doğruluk (hedef `>= 0.85`).
     - `ravi_esleme_ilk3`: aynı kesin halkalarda top-3 doğruluk (hedef `>= 0.95`).
   - Sonuçları `eval/results.csv` dosyasına **ekler** (`tarih,faz,git_commit,metrik,deger,hedef,gecti_mi,n`).

5. **Otomatik Halüsinasyon Denetimi (`eval/hallucination_check.py`)**
   - Markdown rapor + JSONL araç çağrı kaydını alır.
   - Rapordaki Arapça ravi adlarını (neseb `بن/ابن/بنت`, künye `أبو/أبي/أبا/أم`, tablo ravi sütunları) ve cerh-ta'dîl alıntılarını (tırnaklı alıntılar ve derece/lafız tablo sütunları) çıkarır.
   - `hadis_mcp/normalize.py` ile normalize ederek yalnızca araç `cikti` alanlarındaki kayıtlara bağlar (araç `girdi`si kanıt sayılmaz).
   - Bağlanamayan iddiaları listeler, bağlılık oranını hesaplar (hedef `%100`); `%100` ise çıkış kodu `0`, bağlanamayan iddia varsa `1` döner.

6. **Testler (`tests/test_eval.py`)**
   - 5 JSON Schema doğrulama testi, `tests/fixtures.py` ile hem stub hem gerçek Faz 1 araçlarıyla `sample_isnads` testleri, çok kitaplı tabakalı örnekleme ve hata yönetimi testleri, sentetik etiketli setle `run_eval` metrik + CSV ekleme testleri, bağlı + uydurma ravi ve uydurma cerh-ta'dîl içeren sentetik raporla `hallucination_check` testleri.

## Nasıl çalıştırılır

```bash
# 1. Taslak 100 isnad üretme (birleştirilmiş hadis.db hazır olduğunda)
.venv/bin/python eval/sample_isnads.py data/processed/hadis.db \
  --out eval/gold/isnad_gold_TASLAK.jsonl --n 100 --seed 42

# 2. Uzman etiketlemesi sonrası değerlendirme ve results.csv'ye ekleme
.venv/bin/python eval/run_eval.py data/processed/hadis.db \
  eval/gold/isnad_gold.jsonl --faz faz1 --results eval/results.csv

# 3. Tek bir rapor üzerinde halüsinasyon kontrolü
.venv/bin/python eval/hallucination_check.py rapor.md arac_kaydi.jsonl
# JSON çıktısı ve isteğe bağlı CSV kaydı:
.venv/bin/python eval/hallucination_check.py rapor.md arac_kaydi.jsonl \
  --json --results eval/results.csv --faz faz1

# 4. Değerlendirme testlerini çalıştırma
.venv/bin/python -m pytest -v tests/test_eval.py
```

## Test sonucu

- `tests/test_eval.py`: `15 passed in 0.16s`
- Tüm test paketi (`.venv/bin/python -m pytest -q`): `46 passed in 0.58s`
- Yeni paket kurulmadı (`jsonschema` 4.26.0 `.venv` içinde hazırdı; bu nedenle `requirements-eval.txt` gerekmedi).

## Plan ölçütlerine göre ölçülen değerler

- **Gerçek altın set ölçümleri:** Henüz yok. Ortak `data/processed/hadis.db` orkestratör tarafından birleştirilip `sample_isnads.py` ile taslak çıkarıldıktan sonra hadis uzmanı `eval/gold/isnad_gold.jsonl` dosyasını etiketleyecek; ilk gerçek ölçüm bu aşamada `eval/results.csv` içine yazılacaktır.
- **Altyapı doğrulaması:** `tests/fixtures.py` üzerinde gerçek Faz 1 araçlarıyla (`parse_isnad` + `resolve_narrator`) `sample_isnads.py` uçtan uca doğrulandı; sentetik testlerde tüm metrik formülleri ve halüsinasyon yakalama mantığı doğrulandı.

## Bilinen sorunlar / engeller

1. `data/processed/hadis.db` henüz birleştirilmediği için `eval/gold/isnad_gold_TASLAK.jsonl` üretilmedi (birleştirme sonrası tek komutla üretilebilir).
2. `hallucination_check.py` serbest metindeki tek kelimelik Arapça ravi isimlerini (ör. neseb/künye olmadan ve tablo dışında geçen çıplak `"سفيان"`) kasıtlı olarak agresif eşlemez (Türkçe/Arapça normal kelimelerde yanlış pozitif üretmemek için). Tek kelimelik isimler Markdown tablolarındaki `Ravi` / `Ham İsim` sütunlarından yakalanır; rapor şablonlarında isnad halkalarının tabloyla veya tam/nesebli isimle yazılması önerilir.
3. Faz 2 (`ittisal_gold.jsonl`) ve Faz 3 (`rag_gold.jsonl`) için şemalar hazırlandı; bunların otomatik değerlendirme betikleri ilgili altın setler etiketlendiğinde `eval/run_eval.py`'ye ek alt-komut veya ayrı betik olarak eklenebilir.

## Orkestratöre öneriler

1. `hadith_only.db` ve `narrators_only.db` birleştirilip `data/processed/hadis.db` oluşturulduğunda hemen `.venv/bin/python eval/sample_isnads.py data/processed/hadis.db` çalıştırılarak `eval/gold/isnad_gold_TASLAK.jsonl` üretilip `eval/ETIKETLEME.md` ile birlikte hadis uzmanına iletilmelidir.
2. MCP istemcisinden (Claude Desktop veya test koşucusu) uçtan uca rapor üretilirken tüm MCP araç çağrılarının `eval/schemas/tool_call_log.schema.json` biçiminde JSONL olarak kaydedilmesi sağlanırsa, 30 raporluk halüsinasyon kontrolü doğrudan `eval/hallucination_check.py` ile otomatikleştirilebilir.
3. `tests/test_eval.py` şema doğrulaması için `jsonschema` kullanır (şu an `mcp` bağımlılığı üzerinden `.venv`'de kurulu); uzun vadede `pyproject.toml` `dev` grubuna eklenmesi faydalı olabilir.
