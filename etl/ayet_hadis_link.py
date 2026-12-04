"""Tur 8: ayet–hadis bağlantıları (otomatik, metin eşleşmesine dayalı).

Bağ türleri (ayet_hadis.tur):
  iktibas   Hadis metninde (metin_norm) ayet metninden kesintisiz bir kesit geçiyor.
  bab       Hadisin bab başlığında ayet metni geçiyor ("باب قوله ..."): musannif rivayeti o ayetin altına koymuş.
  sure_adi  Hadis bir sureyi adıyla anıyor ("سورة الكهف"); ayet = 0.

İktibas/bab eşik kuralları (kelime = normalize_name sonrası boşlukla ayrılan birim):
  - En az 6 kelimelik kesintisiz ortak kesit                    -> guc 'tam' (ayetin tamamı) / 'kismi'
  - Ayetin tamamı 4-5 kelime ve tamamı geçiyor                   -> guc 'kisa' (dua kalıbı olabilir)
  - Besmele eşleşmesi sayılmaz: Fâtiha 1 hiç bağlanmaz; diğer surelerin 1. ayetinin başındaki
    besmele (Tanzil biçimi) eşleştirmeden önce atılır.
  - Hadisin aynı bölgesi daha uzun kesitle başka ayete bağlanmışsa kısa olan atılır;
    eşit uzunlukta birden çok ayet (tekrarlanan ayetler) kalır, 'esdeger' sayısı yazılır.
Bu bağlar kanıttır, tefsir hükmü değildir.

Çalıştırma:
  .venv/bin/python -m etl.ayet_hadis_link data/processed/hadis.db
"""
from __future__ import annotations

import argparse
import collections
import re
import time
from pathlib import Path

from hadis_mcp import db
from hadis_mcp.normalize import normalize_name

N = 4            # indeks n-gram uzunluğu
ASGARI_KISMI = 6  # kısmi iktibas için asgari kesit
ASGARI_KISA = 4   # tamamı geçen kısa ayet için asgari ayet uzunluğu
KISA_KESIT_AZAMI_DF = 300     # kısa kesitin en özgül 4'lüsü bundan çok hadiste geçiyorsa kalıp sayılır
KISA_KESIT_AZAMI_ESDEGER = 2  # işaretli 4-5 kelimelik kısmi kesit en çok bu kadar ayete eşit uyabilir
KAYNAK = "otomatik:ngram"
# Alıntı işareti: kesitten önceki 8 kelimede ya da sonraki 3 kelimede (normalize_name biçimi)
_ONCE = {
    "قرا", "فقرا", "وقرا", "يقرا", "قرات", "تلا", "فتلا", "وتلا", "يتلو", "تعالي", "وجل", "انزل", "فانزل",
    "وانزل", "نزلت", "فنزلت", "ونزلت", "قوله", "لقوله", "وقوله", "كتابه", "القران", "الايه", "سوره",
    "qx",  # kaynaktaki açılış parantezi { / ﴿ (Open Hadith Data ayetleri böyle işaretler)
    "QB",  # OpenITI Kur'an başlangıç etiketi @QB@
}
_ONCE_IKILI = {("قال", "الله"), ("يقول", "الله"), ("فقال", "الله"), ("قول", "الله")}
_SONRA = {"الايه", "الايات", "الايتين"}
BESMELE = normalize_name("بسم الله الرحمن الرحيم").split()



def ayet_kelimeleri(sure: int, ayet: int, metin_sade: str) -> list[str]:
    w = normalize_name(metin_sade).split()
    if ayet == 1 and sure != 1 and w[: len(BESMELE)] == BESMELE and len(w) > len(BESMELE):
        w = w[len(BESMELE):]
    return w


