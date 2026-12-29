# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
"""Rozklad pradu i napiecia wzdluz przewodow anteny.

Prad: wprost z silnika NEC2 (srodek kazdego segmentu).
Napiecie: potencjal skalarny powierzchni przewodu wzgledem nieskonczonosci (przy ziemi: wzgledem ziemi),
    U = 1/(4 pi eps0) * suma q_j * calka exp(-jkR)/R ds,
liczony z ladunkow silnika. Miedzy segmentami spelnia prawo indukcji dU/ds = -j w A, a w szczelinie zrodla skacze
o napiecie zrodla (minus j w A). Miedzy dalekimi punktami anteny napiecie zalezy od drogi pomiaru, dlatego jest to
wielkosc umowna, dobra do oceny izolacji, a nie do liczenia mocy.
"""
import math
from collections import defaultdict

import numpy as np

EPS0 = 8.8541878128e-12
C0 = 299792458.0


def segmenty(druty, h=0.0):
    """(poczatki, konce, promienie, numer drutu, numer segmentu od 1) wszystkich segmentow w kolejnosci silnika."""
    A, B, R, W, S = [], [], [], [], []
    for i, d in enumerate(druty):
        p, q = np.array(d.p1, float), np.array(d.p2, float)
        t = np.arange(d.seg + 1)[:, None] / d.seg
        P = p + (q - p) * t
        P[:, 2] += h
        A.append(P[:-1])
        B.append(P[1:])
        R += [d.r] * d.seg
        W += [i] * d.seg
        S += range(1, d.seg + 1)
    return np.concatenate(A), np.concatenate(B), np.array(R), np.array(W), np.array(S)


def potencjal(druty, h, q, f, odbicie=0.0):
    """Potencjal [V] w srodku kazdego segmentu z gestosci ladunku q [C/m]. odbicie = wspolczynnik ladunku odbitego w ziemi."""
    A, B, R, _, _ = segmenty(druty, h)
    k = 2e6 * math.pi * f / C0
    C = (A + B) / 2
    x, w = np.polynomial.legendre.leggauss(4)
    U = np.zeros(len(q), complex)
    lustro = np.array([1.0, 1.0, -1.0])
    for wsp, a, b in [(1.0, A, B)] + ([(-odbicie, A * lustro, B * lustro)] if odbicie else []):
        d = np.linalg.norm(b - a, axis=1)
        t = (b - a) / d[:, None]
        for n in range(0, len(q), 400):             # porcjami, zeby duzy model nie zajal calej pamieci
            v = C[n:n + 400, None, :] - a[None]
            s = (v * t).sum(2)
            # odleglosc liczona od osi do powierzchni przewodu, na ktorym lezy punkt
            r2 = np.maximum((v ** 2).sum(2) - s ** 2, 0) + R[n:n + 400, None] ** 2
            r = np.sqrt(r2)
            I = (np.arcsinh((d - s) / r) + np.arcsinh(s / r)).astype(complex)
            for u, g in zip(x, w):
                RR = np.sqrt((s - d * (1 + u) / 2) ** 2 + r2)
                I += g * d / 2 * (np.exp(-1j * k * RR) - 1) / RR
            U[n:n + 400] += wsp * (I * q).sum(1)
    return U / (4 * math.pi * EPS0)


def przewody(druty, porty, I=None, h=0.0):
    """Laczy druty w ciagle przewody. Na rozgalezieniu przewod biegnie dalej tylko na wprost (do 10 stopni).

    porty = [(drut, segment)] zrodel i linii. Zwraca liste slownikow: druty (od 1), seg (indeksy segmentow po kolei),
    znak (+1/-1: kierunek pradu silnika wzgledem przewodu), s (polozenie [m]), dl, promiennik (zasilany i istotny).
    Kierunek przewodu: od dolu do gory, a poziomych w strone rosnacych X, Y.
    """
    wez = defaultdict(list)
    kl = lambda p: tuple(round(float(x), 4) + 0.0 for x in p)
    for i, d in enumerate(druty):
        for p in (d.p1, d.p2):
            wez[kl(p)].append(i)
    start = np.cumsum([0] + [d.seg for d in druty])
    zuzyte = set()

    def idz(i, q):
        """Od konca q drutu i dalej: [(drut, zgodny kierunek)]."""
        out = []
        while True:
            d = druty[i]
            w = np.subtract(q, d.p1 if kl(d.p2) == q else d.p2)
            w = w / np.linalg.norm(w)
            s = [j for j in wez[q] if j not in zuzyte]
            if len(wez[q]) != 2:
                def zgodnosc(j):
                    e = druty[j]
                    v = np.subtract(e.p2, e.p1) if kl(e.p1) == q else np.subtract(e.p1, e.p2)
                    return float(v @ w / np.linalg.norm(v))
                s = [j for j in s if zgodnosc(j) > math.cos(math.radians(10))]
            if len(s) != 1:
                return out
            i = s[0]
            zuzyte.add(i)
            zg = kl(druty[i].p1) == q
            out.append((i, zg))
            q = kl(druty[i].p2 if zg else druty[i].p1)

    def zbuduj(i):
        zuzyte.add(i)
        d = druty[i]
        przod = idz(i, kl(d.p2))
        tyl = idz(i, kl(d.p1))
        L = [(j, not z) for j, z in reversed(tyl)] + [(i, True)] + przod
        pocz = druty[L[0][0]].p1 if L[0][1] else druty[L[0][0]].p2
        kon = druty[L[-1][0]].p2 if L[-1][1] else druty[L[-1][0]].p1
        if (round(kon[2] - pocz[2], 4), round(kon[0] - pocz[0], 4), round(kon[1] - pocz[1], 4)) < (0, 0, 0):
            L = [(j, not z) for j, z in reversed(L)]
        seg, znak, s, x = [], [], [], 0.0
        for j, z in L:
            n, dl = druty[j].seg, druty[j].dl / druty[j].seg
            k = range(start[j], start[j] + n)
            seg += k if z else reversed(k)
            znak += [1 if z else -1] * n
            s += [x + dl * (m + .5) for m in range(n)]
            x += druty[j].dl
        return dict(druty=[j + 1 for j, _ in L], seg=np.array(seg), znak=np.array(znak), s=np.array(s), dl=x, promiennik=False)

    P = [zbuduj(w) for w, _ in porty if w not in zuzyte]
    zas = len(P)
    P += [zbuduj(i) for i in range(len(druty)) if i not in zuzyte]
    if I is not None and zas:
        # krociutki drucik, do ktorego podlaczono zrodlo linii zasilajacej, nie jest promiennikiem
        dl = np.concatenate([[d.dl / d.seg] * d.seg for d in druty])
        waga = [float((np.abs(I[p["seg"]]) * dl[p["seg"]]).sum()) for p in P[:zas]]
        for p, w in zip(P, waga):
            p["promiennik"] = w >= 0.05 * max(waga)
    else:
        for p in P[:zas]:
            p["promiennik"] = True
    P.sort(key=lambda p: not p["promiennik"])
    return P


def policz(u, m, V, porty, f, h, wsp):
    """Prady i napiecia przy mocy zasilania 1 W, wartosci skuteczne. m = model, ktory policzyl silnik (_Uklad u)."""
    u.pobudz(porty, V)
    u.n.pq_card(0, 0, 0, 0)
    c = u.prady()
    I, q = np.array(c.get_current()).ravel(), np.array(c.get_q_density()).ravel()
    if len(I) != u.nseg or len(q) != u.nseg:
        raise ValueError("silnik nie podał prądów wszystkich segmentów")
    return I, potencjal(m.druty, h, q, f, wsp)
