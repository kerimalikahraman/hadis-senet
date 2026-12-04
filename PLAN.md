# Hadis Senet Analiz Sistemi — Proje Planı

Dec 3, 2026 · @kerim ali kahraman

## Amaç ve kapsam

Hedef: bir hadisin senedini çözümleyen, ravileri tanıyan, ittisal ve ravi derecelerini veriden kontrol eden ve her iddiaya kaynak gösteren bir MCP sunucusu. Yapay zekâ isnadı okur ve rapor yazar; ravi, tarih ve hüküm bilgisi her zaman veri tabanından gelir, modelin ezberinden gelmez.

MVP kapsamı (ilk 4–6 hafta):

- Kaynaklar: yalnızca Buhârî ve Müslim.
- Ravi verisi: Takrîbü't-Tehzîb dereceleri + vefat yılları.
- Çıktı: isnad zinciri, her halkada ravi kimliği, derece, ittisal uyarısı ve kaynak (kitap/cilt/sayfa).
- Kapsam dışı (şimdilik): otomatik nihai hüküm (sahih/zayıf), ilel analizi, Arapça dışında arayüz.

Başarı ölçütleri:

- Senet çözümleme: elle etiketlenmiş 100 isnadda halka sınırlarında ≥ %95 doğruluk.
- Ravi eşleme (`resolve_narrator`): aynı test setinde ilk adayda ≥ %85, ilk 3 adayda ≥ %95 doğruluk.
- Halüsinasyon: raporlardaki her ravi ve her cerh-ta'dîl sözü veri tabanındaki bir kayda bağlanabilmeli (hedef %100).

## Mimari

&#91;embedded content: Sistem mimarisi · istemci, MCP sunucusu, 3 veri katmanı\]

Claude veriye yalnızca MCP araçları üzerinden ulaşır. SQL kesin bilgiyi, çizge tarik ve medâr analizini, RAG serbest metni taşır; ETL hepsini aynı `ravi_id` üzerinden birbirine bağlar.

## Veri kaynakları

En çok emek bu bölümde: veri kalitesi sistemin tavanını belirler. Lisans durumu her kaynak için ayrıca kontrol edilmeli.

| Kaynak | Ne verir | Biçim | MVP'de | Not |
| --- | --- | --- | --- | --- |
| Open Hadith Data (GitHub) | Kütüb-i Sitte metinleri, harekeli/harekesiz | CSV | Evet | İsnad ve metin ayrı değil; ayırma adımı gerekir |
| Kaggle "Hadith Narrators" (muslimscholars.info kaynaklı) | \~20 bin ravi, hoca/talebe, tarih | CSV | Evet | Varlığı ve kapsamı indirmeden önce doğrulanacak |
| Takrîbü't-Tehzîb (Şâmile) | Ravi başına tek satırlık derece | Metin | Evet | Ayrıştırması kolay; derece sözlüğü çıkarılacak |
| Tehzîbü'l-Kemâl (Şâmile) | Ayrıntılı tercüme, hocalar, talebeler, cerh-ta'dîl | Metin | Hayır (Faz 3) | RAG için ana kaynak |
| Mîzânü'l-İ'tidâl, el-Cerh ve't-Ta'dîl | Zayıf raviler, eleştiriler | Metin | Hayır (Faz 3) | RAG |
| Dârekutnî el-İlel, Fethu'l-Bârî | İllet ve şerh | Metin | Hayır (Faz 4) | RAG |

Hazırlık adımları:

1. Ham verileri `data/raw/` altına indir, kaynak ve tarih bilgisini `SOURCES.md`'ye yaz.
2. Arapça normalizasyon: hareke ve tatvil temizliği, أ إ آ → ا, ى → ي, ة → ه. Orijinal metin ayrı sütunda saklanır.
3. Hadisleri isnad + metin olarak ayır (pyHadith veya sîga tabanlı kural seti).
4. Kaggle ravi listesini Takrîb kayıtlarıyla eşleştir, ortak `ravi_id` ata. Eşleşmeyenler elle kontrol listesine gider.

## Veri modeli

Kesin bilgiler (kimlik, tarih, derece, ilişki) ilişkisel tablolarda durur; serbest metinler RAG katmanına gider. MVP için SQLite yeter, Faz 3'te pgvector için PostgreSQL'e geçilir.

| Tablo | Ana alanlar | Açıklama |
| --- | --- | --- |
| `hadith` | id, kitap, bab, no, isnad\_ham, metin\_ham, metin\_norm | Her rivayet bir satır |
| `narrator` | ravi\_id, tam\_ad, kunye, nisbe, lakap, dogum, vefat, tabaka, sehir | Ravi kimliği |
| `narrator_alias` | ravi\_id, ad\_varyantı, kaynak | Aynı ravinin farklı anılma biçimleri; eşleme buna dayanır |
| `grading` | ravi\_id, munekkid (ör. İbn Hacer), lafz, derece\_kodu, kaynak, cilt, sayfa | Cerh-ta'dîl sözleri |
| `teacher_student` | hoca\_id, talebe\_id, kaynak | İttisal kontrolünün temeli |
| `isnad_link` | hadith\_id, sira, ravi\_id, sigha (حدثنا/عن…), guven\_skoru | Çözümlenmiş zincir; skor, eşlemenin ne kadar emin olduğunu tutar |