class AyetIndeksi:
    def __init__(self, ayetler: list[tuple[int, int, int, str]]):
        """ayetler: (ayet_id, sure, ayet, metin_sade)"""
        self.bilgi: dict[int, tuple[int, int]] = {}
        self.kelime: dict[int, list[str]] = {}
        self.idx: dict[tuple[str, ...], list[tuple[int, int]]] = collections.defaultdict(list)
        for aid, s, a, t in ayetler:
            if s == 1 and a == 1:
                continue  # besmele
            w = ayet_kelimeleri(s, a, t)
            self.bilgi[aid] = (s, a)
            self.kelime[aid] = w
            for p in range(len(w) - N + 1):
                self.idx[tuple(w[p:p + N])].append((aid, p))
        self.df: collections.Counter = collections.Counter()  # ayet 4'lülerinin hadis korpusundaki belge sıklığı

    def _kelimeler(self, metin: str) -> list[str]:
        return normalize_name(re.sub(r"[{﴿]", " qx ", metin)).split()

    def df_say(self, metinler) -> None:
        for metin in metinler:
            w = self._kelimeler(metin or "")
            self.df.update({g for p in range(len(w) - N + 1) if (g := tuple(w[p:p + N])) in self.idx})

    def eslestir(self, metin: str) -> list[dict]:
        """Metindeki ayet kesitleri: [{ayet_id, kesit, ayet_kelime, guc, bas, son, ayet_bas, esdeger, isaret}]"""
        w = self._kelimeler(metin)
        hits: dict[int, dict[int, list[int]]] = collections.defaultdict(lambda: collections.defaultdict(list))
        for p in range(len(w) - N + 1):
            for aid, ap in self.idx.get(tuple(w[p:p + N]), ()):
                hits[aid][p - ap].append(ap)
        adaylar = []
        for aid, diag in hits.items():
            L = len(self.kelime[aid])
            en_iyi = (0, 0, 0, 0)  # (kesit, hadis_bas, hadis_son, ayet_bas)
            for d, aps in diag.items():
                aps.sort()
                bas = aps[0]
                onceki = aps[0]
                for x in aps[1:] + [None]:
                    if x is not None and x == onceki + 1:
                        onceki = x
                        continue
                    kesit = onceki - bas + N
                    if kesit > en_iyi[0]:
                        en_iyi = (kesit, bas + d, bas + d + kesit, bas)
                    if x is not None:
                        bas = onceki = x
            kesit, hb, hs, ab = en_iyi
            if kesit >= L and L >= ASGARI_KISMI:
                guc = "tam"
            elif kesit >= ASGARI_KISMI:
                guc = "kismi"
            elif kesit >= L >= ASGARI_KISA:
                guc = "kisa"
            elif kesit >= N:
                guc = "kisa_kesit"  # 4-5 kelimelik kısmi kesit: yalnızca alıntı işaretiyle tutulur
            else:
                continue
            adaylar.append({"ayet_id": aid, "kesit": min(kesit, L), "ayet_kelime": L, "guc": guc, "bas": hb, "son": hs, "ayet_bas": ab})
        # daha uzun bir kesitin bölgesinde kalan kısa eşleşmeleri at
        sonuc = []
        for a in adaylar:
            golgede = any(
                b["kesit"] > a["kesit"] and b["bas"] <= a["bas"] and a["son"] <= b["son"]
                for b in adaylar if b is not a
            )
            if not golgede:
                sonuc.append(a)
        for a in sonuc:
            once = w[max(0, a["bas"] - 8):a["bas"]]
            a["isaret"] = int(
                any(t in _ONCE for t in once)
                or any((x, y) in _ONCE_IKILI for x, y in zip(once, once[1:]))
                or any(t in _SONRA for t in w[a["son"]:a["son"] + 3])
            )
        sonuc = [a for a in sonuc if a["guc"] != "kisa_kesit" or a["isaret"]]
        for a in sonuc:
            a["esdeger"] = sum(1 for b in sonuc if (b["bas"], b["son"], b["kesit"]) == (a["bas"], a["son"], a["kesit"]))
        # 4-5 kelimelik kesit: ikiden çok ayete eşit uyuyorsa ('يا أيها الذين آمنوا ...'), besmeleden ibaretse
        # ya da korpusta çok yaygınsa ('لا إله إلا الله') ayeti belirlemez
        def kisa_gecerli(a: dict) -> bool:
            if a["esdeger"] > KISA_KESIT_AZAMI_ESDEGER:
                return False
            ak = self.kelime[a["ayet_id"]][a["ayet_bas"]:a["ayet_bas"] + a["kesit"]]
            if all(t in BESMELE for t in ak):
                return False
            if self.df:
                ozgul = min(self.df[tuple(ak[i:i + N])] for i in range(len(ak) - N + 1))
                if ozgul > KISA_KESIT_AZAMI_DF:
                    return False
            return True

        return [a for a in sonuc if a["guc"] != "kisa_kesit" or kisa_gecerli(a)]


YAYGIN_KALIP = 20       # işaretsiz aynı ayet kesiti en az bu kadar hadiste geçiyorsa ...
YAYGIN_ISARET_ORANI = 0.1  # ... ve o ayetin bağlarının bu orandan azı işaretliyse: kalıp (dusuk)


