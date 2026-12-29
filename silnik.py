# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
"""Obliczenia: silnik NEC2 (nec2++ przez biblioteke PyNEC) albo momwire (momwire_silnik.py).

Linie, odcinki, transformatory i zrodla pradowe nie sa liczone kartami TL/NT silnika.
Program wyznacza macierz admitancji anteny widziana z portow i rozwiazuje obwod sam.
"""
import math
import os

import numpy as np

try:
    import PyNEC as _P
except ImportError:
    _P = None

C_MHZ = 299.792458
ZIEMIE = {"wolna": "wolna przestrzeń", "idealna": "idealna ziemia",
          "sommerfeld": "rzeczywista (Sommerfeld)", "mininec": "rzeczywista (jak MMANA)"}


SILNIKI = {"nec2": "NEC2", "momwire": "momwire"}


class BladObliczen(Exception):
    pass


def _db(x):
    return 10 * np.log10(np.maximum(x, 1e-12))


def _sprawdz_ziemie(m, ziemia, h):
    """Zaden silnik nie policzy drutu pod ziemia ani lezacego na niej. Koniec drutu moze ziemi dotykac."""
    if ziemia == "wolna":
        return
    zmin = min(min(d.p1[2], d.p2[2]) for d in m.druty) + h
    if zmin < -1e-6:
        raise BladObliczen(f"Antena schodzi {-zmin:.2f} m pod ziemię. Zwiększ wysokość albo wybierz wolną przestrzeń.")
    # jak w NEC2: segment lezy na ziemi, gdy oba jego konce sa nizej niz 0,001 jego dlugosci
    lezy = [i for i, d in enumerate(m.druty, 1)
            if min(d.p1[2], d.p2[2]) + h + abs(d.p2[2] - d.p1[2]) / d.seg <= .001 * d.dl / d.seg]
    if lezy:
        raise BladObliczen("Drut leży na powierzchni ziemi" + (f" (razem takich drutów: {len(lezy)})" if len(lezy) > 1 else "") + ", a tego nie policzy żaden silnik. "
                           "W polu „Wysokość” wybierz „punkt zasilania na [m]” i wpisz prawdziwą wysokość, większą od 0. Możesz też wybrać ziemię „wolna przestrzeń”.")


class _Uklad:
    def __init__(self, m, f, ziemia, eps, sigma, h, bez_strat=False):
        if _P is None:
            raise BladObliczen("Brak biblioteki PyNEC. Uruchom program przez uruchom.bat.")
        self.m, self.f, self.ziemia, self.n_wyn = m, f, ziemia, 0
        self.n_rp = 0
        lam = C_MHZ / f
        _sprawdz_ziemie(m, ziemia, h)
        n = self.n = _P.nec_context()
        g = n.get_geometry()
        self.start, s = [], 0
        for i, d in enumerate(m.druty):
            g.wire(i + 1, d.seg, *map(float, d.p1[:2]), float(d.p1[2] + h), *map(float, d.p2[:2]), float(d.p2[2] + h),
                   float(d.r), 1.0, 1.0)
            self.start.append(s)
            s += d.seg
        self.nseg = s
        n.geometry_complete(0 if ziemia == "wolna" else 1)
        n.set_extended_thin_wire_kernel(bool(m.ek))     # wczesniej nie dziala: silnik zeruje to przy zamykaniu geometrii
        if ziemia == "wolna":
            n.gn_card(-1, 0, 0, 0, 0, 0, 0, 0)
        elif ziemia in ("idealna", "mininec"):
            n.gn_card(1, 0, 0, 0, 0, 0, 0, 0)
        else:
            n.gn_card(2, 0, float(eps), float(sigma), 0, 0, 0, 0)
        for i, d in enumerate(m.druty):
            if d.rho and not bez_strat:
                n.ld_card(5, i + 1, 0, 0, 1.0 / d.rho, 0.0, 0.0)
        suma = {}
        for q in m.obciazenia:
            suma[(q.drut, q.seg)] = suma.get((q.drut, q.seg), 0) + complex(q.z(f))
        for (w, sg), z in suma.items():
            if bez_strat:
                z = complex(0, z.imag)
            if z:
                n.ld_card(4, w + 1, sg, sg, z.real, z.imag, 0.0)
        n.fr_card(0, 1, float(f), 0.0)
        self.lam = lam

    def pobudz(self, porty, V):
        ile = 0
        for (w, s), v in zip(porty, V):
            if abs(v) > 1e-14:
                self.n.ex_card(0, w + 1, s, 0, float(v.real), float(v.imag), 0, 0, 0, 0)
                ile += 1
        return ile

    def prady(self):
        """Prady segmentow po ostatnim pobudzeniu."""
        self.n.xq_card(0)
        c = self.n.get_structure_currents(self.n_wyn)
        self.n_wyn += 1
        return c

    def nr(self, port):
        return self.start[port[0]] + port[1] - 1

    def Y(self, porty):
        N = len(porty)
        Y = np.zeros((N, N), complex)
        for k in range(N):
            v = np.zeros(N, complex)
            v[k] = 1.0
            self.pobudz(porty, v)
            I = np.array(self.prady().get_current()).ravel()
            for j, p in enumerate(porty):
                Y[j, k] = I[self.nr(p)]
        return Y

    def charakterystyka(self, th0, nth, nph, dth, dph):
        # czwarty argument 1 = zysk pionowy i poziomy; 0 oznacza osie elipsy polaryzacji, a nie V i H
        self.n.rp_card(0, nth, nph, 1, 5, 0, 0, float(th0), 0.0, float(dth), float(dph), 0.0, 0.0)
        rp = self.n.get_radiation_pattern(self.n_rp)
        self.n_rp += 1
        self.n_wyn += 1

        def t(a):
            a = 10 ** (np.array(a) / 10)
            return a.reshape(nph, nth).T if a.ndim == 1 or a.shape == (nph, nth) else a
        return t(rp.get_gain_vert()), t(rp.get_gain_horiz())


def _uklad(silnik, m, f, ziemia, eps, sigma, h, porty, bez_strat=False):
    """Model przygotowany dla wybranego silnika."""
    if silnik != "momwire":
        return _Uklad(m, f, ziemia, eps, sigma, h, bez_strat)
    import momwire_silnik
    _sprawdz_ziemie(m, ziemia, h)
    try:
        return momwire_silnik.Uklad(m, f, ziemia, eps, sigma, h, porty, bez_strat)
    except momwire_silnik.BladMomwire as e:
        raise BladObliczen(str(e)) from e


