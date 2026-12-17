"""Sinyal resmi (17.12.2026): sinyal TF'sinde ~100 mum + sinyalin kutusu + ilişkili FVG'ler + kurumsal seviyeler.
Kullanım: resim.yap(olay, bars, dur, sembol, yol)  (olay: tara() çıktısı, RESIM=1 ile bağlamlı)."""
import bisect
import datetime as dt

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

TR = dt.timezone(dt.timedelta(hours=3))
H1 = 3600 * 1000
SIRA = ["1H", "4H", "8H", "12H", "1G", "2G", "3G", "1W"]
BG, FG, GRID = "#131722", "#d1d4dc", "#2a2e39"
YESIL, KIRMIZI = "#26a69a", "#ef5350"


def _fmt(p):
    if p >= 1000:
        return f"{p:,.0f}"
    if p >= 10:
        return f"{p:.2f}"
    if p >= 1:
        return f"{p:.3f}"
    return f"{p:.5f}".rstrip("0")


def _mumlar(o, bars, dur):
    """(zaman, açılış, tepe, dip, kapanış) listesi; son eleman formasyonda olabilir (dokunma sinyali)."""
    tf = o.get('tf') or "4H"
    B, Hb, d = bars[tf], bars["1H"], dur[tf]
    t0 = o['t']
    n = 0
    while n < len(B['t']) and B['t'][n] + d <= t0 + (H1 if o.get('kap') else 0):
        n += 1
    # kapanış sinyali: t0'da kapanan son TF mumu · dokunma sinyali: kapanmışlar + formasyondaki mum
    if o.get('kap'):
        n = 0
        while n < len(B['t']) and B['t'][n] + d <= t0:
            n += 1
    K = [(B['t'][k], B['o'][k], B['h'][k], B['l'][k], B['c'][k]) for k in range(n)]
    if not o.get('kap') and K:
        bas = K[-1][0] + d
        ids = [k for k in range(len(Hb['t'])) if bas <= Hb['t'][k] <= t0]
        if ids:
            K.append((bas, Hb['o'][ids[0]], max(Hb['h'][k] for k in ids), min(Hb['l'][k] for k in ids), Hb['c'][ids[-1]]))
    return tf, K


