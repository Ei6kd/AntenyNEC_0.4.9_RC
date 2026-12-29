# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Karta budowy anteny w PDF (A4): wymiary, materialy, dopasowanie, wyniki i wykresy. Dane przygotowuje okno programu."""
import textwrap

import matplotlib
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

TEKST, SZARY, SIATKA, UWAGA = "#1a1a1a", "#5c5b57", "#dddcd6", "#9a3b00"
LEWY, PRAWY = 0.09, 0.93


class _Strony:
    """Tekst i tabele ukladane od gory; nowa strona, gdy brak miejsca."""
    def __init__(self, pdf, stopka):
        self.pdf, self.stopka, self.nr, self.f = pdf, stopka, 0, None
        self.nowa()

    def nowa(self):
        self.zapisz()
        self.f, self.y, self.nr = Figure(figsize=(8.27, 11.69), facecolor="white"), .95, self.nr + 1
        self.f.text(LEWY, .03, self.stopka, fontsize=7, color=SZARY)
        self.f.text(PRAWY, .03, f"strona {self.nr}", fontsize=7, color=SZARY, ha="right")

    def zapisz(self):
        if self.f is not None:
            self.pdf.savefig(self.f)
            self.f = None

    def miejsce(self, h):
        if self.y - h < .06:
            self.nowa()

    def tekst(self, t, r=9, kolor=TEKST, gruby=False, wciecie=0.0, zn=None):
        for w in textwrap.wrap(t, zn or int(103 * 9 / r * (.88 if gruby else 1) * (1 - wciecie))) or [""]:
            h = r * 1.5 / 72 / 11.69
            self.miejsce(h)
            self.y -= h
            self.f.text(LEWY + wciecie, self.y, w, fontsize=r, color=kolor, weight="bold" if gruby else "normal")

    def tytul(self, t, zapas=.08):
        self.miejsce(zapas)
        self.y -= .014
        self.tekst(t, 11.5, gruby=True)
        self.y -= .004

    def tabela(self, kol, wiersze, x):
        """x = polozenia kolumn (ulamek szerokosci pola tekstu)."""
        szer = PRAWY - LEWY
        for k, w in enumerate([kol, *wiersze]):
            kom = [textwrap.wrap(str(t), max(6, int(((x + [1.0])[i + 1] - x[i]) * 103))) or [""] for i, t in enumerate(w)]
            h = max(map(len, kom)) * .0155 + .003
            if self.y - h < .06:
                self.nowa()
            for i, c in enumerate(kom):
                for j, t in enumerate(c):
                    self.f.text(LEWY + x[i] * szer, self.y - .0145 - j * .0155, t, fontsize=8.5, color=SZARY if k == 0 else TEKST)
            self.y -= h
            self.f.add_artist(matplotlib.lines.Line2D([LEWY, PRAWY], [self.y - .001] * 2, color=SIATKA, lw=.8 if k else 1.4))
        self.y -= .006

    def osie(self, h, x0=0.0, x1=1.0, **kw):
        """Osie o wysokosci h (ulamek strony) na biezacym miejscu; nie przesuwa kursora."""
        szer = PRAWY - LEWY
        return self.f.add_axes((LEWY + x0 * szer, self.y - h, (x1 - x0) * szer, h), **kw)


def _os(a):
    a.grid(color=SIATKA, lw=.6)
    a.tick_params(labelsize=7, colors=SZARY)
    for s in a.spines.values():
        s.set_color(SIATKA)
    for o in (a.xaxis, a.yaxis):
        o.set_major_formatter(lambda v, _: f"{round(v, 6) + 0.0:g}".replace("-", "−").replace(".", ","))


def _szkic(s, d):
    """Widok z boku i z gory w skali, z literami elementow."""
    D = [(np.array(a), np.array(b)) for a, b, _ in d["druty"]]
    P = np.array([p for q in D for p in q])
    roz = np.ptp(P, axis=0)
    u = 0 if roz[0] >= roz[1] else 1
    s.miejsce(.33)
    s.y -= .012
    for k, (i, j, t) in enumerate(((u, 2, f"Widok z boku ({'XY'[u]}–Z)"), (0, 1, "Widok z góry (X–Y)"))):
        a = s.osie(.25, .06 + .52 * k, .46 + .52 * k)
        for p, q in D:
            a.plot([p[i], q[i]], [p[j], q[j]], color=TEKST, lw=1.3, solid_capstyle="round")
        for z in d["zrodla"]:
            a.plot(z[i], z[j], "o", ms=5, color="#d03b3b")
        for lit, nr in d["litery"]:
            p, q = D[nr]
            m = p + (q - p) * .6
            a.annotate(lit, (m[i], m[j]), fontsize=8, weight="bold", color="#1f5fae", xytext=(3, 3), textcoords="offset points")
        c, r = (P.max(0) + P.min(0)) / 2, max(roz.max() / 2 * 1.08, .01)
        a.set(xlim=(c[i] - r, c[i] + r), ylim=(c[j] - r, c[j] + r), aspect="equal")
        a.set_title(t + " [m]", fontsize=8, color=SZARY)
        _os(a)
    s.y -= .275
    s.tekst("Czerwony punkt = zasilanie. Litery odpowiadają tabeli elementów. Rysunek jest w skali.", 7.5, SZARY)


