# Chunking ve Embedding — Nasıl, Neden

Bir belge yüklendiğinde ne olacağının tam anlatımı.

---

## 1. Chunking neden var

Belgeyi olduğu gibi modele veremiyoruz. Üç ayrı sınır var:

| Sınır | Neden |
|---|---|
| **Embedding penceresi** | `bge-m3` en fazla 8192 token gömebilir. 24 sayfalık bir prosedür bunu aşar. |
| **Retrieval hassasiyeti** | Tüm belgeyi tek vektöre sıkıştırırsan o vektör "belgenin genel havası" olur. "Staj kaç gün?" sorusu belgenin ortalamasına değil, o cümleye yakın olmalı. |
| **LLM bağlam bütçesi** | 4B model 20 sayfalık bağlamda dağılır. Az ve isabetli parça vermek zorundayız. |

**İyi bir chunk'ın dört özelliği:**

1. **Anlamsal bütünlük** — bir kural/tanım/prosedür ortasından kesilmemiş
2. **Tek konu** — iki alakasız konu aynı chunk'ta değil (vektör ikisinin ortasına düşer, ikisine de uzak kalır)
3. **Bağlamını taşır** — "Bu süre 20 iş günüdür" tek başına anlamsız; hangi başlığın altında olduğunu bilmeli
4. **Boyut** — bağlam bütçesine sığacak kadar küçük, cevabı tamamlayacak kadar büyük

> Senin şikâyetin ("bazen eksik bilgi veriyor") büyük ihtimalle 1. maddenin
> ihlali. Cevap iki chunk'a bölünmüşse ve sadece biri getirilmişse, cevap
> yarım gelir — model uydurmuyor, gerçekten yarısını görmüyor.

---

## 2. Chunking yöntemleri (kötüden iyiye)

### a) Sabit boyut (fixed-size)
Her 1000 karakterde bir kes. **En kötüsü.** Cümle, hatta kelime ortasından keser.
Tek avantajı basitliği. Kullanmıyoruz.

### b) Kademeli/özyinelemeli (recursive)
Paragraf → cümle → kelime sırasıyla dener. Paragraflar sığıyorsa paragraf sınırında
keser; sığmıyorsa cümleye iner; o da sığmıyorsa kelimeye. **Standart yaklaşım.**
`yepyeni`nin genel chunker'ı bu.

### c) Yapı-farkında (structure-aware)
Belgenin **kendi** yapısını kullanır: başlıklar, numaralı bölümler, maddeler.
"3.2 Staj Süresi" başlığının altındaki metin bir chunk olur. **En iyisi** — çünkü
belgeyi yazan insan zaten anlamlı birimlere bölmüş, biz o işi yeniden yapmıyoruz.
`yepyeni`nin yönetmelik chunker'ı bu (madde → fıkra → bent).

### d) Anlamsal (semantic chunking)
Ardışık cümlelerin embedding'leri arasındaki mesafeye bakar, konu değişince keser.
Kulağa hoş geliyor ama her cümleyi gömmek gerekiyor — yükleme çok yavaşlar ve
kazancı belgeden belgeye değişiyor. **Yapmıyoruz** (v2 adayı).

### e) Bağlamsal (contextual / late chunking)
Her chunk'a LLM ile bir bağlam cümlesi yazdırılır ("Bu bölüm X prosedürünün
Y adımını anlatır"). Kaliteyi artırıyor ama her chunk için bir LLM çağrısı demek —
100 chunk'lık belge 100 çağrı. **Yapmıyoruz.** Ucuz versiyonunu yapıyoruz: başlık
zincirini metne ekliyoruz (bkz. §5).

**Seçimimiz: (c) yapı-farkında, (b) kademeli yedekle.**

---

## 3. `yepyeni` nasıl yapmış

İki ayrı chunker var:

### Yönetmelik chunker'ı (`chunk.py`) — kademeli düşüş

