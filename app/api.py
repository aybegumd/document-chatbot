"""HTTP API — React arayüzünün beklediği sözleşme.

Sözleşme arayüzden türetildi: uç adları, alan adları ve SSE olay türleri
`frontend/src/api.ts` ve `tipler.ts`'ten alındı.

    GET    /api/saglik          sistem durumu
    GET    /api/belgeler        yüklü belgeler
    POST   /api/belgeler        dosya yükle (arka planda indekslenir)
    GET    /api/isler/{is_id}   yükleme durumu
    DELETE /api/belgeler/{id}   belgeyi ve parçalarını sil
    POST   /api/sor/akis        soru sor (SSE: asama · metin · kaynak · bitti)

Belge kimliği iki katmanlı: arayüz tamsayı id bekler, depo içerik özeti
(sha256) kullanır. `data/belgeler.json` ikisini eşler.

    python -m app.api
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import config, store
from app.answer import answer_stream, cekimser_mesaji
from app.prompt import build_context
from app.search import search

KAYIT = config.DATA_DIR / "belgeler.json"
_kilit = threading.Lock()
_isler: dict[str, dict] = {}          # is_id -> durum (bellekte; yükleme kısa ömürlü)


# --- Belge kaydı -----------------------------------------------------------
def _kayit_oku() -> dict:
    if KAYIT.exists():
        return json.loads(KAYIT.read_text(encoding="utf-8"))
    return {"sonraki_id": 1, "belgeler": {}}


def _kayit_yaz(k: dict) -> None:
    KAYIT.write_text(json.dumps(k, ensure_ascii=False, indent=2), encoding="utf-8")


def _kaydet(doc_id: str, bilgi: dict) -> int:
    """Belgeyi kaydeder, tamsayı id döner. Aynı içerik aynı id'yi alır."""
    with _kilit:
        k = _kayit_oku()
        mevcut = next((b for b in k["belgeler"].values() if b["doc_id"] == doc_id), None)
        if mevcut:
            mevcut.update(bilgi)
            _kayit_yaz(k)
            return mevcut["id"]
        yeni_id = k["sonraki_id"]
        k["sonraki_id"] += 1
        k["belgeler"][str(yeni_id)] = {"id": yeni_id, "doc_id": doc_id, **bilgi}
        _kayit_yaz(k)
        return yeni_id


def _belge(id_: int) -> dict | None:
    return _kayit_oku()["belgeler"].get(str(id_))


def _doc_idler(belge_idleri: list[int] | None) -> list[str] | None:
    if not belge_idleri:
        return None
    k = _kayit_oku()["belgeler"]
    return [k[str(i)]["doc_id"] for i in belge_idleri if str(i) in k]


# --- Şemalar (frontend/src/tipler.ts ile birebir) --------------------------
class Belge(BaseModel):
    id: int
    dosya_adi: str
    baslik: str
    sayfa_sayisi: int
    parca_sayisi: int
    boyut: int = 0
    durum: str


class Anahat(BaseModel):
    birim: str
    baslik: str
    sayfa: int
    tur: str = "body"      # "kunye" = belge künyesi, içerik değil


class BelgeAnahati(BaseModel):
    maddeler: list[Anahat]
    ornek_sorular: list[str]


class Is(BaseModel):
    is_id: str
    dosya_adi: str
    durum: str
    belge_id: int | None = None
    yeni: bool | None = None
    hata: str | None = None
    uyari: str | None = None


class Kaynak(BaseModel):
    etiket: str
    dosya_adi: str
    konum: str
    baslik: str
    alinti: str | None = None


class Dogrulama(BaseModel):
    groundedness: float
    destek: float
    kapsama: float
    zayif_kaynakli_sayilar: list[str] = []
    # Cevabın dayandığı cümle BİRDEN ÇOK maddede birebir geçiyor ve sorunun
    # işaret ettiği madde onlardan biri değil. Cevabı engellemez; kanıtın
    # sayıyı tek başına dayanaklandıramadığını söyler (bkz. answer.kalip_denetimi).
    kalip_uyarisi: bool = False
    kalip_birimleri: list[str] = []