`derece_kodu` için Takrîb'in 12 mertebesi sayısal bir ölçeğe çevrilir (1 = sahabe … 12 = kezzâb/vaddâ'). Hesaplamalar bu kodla, raporlar orijinal lafzla yapılır.

## MCP araçları

Araçlar küçük ve tek işli tutulur; model bunları zincirleyerek analiz eder. Her çıktı kaynak alanı taşır.

| Araç | Girdi | Çıktı | Dayanak | Faz |
| --- | --- | --- | --- | --- |
| `search_hadith` | metin parçası | aday rivayetler + kitap/no | SQL (FTS5) | 1 |
| `parse_isnad` | isnad metni | sıralı halkalar: ham isim + sîga | Kural seti + pyHadith | 1 |
| `resolve_narrator` | ham isim, önceki/sonraki halka | ravi\_id adayları, güven skoru, gerekçe | `narrator_alias` + bulanık eşleme + tabaka/hoca filtresi | 1 |
| `get_narrator` | ravi\_id | kimlik, tarihler, tabaka, Takrîb derecesi | SQL | 1 |
| `check_ittisal` | ravi\_a, ravi\_b | uygun/şüpheli/kopuk + gerekçe (yaş farkı, hoca kaydı, şehir) | SQL kuralları | 2 |
| `analyze_isnad` | hadith\_id veya isnad metni | zincir + her halkanın derecesi + en zayıf halka | Yukarıdakilerin birleşimi | 2 |
| `build_tarik_tree` | hadith\_id | birleştirilmiş tarik ağacı, medâr | NetworkX | 2 |
| `search_rical` | ravi\_id, soru | ilgili cerh-ta'dîl pasajları + sayfa | RAG (ravi\_id filtreli) | 3 |
| `find_similar_matn` | metin | anlamca benzer rivayetler (tarik/şâhid adayları) | RAG | 3 |
| `search_ilel` | hadith\_id | illet kayıtları | RAG | 4 |

Kurallar:

- `resolve_narrator` emin değilse tek sonuç uydurmaz; adayları ve skorları döndürür, model belirsizliği raporda belirtir.
- Hiçbir araç "sahih/zayıf" hükmü döndürmez; yalnızca kanıt döndürür. Hüküm cümlesi raporda "veriye göre öneri" olarak etiketlenir.
- MCP kaynakları (resources) olarak derece sözlüğü ve sîga listesi de açılır; model bunları okuyarak terimleri doğru kullanır.

## RAG katmanı

RAG yalnızca serbest metin için kullanılır: ricâl tercümeleri, hadis metinleri (benzerlik), ilel ve şerh kitapları. Kesin bilgi sorguları SQL'de kalır.

- **Parçalama:** Ricâl kitaplarında her ravi tercümesi bir parça (çok uzunsa paragraf sınırından bölünür). Hadis metinlerinde her rivayetin metni bir parça.
- **Metadata:** `ravi_id`, kitap, cilt, sayfa, söz sahibi (ör. İbn Maîn), parça türü. Arama her zaman `ravi_id` ile filtrelenir; böylece başka raviye ait söz gelmez.
- **Hibrit arama:** BM25 (isimler ve tam lafzlar için) + vektör arama (anlam için), sonuçlar Reciprocal Rank Fusion ile birleştirilir, ardından reranker.
- **Embedding adayı:** BGE-M3 ve multilingual-e5-large. Faz 3 başında 30 soruluk test setiyle karşılaştırılıp biri seçilir. Reranker adayı: bge-reranker-v2-m3.
- **Normalizasyon:** İndekslemede normalize metin, gösterimde orijinal metin kullanılır.
- **Depolama:** PostgreSQL + pgvector (SQL tablolarıyla aynı veri tabanı). Alternatif: Qdrant.
- **Alıntı kuralı:** Model rapora RAG'den gelen bir sözü yalnızca kitap/cilt/sayfa ile koyar; kaynaksız söz yazmaz.

## Fazlar ve yol haritası

Toplam yaklaşık 10–12 hafta, haftada 8–10 saatlik yarı zamanlı çalışma varsayımıyla. Her faz bir sonrakinin geçiş koşulunu sağlamadan başlamaz.

