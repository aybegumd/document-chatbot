"""Header/footer ayıklama.

ASİMETRİK RİSK: gürültüyü kaçırmak kurtarılabilir (chunk biraz kirli olur);
gerçek içeriği silmek kurtarılamaz (bilgi sistemde yok, sebebi görünmez).
Bu yüzden temizleyici muhafazakârdır.

KURAL — bir satır ancak İKİSİ BİRDEN doğruysa silinir:
  1. İmzası sayfaların en az yarısında geçiyor (rakamlar '#'e indirgenerek)
  2. Sayfanın kenarından kesintisiz uzanan bir tekrar dizisinin parçası

2. şart hem konumu hem bitişikliği çözer: gövde ortasında tekrar eden gerçek
bir cümle 1. şartı sağlasa bile kenara yapışık olmadığı için silinmez.

    python -m app.clean <dosya>     python -m app.clean --hepsi
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from app import dokum
from app.parse import parse

# Tekrar eşiği. Yukarıdaki ölçümde iki tepe arasındaki boş vadinin ortası.
REPEAT_RATIO = 0.5

# Bu sayfa sayısının altında tekrar sinyali anlamsız — hiç temizlik yapılmaz.
# 2 sayfada "her ikisinde de geçiyor" tesadüf olabilir; kanıt sayılmaz.
MIN_PAGES = 3

# Bir sayfanın satırlarının bu oranından fazlası silinecekse o sayfaya HİÇ
# dokunulmaz. Gerekçe: kapak sayfası gibi atipik bir sayfada kural çığırından
# çıkabilir; "yarıdan fazlasını siliyorum" bir hata işaretidir, sonuç değil.
MAX_PAGE_REMOVAL = 0.5


def _imza(text: str) -> str:
    """Rakamları '#' yaparak sayfa numarası değişimini yok sayar."""
    return re.sub(r"\d+", "#", text).strip()


def _tekrar_edenler(lines: list[dict], page_count: int) -> set[str]:
    """Sayfaların en az REPEAT_RATIO'sunda geçen imzalar."""
    sayfalar: dict[str, set[int]] = defaultdict(set)
    for satir in lines:
        sayfalar[_imza(satir["text"])].add(satir["page_no"])
    esik = max(2, round(page_count * REPEAT_RATIO))
    return {imza for imza, s in sayfalar.items() if len(s) >= esik}


def tekrar_dagilimi(lines: list[dict]) -> dict[int, int]:
    """kaç sayfada geçiyor -> kaç imza.

    TEŞHİS ARACI: yeni bir belge beklenmedik davrandığında ilk bakılacak yer.
    İki tepeli dağılım (bir yığın 1 sayfada, bir yığın N sayfada, arası boş)
    header/footer'ı olan belgeyi gösterir. Düz iniş, header'ı olmayan belgeyi.
    Eşiğin doğru yerde olup olmadığı buradan görülür — tahminle değil.
    """
    from collections import Counter, defaultdict

    sayfalar: dict[str, set[int]] = defaultdict(set)
    for satir in lines:
        sayfalar[_imza(satir["text"])].add(satir["page_no"])
    return dict(sorted(Counter(len(s) for s in sayfalar.values()).items()))


