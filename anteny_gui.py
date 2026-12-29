# -*- coding: utf-8 -*-
"""AntenyNEC 0.4.9_RC2 - porownywarka charakterystyk anten z plikow MMANA-GAL, NEC/4nec2 i EZNEC.

Copyright (C) 2026 Robert Goryl EI6KD
Licencja: GNU GPL w wersji 3, bez gwarancji. Warunki: LICENCJA.txt i LICENSE.txt.
"""
import concurrent.futures as cf
import multiprocessing as mp
import os
import sys
import textwrap
import tkinter as tk
from concurrent.futures.process import BrokenProcessPool
from tkinter import filedialog, messagebox, ttk

WERSJA = "0.4.9_RC2"
WYDANIE = "wersja testowa dla użytkowników"
AUTO, KOL_POM = "automatycznie", ["#111111", "#8c8c8c", "#8b0000", "#1f3a5f"]
PR_WID, PR_KRZ = ["Rysunek anteny", "Wykres wzdłuż przewodu"], ["prąd", "napięcie", "prąd i napięcie"]
PR_CALE, PR_KAT = "cała antena (promienniki i przeciwwagi)", (12, -60)
PR_WSZ, PR_PROM, WART = "wszystkie widoczne", "promienniki", ["skuteczne", "szczytowe"]
GEO = ["wszystkie widoczne, obok siebie", "wszystkie widoczne, razem"]
JAK_MMANA = "jak MMANA"
MSC = ["przy antenie", "przy nadajniku (za kablem)"]
CEL = [("X = 0 (rezonans)", "X"), ("najmniejszy SWR", "SWR")]
SIL = [("NEC2", "nec2"), ("momwire", "momwire"), ("oba (porównanie)", "oba")]

try:
    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.patches
    import matplotlib.ticker
    import numpy as np
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    from matplotlib.figure import Figure
except ImportError as _e:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror("AntenyNEC", f"Brakuje biblioteki: {_e.name}\n\nUruchom program plikiem uruchom.bat, który ją zainstaluje.")
    sys.exit(1)

import logging
logging.getLogger("matplotlib.axes._base").setLevel(logging.ERROR)       # nieszkodliwy komunikat o proporcjach rysunku
import czytniki
import kabel
import pomiar
import prady
import silnik
import waznosc
import wymiary
from narzedzia_gui import Narzedzia, odczyt_pasma, opis_pasma
from wspolne import SIATKA, SZARY, TEKST, TLO, kat, liczba, om, opis_os, pl, przec
from zgloszenie import Zgloszenie

KOLORY = ["#2a78d6", "#eb6834", "#1baf7a", "#8b5fd3", "#c9a100", "#d4477f", "#0f8f9e", "#7a5a3a"]
ZIEMIE = [("jak w pliku", None), ("wolna przestrzeń", "wolna"), ("idealna", "idealna"),
          ("rzeczywista (jak MMANA)", "mininec"), ("rzeczywista (Sommerfeld)", "sommerfeld")]
WYS = [("jak w pliku", "plik"), ("podnieś (− opuść) o [m]", "dodaj"), ("czubek na [m]", "czubek"), ("punkt zasilania na [m]", "zas"), ("najniższy punkt na [m]", "dol")]
WSPOLNA = "wspólna (okno główne)"
DBD = 2.15              # zysk dipola polfalowego w wolnej przestrzeni [dBi]
POLE = [("całkowite", "c"), ("pionowe (V)", "v"), ("poziome (H)", "h")]


PLIK_POMOCY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pomoc.txt")
SKALE = ["automatyczna", "liniowa", "logarytmiczna"]
STOPNIE = [1.5, 2, 3, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]        # gorne granice skali SWR
SWR_MAX = 9999.0
PION_GLEBOKO = 60       # skala automatyczna karty Pion: najwyzej tyle dB ponizej maksimum; glebiej sa juz tylko teoretyczne zera
SMITH_CALY = (-1.16, 1.16, -1.16, 1.16)       # zakres calego wykresu Smitha


class Antena:
    def __init__(self, model, kolor):
        self.m, self.kolor = model, kolor
        self.widoczna, self.wynik, self.blad, self.swr = True, None, None, None
        self.podpis_swr = self.war_swr = None      # ustawienia i warunki wykresu SWR
        self.gest = None                           # podzial wybrany automatycznie
        self.podpis, self.zbiez = None, None       # ustawienia, dla ktorych policzono wynik; test zbieznosci
        self._nazwa = os.path.basename(model.plik)
        self.zmiany = None                         # zmienione wymiary (wymiary.py); plik zostaje bez zmian
        self._kr = None                            # krzywa SWR przeliczona przez kabel
        self.dsw = None                            # uklad dopasowania przeniesiony na karte SWR (Dopasowana)
        self.rodzic = self.drugi = None            # „oba silniki”: drugi = ta sama antena policzona silnikiem momwire
        self.ls = "-"
        self.wys = None                            # wlasna wysokosc: (tryb z WYS, tekst liczby); None = wspolna z okna glownego
        self._baza = None
        self.zgoda = None                          # pominiete czesci pliku, na ktorych pominiecie zgodzil sie uzytkownik

    @property
    def niepelna(self):
        return bool(self.glowna.m.niepelny)

    @property
    def nazwa(self):
        a = self.glowna
        return ("mw: " if self.rodzic else "") + ("[niepełny] " if a.niepelna else "") + ("[zm.] " if a.zmiany else "") + a._nazwa

    def wysokosci(self):
        """Dol, zasilanie i czubek modelu bez podniesienia. Liczone raz dla danej tresci pliku, zeby zmiana podzialu
        na segmenty nie przesuwala anteny."""
        a = self.glowna
        k = getattr(a.m, "czas", None), a.m.f, repr(a.zmiany)
        if a._baza is None or a._baza[0] != k:
            a._baza = k, a.m.wys or czytniki.wysokosci(a.m)
        return a._baza[1]

    def zrob_drugi(self):
        """Blizniak anteny na wynik silnika momwire: ciemniejszy kolor, kreski, przedrostek „mw:”."""
        if self.drugi is None:
            d = self.drugi = Antena(self.m, "#" + "".join(f"{int(int(self.kolor[i:i + 2], 16) * .55):02x}" for i in (1, 3, 5)))
            d.rodzic, d.ls = self, "--"
        self.drugi.m = self.m
        return self.drugi

    @property
    def glowna(self):
        return self.rodzic or self


