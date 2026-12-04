# Kaynaklar

Her ham veri `data/raw/<kaynak_id>/` altına indirilir. Her kayıt: kaynak_id, URL, indirme tarihi, sürüm/commit, lisans durumu, kapsam notu.

| kaynak_id | Ad | URL | İndirme tarihi | Sürüm/commit | Lisans | Not |
| --- | --- | --- | --- | --- | --- | --- |

| open_hadith | Open Hadith Data (Kütüb-i Sitte) | https://github.com/mhashim6/Open-Hadith-Data | 2026-12-03 | 1515f6cba21efed20d8916bf55acef1dffa0d2d5 | ODbL 1.0 / DbCL 1.0 | Kütüb-i Sitte CSV (harekeli+harekesiz); 4 Sünen 2026-12-04 eklendi |

| hadith_narrators | Hadith Narrators (muslimscholars.info / Kaggle aynası) | https://github.com/Gassandrid/Isnad-Network-Analysis/blob/c9e73a89552b768ed92fb0ba1caf3d2822a05e02/all_rawis.csv | 2026-12-03 | c9e73a89 | CC0 (Kaggle); kaynak site muslimscholars.info koşulları belirsiz | 24.326 ravi, hoca/talebe, tarih, rumuz |
| openiti_takrib | Takrîbü't-Tehzîb (İbn Hacer, OpenITI JK000121) | https://github.com/OpenITI/0875AH/blob/ac6118d964fa8b47565fb444e7471967b213dede/data/0852IbnHajarCasqalani/0852IbnHajarCasqalani.TaqribTahdhib/0852IbnHajarCasqalani.TaqribTahdhib.JK000121-ara1.completed | 2026-12-03 | ac6118d9 | CC BY-NC-SA 4.0 (OpenITI) | Muhammed Avvâme baskısı, mARkdown + sayfa no |
| openiti_takrib_alt | Takrîb ek nüshaları (ShamAY, Shamela, Shia) — yalnızca karşılaştırma | https://github.com/OpenITI/0875AH | 2026-12-04 | ac6118d9 | CC BY-NC-SA 4.0 (OpenITI) | DB'ye yüklenmez; etl/takrib_nusha_kontrol.py |
| openiti_hadis | Kütüb-i Tis'a dışı 15 hadis kitabı (OpenITI) | https://github.com/OpenITI (bkz. data/raw/openiti_hadis/commits.txt) | 2026-12-04 | commits.txt | CC BY-NC-SA 4.0 (OpenITI) | Tayâlisî, Abdürrezzâk, Humeydî, İbn Ebî Şeybe, Bezzâr, Nesâî Kübrâ, Ebû Ya'lâ, İbn Huzeyme, İbn Hibbân (İhsân), Taberânî (3), Dârekutnî, Hâkim, Beyhakî; harekesiz |
| openiti_ricel | Ricâl/şerh: Tehzîbü'l-Kemâl, Mîzân, el-Cerh ve't-Ta'dîl, Dârekutnî İlel, Fethu'l-Bârî (OpenITI) | https://github.com/OpenITI (bkz. data/raw/openiti_ricel/commits.txt) | 2026-12-04 | commits.txt | CC BY-NC-SA 4.0 (OpenITI) | Yalnızca ham metin; Faz 3/4 RAG için, DB'ye yüklenmez |
| tanzil_quran | Kur'ân-ı Kerîm: Osmânî hat + sade metin, Diyanet meali, sure/cüz/sayfa/secde metadatası (Tanzil) | https://tanzil.net/download/ | 2026-12-04 | Uthmani/Simple-Clean 1.1; tr.diyanet 2011-12-27 | Metin CC BY 3.0 (değiştirmeden, atıfla); meal belirsiz — yalnızca yerel kullanım | 114 sure, 6.236 ayet; ayet/sure/ayet_fts tabloları |
| tanzil_quran (Tur 9 ek) | Kur'an mealleri: 9 Türkçe (Elmalılı varsayılan) + en(2), de, fr, ru, fa, ur, id, bs, az (Tanzil) | https://tanzil.net/trans/ | 2026-12-04 | her dosyada Last Update | Yalnızca ticari olmayan kullanım (Tanzil Terms of Use); >3 çeviride tanzil.net'e bağlantı zorunlu; haklar mütercim/yayıncıda | 19 meal × 6.236 ayet; meal / meal_kaynak / meal_fts tabloları |
| yek_elmalili | Elmalılı Hamdi Yazır, Hak Dini Kur'an Dili — tam tefsir (Türkiye Yazma Eserler Kurumu tenkitli neşri, 6 cilt PDF) | https://ekitap.yek.gov.tr/urun/hak-dini-kur-an-dili--cilt-1-4-_743.aspx | 2026-12-04 | 2021-2023 neşri; sha256 SOURCE.txt'de | belirsiz — yalnızca yerel kullanım (müellif ö. 1942; neşrin koşulları belirtilmemiş) | 840 ayet grubu + 114 sure girişi, 9,26 milyon karakter; tefsir / tefsir_fts tabloları |
