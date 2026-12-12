"""Getirme katmanı — LLM'e ihtiyaç duymayan kısımlar.

Boru hattı sırası: sorgu ön işleme -> hibrit getirme -> füzyon -> çeşitlilik.
Buradaki testler ilk halkayı korur; sonraki halkalar eklendikçe büyür.
"""

from __future__ import annotations

import unittest

from app.search import (BM25, _cesitlilik, baslik_kapsamasi, _liste_ortasinda_bitiyor, _rrf,
                        genislet, takip_sorusu_mu, tokenize)


class Tokenizasyon(unittest.TestCase):
    """Türkçe "İ" tokenizasyonu bozuyordu.

    Python'ın .lower()'ı "İ"yi İKİ karaktere çeviriyor (i + U+0307) ve
    `[a-z0-9]+` o noktada kesiliyor: "İş" -> ['i', 's']. Türkçede "İ" ile
    başlayan kelime çok (İş, İç, İdari, İktisadi) ve hepsi BM25 indeksinde
    tek harflere dağılıyordu.
    """

    def test_buyuk_i_kelimeyi_bolmez(self):
        self.assertEqual(tokenize("İş günü"), ["is", "gunu"])

    def test_buyuk_ve_kucuk_yazim_ayni_tokeni_verir(self):
        self.assertEqual(tokenize("İç Denetim"), tokenize("iç denetim"))

    def test_turkce_harfler_asciye_iner(self):
        self.assertEqual(tokenize("öğrenci şartı"), ["ogrenci", "sarti"])

    def test_sayilar_korunur(self):
        self.assertEqual(tokenize("MADDE 17"), ["madde", "17"])


class TakipSorusu(unittest.TestCase):
    """Tespit KASITLI OLARAK cömert.

    "Bu Yönetmelikte geçen tanımlar nelerdir?" hem işaret sözcüğü taşır hem
    kendi başına aranabilir; hangisi olduğuna kelimeye bakarak karar vermek
    mümkün değil. Bu yüzden tespit gevşek bırakıldı ve fazla tespitin bedeli
    `search()` içinde ödeniyor: genişletilmiş VE özgün sorgu birlikte
    aranıp RRF ile birleştiriliyor (ROADMAP §8p).
    """

    def test_isaret_sozcugu_yakalanir(self):
        for s in ["bu süre uzatılabilir mi?", "peki ya doktora?",
                  "onun istisnası var mı?", "aynı şart geçerli mi?"]:
            with self.subTest(soru=s):
                self.assertTrue(takip_sorusu_mu(s))

    def test_kendi_basina_aranabilir_soru_genisletilmez(self):
        for s in ["Zorunlu staj kaç iş günüdür?", "ALES puan sınırı nedir?",
                  "Bulut bilişim nedir?", "Şubat ayında staj yapılabilir mi?"]:
            with self.subTest(soru=s):
                self.assertFalse(takip_sorusu_mu(s))

    def test_gecmis_yoksa_genisletme_yok(self):
        self.assertEqual(genislet("bu süre ne kadar?", None), "bu süre ne kadar?")
        self.assertEqual(genislet("bu süre ne kadar?", []), "bu süre ne kadar?")

    def test_genisletme_onceki_soruyu_one_ekler(self):
        self.assertEqual(
            genislet("bu süre uzatılabilir mi?", ["Zorunlu staj kaç gün?"]),
            "Zorunlu staj kaç gün? bu süre uzatılabilir mi?")

    def test_takip_degilse_gecmis_karismaz(self):
        self.assertEqual(
            genislet("ALES puan sınırı nedir?", ["Zorunlu staj kaç gün?"]),
            "ALES puan sınırı nedir?")


class RRFFuzyonu(unittest.TestCase):
    def test_iki_listede_de_ustte_olan_kazanir(self):
        skor = _rrf([["a", "b", "c"], ["a", "c", "b"]])
        self.assertGreater(skor["a"], skor["b"])
        self.assertGreater(skor["a"], skor["c"])

    def test_tek_listede_gecen_de_puan_alir(self):
        skor = _rrf([["a", "b"], ["c"]])
        self.assertIn("c", skor)

    def test_dort_liste_birlestirilebilir(self):
        """Takip sorusunda genişletilmiş + özgün sorgu = dört sıralama."""
        skor = _rrf([["a"], ["a"], ["b"], ["b"]])
        self.assertAlmostEqual(skor["a"], skor["b"])


def _p(pid: str, bolum: str) -> dict:
    return {"id": pid, "metadata": {"section": bolum}}