```
MADDE 17 ...        ← önce madde sınırlarından böl
   ↓ hâlâ büyükse
(1) ... (2) ...     ← fıkralardan böl
   ↓ hâlâ büyükse
a) ... b) ...       ← bentlerden böl
```

**Fikir doğru ve bizim de kullanacağımız fikir:** en büyük doğal birimi dene,
sadece bütçeyi aşarsa bir alt seviyeye in. Böylece çoğu chunk tam bir kural olur.

Ayrıca başlık satırını bir önceki chunk'ın sonundan alıp ait olduğu chunk'a taşıyor
— PDF'te başlık, önceki bölümün son satırı gibi görünüyor çünkü.

### Genel chunker (`chunk_generic.py`) — paragraf → cümle → kelime

Standart özyinelemeli bölücü. `tiktoken` ile token sayıyor, ~500 token hedef,
50 token örtüşme.

### Bizim için önemli zayıf noktaları

Bunlar `yepyeni` için sorun değil (ona sadece **sayfa** numarası lazım, o da kaba
bir bilgi). Ama bize **satır** lazım, o yüzden aynı hataları yapamayız:

| Sorun | Neden bizi vurur |
|---|---|
| `char_offset` **biriktirerek** hesaplanıyor: `char_offset += len(split) + 1` — ayraç her zaman 1 karakter değil (`\n\s*\n` daha fazlasını yiyebilir) | Offset kayar. Kayan offsetten satır numarası çıkmaz. Biz offset'i **biriktirmeyeceğiz, metinde bulacağız.** |
| Örtüşme kelime sayısı tahminiyle: `int(len(words) * overlap/tokens)` | Kaba. Biz cümle sınırında örtüşeceğiz. |
| Cümle ayırma regex'i kısaltmaları bilmiyor ("vb. konular" cümle sonu sanılır) | Chunk cümle ortasından bölünür — tam senin şikâyetin. |
| Genel chunker başlık farkında değil | "Bu süre 20 iş günüdür" chunk'ı hangi başlığın altında olduğunu bilmez. |

---

## 4. Biz ne yapacağız

### Adım adım

```
1. Satırlar (parse çıktısı: metin + char_start + sayfa + koordinat)
        ↓
2. BAŞLIK TESPİTİ
   MD  : "#", "##" satırları
   PDF : gövde fontundan büyük VEYA kalın VEYA kalıp ("3.2 ", "MADDE 5")
   TXT : numaralı satır kalıbı
        ↓
3. BÖLÜMLERE AYIR
   Her başlık yeni bir bölüm başlatır. Başlık zinciri tutulur:
   "Staj Yönergesi > 3. Staj Esasları > 3.2 Staj Süresi"
        ↓
4. HER BÖLÜM İÇİN:
   Bölüm bütçeye SIĞIYORSA           → tek chunk (ideal durum)
   Sığmıyorsa paragraflara böl        → paragrafları bütçeye kadar paketle
   Tek paragraf bile büyükse          → cümlelere böl
   Tek cümle bile büyükse (nadir)     → kelimeden böl (son çare)
        ↓
5. ÖRTÜŞME: her chunk'ın başına bir öncekinin SON CÜMLESİ eklenir
        ↓
6. Her chunk'a: char aralığı, sayfa aralığı, SATIR aralığı, başlık zinciri
```

### En önemli tasarım kararı

> **Bir başlık bölümü bütçeye sığıyorsa, tam olarak bir chunk olur.**

Şirket belgeleri (prosedür, yönerge, el kitabı) numaralı bölümlerden oluşur ve
**cevap birimi genelde tam olarak bir bölümdür.** "3.2 Staj Süresi" bölümünü
getirdiğimizde staj süresi sorusunun cevabı eksiksiz geliyor. Eksik cevap
şikâyetinin doğrudan panzehiri bu.

### Offset kuralı — pazarlıksız

```python
assert tam_metin[chunk["char_start"]:chunk["char_end"]] == chunk["text"]
```

