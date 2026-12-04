# NOTES — veri-ravi (Faz 0: Ravi Verileri & Takrîbü't-Tehzîb)

## 1. Ne yapıldı

1. **Veri doğrulama ve indirme:**
   - **Kaggle "Hadith Narrators" (`hadith_narrators`)**: Yerel `~/.kaggle/kaggle.json` bulunmadığından aynı Kaggle veri setinin (`fahd09/hadith-narrators`, muslimscholars.info kaynaklı `all_rawis.csv`, 24.326 ravi) açık GitHub aynası doğrulandı ve `data/raw/hadith_narrators/all_rawis.csv` altına indirildi. `SOURCE.txt` ve `SOURCES.md` satırı eklendi.
   - **Takrîbü't-Tehzîb (`openiti_takrib`)**: OpenITI korpusundan (`OpenITI/0875AH`) Muhammed Avvâme tahkikine dayalı mARkdown işaretli `0852IbnHajarCasqalani.TaqribTahdhib.JK000121-ara1.completed` dosyası indirildi (`PageV01P...` cilt/sayfa işaretli, 8.828 numaralı madde). `SOURCE.txt` ve `SOURCES.md` satırı eklendi. Her iki kaynağın deposunda açık lisans dosyası bulunmadığından lisans **"belirsiz — yalnızca yerel kullanım"** olarak kaydedildi.
2. **Takrîb ayrıştırıcı (`etl/takrib_parse.py`)**:
   - OpenITI mARkdown etiketlerini (`### $`, `### $$`, `### $DIC_NIS$`, `PageV..P..`, `ms...`) okuyarak her maddeyi `madde_no`, `tam_ad`, `kunye`, `nisbe`, `lakap`, `sehir`, `lafz`, `tabaka` (1..12), `vefat`, `rumuz`, `cilt`, `sayfa` alanlarına ayrıştırır.
   - Arapça-Hint rakamlarını (`١٤٤` → `144`), Arapça yazı ile verilen yılları (`ست وثلاثين`, `ثلاث وثلاثمائة`, zincirli `وقيل` ifadeleri) ve İbn Hacer'in Takrîb mukaddimesindeki yüzyıl kısaltma kuralını uygular.
3. **Derece sözlüğü (`hadis_mcp/derece.py`)**:
   - İbn Hacer'in mukaddimedeki 12 mertebesine göre `DERECELER` genişletildi; `lafz_to_kod(lafz)` imzası korunarak kelime-sınır duyarlı, olumsuzluk (`ليس بثقة` → 10) ve şerh/reddiye tuzaklarına (`أخطأ من زعم...`, `أفرط...`, `مختلف في صحبته أثبتها...`) dayanıklı hâle getirildi.
   - Kod atanamayan 118 kayıt (96 benzersiz lafız) uydurulmadan `None` bırakıldı ve `data/processed/manual_review_derece.csv` dosyasına yazıldı.
4. **Ravi eşleştirme (`etl/narrator_match.py`)**:
   - `hadis_mcp.normalize.normalize_name` + `rapidfuzz` + tabaka, vefat yılı, cinsiyet, baba/dede adı ve Kütüb-i Sitte rumuzu uyumuyla Kaggle ravileri Takrîb kayıtlarıyla bire-bir eşleştirildi.
   - Eşleşmeyen Kütüb-i Sitte / Buhârî-Müslim kayıtları ve düşük güvenli adaylar `data/processed/manual_review_ravi.csv` dosyasına gerekçe ve aday sütunlarıyla yazıldı.
5. **Veri tabanı yükleme (`etl/narrator_load.py`)**:
   - `data/processed/narrators_only.db` oluşturuldu ve `narrator`, `narrator_alias`, `grading` (`munekkid='ابن حجر'`, `kaynak='takrib'`, `cilt`/`sayfa` ile), `teacher_student` tabloları yüklendi.
   - Mevcut `hadith` tablosuna dokunmadan yalnızca ravi tablolarını yeniler; böylece orkestratör aynı betiği birleşik `hadis.db` üzerinde güvenle çalıştırabilir.
6. **Testler**:
   - `tests/test_derece.py` (12 mertebenin tamamı, gerçek Takrîb lafızları, belirsiz→`None` ve reddiye/olumsuzluk tuzakları).
   - `tests/test_etl_narrator.py` (18 gerçek Takrîb maddesi ayrıştırma, Arapça-Hint rakamları, Kaggle BH tarihleri, uçtan uca eşleme/yükleme ve `narrators_only.db` bütünlük testi).
   - Ek Python paketi gerekmedi (`.venv` içindeki `rapidfuzz` ve standart kütüphane yeterli).

