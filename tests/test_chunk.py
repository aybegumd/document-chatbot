"""Chunk katmanının değişmez kuralları.

Altın set LLM'in davranışını ölçer; buradaki testler ondan ÖNCEKİ katmanı
korur. Bu oturumda yaşanan hataların hepsi belirlenimci koddaydı ve
sessizce bozuluyordu — cevap yine geliyordu, sadece yanlış geliyordu.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from app.chunk import chunk_file, dogrula

FIXTURES = Path(__file__).parent / "fixtures"
_MADDE = re.compile(r"^\s*(MADDE|Madde)\s+\d+", re.MULTILINE)


def _belgeler() -> list[Path]:
    return sorted(p for p in FIXTURES.iterdir()
                  if p.suffix.lower() in (".md", ".txt", ".pdf"))


class OffsetDegismezi(unittest.TestCase):
    """full_text[char_start:char_end] == chunk["text"]

    Projenin tek mutlak kuralı. Bozulursa alıntı doğrulaması çöker ve
    sistem doğru cevabı reddetmeye başlar.
    """

    def test_her_fixture_icin_gecerli(self):
        for yol in _belgeler():
            with self.subTest(belge=yol.name):
                belge, chunks, _ = chunk_file(yol)
                self.assertEqual(dogrula(belge, chunks), [])


class BirimButunlugu(unittest.TestCase):
    """Bir chunk'ta iki ayrı yapısal birim bulunamaz.

    Bulunursa chunk'ın başlığı ikincisi için yanlış olur ve getirme
    yanlış maddeyi doğru etiketle döndürür.
    """

    def test_tek_chunkta_iki_madde_olmaz(self):
        for yol in _belgeler():
            belge, chunks, _ = chunk_file(yol)
            for c in chunks:
                if c["kind"] != "body":
                    continue
                bulunan = _MADDE.findall(c["text"])
                with self.subTest(belge=yol.name, chunk=c["chunk_index"]):
                    self.assertLessEqual(
                        len(bulunan), 1,
                        f"{len(bulunan)} madde tek chunk'ta: "
                        f"{c['text'][:80]!r}")

    def test_madde_iceren_chunk_birim_tasir(self):
        """Madde başlığı taşıyan chunk'ın `unit` alanı boş kalamaz."""
        for yol in _belgeler():
            belge, chunks, _ = chunk_file(yol)
            for c in chunks:
                if c["kind"] != "body" or not _MADDE.search(c["text"]):
                    continue
                with self.subTest(belge=yol.name, chunk=c["chunk_index"]):
                    self.assertTrue(
                        c.get("unit"),
                        f"madde var ama unit boş: {c['text'][:80]!r}")


class BirimDevralma(unittest.TestCase):
    """Bölünmüş bir birimin devamı birim adını taşımalı (ROADMAP §8k)."""

    def test_devam_parcasi_birimi_devralir(self):
        belge, chunks, _ = chunk_file(FIXTURES / "test_kisa_maddeler.md")
        govde = [c for c in chunks if c["kind"] == "body"]
        birimsiz = [c for c in govde
                    if not c.get("unit") and not _MADDE.search(c["text"])]
        # Birim açılmadan önceki giriş metni birimsiz kalabilir; birim
        # açıldıktan SONRA gelen devam parçaları kalamaz.
        acildi = False
        for c in govde:
            if c.get("unit"):
                acildi = True
            elif acildi:
                self.fail(f"birim açıldıktan sonra birimsiz parça: "
                          f"#{c['chunk_index']} {c['text'][:60]!r}")
        self.assertIsNotNone(birimsiz)


if __name__ == "__main__":
    unittest.main(verbosity=2)