Bu satır chunker'ın testinde **her chunk için** çalışacak. Offset'leri toplayarak
tahmin etmiyoruz; chunk'ı metinden dilimleyerek üretiyoruz, dolayısıyla kural
tanım gereği doğru. Bir gün bozulursa test anında yakalar.

Satır aralığı da buradan çıkıyor: parse aşamasında her satırın `char_start`'ı
kayıtlı; chunk'ın aralığına düşen satırlar ikili aramayla bulunuyor.

### Boyut: karakter bazlı, tokenizer yok

Hedef **~1200 karakter**, üst sınır ~1800.

- Neden karakter? `bge-m3`'ün sınırı 8192 token. Hedefimiz ~400 token. **20 kat
  güvenlik payı** var — bu payla tokenizer bağımlılığı (indirme + internet) eklemek
  gereksiz. Türkçede kabaca 1 token ≈ 3 karakter.
- Neden 1200? Bağlam bütçemiz ~2000 token, bağlama 5 parça girecek:
  5 × 400 = 2000. Geriye doğru hesap.
- Bu bir **başlangıç değeri**, kutsal değil. Altın setle ölçüp ayarlayacağız;
  `config.py`'de tek yerde duracak.

---

## 5. Embedding

### Ne gömülür — chunk metni DEĞİL, başlık zinciri + metin

```
gömülecek metin = "Staj Yönergesi > 3.2 Staj Süresi\n\nBu süre 20 iş günüdür..."
```

Sebep: "Bu süre 20 iş günüdür" cümlesi tek başına "staj süresi" sorgusuna zayıf
eşleşir — içinde "staj" kelimesi bile geçmiyor. Başlık eklenince chunk kendi
bağlamını taşır. `yepyeni` de aynısını yapıyor (`build_embedding_text`, başlık +
madde no ekliyor) ve bu, ucuz "contextual chunking" versiyonu.

**Not:** Gömülen metin ile saklanan metin farklı. Kullanıcıya ve LLM'e chunk'ın
kendi metni gider; başlık sadece vektörü hesaplarken eklenir.

### Model ve çağrı

- **`bge-m3`**, Ollama üzerinden: `POST /api/embed`
- **1024 boyut**, çok dilli, Türkçe güçlü
- **Sorgu öneki YOK.** BGE v1.5 döneminde sorgulara
  `"Represent this sentence for searching relevant passages: "` eklenirdi;
  **M3 bunu istemiyor**, simetrik çalışıyor. `yepyeni`de bu önek var — biz
  koymuyoruz. (Kaynak: BAAI/bge-m3 model kartı ve resmî tartışma.)
- **L2 normalizasyon** kendimiz yapıyoruz → kosinüs benzerliği = nokta çarpımı
- **Toplu (batch)** gönderim: chunk'lar tek tek değil, gruplar hâlinde

### Sorgu tarafı

Aynı model, aynı normalizasyon, önek yok. Sorgu embedding'i önbelleğe alınır
(aynı soru iki kez gömülmesin).

---

## 6. Nasıl doğrulayacağız

`03_chunk.json` üretildikten sonra otomatik kontroller:

| Kontrol | Beklenen |
|---|---|
| `tam_metin[char_start:char_end] == text` | Her chunk için doğru |
| Chunk sonu cümle sınırında mı | ≥ %95 (istisna: son çare kelime bölmesi) |
| Boyut dağılımı | medyan ~1200, hiçbiri > 1800 |
| Başlık zinciri dolu mu | Başlığı olan bölümlerde %100 |
| Satır aralığı geçerli mi | `line_start ≤ line_end`, satır tablosunda var |
| Kapsama | Chunk'ların birleşimi belgenin tamamını örtüyor (örtüşme hariç kayıp yok) |

Sonra **gözle**: `03_chunk.json`'u açıp rastgele 5 chunk okuyacaksın. Otomatik
test "cümle ortasında bitmemiş" der ama "bu chunk anlamlı bir bütün mü" sorusunu
sadece insan cevaplayabilir.
