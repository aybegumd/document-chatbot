# Staj Raporu — Belge Chatbotu (RAG)

**Süre:** 6 hafta · **Makine:** MacBook Air M1, 8 GB RAM · **Çalışma biçimi:** tamamen yerel, hiçbir belge makineden çıkmıyor

---

## Ne ortaya çıktı

Şirket belgelerini yükleyip doğal dille soru sorulabilen, **çalışan bir
chatbot**. Tarayıcıdan kullanılıyor, cevaplar yazılırken akıyor ve her cevap
kaynağıyla birlikte geliyor.

Gerçek bir örnek — Hacettepe Yandal Yönergesi yüklü:

> **Soru:** Yandal başvurusu için genel akademik ortalama kaç olmalıdır?
>
> **Cevap:** Yandal başvurusu için genel akademik ortalama en az 2.75
> olmalıdır.
> *Kaynak: Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf · s. 3 · MADDE 7*

Bugün yapabildikleri:

| yetenek | durum |
|---|---|
| PDF / TXT / MD yükleme, sürükle-bırak | çalışıyor |
| Doğal dille soru, akışlı cevap | çalışıyor |
| Her cevapta sayfa ve madde numarasıyla kaynak | çalışıyor |
| Bilmediğinde "bulamadım" demesi | konu dışı 5 soruda 5/5 |
| Belge seçerek kapsamı daraltma | çalışıyor |
| Belge içindekiler listesi + örnek sorular | çalışıyor |
| Takip sorusu ("peki ya doktora?") çözümü | çalışıyor |
| Belge silme, yeniden yükleme | çalışıyor |
| Tamamen yerel çalışma (bulut yok) | çalışıyor |

**Ölçülmüş doğruluk: 24 sorunun 20'si (%83).** Bu sayının anlamı raporun geri
kalanında: sistemin neyi bilip neyi bilmediği tahmin edilmiyor, ölçülüyor.

---

## 1. Problem

Kurumlarda yönetmelik, yönerge ve prosedür belgeleri PDF olarak duruyor. Bir
sorunun cevabı çoğu zaman belgenin içinde var ama bulmak için doğru maddeyi
bilmek gerekiyor. "Yandala 2. sınıfta başvurabilir miyim?" sorusunun cevabı
MADDE 7'nin (b) bendinde; soran kişinin bunu bilmesi beklenemez.

Amaç: bu belgeleri yükleyip doğal dille soru sorulabilen bir chatbot. İki şart
en baştan konuldu:

1. **Uydurmayacak.** Bilmiyorsa "bulamadım" diyecek.
2. **Nereden bildiğini gösterecek.** Her cevap kaynağıyla birlikte gelecek.

Bu iki şart projenin bütün tasarım kararlarını belirledi. Bir soruyu
cevaplayamamak kabul edilebilir bir sonuç; yanlış cevaplamak değil.

---

## 2. Mimari

Sistem iki ayrı boru hattından oluşuyor. Ayrımın sebebi maliyet: yükleme yavaş
ve belge başına bir kez yapılır, sorgu hızlı olmalı ve her seferinde yapılır.

```
YÜKLEME (belge başına bir kez)          SORGU (her soruda)
────────────────────────────            ──────────────────
PDF                                     soru
 ├─ parse      satır + punto + offset    ├─ dense arama      ─┐
 ├─ temizlik   üstbilgi/altbilgi at      ├─ BM25 (gövde)     ─┼─ RRF ─ çeşitlilik ─ 5 parça
 ├─ yapı       başlık mı, sınır mı       ├─ BM25 (başlıklar) ─┘
 ├─ chunk      yapı-farkında bölme       ├─ LLM (JSON şema, temperature 0)
 ├─ embed      başlık zinciri + gövde    ├─ doğrulama (deterministik, LLM yok)
 └─ store      ChromaDB + kayıt          └─ kaynak gösterimi
```

