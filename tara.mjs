// Gönderim gonder.py'de (resimli): burada yalnız cikti.json hazırlanır.
// PA tarayıcı: sinyaller sitedeki (openchart-studio) modül kodlarıyla hesaplanır; grafikte ne görünüyorsa o gelir.
//   node tara.mjs           → yeni sinyalleri Telegram / ntfy'ye gönder
//   node tara.mjs --kuru    → gönderme, kayıt tutma; ekrana yaz
// SITE: openchart-studio klasörü (workflow "site" klasörüne indirir).
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const KOK = path.dirname(fileURLToPath(import.meta.url));
const SITE = path.resolve(process.env.SITE || path.join(KOK, 'site'));
const KURU = process.argv.includes('--kuru');
const DURUM = path.join(KOK, 'gonderilen.json');
const API = 'https://data-api.binance.vision/api/v3';
const COIN_SAYISI = Number(process.env.COIN_SAYISI || 50);
const EK = (process.env.EK_COINLER || 'ATOM,OP,APT').split(',').map((s) => s.trim()).filter(Boolean);
const MAX_MESAJ = Number(process.env.MAX_MESAJ || 40);
const SAAT = 3600000;
const GUN = 24 * SAAT;

const mod = (ad) => import(pathToFileURL(path.join(SITE, 'js', 'plugins', 'pa', `${ad}.js`)).href);
const { createContext } = await mod('paContext');
const { knownSwings } = await mod('swingKontrol');

// Grafik dilimine göre çalışanlar (her TF'de) ve kendi dilimi sabit olanlar (haftalık / aylık).
const TF_MODELLER = [
  ['obTek', 'OB'],
  ['model04', 'OTE'], ['model06', 'SFP']
];
const SABIT_MODELLER = [['model01', 'Haftalık kırılım', '1W'], ['model02', 'Büyük gövde', '1W'], ['aylikModel', 'Aylık %50', '1M']];
const yukle = async ([ad, isim, tf]) => {
  const m = await mod(ad);
  const params = Object.fromEntries(m.meta.params.map((p) => [p.key, p.default]));
  if ('tf' in params) params.tf = 'Grafik';
  return { ad, isim, tf, compute: m.compute, params };
};
const tfModeller = await Promise.all(TF_MODELLER.map(yukle));
const sabitModeller = await Promise.all(SABIT_MODELLER.map(yukle));

async function al(url) {
  for (let i = 0; ; i += 1) {
    const r = await fetch(url);
    if (r.ok) return r.json();
    if (i >= 2 || r.status === 400) throw new Error(`${r.status} ${url.split('?')[0]}`);
    await new Promise((ok) => setTimeout(ok, 2000 * (i + 1)));
  }
}

async function mumlar(sym, interval, sayfa = 1) {
  let out = [];
  let son = '';
  for (let i = 0; i < sayfa; i += 1) {
    const a = await al(`${API}/klines?symbol=${sym}&interval=${interval}&limit=1000${son}`);
    out = a.map((k) => ({ timestamp: k[0], open: +k[1], high: +k[2], low: +k[3], close: +k[4], volume: +k[5] })).concat(out);
    if (a.length < 1000) break;
    son = `&endTime=${a[0][0] - 1}`;
  }
  return out;
}

// 2G / 3G: sitedeki kovalama ile aynı; oluşmakta olan mum da listede kalır.
function birlestir(gunluk, ms) {
  const out = [];
  for (const c of gunluk) {
    const t = Math.floor(c.timestamp / ms) * ms;
    const cur = out[out.length - 1];
    if (!cur || cur.timestamp !== t) out.push({ ...c, timestamp: t });
    else {
      cur.high = Math.max(cur.high, c.high);
      cur.low = Math.min(cur.low, c.low);
      cur.close = c.close;
      cur.volume += c.volume;
    }
  }
  if (out.length && gunluk[0].timestamp !== out[0].timestamp) out.shift();
  return out;
}

