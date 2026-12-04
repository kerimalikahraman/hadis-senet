Sen "etiket-araci" agentısın. Önce `AGENTS.md`'yi (özellikle "Tur 3" bölümü), `PLAN.md`'yi ("Değerlendirme ve test"), `eval/SCHEMA.md`'yi, `eval/schemas/`'ı, `eval/ETIKETLEME.md`'yi ve `eval/gold/isnad_gold_TASLAK.jsonl`'den birkaç kaydı oku. Kurallara ve dosya sahipliğine uy.

Amaç: Hadis uzmanının 100 isnadlık taslak altın seti tarayıcıda, rahatça ve hatasız etiketleyebileceği yerel bir araç.

**Teknik kısıtlar:**
- Yalnızca Python standart kütüphanesi (`http.server`) ve tek sayfalık HTML/CSS/JS.
- CDN ya da internet bağlantısı yok; araç çevrimdışı çalışmalı.
- Sunucu yalnızca `127.0.0.1`'e bağlanır.
- Komut: `.venv/bin/python -m eval.etiket_araci.sunucu --gold eval/gold/isnad_gold_TASLAK.jsonl --db data/processed/hadis.db [--port 8765] [--etiketleyen "Ad"]`
- Veri tabanı salt okunur açılır (`file:...?mode=ro` URI).

**Arayüz (Türkçe, Arapça içerik RTL, okunaklı Arapça yazı tipi yığını):**
1. **Liste görünümü:** kayıt no, kitap/no, durum (etiketlenmedi / taslak_inceleniyor / etiketlendi / atlandi), ilerleme çubuğu, durum filtresi.
2. **Kayıt görünümü:**
   - Tam harekeli isnad ve metin ön izlemesi.
   - Halkalar tablo halinde: sıra, ham ad, sîga, seçili ravi.
   - Uzman şunları yapabilmeli:
     - halka sınırlarını düzeltmek: halkayı bölmek, birleştirmek, eklemek, silmek, ham adı düzenlemek
     - sîgayı seçmek (`hadis_mcp.sigha.SIGHALAR` listesinden)
     - her halka için ravi seçmek: ön-doldurma adayları ve skorları gösterilir; ayrıca isimle arama (narrator_alias üzerinde, `normalize_name` ile) yapılabilir
     - ravi kaydına göz atmak: aday kartında tam ad, künye, nisbe, vefat, tabaka, şehir, Takrîb lafzı ve kaynak (cilt/sayfa)
     - "emin değilim" (emin_mi=false) işaretlemek
     - "mübhem / bilinmiyor" seçmek (ravi_id=null + gerekçe)
     - not yazmak
   - Kaydet; kaydı "etiketlendi" ya da "atlandı" yap; önceki/sonraki kayıt.
   - Klavye kısayolları.
3. **Kaynak bağlantıları:** Araç adaylarla birlikte ravinin veri tabanındaki kaynak bilgisini gösterir. Kendi bilgisinden bir şey eklemez.

**Veri bütünlüğü:**
- Her kayıtta `etiketleyen`, `tarih` (ISO), `durum` güncellenir.
- Ön-doldurma alanları (`aday_ravi_idler`, `on_doldurma_skor`) değiştirilmeden saklanır, böylece model ile uzman karşılaştırılabilir.
- Her halkaya `ravi_id`'nin yanında `takrib_no` ve `tam_ad` da yazılır (narrator.dis_kimlik'ten). Böylece ravi_id ileride değişse bile etiket kurtarılabilir. Bu, şemaya alan eklemek demek: `NOTES-etiket-araci.md`'de öner ve aracın yazdığı kayıtlarda kullan. Mevcut şemanın zorunlu alanlarını bozma.
- **Atomik yazma:** geçici dosyaya yaz, sonra `os.replace`. Her kaydetmede `eval/gold/yedek/` altına zaman damgalı yedek. Eşzamanlı iki sekmede çakışmayı engellemek için kayıt başına sürüm numarası kullan.
- Yazılan her kayıt `eval/schemas/` JSON şemasına göre doğrulanır; geçersizse kaydetme ve hatayı göster. jsonschema kurulu değilse kurulum sorma; basit bir doğrulayıcı yaz.
- `eval/run_eval.py` aracın ürettiği dosyayı sorunsuz okumalı. Bunu testle göster.

**Testler (`tests/test_etiket_araci.py`):**
- Sunucu fikstür DB ve geçici gold dosyasıyla başlatılır.
- API uçlarıyla bir kayıt etiketlenir.
- Atomik yazma, yedek ve sürüm çakışması test edilir.
- `run_eval` ile okunabilirlik test edilir.
- Tüm paket geçmeli.

**`NOTES-etiket-araci.md`:**
- çalıştırma komutu
- uzman için kısa kullanım rehberi (ekran akışı ve kısayollar)
- şema önerisi
- bilinen sınırlamalar

Ayrıca aracın bir kayıt ekranının HTML'ini `eval/etiket_araci/ornek_ekran.html` olarak kaydet (fikstürle doldurulmuş statik örnek).
