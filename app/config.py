"""Tüm ayarlar tek yerde.

Class yok, düz modül sabitleri. Değer sırası: .env > buradaki varsayılan.
Her sabitin gerekçesi yanında; ayrıntılı ölçümler ROADMAP.md'de.

    python -m app.config
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------- yollar
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
UPLOADS_DIR = DATA_DIR / "uploads"   # yüklenen özgün dosyalar
DOKUM_DIR = DATA_DIR / "dokum"       # her aşamanın JSON dökümü
CHROMA_DIR = DATA_DIR / "chroma"     # vektör deposu
ENV_PATH = PROJECT_ROOT / ".env"


def _load_env(path: Path) -> dict[str, str]:
    """.env dosyasını okur. Bunun için ayrı bir paket kurmuyoruz — 6 satır."""
    if not path.exists():
        return {}
    degerler = {}
    for satir in path.read_text(encoding="utf-8").splitlines():
        satir = satir.strip()
        if satir and not satir.startswith("#") and "=" in satir:
            anahtar, _, deger = satir.partition("=")
            degerler[anahtar.strip()] = deger.strip()
    return degerler


_ENV = _load_env(ENV_PATH)


def _get(key: str, default: str) -> str:
    # Sıra önemli: işletim sistemi değişkeni .env'i ezer (CI/deneme için pratik)
    return os.environ.get(key) or _ENV.get(key) or default


def _int(key: str, default: int) -> int:
    return int(_get(key, str(default)))


def _float(key: str, default: float) -> float:
    return float(_get(key, str(default)))


# ---------------------------------------------------------------- ollama
OLLAMA_URL = _get("OLLAMA_URL", "http://localhost:11434")
# Uzun dallı cevaplar 120 sn'yi aşabiliyor; ölçüm yapılabilsin diye geniş.
OLLAMA_TIMEOUT = _int("OLLAMA_TIMEOUT", 300)
# Model bellekte kalsın: soğuk başlangıç 27.5 sn, sıcak 5.8 sn.
OLLAMA_KEEP_ALIVE = _get("OLLAMA_KEEP_ALIVE", "30m")

# Gömme modeli. bge-m3 çok dilli, 1024 boyutlu ve sorgu öneki İSTEMEZ
# (ölçüldü: önek eklemek doğru/yanlış ayrımını bozuyor — bkz. docs/chunking.md).
EMBED_MODEL = _get("EMBED_MODEL", "bge-m3")
EMBED_DIM = _int("EMBED_DIM", 1024)
# Tek istekte kaç metin gömülecek. Tek tek göndermek HTTP gidiş-dönüşüyle yavaş.
EMBED_BATCH = _int("EMBED_BATCH", 16)

# Üretim modeli. '-instruct' bilinçli: düşünen `qwen3:4b` bu makinede aynı
# cevabı 20 kat yavaş veriyordu (26.5 sn vs 1.3 sn — ölçüm ROADMAP §4).
LLM_MODEL = _get("LLM_MODEL", "qwen3:4b-instruct")
# 0 = greedy. Yönetmelik cevabı yaratıcı yazı değil; aynı soruya aynı cevap istiyoruz.
LLM_TEMPERATURE = _float("LLM_TEMPERATURE", 0.0)
# 800 iken uzun listelerde JSON kesiliyor ve sistem yanlışlıkla
# "bulamadım" diyordu.
LLM_MAX_TOKENS = _int("LLM_MAX_TOKENS", 1600)
# Madde bazlı chunk'lar istemi 4556 token'a çıkarınca Ollama'nın 4096'lık
# varsayılan penceresi aşıldı ve 8192'ye çıkarıldı. Ama 8 GB RAM'li bir
# makinede bu KV önbelleğini ikiye katlayıp swap'i 11 GB'a şişirdi ve diski
# doldurdu. CONTEXT_CHUNK_COUNT 3'e inince istem ~3611 token'a düştü;
# pencere 4096'ya geri alındı. Bağlam büyütmek isteniyorsa ikisi birlikte
# artırılmalı — tek başına parça sayısı artırmak sessizce pencereyi aşar.
LLM_NUM_CTX = _int("LLM_NUM_CTX", 8192)

# Düşünen modellerde (qwen3:8b gibi) düşünme zincirini kapatır. Ölçüldü
# (16.09): açıkken en basit soru bile 300 sn'yi aşıyor, kapalıyken 30 sn.
# Düşünmeyen modellerde alan gönderilmez.
LLM_DUSUNME_KAPALI = _get("LLM_DUSUNME_KAPALI", "0") == "1"

# Çıktı şemasına "dallar" alanı ekler: her sayısal eşiğin KOŞULU ve MADDESİ
# ayrı alanlarda istenir. Ölçülmüş vaka (24.09): model doktora eşiğini
# alıntıladığı hâlde cevapta "bazı özel programlarda 60" diye öznesiz bir
# genellemeye çevirdi ve doğrulama bunu yakalayamadı (sadakat 1.0).
SEMA_DALLAR = _get("SEMA_DALLAR", "0") == "1"

# --------------------------------------------------------------- chunking
# Gerekçeler docs/chunking.md'de. Özet: bağlama 5 parça girecek ve bütçemiz
# ~2000 token; 5 x 400 token ≈ 5 x 1200 karakter (Türkçede ~1 token = 3 karakter).
CHUNK_TARGET_CHARS = _int("CHUNK_TARGET_CHARS", 1200)
# Bundan küçük parça tek başına anlam taşımaz; komşusuyla birleştirilir.
CHUNK_MIN_CHARS = _int("CHUNK_MIN_CHARS", 300)
# Sert üst sınır: yapı bir bölme noktası sunmasa bile aşılmaz.
CHUNK_MAX_CHARS = _int("CHUNK_MAX_CHARS", 1800)
# Örtüşme YALNIZCA yapısal olmayan (boyut sınırından zorlanan) bölmelerde uygulanır.
CHUNK_OVERLAP_CHARS = _int("CHUNK_OVERLAP_CHARS", 200)
# MADDE BAZLI MOD: bir yapısal birim (MADDE, Article) bu tavanın altındaysa
# hedef boyut uygulanmaz, birim BÜTÜN kalır. Üstündeyse metin bazlı bölmeye
# düşer. 2200 ölçümle seçildi: MADDE 3 (1994 krk) bütün kalıyor ve 8.5.22756'da
# bütün kalan birim oranı %65 -> %79 çıkıyor. Daha yükseği (3000 -> %87)
# getirme keskinliğini düşürürdü.
# 3000 ve 5200 DENENDİ, GERİ ALINDI (ROADMAP §8u). 5200'de her madde bütün
# kalıyor ve getirme İYİLEŞİYOR (MRR 0.526 -> 0.577) — bölünmüş bir maddenin
# yarısı eksik anlam taşıdığı için gömme vektörü de bulanıklaşıyormuş. Ama
# cevap düştü (9/10 -> 8/10): çok maddeye yayılan bir soruda getirme doğal
# olarak EN BÜYÜK maddeleri seçiyor ve bağlam 6480 token'a çıkıp 8192'lik
# pencerede üretime yer bırakmıyor. 8 GB RAM'de num_ctx büyütülemediği için
# tavan 2200'de kalıyor.
UNIT_MAX_CHARS = _int("UNIT_MAX_CHARS", 2200)

# -------------------------------------------------------------- getirme
# Dense ve BM25'in her birinden alınacak aday sayısı (birleştirmeden önce).
SEARCH_CANDIDATES = _int("SEARCH_CANDIDATES", 20)
# LLM'e kaç parça gidecek. Az tutuyoruz: 4B model geniş bağlamda dağılıyor.
# Madde bazlı chunking'den sonra 5'ten 3'e indirildi: parçalar artık bütün
# madde taşıdığı için daha azı yetiyor. Ölçüm: hit@3 = hit@5 = 11/12, MRR
# ikisinde de 0.736 — altın sette hiçbir kayıp yok. Kazanç bellekte: bağlam
# ~9994'ten ~6488 karaktere iniyor ve istem 4096 token penceresine sığıyor.
# 6 denendi ve GERİ ALINDI: getirme ölçütünde bedavaydı (hit 12/12, kapsam
# 8/8) ama 8 GB RAM'de bağlamı 6488 -> 7818 karaktere çıkarınca KV önbelleği
# swap'i 11 GB'a şişirdi, Ollama modeli bellekten attı ve cevaplar zaman
# aşımına uğradı. Ölçüt iyileşirken sistem bozuldu (ROADMAP §8r).
CONTEXT_CHUNK_COUNT = _int("CONTEXT_CHUNK_COUNT", 5)
# Aynı bölümden en fazla kaç parça alınır. Kotasız, çok programlı bir
# sorunun 5 parçası da tek bölümden gelebiliyor (ROADMAP §6, Vaka 3).
MAX_PER_HEADING = _int("MAX_PER_HEADING", 2)
# RRF sabiti: büyük k sıra farklarını yumuşatır. Literatür varsayılanı.
RRF_K = _int("RRF_K", 60)
# RRF'te dense sıralamasının ağırlığı. 1:1 füzyon her iki uçta da
# kaybediyordu (ROADMAP §8q): dense tek olgulu soruda, BM25 çok kaynaklı
# soruda daha iyi. Eşit ağırlık "Tezli yüksek lisans"ı öldürüyordu —
# dense 1., BM25 13., RRF 6. sıraya koyuyordu ve k=5 dışında kalıyordu.
# 2 ölçümle seçildi: k=6 ve kota=2 ile hit@5 12/12 VE kanıt kapsamı 8/8.
# 2 DENENDİ VE GERİ ALINDI. Getirme ölçütlerini iyileştiriyordu
# (hit@5 11/12 -> 12/12, MRR 0.736 -> 0.806) ama uçtan uca ölçüm düştü:
# 12/12 -> 10/12. Sebep ölçüldü: dense ağırlığı "ales puan sınırı"nda
# MADDE 26'yı bağlamdan düşürüyor ve sanatta yeterliğin 60/80 eşikleri
# cevaptan kayboluyor. Getirme ölçütünün iyileşmesi cevabın iyileştiği
# anlamına gelmiyor (ROADMAP §8m'nin tekrarı). 1 = eşit ağırlık.
RRF_DENSE_AGIRLIK = _int("RRF_DENSE_AGIRLIK", 1)

# Başlık sıralamasının füzyondaki ağırlığı (üçüncü liste, bkz. search.py).
# Kaba ama kesin bir sinyal: sorulan şey bir madde başlığıysa o maddenin
# BÜTÜN parçalarını birden yukarı çeker. 0 = kapalı.
RRF_BASLIK_AGIRLIK = _float("RRF_BASLIK_AGIRLIK", 1.0)

# Başlık sıralamasına girmek için sorunun, parçanın KENDİ başlığındaki
# kelimelerin en az bu kadarını içermesi gerekir. Göreli skor eşiği (0.8)
# denendi ve düz dağılımda hiçbir şeyi elemedi (ROADMAP §8z).
BASLIK_KAPSAMA = _float("BASLIK_KAPSAMA", 0.67)



# Uzun bir liste iki chunk'a bölünmüşse komşusu da bağlama alınır.
# Yalnızca parça liste ortasında kesilmiş görünüyorsa (bkz. search.py). 0 = kapalı.
MAX_KOMSU = _int("MAX_KOMSU", 3)

# Alıntılar kullanıcıya gösterilmez ama üretim süresine biner.
# 3 -> 6 -> 10 denendi: kapsam değişmedi, süre iki katına çıktı.
MAX_ALINTI = _int("MAX_ALINTI", 3)

# --- takip soruları -------------------------------------------------------
# Kısa ve işaret sözcüklü sorular ("peki doktora?", "bunun süresi ne kadar?")
# tek başına aranınca hiçbir şey bulmuyor. Önceki soruyla birleştirilip
# aratılır — LLM çağrısı YOK, bu makinede ekstra çağrı 20-40 sn demek.
# Prompt sürümü: "v1" ölçülmüş taban (11/12), "v2" yeniden yapılandırılmış.
# Değiştirmek için .env: PROMPT_SURUM=v2
PROMPT_SURUM = _get("PROMPT_SURUM", "v1")

TAKIP_GECMIS = _int("TAKIP_GECMIS", 1)   # kaç önceki soru birleştirilir

# ---------------------------------------------------------------- döküm
# Her aşamanın JSON dökümünü yaz. Projenin 1 numaralı ilkesi: cevap kötü
# çıktığında hangi adımın bozduğunu tahmin etmeyiz, bakarız.
DOKUM_ENABLED = _get("DOKUM_ENABLED", "1") == "1"
# Tutulacak sorgu dökümü sayısı. Sorgu dökümünün değeri hızla eskir: az önce
# alınan kötü cevabı teşhis etmek içindir. Sınırsız birikince (652 klasör)
# klasör gözle taranamaz hale geliyor ve dökümün amacı olan gözlemlenebilirlik
# kayboluyor. 0 = sınırsız.
DOKUM_SORGU_LIMIT = _int("DOKUM_SORGU_LIMIT", 50)

# --------------------------------------------------------------- yükleme
SUPPORTED_EXTENSIONS = (".pdf", ".txt", ".md", ".markdown")
MAX_UPLOAD_BYTES = _int("MAX_UPLOAD_BYTES", 50 * 1024 * 1024)


def ensure_dirs() -> None:
    """Veri klasörlerini oluşturur (varsa dokunmaz)."""
    for d in (DATA_DIR, UPLOADS_DIR, DOKUM_DIR, CHROMA_DIR):
        d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    ensure_dirs()

    def bolum(baslik: str, satirlar: list[tuple[str, object]]) -> None:
        print(f"\n\033[1m{baslik}\033[0m")
        for ad, deger in satirlar:
            print(f"  {ad:<24} {deger}")

    print(f"\n\033[1mBelge Chatbot — ayarlar\033[0m")
    print(f"  .env {'okundu' if ENV_PATH.exists() else 'yok (varsayılanlar geçerli)'}")

    bolum("Yollar", [
        (d.name + "/", f"{d}  {'✓' if d.exists() else '✗ YOK'}")
        for d in (UPLOADS_DIR, DOKUM_DIR, CHROMA_DIR)
    ])
    bolum("Ollama", [
        ("OLLAMA_URL", OLLAMA_URL),
        ("EMBED_MODEL", f"{EMBED_MODEL}  ({EMBED_DIM} boyut, {EMBED_BATCH}'lı toplu)"),
        ("LLM_MODEL", f"{LLM_MODEL}  (temperature {LLM_TEMPERATURE})"),
    ])
    bolum("Chunking (karakter)", [
        ("hedef", CHUNK_TARGET_CHARS),
        ("en az / en çok", f"{CHUNK_MIN_CHARS} / {CHUNK_MAX_CHARS}"),
        ("örtüşme", f"{CHUNK_OVERLAP_CHARS}  (yalnızca zorlanan bölmelerde)"),
    ])
    bolum("Getirme", [
        ("aday sayısı", f"{SEARCH_CANDIDATES}  (dense ve BM25 ayrı ayrı)"),
        ("bağlama giren", CONTEXT_CHUNK_COUNT),
        ("başlık başına kota", MAX_PER_HEADING),
    ])
    bolum("Diğer", [
        ("döküm", "açık" if DOKUM_ENABLED else "KAPALI"),
        ("desteklenen uzantı", " ".join(SUPPORTED_EXTENSIONS)),
    ])
    print()
