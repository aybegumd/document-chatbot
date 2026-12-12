# Cevap Üretimi — Kanıt ile Cevap Neden Ayrı İşlerdir

Bu doküman, "AKTS nedir?" sorusuna neden "Avrupa Kredi Transfer Sistemini,"
diye yarım bir cevap geldiğini ve bunun **genel** çözümünü anlatır.

---

## 1. Kök neden: iki ayrı iş, tek alana sıkıştırılmış

Bir RAG cevabında iki farklı şey üretilir ve bunların gereksinimleri **zıttır**:

| | KANIT (alıntı) | CEVAP |
|---|---|---|
| Ne olmalı | Belgede **birebir** geçen metin | **Tam ve doğru bir cümle** |
| Neden | Makineyle doğrulanabilsin | Kullanıcının sorusunu cevaplasın |
| Değiştirilebilir mi | **Hayır** — değişirse doğrulanamaz | **Evet** — değişmezse cevap olmaz |

Eski projenin promptu ikisini aynı metne bağlıyordu:

> 1. `alintilar`: BİREBİR kopyala; tek kelimeyi bile değiştirme.
> 3. `cevap`: Kopyaladığın cümlelerin **HEPSİNİ kullan**.

3. kural, cevabı kanıtın kendisi yapıyor. Kanıt yarım bir liste maddesiyse
("a) AKTS: Avrupa Kredi Transfer Sistemini,") cevap da yarım oluyor.
**Model hata yapmıyor — kendisine söyleneni yapıyor.**

### Ölçülmüş kanıt (03.09, qwen3:4b-instruct, aynı chunk, temperature 0)

```
A · kes-yapıştır promptu   ->  "AKTS: Avrupa Kredi Transfer Sistemini."
B · cevap sözleşmesi       ->  "AKTS, Avrupa Kredi Transfer Sistemi demektir."
```

Aynı bağlam, aynı model. Fark tamamen prompt'ta.

---

## 2. Sorun tek biçimde gelmiyor — külliyat ölçümü

231 chunk üzerinde, kanıtın doğrudan cevap olarak kullanılamadığı durumlar:

