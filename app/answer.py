"""Cevap üretimi ve deterministik doğrulama.

DOĞRULAMA İKİ AŞAMALI, LLM KULLANMAZ:
  1. Alıntı ⊆ bağlam      — uydurma alıntı burada yakalanır
  2. Cevabın sayıları ⊆ kanıt — yeniden yazma serbest, uydurma yasak

2. aşama sayılara bakar çünkü dilbilgisel yeniden yazma kelimeleri değiştirir
ama sayıları değiştirmez.

LLM tabanlı sadakat denetimi bilinçli olarak yok: referans ölçümde doğru
cevapların %19'una haksız uyarı takıyordu.

SINIRI: doğrulama sayıları korur, MANTIĞI korumaz. Model doğru sayıyı yanlış
koşula bağlayabilir (bkz. README "Bilinen sınırlar").

    python -m app.answer "sorunuz"
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

from app import config, dokum
from app.prompt import ABSTAIN, ANSWER_SCHEMA, SYSTEM_PROMPT, build_context, build_user_message
from app.search import search


class LLMError(RuntimeError):
    pass


def _llm(system: str, user: str, schema: dict | None = None) -> tuple[str, int]:
    govde = {
        "model": config.LLM_MODEL,
        "stream": False,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
        "options": {"temperature": config.LLM_TEMPERATURE,
                    "num_predict": config.LLM_MAX_TOKENS,
                    "num_ctx": config.LLM_NUM_CTX},
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
    }
    if schema:
        govde["format"] = schema
    if config.LLM_DUSUNME_KAPALI:
        govde["think"] = False
    istek = urllib.request.Request(
        f"{config.OLLAMA_URL}/api/chat",
        json.dumps(govde).encode(), {"Content-Type": "application/json"})
    bas = time.time()
    try:
        with urllib.request.urlopen(istek, timeout=config.OLLAMA_TIMEOUT) as r:
            veri = json.loads(r.read())
    except urllib.error.URLError as e:
        raise LLMError(f"Ollama'ya ulaşılamadı ({config.OLLAMA_URL}): {e.reason}. "
                       f"'ollama serve' çalışıyor mu?") from e
    return veri["message"]["content"], int((time.time() - bas) * 1000)


# --- Akış (streaming) ------------------------------------------------------
_KACIS = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "/": "/",
          "b": "\b", "f": "\f"}


def kismi_cevap(ham: str) -> str:
    """Yarım JSON'dan `cevap` alanının O ANA KADARKİ değerini çözer.

    Şema sırası `cevap` alanını en sona koyar; JSON birikirken bu alanın
    açık ucunu okuyabiliriz. Uzun cevaplar bu makinede 100 sn'yi aşıyor;
    akış üretimi hızlandırmaz, algılanan gecikmeyi düşürür.
    """
    i = ham.find('"cevap"')
    if i == -1:
        return ""
    iki_nokta = ham.find(":", i + 7)
    if iki_nokta == -1:
        return ""
    j = ham.find('"', iki_nokta + 1)
    if j == -1:
        return ""

    out, k = [], j + 1
    while k < len(ham):
        ch = ham[k]
        if ch == "\\":
            if k + 1 >= len(ham):
                break                      # kaçış yarım geldi, sonraki turda
            nxt = ham[k + 1]
            if nxt == "u":
                if k + 6 > len(ham):
                    break
                out.append(chr(int(ham[k + 2:k + 6], 16)))
                k += 6
            else:
                out.append(_KACIS.get(nxt, nxt))
                k += 2
            continue
        if ch == '"':
            break                          # dize kapandı
        out.append(ch)
        k += 1
    return "".join(out)


_TAMAMLANMIS_ALINTI = re.compile(r'"(?:[^"\\]|\\.)*"\s*(?=,|\])')


def tamamlanan_alinti(ham: str) -> int:
    """Yarım JSON'da KAÇ alıntının tamamlandığı.

    Cevap en sonda üretildiği için ilk metin ~40 sn sonra gelir. O süreyi
    boş bırakmamak için kanıt toplama ilerlemesi bildirilir. Şema sırasını
    bozmak modelin önce cevabı uydurmasına yol açardı.
    """
    kesim = ham.split('"yeterli_bilgi"')[0]
    i = kesim.find("[")
    return len(_TAMAMLANMIS_ALINTI.findall(kesim[i:])) if i != -1 else 0


def _llm_akis(system: str, user: str, schema: dict | None = None):
    """Ollama'dan akış hâlinde okur; her adımda BİRİKMİŞ ham metni verir."""
    govde = {
        "model": config.LLM_MODEL,
        "stream": True,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
        "options": {"temperature": config.LLM_TEMPERATURE,
                    "num_predict": config.LLM_MAX_TOKENS,
                    "num_ctx": config.LLM_NUM_CTX},
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
    }
    if schema:
        govde["format"] = schema
    istek = urllib.request.Request(
        f"{config.OLLAMA_URL}/api/chat",
        json.dumps(govde).encode(), {"Content-Type": "application/json"})
    birikmis = ""
    try:
        with urllib.request.urlopen(istek, timeout=config.OLLAMA_TIMEOUT) as r:
            for satir in r:
                if not satir.strip():
                    continue
                parca = json.loads(satir)
                birikmis += parca.get("message", {}).get("content", "")
                yield birikmis
                if parca.get("done"):
                    return
    except urllib.error.URLError as e:
        raise LLMError(f"Ollama'ya ulaşılamadı ({config.OLLAMA_URL}): {e.reason}. "
                       f"'ollama serve' çalışıyor mu?") from e


