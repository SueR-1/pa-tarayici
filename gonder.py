"""tara.mjs'nin yazdığı cikti.json'daki sinyalleri resimli gönderir (✅ ❌ ➖ + değerlendirme kaydı: tgfoto).
  python gonder.py          → Telegram / ntfy'ye gönder, gonderilen.json'a yaz
  python gonder.py --kuru   → gönderme; resimleri resim-cikti/ klasörüne çiz"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

import tgfoto

KOK = os.path.dirname(os.path.abspath(__file__))
CIKTI = os.path.join(KOK, "cikti.json")
DURUM = os.path.join(KOK, "gonderilen.json")
TR = dt.timezone(dt.timedelta(hours=3))


def ciz(o, yol):
    B = o["mumlar"]                      # [t, o, h, l, c]
    x_of = {b[0]: i for i, b in enumerate(B)}
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=110)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")
    for i, (_, op, hi, lo, cl) in enumerate(B):
        renk = "#26a69a" if cl >= op else "#ef5350"
        ax.vlines(i, lo, hi, color=renk, linewidth=0.8)
        ax.add_patch(Rectangle((i - 0.35, min(op, cl)), 0.7, abs(cl - op) or (hi - lo) * 0.02 or 1e-12, color=renk))
    lo, hi = min(b[3] for b in B), max(b[2] for b in B)
    for ad, renk, kalin in (("ara", "#787b86", 0.9), ("ana", "#2962ff", 1.8)):
        nok = [(x_of[t], p) for t, p in o.get(ad, []) if t in x_of]
        if len(nok) > 1:
            ax.plot(*zip(*nok), color=renk, linewidth=kalin, label=f"{ad.upper()} swing")
    renk = "#4caf50" if o["yon"] == "AL" else "#ff5252"
    ax.axhline(o["fiyat"], color=renk, linestyle="--", linewidth=1.2)
    ax.text(len(B) + 1, o["fiyat"], o["fiyat_yazi"], color=renk, fontsize=9, va="center")
    r = o.get("range")                  # OB RANGE: RH / EQ / RL
    if r:
        for ad, cizgi in (("RH", "#ffb74d"), ("EQ", "#9e9e9e"), ("RL", "#ffb74d")):
            v = r[ad.lower()]
            ax.axhline(v, color=cizgi, linestyle=":", linewidth=1)
            ax.text(-1.5, v, ad, color=cizgi, fontsize=8, va="bottom")
    sx = max((i for i, b in enumerate(B) if b[0] <= o["t"]), default=len(B) - 1)
    pay = (hi - lo) * 0.05
    y = B[sx][3] - pay if o["yon"] == "AL" else B[sx][2] + pay
    ax.scatter([sx], [y], marker="^" if o["yon"] == "AL" else "v", s=130, color=renk, zorder=5)
    ax.set_xlim(-2, len(B) + 10)
    ax.set_ylim(min(lo, o["fiyat"]) - 2 * pay, max(hi, o["fiyat"]) + 2 * pay)
    adim = max(1, len(B) // 6)
    ax.set_xticks(range(0, len(B), adim))
    ax.set_xticklabels([dt.datetime.fromtimestamp(B[i][0] / 1000, TR).strftime("%d.%m.%y") for i in range(0, len(B), adim)])
    ax.tick_params(colors="#b2b5be", labelsize=8)
    for s in ax.spines.values():
        s.set_color("#2a2e39")
    ax.yaxis.tick_right()
    ax.set_title(o["baslik"], color="#d1d4dc", fontsize=11, loc="left")
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="upper left", fontsize=8, facecolor="#131722", edgecolor="#2a2e39", labelcolor="#d1d4dc")
    fig.tight_layout()
    fig.savefig(yol, facecolor=fig.get_facecolor())
    plt.close(fig)


def metin_gonder(o):
    tok, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")
    dugme = {"inline_keyboard": [[{"text": t, "callback_data": f"v|{o['sid']}|{k}"} for t, k in (("✅", "o"), ("❌", "y"), ("➖", "g"))]]}
    tgfoto._istek("sendMessage", dict(chat_id=chat, text=o["caption"], parse_mode="HTML", reply_markup=json.dumps(dugme)))


def ntfy(text):
    konu = os.environ.get("NTFY_TOPIC")
    if konu:
        req = urllib.request.Request(f"https://ntfy.sh/{urllib.parse.quote(konu)}", data=text.encode("utf-8"),
                                     headers={"Title": "PA tarayici", "Tags": "chart_with_upwards_trend"})
        urllib.request.urlopen(req, timeout=20)


def main():
    kuru = "--kuru" in sys.argv
    with open(CIKTI, encoding="utf-8") as f:
        liste = json.load(f)
    klasor = os.path.join(KOK, "resim-cikti") if kuru else tempfile.mkdtemp()
    os.makedirs(klasor, exist_ok=True)
    if not kuru and not (os.environ.get("TG_TOKEN") and os.environ.get("TG_CHAT")):
        print("TG_TOKEN / TG_CHAT yok: gönderilmedi")
        return
    try:
        with open(DURUM, encoding="utf-8") as f:
            durum = json.load(f)
    except Exception:  # noqa: BLE001
        durum = {}
    n, hata = 0, 0
    for o in liste:
        yol = os.path.join(klasor, f"{o['sid']}.png")
        try:
            try:
                ciz(o, yol)
            except Exception as e:  # noqa: BLE001
                print(f"resim çizilemedi ({o['coin']} {o['tf']}): {type(e).__name__}")
                yol = None
            if kuru:
                n += 1
                continue
            for deneme in range(3):
                try:
                    if yol:
                        tgfoto.foto_gonder(yol, o["caption"], o["sid"], o["bilgi"])
                    else:
                        metin_gonder(o)
                    break
                except urllib.error.HTTPError as e:          # 429: bekle, yeniden dene
                    if e.code != 429 or deneme == 2:
                        raise
                    time.sleep(35)
            for sid in o.get("sidler", [o["sid"]]):   # birleşen sinyallerin hepsi gönderildi sayılır
                durum[sid] = int(time.time() * 1000)
            n += 1
            time.sleep(1.5)
        except Exception as e:  # noqa: BLE001  (hata metninde token olabilir: yalnız türü yazılır)
            hata += 1
            print(f"gönderilemedi ({o['coin']} {o['tf']}): {type(e).__name__}")
    print(f"{'çizildi' if kuru else 'gönderildi'}: {n} · hata: {hata}")
    if not kuru:
        with open(DURUM, "w", encoding="utf-8") as f:
            json.dump(durum, f)
        if n:
            try:
                ntfy(f"{n} yeni sinyal\n" + "\n".join(f"{o['yon']} {o['coin']} {o['tf']} {o['bilgi']['modul']}" for o in liste[:15]))
            except Exception as e:  # noqa: BLE001
                print(f"ntfy: {type(e).__name__}")


if __name__ == "__main__":
    main()
