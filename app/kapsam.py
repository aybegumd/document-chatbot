"""Kanıt kapsamı — getirme katmanlarını birbirinden ayırarak ölçer.

`hit@k` şunu sorar: "beklenen dizgi ilk k parçadan birinde geçiyor mu?"
Bu tek olgulu sorular için doğru ama çok kaynaklı soruyu göremez: bir dizgi
bulununca "geçti" der, cevabın diğer dalları bağlama girmemiş olsa bile
(ROADMAP §8m).

Kapsam şunu sorar: "tam bir cevap için GEREKEN kanıt parçalarının kaçı
bağlama girdi?"

Kanıt, parça id'siyle DEĞİL içerik imzasıyla tanımlanır — chunking değişince
id'ler kayar, imza kaymaz.

    python -m app.kapsam
"""

from __future__ import annotations

import re

from app import config, store
from app.embed import embed_query
from app.search import _cesitlilik, _get_bm25, _komsulari_ekle, _rrf

# Elle doğrulanmış kanıt kümeleri: soru -> {etiket: (ifade, birim)}
# Her ifade belgeden okunarak seçildi ve tek bir parçayı işaret ettiği
# doğrulandı. Yeni soru eklerken aynısı yapılmalı.
KANIT = {
    "Bütün ALES puan sınırları nelerdir, istisnalarıyla birlikte?": {
        "MADDE 5 · 55 + şart aranmaz": ("55 ALES puanına", "MADDE 5"),
        "MADDE 17 · 60 tezli YL": (
            "Tezli yüksek lisans derecesi ile doktora programına", "MADDE 17"),
        "MADDE 17 · konservatuvar istisnası": ("ALES puanı aranmaz", "MADDE 17"),
        "MADDE 26 · 60 sanatta yeterlik": (
            "Sanatta yeterlik çalışmasına başvurabilmek için", "MADDE 26"),
    },
    "ales puan sınırı": {
        "MADDE 5 · 55": ("55 ALES puanına", "MADDE 5"),
        "MADDE 17 · 60": (
            "Tezli yüksek lisans derecesi ile doktora programına", "MADDE 17"),
        "MADDE 17 · istisna": ("ALES puanı aranmaz", "MADDE 17"),
        "MADDE 26 · 60": (
            "Sanatta yeterlik çalışmasına başvurabilmek için", "MADDE 26"),
    },
}

KATMANLAR = ("dense", "bm25", "rrf", "rrf+çeşitlilik", "final (+komşu)")


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t)


def kanit_idleri(imzalar: dict) -> dict[str, str]:
    """İçerik imzalarını parça id'lerine çevirir: {id: etiket}"""
    d = store.get_collection().get(include=["documents", "metadatas"])
    out = {}
    for etiket, (ifade, birim) in imzalar.items():
        for cid, t, m in zip(d["ids"], d["documents"], d["metadatas"]):
            if _norm(ifade) in _norm(t) and m.get("unit") == birim:
                out[cid] = etiket
                break
    return out


def _havuz(q: str, aday: int):
    """Ham dense ve bm25 sıralamaları + parça bilgisi."""
    kayit = store.get_collection()
    d = kayit.query(query_embeddings=[embed_query(q)], n_results=aday,
                    include=["documents", "metadatas", "distances"])
    dense_ids = d["ids"][0]
    bilgi = {cid: {"id": cid, "text": t, "metadata": m,
                   "dense": round(1 - mes, 4), "bm25": 0.0, "rrf": 0.0}
             for cid, t, m, mes in zip(dense_ids, d["documents"][0],
                                       d["metadatas"][0], d["distances"][0])}
    lex_ids = []
    for cid, skor in _get_bm25().search(q, aday * 2):
        if cid not in bilgi:
            v = kayit.get(ids=[cid], include=["documents", "metadatas"])
            if not v["ids"]:
                continue
            bilgi[cid] = {"id": cid, "text": v["documents"][0],
                          "metadata": v["metadatas"][0], "dense": 0.0,
                          "bm25": 0.0, "rrf": 0.0}
        bilgi[cid]["bm25"] = round(skor, 3)
        lex_ids.append(cid)
    return dense_ids, lex_ids, bilgi


