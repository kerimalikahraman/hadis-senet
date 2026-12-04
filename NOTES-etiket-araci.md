# NOTES — etiket-araci (Tur 3)

## Ne yapıldı

Hadis uzmanının 100 isnadlık taslak altın seti çevrimdışı, tarayıcı üzerinden rahatça ve veri bütünlüğü güvencesiyle etiketleyebilmesi için yalnızca Python standart kütüphanesi (`http.server`) ve tek sayfalık HTML/CSS/JS kullanan yerel web aracı geliştirildi.

Oluşturulan dosyalar:
- `eval/etiket_araci/__init__.py`
- `eval/etiket_araci/veritabani.py` — SQLite veri tabanına yalnızca salt okunur (`file:...?mode=ro`) erişim, `hadis_mcp.normalize.normalize_name` ile `narrator_alias` araması, `dis_kimlik` (`takrib_no`, `kaggle_id`, `rumuz`) ayrıştırma, toplu ravi kartı yükleme ve `teacher_student` komşu hoca/talebe uyumu sorguları.
- `eval/etiket_araci/dogrulama.py` — `eval/schemas/isnad_gold.schema.json` şemasını diskten okuyup bellek içi kopyasını önerilen `takrib_no` ve `tam_ad` alanlarıyla genişleten doğrulayıcı (`jsonschema` varsa onu kullanır; yoksa standart kütüphaneli yerleşik doğrulayıcıya düşer).
- `eval/etiket_araci/depo.py` — JSONL altın set deposu: her kaydetmede `eval/gold/yedek/` (veya `<gold dizini>/yedek/`) altına zaman damgalı yedek, geçici dosya + `fsync` + `os.replace` ile atomik yazma, kayıt başına sürüm numarası (`surum`) ile eşzamanlı iki sekme çakışma koruması (`HTTP 409`), ön-doldurma alanlarının (`aday_ravi_idler`, `on_doldurma_skor`) değiştirilmeden korunması ve her halkaya `takrib_no` + `tam_ad` eklenmesi.
- `eval/etiket_araci/sunucu.py` — Yalnızca `127.0.0.1`'e bağlanan `ThreadingHTTPServer`, REST API ve arayüz sunumu.
- `eval/etiket_araci/arayuz.html` — Harici CDN/internet bağlantısı olmayan Türkçe arayüz (Arapça içerik RTL + yerel Arapça yazı tipi yığını), liste görünümü, kayıt görünümü, halka bölme/birleştirme/ekleme/silme, `hadis_mcp.sigha.SIGHALAR` seçici, ravi kartları (kaynak/cilt/sayfa dahil), mübhem/emin değilim işaretleme ve klavye kısayolları.
- `eval/etiket_araci/ornek_uret.py` ve `eval/etiket_araci/ornek_ekran.html` — `tests/fixtures.py` fikstür veri tabanıyla doldurulmuş, sunucusuz açılabilen statik kayıt ekranı örneği.
- `tests/test_etiket_araci.py` — 6 kapsamlı entegrasyon ve birim testi (`run_eval` uyumluluğu dahil).

Ek Python paketi kurulmadı (`requirements-etiket-araci.txt` gerekmedi; tamamen standart kütüphane).

---

## Çalıştırma komutu

```bash
.venv/bin/python -m eval.etiket_araci.sunucu \
  --gold eval/gold/isnad_gold_TASLAK.jsonl \
  --db data/processed/hadis.db \
  --port 8765 \
  --etiketleyen "Adınız"
```

Tarayıcıda `http://127.0.0.1:8765/` adresini açın.

Önerilen güvenli çalışma biçimi (`eval/ETIKETLEME.md` uyarınca):
```bash
cp eval/gold/isnad_gold_TASLAK.jsonl eval/gold/isnad_gold.jsonl
.venv/bin/python -m eval.etiket_araci.sunucu \
  --gold eval/gold/isnad_gold.jsonl \
  --db data/processed/hadis.db \
  --etiketleyen "Adınız"
```

Statik örnek ekranı yeniden üretmek için:
```bash
.venv/bin/python -m eval.etiket_araci.ornek_uret
```

---

## Uzman için kısa kullanım rehberi