def clean(parsed: dict) -> dict:
    """Gürültü satırlarını ayıklar, metni ve offsetleri YENİDEN kurar.

    Dönen sözlükte `text` ve satırların `char_start/char_end` değerleri
    TEMİZLENMİŞ metne göredir. Chunk aşaması bu metni kullanır.
    `line_no` parse'taki numarayı korur — 01_parse.json ile eşleştirmek için.
    """
    lines = parsed["lines"]
    page_count = parsed["page_count"]
    atilacak: dict[int, str] = {}  # line_no -> sebep

    if page_count >= MIN_PAGES:
        tekrar = _tekrar_edenler(lines, page_count)

        sayfa_satirlari: dict[int, list[dict]] = defaultdict(list)
        for satir in lines:
            sayfa_satirlari[satir["page_no"]].append(satir)

        for sayfa_no, sayfa in sayfa_satirlari.items():
            isaretli: dict[int, str] = {}

            # Üstten kesintisiz tekrar dizisi
            i = 0
            while i < len(sayfa) and _imza(sayfa[i]["text"]) in tekrar:
                isaretli[sayfa[i]["line_no"]] = "üst kenar tekrar dizisi (header)"
                i += 1

            # Alttan kesintisiz tekrar dizisi (üstle çakışmayacak şekilde)
            j = len(sayfa) - 1
            while j >= i and _imza(sayfa[j]["text"]) in tekrar:
                isaretli[sayfa[j]["line_no"]] = "alt kenar tekrar dizisi (footer)"
                j -= 1

            # Güvenlik: yarıdan fazlasını siliyorsak bu sayfaya hiç dokunma
            if len(isaretli) > len(sayfa) * MAX_PAGE_REMOVAL:
                continue
            atilacak.update(isaretli)

    # --- Temizlenmiş metni ve offsetleri yeniden kur ----------------------
    kalan, parcalar, offset = [], [], 0
    for satir in lines:
        if satir["line_no"] in atilacak:
            continue
        yeni = dict(satir)
        yeni["char_start"] = offset
        yeni["char_end"] = offset + len(satir["text"])
        offset = yeni["char_end"] + 1
        kalan.append(yeni)
        parcalar.append(satir["text"])

    silinen = [
        {"line_no": s["line_no"], "page_no": s["page_no"],
         "text": s["text"], "bbox": s.get("bbox"), "sebep": atilacak[s["line_no"]]}
        for s in lines if s["line_no"] in atilacak
    ]

    return {
        **{k: parsed[k] for k in ("filename", "format", "page_count", "pages")},
        "text": "\n".join(parcalar),
        "lines": kalan,
        "line_count": len(kalan),
        "char_count": offset - 1 if kalan else 0,
        "removed": silinen,
        "removed_count": len(silinen),
        # Eşiğin bu belgede neden işe yaradığını (ya da yaramadığını) gösteren kanıt
        "repeat_distribution": tekrar_dagilimi(lines),
        "repeat_threshold_pages": max(2, round(page_count * REPEAT_RATIO)),
    }


def clean_file(path: str | Path) -> dict:
    sonuc = clean(parse(path))
    dokum.yaz(sonuc["filename"], "02_temizlik", {
        k: sonuc[k] for k in
        ("filename", "page_count", "line_count", "char_count", "removed_count",
         "repeat_distribution", "repeat_threshold_pages", "removed")
    })
    return sonuc


# Header/footer satırları kısadır. Bundan uzun bir satır silindiyse bu bir
# SONUÇ değil, bir SORU işaretidir — gözle bakılmalı. (Ölçüm: bu belgelerdeki
# en uzun gerçek header 45 karakter.)
SUSPICIOUS_LENGTH = 80


def supheli_silmeler(sonuc: dict) -> list[dict]:
    """Gerçek içerik olabilecek silmeler: alışılmadık uzunlukta olanlar."""
    return [r for r in sonuc["removed"] if len(r["text"]) > SUSPICIOUS_LENGTH]


def dogrula(sonuc: dict) -> list[int]:
    metin = sonuc["text"]
    return [s["line_no"] for s in sonuc["lines"]
            if metin[s["char_start"]:s["char_end"]] != s["text"]]


