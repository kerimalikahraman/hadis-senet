# Değerlendirme Altın Setleri ve Kayıt Şemaları

Bu belge, `PLAN.md` içindeki "Başarı ölçütleri" ve "Değerlendirme ve test" bölümlerine uygun olarak tüm altın set dosyalarının (JSONL), araç çağrı kayıtlarının ve metrik günlüğünün (`eval/results.csv`) biçimlerini tanımlar.

> **Önemli ilke:** Altın set etiketleri yalnızca hadis uzmanı (veya RAG için ekip doğrulaması) tarafından doldurulur; otomatik betikler yalnızca `durum: "etiketlenmedi"` taşıyan taslak üretir.

## Genel Kurallar

- **Dosya biçimi:** Tüm altın setler ve araç çağrı kayıtları **JSONL** (JSON Lines, UTF-8, satır başına tek geçerli JSON nesnesi) biçimindedir.
- **Şema doğrulama:** Makinece doğrulanabilir JSON Schema (Draft 2020-12) dosyaları `eval/schemas/` klasöründedir.
- **Ortak yaşam döngüsü alanı (`durum`):**
  - `"etiketlenmedi"`: Taslak veya ön-doldurulmuş kayıt; değerlendirmede **kullanılmaz**.
  - `"taslak_inceleniyor"`: Uzman incelemesi sürüyor; değerlendirmede **kullanılmaz**.
  - `"etiketlendi"`: Uzman tarafından onaylandı; `eval/run_eval.py` **yalnızca** bu kayıtları kullanır.
  - `"atlandi"`: Bozuk metin veya kapsam dışı kayıt; `not` alanında gerekçe yazılır, değerlendirmede kullanılmaz.
- **Orijinal metin:** Arapça metinler orijinal (harekeli) biçimiyle saklanır; karşılaştırma ve eşleme daima `hadis_mcp/normalize.py` üzerinden yapılır.

---

## 1. İsnad ve Ravi Eşleme Altın Seti (100 isnad)

- **Şema dosyası:** `eval/schemas/isnad_gold.schema.json`
- **Taslak çıktı:** `eval/gold/isnad_gold_TASLAK.jsonl` (`eval/sample_isnads.py` üretir)
- **Onaylı altın set:** `eval/gold/isnad_gold.jsonl` (uzman etiketlemesi sonrası)
- **Ölçtüğü hedefler (`PLAN.md`):**
  - Halka sınırı doğruluğu: **≥ %95** (`halka_siniri_dogrulugu`)
  - Ravi eşleme ilk-1 doğruluğu: **≥ %85** (`ravi_esleme_ilk1`)
  - Ravi eşleme ilk-3 doğruluğu: **≥ %95** (`ravi_esleme_ilk3`)

### Alanlar

| Alan | Tür | Zorunlu | Açıklama |
| --- | --- | --- | --- |
| `hadith_id` | `int` | Evet | SQLite `hadith.id` |
| `kitap` | `string` | Hayır | Kaynak kitap (`"bukhari"` / `"muslim"`) |
| `no` | `string` | Hayır | Kitaptaki hadis numarası |
| `isnad_ham` | `string` | Evet | Orijinal harekeli isnad metni |
| `durum` | `enum` | Evet | `"etiketlenmedi"` \| `"taslak_inceleniyor"` \| `"etiketlendi"` \| `"atlandi"` |
| `tahvil_var_mi` | `bool` | Hayır | İsnadda tahvîl (`ح`) bulunup bulunmadığı |
| `tabaka_grubu` | `string` | Hayır | Örnekleme grubu (ör. `"bukhari:kisa"`, `"muslim:tahvilli"`) |
| `beklenen_halkalar` | `list[object]` | Evet | Musannifin hocasından (`sira=0`) sahabeye doğru sıralı halkalar |
| `etiketleyen` | `string \| null` | Evet | Uzman adı/kodu (`etiketlenmedi` iken `null`) |
| `tarih` | `string \| null` | Evet | `YYYY-AA-GG` (`etiketlenmedi` iken `null`) |
| `not` | `string \| null` | Evet | Genel not veya atlama gerekçesi |

#### `beklenen_halkalar[*]` alt alanları

| Alan | Tür | Zorunlu | Açıklama |
| --- | --- | --- | --- |
| `sira` | `int` | Evet | `0` = musannifin hocası, artarak sahabeye doğru |
| `ham_ad` | `string` | Evet | İsnadda geçen ham ravi ismi (dua/ara söz hariç) |
| `sigha` | `string \| null` | Evet | Tahammül/edâ lafzı (`حدثنا`, `أخبرنا`, `عن` vb.) |
| `ravi_id` | `int \| null` | Evet | `narrator.ravi_id`; mübhem veya DB'de yoksa `null` |
| `emin_mi` | `bool` | Evet | Uzman bu halka eşlemesinden emin mi? |
| `tahvil_grubu` | `int` | Hayır | `0` = ana kol; her tahvîl (`ح`) sonrası artar |
| `mubhem_mi` | `bool` | Hayır | `"رجل"` gibi mübhem ravi ise `true` |
| `aday_ravi_idler` | `list[int]` | Hayır | Ön-doldurma adayları veya belirsiz durumda makul adaylar |
| `on_doldurma_skor` | `float \| null` | Hayır | Taslak oluştururken `resolve_narrator` ilk aday skoru |
| `not` | `string \| null` | Hayır | Halka özelinde not |

