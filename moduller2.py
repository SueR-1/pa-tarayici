"""
moduller2.py — YENİ numaralı modüllerin (29.11.2026) Python karşılığı:
  OBPOI = M3 OB POI   (algoritma/moduller/M3_ob.pine)
  LIK   = M6 Likidite (algoritma/moduller/M6_likidite.pine)
Pine'daki [1] = burada mum i (kapanmış mum), [k] = mum i+1-k.
Her sınıf olaylar(tf) ile sinyal verir: dict(key, d, bi, top, bot, ad, tag, acik=[2–3 satır açıklama]).
"""

from moduller import Swing, fmt


def _ters(O, C, j, dd):
    return C[j] < O[j] if dd == 1 else C[j] > O[j]


ACIK_OB = {
    "OB": ["Ne: yapıyı kıran bacağın ucundaki OB'ye fiyat İLK kez döndü (1. test).",
           "Bak: güvenlik seviyesi (temiz / swing / test edilmemiş), trend yönü, premium–discount; onay TF'sinde CHoCH.",
           "Stop: kutunun öbür ucunun ötesi · hedef: sonraki likidite (trend tersiyse ilk engel)."],
    "çalışmayan": ["Ne: OB çalışmadı (tek seferde geçildi / kutudan çıkmadan gövdeyle kırıldı), TERS rolde ilk dönüş (tek seferlik).",
                   "Bak: 'pat diye' kırıldı mı, net kapanış + retest var mı; EQ'daysa ★ (hoca: harika).",
                   "Stop: kutunun öbür ucunun ötesi · hedef: ilk engel (ilk imbalance / OB)."],
    "Breaker": ["Ne: OB tepki verdi, sonra gövdeyle kırıldı → ters rolde ilk retest (Breaker).",
                "Bak: ★ SR flip (en güçlü) / ★ likidite; LTF'de CHoCH ya da temiz engulf onayı.",
                "Stop: kutunun / ilk imbalance'ın ötesi · hedef: önceki destek–direnç, untested tepe / dip."],
    "KYK": ["Ne: KYK / YKY kutusu (3 mum yutma dizilimi) iç yapı kırılınca onaylandı, gövde bölgesine 1. temas.",
            "Bak: trend yönü, kutu taze mi, onay TF'sinde kırılım.",
            "Stop: kutunun öbür ucunun ötesi · hedef: sonraki likidite."],
    "çift": ["Ne: çift yutan OB (≥2 aynı renk mumun gövdeleri tek mumda yutuldu), iç yapı kırılınca onaylandı, gövde bölgesine 1. temas.",
             "Bak: trend yönü, kutu taze mi, onay TF'sinde kırılım.",
             "Stop: kutunun öbür ucunun ötesi · hedef: sonraki likidite."],
}


