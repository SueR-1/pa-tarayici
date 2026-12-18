#!/usr/bin/env python3
"""
tarayici.py — PA POI tarayıcısı · 29.11.2026 YENİ NUMARALAR (algoritma/moduller/MODUL-NUMARALARI.md):
              M1 zig zag (yön) · M2 range · M3 OB POI (moduller2.OBPOI) · M4 FVG · M6 likidite (moduller2.LIK)
              · M7 kurumsal · M8 OTE. Mesaj: önce endeks 4H/1G zig zag, coin başında kendi 4H/1G zig zag,
              her sinyalin altında 2–3 satır açıklama (ℹ).

Saatte bir çalışır (GitHub Actions). Coinler: piyasa değeri en yüksek 50 coin (stabil / sarılmış / stake hariç,
Binance'te USDT vadeli çifti olanlar). POI'ler 4H / 1G / 1W'de hesaplanır; kapanan 1H mumlarında:
  • POI'ye İLK GİRİŞ  (TV'deki ▲ AL / ▼ SAT ile aynı kural)
  • POI'ye YAKLAŞTI   (kutuya dokunmadan %YAKLAS içinde; kutu başına bir kez)
  • M6 EQH/EQL alındı (sweep) · M7 seviye sweep / ilk temas · M9 swing / range tepe-dip alındı
  • POI sinyalinde son LQ_WIN (vars. 10) TF mumunda aynı yönde M9 alımı → "lik.✓"
Her saat TÜM coinler tek mesajda (uzunsa bölünür). Bildirim: Telegram (TG_TOKEN + TG_CHAT) ve/veya ntfy (NTFY_TOPIC).

Ortam ayarları (isteğe bağlı):
  COINLER       virgüllü liste (ör. "BTC,ETH,SOL") → CoinGecko yerine bu liste
  COIN_SAYISI   vars. 50
  POI_TF        vars. "4H,1G,1W"  (1H eklemek için "1H,4H,1G,1W")
  YAKLAS_YUZDE  vars. 0.5
  LQ_WIN        vars. 10

Kullanım:
  python tarayici.py                 → canlı, yeni olayları gönder
  python tarayici.py --kuru          → gönderme, ekrana yaz (durum kaydedilmez)
  python tarayici.py --son 24        → son 24 saatin olaylarını ekrana yaz (gönderme)
  python tarayici.py --yerel A B     → yerel BTC CSV (onchain-btc/data) ile A–B tarih (YYYY-MM-DD) olayları
"""
import concurrent.futures as cf
import hashlib
import datetime as dt
import json
import math
import re
import os
import sys
import time
import urllib.parse
import urllib.request

from endeks import StabilSeri, endeks_bars
from moduller import M3, M4, M7, M10, Swing, fmt, zigzag2
from moduller2 import OBPOI, LIK
from moduller3 import SD, RNG, OTE2
from forex import forex_bars

KLASOR = os.path.dirname(os.path.abspath(__file__))
RESIM = os.environ.get("RESIM", "0") == "1"
YAKLAS = float(os.environ.get("YAKLAS_YUZDE", "0.5"))
# POI sinyali (M3 / M4 / M5 / M5 iç OB) için: aynı TF'de son kaç mumda aynı yönde M9 likidite alımı → "lik.✓" (Pine lqWin)
LQ_WIN = int(os.environ.get("LQ_WIN", "10"))
COIN_SAYISI = int(os.environ.get("COIN_SAYISI", "50"))
EK_COINLER = os.environ.get("EK_COINLER", "ATOM,OP,APT")         # her zaman taranacak ek coinler
ENDEKS = os.environ.get("ENDEKS", "1") != "0"                    # TOTAL / TOTAL2 / BTC.D / USDT.D
POI_TF = [x.strip() for x in os.environ.get("POI_TF", "1H,4H,8H,12H,1G,2G,3G").split(",") if x.strip()]
YON_TF = ["4H", "1G"]
TFLER = [("1H", "1h", 60), ("4H", "4h", 240), ("1G", "1d", 1440), ("1W", "1w", 10080)]
# ENDEKS BLOĞU (kullanıcı 24.11): endeks yönü 1H 4H 8H 12H 1G (+1W karar) · karar TF = sinyal TF'nin bir üstü
ENDEKS_TF = ["1H", "4H", "8H", "12H", "1G", "2G", "3G"]
GOSTER_TF = ["1H", "4H", "8H", "12H", "1G", "2G", "3G"]
UST_TF = {"1H": "4H", "4H": "8H", "8H": "12H", "12H": "1G", "1G": "1W", "1W": "1W"}
TEYIT_MUM = int(os.environ.get("TEYIT_MUM", "3"))       # endeks POI teyidi: coin sinyalinden en fazla kaç mum önce
DUR_EK = {"8H": 480 * 60000, "12H": 720 * 60000, "2G": 2 * 1440 * 60000, "3G": 3 * 1440 * 60000}
# birleştirilen TF: (kaynak TF) — 8H / 12H 4H mumlarından, 2G / 3G günlük mumlardan (UTC / epoch hizalı)
BIRLESIK = {"8H": "4H", "12H": "4H", "2G": "1G", "3G": "1G"}
ADET = {"1h": 2000, "4h": 1500, "1d": 1000, "1w": 500}         # çekilecek mum sayısı
DURUM = os.path.join(KLASOR, "durum.json")
COIN_YEDEK = os.path.join(KLASOR, "coinler.json")
CG_YEDEK = os.path.join(KLASOR, "cg_yedek.json")      # son başarılı CoinGecko verisi (CoinGecko hata verirse)
TR = dt.timezone(dt.timedelta(hours=3))
H1 = 3600 * 1000

# stabil coinler (endekste STABİL kısmı) + sarılmış / stake edilmiş (BTC / ETH kopyası) tokenlar
STABIL = {
    "USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDE", "USDS", "PYUSD", "USDD", "FRAX", "USDP", "GUSD", "LUSD", "BUSD",
    "USD1", "RLUSD", "USDX", "USDY", "USDB", "USD0", "SUSDE", "SUSDS", "EURC", "EURS", "EURT",
    "BFUSD", "USDF", "USDG", "USDTB", "USR", "DEUSD", "CRVUSD", "GHO", "OUSG", "BUIDL", "USYC", "SYRUPUSDC",
}
HARIC = STABIL | {
    "XAUT", "PAXG",
    "WBTC", "CBBTC", "TBTC", "LBTC", "SOLVBTC", "BTCB", "WETH", "STETH", "WSTETH", "WEETH", "RETH", "CBETH",
    "METH", "EZETH", "RSETH", "OSETH", "SFRXETH", "BETH", "WBETH", "JITOSOL", "MSOL", "BNSOL", "JUPSOL", "STSOL",
    "WBNB", "WTRX", "WAVAX", "WMATIC", "WPOL", "STKAIA", "LSETH", "CMETH", "SAVAX", "WHYPE", "KHYPE", "STHYPE",
}


# ════════════════════════════════════════════════════════════════
# VERİ
# ════════════════════════════════════════════════════════════════
def _get(url, deneme=3):
    for k in range(deneme):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "pa-tarayici/1.0", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (418, 429) and k < deneme - 1:
                time.sleep((25 if "coingecko" in url else 5) * (k + 1))
                continue
            raise


KAYNAKLAR = [("https://fapi.binance.com", "/fapi/v1", "Binance vadeli"),
             ("https://data-api.binance.vision", "/api/v3", "Binance spot"),
             ("https://api.binance.com", "/api/v3", "Binance spot")]


