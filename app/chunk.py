"""Parçalama (chunking).

DEĞİŞMEZ KURAL:  temiz_metin[char_start:char_end] == chunk["text"]
Chunk'lar metin dilimlenerek üretilir, offset biriktirilerek değil.

DÖRT İLKE
1. Sınırı yapı belirler, karakter sayısı değil. Boyut yalnızca "ne zaman
   bölmeye başlayalım" sorusunu cevaplar.
2. Zincir asla yalan söylemez. Chunk iki bölüme yayılırsa başlığı ikisinin
   ortak atasına düşer.
3. Örtüşme yalnızca boyut sınırının zorladığı bölmelerde uygulanır.
4. Künye aranabilir kalır: temizlikte silinen doküman numarası sentetik bir
   chunk olarak geri eklenir.

    python -m app.chunk <dosya>
"""

from __future__ import annotations

import re
from pathlib import Path

from app import config, dokum
from app.clean import _imza, clean_file
from app.structure import detect

# Cümle sonu işaretleri — bölme noktası tercihinde kullanılır.
_CUMLE_SONU = re.compile(r"[.!?:;]$")
# Yeni bir liste maddesi başlıyor mu ("a)", "(2)", "•")
_LISTE_BASI = re.compile(r"^(\(\d+\)|\d+\)|[a-zçğıöşü]\)|[•▪◦])")

# Tanım maddesi: kısa bir etiket + iki nokta + açıklama.
#   "Staj yeri/iş yeri: Öğrencinin staj yaptığı ... kurumunu,"
#   "Danışman: Enstitüye kayıtlı öğrenciye ... öğretim üyesini,"
# Bunlar "a)" gibi bir işaret taşımaz ama her biri BAĞIMSIZ bir birimdir;
# aralarından bölmek güvenlidir, ortalarından bölmek cümleyi keser.
# ÖLÇÜLMÜŞ VAKA (staj_yonergesi.pdf): bu kural olmadan bölme "iyi nokta"
# sayılmıyordu, örtüşme devreye giriyor ve chunk'ı madde ORTASINDAN
# başlatıyordu ("yürütülmesinden sorumlu öğretim elemanını,").
_TANIM_MADDESI = re.compile(r"^[^:\n]{2,60}:\s+\S")


_BIRIM_ADI = re.compile(
    r"^((?:MADDE|Madde)\s*\d+"
    r"|[A-ZÇĞİÖŞÜ][A-Za-zÇĞİIÖŞÜçğıiöşü]{2,11}\s+(?:[IVXLCDM]{1,7}|\d{1,3})"
    r"|§\s*\d+"
    r"|\d+(?:\.\d+)*)")


def _birim_adi(satirlar: list[dict]) -> str:
    """Chunk'ın ait olduğu yapısal birimin adı ("MADDE 13"). Yoksa boş."""
    for s in satirlar:
        if s.get("is_boundary"):
            m = _BIRIM_ADI.match(s["text"].strip())
            if m:
                return " ".join(m.group(1).split())
    return ""


def _ortak_ata(a: tuple, b: tuple) -> tuple:
    """İki başlık zincirinin ortak öneki. İlke 2'nin uygulaması."""
    ortak = []
    for x, y in zip(a, b):
        if x != y:
            break
        ortak.append(x)
    return tuple(ortak)


def _bolme_puani(satirlar: list[dict], i: int) -> int:
    """i. satırdan ÖNCE bölmek ne kadar iyi? Büyük = daha iyi.

    Sıralama gerekçesi: yapı sunduğu sınır, cümle sınırından iyidir; cümle
    sınırı da rastgele bir satır sınırından iyidir.
    """
    s = satirlar[i]
    if s["is_heading"]:
        return 4
    if s["is_boundary"]:            # MADDE
        return 3
    if _LISTE_BASI.match(s["text"]) or _TANIM_MADDESI.match(s["text"]):
        return 2                    # yeni liste ya da tanım maddesi
    if i > 0 and _CUMLE_SONU.search(satirlar[i - 1]["text"]):
        return 1                    # önceki satır cümleyi bitirmiş
    return 0                        # cümle ortası — son çare


# Aynı tablo satırındaki hücreler dikey olarak hizalıdır (±3 pt).
_SATIR_TOLERANSI = 3.0


