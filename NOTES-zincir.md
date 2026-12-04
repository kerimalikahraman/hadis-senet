# NOTES — zincir (Tur 2: Tahvîl, Mütâbaat ve Çoklu Zincir Desteği)

## Ne Yapıldı

1. **Tahvîl (`ح`) zincir tamamlama (`hadis_mcp/tools/parse_isnad.py`):**
   - `ح و حَدَّثَنَا` gibi boşluklu `و` bağlacının ayrı bir sahte ravi halkası (`ham_ad="و"`) üretmesi giderildi (`و`, `ف`, `أيضا`, `يخبر`, `يحدث`, `يروي`, `يذكر` bağlaçlara; `حدثناه`, `حدثنيه`, `أخبرناه`, `أخبرنيه` ek sîgalara eklendi; `واللفظ له`, `وهذا حديثه`, `بمثله`, `نحوه`, `بهذا الإسناد` gibi isim sonu notları temizlendi).
   - `_merge_tahvil_chains()` eklendi: tahvîl ile ayrılan her zincir musannifin hocasından sahabeye kadar **tam** olacak biçimde ortak birleşme noktasından tamamlanır:
     - Sağdan sola geçişte önce doğrudan ravi adı eşleşmesi (i'râb/imla sadeleştirmesi, `ال` farkı `ليث`/`الليث`, `أبي` baba referansı `محمد بن فليح -> أبي`, ve `الزهري`/`ابن شهاب` gibi yüzey eşdeğerlikleri) ile ortak üst kısım eklenir.
     - İsim örtüşmesi yoksa `كلاهما`, `كلهم`, `كل هؤلاء`, `جميعا`, `قالا`, `قالوا` çapraz-zincir birleşme işaretçileri (ikil/çoğul ayrımı ve bileşik halka korumasıyla) işlenir.
     - Soldan sağa geçişte orta halkadan dallanan (`ح قال الأعمش ...`) ve öncekinden kısa kalan ters kesimler (`bukhari:1898`) tamamlanır.
   - `halkalar` alanı `zincirler[0]`'ı döndürmeye devam eder (imza sabit).
   - `format_chain_isnad_ham()` ve `complete_chain_with_reference()` yardımcıları eklendi (`hadith_zincir` kaydı ve `بهذا الإسناد` / `بإسناد مالك` tamamlaması için).

2. **Mütâbaat ayrıştırma ve `hadith_zincir` yükleme (`etl/hadith_split.py`, `etl/hadith_load.py`):**
   - `MutabaatBlock` ve `split_mutabaat()` eklendi; `SplitResult.mutabaat` alanı geriye dönük uyumlu (varsayılan `()`) olarak tanımlandı.
   - Metin sonundaki ardışık mütâbaat blokları (`و حَدَّثَنَا / و حَدَّثَنِي / و حَدَّثَنَاهُ / و حَدَّثَنِيهِ / حَدَّثَنَا ...`) metin içi diyaloglardan (`مَا أَخْبَرَنِي أَحَدٌ`, `يَا بِلَالُ حَدِّثْنِي`, `فَأَخْبَرْنَاهُ الْخَبَرَ`, `قِيلَ وَقَالَ ...`) ayırt edilerek ayrılır. `hadith.metin_ham` ve `metin_norm` yalnızca ana metni tutar; `tam_ham` değişmez.
   - Her mütâbaat bloğu `isnad_ham` ve `not_ham` (`بمثله`, `بنحوه`, `بهذا الإسناد`, `بإسناد مالك`, `وزاد`, `غير أنه قال`, `ولم يذكر` vb.) olarak ayrılır; blok içinde tahvîl (`ح`) varsa her alt zincir ayrı `hadith_zincir` satırı olarak yazılır; `بهذا الإسناد / بإسناده / بإسناد <ravi>` atfı varsa ana zincirin ortak üst kısmıyla tamamlanır.
   - `etl/hadith_load.py`, `hadith_zincir` tablosunu idempotent biçimde doldurur: `zincir_no=0` (`tur='ana'`), tahvîl ek zincirleri (`tur='tahvil'`), mütâbaat zincirleri (`tur='mutabaat'`).

3. **Çoklu zincir `isnad_link` üretimi (`etl/isnad_link_build.py`):**
   - `hadith_zincir` tablosundaki tüm zincirleri (`ana`, `tahvil`, `mutabaat`) işleyip `(hadith_id, zincir_no, sira)` birincil anahtarıyla `isnad_link`'e yazar (`hadith_zincir` boşsa eski fikstürler için `hadith.isnad_ham` yedeğini korur).
   - Mevcut belirsizlik ve kesinlik kuralları (`kesin=True` -> en az `BELIRSIZ_ESLEME_ESIGI`, `kesin=False` -> `BELIRSIZ_TAVAN`, aday yoksa `NULL`) korundu.
   - Test edilebilir `build_isnad_links()` fonksiyonu eklendi.

4. **`analyze_isnad`, `build_tarik_tree` ve `graph.py`:**
   - `analyze_isnad(hadith_id=..., isnad=..., zincir_no=0, conn=None)`: varsayılan olarak ana zinciri (`zincir_no=0`) analiz eder; mevcut tüm çıktı alanları sabit kalır, ek olarak `zincir_no` ve hadisin tüm zincirlerini listeleyen `zincirler_ozeti` alanları döndürülür.
   - `hadis_mcp/graph.py` ve `hadis_mcp/tools/build_tarik_tree.py`: her zinciri `(hadith_id, zincir_no)` benzersiz tarik anahtarıyla işler; tahvîl ve mütâbaat zincirleri ağaca katılır ve medâr hesabında aynı rivayetin farklı zincirleri ayrı tarik sayılır.

5. **Deneme veri tabanı (`data/processed/zincir_dev.db`) ve testler (`tests/test_zincir.py`):**
   - `data/processed/zincir_dev.db` tam olarak kuruldu (`hadith_load` + `narrator_load` + tam `isnad_link_build --jobs 10`).
   - `tests/test_zincir.py` eklendi (33 test: 12 gerçek tahvîlli isnad, 12 gerçek Müslim mütâbaat kaydı + 3 negatif diyalog kontrolü, `hadith_load`/`isnad_link_build` uçtan uca, `analyze_isnad` çoklu zincir, `build_tarik_tree` çoklu zincir medâr). Mevcut testlerde bozulma olmadı.
   - Ek Python paketi gerekmedi (`requirements-zincir.txt` gerekmedi).

---

## Nasıl Çalıştırılır

```bash
# Deneme veri tabanını sıfırdan kurma:
rm -f data/processed/zincir_dev.db
.venv/bin/python -m etl.hadith_load data/processed/zincir_dev.db
.venv/bin/python -m etl.narrator_load data/processed/zincir_dev.db
.venv/bin/python -m etl.isnad_link_build data/processed/zincir_dev.db --jobs 10

# Hızlı geliştirme denemesi (--limit ile):
.venv/bin/python -m etl.isnad_link_build data/processed/zincir_dev.db --jobs 10 --limit 100

# Testler:
.venv/bin/python -m pytest -q tests/test_zincir.py
.venv/bin/python -m pytest -q
```

---

## Test Sonucu

- Yalnızca Tur 2 testleri (`.venv/bin/python -m pytest -q tests/test_zincir.py`):
  `33 passed`
- Tüm test paketi (`.venv/bin/python -m pytest -q`):
  `208 passed in 3.49s`

---

## Ölçülen Değerler (`data/processed/zincir_dev.db`)

### 1. Zincir sayıları (`hadith_zincir`)

| Kitap | `ana` | `tahvil` | `mutabaat` | Toplam Zincir |
| --- | ---: | ---: | ---: | ---: |
| Buhârî (`bukhari`) | 6.988 | 151 | 381 | 7.520 |
| Müslim (`muslim`) | 5.351 | 708 | 3.226 | 9.285 |
| **Toplam** | **12.339** | **859** | **3.607** | **16.805** |

Toplam zincir sayısı 12.339'dan **16.805**'e (+%36,2; Müslim'de 5.351'den 9.285'e, +%73,5) çıktı. `hadith_zincir` içinde tek başına `ح` kalan satır sayısı: **0**.

### 2. `isnad_link` özeti (tam çalıştırma: 408 sn, `--jobs 10`)

| Zincir Türü | Halka Sayısı | Çözülemeyen (`NULL`) | Belirsiz (`< 0.85`) |
| --- | ---: | ---: | ---: |
| `ana` | 63.846 | 1.730 (%2,71) | 9.990 (%15,65) |
| `tahvil` | 4.528 | 168 (%3,71) | 685 (%15,13) |
| `mutabaat` | 19.083 | 637 (%3,34) | 3.320 (%17,40) |
| **Toplam** | **87.457** | **2.535 (%2,90)** | **13.995 (%16,00)** |

Ayrıştırma hatası: **0**.

### 3. Tahvîl tamamlama ölçümü (korpustaki tüm 745 tahvîlli ana isnad)

- Tüm dalları aynı üst raviye (sahabi/tabiî) ulaşan tahvîlli isnadlar: **690 / 745 (%92,6)** (kalan 55 kaydın bir kısmı `ابن عمر` / `أباه` veya iki ayrı sahabiye ulaşan zaten tam zincirlerdir).
- Sahte `و` halkası sayısı: **0**.
- `format_chain_isnad_ham` -> `parse_isnad` gidiş-dönüş (round-trip) tutarsızlığı: **0**.

### 4. Mütâbaat ayırma göz kontrolü (Müslim, görülmemiş rastgele örneklemler)

- **Örneklem A — Rastgele 30 Müslim kaydı (`seed=20261205`, tüm 5.362 kayıttan):**
  - **30 / 30 (%100,0)** tam doğru (9 mütâbaatlı + 21 mütâbaatsız; 0 yanlış pozitif, 0 yanlış negatif).
  - İncelenen kayıtlar: `119, 3342, 5106, 186, 156, 5214, 3223, 3628, 4645, 1511, 869, 4295, 4557, 621, 5124, 2130, 1158, 4530, 213, 3292, 3578, 3204, 3422, 2730, 1874, 2792, 790, 357, 1537, 2284`.
- **Örneklem B — Rastgele 30 Müslim kaydı (`seed=20261207`, son düzeltme sonrası görülmemiş örneklem):**
  - Ana metin / mütâbaat sınırı: **30 / 30 (%100,0)**.
  - Blok içi isnad / not sınırı dahil tam doğru: **29 / 30 (%96,7)** (18 mütâbaatsız + 11 mütâbaatlı tam doğru; 1 sınırda kayıt: `muslim:4867`'de `وَفِي حَدِيثِ أَبِي أُسَامَةَ حَدَّثَنَا أَبُو صَالِحٍ ...` lafız notu içindeki sîga alıntısı ikinci mütâbaat bloğu olarak ayrıldı).
  - İncelenen kayıtlar: `1270, 837, 1185, 1171, 5296, 2694, 2545, 2453, 687, 204, 667, 4975, 4854, 2613, 5256, 1209, 4400, 4398, 5206, 1857, 94, 1639, 3317, 3573, 1034, 1723, 1672, 1955, 3090, 4867`.
- **Örneklem C — Yalnızca mütâbaatlı 30 Müslim kaydı (`seed=20261206`):**
  - İlk geçişte 27/30 (%90,0); orada yakalanan `muslim:3236` (`قِيلَ وَقَالَ ... و حَدَّثَنَا`) hatası giderildikten sonra **28 / 30 (%93,3)** tam doğru (kalan 2 küçük kenar vakası: `muslim:4180`'de `لَكِنْ و | حَدَّثَنَاه` bir harflik `و` kayması, `muslim:4674`'te not içi `حَدَّثَنَا` alıntısı).

### 5. Tarik ağacı önce / sonra karşılaştırması (`hadis.db` vs `zincir_dev.db`)

| Hadis | Metrik | Önce (`hadis.db`) | Sonra (`zincir_dev.db`) |
| --- | --- | --- | --- |
| **Buhârî 1** (`bukhari:1`, İnneme'l-a'mâl) | Benzer hadis / Tarik | 8 hadis / **8 tarik** (8 ana) | 8 hadis / **15 tarik** (8 ana + 7 mütâbaat) |
| | Düğüm / Kenar | 20 düğüm / 21 kenar | 26 düğüm / 25 kenar |
| | Ana medâr | Muhammed b. İbrâhîm et-Teymî (8 tarik, 2 talebe — hatalı) | **Yahyâ b. Saîd el-Ensârî (`1464`, 15 tarik, 8 talebe)** |
| | Fer'î medârlar | Yahyâ b. Saîd (7/5), Mâlik (3/2) | Süfyân b. Uyeyne (3/3), Hammâd b. Zeyd (3/3), Mâlik (3/2) |
| **Müslim 6** (`muslim:6`, tahvîl + mütâbaat) | Benzer hadis / Tarik | 30 hadis / 30 tarik (mütâbaat metni FTS gürültüsü üretiyordu) | **1 hadis / 3 tarik** (1 ana + 1 tahvîl + 1 mütâbaat) |
| | Düğüm / Kenar | 116 düğüm / 121 kenar (gürültülü) | **10 düğüm / 9 kenar** (temiz) |
| | Ana medâr | Şerîk b. Şihâb (7/2 — tamamen ilgisiz gürültü) | **Şu'be b. el-Haccâc (`138`, 3 tarik, 3 talebe)** |
| **Müslim 2** (`muslim:2`, tahvîlli) | Benzer hadis / Tarik | 11 hadis / 11 tarik | 11 hadis / **14 tarik** (11 ana + 2 tahvîl + 1 mütâbaat) |
| | `analyze_isnad` zincirleri | Yalnızca 1 zincir | **2 tam zincir** (`z0` ve `z1` ikisi de Şu'be->Mansûr->Rib'î->Ali'ye ulaşır) |
| **Müslim 5106** (`muslim:5106`, 6 mütâbaat) | Benzer hadis / Tarik | 5 hadis / 5 tarik | 3 hadis / **9 tarik** (3 ana + 6 mütâbaat) |
| | Ana medâr | İbn Ömer (4/2) | **Nâfi' (`7865`, 9 tarik, 6 talebe)** |

---

## Bilinen Sorunlar / Sınır Durumları

1. **Not içi sîga alıntıları:** Bazı nadir Müslim kayıtlarında (ör. `muslim:4867`, `muslim:4674`) mütâbaatın lafız notu içinde `وَفِي حَدِيثِ فُلَانٍ حَدَّثَنَا أَبُو صَالِحٍ ...` biçiminde ikinci bir tahdîs fiili geçtiğinde, bu not ayrı bir mütâbaat bloğu gibi bölünebilir.
2. **Edat sonrası `و` kenarı:** `muslim:4180` gibi `لَكِنْ و حَدَّثَنَاه` diziliminde `_MUTABAAT_BAD_PREV` (`لكن`) yüzünden tek harflik `و` ana metnin sonunda kalabilir (zincirin kendisi doğru ayrılır).
3. **Bileşik halkalar (`أبو بكر وأبو كريب`):** Aynı tabakada `و` ile birleşen iki hoca (ör. `مُحَمَّدُ بْنُ الْمُثَنَّى وَابْنُ بَشَّارٍ`) tek halka olarak kalır; bunları iki paralel dal olarak açmak ilerideki bir turda değerlendirilebilir.
4. **Hafif son düzeltme notu:** `muslim:3236` (`قِيلَ وَقَالَ`) için `etl/hadith_split.py`'ye eklenen 1 satırlık `not has_waw` koruması `zincir_dev.db`'deki tam `isnad_link_build` çalıştırmasından hemen sonra eklendi; orkestratör nihai `hadis.db`'yi yeniden kurduğunda otomatik olarak yansıyacaktır.

---

## Orkestratöre Öneriler

1. **Birleşik `data/processed/hadis.db` yeniden kurulumu:** `eslem` ve `zincir` değişiklikleri birlikte alındığında aşağıdaki sıra ile temiz `hadis.db` üretilebilir (yaklaşık 7–8 dk):
   ```bash
   rm -f data/processed/hadis.db
   .venv/bin/python -m etl.hadith_load data/processed/hadis.db
   .venv/bin/python -m etl.narrator_load data/processed/hadis.db
   .venv/bin/python -m etl.isnad_link_build data/processed/hadis.db --jobs 10
   ```
2. **Buhârî 1 ve Müslim 6 doğrulaması:** Yeni `hadis.db` kurulduktan sonra `build_tarik_tree(hadith_id=1)` çağrısında ana medârın `يحيى بن سعيد الأنصاري` (15 tarik, 8 talebe) ve `muslim:6` için ana medârın `شعبة بن الحجاج` (3 tarik, 3 talebe) geldiğini duman kontrolü olarak doğrulayın.