# --- Doğrulama -------------------------------------------------------------
_BOSLUK = re.compile(r"\s+")
# Sayı: rakam dizileri VE yazıyla sayılar. Yeniden yazma "dört"ü "4" yapabilir,
# ikisini de aynı kümede tutuyoruz ki bu dönüşüm yanlış alarm üretmesin.
_RAKAM = re.compile(r"\d+(?:[.,]\d+)*")
_YAZI_SAYI = {
    "bir": "1", "iki": "2", "üç": "3", "dört": "4", "beş": "5", "altı": "6",
    "yedi": "7", "sekiz": "8", "dokuz": "9", "on": "10", "yirmi": "20",
    "otuz": "30", "kırk": "40", "elli": "50", "altmış": "60", "yetmiş": "70",
    "seksen": "80", "doksan": "90", "yüz": "100", "bin": "1000",
}


def _kucult(t: str) -> str:
    """Türkçeye doğru küçültme.

    Python'ın `.lower()`'ı "İ" harfini İKİ karaktere çeviriyor (i + birleşen
    nokta, U+0307) ve "I" harfini "i" yapıyor — ikisi de Türkçe için yanlış.
    Uzunluğun değişmesi ayrıca konum haritasını bozuyordu: normalize metinde
    bulunan çapa, özgün metinde geri bulunamıyor ve kullanıcıya küçük harfe
    düşmüş alıntı gösteriliyordu.
    """
    return t.replace("İ", "i").replace("I", "ı").lower()


def _norm(t: str) -> str:
    return _BOSLUK.sub(" ", _kucult(t or "").strip())


def _norm_haritali(t: str) -> tuple[str, list[int]]:
    """Normalize metin + her karakterin ÖZGÜN metindeki konumu.

    Harita sayesinde normalize metinde bulunan bir aralığı özgün metinden
    birebir kesebiliyoruz — büyük/küçük harf ve boşluk bozulmadan.
    """
    kucuk = _kucult(t or "")
    cikti, harita = [], []
    bosluktaydi = True          # baştaki boşlukları at
    for i, ch in enumerate(kucuk):
        if ch.isspace():
            if not bosluktaydi:
                cikti.append(" ")
                harita.append(i)
                bosluktaydi = True
        else:
            cikti.append(ch)
            harita.append(i)
            bosluktaydi = False
    while cikti and cikti[-1] == " ":   # sondaki boşluk
        cikti.pop()
        harita.pop()
    return "".join(cikti), harita


# Cümle sonu: nokta/iki nokta + boşluk, ya da metin sonu. Kısaltmaların
# ("vb.", "md.") peşinden büyük harf gelmediği için yanlış kesme yapmaz.
_CUMLE_SONU = re.compile(r"^(.{20,}?[.:])(\s|$)")

# Madde listesinin üstündeki giriş cümlesi için üst sınır. Bunu aşan bir
# "giriş" artık giriş değil, listenin düz metin kopyasıdır.
GIRIS_MAKS = 160