def suma_pliku(plik):
    import hashlib
    try:
        with open(plik, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return ""


def wersja_biblioteki(s):
    from importlib import metadata
    n = "momwire" if s == "momwire" else "PyNEC"
    try:
        return f"{n} {metadata.version(n)}"
    except metadata.PackageNotFoundError:
        return n


def rodzina(L):
    """Anteny z listy razem z blizniakami policzonymi drugim silnikiem."""
    return [b for a in L for b in (a, a.drugi) if b]


class Okno(Narzedzia, Zgloszenie, tk.Tk):
    PROGRAM = "AntenyNEC " + WERSJA

    def __init__(self, pliki=()):
        super().__init__()
        self.title(self.PROGRAM + (f" – wersja testowa, działa do {waznosc.data()}" if waznosc.WAZNA_DO else ""))
        self._zgl_start()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1400, sw - 40)}x{min(880, sh - 120)}+10+10")
        self.minsize(1000, 640)
        self.anteny, self.zadania, self.pula, self.folder = [], {}, None, os.path.expanduser("~")
        self.kolejka, self._blad, self._po_char = [], None, None
        self.pomiary = []
        self.okno_wym = self.okno_kab = self._wym_a = self._stroi = None
        self.v_msc, self.v_kt, self.v_kd = tk.StringVar(value=MSC[0]), tk.StringVar(value=next(iter(kabel.KABLE))), tk.StringVar()
        self.v_kz, self.v_kv, self.v_kl, self.v_kf, self.v_kp = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        self.v_kk, self.v_ks = [tk.StringVar() for _ in range(3)], tk.StringVar()
        self._kabel_typ()
        self._narz_start()
        self._menu()
        self._lewy()
        self._prawy()
        self._stan("Dodaj pliki .maa, .nec lub .ez, potem naciśnij „Oblicz”.")
        self.protocol("WM_DELETE_WINDOW", self.zamknij)
        self.report_callback_exception = self._wyjatek
        if pliki:
            self.dodaj(pliki)
        self.rysuj()

    # ---------------------------------------------------------------- budowa
    def _menu(self):
        self.b_usp = []         # przyciski „Usuń pomiar” na kartach SWR i Smitha
        b = tk.Menu(self)
        p = tk.Menu(b, tearoff=0)
        p.add_command(label="Nowa antena (kreator)…", accelerator="Ctrl+N", command=self.okno_kreatora)
        p.add_command(label="Dodaj pliki…", accelerator="Ctrl+O", command=self.dodaj)
        p.add_command(label="Dodaj pomiar .s1p…", command=self.dodaj_pomiar)
        p.add_command(label="Usuń pomiary z wykresów", command=self.usun_pomiary)
        p.add_command(label="Zapisz wykres PNG…", accelerator="Ctrl+S", command=self.zapisz_png)
        p.add_command(label="Zapisz dane wykresu CSV…", command=self.zapisz_csv)
        p.add_command(label="Zapisz dane i uwagi do pliku TXT…", command=self.zapisz_opis)
        p.add_command(label="Zapisz zaznaczoną antenę jako .nec…", command=self.zapisz_nec)
        p.add_command(label="Zapisz zaznaczoną antenę jako .maa…", command=self.zapisz_maa)
        p.add_command(label="Karta budowy PDF…", command=self.zapisz_pdf)
        p.add_separator()
        p.add_command(label="Zakończ", command=self.zamknij)
        b.add_cascade(label="Plik", menu=p)
        t = tk.Menu(b, tearoff=0)
        t.add_command(label="Wymiary i strojenie…", command=self.okno_wymiary)
        t.add_command(label="Wysokości anten…", command=self.okno_wysokosci)
        t.add_command(label="Kabel zasilający…", command=self.okno_kabla)
        t.add_command(label="Dopasowanie…", command=self.okno_dopasowania)
        t.add_command(label="Szukanie rezonansów…", command=self.okno_rezonansow)
        b.add_cascade(label="Antena", menu=t)
        t = tk.Menu(b, tearoff=0)
        t.add_command(label="Test zbieżności widocznych anten", command=self.licz_zbieznosc)
        t.add_command(label="Policz oboma silnikami", command=self.policz_oboma)
        t.add_command(label="Test silnika na antenach wzorcowych", command=self.licz_wzorzec)
        b.add_cascade(label="Dokładność", menu=t)
        h = tk.Menu(b, tearoff=0)
        h.add_command(label="Pomoc (cały program)", command=self.pomoc)
        h.add_command(label="Pomoc do tej karty", accelerator="F1", command=self.pomoc_karty)
        h.add_separator()
        h.add_command(label="Zgłoś błąd lub pomysł…", command=self.okno_zgloszenia)
        h.add_command(label="O programie", command=self.o_programie)
        b.add_cascade(label="Pomoc", menu=h)
        self.config(menu=b)
        self.bind("<Control-o>", lambda e: self.dodaj())
        self.bind("<Control-n>", lambda e: self.okno_kreatora())
        self.bind("<Control-s>", lambda e: self.zapisz_png())
        self.bind("<F5>", lambda e: self.oblicz())
        self.bind("<F1>", lambda e: self.pomoc_karty())

    def _lewy(self):
        L = ttk.Frame(self, padding=8)
        L.pack(side="left", fill="y")
        r = ttk.Frame(L)
        r.pack(fill="x")
        ttk.Button(r, text="Nowa…", width=7, command=self.okno_kreatora).pack(side="left", padx=(0, 4))
        ttk.Button(r, text="Dodaj pliki…", command=self.dodaj).pack(side="left")
        ttk.Button(r, text="Usuń", width=6, command=self.usun).pack(side="left", padx=4)
        self.b_wym = ttk.Button(r, text="Wymiary…", command=self.okno_wymiary)
        self.b_wym.pack(side="left")
        self.b_licz = ttk.Button(r, text="Oblicz (F5)", command=self.oblicz)
        self.b_licz.pack(side="right")

        kol = (("w", "", 26), ("n", "Antena", 150), ("g", "Maks. dBi", 70), ("e", "Kąt", 50), ("k", "→ dBi", 54), ("d", "→ dBd", 56), ("s", "SWR", 48))
        fr = ttk.Frame(L)
        fr.pack(fill="both", expand=True, pady=(8, 4))
        self.lista = ttk.Treeview(fr, columns=[k[0] for k in kol], show="headings", height=3, selectmode="browse")
        for k, t, s in kol:
            self.lista.heading(k, text=t)
            self.lista.column(k, width=s, anchor="w" if k == "n" else "center", stretch=k == "n")
        sb = ttk.Scrollbar(fr, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=sb.set)
        self.lista.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.lista.bind("<Button-1>", self._klik)
        self.lista.bind("<<TreeviewSelect>>", lambda e: (self.rysuj(), self._wym_odswiez()))
        self.lista.bind("<Delete>", lambda e: self.usun())
        ttk.Label(L, text="☑ = widoczna na wykresie.  → = zysk w kierunku z suwaków.", foreground=SZARY).pack(anchor="w")

        o = ttk.LabelFrame(L, text="Obliczenia (po zmianie naciśnij Oblicz)", padding=8)
        o.pack(fill="x", pady=(8, 4))
        self.v_f, self.v_z, self.v_eps, self.v_sig = tk.StringVar(), tk.StringVar(value=ZIEMIE[0][0]), tk.StringVar(), tk.StringVar()
        self.v_wt, self.v_h, self.v_seg, self.v_agt = tk.StringVar(value=WYS[0][0]), tk.StringVar(value="0"), tk.StringVar(value="90"), tk.BooleanVar(value=True)
        self.v_sk = tk.BooleanVar(value=True)

        def wiersz(rodzic, i, t, w):
            ttk.Label(rodzic, text=t).grid(row=i, column=0, sticky="w", pady=2)
            w.grid(row=i, column=1, columnspan=2, sticky="ew", padx=(8, 0), pady=2)
        self.b_wys = ttk.Button(o, text="Osobno…", command=self.okno_wysokosci, width=11)
        self.okno_wys, self._wys_pola, self.v_krok = None, [], tk.StringVar(value="0,5")
        self.cb_f = ttk.Combobox(o, textvariable=self.v_f, width=12, postcommand=self._lista_f)
        wiersz(o, 0, "Częstotliwość [MHz]", self.cb_f)
        wiersz(o, 1, "Ziemia", ttk.Combobox(o, textvariable=self.v_z, values=[z[0] for z in ZIEMIE], state="readonly", width=24))
        wiersz(o, 2, "Grunt εr", ttk.Entry(o, textvariable=self.v_eps, width=12))
        wiersz(o, 3, "Grunt σ [mS/m]", ttk.Entry(o, textvariable=self.v_sig, width=12))
        ttk.Label(o, text="Wysokość").grid(row=4, column=0, sticky="w", pady=2)
        ttk.Combobox(o, textvariable=self.v_wt, values=[z[0] for z in WYS], state="readonly", width=15).grid(row=4, column=1, sticky="ew", padx=(8, 4))
        g = ttk.Frame(o)
        g.grid(row=4, column=2, sticky="ew")
        ttk.Entry(g, textvariable=self.v_h, width=7).pack(side="left")
        self.b_wys.pack(in_=g, side="left", padx=(4, 0))
        self.b_wys.lift()
        wiersz(o, 5, "Segmentów na falę (.maa)", ttk.Combobox(o, textvariable=self.v_seg, values=["60", "90", "180", JAK_MMANA, AUTO], width=12))
        self.v_sil = tk.StringVar(value=SIL[0][0])
        wiersz(o, 6, "Silnik obliczeń", ttk.Combobox(o, textvariable=self.v_sil, values=[z[0] for z in SIL], state="readonly", width=12))
        ttk.Checkbutton(o, text="Popraw zysk testem średniego zysku (AGT)", variable=self.v_agt).grid(row=7, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ttk.Checkbutton(o, text="NEC2: koryguj skoki średnicy rur (Leeson)", variable=self.v_sk).grid(row=8, column=0, columnspan=3, sticky="w")
        ttk.Label(o, text="Puste pole = wartość z pliku.", foreground=SZARY).grid(row=9, column=0, columnspan=3, sticky="w")
        o.columnconfigure(1, weight=1)

        w = ttk.LabelFrame(L, text="Widok (działa od razu)", padding=8)
        w.pack(fill="x", pady=4)
        self.v_pole, self.v_z0, self.v_dol = tk.StringVar(value=POLE[0][0]), tk.StringVar(value="50"), tk.StringVar(value="30")
        wiersz(w, 2, "Pole", ttk.Combobox(w, textvariable=self.v_pole, values=[z[0] for z in POLE], state="readonly", width=14))
        self.v_jedn = tk.StringVar(value="dBi")
        wiersz(w, 5, "Jednostka wykresów", ttk.Combobox(w, textvariable=self.v_jedn, values=["dBi", "dBd"], state="readonly", width=14))
        wiersz(w, 3, "SWR względem [Ω]", ttk.Entry(w, textvariable=self.v_z0, width=12))
        wiersz(w, 4, "Zakres wykresu [dB]", ttk.Entry(w, textvariable=self.v_dol, width=12))
        w.columnconfigure(1, weight=1)
        for v in (self.v_f, self.v_z, self.v_eps, self.v_sig, self.v_wt, self.v_h, self.v_seg, self.v_agt, self.v_sk, self.v_sil):
            v.trace_add("write", lambda *a: self._sprawdz_aktualnosc())
        for v in (self.v_pole, self.v_z0, self.v_dol, self.v_jedn):
            v.trace_add("write", lambda *a: self._odswiez_potem())

        self.stan = ttk.Label(L, text="", wraplength=390, justify="left")
        self.stan.pack(side="bottom", fill="x", pady=(6, 0), before=L.winfo_children()[0])       # zawsze widoczny; zmniejsza sie lista
        self.b_oba = ttk.Button(L, text="Policz oboma silnikami i porównaj", command=self.policz_oboma)
        self.pasek = ttk.Progressbar(L, mode="determinate")
        self._opoz = None

    def _prawy(self):
        P = ttk.Frame(self)
        P.pack(side="right", fill="both", expand=True, padx=(0, 8), pady=8)
        self.baner = tk.Label(P, text="Ustawienia obliczeń zmieniono. Wykres pokazuje poprzednie warunki – naciśnij „Oblicz”.",
                              bg="#ffe9a8", fg="#3a2c00", pady=5)
        k = self.ramka_k = ttk.LabelFrame(P, text="Kierunek przekroju – przesuń suwak albo kliknij wykres", padding=(8, 4))
        k.pack(fill="x", pady=(0, 6))
        self.v_az, self.v_el = tk.StringVar(value="0"), tk.StringVar(value="0")
        self.v_azs, self.v_els = tk.DoubleVar(value=0), tk.DoubleVar(value=0)
        self.v_auto = tk.BooleanVar(value=True)
        self._cicho = False
        for i, (nap, opis, vs, vt, lo, hi) in enumerate((
                ("Azymut", "dookoła (0° = oś X) → wykres PION", self.v_azs, self.v_az, 0, 359),
                ("Kąt wzniesienia", "0° = horyzont → wykres POZIOM", self.v_els, self.v_el, -90, 90))):
            ttk.Label(k, text=nap).grid(row=i, column=0, sticky="w")
            sk = ttk.Scale(k, from_=lo, to=hi, variable=vs, command=lambda x, a=vs, b=vt: self._suwak(a, b))
            sk.grid(row=i, column=1, sticky="ew", padx=6)
            en = ttk.Entry(k, textvariable=vt, width=7, justify="right")
            en.grid(row=i, column=2)
            en.bind("<Return>", lambda e, a=vs, b=vt, lo=lo, hi=hi: self._wpis(a, b, lo, hi))
            en.bind("<FocusOut>", lambda e, a=vs, b=vt, lo=lo, hi=hi: self._wpis(a, b, lo, hi))
            ttk.Label(k, text="°  " + opis, foreground=SZARY).grid(row=i, column=3, sticky="w")
        k.columnconfigure(1, weight=1, minsize=150)
        ttk.Checkbutton(k, text="Automatycznie: kierunek maksimum każdej anteny", variable=self.v_auto, command=self._auto).grid(
            row=2, column=0, columnspan=3, sticky="w")
        ttk.Button(k, text="Co to znaczy?", command=lambda: self.pomoc("Kierunek przekroju")).grid(row=2, column=3, sticky="e")
        self.info_k = ttk.Label(k, text="", foreground=TEKST)
        self.info_k.grid(row=3, column=0, columnspan=4, sticky="w")
        self.karty = ttk.Notebook(P)
        self.karty.pack(fill="both", expand=True)
        self.fig, self.plotno = {}, {}
        for k, t in (("char", "Charakterystyki"), ("pion", "Pion – skala prosta"), ("geo", "Geometria"), ("swr", "SWR"), ("smith", "Wykres Smitha"), ("prady", "Prądy")):
            r = ttk.Frame(self.karty)
            self.karty.add(r, text=t)
            if k == "swr":
                g = ttk.Frame(r, padding=6)
                g.pack(fill="x")
                self.v_f1, self.v_f2, self.v_fn = tk.StringVar(), tk.StringVar(), tk.StringVar(value="41")
                for t2, v in (("Od [MHz]", self.v_f1), ("Do [MHz]", self.v_f2), ("Punktów", self.v_fn)):
                    ttk.Label(g, text=t2).pack(side="left", padx=(0, 4))
                    ttk.Entry(g, textvariable=v, width=7).pack(side="left", padx=(0, 6))
                self.b_zal = [ttk.Button(g, text="Zalecane: 41", command=lambda: self.v_fn.set(self._zalecane()))]
                self.b_zal[0].pack(side="left", padx=(0, 6))
                for v in (self.v_f1, self.v_f2):
                    v.trace_add("write", lambda *a: self._pokaz_zalecane())
                self.b_swr = ttk.Button(g, text="Policz SWR widocznych anten", command=self.licz_swr)
                self.b_swr.pack(side="left")
                g = ttk.Frame(r, padding=(6, 0, 6, 4))
                g.pack(fill="x")
                self.v_skala, self.v_smax = tk.StringVar(value=SKALE[0]), tk.StringVar(value="auto")
                self.sw_lo, self.sw_f, self.sw_z, self._sw_osie, self._sw_tlo, self._sw_czeka = 1.0, None, None, None, None, None
                for t2, v, w2, sz, st in (("Skala SWR", self.v_skala, SKALE, 13, "readonly"), ("SWR do", self.v_smax, ["auto", "2", "3", "5", "10", "20", "50", "100", "1000", "10000"], 7, "normal")):
                    ttk.Label(g, text=t2).pack(side="left", padx=(0, 4))
                    cb = ttk.Combobox(g, textvariable=v, values=w2, width=sz, state=st)
                    cb.pack(side="left", padx=(0, 10))
                    cb.bind("<<ComboboxSelected>>", self._swr_pole)
                    cb.bind("<Return>", self._swr_pole)
                ttk.Button(g, text="Pokaż całość", command=self._swr_calosc).pack(side="left")
                ttk.Button(g, text="Dopasowanie…", command=self.okno_dopasowania).pack(side="left", padx=(8, 0))
                g = ttk.Frame(r, padding=(6, 0, 6, 4))
                g.pack(fill="x")
                self._przyciski_pomiaru(g)
                g = ttk.Frame(r, padding=(6, 0, 6, 4))
                g.pack(fill="x")
                ttk.Label(g, text="Pasmo dla SWR do").pack(side="left", padx=(0, 4))
                self._pole_prog(g)
                self.b_pas = ttk.Button(g, text="Policz pasmo", command=self.licz_pasmo)
                self.b_pas.pack(side="left", padx=(0, 6))
                self.v_dbez = tk.BooleanVar(value=True)
                self.c_dbez = ttk.Checkbutton(g, text="Także bez dopasowania", variable=self.v_dbez, command=self.rysuj, state="disabled")
                self.c_dbez.pack(side="left")
                self.b_udop = ttk.Button(g, text="Usuń dopasowanie", command=self.dop_usun, state="disabled")
                self.b_udop.pack(side="left", padx=(4, 0))
                t = self.tab_pas = ttk.Treeview(r, columns=("s", "f", "r", "x", "p", "b"), height=1, selectmode="none")
                for c, n, sz in (("#0", "Krzywa", 78), ("s", "Min. SWR", 58), ("f", "przy MHz", 58), ("r", "Rs [Ω]", 42), ("x", "Xs [Ω]", 42), ("p", "Pasmo [MHz]", 98), ("b", "Szerokość", 104)):
                    t.heading(c, text=n)
                    t.column(c, width=sz, minwidth=30, stretch=c == "#0", anchor="w" if c == "#0" else "center")
                self.info_swr = ttk.Label(r, text="", foreground=SZARY, padding=(6, 0))
                self.info_swr.pack(fill="x")
            if k == "pion":
                g = ttk.Frame(r, padding=6)
                g.pack(fill="x")
                self.v_pmin, self.pi_gora, self._pi_os = tk.StringVar(value="auto"), None, None
                self._pi_tlo = self._pi_czeka = None
                ttk.Label(g, text="Zysk od").pack(side="left", padx=(0, 4))
                cb = ttk.Combobox(g, textvariable=self.v_pmin, values=["auto", "-10", "-20", "-30", "-40", "-60", "-80", "-125"], width=7)
                cb.pack(side="left", padx=(0, 10))
                cb.bind("<<ComboboxSelected>>", self._pion_pole)
                cb.bind("<Return>", self._pion_pole)
                ttk.Button(g, text="Pokaż całość", command=self._pion_calosc).pack(side="left")
                self.info_pi = ttk.Label(g, text="", foreground=SZARY)
                self.info_pi.pack(side="left", padx=10)
            if k == "geo":
                g = ttk.Frame(r, padding=6)
                g.pack(fill="x")
                self.geo_tryb, self.geo_kat, self.v_geo = 0, (30, -60), tk.StringVar(value=GEO[0])
                ttk.Label(g, text="Pokaż").pack(side="left", padx=(0, 4))
                self.cb_geo = ttk.Combobox(g, textvariable=self.v_geo, values=GEO, state="readonly", width=44)
                self.cb_geo.pack(side="left")
                self.cb_geo.bind("<<ComboboxSelected>>", self._geo_wybor)
            if k == "prady":
                g = ttk.Frame(r, padding=(6, 6, 6, 2))
                g.pack(fill="x")
                self.v_prw, self.v_prk, self.v_prt = tk.StringVar(value=PR_WID[0]), tk.StringVar(value=PR_KRZ[0]), tk.BooleanVar(value=True)
                self.pr_kat, self.pr_zoom, self.pr_wys, self._pr_wcis, self._pr_pkt = PR_KAT, (1.0, 0.0, 0.0), 1.0, None, []
                self.pr_zazn = self._pr_klucz = self._pr_wasko = None
                for t2, v, w2, sz in (("Widok", self.v_prw, PR_WID, 23), ("Krzywa", self.v_prk, PR_KRZ, 14)):
                    ttk.Label(g, text=t2).pack(side="left", padx=(0, 4))
                    cb = ttk.Combobox(g, textvariable=v, values=w2, state="readonly", width=sz)
                    cb.pack(side="left", padx=(0, 10))
                    cb.bind("<<ComboboxSelected>>", lambda e: self.rysuj())
                self.cb_prk = cb
                ttk.Checkbutton(g, text="Tabela segmentów", variable=self.v_prt, command=self.rysuj).pack(side="left")
                g = ttk.Frame(r, padding=(6, 0, 6, 2))
                g.pack(fill="x")
                self.v_moc, self.v_rms, self.v_pra, self.v_prz = tk.StringVar(value="100"), tk.StringVar(value=WART[0]), tk.StringVar(value=PR_WSZ), tk.StringVar(value=PR_PROM)
                self.pr_jedna, self.pr_nr, self.pr_czyje, self._pr_linie = False, -1, None, []
                self._pr_osie = self._pr_tlo = self._pr_czeka = None
                ttk.Label(g, text="Moc [W]").pack(side="left", padx=(0, 4))
                ttk.Entry(g, textvariable=self.v_moc, width=7).pack(side="left", padx=(0, 10))
                ttk.Label(g, text="Wartości").pack(side="left", padx=(0, 4))
                ttk.Combobox(g, textvariable=self.v_rms, values=WART, state="readonly", width=11).pack(side="left")
                ttk.Button(g, text="Pokaż całość", command=self._pr_calosc).pack(side="left", padx=10)
                for v in (self.v_moc, self.v_rms):
                    v.trace_add("write", lambda *a: self._odswiez_potem())
                g = ttk.Frame(r, padding=(6, 0, 6, 4))
                g.pack(fill="x")
                ttk.Label(g, text="Antena").pack(side="left", padx=(0, 4))
                self.cb_pra = ttk.Combobox(g, textvariable=self.v_pra, values=[PR_WSZ], state="readonly", width=24)
                self.cb_pra.pack(side="left", padx=(0, 10))
                ttk.Label(g, text="Przewód").pack(side="left", padx=(0, 4))
                self.cb_prz = ttk.Combobox(g, textvariable=self.v_prz, values=[PR_PROM], state="disabled", width=24)
                self.cb_prz.pack(side="left", fill="x", expand=True)
                for cb in (self.cb_pra, self.cb_prz):
                    cb.bind("<<ComboboxSelected>>", self._pr_zmiana)
                self.info_pr = ttk.Label(r, text="", foreground=SZARY, padding=(6, 0))
                self.info_pr.pack(fill="x")
                t = self.ramka_pt = ttk.Frame(r, padding=(6, 2, 0, 0))
                self.op_pt = ttk.Label(t, text="", foreground=TEKST)
                self.op_pt.pack(fill="x")
                sb = ttk.Scrollbar(t)
                sb.pack(side="right", fill="y")
                self.tab_pr = ttk.Treeview(t, columns=("s", "I", "fi", "U", "fu"), selectmode="extended", height=5, yscrollcommand=sb.set)
                sb.config(command=self.tab_pr.yview)
                for c, n, sz in (("#0", "Drut / segment", 118), ("s", "Poł. [m]", 56), ("I", "I [A]", 58), ("fi", "Faza I", 50), ("U", "U [V]", 54), ("fu", "Faza U", 50)):
                    self.tab_pr.heading(c, text=n)
                    self.tab_pr.column(c, width=sz, minwidth=40, stretch=False, anchor="w" if c == "#0" else "e")
                self.tab_pr.tag_configure("p", font=("Segoe UI", 9, "bold"), background="#eeede8")
                self.tab_pr.tag_configure("z", foreground="#b02a2a")
                self.tab_pr.pack(fill="both", expand=True)
                self.tab_pr.bind("<<TreeviewSelect>>", self._pt_wybor)
                r.bind("<Configure>", lambda e: self._odswiez_potem() if self._pr_wasko is not None and (self.karty.winfo_width() < 760) != self._pr_wasko else None)
                self.tab_pr.bind("<Control-c>", self._pt_kopiuj)
                self.tab_pr.bind("<Control-a>", lambda e: self.tab_pr.selection_set([i for p in self.tab_pr.get_children() for i in self.tab_pr.get_children(p)]) or "break")
            if k == "smith":            # te same pola i te same dane co na karcie SWR
                g = ttk.Frame(r, padding=6)
                g.pack(fill="x")
                for t2, v in (("Od", self.v_f1), ("Do [MHz]", self.v_f2), ("Punktów", self.v_fn)):
                    ttk.Label(g, text=t2).pack(side="left", padx=(0, 4))
                    ttk.Entry(g, textvariable=v, width=7).pack(side="left", padx=(0, 8))
                self.b_zal.append(ttk.Button(g, text="Zalecane: 41", command=lambda: self.v_fn.set(self._zalecane())))
                self.b_zal[1].pack(side="left", padx=(0, 6))
                ttk.Button(g, text="Policz SWR", command=self.licz_swr).pack(side="left")
                g = ttk.Frame(r, padding=(6, 0, 6, 4))
                g.pack(fill="x")
                self._przyciski_pomiaru(g)
                ttk.Button(g, text="Pokaż całość", command=self._sm_calosc).pack(side="left", padx=6)
                self.sm_lim, self._sm_os, self._sm_tlo, self._sm_czeka = SMITH_CALY, None, None, None
                self.info_sm = ttk.Label(r, text="", foreground=SZARY, padding=(6, 0))
                self.info_sm.pack(fill="x")
            f = Figure(facecolor=TLO, layout="constrained")
            c = FigureCanvasTkAgg(f, master=r)
            tb = NavigationToolbar2Tk(c, r, pack_toolbar=False)
            tb.update()
            tb.pack(side="bottom", fill="x")
            c.get_tk_widget().pack(fill="both", expand=True)
            self.fig[k], self.plotno[k] = f, c
            if k == "swr":
                c.mpl_connect("scroll_event", self._swr_kolko)
                c.mpl_connect("draw_event", self._swr_tlo)
                c.mpl_connect("motion_notify_event", self._swr_ruch)
                c.mpl_connect("figure_leave_event", self._swr_ruch)
                c.mpl_connect("button_press_event", lambda e: self._swr_calosc() if e.dblclick and e.inaxes else None)
            if k == "smith":
                c.mpl_connect("scroll_event", self._sm_kolko)
                c.mpl_connect("draw_event", self._sm_zapamietaj)
                c.mpl_connect("motion_notify_event", self._sm_ruch)
                c.mpl_connect("figure_leave_event", self._sm_ruch)
                c.mpl_connect("button_press_event", lambda e: self._sm_calosc() if e.dblclick and e.inaxes else None)
            if k == "pion":
                c.mpl_connect("scroll_event", self._pion_kolko)
                c.mpl_connect("draw_event", self._pion_tlo)
                c.mpl_connect("motion_notify_event", self._pion_ruch)
                c.mpl_connect("figure_leave_event", self._pion_ruch)
            if k == "prady":
                c.mpl_connect("draw_event", self._pr_zapamietaj)
                c.mpl_connect("motion_notify_event", self._pr_ruch)
                c.mpl_connect("figure_leave_event", self._pr_ruch)
                c.mpl_connect("scroll_event", self._pr_kolko)
                c.mpl_connect("button_press_event", self._pr_wcisnij)
                c.mpl_connect("button_release_event", self._pr_pusc)
            if k == "char":
                self._ch_osie = self._ch_tlo = self._ch_czeka = None
                self._ch_dane = []
                c.mpl_connect("draw_event", self._char_tlo)
                c.mpl_connect("motion_notify_event", self._char_ruch)
                c.mpl_connect("figure_leave_event", self._char_ruch)
            if k == "geo":
                c.mpl_connect("button_release_event", self._geo_obrot)
            if k in ("char", "pion"):
                c.mpl_connect("button_press_event", lambda e, k=k, tb=tb: self._klik_wykres(e, k, tb))
        r = ttk.Frame(self.karty)
        self.karty.add(r, text="Dane i uwagi")
        self.txt = tk.Text(r, wrap="word", font=("Consolas", 10), padx=10, pady=10, relief="flat")
        sb = ttk.Scrollbar(r, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)
        self.karty.bind("<<NotebookTabChanged>>", lambda e: (self.rysuj(), self._sprawdz_aktualnosc()))
        self._szer = None
        self.karty.bind("<Configure>", self._nowa_szerokosc)

    # --------------------------------------------------------------- pomocne
    def _stan(self, t, blad=False):
        if blad and t:
            self._notuj(t)
        self.stan.config(text=t, foreground="#b3261e" if blad else TEKST)

    def _wyjatek(self, typ, w, tb):
        import traceback
        traceback.print_exception(typ, w, tb)
        self._notuj_wyjatek(typ, w, tb)
        self._stan(f"Nieoczekiwany błąd: {w}\nZgłoś go: menu Pomoc > „Zgłoś błąd lub pomysł…”.", True)

    def _nowa_szerokosc(self, e):
        """Legenda charakterystyk jest przycinana do szerokosci okna, wiec po jej zmianie trzeba ja zrobic od nowa."""
        if self._szer is None or abs(e.width - self._szer) > 20:
            stara, self._szer = self._szer, e.width
            if stara and self._karta() in ("char", "pion"):
                self._odswiez_potem()

    def _odswiez_potem(self, ms=350):
        if self._opoz:
            self.after_cancel(self._opoz)
        self._opoz = self.after(ms, self.rysuj)

    # ------------------------------------------------- kierunek przekroju
    def _suwak(self, vs, vt):
        if self._cicho:
            return
        x = round(vs.get())
        self._cicho = True
        vs.set(x)                       # suwak i pole pokazuja dokladnie to, co jest liczone
        self._cicho = False
        vt.set(f"{x:g}")
        self.v_auto.set(False)
        self._odswiez_potem(40)

    def _wpis(self, vs, vt, lo, hi):
        try:
            x = liczba(vt.get(), "Kąt", -360 if lo == 0 else lo, 360 if lo == 0 else hi)
        except ValueError as e:
            self._stan(str(e), True)
            vt.set(f"{vs.get():g}")
            return
        x = x % 360 if lo == 0 else x
        if abs(x - vs.get()) > 1e-6:
            self._cicho = True
            vs.set(x)
            self._cicho = False
            vt.set(f"{x:g}")
            self.v_auto.set(False)
            self._odswiez_potem(40)

    def _auto(self):
        self._odswiez_potem(10)

    @staticmethod
    def _kat_z_pionu(x, y):
        """Kat na kole PION -> (wzniesienie, czy lewa polowa)."""
        t = (np.degrees(x) + 180) % 360 - 180
        return (float(t), False) if abs(t) <= 90 else (float(180 - t if t > 0 else -180 - t), True)

    def _klik_wykres(self, e, karta, tb):
        """Klikniecie wykresu ustawia suwak kierunku."""
        if e.button != 1 or e.inaxes is None or str(getattr(tb, "mode", "")) or not self._gotowe():
            return
        az, el = self.v_azs.get(), self.v_els.get()
        if karta == "pion":
            el = e.xdata
        elif e.inaxes is self.fig["char"].axes[0]:
            az = np.degrees(e.xdata) % 360
        else:
            el, lewa = self._kat_z_pionu(e.xdata, e.ydata)
            if lewa:
                az = (az + 180) % 360
        self._cicho = True
        self.v_azs.set(round(az) % 360)
        self.v_els.set(round(el))
        self._cicho = False
        self.v_az.set(f"{self.v_azs.get():g}")
        self.v_el.set(f"{self.v_els.get():g}")
        self.v_auto.set(False)
        self._odswiez_potem(10)

    def _opisz_kursor(self, ax, rodzaj):
        """Zrozumialy opis kursora zamiast 'theta=..., r=...'."""
        def opis(x, y):
            j = self.v_jedn.get()
            if rodzaj == "poziom":
                k = f"azymut {pl(np.degrees(x) % 360, 0)}°"
            else:
                k = f"wzniesienie {pl(x if rodzaj == 'prosty' else self._kat_z_pionu(x, y)[0], 0)}°"
            return f"Kursor: {k}, poziom {pl(y, 1)} {j}  (kliknij, aby ustawić kierunek)"
        ax.format_coord = opis

    def _off(self):
        return DBD if self.v_jedn.get() == "dBd" else 0.0

    def _pokaz_kierunek(self):
        """W trybie automatycznym suwaki stoja na maksimum zaznaczonej anteny."""
        a = self.wybrana()
        if self.v_auto.get() and a and a.wynik:
            self._cicho = True
            self.v_azs.set(round(a.wynik["azym"], 1))
            self.v_els.set(round(a.wynik["elew"], 1))        # tyle, ile widac w polu: samo wyjscie z pola nic nie zmienia
            self.v_az.set(f"{a.wynik['azym']:g}")
            self.v_el.set(f"{a.wynik['elew']:.1f}")
            self._cicho = False
        L = self._gotowe()
        if not L:
            self.info_k.config(text="")
            return
        el = self.v_els.get()
        t = []
        if not self.v_auto.get():
            az = np.arange(0, 360, 2.0)
            sp = [(float(np.ptp(g)), a.nazwa) for a in L for g in [silnik.zysk_w(a.wynik, el, az, dict(POLE)[self.v_pole.get()])] if np.isfinite(g).all()]
            if el < 0 and any(a.wynik["ziemia"] != "wolna" for a in L):
                t.append("Pod horyzontem nad ziemią nie ma promieniowania: do kątów ujemnych wybierz wolną przestrzeń.")
        else:
            sp = [(a.wynik["zmiennosc"], a.nazwa) for a in L]
        if sp:
            m, kto = max(sp)
            t.append("Anteny są dookólne: zmiana azymutu prawie nic nie zmienia (do " + pl(m, 1) + " dB). Zmieniaj kąt wzniesienia." if m < 0.5
                     else f"Zysk zależy od azymutu, najbardziej: {kto} (różnica dookoła {pl(min(m, 99), 1)} dB).")
        self.info_k.config(text=" ".join(t))

    def _nieaktualna(self, a, swr=False):
        """Czy narysowany wynik (albo krzywa SWR) policzono dla innych ustawien lub innej tresci pliku."""
        if not (a.swr if swr else a.wynik or a.blad):
            return False
        try:
            return (a.podpis_swr if swr else a.podpis) != self._podpis(a, swr)
        except ValueError:
            return True

    def _sprawdz_aktualnosc(self):
        """Zolty pasek dotyczy tylko tego, co widac na otwartej karcie."""
        if self._karta() in ("swr", "smith"):
            zle = any(self._nieaktualna(a, True) for a in self._swr_dane())
            t = "Ustawienia obliczeń zmieniono. Krzywe SWR pokazują poprzednie warunki – naciśnij „Oblicz” albo „Policz SWR”."
        else:
            zle = any(self._nieaktualna(a) for a in rodzina(self.anteny))
            t = "Ustawienia obliczeń zmieniono. Wykres pokazuje poprzednie warunki – naciśnij „Oblicz”."
        if zle and not self.zadania:
            self.baner.config(text=t)
            self.baner.pack(fill="x", pady=(0, 6), before=self.ramka_k)
        else:
            self.baner.pack_forget()
        self._wys_opisy()

    def _podpis(self, a, swr=False):
        p = self._parametry(a)
        p["czas_pliku"] = getattr(a.m, "czas", None)        # tresc pliku mogla sie zmienic miedzy obliczeniami
        if swr:                 # os wykresu SWR sama pokazuje czestotliwosc, a AGT nie ma na niego wplywu
            p.pop("f")
            return tuple(sorted(p.items(), key=lambda x: x[0])) + (self._gestosc(),)
        return tuple(sorted(p.items(), key=lambda x: x[0])) + (self._gestosc(), self.v_agt.get())

    def wybrana(self):
        s = self.lista.selection()
        return self.anteny[int(s[0])] if s and int(s[0]) < len(self.anteny) else (self.anteny[0] if self.anteny else None)

    def _tabela(self, zaznacz=None):
        zaznacz = zaznacz if zaznacz is not None else (self.lista.selection() or ("0",))[0]
        self.lista.delete(*self.lista.get_children())
        try:
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            z0 = 50.0
        for i, a in enumerate(self.anteny):
            r = a.wynik
            if a.blad:
                w = ("błąd", "", "", "", "")
            elif r:
                s = float(silnik.swr(np.array(r["Z"][0]), z0))
                w = (pl(r["max"], 2), pl(r["elew"], 1) + "°" + ("*" if r["pierscien"] else ""), "", "", pl(s, 2) if s < 100 else ">100")
            else:
                w = ("–", "–", "–", "–", "–")
            self.lista.insert("", "end", iid=str(i), values=("☑" if a.widoczna else "☐", a.nazwa, *w), tags=(f"k{i}",))
            self.lista.tag_configure(f"k{i}", foreground=a.kolor)
        if self.lista.exists(zaznacz):
            self.lista.selection_set(zaznacz)
        self._wys_odswiez()

    def _klik(self, e):
        if self.lista.identify_column(e.x) == "#1":
            i = self.lista.identify_row(e.y)
            if i:
                self.anteny[int(i)].widoczna ^= True
                self._tabela(i)
                self._sprawdz_aktualnosc()
                return "break"

    # ----------------------------------------------------------------- pliki
    def _folder_anten(self):
        """Dopoki nic nie otwarto, okno wyboru pokazuje przyklady dolaczone do programu."""
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "przyklady")
        return p if self.folder == os.path.expanduser("~") and os.path.isdir(p) else self.folder

    def dodaj(self, pliki=None):
        if pliki is None:
            pliki = filedialog.askopenfilenames(parent=self, title="Wybierz pliki anten", initialdir=self._folder_anten(), filetypes=[
                ("Pliki anten", "*.maa *.MAA *.nec *.NEC *.inp *.ez *.EZ *.s1p *.s2p"), ("MMANA-GAL", "*.maa"), ("NEC / 4nec2", "*.nec *.inp"),
                ("EZNEC", "*.ez"), ("Pomiar z analizatora", "*.s1p *.s2p"), ("Wszystkie pliki", "*.*")])
        bledy, dod = [], 0
        pom = [p for p in pliki or () if p.lower().endswith((".s1p", ".s2p"))]
        if pom:
            self.dodaj_pomiar(pom)
        for p in pliki or ():
            if p in pom:
                continue
            if len(self.anteny) >= len(KOLORY):
                bledy.append(f"Można porównać najwyżej {len(KOLORY)} anten naraz.")
                break
            try:
                m = self._wczytaj(p, self._gestosc())
            except (czytniki.BladPliku, OSError, ValueError) as e:
                bledy.append(f"{os.path.basename(p)}:\n{e}")
                continue
            except Exception as e:
                bledy.append(f"{os.path.basename(p)}:\nnieoczekiwany błąd czytnika: {e!r}")
                continue
            uzyte = {a.kolor for a in self.anteny}
            a = Antena(m, next(k for k in KOLORY if k not in uzyte))
            n, i = a._nazwa, 2
            while a._nazwa in {b._nazwa for b in self.anteny}:        # ten sam plik drugi raz, np. na innej wysokosci
                a._nazwa, i = f"{n} ({i})", i + 1
            self.anteny.append(a)
            self.folder, dod = os.path.dirname(os.path.abspath(p)), dod + 1
        if dod:
            self._tabela(str(len(self.anteny) - 1))
            ost = sum(len(a.m.ostrzezenia) for a in self.anteny)
            self._stan(f"Wczytano plików: {dod}. Naciśnij „Oblicz”." + (f"\nOstrzeżeń: {ost} – zobacz kartę „Dane i uwagi”." if ost else ""))
            self.rysuj()
        if bledy:
            messagebox.showerror("Nie wszystkie pliki wczytano", "\n\n".join(bledy), parent=self)

    def _przyciski_pomiaru(self, g):
        """„Dodaj pomiar…” i „Usuń pomiar” z lista wczytanych plikow; te same na kartach SWR i Wykres Smitha."""
        ttk.Button(g, text="Dodaj pomiar…", command=self.dodaj_pomiar).pack(side="left", padx=(0, 4))
        b = ttk.Menubutton(g, text="Usuń pomiar", state="disabled")
        m = b["menu"] = tk.Menu(b, tearoff=0)

        def lista():
            m.delete(0, "end")
            for q in self.pomiary:
                m.add_command(label=q.nazwa, foreground=q.kolor, command=lambda q=q: self.usun_pomiar(q))
            if len(self.pomiary) > 1:
                m.add_separator()
                m.add_command(label="Wszystkie pomiary", command=self.usun_pomiary)
        m.config(postcommand=lista)
        b.pack(side="left")
        self.b_usp.append(b)
        ttk.Label(g, text="Pokaż").pack(side="left", padx=(12, 4))
        cb = ttk.Combobox(g, textvariable=self.v_msc, values=MSC, state="readonly", width=25)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", self._miejsce)
        ttk.Button(g, text="Kabel…", command=self.okno_kabla, width=8).pack(side="left", padx=(4, 0))

    def _po_zmianie_pomiarow(self):
        self.sw_f, self.sw_z, self.sm_lim = None, None, SMITH_CALY
        for b in self.b_usp:
            b.config(state="normal" if self.pomiary else "disabled")
        self.rysuj()

    def usun_pomiar(self, q):
        if q in self.pomiary:
            self.pomiary.remove(q)
            self._po_zmianie_pomiarow()
            self._stan(f"Usunięto z wykresów pomiar {q.nazwa}. Plik pozostał na dysku.")

    def dodaj_pomiar(self, pliki=None):
        """Wczytuje pomiary z analizatora na karty SWR i Wykres Smitha."""
        if pliki is None:
            pliki = filedialog.askopenfilenames(parent=self, title="Wybierz pomiar z analizatora", initialdir=self.folder, filetypes=[
                ("Touchstone", "*.s1p *.S1P *.s2p *.S2P"), ("Wszystkie pliki", "*.*")])
        bledy, dod = [], 0
        for p in pliki or ():
            if len(self.pomiary) >= len(KOL_POM):
                bledy.append(f"Można pokazać najwyżej {len(KOL_POM)} pomiary naraz. Usuń poprzednie.")
                break
            try:
                q = pomiar.wczytaj(p)
            except (czytniki.BladPliku, OSError, ValueError) as e:
                bledy.append(f"{os.path.basename(p)}:\n{opis_os(e) if isinstance(e, OSError) else e}")
                continue
            q.kolor = next(k for k in KOL_POM if k not in {x.kolor for x in self.pomiary})
            self.pomiary.append(q)
            self.folder, dod = os.path.dirname(os.path.abspath(p)), dod + 1
        if dod:
            if self._karta() not in ("swr", "smith"):
                self.karty.select(list(self.fig).index("swr"))
            self._po_zmianie_pomiarow()
            uw = sum(len(q.uwagi) for q in self.pomiary)
            self._stan(f"Wczytano pomiarów: {dod}." + (" Są uwagi do pomiaru – zobacz kartę „Dane i uwagi”." if uw else ""))
        if bledy:
            messagebox.showerror("Nie wszystkie pomiary wczytano", "\n\n".join(bledy), parent=self)

    def usun_pomiary(self):
        if not self.pomiary:
            return self._stan("Na wykresach nie ma pomiarów.")
        self.pomiary = []
        self._po_zmianie_pomiarow()
        self._stan("Usunięto pomiary z wykresów. Pliki pozostały na dysku.")

    def usun(self):
        a = self.wybrana()
        if self.zadania:
            return self._stan("Trwają obliczenia. Poczekaj na koniec albo naciśnij „Przerwij”.", True)
        if a:
            if self._stroi and self._stroi[1] is a:
                self.przerwij()
            self.anteny.remove(a)
            self._tabela("0")
            self.rysuj()
            self._wym_odswiez()
            self._sprawdz_aktualnosc()

    def _gestosc(self):
        if self.v_seg.get().strip().lower().endswith("mmana"):
            return "mmana"
        if self.v_seg.get().strip().lower() == AUTO:
            return "auto"
        return int(liczba(self.v_seg.get() or 90, "Segmentów na falę", 10, 400))

    # ------------------------------------------------------------- obliczenia
    def _parametry(self, a):
        m = a.m
        p = dict(f=liczba(self.v_f.get(), "Częstotliwość", 0.1, 30000) if self.v_f.get().strip() else m.f)
        p["ziemia"] = dict(ZIEMIE)[self.v_z.get()] or m.ziemia
        p["eps"] = liczba(self.v_eps.get(), "Grunt εr", 1, 100) if self.v_eps.get().strip() else m.eps
        p["sigma"] = liczba(self.v_sig.get(), "Grunt σ", 0, 10000) / 1000 if self.v_sig.get().strip() else m.sigma
        p["h"] = 0.0 if p["ziemia"] == "wolna" else self._podniesienie(a)
        p["silnik"] = dict(SIL)[self.v_sil.get()]
        p["skoki"] = self.v_sk.get()
        p["zmiany"] = a.glowna.zmiany
        return p

    def _tryb_wys(self, a):
        """(tryb, tekst liczby) obowiazujace dla anteny: wlasne albo z okna glownego."""
        return a.glowna.wys or (dict(WYS)[self.v_wt.get()], self.v_h.get())

    def _podniesienie(self, a):
        """O ile metrow przesunac model w gore (ujemne = w dol)."""
        a = a.glowna
        tryb, t = self._tryb_wys(a)
        if tryb == "plik":
            return a.m.wysokosc
        x = liczba(t.strip() or 0, "Wysokość" + (f" anteny {a.nazwa}" if a.wys else ""), -1000, 10000)
        if tryb == "dodaj":
            return a.m.wysokosc + x
        w = a.wysokosci()
        if w[tryb] is None:
            raise ValueError(f"{a.nazwa}: nie da się ustawić wysokości punktu zasilania ({w['opis']}). Wybierz dla tej anteny inny sposób.")
        return x - w[tryb]

    # ---------------------------------------------------- okno „Wysokości anten”
    def okno_wysokosci(self):
        """Wysokosc kazdej anteny osobno. Okno nie blokuje programu."""
        if self.okno_wys and self.okno_wys.winfo_exists():
            self.okno_wys.lift()
            return self.okno_wys.focus_set()
        o = self.okno_wys = tk.Toplevel(self)
        o.title("Wysokości anten")
        o.transient(self)
        o.resizable(False, False)
        o.geometry(f"+{self.winfo_rootx() + 60}+{self.winfo_rooty() + 80}")
        ttk.Label(o, text="Każda antena może mieć własną wysokość. Po zmianie naciśnij „Oblicz”. Wysokości są w metrach nad ziemią.", padding=(10, 10, 10, 4)).pack(anchor="w")
        self.ramka_wys = ttk.Frame(o, padding=(10, 0))
        self.ramka_wys.pack(fill="x")
        g = ttk.Frame(o, padding=10)
        g.pack(fill="x")
        ttk.Label(g, text="Krok ▲▼ [m]").pack(side="left")
        ttk.Entry(g, textvariable=self.v_krok, width=6).pack(side="left", padx=(4, 12))
        ttk.Button(g, text="Wszystkie: wspólna", command=self._wys_wspolna).pack(side="left")
        ttk.Button(g, text="Zamknij", command=o.destroy).pack(side="right")
        ttk.Button(g, text="Oblicz", command=self.oblicz).pack(side="right", padx=6)
        self.info_wys = ttk.Label(o, text="", foreground="#b02a2a", padding=(10, 0, 10, 8), wraplength=820, justify="left")
        self.info_wys.pack(anchor="w")
        o.bind("<Escape>", lambda e: o.destroy())
        o.bind("<F5>", lambda e: self.oblicz())
        self._wys_pola = []
        self._wys_odswiez()

    def _wys_odswiez(self):
        """Wiersze okna wysokosci; budowane od nowa tylko po zmianie listy anten."""
        if not (self.okno_wys and self.okno_wys.winfo_exists()):
            self._wys_pola = []
            return self._wys_opisy()
        if [q["a"] for q in self._wys_pola] != self.anteny or not self.anteny:
            r, self._wys_pola = self.ramka_wys, []
            for d in r.winfo_children():
                d.destroy()
            if not self.anteny:
                ttk.Label(r, text="Lista anten jest pusta.", foreground=SZARY).grid(row=0, column=0)
            else:
                for k, t in enumerate(("Antena", "Sposób", "Wartość [m]", "", "Najniższy punkt", "Zasilanie", "Czubek")):
                    ttk.Label(r, text=t, foreground=SZARY).grid(row=0, column=k, sticky="w" if k < 3 else "e", padx=4, pady=(4, 2))
            for i, a in enumerate(self.anteny, 1):
                q = dict(a=a, t=tk.StringVar(), x=tk.StringVar(), cicho=False)
                n = a.nazwa if len(a.nazwa) <= 36 else a.nazwa[:35] + "…"
                ttk.Label(r, text=f"{i}: {n}", foreground=a.kolor).grid(row=i, column=0, sticky="w", padx=4, pady=3)
                q["cb"] = ttk.Combobox(r, textvariable=q["t"], values=[WSPOLNA] + [w[0] for w in WYS], state="readonly", width=25)
                q["cb"].grid(row=i, column=1, padx=4)
                q["en"] = ttk.Entry(r, textvariable=q["x"], width=9, justify="right")
                q["en"].grid(row=i, column=2, padx=4)
                g = ttk.Frame(r)
                g.grid(row=i, column=3, padx=4)
                for t, zn in (("▼", -1), ("▲", 1)):
                    ttk.Button(g, text=t, width=3, command=lambda a=a, zn=zn: self._wys_krok(a, zn)).pack(side="left")
                q["l"] = [ttk.Label(r, text="", width=w, anchor="e") for w in (15, 10, 9)]
                for k, l in enumerate(q["l"], 4):
                    l.grid(row=i, column=k, padx=4, sticky="e")
                self._wys_pola.append(q)
                self._wys_pokaz(q)
                q["t"].trace_add("write", lambda *_, q=q: self._wys_zmiana(q, True))
                q["x"].trace_add("write", lambda *_, q=q: self._wys_zmiana(q))
        self._wys_opisy()

    def _wys_pokaz(self, q):
        """Przepisuje ustawienie anteny do pol, bez wywolywania zmiany."""
        q["cicho"] = True
        w = q["a"].wys
        q["t"].set({b: a for a, b in WYS}[w[0]] if w else WSPOLNA)
        q["x"].set(w[1] if w and w[0] != "plik" else "")
        q["en"].config(state="normal" if w and w[0] != "plik" else "disabled")
        q["cicho"] = False

    def _wys_zmiana(self, q, tryb=False):
        if q["cicho"]:
            return
        a, t = q["a"], dict(WYS).get(q["t"].get())
        if tryb:
            x = "0"
            if t in ("czubek", "zas", "dol", "dodaj"):      # nowy sposob zaczyna od obecnej wysokosci: antena nie skacze
                try:
                    h = self._podniesienie(a)
                    x = h - a.m.wysokosc if t == "dodaj" else (a.wysokosci()[t] or 0.0) + h
                    x = f"{round(x, 4) + 0.0:.10g}".replace(".", ",")
                except ValueError:
                    pass
            a.wys = (t, x) if t else None
            self._wys_pokaz(q)
        elif a.wys:
            a.wys = (a.wys[0], q["x"].get())
        self._wys_po_zmianie()

    def _wys_po_zmianie(self):
        self._sprawdz_aktualnosc()
        if self._karta() == "geo":
            self._odswiez_potem()

    def _wys_krok(self, a, znak):
        """Strzalki: podnosi lub opuszcza jedna antene o krok, zachowujac jej sposob ustawienia."""
        try:
            k = liczba(self.v_krok.get(), "Krok", 0.001, 1000)
            tryb, t = self._tryb_wys(a)
            x = 0.0 if tryb == "plik" else liczba(t.strip() or 0, "Wysokość", -1000, 10000)
        except ValueError as e:
            return self._wys_opisy(str(e))
        a.wys = ("dodaj" if tryb == "plik" else tryb, f"{round(x + znak * k, 4) + 0.0:.10g}".replace(".", ","))
        for q in self._wys_pola:
            if q["a"] is a:
                self._wys_pokaz(q)
        self._wys_po_zmianie()

    def _wys_wspolna(self):
        for a in self.anteny:
            a.wys = None
        for q in self._wys_pola:
            self._wys_pokaz(q)
        self._wys_po_zmianie()

    def _wys_opisy(self, blad=""):
        """Wysokosci wynikajace z ustawien, obok pol, i licznik na przycisku w oknie glownym."""
        n = sum(a.wys is not None for a in self.anteny)
        self.b_wys.config(text=f"Osobno: {n}" if n else "Osobno…")
        if not (self.okno_wys and self.okno_wys.winfo_exists()):
            return
        uw = [blad] if blad else []
        for q in self._wys_pola:
            a = q["a"]
            try:
                w, h = a.wysokosci(), self._podniesienie(a)
                wolna = (dict(ZIEMIE)[self.v_z.get()] or a.m.ziemia) == "wolna"
                for l, k in zip(q["l"], ("dol", "zas", "czubek")):
                    zle = not wolna and w[k] is not None and w[k] + h < -1e-6
                    l.config(text="–" if w[k] is None else pl(w[k] + h + 0.0, 2), foreground="#b02a2a" if zle else SZARY if wolna else TEKST)
                if wolna:
                    uw.append(f"{a.nazwa}: wolna przestrzeń, wysokość nie wpływa na wynik. Wybierz ziemię w oknie głównym.")
                elif w["dol"] + h < -1e-6:
                    uw.append(f"{a.nazwa}: najniższy punkt byłby {pl(-w['dol'] - h, 2)} m pod ziemią. Program tego nie policzy.")
            except ValueError as e:
                for l in q["l"]:
                    l.config(text="?", foreground="#b02a2a")
                uw.append(str(e))
        self.info_wys.config(text="\n".join(uw))

    # -------------------------------------------------- okno „Wymiary i strojenie”
    def okno_wymiary(self):
        """Zmiana wymiarow anteny zaznaczonej na liscie. Plik zrodlowy zostaje bez zmian."""
        if self.okno_wym and self.okno_wym.winfo_exists():
            self.okno_wym.lift()
            return self.okno_wym.focus_set()
        if not self.anteny:
            return self._stan("Najpierw dodaj antenę.", True)
        o = self.okno_wym = tk.Toplevel(self)
        o.title("Wymiary i strojenie")
        o.transient(self)
        o.geometry(f"760x{min(600, self.winfo_screenheight() - 120)}+{self.winfo_rootx() + 60}+{self.winfo_rooty() + 60}")
        o.minsize(700, 480)
        self.op_wym = ttk.Label(o, text="", padding=(10, 8, 10, 2), font=("Segoe UI", 10, "bold"))
        self.op_wym.pack(fill="x")
        ttk.Label(o, text="Zmiany działają tylko w programie, plik na dysku pozostaje taki sam. Po zmianie naciśnij „Oblicz”.", foreground=SZARY, padding=(10, 0, 10, 4)).pack(fill="x")
        d = ttk.Frame(o, padding=(10, 0, 10, 8))            # dol okna ma pierwszenstwo przed tabela
        d.pack(side="bottom", fill="x")
        self.info_wym = ttk.Label(o, text="", foreground=TEKST, padding=(10, 0, 10, 4), wraplength=720, justify="left")
        self.info_wym.pack(side="bottom", fill="x")
        for tx, k in (("Przywróć element", self._wym_cofnij), ("Przywróć wszystko", lambda: self._wym_cofnij(True)), ("Kopia do porównania", self._wym_kopia), ("Zapisz .maa…", self.zapisz_maa)):
            b = ttk.Button(d, text=tx, command=k)
            b.pack(side="left", padx=(0, 6))
        self.b_wym_maa = b
        ttk.Button(d, text="Zamknij", command=o.destroy).pack(side="right")
        ttk.Button(d, text="Oblicz", command=self.oblicz).pack(side="right", padx=6)
        s = ttk.LabelFrame(o, text="Strojenie: program sam szuka wymiaru", padding=8)
        s.pack(side="bottom", fill="x", padx=10, pady=(4, 6))
        self.v_sw, self.v_s1, self.v_s2, self.v_sc = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar(value=CEL[0][0])
        ttk.Label(s, text="Zmieniaj").pack(side="left")
        self.cb_sw = ttk.Combobox(s, textvariable=self.v_sw, state="readonly", width=14)
        self.cb_sw.pack(side="left", padx=(4, 8))
        self.cb_sw.bind("<<ComboboxSelected>>", lambda e: self._wym_zakres())
        for tx, v in (("od", self.v_s1), ("do", self.v_s2)):
            ttk.Label(s, text=tx).pack(side="left")
            ttk.Entry(s, textvariable=v, width=9, justify="right").pack(side="left", padx=(4, 8))
        ttk.Label(s, text="Cel").pack(side="left")
        ttk.Combobox(s, textvariable=self.v_sc, values=[c[0] for c in CEL], state="readonly", width=17).pack(side="left", padx=(4, 8))
        self.b_str = ttk.Button(s, text="Stroj", command=self.stroj, width=10)
        self.b_str.pack(side="right")
        e = self.ramka_wym = ttk.LabelFrame(o, text="Zaznaczony element", padding=8)
        e.pack(side="bottom", fill="x", padx=10, pady=(6, 0))
        self._wym_pola = []
        for i in range(3):
            q = dict(l=ttk.Label(e, text=""), v=tk.StringVar())
            q["e"] = ttk.Entry(e, textvariable=q["v"], width=11, justify="right")
            for z in ("<Return>", "<FocusOut>"):
                q["e"].bind(z, lambda _e: self._wym_wpis())
            self._wym_pola.append(q)
        self.v_wk = tk.StringVar(value="0,05")
        self.ramka_krok = g = ttk.Frame(e)
        ttk.Label(g, text="Krok").pack(side="left")
        ttk.Entry(g, textvariable=self.v_wk, width=7, justify="right").pack(side="left", padx=4)
        for tx, zn in (("▼", -1), ("▲", 1)):
            ttk.Button(g, text=tx, width=3, command=lambda zn=zn: self._wym_krok(zn)).pack(side="left")
        g = ttk.Frame(o, padding=(10, 0))
        g.pack(fill="x")
        self.v_wr = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Jednakowe druty zmieniaj razem (np. wszystkie radiale)", variable=self.v_wr, command=lambda: self._wym_odswiez(True)).pack(side="left")
        g = ttk.Frame(o, padding=(10, 4, 10, 0))
        g.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(g)
        sb.pack(side="right", fill="y")
        t = self.tab_wym = ttk.Treeview(g, columns=("n", "w", "b"), show="headings", height=7, selectmode="browse", yscrollcommand=sb.set)
        sb.config(command=t.yview)
        for c, tx, sz in (("n", "Element", 330), ("w", "Teraz", 190), ("b", "W pliku", 190)):
            t.heading(c, text=tx, anchor="w")
            t.column(c, width=sz, anchor="w", stretch=c == "n")
        t.tag_configure("zm", foreground="#b02a2a")
        t.pack(fill="both", expand=True)
        t.bind("<<TreeviewSelect>>", self._wym_wybor)
        o.bind("<Escape>", lambda e: o.destroy())
        o.bind("<F5>", lambda e: self.oblicz())
        o.bind("<F1>", lambda e: self.pomoc("Wymiary i strojenie"))
        self._wym_a = self._wym_kl = self._wym_biez = None
        self._wym_odswiez()

    def _wym_otwarte(self):
        return bool(self.okno_wym and self.okno_wym.winfo_exists())

    def _wym_odswiez(self, od_nowa=False):
        """Tabela elementow anteny zaznaczonej na liscie."""
        if not self._wym_otwarte():
            return
        a, t = self.wybrana(), self.tab_wym
        kl = a and (id(a), a.nazwa, repr(a.zmiany), getattr(a.m, "czas", None))
        if kl and kl == self._wym_kl and not od_nowa:      # lista odswieza sie czesto; nie wolno kasowac wpisywanej liczby
            return
        if a is not self._wym_a and self._wym_a in self.anteny:
            self._wym_wpis()                # liczba wpisana dla poprzedniej anteny
        nowa = a is not self._wym_a or od_nowa
        self._wym_kl = kl
        zazn = (t.selection() or ("",))[0] if not nowa else ""
        self._wym_a = a
        t.delete(*t.get_children())
        self._wym_el = {}
        self.b_wym_maa.config(state="normal" if a and a.m.format.startswith("MMANA") else "disabled")
        if not a:
            self.op_wym.config(text="Lista anten jest pusta.")
            return self._wym_pokaz()
        self.op_wym.config(text=a.nazwa, foreground=a.kolor)
        pw, zm = a.m.pierwotne, a.zmiany or {}
        E, duzy = wymiary.elementy(pw, self.v_wr.get())
        s = zm.get("skala") or 1.0
        for i, e in enumerate(E):
            v = zm.get("druty", {}).get(e["nr"][0], {})
            r0 = e["r"]
            opis = lambda dl, r: f"{przec(round(dl, 4))} m" + (f", r {przec(round(r * 1000, 3))} mm" if r > 0 else ", rura stopniowana" if r < 0 else "")
            self._wym_dodaj(f"d{i}", e["nazwa"], opis(v.get("dl", e["dl"] * s), v.get("r", r0)), opis(e["dl"], r0), bool(v), dict(e, rodzaj="druty", pola=[] if e["petla"] else ["dl"]))
            if r0 > 0:
                self._wym_el[f"d{i}"]["pola"].append("r")
        obc = {}
        for k, (op, q) in enumerate(pw["obc"]):         # jednakowe cewki razem, jak druty
            if q:
                kl = tuple(sorted((x, y) for x, y in q.items() if x != "wiersz")) if self.v_wr.get() else k
                obc.setdefault(kl, []).append(k)
        for i, nr in enumerate(obc.values()):
            op, q = pw["obc"][nr[0]]
            v = zm.get("obc", {}).get(nr[0], {})
            naz = "Impedancja" if q["typ"] == "Z" else "Cewka" if q["L"] and not q["C"] else "Kondensator" if q["C"] and not q["L"] else "Obwód LC"
            self._wym_dodaj(f"o{i}", f"{naz} ({'; '.join(pw['obc'][n][0].split(': ')[0] for n in nr[:3])}{'…' if len(nr) > 3 else ''})", wymiary.opis_obc({**q, **v}), wymiary.opis_obc(q), bool(v),
                            dict(rodzaj="obc", nr=nr, q=q, pola=list(wymiary.POLA[q["typ"]])))
        self._wym_dodaj("s", "Skala całej anteny (promienie bez zmian)", przec(s), "1", s != 1, dict(rodzaj="skala", nr=[], pola=["skala"]))
        if duzy:
            self._wym_info(f"Model ma ponad {wymiary.MAKS_DRUTOW} drutów. Można zmienić tylko skalę całości, cewki i kondensatory.")
        elif nowa:
            self._wym_info("")
        t.selection_set(zazn if zazn and t.exists(zazn) else t.get_children()[0])
        self._wym_pokaz()

    def _wym_dodaj(self, i, n, teraz, bylo, zm, e):
        self.tab_wym.insert("", "end", iid=i, values=(n, teraz, bylo), tags=("zm",) if zm else ())
        self._wym_el[i] = e

    def _wym_info(self, t, blad=False):
        if self._wym_otwarte():
            self.info_wym.config(text=t, foreground="#b02a2a" if blad else TEKST)

    WYM_OP = {"dl": ("Długość [m]", 1.0, 0.001), "r": ("Promień [mm]", 1e-3, 1e-6), "skala": ("Skala", 1.0, 1e-5), "L": ("L [µH]", 1e-6, 1e-9),
              "C": ("C [pF]", 1e-12, 1e-13), "Q": ("Dobroć Q", 1.0, 1.0), "R": ("R [Ω]", 1.0, 0.01), "X": ("X [Ω]", 1.0, 0.01)}

    def _wym_element(self):
        s = self.tab_wym.selection() if self._wym_otwarte() else ()
        return self._wym_el.get(s[0]) if s else None

    def _wym_wartosc(self, e, pole):
        """Obecna wartosc pola w jednostkach podstawowych."""
        zm = self._wym_a.zmiany or {}
        s = zm.get("skala") or 1.0
        if e["rodzaj"] == "skala":
            return s
        v = zm.get(e["rodzaj"], {}).get(e["nr"][0], {})
        if pole in v:
            return v[pole]
        return e["q"][pole] if e["rodzaj"] == "obc" else e["dl"] * s if pole == "dl" else e["r"]

    @staticmethod
    def _wym_t(x):
        return f"{x:.7g}".replace(".", ",")

    def _wym_wybor(self, _=None):
        if self._wym_element() is not self._wym_biez:
            self._wym_wpis()                # liczba wpisana dla poprzedniego elementu, bez Enter
            self._wym_pokaz()

    def _wym_pokaz(self):
        e = self._wym_biez = self._wym_element()
        for q in self._wym_pola:
            q["l"].grid_forget()
            q["e"].grid_forget()
            q["pole"] = None
        self.ramka_krok.grid_forget()
        P = e["pola"] if e else []
        for i, (q, p) in enumerate(zip(self._wym_pola, P)):
            op, j, _ = self.WYM_OP[p]
            q["pole"], q["st"] = p, self._wym_t(self._wym_wartosc(e, p) / j)
            q["l"].config(text=op)
            q["v"].set(q["st"])
            q["l"].grid(row=0, column=2 * i, padx=(0 if i == 0 else 10, 4))
            q["e"].grid(row=0, column=2 * i + 1)
        if P:
            self.ramka_krok.grid(row=0, column=7, padx=(16, 0))
            if getattr(self, "_wym_krok_dla", None) != P[0]:
                self._wym_krok_dla = P[0]
                self.v_wk.set({"dl": "0,05", "r": "1", "skala": "0,005", "L": "0,05", "C": "1"}.get(P[0], "1"))
        self.ramka_wym.config(text="Zaznaczony element" + ("" if P or not e else " – drut w zamkniętej pętli: zmień skalę całej anteny"))
        self.cb_sw.config(values=[self.WYM_OP[p][0] for p in P if p != "Q"])
        self.v_sw.set(self.WYM_OP[P[0]][0] if P else "")
        self.b_str.config(state="normal" if P or self._stroi else "disabled")
        self._wym_zakres()

    def _wym_pole_strojenia(self):
        return next((k for k, v in self.WYM_OP.items() if v[0] == self.v_sw.get()), None)

    def _wym_zakres(self):
        """Proponowany zakres strojenia: +-15 % obecnej wartosci."""
        e, p = self._wym_element(), self._wym_pole_strojenia()
        x = self._wym_wartosc(e, p) / self.WYM_OP[p][1] if e and p else None
        if x is None or not self._stroi:
            a, b = sorted((.85 * x, 1.15 * x)) if x else (0, 1) if x == 0 else ("", "")
            self.v_s1.set(a if a == "" else f"{a:.4g}".replace(".", ","))
            self.v_s2.set(b if b == "" else f"{b:.4g}".replace(".", ","))

    def _wym_ustaw(self, a, nowe):
        """Wprowadza zmiany, jezeli model da sie z nimi wczytac. Zwraca, czy sie udalo."""
        nowe = {k: v for k, v in ((k, {i: d for i, d in v.items() if d} if isinstance(v, dict) else v) for k, v in (nowe or {}).items()) if v and not (k == "skala" and v == 1)} or None
        try:
            ges = self._gestosc()
            m = self._wczytaj(a.m.plik, a.gest if ges == "auto" and a.gest else ges, a.wynik["f"] if a.wynik else None, nowe)
        except (czytniki.BladPliku, OSError, ValueError) as e:
            self._wym_info(opis_os(e) if isinstance(e, OSError) else str(e), True)
            return False
        a.zmiany, a.m, self._wym_kl = nowe, m, None
        i = self.lista.selection()
        self._tabela(i[0] if i else None)
        self._wym_odswiez()
        self._wym_info("")
        self._sprawdz_aktualnosc()
        self._odswiez_potem(50)
        return True

    def _wym_wpis(self):
        """Wpisane wartosci -> zmiany anteny. Wartosc rowna tej z pliku usuwa zmiane."""
        a, e = self._wym_a, self._wym_biez
        if not a or not e or not any(q["pole"] and q["v"].get().strip() != q["st"] for q in self._wym_pola):
            return
        if self.zadania or self._stroi:
            return self._wym_info("Trwają obliczenia. Wymiary można zmienić po ich zakończeniu.", True)
        nowe, ruszone = a.zmiany, False
        try:
            for q in self._wym_pola:
                p = q["pole"]
                if p is None or q["v"].get().strip() == q["st"]:
                    continue
                op, j, _ = self.WYM_OP[p]
                lo, hi = {"dl": (0.001, 10000), "r": (0.001, 1000), "skala": (0.01, 100), "X": (-1e6, 1e6)}.get(p, (0, 1e6))
                nowe, ruszone = wymiary.ustaw(nowe, e, liczba(q["v"].get(), op, lo, hi) * j) if e["rodzaj"] == "skala" else wymiary.ustaw(nowe, dict(e, pole=p), liczba(q["v"].get(), op, lo, hi) * j), True
                if e["rodzaj"] != "skala":
                    s = (nowe.get("skala") or 1.0) if p == "dl" else 1.0
                    baza = e["q"][p] if e["rodzaj"] == "obc" else e[p] * s
                    for n in e["nr"]:
                        if self._wym_t(nowe[e["rodzaj"]][n][p] / j) == self._wym_t(baza / j):
                            del nowe[e["rodzaj"]][n][p]
        except ValueError as x:
            return self._wym_info(str(x), True)
        for q in self._wym_pola:
            q["st"] = q["v"].get().strip()
        if ruszone and not self._wym_ustaw(a, nowe):
            t = self.info_wym.cget("text")
            self._wym_pokaz()
            self._wym_info(t, True)

    def _wym_krok(self, zn):
        q = self._wym_pola[0]
        if not q["pole"]:
            return
        try:
            x = liczba(q["v"].get(), self.WYM_OP[q["pole"]][0]) + zn * liczba(self.v_wk.get(), "Krok", 1e-6, 1000)
        except ValueError as e:
            return self._wym_info(str(e), True)
        q["v"].set(self._wym_t(round(x, 6)))
        self._wym_wpis()

    def _wym_cofnij(self, wszystko=False):
        a, e = self._wym_a, self._wym_element()
        if not a or not a.zmiany:
            return self._wym_info("Wymiary są takie jak w pliku.")
        if self.zadania or self._stroi:
            return self._wym_info("Trwają obliczenia. Wymiary można zmienić po ich zakończeniu.", True)
        if wszystko:
            return self._wym_ustaw(a, None)
        n = wymiary.ustaw(a.zmiany, dict(rodzaj="skala"), a.zmiany.get("skala") or 1)
        if e["rodzaj"] == "skala":
            n["skala"] = 1
        else:
            for i in e["nr"]:
                n.get(e["rodzaj"], {}).pop(i, None)
        self._wym_ustaw(a, n)

    def _wym_kopia(self):
        """Druga pozycja na liscie z ta sama antena i zmianami: mozna porownac dwa warianty na jednym wykresie."""
        a = self._wym_a
        if not a:
            return
        if self.zadania or self._stroi:
            return self._wym_info("Trwają obliczenia. Poczekaj na ich zakończenie.", True)
        n = len(self.anteny)
        self.dodaj([a.m.plik])
        if len(self.anteny) > n:
            b = self.anteny[-1]
            b.wys = a.wys
            self._wym_ustaw(b, a.zmiany)
            self._wym_info(f"Dodano {b.nazwa}. Zmieniaj teraz tę kopię, a poprzednia zostanie do porównania.")

    def stroj(self):
        """Szuka wymiaru w osobnym procesie. Ten sam przycisk przerywa."""
        if self._stroi:
            return self.przerwij()
        a, e, p = self._wym_a, self._wym_element(), self._wym_pole_strojenia()
        if not a or not e or not p:
            return self._wym_info("Zaznacz element, który program ma zmieniać.", True)
        if self.zadania or self._tlo:
            return self._wym_info("Trwają obliczenia. Poczekaj na ich zakończenie.", True)
        if self._po_terminie():
            return
        op, j, krok = self.WYM_OP[p]
        try:
            lo, hi = liczba(self.v_s1.get(), "od"), liczba(self.v_s2.get(), "do")
            if hi <= lo:
                raise ValueError("Strojenie: „do” musi być większe niż „od”.")
            if p not in ("X",) and lo < 0 or p in ("dl", "r", "skala") and lo <= 0:
                raise ValueError("Strojenie: wartość „od” musi być większa od zera.")
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
            par, ges = self._parametry(a), self._gestosc()
        except ValueError as x:
            return self._wym_info(str(x), True)
        if ges == "auto":
            ges = a.gest or (90 if a.m.format.startswith("MMANA") else "x1")
        oba = par["silnik"] == "oba"
        par["silnik"] = "nec2" if oba else par["silnik"]
        if par["ziemia"] != "wolna" and self._tryb_wys(a)[0] not in ("plik", "dodaj"):
            self._stroj_uw = " Podczas strojenia antena stała na wysokości wyliczonej dla obecnych wymiarów."
        else:
            self._stroj_uw = ""
        self._stroj_uw += " Policzono silnikiem NEC2." if oba else ""
        par.update(el=dict(rodzaj=e["rodzaj"], nr=e["nr"], pole=p), lo=lo * j, hi=hi * j, krok=min(krok, (hi - lo) * j / 50), cel=dict(CEL)[self.v_sc.get()], z0=z0)
        if self._bez_zgody([a]):
            return self._wym_info("Bez Twojej zgody program nie stroi modelu niekompletnego.", True)
        try:
            fu = self._pula().submit(silnik.zadanie, "stroj", a.m.plik, ges, par)
        except BrokenProcessPool:
            self.pula = None
            fu = self._pula().submit(silnik.zadanie, "stroj", a.m.plik, ges, par)
        self._stroi = fu, a, dict(e, pole=p), par
        self.b_str.config(text="Przerwij")
        self._wym_info("Stroję… Liczę kilkadziesiąt wariantów anteny.")
        self.after(150, self._stroj_koniec)

    def _stroj_koniec(self):
        if not self._stroi:
            return
        fu, a, e, par = self._stroi
        if not fu.done():
            return self.after(150, self._stroj_koniec)
        self._stroi = None
        if self._wym_otwarte():
            self.b_str.config(text="Stroj")
        try:
            stan, w = fu.result()
        except BrokenProcessPool:
            stan, w, self.pula = "blad", "Silnik obliczeń zakończył się awaryjnie.", None
        except Exception as x:
            stan, w = "blad", str(x) or "Strojenie przerwano."
        if stan != "ok" or a not in self.anteny:
            self._wym_info(str(w) if stan != "ok" else "", True)
            return self._stan(str(w) if stan != "ok" else "", stan != "ok")
        op, j, _ = self.WYM_OP[e["pole"]]
        x = f"{op.split(' [')[0]} {self._wym_t(round(w['x'] / j, 6))}" + (f" {op.split('[')[1][:-1]}" if "[" in op else "")
        t = f"{x}: {om(w['z'])}, SWR {pl(w['swr'], 2) if w['swr'] < 100 else '>100'} przy {przec(round(par['f'], 4))} MHz (wariantów: {w['ile']})."
        if not w["ok"]:
            return self._wym_info(f"W tym zakresie reaktancja nie przechodzi przez zero. Najbliżej: {t} Wymiarów nie zmieniono. Poszerz zakres albo wybierz inny element.", True)
        if w["brzeg"]:
            t += " To granica zakresu: poszerz go, bo lepszy wynik może leżeć dalej."
        if w["zera"] > 1:
            t += f" Rezonansów w zakresie: {w['zera']}, wybrano ten z najmniejszym SWR."
        if w["bledy"]:
            t += f" Odrzucono wariantów: {w['bledy']} (błąd silnika lub geometrii)."
        if w["zg"] is None:
            t += " Wyniku nie sprawdzono na gęstszym podziale (model jest za duży albo nie dał się policzyć)."
        else:
            d = abs(w["zg"] - w["z"]) / abs(w["z"])
            t += f" Kontrola na {w['krotnosc']}× gęstszym podziale: {om(w['zg'])}, SWR {pl(float(silnik.swr(w['zg'], par['z0'])), 2)}."
            if d > .05:
                t += " Różnica jest duża, więc wymiar jest przybliżony. " + ("Zwiększ „Segmentów na falę”" if a.m.format.startswith("MMANA") else "Wybierz podział „automatycznie”, policz antenę") + (" i nastrój ponownie." if par["silnik"] == "momwire" else " albo wybierz silnik momwire i nastrój ponownie.")
        if self._wym_ustaw(a, wymiary.ustaw(a.zmiany, e, w["x"])):
            self._wym_info(t + self._stroj_uw + " Naciśnij „Oblicz”, żeby odświeżyć wykresy.", w["brzeg"])
            self._stan("Strojenie: " + t)

    def zapisz_maa(self):
        a = self.wybrana()
        if not a:
            return self._stan("Zaznacz antenę na liście.", True)
        if not a.m.format.startswith("MMANA"):
            return self._stan("Zapis .maa jest możliwy tylko dla anten wczytanych z pliku .maa. Dla pozostałych wybierz zapis .nec.", True)
        p = filedialog.asksaveasfilename(parent=self.okno_wym if self._wym_otwarte() else self, defaultextension=".maa", filetypes=[("MMANA-GAL", "*.maa")], initialdir=self.folder,
                                         initialfile=os.path.splitext(os.path.basename(a.m.plik))[0] + "_zmieniona.maa")
        if not p:
            return
        if os.path.normcase(os.path.abspath(p)) in {os.path.normcase(os.path.abspath(b.m.plik)) for b in self.anteny}:
            t = "Wybierz inną nazwę. Program nie nadpisuje pliku źródłowego."
            self._wym_info(t, True)
            return self._stan(t, True)
        try:
            czytniki.zapisz_maa(a.m.plik, p, a.zmiany)
        except OSError as e:
            return self._stan(f"Nie zapisano pliku: {opis_os(e)}.", True)
        except (czytniki.BladPliku, ValueError) as e:
            return self._stan(str(e), True)
        self._wym_info("Zapisano: " + p)
        self._stan("Zapisano: " + p + ("\nPlik zawiera wymiary ze zmianami. Wysokość i ziemia z okna programu nie są zapisywane." if a.zmiany else ""))

    # ------------------------------------------------------ kabel zasilajacy
    def _kabel_typ(self, *_):
        """Wpisuje dane wybranego kabla do pol."""
        n = self.v_kt.get()
        if n in kabel.KABLE or n in kabel.BAZA:
            k = kabel.zrob(n, 1)
            for v, x in ((self.v_kz, k["z0"]), (self.v_kv, k["vf"]), (self.v_kl, round(kabel.tlumienie(k, 27.0), 2)), (self.v_kf, 27)):
                v.set(przec(x))
            for v, x in zip(self.v_kk, k.get("K") or ("", "", "")):
                v.set((f"{x:.7f}".rstrip("0").rstrip(".") or "0").replace(".", ",") if x != "" else "")

    def _kabel(self):
        """Kabel opisany w oknie albo None, gdy dlugosc jest pusta lub zerowa. Bledna liczba = ValueError."""
        if not self.v_kd.get().strip():
            return None
        d = liczba(self.v_kd.get(), "Długość kabla", 0, 1000)
        if not d:
            return None
        n = self.v_kt.get()
        if n not in (kabel.WLASNY, kabel.WLASNY_K):
            return kabel.zrob(n, d)
        z0, vf = liczba(self.v_kz.get(), "Impedancja kabla", 10, 1000), liczba(self.v_kv.get(), "Współczynnik skrócenia", 0.3, 1)
        if n == kabel.WLASNY_K:
            return kabel.zrob(n, d, z0, vf, K=[liczba(v.get(), f"K{i}", 0, 100) for i, v in enumerate(self.v_kk)])
        return kabel.zrob(n, d, z0, vf, liczba(self.v_kl.get(), "Tłumienie kabla", 0, 1000), liczba(self.v_kf.get(), "Częstotliwość tłumienia", 0.1, 30000))

    def _za_kablem(self):
        return self.v_msc.get() == MSC[1] and self._kabel() is not None

    def _krzywa(self, a, za=None):
        """(f, Z) krzywej modelu albo pomiaru w wybranym miejscu: przy antenie lub przy nadajniku (za = True)."""
        fs, z = a.swr
        k = self._kabel()
        za = self._za_kablem() if za is None else za
        jest = a in self.pomiary and self.v_kp.get()            # pomiar zrobiono juz przez kabel
        if not k or za == jest:
            return fs, z
        kl = repr(k), za
        if not getattr(a, "_kr", None) or a._kr[0] is not z or a._kr[1] != kl:
            fn = kabel.przy_nadajniku if za else kabel.przy_antenie
            a._kr = z, kl, np.array([fn(complex(q), float(f), k) for f, q in zip(fs, z)])
        return fs, a._kr[2]

    def _miejsce(self, *_):
        try:
            if self.v_msc.get() == MSC[1] and not self._kabel():
                self._stan("Podaj długość kabla.", True)
                self.okno_kabla()
        except ValueError as e:
            self._stan(str(e), True)
        self._kabel_zmiana()

    def _kabel_zmiana(self):
        """Nowe miejsce lub kabel: skala wykresow od nowa."""
        self.sw_z, self.sm_lim = None, SMITH_CALY
        if self._karta() in ("swr", "smith") or self._karta() == "char" and self.karty.index("current") == len(self.fig):
            self._odswiez_potem()
        self._kabel_wyniki()

    def okno_kabla(self):
        if self.okno_kab and self.okno_kab.winfo_exists():
            self.okno_kab.lift()
            return self.okno_kab.focus_set()
        o = self.okno_kab = tk.Toplevel(self)
        o.title("Kabel zasilający")
        o.transient(self)
        o.resizable(False, False)
        o.geometry(f"+{self.winfo_rootx() + 80}+{self.winfo_rooty() + 80}")
        ttk.Label(o, text="Jeden kabel dla wszystkich anten na liście. Działa od razu, bez ponownego liczenia.", padding=(10, 10, 10, 4)).pack(anchor="w")
        g = ttk.Frame(o, padding=(10, 0))
        g.pack(fill="x")
        ttk.Label(g, text="Kabel").grid(row=0, column=0, sticky="w")
        cb = ttk.Combobox(g, textvariable=self.v_kt, values=self._kable_lista(), state="readonly", width=42, height=20)
        cb.grid(row=0, column=1, padx=(6, 16), pady=2, sticky="w")
        ttk.Label(g, text="Szukaj na liście").grid(row=1, column=0, sticky="w")
        e = ttk.Entry(g, textvariable=self.v_ks, width=20)
        e.grid(row=1, column=1, padx=(6, 16), pady=2, sticky="w")
        ile = ttk.Label(g, text="", foreground=SZARY)
        ile.grid(row=1, column=1, padx=(150, 0), sticky="w")

        def szukaj(*_):
            L = self._kable_lista()
            cb.config(values=L)
            ile.config(text=f"pasuje: {len(L)}")
        e.bind("<KeyRelease>", szukaj)
        szukaj()
        ttk.Label(g, text="Długość [m]").grid(row=0, column=2, sticky="w")
        en = ttk.Entry(g, textvariable=self.v_kd, width=9, justify="right")
        en.grid(row=0, column=3, padx=(6, 0))
        self._kab_en = []
        for i, (t, v) in enumerate((("Impedancja [Ω]", self.v_kz), ("Współczynnik skrócenia", self.v_kv), ("Tłumienie [dB/100 m]", self.v_kl), ("przy [MHz]", self.v_kf))):
            ttk.Label(g, text=t).grid(row=2 + i // 2, column=2 * (i % 2), sticky="w")
            e = ttk.Entry(g, textvariable=v, width=9, justify="right")
            e.grid(row=2 + i // 2, column=2 * (i % 2) + 1, padx=(6, 16), pady=2, sticky="w")
            self._kab_en.append(e)
        q = ttk.Frame(g)
        q.grid(row=4, column=0, columnspan=4, sticky="w", pady=2)
        ttk.Label(q, text="Współczynniki strat [dB/100 stóp]").pack(side="left")
        for i, v in enumerate(self.v_kk):
            ttk.Label(q, text=f"K{i}").pack(side="left", padx=(12, 4))
            e = ttk.Entry(q, textvariable=v, width=10, justify="right")
            e.pack(side="left")
            self._kab_en.append(e)

        def typ(*_):
            self._kabel_typ()
            n = self.v_kt.get()                 # Z0, skrocenie, tlumienie, MHz, K0, K1, K2
            for i, e in enumerate(self._kab_en):
                e.config(state="normal" if n == kabel.WLASNY and i < 4 or n == kabel.WLASNY_K and (i < 2 or i > 3) else "disabled")
            self._kabel_zmiana()
        cb.bind("<<ComboboxSelected>>", typ)
        self.op_kab = ttk.Label(g, text="", foreground=SZARY, wraplength=640, justify="left")
        self.op_kab.grid(row=5, column=0, columnspan=4, sticky="w", pady=(2, 4))
        ttk.Checkbutton(o, text="Pomiary .s1p zrobiono przez ten kabel, przy nadajniku (program przeliczy je na zaciski anteny)", variable=self.v_kp, command=self._kabel_zmiana).pack(anchor="w", padx=10)
        self.txt_kab = tk.Text(o, height=9, width=92, font=("Consolas", 9), relief="flat", bg="#f3f2ee", padx=8, pady=6, state="disabled")
        self.txt_kab.pack(fill="x", padx=10, pady=8)
        g = ttk.Frame(o, padding=(10, 0, 10, 10))
        g.pack(fill="x")
        ttk.Label(g, text="Moc nadajnika bierze się z karty „Prądy”.", foreground=SZARY).pack(side="left")
        ttk.Button(g, text="Zamknij", command=o.destroy).pack(side="right")
        ttk.Button(g, text="Bez kabla", command=lambda: (self.v_kd.set(""), self.v_msc.set(MSC[0]), self._kabel_zmiana())).pack(side="right", padx=6)
        zn = [(v, v.trace_add("write", lambda *a: self._kabel_zmiana())) for v in (self.v_kd, self.v_kz, self.v_kv, self.v_kl, self.v_kf, *self.v_kk, self.v_moc)]
        o.bind("<Destroy>", lambda e: [v.trace_remove("write", i) for v, i in zn] and zn.clear() if e.widget is o else None)
        o.bind("<Escape>", lambda e: o.destroy())
        o.bind("<F1>", lambda e: self.pomoc("Kabel zasilający"))
        typ()
        en.focus_set()

    def _kable_lista(self):
        """Typy kabli zawierajace wszystkie slowa z pola „Szukaj”; wlasne sa zawsze na koncu."""
        s = self.v_ks.get().lower().split()
        return [n for n in (*kabel.KABLE, *kabel.BAZA) if all(x in n.lower() for x in s)] + [kabel.WLASNY, kabel.WLASNY_K]

    def _kabel_tabela(self, L):
        """Wiersze: antena, SWR przy antenie i przy nadajniku, straty, moc w antenie; przy czestotliwosci obliczen."""
        k, z0, W = self._kabel(), liczba(self.v_z0.get(), "SWR", 0.1, 1e5), self._moc()[1]
        t = lambda s: pl(s, 2) if s < 100 else ">100"
        w = [f"{'Antena':<27}{'SWR ant.':>9}{'SWR nad.':>9}{'strata':>10}{'w tym od SWR':>14}{'w antenie':>12}"]
        for a in L:
            z, f = complex(a.wynik["Z"][0]), a.wynik["f"]
            d, s = kabel.straty(z, f, k)
            n = a.nazwa if len(a.nazwa) <= 26 else a.nazwa[:25] + "…"
            if s is None:
                w.append(f"{n:<27}  ujemna rezystancja źródła, strat nie można podać")
                continue
            zn = kabel.przy_nadajniku(z, f, k)
            w.append(f"{n:<27}{t(float(silnik.swr(z, z0))):>9}{t(float(silnik.swr(zn, z0))):>9}{pl(s, 2) + ' dB':>10}{pl(max(s - d, 0), 2) + ' dB':>14}{pl(W * 10 ** (-s / 10), 1) + ' W':>12}")
        return w

    def _kabel_wyniki(self):
        if not (self.okno_kab and self.okno_kab.winfo_exists()):
            return
        try:
            k = self._kabel()
            L = [a for a in self._gotowe() if not self._nieaktualna(a)]
            if not k:
                w = ["Wpisz długość kabla w metrach."]
            elif not L:
                w = ["Naciśnij „Oblicz”, żeby zobaczyć straty dla anten z listy."]
            else:
                w = self._kabel_tabela(L)
            zr = kabel.KABLE.get(self.v_kt.get())
            f = L[0].wynik["f"] if L else 27.0
            n = self.v_kt.get()
            uw, zle = kabel.ocena(n, f)
            op = (f"Dane: {zr[3]}. " if zr else ("Dane: karta Belden. " if n in kabel.Z_KARTY else "Dane: SimNEC 5.6. ") + uw + " " if n in kabel.BAZA else "Dane użytkownika. ") + (f"Tłumienie przy {przec(round(f, 3))} MHz: {pl(kabel.tlumienie(k, f), 2)} dB/100 m." if k else "")
        except ValueError as e:
            w, op, zle = [str(e)], "", False
        self.op_kab.config(text=op, foreground="#b02a2a" if zle else SZARY)
        self.txt_kab.config(state="normal")
        self.txt_kab.delete("1.0", "end")
        self.txt_kab.insert("end", "\n".join(w))
        self.txt_kab.config(state="disabled")

    def _wiersze_kabla(self, a):
        try:
            k = self._kabel()
            if not k or not a.wynik:
                return []
            f, z = a.wynik["f"], complex(a.wynik["Z"][0])
            w = [f"KABEL ZASILAJĄCY: {kabel.opis(k)}, {przec(k['z0'])} Ω, współczynnik skrócenia {przec(k['vf'])}, {pl(kabel.tlumienie(k, f), 2)} dB/100 m przy {przec(round(f, 4))} MHz"]
            w += ["  " + x for x in self._kabel_tabela([b for b in rodzina([a]) if b.wynik])]
            uw, zle = kabel.ocena(k["nazwa"], f)
            if uw:
                w.append(("  UWAGA! " if zle else "  ") + uw)
            if z.real > 0:
                w.append(f"  Impedancja przy nadajniku: {om(kabel.przy_nadajniku(z, f, k))}. Zysk na wykresach NIE obejmuje straty w kablu.")
            return w + ["  Prąd na zewnątrz ekranu nie jest liczony: zakłada się skuteczny dławik przy antenie.", ""]
        except ValueError as e:
            return ["KABEL ZASILAJĄCY: " + str(e), ""]

    @staticmethod
    def _wczytaj(plik, ges, f=None, zmiany=None):
        czas = os.path.getmtime(plik)
        m = czytniki.wczytaj(plik, ges, f, zmiany)
        m.czas, m.suma = czas, suma_pliku(plik)
        return m

    def _pula(self):
        if self.pula is None:
            self.pula = cf.ProcessPoolExecutor(max_workers=self.rdzenie, mp_context=mp.get_context("spawn"))
        return self.pula

    rdzenie = max(1, min(4, (os.cpu_count() or 2) - 1))         # tyle procesow liczy naraz

    def _start(self, lista, rodzaj):
        if self.zadania:
            return self.przerwij() if rodzaj == "char" else self._stan("Trwają obliczenia. Poczekaj na koniec albo naciśnij „Przerwij”.", True)
        if self._stroi:
            return self._stan("Trwa strojenie. Poczekaj na koniec albo naciśnij „Przerwij” w oknie „Wymiary i strojenie”.", True)
        if self._tlo:
            return self._stan(self.TLO_ZAJETE, True)
        if not lista:
            return self._stan("Zaznacz ☑ przy co najmniej jednej antenie." if self.anteny else "Najpierw dodaj pliki anten.", True)
        if self._po_terminie():
            return
        a = None
        try:
            ges = self._gestosc()
            zad = []
            for a in lista:
                p = self._parametry(a)
                stary = a.m
                a.m = self._wczytaj(a.m.plik, ges, p["f"], a.zmiany)       # plik mogl sie zmienic na dysku
                p = self._parametry(a)
                if p["f"] != (self.v_f.get().strip() and p["f"] or stary.f):       # inna czestotliwosc w zmienionym pliku
                    a.m = self._wczytaj(a.m.plik, ges, p["f"], a.zmiany)
                if ges == "auto" and rodzaj != "char" and a.gest and not self._nieaktualna(a):      # zostaje podzial z tabeli
                    a.m = self._wczytaj(a.m.plik, a.gest, p["f"], a.zmiany)
                if rodzaj == "swr":
                    f0 = p.pop("f")
                    f1 = liczba(self.v_f1.get(), "Od", 0.1, 30000) if self.v_f1.get().strip() else f0 * 0.98
                    f2 = liczba(self.v_f2.get(), "Do", 0.1, 30000) if self.v_f2.get().strip() else f0 * 1.02
                    if f2 <= f1:
                        raise ValueError("SWR: „Do” musi być większe niż „Od”.")
                    p.update(f1=f1, f2=f2, n=int(liczba(self.v_fn.get(), "Punktów", 2, silnik.MAKS_PUNKTOW)))
                    # ten sam podzial co w tabeli, chyba ze zakres siega znacznie wyzej
                    p["f_podzial"] = f0 if f2 <= 1.1 * f0 else f2
                    p["f_kor"] = f0         # korekcja srednic taka sama jak w tabeli, niezaleznie od zakresu
                else:
                    p["popraw"] = self.v_agt.get()
                zad.append((a, p))
            # „oba silniki”: ta sama antena liczy sie drugi raz jako blizniak
            pary, oba = [], self.v_sil.get() == SIL[2][0]
            for a, p in zad:
                if not oba:
                    if rodzaj != "zbieznosc":
                        a.drugi = None if rodzaj == "char" or not a.drugi or not a.drugi.wynik else a.drugi
                        if a.drugi:
                            a.drugi.swr = None
                    pary.append((a, p))
                    continue
                d = a.zrob_drugi()
                if ges == "auto" and rodzaj != "char" and d.gest and not self._nieaktualna(d):
                    d.m = self._wczytaj(d.m.plik, d.gest, a.wynik["f"] if a.wynik else None, a.zmiany)
                pary += [(a, dict(p, silnik="nec2")), (d, dict(p, silnik="momwire"))]
            zad = pary
        except OSError as e:
            return self._stan(f"{a.nazwa}: nie można odczytać pliku ({opis_os(e)}). Przywróć plik albo usuń antenę z listy.", True)
        except czytniki.BladPliku as e:
            return self._stan(f"{a.nazwa}: {e}", True)
        except ValueError as e:
            return self._stan(str(e), True)
        bez = self._bez_zgody([a for a, _ in zad])
        if bez:
            for a in bez:
                if rodzaj == "char":
                    a.wynik = a.swr = a.zbiez = None
                    a.blad, a.podpis = "Nie policzono, bo program nie umie uwzględnić części pliku:\n  " + "\n  ".join(a.m.niepelny), self._podpis(a)
            zad = [q for q in zad if q[0] not in bez]
            if not zad:
                return self._koniec("Nie policzono: " + ", ".join(a.nazwa for a in bez if not a.rodzic) + ". Bez Twojej zgody program nie liczy modelu niekompletnego.", True)
        if rodzaj == "char":
            self.b_oba.pack_forget()
        for a, p in zad:
            if rodzaj == "swr":
                a.swr = None
                a.podpis_swr = self._podpis(a, True)
                a.war_swr = dict(p, **self._wys_wyniku(a, p["h"]))
            elif rodzaj == "zbieznosc":
                a.zbiez = None
            else:
                a.wynik = a.blad = a.zbiez = None
                a.podpis = self._podpis(a)
                a.gest = None
            g = a.gest if ges == "auto" and a.gest and not self._nieaktualna(a) else ges
            if rodzaj == "swr":
                a.gest_swr, a.czesci = g, {}
                # dlugi przebieg liczy kilka procesow naraz; wynik jest ten sam co z jednego
                k = 1 if g == "auto" else min(self.rdzenie, -(-p["n"] // (8 if p["silnik"] == "momwire" else 50)))
                for i in range(k):
                    self._zlec(a, rodzaj, g, dict(p, czesc=(i, k)))
            else:
                self._zlec(a, rodzaj, g, p)
        self.pasek.pack(fill="x", pady=4)
        self.pasek.config(maximum=len(self.zadania), value=0)
        self.b_licz.config(text="Przerwij")
        self.baner.pack_forget()
        self._stan("Liczę kilka podziałów na segmenty dla każdej anteny. Może to trwać kilka minut…" if ges == "auto" else "Liczę… Duże modele mogą trwać kilka minut." + (" Silnik momwire nad ziemią „Sommerfeld” jest dużo wolniejszy." if any(p["silnik"] == "momwire" and p["ziemia"] == "sommerfeld" for _, p in zad) else ""))
        self._tabela()
        self.after(100, self._sprawdz)

    @staticmethod
    def _wys_wyniku(a, h):
        """Wysokosci dolu, zasilania i czubka, dla ktorych liczono."""
        w = a.wysokosci()
        return {k: None if w[k] is None else w[k] + h for k in ("dol", "zas", "czubek")}

    def _zlec(self, a, rodzaj, ges, p, solo=False):
        """Wysyla obliczenie do osobnego procesu. solo = liczone samo, po awarii silnika."""
        try:
            fu = self._pula().submit(silnik.zadanie, rodzaj, a.m.plik, ges, p)
        except BrokenProcessPool:       # poprzednie obliczenie zabilo procesy
            self.pula = None
            fu = self._pula().submit(silnik.zadanie, rodzaj, a.m.plik, ges, p)
        self.zadania[fu] = (a, rodzaj, ges, p, solo)

    def _bez_zgody(self, L):
        """Pyta raz o kazda antene, ktorej pliku nie da sie policzyc w calosci. Zwraca anteny bez zgody (z blizniakami)."""
        out = []
        for a in dict.fromkeys(a.glowna for a in L):
            if a.niepelna and a.zgoda != tuple(a.m.niepelny):
                if messagebox.askyesno("Model niekompletny", f"{a._nazwa}\n\nProgram nie umie uwzględnić części tego pliku:\n\n"
                                       + "\n".join("• " + t for t in a.m.niepelny[:8]) + (f"\n… i {len(a.m.niepelny) - 8} kolejnych" if len(a.m.niepelny) > 8 else "")
                                       + "\n\nWynik może wyraźnie różnić się od prawdziwego. Czy mimo to policzyć antenę? Wynik będzie oznaczony jako NIEKOMPLETNY.",
                                       default="no", icon="warning", parent=self):
                    a.zgoda = tuple(a.m.niepelny)
                else:
                    out.append(a)
        return [a for a in L if a.glowna in out]

    def policz_oboma(self):
        """Przelacza silnik na „oba (porownanie)” i liczy wszystkie anteny."""
        self.b_oba.pack_forget()
        self.v_sil.set(SIL[2][0])
        self.oblicz()

    def _proponuj_oba(self):
        """Gdy NEC2 lub momwire moze byc tu niepewny, a policzono tylko jeden silnik: przycisk i powod. Sam niczego nie zmienia."""
        P = [a.nazwa for a in self.anteny if a.wynik and not (a.drugi and a.drugi.wynik) and silnik.powody_dwoch(a.wynik)]
        self.b_oba.pack_forget()
        if not P:
            return ""
        self.b_oba.pack(side="bottom", fill="x", pady=(4, 0), before=self.stan)
        return "\nImpedancja może być niepewna. Policz też drugim silnikiem: " + ", ".join(P[:3]) + (f" i {len(P) - 3} kolejne" if len(P) > 3 else "") + "."

    def oblicz(self):
        self._start(list(self.anteny), "char")

    def licz_swr(self):
        self._start([a for a in self.anteny if a.widoczna], "swr")

    def licz_zbieznosc(self):
        self._start([a for a in self.anteny if a.widoczna], "zbieznosc")

    def licz_wzorzec(self):
        if self.zadania or self._tlo:
            return self._stan("Poczekaj na koniec obliczeń.", True)
        if self._po_terminie():
            return
        self._stan("Liczę anteny wzorcowe…")
        fu = self._pula().submit(silnik.zadanie, "wzorzec", "", 0, {})

        def czekaj():
            if not fu.done():
                return self.after(150, czekaj)
            try:
                stan, w = fu.result()
            except BrokenProcessPool:
                stan, w, self.pula = "blad", "Test silnika przerwano: silnik obliczeń zakończył się awaryjnie.", None
            except Exception as e:
                stan, w = "blad", str(e) or "Test silnika przerwano."
            if stan != "ok":
                return self._stan(str(w), True)
            ok = [abs(x - wz) <= tol for _, x, wz, tol, _ in w]
            t = "\n".join(f"{'✓' if o else '✗'} {op}: {pl(x, 3)} {j}  (wzorzec {pl(wz, 3)} ± {pl(tol, 3)})" for o, (op, x, wz, tol, j) in zip(ok, w))
            self._stan("Test silnika: " + ("wszystko zgodne z teorią." if all(ok) else "są rozbieżności!"), not all(ok))
            messagebox.showinfo("Test silnika na antenach wzorcowych", t, parent=self)
        czekaj()

    def przerwij(self):
        p, self.pula = self.pula, None
        if self._stroi:
            self._stroi = None
            if self._wym_otwarte():
                self.b_str.config(text="Stroj")
            self._wym_info("Strojenie przerwano. Wymiarów nie zmieniono.")
        t, self._tlo, self._pas = self._tlo, None, None
        self.zadania.clear()
        self.kolejka, self._blad, self._po_char = [], None, None
        if p:
            for q in list((getattr(p, "_processes", None) or {}).values()):
                q.terminate()
            p.shutdown(wait=False, cancel_futures=True)
        self._koniec("Obliczenia przerwano.")
        if t:                           # od razu, zeby spozniona wiadomosc nie trafila do nastepnego liczenia
            t["po"](None, "Obliczenia przerwano.")

    def _koniec(self, t, blad=False):
        self.pasek.pack_forget()
        self.b_licz.config(text="Oblicz (F5)")
        self._stan(t, blad)
        self._tabela()
        self.rysuj()
        self._sprawdz_aktualnosc()

    def _z0(self):
        try:
            return liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            return 50.0

    def _sprawdz(self):
        if not self.zadania:
            return
        bl = None
        for fu in [x for x in self.zadania if x.done()]:
            a, rodzaj, ges, par, solo = self.zadania.pop(fu)
            self.pasek.step(1)
            try:
                stan, w = fu.result()
            except BrokenProcessPool:
                self.pula = None
                if not solo:            # nie wiadomo, ktory model zawinil: kazdy policzy sie jeszcze raz, osobno
                    self.kolejka.append((a, rodzaj, ges, par))
                    continue
                stan, w = "blad", f"Silnik {silnik.SILNIKI[par.get('silnik', 'nec2')]} zakończył się awaryjnie dla tego modelu."
            except Exception as e:
                stan, w = "blad", str(e)
            if stan == "ok" and rodzaj == "swr":
                i, k = par["czesc"]
                a.czesci[i] = w
                if len(a.czesci) == k:
                    fs, z = (np.concatenate([a.czesci[j][q] for j in range(k)]) for q in (0, 1))
                    a.swr, a.czesci = (np.sort(fs), z[np.argsort(fs)]), {}
            elif stan == "ok" and rodzaj == "zbieznosc":
                a.zbiez, a.zbiez_silnik = w, silnik.SILNIKI[par["silnik"]]
            elif stan == "ok":
                a.wynik = dict(w, **{k: v for k, v in self._wys_wyniku(a, w["h"]).items() if k != "czubek"})
                if w.get("dobor"):          # geometria, SWR i zapis .nec maja uzywac wybranego podzialu
                    a.gest = w["dobor"]["gest"]
                    try:
                        a.m = self._wczytaj(a.m.plik, a.gest, w["f"], a.glowna.zmiany)
                    except (czytniki.BladPliku, OSError, ValueError):
                        pass                # plik zniknal w trakcie liczenia: zostaje wczytany wczesniej
            else:
                if rodzaj == "char":        # np. antena pod ziemia: stara krzywa SWR nie pasuje juz do niczego, wiec znika
                    a.blad, a.swr = w, None
                bl = f"{a.nazwa}: {w}"
                if bl not in (self._blad or "").split("\n"):        # kazda czesc przebiegu zglasza ten sam blad
                    self._blad = (self._blad + "\n" if self._blad else "") + bl
        if not self.zadania and self.kolejka:
            self._zlec(*self.kolejka.pop(0), solo=True)
        if self.zadania:
            self._tabela()
            self.after(150, self._sprawdz)
        else:
            b, self._blad = self._blad, None
            if rodzaj == "swr":
                po, self._po_char = self._po_char, None
                if po:                  # krzywe odswiezone po „Oblicz”: komunikat o obu obliczeniach
                    b, dobry = "\n".join(x for x in (po[0], b) if x), po[1]
                    self.sw_f, self.sw_z, self.sm_lim = None, None, SMITH_CALY
                    return self._koniec(b or dobry, bool(b))
                self.sw_f, self.sw_z, self.sm_lim = None, None, SMITH_CALY        # nowe dane: pelny zakres czestotliwosci i Rs, Xs
                self._koniec(b or "Gotowe.", bool(b))
                if self._pas:
                    self._pas_dalej(bool(b))
            elif rodzaj == "zbieznosc":
                self.karty.select(len(self.fig))        # „Dane i uwagi”
                S = [f"{a.nazwa}: {silnik.ocena_zbieznosci(a.zbiez, self._z0())['status']}" for a in rodzina(self.anteny) if a.zbiez]
                self._koniec(b or "Test zbieżności. " + "; ".join(S) + ". Szczegóły: karta „Dane i uwagi”.", bool(b))
            else:
                ost = any(a.m.ostrzezenia or (a.wynik and a.wynik["uwagi"]) for a in rodzina(self.anteny))
                rozne = [(q, a.nazwa) for a in self.anteny for q in [self._roznica(a)] if q and q > 0.05]
                dobry = "Gotowe." + (f" Silniki różnią się w impedancji nawet o {pl(100 * max(rozne)[0], 0)} %: " + ", ".join(n for _, n in rozne) + "." if rozne else "") + (" Są ostrzeżenia – zobacz kartę „Dane i uwagi”." if ost else "") + self._proponuj_oba()
                stare = [a for a in self.anteny if a.widoczna and not a.blad and any(b.swr and self._nieaktualna(b, True) for b in rodzina([a]))]
                if stare:               # policzone wczesniej krzywe SWR maja odpowiadac nowym ustawieniom
                    self.rysuj()
                    self._po_char = (b, dobry)
                    self._start(stare, "swr")
                    if self.zadania:
                        return self._stan("Charakterystyki gotowe. Odświeżam krzywe SWR…")
                    self._po_char = None
                    b = "\n".join(x for x in (b, self.stan.cget("text")) if x)       # np. zla liczba w polu „Od”
                self._koniec(b or dobry, bool(b))

    # ---------------------------------------------------------------- wykresy
    def _ciecia_w(self, a):
        """Przekroje w jednostce wybranej dla wykresow."""
        (ph, g), (kt, gp), (e, g1), w, gk = self.ciecia(a)
        o = self._off()
        return (ph, g - o), (kt, gp - o), (e, g1 - o), w, gk - o

    def _pole(self, r):
        k = dict(POLE)[self.v_pole.get()]
        return 10 * np.log10(np.maximum({"c": r["gv"] + r["gh"], "v": r["gv"], "h": r["gh"]}[k], 1e-12))

    def kierunek(self, a):
        """(azymut, wzniesienie) przekroju dla anteny."""
        return (a.wynik["azym"], a.wynik["elew"]) if self.v_auto.get() else (self.v_azs.get(), self.v_els.get())

    def ciecia(self, a):
        """Zwraca (azymuty, zysk), (kat 0..360, zysk), (wzniesienie, zysk), (azymut, wzniesienie), zysk w kierunku."""
        r, p = a.wynik, dict(POLE)[self.v_pole.get()]
        az, el = self.kierunek(a)
        ph, e = np.arange(0, 360.1, 1.0), 90 - r["th"]
        g1, g2 = silnik.zysk_w(r, e, az, p), silnik.zysk_w(r, e, az + 180, p)
        return ((ph, silnik.zysk_w(r, el, ph, p)), (np.r_[e, (180 - e)[::-1]], np.r_[g1, g2[::-1]]), (e, g1), (az, el),
                float(silnik.zysk_w(r, el, az, p)))

    def _gotowe(self):
        return [a for a in rodzina(self.anteny) if a.glowna.widoczna and a.wynik]

    @staticmethod
    def _roznica(a):
        """Najwieksza wzgledna roznica impedancji zrodel miedzy silnikami albo None."""
        if not (a.wynik and a.drugi and a.drugi.wynik):
            return None
        return max(abs(q - p) / max(abs(q), 1e-9) for p, q in zip(a.wynik["Z"], a.drugi.wynik["Z"]))

    def _opis_warunkow(self, L):
        fs = {round(a.wynik["f"], 4) for a in L}
        return opis_warunkow([a.wynik for a in L], " / ".join(przec(x) for x in sorted(fs)) + " MHz", len(fs) > 1)

    def rysuj(self):
        self._opoz = None
        if self.stan.cget("text").endswith(("wpisz liczbę.",)) or "dozwolony zakres" in self.stan.cget("text"):
            self._stan("")
        i = self.karty.index("current")
        try:
            [self._r_char, self._r_pion, self._r_geo, self._r_swr, self._r_smith, self._r_prady, self._r_dane][i]()
            self._tabela_swr()
            self._pokaz_zalecane()
            self._pokaz_kierunek()
            self._kabel_wyniki()
            self._dop_odswiez()
            self._rez_anteny()
            self._znak_niepelny(i)
        except ValueError as e:
            self._stan(str(e), True)

    def _znak_niepelny(self, i):
        """Napis na calym wykresie, takze w zapisanym PNG, gdy pokazuje wynik modelu niekompletnego."""
        if i >= len(self.fig):
            return
        k = list(self.fig)[i]
        L = self._swr_dane() if k in ("swr", "smith") else [] if k == "geo" else self._gotowe()
        if any(getattr(a, "niepelna", False) for a in L):
            self.fig[k].text(0.5, 0.5, "WYNIK NIEKOMPLETNY", ha="center", va="center", rotation=20, fontsize=34, color="#b3261e", alpha=0.22, zorder=50).set_in_layout(False)
            self.plotno[k].draw_idle()

    def _zalecane(self):
        """Zalecana liczba punktow SWR dla wpisanego zakresu i widocznych anten."""
        w = [41]
        try:
            f1, f2 = (liczba(v.get(), "", 0.1, 30000) if v.get().strip() else None for v in (self.v_f1, self.v_f2))
            for a in [a for a in self.anteny if a.widoczna] or [None]:
                f0 = self._parametry(a)["f"] if a else 27.0
                x, y = f1 or f0 * 0.98, f2 or f0 * 1.02
                if y > x:
                    w.append(silnik.zalecane_punkty(x, y))
        except ValueError:
            pass                        # pole w trakcie wpisywania
        return max(w)

    def _pokaz_zalecane(self):
        for b in self.b_zal:
            b.config(text=f"Zalecane: {self._zalecane()}")

    def _tabela_swr(self):
        try:
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            return
        for i, a in enumerate(self.anteny):
            if a.wynik and self.lista.exists(str(i)):
                s = float(silnik.swr(np.array(a.wynik["Z"][0]), z0))
                self.lista.set(str(i), "s", pl(s, 2) if s < 100 else ">100")
                g = self.ciecia(a)[4]
                ok = np.isfinite(g) and g > -99
                self.lista.set(str(i), "k", pl(g, 2) if ok else "brak")
                self.lista.set(str(i), "d", pl(g - DBD, 2) if ok else "brak")

    def _pusty(self, k, t):
        f = self.fig[k]
        f.clear()
        f.text(0.5, 0.5, t, ha="center", va="center", color=SZARY, fontsize=12)
        self.plotno[k].draw_idle()

    def _legenda(self, f, L, ax):
        """Legenda dopasowana do szerokosci okna."""
        szer = max(400, self.karty.winfo_width())       # szerokosc karty jest znana takze przed jej pierwszym pokazaniem
        kol = 1 if len(L) < 3 or szer < 620 else 2
        rozne = len({round(a.wynik["czubek"], 2) for a in L if a.wynik["ziemia"] != "wolna"}) > 1      # rozne wysokosci: podaj je przy kazdej antenie
        if rozne and len(L) <= 4 and szer < 1300:
            kol = 1                     # dluzszy opis: jedna kolumna zamiast ucietych nazw
        zn = int(szer / kol / 6.6) - 42 - 15 * rozne
        u, _ = ax.get_legend_handles_labels()
        t = []
        for a in L:
            n = ("mw: " if a.rodzic else "") + ("[niepełny] " if a.niepelna else "") + (a.m.tytul or a.nazwa)
            n = n if len(n) <= zn else n[:max(8, zn - 1)] + "…"
            t.append(f"{n}  (maks. {pl(a.wynik['max'] - self._off(), 2)} {self.v_jedn.get()}, {kat(a.wynik['elew'])}°" + (f", czubek {przec(round(a.wynik['czubek'], 2))} m" if rozne and a.wynik["ziemia"] != "wolna" else "") + ")")
        f.legend(u[:len(L)], t, loc="outside lower center", ncols=kol, frameon=False, fontsize=9)

    def _r_char(self):
        L = self._gotowe()
        self._ch_osie = self._ch_tlo = None
        if not L:
            return self._pusty("char", "Tu pojawią się charakterystyki.\nDodaj pliki i naciśnij „Oblicz”.")
        zakres = liczba(self.v_dol.get(), "Zakres wykresu", 5, 100)
        C, self._ch_off = [(a, *self._ciecia_w(a)) for a in L], self._off()
        kr = 3 if zakres <= 15 else (5 if zakres <= 30 else 10)
        gora = np.ceil((max(self._pole(a.wynik).max() for a in L) - self._off()) / kr) * kr      # stala skala podczas ruchu suwakow
        dol = gora - zakres
        f = self.fig["char"]
        f.clear()
        ax = [f.add_subplot(1, 2, k, projection="polar") for k in (1, 2)]
        for x in ax:
            x.set_rlim(dol, gora)
            x.set_rticks(np.arange(gora, dol, -kr))
            x.tick_params(colors=SZARY, labelsize=8)
            x.grid(color=SIATKA, lw=.8)
            x.spines["polar"].set_color(SIATKA)
        self._opisz_kursor(ax[0], "poziom")
        self._opisz_kursor(ax[1], "pion")
        auto = self.v_auto.get()
        az, el = self.v_azs.get(), self.v_els.get()
        cz = min(11, max(7, self.karty.winfo_width() / 75))         # waska karta: mniejsze tytuly, zeby na siebie nie zachodzily
        ax[0].set_title(f"POZIOM (widok z góry) [{self.v_jedn.get()}]\n" + ("na kącie maksimum każdej anteny" if auto else f"na kącie wzniesienia {kat(el)}°"), fontsize=cz, color=TEKST)
        ax[1].set_title(f"PION (widok z boku) [{self.v_jedn.get()}]\n" + ("w azymucie maksimum każdej anteny" if auto else f"prawo: azymut {kat(az)}°, lewo: {kat((az + 180) % 360)}°"), fontsize=cz, color=TEKST)
        for a, (ph, g), (kt, gp), _, w, gk in C:
            ax[0].plot(np.radians(ph), np.maximum(g, dol), color=a.kolor, lw=1.8, ls=a.ls)
            ax[1].plot(np.radians(kt), np.maximum(gp, dol), color=a.kolor, lw=1.8, ls=a.ls, label=a.nazwa)
            if np.isfinite(gk):
                for x, k in ((ax[0], w[0]), (ax[1], w[1])):
                    x.plot([np.radians(k)], [max(gk, dol)], "o", color=a.kolor, ms=6, mec=TLO, mew=1.2)
        if not auto:            # linia wybranego kierunku na sasiednim przekroju
            for x, k in ((ax[0], az), (ax[1], el)):
                x.plot([np.radians(k)] * 2, [dol, gora], color=TEKST, lw=1, ls="--", zorder=1)
        if all(a.wynik["ziemia"] != "wolna" for a in L):
            ax[1].set_thetamin(0)
            ax[1].set_thetamax(180)
            ax[1].set_thetagrids(range(0, 181, 30), ["0°", "30°", "60°", "90°", "60°", "30°", "0°"])
        else:
            ax[1].set_thetagrids(range(0, 360, 30), ["0°", "30°", "60°", "90°", "60°", "30°", "0°", "−30°", "−60°", "−90°", "−60°", "−30°"])
        f.suptitle(self._opis_warunkow(L), fontsize=11, color=TEKST)
        self._legenda(f, L, ax[1])
        self._ch_osie, self._ch_dane, self._ch_dol = ax, C, dol
        self.plotno["char"].draw_idle()

    def _char_tlo(self, e):
        c = self.plotno["char"]
        if not c.is_saving():
            self._ch_tlo = c.copy_from_bbox(self.fig["char"].bbox) if self._ch_osie else None

    def _char_ruch(self, e):
        self._ch_mysz = e
        if not self._ch_czeka:
            self._ch_czeka = self.after(15, self._char_ruch_teraz)

    def _char_ruch_teraz(self):
        self._ch_czeka = None
        self._char_kursor(self._ch_mysz)

    def _char_odczyt(self, n, st):
        """Punkt narysowanej krzywej najblizszy katowi st: [(antena, kat krzywej, zysk dBi, drugi kat przekroju)].
        n = 0 poziom (kat = azymut), 1 pion (kat dookola: 0 horyzont, 90 zenit, 180 horyzont po lewej)."""
        w = []
        for a, poz, pion, _, (az, el), _ in self._ch_dane:
            k, g = pion if n else poz
            i = int(np.abs((k - st + 180) % 360 - 180).argmin())
            w.append((a, float(k[i]), float(g[i]) + self._ch_off, el if n == 0 else az))
        return w

    def _char_kursor(self, e):
        c, f = self.plotno["char"], self.fig["char"]
        if self._ch_tlo is None or not self._ch_osie:
            return
        c.restore_region(self._ch_tlo)
        if e.inaxes in self._ch_osie and e.xdata is not None:
            n = self._ch_osie.index(e.inaxes)
            x, st = self._ch_osie[n], float(np.degrees(e.xdata)) % 360
            w = self._char_odczyt(n, st)
            x.draw_artist(x.plot([np.radians(st)] * 2, x.get_ylim(), color=TEKST, lw=.9, ls=":")[0])
            x.lines[-1].remove()
            for a, k, g, _ in w:
                if np.isfinite(g):
                    x.draw_artist(x.plot([np.radians(k)], [max(g - self._ch_off, self._ch_dol)], "o", color=a.kolor, ms=8, mec=TLO, mew=1.2)[0])
                    x.lines[-1].remove()
            if n:
                el, lewa = self._kat_z_pionu(np.radians(st), 1.0)
                nag = f"wzniesienie {pl(el, 0)}°" + (" (lewo)" if lewa else "")
            else:
                nag = f"azymut {pl(st, 0)}°"
            drugi_op = ("azymut" if n else "kąt") + (" maks." if self.v_auto.get() else "")      # kierunek maksimum anteny, a nie polozenie kursora
            nap = [(f"{nag:<24}{'dBi':>8}{'dBd':>8}{drugi_op:>13}", TEKST)]
            for a, k, g, drugi in w:
                t = a.nazwa if len(a.nazwa) <= 23 else a.nazwa[:22] + "…"
                if n and lewa:
                    drugi = (drugi + 180) % 360
                nap.append((f"{t:<24}" + (f"{pl(g, 2):>8}{pl(g - DBD, 2):>8}" if np.isfinite(g) and g > -99 else f"{'brak':>8}{'brak':>8}") + f"{kat(drugi) + '°':>13}", a.kolor))
            b = self._ch_osie[1 - n].bbox         # ramka na sasiednim wykresie
            self._ramka(c, f, nap, lambda W, H, q: ((b.x0 + b.x1 - q.width) / 2, (b.y0 + b.y1 - q.height) / 2))
        c.blit(f.bbox)

    def _r_pion(self):
        L = self._gotowe()
        if not L:
            self._pi_os = self._pi_tlo = None
            self.info_pi.config(text="")
            return self._pusty("pion", "Tu pojawi się charakterystyka pionowa.\nDodaj pliki i naciśnij „Oblicz”.")
        f = self.fig["pion"]
        f.clear()
        x = f.add_subplot()
        C = [(a, *self._ciecia_w(a)) for a in L]
        gora = np.ceil((max(self._pole(a.wynik).max() for a in L) - self._off()) / 3) * 3
        wolna = any(a.wynik["ziemia"] == "wolna" for a in L)
        for a, _, _, (e, g), w, gk in C:
            x.plot(e, g, color=a.kolor, lw=1.8, ls=a.ls, label=a.nazwa)
            if np.isfinite(gk):
                x.plot([w[1]], [gk], "o", color=a.kolor, ms=7, mec=TLO, mew=1.2)
        if not self.v_auto.get():
            x.axvline(self.v_els.get(), color=TEKST, lw=1, ls="--", zorder=1)
        self._pi_os = x
        self._pi_dane = float(gora), np.concatenate([g[np.isfinite(g)] for _, _, _, (_, g), _, _ in C])
        x.set_xlim(-90 if wolna else 0, 90)
        self._pion_zakres()
        x.set_xticks(np.arange(-90 if wolna else 0, 91, 15 if wolna else 10))
        if wolna:
            x.axvspan(-90, 0, color="#f3f2ee", zorder=0)
            x.axvline(0, color=SZARY, lw=.8)
        x.set_xlabel("Kąt względem horyzontu [°]", color=SZARY)
        x.set_ylabel(f"Zysk [{self.v_jedn.get()}]", color=SZARY)
        self._opisz_kursor(x, "prosty")
        x.tick_params(colors=SZARY)
        x.grid(color=SIATKA, lw=.8)
        for s in x.spines.values():
            s.set_visible(False)
        x.set_title(self._opis_warunkow(L) + ("\nazymut maksimum każdej anteny" if self.v_auto.get() else f"\nazymut {kat(self.v_azs.get())}°"), fontsize=11, color=TEKST)
        self._legenda(f, L, x)
        self.plotno["pion"].draw_idle()

    def _pion_zakres(self):
        """Os zysku. „auto” obejmuje cale krzywe; poza skala moga zostac tylko zera glebsze niz PION_GLEBOKO."""
        gora, g = self._pi_dane
        t = self.v_pmin.get().strip().replace("−", "-")
        hi = gora if self.pi_gora is None else self.pi_gora
        if t.lower() in ("", "auto"):
            hi = gora
            lo = min(gora - 30, 5 * np.floor((g[g >= gora - PION_GLEBOKO].min(initial=gora) - 1) / 5))
        else:
            lo = liczba(t, "Zysk od", -200, 200)
            if lo > hi - 1:
                raise ValueError(f"Zysk od: podaj mniej niż {pl(hi - 1, 0)} – dozwolony zakres kończy się pod górną granicą wykresu.")
        self._pi_os.set_ylim(lo, hi)
        self._pi_teraz = float(lo), float(hi)
        self.info_pi.config(text=(f"Poza skalą: zera do {pl(max(float(g.min()), -120), 0)} {self.v_jedn.get()}  •  " if g.min() < lo else "")
                            + "kółko: skala  •  Shift+kółko: przesuń")

    def _pion_pole(self, *_):
        self.pi_gora = None
        self.rysuj()

    def _pion_calosc(self):
        self.v_pmin.set("auto")
        self._pion_pole()

    def _pion_kolko(self, e):
        """Kolko zmienia dolna granice, Shift + kolko przesuwa cala os."""
        if self._pi_os is None or e.inaxes is not self._pi_os:
            return
        s = getattr(e.guiEvent, "state", 0) or 0
        lo, hi = self._pi_teraz
        if bool(isinstance(s, int) and s & 1) or e.key == "shift":
            d = (hi - lo) * (0.1 if e.step > 0 else -0.1)
            lo, hi = lo + d, hi + d
        else:
            lo = hi - (hi - lo) * (0.8 if e.step > 0 else 1.25)
        lo = round(lo, 1)
        if hi - lo < 2 or lo < -200 or hi > 100 or hi < -130:
            return
        self._pi_tlo = None
        self.pi_gora = hi
        self.v_pmin.set(f"{lo:g}".replace(".", ","))
        self._pion_zakres()
        self.plotno["pion"].draw_idle()

    def _pion_tlo(self, e):
        c = self.plotno["pion"]
        if not c.is_saving():
            self._pi_tlo = c.copy_from_bbox(self.fig["pion"].bbox) if self._pi_os is not None else None

    def _pion_ruch(self, e):
        """Przy szybkim ruchu myszy rysuje tylko ostatnie polozenie."""
        self._pi_mysz = e
        if not self._pi_czeka:
            self._pi_czeka = self.after(15, self._pion_ruch_teraz)

    def _pion_ruch_teraz(self):
        self._pi_czeka = None
        self._pion_kursor(self._pi_mysz)

    def _pion_odczyt(self, el):
        """Zysk [dBi] kazdej widocznej anteny pod katem el, w rysowanym azymucie i polu: [(antena, azymut, zysk)]."""
        p = dict(POLE)[self.v_pole.get()]
        return [(a, self.kierunek(a)[0], float(silnik.zysk_w(a.wynik, el, self.kierunek(a)[0], p))) for a in self._gotowe()]

    def _pion_kursor(self, e):
        c, f, x = self.plotno["pion"], self.fig["pion"], self._pi_os
        if self._pi_tlo is None or x is None:
            return
        c.restore_region(self._pi_tlo)
        if e.inaxes is x:
            w = [q for q in self._pion_odczyt(e.xdata) if np.isfinite(q[2])]
            x.draw_artist(x.axvline(e.xdata, color=TEKST, lw=.9, ls=":"))
            x.lines[-1].remove()
            lo, hi = x.get_ylim()
            for a, _, g in w:
                if lo <= g - self._off() <= hi:
                    x.draw_artist(x.plot([e.xdata], [g - self._off()], "o", color=a.kolor, ms=8, mec=TLO, mew=1.2)[0])
                    x.lines[-1].remove()
            nap = [(f"{'kąt ' + pl(e.xdata, 1) + '°':<24}{'dBi':>8}{'dBd':>8}{'azymut':>8}", TEKST)]
            for a, az, g in w:
                n = a.nazwa if len(a.nazwa) <= 23 else a.nazwa[:22] + "…"
                nap.append((f"{n:<24}" + (f"{'brak':>8}{'brak':>8}" if g <= -99 else f"{pl(g, 2):>8}{pl(g - DBD, 2):>8}") + f"{kat(az) + '°':>8}", a.kolor))
            b = x.bbox
            self._ramka(c, f, nap, lambda W, H, q: (b.x0 + 8 if e.x > (b.x0 + b.x1) / 2 else b.x1 - q.width - 8, b.y0 + 10))
        c.blit(f.bbox)

    def _r_geo(self):
        """Rysunek 3D jednej anteny albo wszystkich widocznych (obok siebie w tej samej skali lub razem)."""
        f = self.fig["geo"]
        if f.axes:
            self.geo_kat = f.axes[0].elev, f.axes[0].azim       # obrot ustawiony przez uzytkownika zostaje
        f.clear()
        self.cb_geo.config(values=GEO + [f"{i}: {a.nazwa}" for i, a in enumerate(self.anteny, 1)])
        w = self.wybrana()
        if self.geo_tryb == 2:
            self.v_geo.set(f"{self.anteny.index(w) + 1}: {w.nazwa}" if w else GEO[0])
            L = [w] if w else []
        else:
            L = [a for a in self.anteny if a.widoczna]
        if not L:
            return self._pusty("geo", "Zaznacz ☑ przy antenie, aby ją zobaczyć." if self.anteny else "Dodaj plik, aby zobaczyć antenę.")
        P = {id(a): np.array([p for d in a.m.druty for p in (d.p1, d.p2)]) + (0, 0, self._geo_h(a)) for a in L}
        if self.geo_tryb == 1:
            Q = np.concatenate(list(P.values()))
            osie = [(f.add_subplot(projection="3d"), L, Q)]
        else:
            kol = len(L) if len(L) <= 4 else (len(L) + 1) // 2
            osie = [(f.add_subplot(1 if len(L) <= 4 else 2, kol, i, projection="3d"), [a], P[id(a)]) for i, a in enumerate(L, 1)]
        r = max([np.ptp(q, axis=0).max() / 2 for _, _, q in osie] + [0.05])      # wspolna skala wszystkich rysunkow
        maly = len(osie) > 1
        for x, A, q in osie:
            for a in A:
                self._rysuj_antene(x, a)
            c = (q.max(0) + q.min(0)) / 2
            if not self.v_auto.get() or any(a.wynik for a in A):
                for a in ([None] if not self.v_auto.get() else [a for a in A if a.wynik]):
                    az, el = (self.v_azs.get(), self.v_els.get()) if a is None else self.kierunek(a)
                    ka, ke = np.radians(az), np.radians(el)
                    v = np.array([np.cos(ke) * np.cos(ka), np.cos(ke) * np.sin(ka), np.sin(ke)]) * r * 0.9
                    x.quiver(*c, *v, color="#d4477f", lw=2, arrow_length_ratio=0.12)
                x.plot([], [], color="#d4477f", lw=2, label="kierunek maksimum" if self.v_auto.get() else f"kierunek: azymut {kat(az)}°, wzniesienie {kat(el)}°")
            x.set(xlim=(c[0] - r, c[0] + r), ylim=(c[1] - r, c[1] + r), zlim=(c[2] - r, c[2] + r), xlabel="X [m]", ylabel="Y [m]", zlabel="" if maly else "Z [m]")
            x.set_box_aspect((1, 1, 1))
            x.view_init(*self.geo_kat)
            if maly:
                x.tick_params(labelsize=7, pad=0)
                for os_ in (x.xaxis, x.yaxis, x.zaxis):
                    os_.set_major_locator(matplotlib.ticker.MaxNLocator(5))
            a, zn = A[0], max(12, int(max(400, self.karty.winfo_width()) / (kol if maly else 1) / (6.4 if maly else 8)) - 2)
            if self.geo_tryb == 1 and len(A) > 1:
                t = f"anten: {len(A)}, położenie jak w plikach, wysokość według ustawień"
            else:
                n = a.nazwa if maly else a.m.tytul or a.nazwa
                t = (n if len(n) <= zn else n[:zn - 1] + "…") + (f"\ndrutów: {len(a.m.druty)}" + ("\n" if maly and zn < 30 else ", ") + f"segmentów: {sum(d.seg for d in a.m.druty)}" + self._geo_opis(a, maly and zn < 30))
            x.set_title(t, fontsize=8 if maly else 11, color=a.kolor if maly else TEKST)
        leg = {}
        for x, _, _ in osie:
            for u, t in zip(*x.get_legend_handles_labels()):
                leg.setdefault(t, u)
        if leg:
            f.legend(leg.values(), leg.keys(), loc="outside lower center", ncols=min(3, len(leg)), frameon=False, fontsize=8)
        self.plotno["geo"].draw_idle()

    def _geo_h(self, a):
        """Podniesienie anteny na rysunku wedlug obecnych ustawien; w wolnej przestrzeni wspolrzedne z pliku."""
        try:
            return self._parametry(a)["h"]
        except ValueError:
            return 0.0

    def _geo_opis(self, a, waski):
        if (dict(ZIEMIE)[self.v_z.get()] or a.m.ziemia) == "wolna":
            return ""
        w = self._wys_wyniku(a, self._geo_h(a))
        return "\n" + ("" if w["zas"] is None else f"zasilanie {pl(w['zas'], 2)} m" + ("\n" if waski else ", ")) + f"czubek {pl(w['czubek'], 2)} m"

    def _rysuj_antene(self, x, a):
        h = self._geo_h(a)
        for i, d in enumerate(a.m.druty):
            x.plot(*zip((*d.p1[:2], d.p1[2] + h), (*d.p2[:2], d.p2[2] + h)), color=a.kolor, lw=1.6, label=a.nazwa if i == 0 and self.geo_tryb == 1 else None)

        def pkt(w, s):
            d = a.m.druty[w]
            return [d.p1[k] + (d.p2[k] - d.p1[k]) * (s - .5) / d.seg + (h if k == 2 else 0) for k in range(3)]
        for lst, zn, kol, op in (([c[:2] for z in a.m.zrodla for c in z.czlony], "o", "#d03b3b", "źródło"),
                                 ([(q.drut, q.seg) for q in a.m.obciazenia[:200]], "s", "#1a1a1a", "obciążenie"),
                                 ([p for q in a.m.sieci for p in (q.a, q.b) if p], "^", "#1baf7a", "linia / sieć")):
            q = np.array([pkt(*p) for p in lst if p[0] != "V"])
            if len(q):
                x.scatter(*q.T, marker=zn, color=kol, s=30, label=op, depthshade=False)

    def _geo_wybor(self, _=None):
        i = self.cb_geo.current()
        self.geo_tryb = min(i, 2)
        if i >= 2:
            self.lista.selection_set(str(i - 2))
        self.rysuj()

    def _geo_obrot(self, e):
        """Po obroceniu jednego rysunku pozostale ustawiaja sie tak samo."""
        x = e.inaxes
        if x is None or not hasattr(x, "elev"):
            return
        self.geo_kat = x.elev, x.azim
        for y in self.fig["geo"].axes:
            y.view_init(*self.geo_kat)
        self.plotno["geo"].draw_idle()

    # ------------------------------------------------------------- karta SWR
    def _swr_dane(self):
        L = [a for a in rodzina(self.anteny) if a.glowna.widoczna and a.swr]
        return [b for a in L for b in ((a, a.dsw) if a.dsw and self.v_dbez.get() else (a.dsw or a,))]

    def _swr_krzywe(self):
        """Krzywe policzone i zmierzone."""
        return self._swr_dane() + self.pomiary

    def _swr_widok(self):
        """(zakres wszystkich krzywych, zakres pokazywany domyslnie). Pomiar bywa duzo szerszy od obliczen, wtedy
        domyslnie widac zakres obliczen; reszta pomiaru po oddaleniu."""
        zak = lambda W: (min(a.swr[0][0] for a in W), max(a.swr[0][-1] for a in W))
        L = self._swr_dane()
        cale = zak(self._swr_krzywe())
        if L and self.pomiary:
            p, q = zak(L)
            if any(((b.f >= p) & (b.f <= q)).any() for b in self.pomiary):
                return cale, (p, q)
        return cale, cale

    def _smith_punkty(self, a):
        """(f, Z) krzywej na wykresie Smitha: obliczenia w calosci, pomiar w pokazywanym zakresie."""
        fs, z = self._krzywa(a)
        if a not in self.pomiary:
            return fs, z
        p, q = self._swr_widok()[1]
        w = (fs >= p) & (fs <= q)
        return fs[w], z[w]

    def _niepewnosc_swr(self, a, z0):
        """(f, SWR min, SWR max) z automatycznego doboru podzialu albo None."""
        r = a.wynik if a not in self.pomiary and not self._za_kablem() else None      # zakres R, X dotyczy zaciskow anteny
        if not r or not r.get("dobor") or self._nieaktualna(a) or r["dobor"]["skok"]:
            return None
        return (r["f"], *(min(v, SWR_MAX) for v in silnik.swr_zakres(r["dobor"]["zakres"][0], z0)))

    def _r_swr(self):
        L = self._swr_krzywe()
        self._sw_tlo = self._sw_osie = None
        self.info_swr.config(text="")
        for w in (self.c_dbez, self.b_udop):
            w.config(state="normal" if any(a.dsw for a in rodzina(self.anteny)) else "disabled")
        self.tab_pas.pack_forget()
        prog = self._prog()
        if not L:
            return self._pusty("swr", "Naciśnij „Policz SWR”.\nPuste pola = ±2 % od częstotliwości anteny.")
        z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        f = self.fig["swr"]
        f.clear()
        x, y = f.subplots(2, 1, sharex=True, height_ratios=(3, 2))
        for a in L:
            fs, z = self._krzywa(a)
            pkt = dict(marker="o", ms=3) if len(fs) <= 60 else {}
            pkt["ls"] = getattr(a, "ls", "-")
            x.plot(fs, np.minimum(silnik.swr(z, z0), SWR_MAX), color=a.kolor, lw=1.8, label=a.nazwa if len(a.nazwa) <= 38 else a.nazwa[:37] + "…", **pkt)
            y.plot(fs, z.real, color=a.kolor, lw=1.8)
            y.plot(fs, z.imag, color=a.kolor, lw=1.4, ls="--")
            u = self._niepewnosc_swr(a, z0)
            if u and fs[0] <= u[0] <= fs[-1]:
                x.errorbar([u[0]], [u[1]], yerr=[[0], [u[2] - u[1]]], fmt="none", ecolor=a.kolor, elinewidth=1.4, capsize=5, zorder=6)
        self._pasma_swr(L, x, z0, prog)
        y.axhline(0, color=SZARY, lw=.8, zorder=1)
        x.set_ylabel("SWR", color=SZARY)
        y.set_ylabel("Rs, Xs [Ω]", color=SZARY)
        y.set_title("Rs – linia ciągła, Xs – kreski", fontsize=9, color=SZARY, loc="left")
        f.align_ylabels((x, y))
        y.set_xlabel("Częstotliwość [MHz]", color=SZARY)
        for q in (x, y):
            q.grid(color=SIATKA, lw=.8)
            q.tick_params(colors=SZARY)
            for s in q.spines.values():
                s.set_visible(False)
        y.xaxis.set_major_formatter(lambda v, _: przec(round(v, 6)))
        y.yaxis.set_major_formatter(lambda v, _: przec(round(v, 6)).replace("-", "−"))
        x.format_coord = lambda u, v: f"Kursor: {pl(u, 3)} MHz, SWR {pl(v, 2)}"
        y.format_coord = lambda u, v: f"Kursor: {pl(u, 3)} MHz, {pl(v, 1)} Ω"
        self._sw_osie = (x, y)
        self._sw_pelny, self._sw_wid = self._swr_widok()
        v = np.concatenate([np.r_[z.real, z.imag][np.tile((fs >= self._sw_wid[0]) & (fs <= self._sw_wid[1]), 2)] for fs, z in map(self._krzywa, L)] + [np.zeros(1)])
        m = 0.05 * max(float(np.ptp(v)), 1.0)
        self._sw_pelny_z = (float(v.min()) - m, float(v.max()) + m)
        self._swr_zakres()
        f.suptitle(self._opis_swr(), fontsize=9, color=TEKST)
        if not self._swr_niski():
            f.legend(*x.get_legend_handles_labels(), loc="outside lower center", ncols=min(2, len(L)), frameon=False, fontsize=8)
        self.plotno["swr"].draw_idle()

    def _pasma_swr(self, L, x, z0, prog):
        """Tabela najmniejszego SWR i pasma kazdej krzywej oraz znaki na wykresie."""
        t, wid = self.tab_pas, self._swr_widok()[1]
        t.delete(*t.get_children())
        x.axhline(prog, color="#a9a79f", lw=1, ls="--", zorder=1)
        for i, a in enumerate(L):
            fs, z = self._krzywa(a)
            q = odczyt_pasma(fs, z, z0, prog, wid if a in self.pomiary else None)
            if not q:
                continue
            self._znak_pasma(x, q, prog, a.kolor)
            p, b = opis_pasma(q["pasmo"])
            t.insert("", "end", text=a.nazwa, tags=(str(i),), values=(pl(q["s"], 2) if q["s"] < 100 else ">100", pl(q["f"], 3), pl(q["z"].real, 1), pl(q["z"].imag, 1), p + (f" (+{q['inne']})" if q["inne"] else ""), b.replace("ponad", ">")))
            t.tag_configure(str(i), foreground=a.kolor)
        t.column("#0", width=max(78, self.karty.winfo_width() - 425))
        t.config(height=max(1, min(2 if self._swr_niski() else 4, len(t.get_children()))))
        t.pack(fill="x", padx=6, before=self.info_swr)

    def _swr_niski(self):
        """Male okno: wykres wazniejszy niz legenda i opis ukladu (nazwy i kolory sa w tabeli, ktora przewija kolko myszy)."""
        return 1 < self.karty.winfo_height() < 600

    def _nr_swr(self):
        return list(self.fig).index("swr")

    def _opis_swr(self):
        M = self._swr_dane()
        D = [a.dsw for a in rodzina(self.anteny) if a.dsw and a.dsw in M]
        return "\n".join(([opis_warunkow([a.war_swr for a in M], "")] if M else []) + (["pomiar: " + ", ".join(q.nazwa for q in self.pomiary) + (" (przeliczony przez kabel)" if self._kabel() and self.v_kp.get() != self._za_kablem() else "")] if self.pomiary else [])
                         + [textwrap.fill(f"układ dopasowania: {d.opis}" + (f" – {d.antena.nazwa}" if len(D) > 1 else ""), max(40, self.karty.winfo_width() // 8)) for d in D if not self._swr_niski()]
                         + ([f"PRZY NADAJNIKU, za kablem: {kabel.opis(self._kabel())}"] if self._za_kablem() else []))

    def _swr_zakres(self):
        """Ustawia osie wykresu SWR wedlug pol i kolka myszy. Krzywe nigdy nie sa obcinane, najwyzej wychodza poza osie."""
        x, y = self._sw_osie
        z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        p, q = self._sw_wid
        S = [(a, np.minimum(silnik.swr(z[(fs >= p) & (fs <= q)], z0), SWR_MAX)) for a, (fs, z) in ((a, self._krzywa(a)) for a in self._swr_krzywe())]
        S = [(a, s) for a, s in S if len(s)]
        nie = [u[2] for u in (self._niepewnosc_swr(a, z0) for a, _ in S) if u and p <= u[0] <= q]
        t = self.v_smax.get().strip()
        if t.lower() in ("", "auto"):
            m = max([float(s.max()) for _, s in S] + nie)
            hi, lo = next((k for k in STOPNIE if k >= m), STOPNIE[-1]), 1.0
        else:
            hi, lo = liczba(t, "SWR do", 1.05, 10000), self.sw_lo
        lo = lo if lo < hi else 1.0
        log = self.v_skala.get() == SKALE[2] or (self.v_skala.get() == SKALE[0] and hi > 10)
        x.set_yscale("log" if log else "linear")
        x.set_ylim(lo, hi)
        x.yaxis.set_major_locator(PodzialkaSWR(podzialka(lo, hi, log)))
        x.yaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        x.yaxis.set_major_formatter(lambda v, _: przec(round(v, 4)))
        x.set_title(f"SWR względem {przec(z0)} Ω" + (", skala logarytmiczna" if log else ""), fontsize=9, color=SZARY, loc="left")
        self._sw_teraz = (lo, hi, log)
        y.set_xlim(*(self.sw_f or self._sw_wid))
        y.set_ylim(*(self.sw_z or self._sw_pelny_z))
        poza = [f"{a.nazwa} (od {pl(float(s.min()), 1)})" for a, s in S if s.min() > hi]
        self.info_swr.config(text="Powyżej skali: " + ", ".join(poza) if poza else
                             (f"Pomiar sięga {przec(round(self._sw_pelny[0], 3))}–{przec(round(self._sw_pelny[1], 3))} MHz: Ctrl+kółko oddala  •  " if self._sw_pelny != self._sw_wid else "Kółko: skala  •  Shift+kółko: przesuń  •  Ctrl+kółko: częstotliwość  •  ")
                             + "dwuklik: powrót" + ("  •  kreska = niepewność" if nie else ""))

    def _swr_calosc(self):
        self.sw_lo, self.sw_f, self.sw_z = 1.0, None, None
        self.v_smax.set("auto")
        self.rysuj()

    def _swr_pole(self, *_):
        self.sw_lo = 1.0
        self.rysuj()

    def _swr_kolko(self, e):
        """Kolko = skala pionowa, Shift = przesuniecie w pionie, Ctrl = powiekszenie w czestotliwosci."""
        if not self._sw_osie or e.inaxes not in self._sw_osie:
            return
        g = getattr(e.guiEvent, "state", 0) or 0
        shift, ctrl = bool(isinstance(g, int) and g & 1) or e.key == "shift", bool(isinstance(g, int) and g & 4) or e.key == "control"
        k = 0.8 if e.step > 0 else 1.25
        if ctrl:
            p, q = self._sw_pelny
            a, b = self.sw_f or self._sw_wid
            a, b = max(p, e.xdata - (e.xdata - a) * k), min(q, e.xdata + (b - e.xdata) * k)
            if b - a >= min(q - p, self._sw_wid[1] - self._sw_wid[0]) / 200:
                self.sw_f = None if (a, b) == self._sw_wid else (a, b)
        elif e.inaxes is self._sw_osie[1]:
            a, b = self.sw_z or self._sw_pelny_z
            if shift:
                d = (b - a) * (0.15 if e.step > 0 else -0.15)
                self.sw_z = (a + d, b + d)
            elif 0.01 < (b - a) * k < 1e6:
                self.sw_z = (e.ydata - (e.ydata - a) * k, e.ydata + (b - e.ydata) * k)
        else:
            lo, hi, log = self._sw_teraz
            w, o = (np.log, np.exp) if log else (float, float)
            a, b = w(lo), w(hi)
            if shift:
                d = (b - a) * (0.15 if e.step > 0 else -0.15)
                d = max(d, w(1.0) - a)
                a, b = a + d, b + d
            else:
                b = a + (b - a) * k
            lo, hi = float(o(a)), float(o(b))
            if hi > 10000 or hi - lo < 0.05:
                return
            self.sw_lo = max(1.0, lo)
            self.v_smax.set(f"{hi:.4g}".replace(".", ",") if hi < 1000 else f"{hi:.0f}")
        self._sw_tlo = None
        self._swr_zakres()
        self.plotno["swr"].draw_idle()

    def _swr_tlo(self, e):
        """Zapamietuje narysowany wykres, zeby ramka przy kursorze nie wymagala rysowania calosci."""
        c = self.plotno["swr"]
        if not c.is_saving():
            self._sw_tlo = c.copy_from_bbox(self.fig["swr"].bbox) if self._sw_osie else None

    def _swr_odczyt(self, fx):
        """Wartosci w policzonym punkcie najblizszym kursorowi: [(antena, f, Z, SWR, RL)]. Bez interpolacji."""
        z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        w = []
        for a in self._swr_krzywe():
            fs, z = self._krzywa(a)
            i = int(np.abs(fs - fx).argmin())
            krok = max(np.diff(fs[max(0, i - 1):i + 2]), default=0.02 * fs[i])     # w pomiarze odstepy moga byc nierowne
            if abs(fs[i] - fx) <= 0.51 * krok:
                w.append((a, float(fs[i]), complex(z[i]), float(silnik.swr(z[i], z0)), float(silnik.return_loss(z[i], z0))))
        return w

    def _swr_ruch(self, e):
        """Przy szybkim ruchu myszy rysuje tylko ostatnie polozenie."""
        self._sw_mysz = e
        if not self._sw_czeka:
            self._sw_czeka = self.after(15, self._swr_ruch_teraz)

    def _swr_ruch_teraz(self):
        self._sw_czeka = None
        self._swr_kursor(self._sw_mysz)

    def _swr_kursor(self, e):
        c, f = self.plotno["swr"], self.fig["swr"]
        if self._sw_tlo is None or not self._sw_osie:
            return
        c.restore_region(self._sw_tlo)
        try:
            w = self._swr_odczyt(e.xdata) if e.inaxes in self._sw_osie else []
        except ValueError:
            w = []
        if w:
            wspolna = len({round(q[1], 6) for q in w}) == 1
            fk = min((q[1] for q in w), key=lambda v: abs(v - e.xdata))
            lo, hi, _ = self._sw_teraz
            for n, o in enumerate(self._sw_osie):
                o.draw_artist(o.axvline(fk, color=TEKST, lw=.9, ls=":"))
                o.lines[-1].remove()
                for a, fa, z, s, _ in w:
                    for v in ((min(s, SWR_MAX),) if n == 0 else (z.real, z.imag)):
                        o.draw_artist(o.plot([fa], [v], "o", color=a.kolor, ms=7, mec=TLO, mew=1.2)[0])
                        o.lines[-1].remove()
            nap = [(opis_punktu(None, None, None, None, None, not wspolna, f"{pl(fk, 3)} MHz" if wspolna else ""), TEKST)]
            nap += [(opis_punktu(a.nazwa, fa, z, s, rl, not wspolna), a.kolor) for a, fa, z, s, rl in w]
            # ramka lezy na sasiednim wykresie, zeby nie zaslaniac tego, na ktory wskazuje kursor
            self._ramka(c, f, nap, lambda W, H, q: (
                e.x - q.width / 2, self._sw_osie[1].bbox.y1 - q.height if e.inaxes is self._sw_osie[0] else self._sw_osie[0].bbox.y0))
        c.blit(f.bbox)

    # ------------------------------------------------------------- wykres Smitha
    def _r_smith(self):
        """Krzywe z karty SWR na plaszczyznie wspolczynnika odbicia. Podpisy siatki w omach."""
        L = [a for a in self._swr_krzywe() if len(self._smith_punkty(a)[0])]
        self._sm_tlo = self._sm_os = None
        self.info_sm.config(text="")
        if not L:
            return self._pusty("smith", "Naciśnij „Policz SWR”.\nPuste pola = ±2 % od częstotliwości anteny.")
        z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        f = self.fig["smith"]
        f.clear()
        x = f.add_subplot()
        x.set_aspect("equal", adjustable="box", anchor="E")       # lewa strona zostaje wolna na ramke z wartosciami
        x.axis("off")
        x.set(xlim=self.sm_lim[:2], ylim=self.sm_lim[2:])
        self._sm_os = x

        def polozenie(u, v):
            g = complex(u, v)
            if abs(g) >= 1:
                return "Kursor poza wykresem"
            z = z0 * (1 + g) / (1 - g)
            return f"Kursor: Rs {pl(z.real, 1)} Ω, Xs {pl(z.imag, 1)} Ω, SWR {pl((1 + abs(g)) / (1 - abs(g)), 2)}"
        x.format_coord = polozenie
        self._sm_siatka(x, z0)
        u = []
        for a in L:
            fs, z = self._smith_punkty(a)
            g = (z - z0) / (z + z0)
            u.append(x.plot(g.real, g.imag, color=a.kolor, lw=1.8, ls=getattr(a, "ls", "-"), marker="o" if len(fs) <= 60 else None, ms=3, zorder=4,
                            label=a.nazwa if len(a.nazwa) <= 28 else a.nazwa[:27] + "…")[0])
            x.plot([g[0].real], [g[0].imag], "s", color=a.kolor, ms=7, mec=TLO, mew=1.2, zorder=5)
        f.suptitle(self._opis_swr(), fontsize=9, color=TEKST)
        f.legend(handles=u, loc="lower left", frameon=False, fontsize=8).set_in_layout(False)
        ujemne = [a.nazwa for a in L if (self._smith_punkty(a)[1].real < 0).any()]
        self.info_sm.config(text="Ujemne Rs, punkty poza kołem: " + ", ".join(ujemne) if ujemne else
                            f"Środek = {przec(z0)} Ω  •  kwadrat = najniższa częstotliwość  •  kółko: powiększ  •  dwuklik: całość")
        self.plotno["smith"].draw_idle()

    def _sm_siatka(self, x, z0):
        from matplotlib.patches import Circle
        for q in list(x.patches) + list(x.texts):
            q.remove()
        szer = x.get_xlim()[1] - x.get_xlim()[0]
        W = [0.2, 0.5, 1, 2, 5] + ([0.1, 0.3, 0.7, 1.5, 3, 10] if szer < 1.1 else []) + ([0.8, 0.9, 1.1, 1.2, 1.35] if szer < 0.45 else [])
        brzeg = x.add_patch(Circle((0, 0), 1, fc="none", ec=SZARY, lw=1.2, zorder=2))

        def luk(c, r, **k):
            x.add_patch(Circle(c, r, fill=False, **{**dict(ec="#cfcdc5", lw=.8, zorder=1), **k})).set_clip_path(brzeg)
        for w in W:
            luk((w / (w + 1), 0), 1 / (w + 1), **(dict(ec="#a9a79f", lw=1.1) if w == 1 else {}))
            for s in (1, -1):
                luk((1, s / w), 1 / w)
        for s in (2, 3):            # okregi stalego SWR
            luk((0, 0), (s - 1) / (s + 1), ls="--", ec="#8d8b84")
            q = (s - 1) / (s + 1) * 0.7071
            x.text(-q, -q, f"SWR {s}", fontsize=7, color="#6f6d67", ha="center", va="center", clip_on=True, bbox=dict(fc=TLO, ec="none", pad=.5), zorder=3)
        x.add_patch(matplotlib.patches.Rectangle((-1, -1e-9), 2, 2e-9, ec=SZARY, lw=.8, zorder=1))
        opis = dict(fontsize=8, color=SZARY, clip_on=True, zorder=3)
        for w in [0] + sorted(W):
            x.text((w - 1) / (w + 1), 0, przec(round(w * z0, 4)), ha="left", va="bottom", **opis)
            for s in (1, -1) if w else ():
                g = (1j * s * w - 1) / (1j * s * w + 1)
                x.text(1.07 * g.real, 1.07 * g.imag, ("+" if s > 0 else "−") + "j" + przec(round(w * z0, 4)), ha="center", va="center", **opis)

    def _sm_calosc(self):
        self.sm_lim = SMITH_CALY
        self.rysuj()

    def _sm_kolko(self, e):
        """Powiekszenie wokol kursora."""
        x = self._sm_os
        if x is None or e.inaxes is not x:
            return
        k = 0.8 if e.step > 0 else 1.25
        a, b, c, d = *x.get_xlim(), *x.get_ylim()
        n = (e.xdata - (e.xdata - a) * k, e.xdata + (b - e.xdata) * k, e.ydata - (e.ydata - c) * k, e.ydata + (d - e.ydata) * k)
        if n[1] - n[0] < 0.02:
            return
        self.sm_lim = n if n[1] - n[0] < SMITH_CALY[1] - SMITH_CALY[0] else SMITH_CALY
        x.set(xlim=self.sm_lim[:2], ylim=self.sm_lim[2:])
        self._sm_tlo = None
        self._sm_siatka(x, liczba(self.v_z0.get(), "SWR", 0.1, 1e5))
        self.plotno["smith"].draw_idle()

    def _sm_zapamietaj(self, e):
        c = self.plotno["smith"]
        if not c.is_saving():
            self._sm_tlo = c.copy_from_bbox(self.fig["smith"].bbox) if self._sm_os is not None else None

    def _sm_ruch(self, e):
        self._sm_mysz = e
        if not self._sm_czeka:
            self._sm_czeka = self.after(15, self._sm_ruch_teraz)

    def _sm_ruch_teraz(self):
        self._sm_czeka = None
        self._sm_kursor(self._sm_mysz)

    def _sm_odczyt(self, gx, gy):
        """Policzony punkt najblizszy polozeniu (gx, gy) na wykresie: (antena, f, Z). Bez interpolacji."""
        z0, w = liczba(self.v_z0.get(), "SWR", 0.1, 1e5), None
        for a in self._swr_krzywe():
            fs, z = self._smith_punkty(a)
            if not len(fs):
                continue
            d = np.abs((z - z0) / (z + z0) - complex(gx, gy))
            i = int(d.argmin())
            if w is None or d[i] < w[0]:
                w = (float(d[i]), a, float(fs[i]), complex(z[i]))
        return w and w[1:]

    def _sm_kursor(self, e):
        c, f, x = self.plotno["smith"], self.fig["smith"], self._sm_os
        if self._sm_tlo is None or x is None:
            return
        c.restore_region(self._sm_tlo)
        try:
            w = self._sm_odczyt(e.xdata, e.ydata) if e.inaxes is x else None
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            w = None
        if w:
            a, fa, z = w
            g = (z - z0) / (z + z0)
            x.draw_artist(x.plot([g.real], [g.imag], "o", color=a.kolor, ms=10, mec=TEKST, mew=1.4)[0])
            x.lines[-1].remove()
            self._ramka(c, f, [(t, a.kolor if i == 0 else TEKST) for i, t in enumerate(opis_smith(a.nazwa, fa, z, z0))],
                        lambda W, H, q: (8, H - q.height - 8 - 45))
        c.blit(f.bbox)

    @staticmethod
    def _ramka(c, f, nap, gdzie):
        """Rysuje ramke z wierszami (tekst, kolor) na gotowym obrazie; gdzie(W, H, wymiary) -> lewy dolny rog."""
        from matplotlib.offsetbox import AnnotationBbox, TextArea, VPacker
        box = VPacker(children=[TextArea(t, textprops=dict(color=k, family="DejaVu Sans Mono", size=9, weight="bold")) for t, k in nap], pad=2, sep=3)
        ab = AnnotationBbox(box, (0, 0), xycoords="figure pixels", box_alignment=(0, 0), frameon=True, bboxprops=dict(fc="#fffffff2", ec=SZARY, lw=.8, boxstyle="round,pad=0.3"))
        ab.set_figure(f)
        r = c.get_renderer()
        q = ab.get_window_extent(r)
        W, H = f.bbox.width, f.bbox.height
        px, py = gdzie(W, H, q)
        ab.xybox = ab.xy = (max(8, min(px, W - q.width - 6)), max(8, min(py, H - q.height - 6)))
        ab.draw(r)

    # ------------------------------------------------------- prady i napiecia
    def _moc(self):
        """(mnoznik wartosci z 1 W, moc). Szczytowe = skuteczne * pierwiastek z 2."""
        w = liczba(self.v_moc.get(), "Moc", 0.001, 1e6)
        return np.sqrt(w) * (np.sqrt(2) if self.v_rms.get() == WART[1] else 1.0), w

    @staticmethod
    def _przewody(a):
        """Przewody anteny policzone raz i zapamietane przy wyniku."""
        q = a.wynik["prady"]
        if "przewody" not in q:
            q["przewody"] = prady.przewody(q["druty"], [p for p in q["porty"] if p[0] != "V"], q["I"], q["h"])
        return q["przewody"]

    @staticmethod
    def _opis_przewodu(p, n):
        d = p["druty"]
        nr = str(d[0]) if len(d) == 1 else f"{d[0]}…{d[-1]}" if len(d) > 3 else ", ".join(map(str, d))
        return f"{'promiennik' if p['promiennik'] else 'przewód'} {n}: drut {nr} ({pl(p['dl'], 2)} m)"

    def _r_prady(self):
        L = [a for a in self._gotowe() if a.wynik.get("prady")]
        self._pr_tlo = self._pr_osie = None
        self.info_pr.config(text="")
        self.cb_pra.config(values=[PR_WSZ] + [f"{i}: {a.nazwa}" for i, a in enumerate(self.anteny, 1)])
        if self.pr_jedna:
            a = self.wybrana()
            self.v_pra.set(f"{self.anteny.index(a) + 1}: {a.nazwa}" if a else PR_WSZ)
            L = [b for b in rodzina([a] if a else []) if b.wynik and b.wynik.get("prady")]
        P = self._przewody(L[0]) if self.pr_jedna and L else []
        self.cb_prz.config(values=[PR_PROM] + [self._opis_przewodu(p, n) for n, p in enumerate(P, 1)], state="readonly" if P else "disabled")
        if self.pr_nr >= len(P) or self.pr_czyje is not (L[0] if P else None):
            self.pr_nr, self.pr_czyje = -1, L[0] if P else None
        rys = self.v_prw.get() == PR_WID[0]
        calosc = PR_CALE if rys else PR_PROM
        self.cb_prz.config(values=[calosc] + list(self.cb_prz.cget("values"))[1:])
        self.v_prz.set(self._opis_przewodu(P[self.pr_nr], self.pr_nr + 1) if self.pr_nr >= 0 else calosc)
        self.cb_prk.config(state="readonly" if rys else "disabled")
        self._pr_pkt = []
        self._pr_tabela(L)
        if not L:
            return self._pusty("prady", "Tu pojawi się rozkład prądu i napięcia.\nDodaj pliki i naciśnij „Oblicz”.")
        k, w = self._moc()
        f = self.fig["prady"]
        f.clear()
        if rys:
            return self._pr_rysunek(f, L, k, w)
        x, y = f.subplots(2, 1, sharex=True)
        self._pr_linie = []
        naj = []
        for a in L:
            q = a.wynik["prady"]
            R = [p for p in self._przewody(a) if p["promiennik"]] if self.pr_nr < 0 else [P[self.pr_nr]]
            if not R:                   # zasilanie tylko przez wezly bez drutow
                R = self._przewody(a)[:1]
            zr = {self._nr_seg(q, p) for p in q["porty"] if p[0] != "V"}
            for n, p in enumerate(R):
                I, U = q["I"][p["seg"]] * p["znak"] * k, q["U"][p["seg"]] * k
                ls = ("-", "--", ":", "-.")[n % 4] if not a.rodzic else (0, (6, 2, 1, 2, 1, 2))
                x.plot(p["s"], abs(I), color=a.kolor, lw=1.8, ls=ls, label=a.nazwa if n == 0 else None)
                y.plot(p["s"], abs(U), color=a.kolor, lw=1.8, ls=ls)
                m = [i for i, s in enumerate(p["seg"]) if s in zr]
                x.plot(p["s"][m], abs(I[m]), "o", color="#d03b3b", ms=6, mec=TLO, mew=1, zorder=5)
                self._pr_linie.append((a, n + 1 if len(R) > 1 else 0, p["s"], I, U))
                naj.append((float(abs(U).max()), float(abs(I).max()), a.nazwa))
        for o, t in ((x, "Prąd [A]"), (y, "Napięcie [V]")):
            o.set_ylabel(t, color=SZARY)
            o.set_ylim(0, max(o.get_ylim()[1], 1e-9))
            o.grid(color=SIATKA, lw=.8)
            o.tick_params(colors=SZARY)
            o.yaxis.set_major_formatter(lambda v, _: przec(round(v, 9)))
            for s in o.spines.values():
                s.set_visible(False)
        x.format_coord = lambda u, v: f"Kursor: {pl(u, 2)} m, {pl(v, 3)} A"
        y.format_coord = lambda u, v: f"Kursor: {pl(u, 2)} m, {pl(v, 1)} V"
        f.align_ylabels((x, y))
        y.set_xlabel("Położenie wzdłuż przewodu, od dolnego końca [m]", color=SZARY)
        y.xaxis.set_major_formatter(lambda v, _: przec(round(v, 6)).replace("-", "−"))
        f.suptitle(self._opis_warunkow(L) + f"\nmoc {przec(w)} W na antenę, wartości {self.v_rms.get()}", fontsize=9, color=TEKST)
        f.legend(*x.get_legend_handles_labels(), loc="outside lower center", ncols=min(2, len(L)), frameon=False, fontsize=8)
        self._pr_osie = (x, y)
        u, i = max(naj), max(naj, key=lambda q: q[1])
        self.info_pr.config(text=f"Największe: prąd {opis_wart(i[1], 'A')}" + (f" ({i[2][:18]})" if len(L) > 1 else "") + f", napięcie {opis_wart(u[0], 'V')}" + (f" ({u[2][:18]})" if len(L) > 1 else "")
                            + ("" if len(L) > 1 else "  •  czerwona kropka = zasilanie") + ("  •  napięcie nad gruntem przybliżone" if any(a.wynik["prady"]["przyblizone"] for a in L) else ""))
        self.plotno["prady"].draw_idle()

    def _pr_rysunek(self, f, L, k, w):
        """Rzut anteny z pradem i/lub napieciem odlozonym prostopadle do drutu. Skala krzywych wspolna dla wszystkich anten."""
        from matplotlib.collections import LineCollection, PolyCollection
        el, az = np.radians(self.pr_kat)
        M = np.array([[-np.sin(az), np.cos(az), 0], [-np.sin(el) * np.cos(az), -np.sin(el) * np.sin(az), np.cos(el)]]).T
        dane = []
        for a in L:
            q = a.wynik["prady"]
            A, B, _, W, S = prady.segmenty(q["druty"], q["h"])
            dane.append((a, q, A @ M, B @ M, (A + B) / 2, W, S))
        r = max([float(np.ptp(np.concatenate((d[2], d[3])), axis=0).max()) / 2 for d in dane] + [0.05])
        krz = [t for i, t in enumerate("IU") if self.v_prk.get() in (PR_KRZ[i], PR_KRZ[2])]
        wych = {t: 0.45 * r * self.pr_wys / max(max(float(abs(d[1][t]).max()) for d in dane), 1e-12) for t in krz}
        kol = len(L) if len(L) <= 4 else (len(L) + 1) // 2
        self._pr_osie, naj = [], {"I": (0, ""), "U": (0, "")}
        szer = max(400, self.karty.winfo_width() - 10) - (400 if self.v_prt.get() and not self._pr_wasko else 0)      # miejsce na rysunek
        obc = False
        for n, (a, q, A, B, C3, W, S) in enumerate(dane, 1):
            x = f.add_subplot(1 if len(L) <= 4 else 2, kol, n)
            self._pr_osie.append(x)
            C, t = C3 @ M, B - A
            dl = np.linalg.norm(t, axis=1)
            sr = (np.concatenate((A, B)).max(0) + np.concatenate((A, B)).min(0)) / 2
            x.add_collection(LineCollection(np.stack((A, B), 1), colors=TEKST, linewidths=2, capstyle="round", zorder=3))
            wszystkie = self._przewody(a)
            for nr, p in enumerate(wszystkie, 1):
                g, zn = p["seg"], p["znak"]
                for u in "IU":
                    m = float(abs(q[u][g]).max()) * k
                    naj[u] = max(naj[u], (m, ("mw " if a.rodzic else "") + str(self.anteny.index(a.glowna) + 1)))
                if self.pr_nr >= 0 and nr != self.pr_nr + 1:
                    continue
                # wektor prostopadly do drutu na rysunku: dla calego przewodu po tej samej stronie, w prawo albo w gore
                T = t[g] * zn[:, None]
                N = np.stack((-T[:, 1], T[:, 0]), 1) / np.maximum(dl[g], 1e-12)[:, None]
                N[dl[g] < 0.02 * np.linalg.norm(np.subtract(q["druty"][W[g[0]]].p2, q["druty"][W[g[0]]].p1)) / q["druty"][W[g[0]]].seg] = 0      # drut widziany od czola
                if (N @ (0.3, 1.0) * dl[g]).sum() < -1e-9:
                    N = -N
                K = {}
                for u in krz:
                    v = q[u][g] * (zn if u == "I" else 1)
                    zr = q[u][int(abs(q[u]).argmax())]
                    z = self._pr_znak_max(q, wszystkie) if u == "I" else zr
                    strona = np.where((v * np.conj(z)).real >= 0, 1.0, -1.0)        # druga strona = faza przeciwna do maksimum
                    K[u] = C[g] + N * (abs(v) * wych[u] * strona)[:, None]
                    ok = strona[1:] == strona[:-1]
                    x.add_collection(LineCollection(np.stack((K[u][:-1], K[u][1:]), 1)[ok], colors=a.kolor, linewidths=1.8 if u == "I" else 1.5,
                                                    linestyles="-" if u == "I" else (0, (4, 2)), zorder=4))
                    if u == "I":
                        x.add_collection(PolyCollection(np.stack((C[g][:-1], C[g][1:], K[u][1:], K[u][:-1]), 1)[ok], facecolors=a.kolor, alpha=.22, linewidths=0, zorder=2))
                    i = int(abs(v).argmax())
                    if np.isclose(abs(v[i]), abs(zr)):
                        d = K[u][i] - C[g[i]]
                        x.annotate(opis_wart(abs(v[i]) * k, "A" if u == "I" else "V"), K[u][i], (6 if d[0] >= 0 else -6, 0), textcoords="offset points",
                                   ha="left" if d[0] >= 0 else "right", va="center", fontsize=9, color=TEKST, weight="bold", zorder=8,
                                   bbox=dict(fc="#ffffffcc", ec="none", pad=1))
                for i in range(len(g)):
                    s = int(g[i])
                    self._pr_pkt.append((x, a, nr, p, s, C[s], [K[u][i] for u in krz], float(p["s"][i]), complex(q["I"][s] * zn[i] * k), complex(q["U"][s] * k), C3[s]))
            zas = [C[self._nr_seg(q, p)] for p in q["porty"] if p[0] != "V"]
            if zas:
                x.plot(*np.array(zas).T, "o", color="#d03b3b", ms=10, mec=TLO, mew=1, zorder=6)
            ob = [C[self._nr_seg(q, (o.drut, o.seg))] for o in a.m.obciazenia[:200] if o.drut < len(q["druty"]) and o.seg <= q["druty"][o.drut].seg]
            if ob:
                obc = True
                x.plot(*np.array(ob).T, "s", color=TEKST, ms=5, mec=TLO, mew=.8, zorder=6)
            z, dx, dy = self.pr_zoom
            m = r * 1.15 / z
            x.set_aspect("equal", adjustable="datalim")
            x.set(xlim=(sr[0] + dx * r - m, sr[0] + dx * r + m), ylim=(sr[1] + dy * r - m, sr[1] + dy * r + m))
            x.set_axis_off()
            x.format_coord = lambda u, v: ""
            if len(L) > 1:
                zn = max(10, int(szer / kol / 7.5) - 1)
                x.set_title(a.nazwa if len(a.nazwa) <= zn else a.nazwa[:zn - 1] + "…", fontsize=8, color=a.kolor)
        from matplotlib.lines import Line2D
        kl = L[0].kolor if len(L) == 1 else SZARY
        h = [Line2D([], [], color=kl, lw=1.8 if u == "I" else 1.5, ls="-" if u == "I" else (0, (4, 2)), label="prąd" if u == "I" else "napięcie") for u in krz]
        h.append(Line2D([], [], color="#d03b3b", marker="o", ls="", label="zasilanie"))
        if obc:
            h.append(Line2D([], [], color=TEKST, marker="s", ls="", ms=5, label="cewka / obciążenie"))
        f.legend(handles=h, loc="outside lower center", ncols=4, frameon=False, fontsize=8)
        import textwrap
        war = "\n".join(textwrap.fill(t, max(30, int(szer / 7))) for t in self._opis_warunkow(L).split("\n"))
        f.suptitle(war + f"\nmoc {przec(w)} W na antenę, wartości {self.v_rms.get()}", fontsize=9, color=TEKST)
        i, u = naj["I"], naj["U"]
        cz = lambda q: f" (antena {q[1]})" if len(L) > 1 else ""
        self.info_pr.config(text=f"Największe: prąd {opis_wart(i[0], 'A')}{cz(i)}, napięcie {opis_wart(u[0], 'V')}{cz(u)}"
                            + ("  •  napięcie nad gruntem przybliżone" if any(d[1]["przyblizone"] for d in dane) else "") + "\nPrzeciągnij: obrót  •  kółko: powiększ  •  Shift + kółko: wysokość krzywej  •  kliknij: segment w tabeli")
        self.plotno["prady"].draw_idle()

    @staticmethod
    def _pr_znak_max(q, P):
        """Prad (zespolony) w miejscu maksimum, w kierunku przewodu: odniesienie fazy dla strony, po ktorej rysuje sie krzywa."""
        p = max(P, key=lambda p: abs(q["I"][p["seg"]]).max())
        i = int(abs(q["I"][p["seg"]]).argmax())
        return q["I"][p["seg"][i]] * p["znak"][i]

    def _pr_calosc(self):
        self.pr_kat, self.pr_zoom, self.pr_wys = PR_KAT, (1.0, 0.0, 0.0), 1.0
        self.rysuj()

    def _pr_wolna(self, e):
        """Mysz steruje rysunkiem anteny, o ile na pasku narzedzi nie wlaczono przesuwania albo lupy."""
        return self._pr_pkt and e.inaxes in (self._pr_osie or ()) and not self.plotno["prady"].toolbar.mode

    def _pr_kolko(self, e):
        if not self._pr_wolna(e):
            return
        q = 1.2 ** (1 if e.button == "up" else -1)
        if "shift" in (e.key or ""):
            self.pr_wys = min(max(self.pr_wys * q, 0.2), 20)
        else:
            z, dx, dy = self.pr_zoom
            n = min(max(z * q, 0.5), 200)
            (x0, x1), (y0, y1) = e.inaxes.get_xlim(), e.inaxes.get_ylim()
            r = min(y1 - y0, x1 - x0) / 2 * z / 1.15
            self.pr_zoom = (n, dx + (e.xdata - (x0 + x1) / 2) / r * (1 - z / n), dy + (e.ydata - (y0 + y1) / 2) / r * (1 - z / n))
        self._odswiez_potem(20)

    def _pr_wcisnij(self, e):
        if e.dblclick and self._pr_wolna(e):
            self._pr_wcis = None
            return self._pr_calosc()
        self._pr_wcis = (e.x, e.y, self.pr_kat, False) if e.button == 1 and self._pr_wolna(e) else None

    def _pr_pusc(self, e):
        w, self._pr_wcis = self._pr_wcis, None
        if not w or w[3]:
            return
        p = self._pr_blisko(e)
        if p:
            _, a, _, _, s = p[:5]
            i = str(self.anteny.index(a.glowna))
            self.pr_zazn = (a, s)
            if i not in self.lista.selection():
                self.lista.selection_set(i)
            self._pr_tabela([x for x in self._gotowe() if x.wynik.get("prady") and (not self.pr_jedna or x.glowna is a.glowna)])
            if self.tab_pr.exists(str(s)):
                self.tab_pr.selection_set(str(s))
                self.tab_pr.see(str(s))
            self._pr_kursor(e)

    def _pr_blisko(self, e, px=30):
        """Segment, ktorego drut albo krzywa lezy najblizej kursora (do px pikseli)."""
        w = None
        L = [p for p in self._pr_pkt if p[0] is e.inaxes]
        if L:
            for i in range(1 + len(L[0][6])):
                Q = e.inaxes.transData.transform([p[5] if i == 0 else p[6][i - 1] for p in L])
                d = np.hypot(*(Q - (e.x, e.y)).T)
                j = int(d.argmin())
                if d[j] <= px and (w is None or d[j] < w[0]):
                    w = d[j], L[j]
        return w and w[1]

    def _pr_tabela(self, L):
        """Tabela wszystkich segmentow jednej anteny: prad i napiecie w srodku segmentu."""
        t, c = self.tab_pr, self.plotno["prady"].get_tk_widget()
        wasko = 1 < self.karty.winfo_width() < 760       # za malo miejsca na rysunek i tabele obok siebie
        if self._pr_wasko is None and wasko:
            self.v_prt.set(False)
        if self.karty.winfo_width() > 1:
            self._pr_wasko = wasko
        if not (self.v_prt.get() and L):
            self.ramka_pt.pack_forget()
            if not c.winfo_manager():
                c.pack(fill="both", expand=True)
            return
        if wasko:                       # tabela zamiast rysunku
            c.pack_forget()
            self.ramka_pt.pack(side="top", fill="both", expand=True)
        else:
            if not c.winfo_manager():
                self.ramka_pt.pack_forget()
                c.pack(fill="both", expand=True)
            self.ramka_pt.pack(side="right", fill="y", expand=False, before=c)
        a = self.wybrana()
        z = self.pr_zazn[0] if self.pr_zazn else None         # klikniety rysunek drugiego silnika
        a = z if z in L and z.glowna is a else a if a in L else L[0]
        k, _ = self._moc()
        klucz = (id(a.wynik), self.pr_nr, k)
        if klucz == self._pr_klucz:
            return
        self._pr_klucz = klucz
        n = f"{self.anteny.index(a.glowna) + 1}: {a.nazwa}"
        self.op_pt.config(text=n if len(n) <= 56 else n[:55] + "…")
        t.delete(*t.get_children())
        q = a.wynik["prady"]
        _, _, _, W, S = prady.segmenty(q["druty"], q["h"])
        zr = {self._nr_seg(q, p) for p in q["porty"] if p[0] != "V"}
        fz = lambda v: pl(round(np.degrees(np.angle(v))) + 0.0, 0) + "°" if abs(v) > 0 else "–"
        for nr, p in enumerate(self._przewody(a), 1):
            if self.pr_nr >= 0 and nr != self.pr_nr + 1:
                continue
            I, U = q["I"][p["seg"]] * p["znak"] * k, q["U"][p["seg"]] * k
            t.insert("", "end", f"p{nr}", text=f"{'promiennik' if p['promiennik'] else 'przewód'} {nr}", open=True, tags="p",
                     values=("maks.", cyfry(abs(I).max()), "", cyfry(abs(U).max()), ""))
            for s, i, c, u in zip(p["s"], p["seg"], I, U):
                t.insert(f"p{nr}", "end", str(i), text=f"{W[i] + 1} / {S[i]}" + (" ● zas." if i in zr else ""), tags="z" if i in zr else (),
                         values=(pl(s, 3), cyfry(abs(c)), fz(c), cyfry(abs(u)), fz(u)))
        self.pr_tab = a
        if self.pr_zazn and self.pr_zazn[0] is a and t.exists(str(self.pr_zazn[1])):
            t.selection_set(str(self.pr_zazn[1]))
            t.see(str(self.pr_zazn[1]))

    def _pt_wybor(self, _=None):
        s = [i for i in self.tab_pr.selection() if i.isdigit()]
        self.pr_zazn = (self.pr_tab, int(s[-1])) if s else None
        if self._pr_tlo is not None:
            self._pr_kursor(None)

    def _pt_kopiuj(self, _=None):
        """Zaznaczone wiersze do schowka, z tabulatorami (wkleja sie do Excela)."""
        t = self.tab_pr
        w = [t.item(i, "text") + "\t" + "\t".join(str(v).rstrip("°") for v in t.item(i, "values")) for i in t.selection()]
        if w:
            self.clipboard_clear()
            self.clipboard_append("\n".join(["Drut / segment\tPoł. [m]\tI [A]\tFaza I [°]\tU [V]\tFaza U [°]"] + w))
            self._stan(f"Skopiowano wierszy: {len(w)}.")
        return "break"

    def _pr_kursor_rys(self, e, c, f):
        """Zaznaczony segment i ramka przy kursorze na rysunku anteny."""
        p = self._pr_blisko(e) if e is not None and e.inaxes else None
        for q in [x for x in self._pr_pkt if self.pr_zazn and x[1] is self.pr_zazn[0] and x[4] == self.pr_zazn[1]][:1] + ([p] if p else []):
            for xy in [q[5]] + q[6]:
                l = q[0].plot(*[[v] for v in xy], "o", color=q[1].kolor if q is p else "#ffbf00", ms=8, mec=TEKST, mew=1.2, zorder=9)[0]
                q[0].draw_artist(l)
                l.remove()
        if p:
            _, a, nr, q, s, _, _, pol, I, U, xyz = p
            _, _, _, W, S = prady.segmenty(a.wynik["prady"]["druty"], 0)
            nap = [(a.nazwa if len(a.nazwa) <= 40 else a.nazwa[:39] + "…", a.kolor),
                   (f"{'promiennik' if q['promiennik'] else 'przewód'} {nr}, drut {W[s] + 1}, segment {S[s]} z {a.wynik['prady']['druty'][W[s]].seg}", TEKST),
                   (f"I = {opis_wart(abs(I), 'A')}, faza {pl(np.degrees(np.angle(I)), 0)}°", TEKST), (f"U = {opis_wart(abs(U), 'V')}, faza {pl(np.degrees(np.angle(U)), 0)}°", TEKST),
                   (f"położenie {pl(pol, 2)} m, wysokość {pl(xyz[2], 2)} m", TEKST)]
            self._ramka(c, f, nap, lambda W, H, b: (e.x + 18 if e.x + b.width + 24 < W else e.x - b.width - 18, e.y - b.height / 2))

    @staticmethod
    def _nr_seg(q, p):
        return sum(d.seg for d in q["druty"][:p[0]]) + p[1] - 1

    def _pr_zmiana(self, _=None):
        """Wybor anteny albo przewodu."""
        i = self.cb_pra.current()
        self.pr_jedna = i > 0
        self.pr_nr = self.cb_prz.current() - 1 if self.pr_jedna and _ is not None and _.widget is self.cb_prz else -1
        if i > 0 and str(i - 1) not in self.lista.selection():
            self.lista.selection_set(str(i - 1))
        self.rysuj()

    def _pr_zapamietaj(self, e):
        c = self.plotno["prady"]
        if not c.is_saving():
            self._pr_tlo = c.copy_from_bbox(self.fig["prady"].bbox) if self._pr_osie else None
            if self.pr_zazn and self._pr_pkt:
                self.after_idle(self._pr_kursor, None)

    def _pr_ruch(self, e):
        if self._pr_wcis and e.x is not None and (self._pr_wcis[3] or np.hypot(e.x - self._pr_wcis[0], e.y - self._pr_wcis[1]) > 4):
            x, y, (el, az), _ = self._pr_wcis
            self._pr_wcis = (x, y, (el, az), True)
            self.pr_kat = (min(max(el - (e.y - y) * 0.4, -90), 90), (az - (e.x - x) * 0.4 + 180) % 360 - 180)
            return self._odswiez_potem(15) if not self._opoz else None
        self._pr_mysz = e
        if not self._pr_czeka:
            self._pr_czeka = self.after(15, self._pr_ruch_teraz)

    def _pr_ruch_teraz(self):
        self._pr_czeka = None
        self._pr_kursor(self._pr_mysz)

    def _pr_odczyt(self, s):
        """Srodek segmentu najblizszy polozeniu s: [(antena, nr promiennika, polozenie, I, U)]. Bez interpolacji."""
        w = []
        for a, n, x, I, U in self._pr_linie:
            i = int(abs(x - s).argmin())
            if abs(x[i] - s) <= 0.75 * max(np.diff(x).max(initial=0), 2 * x[0]):
                w.append((a, n, float(x[i]), complex(I[i]), complex(U[i])))
        return w

    def _pr_kursor(self, e):
        c, f = self.plotno["prady"], self.fig["prady"]
        if self._pr_tlo is None or not self._pr_osie:
            return
        c.restore_region(self._pr_tlo)
        if self._pr_pkt:
            self._pr_kursor_rys(e, c, f)
            return c.blit(f.bbox)
        w = self._pr_odczyt(e.xdata) if e is not None and e.inaxes in self._pr_osie else []
        if w:
            for nr, o in enumerate(self._pr_osie):
                o.draw_artist(o.axvline(e.xdata, color=TEKST, lw=.9, ls=":"))
                o.lines[-1].remove()
                for a, _, s, I, U in w:
                    o.draw_artist(o.plot([s], [abs(U if nr else I)], "o", color=a.kolor, ms=7, mec=TLO, mew=1.2)[0])
                    o.lines[-1].remove()
            nap = [(f"{'':<17}{'poł. [m]':>9}{'I [A]':>9}{'faza':>7}{'U [V]':>9}{'faza':>7}", TEKST)]
            for a, n, s, I, U in w:
                t = (a.nazwa if len(a.nazwa) <= 14 else a.nazwa[:13] + "…") + (f" {n}" if n else "")
                nap.append((f"{t:<17}{pl(s, 2):>9}{cyfry(abs(I)):>9}{pl(np.degrees(np.angle(I)), 0) + '°':>7}{cyfry(abs(U)):>9}{pl(np.degrees(np.angle(U)), 0) + '°':>7}", a.kolor))
            x, y = self._pr_osie
            self._ramka(c, f, nap, lambda W, H, q: (e.x - q.width / 2, y.bbox.y1 - q.height if e.inaxes is x else x.bbox.y0))
        c.blit(f.bbox)

    def _csv_prady(self):
        """Prady i napiecia wszystkich segmentow widocznych anten."""
        L = [a for a in self._gotowe() if a.wynik.get("prady")]
        if not L:
            self._stan("Najpierw policz anteny.", True)
            return None
        k, w = self._moc()
        out = ["antena;przewod;promiennik;drut;segment;polozenie_m;x_m;y_m;z_m;prad_A;faza_pradu_st;napiecie_V;faza_napiecia_st;wartosci;moc_W;czestotliwosc_MHz;ziemia;grunt_er;grunt_mS_m;czubek_m;silnik;zasilanie_m;najnizszy_punkt_m;niekompletny;program;sha256_pliku"]
        for a in L:
            r, q = a.wynik, a.wynik["prady"]
            A, B, _, W, S = prady.segmenty(q["druty"], q["h"])
            C = (A + B) / 2
            kon = f"{self.v_rms.get()};{pl_csv(w, 3)};{pl_csv(r['f'], 4)};{silnik.ZIEMIE[r['ziemia']]};" + (f"{pl_csv(r['eps'])};{pl_csv(r['sigma'] * 1000, 3)}" if r["ziemia"] in ("mininec", "sommerfeld") else ";") + f";{pl_csv(r['czubek'])};{silnik.SILNIKI[r['silnik']]};{csv_wys(r)}"
            n = a.nazwa.replace(";", " ")
            for nr, p in enumerate(self._przewody(a), 1):
                for s, i, z in zip(p["s"], p["seg"], p["znak"]):
                    I, U = q["I"][i] * z * k, q["U"][i] * k
                    out.append(f"{n};{nr};{'tak' if p['promiennik'] else 'nie'};{W[i] + 1};{S[i]};{pl_csv(s, 4)};" + ";".join(pl_csv(v, 4) for v in C[i])
                               + f";{pl_csv(abs(I), 6)};{pl_csv(np.degrees(np.angle(I)))};{pl_csv(abs(U), 3)};{pl_csv(np.degrees(np.angle(U)))};{kon}{self._csv_znak(a)}")
        return out

    def _wiersze_pradow(self, r):
        """Sekcja karty „Dane i uwagi”: zrodla i obciazenia przy zadanej mocy."""
        q = r.get("prady")
        if not q:
            return []
        try:
            k, w = self._moc()
        except ValueError:
            return []
        x = lambda v: opis_wart(abs(v) * k, "V")
        i = lambda v: opis_wart(abs(v) * k, "A")
        t = [f"PRĄDY I NAPIĘCIA przy {przec(w)} W (wartości {self.v_rms.get()})"]
        t += [f"  Źródło {n}: {x(u)}, {i(c)}, moc {pl((u * np.conj(c)).real * w, 2)} W" for n, (u, c) in enumerate(q["zrodla"], 1)]
        t += [f"  Obciążenie {op}: {x(u)}, {i(c)}, strata {pl(p * w, 2)} W" for op, c, u, p in q["obciazenia"][:40]]
        t += [f"  … i {len(q['obciazenia']) - 40} kolejnych obciążeń"] if len(q["obciazenia"]) > 40 else []
        return t + [f"  Największy prąd w drucie: {i(abs(q['I']).max())}", f"  Największe napięcie na drucie względem otoczenia: {x(abs(q['U']).max())}", ""]

    def _wiersze_silnikow(self, a):
        """Porownanie obu silnikow dla zaznaczonej anteny."""
        d = a.drugi
        if not d or not d.wynik:
            return []
        try:
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            z0 = 50.0
        w = ["PORÓWNANIE SILNIKÓW", f"  {'':<9}{'zysk dBi':>9}{'kąt':>8}{'azymut':>8}{'AGT':>7}{'SWR':>8}   impedancja"]
        for r in (a.wynik, d.wynik):
            s = float(silnik.swr(np.array(r["Z"][0]), z0))
            w.append(f"  {silnik.SILNIKI[r['silnik']]:<9}{pl(r['max'], 2):>9}{kat(r['elew']) + '°':>8}{kat(r['azym']) + '°':>8}{pl(r['agt'], 3) if r['agt'] else '–':>7}{pl(s, 2) if s < 100 else '>100':>8}   "
                     + ", ".join(om(z) for z in r["Z"][:3]))
        q = 100 * self._roznica(a)
        w.append(f"  Różnica impedancji: {pl(q, 1)} %. " + ("Silniki są zgodne." if q <= 5 else
                 "Silniki się NIE zgadzają: SWR jest niepewny. Zrób test zbieżności (menu Dokładność): większą wagę ma wynik, który się nie zmienia i ma test średniego zysku bliższy 1. Rozstrzyga dopiero pomiar."))
        if d.wynik["uwagi"]:
            w += ["  Uwagi silnika momwire:"] + ["  ! " + x for x in d.wynik["uwagi"]]
        return w + [""]

    def _wiersze_zbieznosci(self, q, n):
        o, z0 = silnik.ocena_zbieznosci(q, self._z0()), self._z0()
        nazwa = lambda g: f"{g} na falę" if not g.startswith("x") else "obecny" if g == "x1" else f"obecny × {g[1:]}"
        w = [f"TEST ZBIEŻNOŚCI, silnik {n}: {o['status'].upper()}", "  " + o["opis"],
             f"  {'podział':<13}{'segm.':>6}{'segm./prom.':>13}{'zysk dBi':>10}{'AGT':>8}{'SWR':>8}   impedancja"]
        for p in q["poziomy"]:
            s = float(silnik.swr(np.array(p["Z"][0]), z0))
            w.append(f"  {nazwa(p['gest']):<13}{p['seg']:>6}{pl(p['da'], 1):>13}{pl(p['max'], 2):>10}{pl(p['agt'], 3) if p['agt'] else '–':>8}{pl(s, 2) if s < 100 else '>100':>8}   " + ", ".join(om(z) for z in p["Z"][:3]))
        w.append(f"  {'wielkość':<18}{'od obecnego':>13}{'ostatni krok':>14}{'próg':>9}   ocena")
        for m in o["miary"]:
            j, c, wsp = {"dB": (" dB", 2, 1), "%": (" %", 2 if m["klucz"] == "rezonans" else 1, 100), "Γ": ("", 3, 1)}[m["jedn"]]
            t = lambda v: "–" if v is None else pl(v * wsp, c) + j
            w.append(f"  {m['nazwa'] + (' (jako Γ)' if m['jedn'] == 'Γ' else ''):<18}{t(m['od']):>13}{t(m['krok']):>14}{t(m['prog']):>9}   {m['stan'] or ('z dala od rezonansu' if m['klucz'] == 'rezonans' and m['od'] is None else 'nieoceniony')}")
        a, b = q["poziomy"][0], q["poziomy"][-1]
        if a["rez"] is not None and b["rez"] is not None:
            w.append(f"  Rezonans przesunął się o {pl(1000 * (b['rez'] - a['rez']), 0)} kHz (szacunek z nachylenia reaktancji).")
        w.append(f"  Kąt maksimum: {kat(a['elew'])}° → {kat(b['elew'])}°" + ("" if b["dook"] else f"; przód/tył: {pl(a['fb'], 1)} → {pl(b['fb'], 1)} dB")
                 + (f"; charakterystyka do 10 dB poniżej maksimum zmieniła się do {pl(q['d_char'], 2)} dB" if q["d_char"] is not None else ""))
        if b["pominiete"]:
            w.append(f"  {b['pominiete']} grubych drutów zagęszczono słabiej albo wcale, więc ta ocena jest mniej pewna.")
        return w + (["  Dalej nie liczono: " + "; ".join(q["dalej"])] if q["dalej"] else [])

    def _wiersze_oceny(self, a):
        """Osobne oceny jakosci. Celowo nie ma jednej oceny ogolnej."""
        r, q = a.wynik, self._roznica(a)
        agt = r["agt"]
        w = ["OCENA WYNIKU", "  Odczyt pliku:        " + ("NIEKOMPLETNY, zob. początek karty" if a.niepelna else "pełny" + (", są ostrzeżenia" if a.m.ostrzezenia else "")),
             "  Test średniego zysku: " + ("nie policzono" if not agt else f"{pl(agt, 3)}, " + ("dobry" if abs(agt - 1) <= silnik.AGT_ZLE else "SŁABY, impedancja niepewna"))]
        w.append("  Zbieżność:           " + ("; ".join(f"{b.zbiez_silnik}: {silnik.ocena_zbieznosci(b.zbiez, self._z0())['status']}" for b in rodzina([a]) if b.zbiez) or "nieoceniona (menu Dokładność)"))
        w.append("  Zgodność silników:   " + ("nie porównano" if q is None else f"różnica impedancji {pl(100 * q, 1)} %, " + ("zgodne" if q <= .05 else "NIEZGODNE")))
        w.append("  Pomiar anteny:       " + ("dodany, porównanie niżej" if self.pomiary else "brak, wynik jest tylko obliczeniem"))
        P = silnik.powody_dwoch(r)
        if P and q is None:
            w.append("  Policz tę antenę także drugim silnikiem (menu Dokładność). Powód: " + "; ".join(P) + ".")
        return w + [""]

    def _wiersze_kontroli(self, a):
        """Warunki obliczen potrzebne do ich powtorzenia."""
        r, q = a.wynik, a.wynik["podzial"]
        mw = r["silnik"] == "momwire"
        w = ["KONTROLA OBLICZEŃ", f"  Program: AntenyNEC {WERSJA}, silnik {silnik.SILNIKI[r['silnik']]} ({wersja_biblioteki(r['silnik'])}), Python {sys.version.split()[0]}",
             "  Suma SHA-256 pliku: " + (getattr(a.m, "suma", "") or "nie można odczytać pliku") + (" (wymiary zmienione w programie)" if a.zmiany else ""),
             f"  Segmentów: {q['seg']}, długość od {pl(q['dl_min'][0], 4)} do {pl(q['dl_max'][0], 4)} λ (najdłuższy w drucie {q['dl_max'][1]})",
             f"  Najkrótszy segment względem grubości: {pl(q['da'][0], 1)} promienia drutu (drut {q['da'][1]})"]
        if not mw:
            if q["krotkie"]:
                w.append(f"    Segmenty krótsze niż 8 promieni: {q['krotkie']}. " + ("Plik włącza rozszerzone jądro (EK)." if q["ek"] else "W próbach z prostym drutem zmieniało to impedancję o ok. 3 %, także przy 1 promieniu."))
            w.append("  Jądro NEC2: " + ("rozszerzone (EK z pliku)" if q["ek"] else "zwykłe cienkodrutowe"))
            w.append("  Korekcja skoków średnicy (Leeson): " + ("zastosowana, zob. „Skoki średnicy”" if any("liczone jako" in x for x in r["skoki"]) else "nie zastosowana"))
        w += [f"  Uwaga: {t}. Impedancja NEC2 mocno zależy tu od podziału." for t in q["zrodla"]] if not mw else []
        w.append("  Test średniego zysku: liczony " + ("w wolnej przestrzeni" if r["ziemia"] == "wolna" else "nad idealną ziemią") + (", z wyłączonymi stratami drutów i obciążeń" if r["strat_agt"] else "; model nie ma strat"))
        if r["ziemia"] in ("mininec", "sommerfeld"):
            w.append(f"  Grunt: εr {przec(r['eps'])}, σ {przec(round(r['sigma'] * 1000, 4))} mS/m; " + ("wpływa na charakterystykę, a prądy i impedancja są jak nad idealną ziemią" if r["ziemia"] == "mininec" else "wpływa na prądy, impedancję i charakterystykę"))
        return w + [""]

    def _wiersze_doboru(self, r):
        """Niepewnosc impedancji i SWR z automatycznego doboru podzialu."""
        d = r.get("dobor")
        if not d:
            return ["  Niepewność impedancji: nieznana. Wybierz „Segmentów na falę” = automatycznie albo zrób test zbieżności."]
        try:
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            z0 = 50.0
        nazwa = lambda g: f"{g} na falę" if not str(g).startswith("x") else "z pliku" if g == "x1" else f"z pliku × {str(g)[1:]}"
        w = [f"  AUTOMATYCZNY PODZIAŁ: {nazwa(d['gest'])}, segmentów {d['seg']}"]
        for i, (a, b, c, e) in enumerate(d["zakres"], 1):
            s1, s2 = silnik.swr_zakres((a, b, c, e), z0)
            w.append((f"    Źródło {i}: " if len(d["zakres"]) > 1 else "    ") + f"R od {pl(a, 1)} do {pl(b, 1)} Ω, X od {pl(c, 1)} do {pl(e, 1)} Ω, SWR względem {przec(z0)} Ω od {pl(s1, 2)} do {pl(min(s2, SWR_MAX), 2)}")
        if len(d["poziomy"]) == 1:
            w.append("    ! Udało się policzyć tylko jeden podział, więc niepewność jest NIEZNANA.")
        elif d["brzeg"]:
            w.append("    Najlepszy był najgęstszy policzony podział, więc zakres rozszerzono symetrycznie.")
        if d["skok"]:
            w.append("    ! Zakres NIE obejmuje błędu od nieskorygowanego skoku średnicy (ostrzeżenie niżej). Prawdziwy błąd może być dużo większy.")
        w += [f"    {nazwa(p['gest']):<14}{p['seg']:>6} segm.  " + (f"AGT {pl(p['agt'], 3)}" if p["agt"] else "AGT –") + f"  zysk {pl(p['max'], 2)} dBi  Z " + ", ".join(om(z) for z in p["Z"][:3]) for p in d["poziomy"]]
        return w + ["    Dalej nie liczono: " + "; ".join(d["pominiete"])] * bool(d["pominiete"])

    def _wiersze_pomiaru(self, a):
        """Porownanie pomiarow z zaznaczona antena, w zmierzonym punkcie najblizszym jej czestotliwosci."""
        if not self.pomiary:
            return []
        try:
            z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        except ValueError:
            z0 = 50.0
        w = [f"POMIAR Z ANALIZATORA (SWR względem {przec(z0)} Ω)"]
        for q in self.pomiary:
            qz = self._krzywa(q, False)[1]          # przy antenie; pomiar przez kabel jest przeliczony
            s = silnik.swr(qz, z0)
            w.append(f"  {q.nazwa}: {len(q.f)} punktów, {pl(q.f[0], 3)}–{pl(q.f[-1], 3)} MHz, odniesienie {przec(q.r0)} Ω" + (", przeliczony przez kabel na zaciski anteny" if self._kabel() and self.v_kp.get() else ""))
            f1, f2 = self._swr_widok()[1]
            m = (q.f >= f1) & (q.f <= f2)
            if m.any():
                i = int(np.where(m)[0][s[m].argmin()])
                w.append(f"    Najmniejszy SWR w zakresie {pl(f1, 3)}–{pl(f2, 3)} MHz: {pl(min(s[i], SWR_MAX), 2)} przy {pl(q.f[i], 3)} MHz")
            if a and a.wynik:
                r = a.wynik
                if not q.f[0] <= r["f"] <= q.f[-1]:
                    w.append(f"    Częstotliwość anteny {pl(r['f'], 3)} MHz jest poza zakresem pomiaru.")
                    continue
                i, z = int(np.abs(q.f - r["f"]).argmin()), r["Z"][0]
                gam = abs((qz[i] - z0) / (qz[i] + z0) - (z - z0) / (z + z0))
                w += [f"    Pomiar przy {pl(q.f[i], 3)} MHz: {om(qz[i])}, SWR {pl(min(s[i], SWR_MAX), 2)}",
                      f"    Model przy {pl(r['f'], 3)} MHz: {om(z)}, SWR {pl(float(silnik.swr(np.array(z), z0)), 2)}",
                      f"    Różnica (pomiar − model): R {pl(qz[i].real - z.real, 1)} Ω, X {pl(qz[i].imag - z.imag, 1)} Ω, współczynnik odbicia {pl(gam, 3)}"]
            w += ["    ! " + u for u in q.uwagi]
        return w + ["  Pomiar przez kabel zmienia R i X, a tłumienie kabla zaniża SWR. Kalibruj na zaciskach anteny albo przelicz pomiar w oknie „Kabel”.", ""]

    def _r_dane(self):
        T = self.txt
        T.config(state="normal")
        T.delete("1.0", "end")
        a = self.wybrana()
        if not a:
            T.insert("end", "\n".join(self._wiersze_pomiaru(None) + ["Dodaj plik i zaznacz antenę na liście."]))
        else:
            m, r = a.m, a.wynik
            w = [f"{m.tytul}", f"Plik: {m.plik}", f"Format: {m.format}", f"Częstotliwość w pliku: {m.f:g} MHz",
                 f"Ziemia w pliku: {silnik.ZIEMIE[m.ziemia]}" + (f", εr {m.eps:g}, σ {m.sigma * 1000:g} mS/m" if m.ziemia in ("mininec", "sommerfeld") else ""), ""]
            if m.niepelny:
                w += ["WYNIK NIEKOMPLETNY: program nie uwzględnia części pliku"] + ["  ! " + x for x in m.niepelny] + [""]
            if a.zmiany:
                w += ["ZMIENIONE WYMIARY (plik na dysku bez zmian)"] + ["  " + x for x in m.zmiany] + [""]
            if m.ostrzezenia:
                w += ["OSTRZEŻENIA (wynik może różnić się od programu źródłowego)"] + ["  ! " + x for x in m.ostrzezenia] + [""]
            if not r:
                ost = czytniki.skoki(m, h=m.wysokosc)[2]
                if ost and not m.ostrzezenia:
                    w.append("OSTRZEŻENIA (wynik może różnić się od programu źródłowego)")
                w += ["  ! " + x for x in ost] + ([""] if ost else [])
            for b in rodzina([a]):
                if b.blad:
                    w += ["BŁĄD OBLICZEŃ" + (" (drugi silnik)" if b.rodzic else ""), "  " + b.blad, ""]
            if r:
                w += ["WYNIK", f"  Silnik: {silnik.SILNIKI[r['silnik']]}", f"  Warunki: {r['f']:g} MHz, {silnik.ZIEMIE[r['ziemia']]}" + (f", {'podniesiona' if r['h'] > 0 else 'opuszczona'} o {przec(abs(round(r['h'], 4)))} m względem współrzędnych w pliku" if abs(r["h"]) > 1e-6 else ""),
                      f"  Zysk maksymalny: {pl(r['max'], 2)} dBi = {pl(r['max'] - DBD, 2)} dBd przy kącie {kat(r['elew'])}°{' (najbliższy horyzontu z wielu równorzędnych)' if r['pierscien'] else ''}, azymut {kat(r['azym'])}°",
                      "  Promieniowanie dookólne" + f" (różnica w azymucie {pl(r['zmiennosc'], 2)} dB)" if r["zmiennosc"] < 0.5
                      else f"  Przód/tył: {pl(r['fb'], 1)} dB; największa różnica w azymucie {pl(min(r['zmiennosc'], 99), 1)} dB",
                      f"  Najwyższy punkt anteny: {pl(r['czubek'], 2)} m" + (" (w wolnej przestrzeni bez znaczenia)" if r["ziemia"] == "wolna" else " nad ziemią"),
                      "  Punkt zasilania: " + (f"brak ({a.wysokosci()['opis']})" if r["zas"] is None else f"{pl(r['zas'], 2)} m" + (f" ({a.wysokosci()['opis']})" if a.wysokosci()["opis"] else "")) + f"; najniższy punkt anteny: {pl(r['dol'], 2)} m",
                      *[f"  Impedancja źródła {i + 1}: {z.real:.1f} {'+' if z.imag >= 0 else '−'} j{abs(z.imag):.1f} Ω" for i, z in enumerate(r["Z"])]]
                w += self._wiersze_doboru(r)
                if r["Zk"]:
                    try:
                        z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
                    except ValueError:
                        z0 = 50.0
                    w.append(f"  R × AGT (szacunek z bilansu mocy): {pl(r['Zk'].real, 1)} Ω; SWR względem {z0:g} Ω: {pl(float(silnik.swr(np.array(r['Zk']), z0)), 2)}")
                if r["sprawnosc"] and r["sprawnosc"] < 0.999:
                    w.append(f"  Straty w drutach i obciążeniach: {pl(-10 * np.log10(r['sprawnosc']), 2)} dB (uwzględnione w zysku)")
                if r["agt"]:
                    w.append(f"  Test średniego zysku: {pl(r['agt'], 3)} (idealnie 1; zysk " + ("poprawiono o ten współczynnik)" if r["popraw"] else "NIE został poprawiony)"))
                w.append(f"  Siatka kątów: {r['dth']:g}° × {r['dph']:g}°, między punktami interpolacja")
                if r["sprawnosc_sieci"] < 0.999:
                    w.append(f"  Straty w liniach i sieciach: {pl(-10 * np.log10(r['sprawnosc_sieci']), 2)} dB")
                if r["skoki"]:
                    w += ["  Skoki średnicy:"] + ["    " + x for x in r["skoki"]]
                w += ["  ! " + x for x in r["uwagi"]] + [""]
                w += self._wiersze_oceny(a) + self._wiersze_kontroli(a)
                w += self._wiersze_silnikow(a)
                w += self._wiersze_pradow(r)
            w += self._wiersze_kabla(a)
            w += self._wiersze_pomiaru(a)
            for q, n in ((b.zbiez, b.zbiez_silnik) for b in rodzina([a]) if b.zbiez):
                w += self._wiersze_zbieznosci(q, n)
                if q["zk1"] and q["zk2"]:
                    w.append(f"  R × AGT: {pl(q['zk1'].real, 1)} → {pl(q['zk2'].real, 1)} Ω, zmiana {pl(100 * abs(q['zk2'].real / q['zk1'].real - 1), 1)} % (sama rezystancja)")
                w.append("")
            if m.uwagi:
                w += ["UWAGI"] + ["  - " + x for x in m.uwagi] + [""]
            for t, lst in (("ŹRÓDŁA", m.zrodla), ("OBCIĄŻENIA", m.obciazenia), ("LINIE I SIECI", m.sieci)):
                if lst:
                    w += [t] + ["  " + (q.opis or "?") + (" (prądowe)" if getattr(q, "prad", False) else "") for q in lst[:40]]
                    w += ([f"  … i {len(lst) - 40} kolejnych"] if len(lst) > 40 else []) + [""]
            w += ["DRUTY", "   nr       x1       y1       z1       x2       y2       z2   promień mm  segm."]
            for i, d in enumerate(m.druty[:400], 1):
                w.append(f"{i:5d}" + "".join(f"{v:9.3f}" for v in (*d.p1, *d.p2)) + f"{d.r * 1000:13.3f}{d.seg:7d}")
            T.insert("end", "\n".join(w))
        T.config(state="disabled")

    # ------------------------------------------------------------------ zapis
    def _karta(self):
        i = self.karty.index("current")
        return (list(self.fig) + ["char"])[i]

    def zapisz_png(self):
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".png", filetypes=[("Obraz PNG", "*.png")], initialdir=self.folder, initialfile="wykres.png")
        if p:
            try:
                self.fig[self._karta()].savefig(p, dpi=150)
            except (OSError, ValueError) as e:
                return self._stan(f"Nie zapisano wykresu: {opis_os(e)}.", True)
            self._stan("Zapisano: " + p)

    def _csv_swr(self):
        """Krzywe SWR policzone i zmierzone, wszystkie punkty."""
        L = self._swr_krzywe()
        if not L:
            self._stan("Najpierw naciśnij „Policz SWR” albo dodaj pomiar.", True)
            return None
        z0 = liczba(self.v_z0.get(), "SWR", 0.1, 1e5)
        t = lambda v, n: "" if v is None or not np.isfinite(v) else pl_csv(v, n)
        out = ["antena;rodzaj;czestotliwosc_MHz;SWR;RL_dB;Rs_om;Xs_om;Rp_om;Xp_om;Ls_uH;Cs_pF;modul_odbicia;faza_odbicia_st;SWR_wzgledem_om;ziemia;grunt_er;grunt_mS_m;czubek_m;silnik;segmentow_na_fale_maa;zasilanie_m;najnizszy_punkt_m;miejsce;kabel;niekompletny;program;sha256_pliku"]
        k = self._kabel()
        msc = f";{'przy nadajniku' if self._za_kablem() else 'przy antenie'};{kabel.opis(k).replace(',', '.') if k else ''}"
        for a in L:
            pom, n = a in self.pomiary, a.nazwa.replace(";", " ")
            dop = getattr(a, "uklad", None)
            if dop:
                n += " + " + a.opis.replace(",", ".")
            if pom:
                kon = "pomiar;;;;;;;"
            else:
                q = a.war_swr
                kon = f"{silnik.ZIEMIE[q['ziemia']]};" + (f"{pl_csv(q['eps'])};{pl_csv(q['sigma'] * 1000, 3)}" if q["ziemia"] in ("mininec", "sommerfeld") else ";") \
                    + f";{pl_csv(q['czubek'])};{silnik.SILNIKI[q['silnik']]};" + (str(a.gest_swr).replace("mmana", JAK_MMANA).replace("auto", AUTO) if a.m.format.startswith("MMANA") else "") + ";" + csv_wys(q)
            zn = self._csv_znak(None if pom else a)
            for f, z in zip(*self._krzywa(a)):
                e, g = silnik.zastepcze(z, f), (z - z0) / (z + z0)
                zly = z.real <= 0           # SWR i RL nie maja wtedy sensu
                s, rl = float(silnik.swr(z, z0)), float(silnik.return_loss(z, z0))
                out.append(f"{n};{'pomiar' if pom else 'model z dopasowaniem' if dop else 'model'};{pl_csv(f, 6)};" + (";" if zly else f"{pl_csv(s, 4)};{t(rl, 3)}")
                           + f";{pl_csv(z.real, 3)};{pl_csv(z.imag, 3)};{t(e['Rp'], 3)};{t(e['Xp'], 3)};" + (t(e["Ls"] * 1e6, 5) if e["Ls"] else "") + ";" + (t(e["Cs"] * 1e12, 3) if e["Cs"] else "")
                           + f";{pl_csv(abs(g), 5)};{pl_csv(np.degrees(np.angle(g)))};{pl_csv(z0)};{kon}{msc}{zn}")
        return out

    def _csv_znak(self, a):
        if a is None:
            return f";;AntenyNEC {WERSJA};"
        a = getattr(a, "a", a)          # krzywa z dopasowaniem wskazuje na swoja antene
        return f";{'tak' if a.niepelna else 'nie'};AntenyNEC {WERSJA};{getattr(a.m, 'suma', '')}"

    def zapisz_csv(self):
        L, k = self._gotowe(), self._karta()
        if not L and k not in ("swr", "smith"):
            return self._stan("Najpierw policz anteny.", True)
        pr = k in ("prady", "swr", "smith")
        if pr:
            try:
                w = self._csv_prady() if k == "prady" else self._csv_swr()
            except ValueError as e:
                return self._stan(str(e), True)
            if not w:
                return
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", filetypes=[("CSV", "*.csv")], initialdir=self.folder, initialfile={"prady": "prady_i_napiecia.csv", "swr": "swr.csv", "smith": "swr.csv"}.get(k, "charakterystyki.csv"))
        if not p:
            return
        if pr:
            return self._zapisz_wiersze(p, w)
        w = ["antena;przekroj;azymut_st;wzniesienie_st;zysk_dBi;zysk_dBd;pole;czestotliwosc_MHz;ziemia;grunt_er;grunt_mS_m;czubek_m;silnik;AGT;poprawka_AGT;segmentow_na_fale_maa;korekcja_srednic;zasilanie_m;najnizszy_punkt_m;niekompletny;program;sha256_pliku"]
        for a in L:
            (ph, g), _, (e, _), (az, el), _ = self.ciecia(a)
            r, q = a.wynik, dict(POLE)[self.v_pole.get()]
            kon = f"{self.v_pole.get()};{pl_csv(r['f'], 4)};{silnik.ZIEMIE[r['ziemia']]};" + (f"{pl_csv(r['eps'])};{pl_csv(r['sigma'] * 1000, 3)}" if r["ziemia"] in ("mininec", "sommerfeld") else ";") \
                + f";{pl_csv(r['czubek'])};{silnik.SILNIKI[r['silnik']]};{pl_csv(r['agt'], 3) if r['agt'] else ''};{'tak' if r['popraw'] else 'nie'};" + (str(a.gest or a.podpis[-2]).replace("mmana", JAK_MMANA) if a.podpis and a.m.format.startswith("MMANA") else "") + (";tak" if any("liczone jako" in s for s in r["skoki"]) else ";nie") + ";" + csv_wys(r) + self._csv_znak(a)
            n = a.nazwa.replace(";", " ")
            w += [f"{n};poziom;{pl_csv(u)};{pl_csv(el)};{pl_csv(v)};{pl_csv(v - DBD)};{kon}" for u, v in zip(ph, g)]
            for b in (az, (az + 180) % 360):
                w += [f"{n};pion;{pl_csv(b)};{pl_csv(u)};{pl_csv(v)};{pl_csv(v - DBD)};{kon}" for u, v in zip(e, silnik.zysk_w(r, e, b, q))]
        self._zapisz_wiersze(p, w)

    def _zapisz_wiersze(self, p, w):
        try:
            with open(p, "w", encoding="utf-8-sig", newline="") as fh:
                fh.write("\r\n".join(w))
        except OSError as e:
            return self._stan(f"Nie zapisano danych: {opis_os(e)}. Jeśli plik jest otwarty w Excelu, zamknij go albo wybierz inną nazwę.", True)
        self._stan("Zapisano: " + p)

    def zapisz_opis(self):
        """Tresc karty „Dane i uwagi” zaznaczonej anteny jako plik tekstowy."""
        a = self.wybrana()
        if not a:
            return self._stan("Zaznacz antenę na liście.", True)
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".txt", filetypes=[("Tekst", "*.txt")], initialdir=self.folder,
                                         initialfile=os.path.splitext(a._nazwa)[0] + "_dane.txt")
        if not p:
            return
        self._r_dane()
        stare = ["UWAGA: ustawienia zmieniono po obliczeniu. Wynik dotyczy poprzednich warunków.", ""] if self._nieaktualna(a) else []
        self._zapisz_wiersze(p, stare + self.txt.get("1.0", "end").rstrip().split("\n"))

    def zapisz_nec(self):
        a = self.wybrana()
        if not a:
            return self._stan("Zaznacz antenę na liście.", True)
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".nec", filetypes=[("NEC", "*.nec")], initialdir=self.folder,
                                         initialfile=os.path.splitext(a.nazwa)[0] + "_eksport.nec")
        if not p:
            return
        if os.path.normcase(os.path.abspath(p)) in {os.path.normcase(os.path.abspath(b.m.plik)) for b in self.anteny}:
            return self._stan("Wybierz inną nazwę. Program nie nadpisuje pliku źródłowego.", True)
        try:
            q = self._parametry(a)
            g = self._gestosc()
            if g == "auto":
                if not a.gest or self._nieaktualna(a):
                    return self._stan("Podział automatyczny: najpierw naciśnij „Oblicz”, potem zapisz plik.", True)
                g = a.gest
            a_m = self._wczytaj(a.m.plik, g, q["f"], a.zmiany)      # podzial wedlug obecnych ustawien, jak w obliczeniach
            a_m.f = q["f"]
            uw = czytniki.zapisz_nec(a_m, p, q["ziemia"], q["eps"], q["sigma"], q["h"])
        except OSError as e:
            return self._stan(f"Nie zapisano pliku: {opis_os(e)}.", True)
        except (czytniki.BladPliku, ValueError) as e:
            return self._stan(str(e), True)
        self._stan("Zapisano: " + p)
        if uw:
            messagebox.showwarning("Plik zapisano z uproszczeniami", "\n\n".join(uw), parent=self)

    def pomoc(self, rozdzial=None):
        """Okno pomocy: spis rozdzialow, tresc z pliku pomoc.txt i wyszukiwanie."""
        try:
            with open(PLIK_POMOCY, encoding="utf-8-sig") as fh:
                R = rozdzialy_pomocy(fh.read())
        except OSError as e:
            return self._stan(f"Brak pliku pomocy: {e}", True)
        o = self.okno_pomocy = tk.Toplevel(self)
        o.title(f"Pomoc – AntenyNEC {WERSJA}")
        o.geometry(f"{min(1020, self.winfo_screenwidth() - 60)}x{min(680, self.winfo_screenheight() - 110)}")
        g = ttk.Frame(o, padding=8)
        g.pack(fill="x")
        ttk.Label(g, text="Szukaj").pack(side="left")
        v = tk.StringVar()
        en = ttk.Entry(g, textvariable=v, width=30)
        en.pack(side="left", padx=6)
        wynik = ttk.Label(g, text="Enter = następne miejsce", foreground=SZARY)
        lst = tk.Listbox(o, width=34, activestyle="none", exportselection=False, relief="flat", font=("Segoe UI", 10), bg="#f3f2ee")
        lst.pack(side="left", fill="y", padx=(8, 0), pady=(0, 8))
        t = tk.Text(o, wrap="word", padx=16, pady=10, font=("Segoe UI", 10), relief="flat", spacing3=5)
        sb = ttk.Scrollbar(o, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        t.tag_configure("h1", font=("Segoe UI", 15, "bold"), spacing1=16, spacing3=8)
        t.tag_configure("h2", font=("Segoe UI", 11, "bold"), spacing1=10)
        t.tag_configure("li", lmargin1=14, lmargin2=28)
        t.tag_configure("pre", font=("Consolas", 10), lmargin1=14, lmargin2=14, spacing3=0)
        t.tag_configure("znal", background="#ffe08a")
        for n, (tyt, akapity) in enumerate(R):
            lst.insert("end", " " + tyt)
            t.mark_set(f"r{n}", "end-1c")
            t.mark_gravity(f"r{n}", "left")
            t.insert("end", tyt + "\n", "h1")
            for tag, x in akapity:
                t.insert("end", x + "\n", tag)
        t.config(state="disabled")

        def idz(n):
            lst.selection_clear(0, "end")
            lst.selection_set(n)
            lst.see(n)
            t.update_idletasks()
            t.yview(f"r{n}")
        lst.bind("<<ListboxSelect>>", lambda e: idz(lst.curselection()[0]) if lst.curselection() else None)
        self._szuk = "1.0"

        def szukaj(_=None):
            s = v.get().strip()
            t.tag_remove("znal", "1.0", "end")
            if not s:
                return
            p = t.search(s, self._szuk, nocase=True, stopindex="end") or t.search(s, "1.0", nocase=True, stopindex="end")
            if not p:
                return wynik.config(text="Nie znaleziono.")
            k = f"{p}+{len(s)}c"
            t.tag_add("znal", p, k)
            t.see(p)
            self._szuk = k
            wynik.config(text="Enter = następne miejsce")
        en.bind("<Return>", szukaj)
        ttk.Button(g, text="Znajdź", command=szukaj).pack(side="left")
        wynik.pack(side="left", padx=8)
        o.bind("<Escape>", lambda e: o.destroy())
        n = next((i for i, (tyt, _) in enumerate(R) if rozdzial and rozdzial in tyt), 0)
        o.after(60, lambda: idz(n))
        en.focus_set()

    def pomoc_karty(self):
        """F1: pomoc do otwartej karty."""
        self.pomoc(["Karta „Charakterystyki”", "Karta „Pion", "Karta „Geometria”", "Karta „SWR”", "Karta „Wykres Smitha”", "Karta „Prądy”", "Karta „Dane"][self.karty.index("current")])

    def o_programie(self):
        messagebox.showinfo("O programie", f"AntenyNEC {WERSJA}, {WYDANIE}\n" + (f"Liczy anteny do {waznosc.data()}. Wersja oficjalna będzie darmowa i bez daty końca.\n" if waznosc.WAZNA_DO else "") + "© 2026 Robert Goryl EI6KD\n\nSilniki obliczeń:\n• NEC2 (nec2++ / PyNEC, GPL-3.0)\n• momwire (S. Burns, MIT)\nWykresy: Matplotlib\n"
                            "Układ plików EZNEC: na podstawie projektów Ez2Nec i antennaknobs\n\nLicencja: GNU GPL 3, bez gwarancji. Program jest darmowy i wolno go przekazywać dalej. Wyniki możesz swobodnie publikować. Szczegóły: LICENCJA.txt.\n\nWersja testowa. Ważne wyniki sprawdź w programie źródłowym.", parent=self)

    def zamknij(self):
        if self.zadania or self._stroi or self._tlo:
            self._tlo = None
            self.przerwij()
        if self.pula:
            self.pula.shutdown(wait=False, cancel_futures=True)
        self.destroy()


def rozdzialy_pomocy(tekst):
    """pomoc.txt -> [(tytul, [(tag, akapit)])]. '# ' = rozdzial, '## ' = podtytul, '- ' = punkt, 4 spacje = tabela."""
    R, ciag = [], False
    for w in tekst.splitlines():
        s = w.strip()
        if w.startswith("# "):
            R.append((s[2:], []))
            ciag = False
        elif not R or not s:
            ciag = False
        elif w.startswith("## "):
            R[-1][1].append(("h2", s[3:]))
            ciag = False
        elif w.startswith("    "):
            R[-1][1].append(("pre", w[4:].rstrip()))
            ciag = False
        elif w.startswith("- ") or not ciag:
            R[-1][1].append(("li", "•  " + s[2:]) if w.startswith("- ") else ("p", s))
            ciag = True
        else:                       # ciag dalszy akapitu zlamanego w pliku
            tag, x = R[-1][1][-1]
            R[-1][1][-1] = (tag, x + " " + s)
    return R


def opis_warunkow(W, przod, rozne_f=False):
    """Warunki obliczen do tytulu wykresu. W = slowniki z ziemia, eps, sigma, czubek."""
    zi = sorted({silnik.ZIEMIE[w["ziemia"]] for w in W})
    gr = sorted({(round(w["eps"], 4), round(w["sigma"] * 1000, 6)) for w in W if w["ziemia"] in ("mininec", "sommerfeld")})
    sil = [s for s in silnik.SILNIKI if any(w.get("silnik", "nec2") == s for w in W)]
    cz = sorted({round(w["czubek"], 2) for w in W if w["ziemia"] != "wolna"})
    zs = {None if w.get("zas") is None else round(w["zas"], 2) for w in W if w["ziemia"] != "wolna"}
    rowne = len(cz) > 1 and len(zs) == 1 and None not in zs        # rozne czubki, ale zasilanie na tej samej wysokosci
    x_cz = " / ".join(przec(x) for x in cz) if len(cz) <= 4 else f"{przec(cz[0])}–{przec(cz[-1])}"
    t = ", ".join(([przod] if przod else []) + [" / ".join(zi)] + ([" / ".join(f"εr {przec(e)}, σ {przec(s)} mS/m" for e, s in gr)] if gr else []) + ([silnik.SILNIKI[sil[0]]] if len(sil) == 1 else []))
    if len(sil) > 1:
        t += "\nNEC2 i momwire (mw, kreski)"
    if cz:
        t += (", " if len(sil) > 1 else "\n") + (f"zasilanie na {przec(*zs)} m, " if rowne else "") + "czubek na " + x_cz + " m nad ziemią"
    r = [n for n, war in (("częstotliwość", rozne_f), ("rodzaj ziemi", len(zi) > 1), ("grunt", len(gr) > 1), ("wysokość", len(cz) > 1 and not rowne)) if war]
    return t + ("\nUWAGA: różne warunki obliczeń (" + ", ".join(r) + ")" if r else "")


class PodzialkaSWR(matplotlib.ticker.FixedLocator):
    """Stale wartosci na osi, ale bez tych, ktorych napisy zachodzilyby na siebie przy obecnej wysokosci wykresu."""
    def __call__(self):
        w, y0 = [], None
        for v in self.locs:
            y = self.axis.axes.transData.transform((0, v))[1]
            if y0 is None or y - y0 >= 15:
                w.append(v)
                y0 = y
        return w


def podzialka(lo, hi, log):
    """Okragle wartosci na osi SWR."""
    if log:
        t = [v * 10 ** k for k in range(5) for v in ((1, 1.5, 2, 3, 5, 7) if hi / lo < 200 else (1, 2, 5))]
        t = [v for v in t if lo * 0.999 <= v <= hi * 1.001]
        if len(t) >= 4:
            return t
    krok = next(k * 10.0 ** n for n in range(-3, 5) for k in (1, 2, 5) if (hi - lo) / (k * 10.0 ** n) <= 10)
    t = [round(v, 6) for v in np.arange(np.ceil(lo / krok - 1e-9) * krok, hi + krok * 1e-6, krok)]
    return ([lo] if lo == 1.0 and t and t[0] - 1 > 0.4 * krok else []) + t


def opis_punktu(nazwa, f, z, s, rl, z_f, naglowek=""):
    """Wiersz ramki przy kursorze na karcie SWR; nazwa None = naglowek kolumn."""
    if nazwa is None:
        return f"{naglowek:<20}" + (f"{'MHz':>10}" if z_f else "") + f"{'SWR':>8}{'RL [dB]':>9}{'Rs [Ω]':>10}{'Xs [Ω]':>10}"
    n = nazwa if len(nazwa) <= 19 else nazwa[:18] + "…"
    zly = z.real <= 0           # zrodlo oddaje moc do nadajnika: SWR i RL nie maja sensu
    ts = "–" if zly else (pl(s, 2) if s < 100 else pl(s, 0) if s < SWR_MAX else ">9999")
    tr = "–" if zly else (pl(rl, 2) if rl < 60 else ">60")
    return f"{n:<20}" + (f"{pl(f, 3):>10}" if z_f else "") + f"{ts:>8}{tr:>9}{pl(z.real, 1):>10}{pl(z.imag, 1):>10}"


def jednostka(x, j):
    """Wartosc z przedrostkiem: 2.93e-7, 'H' -> '0,2926 µH'. None = nie wystepuje."""
    if x is None:
        return "–"
    for m, p in ((1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
        if x >= (m if j == "F" or p == "m" else 0.1 * m) or p == "p":
            v = x / m
            return pl(v, 1 if v >= 100 else 2 if v >= 10 else 3 if v >= 1 else 4) + f" {p}{j}"


def cyfry(x):
    """Trzy cyfry znaczace: 0,0123  1,23  45,6  1234."""
    if x < 1e-6:
        return "0"
    return pl(x, max(0, min(6, 2 - int(np.floor(np.log10(x))))))


def opis_wart(x, j):
    return cyfry(x) + " " + j


def opis_smith(nazwa, f, z, z0):
    """Wiersze ramki na wykresie Smitha."""
    q = silnik.zastepcze(z, f)
    om = lambda v: ("∞" if v > 0 else "−∞") if abs(v) > 1e7 else pl(v, 1 if abs(v) < 1e5 else 0)
    if z.real <= 0:             # jak na karcie SWR: zrodlo oddaje moc do nadajnika
        s = rl = "–"
    else:
        a, b = float(silnik.swr(np.array(z), z0)), float(silnik.return_loss(z, z0))
        s, rl = pl(a, 2) if a < 100 else pl(a, 0) if a < SWR_MAX else ">9999", pl(b, 2) if b < 60 else ">60"
    w = [("f", pl(f, 3) + " MHz"), ("SWR", s), ("RL", rl + " dB" if rl != "–" else rl)] + [(k, om(q[k]) + " Ω") for k in ("Rs", "Xs", "Rp", "Xp")]
    w += [("Ls", jednostka(q["Ls"], "H")), ("Cs", jednostka(q["Cs"], "F"))]
    return [nazwa if len(nazwa) <= 21 else nazwa[:20] + "…"] + [f"{k:<4}{v:>17}" for k, v in w]


def csv_wys(w):
    """Wysokosc zasilania i najnizszego punktu do CSV."""
    return ";".join("" if w.get(k) is None else pl_csv(w[k]) for k in ("zas", "dol"))


def pl_csv(x, n=2):
    return f"{x:.{n}f}".replace(".", ",") if np.isfinite(x) else ""


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    o = Okno([p for p in sys.argv[1:] if os.path.isfile(p)])
    t = waznosc.komunikat()
    if t:
        o.after(300, lambda: messagebox.showinfo("Wersja testowa", t, parent=o))
    o.mainloop()


if __name__ == "__main__":
    mp.freeze_support()
    main()