def katmanlar(q: str, k: int = None, aday: int = None) -> dict:
    """Her getirme katmanının döndürdüğü id listesi + ham havuzlar."""
    k = k or config.CONTEXT_CHUNK_COUNT
    aday = aday or config.SEARCH_CANDIDATES
    dense_ids, lex_ids, bilgi = _havuz(q, aday)
    # search() ile AYNI ağırlıkları kullanmalı; yoksa ölçüm araç ile kodun
    # farklı şeyler yapmasına yol açar (bir kez oldu: kapsam ağırlıksız
    # füzyonu ölçerken eval ağırlıklıyı ölçüyordu).
    fusion = _rrf([dense_ids, lex_ids],
                  agirliklar=[float(config.RRF_DENSE_AGIRLIK), 1.0])
    sirali = sorted(bilgi.values(), key=lambda x: -fusion.get(x["id"], 0))
    for x in sirali:
        x["rrf"] = fusion.get(x["id"], 0)
    cesit = _cesitlilik(sirali, k, config.MAX_PER_HEADING)
    return {
        "dense": dense_ids[:k],
        "bm25": lex_ids[:k],
        "rrf": [x["id"] for x in sirali[:k]],
        "rrf+çeşitlilik": [x["id"] for x in cesit],
        "final (+komşu)": [x["id"] for x in
                           _komsulari_ekle(cesit, config.MAX_KOMSU)],
        "havuz": {"dense": dense_ids, "bm25": lex_ids,
                  "rrf": [x["id"] for x in sirali]},
    }


def olc(q: str, imzalar: dict, k: int = None, aday: int = None) -> dict:
    kanit = kanit_idleri(imzalar)
    v = katmanlar(q, k, aday)
    return {
        "soru": q,
        "kanit": kanit,
        "kapsam": {ad: [c for c in kanit if c in v[ad]] for ad in KATMANLAR},
        "kacan": {ad: [kanit[c] for c in kanit if c not in v[ad]]
                  for ad in KATMANLAR},
        "sira": {c: {ad: (v["havuz"][ad].index(c) + 1
                          if c in v["havuz"][ad] else None)
                     for ad in ("dense", "bm25", "rrf")} for c in kanit},
    }


# ---------------------------------------------------------------------------
def _yazdir(r: dict) -> None:
    n = len(r["kanit"])
    print(f"\n  \033[1m{r['soru']}\033[0m")
    print(f"  kanıt kümesi: {n} parça\n")
    print(f"  {'katman':<18} {'kapsam':>7}  kaçan")
    print("  " + "-" * 74)
    for ad in KATMANLAR:
        b = len(r["kapsam"][ad])
        renk = "\033[92m" if b == n else "\033[91m"
        print(f"  {ad:<18} {renk}{b}/{n}\033[0m{'':>4}  "
              f"{', '.join(r['kacan'][ad]) or '—'}")
    print(f"\n  {'kanıt':<38} {'dense':>6} {'bm25':>6} {'rrf':>6}")
    for cid, etiket in r["kanit"].items():
        s = r["sira"][cid]
        g = lambda a: str(s[a]) if s[a] else "—"
        print(f"  {etiket:<38} {g('dense'):>6} {g('bm25'):>6} {g('rrf'):>6}")


if __name__ == "__main__":
    print(f"\n\033[1mKanıt kapsamı\033[0m — k={config.CONTEXT_CHUNK_COUNT} · "
          f"aday havuzu={config.SEARCH_CANDIDATES}")
    for soru, imzalar in KANIT.items():
        _yazdir(olc(soru, imzalar))
    print()