def _ilk_cumle(t: str) -> str:
    m = _CUMLE_SONU.match(t.strip())
    return m.group(1).strip() if m else t.strip()


def _sayilar(metin: str) -> set[str]:
    """Metindeki sayılar — rakam ve yazı biçimleri aynı kümeye indirgenir."""
    s = set(_RAKAM.findall(metin))
    for kelime in re.findall(r"[a-zçğıöşü]+", metin.lower()):
        if kelime in _YAZI_SAYI:
            s.add(_YAZI_SAYI[kelime])
    return s


# Bir alıntının "gerçekten belgeden geldiğini" kabul etmek için gereken en
# kısa BİTİŞİK eşleşme. Uydurma bir alıntının bağlamla bu uzunlukta kesintisiz
# ortak dizisi olması pratikte imkânsızdır.
MIN_CAPA = 60


def _orijinal_haliyle(capa_metni: str, baglam: str) -> str:
    """Normalize edilmiş çapayı bağlamdaki ÖZGÜN yazımıyla geri getirir.

    Kullanıcıya gösterdiğimiz alıntı belgedeki hâliyle görünmeli. Aksi hâlde
    "İktisadi ve İdari Bilimler Fakültesi…" yerine küçük harfe düşmüş bir
    metin gösteriliyordu — kanıt olarak sunulan bir metnin biçimini bozmak,
    kanıtın kendisini zayıflatır.
    """
    if not capa_metni:
        return ""
    normal, harita = _norm_haritali(baglam)
    i = normal.find(capa_metni)
    if i == -1:
        return capa_metni
    return baglam[harita[i]:harita[i + len(capa_metni) - 1] + 1]


def capa(alinti: str, baglam_n: str) -> str:
    """Alıntının bağlamda BİREBİR geçen en uzun bitişik parçası.

    4B model uzun bir cümleyi kopyalarken sonunda kendi ifadesine kayabiliyor.
    Tam eşleşme arayan doğrulama bunu uydurma sayıp doğru cevabı öldürüyordu.
    Çapa, alıntının belgeden gelen kanıtlanmış kısmıdır; kullanıcıya
    gösterdiğimiz de odur.
    """
    from difflib import SequenceMatcher

    a = _norm(alinti)
    if not a:
        return ""
    if a in baglam_n:
        return a
    m = SequenceMatcher(None, a, baglam_n, autojunk=False).find_longest_match(
        0, len(a), 0, len(baglam_n))
    return a[m.a:m.a + m.size] if m.size >= MIN_CAPA else ""


def kalip_denetimi(soru: str, cevap: str, sonuclar: list[dict]) -> dict:
    """Cevabın dayandığı metin KALIP mı, ve kalıpsa doğru maddeden mi alınmış?

    ÖLÇÜLMÜŞ VAKA (14.09) — "Tezli yüksek lisans programı kaç yarıyıldır?"
    sorusuna sistem doktoranın süresini verdi:

        "Tezli yüksek lisans programı, … sekiz yarıyıl olup azami
         tamamlama süresi on iki yarıyıldır."           (doğrusu: dört)

    Doğrulama bunu 1.0 sadakatle geçirdi ve HAKLIYDI: cümle belgede birebir
    var. Sorun, o cümlenin ÜÇ ayrı maddede birebir aynı geçmesi —

        MADDE 13 (Yüksek Lisans > Süre)  MADDE 18 (Doktora > Süre)
        MADDE 27 (Sanatta Yeterlik > Süre)

    Mevzuat maddeleri kalıp cümle paylaşır; değişen yalnızca SAYI ve ÖZNEDİR.
    Kalıp tek başına sayıyı dayanaklandıramaz, çünkü aynı kalıp komşu maddede
    başka sayı taşır.

    Kalıp tespit edilince hakem CEVAP DEĞİL SORUDUR: cevabın kendi öznesine
    bakmak döngüsel olurdu (yanlış özne zaten hatanın kendisi). Soru ise
    kullanıcıdan gelir ve güvenilirdir. Sorunun işaret ettiği başlık, sayıyı
    taşıyan maddelerden biri değilse uyarı verilir.

    NEDEN CEVABI ÖLDÜRMÜYOR: tek bir doğrulanmış pozitif vakayla kalibre
    edildi. Ölçülmemiş bir kapıyla doğru cevap kesmiyoruz (bkz. LLM hakem
    denemesi, %19 yanlış alarm). Şimdilik yalnızca raporlanıyor.
    """
    from app.search import _baslik_sirasi

    bos = {"kalip": False, "birimler": [], "soru_birimi": [], "uyumsuz": False}
    if not cevap or not sonuclar:
        return bos
    baglam_n = _norm("\n".join(r["text"] for r in sonuclar))
    c = capa(cevap, baglam_n)
    if len(c) < MIN_CAPA:
        return bos
    cekirdek = c[:MIN_CAPA]
    birimler = sorted({r["metadata"].get("unit") or ""
                       for r in sonuclar if cekirdek in _norm(r["text"])} - {""})
    if len(birimler) < 2:
        return {**bos, "birimler": birimler}

    birim_of = {r["id"]: r["metadata"].get("unit") or "" for r in sonuclar}
    soru_birimi = sorted({birim_of.get(cid, "")
                          for cid, _ in _baslik_sirasi(soru, 5)} - {""})
    return {
        "kalip": True,
        "birimler": birimler,
        "soru_birimi": soru_birimi,
        # Soru hiçbir başlığa oturmuyorsa hakem yok; uyarı da yok.
        "uyumsuz": bool(soru_birimi) and not (set(soru_birimi) & set(birimler)),
    }