def _kunye_satirlari(silinen: list[dict]) -> list[str]:
    """Header TABLOSUNU satır satır geri kurar ve etiketleri değerlerle eşler.

    SORUN — ölçülmüş vaka: künye chunk'ı silinen satırları okuma sırasında
    düz liste olarak yazıyordu:
        Doküman No / Yayın Tarihi / Rev. No / Sayfa No      <- etiket satırı
        KYS-YN-17 / 30.04.2014 / 4 / 14.08.2025 / 1 / 7     <- değer satırı
    Etiketle değer arasındaki bağ kayboluyordu. Model "Doküman No KYS-YN-17"
    diye doğru bir çıkarım yapıyor ama bu dizgi metinde YOK; doğrulama onu
    reddediyor ve sistem cevap bildiği hâlde çekimser kalıyordu.

    ÇÖZÜM — koordinat verisi zaten elimizde. Aynı tablo satırındaki hücreler
    dikey olarak hizalıdır; y'ye göre gruplayınca tablo satırları geri gelir.
    Ardışık iki satırın hücre sayısı eşitse bunlar etiket/değer satırlarıdır
    ve eşleştirilir. Belgeye özel hiçbir kelime kullanılmıyor.
    """
    kutulu = [r for r in silinen if r.get("bbox")]
    if not kutulu:
        return [r["text"] for r in silinen]

    # y'ye göre satırlara grupla (sayfa sınırlarına saygı göstererek)
    satirlar: list[list[str]] = []
    son_y = son_sayfa = None
    for r in sorted(kutulu, key=lambda x: (x["page_no"], x["bbox"][1], x["bbox"][0])):
        y, sayfa = r["bbox"][1], r["page_no"]
        if son_y is None or sayfa != son_sayfa or abs(y - son_y) > _SATIR_TOLERANSI:
            satirlar.append([])
        satirlar[-1].append(r["text"])
        son_y, son_sayfa = y, sayfa

    # Aynı içeriğe sahip tekrar eden tablo satırlarını tekille
    gorulen, tekil = set(), []
    for sat in satirlar:
        imza = "|".join(_imza(h) for h in sat)
        if imza not in gorulen:
            gorulen.add(imza)
            tekil.append(sat)

    # Eşit hücreli ardışık satır çifti = etiket satırı + değer satırı
    out, i = [], 0
    while i < len(tekil):
        if (i + 1 < len(tekil) and len(tekil[i]) == len(tekil[i + 1])
                and len(tekil[i]) > 1):
            out += [f"{e}: {d}" for e, d in zip(tekil[i], tekil[i + 1])]
            i += 2
        else:
            out.append(" ".join(tekil[i]))
            i += 1
    return out


def _kunye_chunk(belge: dict, baslik: str | None) -> dict | None:
    """Temizlikte silinen künye satırlarından aranabilir bir chunk kurar."""
    satirlar = []
    if baslik:
        satirlar.append(baslik)
    satirlar += _kunye_satirlari(belge.get("removed", []))
    satirlar.append(f"Dosya adı: {belge['filename']}")

    if len(satirlar) < 3:   # başlık + dosya adı = bilgi yok sayılır
        return None
    # Künye chunk'ı yalnızca değerleri listeliyordu ("İD.PRO.01"); kullanıcı
    # "doküman numarası" diye arayınca eşleşmiyordu. Bu satır ne içerdiğini
    # söyler — uydurma değil, açıklama.
    aciklama = ("Bu bölüm belgenin künye bilgilerini içerir: doküman numarası, "
                "doküman kodu, revizyon numarası, yayın tarihi, belge adı.")
    return {
        "chunk_index": 0,
        "text": "Belge Künyesi\n" + aciklama + "\n" + "\n".join(satirlar[:20]),
        "heading": "Belge Künyesi",
        "page_start": 1, "page_end": 1,
        "char_start": 0, "char_end": 0,
        "clean_start": True,
        "kind": "metadata",
    }