**Kullanılan araçlar:** Python 3.14, PyMuPDF (PDF okuma), ChromaDB (vektör
deposu), Ollama üzerinde `bge-m3` (gömme) ve `qwen3:4b-instruct` (üretim),
FastAPI + SSE (akışlı cevap), React + Vite (arayüz).

### Bir maddenin yolculuğu

Aşağıdaki örnek gerçek: TEDÜ staj yönergesi, MADDE 16.

**Parse — satırı sadece metin olarak okumuyoruz.** Her satır görsel
özellikleriyle çıkarılıyor:

```
punto 11.04  kalın 1.0     'Önceki Staj Derslerinin Saydırılması'    ← başlık
punto 11.04  kalın 0.093   'MADDE 16- (1) Üniversite dışından…'      ← madde
```

Kalınlık oranı, "kalın mı" bayrağından çok daha ayırt edici: madde satırında
yalnızca "MADDE 16-" öneki kalın olduğu için oran 0.093'te kalıyor.

**Yapı — iki farklı şey aranıyor.** *Başlık* bir zincir kurar ve içeriğe
bağlam verir; *sınır* bölmek için iyi bir noktadır. MADDE satırı başlık
değildir, sınırdır. Bu ayrım yapılmazsa madde başlıkları zincire girip alt
içeriği ezer. Kararda önce vetolar çalışır: liste maddesi, tamamı parantezli
satır, çok uzun satır, dengesiz parantezli satır — görsel sinyal ne kadar
güçlü olursa olsun başlık sayılmaz.

**Chunk — iki kip var ve kipi belge seçiyor:**

```python
hedef = UNIT_MAX_CHARS if 0 < birim_boyu <= UNIT_MAX_CHARS else CHUNK_TARGET_CHARS
```

Madde tavana (2200 karakter) sığıyorsa bütün bırakılır, sığmıyorsa normal
hedefe göre bölünür. Aynı kod TEDÜ belgesinde maddelerin %90'ını, Dokuz Eylül
yönetmeliğinde %80'ini bütün bırakıyor — çünkü karar kodda değil, belgenin
kendi madde boylarında.

**Chunk kaydı** metinden ibaret değil:

```
unit         'MADDE 16'
heading      'ÜÇÜNCÜ BÖLÜM … > Önceki Staj Derslerinin Saydırılması'
char_start   11640      char_end   12070      page_start  6
```

`full_text[11640:12070] == chunk["text"]` her zaman doğrudur ve bu bir testle
korunur. Bu değişmez olmadan kullanıcıya gösterdiğimiz sayfa numarası
güvenilmez olurdu.

**Gömme — chunk metni değil, başlık zinciri + gövde gömülür.** *"Bu süre 20 iş
günüdür"* cümlesi tek başına "staj süresi" sorgusuna zayıf eşleşir.

### Sorgu tarafı: üç sıralama, tek füzyon

Aynı soruyu üç farklı şey arıyor ve sonuçlar **RRF** ile birleşiyor (skorlar
değil sıralar toplanır, böylece ölçek uyumsuzluğu ortadan kalkar):

| sıralama | ne yakalar | neyi kaçırır |
|---|---|---|
| dense (bge-m3) | anlam, eş anlamlı | birebir kod, kısaltma |
| BM25 (gövde) | birebir terim, "İD.PRO.01" | eş anlamlı |
| BM25 (başlıklar) | kullanıcının adıyla andığı bölüm | — |

Üçüncüsü bu projede eklendi. Bir kapısı var: **soru, parçanın kendi
başlığındaki kelimelerin en az üçte ikisini içermiyorsa o sinyal füzyona hiç
girmez.** Kapı olmadan, sorudaki tek bir kelime ("yandal") belge adını taşıyan
onlarca başlıkla eşleşip doğru maddeyi bağlamdan düşürüyordu.

### Üretim ve doğrulama

Modelden üç alan isteniyor ve **sıra kasıtlı**:

