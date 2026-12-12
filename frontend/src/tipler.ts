/**
 * Arka uçtaki Pydantic modellerinin birebir karşılığı.
 * (backend/app/api/models.py — alan adları kasıtlı olarak aynı)
 */

export type Belge = {
  id: number;
  dosya_adi: string;
  baslik: string;
  sayfa_sayisi: number;
  parca_sayisi: number;
  boyut: number;
  durum: "pending" | "chunked" | "ready" | "error" | string;
};

export type Anahat = {
  birim: string;
  baslik: string;
  sayfa: number;
  tur: string;
};

export type BelgeAnahati = {
  maddeler: Anahat[];
  ornek_sorular: string[];
};

export type Is = {
  is_id: string;
  dosya_adi: string;
  durum: "isleniyor" | "hazir" | "hata";
  belge_id: number | null;
  yeni: boolean | null;
  hata: string | null;
  /** Belge işlendi ama dikkat edilmesi gereken bir durum var
   *  (taranmış sayfa, yapı bulunamadı). Hata DEĞİL. */
  uyari?: string | null;
};

export type Kaynak = {
  etiket: string;
  dosya_adi: string;
  konum: string;
  baslik: string;
  alinti: string | null;
};

export type Dogrulama = {
  groundedness: number;
  destek: number;
  kapsama: number;
  zayif_kaynakli_sayilar: string[];
};

export type CevapSonucu = {
  soru: string;
  cevap: string;
  cekimser: boolean;
  cekimserlik_sebebi: string | null;
  kaynaklar: Kaynak[];
  ek_kanit: string | null;
  ek_kanit_kaynagi: string | null;
  dogrulama: Dogrulama | null;
  guven: number;
  sure_ms: number;
};

export type Saglik = {
  durum: string;
  model: string;
  embedding_modeli: string;
  belge_sayisi: number;
  parca_sayisi: number;
  ollama: boolean;
  desteklenen_uzantilar: string[];
};

/** Akıştaki aşama bilgisi — bekleme ekranını besler. */
export type Asama = {
  ad: "arama" | "okuma" | "dogrulama" | string;
  guven?: number;
  parcalar?: { konum: string; baslik: string }[];
  alinti?: number;
  dogrulanan?: number;
};

/** Sohbet geçmişindeki tek bir baloncuk. */
export type Mesaj =
  | { rol: "sen"; metin: string }
  | {
      rol: "asistan";
      metin: string;
      kaynaklar: Kaynak[];
      cekimser: boolean;
      sebep: string | null;
      sure_ms: number | null;
      /** akiyor: hâlâ üretiliyor · bitti: nihai · hata: bağlantı/sunucu hatası */
      durum: "akiyor" | "bitti" | "hata";
      asama: Asama | null;
    };