# Kısaltma biçimi: 2-6 BÜYÜK harf, ardında isteğe bağlı ek ("GANO'm").
# Dile değil yazım biçimine bakar; belgeye özel hiçbir terim içermez.
_KISALTMA = re.compile(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])([A-ZÇĞİÖŞÜ]{2,6})(?![A-Za-zÇĞİÖŞÜçğıöşü])")


def bilinmeyen_kisaltmalar(soru: str, sozluk: set[str] | None = None) -> list[str]:
    """Sorudaki, KORPUSTA HİÇ GEÇMEYEN kısaltmalar.

    Ölçülmüş vaka (15.09): "Yandal başvurusu için GANO kaç olmalıdır?" —
    cevabı taşıyan MADDE 7 bağlamda 2. sıradaydı ama model çekimser kaldı:
    belge "genel akademik ortalama" diyor, "GANO" korpusta 0 parçada geçiyor.
    Modele açılımı sormak işe yaramadı ("Genel Akademik Nesil Öğrenci" diye
    uydurdu); baş harfler de uyuşmuyor (genel akademik ortalama = GAO).

    Eşleşmeyi TAHMİN ETMEK yerine belirsizliği kullanıcıya geri veriyoruz.
    """
    if sozluk is None:
        from app.search import _get_bm25
        sozluk = set(_get_bm25().idf)
    from app.search import tokenize
    return [k for k in dict.fromkeys(_KISALTMA.findall(soru))
            if not set(tokenize(k)) & sozluk]


def cekimser_mesaji(bilinmeyen: list[str]) -> str:
    """Çekimser cevabın altındaki açıklama — kullanıcı neyi değiştireceğini bilsin."""
    if not bilinmeyen:
        return "Kaynaklarda bu bilgi bulunamadı."
    terim = ", ".join(f"'{k}'" for k in bilinmeyen)
    ek = "ifadesi" if len(bilinmeyen) == 1 else "ifadeleri"
    return (f"{terim} {ek} belgelerde geçmiyor. Kısaltmayı açık yazarak "
            f"tekrar sorar mısınız?")


_BIRIM_ADI = re.compile(r"(madde|article|md\.?)\s*(\d+)", re.IGNORECASE)


def _birim_adi(s: str) -> str:
    """"MADDE 17 (1) a)" -> "madde 17". Eşleşmezse küçültülmüş hâli döner."""
    m = _BIRIM_ADI.search(s or "")
    return f"madde {m.group(2)}" if m else (s or "").strip().lower()


