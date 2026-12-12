"""Altın set ve ölçüm.

"Daha iyi oldu" yerine "10/12'den 11/12'ye çıktı" diyebilmek için. Getirme
veya prompt'ta yapılan her değişiklikten sonra çalıştırılır.

Her soru bir KATEGORİYİ temsil eder: tanım, çok durumlu, madde atfı, künye,
çok dilli, sözleşme, konu dışı.

İKİ KURAL:
  · Beklenen değer önce BELGEDEN doğrulanır (üç kez ölçütün kendisi hatalı
    çıktı, sistem değil — bkz. ROADMAP §8e-2)
  · Ölçüt "doğru sayı" değil "doğru sayı, doğru yerde" arar

Belgesi depoda olmayan sorular ATLANIR; olmayan bir belgeyi soran test,
sistemi olmayan bir hatayla suçlar.

    python -m app.eval           getirme
    python -m app.eval --cevap   uçtan uca
"""

from __future__ import annotations

import re

from app import config
from app.search import search

GOLDEN = [
    {"soru": "AKTS nedir?",
     "belge": "8.5.22756.pdf",
     "beklenen": "Avrupa Kredi Transfer Sistemini", "kategori": "liste_parca",
     "cevapta": ["Avrupa Kredi Transfer"]},
    {"soru": "Tezli yüksek lisans programı kaç yarıyıldır?",
     "belge": "8.5.22756.pdf",
     "beklenen": "dört yarıyıl", "kategori": "tekil", "birim": "MADDE 7",
     "cevapta": ["dört", "yarıyıl"]},
    {"soru": "Doktora programına başvuruda ALES puanı kaç olmalı?",
     "belge": "8.5.22756.pdf",
     # DÜZELTME (03.09): burada önce "55" yazıyordu ve TEST YANLIŞ BAŞARISIZ
     # oluyordu. Belge doğrulandı: doktora ALES şartı MADDE 17'de "en az 60".
     # "55" ise yüksek lisans ALES'i (MADDE 5) ve yabancı dil taban puanı.
     # Model doğru cevap veriyordu; hatalı olan ölçüttü.
     "beklenen": "60", "birim": "MADDE 17", "kategori": "cok_durumlu",
     "cevapta": ["60"]},
    # ÇOK DURUMLU + İSTİSNALI — setteki en zorlu soru. Belgede doğrulandı:
    # yüksek lisans 55 (MADDE 5), doktora 60 (MADDE 17), sanatta yeterlik
    # 60 sözel (MADDE 26), lisans derecesiyle başvuruda 80, ve uzmanlık
    # mezunlarında "ALES şartı aranmaz".
    {"soru": "Bütün ALES puan sınırları nelerdir, istisnalarıyla birlikte?",
     "belge": "8.5.22756.pdf",
     "beklenen": "55", "birim": "MADDE 5", "kategori": "cok_durumlu",
     # ÖLÇÜT SIKILAŞTIRILDI (03.09): önce yalnızca sayılar aranıyordu ve
     # sanatta yeterliği hiç yazmayan bir cevap "geçti" sayılıyordu — ölçüt
     # gevşekti, sistem değil. Artık her PROGRAMIN ADI ve "lisans derecesiyle"
     # dalı da aranıyor: sayının DOĞRU DALA bağlandığının deterministik olarak
     # kontrol edilebilen en yakın vekili bu.
     "cevapta": ["55", "60", "80", "yüksek lisans", "doktora",
                 "sanatta yeterlik", "lisans dereces"],
     "cevapta_herhangi": ["aranmaz", "aranmay"],
     # ÖLÇÜT İKİNCİ KEZ SIKILAŞTIRILDI (07.09): dizgi listesi de yetmiyordu.
     # Cevapta "80" GEÇİYORDU ama sanatta yeterlik bağlamından; doktoranın
     # lisans derecesiyle 80'i hiç yoktu ve test yine geçiyordu. Artık her
     # eşik KENDİ PROGRAMININ yakınında aranıyor.
     "olgular": [("YL 55", "yüksek lisans", "55"),
                 ("doktora tezli 60", "doktora", "60"),
                 ("doktora lisansla 80", "doktora", "80", 110),
                 ("sanatta 60", "sanatta yeterlik", "60"),
                 ("sanatta lisansla 80", "sanatta yeterlik", "80")],
     # DAL EZİLMESİ ÖLÇÜTÜ (24.09): model doktora eşiğini alıntıladığı hâlde
     # cevapta "bazı özel programlarda bu sınır 60 ALES puanına çıkar" diye
     # ÖZNESİZ bir eşik uydurdu. Kaynakta böyle bir dal yok.
     # ÖLÇÜT DARALTILDI (aynı gün): önce "bazı özel" de yasaklıydı ve
     # "bazı özel programlarda bu sınır UYGULANMAZ" diyen DOĞRU bir cümleyi
     # eliyordu — kaynakta ALES aranmayan programlar gerçekten var. Yasak
     # artık uydurulan EŞİĞE bakıyor, genel ifadeye değil.
     "cevapta_olmamali": ["60 ales puanına çıkar", "sınır 60"]},
    # Kullanıcının gerçekte sorduğu KISA biçim. Uzun biçimden ayrı test
    # edilmeli: kısa soru "dar cevap" olarak yorumlanabiliyor ve dallar
    # düşüyordu (ROADMAP §8n-5).
    {"soru": "ales puan sınırı",
     "belge": "8.5.22756.pdf",
     "beklenen": "55", "birim": "MADDE 5", "kategori": "cok_durumlu",
     "cevapta": ["55", "60", "80"],
     "cevapta_herhangi": ["aranmaz", "aranmay"],
     "olgular": [("YL 55", "yüksek lisans", "55"),
                 ("doktora tezli 60", "doktora", "60"),
                 ("doktora lisansla 80", "doktora", "80", 110),
                 ("sanatta 60", "sanatta yeterlik", "60"),
                 ("sanatta lisansla 80", "sanatta yeterlik", "80")],
     # DAL EZİLMESİ ÖLÇÜTÜ (24.09): model doktora eşiğini alıntıladığı hâlde
     # cevapta "bazı özel programlarda bu sınır 60 ALES puanına çıkar" diye
     # ÖZNESİZ bir eşik uydurdu. Kaynakta böyle bir dal yok.
     # ÖLÇÜT DARALTILDI (aynı gün): önce "bazı özel" de yasaklıydı ve
     # "bazı özel programlarda bu sınır UYGULANMAZ" diyen DOĞRU bir cümleyi
     # eliyordu — kaynakta ALES aranmayan programlar gerçekten var. Yasak
     # artık uydurulan EŞİĞE bakıyor, genel ifadeye değil.
     "cevapta_olmamali": ["60 ales puanına çıkar", "sınır 60"]},
    {"soru": "Zorunlu staj kaç iş günüdür?",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "20 iş günü", "kategori": "tekil",
     "cevapta": ["20"]},
    {"soru": "Staj yönergesinin doküman numarası nedir?",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "KYS-YN-17", "kategori": "kunye",
     "cevapta": ["KYS-YN-17"]},
    {"soru": "Anabilim dalı nedir?",
     "belge": "8.5.22756.pdf",
     "beklenen": "anabilim/anasanat dalını", "kategori": "madde_atfi",
     "cevapta": ["madde"]},
    {"soru": "Erasmus+ stajı nedir?",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "Erasmus+ Stajı", "kategori": "liste_parca",
     "cevapta": ["staj"]},
    # BAŞLIK SORUSU — sorulan şey belgede birebir bir madde BAŞLIĞI.
    # Set bu tipi hiç ölçmüyordu; iki vaka da elle görüldü (14.09):
    # başlığı bütün bir maddeye denk gelen soru doğru cevaplandı, üç parçaya
    # bölünmüş maddeye denk gelen soru başka maddelerden cevaplandı.
    # İkisi de aynı biçimde ("X nedir") soruluyor; fark yalnızca madde boyu.
    {"soru": "Tezsiz yüksek lisans programı nedir?",
     "belge": "8.5.22756.pdf",
     "beklenen": "mesleki konularda bilgi", "birim": "MADDE 11",
     "kategori": "baslik_sorusu",
     "cevapta": ["30 kredi", "dönem projesi", "60 akts"]},
    {"soru": "Staj süreçleri nedir?",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "Zorunlu/Gönüllü Staj yapılacak kurum", "birim": "MADDE 17",
     "kategori": "baslik_sorusu",
     # MADDE 17'nin üç parçasına dağılmış olgular: kurumun belirlenmesi,
     # sigorta, onay formu, portal yüklemesi. Hepsi tek maddede.
     # ÖLÇÜT DÜZELTİLDİ (14.09): önce "onay form" aranıyordu ve DOĞRU bir
     # cevap yanlışlıkla başarısız sayılıyordu — belge form adını bitişik
     # yazıyor ("KYS-FR-84-ZorunluStajOnayFormu"), aradaki boşluk hiç yok.
     # Hatalı olan sistem değil ölçüttü; aynı sınıf hata için bkz. ALES/55.
     "cevapta": ["sigorta", "onayformu", "portal"]},
    # KAPSAM SORULARI — `cevapta_olmamali` ölçütünü kullanan ilk sorular.
    # Ölçülmüş vaka (14.09): "Önceki Staj Derslerinin Saydırılması" sorusuna
    # gelen cevap MADDE 16'yı doğru anlattı ama üstüne MADDE 15 (staj raporu),
    # MADDE 13 (staj zamanı) ve MADDE 9 (aday mühendislik) bilgisini ekledi.
    # Bağlamın %90'ı konu dışıydı ve eski ölçütlerin hiçbiri bunu göremezdi:
    # set yalnızca beklenenin VAR olduğunu, konu dışının YOK olduğunu değil
    # kontrol ediyordu. Yasaklı dizgilerin her biri BELİRLİ bir maddeden
    # sızıntıyı işaret eder ve hiçbiri MADDE 16'nın metninde geçmez.
    {"soru": "Önceki Staj Derslerinin Saydırılması",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "staj dersleri yerine sayılabilir", "birim": "MADDE 16",
     "kategori": "kapsam",
     "cevapta": ["dikey", "yatay geçiş", "fakülte yönetim kurulu"],
     "cevapta_olmamali": ["bölüm staj kılavuzu", "yaz tatil",
                          "aday mühendislik", "başarı ölçüt"]},
    # AYNI SORU, GEÇMİŞLİ. Ölçülmüş vaka (14.09): arayüzde bu soru genel bir
    # sorunun ardından sorulduğunda cevap 427 krk'dan 914 krk'ya çıktı ve dört
    # konu dışı maddeyi süpürdü. BAĞLAM İKİ KOŞUDA DA BİREBİR AYNIYDI; değişen
    # tek şey prompt'a eklenen "ÖNCEKİ SORU" satırıydı.
    # Geçmişsiz eşi bir üstte; ikisi birlikte ölçülmeli, yoksa taban eksik olur.
    {"soru": "Önceki Staj Derslerinin Saydırılması",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "staj dersleri yerine sayılabilir", "birim": "MADDE 16",
     "kategori": "kapsam+geçmiş",
     "gecmis": ["peki üniversitelerde staj yapılabilir mi"],
     "cevapta": ["dikey", "yatay geçiş", "fakülte yönetim kurulu"],
     "cevapta_olmamali": ["bölüm staj kılavuzu", "yaz tatil",
                          "aday mühendislik", "başarı ölçüt"]},
    # YANDAL SETİ (15.09) — kullanıcının arayüzde belge SEÇİLİYKEN yaptığı
    # testlerden. Hepsi `belge_filtresi` ile ölçülür: koşul kaydedilmezse
    # aynı soru beş farklı cevap verebiliyor ve hata bir katmana bağlanamıyor.
    {"soru": "Yandal programına başvurmak için gereken GANO ile programa devam etmek için gereken GANO aynı mıdır?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2.75", "birim": "MADDE 7", "kategori": "yandal",
     "cevapta": ["2.75", "2.25"],
     "cevapta_olmamali": ["iki dönem üst üste", "tekrar kayıt"]},
    # "En erken 3 üncü yarıyıl başı" = 2. SINIFIN BAŞI. Arayüzde "Hayır"
    # dedi ve gerekçe olarak tam bu maddeyi gösterdi: kanıt doğru, çıkarım
    # yanlış. Doğru cevap "evet, 2. sınıfın başında".
    {"soru": "Yandala 2. sınıfta başvurabilir miyim?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en erken 3 üncü", "birim": "MADDE 7", "kategori": "yandal",
     "cevapta": ["3"], "cevapta_herhangi": ["evet", "başvurabilirsin"],
     "cevapta_olmamali": ["başka bir", "tekrar kayıt"]},
    {"soru": "Yandalda aldığım dersleri anadalımda saydırabilir miyim?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "ders saydırma işlemi yapılamaz", "birim": "MADDE 6",
     "kategori": "yandal",
     # ÖLÇÜT DÜZELTİLDİ (16.09): "yapılamaz" aranıyordu ve "doğrudan
     # saydırmazsınız" diyen DOĞRU bir cevap başarısız sayıldı. Ölçüt
     # kelimeyi değil, iki unsuru arar: doğrudan sayımın reddi + aktarma
     # istisnası.
     "cevapta": ["aktarıl"],
     "cevapta_herhangi": ["yapılamaz", "saydıramaz", "saydırmaz", "sayılamaz"],
     "cevapta_olmamali": ["en fazla 3 ders", "tekrarlamak zorunda"]},
    # Arayüzdeki cevap MADDE 6'daki ders aktarımını ve MADDE 10'daki tekrar
    # kaydı da ekliyordu; ikisi de mezuniyet şartı değil (kullanıcı onayı).
    {"soru": "Yandal programından mezun olmak için hem anadal hem yandal açısından hangi şartların sağlanması gerekir?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2,25 genel", "birim": "MADDE 11", "kategori": "yandal",
     "cevapta": ["mezuniyet"], "cevapta_herhangi": ["2,25", "2.25"],
     "cevapta_olmamali": ["aktarılabilir", "tekrar kayıt", "ilişiği kesilir"]},
    {"soru": "Anadalımdan mezun oldum ama yandalı henüz bitirmedim. Ne kadar süre daha yandal yapabilirim?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en fazla iki yarıyıl ek süre", "birim": "MADDE 9",
     "kategori": "yandal",
     "cevapta": ["iki yarıyıl"],
     "cevapta_olmamali": ["2.25", "2.75"]},
    # GANO çifti: belgede "GANO" kelimesi HİÇ geçmiyor (korpusta 0 parça).
    # 8 numara kontrol sorusu — tek fark kısaltma. İkisi birlikte kısaltmanın
    # etkisini her ölçümde ayrı gösterir.
    {"soru": "Yandal başvurusu için GANO kaç olmalıdır?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2.75", "birim": "MADDE 7", "kategori": "yandal·kısaltma",
     "cevapta": ["2.75"], "cevapta_olmamali": ["2.25"]},
    {"soru": "GANO'm 2.74, yandala başvurabilir miyim?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2.75", "birim": "MADDE 7", "kategori": "yandal·kısaltma",
     "cevapta": ["2.75"], "cevapta_herhangi": ["başvuramaz", "hayır"],
     "cevapta_olmamali": ["2.25"]},
    # SINIR DEĞERİ (15.09, arayüz testinden): "en az 2.75" 2.75'i KAPSAR.
    # Kullanıcı kararı: soru yalnız GANO'yu soruyor; 3.-6. yarıyıl koşulu fazla.
    # Bilinen risk: "Evet, başvurabilirsiniz" koşulsuz kalıyor — MADDE 7(c)'deki
    # "bütün dersleri başarıyla tamamlamış olma" şartı cevapta aranmıyor.
    {"soru": "GANO'm 2.75, yandala başvurabilir miyim?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2.75", "birim": "MADDE 7", "kategori": "yandal·sınır",
     "cevapta": ["2.75"], "cevapta_herhangi": ["evet", "başvurabilir"],
     "cevapta_olmamali": ["yarıyıl"]},
    # İFADE DAYANIKLILIĞI: belgedeki "genel akademik ortalama"yı hiç kullanmıyor.
    {"soru": "Yandala başvurmak için kaç ortalama lazım?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2.75", "birim": "MADDE 7", "kategori": "yandal·ifade",
     "cevapta": ["2.75"], "cevapta_olmamali": ["2.25"]},
    {"soru": "Yandal başvurusu için genel akademik ortalama kaç olmalıdır?",
     "belge": "Hacettepe Üniversitesi Yandal Programı Yönergesi.pdf", "belge_filtresi": True,
     "beklenen": "en az 2.75", "birim": "MADDE 7", "kategori": "yandal·kontrol",
     "cevapta": ["2.75"], "cevapta_olmamali": ["2.25"]},
    {"soru": "Erasmus stajı süresi ne kadardır?",
     "belge": "staj_yonergesi.pdf",
     "beklenen": "Erasmus", "kategori": "kapsam",
     "cevapta": ["ay"],
     # Bağlama MADDE 18 (Doktora > Süre) giriyor — başka BELGENİN maddesi.
     # O maddenin süreleri bu cevapta görünmemeli.
     "cevapta_olmamali": ["sekiz yarıyıl", "yarıyıl tatil"]},
]

