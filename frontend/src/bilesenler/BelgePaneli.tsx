import { useRef, useState } from "react";
import * as api from "../api";
import type { Belge, BelgeAnahati } from "../tipler";

/** Bayt -> okunabilir boyut. 0 ise (henüz kayıt yok) boş döner. */
function boyutYaz(bayt: number): string {
  if (!bayt) return "";
  if (bayt < 1024) return `${bayt} B`;
  if (bayt < 1024 * 1024) return `${Math.round(bayt / 1024)} KB`;
  return `${(bayt / 1024 / 1024).toFixed(1)} MB`;
}

const DURUM_ADI: Record<string, string> = {
  pending: "Ayrıştırılıyor",
  chunked: "İndeksleniyor",
  error: "Başarısız",
};

type Props = {
  belgeler: Belge[];
  yuklenenler: { ad: string; hata: string | null }[];
  secili: Set<number>;
  uzantilar: string[];
  onSec: (id: number) => void;
  onTumunuSec: (hepsi: boolean) => void;
  onYukle: (dosyalar: File[]) => void;
  onSil: (b: Belge) => void;
  onSor: (soru: string) => void;
};

export function BelgePaneli(p: Props) {
  const [uzerinde, setUzerinde] = useState(false);
  // Açık belgenin anahattı. Kullanıcı belgede ne olduğunu bilmeden ne
  // soracağını da bilmiyor; başlık listesi ve örnek sorular bunu çözüyor.
  const [acik, setAcik] = useState<number | null>(null);
  const [anahat, setAnahat] = useState<Record<number, BelgeAnahati>>({});
  const girdi = useRef<HTMLInputElement>(null);

  async function anahatAc(b: Belge) {
    if (acik === b.id) return setAcik(null);
    setAcik(b.id);
    if (anahat[b.id]) return;                     // bir kez çekilir
    try {
      const a = await api.belgeAnahati(b.id);
      setAnahat((x) => ({ ...x, [b.id]: a }));
    } catch {
      /* anahat bir kolaylık; alınamazsa panel sessizce eski hâlinde kalır */
    }
  }

  const hazirlar = p.belgeler.filter((b) => b.durum === "ready");
  const hepsiSecili = hazirlar.length > 0 && hazirlar.every((b) => p.secili.has(b.id));

  function birak(e: React.DragEvent) {
    e.preventDefault();
    setUzerinde(false);
    const dosyalar = Array.from(e.dataTransfer.files);
    if (dosyalar.length) p.onYukle(dosyalar);
  }

  return (
    <aside className="panel">
      <div
        className={`birak-alani${uzerinde ? " uzerinde" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setUzerinde(true);
        }}
        onDragLeave={() => setUzerinde(false)}
        onDrop={birak}
      >
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6">
          <path d="M4 15a4 4 0 0 1 .9-7.9 5.5 5.5 0 0 1 10.6-1.4A4.5 4.5 0 0 1 20 15" />
          <path d="M12 12v8m0-8-3 3m3-3 3 3" />
        </svg>
        <p>Dosya sürükleyin veya seçin</p>
        <button className="dugme" onClick={() => girdi.current?.click()}>
          Dosya seç
        </button>
        <small>{p.uzantilar.map((u) => u.replace(".", "")).join(" · ").toUpperCase()}</small>
        <input
          ref={girdi}
          type="file"
          multiple
          accept={p.uzantilar.join(",")}
          hidden
          onChange={(e) => {
            const d = Array.from(e.target.files ?? []);
            if (d.length) p.onYukle(d);
            e.target.value = "";
          }}
        />
      </div>

      <div className="liste-basligi">
        <span>DOSYALAR</span>
        {hazirlar.length > 0 ? (
          <button onClick={() => p.onTumunuSec(!hepsiSecili)}>
            {hepsiSecili ? "SEÇİMİ KALDIR" : "TÜMÜNÜ SEÇ"}
          </button>
        ) : (
          <span>{p.belgeler.length || ""}</span>
        )}
      </div>

      <div className="belgeler">
        {p.yuklenenler.map((y, i) => (
          <div className="belge hazir-degil" key={`y${i}`}>
            <input type="checkbox" disabled />
            <Simge />
            <div>
              <div className="ad">{y.ad}</div>
              {y.hata ? (
                <div className="meta" style={{ color: "var(--vurgu)" }}>{y.hata}</div>
              ) : (
                <>
                  <div className="durum-cizgisi">Yükleniyor</div>
                  <div className="ilerleme"><i /></div>
                </>
              )}
            </div>
            <span />
          </div>
        ))}

        {p.belgeler.map((b) => {
          const hazir = b.durum === "ready";
          return (
            <div className={`belge${hazir ? "" : " hazir-degil"}`} key={b.id}>
              <input
                type="checkbox"
                checked={p.secili.has(b.id)}
                disabled={!hazir}
                onChange={() => p.onSec(b.id)}
                title={hazir ? "Aramaya dahil et" : "Belge henüz hazır değil"}
              />
              <Simge />
              <div>
                <div className="ad" title={`${b.dosya_adi}\n${b.baslik}`}>{b.dosya_adi}</div>
                {hazir ? (
                  <div className="meta">
                    {b.dosya_adi.split(".").pop()?.toUpperCase()}
                    {boyutYaz(b.boyut) && ` · ${boyutYaz(b.boyut)}`}
                    {` · ${b.sayfa_sayisi} sayfa`}
                  </div>
                ) : (
                  <>
                    <div className="durum-cizgisi">
                      {DURUM_ADI[b.durum] ?? b.durum}
                    </div>
                    {b.durum !== "error" && <div className="ilerleme"><i /></div>}
                  </>
                )}
              </div>
              {hazir && (
                <button
                  className="sil"
                  title={acik === b.id ? "İçindekileri gizle" : "İçindekiler"}
                  onClick={() => anahatAc(b)}
                >
                  {acik === b.id ? "▾" : "▸"}
                </button>
              )}
              <button className="sil" title="Belgeyi sil" onClick={() => p.onSil(b)}>
                ×
              </button>
              {acik === b.id && anahat[b.id] && (
                <div className="anahat">
                  {anahat[b.id].ornek_sorular.length > 0 && (
                    <>
                      <div className="anahat-baslik">Örnek sorular</div>
                      {anahat[b.id].ornek_sorular.map((soru) => (
                        <button key={soru} className="ornek-soru"
                                onClick={() => p.onSor(soru)}>
                          {soru}
                        </button>
                      ))}
                    </>
                  )}
                  <div className="anahat-baslik">
                    İçindekiler ({anahat[b.id].maddeler.length})
                  </div>
                  <ol className="anahat-liste">
                    {anahat[b.id].maddeler.map((m, i) => (
                      <li key={`${m.birim}-${i}`}>
                        {m.birim && <b>{m.birim}</b>} {m.baslik}
                        <span className="anahat-sayfa">s.{m.sayfa}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              )}
            </div>
          );
        })}

        {p.belgeler.length === 0 && p.yuklenenler.length === 0 && (
          <p className="bos-liste">
            Henüz belge yok. Bir dosya yükleyin; ayrıştırılıp indekslendikten
            sonra sorularınızı yanıtlamak için kullanılacak.
          </p>
        )}
      </div>
    </aside>
  );
}

const Simge = () => (
  <svg className="simge" width="14" height="16" viewBox="0 0 14 16" fill="none"
       stroke="currentColor" strokeWidth="1.3">
    <path d="M8.5 1H2.5A1.5 1.5 0 0 0 1 2.5v11A1.5 1.5 0 0 0 2.5 15h9a1.5 1.5 0 0 0 1.5-1.5V5.5z" />
    <path d="M8.5 1v4.5H13" />
  </svg>
);
