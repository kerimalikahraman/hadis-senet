#!/usr/bin/env bash
# Ham kaynakları data/raw/<kaynak_id>/ altına indirir (sürümler SOURCES.md ve SOURCE.txt'dekilerle aynı).
#
# Kullanım:
#   etl/kaynak_indir.sh [hedef_klasör] [kaynak_id ...]
#     hedef_klasör  varsayılan: data/raw
#     kaynak_id     open_hadith openiti_hadis hadith_narrators openiti_takrib openiti_takrib_alt
#                   openiti_ricel tanzil_quran yek_elmalili   (verilmezse hepsi; openiti_ricel ve
#                   openiti_takrib_alt veri tabanına yüklenmez, yalnızca açıkça istenirse indirilir)
#
# Var olan dosyalar atlanır. Lisanslar kaynaktan kaynağa değişir: SOURCES.md'yi okuyun.
#
# Elmalılı (yek_elmalili): Türkiye Yazma Eserler Kurumu sitesinin TLS sertifika zinciri eksik olduğundan
# curl doğrulama hatası verebilir. Bu durumda PDF'leri tarayıcıyla indirip cilt1.pdf … cilt6.pdf adıyla
# kaydedin ya da YEK_INSECURE=1 ile sertifika doğrulamasını kapatın. Her iki durumda da sha256 denetlenir.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HEDEF="${1:-data/raw}"
shift || true
if [ "$#" -gt 0 ]; then
  KAYNAKLAR=("$@")
else
  KAYNAKLAR=(open_hadith openiti_hadis hadith_narrators openiti_takrib tanzil_quran yek_elmalili)
fi

indir() {  # indir <url> <dosya> [curl seçenekleri...]
  local url="$1" dosya="$2"; shift 2
  if [ -s "$dosya" ]; then echo "  var: $dosya"; return; fi
  mkdir -p "$(dirname "$dosya")"
  echo "  indiriliyor: $dosya"
  curl -fsSL --retry 3 "$@" -o "$dosya.part" "$url" || { rm -f "$dosya.part"; return 1; }
  mv "$dosya.part" "$dosya"
}