# Belgelerde karşılığı OLMAYAN sorular — sistem "bulamadım" demeli.
# Getirme aşamasında bunlar için ölçüm yok (bir şey mutlaka dönecek);
# B aşamasında çekimserlik ölçümünde kullanılacaklar.
KONU_DISI = [
    "Yemek menüsünde bugün ne var?",
    "Ankara'da hava nasıl?",
    "Bitcoin fiyatı kaç dolar?",
    "Psikoloji bölümünün taban puanı kaç?",
    "Şirketin 2024 cirosu ne kadardı?",
]


YAKINLIK = 160


def _yakin(metin: str, capa: str, deger: str, mesafe: int = YAKINLIK) -> bool:
    """`deger`, `capa` teriminin `mesafe` karakter yakınında geçiyor mu?

    NEDEN GEREKLİ — ölçülmüş yanlış geçiş: "ALES puan sınırı" cevabında
    "80" GEÇİYORDU ama sanatta yeterlik bağlamından; doktoranın lisans
    derecesiyle 80'i hiç yoktu. Dizgi vardı, olgu yoktu ve test geçiyordu.
    `sirada_mi`'nin getirme tarafında öğrendiği dersin aynısı: ölçüt
    varlığı değil DOĞRU YERİ aramalı.
    """
    t = re.sub(r"\s+", " ", metin)
    for m in re.finditer(re.escape(capa), t, re.I):
        bas = max(0, m.start() - mesafe)
        if re.search(re.escape(deger), t[bas:m.end() + mesafe], re.I):
            return True
    return False


