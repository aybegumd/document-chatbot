"""ChromaDB vektör deposu.

KİMLİK: belge kimliği dosya adı DEĞİL, içeriğin sha256'sı.
    doc_id   = sha256[:16]
    chunk_id = "<doc_id>:<chunk_index>"

Aynı belge ikinci kez yüklenirse aynı id'leri üretir (upsert, kopya olmaz).
Aynı adlı farklı iki belge çakışmaz — dosya adına dayalı kimlikte ikincisi
birincinin üzerine yazar ve kullanıcı hiçbir hata görmez.

    python -m app.store <dosya>    python -m app.store --hepsi
    python -m app.store --durum
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from app import config, dokum
from app.chunk import chunk_file
from app.embed import embed_chunks

COLLECTION = "chunks"
_client = None
_client_pid = None


def _yeni_istemci():
    import chromadb
    from chromadb.api.shared_system_client import SharedSystemClient

    config.ensure_dirs()
    try:
        SharedSystemClient._identifier_to_system.clear()
    except AttributeError:
        pass
    return chromadb.PersistentClient(path=str(config.CHROMA_DIR))


def get_collection():
    """Koleksiyonu açar (yoksa kurar).

    İstemci, kurulduğu sürecin PID'siyle saklanır. Süreç çatallanır ya da
    sunucu kendini yeniden yüklerse ChromaDB'nin yerel bağlayıcısı geçersiz
    kalır; bu durumda istemci baştan kurulur. Kontrol olmadan bozuk istemci
    hata vermeden yanlış sonuç döndürebiliyor (ölçüldü: 04.09).
    """
    global _client, _client_pid
    if _client is None or _client_pid != os.getpid():
        _client, _client_pid = _yeni_istemci(), os.getpid()
    try:
        return _client.get_or_create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine"})
    except Exception:
        _client, _client_pid = _yeni_istemci(), os.getpid()
        return _client.get_or_create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine"})


def doc_id(path: Path) -> str:
    """Belge kimliği = içeriğin sha256'sı. Ad değişse de kimlik aynı kalır."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _metadata(chunk: dict, belge_id: str, dosya_adi: str) -> dict:
    """Chroma metadata'sı None kabul etmez; her alan dolu tipte olmalı."""
    return {
        "doc_id": belge_id,
        "filename": dosya_adi,
        "chunk_index": int(chunk["chunk_index"]),
        "heading": chunk.get("heading") or "",
        # Yapısal birim ("MADDE 13", "Article II"). Retrieval yapısal filtre
        # için kullanabilir; kaynak gösteriminde de doğrudan işe yarar.
        "unit": chunk.get("unit") or "",
        # Çeşitlilik kotası (B3) bu alana göre gruplayacak: aynı üst bölümden
        # gelen parçalar bağlamın tamamını kaplamasın.
        "section": (chunk.get("heading") or "").split(" > ")[0],
        "page_start": int(chunk.get("page_start", 0)),
        "page_end": int(chunk.get("page_end", 0)),
        "char_start": int(chunk.get("char_start", 0)),
        "char_end": int(chunk.get("char_end", 0)),
        "kind": chunk.get("kind", "body"),
    }


def index_file(path: str | Path, ilerleme=None) -> dict:
    """Bir belgeyi baştan sona işler ve depoya yazar."""
    path = Path(path)
    belge_id = doc_id(path)
    belge, chunks, st = chunk_file(path)
    vektorler = embed_chunks(chunks, ilerleme)

    kayit = get_collection()
    kayit.upsert(
        ids=[f"{belge_id}:{c['chunk_index']}" for c in chunks],
        embeddings=vektorler,
        documents=[c["text"] for c in chunks],
        metadatas=[_metadata(c, belge_id, belge["filename"]) for c in chunks],
    )

    ozet = {
        "filename": belge["filename"],
        "doc_id": belge_id,
        "page_count": belge["page_count"],
        "chunk_count": len(chunks),
        "heading_count": st["heading_count"],
        "no_structure": st["no_structure"],
        # Metni olmayan ama görseli olan sayfalar: belge TARANMIŞ demektir ve
        # o sayfalardan hiçbir şey çıkarılamaz. Sessiz kalmak en kötüsü olurdu:
        # kullanıcı belgeyi yüklemiş sanıp cevap alamamasına anlam veremezdi.
        "ocr_gereken": [p["page_no"] for p in belge.get("pages", [])
                        if p.get("needs_ocr")],
        "embed_model": config.EMBED_MODEL,
        "embed_dim": config.EMBED_DIM,
        "collection": COLLECTION,
        "ids": [f"{belge_id}:{c['chunk_index']}" for c in chunks],
    }
    dokum.yaz(belge["filename"], "05_index", ozet)
    return ozet


def delete_document(belge_id: str) -> int:
    """Bir belgenin tüm parçalarını siler. Silinen parça sayısını döner."""
    kayit = get_collection()
    mevcut = kayit.get(where={"doc_id": belge_id}, include=[])
    if mevcut["ids"]:
        kayit.delete(ids=mevcut["ids"])
    return len(mevcut["ids"])


def documents() -> list[dict]:
    """Depodaki belgeler: kimlik, ad, parça sayısı."""
    kayit = get_collection()
    hepsi = kayit.get(include=["metadatas"])
    gruplar: dict[str, dict] = {}
    for m in hepsi["metadatas"]:
        g = gruplar.setdefault(m["doc_id"], {
            "doc_id": m["doc_id"], "filename": m["filename"],
            "chunk_count": 0, "pages": 0})
        g["chunk_count"] += 1
        g["pages"] = max(g["pages"], m.get("page_end", 0))
    return sorted(gruplar.values(), key=lambda g: g["filename"])


def count() -> int:
    return get_collection().count()


# ---------------------------------------------------------------------------
def _durum() -> None:
    belgeler = documents()
    print(f"\n\033[1mDepo\033[0m — {config.CHROMA_DIR}")
    print(f"  {len(belgeler)} belge · {count()} parça · "
          f"{config.EMBED_MODEL} ({config.EMBED_DIM} boyut)\n")
    if belgeler:
        print(f"  {'doc_id':<18} {'parça':>6}  belge")
        for b in belgeler:
            print(f"  {b['doc_id']:<18} {b['chunk_count']:>6}  {b['filename']}")
    print()


def _indeksle(hedefler: list[Path]) -> None:
    print()
    toplam = 0
    for yol in hedefler:
        try:
            ozet = index_file(yol)
        except Exception as e:
            print(f"  \033[91m{yol.name}: {e}\033[0m")
            continue
        toplam += ozet["chunk_count"]
        uyari = " \033[93m[yapı yok]\033[0m" if ozet["no_structure"] else ""
        print(f"  \033[92m✓\033[0m {ozet['filename'][:38]:<40} "
              f"{ozet['chunk_count']:>4} parça · {ozet['heading_count']:>3} başlık "
              f"· {ozet['doc_id']}{uyari}")
    print(f"\n  toplam {toplam} parça indekslendi · depoda {count()} parça var\n")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    if sys.argv[1] == "--durum":
        _durum()
    elif sys.argv[1] == "--hepsi":
        _indeksle(sorted(p for p in config.UPLOADS_DIR.iterdir()
                         if p.suffix.lower() in config.SUPPORTED_EXTENSIONS))
    else:
        _indeksle([Path(sys.argv[1])])
