"""Hibrit arama: dense + BM25 + başlık -> RRF -> çeşitlilik kotası.

Dense embedding anlam yakalar, birebir terimi kaçırır. "İD.PRO.01" gibi kod
ve kısaltmalar anlam taşımaz; dizgi olarak eşleşmeleri gerekir.

RRF skorlara değil SIRALARA bakar, iki aramanın ölçek uyumsuzluğunu çözer.

ÇEŞİTLİLİK KOTASI: aynı bölümden en fazla N parça. Kotasız, cevabı üç ayrı
bölümde farklı olan bir soruda beş parçanın beşi de tek bölümden gelebiliyor
ve model tek cevap varmış gibi yazıyor.

    python -m app.search "sorunuz"
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from app import config
from app.embed import embed_query
from app.store import get_collection

# --- Tokenizasyon ----------------------------------------------------------
# Sorgu ve belge AYNI şekilde parçalanmalı, yoksa eşleşme sessizce kaybolur.
# ASCII katlama şart: kullanıcı "disiplin cezasi" yazdığında da eşleşmeli.
_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Küçültmeden ÖNCE ASCII'ye indirger.

    Ters sırada Python'ın .lower()'ı "İ"yi iki karaktere çeviriyor
    (i + U+0307) ve `[a-z0-9]+` o noktada kesiliyordu: "İş" -> ['i', 's'].
    Türkçede "İ" ile başlayan kelime çok (İş, İç, İdari, İktisadi) ve
    hepsi BM25 indeksinde tek harflere dağılıyordu.
    """
    return _TOKEN.findall(text.translate(_ASCII).lower())


class BM25:
    """Bellek içi BM25 indeksi.

    Class olmasının sebebi gerçek STATE: indeks bir kez kurulur, çok kez
    sorgulanır. (Boru hattının geri kalanı düz fonksiyon + dict.)

    k1 terim frekansının doyma hızını, b belge uzunluğu normalizasyonunu
    belirler. Literatür varsayılanları korundu — bu korpusta ayar yapmayı
    gerektiren bir ölçüm yok ve kanıtsız sabit ayarlamak bu depoda
    kaçınılan bir şey.
    """

    K1, B = 1.5, 0.75

    def __init__(self, ids: list[str], texts: list[str]) -> None:
        self.ids = ids
        self.dokumanlar = [tokenize(t) for t in texts]
        self.uzunluklar = [len(d) for d in self.dokumanlar]
        self.ort_uzunluk = sum(self.uzunluklar) / len(self.dokumanlar) if self.dokumanlar else 0
        self.frekans = [Counter(d) for d in self.dokumanlar]
        gecen: Counter = Counter()
        for d in self.dokumanlar:
            gecen.update(set(d))
        n = len(self.dokumanlar)
        self.idf = {
            terim: math.log(1 + (n - adet + 0.5) / (adet + 0.5))
            for terim, adet in gecen.items()
        }

    def search(self, query: str, k: int,
               belgeler: set[str] | None = None) -> list[tuple[str, float]]:
        """En iyi k parça. `belgeler` verilirse yalnız o belgelerin parçaları.

        Filtre KIRPMADAN ÖNCE uygulanmalı. Ölçülmüş hata (15.09): önce bütün
        korpusun ilk 40'ı alınıp sonra belgeye göre süzülüyordu; seçili
        belgenin skoru düşük ama doğru parçası (yandal MADDE 7, 0.67) o 40'a
        giremediği için BM25 katkısını tamamen kaybediyor, bağlamda K1'den
        K3'e düşüyordu.
        """
        terimler = tokenize(query)
        skorlar = defaultdict(float)
        for terim in terimler:
            idf = self.idf.get(terim)
            if idf is None:
                continue
            for i, frek in enumerate(self.frekans):
                if belgeler is not None and self.ids[i].split(":", 1)[0] not in belgeler:
                    continue
                tf = frek.get(terim, 0)
                if not tf:
                    continue
                norm = 1 - self.B + self.B * self.uzunluklar[i] / (self.ort_uzunluk or 1)
                skorlar[i] += idf * tf * (self.K1 + 1) / (tf + self.K1 * norm)
        en_iyi = sorted(skorlar.items(), key=lambda x: -x[1])[:k]
        return [(self.ids[i], s) for i, s in en_iyi]