class CevapSonucu(BaseModel):
    soru: str
    cevap: str
    cekimser: bool
    cekimserlik_sebebi: str | None = None
    kaynaklar: list[Kaynak] = []
    ek_kanit: str | None = None
    ek_kanit_kaynagi: str | None = None
    dogrulama: Dogrulama | None = None
    guven: float = 0.0
    sure_ms: int = 0


class Saglik(BaseModel):
    durum: str
    model: str
    embedding_modeli: str
    belge_sayisi: int
    parca_sayisi: int
    ollama: bool
    desteklenen_uzantilar: list[str] = []


class SoruIstegi(BaseModel):
    soru: str = Field(min_length=1, max_length=1000)
    belge_idleri: list[int] | None = None
    # Önceki SORULAR (cevaplar değil). Takip sorularındaki işaret sözcüğünü
    # çözmek için kullanılır; sunucu durum tutmaz, geçmişi arayüz gönderir.
    gecmis: list[str] | None = Field(default=None, max_length=10)


app = FastAPI(title="Belge Chatbotu")


# --- Uçlar -----------------------------------------------------------------
@app.get("/api/saglik", response_model=Saglik)
def saglik() -> Saglik:
    import urllib.error, urllib.request
    try:
        urllib.request.urlopen(f"{config.OLLAMA_URL}/api/tags", timeout=3).read()
        ayakta = True
    except (urllib.error.URLError, OSError):
        ayakta = False
    belgeler_ = _kayit_oku()["belgeler"]
    return Saglik(
        durum="hazir" if ayakta else "ollama-yok",
        model=config.LLM_MODEL,
        embedding_modeli=config.EMBED_MODEL,
        belge_sayisi=len(belgeler_),
        parca_sayisi=store.count() if belgeler_ else 0,
        ollama=ayakta,
        desteklenen_uzantilar=list(config.SUPPORTED_EXTENSIONS),
    )


@app.get("/api/belgeler", response_model=list[Belge])
def belgeler() -> list[Belge]:
    return [Belge(**{k: v for k, v in b.items() if k != "doc_id"})
            for b in _kayit_oku()["belgeler"].values()]


@app.get("/api/belgeler/{belge_id}/anahat", response_model=BelgeAnahati)
def anahat(belge_id: int) -> BelgeAnahati:
    """Belgenin madde/başlık listesi + tıklanabilir örnek sorular.

    NEDEN: kullanıcı belgede ne olduğunu bilmeden ne soracağını da bilmiyor.
    Liste indeksleme sırasında ZATEN çıkarılmış başlık zincirinden gelir;
    yeni bir hesap ya da LLM çağrısı yoktur.

    Her belgede yapısal birim (MADDE) yoktur — iç denetim prosedüründe
    numaralı başlıklar var ("5.5. İç Denetim Standartları"). Birim yoksa
    başlığın son halkasına düşülür, böylece anahat boş kalmaz.
    """
    kayit = _kayit_oku()["belgeler"].get(str(belge_id))
    if not kayit:
        raise HTTPException(404, "Belge bulunamadı.")
    h = store.get_collection().get(where={"doc_id": kayit["doc_id"]},
                                   include=["metadatas"])
    gorulen, maddeler = set(), []
    for m in sorted(h["metadatas"], key=lambda x: x["chunk_index"]):
        birim = m.get("unit") or ""
        baslik = (m.get("heading") or "").split(" > ")[-1].strip()
        anahtar = birim or baslik
        # Bölünmüş bir madde birden çok parçadır; anahatta bir kez görünür.
        if not anahtar or anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        maddeler.append(Anahat(birim=birim, baslik=baslik,
                               sayfa=int(m.get("page_start", 0)),
                               tur=m.get("kind", "body")))
    return BelgeAnahati(maddeler=maddeler,
                        ornek_sorular=_ornek_sorular(maddeler))


# Her yönetmelikte bulunan ve soru olarak bir şey öğretmeyen başlıklar.
_GENEL_BASLIK = {"amaç", "kapsam", "dayanak", "tanımlar", "yürürlük",
                 "yürütme", "genel hükümler", "diğer hükümler", "amaç ve kapsam"}