def kaynak_sec():
    """Erişilebilen ilk kaynak + oradaki USDT çiftleri."""
    hata = []
    for base, path, ad in KAYNAKLAR:
        try:
            info = _get(f"{base}{path}/exchangeInfo")
            syms = {s["symbol"] for s in info["symbols"]
                    if s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"
                    and s.get("contractType", "PERPETUAL") == "PERPETUAL"}
            if syms:
                return (base, path, ad), syms
        except Exception as e:  # noqa: BLE001
            hata.append(f"{ad}: {e}")
    raise RuntimeError("Hiçbir veri kaynağına ulaşılamadı → " + " | ".join(hata))


CG = "https://api.coingecko.com/api/v3"


def _stabil_mi(s, px):
    return s in STABIL or ("USD" in s and 0.9 < (px or 0) < 1.1)


def _cg_yedek_oku():
    try:
        with open(CG_YEDEK, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def _cg_yedek_yaz(**kw):
    d = _cg_yedek_oku()
    d.update(kw)
    d["zaman"] = int(time.time() * 1000)
    with open(CG_YEDEK, "w", encoding="utf-8") as f:
        json.dump(d, f)


def cg_markets():
    """CoinGecko piyasa değeri sırası (ilk 500). Hata → yedek (cg_yedek.json) → []."""
    out = []
    try:
        for sayfa in (1, 2):
            q = urllib.parse.urlencode({"vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": sayfa})
            out += _get(f"{CG}/coins/markets?{q}")
            time.sleep(2)
        keep = ("symbol", "current_price", "market_cap", "circulating_supply")
        _cg_yedek_yaz(piyasa=[{k: c.get(k) for k in keep} for c in out])
    except Exception as e:  # noqa: BLE001
        out = _cg_yedek_oku().get("piyasa", [])
        print(f"⚠ CoinGecko listesi alınamadı ({e}) → yedek: {len(out)} coin", file=sys.stderr)
    return out


def cg_global():
    """Toplam piyasa değeri + dominans yüzdeleri. Hata → yedek."""
    try:
        g = _get(f"{CG}/global")["data"]
        g = {"total": g["total_market_cap"]["usd"], "pct": g["market_cap_percentage"]}
        _cg_yedek_yaz(glob=g)
        return g
    except Exception as e:  # noqa: BLE001
        g = _cg_yedek_oku().get("glob")
        print(f"⚠ CoinGecko global alınamadı ({e}) → {'yedek' if g else 'yok'}", file=sys.stderr)
        return g


def coin_listesi(syms, piyasa):
    """[(coin, binance_sembol, kat, cg_fiyat|None)] — CoinGecko sırası (ilk COIN_SAYISI) + EK_COINLER."""
    elle = os.environ.get("COINLER", "").strip()
    fiyat = {}
    for c in piyasa:
        s = (c.get("symbol") or "").upper()
        fiyat.setdefault(s, c.get("current_price"))
    if elle:
        adaylar = [x.strip().upper() for x in elle.split(",") if x.strip()]
    elif piyasa:
        adaylar = []
        for c in piyasa:
            s = (c.get("symbol") or "").upper()
            if s in HARIC or s in adaylar or _stabil_mi(s, c.get("current_price")):
                continue
            adaylar.append(s)
    else:
        print("⚠ CoinGecko yok → coinler.json yedeği", file=sys.stderr)
        with open(COIN_YEDEK, encoding="utf-8") as f:
            adaylar = json.load(f)
    ek = [x.strip().upper() for x in EK_COINLER.split(",") if x.strip()]
    out, ekler = [], []

    def bul(s):
        for kat, sym in ((1, f"{s}USDT"), (1000, f"1000{s}USDT"), (1000000, f"1000000{s}USDT"), (1000000, f"1M{s}USDT")):
            if sym in syms:
                px = fiyat.get(s)
                return (s, sym, kat, px * kat if px else None)
        return None
    for s in adaylar:
        if len(out) >= COIN_SAYISI:
            break
        x = bul(s)
        if x:
            out.append(x)
    for s in ek:
        if s not in [x[0] for x in out]:
            x = bul(s)
            if x:
                ekler.append(x)
            else:
                print(f"⚠ ek coin {s}: Binance'te USDT çifti yok", file=sys.stderr)
    return out + ekler


def stabil_veri(piyasa):
    """USDT / USDC piyasa değeri geçmişi + diğer stabillerin bugünkü toplamı."""
    seriler = {}
    eski = _cg_yedek_oku().get("stabil", {})
    for ad, cid in (("USDT", "tether"), ("USDC", "usd-coin")):
        nokta = {int(t): v for t, v in eski.get(ad, [])}
        for gun in ("365", "90"):        # 90 gün saatlik, öncesi günlük
            try:
                r = _get(f"{CG}/coins/{cid}/market_chart?vs_currency=usd&days={gun}")
                for t, v in r.get("market_caps", []):
                    nokta[int(t)] = float(v)
            except Exception as e:  # noqa: BLE001
                print(f"⚠ {ad} geçmişi alınamadı ({e}) → yedek", file=sys.stderr)
            time.sleep(2)
        seriler[ad] = sorted(nokta.items())
    _cg_yedek_yaz(stabil={k: [[t, v] for t, v in x] for k, x in seriler.items()})
    diger = 0.0
    for c in piyasa:
        s = (c.get("symbol") or "").upper()
        if s not in ("USDT", "USDC") and _stabil_mi(s, c.get("current_price")):
            diger += c.get("market_cap") or 0
    return StabilSeri(seriler, diger)


def veri_cek(kaynak, sym, interval, adet):
    base, path, _ = kaynak
    rows, end = [], None
    while len(rows) < adet:
        q = {"symbol": sym, "interval": interval, "limit": min(1000, adet - len(rows))}
        if end is not None:
            q["endTime"] = end
        part = _get(f"{base}{path}/klines?{urllib.parse.urlencode(q)}")
        if not part:
            break
        rows = part + rows
        end = part[0][0] - 1
        if len(part) < q["limit"]:
            break
    return rows


def bars_from_rows(rows, dur_ms, now_ms):
    """Sadece KAPANMIŞ mumlar."""
    B = dict(t=[], o=[], h=[], l=[], c=[], v=[])
    for r in rows:
        t = int(r[0])
        if t + dur_ms > now_ms:
            continue
        B['t'].append(t)
        B['o'].append(float(r[1]))
        B['h'].append(float(r[2]))
        B['l'].append(float(r[3]))
        B['c'].append(float(r[4]))
        B['v'].append(float(r[5]) if len(r) > 5 else 0.0)
    return B


def birlestir(L, ldur, dur_ms):
    """Alt TF mumlarından üst TF (epoch hizalı). Son, tamamlanmamış kovayı atar."""
    A = dict(t=[], o=[], h=[], l=[], c=[], v=[])
    cur = None
    for k in range(len(L['t'])):
        b = L['t'][k] // dur_ms * dur_ms
        if b != cur:
            cur = b
            A['t'].append(b)
            A['o'].append(L['o'][k])
            A['h'].append(L['h'][k])
            A['l'].append(L['l'][k])
            A['c'].append(L['c'][k])
            A['v'].append(L['v'][k] if 'v' in L else 0.0)
        else:
            A['h'][-1] = max(A['h'][-1], L['h'][k])
            A['l'][-1] = min(A['l'][-1], L['l'][k])
            A['c'][-1] = L['c'][k]
            if 'v' in L:
                A['v'][-1] += L['v'][k]
    if A['t'] and L['t'] and A['t'][-1] + dur_ms > L['t'][-1] + ldur:
        for x in A:
            A[x].pop()
    return A


def tf_ekle(bars, dur):
    for tf, kaynak_tf in BIRLESIK.items():
        if kaynak_tf in bars:
            bars[tf] = birlestir(bars[kaynak_tf], dur[kaynak_tf], dur[tf])
    return bars


def coin_bars(kaynak, sym, dur, now):
    return tf_ekle({tf: bars_from_rows(veri_cek(kaynak, sym, iv, ADET[iv]), dur[tf], now) for tf, iv, _ in TFLER}, dur)


def yerel_bars():
    """onchain-btc/data/klines_1h.csv → 1H, 4H, 1G, 1W (BTC spot; test için)."""
    p = os.path.join(KLASOR, "..", "onchain-btc", "data", "klines_1h.csv")
    H = dict(t=[], o=[], h=[], l=[], c=[])
    with open(p, encoding="utf-8") as f:
        next(f)
        for ln in f:
            a = ln.strip().split(",")
            H['t'].append(int(a[0]))
            for k, v in zip("ohlc", a[1:5]):
                H[k].append(float(v))

    def agg(dur_ms, origin):
        A = dict(t=[], o=[], h=[], l=[], c=[])
        cur = None
        for k in range(len(H['t'])):
            b = (H['t'][k] - origin) // dur_ms * dur_ms + origin
            if b != cur:
                cur = b
                for x in "tohlc":
                    A[x].append(b if x == "t" else H[x][k])
            else:
                A['h'][-1] = max(A['h'][-1], H['h'][k])
                A['l'][-1] = min(A['l'][-1], H['l'][k])
                A['c'][-1] = H['c'][k]
        return A
    pazartesi = 4 * 86400000   # 1970-01-05 Pazartesi
    return {"1H": H, "4H": agg(4 * H1, 0), "1G": agg(24 * H1, 0), "1W": agg(7 * 24 * H1, pazartesi)}


# ════════════════════════════════════════════════════════════════
# DEĞERLENDİRME (tek coin)
# ════════════════════════════════════════════════════════════════
def kapali(x, tf, z):
    """Gürültü filtresi (kullanıcı 16–17.12): 1H FVG · FVG 2. temas · BOS yok OB · yutansız OB bildirilmez. Endekslere uygulanmaz."""
    if isinstance(x, M3):
        return tf == "1H" or "2. temas" in z['tag']
    if isinstance(x, OBPOI):
        ad = z['ad'].split(" M3 ", 1)[1]
        yutansiz = ad.startswith(("OB+", "OB-")) and not ad[3:].startswith((" temiz", " tek yutan"))
        return "BOS yok" in ad or yutansiz
    return False


# 18.12 (kullanıcı): 1H sinyalleri kapalı (karmaşa). Yeniden açmak: repo değişkeni KAPALI_TF=yok
KAPALI_TF = [x.strip() for x in os.environ.get("KAPALI_TF", "1H").split(",") if x.strip()]


def _kapali_tf(o):
    tf = o.get("tf") or (o["metin"].split(" ", 1)[0] if o["tur"] == "yon" else None)
    return tf in KAPALI_TF


def tara(bars, dur, poi_tf=None, yon=False, trend=None):
    """1H geçmişini yürüt; olay: dict(t=1H mum açılışı, tur, yon, metin, fiyat[, uzak]).
    yon=True (endeksler): ayrıca her TF'de yapı dönüşü (MSS) olayı; trend dict'ine son yön yazılır."""
    poi_tf = poi_tf or POI_TF
    Hb = bars["1H"]
    mods = [[tf, B, [M3(B), RNG(B), OBPOI(B), LIK(B), M10(B), SD(B), OTE2(B)], 0, dur[tf]] for tf, B in bars.items() if tf in poi_tf]
    m7 = M7(bars["1G"], bars.get("1W"))
    touched, near, sent6 = set(), set(), set()
    # M9 son likidite alımı (TF mum no): {tf: {1: dip alındı, −1: tepe alındı}} → POI sinyaline "lik.✓" (son LQ_WIN mum)
    son_lq = {}
    olay = []
    onceki = {}

    def ekle(t0, tur, yon, metin, c, uzak=None, tf=None, acik=None, px=None, ad=None, tag="", ekler="", z=None):
        o = dict(t=t0, tur=tur, yon=yon, metin=yeni_ad(metin), fiyat=c, uzak=uzak, tf=tf, acik=acik or acik_bul(metin),
                 px=px, ad=yeni_ad(ad) if ad else None, tag=tag, ekler=ekler)
        if tur == "sinyal" and RESIM:
            # resim bağlamı: sinyal kutusu + o anki açık FVG'ler (tüm POI TF) + kurumsal seviyeler
            o['kutu'] = (z.get('ote_top', z['top']), z.get('ote_bot', z['bot']), z.get('zs')) if z else None
            o['kap'] = bool(z and 'bi' in z)        # TF mumu kapanışında gelen sinyal (dokunma değil)
            o['fvg'] = [(tf_, q['top'], q['bot'], q['d'], q['s']) for tf_, B_, ms_, j_, d_ in mods for q in
                        next((x_.Z for x_ in ms_ if isinstance(x_, M3)), [])]
            o['seviye'] = [(x_[0], x_[1], x_[3]) for x_ in m7.levels(t0) if x_[4] != 5]
        olay.append(o)

    def ote(ms, tf, d0, h, l):
        """POI sinyali + aynı TF'de M10 OTE bölgesi (aynı yön, iptal değil, bu 1H mumu değdi) → ' OTE✓'"""
        for x in ms:
            if isinstance(x, M10):
                for z in x.zones(tf):
                    if z['d'] == d0 and l <= z['top'] and h >= z['bot']:
                        return f" OTE✓ [{fmt(z['bot'])}–{fmt(z['top'])}]"
        return ""

    def lqtag(tf, d0, j):
        lq = son_lq.get(tf, {}).get(d0)
        return f" lik.✓ ({j - 1 - lq} mum önce)" if lq is not None and j - 1 - lq <= LQ_WIN else ""

    for n in range(1, len(Hb['t'])):
        t0 = Hb['t'][n]
        for m in mods:
            tf, B, ms, j, d = m
            while j < len(B['t']) and B['t'][j] + d <= t0:      # TF mumu kapandı → işle (Pine: [1])
                for x in ms:
                    x.step(j)
                j += 1
            m[3] = j
        h, l, c = Hb['h'][n], Hb['l'][n], Hb['c'][n]
        if yon:
            for tf, B, ms, j, d in mods:
                yt = ms[2].sw.t                                    # M5 swing motoru: 1 yükseliş · −1 düşüş
                if onceki.get(tf) in (1, -1) and yt != onceki[tf]:
                    ekle(t0, "yon", yt, f"{tf} M1 Zig Zag 1 yapısı {'YÜKSELİŞE ▲' if yt == 1 else 'DÜŞÜŞE ▼'} döndü (MSS)", c)
                onceki[tf] = yt
        ph, pl = Hb['h'][n - 1], Hb['l'][n - 1]
        for tf, B, ms, j, d in mods:
            if j < 3:
                continue
            son_lq[tf] = {k: v for k, v in ms[3].son.items() if v is not None}
            for x in ms:
                if hasattr(x, 'olaylar'):                          # M3 / M4: kendi TF mumunda sinyal
                    for z in x.olaylar(tf):
                        if z['key'] not in sent6:
                            sent6.add(z['key'])
                            if not yon and kapali(x, tf, z):
                                continue
                            if z.get('tur') == "iptal":       # 17.12: çalışmayan OB sinyali geri kazanımla iptal
                                ekle(t0, "iptal", z['d'], z['ad'] + _rng(z), c, tf=tf, px=z['top'], ad=z['ad'],
                                     tag=z['tag'] + " · sinyal " + _ts(z['sig_t']))
                                continue
                            poiT = getattr(x, 'poi', True) and not isinstance(x, LIK)
                            ek_ = lqtag(tf, z['d'], j) + ote(ms, tf, z['d'], h, l) + m7.ks(Hb, n, z['d']) if poiT else ""
                            ekle(t0, "sinyal", z['d'], z['ad'] + _rng(z) + z['tag'] + ek_,
                                 c, tf=tf, acik=z.get('acik'), px=z.get('px', z['top'] if z['d'] == 1 else z['bot']),
                                 ad=z['ad'], tag=z['tag'], ekler=ek_, z=z)
                    continue
                if not hasattr(x, 'zones'):
                    continue
                for z in x.zones(tf):
                    top, bot, d0, key = z['top'], z['bot'], z['d'], z['key']
                    # sinyal bölgesi: gövde (M5 24.11) ya da kutu · geçiş kuralı tüm kutuya göre
                    sT, sB = z.get('sigTop', top), z.get('sigBot', bot)
                    if not z.get('onlyNear') and l <= sT and h >= sB and key not in touched:
                        fromUp, fromDn = (pl >= sT, ph <= sB) if z.get('eqOut') else (pl > sT, ph < sB)
                        if fromUp or fromDn:
                            ok = (d0 == 1 and fromUp) or (d0 == -1 and fromDn)
                            if ok or z['anySide']:
                                touched.add(key)
                            # GEÇİŞ KURALI (22.11): giriş mumu karşı ucu da aştı (fitil yeter) → sinyal yok
                            if ok and z.get('thru') and (l < bot if d0 == 1 else h > top):
                                ok = False
                            if ok:
                                poi = z.get('poi', True)
                                ek_ = lqtag(tf, d0, j) + ote(ms, tf, d0, h, l) + m7.ks(Hb, n, d0) if poi else ""
                                ekle(t0, "sinyal", d0, z['ad'] + _rng(z) + z['tag'] + ek_, c, tf=tf,
                                     px=z.get('px', sT if d0 == 1 else sB), ad=z['ad'], tag=z['tag'], ekler=ek_, z=z)
                        continue
                    if key in touched or key in near:
                        continue
                    if d0 == 1 and sT < l <= sT * (1 + YAKLAS / 100):
                        near.add(key)
                        ekle(t0, "yakin", 1, z['ad'] + _rng(z) + z['tag'], c, (l - sT) / sT * 100, tf=tf)
                    elif d0 == -1 and sB * (1 - YAKLAS / 100) <= h < sB:
                        near.add(key)
                        ekle(t0, "yakin", -1, z['ad'] + _rng(z) + z['tag'], c, (sB - h) / sB * 100, tf=tf)
        s7 = [s for s in m7.bar(Hb, n) if s[3]]   # 17.12: sadece W%50 sinyal; diğer seviyeler KS✓ onayı
        if any(s[0] == 1 for s in s7) and any(s[0] == -1 for s in s7):
            ekle(t0, "sinyal", 0, "⚠ AL+SAT çelişki: " + " | ".join(s[1] for s in s7), c)
        else:
            for s in s7:
                ek = ""
                if s[3]:      # ★ W%50 POI (29.11): POI etiketleri — 1W TF lik.✓ / OTE✓ + diğer kurumsal seviyeler KS✓
                    for tf, B, ms, j, d in mods:
                        if tf == "1W":
                            ek += lqtag(tf, s[0], j) + ote(ms, tf, s[0], h, l)
                    ek += m7.ks(Hb, n, s[0], ex50=True)
                ekle(t0, "sinyal", s[0], s[1] + ek, c)
    if trend is not None:
        for tf, B, ms, j, d in mods:
            trend[tf] = dict(zz1=ms[2].sw.t, zz2=zigzag2(B, j))
    return olay


_YENI = (("M3 FVG", "M4 FVG"), ("M4 range", "M2 range"), ("M10 ZZ1 OTE", "M8 ZZ1 OTE"), ("M10 OTE", "M8 OTE"))


def yeni_ad(m):
    for a, b in _YENI:
        m = m.replace(a, b)
    return m


ACIK = {
    "FVG": ["Ne: FVG (imbalance) boşluğuna fiyat döndü (en fazla 2 temas).",
            "Bak: kırılım bacağında mı, fitille tamamen geçilmemiş mi, trend yönü; onay TF'sinde kırılım.",
            "Stop: boşluğun öbür ucunun ötesi · hedef: sonraki likidite."],
    "range": ["Ne: onaylı range'de uç bölge teması / sapma (deviation) dönüşü / EQ geçişi.",
              "Bak: 2 RH + 2 RL, EQ çalışıyor mu; range içi kararsız bölge → LTF onayı şart.",
              "Stop: deviation dibi / tepesi · hedef: önce EQ, sonra karşı uç."],
    "OTE": ["Ne: son zig zag bacağının 0,618–0,786 geri çekilme bölgesine (OTE) temas.",
            "Bak: tek başına işlem değil — bölgede OB / FVG var mı (+1 kalite).",
            "Stop: bacağın başlangıcının ötesi · hedef: bacağın ucu."],
    "M7": ["Ne: kurumsal seviyeye (W / M / Y açılış, PWH/PWL, W%50) temas.",
           "Bak: tek başına zayıf; başka bir POI ile çakışıyor mu (KS ✓).",
           "Stop: seviyenin / sinyal mumunun ötesi · hedef: sonraki seviye / likidite."],
}


def acik_bul(m):
    for k in ("FVG", "range", "OTE"):
        if " " + k in m:
            return ACIK[k]
    if "M7" in m or "W%50" in m:
        return ACIK["M7"]
    return None


def _rng(z):
    if z['top'] == z['bot']:                       # tek fiyat (09.12: aralık yok)
        return f" · {fmt(z['top'])}"
    return f" [{fmt(z['bot'])}–{fmt(z['top'])}]"


def _ts(t):
    return dt.datetime.fromtimestamp(t / 1000, TR).strftime("%d.%m.%Y %H:%M")


DOGRULA = {
    "M2": "uçta likidite alındı + içeri dönüş · sapma tek swing mi · range içi CHoCH (sen)",
    "M3": "OB taze mi · çıkış imbalance bıraktı mı · yanında FVG / likidite var mı",
    "M4": "FVG taze mi (kırılım bacağı) · tepesinde başka imbalance · stop yönünde dolmamış gap",
    "M5": "kutu HTF POI içinde mi · base mum sayısı · swing'e denk geliyorsa giriş fitil ucu",
    "M6": "alım mumu ters renk mi · alım sonrası OB / imbalance / yapı kırılımı · önde başka likidite",
    "M7": "seviye POI içinde mi · işlem yönünde ilk kurumsal seviye nerede",
    "M8": "OTE HTF yönünde mi · içinde OB / FVG / S-D var mı · kırılım mumu breakout mu",
    "M9": "tepesinde / dibinde imbalance · içinde çalışmayan ters OB / range · HTF (4H+) mi",
}


def _modul(o):
    m = re.search(r"\bM(\d)\b", (o.get('ad') or o['metin']))
    return "M" + m.group(1) if m else None


def _choch(tf, d):
    """İptal mesajındaki LTF CHoCH kuralları (hoca D11–D15 · Efloud §2, §5). d = beklenen yeni yön."""
    ltf = "15dk" if tf in ("1H", "4H") else "1H"
    if d == 1:
        swing, sahte, stop, sfp = ("son dibi yaptıran tepenin ÜSTÜNDE", "düşüşü başlatan ana arzın üstü",
                                   "süpürülen son dibin altı", "dip süpürme (SFP) / kaybedilen seviyenin geri alımı")
    else:
        swing, sahte, stop, sfp = ("son tepeyi yaptıran dibin ALTINDA", "yükselişi başlatan ana talebin altı",
                                   "süpürülen son tepenin üstü", "tepe süpürme (SFP) / kazanılan seviyenin geri kaybı")
    return "\n".join([
        f"LTF onay: {ltf} CHoCH",
        f"Hoca: {swing} en az 2 gövde kapanışı (fitil yetmez).",
        f"• Ara tepe / dip kırılımı sahte olabilir; asıl kırılım {sahte}.",
        f"• Stop: {stop.replace('süpürülen son', 'likiditeyi alan en uç')}.",
        f"Efloud: MSS / breaker / mitigation · {sfp}.",
        f"• Giriş kırılımdan sonraki geri çekilmede (pullback) · stop {stop}.",
        "• Onay oluşmazsa işlem yok.",
    ])


def _satir(o, sembol=""):
    if o['tur'] == "yon":
        return f"🧭 {o['metin']}"
    if o['tur'] == "sinyal":
        yon = {1: "🟢 AL", -1: "🔴 SAT"}.get(o['yon'], "⚪")
        yil = "★" * o.get('yildiz', 1)
        ad = o.get('ad') or re.sub(r"\s*\[[^\]]*\]", "", o['metin'])
        tf = o.get('tf') or ""
        ad = ad[len(tf) + 1:] if tf and ad.startswith(tf + " ") else ad
        px = o.get('px') if o.get('px') is not None else o['fiyat']
        sat = [" · ".join(x for x in (yon, sembol, tf, yil) if x), f"{ad} · {fmt(px)}"]
        notlar = [x.strip(" ·") for x in (o.get('tag') or "", o.get('ekler') or "") if x.strip(" ·")]
        notlar = [re.sub(r"\s*\[[^\]]*\]", "", x) for x in notlar]
        if notlar:
            sat.append("Not: " + " · ".join(notlar)[:90])
        if o.get('ek'):
            sat.append("\n" + o['ek'].replace("   ", ""))
        md = _modul(o)
        if md in DOGRULA:
            sat.append("\nDoğrula: " + DOGRULA[md])
        return "\n".join(sat)
    if o['tur'] == "iptal":
        tf = o.get('tf') or ""
        ad = o.get('ad') or o['metin']
        ad = ad[len(tf) + 1:] if tf and ad.startswith(tf + " ") else ad
        bek = "🟢 AL bekleniyor" if o['yon'] == 1 else "🔴 SAT bekleniyor"
        return "\n".join([" · ".join(x for x in ("⛔ SİNYAL İPTAL", sembol, tf, bek) if x), ad,
                          "Not: " + (o.get('tag') or "").strip(" ·"), "", _choch(tf, o['yon'])])
    ok = "↓ desteğe" if o['yon'] == 1 else "↑ dirence"
    return f"👀 YAKLAŞTI {ok} · {sembol} · {o['metin']} · %{o['uzak']:.2f} uzakta"


def _esc(x):
    return x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


ENDEKS_AD = ("TOTAL", "TOTAL2", "BTC.D", "USDT.D")


def ek_tf(H):
    """1H mumlarından 8H ve 12H (UTC 00:00 hizalı) — endeks bloğu için."""
    def agg(dur_ms):
        A = dict(t=[], o=[], h=[], l=[], c=[])
        cur = None
        for k in range(len(H['t'])):
            b = H['t'][k] // dur_ms * dur_ms
            if b != cur:
                cur = b
                for x in "tohlc":
                    A[x].append(b if x == "t" else H[x][k])
            else:
                A['h'][-1] = max(A['h'][-1], H['h'][k])
                A['l'][-1] = min(A['l'][-1], H['l'][k])
                A['c'][-1] = H['c'][k]
        # son (açık) mumu at: kapanmamış olabilir
        if A['t'] and A['t'][-1] + dur_ms > H['t'][-1] + H1:
            for x in "tohlc":
                A[x].pop()
        return A
    return {"8H": agg(8 * H1), "12H": agg(12 * H1)}


def endeks_yon(bars):
    """{tf: (ZZ1, ZZ2)} — ENDEKS_TF'lerde; 1 yükseliş · −1 düşüş · 0 belirsiz."""
    out = {}
    for tf in ENDEKS_TF:
        B = bars.get(tf)
        if not B or len(B['t']) < 3:
            continue
        s = Swing()
        for j in range(len(B['t'])):
            s.step(j, B['h'][j], B['l'][j], B['c'][j])
        out[tf] = (s.t, zigzag2(B, len(B['t']))[0])
    return out


FOREX_AD = ("EURUSD", "USDJPY", "GBPUSD", "USDCAD")
EK_AD = ("DXY", "ETH/BTC")
POI_ENDEKS = ("TOTAL", "USDT.D", "DXY")          # 09.12: endekslerde POI sadece bunlarda çalışır
SADECE_ZZ2 = ("TOTAL", "TOTAL2")          # 09.12: bunlarda sadece ZZ2 yönü (sinyalle aynı TF)


def endeks_blok(coin, o, eyon, e_poi, dur):
    """Coin sinyali altına piyasa bloğu (sadece etiket, eleme yok) — 09.12 kuralları:
    TF = sinyalin kendi TF'si. TOTAL / TOTAL2: sadece ZZ2 yönü · BTC.D / USDT.D: ZZ1 + ZZ2.
    Uyum (AL; SAT tersi): TOTAL ▲ · TOTAL2 ▲ · USDT.D ▼ · BTC.D: BTC'de ▲, altcoinde ▼ (BTC/altcoin ayrımı TOTAL2'de yok).
    Teyit: TOTAL / USDT.D kendi POI'sinde aynı TF'de uyumlu yönde sinyal verdiyse (en fazla TEYIT_MUM mum önce)."""
    d, tf = o['yon'], o['tf']
    btc = coin == "BTC"
    if coin in FOREX_AD:                                   # forex: sadece DXY (USD tabanlı çiftlerde aynı yön, diğerlerinde ters)
        want = {"DXY": d if coin.startswith("USD") else -d}
        adlar = ("DXY",)
    else:
        want = {"TOTAL": d, "TOTAL2": d, "BTC.D": d if btc else -d, "USDT.D": -d, "DXY": -d, "ETH/BTC": d}
        adlar = ENDEKS_AD + (("DXY",) if btc else EK_AD)   # ETH/BTC BTC sinyalinde anlamsız
    sat = [f"   🧭 Piyasa {tf}"]
    kisa = []
    puan, say = 0.0, 0
    for ad in adlar:
        y = eyon.get(ad)
        k = y.get(tf) if y else None
        if not k:
            continue
        if ad in SADECE_ZZ2:
            m, ic = (1 if k[1] == want[ad] else 0), _ok(k[1])
            puan += m
            sat.append(f"   {ad:<6} {ic}  {'✅' if m else '❌'}")
            kisa.append(f"{ad} {ic} {'✅' if m else '❌'}")
        else:
            m, ic = (k[0] == want[ad]) + (k[1] == want[ad]), _ok(k[0]) + _ok(k[1])
            puan += m / 2
            sat.append(f"   {ad:<6} {ic}  {'✅' if m == 2 else '◐' if m == 1 else '❌'}")
            kisa.append(f"{ad} {ic} {'✅' if m == 2 else '◐' if m == 1 else '❌'}")
        say += 1
    adim = dur.get(tf, H1)
    tey = []
    for ad, e in e_poi:
        if e.get('tf') != tf or ad not in POI_ENDEKS or ad not in want:
            continue
        if e['yon'] == want[ad] and o['t'] - TEYIT_MUM * adim <= e['t'] <= o['t']:
            n = (o['t'] - e['t']) // adim
            tey.append(f"✓ {ad} {tf} POI'de {'AL' if e['yon'] == 1 else 'SAT'} ({'aynı mum' if n == 0 else f'{n} mum önce'})")
    yildiz = 1
    if say and puan / say >= 0.75:
        yildiz = 3 if tey else 2
    if tey:
        sat.append("   " + " · ".join(dict.fromkeys(tey)))
    return "\n".join(sat), yildiz, kisa


def _ok(d):
    return "▲" if d == 1 else "▼" if d == -1 else "–"


def _yon_tablosu(trendler, fiyat):
    """Her endeks: <b>TOTAL</b> 2.090T / 4H ZZ1 ▼ ZZ2 ▲ · 1G … (HTML). ZZ1 = baştan ileri, ZZ2 = son 300 mumun ucundan."""
    sat = ["<i>ZZ1 = Zig Zag 1 (baştan) · ZZ2 = Zig Zag 2 (son 300 mumun ucundan)</i>"]
    for ad in ENDEKS_AD + ("DXY",):
        if ad not in trendler:
            continue
        tr = trendler[ad]
        px = fiyat.get(ad)
        parca = []
        for tf in YON_TF:
            x = tr.get(tf)
            if not x:
                continue
            z1, z2 = x['zz1'], x['zz2'][0]
            uyum = " ✅" if z1 == z2 and z1 != 0 else " ⚠️" if z1 and z2 else ""
            parca.append(f"{tf} ZZ1 {_ok(z1)} ZZ2 {_ok(z2)}{uyum}")
        sat.append(f"<b>{ad}</b> {_esc(fmt(px)) if px else ''}\n   " + " | ".join(parca))
    return "\n".join(sat)


def _coin_zz(tr):
    parca = []
    for tf in YON_TF:
        x = (tr or {}).get(tf)
        if not x:
            continue
        z1, z2 = x['zz1'], x['zz2'][0]
        uyum = " ✅" if z1 == z2 and z1 != 0 else " ⚠️" if z1 and z2 else ""
        parca.append(f"{tf} ZZ1 {_ok(z1)} ZZ2 {_ok(z2)}{uyum}")
    return " | ".join(parca)


def mesaj(olaylar, kaynak, sinir=3800, endeks=None, ctr=None):
    """olaylar: [(coin, olay)] → mum (saat) başına tek mesaj; coin başına grup; sinyaller önce. Uzunsa bölünür.
    endeks = (trendler, fiyatlar) → PİYASA YÖNÜ mesajı (HTML: kalın adlar + yön tablosu)."""
    by = {}
    for coin, o in olaylar:
        by.setdefault(o['t'], {}).setdefault(coin, []).append(o)
    out = []
    sira = {"yon": 0, "sinyal": 1, "iptal": 1, "yakin": 2}
    for t in sorted(by):
        if endeks:
            bas = f"🧭🧭 <b>PİYASA YÖNÜ</b> · {_ts(t)}–{_ts(t + H1)[-5:]} TR\n{_yon_tablosu(*endeks)}"
        else:
            bas = f"🕐 {_ts(t)}–{_ts(t + H1)[-5:]} TR · {len(by[t])} coin"
        bloklar = []
        coinler = sorted(by[t].items(), key=lambda kv: -sum(o['tur'] != "yakin" for o in kv[1]))
        for coin, os_ in coinler:
            os_ = sorted(os_, key=lambda o: sira[o['tur']])
            if endeks:
                bloklar.append("\n".join([f"\n<b>🧭 {coin}</b> · {_esc(fmt(os_[0]['fiyat']))}"] + [_esc(_satir(o, coin)) for o in os_]))
            else:
                bloklar.append("\n" + "\n\n".join(_satir(o, coin if coin in FOREX_AD else coin + "USDT") for o in os_))
        if endeks:
            son = "\n<i>(endeksler Binance + CoinGecko verisinden hesaplanır; TV değerlerinden biraz farklı olabilir)</i>"
        else:
            son = f"\n(veri: {kaynak} · POI TF: {', '.join(POI_TF)} · son karar SENİN)"
        cur = bas
        for b in bloklar:
            if len(cur) + len(b) + len(son) > sinir:
                out.append(cur + son)
                cur = bas + " (devam)"
            cur += "\n" + b
        out.append(cur + son)
    return out


# ════════════════════════════════════════════════════════════════
# BİLDİRİM
# ════════════════════════════════════════════════════════════════
def telegram(text, html=False):
    tok, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")
    if not tok or not chat:
        return False
    q = {"chat_id": chat, "text": text}
    if html:
        q["parse_mode"] = "HTML"
    data = urllib.parse.urlencode(q).encode()
    urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=data), timeout=20)
    return True


