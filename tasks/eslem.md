Sen "eslem" agentısın. Önce `AGENTS.md` (özellikle en alttaki "Tur 2" bölümü), `PLAN.md` ve `NOTES-entegrasyon.md`'yi oku. Kurallara ve dosya sahipliğine uy.

Sorun: `resolve_narrator` gerçek veride halkaların %75'ini `kesin=False` işaretliyor. Bazı eşlemeler de yanlış: Buhârî 1'in tarik ağacında "مالك" Mâlik b. Enes yerine Mâlik b. Ebî Âmir'e (dedesi) bağlanmış.

Uzman etiketi henüz yok. Bu yüzden bağımsız bir vekil ölçü kullanacaksın.

1. **Vekil ölçü** (`eval/proxy_metrics.py <db>`):
   - Takrîb rumuzları `narrator.dis_kimlik` JSON'undaki `rumuz` alanında. Buhârî isnadındaki ravi خ veya ع, Müslim isnadındaki م veya ع taşımalı. Şu rumuzları ayrıca raporla: خت (ta'lîk), مق (Müslim mukaddimesi), بخ (el-Edebü'l-Müfred).
   - Ölçümü `isnad_link`'ten değil, sabit tohumla seçilen 1.000 isnad üzerinde `parse_isnad` + `resolve_narrator`'ı yeniden çalıştırarak yap. Böylece kod değişikliğinin etkisi doğrudan görülür.
   - Raporlanacaklar:
     - rumuz tutarlılığı (kesin / belirsiz / tümü)
     - kesin oranı
     - çözülemeyen oranı
     - ardışık halkalarda `teacher_student` kaydı oranı
   - Sonuçları `eval/proxy_results.csv`'ye ekle.
   - Başlangıç değerleri (orkestratörün tam veri ölçümü): kesin eşlemede rumuz tutarlılığı Buhârî %99,0 / Müslim %98,5; belirsiz eşlemede %72,9 / %76,8; kesin oranı ~%25; ardışık çiftlerde hoca-talebe kaydı %51,6.
2. **ÖNEMLİ — sızıntı yasağı:** Rumuzu `resolve_narrator` içinde özellik olarak KULLANMA. Rumuz yalnızca ölçüm içindir; kullanırsan ölçü anlamsızlaşır. Bunu `NOTES-eslem.md`'de açıkça teyit et.
3. **`resolve_narrator` doğruluğunu artır.** Değişiklikleri vekil ölçüyle kanıtla. Olası yönler:
   - Kısa ve tek kelimelik isimler (مالك، سفيان، شعبة، الزهري، هشام، يحيى): komşu halkaların hoca-talebe ağı ile daha güçlü ayrım. Aday, komşunun bilinen hocası veya talebesi ise ağırlığı artır.
   - Nisbe/künye öncelikli tam isim eşleşmesi.
   - Aday havuzunda "meşhurluk" önceliği. Burada `teacher_student` derecesi veya `isnad_link`'teki sıklık kullanılabilir, ama `isnad_link` kullanıyorsan döngüselliği tartış.
   - Dede/torun karışmasını önleyen vefat ve tabaka kuralları.
   - `kesin` eşiğinin kalibrasyonu. Amaç: kesin işaretli eşlemelerde rumuz tutarlılığı ≥ %98 kalırken kesin oranını artırmak. Tutarlılığı düşürerek oranı şişirme.
4. **Kurallar:**
   - İmza ve çıktı alanları değişmez (`adaylar`, `kesin`, `kaynak`, `isim_skoru`, `baglam_uyumsuz`).
   - Plan kuralı geçerli: emin değilse tek sonuç uydurma.
   - Tek aday ve bağlam uyumsuzluğu davranışı (bkz. `tests/test_integration.py`) korunacak.
5. **Testler:** `tests/test_resolve_narrator.py`. Gerçek DB'ye dayanan testleri, DB yoksa `pytest.skip` ile atla. Tüm paket (`.venv/bin/python -m pytest -q`) geçmeli.
6. **`NOTES-eslem.md`:** değişikliklerden önce ve sonra vekil ölçü tablosu, her değişikliğin katkısı, kalan hata örnekleri (en az 15, ham ad → seçilen → olası doğru), bilinen sınırlamalar.

Not: `zincir` agentı paralel olarak `isnad_link_build.py`, `analyze_isnad.py` ve `build_tarik_tree.py` üzerinde çalışıyor. Onların dosyalarına dokunma.
