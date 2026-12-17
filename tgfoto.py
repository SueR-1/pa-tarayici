"""Telegram: resimli sinyal (sendPhoto + ✅/❌/➖ butonları) ve değerlendirme kaydı (17.12.2026).
Kayıtlar veri/ klasöründe (workflow repoya yazar): sinyal_kayit.json · degerlendirme.csv · tg_offset.txt
Butonlar saatlik çalışmada işlenir (getUpdates); kullanıcı resme YANIT yazarsa o metin not olarak kaydedilir."""
import csv
import datetime as dt
import json
import os
import time
import urllib.parse
import urllib.request

KLASOR = os.path.dirname(os.path.abspath(__file__))
VERI = os.environ.get("VERI_KLASORU", os.path.join(KLASOR, "veri"))
KAYIT = os.path.join(VERI, "sinyal_kayit.json")
DEGER = os.path.join(VERI, "degerlendirme.csv")
OFFSET = os.path.join(VERI, "tg_offset.txt")
DURUM = os.path.join(VERI, "tg_son.json")      # son okumanın sayımı (içerik / sohbet numarası yazılmaz)
API = os.environ.get("TG_API", "https://api.telegram.org")
TR = dt.timezone(dt.timedelta(hours=3))
SONUC = {"o": "dogru", "y": "yanlis", "g": "girmedim"}
ETIKET = {"o": "✅ doğru", "y": "❌ yanlış", "g": "➖ girmedim"}
KOLON = ["zaman_TR", "id", "sonuc", "not", "coin", "tf", "modul", "yon", "fiyat", "sinyal_zamani_TR", "metin"]


def _tok():
    return os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")


def _istek(yontem, alanlar=None, dosya=None, timeout=30):
    tok, _ = _tok()
    url = f"{API}/bot{tok}/{yontem}"
    if dosya:
        sinir = "----pa" + str(int(time.time() * 1000))
        gov = b""
        for k, v in (alanlar or {}).items():
            gov += (f"--{sinir}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode("utf-8")
        ad, veri = dosya
        gov += (f"--{sinir}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{ad}\"\r\n"
                f"Content-Type: image/png\r\n\r\n").encode() + veri + f"\r\n--{sinir}--\r\n".encode()
        req = urllib.request.Request(url, data=gov, headers={"Content-Type": f"multipart/form-data; boundary={sinir}"})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(alanlar or {}).encode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _oku(yol, varsayilan):
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return varsayilan


def kayit_yaz(k):
    os.makedirs(VERI, exist_ok=True)
    sinir = time.time() - 30 * 86400
    k = {i: v for i, v in k.items() if v.get("ts", 0) > sinir}
    with open(KAYIT, "w", encoding="utf-8") as f:
        json.dump(k, f, ensure_ascii=False, indent=0)


def foto_gonder(png_yolu, caption, sid, bilgi):
    """Resmi butonlarla gönder; bilgi (coin, tf, modul, yon, fiyat, zaman, metin) kayda yazılır. message_id döner."""
    tok, chat = _tok()
    if not tok or not chat:
        return None
    dugme = {"inline_keyboard": [[{"text": "✅", "callback_data": f"v|{sid}|o"},
                                  {"text": "❌", "callback_data": f"v|{sid}|y"},
                                  {"text": "➖", "callback_data": f"v|{sid}|g"}]]}
    with open(png_yolu, "rb") as f:
        veri = f.read()
    r = _istek("sendPhoto", dict(chat_id=chat, caption=caption, parse_mode="HTML",
                                 reply_markup=json.dumps(dugme)), dosya=(os.path.basename(png_yolu), veri))
    mid = r["result"]["message_id"]
    k = _oku(KAYIT, {})
    k[sid] = dict(bilgi, mid=mid, ts=time.time(), chat=r["result"].get("chat", {}).get("id"))
    kayit_yaz(k)
    return mid


def _satir_yaz(sid, sonuc, notu, b):
    yeni = not os.path.exists(DEGER)
    os.makedirs(VERI, exist_ok=True)
    with open(DEGER, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(KOLON)
        w.writerow([dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), sid, sonuc, notu, b.get("coin", ""), b.get("tf", ""),
                    b.get("modul", ""), b.get("yon", ""), b.get("fiyat", ""), b.get("zaman", ""), b.get("metin", "")])


def _bizim(sohbet, chat, kayit):
    """Gelen güncelleme bizim sohbetten mi? Gönderimde dönen numara ya da TG_CHAT (numara / @ad)."""
    hedef = str(chat).strip()
    kimlik = {str(sohbet.get("id")), "@" + str(sohbet.get("username", ""))}
    return hedef in kimlik or any(v.get("chat") == sohbet.get("id") for v in kayit.values())


def cevaplari_isle():
    """getUpdates: buton basışları + resme yanıt notları → degerlendirme.csv. İşlenen sayıyı döner."""
    tok, chat = _tok()
    if not tok or not chat:
        return 0
    try:
        off = int(open(OFFSET).read().strip())
    except Exception:  # noqa: BLE001
        off = 0
    r = _istek("getUpdates", dict(offset=off, timeout=0, allowed_updates=json.dumps(["callback_query", "message"])))
    kayit = _oku(KAYIT, {})
    mid_id = {v.get("mid"): i for i, v in kayit.items()}
    n, son = 0, None
    say = {"gelen": len(r.get("result", [])), "dugme": 0, "mesaj": 0, "baska_sohbet": 0, "hata": ""}
    for u in r.get("result", []):
        son = u["update_id"]
        try:
            cq = u.get("callback_query")
            m = u.get("message")
            gelen = (cq or {}).get("message") or m
            say["dugme"] += bool(cq)
            say["mesaj"] += bool(m)
            if not gelen or not _bizim(gelen["chat"], chat, kayit):
                say["baska_sohbet"] += 1
                continue
            if cq and cq.get("data", "").startswith("v|"):
                _, sid, k = cq["data"].split("|")
                b = kayit.get(sid, {})
                _satir_yaz(sid, SONUC[k], "", b)
                n += 1
                try:
                    _istek("answerCallbackQuery", dict(callback_query_id=cq["id"], text="Kaydedildi: " + ETIKET[k]))
                    d = {"inline_keyboard": [[{"text": ETIKET[k], "callback_data": f"v|{sid}|{k}"}]]}
                    _istek("editMessageReplyMarkup", dict(chat_id=chat, message_id=cq["message"]["message_id"], reply_markup=json.dumps(d)))
                except Exception:  # noqa: BLE001
                    pass
                continue
            if m and m.get("text") and not m["text"].startswith("/"):
                # yanıt değilse de not kaybolmasın: id boş yazılır
                sid = mid_id.get((m.get("reply_to_message") or {}).get("message_id"), "")
                _satir_yaz(sid, "not", m["text"].replace("\n", " ")[:300], kayit.get(sid, {}))
                n += 1
        except Exception as e:  # noqa: BLE001
            say["hata"] = type(e).__name__
            continue
    if son is not None:
        os.makedirs(VERI, exist_ok=True)
        with open(OFFSET, "w") as f:
            f.write(str(son + 1))
        say.update(yazilan=n, zaman_TR=dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"))
        with open(DURUM, "w", encoding="utf-8") as f:
            json.dump(say, f, ensure_ascii=False)
    return n