### Biçim örneği (taslak)

```json
{"hadith_id": 1, "kitap": "bukhari", "no": "1", "isnad_ham": "حَدَّثَنَا الْحُمَيْدِيُّ ...", "durum": "etiketlenmedi", "tahvil_var_mi": false, "tabaka_grubu": "bukhari:kisa", "beklenen_halkalar": [{"sira": 0, "ham_ad": "الحميدي عبد الله بن الزبير", "sigha": "حدثنا", "ravi_id": 6, "emin_mi": false, "aday_ravi_idler": [6, 7], "on_doldurma_skor": 0.92}], "etiketleyen": null, "tarih": null, "not": null}
```

---

## 2. İttisal ve Medâr Altın Seti (20 bilinen hadis — Faz 2)

- **Şema dosyası:** `eval/schemas/ittisal_gold.schema.json`
- **Hedef dosya:** `eval/gold/ittisal_gold.jsonl`
- **Ölçtüğü hedef (`PLAN.md`):** 20 bilinen hadiste medâr (`build_tarik_tree`) ve kopuklukların (`check_ittisal`) uzman kontrolüyle doğru çıkması.

### Alanlar

| Alan | Tür | Zorunlu | Açıklama |
| --- | --- | --- | --- |
| `kayit_id` | `string` | Evet | Benzersiz kimlik (ör. `"ITT-001"`) |
| `hadith_id` | `int` | Evet | Ana rivayetin `hadith.id` kimliği |
| `tarik_hadith_idler` | `list[int]` | Hayır | Birleştirilecek diğer tariklerin `hadith.id` listesi |
| `hadis_ozeti` | `string` | Hayır | Kısa tanım / meşhur ad |
| `durum` | `enum` | Evet | Etiketleme durumu |
| `beklenen_medar_ravi_id` | `int \| null` | Evet | Tarik ağacındaki beklenen medâr `ravi_id`; yoksa `null` |
| `beklenen_medar_ad` | `string \| null` | Hayır | Okunabilir medâr adı |
| `beklenen_kopukluklar` | `list[object]` | Evet | Beklenen kopuk/şüpheli çiftler (muttasıl zincirde `[]`) |
| `kaynak_dayanak` | `string \| null` | Hayır | Klasik/modern referans (kitap/cilt/sayfa) |
| `etiketleyen` | `string \| null` | Evet | Uzman adı/kodu |
| `tarih` | `string \| null` | Evet | `YYYY-AA-GG` |
| `not` | `string \| null` | Evet | Açıklama |

#### `beklenen_kopukluklar[*]` alt alanları

- `talebe_ravi_id` (`int | null`): Alt halka (rivayet eden)
- `hoca_ravi_id` (`int | null`): Üst halka (kendisinden rivayet edilen)
- `sira_alt`, `sira_ust` (`int | null`, isteğe bağlı): İsnad sıra numaraları
- `beklenen_durum`: `"kopuk"` | `"supheli"`
- `kopukluk_turu` (isteğe bağlı): `"inkita"` | `"irsal"` | `"tedlis"` | `"muallak"` | `"mudel"` | `"yas_uyumsuzlugu"` | `"sehir_farki"` | `"diger"` | `null`
- `gerekce` (`string`): Uzman açıklaması

---

## 3. RAG Altın Seti (30 soru — Faz 3, yalnızca şema)

