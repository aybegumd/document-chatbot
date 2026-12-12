"""Doğrulama katmanının saf fonksiyonları.

Bu katman sistemin tek güvenlik ağı: alıntı belgede yoksa cevap
yayımlanmaz. Buradaki her test ölçülmüş bir hatadan doğdu.
"""

from __future__ import annotations

import unittest

from app import answer as answer_mod
from app import prompt as prompt_mod
from app import search as search_mod

from app.answer import (MIN_CAPA, _kucult, _kurtar, _norm, _norm_haritali,
                        _orijinal_haliyle, _sayilar, capa, dogrula,
                        kismi_cevap, tamamlanan_alinti)


class TurkceKuculteme(unittest.TestCase):
    """Python'ın .lower()'ı "İ"yi İKİ karaktere çeviriyor (i + U+0307).

    Uzunluk değişince konum haritası kayıyor ve kullanıcıya küçük harfe
    düşmüş alıntı gösteriliyordu.
    """

    def test_buyuk_i_tek_karakter_kalir(self):
        self.assertEqual(_kucult("İ"), "i")
        self.assertEqual(len(_kucult("İ")), 1)

    def test_noktasiz_i(self):
        self.assertEqual(_kucult("IRMAK"), "ırmak")

    def test_uzunluk_korunur(self):
        s = "İSTANBUL İÇİN IRMAK"
        self.assertEqual(len(_kucult(s)), len(s))


class KonumHaritasi(unittest.TestCase):
    def test_normalize_aralik_ozgune_geri_kesilir(self):
        ham = "  İÇ   Denetim\nProsedürü  "
        normal, harita = _norm_haritali(ham)
        self.assertEqual(normal, "iç denetim prosedürü")
        i = normal.find("denetim")
        kesit = ham[harita[i]:harita[i + len("denetim") - 1] + 1]
        self.assertEqual(kesit, "Denetim")

    def test_harita_uzunlugu_normalle_esit(self):
        normal, harita = _norm_haritali("  A  b\tc  ")
        self.assertEqual(len(normal), len(harita))


class OzgunYaziyaDonus(unittest.TestCase):
    """Kanıt olarak gösterilen metnin biçimi bozulmamalı."""

    def test_buyuk_harfle_yazilmis_alinti_belgedeki_haliyle_doner(self):
        """Model alıntıyı büyük harfle verse de kullanıcı belgedeki hâli görür."""
        baglam = "MADDE 5 – İktisadi ve İdari Bilimler Fakültesi öğrencileri"
        self.assertEqual(
            _orijinal_haliyle(_norm("İKTİSADİ VE İDARİ BİLİMLER"), baglam),
            "İktisadi ve İdari Bilimler")

    def test_bulunan_capa_ozgun_yazimiyla_doner(self):
        baglam = "MADDE 5 – İktisadi ve İdari Bilimler Fakültesi"
        capa_n = _norm("İktisadi ve İdari Bilimler")
        self.assertEqual(_orijinal_haliyle(capa_n, baglam),
                         "İktisadi ve İdari Bilimler")


class Capa(unittest.TestCase):
    def test_birebir_gecen_alinti_uzunluktan_bagimsiz_gecer(self):
        baglam = _norm("Doküman No: İD.PRO.01")
        self.assertEqual(capa("İD.PRO.01", baglam), "i̇d.pro.01".replace("i̇", "i"))

    def test_uydurma_alinti_bos_doner(self):
        baglam = _norm("Zorunlu staj süresi yirmi iş günüdür.")
        self.assertEqual(capa("Şirketin cirosu 5 milyon TL olarak açıklandı", baglam), "")

    def test_sonu_kayan_alintinin_kanitli_kismi_doner(self):
        gercek = ("Mühendislik Fakültesi Yazılım Mühendisliği Bölümü özelinde "
                  "zorunlu ilk staj süresi ikinci sınıftan sonra 20 iş günüdür")
        baglam = _norm(gercek)
        kayan = gercek[:90] + " ve bu süre uzatılabilir diye düşünüyorum"
        c = capa(kayan, baglam)
        self.assertGreaterEqual(len(c), MIN_CAPA)
        self.assertIn(c, baglam)