def _chunk_kur(satirlar: list[dict], metin: str, index: int,
               temiz_baslangic: bool) -> dict:
    bas, son = satirlar[0]["char_start"], satirlar[-1]["char_end"]
    zincir = list(satirlar[0]["chain"])
    # Chunk bir listenin ORTASINDAN başlıyorsa gövde cümlesini zincire ekle;
    # yoksa "i) İntihal: ..." diye başlayan chunk neyin listesi olduğunu
    # kaybeder. Metne eklenmiyor — offset kuralı korunuyor.
    govde = satirlar[0].get("list_stem")
    if govde and govde not in zincir:
        zincir.append(govde)
    return {
        "chunk_index": index,
        "text": metin[bas:son],
        # Zincir chunk'ın BAŞLADIĞI yerdeki zincirdir — chunk o bağlamda okunur.
        "heading": " > ".join(zincir),
        "page_start": satirlar[0]["page_no"],
        "page_end": satirlar[-1]["page_no"],
        "char_start": bas,
        "char_end": son,
        # Bu chunk yapısal bir sınırda mı başladı? Örtüşme kararı buna bakar.
        "clean_start": temiz_baslangic,
        # Bu chunk bir BAŞLIK satırıyla mı başlıyor? Birleştirme buna bakar:
        # başlıkla başlayan bir chunk bir öncekine eklenirse başlık chunk'ın
        # ORTASINDA gömülü kalır ve chunk'ın kendi başlığı, o başlıktan
        # sonraki içerik için yanlış olur.
        "starts_with_heading": bool(satirlar[0].get("is_heading")),
        # Yapısal birimle başlayan chunk bir öncekine EKLENEMEZ: iki ayrı
        # madde tek parçada birleşirse ikincisinin kimliği kaybolur.
        "starts_with_boundary": bool(satirlar[0].get("is_boundary")),
        # Bu chunk hangi birime ait? ("MADDE 13", "Article II") — metadata'ya
        # gider; retrieval yapısal filtre için kullanabilir.
        "unit": _birim_adi(satirlar),
        # Chunk'ın İÇİNDEKİ sınır satırı sayısı. Birleştirme buna bakar:
        # `unit` doluluğuna bakmak yetmiyordu, çünkü başlıkla başlayan
        # birimsiz bir chunk bir madde yutunca boş birimi miras alıyor ve
        # yutmaya devam edebiliyordu (ölçülmüş vaka: tek chunk'ta 3 madde).
        "birim_sayisi": sum(1 for x in satirlar if x.get("is_boundary")),
        "kind": "body",
    }


def _birim_boylari(satirlar: list[dict]) -> dict[int, int]:
    """Her satır indeksi -> ait olduğu yapısal birimin toplam karakter boyu.

    Bölme kararını verirken birimin TAMAMININ ne kadar tuttuğunu bilmek
    gerekiyor; akış hâlinde bilinemez, bu yüzden önceden hesaplanır.
    Sınır satırından önceki satırlar (giriş, künye) haritada yer almaz.
    """
    sinir = [i for i, l in enumerate(satirlar) if l.get("is_boundary")]
    uclar = sinir + [len(satirlar)]
    boy: dict[int, int] = {}
    for k, bas in enumerate(sinir):
        son = uclar[k + 1]
        n = satirlar[son - 1]["char_end"] - satirlar[bas]["char_start"]
        for i in range(bas, son):
            boy[i] = n
    return boy