const STABIL = new Set(('USDT,USDC,DAI,FDUSD,TUSD,USDE,USDS,PYUSD,USDD,FRAX,USDP,GUSD,LUSD,BUSD,USD1,RLUSD,USDX,USDY,USDB,USD0,SUSDE,SUSDS,'
  + 'EURC,EURS,EURT,BFUSD,USDF,USDG,USDTB,USR,DEUSD,CRVUSD,GHO,OUSG,BUIDL,USYC,SYRUPUSDC,XAUT,PAXG,WBTC,CBBTC,TBTC,LBTC,SOLVBTC,BTCB,'
  + 'WETH,STETH,WSTETH,WEETH,RETH,CBETH,METH,EZETH,RSETH,OSETH,SFRXETH,BETH,WBETH,JITOSOL,MSOL,BNSOL,JUPSOL,STSOL,WBNB,WTRX,WAVAX,'
  + 'WMATIC,WPOL,STKAIA,LSETH,CMETH,SAVAX,WHYPE,KHYPE,STHYPE').split(','));

async function coinler() {
  if (process.env.COINLER) return process.env.COINLER.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean);
  let liste = [];
  try {
    const a = await al('https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=150&page=1');
    liste = a.map((c) => c.symbol.toUpperCase());
  } catch (e) {
    console.error(`CoinGecko alınamadı (${e.message}) → coinler.json`);
    liste = JSON.parse(fs.readFileSync(path.join(KOK, 'coinler.json'), 'utf8'));
  }
  const islem = new Set((await al(`${API}/exchangeInfo?permissions=SPOT`)).symbols
    .filter((s) => s.status === 'TRADING' && s.quoteAsset === 'USDT').map((s) => s.baseAsset));
  const uygun = [...new Set(liste)].filter((c) => !STABIL.has(c) && islem.has(c)).slice(0, COIN_SAYISI);
  return [...new Set([...uygun, ...EK.filter((c) => islem.has(c))])];
}

const fmt = (v) => (v >= 100 ? v.toFixed(2) : Number(v.toPrecision(5)).toString());
const trZaman = (t) => new Date(t + 3 * SAAT).toISOString().slice(0, 16).replace('T', ' ');

// Son iki mumda (oluşan + önceki) gelen sinyaller.
function sinyaller(coin, tf, c, intervalMs, m) {
  const sinir = c[c.length - 2].timestamp;
  return m.compute(c, { ...m.params }, createContext(c, intervalMs)).shapes
    .filter((s) => s.signal && s.t >= sinir)
    .map((s) => ({
      coin, tf, model: m.isim, t: s.t, yon: s.signal === 'long' ? 'AL' : 'SAT', fiyat: s.entry,
      range: s.range || null, katman: (String(s.key).match(/ANA\+ARA|ANA|ARA/) || [''])[0], metin: s.text, tip: s.tip || '',
      trend: tf === '1M' ? 0 : knownSwings(c, c.length - 2).trend,
      c: tf === '1W' || tf === '1M' ? { bars: c.slice(-200), swing: false } : { bars: c, swing: true },
      sid: crypto.createHash('md5').update(`${coin}|${tf}|${m.ad}|${s.signal}|${Number(s.entry).toPrecision(6)}`).digest('hex').slice(0, 8)
    }));
}

async function coinTara(coin) {
  const sym = `${coin}USDT`;
  const [h4, h8, h12, g1] = await Promise.all([mumlar(sym, '4h'), mumlar(sym, '8h'), mumlar(sym, '12h'), mumlar(sym, '1d', 3)]);
  if (g1.length < 60 || Date.now() - h4[h4.length - 1].timestamp > GUN) return [];
  const dilimler = [['4H', h4, 4 * SAAT], ['8H', h8, 8 * SAAT], ['12H', h12, 12 * SAAT], ['1G', g1.slice(-1000), GUN],
    ['2G', birlestir(g1, 2 * GUN), 2 * GUN], ['3G', birlestir(g1, 3 * GUN), 3 * GUN]];
  const out = [];
  for (const [tf, c, ms] of dilimler) {
    if (c.length < 60) continue;
    for (const m of tfModeller) out.push(...sinyaller(coin, tf, c, ms, m));
  }
  for (const m of sabitModeller) out.push(...sinyaller(coin, m.tf, g1, GUN, m));
  return out;
}

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const TV = { '4H': '240', '8H': '480', '12H': '720', '1G': 'D', '2G': '2D', '3G': '3D', '1W': 'W', '1M': 'M' };

