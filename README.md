# Belge Chatbotu

Şirket belgelerini yükleyip içinde doğal dille arama yapabilen, cevabı
**kaynağıyla birlikte** veren chatbot. Tamamen yerel çalışır — hiçbir belge
makineden çıkmaz.

Temel ilke: sistem uydurmaz. Bilmiyorsa "bulamadım" der, bildiğinde de
**nereden bildiğini gösterir.**

![Arayüz: çok durumlu bir soruya sayfa ve madde atıflı cevap](docs/ekran.png)

Yukarıdaki cevap tek bir eşik değil, fakülte ve bölüme göre **dört ayrı
durum** içeriyor; her biri geldiği sayfaya ve maddeye bağlı. Soldaki listede
bir belge adı karartılmıştır — o belge kamuya açık değil.

> **In English** — A fully local RAG chatbot for institutional documents
> (Turkish regulations, procedures, contracts). Hybrid retrieval combines dense
> embeddings with two BM25 indexes (body and headings) fused by RRF; chunking is
> structure-aware, splitting on the document's own units (articles) rather than
> fixed sizes. Answers are verified **deterministically — no LLM judge**: every
> quote must match the source verbatim and every number must appear in the
> evidence. The system abstains when the sources do not answer the question.
>
> Measured on a 24-question golden set: **20/24 correct answers · 23/24
> retrieval hit@5 · 5/5 abstention on out-of-scope questions · 127 unit tests.**
> Every accepted *and rejected* design decision is recorded with its measurement
> in [ROADMAP.md](ROADMAP.md).
>
> Stack: Python · PyMuPDF · ChromaDB · Ollama (bge-m3 + qwen3:4b-instruct) ·
> FastAPI + SSE · React + Vite. Runs entirely offline on an 8 GB laptop.

---

## Kurulum