_bm25: BM25 | None = None
_bm25_imza: int | None = None


def _get_bm25():
    """BM25 indeksini kurar; depo değiştiyse yeniden kurar."""
    global _bm25, _bm25_imza
    kayit = get_collection()
    imza = kayit.count()
    if _bm25 is None or _bm25_imza != imza:
        hepsi = kayit.get(include=["documents", "metadatas"])
        # BM25 metni = başlık + gövde. Başlık terimleri de aranabilir olmalı
        # ("Tanımlar", "Başvuru ve kabul" doğrudan sorgulanabiliyor).
        metinler = [f"{m.get('heading','')} {m.get('unit','')} {d}"
                    for m, d in zip(hepsi["metadatas"], hepsi["documents"])]
        _bm25, _bm25_imza = BM25(hepsi["ids"], metinler), imza
    return _bm25


_baslik: BM25 | None = None
_baslik_imza: int | None = None
_son_halka: dict[str, set[str]] = {}


def _get_baslik_bm25():
    """Yalnızca BAŞLIK ZİNCİRİ üzerinde kurulan ayrı bir BM25 indeksi.

    NEDEN AYRI — ölçülmüş vaka (14.09): "staj süreçleri nedir" sorusunda
    belgede tam o adı taşıyan MADDE 17 bağlama hiç girmedi. Başlık gömülen
    metnin başına zaten ekleniyor (embed.embedding_text) ama bir bölümün 11
    parçası AYNI üst başlığı taşıdığı için önek hepsini eşit yukarı çekiyor.
    Gövdeye karışan başlık aranabilir bir alan değil.

    Birim de eklenir; "MADDE 17 ne diyor" gibi doğrudan atıflar için.
    Her parçanın SON halkasının kelimeleri ayrıca tutulur (bkz. kapsama).
    """
    global _baslik, _baslik_imza, _son_halka
    kayit = get_collection()
    imza = kayit.count()
    if _baslik is None or _baslik_imza != imza:
        hepsi = kayit.get(include=["metadatas"])
        metinler = [f"{m.get('heading', '')} {m.get('unit', '')}"
                    for m in hepsi["metadatas"]]
        _son_halka = {cid: set(tokenize((m.get("heading") or "").split(" > ")[-1]))
                      for cid, m in zip(hepsi["ids"], hepsi["metadatas"])}
        _baslik, _baslik_imza = BM25(hepsi["ids"], metinler), imza
    return _baslik


def baslik_kapsamasi(soru: str, halka: set[str]) -> float:
    """Parçanın kendi başlığındaki kelimelerin kaçta kaçı soruda geçiyor."""
    return len(halka & set(tokenize(soru))) / len(halka) if halka else 0.0


def _baslik_sirasi(q: str, kac: int,
                   belgeler: set[str] | None = None) -> list[tuple[str, float]]:
    """Başlık yalnızca soru onu ADIYLA anıyorsa füzyona girer.

    Başlık kaba bir sinyal: ya kullanıcı bölümü adıyla sormuştur ya da
    eşleşme tesadüftür. İkisini skor ayıramıyor — ölçüldü (15.09):

        "Yandal başvurusu için GANO kaç olmalıdır?"
        -> "yandal" belge adıyla, "için" TEDÜ belgesinin adıyla eşleşti;
           belge adını taşıyan 8 başlık AYNI skorla eşiği geçti ve dense'te
           1. olan MADDE 7 bağlamdan düştü.

    Göreli skor eşiği (en iyinin %80'i) bunu durduramadı: düz dağılımda
    her şey eşiğin üstünde kalıyor. Ayırt eden şey KAPSAMA:

        "staj süreçleri nedir"      vs "Staj Süreçleri"                  2/2
        "Önceki Staj Derslerinin…"  vs "Önceki Staj Derslerinin…"        4/4
        "Yandal başvurusu … GANO"   vs "Programın Açılması ve Yandal…"   1/5

    Gerçek eşleşmede kullanıcı başlığın tamamını anıyor; tesadüfte başlığın
    içinden tek kelime yakalanıyor. Son halka kullanılır çünkü üst halkalar
    (belge adı, BÖLÜM) kardeşler arasında ortaktır, ayırt etmez.
    """
    r = _get_baslik_bm25().search(q, kac, belgeler)
    return [(cid, skor) for cid, skor in r
            if baslik_kapsamasi(q, _son_halka.get(cid, set())) >= config.BASLIK_KAPSAMA]