## 2. Nasıl çalıştırılır

```bash
# Yalnızca Takrîb ayrıştırma istatistikleri (opsiyonel JSONL çıktı):
.venv/bin/python -m etl.takrib_parse

# Yalnızca Kaggle ↔ Takrîb eşleştirme + manual_review_ravi.csv üretimi:
.venv/bin/python -m etl.narrator_match

# Tam ravi ETL yüklemesi (narrators_only.db + her iki manual_review CSV):
.venv/bin/python -m etl.narrator_load data/processed/narrators_only.db

# Birleşik DB için (orkestratör hadith yükledikten önce veya sonra):
.venv/bin/python -m etl.narrator_load data/processed/hadis.db

# Testler:
.venv/bin/python -m pytest tests/test_derece.py tests/test_etl_narrator.py -q
.venv/bin/python -m pytest -q
```

## 3. Test sonucu

- Ravi & derece testleri (`tests/test_derece.py tests/test_etl_narrator.py`):
  `89 passed in 0.09s`
- Tüm test paketi (`.venv/bin/python -m pytest -q`):
  `154 passed in 0.65s`

## 4. Plan ölçütlerine göre ölçülen değerler

### Faz 0 geçiş koşulu: "ravilerin ≥ %90'ı Takrîb kaydına bağlı"

| Kapsam | Toplam | Takrîb'e bağlı | Oran | Hedef (≥ %90) |
| --- | ---: | ---: | ---: | --- |
| Kaggle Buhârî+Müslim ravileri (`خ`/`م`/`ع`) | 2.379 | 2.356 | **%99,03** | Geçti |
| Takrîb Buhârî+Müslim ravileri (`خ`/`م`/`ع` → Kaggle eşleşen) | 2.470 | 2.390 | **%96,76** | Geçti |
| DB'deki tüm Buhârî+Müslim ravileri (Takrîb `grading` kayıtlı) | 2.506 | 2.455 | **%97,96** | Geçti |
| Kaggle tüm Kütüb-i Sitte ravileri (rumuzlu) | 8.100 | 7.972 | **%98,42** | Geçti |

### Yüklenen `data/processed/narrators_only.db` tablo sayıları

| Tablo / Metrik | Sayı |
| --- | ---: |
| `narrator` | 24.820 (8.334 eşleşmiş + 494 yalnız Takrîb + 15.992 yalnız Kaggle) |
| `narrator_alias` | 128.892 |
| `grading` (`munekkid='ابن حجر'`, `kaynak='takrib'`) | 8.601 (8.483 kodlu, 118 `derece_kodu=NULL`) |
| `teacher_student` (`kaynak='hadith_narrators'`) | 55.674 |
| `PRAGMA foreign_key_check` | 0 hata |

### Takrîb ayrıştırma özeti ve ayrıştırılamayan madde örnekleri

- Toplam numaralı madde: **8.828** (`### $`: 8.522, `### $$` kadınlar: 302, `### $DIC_NIS$`: 4)
- Başarıyla ayrıştırılan: **8.723 (%98,81)**
- Ayrıştırılamayan (`parsed_ok=False`): **105 (%1,19)** — bunların büyük bölümü editoryal atıf/temyiz notlarıdır:
  - `#511`: `أسيد بن أبي أسيد شيخ لحجاج عامل عمر بن عبد العزيز قال المزي كأنه غير الأول قلت بل هو هو د`
  - `#599`: `أيمن في السرقة قيل هو الذي قبله وقيل مولى الزبير وقيل هو أيمن بن أم أيمن والأخير خطأ والأول أشبه س`
  - `#632`: `أيوب عن مكحول يحتمل أن يكون الذي قبله قد`
  - `#918`: `جرير بن يزيد عن منذر الثوري هو عندي الذي قبله ق`
  - `#928`: `جعدة بن هبيرة الأشجعي أفرده صاحب الاستيعاب عن الذي قبله وجمعهما بن أبي حاتم وهو الراجح عندي تمييز`
  - `#969`: `جميع جد الوليد بن عبد الله كذا ذكروه وهو خطأ والذي عند أبي داود عن الوليد عن جدته وسيأتي ذكرها د`
  - `#1003`: `حاتم غير منسوب روى عنه البخاري في الأدب المفرد أحسب أنه حاتم بن سياه الذي تقدم بخ`
  - `#1232`–`#1234`: `الأول بجلي` / `والثاني مرادي` / `والثالث مروزي` (üst maddedeki dörtlü listeye devam satırları)