| Kategori | Oran | Örnek | Çözüm |
|---|---|---|---|
| **Madde atfı** | **%36** | "…5 inci maddesinde tanımlanan…" | Prompt: atfı **olduğu gibi aktar**, arkasını uydurma |
| Cümle bitmeden biten chunk | %15 | chunk "…" ile bitiyor | Chunk sınırı + örtüşme (A4'te yapıldı) |
| Koşul cümlesi | %8 | "…olması halinde," | Prompt: koşulu cevaba dahil et |
| Örtük özne | %7 | "Bu süre 20 iş günüdür" | Başlık zinciri (A4'te yapıldı) |
| Liste parçası | %5 | "a) AKTS: …Sistemini," | Prompt: tam cümleye çevir |

**Ders:** AKTS vakası en küçük kategori. Tek bir yama yerine **genel bir cevap
sözleşmesi** gerekiyor — belgeye özel kural değil, her belgede geçerli davranış.

---

## 3. Çözüm: Cevap Sözleşmesi

Prompt üç alan üretir. Sıra tesadüf değil — model otoregresif üretir, önce
yazdığı sonrakini şekillendirir:

```
alintilar  ->  yeterli_bilgi  ->  cevap
```

`alintilar` **önce** gelir: model cevabı yazmadan ÖNCE kanıt toplamak zorunda
kalır. Sıra ters olsaydı önce cevabı uydurup sonra ona kanıt arardı.

### Alan kuralları

**`alintilar`** — KAYNAKLAR'dan **birebir** kopyalanır. Tek kelime bile
değişmez. Bu alan kullanıcıya gösterilmez; **doğrulama** için vardır.

**`yeterli_bilgi`** — alıntılar soruyu kısmen de olsa cevaplıyorsa `true`.
*Sadece* hiçbiri ilgili değilse `false`.
> Neden "kısmen de olsa": eski projede "emin değilsen false yaz" ifadesi,
> cevaplanabilir 15 sorunun 14'ünü reddettirmişti. Küçük modele kolay bir
> kaçış yolu verirsen her seferinde onu seçer.

**`cevap`** — kullanıcının gördüğü metin. Kuralları:

1. **Tam bir Türkçe cümle olmalı.** Kaynaktaki ifade yarım bir liste
   maddesiyse ("X: Y'yi,") bitmiş bir cümleye çevrilir ("X, Y demektir.").
2. **Doğrudan cevapla.** Giriş cümlesi, özet, tekrar yok.
3. **Kaynağı olduğu gibi kopyalama.** Soruyla ilgili kısmı kendi cümlenle söyle.
4. **Birden fazla durum varsa hepsini ayrı yaz.** (ALES sınırı yüksek lisans,
   doktora ve sanatta yeterlikte farklı — üçü de yazılmalı.)
5. **Kaynak başka bir maddeye atıf yapıyorsa atfı olduğu gibi aktar**, arkasında
   ne yazdığını uydurma. ("Madde 5'te belirtilen şartlar geçerlidir.")
6. Bilgi kaynaklarda yoksa sabit çekimserlik cümlesini yaz.

---

## 4. Kritik sonuç: doğrulama da değişmek zorunda

**Bu, üzerinde en çok düşünülmesi gereken nokta.**

Cevabın yeniden yazılmasına izin verdiğimiz anda, cevabı bağlamla **birebir
karşılaştırarak** doğrulayamayız. "AKTS, Avrupa Kredi Transfer Sistemi
demektir." cümlesi belgede aynen geçmiyor — ama doğru.

Eski projenin tuzağı buydu: LLM tabanlı sadakat denetimi doğru cevapların
%19'una haksız uyarı takıyordu.

**Doğrulama iki aşamalı ve deterministik olur:**

```
1. ALINTI ⊆ BAĞLAM        birebir dizgi eşleşmesi
   Model uydurma bir alıntı verdiyse burada yakalanır. LLM gerekmez.

2. CEVABIN OLGULARI ⊆ ALINTI ∪ BAĞLAM
   Cevaptaki her SAYI ve her ÖZEL TERİM kanıtta geçmeli.
   "20 iş günü" cevabı, kanıtta "20" yoksa şüphelidir.
   Yeniden yazma serbest; UYDURMA yasak.
```

2. aşama neden sayı ve terime bakar: dilbilgisel yeniden yazma kelimeleri
değiştirir ama **sayıları ve özel adları değiştirmez**. Model "dört yarıyıl"ı
"4 dönem" yapabilir (sayı korunur), ama kanıtta olmayan "altı yarıyıl"ı
yazıyorsa bu uydurmadır. Yüksek isabetli, düşük yanlış-alarmlı bir sinyal.

---

## 5. Bunun ÇÖZMEDİĞİ şey

**Madde atfı (%36).** "Anabilim dalı: … Yönetmeliğinin 5 inci maddesinde
tanımlanan …" — gerçek tanım BAŞKA bir belgede. Sistem onu bilemez.

Doğru davranış **atfı dürüstçe aktarmak**, arkasını uydurmamak. Kullanıcı
"Madde 5'te tanımlanan" cevabını alır ve nereye bakacağını bilir. Yanlış cevap
vermekten iyidir.

Gerçek çözüm atıf takibi (atıf görünce ikinci bir getirme turu) — pahalı ve
kapsam dışı. **v2 adayı olarak kayda geçti.**

---

## 6. Nasıl bileceğiz — altın set kategorileri kapsamalı

Prompt'u "daha iyi görünüyor" diye değil ölçerek seçeceğiz. Altın sette her
kategoriden en az bir soru olacak:

| Kategori | Örnek soru | Beklenen davranış |
|---|---|---|
| Liste parçası | "AKTS nedir?" | Tam cümle, parça değil |
| Çok durumlu | "ALES puan sınırı kaçtır?" | Üç programın üçü de |
| Madde atfı | "Anabilim dalı nedir?" | Atfı aktarır, uydurmaz |
| Koşullu | "Hangi durumda kayıt silinir?" | Koşulu belirtir |
| Belgede yok | "Yemek menüsü nedir?" | Çekimser kalır |

Prompt her değiştiğinde bu set baştan çalıştırılır ve skor karşılaştırılır.
"Daha iyi oldu" değil — "12/15'ten 14/15'e çıktı".
