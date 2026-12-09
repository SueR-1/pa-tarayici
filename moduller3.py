"""
moduller3.py — 09.12.2026 YENİ KURALLI modüllerin Python karşılığı (Pine'dan birebir taşınır).
  SD = M9 Supply / Demand  (algoritma/moduller/M9_sd.pine)
Pine eşlemesi: step(i) = Pine'da bar_index i (kapanmış mum); Pine'daki [k] = indeks i-k.
Sinyal: taze bölgeye İLK girişte (fitil değmesi yeter), tek fiyat = girilen kenar (top=bot=fiyat).
"""

ACIK_SD = ["Ne: taze supply/demand bölgesine ilk giriş (sonraki dönüşlerde sinyal yok).",
           "Bak: tepesinde/dibinde imbalance · içinde çalışmayan ters OB / range · HTF (4H+) ve uzaklık.",
           "Karar sende: LTF onayı, market yapısı."]


class SD:
    ad = "M9"

    def __init__(self, B, baseMin=2, baseMax=6, baseF=0.6, exitF=1.5, avgLen=20, keepN=6):
        self.B = B
        self.baseMin, self.baseMax, self.baseF, self.exitF = baseMin, baseMax, baseF, exitF
        self.avgLen, self.keepN = avgLen, keepN
        self.zones = []
        self.ev = []
        self.n = 0                       # bölge sayacı (anahtar)

    def _body(self, i):
        return abs(self.B['c'][i] - self.B['o'][i])

    def _avg(self, i):
        """Pine ta.sma(body, avgLen) değeri, bar i'de."""
        if i - self.avgLen + 1 < 0:
            return None
        return sum(self._body(k) for k in range(i - self.avgLen + 1, i + 1)) / self.avgLen

    def step(self, i):
        B = self.B
        O, H, L, C = B['o'], B['h'], B['l'], B['c']
        if i < 1:
            return
        # ── oluşum: [1] çıkış mumu (i-1), [2..k+1] base
        if i > self.baseMax + self.avgLen + 2:
            ref = self._avg(i - 1)
            if ref is not None:
                x = i - 1
                up, dn = C[x] > O[x], C[x] < O[x]
                if self._body(x) >= self.exitF * ref and (up or dn):
                    k = 0
                    for j in range(2, self.baseMax + 2):
                        if self._body(i - j) <= self.baseF * ref:
                            k += 1
                        else:
                            break
                    if k >= self.baseMin:
                        bh = max(H[i - j] for j in range(2, k + 2))
                        bl = min(L[i - j] for j in range(2, k + 2))
                        okUp = up and C[x] > bh
                        okDn = dn and C[x] < bl
                        if okUp or okDn:
                            self.n += 1
                            self.zones.append(dict(id=self.n, t0=B['t'][i - k - 1], top=bh, bot=bl, bull=okUp,
                                                   touches=0, inside=False))
                            same = [z for z in self.zones if z['bull'] == okUp]
                            if len(same) > self.keepN:
                                self.zones.remove(same[0])
        # ── güncelle: silinme, temas
        for z in list(self.zones):
            dead = C[i] < z['bot'] if z['bull'] else C[i] > z['top']
            if dead:
                self.zones.remove(z)
                continue
            touch = L[i] <= z['top'] and H[i] >= z['bot']
            if touch and not z['inside']:
                z['touches'] += 1
                if z['touches'] == 1:
                    px = z['top'] if z['bull'] else z['bot']
                    d = 1 if z['bull'] else -1
                    self.ev.append(dict(key=f"{z['t0']}|{z['id']}", d=d, bi=i, top=px, bot=px,
                                        ad="M9 demand ilk dönüş" if z['bull'] else "M9 supply ilk dönüş",
                                        tag="", acik=ACIK_SD))
            z['inside'] = touch

    def olaylar(self, tf):
        ev, self.ev = self.ev, []
        for z in ev:
            z['key'] = f"M9|{tf}|{z['key']}"
            z['ad'] = f"{tf} {z['ad']}"
        return ev
