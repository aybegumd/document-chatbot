import { useEffect, useRef, useState } from "react";
import type { Belge, Mesaj as MesajTipi } from "../tipler";
import { Mesaj } from "./Mesaj";

type Props = {
  mesajlar: MesajTipi[];
  mesgul: boolean;
  belgeler: Belge[];
  seciliSayi: number;
  onSor: (soru: string) => void;
  onDurdur: () => void;
  onTemizle: () => void;
};

export function Sohbet(p: Props) {
  const [taslak, setTaslak] = useState("");
  const dip = useRef<HTMLDivElement>(null);
  const kutu = useRef<HTMLTextAreaElement>(null);

  const hazirSayi = p.belgeler.filter((b) => b.durum === "ready").length;
  const sorulabilir = hazirSayi > 0;

  // Yeni içerik geldikçe dibe kay. Akış sırasında her harfte tetiklenir;
  // "smooth" kullanmıyoruz çünkü sürekli yeniden başlayan animasyon
  // kaydırmayı takılgan gösteriyor.
  useEffect(() => {
    dip.current?.scrollIntoView({ block: "end" });
  }, [p.mesajlar]);

  function gonder() {
    const s = taslak.trim();
    if (!s || p.mesgul || !sorulabilir) return;
    p.onSor(s);
    setTaslak("");
    if (kutu.current) kutu.current.style.height = "auto";
  }

  return (
    <section className="sohbet">
      <div className="sohbet-basligi">
        <h2>Belge Asistanı</h2>
        <button onClick={p.onTemizle} disabled={p.mesajlar.length === 0 || p.mesgul}>
          Tümünü temizle
        </button>
      </div>

      <div className="akis">
        {p.mesajlar.length === 0 ? (
          <div className="hosgeldin">
            <h3>Belgelerinize soru sorun</h3>
          </div>
        ) : (
          p.mesajlar.map((m, i) => <Mesaj key={i} mesaj={m} />)
        )}
        <div ref={dip} />
      </div>

      <div className="girdi-alani">
        <div className="kapsam">
          {!sorulabilir ? (
            "Soru sorabilmek için önce bir belge yükleyin."
          ) : p.seciliSayi > 0 ? (
            <>Yanıtlar yalnızca seçili <b>{p.seciliSayi} belgeye</b> dayanır.</>
          ) : (
            <>Yanıtlar <b>{hazirSayi} belgenin tümüne</b> dayanır. Kapsamı daraltmak için soldan seçim yapın.</>
          )}
        </div>

        <div className="girdi">
          <textarea
            ref={kutu}
            rows={1}
            value={taslak}
            placeholder={sorulabilir ? "Belgeler hakkında sorun…" : "Önce belge yükleyin"}
            disabled={!sorulabilir}
            onChange={(e) => {
              setTaslak(e.target.value);
              // Yazdıkça büyüsün ama CSS'teki max-height'ı aşmasın
              e.target.style.height = "auto";
              e.target.style.height = `${e.target.scrollHeight}px`;
            }}
            onKeyDown={(e) => {
              // Enter gönderir, Shift+Enter satır atlar — sohbet kutusu geleneği
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                gonder();
              }
            }}
          />
          {p.mesgul ? (
            <button className="gonder" onClick={p.onDurdur} title="Durdur">■</button>
          ) : (
            <button className="gonder" onClick={gonder} disabled={!taslak.trim() || !sorulabilir}
                    title="Gönder (Enter)">↑</button>
          )}
        </div>
      </div>
    </section>
  );
}