def ntfy(text, onemli=False):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return False
    if onemli:     # piyasa yönü: yüksek öncelik (ayrı ses / banner), pusula simgesi
        hd = {"Title": "YON - piyasa yonu (TOTAL / BTC.D / USDT.D)", "Tags": "compass,rotating_light", "Priority": "high"}
        for x, y in (("<b>", ""), ("</b>", ""), ("<i>", ""), ("</i>", ""), ("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")):
            text = text.replace(x, y)
    else:
        hd = {"Title": "PA tarayici", "Tags": "chart_with_upwards_trend"}
    req = urllib.request.Request(f"https://ntfy.sh/{urllib.parse.quote(topic)}", data=text.encode("utf-8"), headers=hd)
    urllib.request.urlopen(req, timeout=20)
    return True


def gonder(metinler, onemli=False):
    for m in metinler:
        kanallar = []
        for ad, fn in (("Telegram", lambda x: telegram(x, html=onemli)), ("ntfy", lambda x: ntfy(x, onemli))):
            try:
                if fn(m):
                    kanallar.append(ad)
            except Exception as e:  # noqa: BLE001
                print(f"⚠ {ad} hatası: {e}", file=sys.stderr)
        print(("✓ gönderildi: " + ", ".join(kanallar)) if kanallar else "⚠ hiçbir kanal tanımlı değil (TG_TOKEN/TG_CHAT, NTFY_TOPIC)")
        time.sleep(1)


