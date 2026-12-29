# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Okna: kreator anten, dopasowanie, szukanie rezonansow, karta budowy PDF. Klasa dolaczana do glownego okna."""
import datetime
import math
import os
import re
import tkinter as tk
from concurrent.futures.process import BrokenProcessPool
from tkinter import filedialog, ttk

import matplotlib.ticker
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

import czytniki
import dopasowanie
import karta_pdf
import kreator
import silnik
import waznosc
import wymiary
from wspolne import SIATKA, SZARY, TEKST, TLO, kat, liczba, om, opis_os, pl, przec

CZERW = "#b3261e"
# zakresy pasm do podpisu rezonansow [MHz] (Region 1 IARU, CB: 40 kanalow CEPT)
ZAKRESY = [("160 m", 1.81, 2.0), ("80 m", 3.5, 3.8), ("60 m", 5.3515, 5.3665), ("40 m", 7.0, 7.2), ("30 m", 10.1, 10.15), ("20 m", 14.0, 14.35), ("17 m", 18.068, 18.168),
           ("15 m", 21.0, 21.45), ("12 m", 24.89, 24.99), ("11 m (CB)", 26.96, 27.41), ("10 m", 28.0, 29.7), ("6 m", 50.0, 52.0), ("4 m", 70.0, 70.5), ("2 m", 144.0, 146.0), ("70 cm", 430.0, 440.0)]


def rodzina_z_wynikiem(anteny):
    return [b for a in anteny for b in (a, a.drugi) if b and b.wynik]


def pasmo(f):
    return next((n for n, a, b in ZAKRESY if a <= f <= b), "")


def szerokosc(f, s, f0, prog=2.0):
    """Zakres wokol f0, w ktorym SWR <= prog: (od, do, czy_ucieta_z_lewej, z_prawej) albo None."""
    f, s = np.asarray(f), np.asarray(s)
    if not len(f) or not f[0] <= f0 <= f[-1] or np.interp(f0, f, s) > prog:
        return None
    k = int(np.searchsorted(f, f0))
    i, j = max(k - 1, 0), min(k, len(f) - 1)
    a, b, ua, ub = f[0], f[-1], True, True
    for n in range(i, -1, -1):
        if s[n] > prog:
            x = n + 1
            a, ua = f[n] + (f[x] - f[n]) * (s[n] - prog) / max(s[n] - s[x], 1e-12), False
            break
    for n in range(j, len(f)):
        if s[n] > prog:
            x = n - 1
            b, ub = f[x] + (f[n] - f[x]) * (prog - s[x]) / max(s[n] - s[x], 1e-12), False
            break
    return float(min(a, f0)), float(max(b, f0)), ua, ub


def odczyt_pasma(f, z, z0, prog, zakres=None):
    """Najmniejszy SWR krzywej i pasmo wokol niego: dict(i, f, z, s, pasmo = szerokosc() albo None, inne = ile jeszcze pasm).
    Minimum to policzony punkt, bez interpolacji. zakres = (od, do), w ktorym szukac (pomiar bywa duzo szerszy)."""
    f, z = np.asarray(f, float), np.asarray(z, complex)
    s = np.where(z.real > 0, silnik.swr(z, z0), 9999.0)
    w = np.ones(len(f), bool) if zakres is None else (f >= zakres[0]) & (f <= zakres[1])
    if not w.any():
        return None
    i = int(np.where(w, s, np.inf).argmin())
    d = (s <= prog) & w
    return dict(i=i, f=float(f[i]), z=complex(z[i]), s=float(s[i]), pasmo=szerokosc(f, s, f[i], prog),
                inne=max(0, int(d[0]) + int((d[1:] & ~d[:-1]).sum()) - 1))


def opis_pasma(b, puste="brak"):
    """(zakres, szerokosc) jako teksty. Znak < lub > przy brzegu = krzywa konczy sie wczesniej niz pasmo."""
    if b is None:
        return puste, "–"
    s, ucz = b[1] - b[0], b[2] or b[3]
    return (("< " if b[2] else "") + pl(b[0], 3) + "–" + pl(b[1], 3) + (" >" if b[3] else ""),
            ("ponad " if ucz else "") + (f"{pl(s * 1000, 0)} kHz" if s < 10 else f"{pl(s, 2)} MHz") + f" ({pl(200 * s / (b[0] + b[1]), 1)} %)")


class Dopasowana:
    """Antena razem z ukladem dopasowania: druga krzywa na kartach SWR i Wykres Smitha. Elementy maja stale wartosci, wiec
    po zmianie anteny krzywa pokazuje, co zrobi ten sam, juz zbudowany uklad. Reszte danych bierze od anteny."""
    KOL = ["#0b6e4f", "#b0179b", "#5b6b00", "#004c99", "#a33c00", "#5a2ca0", "#00707a", "#7a1f3d"]
    ls, wynik, drugi = "-", None, None          # wynik i zakres niepewnosci dotycza zaciskow anteny

    def __init__(self, antena, uklad, Q, kolor):
        self.antena, self.uklad, self.Q, self.kolor = antena, uklad, Q, kolor
        self._dk, self._kr = None, None

    def __getattr__(self, k):
        if k == "antena":
            raise AttributeError(k)
        return getattr(self.antena, k)

    @property
    def opis(self):
        return " + ".join(dopasowanie.opis_el(e) for e in self.uklad) + (f" (Q {przec(self.Q)})" if any(e["t"] == "L" for e in self.uklad) else "")

    @property
    def nazwa(self):
        return "[dop.] " + self.antena.nazwa

    @property
    def swr(self):
        s = self.antena.swr
        if not s:
            return None
        if self._dk is None or self._dk[0] is not s:
            self._dk = s, (s[0], np.array([dopasowanie.przenies(self.uklad, complex(z), float(f), self.Q)[-1] for f, z in zip(*s)]))
        return self._dk[1]


