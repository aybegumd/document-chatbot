"""Kalite ölçütünün kendisini test eder.

Ölçüt yanlış sayarsa yanlış yeri düzeltiriz. Bu oturumda bir kez oldu:
`hit@k` çok kaynaklı soruyu göremiyordu ve ona dayanarak bağlamı daralttık
(ROADMAP §8m). Ölçüt de test edilmeli.
"""

from __future__ import annotations

import unittest

from app.kalite import ayri_birimler


class AyriBirimSayimi(unittest.TestCase):
    def test_alt_bentler_ayri_birim_degil(self):
        """5.5 ile 5.5.1 aynı birimdir; ikincisi birincinin altındadır."""
        satirlar = ["5.5. İç Denetim Standartları",
                    "5.5.1. Devamlılık: ...",
                    "5.5.2. Bağımsızlık: ..."]
        self.assertEqual(len(ayri_birimler(satirlar)), 1)

    def test_kardes_bolumler_ayri_birimdir(self):
        satirlar = ["5.5. İç Denetim Standartları", "5.6. Kayıtlara Erişim"]
        self.assertEqual(len(ayri_birimler(satirlar)), 2)

    def test_madde_numaralari_ayri_birimdir(self):
        satirlar = ["MADDE 1 – Amaç", "MADDE 2 – Kapsam"]
        self.assertEqual(len(ayri_birimler(satirlar)), 2)

    def test_ayni_madde_tekrari_tek_sayilir(self):
        satirlar = ["MADDE 7 – Bir", "MADDE 7 – devam"]
        self.assertEqual(len(ayri_birimler(satirlar)), 1)

    def test_birimsiz_satirlar_sayilmaz(self):
        satirlar = ["düz bir cümle", "a) bir liste maddesi", ""]
        self.assertEqual(ayri_birimler(satirlar), [])

    def test_derin_ic_ice(self):
        satirlar = ["5. UYGULAMA", "5.2. Alt", "5.2.1. Daha alt"]
        self.assertEqual(len(ayri_birimler(satirlar)), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
