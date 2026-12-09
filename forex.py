"""
forex.py — forex pariteleri + DXY verisi (yfinance, 1H'den). 09.12.2026.
Pariteler: EURUSD · USDJPY · GBPUSD · USDCAD · DXY (DX-Y.NYB). Tüm TF'ler 1H mumlarından epoch (UTC) hizalı birleştirilir.
Not: günlük / 2G / 3G mumlar UTC 00:00 hizalı (broker kapanışı 22:00 UTC'den farklı olabilir).
"""
import time

TICKER = {"EURUSD": "EURUSD=X", "USDJPY": "USDJPY=X", "GBPUSD": "GBPUSD=X", "USDCAD": "USDCAD=X", "DXY": "DX-Y.NYB"}
H1 = 3600 * 1000


def _bars_1h(ticker, now_ms):
    import yfinance as yf
    d = yf.download(ticker, period="730d", interval="1h", progress=False, auto_adjust=False)
    if d is None or len(d) == 0:
        return None
    if getattr(d.columns, "nlevels", 1) > 1:
        d.columns = d.columns.get_level_values(0)
    B = dict(t=[], o=[], h=[], l=[], c=[], v=[])
    for ts, r in d.iterrows():
        t = int(ts.timestamp() * 1000)
        if t + H1 > now_ms:                     # kapanmamış mum
            continue
        o, h, l, c = (float(r[x]) for x in ("Open", "High", "Low", "Close"))
        if o != o or h != h or l != l or c != c:   # NaN
            continue
        B['t'].append(t)
        B['o'].append(o)
        B['h'].append(h)
        B['l'].append(l)
        B['c'].append(c)
        B['v'].append(0.0)
    return B


def forex_bars(now_ms, dur, birlestir, adlar=None):
    """{ad: {tf: bars}} — 1H, 4H, 8H, 12H, 1G, 2G, 3G."""
    out = {}
    for ad in (adlar or TICKER):
        try:
            B1 = _bars_1h(TICKER[ad], now_ms)
        except Exception as e:  # noqa: BLE001
            print(f"⚠ forex {ad}: {e}")
            continue
        if not B1 or len(B1['t']) < 200:
            continue
        tf = {"1H": B1}
        for ad_tf, kaynak in (("4H", "1H"), ("8H", "1H"), ("12H", "1H"), ("1G", "1H"), ("2G", "1G"), ("3G", "1G")):
            tf[ad_tf] = birlestir(tf[kaynak], dur[kaynak], dur[ad_tf])
        out[ad] = tf
        time.sleep(0.3)
    return out