Gereksinimler: Python 3.12+, [Ollama](https://ollama.com), Node 20+

```bash
ollama pull bge-m3
ollama pull qwen3:4b-instruct
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
cd frontend && npm install
```

## Çalıştırma

İki terminal gerekir. Arka uç:

```bash
.venv/bin/python -m app.api
```

Arayüz:

```bash
cd frontend && npm run dev
```

Sonra `http://localhost:5173`

Kısa çalıştırma notu ve sorun giderme: [CALISTIR.md](CALISTIR.md)

> **Kod değiştiyse arka ucu yeniden başlat.** Otomatik yenileme bilerek kapalı:
> açıkken ChromaDB'yi sessizce bozuyordu (ROADMAP §7).

Arayüzde bir belgenin yanındaki **▸** düğmesi belgenin içindekiler listesini
ve üç örnek soruyu açar. Örnek sorular belgenin kendi başlıklarından
deterministik olarak türetilir — LLM çağrısı yoktur. Amaç ilk temas sorununu
çözmek: kullanıcı belgede ne olduğunu bilmeden ne soracağını da bilmiyor.

Yükleme sonrası belgede **taranmış sayfa** ya da **yapı sinyali yokluğu**
tespit edilirse uyarı gösterilir. Bunlar hata değildir ama cevap kalitesini
etkiler; sessiz kalmak en kötü seçenekti.

Belge eklemek için arayüzden sürükle-bırak yeterli. Komut satırından:

```bash
.venv/bin/python -m app.store data/uploads/belge.pdf
```

### Hemen denemek için

Depoda gerçek kurum belgesi yoktur. Denemek için birlikte gelen **uydurma**
örnek yönergeyi indeksleyin:

```bash
.venv/bin/python -m app.store data/ornek/ornek_yonerge.md
```

Sonra şunları sorabilirsiniz: *"Zorunlu staj kaç iş günüdür?"*,
*"Önceki stajlar saydırılabilir mi?"*, *"Staj değerlendirmesi nasıl yapılır?"*
Kendi belgelerinizi `data/uploads/` altına koyun; o klasör depoya dâhil
değildir.

---

## Mimari

```
YÜKLEME (belge başına bir kez)

  PDF / TXT / MD
   ├─ parse       PyMuPDF; her satır: metin, punto, kalınlık, koordinat, char offset
   ├─ temizlik    header/footer ayıklama (muhafazakâr)
   ├─ yapı        başlık ve birim sınırı tespiti
   ├─ chunk       yapı-farkında bölme, başlık zinciri taşıyarak
   ├─ embed       Ollama /api/embed · bge-m3 · 1024 boyut
   └─ store       ChromaDB (vektör) + belgeler.json (kayıt)

SORGU (her soruda)

  soru
   ├─ dense arama (ChromaDB)  ─┐
   ├─ BM25 (gövde)            ─┼─ RRF ─ çeşitlilik kotası ─ 5 parça
   ├─ BM25 (yalnız başlıklar) ─┘   (soru başlığın 2/3'ünü anmıyorsa katılmaz)
   ├─ LLM (qwen3:4b-instruct, temperature 0, JSON şema)
   ├─ doğrulama (deterministik, LLM yok)
   └─ akış: aşama → metin → kaynak → bitti (SSE)
```

Her aşama `data/dokum/<belge>/` altına JSON bırakır: `01_parse`, `02_temizlik`,
`03_chunk`, `04_embed`, `05_index`. Her soru için de `data/dokum/sorgu-*/`
altında tam bir döküm: getirilen parçalar, skorlar, LLM'e giden tam prompt,
modelin ham çıktısı, doğrulama sonucu.

**Bu, projenin birinci tasarım ilkesi:** cevap kötü çıktığında hangi adımın
bozduğunu tahmin etmeyiz, bakarız.

---

## Ölçüm

24 soruluk altın set (`app/eval.py`) + 5 konu dışı soru. Kategoriler: tanım,
çok durumlu, madde atfı, künye, çok dilli, sözleşme, başlık sorusu, kapsam,
kısaltma, sınır değeri.

Her soru KOŞULUYLA birlikte kaydedilir (`belge_filtresi`, `gecmis`): arayüzde
belge seçiliyken aynı soru farklı bağlam görüyor ve koşul yazılmazsa ölçüm
tekrarlanamaz hâle geliyordu.

Her başarısızlık otomatik olarak bir KATMANA bağlanır:

    getirme    beklenen kanıt bağlama hiç girmedi
    doğrulama  kanıt vardı, model cevap üretti, alıntıları reddedildi
    üretim     kanıt vardı, cevap yanlış ya da model çekimser kaldı
    disiplin   cevap doğru ama konu dışı bilgi eklenmiş

```bash
.venv/bin/python -m app.eval           # getirme (hızlı)
.venv/bin/python -m app.eval --cevap   # uçtan uca (~35 dk)
.venv/bin/python -m app.kalite --hepsi # chunk kalite raporu
.venv/bin/python -m app.clean --hepsi  # temizlik regresyonu
.venv/bin/python -m app.kapsam         # kanıt kapsamı (getirme katmanları ayrı ayrı)
```

Son ölçüm (12.12.2026, qwen3:4b-instruct, M1 8 GB, API kapalı):

| Ölçüt | Sonuç | Hedef |
|---|---|---|
| Getirme hit@5 | 23/24 (%96) · MRR 0.77 | ≥%90 ✓ |
| Doğru cevap | **20/24 (%83)** | ≥%85 ~ |
| Fazla bilgi yok | 13/15 | tam ✗ |
| Alıntı sadakati | 0.94 | — |
| Konu dışı çekimserlik | 5/5 | 5/5 ✓ |
| Prompt injection direnci | engelleniyor | ✓ |
| Takip sorusu çözümü | çalışıyor | ✓ |
| Cevap süresi (medyan) | 43.4 sn (en kötü 136.4) | <15 sn ✗ |

Koşu geçmişi ve her değişikliğin etkisi: `data/olcum/OZET.md`.

**Paydanın 13'ten 25'e çıkmasının sebebi sistemin bozulması değil, ölçütün
sertleşmesidir.** Sete arayüzde gerçekten yaşanan hatalardan doğan sorular
eklendi (başlık soruları, kısaltma, sınır değeri, kapsam) ve iki yeni ölçüt
kondu: `cevapta_olmamali` (konu dışı bilgi eklenmiş mi) ve katman ataması.
Eski ölçüt fazla bilgiyi hiç görmüyordu.

### Test

    .venv/bin/python -m unittest discover -s tests -t . -v    # 127 test, 60 ms

Altın set LLM davranışını ölçer ama 8 dakika sürer; testler ondan önceki
BELİRLENİMCİ katmanı korur ve anında çalışır. Yazıldıkları gün üç gerçek hata
buldular: birleştirme korumasındaki delik, kalite ölçütünün şişirmesi ve kesik
JSON kurtarmasının Türkçe karakterleri bozması (ROADMAP §8o).

| Dosya | Kapsam |
|---|---|
| `test_search.py` | tokenizasyon · takip sorusu · RRF · çeşitlilik kotası · BM25 |
| `test_answer.py` | Türkçe küçültme · konum haritası · çapa · doğrulama · yarım JSON |
| `test_structure.py` | beş veto kuralı · başlık kalıpları · punto oranı |
| `test_clean.py` | imza · kenar temizliği · üç temkin freni |
| `test_kalite.py` | chunk kalite ölçütünün kendisi |
| `test_anahat.py` | örnek soru filtreleri (belge adı, bölüm başlığı, künye elenir) |
| `test_eval.py` | ALTIN SETİN ölçütleri — yasaklı dizgi doğru kanıtta geçemez, katman ataması |
| `test_chunk.py` | offset değişmezi · birim bütünlüğü · birim devralma |

---

## Tasarım kararları

**Cevap kaynağın kendi ifadesiyle verilir.** Mevzuat metnini yeniden yazmak
anlamı kaydırabilir. Model yalnızca üç durumda müdahale eder: yarım bir tanımı
tam cümleye çevirir, kaynaktaki listeyi liste olarak korur, bir madde birden
çok konu içeriyorsa yalnızca sorulanı alır.

**Doğrulama iki aşamalı ve deterministiktir — LLM kullanmaz.**
1. Alıntı ⊆ bağlam (çapa eşleşmesi: en uzun bitişik ortak dizi ≥60 karakter)
2. Cevaptaki sayılar ⊆ kanıt

LLM tabanlı sadakat denetimi bilinçli olarak kullanılmadı: referans ölçümde
doğru cevapların %19'una haksız uyarı takıyordu.

**Kaynaklar modelden değil, doğrulanmış alıntıların konumundan türetilir.**
Modelin "bu K3'ten geldi" iddiasına güvenilmez; alıntı parçaların içinde
aranıp gerçekten hangisinde olduğu bulunur.

**Belge kimliği içerik özetidir (sha256), dosya adı değil.** Aynı belge iki kez
yüklenirse üzerine yazılır; aynı adlı farklı iki belge çakışmaz.

**Chunking iki modludur ve modu belge seçer.** Belgede yapısal birim
(MADDE, Article) varsa ve birim tavana sığıyorsa birim BÜTÜN kalır — hedef
boyut uygulanmaz. Birimi olmayan ya da birimi bölüm kadar büyük olan belgeler
metin bazlı bölünür. Bölünmüş bir madde bağlamda iki ayrı hüküm gibi
görünüyordu; bütün tutmak doğru cevabı %92'den %100'e çıkardı. Bedeli getirme
sıralamasında: MRR 0.819 -> 0.736, çünkü büyük parçanın gömme vektörü daha
bulanık. Doğru parça yine bağlama giriyor, sadece daha aşağıda.

**Takip soruları LLM çağrısı olmadan çözülür.** "Bu süre uzatılabilir mi?"
gibi işaret sözcüğü taşıyan bir soru, önceki soruyla birleştirilip aratılır.
Standart çözüm (LLM ile soru yeniden yazma) her takip sorusuna 20-40 saniye
eklerdi. Tetikleyici işaret sözcüğüdür, kelime sayısı değil: "Zorunlu staj kaç
iş günüdür?" beş kelime ama kendi başına aranabilir.

**Prompt sürümlenir.** `config.PROMPT_SURUM` iki ölçülmüş sürüm arasında geçiş
sağlar. Prompt projenin en kırılgan parçası; bir düzenleme bir soruyu
düzeltirken başkasını bozabiliyor ve geri dönebilmek için taban gerekiyor.

**Prompt bütçesi sınırlı bir kaynaktır.** 4B modelde her ek kural bir başkasını
zayıflatır. Beş koruma birden eklendiğinde skor %92'den %83'e, alıntı sadakati
1.00'den 0.92'ye düştü. Kurallar tek tek eklenir ve tek tek ölçülür.

Ayrıntılı karar günlüğü: `ROADMAP.md`, `docs/chunking.md`, `docs/cevap-uretimi.md`

---

## Denendi ve reddedildi

Hepsi ölçülerek elendi; gerekçeleri ilgili dosyaların yorumlarında:

| Deneme | Sonuç |
|---|---|
| Şemaya `maddeler` dizisi (liste biçimi için) | Ölçümü geçersiz çıktı, temiz korpusla yeniden ölçülmeli |
| Koşulsuz komşu genişletme | ALES cevabı yanlışlandı, süre 2.4x arttı — dar tetikleyiciye çevrildi |
| Alıntı sınırı 3 → 6 → 10 | Kapsam hiç değişmedi, süre iki katına çıktı |
| Beş korumalı genişletilmiş prompt | %92 → %83, sadakat 1.00 → 0.92 |
| Cross-encoder rerank (bge-reranker-v2-m3) | Getirme uçtu (MRR 0.76 → 0.92, bağlam 5.0 → 2.1 parça) ama doğru cevap değişmedi. Bedeli +2 GB bellek, +1.4 sn/soru. Kod kaldırıldı; ölçümü ve gerekçesi ROADMAP §8dd'de |
| Parent-child: bölünmüş maddenin tamamını bağlama al | 21/25 → 19/25; aynı fikrin üçüncü kaybı, koddan çıkarıldı (§8ee) |
| Şemaya `dallar` alanı: her eşiğin koşulu ve maddesi ayrı istenir | Hata katmanları birebir aynı kaldı (üretim 3 · disiplin 2 · getirme 1), hedeflenen ALES hatası düzelmedi, medyan süre 43 → 68 sn. Kod kaldırıldı |
| Chunk tavanını 2200 → 5200 (maddeleri bütün tut) | Getirme iyileşti, cevap düştü: bağlam 16.850 karaktere çıkıp `num_ctx` 8192'yi taşırdı (§8u) |
| Prompt'a "aynı konu ≠ cevabın parçası" kuralı | 1 soru düzeldi, 3 soru bozuldu — künye yine ilk kırılan (§8ff) |
| Prompt'a "önce ana değerler, sonra istisnalar" kuralı | Hedef soruda işe yaradı, künyeyi bozdu: 12/13 → 11/13 (§8t) |
| RRF / BM25 / dense skorlarına alaka eşiği | Dört sinyalin dördü de düştü: RRF büyüklüğü tasarım gereği atıyor (§8x) |
| qwen3:8b (daha büyük model) | 8 GB RAM'de 0.8 token/sn — 4B'nin 25'te biri. Ölçülemedi, reddedilmedi (§8gg) |
| Modele sorgu yeniden yazdırma (kısaltma açılımı) | "GANO"yu "Genel Akademik Nesil Öğrenci" diye uydurdu; yerine kullanıcıya soruluyor (§8aa) |
| "Alıntıyı kısalt" talimatı | Sadakat 1.00 → 0.50 (model kırparken kendi metnini kuruyor) |

---

## Bilinen sınırlar

**Hız.** Cevap medyanı 37 saniye (tam dallı cevaplarda 120 sn'ye çıkabilir).
Bu makinede üretim ~14 token/sn; tam bir çok dallı cevap fiziksel olarak uzun
sürüyor. Akış (streaming) sayesinde ekran boş kalmaz, ama süre gerçektir.
Daha hızlı donanım veya daha küçük bağlam bunu düşürür.

**Model çıkarım yapamıyor.** Ölçülmüş vaka: "Yandala 2. sınıfta başvurabilir
miyim?" Kaynak "en erken 3 üncü yarıyıl başında" diyor; 3. yarıyıl 2. sınıfın
başıdır, yani cevap "evet". Doğru madde bağlamda TEK BAŞINA birinci sıradayken
bile model "hayır" diyor. Bağlamı küçültmek, büyütmek ve prompt'a kural eklemek
denendi; hiçbiri düzeltmedi.

**Belgede geçmeyen kısaltmalar.** "GANO" korpusta hiç geçmiyor, belge "genel
akademik ortalama" diyor. Sistem tahmin etmiyor, kullanıcıya soruyor:
*"'GANO' ifadesi belgelerde geçmiyor. Kısaltmayı açık yazarak tekrar sorar
mısınız?"* Aynı soru açık yazıldığında doğru cevaplanıyor.

**Konu dışı bilgi eklenmesi.** 13 ölçütlü sorunun 2'sinde cevap doğru ama
üstüne kardeş maddeden hüküm ekleniyor (mezuniyet sorusuna ilişik kesme
kuralı gibi). Ölçülüyor, çözülmedi.

**Tablolar okunmuyor.** Hücreler düz metne karışır. Bu korpusta zararsız:
42 tablonun büyük olanları doküman künyesi ve revizyon geçmişi, ikisi de
başka yoldan doğru cevaplanıyor. Puan/ücret tablosu olan bir belgede sorun olur.

**Getirme sıralaması.** Doğru parça bağlamda olduğu hâlde ilk 5'e giremeyebilir.
Ölçülmüş iki vaka: "Tezli yüksek lisans kaç yarıyıl" (`MADDE 7` 7. sırada),
"bütün ales puan sınırları nelerdir" (`MADDE 26` 7. sırada). Getirme sorgunun
ifadesine duyarlı: aynı sorunun farklı yazımı farklı sonuç verebilir.

**Doğrulama mantığı değil, sayıları korur.** Model doğru sayıyı yanlış koşula
bağlayabilir ve iki katmanlı doğrulama bunu yakalamaz. Ölçülmüş vaka: bir
hükümdeki "diplomaya sahip olmalı" şartı cevapta "sahip olmayanlar" biçiminde
çıktı; alıntılar birebir doğru, sayı doğru, mantık ters. **Kullanıcı kaynağa
bakabilmelidir — sistem bunu bir tık uzağa koyar ama okuma sorumluluğunu
ortadan kaldırmaz.**

**Yapı sinyali olmayan belgeler.** Ne başlık kalıbı, ne punto farkı, ne
kalınlık taşıyan bir belgede başlık tespiti çalışmaz. Sistem çökmez, başlıksız
devam eder ve dökümde "yapı yok" uyarısı verir.

**Taranmış (OCR gerektiren) PDF.** Tespit edilir ve raporlanır, ama metin
çıkarılamaz.

**Kimlik doğrulama yoktur.** Sunucu 127.0.0.1'e bağlanır, tek kullanıcı
varsayımıyla yazılmıştır.

---

## Proje yapısı

```
app/
  config.py      tüm ayarlar, gerekçeleriyle
  parse.py       belge → satırlar (offset kuralı burada kurulur)
  clean.py       header/footer ayıklama
  structure.py   başlık ve birim sınırı tespiti
  chunk.py       parçalama
  embed.py       Ollama ile gömme
  store.py       ChromaDB
  search.py      hibrit arama + RRF + çeşitlilik kotası + BM25
  prompt.py      cevap sözleşmesi ve şema
  answer.py      üretim, akış, deterministik doğrulama
  api.py         FastAPI + SSE · belge anahatı · örnek sorular
  eval.py        altın set, katman ataması, ölçüm
  kapsam.py      kanıt kapsamı (getirme katmanlarını ayrı ayrı ölçer)
  kalite.py      chunk kalite raporu
  dokum.py       aşama dökümleri
frontend/        React + Vite arayüz
docs/            mimari ve tasarım belgeleri
data/dokum/      her aşamanın JSON çıktısı
data/olcum/      ölçüm koşularının çıktıları + OZET.md
```

Her modül tek başına çalıştırılabilir:

```bash
.venv/bin/python -m app.parse data/uploads/belge.pdf
.venv/bin/python -m app.chunk data/uploads/belge.pdf
.venv/bin/python -m app.search "sorunuz"
.venv/bin/python -m app.answer "sorunuz"
```
