"""Başlık/altbilgi temizliği.

Bu katmanın riski silmemek değil, YANLIŞ silmek: atılan bir satır bir daha
geri gelmez ve eksikliği sessizdir. Kurallar bu yüzden temkinli ve buradaki
testler o temkinin bozulmadığını kontrol eder.
"""

from __future__ import annotations

import unittest

from app.clean import (MAX_PAGE_REMOVAL, MIN_PAGES, SUSPICIOUS_LENGTH, _imza,
                       clean, dogrula, supheli_silmeler)

# Gövde satırları SAYFA NUMARASI İÇERMEMELİ: `_imza` rakamları '#' yaptığı
# için "gövde 1" ile "gövde 2" aynı imzaya düşer ve gövde de tekrar sayılır.
GOVDE = ["amaç ve kapsam belirlenir", "dayanak maddeleri sıralanır",
         "tanımlar bölümü yer alır", "yürürlük hükmü bulunur",
         "ekler listesi verilir", "geçici madde eklenir"]


def _belge(sayfalar: list[list[str]]) -> dict:
    lines, metin, offset, no = [], [], 0, 0
    for sayfa_no, satirlar in enumerate(sayfalar, start=1):
        for t in satirlar:
            lines.append({"line_no": no, "page_no": sayfa_no, "text": t,
                          "char_start": offset, "char_end": offset + len(t),
                          "size": 11.0, "bold_ratio": 0.0, "bbox": [0, 0, 0, 0]})
            metin.append(t)
            offset += len(t) + 1
            no += 1
    return {"lines": lines, "page_count": len(sayfalar), "pages": len(sayfalar),
            "format": "pdf", "text": "\n".join(metin), "filename": "t.pdf"}


class Imza(unittest.TestCase):
    def test_rakamlar_yok_sayilir(self):
        """Sayfa numarası değişse de aynı altbilgi aynı imzaya düşmeli."""
        self.assertEqual(_imza("Sayfa 3 / 24"), _imza("Sayfa 7 / 24"))

    def test_farkli_metin_farkli_imza(self):
        self.assertNotEqual(_imza("Amaç"), _imza("Kapsam"))


class KenarTemizligi(unittest.TestCase):
    def test_ust_ve_alt_kenar_silinir(self):
        s = [["KURUM YÖNERGESİ", GOVDE[2 * (p - 1)], GOVDE[2 * (p - 1) + 1],
              f"Sayfa {p}/3"] for p in range(1, 4)]
        r = clean(_belge(s))
        self.assertEqual(len(r["removed"]), 6)          # 3 sayfa x (header+footer)
        self.assertNotIn("KURUM YÖNERGESİ", r["text"])
        sebepler = {x["sebep"].split()[0] for x in r["removed"]}
        self.assertEqual(sebepler, {"üst", "alt"})

    def test_offset_degismezi_korunur(self):
        """Temizlik metni YENİDEN kuruyor; offsetler ona göre olmalı."""
        s = [["KURUM YÖNERGESİ", GOVDE[2 * (p - 1)], GOVDE[2 * (p - 1) + 1],
              f"Sayfa {p}/3"] for p in range(1, 4)]
        self.assertEqual(dogrula(clean(_belge(s))), [])


class TemkinKurallari(unittest.TestCase):
    """Üç fren: sayfa sayısı, kenar dizisi şartı, sayfa oranı."""

    def test_az_sayfada_hic_temizlik_yapilmaz(self):
        """2 sayfada "ikisinde de geçiyor" tesadüf olabilir, kanıt değil."""
        s = [["KURUM YÖNERGESİ", GOVDE[p - 1], f"Sayfa {p}/2"]
             for p in range(1, MIN_PAGES)]
        self.assertEqual(clean(_belge(s))["removed"], [])

    def test_ortadaki_tekrar_silinmez(self):
        """Yalnız kenardan KESİNTİSİZ giden tekrar dizisi silinir.

        Ortada tekrar eden bir satır gerçek içerik olabilir.
        """
        s = [[GOVDE[2 * (p - 1)], "TEKRAR EDEN ORTA SATIR",
              GOVDE[2 * (p - 1) + 1], f"Sayfa {p}/3"] for p in range(1, 4)]
        r = clean(_belge(s))
        self.assertIn("TEKRAR EDEN ORTA SATIR", r["text"])
        self.assertTrue(all("alt" in x["sebep"] for x in r["removed"]))

    def test_sayfanin_yarisindan_fazlasi_silinecekse_dokunulmaz(self):
        """"Yarıdan fazlasını siliyorum" bir hata işaretidir, sonuç değil."""
        s = [["A", "B", "C", f"özgün satır {'x' * p}"] for p in range(1, 4)]
        r = clean(_belge(s))
        self.assertEqual(r["removed"], [])
        self.assertLess(MAX_PAGE_REMOVAL, 0.75)


class SupheliSilmeler(unittest.TestCase):
    def test_uzun_satir_silinirse_isaretlenir(self):
        """Uzun bir satır altbilgi değil, gövde olabilir — insan baksın."""
        uzun = ("Bu cok uzun bir ust bilgi satiri olup seksen karakteri "
                "rahatlikla asmaktadir efendim")
        self.assertGreater(len(uzun), SUSPICIOUS_LENGTH)
        r = clean(_belge([[uzun, GOVDE[p - 1]] for p in range(1, 4)]))
        self.assertEqual(len(r["removed"]), 3)
        self.assertEqual(len(supheli_silmeler(r)), 3)

    def test_kisa_silmeler_supheli_degil(self):
        s = [["KURUM YÖNERGESİ", GOVDE[2 * (p - 1)], GOVDE[2 * (p - 1) + 1],
              f"Sayfa {p}/3"] for p in range(1, 4)]
        self.assertEqual(supheli_silmeler(clean(_belge(s))), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