// Aynı coinin sinyalleri tek mesajda: aynı yönse birlikte, ters yön varsa "ÇAKIŞMA" (büyük dilim, sonra trend yönü üstte).
const SIRA = ['4H', '8H', '12H', '1G', '2G', '3G', '1W', '1M'];
const trendle = (o) => (o.trend === (o.yon === 'AL' ? 1 : -1) ? 1 : 0);
const onem = (a, b) => SIRA.indexOf(b.tf) - SIRA.indexOf(a.tf) || trendle(b) - trendle(a) || b.t - a.t;

function grupla(sinyaller) {
  const g = new Map();
  for (const o of sinyaller) g.set(o.coin, [...(g.get(o.coin) || []), o]);
  return [...g.values()].map((l) => l.sort(onem)).sort((a, b) => Math.max(...a.map((o) => o.t)) - Math.max(...b.map((o) => o.t)));
}

const nokta = (yon) => (yon === 'AL' ? '🟢' : '🔴');
const kisa = (o) => `${nokta(o.yon)} ${o.yon} · ${o.tf} · ${esc(o.model)}${o.katman ? ` ${o.katman}` : ''} · ${fmt(o.fiyat)}`;

// OB RANGE (12H ve üzeri OB): uçlar OB fitilleri.
const rangeSatiri = (o) => `📦 <b>OB RANGE ${o.tf}</b>: RH ${fmt(o.range.rh)} · EQ ${fmt(o.range.eq)} · RL ${fmt(o.range.rl)} → 15 dk'da izle`;

// l: önem sırasında aynı coinin yeni sinyalleri · eski: son 24 saatte gönderilenler
function metin(l, eski) {
  const o = l[0];
  const [bilgi, liste = ''] = o.tip.split('\n\nGereklilikler:\n');
  const yonler = new Set([...l, ...eski].map((x) => x.yon));
  const dilimler = [...new Set(l.map((x) => x.tf))];
  const cakisma = yonler.size > 1;
  const bas = cakisma
    ? `⚠ <b>ÇAKIŞMA · ${o.coin}USDT</b>`
    : `${nokta(o.yon)} <b>${o.yon} · ${o.coin}USDT · ${dilimler.join(' + ')}</b>${dilimler.length > 1 ? ' (+1 çoklu dilim)' : ''}`;
  const govde = [bas];
  if (l.length > 1 || cakisma) {
    govde.push(...l.slice(0, 6).map(kisa));
    if (l.length > 6) govde.push(`… +${l.length - 6} sinyal daha`);
    if (eski.length) govde.push('<i>Son 24 saatte:</i>', ...eski.slice(-3).map((x) => `${nokta(x.yon)} ${x.yon} · ${x.tf} · ${esc(x.model)} · ${fmt(x.fiyat)}`));
    if (cakisma) govde.push(trendle(o) ? 'Üstteki: büyük dilim, yapı yönünde' : 'Üstteki: büyük dilim, yapıya TERS');
    govde.push('');
  } else {
    govde.push(`<b>${esc(o.model)}</b>${o.katman ? ` · ${o.katman}` : ''} · ${fmt(o.fiyat)}`);
    if (eski.length) govde.push(`<i>Son 24 saatte aynı yön: ${[...new Set(eski.map((x) => x.tf))].join(', ')}</i>`);
  }
  govde.push(esc(bilgi.split('\n').filter((x) => !x.startsWith('OB RANGE')).join(' · ').slice(0, 300)));
  govde.push(...l.filter((x) => x.range).slice(0, 3).map(rangeSatiri));
  const link = `<a href="https://www.tradingview.com/chart/?symbol=BINANCE:${o.coin}USDT&interval=${TV[o.tf]}">📈 TradingView</a> · #${o.sid}`;
  // Telegram resim yazısı sınırı 1024: HTML bozulmasın diye yalnız tam onay satırları eklenir.
  const bak = liste.split('\n').filter(Boolean).map(esc);
  const uzunluk = () => [...govde, link].join('\n').length;
  if (bak.length && uzunluk() + 40 < 1000) govde.push('\n<b>Onaylar</b>');
  for (const satir of bak) if (uzunluk() + satir.length + 1 < 1000) govde.push(satir);
  return [...govde, link].join('\n');
}