def _bol(satirlar: list[dict], metin: str) -> list[dict]:
    chunks: list[dict] = []
    tampon: list[dict] = []
    temiz = True

    def boyut() -> int:
        return tampon[-1]["char_end"] - tampon[0]["char_start"] if tampon else 0

    def bosalt(sonraki_temiz: bool = True) -> None:
        nonlocal temiz
        if tampon:
            chunks.append(_chunk_kur(tampon, metin, len(chunks), temiz))
            tampon.clear()
        temiz = sonraki_temiz

    birim_boy = _birim_boylari(satirlar)

    for idx, satir in enumerate(satirlar):
        # Başlık zinciri değişince ve yapısal birim sınırında HER ZAMAN böl.
        # Boyut hedefi esnek, yapısal sınır katıdır: bu kural olmadan 12
        # belgede 145 ağır ihlal vardı (chunk ortasında yeni madde başlıyor).
        # Tamponda gövde yoksa bölme — yoksa öksüz başlık chunk'ı çıkar
        # ("Dayanak", 7 karakter); başlık ardından gelen birime aittir.
        govde_var = any(not s.get("is_heading") for s in tampon)
        if tampon and govde_var and (satir["chain"] != tampon[-1]["chain"]
                                     or satir.get("is_boundary")):
            bosalt(sonraki_temiz=True)

        tampon.append(satir)
        # MADDE BAZLI MOD: satır, tavana sığan bir yapısal birime aitse hedef
        # boyut uygulanmaz — birim bütün kalır. Bölünmüş bir madde bağlamda
        # iki ayrı hüküm gibi görünüyor ve model onları birleştiremiyordu
        # (ölçülmüş vaka: MADDE 3 tanım listesi, "ifade eder." yüklemi ayrı
        # parçada kalınca cevap yarım cümle çıkıyordu).
        n = birim_boy.get(idx, 0)
        hedef = (config.UNIT_MAX_CHARS if 0 < n <= config.UNIT_MAX_CHARS
                 else config.CHUNK_TARGET_CHARS)
        if boyut() < hedef:
            continue

        # Hedefe ulaşıldı — geriye doğru EN İYİ bölme noktasını ara.
        en_iyi_i, en_iyi_puan = len(tampon), -1
        for i in range(len(tampon) - 1, 0, -1):
            if tampon[i - 1]["char_end"] - tampon[0]["char_start"] < config.CHUNK_MIN_CHARS:
                break  # bu noktadan böl(ün)mek chunk'ı fazla küçültür
            puan = _bolme_puani(tampon, i)
            if puan > en_iyi_puan:
                en_iyi_i, en_iyi_puan = i, puan
            if puan == 4:
                break  # başlıktan iyisi yok, aramayı uzatma

        kalan = tampon[en_iyi_i:]
        del tampon[en_iyi_i:]
        # puan >= 1 => yapı ya da cümle sınırı bulundu, bağlam kaybı yok
        bosalt(sonraki_temiz=en_iyi_puan >= 1)
        tampon.extend(kalan)

        # Sert üst sınır: yapı hiçbir sınır sunmasa bile taşma olmaz
        while boyut() > max(hedef, config.CHUNK_MAX_CHARS) and len(tampon) > 1:
            kalan = tampon[-1:]
            del tampon[-1:]
            bosalt(sonraki_temiz=False)
            tampon.extend(kalan)

    bosalt()
    return chunks


