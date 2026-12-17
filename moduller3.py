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
                    self.ev.append(dict(key=f"{z['t0']}|{z['id']}", d=d, bi=i, top=px, bot=px, zs=z['t0'],
                                        ad="M9 demand ilk dönüş" if z['bull'] else "M9 supply ilk dönüş",
                                        tag="", acik=ACIK_SD))
            z['inside'] = touch

    def olaylar(self, tf):
        ev, self.ev = self.ev, []
        for z in ev:
            z['key'] = f"M9|{tf}|{z['key']}"
            z['ad'] = f"{tf} {z['ad']}"
        return ev


# ════════════════════════════════════════════════════════════════
# M2 RANGE (09.12 — zig zag yok) · Pine: algoritma/moduller/M2_range.pine
# ════════════════════════════════════════════════════════════════
try:
    import numpy as _np
except Exception:  # noqa: BLE001
    _np = None


class RNG:
    ad = "M2"

    def __init__(self, B, needT=3, volLen=20, volMul=1.5, minBars=50, lookN=200, flatOn=True, balPct=0.25, bodyOn=False):
        self.B = B
        self.needT, self.volLen, self.volMul = needT, volLen, volMul
        self.minBars, self.lookN, self.flatOn, self.bal, self.bodyOn = minBars, lookN, flatOn, balPct, bodyOn
        self.act = False
        self.cxT = None
        self.ev = []
        self.sn = 0
        self.win = 800                    # hız: sadece son 800 TF mumu yürütülür (lookN = 200 + kilitli range payı)

    def _find(self, i):
        B = self.B
        n = min(self.lookN, i)
        if n < 4:
            return None
        sl = slice(i - n, i + 1)
        co, oo, ho, lo, to = (B[x][sl][::-1] for x in ("c", "o", "h", "l", "t"))   # [k] = Pine ofset k
        hs, ls, isP = [], [], [False] * (n + 1)
        for o in range(3, n + 1):
            c0, c1, c2, c3 = co[o], co[o - 1], co[o - 2], co[o - 3]
            o0, o1, o2, o3 = oo[o], oo[o - 1], oo[o - 2], oo[o - 3]
            if self.bodyOn and not (abs(c0 - o0) > abs(c1 - o1) and abs(c3 - o3) > abs(c2 - o2)):
                continue
            if c0 > o0 and c1 > o1 and c2 < o2 and c3 < o3:
                jb = o
                for m in (o - 1, o - 2, o - 3):
                    if ho[m] > ho[jb]:
                        jb = m
                hs.append(jb)
                isP[jb] = True
            if c0 < o0 and c1 < o1 and c2 > o2 and c3 > o3:
                jb = o
                for m in (o - 1, o - 2, o - 3):
                    if lo[m] < lo[jb]:
                        jb = m
                ls.append(jb)
                isP[jb] = True
        # önek en büyük / en küçük kapanış (offset 0..q)
        pmx, pmn, mx, mn = [], [], -1e300, 1e300
        for q in range(n + 1):
            mx, mn = max(mx, co[q]), min(mn, co[q])
            pmx.append(mx)
            pmn.append(mn)
        carr = _np.array(co) if _np is not None else None
        best, bHt = None, 1e10
        lastJh = lastJl = -1
        for s in range(n + 1):
            if not isP[s]:
                continue
            jh = jl = -1
            for x in hs:
                if x <= s and (jh == -1 or ho[x] > ho[jh]):
                    jh = x
            for x in ls:
                if x <= s and (jl == -1 or lo[x] < lo[jl]):
                    jl = x
            if jh < 0 or jl < 0 or (jh == lastJh and jl == lastJl):
                continue
            lastJh, lastJl = jh, jl
            RH, RL = ho[jh], lo[jl]
            st = max(jh, jl)
            if not (RH > RL and st >= max(self.minBars, 1) and (self.cxT is None or to[st] >= self.cxT)):
                continue
            eqv = (RH + RL) / 2
            if self.flatOn and (pmx[st] > RH or pmn[st] < RL):
                continue
            up = int((carr[:st + 1] > eqv).sum()) if carr is not None else sum(1 for q in range(st + 1) if co[q] > eqv)
            frac = up / (st + 1.0)
            if min(frac, 1.0 - frac) < self.bal:
                continue
            rhOld = jh > jl
            kH, kL = (1, 0) if rhOld else (0, 1)
            pH, pL = (not rhOld), rhOld
            hzv = max(max(oo[jh], co[jh]), eqv)
            lzv = min(min(oo[jl], co[jl]), eqv)
            for q in range(st - 1, -1, -1):
                dL = dH = False
                if pL and q < jl and ho[q] >= eqv:
                    kL += 1
                    pL = False
                    dL = True
                if pH and q < jh and lo[q] <= eqv:
                    kH += 1
                    pH = False
                    dH = True
                if (not pL) and (not dL) and q < jl and lo[q] <= lzv:
                    pL = True
                if (not pH) and (not dH) and q < jh and ho[q] >= hzv:
                    pH = True
            if kH + kL >= self.needT and kH >= 1 and kL >= 1:
                ht = (RH - RL) / RL
                if ht < bHt:
                    bHt = ht
                    best = (jh, jl, kH, kL, pH, pL)
        return best

    def step(self, i):
        B = self.B
        if i < len(B['t']) - self.win:
            return
        O, H, L, C, T, V = B['o'], B['h'], B['l'], B['c'], B['t'], B.get('v') or [0.0] * len(B['t'])
        newNow = False
        if not self.act:
            f = self._find(i)
            if f:
                jh, jl, kH, kL, pH, pL = f
                self.act, newNow = True, True
                self.rh, self.rl = H[i - jh], L[i - jl]
                self.eq = (self.rh + self.rl) / 2
                self.hz = max(max(O[i - jh], C[i - jh]), self.eq)
                self.lz = min(min(O[i - jl], C[i - jl]), self.eq)
                self.cDn = self.rl * (self.rl / self.rh) ** 0.5
                self.cUp = self.rh * (self.rh / self.rl) ** 0.5
                self.outD = 0
                self.nH, self.nL, self.wH, self.wL = kH, kL, pH, pL
                self.tag0 = f"{T[i - jh]}|{T[i - jl]}"
        if not self.act:
            return
        c = C[i]
        if c < self.cDn or c > self.cUp:
            self.act, self.cxT = False, T[i]
            return
        needT = self.needT
        doneL = doneH = tchL = tchH = False
        cf = self.nH + self.nL >= needT
        if not newNow:
            if self.wL and H[i] >= self.eq:
                self.nL += 1
                self.wL, doneL = False, True
            if self.wH and L[i] <= self.eq:
                self.nH += 1
                self.wH, doneH = False, True
            cf = self.nH + self.nL >= needT
            tchL = (not self.wL) and (not doneL) and L[i] <= self.lz
            tchH = (not self.wH) and (not doneH) and H[i] >= self.hz
            if tchL:
                self.wL = True
            if tchH:
                self.wH = True
        cfS = self.nH + self.nL >= needT - 1
        al, st = [], []                       # (metin, fiyat)
        if cfS and not newNow:
            if tchL and c >= self.rl:
                al.append(("RL bölgesi teması" + ("" if cf else f" · {needT}. temas (ilk sinyal)"), self.lz))
            if tchH and c <= self.rh:
                st.append(("RH bölgesi teması" + ("" if cf else f" · {needT}. temas (ilk sinyal)"), self.hz))
        if cf and not newNow:
            if self.outD == -1 and c >= self.rl:
                al.append(("sapma dönüşü (lik. alındı)", self.rl))
            if self.outD == 1 and c <= self.rh:
                st.append(("sapma dönüşü (lik. alındı)", self.rh))
            if i - self.volLen >= 0:
                va = sum(V[i - self.volLen:i]) / self.volLen
                vOk = va > 0 and V[i] > va * self.volMul
                if vOk and c > self.eq and C[i - 1] <= self.eq:
                    al.append((f"EQ hacimli geçiş ↑ (hacim ×{V[i] / va:.1f})", self.eq))
                if vOk and c < self.eq and C[i - 1] >= self.eq:
                    st.append((f"EQ hacimli geçiş ↓ (hacim ×{V[i] / va:.1f})", self.eq))
        self.outD = -1 if c < self.rl else 1 if c > self.rh else 0
        for d, lst in ((1, al), (-1, st)):
            if lst:
                self.sn += 1
                self.ev.append(dict(key=f"{self.tag0}|{T[i]}|{d}", d=d, bi=i, top=lst[0][1], bot=lst[0][1],
                                    ad="M2 range · " + lst[0][0],
                                    tag=" · ".join(x[0] for x in lst[1:]), acik=None))

    def olaylar(self, tf):
        ev, self.ev = self.ev, []
        for z in ev:
            z['key'] = f"M2|{tf}|{z['key']}"
            z['ad'] = f"{tf} {z['ad']}"
        return ev


