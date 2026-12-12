"""Ollama üzerinden embedding üretimi.

SORGU VE BELGE AYNI YOLDAN GEÇER. Ayrı bir "sorgu gömücüsü" yok; ayrı yollar
açmak ileride birinin sessizce değişmesi demektir.

SORGU ÖNEKİ YOK. bge-m3 simetriktir; önek eklemek bu korpusta doğru/yanlış
ayrımını bozuyordu (ayrım +0.3975 -> +0.2818).

GÖMÜLEN METİN, CHUNK METNİ DEĞİLDİR: başına başlık zinciri eklenir.
"Bu süre 20 iş günüdür" tek başına "staj süresi" sorgusuna zayıf eşleşir.

    python -m app.embed <dosya>
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from collections.abc import Sequence

from app import config

Vector = list[float]


class EmbeddingError(RuntimeError):
    """Ollama'ya ulaşılamadı veya beklenmeyen yanıt geldi."""


def embedding_text(chunk: dict) -> str:
    """Vektöre çevrilecek metin: başlık zinciri + gövde.

    Chunk metni zaten kendi başlığıyla başlıyorsa YALNIZCA o son halka atlanır;
    üst halkalar korunur. Aksi halde "Tanımlar" parçası hangi belgenin hangi
    bölümüne ait olduğunu kaybederdi.
    """
    baslik = chunk.get("heading") or ""
    if not baslik:
        return chunk["text"]
    halkalar = baslik.split(" > ")
    if halkalar and chunk["text"].startswith(halkalar[-1]):
        halkalar = halkalar[:-1]
    return f"{' > '.join(halkalar)}\n{chunk['text']}" if halkalar else chunk["text"]


def _normalize(v: Vector) -> Vector:
    """L2 normalizasyon — kosinüs benzerliği nokta çarpımına eşit olsun.

    bge-m3 zaten normalize dönüyor; yine de uyguluyoruz çünkü bu bir VARSAYIM
    ve varsayımı koda gömmek yerine garanti etmek ucuz. Zaten normalize ise
    işlem hiçbir şeyi değiştirmez.
    """
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v] if norm else v


def _post(texts: Sequence[str]) -> list[Vector]:
    istek = urllib.request.Request(
        f"{config.OLLAMA_URL}/api/embed",
        json.dumps({"model": config.EMBED_MODEL, "input": list(texts),
                    "keep_alive": config.OLLAMA_KEEP_ALIVE}).encode(),
        {"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(istek, timeout=config.OLLAMA_TIMEOUT) as r:
            vektorler = json.loads(r.read())["embeddings"]
    except urllib.error.URLError as e:
        # A1'de ertelediğimiz kontrol burada: Ollama kapalıyken hata, ağ
        # kütüphanesinin içinden anlaşılmaz bir bağlantı hatası olarak
        # geliyordu. Kod hatası gibi görünüyordu, oysa yapılacak şey belli.
        raise EmbeddingError(
            f"Ollama'ya ulaşılamadı ({config.OLLAMA_URL}): {e.reason}. "
            f"'ollama serve' çalışıyor mu?"
        ) from e
    except (KeyError, ValueError) as e:
        raise EmbeddingError(f"Beklenmeyen yanıt biçimi: {e}") from e

    if len(vektorler) != len(texts):
        raise EmbeddingError(
            f"{len(texts)} metin gönderildi, {len(vektorler)} vektör döndü")
    # Sessiz boyut uyumsuzluğu en pahalı hata türü: yanlış boyutlu vektör
    # depoya yazılırsa hata çok sonra, anlaşılmaz bir yerde patlar.
    if vektorler and len(vektorler[0]) != config.EMBED_DIM:
        raise EmbeddingError(
            f"Model {len(vektorler[0])} boyutlu vektör üretti, "
            f"config.EMBED_DIM={config.EMBED_DIM} bekliyor. "
            f"Model değiştiyse EMBED_DIM de değişmeli.")
    return [_normalize(v) for v in vektorler]


def embed_texts(texts: Sequence[str], ilerleme=None) -> list[Vector]:
    """Metinleri toplu halde vektöre çevirir."""
    if not texts:
        return []
    out: list[Vector] = []
    n = max(1, config.EMBED_BATCH)
    for i in range(0, len(texts), n):
        out.extend(_post(texts[i:i + n]))
        if ilerleme:
            ilerleme(min(i + n, len(texts)), len(texts))
    return out


def embed_query(text: str) -> Vector:
    """Sorguyu vektöre çevirir — belgelerle AYNI yoldan."""
    return embed_texts([text])[0]


def embed_chunks(chunks: list[dict], ilerleme=None) -> list[Vector]:
    return embed_texts([embedding_text(c) for c in chunks], ilerleme)


# ---------------------------------------------------------------------------
def _report(hedef: str) -> None:
    from app import dokum
    from app.chunk import chunk_file

    belge, chunks, _ = chunk_file(hedef)
    print(f"\n\033[1m{belge['filename']}\033[0m — {len(chunks)} chunk gömülüyor…")

    metinler = [embedding_text(c) for c in chunks]
    vektorler = embed_chunks(chunks)

    normlar = [math.sqrt(sum(x * x for x in v)) for v in vektorler]
    uzunluk = [len(m) for m in metinler]
    print(f"  boyut: {len(vektorler[0])}  "
          f"(config.EMBED_DIM={config.EMBED_DIM} \033[92m✓\033[0m)")
    print(f"  norm : en küçük {min(normlar):.4f} · en büyük {max(normlar):.4f}")
    print(f"  gömülen metin uzunluğu: {min(uzunluk)}-{max(uzunluk)} karakter "
          f"(chunk metni + başlık zinciri)")

    print(f"\n  \033[1mgömülen metin örneği (chunk #2)\033[0m")
    ornek = metinler[2] if len(metinler) > 2 else metinler[0]
    print(f"    {ornek[:230]}…")

    dokum.yaz(belge["filename"], "04_embed", {
        "filename": belge["filename"],
        "model": config.EMBED_MODEL,
        "dim": len(vektorler[0]),
        "count": len(vektorler),
        "vectors": [
            {"chunk_index": c["chunk_index"],
             "embedding_text": m[:300],
             "norm": round(n, 6),
             "ilk_5": [round(x, 5) for x in v[:5]]}
            for c, m, v, n in zip(chunks, metinler, vektorler, normlar)
        ],
    })
    print(f"\n  döküm: {dokum.klasor(belge['filename']) / '04_embed.json'}\n")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    _report(sys.argv[1])
