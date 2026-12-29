# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Dopasowanie anteny do kabla: cewka lub kondensator w szereg, uklad L, odcinek cwiercfalowy. Dane cewki do nawiniecia.

Uklad = lista elementow od nadajnika do anteny:
  dict(t="L"|"C", w=[H]|[F], s=True w szereg / False rownolegle)     dict(t="TL", z0, dl [m] dlugosc fizyczna, vf)
Cewka ma dobroc Q, kondensatory i odcinki linii sa bez strat. Elementy leza na zaciskach anteny, przed kablem.
"""
import cmath
import math

C_MHZ = 299.792458
# impedancje falowe odcinkow, ktore da sie zrobic ze zwyklego kabla
LINIE = [(25.0, "2 × 50 Ω równolegle"), (37.5, "2 × 75 Ω równolegle"), (75.0, "75 Ω"), (93.0, "93 Ω")]


def _swr(z, z0):
    g = abs((z - z0) / (z + z0)) if z.real > 0 else 1.0
    return (1 + g) / (1 - g) if g < 0.9998 else 9999.0


def _imp(e, f, Q):
    w = 2e6 * math.pi * f
    return complex(w * e["w"] / Q if Q else 0.0, w * e["w"]) if e["t"] == "L" else 1 / (1j * w * e["w"])


def _elektr(e, f):
    return 2 * math.pi * f * e["dl"] / (C_MHZ * e["vf"])


def przenies(el, z, f, Q=0.0):
    """Impedancje kolejnych punktow od anteny do nadajnika: [z anteny, ..., z wejscia]."""
    w = [complex(z)]
    for e in reversed(el):
        z = w[-1]
        if e["t"] == "TL":
            t = cmath.tan(_elektr(e, f))
            z = e["z0"] * (z + 1j * e["z0"] * t) / (e["z0"] + 1j * z * t)
        elif e["s"]:
            z = z + _imp(e, f, Q)
        else:
            y = _imp(e, f, Q)
            z = z * y / (z + y)
        w.append(z)
    return w


def obciazenia(el, z, f, Q, P):
    """Napiecie i prad skuteczny kazdego elementu przy mocy P [W] na wejsciu oraz sprawnosc ukladu.
    Dla linii: napiecie i prad na jej koncu od strony nadajnika. Zwraca ([(U, I)], sprawnosc)."""
    zz = przenies(el, z, f, Q)[::-1]            # od wejscia do anteny
    i = complex(math.sqrt(P / zz[0].real))
    out = []
    for k, e in enumerate(el):
        u = i * zz[k]
        if e["t"] == "TL":
            out.append((abs(u), abs(i)))
            b = _elektr(e, f)
            i = i * math.cos(b) - 1j * u / e["z0"] * math.sin(b)
        elif e["s"]:
            out.append((abs(i * _imp(e, f, Q)), abs(i)))
        else:
            ie = u / _imp(e, f, Q)
            out.append((abs(u), abs(ie)))
            i = i - ie
    return out, abs(i) ** 2 * complex(z).real / P


def _el(x, f, s):
    """Element o reaktancji x [om] (s = w szereg) albo susceptancji x [S] (rownolegle)."""
    w = 2e6 * math.pi * f
    if s:
        return dict(t="L", w=x / w, s=True) if x > 0 else dict(t="C", w=-1 / (w * x), s=True)
    return dict(t="C", w=x / w, s=False) if x > 0 else dict(t="L", w=-1 / (w * x), s=False)


def uklady_L(z, f, z0):
    """Wszystkie uklady L (bez strat), ktore daja dokladnie z0: 2 albo 4 rozwiazania."""
    z, out = complex(z), []
    if z.real <= 0:
        return out
    if z.real < z0 * (1 - 1e-9):                # od anteny: szereg, potem rownolegle
        for zn in (1, -1):
            xt = zn * math.sqrt(z.real * (z0 - z.real))
            out.append((-(1 / complex(z.real, xt)).imag, xt - z.imag, "S"))
    y = 1 / z
    if y.real < 1 / z0 * (1 - 1e-9):            # od anteny: rownolegle, potem szereg
        for zn in (1, -1):
            bt = zn * math.sqrt(y.real * (1 / z0 - y.real))
            out.append((bt - y.imag, -(1 / complex(y.real, bt)).imag, "R"))
    w = []
    for b, x, t in out:
        el = ([_el(b, f, False)] if abs(b) * z0 > 1e-3 else []) if t == "S" else []
        el += [_el(x, f, True)] if abs(x) / z0 > 1e-3 else []
        el += ([_el(b, f, False)] if abs(b) * z0 > 1e-3 else []) if t == "R" else []
        w.append(el)
    return w


def warianty(z, f, z0, Q=200.0, vf=0.66):
    """[(nazwa, uklad)]: bez dopasowania, element w szereg, uklady L, odcinki linii."""
    z = complex(z)
    out = [("bez dopasowania", [])]
    if z.real <= 0:
        return out
    if abs(z.imag) > 0.5:
        e = _el(-z.imag, f, True)
        out.append((("cewka" if e["t"] == "L" else "kondensator") + " w szereg", [e]))
    for el in uklady_L(z, f, z0):
        if len(el) == 2:
            # „przy antenie” = element blizej anteny
            out.append((f"układ L: {el[1]['t']} {'w szereg' if el[1]['s'] else 'równolegle'} przy antenie, {el[0]['t']} {'w szereg' if el[0]['s'] else 'równolegle'}", el))
    lam = C_MHZ / f * vf
    bez = _swr(z, z0)
    prosty = min((_swr(przenies([dict(t="TL", z0=zt, dl=lam / 4, vf=vf)], z, f)[-1], z0), k) for k, (zt, _) in enumerate(LINIE))
    if prosty[0] < bez - 0.02:
        zt, n = LINIE[prosty[1]]
        out.append((f"odcinek λ/4 z kabla {n}", [dict(t="TL", z0=zt, dl=lam / 4, vf=vf, n=n)]))
    # odcinek zwyklego kabla z0 przy antenie obraca impedancje do wartosci rzeczywistej, potem λ/4
    naj = None
    for zt, n in LINIE:
        for k in range(1, 500):
            d = lam / 2 * k / 500
            s = _swr(przenies([dict(t="TL", z0=zt, dl=lam / 4, vf=vf), dict(t="TL", z0=z0, dl=d, vf=vf)], z, f)[-1], z0)
            if naj is None or s < naj[0] - 1e-4:
                naj = s, zt, n, d
    if naj[0] < min(prosty[0], bez) - 0.05:
        _, zt, n, d = naj
        out.append((f"odcinek kabla {z0:g} Ω przy antenie, potem λ/4 z kabla {n}".replace(".", ","),
                    [dict(t="TL", z0=zt, dl=lam / 4, vf=vf, n=n), dict(t="TL", z0=z0, dl=d, vf=vf, n=f"{z0:g} Ω".replace(".", ","))]))
    return out


# ------------------------------------------------------------------ cewka powietrzna
def _KE(k):
    """Zupelne calki eliptyczne K i E dla modulu k (srednia arytmetyczno-geometryczna)."""
    a, b, c, s, p = 1.0, math.sqrt(1 - k * k), k, k * k / 2, 0.5
    while abs(c) > 1e-15:
        a, b, c = (a + b) / 2, math.sqrt(a * b), (a - b) / 2
        p *= 2
        s += p * c * c
    K = math.pi / (2 * a)
    return K, K * (1 - s)


def indukcyjnosc(N, D, p, d):
    """Indukcyjnosc [H] jednowarstwowej cewki powietrznej: N zwojow, srednica srodka drutu D, skok p, drut d [m].
    Wzor Lorenza (walec z pradem, dokladny) z poprawkami Rosy na okragly drut. 1,5 (a nie 1,25) w pierwszej poprawce,
    bo prad wielkiej czestotliwosci plynie po powierzchni drutu, a nie w calym przekroju."""
    mu, dl = 4e-7 * math.pi, N * p
    k = D / math.hypot(D, dl)
    kp = dl / math.hypot(D, dl)
    K, E = _KE(k)
    nag = 4 / (3 * math.pi * kp) * (kp * kp / (k * k) * (K - E) + E - k)
    Ls = mu * N * N * math.pi * D * D / 4 / dl * nag
    ks = 1.5 - math.log(2 * p / d)
    km = math.log(2 * math.pi) - 1.5 - math.log(N) / (6 * N) - 0.33084236 / N - 1 / (120 * N ** 3) + 1 / (504 * N ** 5)
    return Ls - mu * D / 2 * N * (ks + (km if N >= 1 else 0.0))


def nawoj(L, karkas, drut, odstep):
    """Liczba zwojow cewki L [H] na karkasie [m], drutem o srednicy drut, z odstepem miedzy zwojami.
    Zwraca dict(N, dl uzwojenia, drut = dlugosc drutu) albo None, gdy wychodzi mniej niz 1 zwoj lub wiecej niz 500."""
    D, p = karkas + drut, drut + odstep
    a, b = 1.0, 500.0
    if not indukcyjnosc(a, D, p, drut) <= L <= indukcyjnosc(b, D, p, drut):
        return None
    for _ in range(60):
        c = (a + b) / 2
        a, b = (c, b) if indukcyjnosc(c, D, p, drut) < L else (a, c)
    return dict(N=a, dl=a * p + drut, drut=a * math.hypot(math.pi * D, p))


def liczba_pl(x, n=3):
    return f"{x:.{n}g}".replace(".", ",") if abs(x) < 1000 else f"{x:.0f}"


def opis_el(e):
    if e["t"] == "TL":
        return f"kabel {e.get('n', '')}: {e['dl']:.3f} m".replace(".", ",")
    return ("cewka " + liczba_pl(e["w"] * 1e6) + " µH" if e["t"] == "L" else "kondensator " + liczba_pl(e["w"] * 1e12) + " pF") + (" w szereg" if e["s"] else " równolegle")