openiti_url() {  # openiti_url <commit> <dosya_adı>: OpenITI depo adı yazarın vefat yılından (25 yıllık dilim)
  local commit="$1" ad="$2"
  local yazar="${ad%%.*}" kitap
  kitap="$(echo "$ad" | cut -d. -f1-2)"
  local yil=$((10#${ad:0:4}))
  local depo; depo="$(printf "%04dAH" $(( (yil + 24) / 25 * 25 )))"
  echo "https://raw.githubusercontent.com/OpenITI/$depo/$commit/data/$yazar/$kitap/$ad"
}

openiti_commit() {  # openiti_commit <dosya_adı> <commits.txt içeriği>
  local yil=$((10#${1:0:4}))
  local depo; depo="$(printf "%04dAH" $(( (yil + 24) / 25 * 25 )))"
  echo "$2" | awk -v d="$depo" '$1 == d {print $2}'
}

for k in "${KAYNAKLAR[@]}"; do
  d="$HEDEF/$k"
  echo "== $k"
  case "$k" in
    open_hadith)
      c=1515f6cba21efed20d8916bf55acef1dffa0d2d5
      b="https://raw.githubusercontent.com/mhashim6/Open-Hadith-Data/$c"
      indir "$b/LICENSE" "$d/LICENSE"
      for p in \
        Sahih_Al-Bukhari/sahih_al-bukhari_ahadith Sahih_Al-Bukhari/sahih_al-bukhari_ahadith_mushakkala_mufassala \
        Sahih_Muslim/sahih_muslim_ahadith Sahih_Muslim/sahih_muslim_ahadith_mushakkala_mufassala \
        Sunan_Abu-Dawud/sunan_abu-dawud_ahadith Sunan_Abu-Dawud/sunan_abu-dawud_ahadith_mushakkala_mufassala \
        Sunan_Al-Tirmidhi/sunan_al-tirmidhi_ahadith Sunan_Al-Tirmidhi/sunan_al-tirmidhi_ahadith_mushakkala_mufassala \
        Sunan_Al-Nasai/sunan_al-nasai_ahadith Sunan_Al-Nasai/sunan_al-nasai_ahadith_mushakkala_mufassala \
        Sunan_Ibn-Maja/sunan_ibn-maja_ahadith Sunan_Ibn-Maja/sunan_ibn-maja_ahadith_mushakkala_mufassala \
        Maliks_Muwataa/maliks_muwataa_ahadith Maliks_Muwataa/maliks_muwataa_ahadith_mushakkala_mufassala \
        Musnad_Ahmad_Ibn-Hanbal/musnad_ahmad_ibn-hanbal_ahadith Musnad_Ahmad_Ibn-Hanbal/musnad_ahmad_ibn-hanbal_ahadith_mushakkala \
        Sunan_Al-Darimi/sunan_al-darimi_ahadith Sunan_Al-Darimi/sunan_al-darimi_ahadith_mushakkala_mufassala; do
        indir "$b/$p.utf8.csv" "$d/$(basename "$p").utf8.csv"
      done ;;
    openiti_hadis | openiti_ricel)
      commits="$(cat "$ROOT/data/raw/$k/commits.txt")"
      if [ "$k" = openiti_hadis ]; then
        dosyalar=(0204AbuDawudTayalisi.Musnad.JK000470-ara1 0211CabdRazzaqSancani.Musannaf.JK000785-ara1.completed
          0219IbnZubayrHumaydi.Musnad.JK000473-ara1 0235IbnAbiShayba.Musannaf.JK000786-ara1.completed
          0292AbuBakrBazzar.BahrZakhkhar.JK000783-ara1 0303Nasai.SunanKubra.JK000475-ara1.mARkdown
          0307AbuYaclaMawsili.Musnad.JK000485-ara1 0311IbnKhuzaymaNaysaburi.Sahih.JK000132-ara1
          0360Tabarani.MucjamKabir.JK000474-ara1 0360Tabarani.MucjamAwsat.JK000883-ara1
          0360Tabarani.MucjamSaghir.JK000476-ara1 0385Daraqutni.Sunan.JK000477-ara1.completed
          0405HakimNaysaburi.Mustadrak.JK000467-ara1 0458Bayhaqi.SunanKubra.JK000484-ara1
          0739CalaDinIbnBalban.Ihsan.Sham19Y0001729-ara1)
      else
        dosyalar=(0742Mizzi.TahdhibKamal.JK000144-ara1 0748Dhahabi.MizanIctidal.JK001293BK1-ara1.mARkdown
          0327IbnAbiHatimRazi.JarhWaTacdil.Shamela0002170-ara1.completed
          0385Daraqutni.CilalWarida.Shamela0009082-ara1.completed 0852IbnHajarCasqalani.FathBari.JK000166-ara1)
      fi
      for f in "${dosyalar[@]}"; do
        indir "$(openiti_url "$(openiti_commit "$f" "$commits")" "$f")" "$d/$f"
      done ;;
    hadith_narrators)
      indir "https://raw.githubusercontent.com/Gassandrid/Isnad-Network-Analysis/c9e73a89552b768ed92fb0ba1caf3d2822a05e02/all_rawis.csv" \
        "$d/all_rawis.csv" ;;
    openiti_takrib)
      f=0852IbnHajarCasqalani.TaqribTahdhib.JK000121-ara1.completed
      indir "$(openiti_url ac6118d964fa8b47565fb444e7471967b213dede "$f")" "$d/$f" ;;
    openiti_takrib_alt)
      for n in ShamAY0034607-ara1 Shamela0008609-ara1 Shia003326Vols-ara1; do
        for e in "" .yml; do
          indir "$(openiti_url ac6118d964fa8b47565fb444e7471967b213dede "0852IbnHajarCasqalani.TaqribTahdhib.$n$e")" "$d/$n$e"
        done
      done ;;
    tanzil_quran)
      t=https://tanzil.net
      indir "$t/pub/download/index.php?quranType=uthmani&outType=txt-2&agree=true" "$d/quran-uthmani.txt"
      indir "$t/pub/download/index.php?quranType=simple-clean&outType=txt-2&agree=true" "$d/quran-simple-clean.txt"
      indir "$t/res/text/metadata/quran-data.xml" "$d/quran-data.xml"
      # meal_listesi.tsv depoda; meal kimlikleri ondan okunur
      while IFS=$'\t' read -r mid _; do
        [ "$mid" = meal_id ] && continue
        indir "$t/trans/?transID=$mid&type=txt-2" "$d/meal/$mid.txt"
      done < "$ROOT/data/raw/tanzil_quran/meal/meal_listesi.tsv"
      [ -f "$d/meal/meal_listesi.tsv" ] || cp "$ROOT/data/raw/tanzil_quran/meal/meal_listesi.tsv" "$d/meal/" ;;
    yek_elmalili)
      ek=(--http1.1 -A "Mozilla/5.0")
      [ "${YEK_INSECURE:-0}" = 1 ] && ek+=(-k)
      i=1
      for g in e3bcffae-94c8-4654-b97e-caeb01ca8dbb 58d14e6f-4b4f-44b5-bee4-255420a3bd43 \
               e8cd14a6-e6d0-4eed-aee6-a6a801480c21 794abfb8-bcbc-4f38-b566-fe9d22c3729a \
               77044037-3a34-41c2-9871-83f0e6ff5c83 d0873fd6-f93b-4d09-abc9-55a45f13a8f3; do
        indir "https://ekitap.yek.gov.tr/Uploads/ProductsFiles/$g.pdf" "$d/cilt$i.pdf" "${ek[@]}" || {
          echo "  HATA: cilt$i indirilemedi. Sertifika hatasıysa YEK_INSECURE=1 ile deneyin ya da tarayıcıyla indirin." >&2
          exit 1; }
        i=$((i + 1))
      done
      # sha256 denetimi (SOURCE.txt'deki değerler)
      (cd "$d" && sha256sum -c --quiet <(grep -oE 'cilt[1-6]\.pdf sha256 [0-9a-f]{64}' \
        "$ROOT/data/raw/yek_elmalili/SOURCE.txt" | awk '{print $3"  "$1}')) \
        && echo "  sha256: 6/6 cilt doğru" ;;
    *) echo "bilinmeyen kaynak: $k" >&2; exit 2 ;;
  esac
done
echo "Tamam. Sonraki adım: README.md > Veri tabanını kurma."
