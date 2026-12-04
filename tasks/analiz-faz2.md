Sen "analiz-faz2" agentısın. Önce `AGENTS.md` ve `PLAN.md`'yi (özellikle "MCP araçları" Faz 2 satırları ve "Riskler") oku; kurallara ve dosya sahipliğine uy.

Gerçek veri henüz yüklenmedi; geliştirme ve testleri `tests/fixtures.py`'deki `build_fixture_db()` ile yap (2. kayıt kasıtlı kopuk zincir: Süfyân b. Uyeyne → Ömer b. el-Hattâb).

araclar-faz1 agentı `parse_isnad`, `resolve_narrator`, `get_narrator`'ı paralel yazıyor. Onları yalnızca AGENTS.md'deki imzalar üzerinden kullan; modül henüz yoksa ya da eksikse `isnad_link` tablosundan çalışan yolu birincil yap, ham-metin yolunu modül varsa çalışan opsiyonel yol yap ve testlerini `pytest.importorskip` ile koşullu bırak.

Görev — Faz 2 analiz araçları:
1. `hadis_mcp/tools/check_ittisal.py`: `check_ittisal(ravi_a, ravi_b, conn=None)` — a talebe, b hoca (isnad sırasına göre; açıkça belgele). Sonuç: "uygun" / "şüpheli" / "kopuk" + gerekçe listesi + kaynak. Kanıtlar: teacher_student kaydı (her iki yönde de bak), vefat yılı farkı (talebenin hocadan rivayet edebilmesi için makul yaş; doğum yılı yoksa vefat ve tabaka farkından tahmin et ve tahmin olduğunu belirt), tabaka farkı, şehir bilgisi. Eşikleri modül başında adlandırılmış sabitler olarak tanımla ve gerekçede hangi kuralın tetiklendiğini yaz. Veri eksikse "şüpheli — veri yok" de, "uygun" deme.
2. `hadis_mcp/tools/analyze_isnad.py`: `analyze_isnad(hadith_id=None, isnad=None, conn=None)` — zincir + her halkanın ravi bilgisi, Takrîb derecesi (orijinal lafız + kod), halkalar arası ittisal sonucu, en zayıf halka (en yüksek derece_kodu; belirsiz eşleme varsa ayrıca işaretle), çözülemeyen halkalar. Hüküm (sahih/zayıf) döndürme; bunun yerine `"not": "Bu bir hüküm değildir; kanıt özetidir."` alanı.
3. `hadis_mcp/graph.py` + `hadis_mcp/tools/build_tarik_tree.py`: `build_tarik_tree(hadith_id, conn=None)` — aynı metnin diğer rivayetlerini bul (metin_norm benzerliği; FTS5 trigram + rapidfuzz eşik), onların `isnad_link` zincirlerini NetworkX DiGraph'ta birleştir (düğüm = ravi_id, kenar = rivayet ilişkisi), medâr adaylarını hesapla (birden çok tarikin birleştiği en yakın ortak ravi; gerekçeyle), Mermaid ve Graphviz DOT çıktısı üret. Fikstüre test için gereken ek sentetik kayıtları kendi test dosyanda geçici DB'ye ekle; `tests/fixtures.py`'yi değiştirme.
4. Her araç için `register(mcp)`.
5. `tests/test_tools_faz2.py`: fikstürde 1. zincir tüm halkalarda "uygun", 2. zincirde Süfyân→Ömer "kopuk" olmalı; medâr testi; Mermaid çıktısının geçerli sözdizimi.

Bitince pytest çalıştır ve `NOTES-analiz-faz2.md`'yi doldur.
