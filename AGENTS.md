# AGENTS.md — Hadis Senet Analiz Sistemi: agent çalışma kuralları

Tam plan: `PLAN.md`. Bu tur yalnızca **MVP'yi (Faz 0, 1, 2)** kapsar. Faz 3 (RAG, PostgreSQL) ve Faz 4 planın geçiş koşullarına bağlıdır; bu turda dokunulmaz (`hadis_mcp/rag/` boş kalır).

## Ortam

- Proje kökü: bu dosyanın bulunduğu klasör. Her şey bunun içinde kalır; dışına yazma.
- Python: `.venv/bin/python` (3.14). Temel paketler kurulu: `mcp` 2.3 (FastMCP'nin yeni adı `MCPServer`, `from mcp.server.mcpserver import MCPServer`), `rapidfuzz`, `networkx`, `pytest`.
- Yeni paket gerekirse: `.venv/bin/pip install <paket>` ve paket adını `requirements-<agent-adı>.txt` dosyana yaz. `pyproject.toml`'u düzenleme.
- Testler: `.venv/bin/python -m pytest -q`.

## Değişmez ilkeler (plandan)

1. Ravi, tarih ve hüküm bilgisi **her zaman veri tabanından** gelir; koda veya çıktıya ezberden bilgi yazılmaz. Veri bulunamazsa "veri yok" denir.
2. Hiçbir araç "sahih/zayıf" hükmü döndürmez; yalnızca kanıt döndürür.
3. Her araç çıktısı `kaynak` alanı taşır (kitap/cilt/sayfa veya kaynak_id).
4. `resolve_narrator` emin değilse tek sonuç uydurmaz; aday listesi + skor + gerekçe döndürür.
5. Orijinal (harekeli) metin her zaman saklanır; arama/eşleme `hadis_mcp/normalize.py` ile yapılır. Kendi normalizasyonunu yazma.
6. İndirilen her kaynak için `data/raw/<kaynak_id>/SOURCE.txt` (URL, tarih, sürüm/commit, lisans) yaz ve `SOURCES.md` tablosuna tek satır **ekle** (`>>` ile; dosyanın geri kalanını yeniden yazma). Lisans belirsizse "belirsiz — yalnızca yerel kullanım" yaz.

## Ortak sözleşmeler (sahibi dışında değiştirme)

| Dosya | İçerik | Sahibi |
| --- | --- | --- |
| `hadis_mcp/db.py` | SQLite şeması, `connect()`, `init_schema()`, `rebuild_fts()`; FTS5 trigram | orkestratör |
| `hadis_mcp/normalize.py` | `normalize()`, `normalize_name()` | orkestratör |
| `hadis_mcp/server.py` | MCP giriş noktası; `hadis_mcp/tools/<ad>.py` içindeki `register(mcp)` çağrılır | orkestratör |
| `hadis_mcp/derece.py` | `DERECELER`, `lafz_to_kod()` — imza sabit | veri-ravi |
| `hadis_mcp/sigha.py` | `SIGHALAR` listesi (sîga → tür: سماع/عنعنة/…) | araclar-faz1 |
| `tests/fixtures.py` | `build_fixture_db(path)` — küçük test veri tabanı (kaynak veri DEĞİL) | orkestratör |

Sözleşmede eksik/hata görürsen düzeltme; `NOTES-<agent-adı>.md` dosyana yaz, orkestratör birleştirir.

Araç modülü kalıbı (her araç için):

```python
# hadis_mcp/tools/<ad>.py
def <ad>(..., conn=None) -> dict | list:   # saf Python fonksiyonu, testten doğrudan çağrılır
    ...
def register(mcp):                        # MCP kaydı
    mcp.tool(name="<ad>", description="...")(<ad>_tool)
```

- `conn=None` ise `hadis_mcp.db.connect()` kullanılır (HADIS_DB ortam değişkeni).
- Çıktılar JSON-serileştirilebilir dict/list.

Faz 2'nin Faz 1'den kullanacağı imzalar (araclar-faz1 bunlara uyar):

```python
parse_isnad(isnad: str) -> {"halkalar": [{"sira": int, "ham_ad": str, "sigha": str|None}], "kaynak": "kural_seti"}
#   sira 0 = musannifin hocası (isnadın başı), artarak sahabeye doğru
resolve_narrator(ham_ad: str, onceki: str|int|None = None, sonraki: str|int|None = None, conn=None)
  -> {"adaylar": [{"ravi_id": int, "tam_ad": str, "skor": float, "gerekce": str}], "kesin": bool, "kaynak": ...}
#   onceki/sonraki: komşu halkanın ham adı veya çözülmüş ravi_id'si
get_narrator(ravi_id: int, conn=None) -> {"ravi_id", "tam_ad", ..., "dereceler": [{"munekkid","lafz","derece_kodu","kaynak","cilt","sayfa"}], "kaynak"}
```

## Dosya sahipliği (çakışmayı önlemek için yalnızca kendi dosyalarını yaz)

| Agent | Yazabileceği yerler |
| --- | --- |
| veri-hadis | `etl/hadith_*.py`, `data/raw/open_hadith*/`, `tests/test_etl_hadith*.py`, `NOTES-veri-hadis.md`, `requirements-veri-hadis.txt` |
| veri-ravi | `etl/narrator_*.py`, `etl/takrib*.py`, `hadis_mcp/derece.py`, `data/raw/` altında ravi kaynakları, `data/processed/manual_review*.csv`, `tests/test_etl_narrator*.py`, `tests/test_derece*.py`, `NOTES-veri-ravi.md`, `requirements-veri-ravi.txt` |
| araclar-faz1 | `hadis_mcp/tools/{search_hadith,parse_isnad,resolve_narrator,get_narrator,resources}.py`, `hadis_mcp/sigha.py`, `tests/test_tools_faz1*.py`, `README.md`, `NOTES-araclar-faz1.md`, `requirements-araclar-faz1.txt` |
| analiz-faz2 | `hadis_mcp/tools/{check_ittisal,analyze_isnad,build_tarik_tree}.py`, `hadis_mcp/graph.py`, `tests/test_tools_faz2*.py`, `NOTES-analiz-faz2.md`, `requirements-analiz-faz2.txt` |
| eval | `eval/**`, `tests/test_eval*.py`, `NOTES-eval.md`, `requirements-eval.txt` |

Veri tabanı dosyaları: veri-hadis ve veri-ravi kendi çalışmalarında **ayrı** dosya kullanır (`data/processed/hadith_only.db`, `data/processed/narrators_only.db`). Ortak `hadis.db`'yi orkestratör birleştirir. Bu yüzden ETL betikleri hedef DB yolunu argüman olarak almalı.

## Yasaklar

- `git commit`, `git add`, `git reset`, `git checkout` yok (orkestratör yönetir).
- Proje kökü dışına yazma; sistem paketlerine dokunma; `sudo` yok.
- Başka agentın dosyasını düzenleme veya silme.
- Kimlik bilgisi isteyen bir kaynağa (Kaggle API anahtarı vb.) erişemiyorsan durma: alternatif açık kaynak bul ya da engeli `NOTES-<agent>.md`'ye yaz.

## İş bitince

`NOTES-<agent-adı>.md` içine: ne yapıldı, nasıl çalıştırılır (tam komut), test sonucu (pytest çıktısının son satırı), plan ölçütlerine göre ölçülen değerler, bilinen sorunlar/engeller, orkestratöre öneriler.

---

## Tur 2 (2026-12-03): entegrasyon sonrası iyileştirmeler

Önce `NOTES-entegrasyon.md`'yi oku. Birleşik veri tabanı `data/processed/hadis.db` **salt okunur**: ona yazma. Deneme gerekiyorsa kendi kopyanı `data/processed/<agent>_dev.db` adıyla oluştur.

Şema değişti (`hadis_mcp/db.py`): yeni `hadith_zincir` tablosu; `isnad_link`'e `zincir_no` eklendi (PK: hadith_id, zincir_no, sira). Mevcut `hadis.db` eski şemada; orkestratör yeniden kuracak.

Tur 2 dosya sahipliği (tur 1 tablosunun yerine geçer):

| Agent | Yazabileceği yerler |
| --- | --- |
| eslem | `hadis_mcp/tools/resolve_narrator.py`, `eval/proxy_metrics.py`, `eval/proxy_results.csv`, `tests/test_resolve_narrator*.py`, `tests/test_proxy_metrics*.py`, `NOTES-eslem.md`, `requirements-eslem.txt` |
| zincir | `etl/hadith_split.py`, `etl/hadith_load.py`, `etl/hadith_zincir*.py`, `etl/isnad_link_build.py`, `hadis_mcp/tools/{parse_isnad,analyze_isnad,build_tarik_tree}.py`, `hadis_mcp/graph.py`, `tests/test_zincir*.py`, mevcut `tests/test_tools_faz1.py`/`tests/test_tools_faz2.py`/`tests/test_etl_hadith.py` içindeki yalnızca şema değişikliğinin bozduğu testler, `NOTES-zincir.md`, `requirements-zincir.txt` |

`tests/fixtures.py`, `tests/test_integration.py`, `hadis_mcp/db.py`, `hadis_mcp/normalize.py`: orkestratörün. Bu testlerin hepsi geçmeye devam etmeli.

---

## Tur 3 (2026-12-03): Takrîb veri düzeltmesi + uzman etiketleme aracı

`data/processed/hadis.db` yine **salt okunur**. Deneme için kendi kopyanı `data/processed/<agent>_dev.db` adıyla oluştur. Bu turda `tur1`/`tur2` DB'lerine dokunma.

**ravi_id kararlılığı (iki agent için de bağlayıcı):** Uzman etiketleri ravi_id'ye dayanacak. ravi_id artık sıralı sayaçla değil, kalıcı `data/processed/ravi_id_map.csv` dosyasıyla atanır (`takrib_no`, `kaggle_id` → `ravi_id`). Mevcut kayıtlar şimdiki `hadis.db`'deki ravi_id'lerini korur; yeni raviler `max+1`'den numara alır. Birleşen ya da bölünen kayıtlar `manual_review` dosyasına gider; numara sessizce değiştirilmez.

Tur 3 dosya sahipliği:

| Agent | Yazabileceği yerler |
| --- | --- |
| takrib-duzelt | `etl/takrib*.py`, `etl/narrator_*.py`, `data/processed/ravi_id_map.csv`, `data/processed/manual_review*.csv`, `data/processed/takrib-duzelt_dev.db`, `tests/test_etl_narrator*.py`, `tests/test_takrib*.py`, `tests/test_ravi_id*.py`, `NOTES-takrib-duzelt.md`, `requirements-takrib-duzelt.txt` |
| etiket-araci | `eval/etiket_araci/**`, `tests/test_etiket_araci*.py`, `NOTES-etiket-araci.md`, `requirements-etiket-araci.txt` |

`eval/gold/*.jsonl`, `eval/SCHEMA.md` ve `eval/schemas/` eval agentınındır. etiket-araci bunları değiştirmez, okur ve yazdığı kayıtlar bu şemaya uyar. Şemaya alan eklemek gerekiyorsa önerisini NOTES'a yazar.
