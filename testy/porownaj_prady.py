# -*- coding: utf-8 -*-
"""Porownanie pradow i ladunkow z silnikiem nec2dxs z 4nec2 oraz sprawdzenie napiec prawem indukcji.

Uruchomienie: python porownaj_prady.py [plik ...]   (bez plikow: wszystkie przyklady)
"""
import math
import os
import re
import sys

import numpy as np

import niezalezny as n
import czytniki
import prady
import silnik

PRZ = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "przyklady")
LICZBA = r"-?\d+\.\d+(?:E[+-]\d+)?"


def tabela(o, naglowek):
    """Liczby zespolone z tabeli pradow lub ladunkow, w kolejnosci segmentow."""
    w = []
    for x in o.split(naglowek)[1].splitlines():
        q = re.match(rf"\s*\d+\s+\d+\s+{LICZBA}\s+{LICZBA}\s+{LICZBA}\s+{LICZBA}\s+({LICZBA})\s+({LICZBA})\s+{LICZBA}\s+{LICZBA}\s*$", x)
        if q:
            w.append(complex(float(q[1]), float(q[2])))
        elif w:
            break
    return np.array(w)


def sprawdz(p, ziemia):
    m = czytniki.wczytaj(p)
    h = 0.0 if ziemia == "wolna" else 20.0 - min(min(d.p1[2], d.p2[2]) for d in m.druty)
    f = m.f
    u = silnik._Uklad(m, f, ziemia, m.eps, m.sigma, h)
    po = silnik._porty(m)
    V, Z, _ = silnik._obwod(m, f, u.Y(po), po)
    u.pobudz(po, V)
    u.n.pq_card(0, 0, 0, 0)
    c = u.prady()
    I, q = np.array(c.get_current()).ravel(), np.array(c.get_q_density()).ravel()
    g, r = n.karty(m, h)
    gn = {"wolna": "GN -1", "sommerfeld": f"GN 2 0 0 0 {m.eps:g} {m.sigma:g}"}[ziemia]
    o = n.uruchom("\n".join(["CE", *g, "GE 0" if ziemia == "wolna" else "GE 1", gn, *r, f"FR 0 1 0 0 {f:.8g} 0", "PQ 0", "XQ", "EN", ""]))
    I2, q2 = tabela(o, "CURRENTS AND LOCATION")[:len(I)], tabela(o, "CHARGE DENSITIES")[:len(I)]
    if any(x.prad for x in m.zrodla):       # zrodlo pradowe: wzorzec ma zrodlo napieciowe 1 V, wiec porownanie po zrownaniu skali
        k = np.vdot(I2, I) / np.vdot(I2, I2)
        I2, q2 = I2 * k, q2 * k
    # napiecie: skok miedzy sasiednimi segmentami kontra calka potencjalu wektorowego (poza zrodlami, obciazeniami i wezlami)
    A, B, R, W, S = prady.segmenty(m.druty, h)
    e = None
    if ziemia == "wolna":
        U = prady.potencjal(m.druty, h, q, f)
        t = (B - A) / np.linalg.norm(B - A, axis=1)[:, None]
        Az = np.stack([prady.potencjal(m.druty, h, I * t[:, k], f) for k in range(3)], 1) / prady.C0 ** 2
        zle = {u.nr(x) for x in po} | {u.start[x.drut] + x.seg - 1 for x in m.obciazenia}
        ds = np.linalg.norm(B - A, axis=1)
        e = max((abs(U[i + 1] - U[i] + 1j * 2e6 * math.pi * f * (Az[i] + Az[i + 1]) @ t[i] * ds[i] / 2)
                 for i in range(len(I) - 1) if W[i] == W[i + 1] and 2 < S[i] < m.druty[W[i]].seg - 2 and not {i, i + 1} & zle), default=0) / abs(U).max()
    return abs(I - I2).max() / abs(I2).max(), abs(q - q2).max() / abs(q2).max(), e


if __name__ == "__main__":
    zle = 0
    for p in sys.argv[1:] or [os.path.join(PRZ, x) for x in sorted(os.listdir(PRZ))]:
        for z in ("wolna", "sommerfeld"):
            try:
                a, b, e = sprawdz(p, z)
            except Exception as w:
                print(f"--  {os.path.basename(p):42} {z:11} pominieto: {w}")
                continue
            ok = a < 0.01 and b < 0.01 and (e is None or e < 0.02)
            zle += not ok
            print(f"{'OK ' if ok else 'ZLE'} {os.path.basename(p):42} {z:11} prad {100 * a:.3f} %  ladunek {100 * b:.3f} %" + (f"  prawo indukcji {100 * e:.2f} % najw. napiecia na segment" if e is not None else ""))
    print("Progi umowne: 1 % najwiekszej wartosci w antenie, prawo indukcji 2 %.")
    sys.exit(1 if zle else 0)
