/**
 * Çekimserlik sebeplerini kullanıcı diline çevirir.
 *
 * Arka uç sebepleri TEŞHİS için yazıyor ("model: yeterli bilgi yok",
 * "retrieval kapısı: güven 0.436 < 0.45"). Bunlar bize lazım — `/tani`
 * aracı ve answer_log tablosu bu metinlere dayanıyor — ama son kullanıcıya
 * gösterilecek dil değil.
 *
 * Eşleşme bulunamazsa ham metin olduğu gibi gösterilir: yeni bir sebep
 * eklendiğinde kullanıcı sessizce bilgisiz kalmaz, sadece teknik bir cümle
 * görür. Ham sebep her hâlükârda `title` ile erişilebilir kalır.
 */

const CEVIRILER: [RegExp, (e: RegExpMatchArray) => string][] = [
  [
    /^belgelerde hiç geçmeyen terim\(ler\): (.+)$/,
    (e) => `Sorudaki şu kelimeler hiçbir belgede geçmiyor: ${e[1]}.`,
  ],
  [
    /^retrieval/,
    () => "Soruyla yeterince ilgili bir bölüm bulunamadı.",
  ],
  [
    /^model: yeterli bilgi yok$/,
    // Ana mesaj zaten "bulamadım" diyor; buradaki cümle FARKLI bir şey
    // söylemeli. Kullanıcı için asıl ayrım şu: ilgili bölüm hiç bulunamadı
    // mı, yoksa bulundu da cevap içinde yok muydu? Birincisinde soruyu
    // değiştirmek, ikincisinde başka belge yüklemek gerekir.
    () => "İlgili bölümler bulundu ama yanıtı içermiyorlardı.",
  ],
  [
    /^model alıntı vermedi$/,
    () => "Yanıt için belgeden kanıt gösterilemedi.",
  ],
  [
    /^hiçbir alıntı bağlamda doğrulanamadı$/,
    () => "Gösterilen kanıt belgede birebir bulunamadı, bu yüzden yanıt verilmedi.",
  ],
  [
    /^cevapta kaynakta bulunmayan sayı\(lar\): (.+)$/,
    (e) => `Yanıtta belgede geçmeyen sayı(lar) vardı (${e[1]}), bu yüzden gösterilmedi.`,
  ],
  [
    /^cevap alıntılarla desteklenmiyor/,
    () => "Yanıt, belgeden gösterilen kanıtla yeterince desteklenmiyordu.",
  ],
  [
    /^model hatası/,
    () => "Model yanıt üretemedi. Yeniden deneyin; sorun sürerse Ollama'yı kontrol edin.",
  ],
];

export function sebepMetni(ham: string): string {
  for (const [kalip, yaz] of CEVIRILER) {
    const e = ham.match(kalip);
    if (e) return yaz(e);
  }
  return ham;
}
