# NOTES — eslem (Tur 2), 2026-12-03

## 1. Ne yapıldı

1. **Bağımsız vekil ölçü betiği (`eval/proxy_metrics.py`):**
   - `data/processed/hadis.db` dosyasını salt okunur (`mode=ro`) açar; sabit tohumla (`--seed 42`) Buhârî (500) ve Müslim'den (500) toplam 1.000 isnad seçip her isnadda `parse_isnad` + `resolve_narrator`'ı yeniden çalıştırır.
   - `narrator.dis_kimlik` JSON'undaki `rumuz` alanına göre Buhârî (`خ`, `ع`) ve Müslim (`م`, `ع`) rumuz tutarlılığını (`kesin` / `belirsiz` / `tümü`), `kesin` oranını, çözülemeyen oranını, Takrîb rumuzu olmayan (rumuzsuz) oranını, ardışık halkalarda `teacher_student` kaydı oranını ve özel rumuzları (`خت` ta'lîk, `مق` Müslim mukaddimesi, `بخ` el-Edebü'l-Müfred) raporlar.
   - Her koşuyu `eval/proxy_results.csv` dosyasına yeni satır olarak ekler.
2. **`resolve_narrator` iyileştirmeleri (`hadis_mcp/tools/resolve_narrator.py`):**
   - Sözleşme imzası ve çıktı alanları (`adaylar`, `kesin`, `kaynak`, `isim_skoru`, `baglam_uyumsuz`, `gerekce`, `vefat`, `tabaka`) korunarak yapısal Arapça isim eşleme, kesmesiz indeksli aday toplama, komşu-ağı aday genişletme, `أبيه`/`أبي` akrabalık çözümü, dede/torun kronoloji koruması, döngüsüz meşhurluk önceliği ve kalibreli `kesin` kararı eklendi.
   - Bağlantı önbellekli B-tree indeksli arama ile 1.000 isnad çalışma süresi **165,6 sn → 24,2 sn** (~6,8x hızlanma) düzeyine indirildi.
3. **Testler:**
   - `tests/test_resolve_narrator.py` (sentetik birim testleri + statik sızıntı testi + gerçek DB testleri; DB yoksa `pytest.skip`).
   - `tests/test_proxy_metrics.py` (`proxy_metrics.py` metrik/CSV/fikstür testleri).
   - Yeni Python paketi gerekmedi (`requirements-eslem.txt` gerekmedi).

---

## 2. Sızıntı yasağı teyidi ve döngüsellik değerlendirmesi

- **Sızıntı yasağı (kesin teyit):** `hadis_mcp/tools/resolve_narrator.py` içinde Takrîb rumuzu (`narrator.dis_kimlik` / `rumuz`), `hadith.kitap` veya `isnad_link` **hiçbir şekilde okunmaz ve özellik olarak kullanılmaz**. Bu kural ayrıca `tests/test_resolve_narrator.py::test_no_rumuz_or_leakage_in_resolve_narrator_source` statik testiyle otomatik olarak doğrulanır.
- **Meşhurluk önceliğinde döngüsellik:** `isnad_link` sıklığı döngüsel olacağı için (önceki `resolve_narrator` hatalarını pekiştirme riski) **kullanılmamıştır**. Bunun yerine yalnızca bağımsız biyografik `teacher_student` çizgesindeki toplam derece (`hoca + talebe` sayısı) üzerinden hafif bir `log1p(deg)` önceliği (`en fazla +0,055`) uygulanmıştır. Bu öncelik iki belgeli adaş arasında komşu olmadan tek başına `kesin=True` üretemeyecek kadar küçüktür.

---

## 3. Vekil ölçü sonuçları (önce / sonra ve her değişikliğin katkısı)

Tüm ana koşular `data/processed/hadis.db` üzerinde `--n 1000 --seed 42` ile alınmıştır (tam kayıtlar: `eval/proxy_results.csv`).

