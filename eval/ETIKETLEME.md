# Hadis Uzmanı Etiketleme Kılavuzu

Bu kılavuz, Hadis Senet Analiz Sistemi'nin başarısını ölçmek için hazırlanacak altın setlerin (**100 isnad**, **20 ittisal/medâr hadisi** ve **30 halüsinasyon raporu**) tutarlı ve güvenilir biçimde etiketlenmesi içindir.

> **Temel ilke:** Sistem otomatik hüküm (sahih/zayıf) üretmez; yalnızca isnad çözümleme, ravi eşleme ve ittisal kanıtlarını doğru kurmayı hedefler. Emin olunmayan yerde tahmin yürütülmez, belirsizlik açıkça işaretlenir.

---

## 1. Genel İş Akışı (100 İsnad Seti)

1. `eval/sample_isnads.py` betiği veri tabanından Buhârî ve Müslim'den dengeli 100 isnad seçerek `eval/gold/isnad_gold_TASLAK.jsonl` dosyasını üretir.
2. Taslak dosyada `beklenen_halkalar` alanı sistemin mevcut çıktısıyla **ön-doldurulmuştur**; ancak her satırda `"durum": "etiketlenmedi"` ve her halkada `"emin_mi": false` bulunur.
3. Uzman dosyayı `eval/gold/isnad_gold.jsonl` adıyla kopyalayıp satır satır inceler:
   - Orijinal harekeli `isnad_ham` metnini esas alır (ön-doldurma yalnızca hız kazandırmak içindir; hatalı olabilir).
   - Halka sınırlarını, `sigha` ve `ravi_id` alanlarını düzeltir.
   - Kayıt tamamlandığında:
     - `"durum": "etiketlendi"`
     - `"etiketleyen": "<adınız veya kısa kodunuz>"`
     - `"tarih": "YYYY-AA-GG"`
     alanlarını doldurur.
   - Eğer ham metin bozuksa (ör. isnad hiç yoksa veya metin kopuk/hatalı ayrılmışsa) `"durum": "atlandi"` yapılır ve `"not"` alanına gerekçe yazılır.

---

## 2. Halka Sınırı ve Sıralama (`sira`, `ham_ad`)