# ════════════════════════════════════════════════════════════════
# RESİMLİ SİNYAL (17.12): resim + kısa caption (başlık · tek fiyat · piyasa uyumu · "bak" listesi · TV linki) + ✅/❌/➖
# ════════════════════════════════════════════════════════════════
MAX_RESIM = int(os.environ.get("MAX_RESIM", "40"))        # bir çalıştırmada en fazla resim (fazlası metin)
TV_ARALIK = {"1H": "60", "4H": "240", "8H": "480", "12H": "720", "1G": "D", "2G": "2D", "3G": "3D", "1W": "W"}


def tv_link(coin, tf):
    sym = f"FX:{coin}" if coin in FOREX_AD else f"BINANCE:{coin}USDT.P"
    return f"https://www.tradingview.com/chart/?symbol={sym}&interval={TV_ARALIK.get(tf, '60')}"


def sinyal_id(coin, o):
    ham = f"{coin}|{o.get('tf')}|{o['t']}|{o.get('ad') or o['metin']}|{o.get('px')}"
    return hashlib.md5(ham.encode()).hexdigest()[:8]


def caption(coin, o, sid):
    """Kısa: başlık, ad + tek fiyat, kısa not, piyasa uyumu, 'bak' listesi (en çok 3), TV linki."""
    tf = o.get('tf') or "4H"
    sembol = coin if coin in FOREX_AD else coin + "USDT"
    yon = {1: "🟢 AL", -1: "🔴 SAT"}.get(o['yon'], "⚪")
    ad = o.get('ad') or re.sub(r"\s*\[[^\]]*\]", "", o['metin'])
    ad = ad[len(tf) + 1:] if ad.startswith(tf + " ") else ad
    px = o.get('px') if o.get('px') is not None else o['fiyat']
    sat = [_esc(" · ".join((yon, sembol, tf, "★" * o.get('yildiz', 1)))), f"<b>{_esc(ad)}</b> · {_esc(fmt(px))}"]
    notlar = [re.sub(r"\s*\[[^\]]*\]", "", x.strip(" ·")) for x in (o.get('tag') or "", o.get('ekler') or "") if x.strip(" ·")]
    if notlar:
        sat.append(_esc(" · ".join(notlar)[:90]))
    if o.get('uyum'):
        sat.append("🧭 " + _esc(" · ".join(o['uyum'])))
    md = _modul(o)
    if md in DOGRULA:
        sat.append("👁 Bak: " + _esc(" · ".join(DOGRULA[md].split(" · ")[:3])))
    sat.append(f'<a href="{tv_link(coin, tf)}">📈 TradingView</a> · #{sid}')
    return "\n".join(sat)[:1000]


