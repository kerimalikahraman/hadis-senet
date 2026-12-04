# NOTES — entegrasyon (orkestratör), 2026-12-03

## Birleşik veri tabanını yeniden kurma

```bash
rm -f data/processed/hadis.db
.venv/bin/python -m etl.hadith_load data/processed/hadis.db        # ~6 sn
.venv/bin/python -m etl.narrator_load data/processed/hadis.db      # ~16 sn
.venv/bin/python -m etl.isnad_link_build data/processed/hadis.db --jobs 10   # ~16 dk (Kütüb-i Sitte)
.venv/bin/python eval/sample_isnads.py data/processed/hadis.db     # taslak altın set
.venv/bin/python -m pytest -q                                      # 208 passed (tur 2)
```

## Durum

| Tablo | Satır |
| --- | ---: |
| hadith (Buhârî 7.008 + Müslim 5.362, el-Âlemiyye numaralaması) | 12.370 |
| narrator | 24.820 |
| narrator_alias | 128.892 |
| grading (Takrîb) | 8.601 |
| teacher_student | 55.674 |
| isnad_link | 64.304 |

`isnad_link` özeti: 12.339 isnad, 64.304 halka; çözülemeyen 2.897 (%4,5); `kesin=False` olduğu için "belirsiz" işaretli 47.976 (%74,6); tahvîlli isnad 745 (yalnızca ilk zincir yazıldı).

## Faz geçiş koşulları

| Faz | Koşul | Durum |
| --- | --- | --- |
| 0 | Buhârî+Müslim tabloya yüklü | Geçti |
| 0 | Ravilerin ≥ %90'ı Takrîb'e bağlı | Geçti: %97,96 (veri-ravi ölçümü) |
| 1 | 100 isnadda halka sınırı ≥ %95, ravi ilk-1 ≥ %85, ilk-3 ≥ %95 | Ölçülemedi: `eval/gold/isnad_gold_TASLAK.jsonl` uzman etiketi bekliyor |
| 2 | 20 bilinen hadiste medâr/kopukluk uzman kontrolüyle doğru | Ölçülemedi: uzman seti yok |

## Entegrasyonda yapılan değişiklikler

1. `etl/isnad_link_build.py` (yeni): gerçek veride `isnad_link` tablosunu dolduran adım iş bölümünde eksikti.
2. `resolve_narrator`: isimden tek ve güçlü aday varsa kimlik `kesin`; komşu halkayla vefat/tabaka uyumsuzluğu adaya `baglam_uyumsuz: true` olarak yazılır. Önceden gerçek kopukluk (Süfyân → Ömer) "eşleme belirsizliği" gibi görünüyordu.
3. `analyze_isnad` (ham metin yolu): belirsizlik kararını skor değil `kesin` alanı verir.
4. `build_tarik_tree`: `WRatio` → `token_set_ratio`, FTS adayları `ORDER BY rank`, eşik 75 → 70. Buhârî 1'de 138 aday / 2 doğru iken 8 aday / 8 doğru.
5. `normalize.py`: yön işaretleri (RLM/LRM/ALM) ve sıfır genişlikli karakterler temizleniyor. Hemze katlama denendi ve geri alındı: ETL ve derece kodundaki normalize sabitleri bozuyordu.
6. `tests/test_integration.py` (yeni): kopukluk ve belirsizlik davranışı için 4 test.

## Açık sorunlar (öncelik sırasıyla)

1. **`kesin` eşiği gerçek veride çok sıkı:** halkaların %75'i belirsiz işaretli, oysa Buhârî 1'de 6/6 ilk aday doğru. Eşik (skor ≥ 0,80, fark ≥ 0,12) uzman etiketli setle kalibre edilmeli.
2. **Ravi eşleme hataları medârı kaydırıyor:** Buhârî 1 tarik ağacında "مالك" → Mâlik b. Ebî Âmir (dede), bir halkada "عقبة بن علقمة" görüldü. Ana medâr et-Teymî seçildi; Yahyâ b. Saîd 7 tarik / 5 talebe ile ferî medâr.
3. **Tahvîl:** `isnad_link` tek zincir tutuyor; 745 tahvîlli isnadın ikinci ve sonraki zincirleri kayıp. Şemaya `zincir_no` eklenmeli.
4. **Müslim ek mütâbaatları** metin alanında kalıyor (veri-hadis notu). Tarik ağacı için ayrıştırılmalı.
5. **Lisans:** üç kaynağın üçü de "belirsiz — yalnızca yerel kullanım".

---

## Tur 2 (2026-12-03): eslem + zincir

Yeniden kurulum aynı komutlarla. Eski DB `data/processed/hadis_tur1.db` olarak saklandı.

### Tam veri vekil ölçü (Takrîb rumuzu; resolve_narrator rumuz okumaz — kod kontrolüyle doğrulandı)

| | Tur 1 | Tur 2 |
| --- | ---: | ---: |
| Halka sayısı | 64.304 | 87.404 |
| Kesin oranı | %20,9 | %81,6 |
| Çözülemeyen | %4,5 | %3,0 |
| Rumuz tutarlılığı: kesin | %98,8 | %99,5 |
| Rumuz tutarlılığı: belirsiz | %74,6 | %87,9 |
| Rumuz tutarlılığı: tümü | %80,1 | %97,7 |
| Ardışık halkalarda hoca-talebe kaydı | %51,6 | %90,3 |

