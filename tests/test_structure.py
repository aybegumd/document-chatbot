"""Başlık ve sınır tespiti.

Bu katman chunk sınırlarını belirliyor; bozulursa aşağıdaki HER ŞEY bozulur
ama bunu ancak 8 dakikalık altın sette fark ederiz. Buradaki testlerin her
biri ölçülmüş bir yanlış tespitten doğdu.
"""

from __future__ import annotations

import unittest

from app.structure import (HEADING_MAX_CHARS, NUMBERED_MAX_CHARS, SIZE_RATIO,
                           _baslik_mi, _sinir_mi)

GOVDE = 11.0


def _s(metin: str, punto: float = 11.0, kalin: float = 0.0) -> dict:
    return {"text": metin, "size": punto, "bold_ratio": kalin}


class VetoKurallari(unittest.TestCase):
    """Veto her şeyden önce gelir: görsel sinyal ne kadar güçlü olursa olsun.

    Her vaka `punto=14.0, kalın=1.0` ile sınanıyor — yani görsel sinyal
    başlık diye bağırıyor. Veto yine de kesmeli.
    """

    def _veto(self, metin: str):
        return _baslik_mi(_s(metin, 14.0, 1.0), GOVDE)[0]

    def test_liste_isaretleri_baslik_degil(self):
        for m in ["a) bir liste maddesi", "(1) fıkra", "• madde",
                  "3) üçüncü", "- çizgili madde"]:
            with self.subTest(metin=m):
                self.assertFalse(self._veto(m))

    def test_tamamen_parantezli_satir_baslik_degil(self):
        """Mevzuat dipnotu kalın basılıyor ve başlık sanılıyordu."""
        self.assertFalse(self._veto("(Değişik:RG-2/5/2017-30054)"))

    def test_madde_satiri_baslik_degil_sinirdir(self):
        """MADDE zincire GİRMEZ; o bir bölme noktasıdır."""
        self.assertFalse(self._veto("MADDE 17 – Doktora programına"))
        self.assertTrue(_sinir_mi("MADDE 17 – Doktora programına"))

    def test_uzun_satir_kalin_olsa_da_baslik_degil(self):
        """Ölçüm: 9 belgedeki en uzun gerçek başlık 45 karakter."""
        self.assertFalse(self._veto("x" * (HEADING_MAX_CHARS + 1)))

    def test_tarih_numarali_baslik_sanilmaz(self):
        """"01.03.2024 tarihinde akdedilmiştir" numaralı kalıba uyuyordu."""
        self.assertFalse(_baslik_mi(
            _s("01.03.2024 tarihinde akdedilmiştir"), GOVDE)[0])


class MetinKaliplari(unittest.TestCase):
    """1. kural — en güvenilir sinyal, görselden önce gelir."""

    def test_markdown_seviyesi(self):
        self.assertEqual(_baslik_mi(_s("# Başlık"), GOVDE), (True, 1, "markdown"))
        self.assertEqual(_baslik_mi(_s("### Alt"), GOVDE)[1], 3)

    def test_yapisal_isaret_dilden_bagimsiz(self):
        """"<Büyük harfle kelime> <sayı> <ayraç>" — Türkçeye özel değil."""
        for m in ["BÖLÜM I", "Bölüm II -", "Article 5:", "Chapter 3."]:
            with self.subTest(metin=m):
                self.assertTrue(_baslik_mi(_s(m), GOVDE)[0])

    def test_numarali_seviye_parca_sayisi_arti_iki(self):
        """+2 NEDEN: en üstte belgenin kendi başlığı ya da BÖLÜM durur.

        "1." doğrudan L1 olsaydı üstündeki "BÖLÜM 1"i zincirden düşürürdü
        (ölçülmüş vaka: rag_mimarisi.pdf).
        """
        self.assertEqual(_baslik_mi(_s("5. Uygulama"), GOVDE)[1], 2)
        self.assertEqual(_baslik_mi(_s("3.2 Alt Bölüm"), GOVDE)[1], 3)

    def test_numarali_baslik_kisa_olmali(self):
        uzun = "5. " + "kelime " * 20
        self.assertGreater(len(uzun), NUMBERED_MAX_CHARS)
        self.assertFalse(_baslik_mi(_s(uzun), GOVDE)[0])


class GorselSinyal(unittest.TestCase):
    """2. kural — destekleyici. Punto ORANI kullanılır, mutlak fark değil."""

    def test_kucuk_punto_farki_baslik_yapmaz(self):
        """Mutlak eşikle bir revizyon tablosunun 35 hücresi başlık sanılmıştı.

        12.0 / 11.04 = 1.087 — gerçek başlıklar 1.17x ve üzeri.
        """
        self.assertFalse(_baslik_mi(_s("Revizyon", 12.0), 11.04)[0])

    def test_belirgin_buyuk_punto_baslik_yapar(self):
        var, seviye, sinyal = _baslik_mi(_s("Genel Esaslar", 13.0), GOVDE)
        self.assertTrue(var)
        self.assertEqual(sinyal, "punto")
        self.assertGreater(13.0 / GOVDE, SIZE_RATIO)

    def test_tamami_buyuk_harf_ust_seviye(self):
        self.assertEqual(_baslik_mi(_s("İÇ DENETİM PROSEDÜRÜ", 11.0, 1.0),
                                    GOVDE)[1], 1)

    def test_sozcuk_icermeyen_satir_baslik_degil(self):
        """Sayfa numarası, tarih hücresi gibi satırlar."""
        self.assertFalse(_baslik_mi(_s("2 / 24", 14.0, 1.0), GOVDE)[0])

    def test_duz_govde_baslik_degil(self):
        self.assertFalse(_baslik_mi(_s("Bu bir gövde cümlesidir."), GOVDE)[0])


class SinirTespiti(unittest.TestCase):
    def test_yapisal_birim_sinirdir(self):
        for m in ["MADDE 3 – (1) Bu Yönetmelikte geçen;", "§ 5 Foo",
                  "Bölüm II -"]:
            with self.subTest(metin=m):
                self.assertTrue(_sinir_mi(m))

    def test_liste_ve_duz_metin_sinir_degil(self):
        for m in ["a) bir şey", "düz bir cümle", ""]:
            with self.subTest(metin=m):
                self.assertFalse(_sinir_mi(m))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class KalinOranVeParcaVeto(unittest.TestCase):
    def test_kapanan_parantez_fazlaysa_baslik_degil(self):
        """"(EK.2 İç Denetim" + "Raporu)" — ikinci satır devam parçası."""
        self.assertFalse(_baslik_mi(_s("Raporu)", 12.0, 1.0), GOVDE)[0])

    def test_dengeli_parantezli_kisa_baslik_gecer(self):
        self.assertTrue(_baslik_mi(_s("Tanımlar (Genel)", 12.0, 1.0), GOVDE)[0])

    def test_kisa_kalin_baslik_gecer(self):
        """"Kapsam" boşluk sayıldığında 6/7=0.86 oluyor ve eleniyordu."""
        self.assertTrue(_baslik_mi(_s("Kapsam", 12.0, 1.0), GOVDE)[0])