class Narzedzia:
    KR_WYS = ("Wysokość zasilania jest za mała: przy ziemi wybranej w głównym oknie druty leżałyby na gruncie lub pod nim. Wpisz tu większą wysokość albo ustaw potem „Wysokość”: "
              "„punkt zasilania na [m]” i prawdziwą liczbę metrów.")
    TLO_ZAJETE = "Trwają obliczenia w oknie „Nowa antena” albo „Szukanie rezonansów”. Poczekaj na koniec lub naciśnij tam „Przerwij”."

    def _narz_start(self):
        self._tlo = None                # obliczenie zlecone przez okno narzedzia: dict(fu, po, postep)
        self.okno_kr = self.okno_dop = self.okno_rez = None
        self.v_kr = {k: tk.StringVar() for k in ("typ", "pasmo", "f", "mat", "ziemia", "h", "pol", *kreator.POLA)}
        self.v_kr_str, self.v_kr_cew = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        self.v_kr["typ"].set(kreator.TYPY[0][0])
        self.v_kr["pasmo"].set(kreator.PASMA[0][0])
        self.v_kr["f"].set("27,2")
        self.v_kr["mat"].set(kreator.MATERIALY[0][0])
        self.v_kr["ziemia"].set(kreator.ZIEMIE_K[0][0])
        self.v_kr["pol"].set(kreator.POLARYZACJE[0][0])
        self.v_kr["h"].set("10")
        self._kr_wynik = None
        self._sek_start()
        self.v_da, self.v_dq, self.v_dk, self.v_dd, self.v_do, self.v_dv = (tk.StringVar(value=x) for x in ("", "200", "40", "2", "1", "0,66"))
        self._dop_kl = self._dop_wybor = None
        self.v_prog = tk.StringVar(value="2")               # granica SWR pasma, wspolna dla karty SWR i okna Dopasowanie
        self._pas = self._dop_os = self._dop_tlo = self._dop_ref = None
        self.v_ra, self.v_r1, self.v_r2 = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._rez = None

    @staticmethod
    def _jest(o):
        return bool(o and o.winfo_exists())

    def _okno(self, nazwa, tytul, dx, dy):
        o = tk.Toplevel(self)
        setattr(self, nazwa, o)
        o.title(tytul)
        o.transient(self)
        o.geometry(f"+{self.winfo_rootx() + dx}+{self.winfo_rooty() + dy}")
        o.bind("<Escape>", lambda e: o.destroy())
        return o

    # -------------------------------------------------- obliczenia w tle
    def _w_tle(self, zad, po, postep=None):
        """zad = [(rodzaj, plik, gestosc, par)]. po(wyniki, blad) dostaje liste wynikow albo tekst bledu."""
        if self.zadania or self._stroi or self._tlo:
            po(None, "Trwają inne obliczenia. Poczekaj na ich zakończenie.")
            return False
        if self._po_terminie():
            po(None, f"Ta wersja testowa działała do {waznosc.data()} i już nie liczy. Pobierz nową.")
            return False
        try:
            fu = [self._pula().submit(silnik.zadanie, *z) for z in zad]
        except BrokenProcessPool:
            self.pula = None
            fu = [self._pula().submit(silnik.zadanie, *z) for z in zad]
        t = self._tlo = dict(fu=fu, po=po, postep=postep)
        self.after(150, lambda: self._tlo_czekaj(t))
        return True

    def _tlo_czekaj(self, t):
        if self._tlo is not t:          # przerwane, okno powiadomila funkcja przerwij()
            return
        n = sum(x.done() for x in t["fu"])
        if t["postep"]:
            t["postep"](n, len(t["fu"]))
        if n < len(t["fu"]):
            return self.after(150, lambda: self._tlo_czekaj(t))
        self._tlo, w, blad = None, [], None
        for x in t["fu"]:
            try:
                stan, q = x.result()
            except BrokenProcessPool:
                stan, q, self.pula = "blad", "Silnik obliczeń zakończył się awaryjnie.", None
            except Exception as e:
                stan, q = "blad", str(e) or "Obliczenia przerwano."
            if stan != "ok":
                blad = blad or str(q)
            w.append(q)
        t["po"](None if blad else w, blad)

    def _lista_f(self):
        """Lista pola „Częstotliwość”: czestotliwosci zapisane w pliku zaznaczonej anteny."""
        a = self.wybrana()
        self.cb_f.config(values=[przec(round(x, 6)) for x in (a.m.czest or [a.m.f])][:400] if a else [])

    # ---------------------------------------------------- kreator anten
    def _kr_typ(self):
        return dict(kreator.TYPY)[self.v_kr["typ"].get()]

    def okno_kreatora(self):
        if self._jest(self.okno_kr):
            self.okno_kr.lift()
            return self.okno_kr.focus_set()
        o = self._okno("okno_kr", "Nowa antena (kreator)", 60, 40)
        o.resizable(False, False)
        g = self._kr_g = ttk.Frame(o, padding=(10, 10, 10, 0))
        g.pack(fill="x")
        v = self.v_kr

        def lista(w, k, t, key, wart, po):
            ttk.Label(g, text=t).grid(row=w, column=k, sticky="w", pady=2, padx=(0 if k == 0 else 14, 6))
            cb = ttk.Combobox(g, textvariable=v[key], values=wart, state="readonly", width=24)
            cb.grid(row=w, column=k + 1, sticky="w")
            cb.bind("<<ComboboxSelected>>", po)
            return cb
        lista(0, 0, "Typ anteny", "typ", [t for t, _ in kreator.TYPY], lambda e: self._kr_startowe())
        lista(0, 2, "Pasmo", "pasmo", [t for t, _ in kreator.PASMA], lambda e: (v["f"].set(przec(dict(kreator.PASMA)[v["pasmo"].get()])), self._kr_startowe()))
        ttk.Label(g, text="Częstotliwość [MHz]").grid(row=1, column=0, sticky="w", pady=2)
        e = ttk.Entry(g, textvariable=v["f"], width=10)
        e.grid(row=1, column=1, sticky="w")
        e.bind("<Return>", lambda e: self._kr_startowe())
        lista(1, 2, "Materiał", "mat", [t for t, _ in kreator.MATERIALY], lambda e: self._kr_zmiana())
        lista(2, 0, "Ziemia", "ziemia", [t for t, _ in kreator.ZIEMIE_K], lambda e: self._kr_pokaz())
        ttk.Label(g, text="Wysokość zasilania [m]").grid(row=2, column=2, sticky="w", padx=(14, 6))
        self.e_krh = ttk.Entry(g, textvariable=v["h"], width=10)
        self.e_krh.grid(row=2, column=3, sticky="w")
        self._kr_pola = {}
        for i, (k, (t, _, _)) in enumerate(kreator.POLA.items()):
            a, b = ttk.Label(g, text=t), ttk.Entry(g, textvariable=v[k], width=10)
            self._kr_pola[k] = a, b
        self._kr_lpol = ttk.Label(g, text="Polaryzacja")
        self._kr_cpol = ttk.Combobox(g, textvariable=v["pol"], values=[t for t, _ in kreator.POLARYZACJE], state="readonly", width=12)
        self._kr_cpol.bind("<<ComboboxSelected>>", lambda e: self._kr_zmiana())
        g = self._kr_gs = ttk.Frame(o, padding=(10, 4, 10, 0))
        g.pack(fill="x")
        self._kr_sekw = {}
        for i, (k, t) in enumerate(self.SEK):
            a = ttk.Label(g, text=f"Sekcje: {t}")
            b = ttk.Combobox(g, textvariable=self.v_sek[k]["n"], values=[str(x) for x in range(1, kreator.MAKS_SEKCJI + 1)], state="readonly", width=4)
            b.bind("<<ComboboxSelected>>", lambda e, k=k: self._sek_przelicz(k))
            a.grid(row=0, column=2 * i, sticky="w", padx=(0 if i == 0 else 14, 6))
            b.grid(row=0, column=2 * i + 1, sticky="w")
            self._kr_sekw[k] = a, b
        ttk.Button(g, text="Sekcje rur…", command=self.okno_sekcji).grid(row=0, column=4, padx=(14, 0))
        self.op_sek = ttk.Label(o, text="", foreground=SZARY, padding=(10, 2, 10, 0), wraplength=640)
        self.op_sek.pack(fill="x")
        g = ttk.Frame(o, padding=(10, 6, 10, 0))
        g.pack(fill="x")
        ttk.Checkbutton(g, text="Dostrój wymiary silnikiem (zalecane)", variable=self.v_kr_str).pack(anchor="w")
        self._kr_ccew = ttk.Checkbutton(g, text="Dodaj cewkę w podstawie (5/8 fali)", variable=self.v_kr_cew)
        self._kr_ccew.pack(anchor="w")
        self.txt_kr = tk.Text(o, height=17, width=86, wrap="word", font=("Segoe UI", 9), relief="flat", bg="#f3f2ee", padx=8, pady=6, state="disabled")
        self.txt_kr.pack(fill="both", padx=10, pady=8)
        g = ttk.Frame(o, padding=(10, 0, 10, 10))
        g.pack(fill="x")
        ttk.Button(g, text="Wymiary startowe", command=self._kr_startowe).pack(side="left")
        self.b_krp = ttk.Button(g, text="Policz", command=self.kr_policz)
        self.b_krp.pack(side="left", padx=6)
        self.b_krz = ttk.Button(g, text="Zapisz i dodaj do listy…", command=self.kr_zapisz, state="disabled")
        self.b_krz.pack(side="left")
        ttk.Button(g, text="Zamknij", command=o.destroy).pack(side="right")
        if not getattr(self, "_kr_slad", False):
            self._kr_slad = True
            for x in (*v.values(), self.v_kr_str, self.v_kr_cew):
                x.trace_add("write", lambda *a: self._kr_zmiana())
            for k, p in (("dl", "p"), ("rdl", "r"), ("fi", "p"), ("rfi", "r")):
                v[k].trace_add("write", lambda *a, k=k, p=p: self._sek_pole(k, p))
        if v["fi"].get():
            self._kr_pokaz()
        else:
            self._kr_startowe()

    def _kr_info(self, t, blad=False):
        if self._jest(self.okno_kr):
            self.txt_kr.config(state="normal", fg=CZERW if blad else TEKST)
            self.txt_kr.delete("1.0", "end")
            self.txt_kr.insert("end", t)
            self.txt_kr.config(state="disabled")

    def _kr_startowe(self):
        try:
            f = liczba(self.v_kr["f"].get(), "Częstotliwość", 1, 1000)
        except ValueError as e:
            return self._kr_info(str(e), True)
        for k, x in kreator.startowe(self._kr_typ(), f).items():
            self.v_kr[k].set(przec(x))
        for k in "pr":
            self._sek_przelicz(k)
        self._kr_pokaz()

    def _kr_pokaz(self):
        """Uklada pola potrzebne dla wybranego typu."""
        typ, uz = self._kr_typ(), kreator.UZYTE[self._kr_typ()]
        for a, b in (*self._kr_pola.values(), (self._kr_lpol, self._kr_cpol)):
            a.grid_remove()
            b.grid_remove()
        pary = [self._kr_pola[k] for k in uz] + ([(self._kr_lpol, self._kr_cpol)] if typ == "yagi" else [])
        for i, (a, b) in enumerate(pary):
            a.grid(row=3 + i // 2, column=i % 2 * 2, sticky="w", pady=2, padx=(14 if i % 2 else 0, 6))
            b.grid(row=3 + i // 2, column=i % 2 * 2 + 1, sticky="w")
        self._kr_ccew.config(state="normal" if typ == "gp58" else "disabled")
        for x in self._kr_sekw["r"]:
            x.grid() if "rdl" in uz else x.grid_remove()
        self._sek_rysuj()
        self._kr_zmiana()

    def _kr_dane(self):
        v, typ = self.v_kr, self._kr_typ()
        w = {k: liczba(v[k].get(), kreator.POLA[k][0]) for k in kreator.UZYTE[typ]}
        for k in ("n", "el"):
            if k in w and w[k] != int(w[k]):
                raise ValueError(f"{kreator.POLA[k][0]}: wpisz liczbę całkowitą.")
        z = dict(kreator.ZIEMIE_K)[v["ziemia"].get()]
        for k, _ in self.SEK:
            s = self._sek_dane(k) if k == "p" or "rdl" in w else None
            if s:
                w["s" + k] = s
        if typ == "yagi":
            w["pol"] = dict(kreator.POLARYZACJE)[v["pol"].get()]
        return dict(typ=typ, w=w, f=liczba(v["f"].get(), "Częstotliwość", 1, 1000), ziemia=z, h=liczba(v["h"].get(), "Wysokość zasilania", 0, 1000),
                    mat=dict(kreator.MATERIALY)[v["mat"].get()], stroj=self.v_kr_str.get(), cewka=typ == "gp58" and self.v_kr_cew.get())

    def _kr_zmiana(self):
        """Zapis jest mozliwy tylko dla policzonych, nie zmienionych pozniej danych."""
        if not self._jest(self.okno_kr):
            return
        try:
            ok = self._kr_wynik and self._kr_wynik[0] == self._kr_dane()
        except (ValueError, KeyError):
            ok = False
        self.b_krz.config(state="normal" if ok else "disabled")
        if not ok and not self._tlo:
            self._kr_info("Naciśnij „Policz”. Program " + ("dostroi wymiary silnikiem momwire i pokaże impedancję." if self.v_kr_str.get() else "policzy impedancję dla podanych wymiarów."))

    def kr_policz(self):
        if self._tlo:
            return self.przerwij()
        try:
            p = self._kr_dane()
            kreator.sprawdz(p["typ"], p["w"])
            p["z0"] = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except (ValueError, czytniki.BladPliku) as e:
            return self._kr_info(str(e), True)
        self._kr_wynik = None
        self.b_krz.config(state="disabled")
        if self._w_tle([("kreator", "", 0, p)], lambda w, b: self._kr_gotowe(p, w, b)):
            self.b_krp.config(text="Przerwij")
            self._kr_info("Liczę… Zwykle trwa to kilka sekund.")

    def _kr_gotowe(self, p, w, blad):
        if not self._jest(self.okno_kr):
            return
        self.b_krp.config(text="Policz")
        if blad:
            return self._kr_info(blad, True)
        r = w[0]
        try:
            if {k: v for k, v in p.items() if k != "z0"} != self._kr_dane():
                return self._kr_info("Dane zmieniono w trakcie liczenia. Naciśnij „Policz” jeszcze raz.", True)
        except ValueError as e:
            return self._kr_info(str(e), True)
        for k in kreator.UZYTE[p["typ"]]:
            if abs(r["w"][k] - p["w"][k]) > 1e-9:
                self.v_kr[k].set(przec(r["w"][k]))
        self._sek_reszta()
        self._kr_wynik = self._kr_dane(), r
        self.b_krz.config(state="normal")
        s = lambda z: f"{om(z)}, SWR {pl(float(silnik.swr(z, p['z0'])), 2)}"
        t = ["Wymiary: " + "; ".join(f"{a} {b}" for a, b in kreator.opis_wymiarow(p["typ"], r["w"])) + "."]
        if r["cewka"]:
            t.append(f"Cewka w podstawie: {pl(r['cewka'] * 1e6, 3)} µH. " + self._nawoj_opis(r["cewka"], p["f"]))
        t += ["", f"Zasilanie przy {przec(p['f'])} MHz: {s(r['z'])}", f"Policzono silnikiem momwire na gęstym podziale ({r['gest']} segmentów na falę)."]
        if r.get("czulosc"):
            kr, dz = r["czulosc"]
            gdzie = "Ostatnia sekcja" if p["w"].get("sp") else "Promiennik"
            if p["typ"] in ("dipol", "yagi"):
                gdzie = "Każdy koniec promiennika"
            t.append(f"{gdzie} dłuższy o {przec(kr * 1000)} mm zmieni R o {pl(dz.real, 1)} Ω i X o {pl(dz.imag, 1)} Ω.".replace("sekcja dłuższy", "sekcja dłuższa"))
        if r["nec2"] is not None:
            t.append(f"Dla porównania NEC2 przy domyślnym podziale (90): {s(r['nec2'])}")
        t += ["! " + x for x in r["uwagi"]]
        if silnik.swr(r["z"], p["z0"]) > 1.5:
            t.append("Impedancja nie pasuje wprost do kabla. Po dodaniu anteny otwórz „Dopasowanie…”.")
        if not p["ziemia"]:
            t.append(self._kr_wys_opis(p["typ"], r["w"], p["h"]))
        t += ["", "Naciśnij „Zapisz i dodaj do listy…”. Plik .maa otworzysz też w MMANA-GAL."]
        self._kr_info("\n".join(t))

    def _kr_wys_opis(self, typ, w, h):
        """Antena policzona w wolnej przestrzeni: co sie stanie, gdy uzytkownik wybierze potem ziemie."""
        if h + min(min(a[2], b[2]) for a, b, _ in kreator.geometria(typ, w)[0]) < .05:
            return self.KR_WYS
        return (f"Policzono w wolnej przestrzeni, bez wpływu ziemi. Wysokość zasilania {przec(h)} m jest zapisana w pliku i zadziała, gdy w głównym oknie wybierzesz ziemię, "
                "a „Wysokość” zostawisz „jak w pliku”.")

    def kr_zapisz(self):
        try:
            if not self._kr_wynik or self._kr_wynik[0] != self._kr_dane():
                return self._kr_info("Dane zmieniono. Naciśnij „Policz” jeszcze raz.", True)
        except ValueError as e:
            return self._kr_info(str(e), True)
        d, r = self._kr_wynik
        nazwy = {"gp": "GP 1/4 fali", "gp58": "GP 5/8 fali", "dipol": "Dipol", "jpole": "J-Pole", "yagi": f"Yagi {int(d['w'].get('el', 0))} el"}
        n = f"{nazwy[d['typ']]} {d['f']:g} MHz"
        p = filedialog.asksaveasfilename(parent=self.okno_kr, defaultextension=".maa", filetypes=[("MMANA-GAL", "*.maa")], initialdir=self.folder,
                                         initialfile=n.replace(" ", "_").replace("/", "-") + ".maa")
        if not p:
            return
        if os.path.normcase(os.path.abspath(p)) in {os.path.normcase(os.path.abspath(b.m.plik)) for b in self.anteny}:
            return self._kr_info("Ten plik jest już na liście anten. Wybierz inną nazwę.", True)
        t = kreator.tekst(d["typ"], r["w"], d["f"], n, d["ziemia"], d["h"], d["mat"], r["cewka"],
                          opis=(kreator.ZAKLADKA.format(*(self._sek_zak(k) for k in "pr")) + "\n" if r["w"].get("sp") or r["w"].get("sr") else "") + "Kreator AntenyNEC. " + "; ".join(f"{a} {b}" for a, b in kreator.opis_wymiarow(d["typ"], r["w"])))
        try:
            with open(p, "w", encoding="cp1250", errors="replace", newline="") as fh:
                fh.write(t)
        except OSError as e:
            return self._kr_info(f"Nie zapisano pliku: {opis_os(e)}.", True)
        ile = len(self.anteny)
        self.dodaj([p])
        self._kr_info(f"Zapisano: {p}\n" + ("Antena jest na liście. Naciśnij „Oblicz” w głównym oknie." + ("" if d["ziemia"] else "\n\n" + self._kr_wys_opis(d["typ"], r["w"], d["h"])) if len(self.anteny) > ile else "Antena nie została dodana do listy."), len(self.anteny) == ile)

    # ------------------------------------------------------ sekcje rur
    SEK = (("p", "promiennik"), ("r", "radiale"))

    def _sek_start(self):
        self.okno_sek = None
        self.v_sek = {k: dict(n=tk.StringVar(value="1"), sposob=tk.StringVar(value=kreator.TELESKOP), sc=tk.StringVar(value="1,5"), luz=tk.StringVar(value="0,2"),
                              ost=tk.StringVar(value=o), zak=tk.StringVar(value="100")) for k, o in (("p", "10"), ("r", "4"))}
        self.v_sekw = {k: [(tk.StringVar(), tk.StringVar()) for _ in range(kreator.MAKS_SEKCJI)] for k in "pr"}
        self._sek_blad, self._sek_recz, self._sek_pisze, self._sek_uwaga = {}, {"p": False, "r": False}, False, ""
        for k in "pr":
            for i, (a, b) in enumerate(self.v_sekw[k]):
                for v in (a, b):
                    v.trace_add("write", lambda *_, k=k, i=i, v=v: self._sek_reka(k, i, v))

    def _sek_n(self, k):
        return int(self.v_sek[k]["n"].get())

    def _sek_L(self, k):
        """Dlugosc skladana z sekcji [m]: promiennik, ramie dipola albo radial; Yagi: przyblizone ramie promiennika."""
        typ, v = self._kr_typ(), self.v_kr
        if k == "p" and typ == "yagi":
            return .23 * silnik.C_MHZ / liczba(v["f"].get(), "Częstotliwość", 1, 1000)
        p = "rdl" if k == "r" else "dl"
        return liczba(v[p].get(), kreator.POLA[p][0]) / (2 if typ == "dipol" else 1)

    def _sek_zak(self, k):
        return liczba(self.v_sek[k]["zak"].get(), "Zakładka", 0, 2000)

    def _sek_przelicz(self, k):
        """Automatyczne dlugosci i srednice wszystkich sekcji."""
        q, n = self.v_sek[k], self._sek_n(k)
        self._sek_uwaga = "Ręcznie wpisane sekcje zastąpiono automatycznymi." if self._sek_recz[k] and n > 1 else ""
        self._sek_recz[k] = False
        self._sek_blad.pop(k, None)
        try:
            d1 = liczba(self.v_kr["fi" if k == "p" else "rfi"].get(), "Średnica pierwszej sekcji", .1, 300)
            sp = q["sposob"].get()
            D = kreator.srednice(n, d1, sp, liczba(q["sc"].get(), "Ścianka", 0, 50), liczba(q["luz"].get(), "Luz", 0, 50), liczba(q["ost"].get(), "Ostatnia średnica") if sp == kreator.ROWNO else None)
            lam = silnik.C_MHZ / liczba(self.v_kr["f"].get(), "Częstotliwość", 1, 1000)
            L = kreator.dlugosci(n, self._sek_L(k), lam)
        except (ValueError, czytniki.BladPliku) as e:
            self._sek_blad[k] = str(e)
        else:
            self._sek_pisze = True
            for (a, b), l, d in zip(self.v_sekw[k], L, D):
                a.set(przec(l))
                b.set(przec(d))
            self._sek_pisze = False
        self._sek_rysuj()
        self._kr_zmiana()

    def _sek_pole(self, pole, k):
        """Zmiana dlugosci calkowitej zmienia ostatnia sekcje, zmiana srednicy w oknie kreatora przelicza srednice."""
        if self._sek_pisze or self._sek_n(k) == 1:
            return
        if pole in ("fi", "rfi") and not self._sek_recz[k]:
            return self._sek_przelicz(k)
        self._sek_pisze = True
        try:
            if pole in ("fi", "rfi"):
                self.v_sekw[k][0][1].set(self.v_kr[pole].get())
        finally:
            self._sek_pisze = False
        self._sek_reszta()
        self._sek_rysuj()

    def _sek_reszta(self):
        """Ostatnia sekcja = dlugosc calkowita minus pozostale."""
        stare, self._sek_pisze = self._sek_pisze, True
        try:
            for k in "pr":
                n = self._sek_n(k)
                if n == 1 or k == "r" and "rdl" not in kreator.UZYTE[self._kr_typ()]:
                    continue
                try:
                    r = self._sek_L(k) - sum(liczba(a.get(), "Długość sekcji") for a, _ in self.v_sekw[k][:n - 1])
                    self.v_sekw[k][n - 1][0].set(przec(round(r, 5)))
                except ValueError:
                    pass
        finally:
            self._sek_pisze = stare

    def _sek_reka(self, k, i, v):
        """Reczna zmiana w tabeli sekcji."""
        if self._sek_pisze:
            return
        self._sek_recz[k], self._sek_uwaga, n = True, "", self._sek_n(k)
        self._sek_blad.pop(k, None)
        dl = v is self.v_sekw[k][i][0]
        self._sek_pisze = True
        try:
            if not dl and i == 0:
                self.v_kr["fi" if k == "p" else "rfi"].set(v.get())
            elif dl and i == n - 1 and not (k == "p" and self._kr_typ() == "yagi"):         # ostatnia sekcja zmienia dlugosc calkowita
                s = sum(liczba(a.get(), "Długość sekcji") for a, _ in self.v_sekw[k][:n])
                self.v_kr["rdl" if k == "r" else "dl"].set(przec(round(s * (2 if self._kr_typ() == "dipol" else 1), 5)))
        except ValueError:
            pass
        finally:
            self._sek_pisze = False
        if dl and i < n - 1:
            self._sek_reszta()
        self._sek_rysuj()
        self._kr_zmiana()

    def _sek_dane(self, k):
        """[(dlugosc, srednica)] albo None dla jednej rury. Dlugosc ostatniej sekcji to reszta, wiec jej tu nie ma (0)."""
        n = self._sek_n(k)
        if n == 1:
            return None
        nz = dict(self.SEK)[k].capitalize()
        if k in self._sek_blad:
            raise ValueError(f"{nz}: {self._sek_blad[k]}")
        w = [(liczba(a.get(), f"{nz}, długość sekcji {i}", 0, 500) if i < n else 0.0, liczba(b.get(), f"{nz}, średnica sekcji {i}", .1, 300))
             for i, (a, b) in enumerate(self.v_sekw[k][:n], 1)]
        self._sek_zak(k)
        return w

    def _sek_opis(self, k):
        n = self._sek_n(k)
        if n == 1:
            return ""
        if k in self._sek_blad:
            return self._sek_blad[k]
        return f"{dict(self.SEK)[k]}: " + " / ".join(b.get() for _, b in self.v_sekw[k][:n]) + " mm"

    def _sek_rysuj(self):
        """Podpis w kreatorze oraz tabele i szkice w oknie sekcji."""
        if not self._jest(self.okno_kr):
            return
        yagi, uz = self._kr_typ() == "yagi", kreator.UZYTE[self._kr_typ()]
        K = [k for k, _ in self.SEK if k == "p" or "rdl" in uz]
        t = "; ".join(x for x in map(self._sek_opis, K) if x)
        zle = any(k in self._sek_blad and self._sek_n(k) > 1 for k in K)
        self.op_sek.config(text=(t or "Każdy element z jednej rury. Wybierz więcej sekcji, żeby złożyć antenę z rur o różnej średnicy.") + (" " + self._sek_uwaga if self._sek_uwaga else ""),
                           foreground=CZERW if zle else SZARY)
        if not self._jest(self.okno_sek):
            return
        self.op_sku.config(text=self._sek_uwaga or {"dipol": "Sekcje opisują jedno ramię dipola, od środka na zewnątrz. Drugie ramię jest takie samo.",
                                 "yagi": "Sekcje opisują połowę elementu, od środka. Ostatnia sekcja każdego elementu ma inną długość, którą policzy program.",
                                 "jpole": "Sekcje dotyczą części półfalowej, od góry linii dopasowania. Linia ma średnicę pierwszej sekcji."}.get(self._kr_typ(), "Sekcja 1 zaczyna się przy zasilaniu. Każdy radial jest taki sam."))
        for k, _ in self.SEK:
            s, n = self._sek_w[k], self._sek_n(k)
            s["ramka"].grid() if k in K else s["ramka"].grid_remove()
            rowno = self.v_sek[k]["sposob"].get() == kreator.ROWNO
            for p, e in s["pola"].items():
                e.config(state="disabled" if (p == "ost") != rowno and p != "zak" else "normal")
            for i, r in enumerate(s["wiersze"]):
                for x in r:
                    x.grid() if i < n else x.grid_remove()
                r[1].config(state="disabled" if n == 1 or (yagi and i == n - 1) else "normal")
            c = s["szkic"]
            c.delete("all")
            try:
                D = [liczba(b.get(), "", .01, 1e6) for _, b in self.v_sekw[k][:n]]
                L = [liczba(a.get(), "", 1e-4, 1e6) for a, _ in self.v_sekw[k][:n]]
            except ValueError:
                s["suma"].config(text=self._sek_blad.get(k, "Popraw liczby w tabeli: każda musi być większa od zera."), foreground=CZERW)
                continue
            if k in self._sek_blad and n > 1:
                s["suma"].config(text=self._sek_blad[k], foreground=CZERW)
                continue
            x, sk, gr = 8, 324 / sum(L), 40 / max(D)
            for i, (l, d) in enumerate(zip(L, D)):
                c.create_rectangle(x, 26 - d * gr / 2, x + l * sk, 26 + d * gr / 2, fill="#9ec3ee" if i % 2 else "#2a78d6", outline="")
                x += l * sk
            c.create_oval(4, 22, 12, 30, fill="#d03b3b", outline="")
            s["suma"].config(text=f"Razem {przec(round(sum(L), 4))} m" + (" (przybliżenie, dokładną długość policzy program)" if yagi else " (ramię)" if self._kr_typ() == "dipol" else "")
                             + ". Szkic: długość w skali, średnica powiększona.", foreground=SZARY)

    def okno_sekcji(self):
        if self._jest(self.okno_sek):
            self.okno_sek.lift()
            return self.okno_sek.focus_set()
        o = self._okno("okno_sek", "Sekcje rur", 120, 60)
        o.transient(self.okno_kr)
        o.resizable(False, False)
        self.okno_kr.bind("<Destroy>", lambda e: o.destroy() if e.widget is self.okno_kr and self._jest(o) else None, add="+")
        self._sek_w = {}
        gl = ttk.Frame(o, padding=(10, 10, 10, 0))
        gl.pack(fill="x")
        for kol, (k, t) in enumerate(self.SEK):
            q = self.v_sek[k]
            r = ttk.Labelframe(gl, text=t.capitalize(), padding=8)
            r.grid(row=0, column=kol, sticky="n", padx=(0 if kol == 0 else 10, 0))
            s = self._sek_w[k] = dict(ramka=r, pola={}, wiersze=[])
            for w, (nz, p) in enumerate((("Liczba sekcji", "n"), ("Pierwsza średnica [mm]", None), ("Sposób", "sposob"), ("Ścianka [mm]", "sc"), ("Luz [mm]", "luz"), ("Ostatnia średnica [mm]", "ost"), ("Zakładka rur [mm]", "zak"))):
                ttk.Label(r, text=nz).grid(row=w, column=0, columnspan=2, sticky="w", pady=1)
                if p in ("n", "sposob"):
                    e = ttk.Combobox(r, textvariable=q[p], state="readonly", width=4 if p == "n" else 24, values=[str(x) for x in range(1, kreator.MAKS_SEKCJI + 1)] if p == "n" else [kreator.TELESKOP, kreator.ROWNO])
                    e.bind("<<ComboboxSelected>>", lambda e, k=k: self._sek_przelicz(k))
                else:
                    e = ttk.Entry(r, textvariable=q[p] if p else self.v_kr["fi" if k == "p" else "rfi"], width=8)
                    if p:
                        s["pola"][p] = e
                    if p != "zak":
                        e.bind("<Return>", lambda e, k=k: self._sek_przelicz(k))
                    if p in ("sc", "luz", "ost"):
                        e.bind("<FocusIn>", lambda e: setattr(e.widget, "stare", e.widget.get()))
                        e.bind("<FocusOut>", lambda e, k=k: self._sek_przelicz(k) if e.widget.get() != getattr(e.widget, "stare", None) else None)
                e.grid(row=w, column=2, sticky="w")
            for x, nz in enumerate(("Sekcja", "Długość [m]", "Średnica [mm]")):
                ttk.Label(r, text=nz, foreground=SZARY).grid(row=8, column=x, sticky="w", pady=(8, 0), padx=(0, 8))
            for i, (a, b) in enumerate(self.v_sekw[k]):
                R = ttk.Label(r, text=str(i + 1)), ttk.Entry(r, textvariable=a, width=10), ttk.Entry(r, textvariable=b, width=8)
                for x, e in enumerate(R):
                    e.grid(row=9 + i, column=x, sticky="w", pady=1)
                s["wiersze"].append(R)
            ttk.Button(r, text="Przelicz", command=lambda k=k: self._sek_przelicz(k)).grid(row=20, column=0, columnspan=2, sticky="w", pady=(6, 2))
            s["szkic"] = tk.Canvas(r, width=340, height=52, bg=TLO, highlightthickness=0)
            s["szkic"].grid(row=21, column=0, columnspan=3, pady=(4, 0))
            s["suma"] = ttk.Label(r, text="", wraplength=340)
            s["suma"].grid(row=22, column=0, columnspan=3, sticky="w")
        self.op_sku = ttk.Label(o, text="", wraplength=700, padding=(10, 8, 10, 0))
        self.op_sku.pack(fill="x")
        g = ttk.Frame(o, padding=10)
        g.pack(fill="x")
        ttk.Button(g, text="Zamknij", command=o.destroy).pack(side="right")
        self._sek_rysuj()

    # ------------------------------------------------------ dopasowanie
    def _nawoj_dane(self):
        return (liczba(self.v_dk.get(), "Karkas", 1, 1000) / 1000, liczba(self.v_dd.get(), "Drut cewki", .05, 50) / 1000, liczba(self.v_do.get(), "Odstęp zwojów", 0, 100) / 1000)

    def _nawoj_opis(self, L, f):
        try:
            k, d, o = self._nawoj_dane()
        except ValueError as e:
            return str(e)
        w = dopasowanie.nawoj(L, k, d, o)
        if not w:
            return "Tej cewki nie da się nawinąć na podanym karkasie. Zmień jego średnicę albo odstęp zwojów."
        t = f"Nawiń {pl(w['N'], 1)} zwoju drutem {przec(d * 1000)} mm na karkasie {przec(k * 1000)} mm, odstęp między zwojami {przec(o * 1000)} mm: długość uzwojenia {pl(w['dl'] * 1000, 0)} mm, drutu {pl(w['drut'], 2)} m."
        if w["drut"] > silnik.C_MHZ / f / 10:
            t += " Drut jest dłuższy niż 1/10 fali, więc rzeczywista reaktancja będzie większa. Weź cewkę o mniejszych wymiarach."
        return t

    def _dop_anteny(self):
        return {a.nazwa: a for a in rodzina_z_wynikiem(self.anteny)}

    def okno_dopasowania(self):
        if self._jest(self.okno_dop):
            self.okno_dop.lift()
            return self.okno_dop.focus_set()
        o = self._okno("okno_dop", "Dopasowanie", 90, 20)
        o.minsize(760, 560)
        o.geometry(f"900x{min(800, self.winfo_screenheight() - 100)}")
        g = ttk.Frame(o, padding=(10, 10, 10, 2))
        g.pack(fill="x")
        ttk.Label(g, text="Antena").pack(side="left", padx=(0, 4))
        self.cb_da = ttk.Combobox(g, textvariable=self.v_da, state="readonly", width=46)
        self.cb_da.pack(side="left")
        self.cb_da.bind("<<ComboboxSelected>>", lambda e: self._dop_odswiez(True))
        self.b_dsw = ttk.Button(g, text="Policz krzywą SWR", command=self.licz_swr)
        self.b_dsw.pack(side="left", padx=8)
        g = ttk.Frame(o, padding=(10, 2))
        g.pack(fill="x")
        ttk.Label(g, text="Pasmo dla SWR do").pack(side="left", padx=(0, 4))
        self._pole_prog(g)
        self.b_dpa = ttk.Button(g, text="Policz pasmo", command=lambda: self.licz_pasmo(True))
        self.b_dpa.pack(side="left", padx=(0, 16))
        self.b_dpr = ttk.Button(g, text="Przenieś na kartę SWR", command=self.dop_przenies)
        self.b_dpr.pack(side="left")
        g = ttk.Frame(o, padding=(10, 2))
        g.pack(fill="x")
        for t, v, sz in (("Dobroć cewki Q", self.v_dq, 6), ("Karkas [mm]", self.v_dk, 6), ("Drut cewki [mm]", self.v_dd, 5), ("Odstęp zwojów [mm]", self.v_do, 5), ("Skrócenie kabla", self.v_dv, 6)):
            ttk.Label(g, text=t).pack(side="left", padx=(0, 4))
            e = ttk.Entry(g, textvariable=v, width=sz)
            e.pack(side="left", padx=(0, 10))
            for z in ("<Return>", "<FocusOut>"):
                e.bind(z, lambda e: self._dop_odswiez())
        self.op_dop = ttk.Label(o, text="", foreground=TEKST, padding=(10, 4), wraplength=820)
        self.op_dop.pack(fill="x")
        t = self.tab_dop = ttk.Treeview(o, columns=("s", "z", "p"), height=8, selectmode="browse")
        for c, n, sz in (("#0", "Układ", 430), ("s", "SWR", 60), ("z", "Strata [dB]", 80), ("p", "", 290)):
            t.heading(c, text=n)
            t.column(c, width=sz, minwidth=1, stretch=c == "#0", anchor="w" if c == "#0" else "center")
        t.pack(fill="x", padx=10)
        t.bind("<<TreeviewSelect>>", lambda e: self._dop_pokaz())
        self.op_dw = ttk.Label(o, text="", foreground=TEKST, padding=(10, 6), wraplength=820, justify="left")
        self.op_dw.pack(fill="x")
        self.fig_dop = Figure(facecolor=TLO, layout="constrained")
        self.pl_dop = FigureCanvasTkAgg(self.fig_dop, master=o)
        self.pl_dop.get_tk_widget().config(height=200)
        self.pl_dop.mpl_connect("draw_event", self._dop_zapamietaj)
        self.pl_dop.mpl_connect("motion_notify_event", self._dop_kursor)
        self.pl_dop.mpl_connect("figure_leave_event", self._dop_kursor)
        self._dop_os = self._dop_tlo = None
        self.pl_dop.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=(0, 8))
        o.bind("<Configure>", lambda e: [x.config(wraplength=max(300, o.winfo_width() - 40)) for x in (self.op_dop, self.op_dw)] if e.widget is o else None)
        w = self.wybrana()
        if w and w.wynik:
            self.v_da.set(w.nazwa)
        self._dop_odswiez(True)

    def _dop_par(self):
        return (liczba(self.v_z0.get(), "SWR względem", 0.1, 1e5), liczba(self.v_dq.get(), "Dobroć cewki Q", 5, 10000), liczba(self.v_dv.get(), "Skrócenie kabla", .3, 1), self._moc()[1])

    def _dop_wylicz(self, a):
        """[(nazwa, uklad, Z wejscia, SWR, [(U, I)], sprawnosc, zakres SWR<=2, krzywa Z albo None)]"""
        z0, Q, vf, P = self._dop_par()
        z, f, out = complex(a.wynik["Z"][0]), a.wynik["f"], []
        prog = self._prog()
        kr = a.swr if a.swr and not self._nieaktualna(a, True) else None
        for n, el in dopasowanie.warianty(z, f, z0, Q, vf):
            zz = dopasowanie.przenies(el, z, f, Q)[-1]
            ob, spr = dopasowanie.obciazenia(el, z, f, Q, P) if el else ([], 1.0)
            k = np.array([dopasowanie.przenies(el, complex(y), float(x), Q)[-1] for x, y in zip(*kr)]) if kr else None
            out.append((n, el, zz, float(silnik.swr(zz, z0)), ob, spr, szerokosc(kr[0], silnik.swr(k, z0), f, prog) if kr else None, k))
        return out

    @staticmethod
    def _strata(spr):
        return max(0.0, -10 * math.log10(spr)) + 0.0

    def _dop_domyslny(self, W):
        """Numer ukladu zaznaczanego na poczatku: najprostszy z SWR do 1,5, inaczej o najmniejszym SWR."""
        return next((i for i, w in enumerate(W) if w[3] <= 1.5), min(range(len(W)), key=lambda i: W[i][3]))

    def _dop_odswiez(self, wymus=False):
        if not self._jest(self.okno_dop):
            return
        A = self._dop_anteny()
        self.cb_da.config(values=list(A))
        if self.v_da.get() not in A:
            w = self.wybrana()
            self.v_da.set(w.nazwa if w and w.nazwa in A else next(iter(A), ""))
        a = A.get(self.v_da.get())
        try:
            kl = a and (id(a.wynik), id(a.swr), a.nazwa, self._nieaktualna(a), self._nieaktualna(a, True), self._dop_par(), self._nawoj_dane(), self._prog())
        except ValueError as e:
            self._dop_kl = None
            return self.op_dop.config(text=str(e), foreground=CZERW)
        if kl == self._dop_kl and not wymus and kl:
            return
        self._dop_kl, self._dop_ref = kl, a and (a.wynik, a.swr)            # trzymane obiekty: id() z klucza nie moze sie powtorzyc
        t = self.tab_dop
        t.heading("p", text=f"Pasmo SWR do {self.v_prog.get().strip()} [MHz]")
        self._dop_os = None
        t.delete(*t.get_children())
        self._dop_w = []
        if not a:
            self.op_dop.config(text="Najpierw policz antenę: naciśnij „Oblicz” w głównym oknie.", foreground=CZERW)
            self.op_dw.config(text="")
            self.fig_dop.clear()
            return self.pl_dop.draw_idle()
        z0, Q, vf, P = self._dop_par()
        z = complex(a.wynik["Z"][0])
        uw = "" if z.real > 0 else " Rezystancja jest ujemna, więc dopasowania nie da się policzyć."
        if len(a.wynik["Z"]) > 1:
            uw += " Antena ma kilka źródeł: dopasowanie dotyczy źródła 1 przy zasilaniu wszystkich jak w modelu."
        if self._nieaktualna(a):
            uw += " UWAGA: ustawienia zmieniono po obliczeniach. Naciśnij „Oblicz”."
        r = self._roznica(a.glowna)
        if r and r > .05:
            uw += f" Silniki różnią się w impedancji o {pl(100 * r, 0)} %, więc elementy zrób z zapasem regulacji."
        self.op_dop.config(text=f"Impedancja na zaciskach anteny: {om(z)} przy {przec(round(a.wynik['f'], 4))} MHz ({silnik.SILNIKI[a.wynik['silnik']]}). Cel: {przec(z0)} Ω. Moc {przec(P)} W." + uw, foreground=CZERW if uw else TEKST)
        W = self._dop_w = self._dop_wylicz(a)
        for i, (n, el, zz, s, ob, spr, b, k) in enumerate(W):
            tb = "" if k is None else "brak przy tej częstotliwości" if b is None else " = ".join(opis_pasma(b))
            t.insert("", "end", iid=str(i), text=n, values=(pl(s, 2) if s < 100 else ">100", pl(self._strata(spr), 2) if el else "–", tb))
        n = next((i for i, w in enumerate(W) if w[0] == getattr(a, "dop", None)), self._dop_domyslny(W))
        t.selection_set(str(n))
        self._dop_pokaz()

    def _dop_opis(self, a, w):
        """Wiersze opisu wybranego ukladu: elementy od kabla do anteny."""
        n, el, zz, s, ob, spr, b, k = w
        f, P = a.wynik["f"], self._moc()[1]
        if not el:
            return ["Antena podłączona wprost do kabla."]
        t = ["Kolejno od kabla do anteny:"]
        for i, (e, (U, I)) in enumerate(zip(el, ob), 1):
            t.append(f"{i}. {dopasowanie.opis_el(e)}. " + ("" if e["t"] == "TL" else f"Przy {przec(P)} W: {pl(U, 0)} V i {pl(I, 2)} A skutecznie (szczyt {pl(U * math.sqrt(2), 0)} V)."))
            if e["t"] == "L":
                t.append("    " + self._nawoj_opis(e["w"], f))
        t.append(f"Wejście układu: {om(zz)}, SWR {pl(s, 2)}, strata {pl(self._strata(spr), 2)} dB." + (" Strat w odcinkach kabla nie policzono." if any(e["t"] == "TL" for e in el) else ""))
        return t

    def _dop_pokaz(self):
        s = self.tab_dop.selection()
        a = self._dop_anteny().get(self.v_da.get())
        if not s or not a or not self._dop_w:
            return
        w = self._dop_w[int(s[0])]
        a.dop = w[0]
        f = self.fig_dop
        f.clear()
        self._dop_os = self._dop_tlo = None
        z0, prog = self._dop_par()[0], self._prog()
        t = self._dop_opis(a, w)
        self.b_dpr.config(state="normal" if w[1] else "disabled")
        if w[7] is not None:
            q = odczyt_pasma(a.swr[0], w[7], z0, prog)
            t.append(f"Najmniejszy SWR {pl(q['s'], 2)} przy {pl(q['f'], 3)} MHz ({om(q['z'])}). Pasmo dla SWR do {przec(prog)}: " + (", szerokość ".join(opis_pasma(q["pasmo"])) + "." if q["pasmo"] else "brak, SWR nie schodzi tak nisko."))
        self.op_dw.config(text="\n".join(t))
        if w[7] is None:
            f.text(.5, .5, "Naciśnij „Policz krzywą SWR”, żeby zobaczyć pasmo pracy.", ha="center", va="center", color=SZARY, fontsize=10)
        else:
            x, fs = f.subplots(), a.swr[0]
            K = [(self._dop_w[0][7], SZARY, "bez dopasowania")] + ([(w[7], "#0b6e4f", w[0])] if w[1] else [])
            x.axhline(prog, color="#a9a79f", lw=1, ls="--")
            x.axvline(a.wynik["f"], color=SIATKA, lw=1.2)
            for k, kol, n in K:
                x.plot(fs, np.minimum(silnik.swr(k, z0), 9999), color=kol, lw=1.8, label=n)
                self._znak_pasma(x, odczyt_pasma(fs, k, z0, prog), prog, kol)
            self._dop_os = x, fs, K, z0
            x.set_yscale("log")
            x.set_ylim(1, max(3, 1.3 * prog, min(30, float(silnik.swr(self._dop_w[0][7], z0).max()) * 1.1)))
            x.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([1, 1.5, 2, 3, 5, 10, 20, 30]))
            x.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
            x.yaxis.set_major_formatter(lambda v, _: przec(round(v, 2)))
            x.xaxis.set_major_formatter(lambda v, _: przec(round(v, 6)))
            x.set_xlabel("Częstotliwość [MHz]", color=SZARY, fontsize=9)
            x.set_ylabel(f"SWR ({przec(z0)} Ω)", color=SZARY, fontsize=9)
            self._osie(x)
            x.legend(fontsize=8, frameon=False)
        self.pl_dop.draw_idle()

    def _dop_zapamietaj(self, e):
        c = self.pl_dop
        if not c.is_saving():
            self._dop_tlo = c.copy_from_bbox(self.fig_dop.bbox) if self._dop_os else None

    def _dop_kursor(self, e):
        """Ramka z wartosciami policzonego punktu najblizszego kursorowi, dla obu krzywych."""
        c = self.pl_dop
        if self._dop_tlo is None or not self._dop_os:
            return
        x, fs, K, z0 = self._dop_os
        c.restore_region(self._dop_tlo)
        if e.inaxes is x:
            i = int(np.abs(fs - e.xdata).argmin())
            x.draw_artist(x.axvline(fs[i], color=TEKST, lw=.9, ls=":"))
            x.lines[-1].remove()
            nap = [(f"{pl(float(fs[i]), 3) + ' MHz':<17}{'SWR':>7}{'RL [dB]':>9}{'Rs [Ω]':>9}{'Xs [Ω]':>9}", TEKST)]
            for n, (k, kol, _) in zip(("bez dopasowania", "z dopasowaniem"), K):
                z = complex(k[i])
                s, rl = float(silnik.swr(z, z0)), float(silnik.return_loss(z, z0))
                x.draw_artist(x.plot([fs[i]], [s], "o", color=kol, ms=7, mec=TLO, mew=1.2)[0])
                x.lines[-1].remove()
                nap.append((f"{n:<17}" + (f"{pl(s, 2) if s < 100 else pl(s, 0):>7}{pl(rl, 2) if rl < 60 else '>60':>9}" if z.real > 0 else f"{'–':>7}{'–':>9}") + f"{pl(z.real, 1):>9}{pl(z.imag, 1):>9}", kol))
            self._ramka(c, self.fig_dop, nap, lambda W, H, q: (e.x + 16 if e.x < W / 2 else e.x - q.width - 16, H - q.height - 8))
        c.blit(self.fig_dop.bbox)

    # ------------------------------------------- pasmo i krzywa z dopasowaniem
    def _prog(self):
        return liczba(self.v_prog.get(), "Pasmo dla SWR do", 1.01, 100)

    def _pole_prog(self, g):
        cb = ttk.Combobox(g, textvariable=self.v_prog, values=["1,5", "2", "3"], width=4)
        cb.pack(side="left", padx=(0, 4))
        for z in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            cb.bind(z, lambda e: self.rysuj())

    @staticmethod
    def _znak_pasma(x, q, prog, kolor):
        """Trojkat w najmniejszym SWR i gruba kreska na wysokosci granicy, od brzegu do brzegu pasma."""
        if q:
            x.plot([q["f"]], [min(q["s"], 9999)], "v", color=kolor, ms=8, mec=TLO, mew=1, zorder=7)
            if q["pasmo"]:
                x.plot(q["pasmo"][:2], [prog, prog], color=kolor, lw=4, alpha=.45, solid_capstyle="butt", zorder=3)

    def dop_przenies(self):
        """Wybrany uklad staje sie krzywa na kartach SWR i Wykres Smitha."""
        s, a = self.tab_dop.selection(), self._dop_anteny().get(self.v_da.get())
        if not s or not a or not self._dop_w:
            return self._stan("Najpierw policz antenę i wybierz układ dopasowania.", True)
        w = self._dop_w[int(s[0])]
        if not w[1]:
            return self._stan("Wybierz z tabeli układ inny niż „bez dopasowania”.", True)
        zaj = {b.dsw.kolor for a2 in self.anteny for b in (a2, a2.drugi) if b and b is not a and b.dsw}
        a.dsw = Dopasowana(a, w[1], self._dop_par()[1], next((k for k in Dopasowana.KOL if k not in zaj), Dopasowana.KOL[0]))
        a.glowna.widoczna = True
        self._tabela()
        self.sw_f = self.sw_z = None
        self.karty.select(self._nr_swr())
        self.rysuj()
        if not a.swr or self._nieaktualna(a, True):
            self.licz_swr()
        else:
            self._stan(f"Na karcie SWR jest teraz {a.nazwa} z układem: {a.dsw.opis}.")
        self.lift()

    def dop_usun(self):
        for a in self.anteny:
            for b in (a, a.drugi):
                if b:
                    b.dsw = None
        self.sw_z = None
        self.rysuj()
        self._stan("Usunięto dopasowanie z wykresów SWR i Smitha.")

    def licz_pasmo(self, okno=False):
        """Sam poszerza zakres, az zmiesci sie cale pasmo, a potem liczy je gesto. okno = tylko antena i uklad z okna Dopasowanie."""
        if self.zadania or self._tlo or self._stroi:
            return self._stan("Trwają obliczenia. Poczekaj na koniec albo naciśnij „Przerwij”.", True)
        try:
            self._prog()
            if okno:
                a = self._dop_anteny().get(self.v_da.get())
                if not a:
                    return self._stan("Najpierw policz antenę: naciśnij „Oblicz”.", True)
                L = [a.glowna]
            else:
                a, L = None, [a for a in self.anteny if a.widoczna]
            if not L:
                return self._stan("Zaznacz ☑ przy co najmniej jednej antenie." if self.anteny else "Najpierw dodaj pliki anten.", True)
            F = [self._parametry(x)["f"] for x in L]
        except ValueError as e:
            return self._stan(str(e), True)
        if max(F) > 1.3 * min(F):
            return self._stan("Anteny mają zbyt różne częstotliwości, żeby policzyć ich pasma naraz. Zostaw ☑ tylko przy antenach na jedno pasmo.", True)
        self._pas = dict(cel=a, L=L, F=(min(F), max(F)), kl=.04, kp=.04, ost=False)
        self._pas_licz(min(F) * .96, max(F) * 1.04)

    def _pas_licz(self, f1, f2, n=0):
        f1 = max(f1, .1)
        self.v_f1.set(przec(math.floor(f1 * 1000) / 1000))
        self.v_f2.set(przec(math.ceil(f2 * 1000) / 1000))
        self.v_fn.set(str(max(n, silnik.zalecane_punkty(f1, f2)) if n else min(201, silnik.zalecane_punkty(f1, f2))))        # brzegi szukane zgrubnie, wynik gesto
        self._start(self._pas["L"], "swr")
        if self.zadania:
            self._stan("Szukam brzegów pasma…" if not self._pas["ost"] else "Liczę dokładnie znalezione pasmo…")
        else:
            self._pas = None

    def _pas_krzywe(self):
        """[(nazwa, f, Z)] krzywych, ktorych pasma szuka program."""
        a = self._pas["cel"]
        if a:
            w = next((w for w in self._dop_w if w[0] == getattr(a, "dop", None)), None) if self._jest(self.okno_dop) and self._dop_anteny().get(self.v_da.get()) is a else None
            return [(a.nazwa, a.swr[0], w[7])] if a.swr and w and w[7] is not None else []
        # antena z dopasowaniem liczy sie z nim; jej krzywa bez dopasowania jest tylko do porownania
        return [(q.nazwa, *self._krzywa(q)) for q in self._swr_dane() if q.glowna in self._pas["L"] and (isinstance(q, Dopasowana) or not q.dsw)]

    def _pas_dalej(self, blad):
        """Po kazdym przebiegu: poszerz, policz dokladnie albo zakoncz."""
        p = self._pas
        if blad or not p:
            self._pas = None
            return
        try:
            z0, prog = liczba(self.v_z0.get(), "SWR", 0.1, 1e5), self._prog()
            K = self._pas_krzywe()
        except ValueError:
            K = []
        if not K:
            self._pas = None
            return self._stan("Pasma nie policzono: zmieniono ustawienia albo antenę w trakcie obliczeń.", True)
        B = []
        for n, f, z in K:
            s = np.where(np.real(z) > 0, silnik.swr(z, z0), 9999.0)
            fr = min(max(p["F"][0], f[0]), f[-1])            # pasmo wokol czestotliwosci pracy, a gdy SWR jest tam za duzy, wokol minimum
            b = szerokosc(f, s, fr, prog) or odczyt_pasma(f, z, z0, prog)["pasmo"]
            B.append((n, b, float(s.min())))
        if not p["ost"]:
            brak = any(b is None for _, b, _ in B)
            lewo, prawo = (brak or any(b and b[k] for _, b, _ in B) for k in (2, 3))
            if (lewo and p["kl"] < .5) or (prawo and p["kp"] < .5):
                k = 4 if brak else 2
                p["kl"], p["kp"] = min(.5, p["kl"] * k) if lewo else p["kl"], min(.5, p["kp"] * k) if prawo else p["kp"]
                return self._pas_licz(p["F"][0] * (1 - p["kl"]), p["F"][1] * (1 + p["kp"]))
            jest = [b for _, b, _ in B if b]
            if jest:
                a, b = min(x[0] for x in jest), max(x[1] for x in jest)
                a, b = min(a, p["F"][0]), max(b, p["F"][1])             # czestotliwosc pracy zostaje na wykresie
                m = max(.25 * (b - a), .002 * b)
                p["ost"] = True
                return self._pas_licz(a - m, b + m, 201)
        self._pas = None
        poza = lambda b: "" if b[0] <= p["F"][1] and b[1] >= p["F"][0] else f" – UWAGA: nie obejmuje częstotliwości anteny ({przec(round(p['F'][0], 4))} MHz)"
        t = [f"{n}: " + (", szerokość ".join(opis_pasma(b)) + poza(b) if b else f"brak, najmniejszy SWR to {pl(s, 2)}") for n, b, s in B]
        self._stan(f"Pasmo dla SWR do {przec(prog)}: " + "; ".join(t) + ".")

    @staticmethod
    def _osie(x):
        x.grid(color=SIATKA, lw=.7)
        x.tick_params(colors=SZARY, labelsize=8)
        for s in x.spines.values():
            s.set_visible(False)

    # ------------------------------------------------ szukanie rezonansow
    def okno_rezonansow(self):
        if self._jest(self.okno_rez):
            self.okno_rez.lift()
            return self.okno_rez.focus_set()
        o = self._okno("okno_rez", "Szukanie rezonansów", 110, 20)
        o.minsize(760, 540)
        o.geometry(f"900x{min(700, self.winfo_screenheight() - 100)}")
        g = ttk.Frame(o, padding=(10, 10, 10, 2))
        g.pack(fill="x")
        ttk.Label(g, text="Antena").pack(side="left", padx=(0, 4))
        self.cb_ra = ttk.Combobox(g, textvariable=self.v_ra, state="readonly", width=34)
        self.cb_ra.pack(side="left", padx=(0, 10))
        for t, v in (("Od [MHz]", self.v_r1), ("Do [MHz]", self.v_r2)):
            ttk.Label(g, text=t).pack(side="left", padx=(0, 4))
            ttk.Entry(g, textvariable=v, width=8).pack(side="left", padx=(0, 10))
        self.b_rez = ttk.Button(g, text="Szukaj", command=self.rez_szukaj)
        self.b_rez.pack(side="left")
        self.op_rez = ttk.Label(o, text="Puste pola: od 0,5 do 3 razy częstotliwość anteny. Obliczenia trwają od kilku sekund do kilku minut.", foreground=SZARY, padding=(10, 2), wraplength=860)
        self.op_rez.pack(fill="x")
        self.fig_rez = Figure(facecolor=TLO, layout="constrained")
        self.pl_rez = FigureCanvasTkAgg(self.fig_rez, master=o)
        self.pl_rez.mpl_connect("motion_notify_event", self._rez_kursor)
        g = ttk.Frame(o, padding=(10, 2, 10, 10))
        g.pack(side="bottom", fill="x")
        self.b_ruz = ttk.Button(g, text="Użyj tej częstotliwości", command=self._rez_uzyj)
        self.b_ruz.pack(side="right", anchor="n", padx=(8, 0))
        t = self.tab_rez = ttk.Treeview(g, columns=("r", "z", "s", "p"), height=6, selectmode="browse")
        for c, n, sz in (("#0", "f [MHz]", 90), ("r", "Rodzaj", 190), ("z", "Impedancja", 170), ("s", "SWR", 70), ("p", "Pasmo", 100)):
            t.heading(c, text=n)
            t.column(c, width=sz, anchor="w" if c in ("#0", "r") else "center")
        sb = ttk.Scrollbar(g, command=t.yview)
        t.config(yscrollcommand=sb.set)
        t.pack(side="left", fill="x", expand=True)
        sb.pack(side="left", fill="y")
        self.op_rk = ttk.Label(o, text="", foreground=TEKST, padding=(10, 0))
        self.op_rk.pack(side="bottom", fill="x")
        self.pl_rez.get_tk_widget().pack(fill="both", expand=True, padx=10)
        o.bind("<Configure>", lambda e: self.op_rez.config(wraplength=max(300, o.winfo_width() - 40)) if e.widget is o else None)
        w = self.wybrana()
        if w:
            self.v_ra.set(w.nazwa)
        self._rez_anteny()
        self._rez_rysuj()

    def _rez_anteny(self):
        if self._jest(self.okno_rez):
            n = [a.nazwa for a in self.anteny]
            self.cb_ra.config(values=n)
            if self.v_ra.get() not in n:
                self.v_ra.set(n[0] if n else "")

    def _rez_info(self, t, blad=False):
        if self._jest(self.okno_rez):
            self.op_rez.config(text=t, foreground=CZERW if blad else TEKST)

    def rez_szukaj(self):
        if self._tlo:
            return self.przerwij()
        a = next((a for a in self.anteny if a.nazwa == self.v_ra.get()), None)
        if not a:
            return self._rez_info("Najpierw dodaj antenę.", True)
        try:
            p, ges, z0 = self._parametry(a), self._gestosc(), liczba(self.v_z0.get(), "SWR względem", 0.1, 1e5)
            f0 = p.pop("f")
            f1 = liczba(self.v_r1.get(), "Od", .1, 30000) if self.v_r1.get().strip() else f0 * .5
            f2 = liczba(self.v_r2.get(), "Do", .1, 30000) if self.v_r2.get().strip() else f0 * 3
            if f2 <= f1 * 1.01:
                raise ValueError("„Do” musi być większe niż „Od”.")
            if f2 > 20 * f1:
                raise ValueError("Zakres jest za szeroki: „Do” może być najwyżej 20 razy większe niż „Od”.")
        except ValueError as e:
            return self._rez_info(str(e), True)
        uw = []
        if p["silnik"] == "oba":
            p["silnik"] = "nec2"
            uw.append("Policzono silnikiem NEC2.")
        maa = a.m.format.startswith("MMANA")
        if ges == "auto":
            ges = a.gest or (90 if maa else "x1")
        p.update(f_kor=f0, z0=z0)
        if self._bez_zgody([a]):
            return self._rez_info("Bez Twojej zgody program nie liczy modelu niekompletnego.", True)
        zad, rzadko = [], False
        pasy = silnik.pasy_rezonansow(f1, f2)
        # maly model: jeden podzial na segmenty dla calego zakresu, wiec krzywa nie ma skokow na granicach pasow
        if maa:
            wsp = sum(math.dist(p_, q_) for p_, q_, _ in a.m.pierwotne["druty"]) * f2 / silnik.C_MHZ * (ges if isinstance(ges, (int, float)) else 90) < 400
        else:
            wsp = sum(d.seg for d in a.m.druty) * max(1, max(d.dl / d.seg for d in a.m.druty) * f2 / silnik.C_MHZ * 15) < 400
        for x, y in pasy:
            g, y_ = ges, f2 if wsp else y
            if not maa:                 # podzial z pliku zageszcza sie, gdy segmenty sa za dlugie dla tej czestotliwosci
                k0 = int(ges[1:]) if isinstance(ges, str) and ges.startswith("x") else 1
                dl, n = max(d.dl / d.seg for d in a.m.druty) * (int(a.gest[1:]) if isinstance(a.gest, str) and a.gest.startswith("x") else 1), sum(d.seg for d in a.m.druty)
                k = max(k0, math.ceil(dl * y_ / silnik.C_MHZ * 15))
                k += 1 - k % 2
                while k > k0 and k > 1 and n * k > 1500:
                    k -= 2
                rzadko |= dl / k * y / silnik.C_MHZ > .1
                g = f"x{k}"
            zad.append(("rezonanse", a.m.plik, g, dict(p, f1=x, f2=y, f_podzial=y_)))
        if rzadko:
            uw.append("W górnej części zakresu segmenty są dłuższe niż 1/10 fali, więc wynik jest tam zgrubny.")

        def postep(i, n):
            self._rez_info(f"Liczę… Gotowe części zakresu: {i} z {n}." + (" Silnik momwire nad ziemią „Sommerfeld” jest dużo wolniejszy." if p["silnik"] == "momwire" and p["ziemia"] == "sommerfeld" else ""))
        opis = f"{silnik.SILNIKI[p['silnik']]}, {silnik.ZIEMIE[p['ziemia']]}"

        def po(w, blad):
            if self._jest(self.okno_rez):
                self.b_rez.config(text="Szukaj")
            if blad:
                return self._rez_info(blad, True)
            f, z, zera = silnik.scal_pasy(w)
            self._rez = dict(nazwa=a.nazwa, f=f, z=z, zera=zera, z0=z0, opis=opis)
            self._rez_rysuj()
            self._rez_info(f"{a.nazwa}: {opis}. Rezonansów: {len(zera)}. " + " ".join(uw))
        if self._w_tle(zad, po, postep) and self._jest(self.okno_rez):
            self.b_rez.config(text="Przerwij")

    def _rez_rysuj(self):
        if not self._jest(self.okno_rez):
            return
        f, r, t = self.fig_rez, self._rez, self.tab_rez
        f.clear()
        t.delete(*t.get_children())
        self._rez_wart = []
        if not r:
            f.text(.5, .5, "Naciśnij „Szukaj”.", ha="center", va="center", color=SZARY, fontsize=11)
            return self.pl_rez.draw_idle()
        fs, z, z0 = r["f"], r["z"], r["z0"]
        x, y = f.subplots(2, 1, sharex=True)
        s = np.minimum(silnik.swr(z, z0), 9999)
        x.plot(fs, s, color="#2a78d6", lw=1.6)
        x.set_yscale("log")
        x.set_ylim(1, min(1000, max(5, s.max() * 1.2)))
        x.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([1, 2, 3, 5, 10, 30, 100, 300, 1000]))
        x.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        x.yaxis.set_major_formatter(lambda v, _: przec(v))
        x.set_ylabel(f"SWR ({przec(z0)} Ω)", color=SZARY, fontsize=9)
        y.plot(fs, z.real, color="#2a78d6", lw=1.6, label="R")
        y.plot(fs, z.imag, color="#eb6834", lw=1.4, ls="--", label="X")
        y.axhline(0, color=SZARY, lw=.7)
        y.set_yscale("symlog", linthresh=100)
        y.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([-1e4, -1e3, -100, -50, 0, 50, 100, 1e3, 1e4]))
        y.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        y.yaxis.set_major_formatter(lambda v, _: pl(v, 0))
        y.set_ylabel("R, X [Ω]", color=SZARY, fontsize=9)
        y.set_xlabel("Częstotliwość [MHz]", color=SZARY, fontsize=9)
        y.xaxis.set_major_formatter(lambda v, _: przec(round(v, 4)))
        for q in (x, y):
            for n, a, b in ZAKRESY:
                if b >= fs[0] and a <= fs[-1]:
                    q.axvspan(max(a, fs[0]), min(b, fs[-1]), color="#ffe9a8", lw=0, zorder=0)
            self._osie(q)
            q.set_xlim(fs[0], fs[-1])
        for a, zz, typ in r["zera"]:
            y.plot(a, 0, "v" if typ == "szeregowy" else "^", color="#1baf7a" if typ == "szeregowy" else "#8b5fd3", ms=7, zorder=5)
        y.legend(fontsize=8, frameon=False, loc="upper right")
        f.suptitle(f"{r['nazwa']}: {r['opis']}", fontsize=9, color=TEKST)
        W = [(a, "rezonans " + typ, zz, float(silnik.swr(zz, z0))) for a, zz, typ in r["zera"]]
        W += [(a, "najmniejszy SWR", None, q) for a, q in silnik.minima_swr(fs, z, z0)]
        for i, (a, typ, zz, q) in enumerate(sorted(W, key=lambda w: w[0])):
            self._rez_wart.append(a)
            t.insert("", "end", iid=str(i), text=pl(a, 3), values=(typ, om(zz) if zz is not None else "", pl(q, 2) if q < 100 else ">100", pasmo(a)))
        self.pl_rez.draw_idle()

    def _rez_kursor(self, e):
        r = self._rez
        if not r or not e.inaxes or not r["f"][0] <= e.xdata <= r["f"][-1]:
            return self.op_rk.config(text="")
        z = complex(np.interp(e.xdata, r["f"], r["z"].real), np.interp(e.xdata, r["f"], r["z"].imag))
        s = float(silnik.swr(z, r["z0"]))
        self.op_rk.config(text=f"Kursor: {pl(e.xdata, 3)} MHz, {om(z)}, SWR {pl(s, 2) if s < 100 else '>100'}  {pasmo(e.xdata)}")

    def _rez_uzyj(self):
        s = self.tab_rez.selection()
        if not s:
            return self._rez_info("Zaznacz wiersz tabeli.", True)
        self.v_f.set(przec(round(self._rez_wart[int(s[0])], 4)))
        self._rez_info("Częstotliwość wpisano w głównym oknie. Dotyczy wszystkich anten. Naciśnij „Oblicz”.")

    # --------------------------------------------------- karta budowy PDF
    def _cewka_opis(self, q, f):
        """Nawoj cewki z modelu, gdy obciazenie jest sama cewka (bez kondensatora)."""
        d = q.rlc or {}
        return ["Cewka z modelu: " + self._nawoj_opis(d["L"], f)] if (d.get("L") or 0) > 0 and not d.get("C") else []

    @staticmethod
    def _pdf_rury(m, D, E):
        """Lista rur do ciecia, gdy elementy sa zlozone z sekcji o roznej srednicy."""
        W = wymiary.wsuwane(D)
        if not W:
            return []
        zak = None
        try:                            # zakladki zapisuje kreator w komentarzu pliku
            with open(m.plik, encoding="cp1250", errors="replace") as fh:
                q = re.search(r"SEKCJE zakladka: promiennik ([\d.]+) mm, radiale ([\d.]+) mm", fh.read())
            zak = q and (float(q[1]) / 1000, float(q[2]) / 1000)
        except OSError:
            pass
        t = ["Rury do cięcia" + (" (z zakładką, którą rura wchodzi w grubszą):" if zak else " (dodaj zakładkę, którą rura wchodzi w grubszą; w pliku jej nie zapisano):")]
        for e in E:
            x = zak[1 if e["nazwa"].startswith("Radiale") else 0] if zak and e["nr"][0] in W else 0.0
            if e["r"] > 0:
                t.append(f"średnica {przec(round(e['r'] * 2000, 2))} mm: {len(e['nr'])} szt. po {przec(round(e['dl'] + x, 4))} m" + (f" (w tym zakładka {przec(round(x * 1000, 1))} mm)" if x else ""))
        return t

    def _pdf_dane(self, a):
        r, m, z0 = a.wynik, a.m, self._dop_par()[0]
        pw, zm = m.pierwotne, a.glowna.zmiany
        D = wymiary.zastosuj(pw["druty"], pw["porty"], pw["uziem"], zm or {})
        E, duzy = wymiary.elementy(dict(pw, druty=D))
        lit = [chr(65 + i) if i < 26 else str(i) for i in range(len(E))]
        fi = lambda x: przec(round(x * 2000, 2)) + " mm" if x > 0 else "izolator" if x == 0 else "stopniowana"
        el = [(l, e["nazwa"], len(e["nr"]), przec(round(e["dl"], 4)) + " m", fi(e["r"])) for l, e in zip(lit, E)]
        sumy = {}
        for p, q, x in D:
            sumy[x] = sumy.get(x, 0) + math.dist(p, q)
        rury = self._pdf_rury(m, D, E)
        mat = [f"{'Rura lub drut o średnicy ' + fi(x) if x > 0 else 'Izolatory' if x == 0 else 'Rura stopniowana (średnice w pliku anteny)'}: razem {pl(L, 2)} m" for x, L in sorted(sumy.items(), reverse=True)]
        z = complex(r["Z"][0])
        s = float(silnik.swr(z, z0))
        wyn = [("Częstotliwość", f"{przec(round(r['f'], 4))} MHz"), ("Zysk maksymalny", f"{pl(r['max'], 2)} dBi ({pl(r['max'] - 2.15, 2)} dBd)"),
               ("Kąt wzniesienia maksimum", f"{kat(r['elew'])}°" + (" (wiele równorzędnych kierunków)" if r["pierscien"] else ""))]
        wyn += [("Promieniowanie", f"dookólne, różnica {pl(r['zmiennosc'], 2)} dB")] if r["zmiennosc"] < .5 else [("Kierunek i przód/tył", f"azymut {kat(r['azym'])}°, {pl(r['fb'], 1)} dB")]
        wyn += [("Impedancja na zaciskach", om(z)), (f"SWR względem {przec(z0)} Ω bez dopasowania", pl(s, 2) if s < 100 else ">100")]
        if r["ziemia"] != "wolna":
            wyn += [("Wysokość zasilania / czubka nad ziemią", ("–" if r["zas"] is None else pl(r["zas"], 2) + " m") + f" / {pl(r['czubek'], 2)} m")]
        W = self._dop_wylicz(a)
        w = next((q for q in W if q[0] == getattr(a, "dop", None)), None) or W[self._dop_domyslny(W)]
        dop = [("Układ: " + w[0], True)] + [(t.strip(), False) for t in self._dop_opis(a, w)] + [("Inny układ wybierzesz w oknie „Dopasowanie…”, potem zapisz kartę jeszcze raz.", False)]
        ost = (["WYNIK NIEKOMPLETNY: program nie uwzględnił części pliku anteny (niżej)."] if m.niepelny else []) + [*m.ostrzezenia, *r["uwagi"]] + ([f"Silniki NEC2 i momwire różnią się w impedancji o {pl(100 * q, 0)} %."] if (q := self._roznica(a.glowna)) and q > .05 else [])
        (ph, g), (kt, gp), _, (az, el_), _ = self._ciecia_w(a)
        kr = (a.swr[0], a.swr[1], z0, w[7] if w[1] else None) if a.swr and not self._nieaktualna(a, True) else None
        if not kr:
            ost.append("Brak wykresu SWR: przed zapisem karty naciśnij „Policz SWR”.")
        bud = ["Obliczenia nie obejmują masztu, odciągów, kabla, budynków ani innych anten. Zmierz gotową antenę i dostrój ją na miejscu.",
               "Zrób promiennik o 2–3 % dłuższy i skracaj go po trochu, mierząc analizatorem.",
               "Tuż pod zasilaniem załóż dławik na kablu, żeby prąd nie płynął po zewnętrznej stronie ekranu.",
               "Elementy dopasowania umieść przy zaciskach anteny i zabezpiecz przed wodą. Kondensatory i izolację dobierz na napięcie szczytowe z zapasem.",
               "Przy nadawaniu w pobliżu ludzi zachowaj bezpieczną odległość. Moc i zysk muszą być zgodne z przepisami."]
        P = [np.array(d.p1) + (np.array(d.p2) - np.array(d.p1)) * (x - .5) / d.seg for q in m.zrodla for w_, x, _ in q.czlony[:1] if w_ != "V" for d in [m.druty[w_]]]
        return dict(tytul=(m.tytul or a.nazwa)[:80], stopka=f"{self.title()}, {datetime.date.today():%d.%m.%Y}, plik {os.path.basename(m.plik)}. Wynik obliczeń, bez gwarancji.",
                    warunki=self._opis_warunkow([a]).replace("\n", ", "), wynik=wyn, ostrzezenia=ost, elementy=el or [("", "Model ma zbyt wiele drutów na tabelę", "", "", "")],
                    litery=[(l, e["nr"][0]) for l, e in zip(lit, E)] if len(E) <= 26 else [], druty=D, zrodla=[tuple(map(float, p)) for p in P],
                    wspolrzedne=[(i, *(przec(round(x, 4) + 0.0).replace("-", "−") for x in (*p, *q)), fi(x)[:-3] if x > 0 else fi(x)) for i, (p, q, x) in enumerate(D[:120], 1)],
                    materialy=rury or mat, obciazenia=[t for q in m.obciazenia[:20] for t in ["W modelu: " + q.opis] + self._cewka_opis(q, r["f"])], dopasowanie=dop, zmiany=m.zmiany,
                    przekroje=((ph, g), (kt, gp), f"Poziom, wzniesienie {kat(el_)}°", f"Pion, azymut {kat(az)}°", self.v_jedn.get()), swr=kr, budowa=bud)

    def zapisz_pdf(self):
        a = self.wybrana()
        if not a or not a.wynik:
            return self._stan("Karta budowy: zaznacz antenę i najpierw naciśnij „Oblicz”.", True)
        if self._nieaktualna(a):
            return self._stan("Karta budowy: ustawienia zmieniono po obliczeniach. Naciśnij „Oblicz”, potem zapisz kartę.", True)
        try:
            d = self._pdf_dane(a)
        except (ValueError, czytniki.BladPliku) as e:
            return self._stan(str(e), True)
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialdir=self.folder,
                                         initialfile=os.path.splitext(os.path.basename(a.m.plik))[0] + "_karta_budowy.pdf")
        if not p:
            return
        try:
            karta_pdf.zapisz(p, d)
        except OSError as e:
            return self._stan(f"Nie zapisano karty: {opis_os(e)}. Jeśli plik jest otwarty, zamknij go albo wybierz inną nazwę.", True)
        self._stan("Zapisano: " + p + ("" if d["swr"] else "\nKarta nie ma wykresu SWR. Aby go dodać, naciśnij „Policz SWR” i zapisz ją ponownie."))
