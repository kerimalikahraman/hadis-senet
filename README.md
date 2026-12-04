<p align="center">
  <img src="docs/assets/banner.svg" alt="Hadis Senet: isnad analizi için MCP sunucusu" width="100%">
</p>

<p align="center">
  <img alt="Lisans: MIT" src="https://img.shields.io/badge/lisans-MIT-1f6b52">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-10241f">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-14%20ara%C3%A7-b0832b">
  <img alt="Testler" src="https://img.shields.io/badge/testler-278%20ge%C3%A7ti-1f6b52">
</p>

# Hadis Senet Analiz Sistemi (`hadis-senet`)

Hadis isnadlarını çözümleyen, ravileri veri tabanından tanıyan, ittisal ve cerh-ta'dîl bilgisini kaynağıyla birlikte veren bir **MCP (Model Context Protocol)** sunucusu. Kur'ân-ı Kerîm metni, 19 meal, Elmalılı tefsiri ve ayet–hadis bağları da aynı sunucudan aranabilir.

Claude gibi bir yapay zekâ istemcisi isnadı okur ve rapor yazar. Ravi, tarih ve derece bilgisi ise her zaman veri tabanından gelir, modelin ezberinden gelmez.

> **Temel ilkeler**
> 1. Ravi, tarih ve derece bilgisi yalnızca veri tabanından okunur. Veri yoksa "veri yok" denir.
> 2. Hiçbir araç "sahih/zayıf" hükmü vermez. Araçlar yalnızca kaynaklı kanıt sunar.
> 3. Her araç çıktısı bir `kaynak` alanı taşır (kitap/cilt/sayfa ya da kaynak kimliği).
> 4. Ravi eşlemesi emin değilse tek sonuç uydurmaz. Aday listesi, skor ve gerekçe döner.
> 5. Orijinal harekeli metin saklanır. Arama normalize edilmiş kopya üzerinde yapılır.

## Örnek

Sahîh-i Buhârî'nin ilk hadisi için `analyze_isnad` aracının gerçek çıktısı:
- Her halka veri tabanındaki bir raviye bağlı; vefat yılı, tabaka ve Takrîb mertebesi de oradan geliyor.
- Halkalar arasındaki oklar ittisal kontrolünün sonucunu gösteriyor.

<p align="center">
  <img src="docs/assets/isnad-ornegi.svg" alt="Buhârî 1 isnadı: halkalar, sîgalar ve ittisal sonucu" width="100%">
</p>

Bu görsel elle çizilmedi; `.venv/bin/python -m docs.olustur` veri tabanından üretiyor. Tıklanabilir sürümü tanıtım sayfasında (`docs/index.html`): bir raviye tıklanınca kaydı, bir bağlantıya tıklanınca ittisal gerekçeleri görünüyor.

## Mimari

```mermaid
flowchart LR
    subgraph K["Kaynaklar · data/raw/"]
        K1[Open Hadith Data]
        K2[OpenITI<br/>15 kitap · Takrîb]
        K3[Ravi veri seti]
        K4[Tanzil<br/>metin · 19 meal]
        K5[YEK<br/>Elmalılı tefsiri]
    end
    E["ETL · etl/<br/>ayrıştırma · ravi eşleme<br/>ayet–hadis bağları"]
    D[("hadis.db<br/>SQLite + FTS5")]
    M["MCP sunucusu<br/>hadis_mcp/ · 14 araç"]
    C["Claude ve diğer<br/>MCP istemcileri"]
    K --> E --> D --> M <--> C
```

## Kapsam

| Katman | İçerik |
| --- | --- |
| Hadis | 24 kitap, 230.784 rivayet: Kütüb-i Tis'a ile Tayâlisî, Abdürrezzâk, Humeydî, İbn Ebî Şeybe, Bezzâr, Nesâî Kübrâ, Ebû Ya'lâ, İbn Huzeyme, İbn Hibbân, Taberânî (3), Dârekutnî, Hâkim, Beyhakî |
| İsnad | 1,23 milyon halka. Ravi eşlemesi, tahvîl ve mütâbaat zincirleri ayrı tutulur |
| Ravi | 24.820 ravi. Takrîbü't-Tehzîb dereceleri (12 mertebe, orijinal lafız ile), hoca–talebe ilişkileri, vefat yılları |
| Kur'an | 6.236 ayet (Osmânî hat ve sade metin), cüz/sayfa/secde bilgisi |
| Meal | 19 meal: 9 Türkçe (varsayılan Elmalılı) ve en, de, fr, ru, fa, ur, id, bs, az |
| Tefsir | Elmalılı Hamdi Yazır, *Hak Dini Kur'an Dili*, tam metin. 840 ayet grubu ve 114 sure girişi; 6.236 ayetin tamamı bir gruba bağlı |
| Ayet–hadis | 18.232 otomatik metin eşleşmesi (bab başlığı ve iktibas), güven düzeyiyle |