class Dogrulama(unittest.TestCase):
    def test_gecerli_alinti_sadakat_bir(self):
        baglam = "Zorunlu staj süresi 20 iş günüdür."
        d = dogrula("Zorunlu staj 20 iş günüdür.", ["Zorunlu staj süresi 20 iş günüdür."], baglam)
        self.assertEqual(d["sadakat"], 1.0)
        self.assertTrue(d["gecerli"])

    def test_uydurma_alinti_reddedilir(self):
        baglam = "Zorunlu staj süresi 20 iş günüdür."
        d = dogrula("Ciro 5 milyon TL.", ["Şirketin 2024 cirosu 5 milyon TL olarak gerçekleşmiştir"], baglam)
        self.assertEqual(d["sadakat"], 0.0)
        self.assertFalse(d["gecerli"])

    def test_satir_atlayarak_birlestirilen_alinti_reddedilir(self):
        """ROADMAP §8n: model aradan satır atlayıp montaj yapıyordu.

        Her satır kaynakta var ama bu DİZİLİM yok.
        """
        baglam = ("Revizyon No: 03\nİÇ DENETİM PROSEDÜRÜ\nSayfa : 2/24\n"
                  "İD.PRO.01\nHİZMETE ÖZEL")
        montaj = "Revizyon No: 03\nİD.PRO.01\nHİZMETE ÖZEL"
        d = dogrula("Doküman numarası İD.PRO.01", [montaj], baglam)
        self.assertEqual(d["sadakat"], 0.0)

    def test_dayanaksiz_sayi_yakalanir(self):
        baglam = "Zorunlu staj süresi 20 iş günüdür."
        d = dogrula("Zorunlu staj 45 iş günüdür.", ["Zorunlu staj süresi 20 iş günüdür."], baglam)
        self.assertIn("45", d["dayanaksiz_sayilar"])
        self.assertFalse(d["gecerli"])


class SayiCikarma(unittest.TestCase):
    def test_yazi_ve_rakam_ayni_kumeye_iner(self):
        self.assertIn("20", _sayilar("yirmi iş günü"))
        self.assertIn("20", _sayilar("20 iş günü"))

    def test_ondalik_ayrilmaz(self):
        self.assertIn("2,75", _sayilar("en az 2,75 olması"))


class YarimJson(unittest.TestCase):
    def test_kismi_cevap_acik_dizeyi_okur(self):
        ham = '{"alintilar": ["a"], "yeterli_bilgi": true, "cevap": "Zorunlu staj 20'
        self.assertEqual(kismi_cevap(ham), "Zorunlu staj 20")

    def test_kismi_cevap_kacis_cozer(self):
        ham = '{"cevap": "birinci\\nikinci'
        self.assertEqual(kismi_cevap(ham), "birinci\nikinci")

    def test_tamamlanan_alinti_sayilir(self):
        ham = '{"alintilar": ["bir", "iki", "üç'
        self.assertEqual(tamamlanan_alinti(ham), 2)