def _rrf(siralamalar: list[list[str]], k: int = None,
         agirliklar: list[float] | None = None) -> dict[str, float]:
    """Sıra tabanlı füzyon. `agirliklar` verilmezse hepsi eşit sayılır."""
    k = k if k is not None else config.RRF_K
    a = agirliklar or [1.0] * len(siralamalar)
    skor: dict[str, float] = defaultdict(float)
    for sira, w in zip(siralamalar, a):
        for konum, cid in enumerate(sira, start=1):
            skor[cid] += w / (k + konum)
    return skor


def _kova(m: dict) -> str:
    """Çeşitlilik kovası = TAM başlık zinciri.

    Önce zincirin yalnızca ilk halkası ("ÜÇÜNCÜ BÖLÜM …") kullanılıyordu ve
    kova fazla kabaydı: staj yönergesinde o tek halka 25 parçanın 11'ini
    kapsıyor, kota 2 ise bir BÖLÜMÜN tamamına 2 parça veriyordu. Ölçülmüş
    sonuç (14.09): "staj süreçleri nedir" sorusunda doğru madde füzyonda
    1./3./5. sıradayken kota üçünü de eleyip yerlerine başka bölümlerden
    alakasız parçalar koyuyordu.

    Tam zincirle kova bir MADDEYE karşılık gelir; kota da asıl amacına döner:
    "aynı hükmü tekrar tekrar getirme", "aynı bölüme girme" değil.
    """
    return m.get("heading") or m.get("section") or ""


def _cesitlilik(adaylar: list[dict], n: int, kota: int) -> list[dict]:
    """Aynı başlıktan en fazla `kota` parça al; kalan yerleri sırayla doldur."""
    secilen, artan = [], []
    sayac: Counter = Counter()
    for a in adaylar:
        bolum = _kova(a["metadata"])
        if sayac[bolum] < kota:
            secilen.append(a)
            sayac[bolum] += 1
        else:
            artan.append(a)
        if len(secilen) == n:
            return secilen
    # Kota yüzünden yer kaldıysa en iyi artanlarla doldur (boş dönmektense).
    return (secilen + artan)[:n]


# Liste maddesi işareti ya da virgülle biten satır: liste sürüyor demektir.
_LISTE_SATIRI = re.compile(r"^\s*(•|▪|◦|-|\(\d+\)|\d+\)|[a-zçğıöşü]\))")


def _liste_ortasinda_bitiyor(metin: str) -> bool:
    """Parça, devam eden bir listenin ortasında mı kesilmiş?

    İki işaret birden aranır: son satır bir liste maddesi VE cümle
    bitmemiş (virgülle bitiyor). Nokta ile biten bir liste maddesi
    listenin sonu olabilir; virgül devamı olduğunu söyler.
    """
    metin = metin.strip()
    if not metin:
        return False
    # Son SATIR madde işaretiyle başlamak zorunda değil: uzun maddeler
    # satıra kayıyor ve son satır devam satırı oluyor. Bakılacak iki işaret:
    #   (1) parçada gerçekten bir liste var (en az iki madde işareti)
    #   (2) parça VİRGÜLLE bitiyor — nokta listenin sonu, virgül devamı demek
    madde_sayisi = sum(1 for x in metin.split("\n")
                       if _LISTE_SATIRI.match(x.strip()))
    return madde_sayisi >= 2 and metin.endswith(",")