> **Metodolojik not:** `baseline` koşusundan hemen sonra paralel çalışan `zincir` agentı `parse_isnad.py` üzerinde iyileştirme yaptığı için aynı 1.000 isnaddaki toplam halka sayısı `5.292`'den `5.236`'ya (56 gürültü halkası azalarak) değişmiştir. `v1`–`v4_final` arasındaki tüm kıyaslamalar birebir aynı 5.236 halka üzerinde yapılmıştır.

| Aşama (`etiket`) | Kesin oranı | Çözülemeyen | Rumuzsuz (çözülen) | Rumuz: Kesin (Tümü / Buhârî / Müslim) | Rumuz: Belirsiz (Tümü) | Rumuz: Tümü (Buhârî / Müslim) | Ardışık `teacher_student` | Özel rumuz (`خت` / `مق` / `بخ`) | Süre |
| --- | ---: | ---: | ---: | --- | ---: | --- | ---: | --- | ---: |
| `baseline` (eski kod) | %20,90 | %5,29 | %4,73 | %98,54 (%98,68 / %98,44) | %74,88 | %80,31 (%78,02 / %82,47) | %52,45 | 90 / 1 / 226 | 165,6 sn |
| `v1_yapisal_ad` | %56,42 | %7,26 | %1,50 | %99,42 (%99,56 / %99,31) | %79,80 | %91,87 (%91,68 / %92,04) | %78,12 | 86 / 0 / 74 | 25,5 sn |
| `v2_komsu_agi_ve_abih` | %75,67 | %3,57 | %0,93 | %99,54 (%99,84 / %99,27) | %85,84 | %96,66 (%97,17 / %96,20) | %87,74 | 60 / 0 / 68 | 22,9 sn |
| `v3_meshurluk_ve_stub` | %77,39 | %3,57 | %0,91 | %99,55 (%99,84 / %99,29) | %89,73 | %97,66 (%98,00 / %97,35) | %89,02 | 54 / 0 / 67 | 24,8 sn |
| `v4_kesin_kalibrasyon` | %81,65 | %2,77 | %0,96 | %99,53 (%99,81 / %99,27) | %87,37 | %97,64 (%98,06 / %97,25) | %89,45 | 51 / 0 / 68 | 28,1 sn |
| **`v4_final`** | **%82,35** | **%2,90** | **%0,73** | **%99,46 (%99,81 / %99,14)** | **%87,50** | **%97,68 (%98,06 / %97,33)** | **%90,40** | **51 / 0 / 68** | **24,2 sn** |
| *Genelleme (`seed=123`)* | *%82,73* | *%2,75* | *%0,70* | *%99,60 (%99,71 / %99,50)* | *%87,24* | *%97,80 (%98,42 / %97,21)* | *%89,33* | *52 / 1 / 54* | *24,6 sn* |

