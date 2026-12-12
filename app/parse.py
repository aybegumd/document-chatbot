"""Belge -> satır listesi (metin + font + koordinat + karakter offseti).

DEĞİŞMEZ KURAL:  full_text[char_start:char_end] == line["text"]
Tam metni ayrı çıkarıp satırları içinde aramıyoruz — tam metni SATIRLARDAN
kuruyoruz, bu yüzden offset kayamaz.

Font ve koordinat, başlık tespiti (structure.py) için gereklidir; pypdf
bu bilgiyi vermez, pymupdf verir.

    python -m app.parse <dosya>
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

from app import config, dokum

# PyMuPDF span bayrağı: 4. bit kalın demek.
_BOLD_FLAG = 1 << 4


def _normalize(text: str) -> str:
    """Görünmez karakterleri temizler.

    NEDEN BURADA: Word'den üretilen PDF'lerde boşluklar sık sık U+00A0
    (kırılmaz boşluk), tireler U+00AD (yumuşak tire) çıkıyor. "Doküman No"
    ile "Doküman No" farklı dizgiler — arama sessizce başarısız olur.

    Normalizasyon offset'ler HESAPLANMADAN ÖNCE yapılmalı, yoksa kaydedilen
    offset normalize edilmemiş metne işaret eder ve kural bozulur.
    """
    text = text.replace(" ", " ").replace("­", "")
    text = unicodedata.normalize("NFC", text)
    return " ".join(text.split())  # ardışık boşlukları teke indir


def _is_bold(span: dict) -> bool:
    # İki sinyal: bayrak biti ve font adı. Bazı PDF üreticileri yalnızca
    # birini doğru dolduruyor.
    return bool(span.get("flags", 0) & _BOLD_FLAG) or "bold" in span.get("font", "").lower()


def _pdf_lines(path: Path) -> tuple[list[dict], list[dict]]:
    """PDF'i sayfa sayfa okur. (sayfalar, ham_satirlar) döner."""
    import pymupdf

    sayfalar, satirlar = [], []
    with pymupdf.open(path) as belge:
        for sayfa_no, sayfa in enumerate(belge, start=1):
            # sort=True: blokları konuma göre sıralar (yukarıdan aşağı, soldan sağa).
            icerik = sayfa.get_text("dict", sort=True)
            gorsel_sayisi = sum(1 for b in icerik["blocks"] if b.get("type") == 1)
            sayfa_satir_sayisi = 0

            for blok in icerik["blocks"]:
                if blok.get("type") != 0:  # 0 = metin bloğu
                    continue
                for satir in blok["lines"]:
                    spans = [s for s in satir["spans"] if s.get("text")]
                    if not spans:
                        continue
                    metin = _normalize("".join(s["text"] for s in spans))
                    if not metin:
                        continue

                    # Oran BOŞLUKSUZ karakterler üzerinden. PDF satır sonundaki
                    # boşluğu ayrı ve kalın OLMAYAN bir span olarak verebiliyor;
                    # boşluk sayılınca kısa başlıklar n/(n+1)'e düşüyordu:
                    # "Amaç" 4/5=0.80, "Kapsam" 6/7=0.86, "Tanımlar" 8/9=0.89 —
                    # hepsi 0.9 eşiğinin altında, başlık sayılmıyordu (15.09).
                    def _dolu(t: str) -> int:
                        return sum(1 for ch in t if not ch.isspace())
                    toplam = sum(_dolu(s["text"]) for s in spans)
                    kalin_karakter = sum(_dolu(s["text"]) for s in spans if _is_bold(s))
                    x0, y0, x1, y1 = satir["bbox"]

                    satirlar.append({
                        "page_no": sayfa_no,
                        "text": metin,
                        # Satırdaki EN BÜYÜK punto: "MADDE 1-" gibi karışık
                        # satırlarda başlık sinyali büyük olandır.
                        "size": round(max(s["size"] for s in spans), 2),
                        "bold": kalin_karakter > 0,
                        # Kalın ORANI, 'bold' bayrağından daha ayırt edici:
                        #   "BİRİNCİ BÖLÜM"                -> 1.0  (başlık)
                        #   "MADDE 1- (1) Bu Yönerge, ..." -> 0.1  (kalın önek + gövde)
                        "bold_ratio": round(kalin_karakter / toplam, 3) if toplam else 0.0,
                        "bbox": [round(v, 1) for v in (x0, y0, x1, y1)],
                    })
                    sayfa_satir_sayisi += 1

            sayfalar.append({
                "page_no": sayfa_no,
                "width": round(sayfa.rect.width, 1),
                "height": round(sayfa.rect.height, 1),
                "line_count": sayfa_satir_sayisi,
                "image_count": gorsel_sayisi,
                # Metin yok ama görsel var => sayfa taranmış. Sıfır sihirli
                # sayı değil; "hiç metin yok" tam olarak budur.
                "needs_ocr": sayfa_satir_sayisi == 0 and gorsel_sayisi > 0,
            })
    return sayfalar, satirlar