def guven_ata(bag: list[dict]) -> None:
    """Her iktibas/bab bağına 'guven' yazar: yuksek | orta | dusuk.
    yuksek: bab bağı; ayetin tamamı (>=6 kelime); alıntı işaretli kısmi kesit.
    orta:   işaretsiz kısmi kesit >= 8 kelime; işaretli kısa (4-5 kelimelik) ayet ya da işaretli 4-5 kelimelik kesit.
    dusuk:  diğerleri; ayrıca korpusta çok tekrar eden, neredeyse hiç işaretsiz kesitler (zikir/kalıp ifade).
    """
    grup: collections.Counter = collections.Counter()
    ayet_top: collections.Counter = collections.Counter()
    ayet_isaret: collections.Counter = collections.Counter()
    for e in bag:
        if e["tur"] != "iktibas":
            continue
        ayet_top[e["ayet_id"]] += 1
        ayet_isaret[e["ayet_id"]] += e["isaret"]
        if not e["isaret"]:
            grup[(e["ayet_id"], e["ayet_bas"], e["kesit"])] += 1
    for e in bag:
        if e["tur"] == "sure_adi":
            continue
        if e["tur"] == "bab" or e["guc"] == "tam" or (e["guc"] == "kismi" and e["isaret"]):
            g = "yuksek"
        elif (e["guc"] == "kismi" and e["kesit"] >= 8) or (e["guc"] in ("kisa", "kisa_kesit") and e["isaret"]):
            g = "orta"
        else:
            g = "dusuk"
        if (
            e["tur"] == "iktibas" and not e["isaret"]
            and grup[(e["ayet_id"], e["ayet_bas"], e["kesit"])] >= YAYGIN_KALIP
            and ayet_isaret[e["ayet_id"]] < YAYGIN_ISARET_ORANI * ayet_top[e["ayet_id"]]
        ):
            g = "dusuk"
        e["guven"] = g


def sure_adi_desenleri(sureler: list[tuple[int, str]]) -> list[tuple[int, re.Pattern]]:
    out = []
    for no, ad in sureler:
        n = normalize_name(ad)
        out.append((no, re.compile(r"(?:^|\s)سوره\s+" + re.escape(n) + r"(?=\s|$)")))
    return out


def build_links(target_db: str | Path) -> dict:
    conn = db.connect(target_db)
    try:
        db.init_schema(conn)
        ayetler = conn.execute("SELECT id, sure, ayet, metin_sade FROM ayet").fetchall()
        if not ayetler:
            raise RuntimeError("ayet tablosu boş: önce etl.quran_load çalıştırın")
        ind = AyetIndeksi([tuple(r) for r in ayetler])
        desenler = sure_adi_desenleri([tuple(r) for r in conn.execute("SELECT no, ad_ar FROM sure")])
        conn.execute("DELETE FROM ayet_hadis")
        ind.df_say(r[0] for r in conn.execute("SELECT metin_norm FROM hadith"))
        bab_onbellek: dict[str, list[dict]] = {}
        bag: list[dict] = []
        t0 = time.time()
        for hid, metin_norm, bab in conn.execute("SELECT id, metin_norm, bab FROM hadith").fetchall():
            for e in ind.eslestir(metin_norm or ""):
                bag.append({**e, "hadith_id": hid, "tur": "iktibas"})
            if bab:
                if bab not in bab_onbellek:
                    bab_onbellek[bab] = ind.eslestir(bab)
                for e in bab_onbellek[bab]:
                    bag.append({**e, "hadith_id": hid, "tur": "bab"})
            mn = normalize_name(metin_norm or "")
            if "سوره" in mn:
                for no, pat in desenler:
                    if pat.search(mn):
                        bag.append({"hadith_id": hid, "tur": "sure_adi", "sure": no, "isaret": 1})
        guven_ata(bag)
        rows = []
        for e in bag:
            if e["tur"] == "sure_adi":
                rows.append((e["hadith_id"], e["sure"], 0, None, "sure_adi", None, None, None, None, 1, "yuksek", KAYNAK))
            else:
                s_, a_ = ind.bilgi[e["ayet_id"]]
                rows.append((e["hadith_id"], s_, a_, e["ayet_id"], e["tur"], e["guc"], e["kesit"], e["ayet_kelime"],
                             e["esdeger"], e["isaret"], e["guven"], KAYNAK))
        conn.executemany("INSERT OR IGNORE INTO ayet_hadis VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        conn.commit()
        stats = {
            r[0]: {"bag": r[1], "hadis": r[2], "ayet": r[3]}
            for r in conn.execute(
                "SELECT tur, COUNT(*), COUNT(DISTINCT hadith_id), COUNT(DISTINCT sure*1000+ayet) FROM ayet_hadis GROUP BY tur"
            )
        }
        stats["sure_sn"] = round(time.time() - t0, 1)
        return stats
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("target_db")
    args = ap.parse_args()
    print(build_links(args.target_db))


if __name__ == "__main__":
    main()