def dallari_dogrula(dallar: list, sonuclar: list[dict]) -> list[str]:
    """Her eşiğin, BAĞLANDIĞI MADDEDE gerçekten geçip geçmediğini denetler.

    Mevcut sayı denetimi "cevaptaki sayı kanıtta var mı" diye sorar; bu,
    sayının DOĞRU MADDEYE bağlandığını göstermez. Ölçülmüş vaka (24.09):
    doktora eşiği 60 bağlamda vardı, model onu alıntıladı, ama cevapta
    "bazı özel programlarda 60" diye öznesiz bir genellemeye çevirdi.
    Sayı kanıtta olduğu için doğrulama 1.0 verdi (ROADMAP §8w).

    Burada soru değişiyor: 60, dalın gösterdiği MADDE 17'de geçiyor mu?
    Dönen liste dayanaksız dalların insan okunur açıklamalarıdır.
    """
    if not dallar:
        return []
    birimler: dict[str, str] = {}

    for r in sonuclar:
        b = _birim_adi(r["metadata"].get("unit") or "")
        if b:
            birimler[b] = birimler.get(b, "") + "\n" + r["text"]
    dayanaksiz = []
    for d in dallar:
        if not isinstance(d, dict):
            continue
        madde = str(d.get("madde", "")).strip()
        deger = str(d.get("deger", "")).strip()
        # Model birimi fıkra/bent ekiyle yazabiliyor: "MADDE 17 (1) a)".
        # Eşleştirme birim ADINA yapılır; ek bilgi kullanıcıya faydalı ama
        # denetimde gürültüdür.
        metin = birimler.get(_birim_adi(madde))
        if metin is None:
            dayanaksiz.append(f"{deger} → {madde or '(madde yok)'}: madde bağlamda yok")
        elif not (_sayilar(deger) & _sayilar(metin) if _sayilar(deger)
                  else _norm(deger) in _norm(metin)):
            dayanaksiz.append(f"{deger} → {madde}: değer o maddede geçmiyor")
    return dayanaksiz


def cekimser_sebebi(yeterli: bool, gecerli: list) -> str:
    """Çekimserliği KİMİN verdiği: model mi, doğrulama mı?

    Kullanıcı ikisinde de aynı mesajı görür ama onarılacak yer farklıdır.
    Ölçülmüş vaka (15.09): "Yandala 2. sınıfta başvurabilir miyim?" sorusunda
    model YANLIŞ bir "Hayır" üretti; alıntıda "3 üncü"yü "3. üncü" yaptığı için
    doğrulama alıntıyı reddetti ve kullanıcı "bulamadım" gördü. İki hata üst
    üste bindi. Bu ayrım olmadan doğrulamayı gevşetmek yanlış cevabı serbest
    bırakırdı.
    """
    if not yeterli:
        return "model"
    return "" if gecerli else "dogrulama"


def dogrula(cevap: str, alintilar: list[str], baglam: str) -> dict:
    """İki aşamalı deterministik doğrulama."""
    baglam_n = _norm(baglam)

    # 1. AŞAMA — her alıntının bağlamda kanıtlanmış bir çapası var mı?
    gecerli, uydurma = [], []
    for a in alintilar:
        c = capa(a, baglam_n)
        (gecerli if c else uydurma).append(c or a)

    # 2. AŞAMA — cevaptaki sayılar kanıtta geçiyor mu?
    kanit = " ".join(gecerli) or baglam
    kanit_sayilar = _sayilar(kanit) | _sayilar(baglam)
    dayanaksiz = sorted(_sayilar(cevap) - kanit_sayilar)

    return {
        "alinti_sayisi": len(alintilar),
        "gecerli_alinti": len(gecerli),
        # Alıntıların kaçı belgede birebir bulundu (1.0 = hepsi)
        "sadakat": round(len(gecerli) / len(alintilar), 3) if alintilar else 0.0,
        "uydurma_alintilar": uydurma,
        "dayanaksiz_sayilar": dayanaksiz,
        "gecerli": bool(gecerli) and not dayanaksiz,
    }


def _kaynaklar(gecerli_alintilar: list[str], harita: dict[str, dict]) -> list[dict]:
    """Kaynaklar MODELDEN değil, DOĞRULANMIŞ alıntıların konumundan türetilir.

    Modelin "bu K3'ten geldi" iddiasına güvenmiyoruz; alıntıyı parçaların
    içinde arayıp gerçekten hangisinde olduğunu buluyoruz.
    """
    out, gorulen = [], set()
    for a in gecerli_alintilar:
        an = _norm(a)
        for etiket, r in harita.items():
            if an in _norm(r["text"]) and etiket not in gorulen:
                gorulen.add(etiket)
                m = r["metadata"]
                out.append({
                    "etiket": etiket,
                    "dosya": m["filename"],
                    "sayfa": m["page_start"],
                    "birim": m.get("unit") or "",
                    "baslik": m.get("heading") or "",
                    "alinti": a,
                })
                break
    return out