class OBPOI:
    """M3 OB POI — temel / temiz / tek yutan / BOS yok / çalışmayan / Breaker / swing OB / range OB / KYK-YKY / çift yutan."""
    ad = "M3"

    def __init__(self, B, delN=2, eOn=True, brkOn=True, kykRef=10):
        self.B = B
        self.delN, self.eOn, self.brkOn, self.kykRef = delN, eOn, brkOn, kykRef
        self.sw = Swing()
        self.PH = self.PL = self.PHb = self.PLb = None
        self.lastTyp = 0
        self.A, self.K, self.P, self.SW, self.ev = [], [], [], [], []
        self.W = []      # 17.12: çalışmayan OB sinyalinden sonra kayıp seviyenin geri kazanımı izlenir

    def _sig(self, i, z, d, nm, zT, zB, acik, tag=""):
        self.ev.append(dict(key=f"{z['t0']}|{z['kind']}|{z['w']}|{d}", d=d, bi=i, top=zT, bot=zB, zs=z['t0'],
                            ad=f"M3 {nm}", tag=tag, acik=acik))

    def step(self, i):
        B = self.B
        O, H, L, C, T = B['o'], B['h'], B['l'], B['c'], B['t']
        if i < 8:
            return
        h, l, c = H[i], L[i], C[i]
        X = lambda k: i + 1 - k        # Pine ofseti → indeks
        r = self.sw.step(i, h, l, c)
        rH, rL = self.PH, self.PL
        for v in (r['hp'], r['lp']):
            if v is not None:
                self.SW.append(v)
        self.SW = self.SW[-12:]
        if r['hp'] is not None:
            if self.lastTyp == 1:
                if r['hp'] > self.PH:
                    self.PH = r['hp']
            else:
                self.PH, self.lastTyp = r['hp'], 1
        if r['lp'] is not None:
            if self.lastTyp == -1:
                if r['lp'] < self.PL:
                    self.PL = r['lp']
            else:
                self.PL, self.lastTyp = r['lp'], -1
        eqN = None if self.PH is None or self.PL is None else (self.PH + self.PL) / 2

        self._izle_adim(i, c)

        # ── mevcut ana OB'ler
        for z in list(reversed(self.A)):
            d, w, tp, bt = z['d'], z['w'], z['top'], z['bot']
            hz = z['zT'] is not None and w != 1
            qT = z['qT'] if hz and z['qT'] is not None else tp
            qB = z['qB'] if hz and z['qB'] is not None else bt
            n0, in0 = z['n'], z['in']
            if w == 0:
                if n0 == 0:
                    z['pk'] = max(z['pk'], h) if d == 1 else min(z['pk'], l)
                else:
                    if (h > z['pk']) if d == 1 else (l < z['pk']):
                        z['ps'] = 1
                    if (c > z['pk']) if d == 1 else (c < z['pk']):
                        z['pc'] = 1
            ent = l <= qT and h >= qB and (z['bn'] == i - 1 or not (L[i - 1] <= qT and H[i - 1] >= qB))
            thru = ent and n0 == 0 and (l < bt if d == 1 else h > tp)
            brkC = (d == 1 and c < bt) or (d == -1 and c > tp)
            isOut = l > tp or h < bt
            if thru and w == 0:
                self._flip(z)
            elif thru:
                self.A.remove(z)
            elif brkC and w == 0 and in0 == 1:
                self._flip(z)
            elif brkC:
                if w >= 1 or not self.brkOn:
                    self.A.remove(z)
                else:
                    self._brkr(z)
            elif ent and n0 >= 1 and in0 == 0 and n0 + 1 >= self.delN:
                self.A.remove(z)
            elif ent and n0 == 0:
                z['n'], z['in'] = 1, 1
                mid = (tp + bt) / 2
                atEq = w == 1 and eqN is not None and bt <= eqN <= tp
                prem = eqN is not None and d == 1 and mid > eqN
                disc = eqN is not None and d == -1 and mid < eqN
                pos = (" · EQ ★" if atEq else "") + (" · ⚠ premium" if prem else "") + (" · ⚠ discount" if disc else "")
                seqN = w == 0 and any(
                    z2 is not z and z2['w'] == 0 and z2['d'] == d and z2['n'] == 0 and abs(z2['bn'] - z['bn']) <= 30
                    and ((z2['top'] < bt) if d == 1 else (z2['bot'] > tp)) for z2 in self.A)
                ac = ACIK_OB["Breaker" if w == 2 else "çalışmayan" if w == 1 else "OB"][:]
                if w == 0 and z['e'] == 1:
                    ac[1] = "Bak: BOS YOK (yapı henüz kırılmadı) → onay TF'sinde CHoCH ŞART, sınıf bir alt · trend yönü, premium–discount."
                if w == 0 and z['zT'] is not None:
                    ac[0] += f" Giriş bölgesi {fmt(qB)}–{fmt(qT)}."
                if not seqN:                      # sıralı OB: yakın olan sinyal vermez, uzak olana temasta sinyal
                    self._sig(i, z, d, z['nm'] + pos, qT, qB, ac, tag=self._izle(i, z, d) if w == 1 else "")
                if w == 1:
                    self.A.remove(z)
            elif isOut:
                z['in'] = 0

        # ── yeni ana OB (BOS/MSS) + temiz OB yutan mumla (BOS yok)
        eBu = self.eOn and C[i] > O[i] and C[i - 1] < O[i - 1] and C[i - 2] < O[i - 2] and C[i] > max(O[i - 1], C[i - 1], O[i - 2], C[i - 2])
        eBe = self.eOn and C[i] < O[i] and C[i - 1] > O[i - 1] and C[i - 2] > O[i - 2] and C[i] < min(O[i - 1], C[i - 1], O[i - 2], C[i - 2])
        for side in range(4):
            isE = side >= 2
            dd = 1 if side % 2 == 0 else -1
            mk = (eBu if dd == 1 else eBe) if isE else (r['bull'] if side == 0 else r['bear'])
            if not mk or (not isE and r['lgB'] is None):
                continue
            lgP = None if isE else r['lgP']
            dk = 0 if isE else i - r['lgB']
            if not (0 <= dk <= 290):
                continue
            best, bx = -1, None
            if isE:
                best = 1
            else:
                for k in range(max(dk - 2, 0), dk + 3):
                    j = X(k + 1)
                    if j < 0:
                        continue
                    if _ters(O, C, j, dd) and (best < 0 or (L[j] < bx if dd == 1 else H[j] > bx)):
                        best, bx = k, (L[j] if dd == 1 else H[j])
            if best < 0:
                continue
            ob = best + 1
            if X(ob + 3) < 0:
                continue
            # 09.12 kural: OB = tek yutan mumun yuttuğu 1–3 ters mum (yutan kapanış, yutulanların gövde ucunu geçer)
            e, eT, eB = 0, None, None
            if ob - 1 >= 1:
                yc, yo = C[X(ob - 1)], O[X(ob - 1)]
                if (yc > yo) if dd == 1 else (yc < yo):
                    for j in range(ob, ob + 3):
                        xj = X(j)
                        if not _ters(O, C, xj, dd):
                            break
                        eT = max(O[xj], C[xj]) if eT is None else max(eT, O[xj], C[xj])
                        eB = min(O[xj], C[xj]) if eB is None else min(eB, O[xj], C[xj])
                        if (yc > eT) if dd == 1 else (yc < eB):
                            e = j - ob + 1
                        else:
                            break
            cnt = max(e, 1)
            last = ob + cnt - 1
            top, bot = H[X(ob)], L[X(ob)]
            for j in range(ob + 1, last + 1):
                top, bot = max(top, H[X(j)]), min(bot, L[X(j)])
            bdT = max(max(O[X(j)], C[X(j)]) for j in range(ob, last + 1))
            bdB = min(min(O[X(j)], C[X(j)]) for j in range(ob, last + 1))
            cln = e >= 2
            isSw = (not isE) and ((bot <= lgP) if dd == 1 else (top >= lgP))
            t0 = T[X(last)]
            dup = False
            for o2 in reversed(self.A):
                if o2['d'] == dd and o2['w'] == 0:
                    if isE and o2['t0'] == t0:
                        dup = True
                    elif not isE and o2['e'] == 1 and o2['bot'] <= top and o2['top'] >= bot:
                        dup = True
                        o2['e'] = 0
                        o2['nm'] = o2['nm'].replace(" BOS yok", "")
                    if dup:
                        break
            if dup:
                continue
            tek = e == 1
            obT, obB = max(O[X(ob)], C[X(ob)]), min(O[X(ob)], C[X(ob)])
            zT = zB = qT = qB = None
            if cln:
                # çift / üçlü yutulan: sinyal yeri = 1. (en eski) yutulan mumun AÇILIŞI
                o1 = O[X(last)]
                zT = H[X(last)] if dd == 1 else o1
                zB = o1 if dd == 1 else L[X(last)]
                qT = qB = o1
            else:
                # tek yutulan: gövde %50 → açılış tarafı iğne ucu
                m50 = (obT + obB) / 2
                zT = H[X(ob)] if dd == 1 else m50
                zB = m50 if dd == 1 else L[X(ob)]
                qT, qB = zT, zB
            psw = None
            for v in reversed(self.SW):
                if (lgP is None or v != lgP) and bot <= v <= top:
                    psw = v
                    break
            rTg = ""
            if rH is not None and rL is not None:
                rEq = (rH + rL) / 2
                rTg = (" RH" if bot <= rH <= top else "") + (" EQ" if bot <= rEq <= top else "") + (" RL" if bot <= rL <= top else "")
            nm = ("OB" + ("+" if dd == 1 else "-") + (" temiz" if cln else " tek yutan" if tek else "") + (" swing" if isSw else "")
                  + (" BOS yok" if isE else "") + ("" if psw is None else f" · önceki swing {fmt(psw)}") + ("" if rTg == "" else " · range" + rTg))
            self.A.append(dict(d=dd, w=0, top=top, bot=bot, zT=zT, zB=zB, qT=qT, qB=qB, n=0, **{'in': 0}, bT=bdT, bB=bdB,
                               pk=h if dd == 1 else l, ps=0, pc=0, e=1 if isE else 0, bn=i, t0=t0, kind="A", nm=nm))
            if len(self.A) > 150:
                self.A.pop(0)

        # ── KYK / YKY + çift yutan (OB'den bağımsız)
        for z in list(reversed(self.K)):
            d, w, tp, bt = z['d'], z['w'], z['top'], z['bot']
            qT = z['bT'] if w == 0 else tp
            qB = z['bB'] if w == 0 else bt
            n0 = z['n']
            ent = l <= qT and h >= qB and (z['bn'] == i - 1 or not (L[i - 1] <= qT and H[i - 1] >= qB))
            thru = ent and n0 == 0 and (l < bt if d == 1 else h > tp)
            brkC = (d == 1 and c < bt) or (d == -1 and c > tp)
            isOut = l > tp or h < bt
            if thru and w == 0:
                z['w'], z['d'], z['n'], z['in'] = 1, -d, 0, 0
                z['nm'] += " çalışmayan" + ("+" if -d == 1 else "-")
            elif thru or brkC or (ent and n0 >= 1 and z['in'] == 0):
                self.K.remove(z)
            elif ent and n0 == 0:
                z['n'], z['in'] = 1, 1
                seqK = w == 0 and any(
                    z2 is not z and z2['w'] == 0 and z2['d'] == d and z2['n'] == 0 and abs(z2['bn'] - z['bn']) <= 30
                    and ((z2['top'] < bt) if d == 1 else (z2['bot'] > tp)) for z2 in self.K)
                if not seqK:
                    self._sig(i, z, d, z['nm'], qT, qB, ACIK_OB["çift" if z['ty'] == 1 else "KYK"] if w == 0 else ACIK_OB["çalışmayan"],
                              tag=self._izle(i, z, d) if w == 1 else "")
                    if w == 0 and z['ty'] == 1 and z.get('sw') == 1:
                        self.ev[-1]['b1'] = True
                if w == 1:
                    self.K.remove(z)
            elif isOut:
                z['in'] = 0
        kR = self.kykRef
        if i >= 3 + kR + 2:
            j3, j2, j1 = i - 2, i - 1, i
            t1, b1 = max(O[j3], C[j3]), min(O[j3], C[j3])
            t2, b2 = max(O[j2], C[j2]), min(O[j2], C[j2])
            t3, b3 = max(O[j1], C[j1]), min(O[j1], C[j1])
            y21 = t2 >= t1 and b2 <= b1
            y32 = t3 >= t2 and b3 <= b2
            big = (t3 - b3) > (t1 - b1) and (t3 - b3) > (t2 - b2)
            kyk = C[j3] < O[j3] and C[j2] > O[j2] and C[j1] < O[j1]
            yky = C[j3] > O[j3] and C[j2] < O[j2] and C[j1] > O[j1]
            if y21 and y32 and big and (kyk or yky):
                ref = L[X(4)] if kyk else H[X(4)]
                for k in range(5, 3 + kR + 1):
                    ref = min(ref, L[X(k)]) if kyk else max(ref, H[X(k)])
                self.P.append(dict(top=max(H[j3], H[j2]), bot=min(L[j3], L[j2]), d=-1 if kyk else 1, t0=T[j3], ref=ref, ty=0, bT=max(t1, t2), bB=min(b1, b2)))
            gY, rY = C[i] > O[i], C[i] < O[i]
            if gY or rY:
                k, mT, mB, bxT, bxB = 2, None, None, None, None
                while k <= 60 and X(k) >= 0 and ((C[X(k)] < O[X(k)]) if gY else (C[X(k)] > O[X(k)])):
                    jj = X(k)
                    mT = max(O[jj], C[jj]) if mT is None else max(mT, O[jj], C[jj])
                    mB = min(O[jj], C[jj]) if mB is None else min(mB, O[jj], C[jj])
                    bxT = H[jj] if bxT is None else max(bxT, H[jj])
                    bxB = L[jj] if bxB is None else min(bxB, L[jj])
                    k += 1
                f = k - 1
                if f >= 3 and X(f + kR) >= 0 and max(O[i], C[i]) >= mT and min(O[i], C[i]) <= mB:
                    ref = H[X(f + 1)] if gY else L[X(f + 1)]
                    for jx in range(f + 2, f + kR + 1):
                        ref = max(ref, H[X(jx)]) if gY else min(ref, L[X(jx)])
                    self.P.append(dict(top=bxT, bot=bxB, d=1 if gY else -1, t0=T[X(f)], ref=ref, ty=1, bT=O[X(f)], bB=O[X(f)]))
            self.P = self.P[-10:]
        for p in list(reversed(self.P)):
            pd = p['d']
            kill = c > p['top'] if pd == -1 else c < p['bot']
            okB = c < p['ref'] if pd == -1 else c > p['ref']
            if kill or okB:
                if okB and not kill:
                    nm = ("çift yutan OB" + ("+" if pd == 1 else "-")) if p['ty'] == 1 else ("YKY" if pd == 1 else "KYK")
                    swIn = 1 if any(p['bot'] <= v <= p['top'] for v in self.SW) else 0
                    self.K.append(dict(d=pd, w=0, top=p['top'], bot=p['bot'], bT=p['bT'], bB=p['bB'], n=0, **{'in': 0},
                                       bn=i, t0=p['t0'], ty=p['ty'], kind="K", nm=nm, sw=swIn))
                    if len(self.K) > 60:
                        self.K.pop(0)
                self.P.remove(p)

    def _izle(self, i, z, d):
        """Çalışmayan OB sinyali (17.12, kullanıcı): sinyal mumunun GÖVDE kapanışı kayıp seviyeye göre not edilir;
        sonra kayıp seviye 2 gövde kapanışıyla geri kazanılırsa (hoca D13) 'iptal → ters yön bekleniyor' olayı gelir.
        Kayıp seviye: eski talep (şimdi SAT) → kutu ALTI · eski arz (şimdi AL) → kutu ÜSTÜ."""
        lvl = z['bot'] if d == -1 else z['top']
        c = self.B['c'][i]
        geri = c > lvl if d == -1 else c < lvl
        self.W.append(dict(d=d, lvl=lvl, n=1 if geri else 0, bi=i, t0=z['t0'], kind=z['kind'], nm=z['nm']))
        yer = "üstünde" if d == -1 else "altında"
        if geri:
            return f"⚠ gövde {fmt(lvl)} {yer} kapandı (geri kazanım 1/2)"
        return f"gövde {fmt(lvl)} {'altında' if d == -1 else 'üstünde'} ✓"

    def _izle_adim(self, i, c, en_cok=1):      # sinyal mumu + 1 mum (kullanıcı 18.12)
        for w in list(self.W):
            if i <= w['bi']:
                continue
            d, lvl = w['d'], w['lvl']
            w['n'] = w['n'] + 1 if (c > lvl if d == -1 else c < lvl) else 0
            if w['n'] >= 2:
                eski, yeni = ("SAT", "AL") if d == -1 else ("AL", "SAT")
                self.ev.append(dict(key=f"{w['t0']}|{w['kind']}|iptal|{d}|{w['bi']}", d=-d, bi=i, top=lvl, bot=lvl, zs=w['t0'],
                                    ad=f"M3 {w['nm']}: {eski} iptal → {yeni} için bekleniyor", tur="iptal", sig_t=self.B['t'][w['bi']],
                                    tag=f"2 gövde {fmt(lvl)} {'üstünde' if d == -1 else 'altında'} kapandı (kayıp seviye geri alındı)",
                                    acik=None))
                self.W.remove(w)
            elif i - w['bi'] >= en_cok:
                self.W.remove(w)

    def _flip(self, z):
        z['w'], z['d'], z['n'], z['in'] = 1, -z['d'], 0, 0
        z['nm'] = "çalışmayan OB" + ("+" if z['d'] == 1 else "-")

    def _brkr(self, z):
        nd = -z['d']
        tp, bt, bT, bB = z['top'], z['bot'], z['bT'], z['bB']
        lq = z['ps'] == 1 and z['pc'] == 0
        sr = z['pc'] == 1
        nw = tp - bT if nd == 1 else bB - bt
        fw = bB - bt if nd == 1 else tp - bT
        byBody = fw > nw
        en = (bT if byBody else (tp + bT) / 2) if nd == 1 else (bB if byBody else (bt + bB) / 2)
        z['zT'] = z['qT'] = en if nd == 1 else tp
        z['zB'] = z['qB'] = bt if nd == 1 else en
        z['w'], z['d'], z['n'], z['in'] = 2, nd, 0, 0
        z['nm'] = "Breaker" + ("+" if nd == 1 else "-") + (" ★ likidite" if lq else "") + (" ★ SR flip" if sr else "")

    def olaylar(self, tf):
        ev, self.ev = self.ev, []
        for z in ev:
            z['key'] = f"M3|{tf}|{z['key']}"
            z['ad'] = f"{tf} {z['ad']}"
            if z.pop('b1', False) and tf in ("1G", "12H", "8H", "4H", "1H"):
                z['tag'] = (z['tag'] + " · B1 aday (çift yutan swing OB)").strip(" ·")
        return ev