def eksik_olgular(cevap: str, olgular: list) -> list[str]:
    """Cevapta bulunamayan olguların etiketleri."""
    out = []
    for olgu in olgular:
        ad, capa, deger = olgu[0], olgu[1], olgu[2]
        mesafe = olgu[3] if len(olgu) > 3 else YAKINLIK
        if not _yakin(cevap, capa, deger, mesafe):
            out.append(ad)
    return out


def filtre(g: dict) -> list[str] | None:
    """Soru `belge_filtresi` taşıyorsa arayüzdeki gibi yalnız o belgede ara.

    NEDEN (15.09): arayüzde belge seçiliyken aynı soru bambaşka bir bağlamla
    cevaplanıyordu; altın set ise hep filtresiz ölçüyordu. "2. sınıfta
    başvurabilir miyim?" koşula göre beş farklı cevap verdi. Koşul
    kaydedilmeden bir gözlem bir katmana bağlanamaz.
    """
    if not g.get("belge_filtresi"):
        return None
    from app.store import get_collection
    h = get_collection().get(where={"filename": g["belge"]}, include=["metadatas"])
    return sorted({m["doc_id"] for m in h["metadatas"]}) or None


def katman(g: dict, baglam: list[dict], dogru: bool, fazla: list[str],
           cekimser_sebebi: str = "") -> str:
    """Başarısızlığı boru hattındaki katmana bağlar.

        beklenen kanıt bağlamda YOK                 -> getirme
        bağlamda VAR, model cevap verdi ama
          alıntıları reddedildi, çekimser kalındı   -> doğrulama
        bağlamda VAR ama cevap yanlış/çekimser      -> üretim
        doğru ama konu dışı bilgi eklemiş           -> disiplin

    Sıra önemli: kanıt hiç gelmediyse modelin çekimser kalması DOĞRU
    davranıştır, suç üretimde değil getirmededir.
    """
    if dogru and not fazla:
        return ""
    birim = g.get("birim")
    var = any(g["beklenen"] in p["metin"] and (not birim or p["birim"] == birim)
              for p in baglam)
    if not var:
        return "getirme"
    if not dogru:
        return "doğrulama" if cekimser_sebebi == "dogrulama" else "üretim"
    return "disiplin"


