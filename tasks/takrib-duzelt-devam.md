Kota hatası yüzünden yarıda kaldın; kaldığın yerden devam et. Orkestratör şu ana kadarki durumu kontrol etti:

- `data/processed/takrib-duzelt_dev.db` kurulu.
- ravi_id kararlılığı tutuyor: 24.820/24.820 ravi aynı ravi_id'yi aldı. 12 eşleşme değişikliği engellenip `manual_review_ravi_id.csv`'ye yazıldı.
- Vefat düzeltmeleri doğru (8333 → 238, 7836 → 188, 7663 → 194).
- 7663 الوليد بن مسلم: OpenITI metni rumuz olarak gerçekten "4" yazıyor (madde 7456). Metne sadık kalman doğru. Bu kaydı "kaynak nüsha farkı — matbu nüshayla karşılaştırılmalı" gerekçesiyle `manual_review_rumuz.csv`'de olduğundan emin ol; otomatik düzeltme yapma.
- Tüm test paketi şu an geçiyor (214).

Eksik kalanları tamamla. Yeni büyük değişiklik yapma; ETL'i yalnızca bir hata bulursan düzelt.

1. `tests/test_ravi_id.py`: harita dosyasından yükleme sonrası mevcut ravilerin ravi_id'lerini koruduğunu doğrulayan test. Gerçek DB yoksa `pytest.skip`. Ayrıca fikstür veya küçük sentetik veriyle haritanın kullanıldığını gösteren bir birim testi.
2. `tests/test_takrib_duzelt.py`: gerçek Takrîb satırlarından en az 20 vefat ve rumuz örneği. Yüzyıl kuralı vakaları, "ومائتين" gibi ayrık yazımlar ve 'ع'/'4'/'خت'/'عخ'/'مد' rumuzları dâhil.
3. `NOTES-takrib-duzelt.md`: teşhis (her kategori için sayı ve örnek), düzeltmeler, önce/sonra sayıları, ravi_id kararlılık sonucu, elle inceleme dosyalarının özeti (`manual_review_tarih.csv` 350 satır, `manual_review_rumuz.csv` 54 satır, `manual_review_ravi_id.csv` 12 satır; her biri ne içeriyor), çalıştırma komutları.
4. Tüm paketi çalıştır (`.venv/bin/python -m pytest -q`) ve son satırı NOTES'a yaz.