def resimli_isle(yeni, bars_by, dur, kuru=False):
    """(coin, olay) listesi → resimli gönder. Dönen: (resimle gidenler, resimsiz kalanlar → metin)."""
    import tempfile
    import resim
    import tgfoto
    adaylar = sorted([x for x in yeni if x[1]['tur'] == "sinyal" and x[1]['yon'] in (1, -1) and 'fvg' in x[1]], key=lambda x: x[1]['t'])
    gidenler, kalan = [], [x for x in yeni if x not in adaylar]
    klasor = os.path.join(KLASOR, "resim-cikti") if kuru else tempfile.mkdtemp()
    os.makedirs(klasor, exist_ok=True)
    for k, (coin, o) in enumerate(adaylar):
        if k >= MAX_RESIM:
            kalan.append((coin, o))
            continue
        sid = sinyal_id(coin, o)
        yol = os.path.join(klasor, f"{coin}_{o.get('tf') or '4H'}_{sid}.png")
        try:
            sembol = coin if coin in FOREX_AD else coin + "USDT"
            if not resim.yap(o, bars_by[coin], dur, sembol, yol):
                raise RuntimeError("yetersiz mum")
            cap = caption(coin, o, sid)
            if kuru:
                print(f"[resim] {yol}\n{cap}\n")
                gidenler.append((coin, o))
                continue
            bilgi = dict(coin=coin, tf=o.get('tf') or "4H", modul=_modul(o) or "", yon="AL" if o['yon'] == 1 else "SAT",
                         fiyat=o.get('px') if o.get('px') is not None else o['fiyat'], zaman=_ts(o['t']), metin=o['metin'][:120])
            if tgfoto.foto_gonder(yol, cap, sid, bilgi) is None:
                raise RuntimeError("Telegram tanımlı değil")
            gidenler.append((coin, o))
            time.sleep(3.2)                              # Telegram: grupta dakikada ~20 mesaj
        except Exception as e:  # noqa: BLE001
            print(f"⚠ resim gönderilemedi ({coin} {o.get('tf')}): {e}", file=sys.stderr)
            kalan.append((coin, o))
    return gidenler, kalan