def zapisz(plik, d):
    """d: tytul, data, stopka, wynik [(nazwa, wartosc)], ostrzezenia [..], elementy [(lit., opis, sztuk, dlugosc, srednica)], litery [(lit, drut)],
    druty [(p1, p2, r)], wspolrzedne [wiersze], zrodla [(x, y, z)], materialy [..], obciazenia [..], dopasowanie [(tekst, gruby)] , zmiany [..],
    warunki, przekroje ((azymut, zysk), (kat, zysk), opis poziomu, opis pionu, jednostka), swr None albo (f, Z, z0, Z po dopasowaniu albo None), budowa [..]"""
    with matplotlib.rc_context({"font.family": "DejaVu Sans", "pdf.fonttype": 42, "axes.unicode_minus": True}):
        with PdfPages(plik, metadata={"Title": "Karta budowy: " + d["tytul"], "Creator": "AntenyNEC", "Author": ""}) as pdf:
            s = _Strony(pdf, d["stopka"])
            s.tekst("Karta budowy anteny", 9, SZARY)
            s.tekst(d["tytul"], 15, gruby=True)
            s.tekst(d["warunki"], 8.5, SZARY)
            if d["ostrzezenia"]:
                s.tytul("Najpierw przeczytaj")
                for t in d["ostrzezenia"]:
                    s.tekst("• " + t, 8.5, UWAGA)
            s.tytul("Najważniejsze wyniki")
            s.tabela(["Wielkość", "Wartość"], d["wynik"], [0, .42])
            s.tytul("Szkic", .36)
            _szkic(s, d)
            s.tytul("Elementy")
            s.tabela(["", "Element", "Sztuk", "Długość jednej sztuki", "Średnica"], d["elementy"], [0, .05, .52, .62, .84])
            s.tekst("Długości są liczone między osiami połączeń w modelu. Dodaj naddatek na mocowanie i dostrojenie, a izolowany drut skróć przy strojeniu.", 8, SZARY)
            for t in d["zmiany"]:
                s.tekst("Zmieniono względem pliku: " + t, 8, SZARY)
            s.tytul("Materiały")
            for t in d["materialy"] + d["obciazenia"]:
                s.tekst("• " + t)
            s.tytul("Dopasowanie do kabla")
            for t, g in d["dopasowanie"]:
                s.tekst(t, gruby=g)
            s.tytul("Budowa i strojenie")
            for t in d["budowa"]:
                s.tekst("• " + t)
            s.tytul("Charakterystyki", .43)
            (ph, g), (kt, gp), op1, op2, jedn = d["przekroje"]
            gora = float(np.ceil(max(np.max(g), np.max(gp)) / 5 + 1e-9) * 5)
            dol = gora - 40
            s.y -= .035
            for k, (x, y, t) in enumerate(((ph, g, op1), (kt, gp, op2))):
                a = s.osie(.3, .05 + .53 * k, .43 + .53 * k, projection="polar")
                a.plot(np.radians(x), np.maximum(y, dol), color="#2a78d6", lw=1.5)
                a.set(rlim=(dol, gora), rticks=np.arange(dol + 10, gora + 1, 10))
                a.set_rlabel_position(112)
                a.tick_params(labelsize=7, colors=SZARY)
                a.grid(color=SIATKA, lw=.6)
                a.spines["polar"].set_color(SIATKA)
                a.set_title(t, fontsize=8, color=TEKST, pad=14)
            s.y -= .325
            s.tekst(f"Skala: zysk w {jedn}, środek wykresu = {dol:g} {jedn}.".replace("-", "−"), 7.5, SZARY)
            if d["swr"]:
                f, z, z0, z2 = d["swr"]
                s.tytul("SWR i impedancja", .45)
                s.y -= .005
                a = s.osie(.17, .07, 1)
                sw = lambda q: np.minimum(np.where(q.real > 0, (abs(q + z0) + abs(q - z0)) / np.maximum(abs(q + z0) - abs(q - z0), 1e-9), 1e4), 1e4)
                a.plot(f, sw(z), color="#2a78d6", lw=1.5, label="antena bez dopasowania")
                naj = sw(z).max()
                if z2 is not None:
                    a.plot(f, sw(z2), color="#1baf7a", lw=1.5, label="z wybranym dopasowaniem")
                    naj = max(naj, sw(z2).max())
                a.set_ylim(1, min(max(3, naj * 1.05), 10))
                a.set_ylabel(f"SWR względem {z0:g} Ω", fontsize=8, color=SZARY)
                a.legend(fontsize=7, frameon=False)
                _os(a)
                s.y -= .2
                a = s.osie(.14, .07, 1)
                a.plot(f, z.real, color="#2a78d6", lw=1.5, label="R (antena)")
                a.plot(f, z.imag, color="#2a78d6", lw=1.3, ls="--", label="X (antena)")
                a.axhline(0, color=SZARY, lw=.6)
                a.set_ylabel("R, X [Ω]", fontsize=8, color=SZARY)
                a.set_xlabel("Częstotliwość [MHz]", fontsize=8, color=SZARY)
                a.legend(fontsize=7, frameon=False)
                _os(a)
                s.y -= .18
                if naj > 10:
                    s.tekst("Wykres SWR jest ucięty na 10.", 7.5, SZARY)
            if d["wspolrzedne"]:
                s.tytul("Współrzędne przewodów [m]", .12)
                s.tabela(["Nr", "x1", "y1", "z1", "x2", "y2", "z2", "Średnica [mm]"], d["wspolrzedne"], [0, .07, .19, .31, .43, .55, .67, .79])
            s.zapisz()