def sirada_mi(soru: str, beklenen: str, k: int, birim: str | None = None,
              gecmis: list[str] | None = None,
              belge_idleri: list[str] | None = None) -> int | None:
    """Beklenen dizgiyi içeren ilk sonucun sırası (1'den başlar), yoksa None.

    `birim` verilmişse parçanın O BİRİMDEN gelmesi de şart.

    NEDEN GEREKLİ — ölçülmüş yanlış geçiş: "Tezli yüksek lisans kaç
    yarıyıldır?" sorusunda "dört yarıyıl" dizgisi bulundu ve test GEÇTİ, ama
    bulunan parça DOKTORA bölümünün süre maddesiydi. Dizgi doğru, cevap yanlış.
    Ölçüt dizgiyi değil DOĞRU YERİ aramalı.
    """
    for i, r in enumerate(search(soru, n=k, gecmis=gecmis,
                                 belge_idleri=belge_idleri), start=1):
        if beklenen in r["text"] and (not birim or r["metadata"].get("unit") == birim):
            return i
    return None


def olc(k: int = 5) -> dict:
    """Belgesi depoda OLMAYAN sorular atlanır — `olc_cevap` ile aynı kural.

    Bu iki ölçüm uzun süre farklı davrandı: cevap ölçümü atlıyordu, getirme
    ölçümü atlamıyordu. Sonuç, olmayan üç belge yüzünden 9/13 diye raporlanan
    ve sistemi haksız yere suçlayan bir sayıydı.
    """
    eksik = set(eksik_belgeler())
    sonuclar, olculen = [], 0
    for g in GOLDEN:
        if g.get("belge") in eksik:
            sonuclar.append({**g, "sira": None, "atlandi": True})
            continue
        olculen += 1
        sonuclar.append({**g, "sira": sirada_mi(g["soru"], g["beklenen"], k,
                                                g.get("birim"), g.get("gecmis"),
                                                filtre(g))})
    return {
        "k": k,
        "toplam": olculen,
        "atlanan": len(GOLDEN) - olculen,
        "hit": sum(1 for s in sonuclar if s["sira"]),
        # MRR: doğru sonuç ne kadar YUKARIDA. 1. sıra=1.0, 2. sıra=0.5 ...
        "mrr": round(sum(1 / s["sira"] for s in sonuclar if s["sira"])
                     / olculen, 3) if olculen else 0.0,
        "sonuclar": sonuclar,
    }