### 1. Ekran akışı
1. **Üst çubuk:** Uzman adınızı/kodunuzu girin (`--etiketleyen` ile verilmişse otomatik dolar). İlerleme çubuğu `etiketlendi`, `taslak_inceleniyor`, `atlandi` ve `etiketlenmedi` sayılarını canlı gösterir.
2. **Liste görünümü:**
   - Durum düğmeleri (`Tümü`, `Etiketlenmedi`, `İnceleniyor`, `Etiketlendi`, `Atlandı`), kitap filtresi (`Buhârî` / `Müslim`), tahvîl (`ح`) filtresi ve metin aramasıyla kayıtları süzün.
   - Bir satıra tıklayarak kayıt görünümünü açın.
3. **Kayıt görünümü:**
   - Üstte **orijinal harekeli isnad** (`ح` tahvîl işaretleri vurgulu) ve veri tabanından gelen **hadis metni ön izlemesi** yer alır.
   - Soldaki **Halkalar tablosu**nda `sira 0` musannifin hocasıdır ve sahabeye doğru artar.
     - **Sîga** açılır menüsü `hadis_mcp.sigha.SIGHALAR` sözlüğünden gelir.
     - **Ham Ad** doğrudan satır içinde düzenlenebilir.
     - **Sınır İşlemi** düğmeleri: `Böl` (kelimeler arasındaki `✂` noktasına tıklayarak halkayı ikiye böler), `Birl.` (sonraki halkayla birleştirir), `+` (altına yeni halka ekler), `Sil` (halkayı kaldırır ve sıra numaralarını `0..N-1` olarak günceller).
     - `Tahvîl (ح) var` işaretlenirse tabloda her halka için `Kol` (`tahvil_grubu`) sütunu açılır.
   - Sağdaki **Halka Ayrıntısı ve Ravi Seçimi** panelinde:
     - **Seçili Ravi** ve **Ön-doldurma Adayları** veri tabanındaki kimlik (`ravi_id`, `takrib_no`, künye, nisbe, vefat, tabaka, şehir, hoca/talebe sayısı), **Takrîb lafzı** ve **kaynak / cilt / sayfa** bilgisiyle kart olarak gösterilir.
     - Ön-doldurma adayları (`aday_ravi_idler`, `on_doldurma_skor`) karşılaştırma için salt okunur korunur; uzman başka bir ravi seçse de bu alanlar bozulmaz.
     - **Veri Tabanında Ravi Ara** kutusu `narrator_alias` üzerinde `normalize_name` ile arar (ayrıca doğrudan `ravi_id` veya `#takrib_no` yazılabilir). Önceki/sonraki halkayla `teacher_student` tablosunda kayıtlı bağ varsa kartta yeşil rozetle belirtilir.
     - Tereddüt varsa **Emin değilim** (`emin_mi=false`) işaretlenip halka notuna gerekçe yazılır.
     - Mübhem ravi (`عن رجل` vb.) için **Mübhem** (`ravi_id=null`, `mubhem_mi=true`, `emin_mi=true`), veri tabanında bulunmayan ravi için **Bilinmiyor (null)** seçilip gerekçe notu yazılır.
   - **Kaydet**, **✓ Etiketlendi & Sonraki** veya **⊘ Atlandı** düğmeleriyle işlem tamamlanır. Her kaydetmede `eval/gold/yedek/` altına zaman damgalı yedek alınır ve kayıt şemaya göre doğrulanır.

### 2. Klavye kısayolları

| Kısayol | İşlev |
| --- | --- |
| `Ctrl + S` | Mevcut kaydı kaydet |
| `Ctrl + Enter` | Kaydı `etiketlendi` yap, kaydet ve sonraki kayda geç |
| `Alt + →` / `Alt + N` | Sonraki kayıt |
| `Alt + ←` / `Alt + P` | Önceki kayıt |
| `Alt + ↓` / `Alt + J` | Sonraki halka |
| `Alt + ↑` / `Alt + K` | Önceki halka |
| `Alt + 1` / `Alt + 2` / `Alt + 3` | Aktif halkanın 1., 2. veya 3. ön-doldurma adayını seç |
| `Alt + E` | Aktif halka için "Emin değilim" aç/kapa |
| `Alt + M` | Aktif halkayı "Mübhem (`ravi_id=null`)" olarak işaretle |
| `Alt + F` | Ravi arama kutusuna odaklan |
| `Alt + L` | Liste görünümüne dön |
| `?` | Kısayollar yardım penceresini aç/kapa (metin kutusu dışındayken) |
| `Esc` | Açık yardım veya bölme panelini kapat |

---

## Şema önerisi (`eval/schemas/isnad_gold.schema.json` ve `eval/SCHEMA.md`)