## MCP araçları

| Araç | Ne yapar |
| --- | --- |
| `search_hadith` | Hadis metninde ya da isnadında Arapça arama (FTS5 trigram, hareke farkı gözetmez), kitap filtreli |
| `parse_isnad` | İsnadı sıralı ravi halkalarına ve rivayet sîgalarına ayırır (tahvîl `ح` destekli) |
| `resolve_narrator` | Ham ravi adını adaylara eşler: skor, gerekçe ve komşu halka bilgisiyle yeniden puanlama |
| `get_narrator` | Ravinin kimliği, künyesi, tarihleri, tabakası ve cerh-ta'dîl dereceleri (kaynak sayfasıyla) |
| `check_ittisal` | İki ravi arasında hoca–talebe kaydı ve vefat/doğum tarihine göre ittisal kanıtı |
| `analyze_isnad` | Bir hadisin bütün isnad zincirleri: her halkada ravi, derece ve ittisal uyarısı |
| `build_tarik_tree` | Benzer metinli rivayetleri bulup tarik ağacı ve ortak halka (medâr) adaylarını çıkarır |
| `search_quran` | Kur'an'da her dilde arama: Arapça sorgu ayet metninde, diğerleri meallerde |
| `get_ayah` | Ayet ya da ayet aralığı getirir, sure adıyla da çalışır. İstenen mealler yan yana gelir |
| `list_meals` | Mevcut mealleri listeler |
| `ayah_hadiths` / `hadith_ayahs` | Ayete bağlı hadisleri ya da hadisteki ayetleri getirir |
| `get_tafsir` / `search_tafsir` | Elmalılı tefsirinden bir ayetin tefsiri (sayfalı) ya da tefsir metninde arama |

Kaynaklar (resources):
- `hadis://sozluk/dereceler`: Takrîb'in 12 mertebe derece sözlüğü.
- `hadis://sozluk/sighalar`: rivayet sîgaları ve tahvîl tanımı.

## Kurulum