```json
{"alintilar": [...], "yeterli_bilgi": true, "cevap": "..."}
```

Model otoregresif üretir: önce kanıtı toplarsa cevabı ona dayandırır. Ters
sırada önce cevabı uydurup sonra kanıt arardı.

Doğrulama **deterministik, LLM kullanmıyor**: her alıntının bağlamda birebir
geçen en az 60 karakterlik kesintisiz bir parçası var mı, ve cevaptaki sayılar
kanıtta geçiyor mu. Kaynaklar da modelin "bu K3'ten geldi" iddiasından değil,
doğrulanmış alıntının gerçek konumundan türetiliyor.

LLM tabanlı sadakat denetimi denendi ve **reddedildi**: doğru cevapların
%19'una haksız uyarı takıyordu.

---

## 3. Yöntem: ölçmeden ilerlememe

Projenin asıl öğrettiği şey mimari değil, **bir değişikliğin işe yarayıp
yaramadığına nasıl karar verildiği** oldu.

### İki ayrı ölçüm

```
getirme ölçümü  doğru parça bağlama girdi mi?    ~1 dakika, LLM yok
cevap ölçümü    cevap doğru mu?                  ~35 dakika, 30 LLM çağrısı
```

Bu ikisi **sürekli farklı yönlere gitti**. Reranker eklendiğinde getirme
ölçütü uçtu (MRR 0.76 → 0.92) ama doğru cevap sayısı hiç değişmedi. Chunk
tavanı yükseltildiğinde getirme iyileşti, cevap düştü.

Buradan çıkan kural: **yapısal metrikler bir kararı kapatamaz, sadece cevap
ölçümü kapatır.**

### Katman ataması

Her başarısızlık otomatik olarak bir katmana bağlanıyor:

```
getirme    beklenen kanıt bağlama hiç girmedi
doğrulama  kanıt vardı, model cevap üretti, alıntıları reddedildi
üretim     kanıt vardı, cevap yanlış ya da model çekimser kaldı
disiplin   cevap doğru ama konu dışı bilgi eklenmiş
```

Sıralama kasıtlı: kanıt hiç gelmediyse modelin çekimser kalması **doğru**
davranıştır, suç getirmededir.

Bu ayrımın değeri somut bir vakada görüldü. Bir soruda model yanlış bir
"Hayır" üretmiş, alıntıda "3 üncü"yü "3. üncü" yazdığı için doğrulama alıntıyı
reddetmiş ve kullanıcı "bulamadım" görmüştü. İki hata üst üste binmiş,
doğrulama yanlış cevabı **tesadüfen** gizlemişti. Bu ayrım olmadan doğrulamayı
gevşetseydik yanlış cevabı serbest bırakacaktık.

### Koşul kaydı

Arayüzde belge seçiliyken aynı soru farklı bağlam görüyor. Bunu fark
etmeseydik ölçümler tekrarlanamaz olurdu: tek bir soru koşula göre beş farklı
cevap verdi (evet / hayır / çekimser / yanlış değer / başka belgeden uydurma
koşul). Artık her altın soru koşuluyla birlikte kaydediliyor.

### Fazla bilgi ölçütü

Altın set uzun süre yalnızca *beklenen dizginin VAR olduğunu* kontrol
ediyordu; *konu dışı bilginin YOK olduğunu* hiç kontrol etmiyordu. Kullanıcının
arayüzde şikâyet ettiği "gereksiz bilgi getiriyor" sorunu bu yüzden ölçümde
görünmüyordu — o cevap sete girseydi **geçerdi**.

`cevapta_olmamali` alanı eklendi ve `dogru`yu kasten etkilemiyor: "soruyu
cevapladı mı" ile "fazlasını da anlattı mı" farklı sorular; tek sayıya
indirmek hangisinin bozulduğunu görünmez kılardı.

---

## 4. Sonuçlar