// Resim için: son mumlar (sinyal ekranda kalacak kadar) ve ana / ara swing noktaları.
function resimVerisi(o) {
  const { bars, swing } = o.c;
  const son = bars.slice(-130);
  const veri = { mumlar: son.map((b) => [b.timestamp, b.open, b.high, b.low, b.close]), ana: [], ara: [] };
  if (swing) {
    const k = knownSwings(bars, bars.length - 2);
    veri.ana = k.ana.map((q) => [bars[q.k].timestamp, q.p]);
    veri.ara = k.ara.map((q) => [bars[q.k].timestamp, q.p]);
  }
  return veri;
}

const oku = (yol, vars) => { try { return JSON.parse(fs.readFileSync(yol, 'utf8')); } catch { return vars; } };

const t0 = Date.now();
const liste = await coinler();
const tum = [];
const hata = [];
for (let i = 0; i < liste.length; i += 5) {
  await Promise.all(liste.slice(i, i + 5).map(async (c) => {
    try { tum.push(...await coinTara(c)); } catch (e) { hata.push(`${c}: ${e.message}`); }
  }));
}
console.log(`${liste.length} coin · ${tum.length} güncel sinyal · ${Math.round((Date.now() - t0) / 1000)} sn`);
if (hata.length) console.error(`atlanan: ${hata.join(' | ')}`);
if (hata.length === liste.length) throw new Error('Hiç coin taranamadı');
tum.sort((a, b) => a.t - b.t || a.coin.localeCompare(b.coin));

const ilk = !fs.existsSync(DURUM);
const durum = oku(DURUM, {});
const yeni = tum.filter((o) => !durum[o.sid]);


// tekrar.txt değiştiyse şu an açık olan tüm sinyaller bir kez yeniden gönderilir
const istek = fs.existsSync(path.join(KOK, 'tekrar.txt')) ? fs.readFileSync(path.join(KOK, 'tekrar.txt'), 'utf8').trim() : '';
const hepsi = istek && durum._tekrar !== istek;
const gidecek = hepsi ? tum : ilk ? [] : yeni;
const secilen = grupla(gidecek).slice(-MAX_MESAJ);
const gecmis = (hepsi ? [] : durum._gecmis || []).filter((x) => Date.now() - x.zaman < GUN);
const cikti = secilen.map((l) => ({ l, o: l[0], eski: gecmis.filter((x) => x.coin === l[0].coin) })).map(({ l, o, eski }) => ({
  sid: o.sid, sidler: l.map((x) => x.sid), coin: o.coin, tf: o.tf, yon: o.yon, fiyat: o.fiyat, fiyat_yazi: fmt(o.fiyat), t: o.t,
  baslik: `${o.coin}USDT · ${o.tf} · ${o.model}${o.katman ? ` · ${o.katman}` : ''} · ${o.yon}`,
  caption: metin(l, eski),
  bilgi: { coin: o.coin, tf: o.tf, modul: o.model, yon: o.yon, fiyat: o.fiyat, zaman: trZaman(o.t), metin: o.metin },
  range: (l.find((x) => x.range) === o && o.range) || null,
  ...resimVerisi(o)
}));
fs.writeFileSync(path.join(KOK, 'cikti.json'), JSON.stringify(cikti));
console.log(`gönderilecek: ${cikti.length}${hepsi ? ' (açık sinyallerin tümü)' : ''}`);
if (KURU) process.exit(0);

if (ilk && !hepsi) for (const o of yeni) durum[o.sid] = Date.now(); // ilk çalışma: geçmiş yağmasın
if (hepsi) durum._tekrar = istek;
durum._gecmis = [...gecmis, ...secilen.flat().map((o) => ({ coin: o.coin, yon: o.yon, tf: o.tf, model: o.model, fiyat: o.fiyat, zaman: Date.now() }))];
const esik = Date.now() - 45 * GUN;
fs.writeFileSync(DURUM, JSON.stringify(Object.fromEntries(Object.entries(durum).filter(([k, t]) => k === '_tekrar' || k === '_gecmis' || t > esik))));
