# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Kabel zasilajacy: impedancja i SWR przy nadajniku, straty, przeliczenie pomiaru na zaciski anteny.

Tlumienie wedlug kart katalogowych producentow [dB/100 m], miedzy punktami i poza nimi dopasowane wzorem
k1*sqrt(f) + k2*f (straty w przewodach i w dielektryku). Kable z SimNEC licza sie pelnym modelem K0, K1, K2 (_rlgc). Kabel stary, wilgotny albo tani tlumi wiecej.
"""
import cmath
import math

from kable_simnec import KABLE as _SIMNEC

C_MHZ = 299.792458
WLASNY = "własny"
WLASNY_K = "własny (K0, K1, K2)"
# nazwa: (Z0 [om], wspolczynnik skrocenia, {MHz: dB/100 m}, zrodlo)
KABLE = {
    "RG-58 C/U": (50.0, 0.66, {10: 4.59, 50: 10.83, 100: 16.08}, "Belden 8262"),
    "RG-213/U": (50.0, 0.66, {10: 1.80, 50: 4.27, 100: 6.23}, "Belden 8267"),
    "H-155": (50.0, 0.80, {10: 3.0, 50: 6.9, 100: 9.1}, "Belden H155A01"),
    "Aircell 7": (50.0, 0.83, {10: 2.2, 100: 6.28}, "SSB-Electronic"),
    "Ecoflex 10": (50.0, 0.85, {10: 1.14, 100: 3.80}, "SSB-Electronic"),
    "LMR-400": (50.0, 0.85, (0.122290 / .3048, 0.000260 / .3048), "Times Microwave"),
}

# K0, K1, K2 wyznaczone z kart producenta: K0 z oporu przewodow, K1 i K2 z tabeli tlumienia. Pole koncowe: karta [MHz: dB/100 m], do testu
Z_KARTY = {
    # Belden H1000C0/C1/CH/LW: 3,5 + 12 om/km; K1 z wymiarow (2,62 / 7,1 mm, miedz) = 0,115
    "Belden H1000 (H1000C0, C1, CH, LW)": (50.0, 0.83, (0.041, 0.113, 0.000691), 0, 5,
        {5: .8, 50: 2.8, 100: 4, 200: 5.7, 400: 8.4, 600: 10.5, 800: 12.3, 1000: 14, 1350: 16.7, 1750: 19.5, 2150: 22.1, 2400: 23.6, 5000: 37.4, 10000: 59.3}),
    # Belden H1000C3: 3,5 + 4,5 om/km; w karcie z 2026-02-20 wiersz "500 MHz 2.8" to oczywista pomylka zamiast 50 MHz
    "Belden H1000B (H1000C3, oplot 85 %)": (50.0, 0.83, (0.0212, 0.1187, 0.000372), 0, 4,
        {5: .9, 50: 2.8, 100: 4, 200: 5.7, 400: 8.2, 600: 10.2, 800: 11.9, 1000: 13.4, 2000: 19.7, 2500: 22.8, 2750: 23.8, 3000: 25.2, 4000: 29.7}),
}
BAZA = {n: (z, v, (a, b, c), mn) for n, z, v, a, b, c, mn in _SIMNEC}      # K0, K1, K2 jak w SimNEC
# poprawka: SimNEC ma 0,66, karta producenta 87 %
POPRAWKI = {"M&P (HyperFlex 10)": (50.0, 0.87, *BAZA["M&P (HyperFlex 10)"][2:])}
BAZA.update(POPRAWKI)
BAZA = {**{n: x[:4] for n, x in Z_KARTY.items()}, **BAZA}
# sprawdzone z karta producenta: nazwa -> najwiekszy blad tlumienia [%] od 3,5 MHz w gore
SPRAWDZONE = {"M&P (Airborne 5)": 7, "M&P (Airborne 10)": 7, "M&P (HyperFlex 10)": 6, "M&P (UltraFlex 7)": 3, "M&P (UltraFlex 10)": 5,
              "Times (LMR-195)": 1, "Times (LMR-300)": 1, "Times (LMR-400)": 1, "Times (LMR-500)": 3,
              "Belden 8262 (RG-58C/U) KN5L": 4, "Belden 8262 (RG-58C/U) AC6LA": 4, "Belden 8267 (RG-213/U) KN5L": 2,
              "Belden 8267 (RG-213/U) AC6LA": 3, "Belden 8267Rev (RG-213/U)": 2}
WATPLIWE = {"CommScope 830BM (75ohm) aprox": "K1 = 0,75 daje ok. 12,5 dB/100 m przy 27 MHz, kilka razy więcej niż podobne kable. To prawdopodobnie pomyłka w bazie SimNEC. Nie używaj bez karty producenta.",
            "Wireman (RG-213) (CQ113)": "K0 = 1,1 jest ok. 40 razy większe niż w innym RG-213. Poniżej 30 MHz strata jest zawyżona."}


def ocena(nazwa, f):
    """(zdanie o wiarygodnosci danych kabla przy f [MHz], czy to ostrzezenie)."""
    if nazwa not in BAZA:
        return "", False
    z, v, K, mn = BAZA[nazwa]
    if nazwa in WATPLIWE:
        return "Dane wątpliwe: " + WATPLIWE[nazwa], True
    if f < mn:
        return f"Dane są ważne od {mn} MHz. Przy niższej częstotliwości strata jest niepewna.", True
    k = zrob(nazwa, 1)
    a = tlumienie(k, f)
    if a and tlumienie(dict(k, K=(0.0, *K[1:])), f) < .85 * a:
        return "Duża część straty pochodzi od K0, czyli z dopasowania do pomiarów na niskich częstotliwościach. Wynik jest mniej pewny.", True
    if nazwa in Z_KARTY:
        return f"K0, K1 i K2 wyznaczono w AntenyNEC z karty producenta: różnica tłumienia do {Z_KARTY[nazwa][4]} %. Karta dopuszcza tłumienie o 10 % większe.", False
    w = "Skrócenie poprawiono z 0,66 na 0,87 według karty producenta. " if nazwa in POPRAWKI else ""
    if nazwa in SPRAWDZONE:
        return w + f"Sprawdzono z kartą producenta: różnica tłumienia do {SPRAWDZONE[nazwa]} %" + (" od 3,5 MHz w górę." if f < 3.5 else "."), False
    return "Danych nie sprawdzono z kartą producenta.", False


def wspolczynniki(p):
    """(k1, k2) z punktow {MHz: dB/100 m}: najmniejszy blad wzgledny, bez wartosci ujemnych."""
    if isinstance(p, tuple):
        return p
    if len(p) == 1:
        (f, a), = p.items()
        return a / math.sqrt(f), 0.0
    s = [(math.sqrt(f) / a, f / a) for f, a in p.items()]
    A, B, C = sum(x * x for x, _ in s), sum(x * y for x, y in s), sum(y * y for _, y in s)
    D, E = sum(x for x, _ in s), sum(y for _, y in s)
    w = A * C - B * B
    k1, k2 = (D * C - B * E) / w, (A * E - B * D) / w
    if k2 < 0:
        k1, k2 = D / A, 0.0
    if k1 < 0:
        k1, k2 = 0.0, E / C
    return k1, k2


def tlumienie(k, f):
    """dB/100 m przy f [MHz]."""
    if "K" in k:
        return _rlgc(k, f)[1].real * 100 * 20 / math.log(10)
    return k["k"][0] * math.sqrt(f) + k["k"][1] * f


def _rlgc(k, f):
    """(impedancja falowa, gamma [1/m]) z K0, K1, K2 [dB/100 stop, MHz], jak w SimNEC i TLDetails:
    K0 = opor dla pradu stalego, K1 = naskorkowosc (rosnie jak sqrt(f)) razem z indukcyjnoscia wewnetrzna, K2 = dielektryk (rosnie jak f)."""
    z0, q = k["z0"], 2 / (100 * 0.3048) * math.log(10) / 20
    r, h, g = k["K"][0] * q * z0, k["K"][1] * q * z0 * math.sqrt(f), k["K"][2] * q / z0 * f
    b = 2 * math.pi * f / (C_MHZ * k["vf"])
    z, y = cmath.sqrt(r * r + (h + 1j * h) ** 2) + 1j * b * z0, g + 1j * b / z0
    return cmath.sqrt(z / y), cmath.sqrt(z * y)


def zrob(nazwa, dl, z0=None, vf=None, tl=None, ftl=None, K=None):
    """Opis kabla. Dla typu WLASNY: z0, vf, tlumienie tl [dB/100 m] podane przy ftl [MHz]."""
    if nazwa in BAZA:
        z0, vf, K, _ = BAZA[nazwa]
    if nazwa in BAZA or nazwa == WLASNY_K:
        return dict(nazwa=nazwa, dl=dl, z0=z0, vf=vf, K=tuple(K))
    if nazwa == WLASNY:
        return dict(nazwa=nazwa, dl=dl, z0=z0, vf=vf, k=wspolczynniki({ftl: tl}))
    a, b, p, _ = KABLE[nazwa]
    return dict(nazwa=nazwa, dl=dl, z0=a, vf=b, k=wspolczynniki(p))


def _linia(k, f):
    """(zc, gamma * dlugosc) linii ze stratami; ten sam wzor co y_linia w czytnikach."""
    if "K" in k:
        zc, g = _rlgc(k, f)
        return zc, g * k["dl"]
    beta = 2 * math.pi * f / (C_MHZ * k["vf"])
    al = tlumienie(k, f) / 100 / (20 / math.log(10))
    return k["z0"] * complex(1.0, -al / beta), complex(al, beta) * k["dl"]


def przy_nadajniku(z, f, k):
    """Impedancja anteny z przeliczona na drugi koniec kabla."""
    zc, g = _linia(k, f)
    c, s = cmath.cosh(g), cmath.sinh(g)
    return zc * (z * c + zc * s) / (zc * c + z * s)


def przy_antenie(z, f, k):
    """Odwrotnie: impedancja zmierzona przy nadajniku przeliczona na zaciski anteny."""
    zc, g = _linia(k, f)
    c, s = cmath.cosh(g), cmath.sinh(g)
    return zc * (z * c - zc * s) / (zc * c - z * s)


def straty(z, f, k):
    """(strata kabla dopasowanego, strata calkowita przy impedancji anteny z) w dB. Dodatkowa strata = roznica."""
    zc, g = _linia(k, f)
    dop = tlumienie(k, f) * k["dl"] / 100
    if not z.real > 0:
        return dop, None
    i = cmath.cosh(g) + z / zc * cmath.sinh(g)          # prad na wejsciu / prad w antenie
    return dop, 10 * math.log10(przy_nadajniku(z, f, k).real * abs(i) ** 2 / z.real)


def opis(k):
    x = lambda v: f"{v:g}".replace(".", ",")
    return (f"{k['nazwa']}" if k["nazwa"] not in (WLASNY, WLASNY_K) else f"kabel {x(k['z0'])} Ω") + f", {x(k['dl'])} m"
