Sen "takrib-duzelt" agentısın. Önce `AGENTS.md`'yi (özellikle "Tur 3" bölümü), `PLAN.md`'yi, `NOTES-veri-ravi.md`'yi, `NOTES-eslem.md`'yi (bölüm 5 ve 6) ve `NOTES-entegrasyon.md`'yi oku. Kurallara ve dosya sahipliğine uy.

Sorun: Takrîb ETL'inde iki tür hata var.
- Bazı vefat yıllarının yüzyıl hanesi düşmüş. Örnekler (ravi_id: yanlış → muhtemel doğru): 8333: 38 → 238, 7836: 88 → 188, 7663: 104 → 195. Tabaka 10'daki bazı raviler de 12/19/22/31/40/45 gibi yıllarla görünüyor.
- Bazı rumuzlar eksik ya da yanlış. Örnek: 7663 الوليد بن مسلم rumuz ['4'], gerçekte ع; 1766 شعيب بن الليث.

Bu hatalar `check_ittisal`'ı (vefat farkı) ve vekil ölçüyü doğrudan bozuyor.

**Değişmez ilke:** Düzeltmeler METİNDEN gelir, ezberden değil. Her düzeltme Takrîb ham metnindeki bir ifadeye dayanmalı.
- İbn Hacer'in yüzyıl ifadesi: "مات سنة ثمان وثلاثين ومائتين", ya da tabaka bağlamında "على رأس المائتين" gibi ibareler.
- Takrîb mukaddimesindeki yüzyıl kuralı: tabaka 1–2 birinci yüzyıl, 3–8 ikinci yüzyıl, 9–12 üçüncü yüzyıl.
- Ham metinde yeterli kanıt yoksa değeri NULL bırak ve `manual_review`'a ekle. Uydurma.

1. **Teşhis.**
   - `etl/takrib_parse.py`'deki vefat ayrıştırma ve `_apply_century_rule`'u incele.
   - Hatalı örneklerin ham Takrîb satırlarını `data/raw/` altından bul ve neden yanlış ayrıştırıldıklarını açıkla.
   - Tutarsızlık taraması yap:
     - tabaka ile vefat uyumsuzlukları (tabakaya göre beklenen yüzyıl aralığı dışında kalanlar)
     - Kaggle vefat yılı ile Takrîb vefat yılı arasında 50 yıldan fazla fark olanlar
     - rumuz alanı boş ya da yalnızca sayı ('4' = Sünen-i Erbaa) olan ve rumuz ayrıştırması şüpheli kayıtlar
   - Her kategoride sayı ve örnek ver.
2. **Düzeltme.**
   - Vefat ayrıştırmasını düzelt; özellikle "ومائتين", "ومائة", "سنة ... وكان" gibi ayrık yazımlar ve rakamla yazılmış yıllar.
   - Rumuz ayrıştırmasını düzelt. Takrîb rumuz listesinin tamamını (خ، م، د، ت، س، ق، ع، 4، خت، مق، بخ، عخ، ر، ي، كن، مد، قد، خد، تم، ل، فق، سي، عس، ص، ق vb.) mukaddimeye göre doğrula.
   - Takrîb ile Kaggle çelişirse Takrîb esas alınır, ama farkı `manual_review_tarih.csv`'ye yaz (ravi_id, takrib_no, takrib_ifadesi, kaggle_degeri, secilen, gerekce).
3. **ravi_id kararlılığı.**
   - `etl/narrator_load.py`'yi `data/processed/ravi_id_map.csv` kullanacak şekilde değiştir.
   - Haritayı önce mevcut `hadis.db`'den üret (`narrator.dis_kimlik` içindeki `takrib_no` / `kaggle_id` → `ravi_id`).
   - Yeniden yüklemeden sonra mevcut her ravinin aynı ravi_id'yi aldığını doğrulayan bir test yaz (`tests/test_ravi_id.py`). Değişen ravi_id sayısı 0 olmalı; değilse nedenini raporla.
4. **Doğrulama.**
   - `data/processed/takrib-duzelt_dev.db` üzerinde yalnızca `hadith_load` ve `narrator_load` çalıştır; `isnad_link` gerekmez. Ardından şunları raporla:
     - düzeltilen vefat ve rumuz sayıları
     - kalan tutarsızlıklar
     - eslem'in listelediği örneklerin yeni değerleri
   - Önce/sonra karşılaştırması için `eval/proxy_metrics.py`'yi kendi dev DB'nde çalıştırabilirsin. CSV'ye yazmadan çalıştırmak için bir seçenek varsa onu kullan; yoksa çıktıyı yalnızca NOTES'a yaz.
5. **Testler:** gerçek Takrîb satırlarından en az 20 vefat/rumuz örneği. Tüm paket (`.venv/bin/python -m pytest -q`) geçmeli.
6. **`NOTES-takrib-duzelt.md`:** teşhis, düzeltmeler, sayılar, örnekler, ravi_id kararlılık sonucu ve elle inceleme dosyalarının özeti.
