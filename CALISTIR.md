# Uygulamayı çalıştırma — kısa not

Ollama uygulaması açık olmalı (menü çubuğunda lama simgesi).

## 1. Arka uç — 1. terminal

    cd ~/Desktop/chatbot && .venv/bin/python -m app.api

## 2. Arayüz — 2. terminal

    cd ~/Desktop/chatbot/frontend && npm run dev

## 3. Tarayıcı

    http://localhost:5173

İlk soru ~1-2 dk sürer (model belleğe yükleniyor), sonrakiler hızlanır.

---

## Durdurmak

Her iki terminalde `Ctrl+C`.

## Kod değiştiyse

Arka ucu MUTLAKA yeniden başlat (`Ctrl+C`, sonra 1. adım). Otomatik yenileme
kasıtlı olarak kapalı; yeniden başlatmazsan sunucu eski kodu çalıştırır.
Arayüzde de `Cmd+Shift+R`.

## Sorun giderme

Arka uç ayakta mı:

    curl http://127.0.0.1:8000/api/saglik

"address already in use" hatası (eski sunucu açık kalmış):

    lsof -ti :8000 | xargs kill

Sonra 1. adımı tekrar çalıştır.

## Ölçüm ve testler

    .venv/bin/python -m unittest discover -s tests -t .
    .venv/bin/python -m app.eval
    .venv/bin/python -m app.eval --cevap

`--cevap` ~30 dk sürer; çalışırken arka ucu kapalı tut.