def _obwod(m, f, Yant, porty):
    """Rozwiazuje zrodla i sieci. Zwraca V portow, Z zrodel, sprawnosc sieci."""
    idx = {p: i for i, p in enumerate(porty)}
    for s in m.sieci:
        for p in (s.a, s.b):
            if p is not None and p[0] == "V":
                idx.setdefault(p, len(idx))
    for z in m.zrodla:
        for w, g, _ in z.czlony:
            if w == "V":
                idx.setdefault((w, g), len(idx))
    N, Np = len(idx), len(porty)
    Y = np.zeros((N, N), complex)
    Y[:Np, :Np] = Yant
    for i in range(Np, N):
        Y[i, i] += 1e-10
    for s in m.sieci:
        y = s.y(f)
        a = idx[s.a]
        Y[a, a] += y[0][0]
        if s.b is not None:
            b = idx[s.b]
            Y[a, b] += y[0][1]
            Y[b, a] += y[1][0]
            Y[b, b] += y[1][1]
    czl = [(k, idx[(w, g)], znak, len(z.czlony)) for k, z in enumerate(m.zrodla) for w, g, znak in z.czlony]
    if len({c[1] for c in czl}) != len(czl):
        raise BladObliczen("Dwa źródła leżą na tym samym segmencie.")
    M, K = len(czl), len(m.zrodla)
    A = np.zeros((N + M + K, N + M + K), complex)
    b = np.zeros(N + M + K, complex)
    A[:N, :N] = Y
    for j, (k, i, znak, ile) in enumerate(czl):
        A[i, N + j] = -1
        A[N + j, i] = 1
        A[N + j, N + M + k] = -znak / ile
    for k, z in enumerate(m.zrodla):
        w = N + M + k
        b[w] = z.wartosc
        if z.prad:
            for j, (kk, i, znak, ile) in enumerate(czl):
                if kk == k:
                    A[w, N + j] = znak / ile
        else:
            A[w, N + M + k] = 1
    try:
        x = np.linalg.solve(A, b)
    except np.linalg.LinAlgError:
        raise BladObliczen("Nie da się rozwiązać obwodu zasilania (linie, sieci, źródła).") from None
    V, J, u = x[:N], x[N:N + M], x[N + M:]
    Z = []
    for k in range(K):
        I = sum(J[j] * znak / ile for j, (kk, i, znak, ile) in enumerate(czl) if kk == k)
        Z.append(complex(u[k] / I) if abs(I) > 1e-15 else complex(1e12))
    pz = sum((V[i] * np.conj(J[j])).real for j, (_, i, _, _) in enumerate(czl))
    pa = (V[:Np] * np.conj(Yant @ V[:Np])).real.sum()
    if pz <= 0 or pa <= 0:
        raise BladObliczen("Ujemna moc zasilania: model jest prawdopodobnie błędny (zbyt grube lub krótkie segmenty).")
    return V[:Np], Z, min(1.0, pa / pz) if m.sieci else 1.0


def _porty(m):
    out = []
    for z in m.zrodla:
        for w, g, _ in z.czlony:
            if w != "V" and (w, g) not in out:
                out.append((w, g))
    for s in m.sieci:
        for p in (s.a, s.b):
            if p is not None and p[0] != "V" and p not in out:
                out.append(p)
    if not m.zrodla:
        raise BladObliczen("Model nie ma źródła zasilania.")
    if not out:
        raise BladObliczen("Źródło nie jest połączone z anteną.")
    return out


def _calka(G, th, polowa):
    """Srednia zysku po pelnej kuli (dla ziemi: tylko gorna polsfera)."""
    w = np.sin(np.radians(th))
    t = np.radians(th[1] - th[0])
    w = w.copy()
    if polowa:
        w[-1] *= 0.5
    return float((G[:, :-1].mean(axis=1) * w).sum() * t / 2)


def _pole_mininec(c, h_lam, eps, sigma, lam, th, ph):
    """Pole dalekie z pradow nad idealna ziemia: odbicie idealne i Fresnela."""
    I = np.array(c.get_current()).ravel()
    L = np.array(c.get_current_segment_length()).ravel()
    r = np.stack([np.array(getattr(c, "get_current_segment_center_" + a)()).ravel() for a in "xyz"], 1)
    # kierunek segmentow: katy silnika to wzniesienie i azymut
    kier = c._kier
    k = 2 * np.pi
    T, F = np.radians(th)[:, None], np.radians(ph)[None, :]
    st, ct, sf, cf = np.sin(T), np.cos(T), np.sin(F), np.cos(F)
    eth, eph = np.zeros((4, len(th), len(ph)), complex)[:2], np.zeros((2, len(th), len(ph)), complex)
    for i in range(len(I)):
        q = I[i] * L[i]
        dx, dy, dz = kier[i]
        faz = np.exp(1j * k * (r[i, 0] * st * cf + r[i, 1] * st * sf))
        pion = np.exp(1j * k * r[i, 2] * ct)
        kat = dx * st * cf + dy * st * sf
        a1, a2 = kat + dz * ct, kat - dz * ct
        s1, s2 = np.sinc(L[i] * a1), np.sinc(L[i] * a2)
        dth = (dx * cf + dy * sf) * ct
        dph = -dx * sf + dy * cf
        eth[0] += q * faz * pion * s1 * (dth - dz * st)
        eph[0] += q * faz * pion * s1 * dph
        eth[1] += q * faz / pion * s2 * (-dth - dz * st)
        eph[1] += q * faz / pion * s2 * dph
    ec = eps - 60j * sigma * lam
    w = np.sqrt(ec - st ** 2)
    rv = (ec * ct - w) / (ec * ct + w)
    rh = (ct - w) / (ct + w)
    ide = np.abs(eth[0] + eth[1]) ** 2 + np.abs(eph[0] - eph[1]) ** 2
    # eth[1] policzono dla fali odbitej z dodatnim znakiem skladowej pionowej
    return ide, np.abs(eth[0] + rv * eth[1]) ** 2, np.abs(eph[0] + rh * eph[1]) ** 2


def krok_kata(m, f, ziemia, h):
    """Krok kata wzniesienia dobrany do najwezszych listkow: lambda / (2 * rozmiar)."""
    P = np.array([p for d in m.druty for p in (d.p1, d.p2)])
    if ziemia == "wolna":
        rozm = float(np.linalg.norm(np.ptp(P, axis=0)))
    else:
        rozm = 2 * float(P[:, 2].max() + h) + float(np.linalg.norm(np.ptp(P[:, :2], axis=0)))
    listek = math.degrees(C_MHZ / f / max(2 * rozm, 1e-9)) * 2
    for d in (1.0, 0.5, 0.25, 0.1):
        if listek / 12 >= d:
            return d
    return 0.1


def krok_azymutu(m, f):
    """(krok charakterystyki, krok calkowania AGT) w azymucie. Charakterystyka anteny o szerokosci D zawiera
    skladowe zmieniajace sie do 2 pi D / lambda razy na obrot: rzadsza siatka falszuje sredni zysk."""
    P = np.array([p[:2] for d in m.druty for p in (d.p1, d.p2)])
    n = 2 * math.pi * float(np.linalg.norm(np.ptp(P, axis=0))) * f / C_MHZ
    return (next((d for d in (2.0, 1.0) if 360 / d >= 5 * n), 0.5),
            next((d for d in (5.0, 4.0, 3.0, 2.0, 1.0) if 360 / d >= 1.2 * n + 20), 0.5))


def krok_calki(m, f, ziemia, h):
    """Krok kata wzniesienia w calkowaniu AGT, wedlug tej samej zasady co krok_azymutu (przy ziemi z odbiciem)."""
    P = np.array([p for d in m.druty for p in (d.p1, d.p2)])
    r = np.ptp(P, axis=0)
    if ziemia != "wolna":
        r[2] = 2 * (P[:, 2].max() + h)
    n = 2 * math.pi * float(np.linalg.norm(r)) * f / C_MHZ
    return next((d for d in (1.0, 0.5, 0.25) if 360 / d >= 1.2 * n + 20), 0.1)


