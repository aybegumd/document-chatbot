import { useState } from "react";
import { sebepMetni } from "../sebep";
import type { Asama, Kaynak, Mesaj as MesajTipi } from "../tipler";

const ASAMA_METNI: Record<string, string> = {
  arama: "Belgelerde aranıyor",
  okuma: "İlgili bölümler okunuyor",
  dogrulama: "Kanıt belgeyle karşılaştırılıyor",
};

/**
 * Bekleme ekranı.
 *
 * Cevap 20-45 saniye sürüyor. Genel bir "düşünüyor" yerine sistemin O AN
 * ne yaptığını yazıyoruz; hangi bölümleri okuduğu da görünüyor. Bilgi
 * zaten akışta var (bkz. /api/sor/akis), uydurulmuyor.
 */
function AsamaGostergesi({ asama }: { asama: Asama }) {
  const parcalar = asama.parcalar ?? [];
  const dosyalar = [...new Set(parcalar.map((p) => p.konum.split(" · ")[0]))];
  return (
    <div>
      <div className="asama">
        <span className="donen" />
        <span>{ASAMA_METNI[asama.ad] ?? asama.ad}…</span>
      </div>
      {asama.ad === "okuma" && parcalar.length > 0 && (
        <div className="asama-detay">
          {parcalar.length} bölüm · {dosyalar.join(", ")}
        </div>
      )}
      {asama.ad === "dogrulama" && asama.alinti != null && (
        <div className="asama-detay">
          {asama.dogrulanan}/{asama.alinti} alıntı belgede birebir bulundu
        </div>
      )}
    </div>
  );
}

/** Kaynak rozetleri — tıklanınca belgedeki birebir alıntı açılır. */
function Kaynaklar({ kaynaklar }: { kaynaklar: Kaynak[] }) {
  const [acik, setAcik] = useState<string | null>(null);
  const secili = kaynaklar.find((k) => k.etiket === acik);
  const belgeler = [...new Set(kaynaklar.map((k) => k.dosya_adi))];

  return (
    <>
      <div className="kaynaklar">
        {kaynaklar.map((k) => (
          <button
            key={k.etiket}
            className={`rozet${acik === k.etiket ? " acik" : ""}`}
            onClick={() => setAcik(acik === k.etiket ? null : k.etiket)}
            title={k.baslik}
          >
            {k.konum}
            <span className="ok">{acik === k.etiket ? "▲" : "▼"}</span>
          </button>
        ))}
      </div>
      {secili && (
        <div className="alinti">
          <div className="yer">
            <span className="dosya">{secili.dosya_adi}</span>
            {secili.baslik && <span className="baslik"> · {secili.baslik}</span>}
          </div>
          <blockquote>
            {secili.alinti ? `“${secili.alinti}”` : "Bu bölümden alıntı kaydedilmedi."}
          </blockquote>
        </div>
      )}
      {/* Cevabın hangi belgelerden geldiği — rozetlere tıklamadan görünsün. */}
      <div className="kaynak-belgeler">
        {belgeler.length === 1 ? "Kaynak: " : "Kaynaklar: "}
        {belgeler.join(" · ")}
      </div>
    </>
  );
}

export function Mesaj({ mesaj }: { mesaj: MesajTipi }) {
  if (mesaj.rol === "sen") {
    return (
      <div className="mesaj sen">
        <div className="rol">SEN</div>
        <div className="metin">{mesaj.metin}</div>
      </div>
    );
  }

  const akiyor = mesaj.durum === "akiyor";

  return (
    <div className="mesaj asistan">
      <div className="rol">ASİSTAN</div>

      {mesaj.durum === "hata" ? (
        <div className="hata-kutusu">{mesaj.metin}</div>
      ) : akiyor && !mesaj.metin ? (
        mesaj.asama ? <AsamaGostergesi asama={mesaj.asama} /> : <span className="donen" />
      ) : mesaj.cekimser ? (
        // Çekimserlik bir hata değil: sistem uydurmak yerine durmayı seçti.
        // Görsel dili de bunu söylemeli — sakin, gri, sebebi açık.
        <div className="cekimser">
          <div>{mesaj.metin}</div>
          {mesaj.sebep && (
            // Ham (teknik) sebep title'da kalıyor: teşhis için lazım.
            <div className="sebep" title={mesaj.sebep}>{sebepMetni(mesaj.sebep)}</div>
          )}
        </div>
      ) : (
        <div className="metin">
          {mesaj.metin}
          {akiyor && <span className="imlec" />}
        </div>
      )}

      {!akiyor && !mesaj.cekimser && mesaj.kaynaklar.length > 0 && (
        <Kaynaklar kaynaklar={mesaj.kaynaklar} />
      )}

      {mesaj.durum === "bitti" && mesaj.sure_ms != null && !mesaj.cekimser && (
        <div className="izler">{(mesaj.sure_ms / 1000).toFixed(1)} saniye</div>
      )}
    </div>
  );
}