_BOLUM_BASI = re.compile(r"^(birinci|ikinci|üçüncü|dördüncü|beşinci|altıncı|"
                         r"yedinci|sekizinci)\s+bölüm", re.IGNORECASE)
# "5.1. İç Denetim…" gibi numaralı başlık soru cümlesi olarak okunmuyor.
# Numara başta ya da ortada olabilir ("UYGULAMA ESASLARI 5.1. …"), ikisi de elenir.
_NUMARALI = re.compile(r"(^|\s)\d+\.\d")


def _ornek_sorular(maddeler: list[Anahat]) -> list[str]:
    """Başlıklardan en çok üç soru türetir — deterministik, LLM yok.

    Elenenler ölçülerek belirlendi: belge adının kendisi ("TED ÜNİVERSİTESİ …
    YÖNERGESİ nedir?"), bölüm başlıkları ("İKİNCİ BÖLÜM … nedir?") ve her
    belgede bulunan genel başlıklar soru olarak işe yaramıyor.
    """
    secilen = []
    for m in maddeler:
        b = m.baslik.strip()
        kelime = b.split()
        if (not b or m.tur != "body"              # künye içerik değil
                or b.lower() in _GENEL_BASLIK
                or _BOLUM_BASI.match(b) or _NUMARALI.search(b)
                or b.endswith((":", ";", ","))    # gövde cümlesinin devamı
                or not 2 <= len(kelime) <= 7 or len(b) > 55
                or b.isupper()):                  # tamamı büyük harf = belge adı
            continue
        soru = f"{b[0].upper()}{b[1:]} nedir?"
        if soru in secilen:          # iki madde aynı başlığı paylaşabiliyor
            continue
        secilen.append(soru)
        if len(secilen) == 3:
            break
    return secilen


def _indeksle(is_id: str, yol: Path, dosya_adi: str) -> None:
    """Arka planda çalışır — yükleme isteği beklemesin."""
    try:
        yeni = store.doc_id(yol) not in {
            b["doc_id"] for b in _kayit_oku()["belgeler"].values()}
        ozet = store.index_file(yol)
        belge_id = _kaydet(ozet["doc_id"], {
            "dosya_adi": dosya_adi,
            "baslik": dosya_adi,
            "sayfa_sayisi": ozet["page_count"],
            "parca_sayisi": ozet["chunk_count"],
            "boyut": yol.stat().st_size,
            "durum": "ready",
        })
        ocr = ozet.get("ocr_gereken") or []
        uyari = None
        if ocr:
            uyari = (f"{len(ocr)} sayfa taranmış görüntü ({', '.join(map(str, ocr[:5]))}"
                     f"{'…' if len(ocr) > 5 else ''}). Bu sayfalardan metin "
                     f"çıkarılamadı, soruları cevaplayamayabilir.")
        elif ozet.get("no_structure"):
            uyari = ("Belgede başlık yapısı bulunamadı; parçalama metin bazlı "
                     "yapıldı. Cevaplarda kaynak konumu daha kaba olabilir.")
        _isler[is_id].update(durum="hazir", belge_id=belge_id, yeni=yeni,
                             uyari=uyari)
    except Exception as e:
        _isler[is_id].update(durum="hata", hata=str(e))


@app.post("/api/belgeler", response_model=Is)
async def yukle(dosya: UploadFile = File(...)) -> Is:
    ad = Path(dosya.filename or "belge").name
    if Path(ad).suffix.lower() not in config.SUPPORTED_EXTENSIONS:
        raise HTTPException(400, f"Desteklenmeyen dosya türü. "
                                 f"Kabul edilenler: {', '.join(config.SUPPORTED_EXTENSIONS)}")
    config.ensure_dirs()
    hedef = config.UPLOADS_DIR / ad
    with hedef.open("wb") as f:
        shutil.copyfileobj(dosya.file, f)
    if hedef.stat().st_size > config.MAX_UPLOAD_BYTES:
        hedef.unlink(missing_ok=True)
        raise HTTPException(400, f"Dosya çok büyük "
                                 f"(en fazla {config.MAX_UPLOAD_BYTES // 1024 // 1024} MB).")

    is_id = uuid.uuid4().hex[:12]
    _isler[is_id] = {"is_id": is_id, "dosya_adi": ad, "durum": "isleniyor",
                     "belge_id": None, "yeni": None, "hata": None}
    threading.Thread(target=_indeksle, args=(is_id, hedef, ad), daemon=True).start()
    return Is(**_isler[is_id])