def _komsulari_ekle(secilen: list[dict], sinir: int) -> list[dict]:
    """Seçilen parçaların AYNI BAŞLIK altındaki ardışık komşularını ekler.

    NEDEN: chunk sınırı boyut yüzünden zorlandığında anlamsal olarak TEK olan
    bir birim (uzun bir madde listesi, uzun bir fıkra) ikiye bölünür. Arama
    yalnızca birini getirirse cevap eksik gelir ve bu eksiklik SESSİZDİR —
    model elindeki parçayla tam bir cevap yazar, neyi kaçırdığını bilmez.

    Ölçülmüş vaka: 13 maddelik görev listesi iki chunk'a bölünmüş; cevap
    ilk 5 maddeyi içeriyor, kalanı hiç görünmüyordu.

    Yalnızca AYNI BAŞLIĞA sahip komşu alınır — farklı bölüme taşmak, çeşitlilik
    kotasının önlemeye çalıştığı şeyi geri getirirdi.

    Komşu, listenin SONUNA değil kendi kaynağının HEMEN ARDINA konur. Sona
    eklendiğinde model parçayı devamıyla birleştiremiyordu: "AKTS: Avrupa Kredi
    Transfer Sistemini," maddesi bir parçada, listeyi bitiren "ifade eder."
    yüklemi başka parçada kalınca cevap yarım cümle çıkıyordu (ölçüldü: 04.09).
    """
    if sinir <= 0 or not secilen:
        return secilen

    kayit = get_collection()
    mevcut = {r["id"] for r in secilen}
    cikti: list[dict] = []
    sayi = 0

    for r in secilen:
        cikti.append(r)
        if sayi >= sinir:
            continue
        # Komşu HER parçaya değil, yalnızca listenin ortasında kesilmiş
        # görünene eklenir. Koşulsuz genişletme ölçümde zararlı çıktı:
        # bağlam 5000 -> 8181 karaktere çıkınca model hükümleri karıştırıyor
        # ve süre 2-3 katına çıkıyordu (ROADMAP §8f).
        if not _liste_ortasinda_bitiyor(r["text"]):
            continue
        m = r["metadata"]
        komsu_id = f"{m['doc_id']}:{m['chunk_index'] + 1}"
        if komsu_id in mevcut:
            continue
        veri = kayit.get(ids=[komsu_id], include=["documents", "metadatas"])
        if not veri["ids"]:
            continue
        km = veri["metadatas"][0]
        # ÖNEK karşılaştırması, birebir eşitlik DEĞİL. Bir listenin ortasından
        # başlayan chunk zincirine liste gövdesini ekler (bkz. A4), yani komşu
        # başlık "…Görevleri" iken devamı "…Görevleri > yer almaktadır:" olur.
        # Katı eşitlik bu yüzden tam da düzeltmek istediğimiz vakayı kaçırıyordu.
        a, b = km.get("heading") or "", m.get("heading") or ""
        if not (a.startswith(b) or b.startswith(a)):
            continue
        mevcut.add(komsu_id)
        cikti.append({"id": komsu_id, "text": veri["documents"][0],
                      "metadata": km, "dense": 0.0, "bm25": 0.0,
                      "rrf": 0.0, "komsu": True})
        sayi += 1
    return cikti


# İşaret sözcükleri: soru kendi başına anlaşılmıyorsa bunlardan biri geçer.
_ISARET = re.compile(
    r"\b(bu|bun\w+|şu|şun\w+|onun|onlar\w*|aynı|peki|yukarıdaki|"
    r"söz konusu|az önce|demin)\b", re.IGNORECASE)


def takip_sorusu_mu(soru: str) -> bool:
    """Soru kendi başına aranabilir mi, yoksa öncekine mi dayanıyor?

    Tek sinyal: İŞARET SÖZCÜĞÜ. Kelime sayısı denendi ve kötü bir ölçüt
    çıktı — "Zorunlu staj kaç iş günüdür?" beş kelime ama kendi başına
    tamamen aranabilir; öncekiyle birleştirmek getirmeyi bozuyordu.
    Yanlış genişletmenin bedeli, kaçırılan bir takip sorusundan büyük.
    """
    return bool(_ISARET.search(soru))


def genislet(soru: str, gecmis: list[str] | None) -> str:
    """Takip sorusunu önceki soru(lar)la birleştirir. LLM kullanmaz."""
    if not gecmis or not takip_sorusu_mu(soru):
        return soru
    onceki = [g for g in gecmis if g.strip()][-config.TAKIP_GECMIS:]
    return " ".join(onceki + [soru]) if onceki else soru


