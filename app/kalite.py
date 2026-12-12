"""Chunk kalite raporu — "iyi görünüyor" yerine sayı.

ÖLÇÜLEN İHLALLER
  madde_ihlali   chunk'ta iki ayrı yapısal birim var (en ağırı: chunk'ın
                 başlığı ikincisi için yanlış olur)
  baslik_gomulu  gövde başladıktan sonra gelen başlık
  sadece_baslik  gövdesi olmayan chunk
  kucuk          eşik altı boyut
  cumle_kirik    chunk cümle ortasından başlıyor
  liste_kirik    chunk liste maddesinin devam satırıyla başlıyor

Hedef: ağır ihlaller (ilk ikisi) sıfır. Diğerleri sıfırlanamaz ama izlenir.

    python -m app.kalite <dosya>    python -m app.kalite --hepsi
"""

from __future__ import annotations

import re
from pathlib import Path

from app import config
from app.chunk import chunk_file
from app.structure import _LISTE, _MADDE, _YAPISAL_ISARET

# Yeni bir yapısal birimin başlangıcı. MADDE bunun bir örneği, tek örneği değil:
# "Article II - ...", "Section 3:", "3.2 ..." aynı role sahip.
_NUMARA = re.compile(r"^(\d+(?:\.\d+)*)\.")
_MADDE_NO = re.compile(r"^(?:MADDE|Madde)\s*(\d+)", re.IGNORECASE)


def ayri_birimler(satirlar: list[str]) -> list[tuple]:
    """Chunk'taki BİRBİRİNDEN BAĞIMSIZ birimleri döner: [(soy, metin), ...]

    "5.5" ile "5.5.1" AYRI BİRİM DEĞİLDİR — ikincisi birincinin altıdır ve
    aynı chunk'ta bulunmaları doğru chunk'lamadır. Bunları ayrı saymak
    ölçütü şişiriyordu: denetim_raporu.pdf'te işaretlenen ihlallerin çoğu
    bir bölüm ile kendi alt bentleriydi.

    Bir birim, hiçbir öncekinin ALTI ya da ÜSTÜ değilse yeni sayılır.
    """
    kok: list[tuple] = []
    for ham in satirlar:
        x = ham.strip()
        if not _BIRIM_BASI.match(x):
            continue
        m = _NUMARA.match(x)
        if m:
            soy = tuple(int(p) for p in m.group(1).split("."))
        else:
            no = _MADDE_NO.match(x)
            soy = ("madde", int(no.group(1))) if no else (x[:20],)
        akraba = any(soy[:len(k)] == k or k[:len(soy)] == soy for k, _ in kok)
        if not akraba:
            kok.append((soy, x))
    return kok


_BIRIM_BASI = re.compile(
    r"^(MADDE|Madde)\s*\d+"
    r"|^[A-ZÇĞİÖŞÜ][A-Za-zÇĞİIÖŞÜçğıiöşü]{2,11}\s+([IVXLCDM]{1,7}|\d{1,3})\s*[-–—:.)]"
    r"|^\d+(\.\d+)*\.\s+\S")

# Cümlenin ortasından başlama işareti: küçük harf ya da bağlaç.
_KUCUK_BASLANGIC = re.compile(r"^[a-zçğıöşü]")
# Liste maddesinin DEVAM satırı: liste işareti yok ama küçük harfle başlıyor.
_DEVAM_SATIRI = re.compile(r"^[a-zçğıöşü]")


def _chunk_satirlari(c: dict, lines: list[dict]) -> list[dict]:
    """Chunk'ın karakter aralığına düşen satırlar (başlık bilgisiyle)."""
    return [s for s in lines if c["char_start"] <= s["char_start"] < c["char_end"]]