`AGENTS.md` Tur 3 kuralı gereği `eval/schemas/isnad_gold.schema.json` dosyası bu turda değiştirilmedi; ancak `ravi_id` ileride değişse bile uzman etiketlerinin kurtarılabilmesi için aracın her halkaya yazdığı `takrib_no` ve `tam_ad` alanlarının resmi şemaya isteğe bağlı özellik olarak eklenmesi önerilir.

`eval/schemas/isnad_gold.schema.json` içinde `properties.beklenen_halkalar.items.properties` altına eklenecek önerilen tanımlar:

```json
"takrib_no": {
  "type": ["integer", "string", "null"],
  "description": "narrator.dis_kimlik içindeki Takrîb madde numarası; yoksa veya ravi_id null ise null"
},
"tam_ad": {
  "type": ["string", "null"],
  "description": "Seçilen ravinin veri tabanındaki tam_ad değeri; ravi_id null ise null"
}
```

**Önemli not:** Mevcut `isnad_gold.schema.json` dosyasında `beklenen_halkalar.items.additionalProperties: false` bulunduğu için:
- `eval/etiket_araci/dogrulama.py`, şemayı diskten okuduktan sonra bellek içi kopyasına yalnızca bu iki alanı ekler ve diğer tüm şema dışı alanları reddetmeye devam eder.
- `eval/run_eval.py` bu ek alanları sorunsuz okur (testle doğrulandı).
- Ancak `eval/ETIKETLEME.md` Bölüm 7'deki ham `jsonschema.validate` komutu, orkestratör / `eval` agentı bu iki alanı `isnad_gold.schema.json` dosyasına ekleyene kadar `additionalProperties` hatası verecektir. Şema güncellendiğinde tam uyum sağlanacaktır.

---

## Test ve ölçüm sonuçları

Çalıştırılan test komutu:
```bash
.venv/bin/python -m pytest -q
```
Son satır:
```text
214 passed in 4.17s
```

Gerçek `data/processed/hadis.db` (24.820 ravi, 128.892 alias) ve 100 kayıtlık `eval/gold/isnad_gold_TASLAK.jsonl` geçici kopyası üzerinde ölçülen yanıt süreleri:
- `GET /api/kayitlar` (100 kayıt): ~6.5 ms
- `GET /api/kayit/353` (14 ravi kartı + metin ön izlemesi): ~4.2 ms
- `GET /api/ravi/ara` (`الزهري`, `سفيان`, `مالك`, `شعبة` — 128.892 alias üzerinde): 8–15 ms; dördünde de meşhur muhaddis 1. sırada döndü (`7848` İbn Şihâb ez-Zührî, `7587`/`1497` Sevrî & İbn Uyeyne, `1686` İmâm Mâlik, `138` Şu'be b. el-Haccâc).
- `PUT /api/kayit/353` ardından `eval/run_eval.py` koşusu sorunsuz çalıştı (`etiketli_kayit: 1`).

---

## Bilinen sınırlamalar ve orkestratöre öneriler

1. **Sürüm numarası bellek içi tutulur:** `surum` eşzamanlı iki sekme çakışmasını engellemek için sunucu çalıştığı sürece bellek içi olarak takip edilir (JSONL şemasına fazladan alan yazılmaz). Sunucu yeniden başlatıldığında tüm kayıtların sürümü `1`'den başlar; eski sekme açık kaldıysa yeni oturumda `1` göndermesi çakışma üretmez. Çoklu oturum arası çakışma da istenirse `surum` yerine kayıt içeriğinin SHA-256 özeti (ETag) kullanılabilir.
2. **Eşzamanlı dosya dışı düzenleme:** Aynı JSONL dosyası sunucu çalışırken başka bir editörle elle değiştirilmemelidir; sunucu başlangıçta dosyayı belleğe alır ve kaydetmede tam dosyayı atomik olarak yazar.
3. **Arapça yazı tipi:** Araç tamamen çevrimdışı olduğundan tarayıcıda sistemde kurulu Arapça yazı tiplerini (`Amiri`, `Scheherazade New`, `Traditional Arabic`, `Noto Naskh Arabic`, `DejaVu Sans` vb.) sırayla kullanır. Linux ortamında en iyi görünüm için sistemde `fonts-amiri` veya `fonts-hosny-amiri` / `fonts-noto` bulunması önerilir.
4. **Orkestratöre öneri:** `takrib-duzelt` birleştirildikten sonra `eval/schemas/isnad_gold.schema.json` ve `eval/SCHEMA.md` içine `takrib_no` ve `tam_ad` alanlarının eklenmesi, harici `jsonschema` doğrulama komutlarıyla tam uyum sağlayacaktır.