Python 3.11 veya üstü gerekir.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pip install pymupdf          # yalnızca Elmalılı tefsirini PDF'ten yüklemek için
.venv/bin/python -m pytest -q          # 278 test
```

Testler veri tabanı gerektirmez; küçük bir sentetik fikstür kullanır (`tests/fixtures.py`).

## Veri tabanını kurma

**Ham veri ve hazır veri tabanı (~1,1 GB) bu depoda yok.** Sebepleri:
- Kaynakların bir kısmının lisansı yeniden dağıtıma izin vermiyor ya da belirsiz.
- Dosyalar GitHub'ın boyut sınırını aşıyor.

### 1. Kaynakları indirme

Hepsi tek komutla indirilebilir (~380 MB, birkaç dakika). Betik, sürümleri `SOURCES.md`'de kayıtlı olanlarla aynı tutar ve var olan dosyaları atlar:

```bash
YEK_INSECURE=1 etl/kaynak_indir.sh               # data/raw/ altına
```

| kaynak_id | Ne | Nereden | Klasöre ne gelir |
| --- | --- | --- | --- |
| `open_hadith` | Kütüb-i Sitte, Muvatta', Müsned, Dârimî (harekeli) | [mhashim6/Open-Hadith-Data](https://github.com/mhashim6/Open-Hadith-Data), commit `1515f6cb` | `*.utf8.csv` (klasör yapısı olmadan) ve `LICENSE` |
| `openiti_hadis` | 15 hadis kitabı (harekesiz) | [OpenITI](https://github.com/OpenITI) yıl depoları; commitler `data/raw/openiti_hadis/commits.txt`'de | Dosya adları `SOURCE.txt`'deki listede |
| `hadith_narrators` | Ravi listesi, hoca–talebe, vefat | [all_rawis.csv](https://raw.githubusercontent.com/Gassandrid/Isnad-Network-Analysis/c9e73a89552b768ed92fb0ba1caf3d2822a05e02/all_rawis.csv) (Kaggle fahd09/hadith-narrators aynası) | `all_rawis.csv` |
| `openiti_takrib` | Takrîbü't-Tehzîb | [OpenITI/0875AH](https://github.com/OpenITI/0875AH), commit `ac6118d9` | `0852IbnHajarCasqalani.TaqribTahdhib.JK000121-ara1.completed` |
| `tanzil_quran` | Kur'an metni, metadata, 19 meal | [tanzil.net/download](https://tanzil.net/download/) ve [tanzil.net/trans](https://tanzil.net/trans/), "txt-2" biçimi | `quran-uthmani.txt`, `quran-simple-clean.txt`, `quran-data.xml`, `meal/<meal_id>.txt` |
| `yek_elmalili` | Elmalılı, *Hak Dini Kur'an Dili*, 6 cilt PDF | [Türkiye Yazma Eserler Kurumu e-kitap sayfası](https://ekitap.yek.gov.tr/urun/hak-dini-kur-an-dili--cilt-1-4-_743.aspx) (ücretsiz, "İndir") | `cilt1.pdf` … `cilt6.pdf` |

İsteğe bağlı iki kaynak veri tabanına yüklenmez; yalnızca adları verilirse indirilir (`etl/kaynak_indir.sh data/raw openiti_ricel openiti_takrib_alt`):
- `openiti_ricel`: Tehzîbü'l-Kemâl, Mîzân ve benzeri ricâl/şerh metinleri.
- `openiti_takrib_alt`: Takrîb'in nüsha karşılaştırması için ek nüshaları.

**Elmalılı'yı elle indirme.**
- Türkiye Yazma Eserler Kurumu sitesinin sertifika zinciri eksik. Bu yüzden `curl` doğrulama hatası veriyor; tarayıcılar ise sorunsuz açıyor.
- Betikteki `YEK_INSECURE=1` yalnızca bu siteye bağlanırken doğrulamayı kapatır.
- Bunu istemezseniz 6 cildi sayfadaki "İndir" düğmelerinden tarayıcıyla indirip `data/raw/yek_elmalili/cilt1.pdf` … `cilt6.pdf` adlarıyla kaydedin. Ardından betiği yeniden çalıştırın; dosyalar var olduğu için atlanır ve yalnızca sha256 denetimi yapılır.
- Doğrudan PDF adresleri ve beklenen sha256 değerleri [`data/raw/yek_elmalili/SOURCE.txt`](data/raw/yek_elmalili/SOURCE.txt) dosyasında.

### 2. Veri tabanını kurma

Kaynaklar yerindeyse veri tabanını şu sırayla kurun:

```bash
DB=data/processed/hadis.db
.venv/bin/python -m etl.hadith_load       $DB                # hadisler (~4 dk)
.venv/bin/python -m etl.narrator_load     $DB                # raviler, Takrîb dereceleri
.venv/bin/python -m etl.isnad_link_build  $DB --jobs 8       # isnad → ravi eşlemesi (uzun sürer)
.venv/bin/python -m etl.quran_load        $DB                # Kur'an ve mealler
.venv/bin/python -m etl.ayet_hadis_link   $DB                # ayet–hadis bağları
.venv/bin/python -m etl.elmalili_load     $DB                # Elmalılı tefsiri
```

Sunucu varsayılan olarak `data/processed/hadis.db` dosyasını kullanır. Başka bir dosya için `HADIS_DB` ortam değişkenini ayarlayın. Denemek için küçük fikstür:

```bash
.venv/bin/python -c "from tests.fixtures import build_fixture_db; build_fixture_db('data/processed/fixture.db')"
```

## Sunucuyu çalıştırma

Sunucu stdio üzerinden çalışır:

```bash
HADIS_DB="$(pwd)/data/processed/hadis.db" .venv/bin/python -m hadis_mcp.server
```

### Claude Code

```bash
claude mcp add hadis-senet \
  -e HADIS_DB="$(pwd)/data/processed/hadis.db" \
  -- "$(pwd)/.venv/bin/python" -m hadis_mcp.server
```

### Claude Desktop

`claude_desktop_config.json` dosyasına ekleyin; yolları kendi klasörünüze göre değiştirin:

```json
{
  "mcpServers": {
    "hadis-senet": {
      "command": "/PROJE/YOLU/hadis-senet/.venv/bin/python",
      "args": ["-m", "hadis_mcp.server"],
      "env": { "HADIS_DB": "/PROJE/YOLU/hadis-senet/data/processed/hadis.db" }
    }
  }
}
```

### MCP Inspector

```bash
HADIS_DB="$(pwd)/data/processed/fixture.db" .venv/bin/mcp dev hadis_mcp/server.py
```

## Proje yapısı

```
hadis_mcp/        MCP sunucusu
  server.py       giriş noktası; araç modüllerini kaydeder
  db.py           SQLite şeması (FTS5 trigram indeksleri)
  normalize.py    Arapça ve çok dilli arama normalizasyonu
  tools/          her araç bir modül: saf Python fonksiyonu + register(mcp)