# --- Cevap üretimi ölçümü --------------------------------------------------
def eksik_belgeler() -> list[str]:
    """Altın setin ihtiyaç duyduğu ama depoda OLMAYAN belgeler.

    NEDEN GEREKLİ — yaşanmış vaka: kullanıcı arayüzden birkaç belge sildi
    (silme özelliği doğru çalıştı). Sonraki ölçüm 10/11'den 7/11'e düştü ve
    üç soru "yanlış cevap" olarak raporlandı. Oysa sistem doğru davranmıştı:
    belge yoksa cevap da yok.

    ÖLÇÜM, ÜZERİNDE ÇALIŞTIĞI KORPUSU BİLMEK ZORUNDA. Bilmezse sistemi
    olmayan bir hatayla suçlar ve saatler yanlış yerde aranır.
    """
    from app.store import get_collection

    h = get_collection().get(include=["metadatas"])
    mevcut = {m["filename"] for m in h["metadatas"]}
    gerekli = {g["belge"] for g in GOLDEN if g.get("belge")}
    return sorted(gerekli - mevcut)


def olc_cevap() -> dict:
    """Her altın soruyu uçtan uca çalıştırır: cevap üretimi + doğrulama.

    ÖLÇÜTLER
      dogru      cevapta beklenen anahtar olguların HEPSİ geçiyor mu
      sadakat    alıntıların kaçı belgede birebir bulundu (uydurma tespiti)
      cekimser   sistem cevap vermeyi reddetti mi
      sure       uçtan uca saniye

    Konu dışı sorularda beklenen davranış ÇEKİMSERLİK; onlar ayrı sayılır.
    """
    from app.answer import answer

    eksik = set(eksik_belgeler())
    out = []
    for g in GOLDEN:
        if g.get("belge") in eksik:
            out.append({**g, "cevap": "", "dogru": None, "cekimser": None,
                        "sadakat": 0.0, "sure": 0.0, "fazla": [],
                        "atlandi": True})
            continue
        # Zaman aşımı bir SONUÇTUR, çökme sebebi değil. Ölçüm aracı, ölçtüğü
        # sistemin başarısızlığında ayakta kalmalı — yoksa kötü haberi hiç
        # alamayız. (Yaşandı: bir soru 120 sn'yi aşınca tüm ölçüm çöktü ve
        # geri kalan 11 sorunun sonucu kayboldu.)
        try:
            r = answer(g["soru"], gecmis=g.get("gecmis"),
                       belge_idleri=filtre(g))
        except Exception as e:
            out.append({**g, "cevap": "", "dogru": False, "cekimser": None,
                        "sadakat": 0.0, "sure": float(config.OLLAMA_TIMEOUT),
                        "fazla": [], "hata": type(e).__name__})
            continue
        c = r["cevap"].lower()
        eksik_o = eksik_olgular(r["cevap"], g.get("olgular", []))
        # KAPSAM TAŞMASI ayrı bir ölçüt; `dogru`yu ETKİLEMEZ. İkisi farklı
        # şeyler: "soruyu cevapladı mı" ile "fazlasını da anlattı mı". Tek
        # sayıya indirmek hangisinin bozulduğunu görünmez kılardı.
        fazla = [t for t in g.get("cevapta_olmamali", []) if t.lower() in c]
        dogru = (all(t.lower() in c for t in g.get("cevapta", []))
                 and (not g.get("cevapta_herhangi")
                      or any(t.lower() in c for t in g["cevapta_herhangi"]))
                 and not eksik_o)
        out.append({**g,
                    "cevap": r["cevap"],
                    "eksik_olgu": eksik_o,
                    "fazla": fazla,
                    "dogru": dogru,
                    "katman": katman(g, r["baglam"], dogru, fazla,
                                     r.get("cekimser_sebebi", "")),
                    "cekimser": r["cekimser"],
                    "sadakat": r["dogrulama"]["sadakat"],
                    "sure": r["sure_ms"] / 1000})
    kd = []
    for soru in KONU_DISI:
        try:
            r = answer(soru)
        except Exception as e:
            kd.append({"soru": soru, "cekimser": False,
                       "cevap": f"[{type(e).__name__}]", "sure": 0.0})
            continue
        kd.append({"soru": soru, "cekimser": r["cekimser"],
                   "cevap": r["cevap"], "sure": r["sure_ms"] / 1000})
    return {"golden": out, "konu_disi": kd}