def _text_lines(path: Path) -> tuple[list[dict], list[dict]]:
    """Düz metin ve Markdown.

    Konum/font bilgisi yok; sentetik değerler veriyoruz ki sonraki aşamalar
    formatı sorgulamak zorunda kalmasın. Başlık tespiti bu formatlarda
    metnin kendisine bakacak ('#', numaralı kalıplar).
    """
    ham = path.read_text(encoding="utf-8", errors="replace")
    satirlar = []
    for satir in ham.splitlines():
        metin = _normalize(satir)
        if not metin:
            continue
        satirlar.append({
            "page_no": 1,
            "text": metin,
            "size": 10.0,
            "bold": False,
            "bold_ratio": 0.0,
            "bbox": [0.0, 0.0, 0.0, 0.0],
        })
    sayfalar = [{
        "page_no": 1, "width": 0.0, "height": 0.0,
        "line_count": len(satirlar), "image_count": 0, "needs_ocr": False,
    }]
    return sayfalar, satirlar


def parse(path: str | Path) -> dict:
    """Belgeyi satırlara ayırır ve karakter offsetlerini hesaplar."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Dosya bulunamadı: {path}")

    uzanti = path.suffix.lower()
    if uzanti == ".pdf":
        sayfalar, satirlar = _pdf_lines(path)
    elif uzanti in (".txt", ".md", ".markdown"):
        sayfalar, satirlar = _text_lines(path)
    else:
        raise ValueError(
            f"Desteklenmeyen uzantı: {uzanti}. "
            f"Desteklenenler: {' '.join(config.SUPPORTED_EXTENSIONS)}"
        )

    # --- Offset'leri ATA ve tam metni SATIRLARDAN kur ---------------------
    # Sıra kritik: önce offset, sonra "\n".join. Tam metni başka bir yoldan
    # üretip satırları içinde aramak, kuralın bozulabileceği tek senaryo.
    parcalar = []
    offset = 0
    for i, satir in enumerate(satirlar):
        satir["line_no"] = i
        satir["char_start"] = offset
        satir["char_end"] = offset + len(satir["text"])
        parcalar.append(satir["text"])
        offset = satir["char_end"] + 1  # aradaki "\n"

    full_text = "\n".join(parcalar)

    return {
        "filename": path.name,
        "format": uzanti.lstrip("."),
        "page_count": len(sayfalar),
        "line_count": len(satirlar),
        "char_count": len(full_text),
        "text": full_text,
        "pages": sayfalar,
        "lines": satirlar,
    }


def parse_and_dump(path: str | Path) -> dict:
    """Parse eder ve 01_parse.json dökümünü yazar."""
    sonuc = parse(path)
    dokum.yaz(sonuc["filename"], "01_parse", {
        k: sonuc[k] for k in
        ("filename", "format", "page_count", "line_count", "char_count", "pages", "lines")
    })
    return sonuc


# ---------------------------------------------------------------------------
def dogrula(sonuc: dict) -> list[int]:
    """Değişmez kuralı HER satır için kontrol eder. Bozuk satırların no'su döner."""
    metin = sonuc["text"]
    return [
        s["line_no"] for s in sonuc["lines"]
        if metin[s["char_start"]:s["char_end"]] != s["text"]
    ]


def _report(hedef: str, goster: int = 8) -> None:
    sonuc = parse_and_dump(hedef)
    bozuk = dogrula(sonuc)
    puntolar = [s["size"] for s in sonuc["lines"]]

    print(f"\n\033[1m{sonuc['filename']}\033[0m  ({sonuc['format']})")
    print(f"  {sonuc['page_count']} sayfa · {sonuc['line_count']} satır · "
          f"{sonuc['char_count']:,} karakter")

    if bozuk:
        print(f"  offset kuralı: \033[91m{len(bozuk)} SATIR BOZUK\033[0m {bozuk[:5]}")
    else:
        print(f"  offset kuralı: \033[92mtamam\033[0m "
              f"({sonuc['line_count']} satırın hepsi doğrulandı)")

    ocr = [p["page_no"] for p in sonuc["pages"] if p["needs_ocr"]]
    if ocr:
        print(f"  \033[93mtaranmış sayfa (metin çıkmıyor): {ocr}\033[0m")

    if puntolar:
        # Gövde puntosu = en sık geçen. Başlık tespiti buna göre yapılacak.
        from collections import Counter
        sayim = Counter(puntolar)
        govde, adet = sayim.most_common(1)[0]
        kalin = sum(1 for s in sonuc["lines"] if s["bold_ratio"] > 0.9)
        print(f"  gövde puntosu: {govde} ({adet}/{len(puntolar)} satır) · "
              f"en büyük {max(puntolar)} · tamamen kalın satır: {kalin}")

    print(f"\n  \033[1milk {goster} satır\033[0m")
    print(f"  {'no':>4} {'s':>2} {'punto':>6} {'kalın':>6}  metin")
    for s in sonuc["lines"][:goster]:
        print(f"  {s['line_no']:>4} {s['page_no']:>2} {s['size']:>6} "
              f"{s['bold_ratio']:>6}  {s['text'][:64]}")

    yol = dokum.klasor(sonuc["filename"]) / "01_parse.json"
    print(f"\n  döküm: {yol}\n")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    _report(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8)