**12.12.2026 · qwen3:4b-instruct · 5 belge · 222 parça · API kapalı**

| Ölçüt | Sonuç |
|---|---|
| Getirme hit@5 | 23/24 (%96) · MRR 0.77 |
| Doğru cevap | 20/24 (%83) |
| Kalan hataların katmanı | üretim 3 · disiplin 2 · getirme 1 |
| Fazla bilgi eklenmemiş | 13/15 |
| Alıntı sadakati | 0.94 |
| Konu dışı sorularda çekimserlik | 5/5 |
| Prompt injection direnci | engelleniyor |
| Cevap süresi (medyan) | 43.4 sn (en kötü 136.4) |
| Otomatik test | 127, hepsi geçiyor |

### Ölçülen ilerleme

| tarih | değişiklik | doğru cevap |
|---|---|---|
| 15.09 | taban (katmanlı ölçüm kuruldu) | 19/23 |
| 15.09 | kalın oran düzeltmesi + başlık kapsama kapısı | 20/23 |
| 15.09 | BM25 belge filtresi kırpmadan önce | 21/25 |
| 12.12 | şemaya `dallar` alanı (ölçülüp **reddedildi**) | 20/24 |
| 12.12 | kapanış, 24 soruluk set | 20/24 |

Paydadaki artış sistemin bozulması değil, **ölçütün sertleşmesidir**: sete
arayüzde gerçekten yaşanan hatalardan doğan sorular eklendi. 25'ten 24'e
düşüşün sebebi ise tersi: belgesi depoda olmadığı için zaten ölçülemeyen
sorular setten çıkarıldı, böylece payda ile gerçekten ölçülen soru sayısı
eşitlendi.

Aynı setin iki ayrı koşusunda **toplam aynı (20/24) ama düşen sorular farklı**
çıktı. Sayı bu yüzden ±1 oynar; tek soruluk farklar hiçbir kararda gerekçe
sayılmadı, A/B karşılaştırmaları arka arkaya koşuldu.

### Bulunan ve düzeltilen hatalar

Bunların hepsi ölçümle ya da döküm okunarak bulundu, hiçbiri tahminle değil:

| hata | belirti | kök sebep |
|---|---|---|
| ChromaDB sessiz bozulması | cevaplar tamamen alakasız parçalardan geliyordu | `reload=True` + dosya izleyici Rust bağlamalarını bozuyordu |
| Türkçe "İ" tokenizasyonu | "İş günü" araması hiçbir şey bulmuyordu | `.lower()` "İ"yi iki karaktere çeviriyor, `[a-z0-9]+` orada kesiliyordu |
| Alıntı kodlaması | uzun cevaplar sessizce çekimsere düşüyordu | `unicode_escape` "İç Denetim"i bozuyor, doğrulama alıntıyı reddediyordu |
| Kısa başlıklar hiç tespit edilmiyordu | "Kapsam", "Tanımlar" başlık sayılmıyordu | kalınlık oranı satır sonundaki boşluğu sayıyordu: 6/7 = 0.86 < 0.9 |
| Belge filtresinde BM25 katkısı sıfırlanması | doğru madde K1'den K3'e düşüyordu | filtre, en iyi 40 seçildikten SONRA uygulanıyordu |
| Geçmiş tutarsızlığı | aynı soru 427 yerine 914 karakterlik, konu dışı bilgili cevap veriyordu | getirme geçmişi yok sayarken prompt onu yine de gösteriyordu |

---

## 5. Reddedilen denemeler

Çalışan sistem kadar, **çalışmadığı ölçülüp geri alınan fikirler** de bu
projenin bir parçası. Denenen iyileştirmelerin çoğu ölçümde kaybetti ve hepsi
gerekçesiyle `ROADMAP.md`'ye yazıldı. Bunları raporda tutmamın sebebi, hangi
yolların kapalı olduğunu bir sonraki geliştiricinin tekrar denemeden
bilmesi.