def yap(o, bars, dur, sembol, yol, adet=80):
    tf, K = _mumlar(o, bars, dur)
    if len(K) < 10:
        return False
    K = K[-adet:]
    T = [k[0] for k in K]
    yon = o['yon']
    px = o.get('px') if o.get('px') is not None else o['fiyat']
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=110)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    lo, hi = min(k[3] for k in K), max(k[2] for k in K)
    kut0 = o.get('kutu')
    ekle_ = [px] + ([kut0[0], kut0[1]] if kut0 else [])
    lo, hi = min([lo] + ekle_), max([hi] + ekle_)      # sinyal fiyatı / kutu her zaman görünsün
    pad = (hi - lo) * 0.06
    ylo, yhi = lo - pad, hi + pad
    sag = len(K) + 7

    # ilişkili FVG'ler (sinyal TF ve üstü) — sinyalin kendi kutusu hariç, en yakın 2
    kut = o.get('kutu')
    fv = []
    for ftf, top, bot, d, s in o.get('fvg') or []:
        if ftf not in SIRA or SIRA.index(ftf) < SIRA.index(tf if tf in SIRA else "1H"):
            continue
        if kut and abs(top - kut[0]) < 1e-12 * max(1, top) and abs(bot - kut[1]) < 1e-12 * max(1, top):
            continue
        if top < ylo or bot > yhi:
            continue
        gap = max(bot - px, px - top, 0)          # sinyal fiyatına uzaklık (kutuya değiyorsa 0)
        if gap > px * 0.04:
            continue
        fv.append((gap, ftf, top, bot, d, s))
    for q, (_, ftf, top, bot, d, s) in enumerate(sorted(fv)[:2]):
        x0 = max(0, bisect.bisect_left(T, s) - 1) if s else 0
        ax.add_patch(Rectangle((x0 - 0.5, bot), sag - x0, top - bot, fc=("#2962ff" if d == 1 else "#ab47bc"), alpha=0.18, ec="none", zorder=1))
        ax.text(sag - 0.3 - q * 14, top, f"{ftf} FVG{'+' if d == 1 else '-'}", color=FG, fontsize=8, va="bottom", ha="right", zorder=6)

    # kurumsal seviyeler — sinyal fiyatına en yakın 3
    sv = sorted([(abs(p - px), ad, p) for ad, p, kd in o.get('seviye') or [] if ylo <= p <= yhi and abs(p - px) <= px * 0.03])[:3]
    for q, (_, ad, p) in enumerate(sv):
        w50 = "W%50" in ad
        ax.axhline(p, color="#ffb300" if w50 else "#90a4ae", lw=1.1, ls="--" if not w50 else "-", alpha=0.9, zorder=2)
        ax.text(q * len(K) * 0.27, p, f" {ad.replace('★ ', '')} {_fmt(p)}", color="#ffb300" if w50 else "#b0bec5", fontsize=8, va="bottom", ha="left", zorder=6)

    # sinyal kutusu
    if kut:
        top, bot, zs = kut
        if zs and zs > 1e11:
            x0 = max(0, bisect.bisect_left(T, zs) - 1)
        elif zs is not None:
            x0 = 0
        else:
            x0 = max(0, len(K) - 14)
        if top - bot < (hi - lo) * 0.004:
            ax.hlines(top, x0 - 0.5, sag - 0.5, colors="#ffeb3b", lw=1.8, zorder=3)
        else:
            ax.add_patch(Rectangle((x0 - 0.5, bot), sag - x0, top - bot, fc="#ffeb3b", alpha=0.22, ec="#ffeb3b", lw=1, zorder=2))

    if kut and 'OTE' in (o.get('ad') or ''):
        ax.text(len(K) * 0.01, kut[0], " OTE 0.618–0.786 (0.705)", color="#ffeb3b", fontsize=8, va="bottom", ha="left", zorder=6)

    # mumlar
    for i, (t, op, h, l, c) in enumerate(K):
        r = YESIL if c >= op else KIRMIZI
        ax.vlines(i, l, h, color=r, lw=1, zorder=4)
        ax.add_patch(Rectangle((i - 0.35, min(op, c)), 0.7, max(abs(c - op), (hi - lo) * 0.0008), fc=r, ec=r, zorder=5))

    # sinyal oku
    i = len(K) - 1
    renk = YESIL if yon == 1 else KIRMIZI if yon == -1 else "#bbbbbb"
    if yon:
        ax.annotate("", xy=(i, px), xytext=(i, px - (hi - lo) * 0.10 * yon),
                    arrowprops=dict(arrowstyle="-|>", color="#ffffff", lw=2), zorder=8)
    ax.axhline(px, color=renk, lw=0.8, ls=":", zorder=3)
    ax.text(sag - 0.3, px, f" {_fmt(px)} ", color="white", fontsize=8, va="center", ha="right", zorder=9,
            bbox=dict(boxstyle="round,pad=0.2", fc=renk, ec="none"))

    ax.set_xlim(-1, sag)
    ax.set_ylim(ylo, yhi)
    ax.yaxis.tick_right()
    ax.tick_params(colors=FG, labelsize=8)
    ax.grid(color=GRID, lw=0.5)
    for sp in ax.spines.values():
        sp.set_color(GRID)
    ax.set_xticks(range(0, len(K), max(1, len(K) // 8)))
    ax.set_xticklabels([dt.datetime.fromtimestamp(T[k] / 1000, TR).strftime("%d.%m %H:%M" if tf in ("1H", "4H", "8H", "12H") else "%d.%m.%y") for k in ax.get_xticks().astype(int)], rotation=0)
    ad = o.get('ad') or o['metin']
    ad = ad[len(tf) + 1:] if ad.startswith(tf + " ") else ad
    yn = {1: "AL", -1: "SAT"}.get(yon, "")
    ax.set_title(f"{sembol} · {tf} · {yn} · {ad}", color=FG, fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(yol, facecolor=BG)
    plt.close(fig)
    return True
