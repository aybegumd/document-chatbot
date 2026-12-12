"""Altın set ölçütlerinin kendisi.

Ölçüt hatası sistem hatasından pahalı: doğru cevabı başarısız gösterir ve
saatler yanlış yerde aranır. Bu oturumda iki kez oldu (ALES 55/60, "onay
form" boşluğu). Buradaki testler ölçütlerin kendi tutarlılığını sınar.
"""

from __future__ import annotations

import unittest

from app.eval import GOLDEN, katman


class OlcutTutarliligi(unittest.TestCase):
    def test_yasakli_dizgi_beklenenle_celismez(self):
        """Bir dizgi hem aranıp hem yasaklanamaz."""
        for g in GOLDEN:
            yasak = [t.lower() for t in g.get("cevapta_olmamali", [])]
            for t in g.get("cevapta", []):
                with self.subTest(soru=g["soru"], dizgi=t):
                    self.assertNotIn(t.lower(), yasak)

    def test_yasakli_dizgi_beklenen_kanitin_icinde_gecmez(self):
        """Yasaklı dizgi, o sorunun DOĞRU kanıtında geçiyorsa ölçüt hatalıdır.

        Geçiyorsa cevabı doğru veren sistem taşma ile suçlanır.
        """
        for g in GOLDEN:
            kanit = g["beklenen"].lower()
            for t in g.get("cevapta_olmamali", []):
                with self.subTest(soru=g["soru"], dizgi=t):
                    self.assertNotIn(t.lower(), kanit)

    def test_her_soruda_beklenen_ve_kategori_var(self):
        for g in GOLDEN:
            with self.subTest(soru=g["soru"]):
                self.assertTrue(g.get("beklenen"))
                self.assertTrue(g.get("kategori"))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class KatmanAtamasi(unittest.TestCase):
    """Başarısızlık doğru katmana bağlanmalı; yanlış bağlanırsa yanlış yer onarılır."""

    G = {"beklenen": "en az 2.75", "birim": "MADDE 7"}
    DOGRU_PARCA = {"birim": "MADDE 7", "metin": "ortalamasının en az 2.75 olması"}
    YANLIS_BIRIM = {"birim": "MADDE 10", "metin": "en az 2.75 değil 2.25"}

    def test_basarili_cevabin_katmani_yok(self):
        self.assertEqual(katman(self.G, [self.DOGRU_PARCA], True, []), "")

    def test_kanit_baglamda_yoksa_getirme(self):
        self.assertEqual(katman(self.G, [], False, []), "getirme")

    def test_dizgi_yanlis_birimdeyse_yine_getirme(self):
        """Doğru dizgi yanlış maddede — kanıt gelmemiş sayılır."""
        self.assertEqual(katman(self.G, [self.YANLIS_BIRIM], False, []), "getirme")

    def test_kanit_var_cevap_yanlissa_uretim(self):
        self.assertEqual(katman(self.G, [self.DOGRU_PARCA], False, []), "üretim")

    def test_dogru_ama_fazlaysa_disiplin(self):
        self.assertEqual(katman(self.G, [self.DOGRU_PARCA], True, ["x"]), "disiplin")

    def test_kanit_yokken_fazla_bilgi_getirme_sayilir(self):
        """Kanıt gelmediyse önce getirme onarılmalı."""
        self.assertEqual(katman(self.G, [], True, ["x"]), "getirme")


class DogrulamaKatmani(unittest.TestCase):
    G = {"beklenen": "en erken 3 üncü", "birim": "MADDE 7"}
    P = [{"birim": "MADDE 7", "metin": "en erken 3 üncü ve en geç 6 ncı"}]

    def test_alinti_reddedildiyse_dogrulama(self):
        self.assertEqual(katman(self.G, self.P, False, [], "dogrulama"), "doğrulama")

    def test_model_kendisi_cekimserse_uretim(self):
        self.assertEqual(katman(self.G, self.P, False, [], "model"), "üretim")

    def test_kanit_yoksa_getirme_once_gelir(self):
        self.assertEqual(katman(self.G, [], False, [], "dogrulama"), "getirme")


class CekimserSebebi(unittest.TestCase):
    def test_model_yetersiz_dediyse_model(self):
        from app.answer import cekimser_sebebi
        self.assertEqual(cekimser_sebebi(False, ["x"]), "model")
        self.assertEqual(cekimser_sebebi(False, []), "model")

    def test_yeterli_ama_alinti_yoksa_dogrulama(self):
        from app.answer import cekimser_sebebi
        self.assertEqual(cekimser_sebebi(True, []), "dogrulama")

    def test_yeterli_ve_alinti_varsa_cekimser_degil(self):
        from app.answer import cekimser_sebebi
        self.assertEqual(cekimser_sebebi(True, ["x"]), "")