def denetle(chunks: list[dict], lines: list[dict]) -> dict:
    ihlaller = {k: [] for k in
                ("madde_ihlali", "baslik_gomulu", "sadece_baslik",
                 "kucuk", "cumle_kirik", "liste_kirik")}

    for c in chunks:
        if c.get("kind") != "body":
            continue
        satirlar = c["text"].split("\n")
        idx = c["chunk_index"]

        # Chunk'ta kaç ayrı yapısal birim var? "İlk satırdan sonra birim
        # başlıyorsa ihlal" demek yanlış olurdu: chunk meşru biçimde başlık
        # satırlarıyla başlayıp kendi maddesine geçer. İhlal, İKİ AYRI
        # birimin aynı chunk'ta bulunmasıdır.
        birimler = ayri_birimler(satirlar)
        if len(birimler) >= 2:
            ihlaller["madde_ihlali"].append(
                {"chunk": idx, "adet": len(birimler), "metin": birimler[1][1][:70]})

        # 2. Gövdesi yok mu?
        if len(c["text"].strip()) < 40:
            ihlaller["sadece_baslik"].append({"chunk": idx, "metin": c["text"][:40]})

        # 3. Boyut
        if len(c["text"]) < config.CHUNK_MIN_CHARS:
            ihlaller["kucuk"].append({"chunk": idx, "boyut": len(c["text"])})

        # 4/5. Başlangıç bütünlüğü
        ilk = satirlar[0].strip()
        if _KUCUK_BASLANGIC.match(ilk):
            hedef = "liste_kirik" if _LISTE.match(ilk) else "cumle_kirik"
            ihlaller[hedef].append({"chunk": idx, "metin": ilk[:70]})

    return ihlaller


def denetle_baslik_gomulu(chunks: list[dict], lines: list[dict]) -> list[dict]:
    """Chunk'ın GÖVDESİNDEN SONRA başlık satırı var mı?

    Baştaki başlık bloğu meşrudur — chunk kendi başlığıyla başlar. İhlal,
    gövde başladıktan SONRA gelen başlıktır: orada yeni bir bölüm açılmış
    demektir ve chunk'ın etiketi o noktadan sonrası için yanlıştır.
    """
    out = []
    for c in chunks:
        if c.get("kind") != "body":
            continue
        govde_gorulmus = False
        gomulu = 0
        for s in _chunk_satirlari(c, lines):
            if s.get("is_heading"):
                if govde_gorulmus:
                    gomulu += 1
            else:
                govde_gorulmus = True
        if gomulu:
            out.append({"chunk": c["chunk_index"], "adet": gomulu})
    return out


def rapor(path: Path) -> dict:
    from app.structure import detect
    belge, chunks, _ = chunk_file(path)
    st = detect(belge["lines"])
    ih = denetle(chunks, st["lines"])
    ih["baslik_gomulu"] = denetle_baslik_gomulu(chunks, st["lines"])
    govde = [c for c in chunks if c.get("kind") == "body"]
    return {"filename": belge["filename"], "chunk_count": len(chunks),
            "body_count": len(govde), "ihlaller": ih}


# ---------------------------------------------------------------------------
_AGIR = ("madde_ihlali", "baslik_gomulu")


def _yazdir(r: dict, ayrinti: bool = False) -> None:
    ih = r["ihlaller"]
    agir = sum(len(ih[k]) for k in _AGIR)
    renk = "\033[92m" if agir == 0 else "\033[91m"
    print(f"\n\033[1m{r['filename']}\033[0m — {r['chunk_count']} chunk")
    for k, v in ih.items():
        isaret = ("\033[91m✗\033[0m" if v and k in _AGIR else
                  "\033[93m•\033[0m" if v else "\033[92m✓\033[0m")
        print(f"   {isaret} {k:<16} {len(v)}")
    print(f"   {renk}ağır ihlal: {agir}\033[0m")
    if ayrinti:
        for k in _AGIR:
            for x in ih[k][:6]:
                print(f"      {k}: #{x['chunk']} — {x.get('metin', x)}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)

    if sys.argv[1] == "--hepsi":
        print(f"\n  {'belge':<24} {'chunk':>6} {'MADDE':>7} {'başlık':>7} "
              f"{'küçük':>6} {'cümle':>6} {'liste':>6}")
        print("  " + "-"*68)
        toplam_agir = 0
        for yol in sorted(config.UPLOADS_DIR.iterdir()):
            if yol.suffix.lower() not in config.SUPPORTED_EXTENSIONS:
                continue
            r = rapor(yol); ih = r["ihlaller"]
            agir = len(ih["madde_ihlali"]) + len(ih["baslik_gomulu"])
            toplam_agir += agir
            v = lambda k: (f"\033[91m{len(ih[k])}\033[0m" if ih[k] and k in _AGIR
                           else str(len(ih[k])))
            print(f"  {yol.name[:23]:<24} {r['chunk_count']:>6} "
                  f"{v('madde_ihlali'):>16} {v('baslik_gomulu'):>16} "
                  f"{len(ih['kucuk']):>6} {len(ih['cumle_kirik']):>6} "
                  f"{len(ih['liste_kirik']):>6}")
        print(f"\n  \033[1mTOPLAM AĞIR İHLAL: {toplam_agir}\033[0m\n")
    else:
        _yazdir(rapor(Path(sys.argv[1])), ayrinti=True)