def oblicz(m, f=None, ziemia=None, eps=None, sigma=None, h=0.0, popraw=True, dth=None, dph=None, skoki=True, prady=True, silnik="nec2"):
    """Pelne obliczenie. Zwraca slownik z zyskiem (skala liniowa) [theta, phi] i impedancjami.

    skoki = korekcja skokow srednicy rur (czytniki.skoki); False daje wynik surowego NEC2.
    silnik = "nec2" albo "momwire" (liczy skoki srednicy wprost, wiec bez korekcji).
    """
    import czytniki
    if silnik not in SILNIKI:
        raise BladObliczen(f"Nieznany silnik obliczeń: {silnik}.")
    mw = silnik == "momwire"
    f, ziemia = f or m.f, ziemia or m.ziemia
    czubek = max(max(d.p1[2], d.p2[2]) for d in m.druty) + h
    druty0 = m.druty            # prawdziwe wymiary, bez korekcji srednic
    m2, kor, ost = czytniki.skoki(m, f, ziemia, h)
    if mw:
        kor, ost = ["Silnik momwire liczy skoki średnicy wprost, bez korekcji Leesona."] if kor or ost or m2 is not m else [], []
    elif skoki:
        m = m2
    elif m2 is not m:
        kor, ost = [], ost + ["Korekcja skoków średnicy jest wyłączona, a model jej wymaga. Impedancja, SWR i przód/tył mogą być błędne."]
    eps, sigma = m.eps if eps is None else eps, m.sigma if sigma is None else sigma
    dth = dth or krok_kata(m, f, ziemia, h)
    dph0, dpa = krok_azymutu(m, f)
    dph = dph or dph0
    porty = _porty(m)
    u = _uklad(silnik, m, f, ziemia, eps, sigma, h, porty)
    V, Z, spr = _obwod(m, f, u.Y() if mw else u.Y(porty), porty)
    polowa = ziemia != "wolna"
    nth = int(round((90 if polowa else 180) / dth)) + 1
    nph = int(round(360 / dph)) + 1
    th, ph = np.arange(nth) * dth, np.arange(nph) * dph

    dta = krok_calki(m, f, ziemia, h)
    tha = np.arange(int(round((90 if polowa else 180) / dta)) + 1) * dta

    def agt(bez_strat):
        if mw:
            return _uklad(silnik, m, f, "idealna" if polowa else "wolna", eps, sigma, h, porty, bez_strat).sredni_zysk(V, dpa)
        q = _Uklad(m, f, "idealna" if polowa else "wolna", eps, sigma, h, bez_strat)
        q.pobudz(porty, V)
        a, b = q.charakterystyka(0, len(tha), int(round(360 / dpa)) + 1, dta, dpa)
        return _calka(a + b, tha, polowa)

    P_ = np.array([p for d in m.druty for p in (d.p1, d.p2)])
    if float(np.linalg.norm(np.ptp(P_, axis=0))) * f / C_MHZ > 90:
        uw0 = ["Model jest większy niż 90 długości fali. Siatka kątów może być dla niego za rzadka: zysk i test średniego zysku są przybliżone."]
    else:
        uw0 = []
    straty = any(d.rho for d in m.druty) or any(abs(q.z(f).real) > 0 for q in m.obciazenia)
    uw = uw0 + list(ost)
    try:
        a0 = agt(True)
    except Exception:
        a0 = None
        uw.append("Testu średniego zysku nie udało się policzyć: zysku nie poprawiono, a wiarygodność wyniku jest nieznana.")
    # sprawnosc drutow i obciazen, potrzebna tez do szacunku rezystancji
    eta = 1.0
    if straty and a0:
        try:
            eta = min(1.0, agt(False) / a0)
        except Exception:
            eta = None
    if ziemia in ("sommerfeld", "mininec") and min(min(d.p1[2], d.p2[2]) for d in m.druty) + h < 1e-6:
        if mw:
            uw.append("Drut dotyka ziemi. Silnik momwire daje tu wynik niezależny od podziału na segmenty, ale nie sprawdzono go pomiarem. Opór prawdziwego uziomu nie jest uwzględniony.")
        else:
            uw.append("Drut dotyka ziemi. NEC2 nie modeluje uziomu w gruncie rzeczywistym: „Sommerfeld” i „jak MMANA” mogą się wyraźnie różnić."
                      + (" IMPEDANCJA I SWR SĄ NIEPEWNE: przy „Sommerfeld” zmieniają się z podziałem na segmenty nawet kilka razy. Policz tę antenę silnikiem momwire." if ziemia == "sommerfeld" else ""))
    nisko = min((z for d in m.druty for z in (d.p1[2] + h, d.p2[2] + h) if z > 1e-6), default=1e9)
    if ziemia == "sommerfeld" and nisko < 0.001 * C_MHZ / f:
        uw.append(f"Drut leży tylko {nisko * 1000:.3g} mm nad gruntem, czyli poniżej 0,001 długości fali. Tak nisko wyniki są niepewne: dla podobnej anteny EZNEC i 4nec2 różniły się o 5 % w impedancji.")
    if not mw and (kor or any("skok" in t.lower() for t in ost)):
        uw.append("Antena ma skoki średnicy rur, a NEC2 liczy je tylko w przybliżeniu, także po korekcji Leesona. Policz ją obydwoma silnikami. W testach momwire był tu stabilniejszy i zgodny z MMANA, ale nie potwierdzono tego pomiarem.")
    if mw:
        uw += ["Uwaga silnika momwire (po angielsku): " + t[:400] for t in u.uwagi]
        gv, gh = u.pole(V, th, ph)
        if popraw and a0 and 0.5 < a0 < 2.0:
            gv, gh = gv / a0, gh / a0
        elif popraw and a0:
            uw.append(f"Test średniego zysku = {a0:.2f}: model jest niewiarygodny, zysku nie poprawiono.")
    elif ziemia == "mininec":
        u.pobudz(porty, V)
        c = u.prady()
        c._kier = np.concatenate([np.tile((np.subtract(d.p2, d.p1) / d.dl)[None, :], (d.seg, 1)) for d in m.druty])
        ide, gv, gh = _pole_mininec(c, h, eps, sigma, u.lam, th, ph)
        k = (eta or 1.0) / _calka(ide, th, True)
        if not popraw and a0:       # wynik surowy, tak jak podaje go NEC2
            k *= a0
        if straty and not (a0 and eta):
            uw.append("Nie udało się policzyć strat w drutach i obciążeniach; zysk może być zawyżony.")
        gv, gh = gv * k, gh * k
    else:
        u.pobudz(porty, V)
        gv, gh = u.charakterystyka(0, nth, nph, dth, dph)
        if popraw and a0:
            if 0.5 < a0 < 2.0:
                gv, gh = gv / a0, gh / a0
            else:
                uw.append(f"Test średniego zysku = {a0:.2f}: model jest niewiarygodny, zysku nie poprawiono.")
    gv, gh = gv * spr, gh * spr
    if a0 and not 0.9 <= a0 <= 1.1:
        uw.append(f"Test średniego zysku = {a0:.2f} (dobrze: 0,9–1,1). Impedancja może być niedokładna.")
    if not np.isfinite(gv).all() or not np.isfinite(gh).all():
        raise BladObliczen("Silnik zwrócił błędne liczby. Sprawdź geometrię modelu.")
    G = gv + gh
    i, j = np.unravel_index(int(G[:, :-1].argmax()), G[:, :-1].shape)
    zmien = float(_db(G[i].max()) - _db(G[i].min()))        # zmiennosc w azymucie [dB]
    if G[i, 0] > 0.98 * G[i, j]:        # antena dookolna: nie wybieraj przypadkowego azymutu
        j = 0
    # pozioma antena w wolnej przestrzeni promieniuje jednakowo dookola drutu: kat wzniesienia maksimum jest wtedy dowolny
    blisko = np.nonzero((G[:, :-1] >= 0.9954 * G[:, :-1].max()).any(1))[0]       # 0,02 dB
    piersc = len(blisko) * dth > 20
    if piersc:
        i = min(blisko, key=lambda k: (abs(90 - th[k]), k))         # najblizej horyzontu
        j = int(G[i, :-1].argmax())

    def wierzch(y, k, petla):
        """Poprawka polozenia maksimum (parabola przez 3 punkty), w krokach siatki."""
        n = len(y)
        if not petla and not 0 < k < n - 1:
            return 0.0, float(y[k])
        a, b, c = y[(k - 1) % n], y[k], y[(k + 1) % n]
        m_ = a - 2 * b + c
        if m_ >= 0 or abs(a - c) > 2 * abs(m_):
            return 0.0, float(b)
        t = 0.5 * (a - c) / m_
        return float(t), float(b - 0.25 * (a - c) * t)
    di, maxdb = wierzch(_db(G[:, j]), i, False)
    if piersc:
        di = 0.0
        uw.append("Zysk jest prawie jednakowy w szerokim zakresie kątów wzniesienia, np. dookoła poziomego drutu w wolnej przestrzeni. Podany kąt to tylko kierunek najbliższy horyzontu.")
    dj = wierzch(_db(G[i, :-1]), j, True)[0] if zmien > 0.5 else 0.0
    tyl = float(_db(G[i, (j + (nph - 1) // 2) % (nph - 1)]))
    # Bilans mocy: moc wypromieniowana jest pewniejsza niz prad w szczelinie zrodla. Tylko jedno zrodlo bez sieci.
    zk = None
    if a0 and eta and 0.5 < a0 < 2.0 and len(Z) == 1 and not m.sieci:
        zk = complex(Z[0].real * (eta * a0 + 1 - eta), Z[0].imag)
    pr = None
    if prady:
        try:
            pr = _prady(u, m, V, Z, porty, f, ziemia, eps, sigma, h, druty0)
        except Exception as e:
            uw.append(f"Rozkładu prądu i napięcia nie udało się policzyć ({e}).")
    return dict(silnik=silnik, prady=pr, Zk=zk, sprawnosc=eta, f=f, ziemia=ziemia, eps=eps, sigma=sigma, h=h, th=th, ph=ph, gv=gv, gh=gh, Z=Z, agt=a0, popraw=popraw,
                sprawnosc_sieci=spr, max=maxdb, elew=float(90 - th[i] - di * dth), azym=float(round(ph[j] + dj * dph, 1) % 360),
                fb=float(_db(G[i, j])) - tyl, zmiennosc=zmien, pierscien=piersc, dth=dth, dph=dph, czubek=czubek, uwagi=uw, skoki=kor,
                podzial=dict(czytniki.podzial(replace_druty(m, druty0), f), ek=bool(m.ek) and not mw), strat_agt=straty)


def replace_druty(m, druty):
    from dataclasses import replace
    return m if m.druty is druty else replace(m, druty=druty)


def _prady(u, m, V, Z, porty, f, ziemia, eps, sigma, h, druty0):
    """Prady i napiecia dla mocy 1 W dostarczonej ze zrodel, wartosci skuteczne, faza wzgledem pradu zrodla 1."""
    import prady
    ec = eps - 60j * sigma * C_MHZ / f
    # ladunek odbity: idealna ziemia dokladnie, grunt rzeczywisty w przyblizeniu quasi-statycznym
    wsp = {"wolna": 0.0, "sommerfeld": (ec - 1) / (ec + 1)}.get(ziemia, 1.0)
    if hasattr(u, "prady_ladunki"):         # momwire
        I, q = u.prady_ladunki(V)
        U = prady.potencjal(m.druty, h, q, f, wsp)
        start = u.start
    else:
        I, U = prady.policz(u, m, V, porty, f, h, wsp)
        start = u.start
    zr, P = [], 0.0
    for z, imp in zip(m.zrodla, Z):
        uz, iz = (z.wartosc * imp, z.wartosc) if z.prad else (z.wartosc, z.wartosc / imp)
        zr.append((uz, iz))
        P += (uz * np.conj(iz)).real / 2
    k = 1 / math.sqrt(2 * P) * np.exp(-1j * np.angle(zr[0][1]))
    ob = []
    for q in m.obciazenia:
        i = I[start[q.drut] + q.seg - 1] * k
        zo = complex(q.z(f))
        ob.append((q.opis, i, i * zo, abs(i) ** 2 * zo.real))
    return dict(I=I * k, U=U * k, zrodla=[(a * k, b * k) for a, b in zr], obciazenia=ob, druty=druty0, h=h,
                porty=[p for p in porty], przyblizone=ziemia == "sommerfeld")


def zysk_w(r, elew, azym, pole="c"):
    """Zysk [dBi] w dowolnym kierunku: interpolacja mocy miedzy punktami siatki.

    elew i azym moga byc tablicami. Pod ziemia (elew < 0 przy ziemi) zwraca NaN.
    """
    P = {"c": r["gv"] + r["gh"], "v": r["gv"], "h": r["gh"]}[pole]
    e, a = np.broadcast_arrays(np.asarray(elew, float), np.asarray(azym, float))
    t = (90 - e) / r["dth"]
    q = (a % 360) / r["dph"]
    n, m = P.shape
    zle = (t < -1e-9) | (t > n - 1 + 1e-6)
    t = np.clip(t, 0, n - 1)
    i = np.minimum(t.astype(int), n - 2)
    j = np.minimum(q.astype(int), m - 2)
    x, y = t - i, q - j
    lin = (1 - x) * ((1 - y) * P[i, j] + y * P[i, j + 1]) + x * ((1 - y) * P[i + 1, j] + y * P[i + 1, j + 1])
    if n > 2 and m > 3:
        # Interpolacja 3. stopnia (Catmull-Rom): odtwarza dna glebokich zer, ktore prosta zawyza o kilka dB.
        def wagi(t):
            return ((-t + 2 * t ** 2 - t ** 3) / 2, (2 - 5 * t ** 2 + 3 * t ** 3) / 2, (t + 4 * t ** 2 - 3 * t ** 3) / 2, (t ** 3 - t ** 2) / 2)
        Q = np.vstack([3 * P[0] - 3 * P[1] + P[2], P, 3 * P[-1] - 3 * P[-2] + P[-3]])       # punkty pomocnicze za brzegiem
        wx, wy = wagi(x), wagi(y)
        g = sum(wx[a] * wy[b] * Q[i + a, (j - 1 + b) % (m - 1)] for a in range(4) for b in range(4))
        g = np.where(g > 0, g, lin)
    else:
        g = lin
    return np.where(zle, np.nan, _db(g))


# Progi testu zbieznosci. Przyjete z gory dla wszystkich anten: zysk [dB], impedancja (wzglednie), wspolczynnik odbicia
# (0,025 odpowiada zmianie impedancji o 5 % przy dopasowaniu) i czestotliwosc rezonansu (wzglednie).
PROGI = dict(zysk=0.1, z=0.05, odbicie=0.025, rezonans=0.0025)
AGT_ZLE = 0.05              # tyle test sredniego zysku moze odbiegac od 1
MIN_WZROST = 2.0            # najgestszy podzial musi miec co najmniej tyle razy wiecej segmentow, zeby potwierdzic stabilnosc


def _poziomy(m, gestosc=None, wczytaj=None):
    """Kolejne modele testu zbieznosci: (nazwa, model, ile drutow zageszczono slabiej). .maa z liczba segmentow na fale
    jest czytany od nowa z gestszym podzialem (x 1,5, 2,2 i 3,3), bo wtedy odcinki przy laczeniach tez sa dzielone poprawnie.
    Pozostale: podzial z pliku razy 3 i 5 (liczby nieparzyste zostawiaja zrodlo na swoim miejscu)."""
    import czytniki
    if wczytaj and isinstance(gestosc, int):
        yield str(gestosc), m, 0
        ost, kolejne, proby = gestosc, [int(round(gestosc * k)) for k in (1.5, 2.2, 3.3)], 0
        while kolejne:
            g = kolejne.pop(0)
            zly = yield str(g), wczytaj(g), 0
            if not zly:
                ost = g
            elif proby < 3 and g > 1.2 * ost:       # za krotkie segmenty: jeszcze podzial posredni
                proby, kolejne = proby + 1, [(ost + g) // 2]
            else:
                return
    else:
        yield "x1", m, 0
        for k in (3, 5):
            w, _, pom = czytniki.zagesc(m, k)
            yield f"x{k}", w, pom


def zbieznosc(m, gestosc=None, wczytaj=None, **par):
    """Liczy antene przy 3-4 coraz gestszych podzialach. Zwraca poziomy i roznice miedzy pierwszym a najgestszym.

    Ocene daje ocena_zbieznosci(), bo SWR zalezy od oporu odniesienia wybranego w oknie."""
    f, silnik = par.get("f") or m.f, par.get("silnik", "nec2")
    granica, L, pominiete = 2600 if silnik == "momwire" else 3000, [], []
    P, zly = _poziomy(m, gestosc, wczytaj), None
    while True:
        try:
            nazwa, w, pom = P.send(zly)
        except StopIteration:
            break
        zly = False
        n = sum(d.seg for d in w.druty)
        if L and n <= L[-1]["seg"]:
            continue
        if n > granica:
            if not L:
                raise BladObliczen(f"Test zbieżności wymagałby ponad {granica} segmentów. Model jest za duży.")
            pominiete.append(f"{n} segmentów to za dużo (granica {granica})")
            zly = True
            continue
        kr = min(d.dl / d.seg / d.r for d in w.druty)
        if L and kr < min(1.95, L[0]["da"]):
            pominiete.append(f"{n} segmentów dałoby segmenty krótsze niż 2 promienie drutu")
            zly = True
            continue
        try:
            r = oblicz(w, prady=False, **par)
        except Exception as e:
            if not L:
                raise
            pominiete.append(f"podział na {n} segmentów odrzucony przez silnik ({str(e)[:80]})")
            continue
        L.append(dict(gest=nazwa, seg=n, da=kr, Z=r["Z"], agt=r["agt"], max=r["max"], elew=r["elew"], azym=r["azym"], fb=r["fb"], Zk=r["Zk"],
                      dook=r["zmiennosc"] < 0.5, pominiete=pom, G=_db(r["gv"] + r["gh"]), m=w))
    a, b = L[0], L[-1]
    for p in L:
        waz = a["G"] > a["G"].max() - 10
        p["d_char"] = float(np.abs(a["G"] - p["G"])[waz].max()) if p["G"].shape == a["G"].shape else None
    # Nachylenie dX/df przelicza zmiane reaktancji na przesuniecie rezonansu. Ma sens tylko blisko rezonansu szeregowego.
    nach = None
    try:
        q = {k: v for k, v in par.items() if k in ("ziemia", "eps", "sigma", "h", "skoki")}
        _, z = przemiataj(a["m"], f * 0.997, f * 1.003, 2, f_kor=f, silnik=silnik, **q)
        nach = float(z[1].imag - z[0].imag) / (0.006 * f)           # [om/MHz]
    except Exception:
        pass
    for p in L:
        p["rez"] = -float(p["Z"][0].imag) / nach if nach and nach > 0 and abs(p["Z"][0].imag) < 0.02 * nach * f else None     # odleglosc rezonansu od f [MHz]
        del p["G"], p["m"]
    za, zb = a["Z"][0], b["Z"][0]
    return dict(poziomy=L, dalej=pominiete, f=f, silnik=silnik, d_zysk=b["max"] - a["max"], d_char=b["d_char"], z1=za, z2=zb,
                d_z=abs(zb - za) / abs(za), seg1=a["seg"], seg2=b["seg"], pominiete=b["pominiete"], agt1=a["agt"], agt2=b["agt"], zk1=a["Zk"], zk2=b["Zk"])


def ocena_zbieznosci(q, z0=50.0):
    """Ocena testu: status, opis i dla kazdej wielkosci (nazwa, zmiana od obecnego podzialu, zmiana w ostatnim kroku, prog, stan).

    stan: "stabilny" = obie zmiany w progu; "ustala się" = tylko ostatnia w progu, wiec obecny podzial jest za rzadki;
    "niestabilny" = ostatnia zmiana nadal przekracza prog; None = nie da sie ocenic."""
    L = q["poziomy"]
    gam = lambda z: (z - z0) / (z + z0)
    miary = [("zysk maksymalny", "zysk", "dB", lambda p, r: abs(p["max"] - r["max"])),
             ("impedancja", "z", "%", lambda p, r: max(abs(x - y) / max(abs(y), 1e-9) for x, y in zip(p["Z"], r["Z"]))),
             ("SWR", "odbicie", "Γ", lambda p, r: max(abs(gam(x) - gam(y)) for x, y in zip(p["Z"], r["Z"]))),
             ("rezonans", "rezonans", "%", lambda p, r: abs(p["rez"] - r["rez"]) / q["f"] if p["rez"] is not None and r["rez"] is not None else None)]
    W = []
    for nazwa, k, jedn, fn in miary:
        od = fn(L[0], L[-1])
        kr = fn(L[-2], L[-1]) if len(L) > 1 else None
        if od is None or kr is None:
            stan = None
        elif len(L) < 3:                # dwa podzialy: niestabilnosc widac, stabilnosci nie mozna potwierdzic
            stan = "niestabilny" if od > PROGI[k] else None
        else:
            stan = "niestabilny" if kr > PROGI[k] else "stabilny" if od <= PROGI[k] else "ustala się"
        W.append(dict(nazwa=nazwa, klucz=k, jedn=jedn, od=od, krok=kr, prog=PROGI[k], stan=stan))
    if len(L) >= 3 and L[-1]["seg"] < MIN_WZROST * L[0]["seg"]:       # waski zakres: niestabilnosc widac, stabilnosci nie mozna potwierdzic
        for w in W:
            w["stan"] = "niestabilny" if w["stan"] == "niestabilny" or w["od"] is not None and w["od"] > w["prog"] else None
    S = [w["stan"] for w in W if w["stan"]]
    agt = next((p["agt"] for p in (L[0], L[-1]) if p["agt"] is None or abs(p["agt"] - 1) > AGT_ZLE), 1.0)
    if not S and agt == 1.0:
        return dict(status="nieoceniony", miary=W, opis="Udało się policzyć za mało podziałów (potrzeba co najmniej 3)." if len(L) < 3 else
                    f"Podziału nie dało się zagęścić co najmniej {MIN_WZROST:g} razy, bo druty są za grube. Dotąd wynik był stabilny, ale to za mało, by to potwierdzić.")
    if agt is None or agt != 1.0:
        zly = "Testu średniego zysku nie policzono" if agt is None else f"Test średniego zysku odbiega od 1 o {100 * abs(agt - 1):.0f} %"
        return dict(status="niezbieżny" if "niestabilny" in S and W[0]["stan"] != "stabilny" else "częściowo zbieżny", miary=W,
                    opis=zly + (". Zmienia się też: " + ", ".join(w["nazwa"] for w in W if w["stan"] == "niestabilny") + ". Tych wielkości nie używaj do projektowania." if "niestabilny" in S
                                else ", więc nawet stabilny wynik może być błędny."))
    if all(s == "stabilny" for s in S):
        return dict(status="zbieżny", miary=W, opis="Podział na segmenty nie zmienia wyniku ponad progi. Nie wyklucza to innych błędów modelu.")
    if W[0]["stan"] == "niestabilny" and W[1]["stan"] == "niestabilny":
        return dict(status="niezbieżny", miary=W, opis="Zysk i impedancja zmieniają się z każdym podziałem. Nie używaj tego wyniku.")
    zle = [w["nazwa"] for w in W if w["stan"] == "niestabilny"]
    if len(L) < 3:
        return dict(status="częściowo zbieżny" if W[0]["stan"] is None else "niezbieżny", miary=W,
                    opis="Policzono tylko dwa podziały, a między nimi zmieniły się: " + ", ".join(zle) + ". Tych wielkości nie używaj do projektowania.")
    if zle:
        return dict(status="częściowo zbieżny", miary=W, opis="Z każdym podziałem nadal zmienia się: " + ", ".join(zle) + ". Tych wielkości nie używaj do projektowania.")
    return dict(status="częściowo zbieżny", miary=W, opis="Wynik ustala się dopiero przy gęstszym podziale. Wybierz „automatycznie” albo większą liczbę segmentów.")


def powody_dwoch(r):
    """Dlaczego warto policzyc antene takze drugim silnikiem (pusta lista = brak powodu)."""
    P, q = [], r.get("podzial") or {}
    if r["silnik"] == "nec2":
        if any("średnicy" in t for t in r["uwagi"]) or r["skoki"]:
            P.append("skok średnicy rur")
        if q.get("zrodla"):
            P.append("zasilanie przy węźle wielu drutów lub skoku średnicy")
        if q and q["da"][0] < 2 and not q["ek"]:
            P.append("segmenty krótsze niż 2 promienie drutu")
        if any("Drut dotyka ziemi" in t for t in r["uwagi"]):
            P.append("drut dotyka ziemi")
    if r["agt"] and abs(r["agt"] - 1) > AGT_ZLE:
        P.append("test średniego zysku daleki od 1")
    return P


MAKS_PUNKTOW = 1000         # najwiecej czestotliwosci na krzywej SWR
GRANICA_MW = 1500          # to samo dla silnika momwire, ktory liczy duze modele wolniej
GRANICA_SEG = 2600         # dobor podzialu: najwiecej segmentow w jednym obliczeniu


def dobierz(plik, zmiany=None, **par):
    """Liczy model przy kilku podzialach i wybiera ten, dla ktorego test sredniego zysku (AGT) jest najblizej 1.

    Samo zageszczanie nie wystarcza: w NEC2 impedancja anten z grubymi rurami albo z wieloma drutami przy zrodle
    dryfuje dalej i nie ustala sie. AGT mowi, czy moc zrodla zgadza sie z moca wypromieniowana.
    Niepewnosc = rozrzut R i X miedzy wybranym podzialem i jego sasiadami. To oszacowanie, nie gwarancja.
    Zwraca wynik oblicz() z polem "dobor".
    """
    import czytniki
    maa = os.path.splitext(plik)[1].lower() in (".maa", ".mma")
    L, pominiete, kr0, blad = [], [], None, None
    f, granica = par.get("f"), GRANICA_MW if par.get("silnik") == "momwire" else GRANICA_SEG
    for g in ((60, 90, 135, 200, 300) if maa else ("x1", "x3", "x5")):
        m = czytniki.wczytaj(plik, g, f, zmiany)
        n = sum(d.seg for d in m.druty)
        kr = min(d.dl / d.seg / d.r for d in m.druty)
        kr0 = kr if kr0 is None else kr0
        if L and n == L[-1]["seg"]:
            continue
        if L and n > granica:
            pominiete.append(f"{n} segmentów to za dużo (granica {granica})")
            break
        if L and kr < min(1.95, kr0):
            pominiete.append("gęstszy podział dałby segmenty krótsze niż 2 promienie drutu")
            break
        try:
            r = oblicz(m, **par)
        except Exception as e:
            blad = e
            pominiete.append(f"podział {str(g).replace('x', '× ')} odrzucony przez silnik")
            continue
        L.append(dict(gest=g, seg=n, Z=r["Z"], agt=r["agt"], max=r["max"], r=r))
        if len(L) > 2:          # dwa kolejne kroki bez zmian: dalsze liczenie nic nie wniesie
            a, b, c = L[-3:]
            if all(abs(p - q) <= 0.005 * abs(q) for u, v in ((a, b), (b, c)) for p, q in zip(u["Z"], v["Z"])):
                break
    if not L:
        raise blad
    odl = [abs(p["agt"] - 1) if p["agt"] else 9.0 for p in L]
    i = max(k for k in range(len(L)) if odl[k] <= min(odl) + 0.003)         # przy remisie gestszy
    S = L[max(0, i - 1):i + 2]
    zakr = []
    for k, z in enumerate(L[i]["Z"]):
        q = [p["Z"][k] for p in S]
        if i == len(L) - 1 and i:           # brak gestszego sasiada: wynik moze dryfowac dalej o tyle samo
            q.append(2 * z - q[0])
        R, X = [max(v.real, min(z.real, 0.0)) for v in q], [v.imag for v in q]
        if k == 0 and L[i]["r"]["Zk"]:
            R.append(L[i]["r"]["Zk"].real)
        zakr.append((min(R), max(R), min(X), max(X)))
    r = L[i]["r"]
    skok = any("Nieskorygowany skok" in t or "średnicy jest wyłączona" in t for t in r["uwagi"])      # tego bledu rozrzut nie obejmuje
    r["dobor"] = dict(skok=skok, gest=L[i]["gest"], seg=L[i]["seg"], poziomy=[{k: p[k] for k in ("gest", "seg", "Z", "agt", "max")} for p in L],
                      zakres=zakr, brzeg=i == len(L) - 1 and len(L) > 1, pominiete=pominiete)
    return r


def swr_zakres(zakres, z0):
    """Najmniejszy i najwiekszy SWR dla prostokata niepewnosci (Rmin, Rmax, Xmin, Xmax)."""
    a, b, c, d = zakres
    R, X = np.linspace(a, b, 41), np.linspace(c, d, 41)
    if a <= z0 <= b:
        R = np.append(R, z0)
    if c <= 0 <= d:
        X = np.append(X, 0.0)
    s = swr(R[:, None] + 1j * X[None, :], z0)
    return float(s.min()), float(s.max())


def test_wzorcowy(silnik="nec2"):
    """Porownanie silnika z wynikami znanymi z teorii. [(opis, wynik, wzorzec, tolerancja, jednostka)]"""
    from czytniki import Drut, Model, Zrodlo
    f, lam = 300.0, C_MHZ / 300.0

    def model(p1, p2, n, r, s, ziemia="wolna"):
        return Model(f=f, druty=[Drut(p1, p2, r, n, 1)], zrodla=[Zrodlo([(0, s, 1.0)])], ziemia=ziemia)
    w = []
    q = oblicz(model((0, 0, -lam / 4), (0, 0, lam / 4), 41, 1e-5 * lam, 21), silnik=silnik)
    w += [("Dipol 1/2 fali, wolna przestrzeń: zysk", q["max"], 2.15, 0.03, "dBi"),
          ("Dipol 1/2 fali: test średniego zysku", q["agt"], 1.0, 0.01, "")]
    zd = q["Z"][0]
    q = oblicz(model((0, 0, -lam / 100), (0, 0, lam / 100), 11, 1e-5 * lam, 6), silnik=silnik)
    w.append(("Krótki dipol, wolna przestrzeń: zysk", q["max"], 1.76, 0.03, "dBi"))
    q = oblicz(model((0, 0, 0), (0, 0, lam / 4), 21, 1e-5 * lam, 1, "idealna"), silnik=silnik)
    w += [("Unipol 1/4 fali, idealna ziemia: zysk", q["max"], 5.15, 0.05, "dBi"),
          ("Unipol 1/4 fali: |Z| jako połowa |Z| dipola (zasada odbić)", abs(q["Z"][0]), abs(zd) / 2, 0.02 * abs(zd) / 2, "Ω")]
    # grunt rzeczywisty: krotki dipol pionowy kontra wzor z rownania Fresnela
    h, eps, sig = 1.0 * lam, 13.0, 0.005
    mm = model((0, 0, h - lam / 200), (0, 0, h + lam / 200), 5, 1e-5 * lam, 3, "mininec")
    q = oblicz(mm, eps=eps, sigma=sig, silnik=silnik)
    e = np.radians(np.arange(3, 80, 1.0))
    ec = eps - 60j * sig * lam
    z = np.sqrt(ec - np.cos(e) ** 2)
    rv = (ec * np.sin(e) - z) / (ec * np.sin(e) + z)
    fz = np.exp(-4j * np.pi * h / lam * np.sin(e))
    t = np.cos(e) ** 2 * np.abs(1 + rv * fz) ** 2
    ee = np.radians(np.arange(0, 90.01, 0.1))
    ide = np.cos(ee) ** 2 * np.abs(1 + np.exp(-4j * np.pi * h / lam * np.sin(ee))) ** 2
    norm = np.trapezoid(ide * np.cos(ee), ee) / 2
    roz = np.abs(zysk_w(q, np.degrees(e), 0.0) - _db(t / norm))
    w.append(("Grunt rzeczywisty: największa różnica od wzoru Fresnela", float(roz.max()), 0.0, 0.1, "dB"))
    return w


def przemiataj(m, f1, f2, n, ziemia=None, eps=None, sigma=None, h=0.0, skoki=True, f_kor=None, czesc=(0, 1), silnik="nec2"):
    """Impedancja zrodla 1 w zakresie f1..f2. f_kor = czestotliwosc, dla ktorej dobiera sie korekcje srednic
    (ta sama co w tabeli); bez niej srodek zakresu. czesc = (i, k): tylko co k-ta czestotliwosc, od i-tej."""
    import czytniki
    ziemia = ziemia or m.ziemia
    if skoki and silnik != "momwire":
        m = czytniki.skoki(m, f_kor or (f1 + f2) / 2, ziemia, h)[0]
    eps, sigma = m.eps if eps is None else eps, m.sigma if sigma is None else sigma
    porty, fs, zs = _porty(m), np.linspace(f1, f2, n)[czesc[0]::czesc[1]], []
    for f in fs:
        u = _uklad(silnik, m, float(f), ziemia, eps, sigma, h, porty)
        zs.append(_obwod(m, float(f), u.Y() if silnik == "momwire" else u.Y(porty), porty)[1][0])
    return fs, np.array(zs)


def rezonanse(m, f1, f2, krok=0.01, ziemia=None, eps=None, sigma=None, h=0.0, skoki=True, f_kor=None, silnik="nec2", z0=50.0):
    """Impedancja w szerokim zakresie z zageszczaniem tam, gdzie szybko sie zmienia, i miejsca, w ktorych X = 0.

    Punkty startowe co krok (wzglednie). Zwraca (f, Z, [(f, Z, "szeregowy"|"równoległy")]).
    Szeroki zakres dzieli sie na pasy (pasy_rezonansow), kazdy z podzialem na segmenty dla swojej gornej czestotliwosci."""
    import czytniki
    ziemia = ziemia or m.ziemia
    if skoki and silnik != "momwire":
        m = czytniki.skoki(m, f_kor or m.f, ziemia, h)[0]
    eps, sigma = m.eps if eps is None else eps, m.sigma if sigma is None else sigma
    porty, W = _porty(m), {}

    def z(f):
        f = float(f)
        if f not in W:
            u = _uklad(silnik, m, f, ziemia, eps, sigma, h, porty)
            W[f] = complex(_obwod(m, f, u.Y() if silnik == "momwire" else u.Y(porty), porty)[1][0])
        return W[f]

    def g(f):
        return (z(f) - z0) / (z(f) + z0)
    F = np.geomspace(f1, f2, max(4, math.ceil(math.log(f2 / f1) / krok)) + 1)
    kol = list(zip(F, F[1:]))
    while kol:
        a, b = kol.pop()
        if abs(g(a) - g(b)) > 0.25 and b / a > 1.0004:
            c = math.sqrt(a * b)
            kol += [(a, c), (c, b)]
    P, zera = sorted(W), []
    for a, b in zip(P, P[1:]):
        xa, xb = z(a).imag, z(b).imag
        if xa * xb >= 0:
            continue
        typ = "szeregowy" if xa < 0 else "równoległy"
        for _ in range(40):             # Im(odbicia) ma ten sam znak co X, a jest ograniczone takze przy bardzo duzym |Z|
            if b / a - 1 < 1e-6:
                break
            ga, gb = g(a).imag, g(b).imag
            t = min(max(ga / (ga - gb), .05), .95)
            c = a + (b - a) * t
            if g(c).imag == 0:
                a = b = c
                break
            a, b = (c, b) if g(c).imag * ga > 0 else (a, c)
        c = min((a, b), key=lambda x: abs(g(x).imag))
        zera.append((c, z(c), typ))
    P = sorted(W)
    return np.array(P), np.array([W[f] for f in P]), zera


def pasy_rezonansow(f1, f2):
    """Pasy o stosunku czestotliwosci najwyzej 1,2; sasiednie maja wspolny punkt."""
    n = max(1, math.ceil(math.log(f2 / f1) / math.log(1.2)))
    F = [float(x) for x in np.geomspace(f1, f2, n + 1)]
    F[0], F[-1] = float(f1), float(f2)
    return list(zip(F, F[1:]))


def scal_pasy(W):
    """Laczy wyniki kolejnych pasow. W punkcie wspolnym zostaje wynik nizszego pasa. Gdy znak X rozni sie tam miedzy
    pasami (inny podzial na segmenty), rezonans lezy na granicy i jest dopisany."""
    f, z, zera = [np.asarray(W[0][0])], [np.asarray(W[0][1])], list(W[0][2])
    for p, q in zip(W, W[1:]):
        a, b = complex(p[1][-1]), complex(q[1][0])
        if a.imag * b.imag < 0:
            zera.append((float(q[0][0]), (a + b) / 2, "szeregowy" if a.imag < 0 else "równoległy"))
        f.append(np.asarray(q[0])[1:])
        z.append(np.asarray(q[1])[1:])
        zera += q[2]
    return np.concatenate(f), np.concatenate(z), sorted(zera, key=lambda x: x[0])


def minima_swr(f, z, z0, prog=3.0):
    """Lokalne minima SWR ponizej progu: [(f, SWR)]. Miedzy punktami wspolczynnik odbicia jest interpolowany parabola."""
    f, g, out = np.asarray(f, float), (np.asarray(z) - z0) / (np.asarray(z) + z0), []
    a = np.abs(g)
    for k in range(1, len(f) - 1):
        if a[k] <= a[k - 1] and a[k] < a[k + 1]:
            x, y = f[k - 1:k + 2], g[k - 1:k + 2]
            t = np.linspace(x[0], x[2], 401)
            q = np.abs(sum(y[i] * np.prod([(t - x[j]) / (x[i] - x[j]) for j in range(3) if j != i], axis=0) for i in range(3)))
            s = (1 + q.min()) / max(1 - q.min(), 1e-6)
            if s <= prog:
                out.append((float(t[q.argmin()]), float(s)))
    return out


def zalecane_punkty(f1, f2):
    """Liczba punktow, przy ktorej krok nie przekracza 0,2% czestotliwosci. Dla przykladow programu lamana miedzy
    punktami odbiega wtedy od gestej krzywej SWR najwyzej o ok. 1% (sprawdzone przy 801 punktach, SWR do 5)."""
    n = 2 * (f2 - f1) / (f1 + f2) / 0.002 + 1
    return next((x for x in (41, 101, 201, 401) if n <= x + 1e-6), MAKS_PUNKTOW)


def swr(z, z0):
    g = np.abs((z - z0) / (z + z0))
    return np.where(g < 1, np.minimum((1 + g) / (1 - np.minimum(g, 0.999999)), 9999.0), 9999.0)


def return_loss(z, z0):
    """Tlumienie odbicia -20 log10 |Gamma| [dB], dodatnie. Dopasowanie idealne = nieskonczonosc."""
    with np.errstate(divide="ignore"):
        return -20 * np.log10(np.abs((z - z0) / (z + z0)))


def zastepcze(z, f):
    """Uklad zastepczy impedancji z przy f [MHz].

    Rs, Xs: polaczenie szeregowe. Rp, Xp: rownolegle, o tej samej impedancji (1/z = 1/Rp + 1/(j Xp)).
    Ls [H] istnieje tylko dla Xs > 0, Cs [F] tylko dla Xs < 0; brakujace = None.
    """
    z, w = complex(z), 2e6 * math.pi * f
    m = abs(z) ** 2
    return dict(Rs=z.real, Xs=z.imag, Rp=m / z.real if z.real else math.inf, Xp=m / z.imag if z.imag else math.inf,
                Ls=z.imag / w if z.imag > 0 else None, Cs=-1 / (w * z.imag) if z.imag < 0 else None)


# ---- wywolania dla osobnego procesu (funkcje musza byc na poziomie modulu)
def zadanie(rodzaj, plik, gestosc, par):
    import czytniki
    try:
        if rodzaj == "wzorzec":
            return ("ok", [(SILNIKI[s] + ": " + w[0], *w[1:]) for s in SILNIKI for w in test_wzorcowy(s)])
        if rodzaj == "kreator":
            import kreator
            return ("ok", kreator.zaprojektuj(**par))
        zm = par.pop("zmiany", None)
        if rodzaj == "stroj":
            import wymiary
            return ("ok", wymiary.stroj(plik, gestosc, zmiany=zm, **par))
        fp = par.pop("f_podzial", None) or par.get("f2") or par.get("f")
        if gestosc == "auto":
            if rodzaj == "char":
                return ("ok", dobierz(plik, zm, **par))
            q = {k: v for k, v in par.items() if k in ("ziemia", "eps", "sigma", "h", "skoki", "popraw", "silnik")}      # ten sam dobor co w tabeli
            gestosc = dobierz(plik, zm, f=par.get("f_kor") or par.get("f"), prady=False, **q)["dobor"]["gest"]
        m = czytniki.wczytaj(plik, gestosc, fp, zm)
        if rodzaj == "rezonanse":
            return ("ok", rezonanse(m, **par))
        if rodzaj == "swr":
            return ("ok", przemiataj(m, **par))
        if rodzaj == "zbieznosc":
            maa = isinstance(m.pierwotne, dict) and m.format.startswith("MMANA") and isinstance(gestosc, int)
            return ("ok", zbieznosc(m, gestosc if maa else None, (lambda g: czytniki.wczytaj(plik, g, fp, zm)) if maa else None, **par))
        return ("ok", oblicz(m, **par))
    except (BladObliczen, czytniki.BladPliku) as e:
        return ("blad", str(e))
    except Exception as e:
        t = str(e)
        if "Unknown" in t:
            t = "odrzucił geometrię (najczęściej: segmenty krótsze od promienia drutu lub druty zbyt blisko siebie). Dla plików .maa zmniejsz „Segmentów na falę”, np. do 60"
        return ("blad", f"Silnik {SILNIKI.get(par.get('silnik'), 'NEC2')}: {t}")