# Kesik JSON'dan tamamlanmış alanları kurtarma. Şema sırası
# alintilar -> yeterli_bilgi -> cevap olduğu için kesinti genelde sondadır;
# tamamlanmış alıntılar ve varsa cevabın bir kısmı hâlâ kullanılabilir.
_TAM_ALINTI = re.compile(r'"((?:[^"\\]|\\.)*)"\s*(?=,|\])')
_CEVAP_ALANI = re.compile(r'"cevap"\s*:\s*"((?:[^"\\]|\\.)*)', re.S)


def _dize_coz(icerik: str) -> str:
    """JSON dize gövdesindeki kaçış dizilerini çözer.

    `unicode_escape` KULLANILMAZ: çok baytlı UTF-8'i latin-1 sanıp Türkçe
    karakterleri bozuyordu ("İç Denetim" -> "Ä°Ã§ Denetim"). Bozulan alıntı
    bağlamla eşleşmediği için doğrulama reddediyor ve sistem uzun cevaplarda
    sessizce çekimser kalıyordu.
    """
    try:
        return json.loads(f'"{icerik}"')
    except json.JSONDecodeError:
        return icerik


def _kurtar(ham: str) -> dict:
    alintilar_blok = ham.split('"yeterli_bilgi"')[0]
    alintilar = [_dize_coz(a) for a in _TAM_ALINTI.findall(alintilar_blok)]
    m = _CEVAP_ALANI.search(ham)
    cevap = _dize_coz(m.group(1)) if m else ""
    return {"alintilar": alintilar, "yeterli_bilgi": bool(alintilar or cevap),
            "cevap": cevap}


