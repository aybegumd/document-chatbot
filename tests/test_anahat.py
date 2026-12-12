"""Belge anahatından türetilen örnek sorular.

Soru önerisi kullanıcının ilk teması: kötü öneri, sistemin belgeyi anlamadığı
izlenimi verir. Elenen kalıpların hepsi gerçek belgelerden geldi.
"""

from __future__ import annotations

import unittest

from app.api import Anahat, _ornek_sorular


def _b(baslik: str, tur: str = "body") -> Anahat:
    return Anahat(birim="MADDE 1", baslik=baslik, sayfa=1, tur=tur)


class OrnekSorular(unittest.TestCase):
    def test_anlamli_baslik_soruya_cevrilir(self):
        self.assertEqual(_ornek_sorular([_b("Başvuru ve Kabul Koşulları")]),
                         ["Başvuru ve Kabul Koşulları nedir?"])

    def test_her_belgede_bulunan_genel_basliklar_elenir(self):
        for b in ("Amaç", "Kapsam", "Dayanak", "Tanımlar", "Yürürlük"):
            with self.subTest(baslik=b):
                self.assertEqual(_ornek_sorular([_b(b)]), [])

    def test_belge_adi_elenir(self):
        """Tamamı büyük harf olan başlık belgenin kendi adıdır."""
        self.assertEqual(
            _ornek_sorular([_b("TED ÜNİVERSİTESİ ÇİFT ANADAL PROGRAMI YÖNERGESİ")]), [])

    def test_bolum_basligi_elenir(self):
        self.assertEqual(_ornek_sorular([_b("İkinci Bölüm Eğitim Esasları")]), [])

    def test_numarali_baslik_elenir(self):
        """"UYGULAMA ESASLARI 5.1. …" soru cümlesi olarak okunmuyor."""
        self.assertEqual(_ornek_sorular([_b("Uygulama Esasları 5.1. Görevler")]), [])

    def test_govde_devami_elenir(self):
        self.assertEqual(_ornek_sorular([_b("aşağıda yer almaktadır:")]), [])

    def test_kunye_icerik_sayilmaz(self):
        self.assertEqual(_ornek_sorular([_b("Belge Künyesi", tur="kunye")]), [])

    def test_ayni_baslik_iki_kez_onerilmez(self):
        """Bölünmüş maddeler aynı başlığı paylaşabiliyor."""
        self.assertEqual(_ornek_sorular([_b("Staj Programları"), _b("Staj Programları")]),
                         ["Staj Programları nedir?"])

    def test_en_fazla_uc_oneri(self):
        m = [_b(f"Konu Başlığı {i}") for i in "ABCDE"]
        self.assertEqual(len(_ornek_sorular(m)), 3)
