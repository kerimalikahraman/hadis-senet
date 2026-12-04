"""SQLite bağlantısı ve şema. ORTAK SÖZLEŞME — değiştirmek için AGENTS.md'deki kurala uy.

Şema plan dokümanındaki "Veri modeli" tablosunu birebir izler.
Veri tabanı yolu HADIS_DB ortam değişkeninden okunur; yoksa data/processed/hadis.db.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "processed" / "hadis.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS hadith (
    id          INTEGER PRIMARY KEY,
    kitap       TEXT NOT NULL,          -- 'bukhari' | 'muslim' | ... (tam liste: etl/hadith_load.BOOK_FILES)
    bab         TEXT,
    no          TEXT NOT NULL,          -- kaynaktaki hadis numarası
    isnad_ham   TEXT,                   -- orijinal (harekeli) isnad
    metin_ham   TEXT,                   -- orijinal (harekeli) metin (matn)
    metin_norm  TEXT,                   -- normalize.normalize(metin_ham)
    isnad_norm  TEXT,                   -- normalize.normalize(isnad_ham)
    tam_ham     TEXT,                   -- kaynaktaki bölünmemiş tam metin
    kaynak      TEXT NOT NULL,          -- SOURCES.md'deki kaynak kimliği
    UNIQUE (kitap, no)
);

CREATE VIRTUAL TABLE IF NOT EXISTS hadith_fts USING fts5(
    metin_norm, isnad_norm, content='hadith', content_rowid='id', tokenize='trigram'
);

CREATE TABLE IF NOT EXISTS narrator (
    ravi_id   INTEGER PRIMARY KEY,
    tam_ad    TEXT NOT NULL,
    kunye     TEXT,
    nisbe     TEXT,
    lakap     TEXT,
    dogum     INTEGER,                  -- hicri yıl, bilinmiyorsa NULL
    vefat     INTEGER,                  -- hicri yıl, bilinmiyorsa NULL
    tabaka    INTEGER,                  -- Takrîb tabakası (1..12)
    sehir     TEXT,
    kaynak    TEXT NOT NULL,
    dis_kimlik TEXT                     -- ör. kaggle/muslimscholars id, takrib madde no (JSON)
);

CREATE TABLE IF NOT EXISTS narrator_alias (
    ravi_id      INTEGER NOT NULL REFERENCES narrator(ravi_id),
    ad_varyanti  TEXT NOT NULL,         -- orijinal yazım
    ad_norm      TEXT NOT NULL,         -- normalize.normalize_name(ad_varyanti)
    kaynak       TEXT NOT NULL,
    PRIMARY KEY (ravi_id, ad_norm)
);
CREATE INDEX IF NOT EXISTS ix_alias_norm ON narrator_alias(ad_norm);

CREATE TABLE IF NOT EXISTS grading (
    ravi_id      INTEGER NOT NULL REFERENCES narrator(ravi_id),
    munekkid     TEXT NOT NULL,         -- ör. 'ابن حجر'
    lafz         TEXT NOT NULL,         -- orijinal cerh-ta'dîl lafzı
    derece_kodu  INTEGER,               -- 1 = sahabe … 12 = kezzâb/vaddâ'
    kaynak       TEXT NOT NULL,         -- ör. 'takrib'
    cilt         TEXT,
    sayfa        TEXT
);
CREATE INDEX IF NOT EXISTS ix_grading_ravi ON grading(ravi_id);

CREATE TABLE IF NOT EXISTS teacher_student (
    hoca_id    INTEGER NOT NULL REFERENCES narrator(ravi_id),
    talebe_id  INTEGER NOT NULL REFERENCES narrator(ravi_id),
    kaynak     TEXT NOT NULL,
    PRIMARY KEY (hoca_id, talebe_id, kaynak)
);
CREATE INDEX IF NOT EXISTS ix_ts_talebe ON teacher_student(talebe_id);

-- Bir rivayetin tüm zincirleri. zincir_no 0 = ana isnad (hadith.isnad_ham).
-- tur: 'ana' | 'tahvil' (ح ile ayrılan ek zincir) | 'mutabaat' (metin sonundaki و حدثنا ... بمثله).
CREATE TABLE IF NOT EXISTS hadith_zincir (
    hadith_id   INTEGER NOT NULL REFERENCES hadith(id),
    zincir_no   INTEGER NOT NULL,
    tur         TEXT NOT NULL,
    isnad_ham   TEXT,                   -- bu zincirin ham metni (tahvîlde birleşme sonrası ortak kısım dâhil)
    not_ham     TEXT,                   -- mütâbaatta 'بمثله' / 'بنحوه' / lafız farkı notu
    kaynak      TEXT NOT NULL,
    PRIMARY KEY (hadith_id, zincir_no)
);

CREATE TABLE IF NOT EXISTS isnad_link (
    hadith_id    INTEGER NOT NULL REFERENCES hadith(id),
    zincir_no    INTEGER NOT NULL DEFAULT 0,  -- hadith_zincir.zincir_no; 0 = ana isnad
    sira         INTEGER NOT NULL,      -- 0 = musannifin hocası (en alttaki), artarak sahabeye
    ham_ad       TEXT NOT NULL,         -- isnaddaki ham isim
    ravi_id      INTEGER REFERENCES narrator(ravi_id),  -- çözülemediyse NULL
    sigha        TEXT,                  -- حدثنا / أخبرنا / عن / ...
    guven_skoru  REAL,                  -- 0..1
    PRIMARY KEY (hadith_id, zincir_no, sira)
);
CREATE INDEX IF NOT EXISTS ix_link_ravi ON isnad_link(ravi_id);

-- Kur'ân-ı Kerîm (Tur 7, kaynak: tanzil_quran). Sure/ayet numaraları Kûfe sayımı (Tanzil).
CREATE TABLE IF NOT EXISTS sure (
    no            INTEGER PRIMARY KEY,  -- 1..114
    ad_ar         TEXT NOT NULL,
    ad_latin      TEXT,                 -- Tanzil transliterasyonu (tname)
    ad_en         TEXT,
    ayet_sayisi   INTEGER NOT NULL,
    nuzul         TEXT,                 -- kaynaktaki değer: 'Meccan' | 'Medinan'
    nuzul_sirasi  INTEGER,
    kaynak        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ayet (
    id          INTEGER PRIMARY KEY,    -- mushaf sırası 1..6236
    sure        INTEGER NOT NULL REFERENCES sure(no),
    ayet        INTEGER NOT NULL,
    metin_ham   TEXT NOT NULL,          -- Osmânî hat, harekeli (Tanzil uthmani)
    metin_sade  TEXT NOT NULL,          -- harekesiz imlâ-i kıyâsî (Tanzil simple-clean)
    metin_norm  TEXT NOT NULL,          -- normalize.normalize(metin_sade)
    meal        TEXT,                   -- varsayılan meal (Tur 9'dan beri Elmalılı; tüm mealler: meal tablosu)
    meal_norm   TEXT,                   -- normalize.normalize_meal(meal)
    meal_kaynak TEXT,                   -- ör. 'tanzil:tr.yazir'
    cuz         INTEGER,
    sayfa       INTEGER,                -- Medine mushafı sayfası (Tanzil)
    secde       TEXT,                   -- secde ayetiyse kaynaktaki tür, değilse NULL
    kaynak      TEXT NOT NULL,
    UNIQUE (sure, ayet)
);

CREATE VIRTUAL TABLE IF NOT EXISTS ayet_fts USING fts5(
    metin_norm, meal_norm, content='ayet', content_rowid='id', tokenize='trigram'
);

-- Tur 9: çok dilli mealler (Tanzil). meal_id = Tanzil çeviri kimliği (ör. 'tr.yazir', 'en.sahih').
CREATE TABLE IF NOT EXISTS meal_kaynak (
    meal_id     TEXT PRIMARY KEY,
    dil         TEXT NOT NULL,          -- ISO 639-1 (Tanzil önekinden)
    dil_adi     TEXT,
    ad          TEXT,
    mutercim    TEXT,
    varsayilan  INTEGER NOT NULL DEFAULT 0,
    kaynak      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meal (
    id          INTEGER PRIMARY KEY,
    ayet_id     INTEGER NOT NULL REFERENCES ayet(id),
    meal_id     TEXT NOT NULL REFERENCES meal_kaynak(meal_id),
    metin       TEXT NOT NULL,
    metin_norm  TEXT NOT NULL,          -- normalize.normalize_meal(metin)
    UNIQUE (ayet_id, meal_id)
);
CREATE INDEX IF NOT EXISTS ix_meal_meal ON meal(meal_id);

CREATE VIRTUAL TABLE IF NOT EXISTS meal_fts USING fts5(
    metin_norm, content='meal', content_rowid='id', tokenize='trigram'
);

-- Tur 10: tefsirler. Bir kayıt bir ayet grubunun tefsiri (ayet_bas..ayet_son); ayet_bas = 0: sure girişi.
CREATE TABLE IF NOT EXISTS tefsir_kaynak (
    tefsir_id   TEXT PRIMARY KEY,       -- ör. 'elmalili'
    ad          TEXT NOT NULL,
    muellif     TEXT,
    nesir       TEXT,                   -- kullanılan baskı/neşir
    dil         TEXT,
    kaynak      TEXT NOT NULL,          -- SOURCES.md kaynak_id
    lisans      TEXT
);

CREATE TABLE IF NOT EXISTS tefsir (
    id             INTEGER PRIMARY KEY,
    tefsir_id      TEXT NOT NULL REFERENCES tefsir_kaynak(tefsir_id),
    sure           INTEGER NOT NULL REFERENCES sure(no),
    ayet_bas       INTEGER NOT NULL,
    ayet_son       INTEGER NOT NULL,
    meal           TEXT,                -- müfessirin bu gruba verdiği meal
    metin          TEXT NOT NULL,       -- tefsir metni (dipnotsuz; orijinal sayfa işaretleri [n] korunur)
    metin_norm     TEXT NOT NULL,       -- normalize.normalize_meal(metin)
    cilt           INTEGER,
    sayfa_bas      INTEGER,             -- kullanılan neşrin PDF sayfası
    sayfa_son      INTEGER,
    orijinal_sayfa TEXT                 -- ilk basımın sayfa aralığı (metindeki [n] işaretlerinden)
);
CREATE INDEX IF NOT EXISTS ix_tefsir_ayet ON tefsir(tefsir_id, sure, ayet_bas, ayet_son);

CREATE VIRTUAL TABLE IF NOT EXISTS tefsir_fts USING fts5(
    metin_norm, content='tefsir', content_rowid='id', tokenize='trigram'
);

-- Tur 8: ayet–hadis bağları (etl/ayet_hadis_link.py; otomatik metin eşleşmesi, tefsir hükmü değildir).
CREATE TABLE IF NOT EXISTS ayet_hadis (
    hadith_id   INTEGER NOT NULL REFERENCES hadith(id),
    sure        INTEGER NOT NULL REFERENCES sure(no),
    ayet        INTEGER NOT NULL,       -- 0 = sure geneli (tur 'sure_adi')
    ayet_id     INTEGER REFERENCES ayet(id),
    tur         TEXT NOT NULL,          -- 'iktibas' | 'bab' | 'sure_adi'
    guc         TEXT,                   -- 'tam' | 'kismi' | 'kisa' (sure_adi: NULL)
    kesit       INTEGER,                -- eşleşen kesintisiz kelime sayısı
    ayet_kelime INTEGER,                -- ayetin kelime sayısı (besmelesiz)
    esdeger     INTEGER,                -- aynı hadis bölgesine eşit uzunlukta bağlanan ayet sayısı
    isaret      INTEGER,                -- 1: kesit yanında alıntı işareti var (قرأ / قال الله / تعالى / الآية ...)
    guven       TEXT NOT NULL,          -- 'yuksek' | 'orta' | 'dusuk' (kural: etl/ayet_hadis_link.guven_ata)
    kaynak      TEXT NOT NULL,
    PRIMARY KEY (hadith_id, sure, ayet, tur)
);
CREATE INDEX IF NOT EXISTS ix_ayet_hadis_ayet ON ayet_hadis(sure, ayet);
CREATE INDEX IF NOT EXISTS ix_ayet_hadis_hadis ON ayet_hadis(hadith_id);
"""


def db_path() -> Path:
    return Path(os.environ.get("HADIS_DB", DEFAULT_DB))


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def rebuild_fts(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO hadith_fts(hadith_fts) VALUES('rebuild')")
    conn.commit()


def rebuild_ayet_fts(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO ayet_fts(ayet_fts) VALUES('rebuild')")
    conn.execute("INSERT INTO meal_fts(meal_fts) VALUES('rebuild')")
    conn.commit()