### Takrîb derece kodu dağılımı (`hadis_mcp/derece.py`)

| Kod | Mertebe | Kayıt sayısı |
| ---: | --- | ---: |
| 1 | الصحابة | 840 |
| 2 | من أكد مدحه | 417 |
| 3 | ثقة | 1.928 |
| 4 | صدوق | 1.358 |
| 5 | صدوق يهم | 601 |
| 6 | مقبول | 1.729 |
| 7 | مستور | 250 |
| 8 | ضعيف | 432 |
| 9 | مجهول | 761 |
| 10 | متروك | 138 |
| 11 | متهم | 8 |
| 12 | كذاب | 21 |
| `None` | Kod atanamadı (`manual_review_derece.csv`) | 118 (96 benzersiz lafız) |

## 5. Bilinen sorunlar / engeller

1. **Kaggle API anahtarı yoktu**: `~/.kaggle/kaggle.json` mevcut olmadığından Kaggle CLI kullanılamadı; aynı `fahd09/hadith-narrators` (`all_rawis.csv`) veri setinin açık GitHub aynası (`Gassandrid/Isnad-Network-Analysis`) doğrulandı ve kullanıldı.
2. **Lisans belirsizliği**: Hem `all_rawis.csv` aynasında hem `OpenITI/0875AH` deposunda açık LICENSE dosyası yoktur; dağıtım öncesinde lisans doğrulaması gerekir (şu an "belirsiz — yalnızca yerel kullanım" olarak işaretlidir).
3. **OpenITI metin kaynaklı nadir yazım hataları**: JK000121 baskısında birkaç yerde `ست عسرة` (`عشرة` yerine), `يرسل كثير الثقة` (`كثيرا ثقة` yerine) veya zabıt notlarının isim içinde kalması (ör. `#5745 علقمة بن وقاص بتشديد القاف الليثي المدني`) görüldü; başlıca kalıplar temizlendi ancak nadir zabıt ifadeleri bazı `tam_ad` alanlarında kalabilir (`narrator_alias` kısa adları etkilenmez).
4. **Hicret öncesi (BH) tarihler**: `all_rawis.csv`'de BH doğum yılları pozitif sayı olarak saklanmıştı (`51 BH` → `51`); `narrator_match.py` bunları negatif hicrî yıla (`-51`) çevirir. `check_ittisal` (Faz 2) bu negatif doğum yıllarını (sahabiler için) dikkate almalıdır.
5. **Elle inceleme dosyaları**: `data/processed/manual_review_derece.csv` (96 benzersiz belirsiz lafız: `مختلف في صحبته`, `مخضرم`, `مقل` vb.) ve `data/processed/manual_review_ravi.csv` (6.438 satır; bunun yalnızca 23'ü Kaggle Buhârî-Müslim, 80'i Takrîb Buhârî-Müslim kaydıdır).

## 6. Orkestratöre öneriler

1. **Ortak `data/processed/hadis.db` birleştirme**: `hadith_load.py data/processed/hadis.db` çalıştırıldıktan sonra (veya önce) doğrudan `.venv/bin/python -m etl.narrator_load data/processed/hadis.db` çalıştırılabilir (~13 sn). `narrator_load.py` yalnızca ravi tablolarını (`narrator`, `narrator_alias`, `grading`, `teacher_student`) yazar ve `hadith` / `hadith_fts` tablolarına dokunmaz.
2. **Buhârî #1 zincir doğrulaması**: `narrators_only.db` içinde Buhârî 1. hadisin 6 ravisi (`عمر بن الخطاب → علقمة بن وقاص → محمد بن إبراهيم التيمي → يحيى بن سعيد الأنصاري → سفيان بن عيينة → عبد الله بن الزبير الحميدي`) eksiksiz kimlik, vefat, tabaka, Takrîb derece kodu, sayfa numarası ve 5/5 `teacher_student` bağıyla doğrulanmıştır.
3. **`hadis_mcp/normalize.py` notu**: `ى` → `ي` dönüşümü yapılıyor ancak `ئ` / `ىء` hemze farkı (`يخطئ` vs `يخطىء`, `سيئ` vs `سيء`) `normalize.py`'de birleştirilmiyor; `derece.py` bu iki yazımı ayrı ayrı karşılar. Faz 1 `resolve_narrator` aracında da hemze varyantlarına dikkat edilmesi önerilir.