def answer(soru: str, belge_idleri: list[str] | None = None,
           gecmis: list[str] | None = None) -> dict:
    t0 = time.time()
    sonuclar = search(soru, belge_idleri=belge_idleri, gecmis=gecmis)
    baglam, harita = build_context(sonuclar)

    ham, sure = _llm(SYSTEM_PROMPT, build_user_message(soru, baglam, gecmis), ANSWER_SCHEMA)
    kesildi = False
    try:
        veri = json.loads(ham)
    except json.JSONDecodeError:
        # ÇIKTI KESİLDİ — çekimserlikle KARIŞTIRILMAMALI.
        # Eskiden burada doğrudan ABSTAIN dönüyordu: model uzun bir liste
        # üretirken token sınırına dayanıyor, JSON yarıda kalıyor ve kullanıcı
        # "bulamadım" görüyordu. Bulamamak ile fazla bulmak zıt durumlar;
        # ikisini aynı mesaja indirmek teşhisi imkânsızlaştırıyordu.
        veri = _kurtar(ham)
        kesildi = True

    alintilar = [a for a in veri.get("alintilar", []) if isinstance(a, str)]
    dallar = veri.get("dallar") or []
    cevap = (veri.get("cevap") or "").strip()
    yeterli = bool(veri.get("yeterli_bilgi"))

    d = dogrula(cevap, alintilar, baglam)
    d["dal_sayisi"] = len(dallar)
    d["dayanaksiz_dallar"] = dallari_dogrula(dallar, sonuclar)
    d["kalip"] = kalip_denetimi(soru, cevap, sonuclar)
    # Kaynak gösterirken modelin ham metnini değil, DOĞRULANMIŞ ÇAPAYI
    # kullanıyoruz — kullanıcıya gösterdiğimiz her alıntı belgede birebir var.
    baglam_n = _norm(baglam)
    gecerli = [_orijinal_haliyle(c, baglam)
               for a in alintilar if (c := capa(a, baglam_n))]

    # Çekimserlik kararı: model "yeterli bilgi yok" dediyse VEYA hiçbir
    # alıntı doğrulanamadıysa. Sayı uyuşmazlığı cevabı ÖLDÜRMEZ, yalnızca
    # uyarı olarak gösterilir — ölçülmemiş bir kapıyla doğru cevap kesmeyiz.
    sebep = cekimser_sebebi(yeterli, gecerli)
    cekimser = bool(sebep)
    # Yalnızca ÇEKİMSER cevapta bakılır: verilmiş bir cevaba asla dokunmaz,
    # çekimserlik kararını da değiştirmez — sadece açıklamayı netleştirir.
    bilinmeyen = bilinmeyen_kisaltmalar(soru) if cekimser else []
    if cekimser:
        cevap = ABSTAIN

    sonuc = {
        "soru": soru,
        "cevap": cevap,
        "cekimser": cekimser,
        "cekimser_sebebi": sebep,
        "bilinmeyen_terimler": bilinmeyen,
        # Cevap eksik olabilir — sebebi bilgi yokluğu DEĞİL, üretim sınırı.
        "kesildi": kesildi,
        "kaynaklar": [] if cekimser else _kaynaklar(gecerli, harita),
        "dogrulama": d,
        # Ölçüm katman ataması için: modele HANGİ parçalar gitti. API bu
        # alanı dışarı vermez (api.py alanları tek tek eşliyor).
        "baglam": [{"birim": r["metadata"].get("unit") or "",
                    "dosya": r["metadata"]["filename"], "metin": r["text"]}
                   for r in sonuclar],
        "sure_ms": int((time.time() - t0) * 1000),
        "llm_ms": sure,
    }

    # --- SORGU DÖKÜMÜ — boru hattının tamamı tek dosyada -------------------
    dokum.yaz(f"sorgu-{int(time.time())}", "sorgu", {
        "soru": soru,
        "getirilen": [
            {"etiket": e, "id": r["id"], "rrf": r.get("rrf"),
             "dense": r.get("dense"), "bm25": r.get("bm25"),
             "dosya": r["metadata"]["filename"],
             "birim": r["metadata"].get("unit"),
             "baslik": r["metadata"].get("heading"),
             "metin": r["text"]}
            for e, r in harita.items()
        ],
        "tam_prompt": {"system": SYSTEM_PROMPT,
                       "user": build_user_message(soru, baglam, gecmis)},
        "ham_cikti": ham,
        "dogrulama": d,
        "sonuc": sonuc,
    })
    return sonuc