1. **Faz 0 — Veri (hafta 1–2):** Veri setlerini indir ve doğrula, normalizasyon, isnad/metin ayırma, ravi listelerini eşleştir. Geçiş koşulu: Buhârî+Müslim tabloya yüklendi, ravilerin ≥ %90'ı Takrîb kaydına bağlı.
2. **Faz 1 — MCP iskeleti (hafta 3–4):** FastMCP sunucusu; `search_hadith`, `parse_isnad`, `resolve_narrator`, `get_narrator`. Claude Desktop'a bağlanır. Geçiş koşulu: 100 isnadlık test setinde başarı ölçütleri tutuyor.
3. **Faz 2 — Analiz (hafta 5–6):** `check_ittisal`, `analyze_isnad`, `build_tarik_tree`; tarik ağacının görselleştirilmesi (Mermaid/Graphviz çıktısı). Geçiş koşulu: 20 bilinen hadiste medâr ve kopukluklar uzman kontrolüyle doğru.
4. **Faz 3 — RAG (hafta 7–9):** PostgreSQL+pgvector'e geçiş, Tehzîb ve Mîzân'ın ayrıştırılması, embedding karşılaştırması, `search_rical` ve `find_similar_matn`. Geçiş koşulu: 30 soruluk sette ilk 5 sonuçta doğru pasaj ≥ %80.
5. **Faz 4 — Genişleme (hafta 10–12):** Sünen-i Erbaa, `search_ilel`, rapor şablonu, basit bir web arayüzü (isteğe bağlı).

## Değerlendirme ve test

Altyapı kodla test edilir, içerik doğruluğu ise hadis bilen birinin etiketlediği altın setle ölçülür.

| Test seti | Boyut | Ne ölçer | Kim hazırlar |
| --- | --- | --- | --- |
| İsnad çözümleme | 100 isnad | Halka sınırları, sîga tanıma | Ekip + hadis uzmanı kontrolü |
| Ravi eşleme | Aynı 100 isnad (\~600 halka) | ilk-1 / ilk-3 doğruluk | Hadis uzmanı |
| İttisal | 20 bilinen hadis | Medâr, kopukluk tespiti | Hadis uzmanı |
| RAG | 30 soru | Doğru pasaj ilk 5'te mi | Ekip |
| Halüsinasyon | 30 uçtan uca rapor | Kayda bağlanamayan iddia sayısı | Otomatik kontrol + elle |

- Her araç için pytest birim testleri; MCP katmanı için MCP Inspector ile elle deneme.
- Halüsinasyon kontrolü otomatikleştirilir: rapordaki her ravi adı ve her alıntı, araç çağrı kayıtlarındaki bir sonuçla eşleşmeli.
- Metrikler her fazda `eval/results.csv` dosyasına yazılır; gerilemeler görünür olur.

## Teknoloji yığını ve klasör yapısı

| Katman | Seçim | Neden |
| --- | --- | --- |
| Dil | Python 3.11+ | MCP SDK, NLP ve veri araçları |
| MCP | FastMCP (resmi Python SDK) | Araç tanımı dekoratörle, stdio ve HTTP taşıma |
| Veri tabanı | SQLite + FTS5 → PostgreSQL + pgvector | MVP basit, Faz 3'te tek veri tabanında vektör |
| Eşleme | rapidfuzz | Ravi isimlerinde bulanık eşleme |
| Çizge | NetworkX | Tarik ağacı ve medâr analizi |
| NLP | pyHadith, CAMeL Tools | İsnad ayırma, Arapça normalizasyon |
| Embedding | BGE-M3 / multilingual-e5 (sentence-transformers) | Faz 3'te seçilecek |
| İstemci | Claude Desktop (geliştirme) | MCP ile doğrudan bağlanır |

```
hadis-senet/
├── data/
│   ├── raw/            # indirilen kaynaklar
│   └── processed/      # normalize, eşleştirilmiş
├── etl/                # indirme, normalizasyon, yükleme betikleri
├── hadis_mcp/
│   ├── server.py       # FastMCP giriş noktası
│   ├── tools/          # her araç ayrı modül
│   ├── db.py
│   ├── normalize.py
│   └── rag/            # Faz 3
├── eval/               # altın setler ve sonuçlar
├── tests/
└── SOURCES.md
```

## Riskler ve açık sorular

| Risk | Etki | Önlem |
| --- | --- | --- |
| Ravi eşlemede hata (aynı isimli raviler) | Yanlış derece → yanlış sonuç | Tabaka ve hoca/talebe filtresi; düşük skorda belirsizliği raporla |
| Açık veri setlerinde eksik/hatalı kayıt | Sistemin tavanı düşer | Takrîb ile çapraz kontrol, eşleşmeyenler için elle inceleme listesi |
| Şâmile metinlerinin lisansı | Dağıtım kısıtlanır | Baştan kontrol; gerekirse yalnızca yerel kullanım |
| Modelin kanıtı yanlış yorumlaması | Kaynaklı ama yanlış sonuç | Hüküm yerine "öneri" etiketi; uzman gözden geçirmesi |
| Ricâl kitaplarını ayrıştırmanın zorluğu | Faz 3 uzar | Önce Takrîb (yapısı düzenli), sonra Tehzîb |

Açık sorular:

- [ ] Kullanıcı kim: yalnızca ekip mi, yoksa hadis çalışanlara yönelik bir ürün mü? Arayüz ve veri kalitesi beklentisini bu belirler.
- [ ] Test setlerini etiketleyecek ve sonuçları kontrol edecek bir hadis uzmanı var mı?
- [ ] Ravi verisi için hangi kaynak esas alınacak: Kaggle veri seti mi, doğrudan Takrîb mi?
- [ ] Yerel model mi, bulut model mi? (Gizlilik ve maliyet açısından)