def search(query: str, n: int = None, belge_idleri: list[str] | None = None,
           kota: int = None, gecmis: list[str] | None = None) -> list[dict]:
    """Hibrit arama. Dönen her öğe: id, text, metadata, skorlar."""
    genis = genislet(query, gecmis)
    n = n or config.CONTEXT_CHUNK_COUNT
    kota = kota if kota is not None else config.MAX_PER_HEADING
    aday = config.SEARCH_CANDIDATES
    where = {"doc_id": {"$in": belge_idleri}} if belge_idleri else None

    kayit = get_collection()
    bilgi: dict[str, dict] = {}

    bos = {"dense": 0.0, "bm25": 0.0, "baslik": 0.0}

    def _lex(sonuclar: list[tuple[str, float]], alan: str) -> list[str]:
        """Bir BM25 sonucunu sıralamaya çevirir; eksikleri depodan tamamlar."""
        ids = []
        for cid, skor in sonuclar:
            if belge_idleri or cid not in bilgi:
                # BM25 kapsam filtresini kendisi yapmaz; eksikleri depodan çek
                veri = kayit.get(ids=[cid], include=["documents", "metadatas"])
                if not veri["ids"]:
                    continue
                m = veri["metadatas"][0]
                if belge_idleri and m["doc_id"] not in belge_idleri:
                    continue
                bilgi.setdefault(cid, {"id": cid, "text": veri["documents"][0],
                                       "metadata": m, **bos})
            bilgi[cid][alan] = max(bilgi[cid][alan], round(skor, 3))
            ids.append(cid)
        return ids

    def _ara(q: str) -> tuple[list[str], list[str], list[str]]:
        """Tek sorgu için üç sıralama: (dense, bm25, başlık). `bilgi`yi doldurur."""
        d = kayit.query(query_embeddings=[embed_query(q)], n_results=aday,
                        where=where, include=["documents", "metadatas", "distances"])
        dense_ids = d["ids"][0]
        for cid, t, m, mes in zip(dense_ids, d["documents"][0],
                                  d["metadatas"][0], d["distances"][0]):
            kayd = bilgi.setdefault(cid, {"id": cid, "text": t, "metadata": m,
                                          **bos})
            kayd["dense"] = max(kayd["dense"], round(1 - mes, 4))

        secili = set(belge_idleri) if belge_idleri else None
        lex_ids = _lex(_get_bm25().search(q, aday * 2, secili), "bm25")
        bas_ids = _lex(_baslik_sirasi(q, aday, secili), "baslik")
        return dense_ids, lex_ids, bas_ids

    # Dense ve BM25 farklı işlerde iyi; eşit ağırlık ikisinde de kaybettiriyor
    # (ROADMAP §8q). Ağırlık listesi sıralamalarla aynı sırada: her _ara()
    # çağrısı (dense, bm25) çifti döner.
    dw = float(config.RRF_DENSE_AGIRLIK)
    bw = float(config.RRF_BASLIK_AGIRLIK)
    siralamalar = list(_ara(genis))
    agirliklar = [dw, 1.0, bw]
    if genis != query:
        # Takip tespiti doğası gereği kesin değil: "Bu Yönetmelikte geçen
        # tanımlar nelerdir?" hem işaret sözcüğü taşır hem kendi başına
        # aranabilir. Genişletmek onu bozuyordu (ölçüldü: doğru parça
        # 1. sıradan 3.'ye düşüyor, ilk iki sıra alakasız parçalara gidiyor).
        # Karar vermek yerine İKİSİNİ DE arayıp dört sıralamayı birleştiriyoruz:
        # soru kendi başına anlaşılıyorsa özgün sorgu doğru parçayı iki listede
        # birden üste taşır, gerçek takipse genişletilmiş liste eksiği tamamlar.
        # Maliyet: bir ek sorgu gömmesi (~54 ms).
        siralamalar += list(_ara(query))
        agirliklar += [dw, 1.0, bw]

    fusion = _rrf(siralamalar, agirliklar=agirliklar)
    sirali = sorted(bilgi.values(), key=lambda x: -fusion.get(x["id"], 0))
    for x in sirali:
        x["rrf"] = round(fusion.get(x["id"], 0), 5)
    return _komsulari_ekle(_cesitlilik(sirali, n, kota), config.MAX_KOMSU)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    soru = " ".join(sys.argv[1:])
    print(f"\n\033[1m{soru}\033[0m\n")
    for i, r in enumerate(search(soru), 1):
        m = r["metadata"]
        print(f"  {i}. rrf={r['rrf']:.5f}  dense={r['dense']:.3f}  bm25={r['bm25']:.2f}")
        print(f"     {m['filename'][:26]:<28} \033[95m{m.get('unit') or '—'}\033[0m")
        print(f"     \033[94m{m['heading'][:70]}\033[0m")
        print(f"     {r['text'].replace(chr(10),' ')[:96]}…\n")