### Sıralama yönü
- `sira = 0` daima **musannifin doğrudan hocası** (isnadın başındaki ilk ravi, örn. Buhârî'nin şeyhi) olmalıdır.
- `sira` numarası 1'er artarak **sahabeye** (veya mevkuf/maktu rivayette en üst raviye) doğru gider.

### Halka sayılan ve sayılmayan ifadeler

| Durum | Kural | Örnek |
| --- | --- | --- |
| **Hz. Peygamber (s.a.v.)** | Halka olarak **eklenmez**. İsnad sahabede biter. | `رَسُولَ اللَّهِ صلى الله عليه وسلم` → halka değil |
| **Dua ve tazim ifadeleri** | `ham_ad` dışındadır, kesilip atılır. | `رضي الله عنه`, `رحمه الله`, `عليه السلام` |
| **Ara anlatım sözleri** | `ham_ad` dışındadır. | `قال`, `يقول`, `على المنبر`, `أنه`, `أنه سمع` |
| **Tek kişiye ait bileşik ad** | Aynı ravinin nisbe + isim + künye birlikteliği **tek halka**dır. | `الحميدي عبد الله بن الزبير` → tek halka |
| **Atıfla (`و`) gelen müşterek hocalar** | İki farklı ravi yan yana gelmişse **iki ayrı halka** olarak sırayla yazılır; ortak tabaka bilgisi gerekirse `not` alanına eklenir. | `حدثنا قتيبة بن سعيد ومحمد بن رمح` → `قتيبة بن سعيد` (sira 0) ve `محمد بن رمح` (sira 1) |
| **Tekrarlanan zamir** | `قال`, `عن أبيه` hariç, yeni bir ravi göstermeyen zamirler ayrı halka olmaz. | `أنه سمع ... يقول` → zamirler halka değil |

### Somut örnek (Buhârî, Bed'ü'l-vahy, 1)

`isnad_ham`:
> حَدَّثَنَا الْحُمَيْدِيُّ عَبْدُ اللَّهِ بْنُ الزُّبَيْرِ، قَالَ حَدَّثَنَا سُفْيَانُ، قَالَ حَدَّثَنَا يَحْيَى بْنُ سَعِيدٍ الأَنْصَارِيُّ، قَالَ أَخْبَرَنِي مُحَمَّدُ بْنُ إِبْرَاهِيمَ التَّيْمِيُّ، أَنَّهُ سَمِعَ عَلْقَمَةَ بْنَ وَقَّاصٍ اللَّيْثِيَّ، يَقُولُ سَمِعْتُ عُمَرَ بْنَ الْخَطَّابِ ـ رضى الله عنه ـ عَلَى الْمِنْبَرِ قَالَ سَمِعْتُ رَسُولَ اللَّهِ صلى الله عليه وسلم يَقُولُ

Doğru halka sınırları:

| `sira` | `sigha` | `ham_ad` | Açıklama |
| --- | --- | --- | --- |
| 0 | `حدثنا` | `الحميدي عبد الله بن الزبير` | Nisbe + isim tek kişi → tek halka |
| 1 | `حدثنا` | `سفيان` | `قال` atlanır, asıl sîga `حدثنا` alınır |
| 2 | `حدثنا` | `يحيى بن سعيد الأنصاري` | |
| 3 | `أخبرني` | `محمد بن إبراهيم التيمي` | |
| 4 | `سمع` | `علقمة بن وقاص الليثي` | `أنه` atlanır, edâ lafzı `سمع` |
| 5 | `سمعت` | `عمر بن الخطاب` | `رضي الله عنه` ve `على المنبر` atlanır; `رسول الله` eklenmez |

---

## 3. Sîga (Tahammül ve Edâ Lafızları — `sigha`)

- Ravinin **hemen öncesinde** yer alan edâ lafzı yazılır (ör. `حدثنا`, `حدثني`, `أخبرنا`, `أخبرني`, `أنبأنا`, `سمعت`, `سمع`, `عن`, `أن`, `قال`, `كتب إلي`).
- Harekeler isteğe bağlıdır; değerlendirmede normalizasyon uygulanır. Ancak metindeki kök/şahıs eki (`حدثنا` vs `حدثني`, `سمع` vs `سمعت`) korunur.
- `قال حدثنا` veya `قال أخبرنا` gibi bileşik ifadelerde `قال` değil, asıl tahammül lafzı (`حدثنا`, `أخبرنا`) yazılır.
- `قال` tek başına kullanılmışsa (ta'lik veya `قال مالك` gibi başka edâ lafzı yoksa) `sigha: "قال"` yazılır.
- Atıfla bağlanan ikinci ravide (`و` sonrası ayrı bir edâ lafzı yoksa, örn. `حدثنا قتيبة ومحمد بن رمح`) ikinci halkanın `sigha` alanı `null` bırakılır (veya önceki lafız tekrar edildiyse o lafız yazılır).

---

## 4. Tahvîl (`ح` — İsnadın Başka Bir Kola Geçmesi)

Özellikle Sahîh-i Müslim'de sık görülen **تحويل الإسناد (`ح`)** şu şekilde etiketlenir:

1. `ح` işareti tek başına bir ravi halkası **değildir**; `beklenen_halkalar` listesine eklenmez.
2. Üst düzey alanda `"tahvil_var_mi": true` yapılır.
3. İlk koldaki raviler `"tahvil_grubu": 0` ile numaralanır.
4. `ح` işaretinden sonra başlayan ikinci koldaki raviler `sira` numarası kesintisiz artarak eklenir ve `"tahvil_grubu": 1` alır. Üçüncü kol varsa `"tahvil_grubu": 2` olur.
5. İki kolun birleştiği ortak ravi (mültekâ, ör. `قالا حدثنا الزهري`) metinde geçtiği yerde bir kez yer alır; gerekirse `"not": "mültekâ (0 ve 1. kolların birleştiği ravi)"` yazılır.

### Tahvîl örneği (şematik)

Metin: `حدثنا قتيبة بن سعيد عن مالك، ح وحدثنا يحيى بن يحيى قال قرأت على مالك، عن نافع، عن ابن عمر`

| `sira` | `tahvil_grubu` | `sigha` | `ham_ad` |
| --- | --- | --- | --- |
| 0 | 0 | `حدثنا` | `قتيبة بن سعيد` |
| 1 | 0 | `عن` | `مالك` |
| 2 | 1 | `حدثنا` | `يحيى بن يحيى` |
| 3 | 1 | `قرأت على` | `مالك` |
| 4 | 1 | `عن` | `نافع` |
| 5 | 1 | `عن` | `ابن عمر` |

---

## 5. Mübhem Ravi ve Akrabalık İfadeleri

- **Açıkça mübhem ravi** (`عن رجل`, `عن شيخ`, `عن امرأة`, `عن بعض أصحابه`, `عن غير واحد`):
  - İsnadın bir parçası olduğu için halka olarak **eklenir**.
  - `ham_ad`: metindeki ifade (ör. `"رجل"` veya `"شيخ"`).
  - `ravi_id`: `null`.
  - `mubhem_mi`: `true`.
  - `emin_mi`: `true` (çünkü ravinin mübhem olduğu kesindir; bu sayede `run_eval.py` onu halka sınırı ölçümüne dahil eder, ravi eşleme paydasına katmaz).
- **Akrabalık ifadesi** (`عن أبيه`, `عن جده`, `عن أمه`, `عن أخيه`):
  - Önceki halkadan ve hadis ilminden kimliği **kesin** biliniyorsa (ör. `عمرو بن شعيب عن أبيه عن جده` → `شعيب بن محمد`, `عبد الله بن عمرو`) ilgili `ravi_id` yazılır, `mubhem_mi: false`, `emin_mi: true` yapılır ve `not` alanına açıklanır.
  - Kimliği tartışmalıysa `emin_mi: false` yapılır (bkz. Bölüm 6).

---

## 6. Ravi Eşleme (`ravi_id`) ve Emin Olunmayan Durumlar (`emin_mi`)

### Doğru `ravi_id` nasıl seçilir?
- `ravi_id`, SQLite veri tabanındaki `narrator.ravi_id` değeridir.
- Müşterek isimlerde (ör. `سفيان` → Sevrî mi İbn Uyeyne mi; `عبد الله بن الزبير` → Humeydî mi sahabi mi; `يحيى بن سعيد` → Ensârî mi Kattân mı):
  1. Önceki (talebe) ve sonraki (hoca) halkaya bakılır.
  2. Tabaka ve vefat yılı uyumu kontrol edilir.
  3. Kitabın (Buhârî / Müslim) ricali dikkate alınır.

### Uzman emin değilse ne yapar?
1. **Asla rastgele `ravi_id` seçmeyin.**
2. İki veya daha fazla güçlü aday arasında tereddüt varsa:
   - En güçlü aday varsa `ravi_id` alanına yazın, yoksa `null` bırakın.
   - `"emin_mi": false` yapın.
   - Makul adayları `"aday_ravi_idler": [id1, id2]` alanına ekleyin.
   - `"not"` alanına tereddüt sebebini kısaca yazın (ör. `"Sevrî de İbn Uyeyne de bu şeyhten rivayet eder"`).
3. Ravi veri tabanında hiç yoksa (ETL eksikliği):
   - `"ravi_id": null`, `"emin_mi": true`, `"not": "veri tabanında yok"`.
4. **Değerlendirmeye etkisi:** `eval/run_eval.py`, halka sınırı doğruluğunda tüm halkaları sayar; ancak ravi eşleme (`ilk-1` ve `ilk-3`) metriklerini yalnızca `ravi_id != null` **ve** `emin_mi == true` olan kesin halkalar üzerinden hesaplar ve atlanan belirsiz halka sayısını ayrıca raporlar.

---

## 7. JSONL Düzenleme İpuçları ve Doğrulama

- Her kayıt **tek satırda** olmalıdır (satır içinde Enter / yeni satır bulunmamalıdır).
- Dosya kodlaması **UTF-8** olmalıdır.
- Çift tırnak (`"`) yalnızca JSON ayırıcısı olarak kullanılır; metin içinde tırnak gerekiyorsa `\"` ile kaçışlanır.
- Arapça ve Türkçe karışık satırlarda görsel yön karmaşasını önlemek için JSONL'yi VS Code gibi iki yönlü metin (BiDi) destekli bir düzenleyicide veya tek satırı geçici biçimlendiren bir JSON eklentisiyle düzenlemeniz önerilir.

Etiketleme sonrasında dosyanın şemaya uygunluğu şu komutla kontrol edilebilir:

```bash
.venv/bin/python -c "
import json, pathlib, jsonschema
schema = json.loads(pathlib.Path('eval/schemas/isnad_gold.schema.json').read_text())
for i, line in enumerate(pathlib.Path('eval/gold/isnad_gold.jsonl').read_text().splitlines(), 1):
    if line.strip():
        jsonschema.validate(json.loads(line), schema)
print('Şema doğrulaması başarılı.')
"
```

---

## 8. Diğer Altın Setler İçin Kısa Kılavuz

### İttisal ve Medâr Seti (20 bilinen hadis — `ittisal_gold.jsonl`)
- 20 hadisin hem **muttasıl** (kopukluksuz, `beklenen_kopukluklar: []`) hem de **kopuk/şüpheli** (inkıtâ, irsâl, tedlîs, muallak) örnekleri dengeli biçimde içermesi hedeflenir.
- Medâr (`beklenen_medar_ravi_id`): Tariklerin üzerinde toplandığı ortak ravi. Tek tarikliyse `null`.
- Her kopukluk için `talebe_ravi_id`, `hoca_ravi_id`, `beklenen_durum` (`"kopuk"` veya `"supheli"`) ve kısa `gerekce` yazılır; mümkünse `kaynak_dayanak` alanına klasik kaynak (ör. Fethu'l-Bârî cilt/sayfa) eklenir.

### Halüsinasyon Seti (30 uçtan uca rapor — `hallucination_gold.jsonl`)
- Her rapor otomatik olarak `eval/hallucination_check.py` ile taranır; uzman ek olarak tarihsel hata, yanlış atıf veya araç çıktısının yanlış yorumlanması gibi ince halüsinasyonları `beklenen_uydurma_iddialar` listesine ekler.