# ════════════════════════════════════════════════════════════════
# ANA
# ════════════════════════════════════════════════════════════════
def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    now = int(time.time() * 1000)
    dur = {tf: m * 60000 for tf, _, m in TFLER}
    dur.update(DUR_EK)
    mod = argv[0] if argv else ""

    if mod == "--yerel":
        bars = yerel_bars()
        a = int(dt.datetime.fromisoformat(argv[1]).replace(tzinfo=TR).timestamp() * 1000)
        b = int(dt.datetime.fromisoformat(argv[2]).replace(tzinfo=TR).timestamp() * 1000)
        ol = [("BTC", o) for o in tara(bars, dur) if a <= o['t'] < b]
        print("\n\n".join(mesaj(ol, "yerel BTC spot CSV")) or "olay yok")
        return

    t_bas = time.time()
    kaynak, syms = kaynak_sec()
    piyasa = cg_markets()
    coinler = coin_listesi(syms, piyasa)
    if ENDEKS and "BTC" not in [c[0] for c in coinler]:
        coinler = [("BTC", "BTCUSDT", 1, None)] + coinler
    if not os.environ.get("COINLER") and piyasa:
        with open(COIN_YEDEK, "w", encoding="utf-8") as f:     # sonraki CoinGecko hatası için yedek
            json.dump([c[0] for c in coinler], f)
    print(f"Kaynak: {kaynak[2]} · {len(coinler)} coin: {', '.join(c[0] for c in coinler)}")

    tum, son, hata, tum_bars, katlar, ctrend = [], None, [], {}, {}, {}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        isler = {ex.submit(coin_bars, kaynak, sym, dur, now): (coin, sym, kat, px) for coin, sym, kat, px in coinler}
        for fut in cf.as_completed(isler):
            coin, sym, kat, px = isler[fut]
            try:
                bars = fut.result()
                if len(bars["1H"]['t']) < 50:
                    continue
                if px and abs(bars["1H"]['c'][-1] / px - 1) > 0.25:     # aynı kısaltma, farklı coin
                    hata.append(f"{coin}: fiyat uyuşmuyor (CoinGecko {fmt(px)} / {sym} {fmt(bars['1H']['c'][-1])})")
                    continue
                son = max(son or 0, bars["1H"]['t'][-1])
                tum_bars[coin], katlar[coin] = bars, kat
                ctr_ = {}
                for o in tara(bars, dur, trend=ctr_):
                    tum.append((coin, o))
                ctrend[coin] = ctr_
            except Exception as e:  # noqa: BLE001
                hata.append(f"{coin}: {e}")
    print(f"⏱ coinler tarandı: {time.time() - t_bas:.0f} sn", file=sys.stderr)
    if hata:
        print("⚠ atlanan coinler: " + " | ".join(hata), file=sys.stderr)
    if son is None:
        raise RuntimeError("Hiç coin taranamadı")

    # ── piyasa yönü: TOTAL / TOTAL2 / BTC.D / USDT.D
    yon_ol, trendler, efiyat, eyon, e_poi = [], {}, {}, {}, []
    if ENDEKS and piyasa:
        try:
            gl = cg_global()
            if not gl:
                raise RuntimeError("CoinGecko toplam piyasa değeri yok")
            toplam = gl["total"]
            arz, btc_mcap = {}, None
            for c in piyasa:
                sb = (c.get("symbol") or "").upper()
                if sb in tum_bars and sb not in arz and c.get("circulating_supply"):
                    arz[sb] = (c["circulating_supply"], katlar[sb])
                    if sb == "BTC":
                        btc_mcap = c.get("market_cap")
            stb = stabil_veri(piyasa)
            if btc_mcap:
                arz["BTC"] = (btc_mcap / tum_bars["BTC"]["1H"]['c'][-1], 1)     # CoinGecko BTC değeriyle tutarlı
                eb = endeks_bars(tum_bars, arz, btc_mcap, toplam, stb)
                for ad in ENDEKS_AD:
                    if ad in eb:
                        for tf_, B_ in ek_tf(eb[ad]["1H"]).items():     # kaynak TF'den gelmediyse 1H'den doldur
                            eb[ad].setdefault(tf_, B_)
                        tr = {}
                        # POI olayları: mesajda POI_TF; karar TF teyidi için 8H / 12H de taranır
                        for o in tara(eb[ad], dur, poi_tf=sorted(set(POI_TF)), yon=True, trend=tr):
                            if o['tur'] == "yon" and any(o['metin'].startswith(x + " ") for x in POI_TF):
                                yon_ol.append((ad, o))
                            elif o['tur'] != "yon" and ad in POI_ENDEKS and o.get('tf') in POI_TF:
                                yon_ol.append((ad, o))
                            if o['tur'] == "sinyal" and ad in POI_ENDEKS:
                                e_poi.append((ad, o))
                        trendler[ad] = tr
                        eyon[ad] = endeks_yon(eb[ad])
                        efiyat[ad] = eb[ad]["1H"]['c'][-1]
                cgp = gl["pct"]
                print("Endeks (şimdi): " + " · ".join(f"{a} {fmt(efiyat[a])}" for a in efiyat)
                      + f" | CoinGecko: toplam {fmt(toplam)} · BTC.D {cgp['btc']:.2f} · USDT.D {cgp.get('usdt', 0):.2f}")
        except Exception as e:  # noqa: BLE001
            print(f"⚠ endeksler hesaplanamadı: {e}", file=sys.stderr)

    print(f"⏱ endeksler hazır: {time.time() - t_bas:.0f} sn", file=sys.stderr)
    # ── DXY + forex (yfinance) + ETH/BTC (Binance spot)
    fx_tum, fx = [], {}
    try:
        fx = forex_bars(now, dur, birlestir)
        if "DXY" in fx:
            B_ = fx["DXY"]
            tr = {}
            for o in tara(B_, dur, poi_tf=sorted(set(POI_TF)), yon=True, trend=tr):
                if o['tur'] == "yon" and any(o['metin'].startswith(x + " ") for x in POI_TF):
                    yon_ol.append(("DXY", o))
                elif o['tur'] != "yon" and o.get('tf') in POI_TF:
                    yon_ol.append(("DXY", o))
                if o['tur'] == "sinyal":
                    e_poi.append(("DXY", o))
            trendler["DXY"] = tr
            eyon["DXY"] = endeks_yon(B_)
            efiyat["DXY"] = B_["1H"]['c'][-1]
        for pr in FOREX_AD:
            if pr in fx:
                ctr_ = {}
                for o in tara(fx[pr], dur, trend=ctr_):
                    fx_tum.append((pr, o))
                ctrend[pr] = ctr_
        print(f"Forex: {', '.join(k for k in fx)}")
    except Exception as e:  # noqa: BLE001
        print(f"⚠ forex hesaplanamadı: {e}", file=sys.stderr)
    try:
        spot = ("https://data-api.binance.vision", "/api/v3", "Binance spot")
        eb_ = tf_ekle({tf: bars_from_rows(veri_cek(spot, "ETHBTC", iv, ADET[iv]), dur[tf], now) for tf, iv, _ in TFLER}, dur)
        eyon["ETH/BTC"] = endeks_yon(eb_)
    except Exception as e:  # noqa: BLE001
        print(f"⚠ ETH/BTC alınamadı: {e}", file=sys.stderr)
    tum += fx_tum
    bars_by = dict(tum_bars)
    bars_by.update(fx)
    print(f"⏱ forex + ETH/BTC hazır: {time.time() - t_bas:.0f} sn", file=sys.stderr)

    # ── coin sinyallerine endeks bloğu (sadece etiket; eleme yok)
    if eyon:
        saat_ek = (int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 24) if mod == "--son" else 24
        ek_bas = son - (max(saat_ek, 24) + 1) * H1               # hız: piyasa bloğu sadece gösterilecek pencere için
        for coin, o in tum:
            if o['t'] > ek_bas and o['tur'] == "sinyal" and o.get('tf') and o['yon'] in (1, -1):
                o['ek'], o['yildiz'], o['uyum'] = endeks_blok(coin, o, eyon, e_poi, dur)

    if mod == "--son":
        saat = int(argv[1]) if len(argv) > 1 else 24
        sy = [x for x in yon_ol if x[1]['t'] > son - saat * H1]
        sec = [x for x in tum if x[1]['t'] > son - saat * H1]
        print("\n\n".join(mesaj(sy, kaynak[2], endeks=(trendler, efiyat)) + mesaj(sec, kaynak[2], ctr=ctrend)) or "olay yok")
        print(f"\n[{len(sy)} endeks + {len(sec)} coin olayı · {time.time() - t_bas:.0f} sn]")
        return

    durum = {}
    if os.path.exists(DURUM):
        with open(DURUM, encoding="utf-8") as f:
            durum = json.load(f)
    bas = max(durum.get("son_mum", son - H1), son - 24 * H1)    # en fazla son 24 saat (GitHub zamanlaması 9-13 saat gecikebiliyor)
    yeni_y = [x for x in yon_ol if bas < x[1]['t'] <= son]
    yeni = [x for x in tum if bas < x[1]['t'] <= son]
    # 18.12 (kullanıcı): kapalı TF sinyalleri gönderilmez (hesaplar yine yapılır)
    yeni_y = [x for x in yeni_y if not _kapali_tf(x[1])]
    yeni = [x for x in yeni if not _kapali_tf(x[1])]
    m_y = mesaj(yeni_y, kaynak[2], endeks=(trendler, efiyat))
    if RESIM and mod != "--kuru" and os.environ.get("TG_TOKEN"):
        try:
            import tgfoto
            print(f"✓ Telegram cevapları işlendi: {tgfoto.cevaplari_isle()}")
        except Exception as e:  # noqa: BLE001
            print(f"⚠ Telegram cevapları okunamadı: {e}", file=sys.stderr)
    resimli, kalan = ([], yeni)
    if RESIM:
        resimli, kalan = resimli_isle(yeni, bars_by, dur, kuru=(mod == "--kuru"))
    m_c = mesaj(kalan, kaynak[2], ctr=ctrend)
    print(f"Son kapanan 1H mumu: {_ts(son)}–{_ts(son + H1)[-5:]} TR · yeni: {len(yeni_y)} endeks + {len(yeni)} coin olayı · {time.time() - t_bas:.0f} sn")
    if m_y or m_c:
        print("\n\n".join(m_y + m_c))
        if mod != "--kuru":
            gonder(m_y, onemli=True)
            gonder(m_c)
            for m in mesaj(resimli, kaynak[2], ctr=ctrend):        # resimle giden sinyaller ntfy'ye metin olarak
                try:
                    ntfy(m)
                except Exception as e:  # noqa: BLE001
                    print(f"⚠ ntfy hatası: {e}", file=sys.stderr)
    if mod != "--kuru":
        with open(DURUM, "w", encoding="utf-8") as f:
            json.dump({"son_mum": son, "zaman": _ts(now)}, f)


if __name__ == "__main__":
    main(sys.argv[1:])