def _kucukleri_birlestir(chunks: list[dict], metin: str) -> list[dict]:
    """Bitişik küçük chunk'ları birleştirir. Zincir ORTAK ATAYA düşer (İlke 2)."""
    if not chunks:
        return chunks

    # TAM BÖLÜM mü, yoksa bölünme ARTIĞI mı?
    # Zinciri hem öncekinden hem sonrakinden farklıysa bu chunk bir bölümün
    # TAMAMIDIR. Aynıysa, o bölüm boyut sınırından parçalanmış demektir ve
    # bu chunk bir artıktır.
    #
    # Ayrım neden önemli (ölçülmüş vaka, staj_yonergesi.pdf):
    #   "Tanımlar" bölümü 2000+ karakter, üçe bölünmüş. Son parça 271 karakter.
    #   Küçük olmasının sebebi bölümün küçüklüğü DEĞİL, artık olması.
    #   O artığın bir SONRAKİ bölümle birleşmesi, chunk'ın ortasına başlık
    #   gömüyor ve zinciri üst bölüme düşürüyordu.
    # Buna karşılık gerçekten küçük iki KARDEŞ bölüm ("3.1 Amaç" + "3.2 Kapsam",
    # her biri tek chunk) birleşmelidir — yoksa 100 karakterlik, retrieval'da
    # işe yaramayan parçalar kalıyor (denetim_raporu.pdf'te 27 tane olmuştu).
    for i, c in enumerate(chunks):
        onceki_ayni = i > 0 and chunks[i - 1]["heading"] == c["heading"]
        sonraki_ayni = i + 1 < len(chunks) and chunks[i + 1]["heading"] == c["heading"]
        c["tam_bolum"] = not onceki_ayni and not sonraki_ayni

    out = [chunks[0]]
    for cur in chunks[1:]:
        onceki = out[-1]
        kucuk = min(len(onceki["text"]), len(cur["text"])) < config.CHUNK_MIN_CHARS
        sigar = (cur["char_end"] - onceki["char_start"]) <= config.CHUNK_TARGET_CHARS
        bitisik = cur["char_start"] >= onceki["char_end"]
        onceki_z = tuple(onceki["heading"].split(" > ")) if onceki["heading"] else ()
        cur_z = tuple(cur["heading"].split(" > ")) if cur["heading"] else ()
        ata = _ortak_ata(onceki_z, cur_z)

        # EBEVEYN-ÇOCUK: öncekinin zinciri, sonrakinin zincirinin ÖNEKİ.
        # Gövdesiz kalmış bir üst başlık ("İKİNCİ BÖLÜM", 12 karakter) altındaki
        # ilk bölümle birleşmelidir — kardeş değil, ebeveynidir. Bu durumda
        # başlık ortak ataya DÜŞMEZ, çocuğun zinciri korunur; çünkü içeriğin
        # tamamı çocuğa aittir.
        ebeveyn_cocuk = ata == onceki_z and len(cur_z) > len(onceki_z)
        # Ortak ata yoksa parçalar belgenin farklı yerlerinden; birleşmez.
        # ÖLÇÜLMÜŞ VAKA (staj_yonergesi.pdf chunk #4): "Tanımlar" bölümünün
        # boyut sınırından kalan 271 karakterlik ARTIĞI, bir sonraki bölümle
        # ("İlgili Dokümanlar") birleşti. Küçük olmasının sebebi bölümün
        # küçüklüğü değil, bölünmenin artığı olmasıydı. Sonuçta chunk'ın
        # ortasında gömülü bir başlık kaldı.
        # Farklı bölümler ancak İKİSİ DE tam bölümse birleşebilir.
        kardes_birlesebilir = onceki.get("tam_bolum") and cur.get("tam_bolum")
        # İki ayrı yapısal birim asla birleşmez (MADDE 20 + MADDE 21 yasak).
        # `unit` üzerinden bakılır: bir madde chunk'ı kendi başlık satırıyla
        # başlayabilir, o zaman sınırla başlamış görünmez ama birimdir.
        iki_birim = (onceki.get("birim_sayisi", 0)
                     + cur.get("birim_sayisi", 0)) > 1
        if (kucuk and sigar and bitisik and ata and not iki_birim
                and (ebeveyn_cocuk or not cur.get("starts_with_heading")
                     or kardes_birlesebilir)):
            out[-1] = {
                **onceki,
                "text": metin[onceki["char_start"]:cur["char_end"]],
                "heading": " > ".join(cur_z if ebeveyn_cocuk else ata),
                "char_end": cur["char_end"],
                "page_end": cur["page_end"],
                # Birim bilgisi kaybolmasın: önceki birimsizse sonrakinin
                # birimi geçerlidir.
                "unit": onceki.get("unit") or cur.get("unit", ""),
                "birim_sayisi": (onceki.get("birim_sayisi", 0)
                                 + cur.get("birim_sayisi", 0)),
            }
        else:
            out.append(cur)
    for n, c in enumerate(out):
        c["chunk_index"] = n
    return out


def _ortusme_ekle(chunks: list[dict], metin: str) -> list[dict]:
    """İLKE 3 — yalnızca zorlanan bölmelerde örtüşme."""
    pay = config.CHUNK_OVERLAP_CHARS
    if pay <= 0:
        return chunks
    for c in chunks:
        if c["clean_start"] or c["kind"] != "body" or c["char_start"] == 0:
            continue
        hedef = max(0, c["char_start"] - pay)
        # Kelimeyi ortadan bölme: geriye kaydırılan başlangıcı satır/kelime
        # başına hizala. Chunk metni kullanıcıya KANIT olarak gösterilecek.
        pencere = metin[hedef:c["char_start"]]
        kayma = pencere.find("\n")
        yeni = hedef + kayma + 1 if kayma != -1 else hedef + (
            pencere.find(" ") + 1 if " " in pencere else 0)
        if yeni < c["char_start"]:
            c["char_start"] = yeni
            c["text"] = metin[yeni:c["char_end"]]
    return chunks


def _birimi_devral(chunks: list[dict]) -> list[dict]:
    """Bölünmüş bir birimin devamına birim adını taşır.

    `_birim_adi` yalnızca chunk'ın İÇİNDEKİ sınır satırına bakar. Uzun bir
    madde ikiye bölündüğünde ikinci parçada o satır bulunmaz ve `unit` boş
    kalır. Sonuç: aynı maddenin iki yarısı bağlamda farklı kimlikle görünür,
    model onları tek bir hükmün parçası olarak birleştiremez.

    ÖLÇÜLMÜŞ VAKA (8.5.22756.pdf, MADDE 3): tanım listesi ikiye bölünmüş;
    ilk parça `unit="MADDE 3"`, listeyi bitiren "ifade eder." yüklemini taşıyan
    ikinci parça `unit=""`. "AKTS nedir?" cevabı yarım cümle kalıyordu.

    Devralma yalnız başlık zinciri uyumluysa yapılır. Zincir saparsa parça
    artık o maddenin devamı değildir (araya yeni bir bölüm girmiştir).
    """
    aktif = zincir = ""
    for c in chunks:
        if c["kind"] != "body":
            continue
        z = c.get("heading") or ""
        if c.get("unit"):
            aktif, zincir = c["unit"], z
        elif aktif and (z.startswith(zincir) or zincir.startswith(z)):
            c["unit"] = aktif
        else:
            aktif = zincir = ""
    return chunks