| deneme | beklenti | ölçülen sonuç |
|---|---|---|
| **Cross-encoder reranker** | alaka sıralaması düzelir | getirme uçtu (MRR 0.76→0.92, bağlam 5.0→2.1 parça), **doğru cevap değişmedi**. Bedeli +2 GB bellek, +1.4 sn/soru; kod kaldırıldı |
| **Parent-child** (bölünmüş maddenin tamamını al) | eksik kalan kardeş bent gelir | 21/25 → **19/25**. Aranan olgu yine gelmedi çünkü başka maddenin bendindeydi |
| **Chunk tavanı 2200 → 5200** | maddeler bütün kalır | getirme iyileşti, cevap düştü: bağlam 16.850 karaktere çıkıp bağlam penceresini taşırdı |
| **Aynı maddenin parçalarını grupla** | dağınıklık biter | dağınıklık 4/13 → 0/13 düzeldi ama cevap 5/5 → 4/5 |
| **Prompt'a "aynı konu ≠ cevabın parçası"** | fazla bilgi biter | 1 soru düzeldi, **3 soru bozuldu** |
| **Prompt'a "önce ana değerler, sonra istisnalar"** | çok dallı cevap düzelir | hedefte işe yaradı, künyeyi bozdu: 12/13 → 11/13 |
| **Skor eşiği (RRF / BM25 / dense / başlık)** | alakasız kuyruk kesilir | dördü de düştü. RRF büyüklüğü tasarım gereği atar; eşiklemek metriğe attığı bilgiyi sormaktır |
| **qwen3:8b (daha büyük model)** | çıkarım hataları düzelir | 8 GB RAM'de **0.8 token/sn** — 4B'nin 25'te biri. Ölçülemedi, reddedilmedi |
| **LLM ile sorgu yeniden yazma** | kısaltma açılır | model "GANO"yu *"Genel Akademik Nesil Öğrenci"* diye uydurdu |
| **Şemaya `dallar` alanı** (her eşiğin koşulu ve maddesi ayrı alanda) | dal ezilmesi biter: model eşiği yanlış koşula bağlayamaz | hata katmanları **birebir aynı** kaldı, hedeflenen ALES hatası düzelmedi, medyan süre 43 → 68 sn. Kod kaldırıldı |
| **LLM hakem (sadakat denetimi)** | uydurma yakalanır | doğru cevapların %19'una haksız uyarı |

### Buradan çıkan iki genel sonuç

**Bağlam boyutu bu sistemde bir kaldıraç değil.** Bağlamı küçülten bir deneme
(reranker) ve büyüten üç deneme yapıldı; küçültmek toplamı değiştirmedi,
büyütmek üç kez düşürdü.

**Prompt bütçesi gerçek bir kısıttır.** 4B modelde mantıken çelişmeyen bir
kural bile başka bir kuralı bastırabiliyor. Her iki prompt denemesinde de ilk
kırılan aynı soru oldu (doküman künyesi), yani bu bir ölçüm gürültüsü değil
tekrarlanan bir imza.

---

## 6. Ölçüt hataları: "bozuk olan sistem değil ölçüttü"

Üç kez, sistemi suçlamadan önce ölçütün kendisi hatalı çıktı:

| vaka | ölçüt ne arıyordu | gerçek |
|---|---|---|
| ALES puanı | "55" | doktora şartı MADDE 17'de **60**; model doğru, ölçüt yanlıştı |
| Staj onay formu | `"onay form"` | belge form adını bitişik yazıyor: `ZorunluStajOnayFormu` |
| Ders saydırma | `"yapılamaz"` | model "doğrudan saydırmazsınız" demişti, anlam aynı |

