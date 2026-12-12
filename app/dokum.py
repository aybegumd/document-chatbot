"""Her aşama çıktısını JSON olarak diske bırakır.

Cevap kötü çıktığında hangi adımın bozduğunu tahmin etmeyiz, bakarız.
Dosyalar teşhis sırasına göre numaralıdır:

    01_parse · 02_temizlik · 03_chunk · 04_embed · 05_index
    sorgu-<zaman>/sorgu.json  (bir sorunun boru hattındaki tüm yolculuğu)
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from app import config


def _slug(ad: str) -> str:
    """Dosya adını klasör adına çevirir: 8.5.22756.pdf -> 8-5-22756-pdf"""
    return re.sub(r"[^a-zA-Z0-9]+", "-", ad).strip("-").lower()[:60]


def klasor(dosya_adi: str) -> Path:
    yol = config.DOKUM_DIR / _slug(dosya_adi)
    yol.mkdir(parents=True, exist_ok=True)
    return yol


def yaz(dosya_adi: str, asama: str, veri: Any) -> Path | None:
    """Bir aşamanın çıktısını yazar. `asama` örn. '01_parse'.

    DOKUM_ENABLED kapalıysa hiçbir şey yazılmaz ve None döner — döküm bir
    teşhis aracı, boru hattının çalışması ona bağlı olmamalı.
    """
    if not config.DOKUM_ENABLED:
        return None
    yol = klasor(dosya_adi) / f"{asama}.json"
    yol.write_text(
        json.dumps(veri, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if dosya_adi.startswith("sorgu-"):
        _sorgu_buda(config.DOKUM_SORGU_LIMIT)
    return yol


def _sorgu_buda(sinir: int) -> None:
    """En yeni `sinir` sorgu dökümünü tutar, eskilerini siler.

    Ada göre sıralamak zamana göre sıralamaktır: klasör adı "sorgu-<unix>".
    Boru hattı dökümlerine (01_parse, 03_chunk...) dokunmaz — onlar belge
    başına birer tanedir ve her indekslemede yeniden yazılır.
    """
    if sinir <= 0:
        return
    kl = sorted(config.DOKUM_DIR.glob("sorgu-*"), reverse=True)
    for eski in kl[sinir:]:
        shutil.rmtree(eski, ignore_errors=True)
