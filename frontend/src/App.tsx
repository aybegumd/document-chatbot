import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api";
import { BelgePaneli } from "./bilesenler/BelgePaneli";
import { Sohbet } from "./bilesenler/Sohbet";
import type { Belge, Kaynak, Mesaj, Saglik } from "./tipler";

/** İşlenmekte olan belge varken listeyi bu sıklıkla tazeleriz. */
const YOKLAMA_MS = 1500;

export default function App() {
  const [saglik, setSaglik] = useState<Saglik | null>(null);
  const [belgeler, setBelgeler] = useState<Belge[]>([]);
  const [yuklenenler, setYuklenenler] = useState<{ ad: string; hata: string | null }[]>([]);
  const [secili, setSecili] = useState<Set<number>>(new Set());
  const [mesajlar, setMesajlar] = useState<Mesaj[]>([]);
  const [mesgul, setMesgul] = useState(false);
  const [uyari, setUyari] = useState<string | null>(null);

  const iptalEt = useRef<(() => void) | null>(null);

  const belgeleriTazele = useCallback(async () => {
    try {
      const b = await api.belgeler();
      setBelgeler(b);
      // Silinen belgeler seçimde asılı kalmasın
      setSecili((s) => {
        const gecerli = new Set(b.filter((x) => x.durum === "ready").map((x) => x.id));
        const y = new Set([...s].filter((id) => gecerli.has(id)));
        return y.size === s.size ? s : y;
      });
      return b;
    } catch (e) {
      setUyari((e as Error).message);
      return [];
    }
  }, []);

  useEffect(() => {
    api.saglik().then(setSaglik).catch((e) => setUyari((e as Error).message));
    belgeleriTazele();
  }, [belgeleriTazele]);

  // İşlenen belge veya süren yükleme varken listeyi yokla. Bittiğinde
  // zamanlayıcı kendiliğinden durur — boşuna istek atmayız.
  useEffect(() => {
    const surenVar = belgeler.some((b) => b.durum !== "ready" && b.durum !== "error");
    if (!surenVar && yuklenenler.length === 0) return;
    const t = setInterval(belgeleriTazele, YOKLAMA_MS);
    return () => clearInterval(t);
  }, [belgeler, yuklenenler, belgeleriTazele]);

  // ------------------------------------------------------------- yükleme --

  async function yukle(dosyalar: File[]) {
    setUyari(null);
    for (const d of dosyalar) {
      setYuklenenler((y) => [...y, { ad: d.name, hata: null }]);
      try {
        const is = await api.belgeYukle(d);
        await isiBekle(is.is_id, d.name);
      } catch (e) {
        // Desteklenmeyen biçim gibi hatalar burada yakalanır (415)
        setYuklenenler((y) => y.filter((x) => x.ad !== d.name));
        setUyari(`${d.name}: ${(e as Error).message}`);
      }
    }
  }

  async function isiBekle(isId: string, ad: string) {
    for (;;) {
      const is = await api.isDurumu(isId);
      if (is.durum !== "isleniyor") {
        setYuklenenler((y) => y.filter((x) => x.ad !== ad));
        if (is.durum === "hata") setUyari(`${ad}: ${is.hata ?? "işlenemedi"}`);
        else if (is.uyari) setUyari(`${ad}: ${is.uyari}`);
        else if (is.yeni === false) setUyari(`${ad} zaten yüklüydü, tekrar işlenmedi.`);
        await belgeleriTazele();
        return;
      }
      await new Promise((r) => setTimeout(r, YOKLAMA_MS));
    }
  }

  async function sil(b: Belge) {
    if (!confirm(`"${b.dosya_adi}" silinsin mi?\n\nBelge, parçaları ve vektörleri kalıcı olarak kaldırılır.`))
      return;
    try {
      await api.belgeSil(b.id);
      await belgeleriTazele();
    } catch (e) {
      setUyari((e as Error).message);
    }
  }

  // ---------------------------------------------------------------- soru --

  function sor(soru: string) {
    if (mesgul) return;
    setUyari(null);
    setMesajlar((m) => [
      ...m,
      { rol: "sen", metin: soru },
      { rol: "asistan", metin: "", kaynaklar: [], cekimser: false, sebep: null,
        sure_ms: null, durum: "akiyor", asama: null },
    ]);
    setMesgul(true);

    // Son (asistan) mesajı güncelleyen yardımcı — akış boyunca sık kullanılır
    const guncelle = (yama: Partial<Extract<Mesaj, { rol: "asistan" }>>) =>
      setMesajlar((m) => {
        const y = [...m];
        const son = y[y.length - 1];
        if (son?.rol === "asistan") y[y.length - 1] = { ...son, ...yama };
        return y;
      });

    const kaynaklar: Kaynak[] = [];
    // Son birkaç SORU (cevaplar değil) takip sorusu çözümü için gönderilir.
    const gecmis = mesajlar
      .filter((m) => m.rol === "sen")
      .slice(-3)
      .map((m) => m.metin);

    iptalEt.current = api.soruSor(
      soru,
      secili.size ? [...secili] : null,
      {
        asama: (a) => guncelle({ asama: a }),
        kaynak: (k) => kaynaklar.push(k),
        metin: (ek) =>
          setMesajlar((m) => {
            const y = [...m];
            const son = y[y.length - 1];
            if (son?.rol === "asistan") y[y.length - 1] = { ...son, metin: son.metin + ek };
            return y;
          }),
        // Akan metin geri çekildi: ekrandakini siliyoruz. 'bitti' hemen
        // ardından gelip nihai durumu yazacak.
        iptal: () => guncelle({ metin: "" }),
        bitti: (s) => {
          guncelle({
            metin: s.cevap,
            kaynaklar: s.kaynaklar.length ? s.kaynaklar : kaynaklar,
            cekimser: s.cekimser,
            sebep: s.cekimserlik_sebebi,
            sure_ms: s.sure_ms,
            durum: "bitti",
            asama: null,
          });
          setMesgul(false);
          iptalEt.current = null;
        },
        hata: (e) => {
          guncelle({ metin: `Bağlantı kurulamadı: ${e.message}`, durum: "hata", asama: null });
          setMesgul(false);
          iptalEt.current = null;
        },
      },
      gecmis,
    );
  }

  function durdur() {
    iptalEt.current?.();
    iptalEt.current = null;
    setMesgul(false);
    setMesajlar((m) => {
      const y = [...m];
      const son = y[y.length - 1];
      if (son?.rol === "asistan" && son.durum === "akiyor")
        y[y.length - 1] = { ...son, durum: "hata", metin: "Durduruldu.", asama: null };
      return y;
    });
  }

  // ---------------------------------------------------------------- ekran --

  const hazirlar = belgeler.filter((b) => b.durum === "ready");

  // Yükleme yer tutucusu SADECE veritabanı satırı henüz yokken gerekli.
  // Satır oluştuğu anda (durum 'pending'/'chunked') gerçek kayıt tek
  // doğrudur; yoksa aynı dosya listede iki kez görünür.
  const bekleyenYuklemeler = yuklenenler.filter(
    (y) => !belgeler.some((b) => b.dosya_adi === y.ad),
  );

  return (
    <div className="uygulama">
      <header className="ust-serit">
        <div className="marka"><i />Chatbot</div>
        <div className="ust-bilgi">
          {saglik && !saglik.ollama && (
            <span style={{ color: "var(--vurgu)" }}>Ollama çalışmıyor</span>
          )}
          {saglik?.ollama && (
            <>
              <span>model <b>{saglik.model}</b></span>
              <span>{hazirlar.length} belge · {saglik.parca_sayisi} parça</span>
            </>
          )}
        </div>
      </header>

      <div className="govde">
        <BelgePaneli
          belgeler={belgeler}
          yuklenenler={bekleyenYuklemeler}
          onSor={sor}
          secili={secili}
          uzantilar={saglik?.desteklenen_uzantilar ?? []}
          onSec={(id) =>
            setSecili((s) => {
              const y = new Set(s);
              y.has(id) ? y.delete(id) : y.add(id);
              return y;
            })
          }
          onTumunuSec={(hepsi) =>
            setSecili(hepsi ? new Set(hazirlar.map((b) => b.id)) : new Set())
          }
          onYukle={yukle}
          onSil={sil}
        />

        <div style={{ display: "flex", flexDirection: "column", minHeight: 0 }}>
          {uyari && (
            <div className="uyari" style={{ margin: "14px 28px 0" }}>
              <span>{uyari}</span>
              <button onClick={() => setUyari(null)} title="Kapat">×</button>
            </div>
          )}
          <Sohbet
            mesajlar={mesajlar}
            mesgul={mesgul}
            belgeler={belgeler}
            seciliSayi={secili.size}
            onSor={sor}
            onDurdur={durdur}
            onTemizle={() => setMesajlar([])}
          />
        </div>
      </div>
    </div>
  );
}