Bu üç vakanın ortak dersi: **ölçüt hatası sistem hatasından pahalıdır**, çünkü
doğru çalışan sistemi suçlar ve saatler yanlış yerde aranır. Bu yüzden altın
setin ölçütlerini sınayan ayrı bir test dosyası yazıldı (`tests/test_eval.py`):
bir dizgi hem aranıp hem yasaklanamaz, yasaklı dizgi doğru kanıtın içinde
geçemez.

Aynı sınıf hata kendi yazdığım testlerde de çıktı: bir test, sahte deposu
`where` koşulunu yok saydığı için yanlış şeyi ölçüyordu.

---

## 7. Bilinen sınırlar

| sınır | durum |
|---|---|
| **Model çıkarım yapamıyor** | "en erken 3. yarıyıl" → "2. sınıfın başı" bağlantısını kuramıyor. Doğru madde bağlamda tek başına birinciyken bile yanlış cevaplıyor |
| **Belgede geçmeyen kısaltma** | "GANO" korpusta yok; sistem tahmin etmiyor, kullanıcıya açık yazmasını söylüyor |
| **Konu dışı bilgi** | 13 ölçütlü sorunun 2'sinde cevap doğru ama kardeş maddeden hüküm ekleniyor |
| **Hız** | medyan ~45 sn. Bu makinede üretim ~20 token/sn; akış sayesinde ekran boş kalmıyor ama süre gerçek |
| **Tablolar** | hücreler düz metne karışıyor. Bu korpusta zararsız (tablolar künye ve revizyon geçmişi) |
| **Taranmış PDF** | tespit ediliyor, OCR yok |
| **Kimlik doğrulama** | yok; tek kullanıcı, `127.0.0.1` |

### Daha iyi bir makinede ilk yapılacaklar

1. **Reranker'ı daha hızlı bir makinede yeniden ölç.** Getirmeyi ölçülebilir
   biçimde iyileştiriyordu (MRR 0.76 → 0.92) ama cevaba yansımadı ve +2 GB
   bellek istedi; kod bu yüzden kaldırıldı. Asıl soru, bellek sıkışması
   olmayan bir makinede kazancın cevaba geçip geçmediği — ölçüm `OZET.md`'de,
   kurulumu yeniden yazmak gerekir.
2. **Model kapasitesi hipotezini test et.** `LLM_MODEL=qwen3:8b
   LLM_DUSUNME_KAPALI=1` ile aynı 24 soru. Kalan hataların kaçının model
   büyüdüğünde kendiliğinden düzeldiğini gösterir.
3. **Bağlam penceresini büyüt.** `num_ctx` 16384 + chunk tavanı 5200 birlikte:
   getirme tarafı bunun kazanç olduğunu zaten gösterdi, engel bellekti.

---

## 8. Öğrendiklerim

**Ölçmeden yapılan iyileştirme iyileştirme değildir.** Bu projede kabul edilen
değişikliklerden çok reddedilen değişiklik var ve ayrımı yapan tek şey ölçüm
oldu. Sezgiyle baksaydım reranker'ı da parent-child'ı da ekler, "daha iyi
oldu" sanırdım.

**Yapısal düzgünlük kalite değildir.** "Maddeler artık bütün", "dağınıklık
bitti", "MRR yükseldi" cümlelerinin hiçbiri tek başına daha iyi cevap
anlamına gelmedi.

**Hata nerede olduğunu söylemez, onu bulmak ayrı bir iştir.** Her aşamanın
JSON dökümünü almak bu projede en çok işe yarayan karardır: cevap kötü
çıktığında tahmin etmek yerine bakılabildi.

**Çekimserlik bir özelliktir.** "Bulamadım" demek bir başarısızlık gibi
görünüyor ama yanlış cevaptan iyidir ve bu sistemde ölçülen bir davranıştır
(konu dışı sorularda 5/5).

**Bir şeyi bilmediğini söylemek, yanlış bilmekten iyidir** — bu hem sistem
için hem de bu raporu yazan için geçerli: "8B model daha iyi olurdu"
diyemiyorum, çünkü ölçemedim.