ACIK_LIK = ["Ne: likidite alındı (fitil seviyenin ötesine geçip içeride kapandı), SONRA ters yönde yapı gövdeyle kırıldı.",
            "Bak: seviye önemi (EQH/EQL > swing; merdiven = düşük önem) · SFP ✓ (alım mumu rengi) · SFP+OB.",
            "Stop: alınan fitilin ucunun ötesi · hedef: karşı taraftaki likidite / ilk engel."]


class LIK:
    """M6 Likidite — swing tepe / dip + EQH / EQL; alım → (30 mum içinde) ters yapı kırılımı = sinyal."""
    ad = "M6"

    def __init__(self, B, cfN=30, eqGap=5, nSw=10, keepN=6):
        self.B = B
        self.cfN, self.eqGap, self.nSw, self.keepN = cfN, eqGap, nSw, keepN
        self.sw = Swing()
        self.PH = self.PL = None
        self.lastTyp = 0
        self.Lv, self.E, self.Q, self.ev = [], [], [], []
        self.son = {1: None, -1: None}

    def step(self, i):
        B = self.B
        O, H, L, C, T = B['o'], B['h'], B['l'], B['c'], B['t']
        if i < 8:
            return
        h, l, c, o = H[i], L[i], C[i], O[i]
        for q in list(reversed(self.Q)):
            sd = q['s']
            if q['ob'] == 0 and i > q['i'] and i - q['i'] <= 5:
                ob = (c < o and C[i - 1] > O[i - 1] and c < min(O[i - 1], C[i - 1])) if sd == 1 else \
                     (c > o and C[i - 1] < O[i - 1] and c > max(O[i - 1], C[i - 1]))
                if ob:
                    q['ob'] = 1
                    q['tg'] += " · SFP+OB"
            if (c > q['x']) if sd == 1 else (c < q['x']):
                self.Q.remove(q)
            elif i - q['i'] > self.cfN:
                self.Q.remove(q)
        evs = []
        top2 = {1: [], -1: []}                      # B2: her yönde en yeni 2 aktif swing (mum no)
        for z in self.Lv:
            if z['st'] == 0 and z['e'] == 0:
                top2[z['s']].append(z['i'])
        top2 = {k: sorted(v)[-2:] for k, v in top2.items()}
        for z in self.Lv:
            if z['st'] == 0:
                lv, sd = z['p'], z['s']
                if (h > lv) if sd == 1 else (l < lv):
                    brk = (c > lv) if sd == 1 else (c < lv)
                    z['st'], z['ts'] = (2 if brk else 1), i
                    if not brk and z['e'] == 0:
                        rg = lv == (self.PH if sd == 1 else self.PL)
                        evs.append((sd, ("swing tepe " if sd == 1 else "swing dip ") + fmt(lv) + ((" · range RH" if sd == 1 else " · range RL") if rg else ""), z['i'], lv, z['i'] in top2[sd]))
        for e in self.E:
            if e['st'] == 0:
                sd = e['s']
                lv = e['top'] if sd == 1 else e['bot']
                if (h > lv) if sd == 1 else (l < lv):
                    brk = (c > lv) if sd == 1 else (c < lv)
                    e['st'] = 2 if brk else 1
                    if not brk:
                        evs.append((sd, self._eqName(e) + " " + fmt(lv), -1, lv, False))
        # B5: EQH / EQL bölgesinin ötesinde gövdenin TAMAMI (açılış + kapanış)
        for e in self.E:
            if not e.get('b5'):
                nb = (max(o, c) < e['bot']) if e['s'] == -1 else (min(o, c) > e['top'])
                if nb:
                    e['b5'] = 1
                    self.ev.append(dict(key=f"B5|{e['i1']}|{e['s']}|{T[i]}", d=e['s'], bi=i, top=(e['top'] if e['s'] == 1 else e['bot']),
                                        bot=(e['top'] if e['s'] == 1 else e['bot']),
                                        ad=f"M6 {self._eqName(e)} bölgesi ötesinde tam gövde", tag=" · B5 aday", acik=None))
        for sd, nm, lvI, lv, isB2 in evs:
            self.son[-sd] = i
            clr = (c < o) if sd == 1 else (c > o)
            self.Q.append(dict(s=sd, x=h if sd == 1 else l, i=i, lv=lvI, p=lv, nm=nm,
                               tg=(" · SFP ✓" if clr else "") + (" · B2 aday" if isB2 and clr else ""), ob=0))
        self.Q = self.Q[-12:]

        r = self.sw.step(i, h, l, c)
        if r['bull'] or r['bear']:
            for q in list(reversed(self.Q)):
                sd = q['s']
                if q['i'] < i and ((sd == 1 and r['bear']) or (sd == -1 and r['bull'])):
                    d = -sd
                    kr = ("BOS" if r['kind'] == 1 else "MSS") + ("↑" if d == 1 else "↓")
                    self.ev.append(dict(key=f"{T[q['i']]}|{sd}|{q['p']}", d=d, bi=i,
                                        top=max(q['p'], q['x']), bot=min(q['p'], q['x']),
                                        ad=f"M6 {q['nm']} alındı → {kr}", tag=q['tg'] + f" · fitil ucu {fmt(q['x'])}",
                                        acik=ACIK_LIK))
                    self.Q.remove(q)

        for side in (0, 1):
            np_ = r['hp'] if side == 0 else r['lp']
            npb = r['hpB'] if side == 0 else r['lpB']
            sd = 1 if side == 0 else -1
            if np_ is None or npb is None:
                continue
            isNew = isRep = False
            if sd == 1:
                if self.lastTyp == 1:
                    if np_ > self.PH:
                        self.PH, isRep = np_, True
                else:
                    self.PH, self.lastTyp, isNew = np_, 1, True
            else:
                if self.lastTyp == -1:
                    if np_ < self.PL:
                        self.PL, isRep = np_, True
                else:
                    self.PL, self.lastTyp, isNew = np_, -1, True
            if not (isNew or isRep) or i + 1 - npb > 450:
                continue
            bw = max(O[npb], C[npb]) if sd == 1 else min(O[npb], C[npb])
            zL = None
            if isRep:
                for z in reversed(self.Lv):
                    if z['s'] == sd and z['st'] == 0 and z['e'] == 0:
                        zL = z
                        break
            if zL is not None:
                zL.update(p=np_, w=bw, i=npb)
            else:
                zL = dict(p=np_, w=bw, s=sd, i=npb, st=0, e=0, ts=None)
                self.Lv.append(zL)
            done = False
            for e in reversed(self.E):
                if e['s'] == sd and e['st'] == 0 and npb - e['i1'] >= self.eqGap:
                    tp, bt = e['top'], e['bot']
                    ov = (bw <= tp and bt <= np_ <= tp) if sd == 1 else (bw >= bt and bt <= np_ <= tp)
                    if ov:
                        if not ((np_ < e['la']) if sd == 1 else (np_ > e['la'])):
                            e['mo'] = 0
                        e['c'] += 1
                        e['la'], e['i1'] = np_, npb
                        zL['e'] = 1
                        done = True
                        break
            if not done:
                cntS = 0
                for z in reversed(self.Lv):
                    if z['s'] != sd or z is zL:
                        continue
                    cntS += 1
                    if cntS > self.nSw:
                        break
                    if z['e'] == 1 or npb - z['i'] < self.eqGap:
                        continue
                    okSt = z['st'] == 0 or (z['st'] == 1 and z['ts'] == npb)
                    aP, aW = z['p'], z['w']
                    ov = (aW <= np_ and bw <= aP) if sd == 1 else (aP <= bw and np_ <= aW)
                    if okSt and ov:
                        tp = max(aP, np_) if sd == 1 else min(aW, bw)
                        bt = max(aW, bw) if sd == 1 else min(aP, np_)
                        self.E.append(dict(top=tp, bot=bt, s=sd, c=2, mo=1 if ((np_ < aP) if sd == 1 else (np_ > aP)) else 0,
                                           la=np_, i1=npb, st=0))
                        z['e'] = zL['e'] = 1
                        self.Q = [q for q in self.Q if not (q['lv'] == z['i'] and q['s'] == sd)]
                        break
            act = [z for z in self.Lv if z['s'] == sd and z['st'] == 0]
            for z in act[:-self.keepN] if len(act) > self.keepN else []:
                self.Lv.remove(z)
            self.Lv = self.Lv[-60:]
            self.E = self.E[-30:]

    @staticmethod
    def _eqName(e):
        return ("EQH" if e['s'] == 1 else "EQL") + f" ×{e['c']}" + (" · merdiven · düşük önem" if e['c'] >= 3 and e['mo'] == 1 else "")

    def olaylar(self, tf):
        ev, self.ev = self.ev, []
        for z in ev:
            z['key'] = f"M6|{tf}|{z['key']}"
            z['ad'] = f"{tf} {z['ad']}"
        return ev
