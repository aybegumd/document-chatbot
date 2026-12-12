# Ölçüm koşuları

Her satır bir tam cevap ölçümü. Ölçüt 12.12'ye kadar 25 altın soru (3'ü
belgesi depoda olmadığı için atlanıyordu), o tarihten sonra 24 soru — belgesi
olmayanlar setten çıkarıldı. Her koşuda ayrıca 5 konu dışı soruyla
çekimserlik kontrolü.

| tarih | koşu | ne değişti | doğru | fazla bilgi yok | hata katmanları | karar |
|---|---|---|---|---|---|---|
| 15.09 | `2026-09-15_gecmis-tutarliligi` | prompt, takip sorusu değilse geçmişi eklemiyor | 13/15 | 2/2 | üretim 2 | **kabul** |
| 15.09 | `2026-09-15_katmanli-olcum` | yandal soruları + katman ataması eklendi | 19/23 | 10/11 | üretim 2 · getirme 1 · doğrulama 1 · disiplin 1 | taban |
| 15.09 | `2026-09-15_baslik-kapsamasi` | kalın oran düzeltmesi + başlık kapsama kapısı | 20/23 | 9/11 | üretim 2 · getirme 1 · disiplin 2 | **kabul** |
| 15.09 | `2026-09-15_bm25-filtre` | BM25 belge filtresi kırpmadan önce | 21/25 | 11/13 | üretim 3 · disiplin 2 · getirme 1 | **kabul** |
| 16.09 | `2026-09-16_reranker` | cross-encoder reranker açık | 21/25 | 11/13 | üretim 3 · doğrulama 1 · disiplin 2 | **ret** (kazanç yok, +2 GB bellek) |
| 17.09 | `2026-09-17_parent-child` | bölünmüş maddenin tamamı bağlama | 19/25 | 11/13 | üretim 5 · disiplin 2 | **ret** (2 soru bozuldu) |
| 23.09 | `kapanis` | parent-child çıkarıldı, taban durum | 21/25 | 11/13 | üretim 3 · disiplin 2 · getirme 1 | kapanış |
| 12.12 | `2026-12-12_sema-dallar` | şemaya `dallar` alanı: her koşul kendi maddesinden doğrulanıyor | 20/24 | 13/15 | üretim 3 · disiplin 2 · getirme 1 | **ret** (hata katmanları birebir aynı, süre medyanı 41.5→67.9 sn) |
| 12.12 | `2026-12-12_kapanis24` | `dallar` çıkarıldı, taban durum, 24 soruluk set | 20/24 | 13/15 | üretim 3 · disiplin 2 · getirme 1 | kapanış |

## Okuma notları

**Katman etiketleri** başarısızlığın nerede olduğunu söyler:

    getirme    beklenen kanıt bağlama hiç girmedi
    doğrulama  kanıt vardı, model cevap üretti, alıntıları reddedildi
    üretim     kanıt vardı, cevap yanlış ya da model çekimser kaldı
    disiplin   cevap doğru ama konu dışı bilgi eklenmiş

**Sayılar arasında koşudan koşuya ±1 oynama normaldir.** Aynı soru aynı
bağlamla iki kez farklı cevaplanabiliyor; bu yüzden tek soruluk farklar
karar için yeterli sayılmadı, A/B'ler aynı oturumda arka arkaya koşuldu.

**Paydanın değişmesinin sebebi** altın sete soru eklenmesidir (15→23→25),
sistemin bozulması değil. 25→24 düşüşü ise tersi: belgesi depoda olmadığı
için zaten ölçülemeyen sorular setten çıkarıldı, böylece payda ile gerçekten
ölçülen soru sayısı eşitlendi.
