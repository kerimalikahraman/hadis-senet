# NOTES — veri-hadis (Faz 0: Hadis Verisi ETL)

## Ne Yapıldı

1. **Veri kaynağı indirildi (`data/raw/open_hadith/`):**
   - Depo: `mhashim6/Open-Hadith-Data` (`https://github.com/mhashim6/Open-Hadith-Data`, commit `1515f6cba21efed20d8916bf55acef1dffa0d2d5`, tarih `2022-07-30`, lisans `ODbL 1.0 / DbCL 1.0`).
   - Yalnızca Sahîh-i Buhârî ve Sahîh-i Müslim'in hem harekeli+tafsîlli (`*_mushakkala_mufassala.utf8.csv`) hem harekesiz (`*_ahadith.utf8.csv`) CSV sürümleri ile `LICENSE` dosyası indirildi.
   - `data/raw/open_hadith/SOURCE.txt` oluşturuldu ve `SOURCES.md` tablosuna tek satır eklendi.

2. **Dosya biçimi ve kayıt sayısı incelemesi:**
   - Kodlama: UTF-8 (BOM yok), başlık satırı yok, standart virgülle ayrılmış tırnaklı CSV.
   - `*_ahadith.utf8.csv`: 2 sütun (`no`, harekesiz metin).
   - `*_ahadith_mushakkala_mufassala.utf8.csv`: 3 sütun (`no`, harekeli metin, şerh/tafsîl — Buhârî için Fethu'l-Bârî, Müslim için Nevevî şerhi). **Bâb sütunu yoktur** (`bab=NULL` bırakılmıştır).
   - Harekeli sürümde kelimeleri vurgulamak için 353.029 adet `\u200f` (RIGHT-TO-LEFT MARK) karakteri bulunur. `\u200f` ve çift boşluklar temizlendiğinde tüm 7.008 Buhârî ve 5.362 Müslim kaydında `normalize(clean_raw_text(mushakkala)) == normalize(harekesiz)` (%100 birebir eşleşme, 0 fark).
   - **Beklenen vs gerçek kayıt sayısı sapması:**
     - **Buhârî:** Plan beklentisi ~7.563 (Fethu'l-Bârî / Muhammed Fuâd Abdülbâkî numaralaması) iken indirilen kaynakta **7.008** kayıt (`1..7008`, eksiksiz, tekrarsız) vardır. Sapma sebebi Open Hadith Data'nın (köken: `hadith-islamware` / Harf) **el-Âlemiyye numaralama sistemini** kullanmasıdır (tekrarlı/muallak bazı rivayetlerin birleştirilmesiyle 7.008 numara).
     - **Müslim:** Plan beklentisi ~7.500 (Abdülbâkî'de alt numaralarla ~7.563) iken indirilen kaynakta **5.362** kayıt (`1..5362`, eksiksiz, tekrarsız) vardır. Sapma sebebi yine **el-Âlemiyye numaralamasıdır**; ayrıca Müslim'de birçok mütâbaat/şâhid tariki (ör. `#501`, `#1077`, `#3048`, `#3227`) ayrı satır yerine aynı satırın metin sonuna eklenmiş durumdadır.

3. **İsnad / metin ayırıcı (`etl/hadith_split.py`):**
   - `pyHadith` PyPI üzerinde mevcut değildir (`pip index versions pyHadith` / `pyhadith` -> `No matching distribution found`); bu yüzden **sîga ve geçiş ifadesi tabanlı ileri-yürüyüşlü kural seti** yazıldı.
   - Tüm eşleme ve anahtar kelime kontrolleri `hadis_mcp.normalize.normalize` / `normalize_name` ile yapılır; bölme indeksleri doğrudan orijinal harekeli metin üzerinde dilimlenir (harekeler %100 korunur).
   - Desteklenen yapılar: merfû (`قَالَ رَسُولُ اللَّهِ ﷺ`, `عَنْ النَّبِيِّ ﷺ`, `أَنَّ رَسُولَ اللَّهِ ﷺ قَالَ` ve eylem fiilli `أَنَّ رَسُولَ اللَّهِ ﷺ نَهَى...`), mevkuf / sahabi sözü (`قَالَ`/`قَالَتْ`/`يَقُولُ`, teraddî sonrası, Kur'an ayeti `{ ... }` başlangıcı), zincirli `أَنَّ <ravi> أَخْبَرَهُ/حَدَّثَهُ`, tekli ve çoklu tahvîl (`ح`, Peygamber zikri sonrası gelen tahvîl dâhil), atıf isnadlar (`وَبِإِسْنَادِهِ`), Buhârî'deki 40 kayıtta metin başında kalan artık `بَاب` öneki, ravi sıfatındaki Peygamber zikri koruması (`صَاحِبُ رَسُولِ اللَّهِ ﷺ`, `مِنْبَرِ رَسُولِ اللَّهِ ﷺ`).
   - Ayrılamayan / isnadsız kayıtlarda `isnad_ham=None`, `metin_ham=tam_ham` döndürülür.

4. **Veri tabanı yükleyici (`etl/hadith_load.py`):**
   - `hadis_mcp.db.init_schema` ile şemayı kurar, Buhârî ve Müslim'i `hadith` tablosuna idempotent (`ON CONFLICT(kitap, no) DO UPDATE`) olarak yükler, `isnad_norm` ve `metin_norm` alanlarını `hadis_mcp.normalize.normalize` ile üretir, `kaynak='open_hadith'` yazar ve `hadis_mcp.db.rebuild_fts` ile FTS5 trigram indeksini oluşturur.
   - Varsayılan hedef `data/processed/hadith_only.db` (64 MB) gerçek veriyle dolduruldu ve FTS5 sorgusu doğrulandı.
   - Ek Python paketi kurulmadı (`requirements-veri-hadis.txt` gerekmedi).

5. **Testler (`tests/test_etl_hadith.py`):**
   - 16 gerçek Buhârî/Müslim örneği üzerinde parametreli ayırma birim testi (merfû, mevkuf, uzun/kısa isnad, tekli/çoklu tahvîl `ح`, Peygamber sonrası tahvîl, metin içi salavat, `{...}` ayet başlangıcı, atıf isnad, artık `بَاب`, isnadsız `NULL` kayıtlar).
   - `\u200f` temizliği ve hareke koruma testi.
   - Geçici CSV + geçici DB üzerinde yükleme, idempotency, `NULL` yönetimi ve FTS5 araması duman testi; ayrıca yüklü `data/processed/hadith_only.db` için üretim duman testi.

## Nasıl Çalıştırılır

```bash
# Varsayılan hedefe (data/processed/hadith_only.db) yükleme:
.venv/bin/python etl/hadith_load.py

# Özel bir hedef veri tabanına yükleme:
.venv/bin/python etl/hadith_load.py data/processed/hadis.db

# Birim ve duman testleri:
.venv/bin/python -m pytest -q tests/test_etl_hadith.py
```

## Test Sonucu

Komut: `.venv/bin/python -m pytest -q tests/test_etl_hadith.py`

```text
19 passed in 0.03s
```

## Ölçülen Değerler

### 1. Korpus genel ayırma kapsamı (`data/processed/hadith_only.db`)

| Kitap | Toplam | Ayrılan (`isnad_ham IS NOT NULL`) | Ayrılamayan (`isnad_ham IS NULL`) | Ayırma Oranı |
| --- | ---: | ---: | ---: | ---: |
| Buhârî (`bukhari`) | 7.008 | 6.988 | 20 | %99,71 |
| Müslim (`muslim`) | 5.362 | 5.351 | 11 | %99,79 |
| **Toplam** | **12.370** | **12.339** | **31** | **%99,75** |

Ayrılamayan 31 kaydın dağılımı:
- `no_isnad_opener` (10 kayıt: Buhârî `124, 3228, 4919, 6083`; Müslim `1, 2565, 2731, 4208, 4549, 5291`) — isnadsız metin, mukaddime veya önceki hadisin devamı niteliğinde muallak kayıtlar.
- `no_boundary_found` (21 kayıt: Buhârî 16, Müslim 5) — geçiş fiilsiz nadir anlatımlar veya çok uzun karma yapılar; güvenli biçimde `isnad_ham=NULL` bırakıldı.

### 2. Rastgele 30 kayıt göz kontrolü (görülmemiş örneklem, seed `20261204`, 15 Buhârî + 15 Müslim)

Kural seti son hâline getirildikten sonra veri tabanından daha önce görülmemiş rastgele 30 kayıt (`random.Random(20261204)`) çekilip her birinin isnad/metin sınırı tek tek gözle kontrol edildi:

- **Tam doğru sınır:** **28 / 30 (%93,3)**
- **Kısmi / sınırda (tüm raviler isnadda, 6 kelimelik geçiş ifadesi metinde):** **1 / 30** — `muslim:5142` (Hemmâm b. Münebbih sahifesi: `... عَنْ رَسُولِ اللَّهِ ﷺ | فَذَكَرَ أَحَادِيثَ مِنْهَا وَقَالَ رَسُولُ اللَّهِ ﷺ ...`). Ravi zinciri eksiksiz olduğu için bu kayıt da kabul edilirse **29 / 30 (%96,7)**.
- **Hatalı (erken kesim):** **1 / 30** — `bukhari:1669` (`... أَنَّ عَبْدَ اللَّهِ مَوْلَى أَسْمَاءَ حَدَّثَهُ | أَنَّهُ كَانَ يَسْمَعُ أَسْمَاءَ تَقُولُ ...`; `أَنَّهُ كَانَ يَسْمَعُ` son halka geçişi metinde kaldı).

(Not: Geliştirme sırasında yapılan ilk 30 kayıtlık denetimde — seed `20261203` — `26/30 (%86,7)` ölçülmüş, orada görülen iki genel dilbilgisi eksiği olan `أَنَّهُ أَخْبَرَهُ` ve `رَأَى` kurallara eklendikten sonra veri sızıntısı olmaması için tamamen ayrı `20261204` örneklemiyle nihai ölçüm yapılmıştır.)

İncelenen 30 kaydın özeti (`seed=20261204`):
- **Doğru (28):** `bukhari:5986, 4017, 65, 2890, 679, 1673, 6308, 1413, 821, 4326, 6832, 4590, 3048, 1441`; `muslim:4518, 5265, 2748, 173, 3045, 623, 4858, 3048, 1485, 3090, 4831, 68, 3829, 4102`.
- **Sınırda (1):** `muslim:5142`.
- **Hatalı (1):** `bukhari:1669`.

## Bilinen Sorunlar / Engeller

1. **Bâb (chapter) bilgisi eksik:** Open Hadith Data CSV dosyalarında kitap/bâb sütunu yoktur; tüm kayıtlarda `bab=NULL` değerindedir. (Buhârî'de 40 kayıtta metin başında kalan artık `"بَاب"` kelimesi `tam_ham` içinde korunmuş, `isnad_ham` başından temizlenmiştir.)
2. **Müslim'de metin sonuna ekli mütâbaatlar:** Open Hadith Data'nın Müslim dosyasında birçok kayıtta ana hadis metninin bittiği yerden sonra aynı numara altında `و حَدَّثَنَا ... بِمِثْلِهِ / بِنَحْوِهِ` şeklinde ek mütâbaat tarikleri yer alır (ör. `muslim:501, 1077, 3048, 3227`). Mevcut ayırıcı ana isnadı doğru biçimde ayırır; ancak metin sonundaki bu ek mütâbaatlar `metin_ham` içinde kalır.
3. **Numaralama sistemi farkı:** Kaynak el-Âlemiyye numaralamasını (Buhârî 7.008, Müslim 5.362) kullandığından, Abdülbâkî numaralaması bekleyen kullanıcı/eval sorgularında hadis numaraları birebir örtüşmeyebilir.
4. **Nadir kural sınırları:** `أَنَّهُ كَانَ يَسْمَعُ` gibi bileşik semâ' yapıları (`bukhari:1669`) ve isnad içinde uzun râvi biyografi notu (`قَالَ ابْنُ مَسْلَمَةَ مَدَنِيٌّ ... عَنْ`) içeren nadir Müslim kayıtları erken kesilebilir.

## Orkestratöre Öneriler

1. **`hadis_mcp/normalize.py` için `\u200f` (RLM) temizliği:** `hadis_mcp/normalize.py` şu an Unicode yönlendirme karakterlerini (`\u200e`, `\u200f`, `\u061c`) temizlemiyor. `etl/hadith_load.py` ham verideki `\u200f` karakterlerini yükleme öncesi temizlediği için `hadith_only.db` temizdir; ancak ileride başka kaynaklardan veya kullanıcı sorgularından `\u200f` gelme ihtimaline karşı `hadis_mcp/normalize.py` içindeki `strip_diacritics` veya `normalize` fonksiyonuna bidi işaret temizliği eklenmesi önerilir.
2. **Birleştirme (`hadis.db`):** Ortak `data/processed/hadis.db` oluşturulurken `etl/hadith_load.py data/processed/hadis.db` doğrudan çalıştırılabilir veya `data/processed/hadith_only.db` içindeki `hadith` tablosu aktarılıp ardından `hadis_mcp.db.rebuild_fts(conn)` çağrılabilir.
3. **Bâb başlıkları ve Abdülbâkî numara eşlemesi (Faz 1 sonrası iyileştirme):** Bâb bilgisi veya Abdülbâkî numaralaması gerekirse `AhmedBaset/hadith-json` gibi açık kaynaklarla metin eşleme yapılarak `bab` sütunu zenginleştirilebilir.
4. **Müslim ek mütâbaatları (Faz 2 `build_tarik_tree` için not):** `muslim` kayıtlarında metin sonundaki `و حَدَّثَنَا ... بِمِثْلِهِ` ek tarikleri ileride tarik ağacı zenginleştirmesi için ikincil bir ayrıştırıcıyla çıkarılabilir.