# ════════════════════════════════════════════════════════════════
# M8 OTE — ZIG ZAG 2 bacağı (09.12) · Pine: algoritma/moduller/M8_ote.pine (ZZ2 bölümü)
#  ZZ1 OTE: moduller.M10 (baştan ileri). Burada ZZ2: her kapanmış mumda "son N mumun uç noktası"ndan başlayıp
#  swing kurallarıyla ileri yürütülür; son iki nokta = bacak; 0,618–0,786 bölgesine ilk giriş (önceki mum dışarıda)
#  = sinyal (tek fiyat 0,705). Sadece son WIN TF mumunda hesaplanır (geçmişte ZZ2 sinyali yok / hız).
# ════════════════════════════════════════════════════════════════
from moduller import Swing as _Swing


class OTE2:
    ad = "M8"
    poi = False

    def __init__(self, B, N=300, fA=0.618, fB=0.786, fM=0.705, thruOn=True, win=60):
        self.B, self.N, self.fA, self.fB, self.fM, self.thruOn, self.win = B, N, fA, fB, fM, thruOn, win
        self.key = None
        self.done = False
        self.ev = []

    def _legs(self, i):
        B = self.B
        H, L, C = B['h'], B['l'], B['c']
        n = i + 1
        nn = min(self.N, n)
        hk = lk = n - 1
        for j in range(n - 1, n - nn - 1, -1):
            if H[j] > H[hk]:
                hk = j
            if L[j] < L[lk]:
                lk = j
        j0 = min(hk, lk)
        d = -1 if hk < lk else 1
        if j0 >= n - 1:
            return None
        s = _Swing()
        s.init(d, j0, H[j0], L[j0])
        pts = [[H[j0] if d == -1 else L[j0], j0, d == -1]]       # [fiyat, mum, tepe mi]

        def ekle(isH, p, b):
            if pts and pts[-1][2] == isH:
                if (p > pts[-1][0]) if isH else (p < pts[-1][0]):
                    pts[-1][0], pts[-1][1] = p, b
            else:
                pts.append([p, b, isH])
        for j in range(j0 + 1, n):
            r = s.step(j, H[j], L[j], C[j])
            if r['hp'] is not None:
                ekle(True, r['hp'], r['hpB'])
            if r['lp'] is not None:
                ekle(False, r['lp'], r['lpB'])
        return pts

    def step(self, i):
        B = self.B
        if i < len(B['t']) - self.win or i < 5:
            return
        pts = self._legs(i)
        if not pts or len(pts) < 2:
            return
        q0, q1 = pts[-1], pts[-2]
        if q0[0] == q1[0]:
            return
        T = B['t']
        t0, t1 = T[q0[1]], T[q1[1]]
        dr = 1 if q0[2] else -1
        hi, lo = max(q0[0], q1[0]), min(q0[0], q1[0])
        rg = hi - lo
        a = hi - rg * self.fA if dr == 1 else lo + rg * self.fA
        b = hi - rg * self.fB if dr == 1 else lo + rg * self.fB
        zt, zb = max(a, b), min(a, b)
        zm = hi - rg * self.fM if dr == 1 else lo + rg * self.fM
        org = lo if dr == 1 else hi
        if self.key != (t0, t1):
            self.key, self.done = (t0, t1), False
        h, l, c = B['h'][i], B['l'][i], B['c'][i]
        dead = c < org if dr == 1 else c > org
        if self.done or dead:
            return
        hit = l <= zt and h >= zb
        out = (B['l'][i - 1] >= zt) if dr == 1 else (B['h'][i - 1] <= zb)
        if hit and out:
            self.done = True
            thru = (l < zb) if dr == 1 else (h > zt)
            if not (self.thruOn and thru):
                self.ev.append(dict(key=f"{t0}|{t1}", d=dr, bi=i, top=zm, bot=zm, ote_top=zt, ote_bot=zb, zs=t0, tag="", acik=None,
                                    ad=f"M8 ZZ2 OTE {'AL' if dr == 1 else 'SAT'}"))

    def olaylar(self, tf):
        ev, self.ev = self.ev, []
        for z in ev:
            z['key'] = f"M8Z2|{tf}|{z['key']}"
            z['ad'] = f"{tf} {z['ad']}"
        return ev