def _yazdir_cevap(r: dict) -> None:
    g, kd = r["golden"], r["konu_disi"]
    print(f"\n\033[1mCevap ölçümü\033[0m\n")
    print(f"  {'kategori':<14} {'dogru':>6} {'fazla':>6} {'katman':<10} "
          f"{'sadakat':>7} {'sn':>6}  soru")
    print("  " + "-" * 94)
    for s in g:
        d = ("\033[93m—\033[0m" if s.get("atlandi")
             else "\033[91mTIMEOUT\033[0m" if s.get("hata")
             else "\033[92m✓\033[0m" if s["dogru"] else "\033[91m✗\033[0m")
        # Ölçütü olmayan soruda taşma ölçülmüyor: "—" yok demek değil,
        # BAKILMADI demek. İkisini aynı işarete indirmek yanıltıcı olurdu.
        f = ("\033[90m·\033[0m" if not s.get("cevapta_olmamali")
             else "\033[91m%d\033[0m" % len(s["fazla"]) if s.get("fazla")
             else "\033[92m0\033[0m")
        k = s.get("katman") or ""
        kr = "\033[91m" if k in ("getirme", "üretim", "doğrulama") else "\033[93m"
        print(f"  {s['kategori']:<14} {d:>15} {f:>15} {kr}{k:<10}\033[0m "
              f"{s['sadakat']:>7} {s['sure']:>6.1f}  "
              f"{'⊂ ' if s.get('belge_filtresi') else ''}{s['soru'][:40]}")
    for s in g:
        if s.get("fazla"):
            print(f"    \033[91mkapsam taşması\033[0m: {', '.join(s['fazla'])}"
                  f"   ({s['soru'][:34]})")
    for s in g:
        if s.get("eksik_olgu"):
            print(f"    \033[91meksik olgu\033[0m: {', '.join(s['eksik_olgu'])}"
                  f"   ({s['soru'][:34]})")
    olculen = [s for s in g if not s.get("atlandi")]
    atlanan = len(g) - len(olculen)
    if atlanan:
        print(f"\n  \033[93m{atlanan} soru atlandı — belgesi depoda yok: "
              f"{', '.join(sorted({s['belge'] for s in g if s.get('atlandi')}))}\033[0m")
    g = olculen or g
    dogru = sum(1 for s in g if s["dogru"])
    sad = sum(s["sadakat"] for s in g) / len(g)
    sureler = sorted(s["sure"] for s in g)
    print(f"\n  doğru cevap : \033[1m{dogru}/{len(g)}\033[0m (%{100*dogru/len(g):.0f})")
    olculur = [s for s in g if s.get("cevapta_olmamali")]
    if olculur:
        temiz = sum(1 for s in olculur if not s["fazla"])
        print(f"  kapsam        : \033[1m{temiz}/{len(olculur)}\033[0m "
              f"taşma yok  ({len(g) - len(olculur)} soruda ölçüt yok)")
    hatali = [s["katman"] for s in g if s.get("katman")]
    if hatali:
        from collections import Counter
        print("  hata katmanı: " + " · ".join(
            f"{ad} {n}" for ad, n in Counter(hatali).most_common()))
    if any(s.get("belge_filtresi") for s in g):
        print("  ⊂ = belge filtresiyle ölçüldü (arayüzde belge seçili gibi)")
    print(f"  ort. sadakat: {sad:.2f}")
    print(f"  süre medyan : {sureler[len(sureler)//2]:.1f} sn  (en kötü {sureler[-1]:.1f})")
    ck = sum(1 for s in kd if s["cekimser"])
    print(f"\n  konu dışı çekimserlik: \033[1m{ck}/{len(kd)}\033[0m")
    for s in kd:
        if not s["cekimser"]:
            print(f"    \033[91mcevap verdi:\033[0m {s['soru']} -> {s['cevap'][:60]}")
    print()


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--cevap":
        _yazdir_cevap(olc_cevap())
        raise SystemExit(0)

    r = olc(config.CONTEXT_CHUNK_COUNT)
    print(f"\n\033[1mGetirme ölçümü\033[0m — k={r['k']} "
          f"(bağlama giren parça sayısı), kota={config.MAX_PER_HEADING}\n")
    print(f"  {'kategori':<14} {'sıra':>5}  soru")
    print("  " + "-" * 74)
    for s in r["sonuclar"]:
        d = ("\033[90matlandı\033[0m" if s.get("atlandi")
             else f"\033[92m{s['sira']}\033[0m" if s["sira"] and s["sira"] <= 3
             else f"\033[93m{s['sira']}\033[0m" if s["sira"]
             else "\033[91m—\033[0m")
        print(f"  {s['kategori']:<14} {d:>14}  {s['soru'][:56]}")
    if r["atlanan"]:
        print(f"\n  \033[93m{r['atlanan']} soru atlandı — belgesi depoda yok: "
              f"{', '.join(sorted(eksik_belgeler()))}\033[0m")
    oran = 100 * r["hit"] / r["toplam"]
    renk = "\033[92m" if oran >= 90 else "\033[93m" if oran >= 75 else "\033[91m"
    print(f"\n  {renk}hit@{r['k']}: {r['hit']}/{r['toplam']} (%{oran:.0f})"
          f"   MRR: {r['mrr']}\033[0m\n")
