Sen "eval" agentısın. Önce `AGENTS.md` ve `PLAN.md`'yi (özellikle "Başarı ölçütleri" ve "Değerlendirme ve test") oku; kurallara ve dosya sahipliğine uy.

Altın setleri hadis uzmanı etiketleyecek; senin işin altyapıyı ve etiketleme sürecini hazır etmek. Etiket (doğru cevap) UYDURMA.

Görev:
1. `eval/SCHEMA.md` + JSON Schema dosyaları: altın set biçimleri (JSONL):
   - isnad seti (100 isnad): hadith_id, isnad_ham, beklenen halkalar [{sira, ham_ad, sigha, ravi_id, emin_mi}], etiketleyen, tarih, not.
   - ittisal seti (20 bilinen hadis): beklenen medâr ravi_id, beklenen kopukluklar.
   - RAG seti (30 soru; Faz 3 için, şimdilik yalnızca şema).
   - halüsinasyon seti (30 uçtan uca rapor).
2. `eval/sample_isnads.py <db>`: veri tabanından Buhârî+Müslim'den tabakalı rastgele 100 isnad seç (sabit tohum; kısa/uzun, tahvîlli, iki kitaptan dengeli) ve `eval/gold/isnad_gold_TASLAK.jsonl` üret. Halka alanlarını mevcut `parse_isnad`/`resolve_narrator` çıktısıyla ÖN-DOLDUR, ama her kayıtta `"durum": "etiketlenmedi"` olsun. DB veya araçlar yoksa düzgün hata ver; fikstürle çalışan bir test yaz.
3. `eval/ETIKETLEME.md`: hadis uzmanı için Türkçe etiketleme kılavuzu (halka sınırı nasıl belirlenir, sîga, tahvîl, mübhem ravi, emin değilse ne yapılır).
4. `eval/run_eval.py <db> <gold.jsonl>`: yalnızca `durum == "etiketlendi"` kayıtları kullanarak metrikler: halka sınırı doğruluğu (plan hedefi ≥ %95), ravi eşleme ilk-1 (≥ %85) ve ilk-3 (≥ %95). Sonuçları `eval/results.csv`'ye EKLE (tarih, faz, git commit varsa, metrik, değer, hedef, geçti_mi, n). Araçları AGENTS.md'deki imzalarla çağır.
5. `eval/hallucination_check.py`: girdi bir rapor (markdown) + araç çağrı kaydı (JSONL: araç adı, girdi, çıktı). Rapordaki her ravi adını ve her cerh-ta'dîl alıntısını çıkar (Arapça isim kalıpları + tırnaklı alıntılar), araç çıktılarındaki bir kayda bağlanabiliyor mu kontrol et (normalize ederek). Bağlanamayanları listele; oran hesapla (hedef %100 bağlı). Kayıt biçimini `eval/SCHEMA.md`'de tanımla.
6. `tests/test_eval.py`: metrik hesapları için sentetik etiketli örneklerle testler; halüsinasyon kontrolü için bir bağlı ve bir uydurma ravi içeren sentetik rapor.

Bitince pytest çalıştır ve `NOTES-eval.md`'yi doldur.
