"""Başlık ve birim sınırı tespiti.

İKİ FARKLI KAVRAM:
    BAŞLIK  (heading)   chunk'a bağlamını verir, zincire girer
    SINIR   (boundary)  yeni bir birim başlar, bölme noktasıdır, zincire girmez

"MADDE 1 –" bir başlık değil, gövdenin başlangıcıdır; başlık onun üstündeki
kısa satırdır ("Amaç ve kapsam"). Bunları karıştırmak zinciri bozar.

SİNYAL SIRASI: metin kalıbı > görsel (punto/kalınlık) > liste vetosu.
Hiçbir sinyal yoksa başlıksız devam edilir ve döküme yazılır.

Kuralların hangi hatadan doğduğu: ROADMAP.md §8b

    python -m app.structure <dosya>
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

# --- Kalıplar --------------------------------------------------------------
# VETO: liste madde işareti. Başlık asla böyle başlamaz.
_LISTE = re.compile(r"^(\(\d+\)|\d+\)|[a-zçğıöşüA-ZÇĞIİÖŞÜ]\)|[•▪◦*]|[-–—]\s)")

# Tamamı parantez içindeki satır başlık değildir: "(Ek:RG-…)" gibi
# mevzuat dipnotları kalın basıldığı için başlık sanılıyordu.
_TAM_PARANTEZ = re.compile(r"^\(.*\)$")

# SINIR: yeni bir yapısal birimin başlangıcı — başlık değil, bölme noktası.
# MADDE bunun bir örneği; "Article II", "Section 3:", "§ 5", "3.2." de aynı
# rolü oynar. Kural genel tutuldu: yarın yüklenecek belgede MADDE olmayabilir.
_MADDE = re.compile(r"^(MADDE|Madde)\s*\d+", re.IGNORECASE)
_PARAGRAF_ISARETI = re.compile(r"^§\s*\d+")


def _sinir_mi(metin: str) -> bool:
    """Bu satır yeni bir yapısal birim başlatıyor mu?"""
    metin = metin.strip()
    return bool(_MADDE.match(metin) or _PARAGRAF_ISARETI.match(metin)
                or _YAPISAL_ISARET.match(metin))

# BAŞLIK kalıpları
_MD = re.compile(r"^(#{1,6})\s+(\S.*)$")
_BOLUM = re.compile(
    r"^(BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ|SEKİZİNCİ|"
    r"DOKUZUNCU|ONUNCU|ON\s?BİRİNCİ|SON)\s+(BÖLÜM|KISIM)", re.IGNORECASE)
_EK = re.compile(r"^EK\s*-?\s*\d+", re.IGNORECASE)

# Dile bağlı olmayan yapısal işaret: <Sözcük> <sayı> <ayraç>
#   "Article I - Definitions"  "Section 3: Payment"  "Bölüm 2 - Kapsam"
# Ayraç zorunlu, yoksa "Toplam 20 iş günüdür" gibi gövde cümleleri eşleşiyor.
# Türkçenin "BİRİNCİ BÖLÜM" biçimi bu kalıba uymadığı için _BOLUM ayrı durur.
_YAPISAL_ISARET = re.compile(
    r"^[A-ZÇĞİÖŞÜ][A-Za-zÇĞİIÖŞÜçğıiöşü]{2,11}\s+([IVXLCDM]{1,7}|\d{1,3})"
    r"(\s*[-–—:.)]|\s*$)")
# Numaralı başlık: "3.2 Foo" veya "3. Foo".
# Sondaki ayraç ZORUNLU — yoksa "20 iş günüdür" gibi gövde cümleleri de eşleşir.
_NUMARALI = re.compile(r"^(\d+(?:\.\d+)+|\d+\.)\s+(\S.*)$")

# Tarih bölüm numarası değildir: "01.03.2024 tarihinde akdedilmiştir…"
# numaralı başlık kalıbına uyup başlık sanılıyordu.
_TARIH = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}\b")

# Numaralı başlık KISA olmalı. Bölüm adı bir cümle değildir; bu sınırı aşan
# satır numarayla başlayan bir gövde cümlesidir.
NUMBERED_MAX_CHARS = 80

# Başlık kısadır. Bu uzunluğun üstü gövde cümlesidir — kalın olsa bile.
# (Ölçüm: bu 9 belgedeki en uzun gerçek başlık 45 karakter.)
HEADING_MAX_CHARS = 120

# Punto bu kadar büyükse "gövdeden belirgin büyük" sayılır. PDF'lerde aynı
# puntonun 11.0 / 11.04 gibi küçük varyasyonları oluyor; eşik onları yutar.
# Punto ORANI, mutlak fark değil — ölçekten bağımsız çalışır.
# Mutlak eşikle bir revizyon tablosunun 35 hücresi başlık sanılmıştı
# (12.0/11.04 = 1.087; gerçek başlıklar 1.17x ve üzeri).
SIZE_RATIO = 1.15

# Başlık en az bir SÖZCÜK içermeli. Tarih ("27.11.2014"), karar numarası
# ("2014-13") ya da salt sayı bir bölümün adı olamaz.
_SOZCUK = re.compile(r"[A-Za-zÇĞİIÖŞÜçğıiöşü]{2,}")

# Kalınlık oranı bunun üstündeyse "tamamen kalın". 1.0 değil çünkü satır
# sonundaki noktalama bazen normal fontta kalıyor.
BOLD_RATIO = 0.9

# Kaç ardışık başlık satırı tek başlıkta birleşebilir. PDF uzun başlıkları
# satıra böler; sınırsız birleştirme ise bütün diziyi tek satıra yapıştırıyor.
MERGE_MAX_LINES = 3

# Yalnızca GÖRSEL sinyalli başlık devam satırı olabilir: PDF uzun başlığı
# satıra bölünce ikinci satır kalıpsız kalır. Kalıplı bir başlık
# ("BİRİNCİ BÖLÜM", "3.2 …") bilinçli bir yapı işaretidir, devam değil.
_DEVAM_OLABILIR = {"kalın", "punto"}


def _govde_puntosu(lines: list[dict]) -> float:
    """Belgenin gövde puntosu = EN SIK geçen punto.

    Belgeden hesaplanır, koda gömülmez: her şirketin şablonu farklı.
    """
    if not lines:
        return 0.0
    return Counter(s["size"] for s in lines).most_common(1)[0][0]


# Satır başındaki mevzuat dipnotu: "(Değişik:RG-2/5/2017-30054) Adaylar…"
# Bu önek metnin KENDİSİ değil, ne zaman değiştiğini söyleyen bir not.
# Başlık kararı önekten SONRAKİ metne bakarak verilmeli.
_BAS_PARANTEZ = re.compile(r"^\([^)]{3,60}\)\s*")


def _baslik_mi(satir: dict, govde: float) -> tuple[bool, int, str]:
    """(başlık mı, seviye, hangi sinyal)"""
    metin = satir["text"].strip()
    # Satır başındaki mevzuat dipnotu kalın basıldığı için başlık sanılıyordu;
    # dipnot atılınca geriye kalan uzun gövde cümlesini uzunluk kuralı eliyor.
    metin = _BAS_PARANTEZ.sub("", metin) or metin

    # 3. KURAL — VETO. Her şeyden önce.
    if _LISTE.match(metin) or _TAM_PARANTEZ.match(metin):
        return False, 0, ""
    # Kapanan parantez açılandan fazlaysa satır bir önceki satırın DEVAMIDIR:
    # "… (EK.2 İç Denetim" + "Raporu)". Kalın oran düzeltmesiyle (15.09) bu
    # parça başlık sayılmaya başlamış ve altındaki gövdeye "Raporu)" diye bir
    # başlık halkası takmıştı.
    if metin.count(")") > metin.count("("):
        return False, 0, ""
    # Madde satırı sınırdır, başlık değil.
    if _MADDE.match(metin):
        return False, 0, ""
    if len(metin) > HEADING_MAX_CHARS:
        return False, 0, ""

    # 1. KURAL — metin kalıbı (en güvenilir)
    if m := _MD.match(metin):
        return True, len(m.group(1)), "markdown"
    if _BOLUM.match(metin):
        return True, 1, "bölüm"
    if _EK.match(metin):
        return True, 1, "ek"
    if _YAPISAL_ISARET.match(metin) and len(metin) <= NUMBERED_MAX_CHARS:
        return True, 1, "yapısal"
    if (m := _NUMARALI.match(metin)) and not _TARIH.match(metin) \
            and len(metin) <= NUMBERED_MAX_CHARS:
        # Seviye = numara parçası + 1. "+1" NEDEN: en üstte belgenin kendi
        # başlığı veya BÖLÜM durur. "1." doğrudan L1 olsaydı bir üstteki
        # "BÖLÜM 1"i zincirden düşürür ve altındaki içerik bölüm adını
        # kaybederdi (ölçülmüş vaka: rag_mimarisi.pdf).
        seviye = m.group(1).rstrip(".").count(".") + 2
        return True, min(seviye, 6), "numaralı"

    # 2. KURAL — görsel sinyal (destekleyici)
    if not _SOZCUK.search(metin):
        return False, 0, ""
    buyuk = satir["size"] > govde * SIZE_RATIO
    kalin = satir["bold_ratio"] >= BOLD_RATIO
    if buyuk or kalin:
        # TAMAMEN BÜYÜK HARF olan başlık üst seviyedir ("İÇ DENETİM PROSEDÜRÜ")
        seviye = 1 if metin == metin.upper() and len(metin) > 3 else 2
        return True, seviye, "punto" if buyuk else "kalın"

    return False, 0, ""


# Liste gövdesi: ";" veya ":" ile biten ve ardından liste maddeleri gelen satır.
# ("MADDE 3 – (1) Bu Yönetmelikte geçen;" -> a) b) c) ...)
_GOVDE_SONU = re.compile(r"[;:]\s*$")
_LISTE_MADDESI = re.compile(r"^(\(\d+\)|\d+\)|[a-zçğıöşü]\s?\)|[•▪◦])")


def _liste_govdeleri(lines: list[dict]) -> None:
    """Her liste maddesine, bağlı olduğu GÖVDE cümlesini işaretler.

    NEDEN: uzun bir liste birden fazla chunk'a bölününce ikinci chunk
    "i) İntihal: ..." diye başlar ve bunların ne olduğu kaybolur — gövde
    ("Bu Yönetmelikte geçen;") ilk chunk'ta kalmıştır.

    Gövde METNE eklenmez (offset kuralı bozulurdu), BAŞLIK ZİNCİRİNE eklenir.
    Böylece hem kullanıcı hem embedding bağlamı görür, dilim bütünlüğü bozulmaz.
    """
    govde = None
    for i, satir in enumerate(lines):
        metin = satir["text"].strip()
        if satir["is_heading"]:
            govde = None                      # yeni bölüm, liste bitti
        elif _LISTE_MADDESI.match(metin):
            satir["list_stem"] = govde        # gövdesi varsa taşı
            continue
        elif (metin := _BAS_PARANTEZ.sub("", metin) or metin) and \
                _GOVDE_SONU.search(metin) and i + 1 < len(lines) \
                and _LISTE_MADDESI.match(lines[i + 1]["text"].strip()):
            govde = metin                     # bu satır bir liste gövdesi
        elif govde and not metin.startswith(" ") and len(metin) > 0:
            # Liste maddesi de değil, devam satırı da değil -> liste bitti.
            # Devam satırlarını korumak için: madde satırından sonra gelen ve
            # liste işaretiyle başlamayan satırlar aynı maddenin devamıdır.
            if i > 0 and lines[i - 1].get("list_stem") is not None:
                satir["list_stem"] = govde
            else:
                govde = None
        satir.setdefault("list_stem", None)


def detect(lines: list[dict]) -> dict:
    """Satırları başlık / sınır / gövde olarak işaretler.

    Her satıra üç alan ekler:
        is_heading  bool
        level       int  (başlıksa 1-6)
        chain       tuple[str, ...]  o satırda geçerli başlık zinciri
        is_boundary bool  (MADDE gibi bölme için iyi nokta)
    """
    govde = _govde_puntosu(lines)
    sinyaller: Counter = Counter()
    isaretli: list[dict] = []

    for satir in lines:
        baslik, seviye, sinyal = _baslik_mi(satir, govde)
        if baslik:
            sinyaller[sinyal] += 1
        yeni = dict(satir)
        yeni["is_heading"] = baslik
        yeni["level"] = seviye
        yeni["signal"] = sinyal
        yeni["is_boundary"] = _sinir_mi(satir["text"])
        isaretli.append(yeni)

    # --- Ardışık başlıkları birleştir ------------------------------------
    # "DOKUZ EYLÜL ÜNİVERSİTESİ LİSANSÜSTÜ EĞİTİM" + "VE ÖĞRETİM YÖNETMELİĞİ"
    # tek başlıktır, PDF iki satıra bölmüş. Aynı şekilde "BİRİNCİ BÖLÜM" ile
    # hemen altındaki "Amaç, Kapsam, Dayanak ve Tanımlar" bir bütündür.
    # Birleşme yalnızca ARADA GÖVDE YOKSA yapılır.
    def _madde_getiriyor(k: int) -> bool:
        """k. satırın hemen ardından MADDE geliyor mu?

        Geliyorsa o satır bir MADDE'nin başlığıdır ("Amaç ve kapsam" →
        "MADDE 1 – ...") ve bir üstteki bölüm başlığına YUTULMAMALIDIR.
        Bu, birleştirmeyi durduran en güvenilir sinyal.
        """
        return k + 1 < len(isaretli) and isaretli[k + 1]["is_boundary"]

    i = 0
    while i < len(isaretli):
        if not isaretli[i]["is_heading"]:
            i += 1
            continue
        j = i + 1
        while (j < len(isaretli) and j - i < MERGE_MAX_LINES
               and isaretli[j]["is_heading"]
               and isaretli[j]["signal"] in _DEVAM_OLABILIR
               and isaretli[j]["level"] >= isaretli[i]["level"]
               and not _madde_getiriyor(j)):
            isaretli[j]["merged_into"] = i
            j += 1
        if j > i + 1:
            isaretli[i]["heading_text"] = " ".join(
                s["text"] for s in isaretli[i:j]
            )[:HEADING_MAX_CHARS * 2]
        i = j

    # --- Başlık zincirini kur --------------------------------------------
    yigin: list[tuple[int, str]] = []
    for satir in isaretli:
        if satir["is_heading"] and "merged_into" not in satir:
            seviye = satir["level"]
            metin = satir.get("heading_text", satir["text"])
            while yigin and yigin[-1][0] >= seviye:
                yigin.pop()
            yigin.append((seviye, metin))
        satir["chain"] = tuple(t for _, t in yigin)

    _liste_govdeleri(isaretli)

    baslik_sayisi = sum(
        1 for s in isaretli if s["is_heading"] and "merged_into" not in s)
    return {
        "lines": isaretli,
        "body_size": govde,
        "heading_count": baslik_sayisi,
        "boundary_count": sum(1 for s in isaretli if s["is_boundary"]),
        "signals": dict(sinyaller),
        # 4. KURAL — dürüstlük: sinyal bulunamadıysa bunu söyle.
        "no_structure": baslik_sayisi == 0,
    }


# ---------------------------------------------------------------------------
def _report(hedef: str, goster: int = 25) -> None:
    from app.clean import clean_file

    belge = clean_file(hedef)
    st = detect(belge["lines"])

    print(f"\n\033[1m{belge['filename']}\033[0m")
    print(f"  {len(st['lines'])} satır · gövde puntosu {st['body_size']}")
    print(f"  başlık: \033[1m{st['heading_count']}\033[0m · "
          f"sınır (MADDE): {st['boundary_count']}")
    print(f"  sinyal dağılımı: {st['signals'] or '—'}")
    if st["no_structure"]:
        print("  \033[93mBAŞLIK SİNYALİ YOK — chunk'lar paragraf sınırından "
              "bölünecek, başlık zinciri boş kalacak\033[0m")

    basliklar = [s for s in st["lines"] if s["is_heading"] and "merged_into" not in s]
    print(f"\n  \033[1mbulunan başlıklar (ilk {goster})\033[0m")
    for s in basliklar[:goster]:
        girinti = "  " * (s["level"] - 1)
        metin = s.get("heading_text", s["text"])
        print(f"    s{s['page_no']:>2} L{s['level']}  {girinti}\033[94m{metin[:66]}\033[0m")

    if len(basliklar) > goster:
        print(f"    ... {len(basliklar) - goster} başlık daha")
    print()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    _report(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 25)