`v4_final` (`seed=42`) özel rumuz dökümü (toplam / uyumsuz eşlemeler içinde):
- `خت` (ta'lîk): Tümü 51 (uyumsuz içinde 5) | Buhârî 3 (3)
- `مق` (Müslim mukaddimesi): Tümü 0 (0) | Müslim 0 (0) *(bağımsız `seed=123` örnekleminde Müslim 1/1)*
- `بخ` (el-Edebü'l-Müfred): Tümü 68 (uyumsuz içinde 5) | Buhârî 3 (3)

### Her değişikliğin katkısı

1. **`v1_yapisal_ad` (+35,5 puan kesin oranı, +11,6 puan tümü rumuz, +25,7 puan `ts`, 6,5x hızlanma):**
   - `LIKE '%...%' LIMIT 800` kesmesinin kaldırılıp `ix_alias_norm` B-tree önek + bellek içi yapısal indeksle değiştirilmesi (ör. `%مالك%`'in 1.885 satırda kesilip Mâlik b. Enes'i kaybetmesi giderildi).
   - Takrîb biyografi kuyruklarının (`سمع من عمر`, `بن عم أبي هريرة`, `زوج أبي سعيد`, `أخو يحيى`, `نسيب السدي`, `روى عن الشعبي`) eşleme sırasında temizlenmesi.
   - `a_set.issubset(q_set)` ve sıra-bağımsız `token_sort_ratio` hatasının kaldırılarak `ism` + `nesep` sırasının zorunlu kılınması (`يحيى بن قزعة` ≠ `قزعة بن يحيى`, `عمر بن الخطاب` ≠ `عبد الله بن عمر بن الخطاب`, `نافع` ≠ `عبد الله بن نافع`).
   - Baştaki mecrur/mansûb künye i'rabı (`أبي هريرة` → `أبو هريرة`), klasik hadis imlası (`إسحق` → `إسحاق`, `إسمعيل` → `إسماعيل`), hareke-duyarlı mansûb tenvin elifi (`عَلِيًّا` → `علي`), isnad içi açıklama (`حماد هو ابن زيد` → `حماد بن زيد`) ve dedeye nisbet (`عثمان بن أبي شيبة`).
   - Not: `v1`'de çözülemeyen oranı geçici olarak %5,29 → %7,26'ya çıktı çünkü `أبيه`/`أبي` artık yanlışlıkla `طلحة عن أبيه` kaydına bağlanmıyordu.
2. **`v2_komsu_agi_ve_abih` (+19,3 puan kesin oranı, -3,7 puan çözülemeyen, +4,8 puan tümü rumuz, +9,6 puan `ts`):**
   - Komşu çözümlemesinde (`_resolve_neighbor_rows`) en küçük `ravi_id` yerine `teacher_student` derecesine göre ilk 10 belgeli adayın seçilmesi (`الزهري` → 7848, `مالك` → 1686, `سفيان` → 7587/1497).
   - Komşu-ağı aday genişletme: `onceki`'nin bilinen hocaları ve `sonraki`'nin bilinen talebeleri aday havuzuna eklenerek `ابن شهاب`, `الأعمش`, `ابن أبي عمر` gibi dolaylı anımların doğrudan yakalanması.
   - `أبيه` / `أبي` akrabalık atfının önceki halkanın (oğlun) nesebi + `teacher_student` üzerinden çözülmesi (komşu yoksa uydurmama).
   - İki taraflı `teacher_student` bonusunun ortalamayla sulandırılmaması, sıkıştırmasız (`raw_score`) marj hesabı, dede/torun kronoloji ağırlıkları ve yüzyılı düşmüş vefat koruması (`tabaka >= 8` ve `vefat < 100`).
3. **`v3_meshurluk_ve_stub` (+1,7 puan kesin oranı, +3,9 puan belirsiz rumuz, +1,0 puan tümü rumuz, +1,3 puan `ts`):**
   - `teacher_student` derecesine dayalı hafif, döngüsüz meşhurluk önceliği (`_POP_MAX_BONUS = 0.055`).
   - `vefat=None, tabaka=None, deg=0` olan boş (`hadith_narrators` kaynaklı) kayıtlara belgeli aday varken `-0,12` ceza (`مالك`, `شعبة`, `أبو بكر بن أبي شيبة` boş kopyaları elendi).
4. **`v4_kesin_kalibrasyon` ve `v4_final` (+5,0 puan kesin oranı, -0,7 puan çözülemeyen, +1,4 puan `ts`, kesin rumuz %99,46):**
   - Takrîb `tam_ad` içinden `الملقب` / `لقبه` / `المعروف بـ` lakap çıkarımı (`عبدان` → 264, `أبي الزناد` → 7923), `مولى ...` temizliği, kısa ad çakışma koruması (`عامر` ≠ `عمر`), bileşik ön ekli adlarda (`أبي شيبة` ≠ `أبي صفية`) ikinci kelime benzerliği, `tabaka >= 8` vefat koruması (Cerîr b. Abdilhamîd `vefat=88` düzeltmesi) ve nisbe eksikliği cezasının `-0,18 → -0,24` yapılması.
   - İki taraflı benzersiz `teacher_student` köprüsü (`ts_o` ve `ts_s` yalnız ilk adayda, marj ≥ 0,08) ve tek taraflı benzersiz `teacher_student` onayı (`s_ts == 0`, skor ≥ 0,78, marj ≥ 0,10) için `kesin` kalibrasyonu.

---

## 4. Buhârî 1 ve tarik ağacı doğrulaması

- **Buhârî 1 (ana zincir):** 6/6 halka doğru ve `kesin=True` (`1018 → 1497 → 1464 → 479 → 5745 → 1629`).
- **Buhârî 52 & 4682 & Müslim 3530 (`مالك`):** Artık dedesi Mâlik b. Ebî Âmir (`529`) yerine **Mâlik b. Enes (`1686`, `kesin=True`, `skor=1.0`)** seçiliyor.
- **Buhârî 52 & 3609 (`عمر` ve `علقمة بن وقاص`):** Önceden `عمر` → `529 مالك بن أبي عامر ... سمع من عمر` ve `علقمة بن وقاص` → `877 عقبة بن علقمة` / `16053 يزيد بن علقمة` iken, artık ikisi de doğru ve `kesin=True` (`5745 علقمة بن وقاص`, `1629 عمر بن الخطاب`).

---

## 5. Kalan hata örnekleri (`v4_final`, 18 örnek)

| # | Hadis | Ham ad | Seçilen (`ravi_id`, kesin) | Olası doğru (DB `ravi_id`) | Neden / Kategori |
| ---: | --- | --- | --- | --- | --- |
| 1 | Buhârî 1262 | `مُحَمَّدُ بْنُ عَبْدِ اللَّهِ بْنِ حَوْشَبٍ` | `1070` محمد بن عبد الله الرزي (`False`) | `5466` محمد بن عبد الله بن حوشب الطائفي | `5466`'nın vefatı `NULL` ve `onceki=None`; `1070`'in `ts` derecesi daha yüksek. |
| 2 | Buhârî 1383 | `إِسْمَاعِيلُ بْنُ عُلَيَّةَ` | `5293` إسماعيل بن عون بن علي (`False`) | `8349` إسماعيل بن إبراهيم بن مقسم الأسدي | DB'de `8349`'un `tam_ad`/alias'ında annesine nisbeti (`ابن علية`) kayıtlı değil. |
| 3 | Buhârî 4824 | `ابْنُ عُلَيَّةَ` | `1025` حماد بن إسماعيل بن علية (`False`) | `8349` إسماعيل بن إبراهيم بن مقسم الأسدي | Aynı eksik alias nedeniyle oğluna (`حماد بن إسماعيل بن علية`) bağlanıyor. |
| 4 | Buhârî 2143 | `ابْنُ جُرَيْجٍ` | `5051` محمد بن عبد الملك بن جريج (`False`) | `7916` عبد الملك بن عبد العزيز بن جريج | `parse_isnad` sonraki halkayı uzun cümle bıraktığından `sonraki` çözülemiyor; `5051` adaş/oğul. |
| 5 | Buhârî 4017 | `عِمْرَانَ بْنِ حُصَيْنٍ` | `7229` عمران بن حصين الضبي تابعي (`False`) | `1859` عمران بن حصين الخزاعي (sahabi) | `onceki` (`صفوان بن محرز`) ile `1859` arasında `ts` kaydı eksik; `7229` tabaka uyumuyla öne geçmiş. |
| 6 | Buhârî 4840 | `عُمَرُ بْنُ حَفْصِ بْنِ غِيَاثٍ` | `5529` عمر بن حفص بن صبيح (`False`) | `935` عمر بن حفص بن غياث الكوفي | `onceki=None`, `sonraki='أبي'` olduğundan ileriye bakmadan komşu sinyali yok; `tam_ad` içinde `وآخره مثلثة` araya giriyor. |
| 7 | Buhârî 4327 | `عَبْدُ الْعَزِيزِ بْنُ عَبْدِ اللَّهِ` | `5494` عبد العزيز بن أبي سلمة (`False`) | `5437` عبد العزيز بن عبد الله الأويسي | `onceki=None` (musannif şeyhi); her ikisi de `إبراهيم بن سعد` ile uyumlu, `5494` dedeye nisbetle (`بن عبد الله`) aday oluyor. |
| 8 | Buhârî 4340 | `يُونُسُ` | `37` يونس بن أبي إسحاق السبيعي (`False`) | `1824` يونس بن يزيد الأيلي | `onceki='عبد الله'` aşırı belirsiz olduğu için talebe tarafından `ts` köprüsü kurulamamış. |
| 9 | Buhârî 1601 | `مُحَمَّدُ بْنُ كَثِيرٍ` | `6324` محمد بن كثير الصنعاني (`False`) | `924` محمد بن كثير العبدي البصري | `onceki=None`; her iki Muhammed b. Kesîr de `سفيان`'dan rivayet ediyor (`6324` daha yüksek `ts` derecesine sahip). |
| 10 | Buhârî 3735 | `إِبْرَاهِيمُ بْنُ مُوسَى` | `5610` إبراهيم بن موسى بن جميل (`False`) | `6107` إبراهيم بن موسى الفراء الرازي | `onceki=None`, `sonraki='عبد الوهاب'` çok adaylı; iki adaş ayrışamıyor. |
| 11 | Buhârî 3774 | `نَصْرُ بْنُ عَلِيٍّ` | `6070` نصر بن علي بن صهبان (dedesi) (`False`) | `1012` نصر بن علي بن نصر الجهضمي (torun) | `onceki=None` ve `sonraki='أبي'` (çözülemiyor); musannif şeyhi tabaka bilgisi (kitap bilgisi yasak) olmadığı için dede-torun ayrışamıyor. |
| 12 | Buhârî 4297 | `عَبْدُ اللَّهِ بْنُ مُحَمَّدٍ` | `1293` عبد الله بن أحمد بن محمد بن حنبل (`False`) | `996` عبد الله بن محمد المسندي | `onceki=None`, `sonraki='يحيى بن معين'`; `1293` dedeye nisbet + yüksek derece ile öne geçmiş. |
| 13 | Müslim 606 | `مُحَمَّدُ بْنُ مِهْرَانَ الرَّازِيُّ` | `7331` محمد بن عبد الجبار بن مهران النيسابوري (`True`) | `270` محمد بن مهران الجمال الرازي | `270` ile `الوليد بن مسلم` arasında `ts` kaydı yok, `7331`'de var; nisbe (`الرازي`) eksikliği `ts` bonusunu yenememiş. |
| 14 | Müslim 3359 | `ابْنِ عُيَيْنَةَ` | `3182` إبراهيم بن عيينة (`True`) | `1497` سفيان بن عيينة | `parse_isnad` `'عن ابن عيينة ... قال سفيان'` yapısını iki halka bölünce `sonraki='سفيان'` olmuş ve Süfyân'ın kardeşi `3182` seçilmiş. |
| 15 | Müslim 3791 | `عَبْدِ الرَّحْمَنِ بْنِ سَعْدٍ` | `4995` عبد الرحمن بن سعد القرظ (`True`) | `8137` عبد الرحمن بن سعد المدني | İkisinin de vefatı `NULL`; `4995` ile `هشام` arasında `ts` eşleşmesi oluşmuş. |
| 16 | Buhârî 3659 | `عَبْدُ الْوَهَّابِ` | `6278` عبد الوهاب بن عطاء الخفاف (`True`) | `681` عبد الوهاب بن عبد المجيد الثقفي | `onceki` (`محمد بن عبيد الله بن حوشب`) yanlış çözüldüğü için komşu sinyali kaymış; her ikisi de `خالد` talebesi. |
| 17 | Buhârî 4824 | `عَلِيٌّ` | `7423` علي بن سهل البزاز (`False`) | `7883` علي بن عبد الله بن جعفر (إبن المديني) | `onceki=None`, `sonraki='ابن علية'` yanlış (`1025`) çözüldüğü için Alî b. el-Medînî'ye `ts` bağı kurulamamış. |
| 18 | Müslim 3167 | `هَدَّابُ بْنُ خَالِدٍ` | *(çözülemedi)* (`False`) | `4869` هدبة بن خالد بن الأسود القيسي | `هداب` ↔ `هدبة` imla/küçültme varyantı DB'de alias olarak yok. |

> **Not — Takrîb ETL kaynaklı yalancı uyumsuzluklar:** `v4_final` koşusundaki 23 `rumuz_uyumsuz_kesin` kaydının yarıdan fazlası aslında doğru eşlemedir; Takrîb ETL'de rumuz eksikliği veya özel rumuz taşır (ör. `7663 الوليد بن مسلم القرشي` `rumuz=['4']` — gerçekte `ع`; `1766 شعيب بن الليث` `rumuz=['د','س']`; `2703 محمد بن أبي القاسم` `rumuz=['خت',...]`; `1542 يسرة بن صفوان` `rumuz=['بخ']`).

---

## 6. Bilinen sınırlamalar ve orkestratöre öneriler

1. **Tek yönlü çözümleme:** `resolve_narrator` her halkayı yalnızca `onceki` ve `sonraki` komşusuyla görür. Özellikle `sira=0` (musannif şeyhi, `onceki=None`) ve `sonraki='أبي'` olan zincirlerde (`نصر بن علي → أبي`, `عمر بن حفص بن غياث → أبي`) iki-geçişli (ileri + geri) zincir çözümlemesi (`analyze_isnad` / `isnad_link_build` düzeyinde) doğruluğu daha da yükseltecektir.
2. **Diğer akrabalık atıfları:** `أبيه` ve `أبي` çözüldü; ancak `أخي` (kardeşim, 4x), `عمه` (amcası, 3x), `جدي`/`جده` (dedesi) ve `ابن أخي ابن شهاب` (2x) henüz çözülmemektedir.
3. **Veri tabanı eksikleri (veri-ravi / ETL için öneri):**
   - `8349 إسماعيل بن إبراهيم بن مقسم الأسدي` için `ابن علية` / `إسماعيل بن علية` alias'ı eklenmeli.
   - `4869 هدبة بن خالد` için `هداب بن خالد` alias'ı eklenmeli.
   - Yüzyılı düşmüş vefat yılları (`8333`: 38→238, `7836`: 88→188, `7663`: 104→195, tabaka 10'daki 12/19/22/31/40/45) ve eksik rumuzlar (`7663 الوليد بن مسلم`, `1766 شعيب بن الليث`) ETL'de düzeltilmeli.
4. **Birleşik `hadis.db` yeniden kurulumu:** Orkestratör `etl/isnad_link_build.py` betiğini yeni `resolve_narrator` ile yeniden çalıştırdığında `isnad_link` tablosundaki belirsiz oranı (~%75 → ~%18) ve süre (~25 dk → ~4 dk) dramatik biçimde iyileşecektir.
5. **Üst katman `parse_isnad` artıkları:** Çözülemeyen %2,90'ın önemli bölümü hâlâ `الآخران`, `الآخرون`, `هذا ما`, `عمرو الناقد وزهير بن حرب` gibi çoklu ravi / metin parçalarıdır; `resolve_narrator` bunlar için kasıtlı olarak boş aday döndürür.

---

## 7. Nasıl çalıştırılır ve test sonucu

```bash
# Vekil ölçü (1.000 isnad, sabit tohum 42, salt okunur DB)
.venv/bin/python eval/proxy_metrics.py data/processed/hadis.db --n 1000 --seed 42 --etiket v4_final --jobs 8

# Bağımsız tohum genelleme kontrolü (CSV'ye yazmadan)
.venv/bin/python eval/proxy_metrics.py data/processed/hadis.db --n 1000 --seed 123 --etiket seed123 --jobs 8 --no-csv

# Tüm test paketi
.venv/bin/python -m pytest -q
```

Test sonucu (`.venv/bin/python -m pytest -q`):
```text
208 passed in 3.63s
```
