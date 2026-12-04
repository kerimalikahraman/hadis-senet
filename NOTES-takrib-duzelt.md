# NOTES — takrib-duzelt (tur 3), 2026-12-04

Agent çalışmanın ETL kısmını bitirdi; agy kotası dolunca testler ve bu not yarım kaldı. Eksikleri orkestratör tamamladı.

## Teşhis (tur 2 `hadis.db`)

| Kategori | Sayı | Örnek |
| --- | ---: | --- |
| Yanlış ayrıştırılmış vefat (yüzyılı düşmüş, onluk ya da yaş ifadesi yıl sanılmış) | 42 (40 değer→değer, 2 NULL→değer) | 8333 إسحاق بن راهويه: 38 → 238; 7836 جرير بن عبد الحميد: 88 → 188; 7663 الوليد بن مسلم: → 194 |
| Metinde dayanağı olmayan vefat (Kaggle'dan gelen 0, 100 vb.) | 167 → NULL | 2182, 2193, 2234: 0; 3237, 3394: 100 |
| Takrîb metninde rumuz bulunamayan madde | 53 | 8822 هنيدة بن خالد |
| Takrîb'de yalnız "4", Kaggle'da Buhârî/Müslim rumuzu | 1 | 6598 عبد الله بن قيس السكوني (Takrîb "4", Kaggle "م 4") |

## Düzeltmeler (`etl/takrib_parse.py`, `etl/narrator_load.py`)

- İbn Hacer'in mukaddimedeki yüzyıl kuralı tabakaya göre uygulanıyor (`_apply_century_rule`). Tabaka 1–2: yüzyıl eklenmez. 3: <55 ise +100. 4: <70 ise +100. 5: <80 ise +100. 6–8: +100. 9: <50 ise +200, değilse +100. 10: +200 ("كبار العاشرة" ve ≥80 ise +100). 11–12: +200.
- Tabaka yoksa ve yüzlük açık yazılmamışsa yıl uydurulmaz. `vefat=NULL` olur, ham sayı `vefat_ham` alanına yazılır.
- Açık yüzlük ifadeleri ayrıştırılıyor: "ومائتين", "ومائة", "وثلاثمائة", "على رأس المائة", "قبل/بعد المائة".
- Yaş ifadeleri ("وله …", "وهو بن …") yıl sanılmıyor.
- Bitişik rumuzlar (عخ, خت, مد, بخ, فق, قد …) ve tekrarlı rumuzlar ayrıştırılıyor.
- Takrîb ile Kaggle arasında vefat farkı varsa Takrîb esas alınıyor. Fark tabakayla açıklanamıyorsa NULL bırakılıyor; her iki durum `manual_review_tarih.csv`'ye yazılıyor.
- **ravi_id kalıcı harita:** `data/processed/ravi_id_map.csv` (`ravi_id, takrib_no, kaggle_id, tam_ad_norm`). Mevcut kayıt numarasını korur, yeni kayıt `max+1` alır. Eşleşmeyi değiştiren ya da birleştiren öneriler uygulanmaz, `manual_review_ravi_id.csv`'ye yazılır.
- Orkestratör eki: `_KAYNAK_NUSHA_FARKI` (narrator_load). Kaynak nüsha farkı şüphesi olan maddeler veri değiştirilmeden rumuz inceleme listesine yazılır. Şimdilik tek madde var: 7456.

## Önce / sonra (tur 2 → tur 3 `hadis.db`)

| Ölçü | Tur 2 | Tur 3 |
| --- | ---: | ---: |
| ravi_id korunan ravi | — | 24.820 / 24.820 |
| vefat dolu ravi | 4.041 | 3.876 |
| vefat değişikliği | — | 209 (40 değer→değer, 2 NULL→değer, 167 değer→NULL) |
| rumuz değişikliği | — | 26 |
| Kronolojik olarak imkânsız ardışık ravi çifti (vefat farkı > 100 veya < −30) | 1.635 | 498 |

Buhârî 1 tur 3'te de doğru: zincir 6/6, kopuk 0, belirsiz 0, medâr Yahyâ b. Saîd (1464).

## Elle inceleme dosyaları (`data/processed/`)

- **`manual_review_tarih.csv` (350 satır):** Takrîb ile Kaggle vefatlarının çeliştiği ya da yüzyılı çözülemeyen kayıtlar.
  - 305 satır `takrib_esas_alindi (fark=N)`. Fark çoğunlukla 1–3 yıl ("وقيل" rivayet farkı); 13 kayıtta fark tam 100 (yüzyıl).
  - 43 satır `kaggle_tabaka_X_uyumsuz_null_birakildi`.
  - 4 satır `takrib_tabaka_yok_yuzyil_belirsiz`.
  - 1 satır `tabaka_7_aralik_disi_metin_kontrol`.
- **`manual_review_rumuz.csv` (55 satır):**
  - 53 satır `takrib_metninde_rumuz_yok`.
  - 1 satır Takrîb "4" / Kaggle "م 4" çelişkisi (6598).
  - 1 satır kaynak nüsha farkı: 7663 الوليد بن مسلم. OpenITI madde 7456'da rumuz yalnız "4", ama `isnad_link`'te Buhârî isnadlarında 36, Müslim isnadlarında 47 halkada geçiyor. Otomatik düzeltilmedi; matbu nüshayla karşılaştırılmalı. (Bu satır tur 3 DB kurulduktan sonra eklendi: CSV'ye elle, ETL'e kod olarak. Sonraki yeniden kurulumda ETL kendisi üretir.)
- **`manual_review_ravi_id.csv` (12 satır):**
  - 9 satır `eslesme_degisikligi_engellendi`: yeni eşleştirici mevcut Takrîb–Kaggle çiftini değiştirmek istedi. Ör. 6683 سويد بن سعيد الهروي → başka bir سويد بن سعيد.
  - 3 satır `birlesme_onerisi_engellendi`: ayrı iki kaydı birleştirme önerisi.
  - Numaralar değişmedi. Uzman kararı verirse haritada elle düzeltilir.

## Çalıştırma

```bash
.venv/bin/python -m etl.narrator_load data/processed/takrib-duzelt_dev.db   # harita: data/processed/ravi_id_map.csv
# birleşik DB: NOTES-entegrasyon.md'deki yeniden kurma adımları
.venv/bin/python -m pytest -q tests/test_ravi_id.py tests/test_takrib_duzelt.py
```

## Testler

- `tests/test_ravi_id.py` (6 test): harita yokken sıralı numara verilmesi; harita varken numaraların korunması ve yeni kayıtların `max+1` alması; eşleşme değişikliğinin ve birleşmenin engellenmesi; CSV gidiş-dönüş; gerçek `hadis.db` ile haritanın tutarlılığı (DB yoksa skip).
- `tests/test_takrib_duzelt.py` (30 test): 28 gerçek Takrîb maddesi. Kapsadıkları:
  - açık yüzlük ifadeler ("ومائتين", "ومائة", "وثلاثمائة", "على رأس المائة")
  - tabaka 1/3/5/6/7/8/9/10/12'de yüzyıl kuralı
  - rakamla yazılmış yıl
  - tabakasız ham yıl
  - "بضع عشرة"
  - ع / 4 / خت / عخ / مد / بخ / فق / قد / ر / تمييز rumuzları

Tüm paket: `250 passed in 4.23s` (tur 3). Tur 4 eklemeleriyle 252 passed; ayrıntı NOTES-entegrasyon.md "Tur 4".

## Açık

- 7663 rumuzu ve `manual_review_*` dosyaları uzman/matbu nüsha kontrolü bekliyor.
- Lisans: OpenITI Takrîb "belirsiz — yalnızca yerel kullanım".