class KesikJsonKurtarma(unittest.TestCase):
    """Uzun cevaplarda JSON token sınırında kesiliyor ve kurtarılıyor."""

    def test_turkce_karakterler_bozulmaz(self):
        ham = ('{"alintilar": ["İç Denetim Prosedürü"], '
               '"yeterli_bilgi": true, "cevap": "Doküman numarası İD.PRO.01')
        d = _kurtar(ham)
        self.assertEqual(d["alintilar"], ["İç Denetim Prosedürü"])
        self.assertEqual(d["cevap"], "Doküman numarası İD.PRO.01")

    def test_kacis_dizileri_cozulur(self):
        ham = '{"alintilar": ["a\\nb"], "yeterli_bilgi": true, "cevap": "x\\ny'
        d = _kurtar(ham)
        self.assertEqual(d["alintilar"], ["a\nb"])
        self.assertEqual(d["cevap"], "x\ny")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class KalipDenetimi(unittest.TestCase):
    """Kalıp cümle: aynı metin birden çok maddede, değişen yalnızca sayı.

    Ölçülmüş vaka (14.09): "Tezli yüksek lisans kaç yarıyıldır?" sorusuna
    DOKTORANIN süresi verildi. Alıntı belgede birebir vardı (sadakat 1.0),
    çünkü o cümle üç ayrı maddede aynen geçiyor.
    """

    ORTAK = ("kayit oldugu programa iliskin derslerin verildigi donemden "
             "baslamak uzere her donem icin kayit yaptirip yaptirmadigina "
             "bakilmaksizin ")

    def _p(self, pid, birim, baslik, metin):
        return {"id": pid, "text": metin,
                "metadata": {"unit": birim, "heading": baslik}}

    def test_tek_birimde_gecen_metin_kalip_degil(self):
        p = [self._p("a:1", "MADDE 11", "Yüksek Lisans > Tezsiz",
                     self.ORTAK + "otuz kredi")]
        r = answer_mod.kalip_denetimi("tezsiz nedir", self.ORTAK + "otuz kredi", p)
        self.assertFalse(r["kalip"])
        self.assertFalse(r["uyumsuz"])

    def test_kisa_cevap_denetlenmez(self):
        """Çapa eşiğinin altında kalan cevapta kalıp iddiası kurulamaz."""
        p = [self._p("a:1", "MADDE 11", "Başlık", "kısa metin")]
        self.assertFalse(answer_mod.kalip_denetimi("soru", "kısa", p)["kalip"])

    def test_bos_girdi_sessizce_gecer(self):
        self.assertFalse(answer_mod.kalip_denetimi("soru", "", [])["kalip"])
        self.assertFalse(answer_mod.kalip_denetimi("", "cevap", [])["kalip"])


class GecmisTutarliligi(unittest.TestCase):
    """Prompt ve getirme, geçmiş hakkında AYNI kararı vermeli.

    Ölçülmüş vaka (14.09): "Önceki Staj Derslerinin Saydırılması" sorusunda
    getirme geçmişi yok sayıyordu (takip sorusu değil) ama prompt "ÖNCEKİ
    SORU" satırını yine de ekliyordu. Bağlam birebir aynıyken cevap 427'den
    914 karaktere çıkıp dört konu dışı maddeyi süpürüyordu.
    """

    GECMIS = ["peki üniversitelerde staj yapılabilir mi"]

    def _m(self, soru, gecmis):
        return prompt_mod.build_user_message(soru, "K1 metni", gecmis)

    def test_takip_sorusu_degilse_gecmis_prompta_girmez(self):
        for soru in ["Önceki Staj Derslerinin Saydırılması",
                     "Zorunlu staj kaç iş günüdür?", "ALES puan sınırı nedir?"]:
            with self.subTest(soru=soru):
                self.assertNotIn("ÖNCEKİ SORU", self._m(soru, self.GECMIS))

    def test_gercek_takip_sorusunda_gecmis_girer(self):
        """İşaret sözcüğü taşıyan soru geçmiş olmadan çözülemez."""
        for soru in ["bu süre uzatılabilir mi?", "peki ya doktora?"]:
            with self.subTest(soru=soru):
                self.assertIn("ÖNCEKİ SORU", self._m(soru, self.GECMIS))

    def test_gecmis_yoksa_satir_yok(self):
        self.assertNotIn("ÖNCEKİ SORU", self._m("bu süre ne kadar?", None))
        self.assertNotIn("ÖNCEKİ SORU", self._m("bu süre ne kadar?", []))

    def test_karar_search_ile_ayni(self):
        """Tek doğruluk kaynağı: takip_sorusu_mu. İki katman ondan okur."""
        for soru in ["Önceki Staj Derslerinin Saydırılması", "peki ya doktora?"]:
            with self.subTest(soru=soru):
                self.assertEqual(
                    "ÖNCEKİ SORU" in self._m(soru, self.GECMIS),
                    search_mod.takip_sorusu_mu(soru))


