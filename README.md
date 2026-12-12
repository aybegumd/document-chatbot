# Belge Chatbotu

Şirket belgelerini yükleyip içinde doğal dille arama yapabilen, cevabı
**kaynağıyla birlikte** veren chatbot. Tamamen yerel çalışır — hiçbir belge
makineden çıkmaz.

Temel ilke: sistem uydurmaz. Bilmiyorsa "bulamadım" der, bildiğinde de
**nereden bildiğini gösterir.**

![Arayüz: çok durumlu bir soruya sayfa ve madde atıflı cevap](docs/ekran.png)

Yukarıdaki cevap tek bir eşik değil, fakülte ve bölüme göre **dört ayrı
durum** içeriyor; her biri geldiği sayfaya ve maddeye bağlı. Soldaki listede
bir belge adı karartılmıştır — o belge kamuya açık değil.

> **In English** — A fully local RAG chatbot for institutional documents
> (Turkish regulations, procedures, contracts). Hybrid retrieval combines dense
> embeddings with two BM25 indexes (body and headings) fused by RRF; chunking is
> structure-aware, splitting on the document's own units (articles) rather than
> fixed sizes. Answers are verified **deterministically — no LLM judge**: every
> quote must match the source verbatim and every number must appear in the
> evidence. The system abstains when the sources do not answer the question.
>
> Measured on a 24-question golden set: **20/24 correct answers · 23/24
> retrieval hit@5 · 5/5 abstention on out-of-scope questions · 127 unit tests.**
> Every accepted *and rejected* design decision is recorded with its measurement
> in [ROADMAP.md](ROADMAP.md).
>
> Stack: Python · PyMuPDF · ChromaDB · Ollama (bge-m3 + qwen3:4b-instruct) ·
> FastAPI + SSE · React + Vite. Runs entirely offline on an 8 GB laptop.

```