# ---------------------------------------------------------------------------
def _report(hedef: str) -> None:
    ham = parse(hedef)
    sonuc = clean_file(hedef)
    bozuk = dogrula(sonuc)

    print(f"\n\033[1m{sonuc['filename']}\033[0m  ({sonuc['page_count']} sayfa)")
    print(f"  satır: {ham['line_count']} -> {sonuc['line_count']} "
          f"(\033[93m{sonuc['removed_count']} silindi\033[0m)")
    print(f"  karakter: {ham['char_count']:,} -> {sonuc['char_count']:,}")
    print(f"  tekrar dağılımı: {sonuc['repeat_distribution']}  "
          f"(eşik: {sonuc['repeat_threshold_pages']}+ sayfa)")
    print(f"  offset kuralı: " + ("\033[92mtamam\033[0m" if not bozuk
                                  else f"\033[91m{len(bozuk)} BOZUK\033[0m"))

    supheli = supheli_silmeler(sonuc)
    if supheli:
        print(f"  \033[91mDİKKAT: {len(supheli)} uzun satır silindi "
              f"({SUSPICIOUS_LENGTH}+ karakter) — gerçek içerik olabilir:\033[0m")
        for r in supheli[:3]:
            print(f"    s{r['page_no']}  {r['text'][:70]}")

    if sonuc["page_count"] < MIN_PAGES:
        print(f"  \033[93m{MIN_PAGES} sayfadan az — tekrar sinyali yok, temizlik yapılmadı\033[0m")

    if sonuc["removed"]:
        from collections import Counter
        print(f"\n  \033[1msilinen satırlar\033[0m (sebep dağılımı: "
              f"{dict(Counter(r['sebep'].split('(')[0].strip() for r in sonuc['removed']))})")
        gorulen = set()
        for r in sonuc["removed"]:
            k = _imza(r["text"])
            if k in gorulen:
                continue
            gorulen.add(k)
            n = sum(1 for x in sonuc["removed"] if _imza(x["text"]) == k)
            print(f"    {n:>2}x  {r['text'][:58]:<58}  {r['sebep'][:28]}")
    else:
        print("\n  hiçbir satır silinmedi")

    print(f"\n  döküm: {dokum.klasor(sonuc['filename']) / '02_temizlik.json'}\n")


def _toplu() -> None:
    """TÜM belgelerde temizliği çalıştırır — regresyon tablosu.

    NEDEN: temizlik kuralında yapılan her değişiklik, iki belgeyi düzeltirken
    üçüncüsünü bozabilir. Kuralı her değiştirdiğimizde bu tablo çalıştırılır
    ve önceki sonuçla karşılaştırılır.
    """
    from app import config

    dosyalar = sorted(
        p for p in config.UPLOADS_DIR.iterdir()
        if p.suffix.lower() in config.SUPPORTED_EXTENSIONS
    )
    print(f"\n\033[1m{len(dosyalar)} belge · temizlik regresyonu\033[0m\n")
    print(f"  {'belge':<28} {'sayfa':>5} {'satır':>6} {'silinen':>8} {'%':>5} "
          f"{'offset':>7}  şüpheli")
    print("  " + "-" * 76)

    toplam_supheli = 0
    for yol in dosyalar:
        try:
            ham = parse(yol)
            sonuc = clean_file(yol)
        except Exception as e:
            print(f"  {yol.name[:27]:<28} \033[91mHATA: {e}\033[0m")
            continue

        bozuk = dogrula(sonuc)
        supheli = supheli_silmeler(sonuc)
        toplam_supheli += len(supheli)
        oran = 100 * sonuc["removed_count"] / max(1, ham["line_count"])

        print(f"  {yol.name[:27]:<28} {sonuc['page_count']:>5} "
              f"{ham['line_count']:>6} {sonuc['removed_count']:>8} {oran:>4.0f}% "
              f"{'tamam' if not bozuk else f'{len(bozuk)} BOZUK':>7}"
              f"  {('\033[91m' + str(len(supheli)) + '\033[0m') if supheli else '-'}")

    print()
    if toplam_supheli:
        print(f"  \033[91m{toplam_supheli} şüpheli silme var — "
              f"tek tek bakmak için: python -m app.clean <dosya>\033[0m\n")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    if sys.argv[1] == "--hepsi":
        _toplu()
    else:
        _report(sys.argv[1])