class BilinmeyenKisaltma(unittest.TestCase):
    """Korpusta geçmeyen kısaltma: eşleşme tahmin edilmez, kullanıcıya sorulur."""

    SOZLUK = {"akts", "yandal", "basvurusu", "genel", "akademik", "ortalama"}

    def _b(self, soru):
        return answer_mod.bilinmeyen_kisaltmalar(soru, self.SOZLUK)

    def test_korpusta_olmayan_kisaltma_yakalanir(self):
        self.assertEqual(self._b("Yandal başvurusu için GANO kaç olmalıdır?"), ["GANO"])

    def test_ekli_kisaltma_yakalanir(self):
        self.assertEqual(self._b("GANO'm 2.74, başvurabilir miyim?"), ["GANO"])

    def test_korpusta_gecen_kisaltma_yakalanmaz(self):
        self.assertEqual(self._b("AKTS nedir?"), [])

    def test_normal_kelimeler_kisaltma_sayilmaz(self):
        """Baş harfi büyük kelime ve uzun büyük harfli ad kısaltma değildir."""
        self.assertEqual(self._b("Yandal başvurusu HACETTEPE için nedir?"), [])

    def test_mesaj_terimi_adlandirir(self):
        m = answer_mod.cekimser_mesaji(["GANO"])
        self.assertIn("'GANO'", m)
        self.assertIn("açık yazarak", m)

    def test_bilinmeyen_yoksa_eski_mesaj(self):
        self.assertEqual(answer_mod.cekimser_mesaji([]),
                         "Kaynaklarda bu bilgi bulunamadı.")


class DalDogrulama(unittest.TestCase):
    """Eşik, BAĞLANDIĞI maddede gerçekten geçiyor mu?

    Mevcut sayı denetimi "sayı kanıtta var mı" diye sorar ve ölçülmüş bir
    uydurmayı kaçırdı (24.09): doktora eşiği 60 bağlamdaydı, model onu
    "bazı özel programlarda 60" diye öznesiz bir dala çevirdi, sadakat 1.0
    çıktı. Bu denetim soruyu değiştirir: 60, MADDE 17'de geçiyor mu?
    """

    PARCALAR = [
        {"metadata": {"unit": "MADDE 17"}, "text": "a) ... en az 60 ALES puanına ..."},
        {"metadata": {"unit": "MADDE 5"}, "text": "... en az 55 ALES puanına ..."},
    ]

    def _d(self, dallar):
        return answer_mod.dallari_dogrula(dallar, self.PARCALAR)

    def test_dogru_maddeye_baglanan_esik_gecer(self):
        self.assertEqual(self._d([{"kosul": "doktora", "deger": "60",
                                   "madde": "MADDE 17"}]), [])

    def test_yanlis_maddeye_baglanan_esik_yakalanir(self):
        self.assertEqual(len(self._d([{"kosul": "x", "deger": "60",
                                       "madde": "MADDE 5"}])), 1)

    def test_baglamda_olmayan_madde_yakalanir(self):
        r = self._d([{"kosul": "x", "deger": "60", "madde": "MADDE 99"}])
        self.assertIn("bağlamda yok", r[0])

    def test_madde_adi_buyuk_kucuk_harften_etkilenmez(self):
        self.assertEqual(self._d([{"kosul": "doktora", "deger": "60",
                                   "madde": "madde 17"}]), [])

    def test_sayisiz_deger_dizgi_olarak_aranir(self):
        self.assertEqual(self._d([{"kosul": "x", "deger": "ALES puanına",
                                   "madde": "MADDE 17"}]), [])

    def test_bos_dal_listesi_sessiz(self):
        self.assertEqual(self._d([]), [])


class BirimAdiNormalizasyonu(unittest.TestCase):
    """Model birimi fıkra/bent ekiyle yazıyor: "MADDE 17 (1) a)".

    Ölçülmüş vaka (24.09): birebir eşleştirme yüzünden dört dalın dördü de
    "madde bağlamda yok" diye işaretlendi; oysa dördü de doğruydu.
    """

    def test_fikra_ve_bent_eki_atilir(self):
        self.assertEqual(answer_mod._birim_adi("MADDE 17 (1) a)"), "madde 17")

    def test_kucuk_harf_ve_bosluk_farki(self):
        self.assertEqual(answer_mod._birim_adi("madde  5"), "madde 5")

    def test_ingilizce_birim(self):
        self.assertEqual(answer_mod._birim_adi("Article 7"), "madde 7")

    def test_eslesmezse_kucultulmus_hali(self):
        self.assertEqual(answer_mod._birim_adi("Belge Künyesi"), "belge künyesi")