- **Şema dosyası:** `eval/schemas/rag_gold.schema.json`
- **Hedef dosya:** `eval/gold/rag_gold.jsonl` (Faz 3'te doldurulur)
- **Ölçtüğü hedef (`PLAN.md`):** 30 soruluk sette ilk 5 sonuçta doğru pasaj **≥ %80**.

### Alanlar

- `soru_id` (`string`): Ör. `"RAG-001"`
- `arac`: `"search_rical"` | `"find_similar_matn"`
- `ravi_id` (`int | null`): `search_rical` için zorunlu filtre; `find_similar_matn` için `null`
- `soru` (`string`): Sorgu metni
- `durum` (`enum`)
- `beklenen_pasajlar` (`list[object]`): Her öğede `kaynak_kitap`, `cilt`, `sayfa`, `soz_sahibi`, `anahtar_alinti`, `parca_id`
- `etiketleyen`, `tarih`, `not`

---

## 4. Halüsinasyon Denetim Seti (30 uçtan uca rapor)

- **Şema dosyası:** `eval/schemas/hallucination_gold.schema.json`
- **Hedef dosya:** `eval/gold/hallucination_gold.jsonl`
- **Ölçtüğü hedef (`PLAN.md`):** Raporlardaki her ravi adı ve her cerh-ta'dîl alıntısı araç çıktılarındaki bir kayda bağlanabilmeli (**%100 bağlı**, 0 uydurma iddia).

### Alanlar

- `rapor_id` (`string`): Ör. `"HAL-001"`
- `hadith_id` (`int | null`)
- `isnad_ham` (`string | null`)
- `rapor_yolu` (`string`): Markdown rapor dosyası yolu (ör. `"eval/reports/HAL-001.md"`)
- `arac_kayit_yolu` (`string`): Aynı oturumdaki araç çağrı kaydı JSONL yolu (ör. `"eval/reports/HAL-001.tools.jsonl"`)
- `durum` (`enum`)
- `beklenen_uydurma_iddialar` (`list[object]`): Elle doğrulanan halüsinasyon listesi (`tur`, `metin`, `aciklama`); temiz raporda `[]`
- `etiketleyen`, `tarih`, `not`

---

## 5. Araç Çağrı Kaydı Biçimi (`eval/hallucination_check.py` girdisi)

- **Şema dosyası:** `eval/schemas/tool_call_log.schema.json`
- **Biçim:** JSONL — bir rapor oluşturulurken modelin yaptığı her MCP araç çağrısı kronolojik sırada tek bir JSON satırı olarak kaydedilir.

| Alan | Tür | Zorunlu | Açıklama |
| --- | --- | --- | --- |
| `sira` | `int` | Hayır | 0 tabanlı çağrı sırası |
| `zaman` | `string \| null` | Hayır | ISO 8601 zaman damgası |
| `arac` | `string` | Evet | MCP araç adı (`parse_isnad`, `resolve_narrator`, `get_narrator`, `check_ittisal`, `analyze_isnad`, `build_tarik_tree`, `search_hadith`, `search_rical`) |
| `girdi` | `object` | Evet | Araca gönderilen parametreler |
| `cikti` | `object \| array` | Evet | Aracın döndürdüğü JSON çıktı (halüsinasyon kontrolü yalnızca `cikti` içindeki kayıtları kanıt sayar) |

> **Not:** `eval/hallucination_check.py` standart olarak `arac`, `girdi`, `cikti` anahtarlarını bekler; dış istemcilerden gelen kayıtlarda uyumluluk için `tool`/`name`, `input`/`arguments`, `output`/`result` takma adlarını da okuyabilir.

### Örnek araç çağrı kaydı satırları

```json
{"sira": 0, "zaman": "2026-12-03T19:00:01Z", "arac": "parse_isnad", "girdi": {"isnad": "حَدَّثَنَا سُفْيَانُ عَنْ عُمَرَ بْنِ الْخَطَّابِ"}, "cikti": {"halkalar": [{"sira": 0, "ham_ad": "سفيان", "sigha": "حدثنا"}, {"sira": 1, "ham_ad": "عمر بن الخطاب", "sigha": "عن"}], "kaynak": "kural_seti"}}
{"sira": 1, "zaman": "2026-12-03T19:00:02Z", "arac": "get_narrator", "girdi": {"ravi_id": 5}, "cikti": {"ravi_id": 5, "tam_ad": "سفيان بن عيينة بن أبي عمران الهلالي", "kunye": "أبو محمد", "nisbe": "الهلالي", "dereceler": [{"munekkid": "ابن حجر", "lafz": "ثقة حافظ فقيه إمام حجة", "derece_kodu": 2, "kaynak": "takrib", "cilt": "1", "sayfa": "245"}], "kaynak": "takrib"}}
```

---

## 6. Metrik Günlüğü (`eval/results.csv`)

`eval/run_eval.py` (ve isteğe bağlı olarak `eval/hallucination_check.py`) her değerlendirme koşusunda sonuçları `eval/results.csv` dosyasına **ekler** (eski satırları silmez, böylece fazlar arası gerilemeler izlenir).

### Sütunlar

```csv
tarih,faz,git_commit,metrik,deger,hedef,gecti_mi,n
```

| Sütun | Biçim | Açıklama |
| --- | --- | --- |
| `tarih` | `YYYY-MM-DDTHH:MM:SS` | Koşu zamanı (yerel ISO 8601) |
| `faz` | `string` | Değerlendirilen faz (ör. `faz1`, `faz2`, `faz3`) |
| `git_commit` | `string` | Kısa git commit hash'i (`git rev-parse --short HEAD`), yoksa boş |
| `metrik` | `string` | `halka_siniri_dogrulugu`, `ravi_esleme_ilk1`, `ravi_esleme_ilk3`, `halusinasyon_bagli_orani` |
| `deger` | `float` (`0.0000`–`1.0000`) | Ölçülen oran |
| `hedef` | `float` (`0.0000`–`1.0000`) | `PLAN.md` hedef eşiği |
| `gecti_mi` | `true` \| `false` | `deger >= hedef` |
| `n` | `int` | Ölçümde kullanılan örnek/halka/iddia sayısı |