class CesitlilikKotasi(unittest.TestCase):
    """Aynı bölümden en fazla `kota` parça alınır.

    Kota ölçülmüş bir değer: 2'den 1'e indirmek kanıt kapsamını
    8/8 -> 5/8'e düşürüyordu (ROADMAP §8q). Yani kota aşırı çeşitlilik
    zorlarsa aynı maddenin gerekli bentlerini de dışarıda bırakıyor.
    """

    ADAYLAR = [_p("a1", "A"), _p("a2", "A"), _p("a3", "A"),
               _p("b1", "B"), _p("c1", "C")]

    def test_kota_asilmaz(self):
        r = [x["id"] for x in _cesitlilik(self.ADAYLAR, 3, 2)]
        self.assertEqual(r, ["a1", "a2", "b1"])

    def test_yer_kalirsa_artanla_doldurulur(self):
        """Kota yüzünden eksik dönmektense artanlar eklenir."""
        r = [x["id"] for x in _cesitlilik(self.ADAYLAR, 5, 2)]
        self.assertEqual(r, ["a1", "a2", "b1", "c1", "a3"])

    def test_n_kesin_ust_sinir(self):
        self.assertEqual(len(_cesitlilik(self.ADAYLAR, 2, 2)), 2)

    def test_kota_bir_azami_cesitlilik(self):
        r = [x["id"] for x in _cesitlilik(self.ADAYLAR, 3, 1)]
        self.assertEqual(r, ["a1", "b1", "c1"])

    def test_bos_aday_bos_doner(self):
        self.assertEqual(_cesitlilik([], 5, 2), [])


class BM25Indeksi(unittest.TestCase):
    def setUp(self):
        self.b = BM25(
            ["d1", "d2", "d3"],
            ["ales puanı en az 55 olmalı",
             "zorunlu staj süresi 20 iş günüdür",
             "ales puanı doktora için en az 60 olmalı"])

    def _idler(self, q, k=3):
        return [i for i, _ in self.b.search(q, k)]

    def test_terim_gecen_belgeleri_bulur(self):
        self.assertEqual(set(self._idler("ales")), {"d1", "d3"})

    def test_tek_belgede_gecen_terim(self):
        self.assertEqual(self._idler("staj"), ["d2"])

    def test_bilinmeyen_terim_bos_doner(self):
        self.assertEqual(self._idler("zzzz"), [])

    def test_buyuk_i_ile_baslayan_kelime_eslesir(self):
        """tokenize düzeltmesinin BM25 seviyesindeki regresyon testi.

        "İş" -> ['i','s'] diye parçalanırken bu sorgu belgeyi bulamıyordu.
        """
        self.assertEqual(self._idler("İş günü"), ["d2"])

    def test_sayilar_aranabilir(self):
        self.assertEqual(self._idler("60"), ["d3"])

    def test_k_ust_siniri(self):
        self.assertLessEqual(len(self.b.search("ales", 1)), 1)


class ListeOrtasindaBitis(unittest.TestCase):
    def test_bullet_listesi_virgulle_bitiyorsa_yakalanir(self):
        metin = ("a) birinci madde,\nb) ikinci madde,\nc) üçüncü madde,")
        self.assertTrue(_liste_ortasinda_bitiyor(metin))

    def test_normal_paragraf_yakalanmaz(self):
        self.assertFalse(_liste_ortasinda_bitiyor(
            "Bu bir paragraftır ve nokta ile biter."))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class BaslikKapsamasi(unittest.TestCase):
    """Başlık, soru onu ADIYLA anıyorsa sinyaldir; tek kelime tesadüftür."""

    def _k(self, soru, baslik):
        return baslik_kapsamasi(soru, set(tokenize(baslik)))

    def test_basligin_tamamini_anan_soru(self):
        self.assertEqual(self._k("staj süreçleri nedir", "Staj Süreçleri"), 1.0)
        self.assertEqual(self._k("Önceki Staj Derslerinin Saydırılması",
                                 "Önceki Staj Derslerinin Saydırılması"), 1.0)

    def test_tek_kelime_yakalama_tesadufdur(self):
        """Ölçülmüş vaka: "yandal" belge adıyla eşleşip MADDE 7'yi düşürüyordu."""
        self.assertLess(self._k("Yandal başvurusu için GANO kaç olmalıdır",
                                "Programın Açılması ve Yandal Protokolleri"), 0.67)
        self.assertLess(self._k("Yandal başvurusu için GANO kaç olmalıdır",
                                "HACETTEPE ÜNİVERSİTESİ YANDAL PROGRAMI YÖNERGESİ"), 0.67)

    def test_bos_baslik_sifir(self):
        self.assertEqual(baslik_kapsamasi("herhangi", set()), 0.0)


class BelgeFiltresiKirpmadanOnce(unittest.TestCase):
    """Filtre, en iyi k seçilmeden ÖNCE uygulanmalı."""

    def setUp(self):
        # b belgesinin parçası "ales"i bir kez geçiriyor; a belgesinin
        # parçaları çok kez — korpus genelinde b hep sonda kalır.
        self.b = BM25(["a:0", "a:1", "a:2", "b:0"],
                      ["ales ales ales", "ales ales", "ales ales ales ales",
                       "ales puanı başka metin uzun uzun uzun"])

    def test_filtreli_aramada_secili_belge_kirpilmaz(self):
        self.assertEqual([c for c, _ in self.b.search("ales", 1, {"b"})], ["b:0"])

    def test_filtre_sonradan_uygulansaydi_bos_kalirdi(self):
        """Eski davranışın kanıtı: önce k=1, sonra süz -> hiçbir şey."""
        once = [c for c, _ in self.b.search("ales", 1) if c.startswith("b:")]
        self.assertEqual(once, [])

    def test_filtresiz_davranis_degismez(self):
        self.assertEqual(len(self.b.search("ales", 4)), 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