@app.get("/api/isler/{is_id}", response_model=Is)
def is_durumu(is_id: str) -> Is:
    if is_id not in _isler:
        raise HTTPException(404, "İş bulunamadı.")
    return Is(**_isler[is_id])


@app.delete("/api/belgeler/{belge_id}", status_code=204)
def sil(belge_id: int) -> None:
    b = _belge(belge_id)
    if not b:
        raise HTTPException(404, "Belge bulunamadı.")
    store.delete_document(b["doc_id"])
    with _kilit:
        k = _kayit_oku()
        k["belgeler"].pop(str(belge_id), None)
        _kayit_yaz(k)


def _kaynak(k: dict) -> Kaynak:
    yer = [f"s. {k['sayfa']}"]
    if k.get("birim"):
        yer.append(k["birim"])
    return Kaynak(etiket=k["etiket"], dosya_adi=k["dosya"],
                  konum=" · ".join(yer), baslik=k.get("baslik") or "",
                  alinti=k.get("alinti"))


def _sse(olay: str, veri: dict) -> str:
    return f"event: {olay}\ndata: {json.dumps(veri, ensure_ascii=False)}\n\n"


@app.post("/api/sor/akis")
def sor_akis(istek: SoruIstegi):
    """Soruyu cevaplar ve ilerlemeyi SSE ile bildirir.

    Aşama olayları gerçek: arama bittiğinde hangi parçaların geldiği,
    üretim bittiğinde kaç alıntının doğrulandığı gönderilir. Kullanıcı
    20 saniye boş ekrana bakmasın diye değil — ne olduğunu görsün diye.
    """
    def uret():
        t0 = time.time()
        doc_idler = _doc_idler(istek.belge_idleri)
        try:
            for olay, veri in answer_stream(istek.soru, belge_idleri=doc_idler,
                                            gecmis=istek.gecmis):
                if olay != "bitti":
                    yield _sse(olay, _kaynak(veri).model_dump()
                               if olay == "kaynak" else veri)
                    continue
                r, d = veri, veri["dogrulama"]
                yield _sse("bitti", CevapSonucu(
                    soru=r["soru"], cevap=r["cevap"], cekimser=r["cekimser"],
                    cekimserlik_sebebi=(cekimser_mesaji(r.get("bilinmeyen_terimler", []))
                                        if r["cekimser"] else None),
                    kaynaklar=[_kaynak(k) for k in r["kaynaklar"]],
                    dogrulama=Dogrulama(
                        groundedness=d["sadakat"], destek=d["sadakat"],
                        kapsama=1.0 if r["kaynaklar"] else 0.0,
                        zayif_kaynakli_sayilar=d["dayanaksiz_sayilar"],
                        kalip_uyarisi=d.get("kalip", {}).get("uyumsuz", False),
                        kalip_birimleri=d.get("kalip", {}).get("birimler", [])),
                    guven=0.0 if r["cekimser"] else d["sadakat"],
                    sure_ms=int((time.time() - t0) * 1000),
                ).model_dump())
        except Exception as e:
            yield _sse("iptal", {"sebep": str(e)})

    return StreamingResponse(uret(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    import os

    import uvicorn

    # reload VARSAYILAN OLARAK KAPALI. Açıkken WatchFiles app/ altındaki
    # __pycache__ değişimlerini de görüp sunucuyu yeniliyor; ChromaDB istemcisi
    # bu yeniden yüklemeden sağ çıkmıyor ve hata vermeden yanlış sonuç
    # döndürüyordu. Kod değişince sunucuyu elle yeniden başlat.
    config.ensure_dirs()
    yenile = os.environ.get("RELOAD", "0") == "1"
    ek = {"reload_dirs": [str(config.PROJECT_ROOT / "app")]} if yenile else {}
    uvicorn.run("app.api:app", host="127.0.0.1", port=8000, log_level="info",
                reload=yenile, **ek)