def answer_stream(soru: str, belge_idleri: list[str] | None = None,
                  gecmis: list[str] | None = None):
    """Cevabı ÜRETİLİRKEN yayınlar. (olay, veri) çiftleri üretir.

    Olaylar: asama · metin · kaynak · bitti

    TASARIM: doğrulama tam JSON gerektirir, ama kullanıcı beklerken metni
    görmelidir. İkisi çelişmiyor çünkü şema sırası `cevap` alanını EN SONA
    koyuyor: JSON birikirken cevabı artımlı yayınlıyoruz (bkz. kismi_cevap),
    akış bitince tam JSON'u ayrıştırıp doğruluyoruz.

    Çekimserlik çıkarsa yayınlanan metin yanlış kalmaz: `bitti` olayı nihai
    cevabı taşır ve arayüz metni onunla DEĞİŞTİRİR (App.tsx `bitti` işleyicisi).
    """
    t0 = time.time()
    sonuclar = search(soru, belge_idleri=belge_idleri, gecmis=gecmis)
    yield ("asama", {"ad": "arama", "parcalar": [
        {"konum": f"s. {r['metadata']['page_start']}",
         "baslik": r["metadata"].get("heading") or ""} for r in sonuclar]})

    baglam, harita = build_context(sonuclar)
    yield ("asama", {"ad": "okuma"})

    ham, gonderilen, son_alinti = "", "", 0
    for ham in _llm_akis(SYSTEM_PROMPT, build_user_message(soru, baglam, gecmis),
                         ANSWER_SCHEMA):
        # Cevap alanı henüz başlamadıysa kanıt toplama ilerlemesini bildir —
        # kullanıcı ~70 saniye boş ekrana bakmasın.
        n = tamamlanan_alinti(ham)
        if n > son_alinti:
            son_alinti = n
            yield ("asama", {"ad": "okuma", "alinti": n})
        simdi = kismi_cevap(ham)
        if len(simdi) > len(gonderilen):
            yield ("metin", {"ek": simdi[len(gonderilen):]})
            gonderilen = simdi

    kesildi = False
    try:
        veri = json.loads(ham)
    except json.JSONDecodeError:
        veri = _kurtar(ham)
        kesildi = True

    alintilar = [a for a in veri.get("alintilar", []) if isinstance(a, str)]
    dallar = veri.get("dallar") or []
    cevap = (veri.get("cevap") or "").strip()
    yeterli = bool(veri.get("yeterli_bilgi"))

    d = dogrula(cevap, alintilar, baglam)
    d["dal_sayisi"] = len(dallar)
    d["dayanaksiz_dallar"] = dallari_dogrula(dallar, sonuclar)
    d["kalip"] = kalip_denetimi(soru, cevap, sonuclar)
    baglam_n = _norm(baglam)
    gecerli = [_orijinal_haliyle(c, baglam)
               for a in alintilar if (c := capa(a, baglam_n))]

    sebep = cekimser_sebebi(yeterli, gecerli)
    cekimser = bool(sebep)
    # Yalnızca ÇEKİMSER cevapta bakılır: verilmiş bir cevaba asla dokunmaz,
    # çekimserlik kararını da değiştirmez — sadece açıklamayı netleştirir.
    bilinmeyen = bilinmeyen_kisaltmalar(soru) if cekimser else []
    if cekimser:
        cevap = ABSTAIN
    kaynaklar = [] if cekimser else _kaynaklar(gecerli, harita)

    yield ("asama", {"ad": "dogrulama", "alinti": d["alinti_sayisi"],
                     "dogrulanan": d["gecerli_alinti"]})
    for k in kaynaklar:
        yield ("kaynak", k)

    sonuc = {"soru": soru, "cevap": cevap, "cekimser": cekimser,
             "cekimser_sebebi": sebep, "bilinmeyen_terimler": bilinmeyen,
             "kesildi": kesildi, "kaynaklar": kaynaklar, "dogrulama": d,
             "sure_ms": int((time.time() - t0) * 1000)}
    dokum.yaz(f"sorgu-{int(time.time())}", "sorgu", {
        "soru": soru, "akis": True,
        "getirilen": [{"etiket": e, "id": r["id"], "rrf": r.get("rrf"),
                       "komsu": bool(r.get("komsu")),
                       "dosya": r["metadata"]["filename"],
                       "birim": r["metadata"].get("unit"),
                       "baslik": r["metadata"].get("heading"),
                       "metin": r["text"]} for e, r in harita.items()],
        "tam_prompt": {"system": SYSTEM_PROMPT,
                       "user": build_user_message(soru, baglam, gecmis)},
        "ham_cikti": ham, "dogrulama": d, "sonuc": sonuc,
    })
    yield ("bitti", sonuc)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)

    r = answer(" ".join(sys.argv[1:]))
    d = r["dogrulama"]
    print(f"\n\033[1m{r['soru']}\033[0m\n")
    renk = "\033[93m" if r["cekimser"] else "\033[92m"
    print(f"  {renk}{r['cevap']}\033[0m\n")
    if r["kaynaklar"]:
        print("  \033[1mkaynaklar\033[0m")
        for k in r["kaynaklar"]:
            yer = " · ".join(x for x in (k["dosya"], f"s.{k['sayfa']}", k["birim"]) if x)
            print(f"    [{k['etiket']}] {yer}")
            print(f"         \033[94m{k['baslik'][:66]}\033[0m")
            print(f"         \033[2m\"{k['alinti'][:88]}…\"\033[0m")
    print(f"\n  doğrulama: sadakat {d['sadakat']} "
          f"({d['gecerli_alinti']}/{d['alinti_sayisi']} alıntı belgede bulundu)")
    if d["dayanaksiz_sayilar"]:
        print(f"  \033[93muyarı: kanıtta geçmeyen sayı(lar): "
              f"{d['dayanaksiz_sayilar']}\033[0m")
    if r.get("kesildi"):
        print(f"  \033[93muyarı: model çıktısı token sınırında kesildi — cevap "
              f"eksik olabilir (config.LLM_MAX_TOKENS)\033[0m")
    print(f"  süre: {r['sure_ms']/1000:.1f} sn (LLM {r['llm_ms']/1000:.1f} sn)\n")