Rumuz tutarlılığı doğruluğun üst sınırıdır (yanlış ravi de doğru rumuzu taşıyabilir). Asıl ölçüm uzman setiyle yapılacak.

### Zincirler

16.803 zincir: 12.339 ana, 863 tahvîl, 3.601 mütâbaat. Müslim mütâbaat ayırma göz kontrolü (zincir agentı): ana metin / mütâbaat sınırı 30/30.

### Buhârî 1

Zincir 6/6 doğru; kopukluk ve belirsiz halka yok. Tarik ağacı 15 tarik. Ana medâr Yahyâ b. Saîd el-Ensârî (tur 1'de yanlışlıkla et-Teymî çıkıyordu).

### Taslak altın set

`eval/gold/isnad_gold_TASLAK.jsonl` yeni kodla yeniden üretildi. Önceki taslakta etiketlenmiş kayıt yoktu.

### Açık sorunlar listesinin güncel hali

- Madde 1 (kesin eşiği) ve madde 2 (medâr kayması): vekil ölçüye göre büyük ölçüde çözüldü; uzman setiyle doğrulanacak.
- Madde 3 (tahvîl) ve madde 4 (mütâbaat): çözüldü.
- Madde 5 (lisans): açık.
- Yeni: Takrîb ETL'de yüzyılı düşmüş vefat yılları ve eksik rumuzlar (ör. الوليد بن مسلم: rumuz ['4'], gerçekte ع). Ayrıntı `NOTES-eslem.md` bölüm 6.

---

## Tur 3 (2026-12-04): takrib-duzelt + etiket-araci

`data/processed/hadis.db` düzeltilmiş Takrîb ETL'iyle yeniden kuruldu. Önceki hâli `hadis_tur2.db`.

- ravi_id kararlılığı: 24.820/24.820 korundu. Kimlikler artık `data/processed/ravi_id_map.csv` ile atanıyor. Eşleşmeyi değiştirecek 12 kayıt engellendi → `manual_review_ravi_id.csv`.
- Vefat: 209 değişiklik. Bunların 167'si metinde dayanağı olmayan değerlerdi (0, 100 vb.) ve NULL yapıldı. Örnekler: 8333 → 238, 7836 → 188, 7663 → 194. Rumuz: 26 değişiklik.
- Kronolojik olarak imkânsız ardışık ravi çifti (vefat farkı > 100 veya < −30): 1.635 → 498.
- Elle inceleme: `manual_review_tarih.csv` (350), `manual_review_rumuz.csv` (55), `manual_review_ravi_id.csv` (12).
- Kaynak nüsha farkı: 7663 الوليد بن مسلم için OpenITI madde 7456 rumuz olarak "4" yazıyor. Otomatik düzeltilmedi; matbu nüshayla karşılaştırılmalı. (Tur 2 notlarındaki "gerçekte ع" ifadesi metne değil ezbere dayanıyordu.)
- Buhârî 1: zincir 6/6, kopuk 0, belirsiz 0, medâr Yahyâ b. Saîd (1464), 15 tarik.
- Etiketleme aracı: `.venv/bin/python -m eval.etiket_araci.sunucu --gold eval/gold/isnad_gold_TASLAK.jsonl --db data/processed/hadis.db --etiketleyen "Ad Soyad"` → http://127.0.0.1:8765. Kopya üzerinde uçtan uca denendi: kaydetme, sürüm çakışması (409), yedek ve run_eval okuma.
- Eksik kalan testler ve not orkestratör tarafından yazıldı: `tests/test_ravi_id.py` (6), `tests/test_takrib_duzelt.py` (30), `NOTES-takrib-duzelt.md`. 7663 için `_KAYNAK_NUSHA_FARKI` ile rumuz inceleme satırı eklendi (veri değişmedi). Tüm paket: 250 passed.

---

## Tur 4 (2026-12-04): açık maddeler (orkestratör)

### Elle inceleme listeleri ikinci nüshayla karşılaştırıldı

`etl/takrib_nusha_kontrol.py` her satırı OpenITI'nin ikinci Takrîb nüshasıyla (Shamela0008609, aynı madde numaraları) karşılaştırır ve `durum` sütunu ekler. Veriyi değiştirmez. Çıktılar `manual_review_tarih_nusha_kontrol.csv` ve `manual_review_rumuz_nusha_kontrol.csv`.

| Liste | Toplam | Kapandı | Açık |
| --- | ---: | ---: | ---: |
| tarih | 350 | 339 (301 iki nüsha aynı yıl, 30 iki nüshada da yıl yok, 8 tabaka-1 kuralı) | 11 |
| rumuz | 55 | 53 (52 iki nüshada da rumuz yok, 1 iki nüsha aynı) | 2 |
| ravi_id | 12 | 0 | 12 (eşleşme kararı: uzman) |

Genel uyum (madde başına, iki nüsha): vefat 8.816/8.819 (#7620 düzeltmesinden sonra), tabaka 8.809/8.819.

Bulunan ve düzeltilen hatalar:
- **#7620 يحيى بن غيلان:** JK000121'de "سنة عشر بن" (عشرين bölünmüş), Shamela'da "عشرين". `takrib_parse` dizgi düzeltmesi eklendi. DB: ravi 6335 vefat 210 → 220.
- **Tabaka 1 hicret öncesi vefat:** Kaggle'daki negatif yıllar ('BH') aralık dışı sayılıp NULL yapılıyordu. Aralık (−13, 115) yapıldı; 0 yer tutucu olarak reddediliyor. DB'de 8 ravi güncellendi: Hatice bt. Huveylid −3, Sümeyye −7, Yâsir b. Âmir −7 vb.
- Bu iki DB güncellemesi tam yeniden kurulum yapılmadan doğrudan `UPDATE` ile yapıldı. ETL kodu aynı sonucu üretir. `isnad_link` yeniden kurulmadı; etkisi 9 ravi ile sınırlı.

Açık kalanlar (uzman):
- tarih: 4 tabakasız ve yüzyılı belirsiz (1959, 3288, 6409, 6623); 4 yalnız Kaggle (−18, 44, 100, 290); 3 yüzyılı Kaggle tabakasından alınmış (4489, 805, 7892; bunlarda tabaka metinde yok, Shamela'da muhakkik eki).
- rumuz: 1528 (Shamela'da "[أي السادسة] تمييز", JK'da rumuz yok). 7456 الوليد بن مسلم: JK000121, ShamAY0034607 ve Shamela0008609 "4" yazıyor; Shia003326Vols (#7483) "ع" ve dipnot işareti taşıyor, dipnot metni dosyada yok. DB'de Buhârî 36, Müslim 47 halka. Rumuz metindeki gibi "4" bırakıldı; matbu nüsha kontrolü bekliyor.

### Lisans

| Kaynak | Lisans | Kanıt |
| --- | --- | --- |
| open_hadith | ODbL 1.0 / DbCL 1.0 | depodaki LICENSE |
| hadith_narrators | CC0 (Kaggle) | Kaggle API `licenseName`. Veri muslimscholars.info'dan kazınmış; o sitenin koşulları belirsiz |
| openiti_takrib (+ alt) | CC BY-NC-SA 4.0 | OpenITI Zenodo 2025.1.9 kaydı. Ticari kullanım yok; türev aynı lisansla |

Sonuç: proje ticari olmayan kullanımda ve atıfla paylaşılabilir. Takrîb'den türeyen veri (narrator, grading) yayımlanırsa CC BY-NC-SA 4.0 ile paylaşılmalı.

### Hâlâ açık

- **Uzman etiketlemesi (Faz 1/2 geçiş koşulları):** kod ile çözülemez. Etiketler uydurulursa ölçüm anlamsızlaşır. Araç hazır (yukarıdaki komut).
- `manual_review_ravi_id.csv` (12) ve yukarıdaki 13 tarih/rumuz satırı.

Testler: 252 passed.

---

## Tur 5 (2026-12-04): Kütüb-i Sitte

Ebû Dâvûd, Tirmizî, Nesâî ve İbn Mâce eklendi. Kaynak Open Hadith Data, aynı commit (1515f6cb) ve el-Âlemiyye numaralaması. Önceki DB `hadis_tur4.db` olarak saklandı.

| Kitap | Rivayet | İsnadı ayrılan | Zincir (ana / tahvîl / mütâbaat) |
| --- | ---: | ---: | --- |
| Buhârî | 7.008 | %99,71 | 6.988 / 155 / 376 |
| Müslim | 5.362 | %99,79 | 5.351 / 708 / 3.225 |
| Ebû Dâvûd | 4.590 | %99,76 | 4.579 / 305 / 737 |
| Tirmizî | 3.891 | %99,25 | 3.862 / 57 / 437 |
| Nesâî | 5.662 | %99,05 | 5.608 / 144 / 117 |
| İbn Mâce | 4.332 | %99,91 | 4.328 / 223 / 149 |
| **Toplam** | **30.845** | %99,58 | 37.349 zincir; 198.570 halka |

- hadith_id: Buhârî ve Müslim aynı kaldı (1–12.370; 12.370/12.370 doğrulandı). Taslak altın set ve etiketleme aracı etkilenmedi. ravi_id: 24.820/24.820 korundu.
- Kod değişiklikleri:
  - `etl/hadith_load.py`: `BOOK_FILES`'a 4 kitap eklendi. Buhârî/Müslim dışındaki dosyalar eksikse uyarı verip atlanıyor.
  - `etl/isnad_link_build.py`: yazma süresince WAL kipi ve busy_timeout kullanılıyor; büyüyen veride "database is locked" hatası görülmüştü. Bitince DELETE kipine dönülüyor.
  - `eval/proxy_metrics.EXPECTED_RUMUZ`: 4 Sünen eklendi (د/ت/س/ق + "4" + ع).
  - Yeni: `eval/kitap_metrikleri.py`, `tests/test_kutub_sitte.py`.
- Yeniden kurulum süresi: hadith_load ~45 sn, isnad_link_build ~16 dk (10 işçi).

### Tam veri vekil ölçü, kitap bazında (`.venv/bin/python -m eval.kitap_metrikleri`)

| Kitap | Halka | Kesin | Çözülemeyen | Rumuz (kesin) | Rumuz (tümü) | Hoca-talebe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Buhârî | 36.971 | %83,9 | %1,7 | %99,6 | %98,2 | %93,5 |
| Müslim | 50.433 | %80,6 | %4,0 | %99,4 | %97,6 | %88,5 |
| Ebû Dâvûd | 29.147 | %79,9 | %4,3 | %99,1 | %98,2 | %83,4 |
| Tirmizî | 23.340 | %82,7 | %3,2 | %99,5 | %98,4 | %85,7 |
| Nesâî | 33.053 | %80,9 | %2,8 | %99,7 | %98,8 | %87,1 |
| İbn Mâce | 25.626 | %82,0 | %3,3 | %99,3 | %98,3 | %83,6 |
| Tümü | 198.570 | %81,6 | %3,2 | %99,4 | %98,2 | %87,5 |

Rumuz tutarlılığı doğruluğun üst sınırıdır. resolve_narrator Sünenler için ayarlanmadı, buna rağmen değerler Buhârî/Müslim düzeyinde. Sünenlerde hoca-talebe oranı daha düşük (%83–87); kaynak Kaggle ilişki tablosu Sahîhayn ağırlıklı olabilir.

Buhârî 1 tarik ağacı: 23 tarik (Müslim 8, Buhârî 7, Nesâî 4, İbn Mâce 2, Ebû Dâvûd 1, Tirmizî 1). Ana medâr Yahyâ b. Saîd (1464): 22 tarik, 9 talebe.

### Bilinen sınırlar

- Tirmizî'nin "قال أبو عيسى هذا حديث حسن صحيح" ve "وفي الباب عن…" notları ile Ebû Dâvûd'un "قال أبو داود…" notları metin alanında kalıyor. İsnadı etkilemiyor, ama tarik ağacındaki metin benzerliğine gürültü katabilir. Bunlar kaynak metindir, araç hükmü değildir.
- Taslak altın set (100 isnad) yalnızca Buhârî/Müslim'den. Sünenler için ayrı bir uzman seti gerekirse `eval/sample_isnads.py`'nin `DEFAULT_BOOKS` değeri genişletilmeli.
- `eval/proxy_metrics.py` örneklemi önceki turlarla karşılaştırılabilir kalsın diye Buhârî/Müslim'de bırakıldı.
- Tarih inceleme listesi artık 341 satır: 8 tabaka-1 kaydı ve #7620 ETL'de çözüldüğü için listeye girmiyor. Nüsha kontrolüne göre 11 satır açık.

Testler: 255 passed.

## Tur 6 (2026-12-04): Tis'a'nın kalanı + 15 ek hadis kitabı

Önceki DB `hadis_tur5.db` olarak saklandı. Kütüb-i Sitte istatistikleri ve hadith_id'ler (1–30.845) Tur 5 ile aynı.

### Kaynaklar

- **Open Hadith Data** (harekeli, commit 1515f6cb, ODbL): Muvatta', Müsned-i Ahmed, Dârimî. Kaynak: `data/raw/open_hadith/`.
- **OpenITI** (harekesiz mARkdown, CC BY-NC-SA 4.0): Tayâlisî, Abdürrezzâk, Humeydî, İbn Ebî Şeybe, Bezzâr, Nesâî Kübrâ, Ebû Ya'lâ, İbn Huzeyme, İbn Hibbân (İhsân), Taberânî Kebîr/Evsat/Sağîr, Dârekutnî Sünen, Hâkim Müstedrek, Beyhakî Kübrâ. Kaynak: `data/raw/openiti_hadis/` (dosya–kitap eşlemesi ve commitler SOURCE.txt'de). `kaynak` = `openiti_hadis`.
- **Ricâl/şerh** (yalnızca ham, DB'ye yüklenmedi; Faz 3 RAG için): Tehzîbü'l-Kemâl, Mîzânü'l-İ'tidâl, el-Cerh ve't-Ta'dîl, Dârekutnî el-İlel, Fethu'l-Bârî. Kaynak: `data/raw/openiti_ricel/`.

### Kitaplar

| Kitap (kod) | Rivayet | İsnadı ayrılan | Halka | Kesin | Çözülemeyen | Hoca-talebe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Muvatta' (muvatta) | 1.594 | %97,1 | 3.379 | %65,5 | %4,6 | %84,2 |
| Ahmed (ahmed) | 26.363 | %98,7 | 129.386 | %72,5 | %3,7 | %79,2 |
| Dârimî (darimi) | 3.367 | %99,0 | 15.957 | %77,0 | %2,9 | %81,1 |
| Tayâlisî (tayalisi) | 2.766 | %99,6 | 10.462 | %72,5 | %5,7 | %80,5 |
| Abdürrezzâk (abdurrezzak) | 21.026 | %94,6 | 55.850 | %57,0 | %9,7 | %75,9 |
| Humeydî (humeydi) | 1.300 | %99,1 | 5.242 | %58,7 | %7,0 | %85,2 |
| İbn Ebî Şeybe (ibnebiseybe) | 37.937 | %96,8 | 147.714 | %65,4 | %4,0 | %76,3 |
| Bezzâr (bezzar) | 8.858 | %87,0 | 43.213 | %73,4 | %4,9 | %73,1 |
| Nesâî Kübrâ (nesai_kubra) | 11.647 | %97,7 | 65.783 | %72,6 | %9,3 | %84,1 |
| Ebû Ya'lâ (ebuyala) | 7.545 | %98,2 | 36.791 | %72,3 | %4,2 | %75,2 |
| İbn Huzeyme (ibnhuzeyme) | 3.069 | %92,5 | 22.881 | %68,2 | %6,6 | %72,1 |
| İbn Hibbân (ibnhibban) | 7.396 | %98,9 | 47.137 | %72,4 | %4,5 | %71,3 |
| Taberânî Kebîr (taberani_kebir) | 21.472 | %97,3 | 146.682 | %65,2 | %10,7 | %63,6 |
| Taberânî Evsat (taberani_evsat) | 9.376 | %90,8 | 53.874 | %59,3 | %9,8 | %55,2 |
| Taberânî Sağîr (taberani_sagir) | 1.195 | %98,2 | 7.691 | %60,3 | %19,1 | %61,5 |
| Dârekutnî (darekutni) | 4.646 | %94,3 | 33.293 | %58,1 | %9,9 | %57,5 |
| Hâkim (hakim) | 8.791 | %93,4 | 56.045 | %54,4 | %16,8 | %57,6 |
| Beyhakî (beyhaki) | 21.591 | %91,5 | 151.779 | %53,8 | %17,1 | %62,9 |
| **Tümü (24 kitap)** | **230.784** | %96,13 | 1.231.729 | %67,3 | %8,0 | %73,4 |

Zincir: 239.418 (ana 221.853 / tahvîl 8.148 / mütâbaat 9.417). Rumuz ölçüsü yalnızca Kütüb-i Sitte için geçerli (Takrîb rumuzları).

### Kod

- Yeni `etl/hadith_openiti.py`: mARkdown ayrıştırıcı.
  - Numara dizisi seçimi: dipnot numaraları ve sayfa sonu tekrarları eleniyor, yapışık numaralar ("492492") çözülüyor.
  - Bölüm başı yeniden numaralamada segment açılıyor; `no` = `"<segment>:<n>"` (Kebîr 9 segment, Dârekutnî 205 bölüm).
  - Kısaltmalı sîgalar (ثنا/نا/أنا/أنبأ/أبنا) yalnızca bölme girdisinde açılıyor. Saklanan metin orijinal kalıyor.
  - Musannif/râvi önekleri (ör. "عبد الرزاق") soyuluyor; sira 0 musannifin hocası oluyor.
- `etl/hadith_load.py`:
  - `BookSource`; `BOOK_FILES` 24 kitap (Kütüb-i Sitte önde, sırası değişmez).
  - Yeni seçenekler: `--openiti-dir`, `--kitap`.
- `search_hadith` açıklaması kitap kodlarını listeliyor.
- `eval/kitap_metrikleri.py`: 24 kitap.
- Testler:
  - Yeni `tests/test_openiti.py` (8 test).
  - `tests/test_kutub_sitte.py::test_alti_kitap_yuklu` artık yalnızca altı kitabın sayısını karşılaştırıyor.

### Yeniden kurulum

```
.venv/bin/python -m etl.hadith_load data/processed/X.db        # ~4 dk
.venv/bin/python -m etl.narrator_load data/processed/X.db
.venv/bin/python -m etl.isnad_link_build data/processed/X.db --jobs 11   # ~98 dk
```

DB boyutu ~950 MB (Tur 5: ~200 MB).

### Bilinen sınırlar

- OpenITI metinleri harekesiz. Arama normalize edilmiş metinle yapıldığı için etkilenmiyor, ama gösterilen metin harekesiz.
- Râvi tablosu Takrîb (Kütüb-i Sitte râvileri). Sonraki musanniflerin hocaları (Hâkim, Taberânî, Beyhakî şeyhleri) çoğunlukla Takrîb'de yok. Bunlar ya çözülemiyor ya da düşük skorla yanlış adaya gidiyor.
  - Örnek: Hâkim 8300'de "عبد الله بن محمد الدورقي" 0,67 skorla İbn Ebî Ferve'ye eşleniyor.
  - "أبي" gibi zamirli halkalar da isabetsiz eşleşebiliyor.
  - Bu kitaplarda `kesin` dışındaki eşlemeleri temkinli okuyun.
  - Tehzîbü'l-Kemâl/Mîzân/Cerh ham olarak indirildi. Ricâl tablosuna yüklemek ayrı bir iş.
- Ahmed'de Abdullah b. Ahmed'in "وسمعته أنا من …" ziyadeleri, "من …" şeklinde fazladan bir halka üretiyor (ör. Ahmed 18189).
- Birkaç birleşik dev kayıt var: Nesâî Kübrâ 11326 (~17 bin karakter), Ebû Ya'lâ 2618. Bezzâr'ın başı dağınık.
- Dârekutnî ve Kebîr numaraları matbû global numara değil, "segment:no" biçiminde.
- OpenITI lisansı NC (ticari olmayan). Dağıtımda dikkat.

Testler: 263 passed.

## Tur 7 (2026-12-04): Kur'ân-ı Kerîm

Kaynak: Tanzil (`data/raw/tanzil_quran/`, kaynak_id `tanzil_quran`). Hadis tablolarına dokunulmadı. Kur'an mevcut `hadis.db`'ye yeni tablolar olarak eklendi; önceki hâl `hadis_tur6.db` olarak duruyor.

- **Metin:**
  - Osmânî hat, harekeli → `ayet.metin_ham`.
  - Tanzil simple-clean → `metin_sade` ve `metin_norm`. Osmânî hattaki özel işaretler (ٰ, ۟, ۡ, küçük harfler) normalize'ı bozabildiği için arama sade metin üzerinden yapılıyor.
- **Meal:** Diyanet (`tanzil:tr.diyanet`) → `ayet.meal` ve `meal_norm`.
- **Metadata:** sure adı (Arapça / Tanzil transliterasyonu / İngilizce), nüzul yeri ve sırası, cüz, Medine mushafı sayfası, secde (kaynaktaki tür, 15 ayet).
- **Şema** (`hadis_mcp/db.py`): yeni `sure`, `ayet`, `ayet_fts` (trigram; metin_norm + meal_norm) tabloları ve `rebuild_ayet_fts()`.
- **`hadis_mcp/normalize.py`:** yeni `normalize_latin()`. Türkçe meal araması için büyük/küçük harf, ı/i, ş/s gibi farkları katlıyor; kesme işaretini siliyor.
- **Araçlar:**
  - `search_quran(sorgu, sure=None, limit=10)`: Arapça harfli sorgu metinde, diğerleri mealde aranıyor.
  - `get_ayah(sure, ayet=None, bitis=None)`: `sure` numara ya da ad olabilir (Arapça, transliterasyon veya Türkçe yazım).
    - 114 Türkçe sure adının 103'ü doğrudan eşleşiyor, yanlış eşleşme yok.
    - 11 ad aday listesi döndürüyor. Bunların 4'ü farklı ad olduğu için listede doğru sure yok: Mü'min=Ghaafir, Kevser, Müddessir, Tebbet=Masad. Numara her zaman çalışıyor.
- **Yükleme:** `.venv/bin/python -m etl.quran_load data/processed/hadis.db` (<1 sn).
- **Testler:** `tests/test_quran.py` (6 test). Toplam 269 passed.

Sınırlar:
- Meal araması kelime araması, kavram araması değil. Diyanet "avret" kelimesini hiç kullanmıyor; "baş örtülerini" iki kelime yazılıyor.
- Ayet–hadis bağlantısı (tefsir rivayetleri, ayete atıf yapan hadisler) henüz yok.
- Meal lisansı belirsiz; yalnızca yerel kullanım.

## Tur 8 (2026-12-04): ayet–hadis bağları

Yeni `ayet_hadis` tablosu (`hadis_mcp/db.py`), üretici `etl/ayet_hadis_link.py`. Bağlar otomatik metin eşleşmesidir, tefsir hükmü değildir. Kurulum: `.venv/bin/python -m etl.ayet_hadis_link data/processed/hadis.db` (~17 sn). Tabloyu baştan yazar; hadis ve ayet tablolarına dokunmaz.

- **Bağ türleri:**
  - `iktibas`: Ayet kesiti hadis metninde (metin_norm) geçiyor.
  - `bab`: Ayet kesiti bab başlığında geçiyor. Yalnızca OpenITI kitaplarında var, çünkü Kütüb-i Tis'a CSV'lerinde bab yok.
  - `sure_adi`: Hadis "سورة X" diye bir sureyi adıyla anıyor; ayet = 0.
- **Eşleştirme:**
  - normalize_name kelimeleri üzerinden 4'lü (n=4) indeks kuruluyor; aynı köşegendeki ardışık 4'lülerden en uzun kesintisiz kesit bulunuyor.
  - Besmele atılıyor: Fâtiha 1 hiç bağlanmıyor. Diğer surelerde Tanzil'in 1. ayete eklediği besmele eşleştirmeden önce siliniyor.
  - Hadisin aynı bölgesi daha uzun bir kesitle başka ayete bağlanmışsa kısa eşleşme atılıyor. Eşit uzunlukta eşleşmeler kalıyor ve `esdeger` sütununa sayıları yazılıyor.
- **guc:**
  - `tam`: ayetin tamamı geçiyor (≥6 kelime).
  - `kismi`: ≥6 kelimelik kesit.
  - `kisa`: 4–5 kelimelik ayetin tamamı geçiyor.
  - `kisa_kesit`: 4–5 kelimelik kısmi kesit. Yalnızca alıntı işareti varsa tutuluyor. Şu durumlarda atılıyor: 2'den fazla ayete eşit uyuyorsa, besmeleden ibaretse, ya da en özgül 4'lüsü 300'den fazla hadiste geçiyorsa.
- **isaret (alıntı işareti):**
  - Kesitten önceki 8 kelimede قرأ/تلا/قال الله/تعالى/أنزل/نزلت/قوله/القرآن/سورة, `{` ya da OpenITI `@QB@` varsa;
  - ya da kesitten sonraki 3 kelimede الآية varsa.
- **guven (`guven_ata`):**
  - `yuksek`: bab bağı; ayetin tamamı; işaretli kısmi kesit.
  - `orta`: işaretsiz ama ≥8 kelimelik kısmi kesit; işaretli kısa ayet ya da işaretli kısa kesit.
  - `dusuk`: geri kalanlar. Ayrıca işaretsiz olup aynı kesiti 20'den fazla hadiste paylaşan ve ayetin bağlarının %10'undan azının işaretli olduğu kalıplar da buraya iniyor. Örnekler: 64:1 sonundaki tehlîl, 65:2'deki "من كان يؤمن بالله واليوم الآخر".

### Sonuç

| Tür | Güven | Bağ | Hadis |
| --- | --- | ---: | ---: |
| iktibas | yüksek | 7.686 | 6.112 |
| iktibas | orta | 5.363 | 4.245 |
| iktibas | düşük | 2.952 | 2.305 |
| bab | yüksek | 1.072 | 1.040 |
| sure_adi | — | 1.159 | 1.101 |

Orta ve yüksek güvende, sure adı bağları hariç: 10.235 hadis ve 1.950 farklı ayet.

### Araçlar

- `ayah_hadiths(sure, ayet=None, min_guven='orta', kitap=None, limit=20)`:
  - Sıralama: önce güven, sonra Kütüb-i Sitte önceliği, sonra kesit uzunluğu.
  - Güven düzeyine göre hadis sayılarını da döndürüyor.
- `hadith_ayahs(hadith_id, min_guven='dusuk')`: Bağlı ayetleri metin ve mealiyle döndürüyor.
- `get_ayah`: Her ayette artık `hadis_bag_sayisi` alanı var (orta ve yüksek güvenli bağlar).
- Testler: `tests/test_ayet_hadis.py` (3 test). Toplam 272 passed.

### Bilinen sınırlar

- **Yalnızca lafzî eşleşme:**
  - 3 kelimeden kısa alıntılar yakalanmıyor (ör. Ahmed 20301'deki "والزمهم كلمة التقوى").
  - Anlamca ayete atıf yapan ama lafzını anmayan rivayetler, ayrıca sebeb-i nüzûl rivayetlerinin bir kısmı bağlanmıyor.
- **Bab bilgisi eksik:** Kütüb-i Tis'a'da bab bilgisi olmadığı için Buhârî'nin Kitâbü't-Tefsîr bab başlıkları kullanılamadı. Bu kitapta bağlar yalnızca metin içi alıntıdan geliyor.
- **Hadîs-i kudsî:** "يقول الله تعالى …" ile başlayan kudsî metinlerde, ayetle ortak bir kesit varsa alıntı işareti yanlışlıkla tetiklenebiliyor (ör. Buhârî 21 → 21:47, orta güven).
- **Sure adı:** Yalnızca Tanzil'deki Arapça adla eşleşiyor. "سورة تبارك" ve "سورة بني إسرائيل" gibi başka adlar yakalanmıyor.

## Tur 9 (2026-12-04): çok dilli mealler, varsayılan Elmalılı

Tanzil'den 19 meal indirildi (`data/raw/tanzil_quran/meal/`):
- Türkçe (9): Elmalılı (`tr.yazir`, varsayılan), Diyanet, Diyanet Vakfı, Gölpınarlı, Bulaç, Ateş, Öztürk, Yıldırım, Yüksel.
- Diğer diller (10): en.sahih, en.pickthall, de.bubenheim, fr.hamidullah, ru.kuliev, fa.fooladvand, ur.jalandhry, id.indonesian, bs.korkut, az.mammadaliyev.
- Lisans: Tanzil Terms of Use. Yalnızca ticari olmayan kullanım; üçten fazla meal kullanıldığında tanzil.net'e bağlantı verilmeli.

- **Şema** (`hadis_mcp/db.py`):
  - Yeni `meal_kaynak`, `meal`, `meal_fts` tabloları.
  - `ayet.meal` artık varsayılan meali tutuyor (Elmalılı).
  - `rebuild_ayet_fts` meal_fts'i de yeniden kuruyor.
- **`hadis_mcp/normalize.py`:** Yeni `normalize_meal()`.
  - Arap yazılı metinde (Farsça, Urduca): normalize(), ardından ی/ک/ہ/ے harflerini katlıyor ve noktalamayı siliyor.
  - Latin ve Kiril yazılı metinde: normalize_latin(), yani küçük harf, aksan ve Türkçe harf farkları katlanıyor.
- **`etl/quran_load.py`:**
  - `meal/*.txt` ve `meal/meal_listesi.tsv` dosyalarını okuyor.
  - `ayet_hadis` bağları ayete yabancı anahtarla bağlı. Bu yüzden önce siliniyor, yüklemeden sonra `build_links` ile otomatik yeniden kuruluyor.
  - Yükleme ~30 sn sürüyor.
- **Araçlar:**
  - `search_quran(sorgu, sure, meal, dil, limit)`:
    - Arapça sorgu ayet metninde aranıyor. Sonuç çıkmazsa Farsça ve Urduca meallerde aranıyor.
    - Diğer dillerdeki sorgular tüm meallerde aranıyor; meal ya da dil verilirse o meallerle sınırlanıyor.
    - Sonuçta `eslesen_meal` ve `eslesen_mealler` alanları var.
    - Ayet metni araması sonucunda `alan` = `ayet_metni`.
  - `get_ayah(..., meal=)`: meal_id, dil kodu, virgüllü liste ya da 'hepsi' alıyor ve `mealler` listesini döndürüyor.
  - Yeni `list_meals`.
- **Testler:** 273 passed.

### Elmalılı tam tefsiri (*Hak Dini Kur'an Dili*): henüz yüklenmedi

- **archive.org kopyaları:** Üçüncü kişilerin yüklemesi. Biri 260'tan fazla telifli tefsirden oluşan bir arşiv. Kullanılmadı.
- **Aday kaynak:** Türkiye Yazma Eserler Kurumu e-kitabı (2021, tenkitli neşir, A. C. Köksal – M. Kaya Özgün, 4 cilt, ISBN 978-975-17-4868-3; ekitap.yek.gov.tr).
  - Ücretsiz dağıtılıyor.
  - Orijinal metin kamu malı (müellif 1942'de vefat etti), ama neşrin lisansı belirsiz. Kullanılırsa kaydı "belirsiz — yalnızca yerel kullanım" olarak yapılmalı.
  - ekitap.yek.gov.tr'nin TLS sertifika zinciri eksik; curl doğrulayamıyor.
  - Bekleyen karar: kullanıcı onayı.

## Tur 10 (2026-12-04): Elmalılı Hamdi Yazır, Hak Dini Kur'an Dili (tam tefsir)

Kaynak: Türkiye Yazma Eserler Kurumu'nun tenkitli neşri (`data/raw/yek_elmalili/`, 6 cilt PDF; kaynak_id `yek_elmalili`).
- Lisans: belirsiz — yalnızca yerel kullanım. Kullanıcı bu kaynağı bu notla onayladı.
- archive.org kopyaları üçüncü kişi yüklemesi olduğu için kullanılmadı.

### Ayrıştırma (`etl/elmalili_load.py`, PyMuPDF)

Ayrım yazı tipi ve puntoya göre yapılıyor:
- 12 pt gövde metni tutuluyor; italik meal ayrı alana alınıyor.
- Kalın "Meâl-i Şerîfi" başlığı ayet grubu açıyor.
- Sure başlığı: kalın 13 pt "X SÛRESİ", ya da önünde orijinal sayfa işareti olan biçim (Bakara "[146] EL-BAKARA SÛRESİ").
- Atılanlar: dipnotlar (8 pt), dipnot işaretleri (6 pt), sayfa başlığı ve numarası (9 pt), 13 pt ve üstü Arapça ayet blokları.
- Neşrin sembol yazı tipindeki ayırıcı → "—".
- Bozuk kodlu Arapça (çoğu TraditionalNaskh; gövdenin ~%2,4'ü) → "[Arapça ibare]".

Ayet aralıkları:
- Grubun ilk ayeti mealdeki ilk (n).
- Son ayeti, aynı suredeki bir sonraki grubun ilkinden bir eksik ya da surenin son ayeti.
- Sure girişi `ayet_bas = ayet_son = 0` olarak saklanıyor.

Sonuç:
- 114/114 sure başlığı, 840 ayet grubu ve 114 sure girişi bulundu.
- **6.236/6.236 ayet kapsanıyor.** Grup birleştirme yok.
- Fâtiha, A'râf ve Mü'min'de ilk grup 2. ayetten başlıyordu; 1'e genişletildi.
- Toplam 9,26 milyon karakter. Grup başına medyan ~5.500 karakter; en uzunu Fâtiha (~183 bin).

Doğrulama: Her grubun meali Tanzil `tr.yazir` ile karşılaştırıldı (token_set_ratio).
- Medyan 72.
- 60'ın altındaki 41 grup elle incelendi; hepsi doğru ayetler.
- Skorun düşük olmasının nedeni Tanzil'deki Elmalılı mealinin sadeleştirilmiş olması.

### Şema, araçlar, testler

- **Şema:** `tefsir_kaynak`, `tefsir` ve `tefsir_fts` (trigram, metin_norm) tabloları.
- **Araçlar** (`hadis_mcp/tools/tefsir.py`):
  - `get_tafsir(sure, ayet=None, baslangic, uzunluk)`: Ayeti içeren grubun meali ve metni, sayfalı (en fazla 30 bin karakter). Ayrıca önceki/sonraki grup, cilt, sayfa ve ilk basım sayfası (metindeki [n] işaretlerinden).
  - `search_tafsir(sorgu, sure=None, limit)`: Eşleşen grup ve eşleşmenin bulunduğu paragraftan alıntı.
  - `get_ayah`: Her ayette `tefsir` alanı (grup ve karakter sayısı).
- **`normalize_meal`:** Karışık yazılı metinde (Türkçe ve Arapça alıntı) önce Arapça, sonra Latin katlaması uyguluyor. Mealler bununla yeniden indekslendi.
- **`etl/quran_load.py`:** Sure no ve ayet id sabit olduğu için yeniden yazma sırasında FK denetimi kapatılıyor; sonunda `foreign_key_check` yapılıyor. Tefsir kayıtları korunuyor.
- **Yeni bağımlılık:** `pymupdf` (`requirements-entegrasyon.txt`).
- **Kurulum** (sırayla):

  ```
  .venv/bin/python -m etl.quran_load data/processed/hadis.db
  .venv/bin/python -m etl.elmalili_load data/processed/hadis.db
  ```

  Süre: ~30 sn + ~20 sn.
- **Testler:** `tests/test_tefsir.py` (5 test). Toplam 278 passed.

### Bilinen sınırlar

- Dipnotlar alınmadı. Bunlara nüsha farkları ve neşrin kaynak gösterdiği notlar dahil.
- Bozuk kodlu Arapça alıntılar okunamıyor ("[Arapça ibare]", 4.805 yer).
- Gruplar Elmalılı'nın kendi gruplamasına göre ve bazıları çok geniş (ör. A'râf 189-206, Âl-i İmrân 164-180). Bir ayetin tefsiri, grubun tamamı içinde aranmalı.
