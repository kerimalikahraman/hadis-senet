Sen "veri-hadis" agentısın. Önce `AGENTS.md` ve `PLAN.md`'yi (özellikle "Veri kaynakları" ve "Veri modeli") oku; kurallara ve dosya sahipliğine uy.

Görev — Faz 0, hadis tarafı:
1. Open Hadith Data (GitHub, Kütüb-i Sitte CSV; harekeli ve harekesiz sürümler) deposunu bul, yalnızca Buhârî ve Müslim dosyalarını `data/raw/open_hadith/` altına indir. Commit hash'ini, URL'yi, tarihi, lisansı `data/raw/open_hadith/SOURCE.txt`'ye yaz, `SOURCES.md`'ye bir satır ekle. Depo yoksa/taşındıysa en yakın açık alternatifi bul ve gerekçesini NOTES'a yaz.
2. Dosya biçimini incele (sütunlar, kodlama, numaralama). Buhârî'de beklenen ~7563, Müslim'de ~7500 (numaralama sistemine göre değişir) rivayet sayısını kontrol et; sapmayı NOTES'a yaz.
3. `etl/hadith_split.py`: tam metni isnad + metin (matn) olarak ayıran kural seti. Plan "pyHadith veya sîga tabanlı kural seti" diyor: pyHadith Python 3.14'te kurulup çalışıyorsa dene; çalışmazsa sîga/geçiş ifadesi tabanlı kural setini yaz (ör. son "قال رسول الله صلى الله عليه وسلم"/"عن النبي ﷺ" + "قال/يقول" sınırı; mevkuf ve sahabe sözü durumları). Ayıramadığın kayıtlarda isnad_ham=NULL bırak ve say. Bölme orijinal (harekeli) metin üzerinde yapılır, normalize sürümler `hadis_mcp.normalize.normalize` ile üretilir.
4. `etl/hadith_load.py <hedef_db>`: `hadis_mcp.db.init_schema` ile şemayı kur, `hadith` tablosuna yükle (kitap='bukhari'|'muslim', no, bab varsa, isnad_ham, metin_ham, isnad_norm, metin_norm, tam_ham, kaynak='open_hadith'), sonra `rebuild_fts`. Varsayılan hedef: `data/processed/hadith_only.db`. Betiği çalıştır ve veriyi gerçekten yükle.
5. `tests/test_etl_hadith.py`: ayırma kuralları için birim testleri (en az 10 elle seçilmiş gerçek örnek: merfû, mevkuf, uzun/kısa isnad, tahvîl "ح" içeren isnad dâhil), yükleme için duman testi.
6. Ölçüm: kaç kaydın ayrıldığı/ayrılamadığı, rastgele 30 kaydı kendin göz kontrolüyle değerlendirip tahmini ayırma doğruluğu. Hepsini `NOTES-veri-hadis.md`'ye yaz.

Bitince pytest çalıştır ve NOTES'u AGENTS.md'deki şablona göre doldur.
