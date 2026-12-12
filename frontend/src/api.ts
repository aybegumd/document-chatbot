/**
 * Arka uç istemcisi.
 *
 * Tüm istekler `/api` altına gider; geliştirme sırasında Vite bunu
 * localhost:8000'e vekil eder (bkz. vite.config.ts), yani tarayıcı
 * açısından her şey aynı kökendedir.
 */

import type { Asama, Belge, CevapSonucu, Is, Kaynak, Saglik, BelgeAnahati } from "./tipler";

async function al<T>(yol: string, ayar?: RequestInit): Promise<T> {
  const y = await fetch(`/api${yol}`, ayar);
  if (!y.ok) {
    // FastAPI hataları {"detail": "..."} biçiminde döner; kullanıcıya
    // ham durum kodu yerine gerçek sebebi göstermek istiyoruz.
    let mesaj = `Sunucu hatası (${y.status})`;
    try {
      const g = await y.json();
      if (typeof g?.detail === "string") mesaj = g.detail;
    } catch {
      /* gövde JSON değilse durum kodu yeterli */
    }
    throw new Error(mesaj);
  }
  return y.status === 204 ? (undefined as T) : ((await y.json()) as T);
}

export const saglik = () => al<Saglik>("/saglik");
export const belgeler = () => al<Belge[]>("/belgeler");
export const isDurumu = (isId: string) => al<Is>(`/isler/${isId}`);
export const belgeAnahati = (id: number) =>
  al<BelgeAnahati>(`/belgeler/${id}/anahat`);
export const belgeSil = (id: number) =>
  al<void>(`/belgeler/${id}`, { method: "DELETE" });

export async function belgeYukle(dosya: File): Promise<Is> {
  const govde = new FormData();
  govde.append("dosya", dosya);
  return al<Is>("/belgeler", { method: "POST", body: govde });
}

// --------------------------------------------------------------- akış (SSE)

export type AkisOlaylari = {
  asama: (a: Asama) => void;
  kaynak: (k: Kaynak) => void;
  metin: (ek: string) => void;
  iptal: (sebep: string) => void;
  bitti: (s: CevapSonucu) => void;
  hata: (e: Error) => void;
};

/**
 * Soruyu sorar ve olayları geldikçe iletir.
 *
 * Tarayıcının yerleşik EventSource'u yalnızca GET yapabildiği için (soru
 * uzun olabilir, belge listesi de var) akışı fetch + ReadableStream ile
 * kendimiz okuyoruz. SSE biçimi basittir: `event:` ve `data:` satırları,
 * blokları ayıran boş satır.
 *
 * Dönen fonksiyon akışı iptal eder (kullanıcı vazgeçerse).
 */
export function soruSor(
  soru: string,
  belgeIdleri: number[] | null,
  olaylar: Partial<AkisOlaylari>,
  /** Önceki SORULAR — takip sorularındaki "bunun", "peki" gibi işaret
   *  sözcüklerini çözmek için. Sunucu durum tutmaz; geçmişi biz yollarız. */
  gecmis?: string[],
): () => void {
  const durdurucu = new AbortController();

  (async () => {
    const y = await fetch("/api/sor/akis", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ soru, belge_idleri: belgeIdleri, gecmis }),
      signal: durdurucu.signal,
    });
    if (!y.ok || !y.body) throw new Error(`Sunucu hatası (${y.status})`);

    const okuyucu = y.body.getReader();
    const cozucu = new TextDecoder();
    let tampon = "";
    let tur = "";
    const veri: string[] = [];

    const blokBitti = () => {
      if (tur) {
        // data: satırları çok parçalı olabilir; SSE onları \n ile birleştirir
        const g = veri.length ? JSON.parse(veri.join("\n")) : {};
        if (tur === "asama") olaylar.asama?.(g);
        else if (tur === "kaynak") olaylar.kaynak?.(g);
        else if (tur === "metin") olaylar.metin?.(g.ek ?? "");
        else if (tur === "iptal") olaylar.iptal?.(g.sebep ?? "");
        else if (tur === "bitti") olaylar.bitti?.(g);
      }
      tur = "";
      veri.length = 0;
    };

    for (;;) {
      const { done, value } = await okuyucu.read();
      if (done) break;
      tampon += cozucu.decode(value, { stream: true });

      // Son satır yarım kalmış olabilir; onu tamponda bırakıyoruz.
      const satirlar = tampon.split("\n");
      tampon = satirlar.pop() ?? "";
      for (const ham of satirlar) {
        const satir = ham.replace(/\r$/, "");
        if (satir === "") blokBitti();
        else if (satir.startsWith("event:")) tur = satir.slice(6).trim();
        else if (satir.startsWith("data:")) veri.push(satir.slice(5).trimStart());
        // ':' ile başlayanlar yorum satırı (bağlantıyı canlı tutar) — yok say
      }
    }
    blokBitti();
  })().catch((e) => {
    // İptal kullanıcının kendi kararıdır, hata değildir.
    if (e?.name !== "AbortError") olaylar.hata?.(e instanceof Error ? e : new Error(String(e)));
  });

  return () => durdurucu.abort();
}