def chunk_document(belge: dict) -> tuple[list[dict], dict]:
    st = detect(belge["lines"])
    metin = belge["text"]
    chunks = _birimi_devral(_ortusme_ekle(
        _kucukleri_birlestir(_bol(st["lines"], metin), metin), metin))

    ilk_baslik = next((s.get("heading_text", s["text"]) for s in st["lines"]
                       if s["is_heading"] and "merged_into" not in s), None)
    kunye = _kunye_chunk(belge, ilk_baslik)
    if kunye:
        for c in chunks:
            c["chunk_index"] += 1
        chunks.insert(0, kunye)
    return chunks, st


def chunk_file(path: str | Path) -> tuple[dict, list[dict], dict]:
    belge = clean_file(path)
    chunks, st = chunk_document(belge)
    dokum.yaz(belge["filename"], "03_chunk", {
        "filename": belge["filename"],
        "chunk_count": len(chunks),
        "heading_count": st["heading_count"],
        "no_structure": st["no_structure"],
        "signals": st["signals"],
        "chunks": chunks,
    })
    return belge, chunks, st


def dogrula(belge: dict, chunks: list[dict]) -> list[int]:
    """Değişmez kuralı her gövde chunk'ı için kontrol eder."""
    metin = belge["text"]
    return [c["chunk_index"] for c in chunks if c["kind"] == "body"
            and metin[c["char_start"]:c["char_end"]] != c["text"]]


# ---------------------------------------------------------------------------
def _report(hedef: str, goster: int = 6) -> None:
    belge, chunks, st = chunk_file(hedef)
    bozuk = dogrula(belge, chunks)
    govde = [c for c in chunks if c["kind"] == "body"]
    boy = [len(c["text"]) for c in govde]

    print(f"\n\033[1m{belge['filename']}\033[0m")
    print(f"  {belge['page_count']} sayfa · {belge['char_count']:,} karakter · "
          f"\033[1m{len(chunks)} chunk\033[0m ({st['heading_count']} başlık)")
    if boy:
        kucuk = sum(1 for b in boy if b < config.CHUNK_MIN_CHARS)
        buyuk = sum(1 for b in boy if b > config.CHUNK_MAX_CHARS)
        print(f"  boyut: en küçük {min(boy)} · ortanca {sorted(boy)[len(boy)//2]} · "
              f"en büyük {max(boy)}  (eşik altı {kucuk}, üst sınır aşan {buyuk})")
    zorlanan = sum(1 for c in govde if not c["clean_start"])
    print(f"  yapısal bölme: {len(govde)-zorlanan}/{len(govde)} · "
          f"zorlanan (örtüşmeli): {zorlanan}")
    print(f"  offset kuralı: " + ("\033[92mtamam\033[0m" if not bozuk
                                  else f"\033[91m{bozuk} BOZUK\033[0m"))

    print(f"\n  \033[1milk {goster} chunk\033[0m")
    for c in chunks[:goster]:
        etiket = "" if c["kind"] == "body" else " \033[95m[künye]\033[0m"
        print(f"\n  \033[1m#{c['chunk_index']}\033[0m  s{c['page_start']}"
              f"{'' if c['page_end']==c['page_start'] else '-'+str(c['page_end'])} · "
              f"{len(c['text'])} krk · [{c['char_start']}:{c['char_end']}]"
              f"{'' if c['clean_start'] else ' \033[93m~zorlanan\033[0m'}{etiket}")
        print(f"    \033[94m{c['heading'][:74] or '(başlıksız)'}\033[0m")
        print(f"    {c['text'].replace(chr(10),' ')[:150]}…")
    print(f"\n  döküm: {dokum.klasor(belge['filename']) / '03_chunk.json'}\n")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    _report(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6)