etl/              ham kaynakları veri tabanına yükleyen betikler
eval/             değerlendirme betikleri, altın set taslağı, uzman etiketleme aracı
tests/            birim ve entegrasyon testleri
data/raw/         ham kaynaklar (depoda yalnızca SOURCE.txt dosyaları var)
data/processed/   veri tabanı ve elle gözden geçirme listeleri (CSV)
docs/            GitHub Pages tanıtım sayfası ve README görselleri (docs/olustur.py ile üretilir)
PLAN.md           proje planı ve faz ölçütleri
NOTES-*.md        geliştirme turlarının notları
```

## Durum ve bilinen sınırlar

- **Doğrulama:** Faz 1 ve Faz 2 başarı ölçütleri uzman etiketli altın set bekliyor (`eval/gold/isnad_gold_TASLAK.jsonl`). Etiketleme aracı `eval/etiket_araci/` altında.
- **Ravi tablosu:** Takrîb'e, yani Kütüb-i Sitte ravilerine dayanıyor. Sonraki musanniflerin (Hâkim, Taberânî, Beyhakî) hocaları çoğu zaman eşlenemiyor ya da düşük skorla eşleniyor. Bu kitaplarda `kesin` olmayan eşlemeleri temkinli okuyun.
- **Harekesiz metin:** OpenITI kaynaklı 15 kitabın metni harekesiz.
- **Ayet–hadis bağları:** Otomatik metin eşleşmesidir, tefsir hükmü değildir.
- **Elmalılı tefsiri:** Dipnotlar alınmadı. PDF'teki bozuk kodlama yüzünden bazı Arapça alıntılar "[Arapça ibare]" olarak işaretli (metnin ~%2,4'ü).

Ayrıntılar [`NOTES-entegrasyon.md`](NOTES-entegrasyon.md) dosyasında.

## Lisans

**Kod:** [MIT](LICENSE). MIT lisansı yalnızca bu depodaki kodu (sunucu, ETL betikleri, testler) kapsar; aşağıdaki verileri kapsamaz.

**Veri:** Her kaynak kendi lisansına tabidir; ayrıntı [`SOURCES.md`](SOURCES.md) dosyasında.
- OpenITI metinleri: CC BY-NC-SA 4.0 (ticari olmayan).
- Open Hadith Data: ODbL.
- Tanzil Kur'an metni: CC BY 3.0. Tanzil mealleri yalnızca ticari olmayan kullanım içindir ve tanzil.net'e bağlantı gerektirir.
- Elmalılı tefsirinin Türkiye Yazma Eserler Kurumu neşri: lisansı belirsiz, yalnızca yerel kullanım. Yeniden dağıtılmamalıdır.
- Ham kaynaklar ve veri tabanı bu depoda dağıtılmaz.

Depoda kaynaklardan türetilmiş birkaç küçük dosya var. Bunlar MIT kapsamında değildir ve türedikleri kaynağın lisansına tabidir:
- **`data/processed/ravi_id_map.csv` ve `data/processed/manual_review_*.csv`:** Ravi adları, tabaka, vefat ve derece bilgisi.
  - Takrîb'den (OpenITI) türetilenler CC BY-NC-SA 4.0.
  - Ravi veri setinden (`hadith_narrators`) türetilenler Kaggle'da CC0. Asıl kaynak muslimscholars.info'nun koşulları belirsiz.
- **`eval/gold/isnad_gold_TASLAK.jsonl`, `eval/etiket_araci/ornek_ekran.html`, `docs/` altındaki Buhârî 1 örneği ve testlerdeki kısa alıntılar:** Buhârî ve Müslim isnad metinleri. `docs/` örneğindeki ravi bilgileri Takrîb kaynaklıdır (CC BY-NC-SA 4.0). Open Hadith Data'dan alındı, lisansı ODbL 1.0 / DbCL 1.0.
- **`data/raw/tanzil_quran/meal/meal_listesi.tsv`:** Tanzil'in çeviri sayfasından alınmış meal ve mütercim adları.
