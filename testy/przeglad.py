# -*- coding: utf-8 -*-
"""Przegladarka porownan AntenyNEC - silnik 4nec2. Pokazuje zapisane wyniki testu, niczego nie liczy.

Spacja: odtwarzaj / pauza. Strzalki: poprzedni i nastepny wykres. Home, End: pierwszy i ostatni.
"""
import os
import pickle
import sys
import tkinter as tk
from tkinter import messagebox, ttk

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TU))
WYN = os.path.join(TU, "wyniki")
DANE = os.path.join(WYN, "przeglad.pickle")
WSZ = "wszystkie"


def pl(x, n=2):
    return f"{x:.{n}f}".replace(".", ",").replace("-", "−")


class Przeglad(tk.Tk):
    def __init__(self, dane):
        super().__init__()
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self.dane, self.kroki, self.i, self.gra, self.zegar, self.cicho = dane, [], 0, False, None, False
        self.title("AntenyNEC – przegląd porównań z 4nec2")
        self.geometry(f"{min(1180, self.winfo_screenwidth() - 40)}x{min(740, self.winfo_screenheight() - 90)}+10+10")
        self.minsize(900, 560)
        g = ttk.Frame(self, padding=8)
        g.pack(fill="x")
        self.v_a, self.v_z = tk.StringVar(value=WSZ), tk.StringVar(value=WSZ)
        for t, v, lista, s in (("Antena", self.v_a, sorted({k["antena"] for k in dane["kroki"]}), 38), ("Ziemia", self.v_z, list(dict.fromkeys(k["ziemia"] for k in dane["kroki"])), 26)):
            ttk.Label(g, text=t).pack(side="left", padx=(0, 4))
            c = ttk.Combobox(g, textvariable=v, values=[WSZ] + lista, state="readonly", width=s)
            c.pack(side="left", padx=(0, 14))
            c.bind("<<ComboboxSelected>>", lambda e: self.filtruj())
        ttk.Button(g, text="Otwórz raport", command=self.raport).pack(side="right")
        d = ttk.Frame(self, padding=8)
        d.pack(side="bottom", fill="x")
        ttk.Button(d, text="◀ Poprzedni", command=lambda: self.krok(-1)).pack(side="left")
        self.b = ttk.Button(d, text="▶ Odtwarzaj", width=14, command=self.przelacz)
        self.b.pack(side="left", padx=6)
        ttk.Button(d, text="Następny ▶", command=lambda: self.krok(1)).pack(side="left")
        ttk.Label(d, text="Zmiana co").pack(side="left", padx=(18, 4))
        self.v_t = tk.StringVar(value="5 s")
        c = ttk.Combobox(d, textvariable=self.v_t, values=["2 s", "3 s", "5 s", "8 s", "12 s", "20 s"], state="readonly", width=5)
        c.pack(side="left")
        c.bind("<<ComboboxSelected>>", lambda e: self.planuj())
        self.licznik = ttk.Label(d, width=22, anchor="e")
        self.licznik.pack(side="right")
        self.suwak = ttk.Scale(d, from_=0, to=1, command=self.przesun)
        self.suwak.pack(side="left", fill="x", expand=True, padx=14)
        self.opis = ttk.Label(self, padding=(10, 0), justify="left", font=("Segoe UI", 10))
        self.opis.pack(fill="x")
        self.fig = Figure(facecolor="white", layout="constrained")
        self.plotno = FigureCanvasTkAgg(self.fig, master=self)
        self.plotno.get_tk_widget().pack(fill="both", expand=True)
        for k, f in (("<space>", self.przelacz), ("<Left>", lambda: self.krok(-1)), ("<Right>", lambda: self.krok(1)),
                     ("<Home>", lambda: self.idz(0, True)), ("<End>", lambda: self.idz(len(self.kroki) - 1, True))):
            self.bind_all(k, lambda e, f=f: (f(), "break")[1])
        for klasa in ("TButton", "TCombobox"):        # spacja i strzalki naleza do przegladarki, a nie do ostatnio kliknietego przycisku
            for k in ("<space>", "<Left>", "<Right>") if klasa == "TButton" else ("<Left>", "<Right>"):
                self.unbind_class(klasa, k)
        self.protocol("WM_DELETE_WINDOW", self.zamknij)
        self.report_callback_exception = self.wyjatek
        self.filtruj()

    def wyjatek(self, typ, w, tb):
        import traceback
        traceback.print_exception(typ, w, tb)
        self.pauza()
        self.opis.config(text=f"Nieoczekiwany błąd: {w}")

    def filtruj(self):
        a, z = self.v_a.get(), self.v_z.get()
        self.kroki = [k for k in self.dane["kroki"] if a in (WSZ, k["antena"]) and z in (WSZ, k["ziemia"])]
        self.suwak.config(to=max(1, len(self.kroki) - 1))
        self.idz(0, True)

    # --------------------------------------------------------- sterowanie
    def planuj(self):
        """Nastepny krok dopiero po narysowaniu biezacego, wiec rysowanie nigdy nie nadrabia zaleglosci."""
        if self.zegar:
            self.after_cancel(self.zegar)
            self.zegar = None
        if self.gra:
            self.zegar = self.after(int(self.v_t.get().split()[0]) * 1000, self.dalej)

    def dalej(self):
        self.zegar = None
        if self.i + 1 >= len(self.kroki):
            return self.pauza()
        self.idz(self.i + 1)

    def przelacz(self):
        if self.gra:
            return self.pauza()
        self.gra = True
        self.b.config(text="❚❚ Pauza")
        if self.i + 1 >= len(self.kroki):
            return self.idz(0)
        self.planuj()

    def pauza(self):
        self.gra = False
        self.b.config(text="▶ Odtwarzaj")
        self.planuj()

    def krok(self, o):
        self.idz(self.i + o, True)

    def przesun(self, x):
        if not self.cicho and round(float(x)) != self.i:
            self.idz(round(float(x)), True)

    def idz(self, i, recznie=False):
        """Reczna zmiana wykresu zatrzymuje odtwarzanie."""
        if recznie and self.gra:
            self.pauza()
        self.i = min(max(0, i), len(self.kroki) - 1)
        self.cicho = True
        self.suwak.set(self.i)
        self.cicho = False
        self.rysuj()
        self.planuj()

    # ---------------------------------------------------------- rysowanie
    def rysuj(self):
        import numpy as np
        k = self.kroki[self.i]
        el, az = k["kier"]
        f = self.fig
        f.clear()
        s = f.add_gridspec(2, 2, height_ratios=(3.2, 1))
        gora = np.ceil(k["szczyt"] / 5) * 5
        dol = gora - 30
        ziemia = k["wolna"] is False
        for n, (w, tyt) in enumerate((("POZIOM", f"POZIOM, wzniesienie {pl(el, 0)}°"), ("PION", f"PION, azymut {az}° (prawo) i {az + 180}° (lewo)"))):
            x, y, wz = k[w]
            ax = f.add_subplot(s[0, n], projection="polar")
            ax.set_rlim(dol, gora)
            ax.set_rticks(np.arange(gora, dol, -5))
            ax.tick_params(colors="#5c5b57", labelsize=8)
            ax.grid(color="#dddcd6", lw=.8)
            ax.spines["polar"].set_color("#dddcd6")
            ax.plot(np.radians(x), np.maximum(y, dol), color=k["kolor"], lw=2, label="AntenyNEC")
            ax.plot(np.radians(x[::5]), np.maximum(wz[::5], dol), "o", ms=4, mfc="white", mec="#1a1a1a", ls="none", label="silnik 4nec2")
            ax.set_title(tyt + " [dBi]", fontsize=10)
            if w == "PION" and ziemia:
                ax.set_thetamin(0)
                ax.set_thetamax(180)
                ax.set_thetagrids(range(0, 181, 30), ["0°", "30°", "60°", "90°", "60°", "30°", "0°"])
            elif w == "PION":
                ax.set_thetagrids(range(0, 360, 30), ["0°", "30°", "60°", "90°", "60°", "30°", "0°", "−30°", "−60°", "−90°", "−60°", "−30°"])
            if n == 0:
                uch = ax.get_legend_handles_labels()
            r = f.add_subplot(s[1, n])
            ok = wz > k["szczyt"] - 20
            r.axhline(0, color="#5c5b57", lw=.8)
            r.plot(x, np.where(ok, y - wz, np.nan), color=k["kolor"], lw=1.5)
            r.set(ylim=(-0.05, 0.05), xlim=(x.min(), x.max()))
            r.set_ylabel("różnica [dB]", fontsize=8)
            r.set_xlabel("azymut [°]" if w == "POZIOM" else "kąt na kole [°]: 0 = horyzont z prawej, 90 = zenit", fontsize=8)
            r.tick_params(colors="#5c5b57", labelsize=8)
            r.grid(color="#dddcd6", lw=.8)
            for q in r.spines.values():
                q.set_visible(False)
            if ok.any() and np.abs(y - wz)[ok].max() > 0.05:
                r.set_ylim(-1.1 * np.abs(y - wz)[ok].max(), 1.1 * np.abs(y - wz)[ok].max())
        f.legend(*uch, loc="outside lower center", ncols=2, frameon=False, fontsize=9)
        self.plotno.draw()
        d = max((float(np.abs(k[w][1] - k[w][2])[k[w][2] > k["szczyt"] - 20].max()) for w in ("POZIOM", "PION") if (k[w][2] > k["szczyt"] - 20).any()), default=float("nan"))
        self.opis.config(text=f"{k['antena']}   |   {k['ziemia']}   |   {pl(k['f'], 2)} MHz   |   największa różnica do 20 dB poniżej maksimum: {pl(d, 3)} dB\n"
                         f"Test z {self.dane['data']}." + ("" if self.dane["kod"] == kod_programu() else "  UWAGA: kod programu zmienił się od tego testu. Uruchom porownaj_przyklady.bat."))
        self.licznik.config(text=f"wykres {self.i + 1} z {len(self.kroki)}")

    def raport(self):
        p = os.path.join(WYN, "RAPORT.html")
        if os.path.exists(p):
            os.startfile(p)
        else:
            messagebox.showinfo("Raport", "Raportu jeszcze nie ma. Uruchom porownaj_przyklady.bat.", parent=self)

    def zamknij(self):
        self.gra = False
        self.planuj()
        self.destroy()


def kod_programu():
    import hashlib
    h = hashlib.sha256()
    for n in ("silnik.py", "czytniki.py", "anteny_gui.py"):
        with open(os.path.join(os.path.dirname(TU), n), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()


def main():
    try:
        with open(DANE, "rb") as fh:
            d = pickle.load(fh)
        assert d["kroki"]
    except (OSError, EOFError, KeyError, AssertionError, pickle.UnpicklingError):
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("Przegląd porównań", "Nie ma jeszcze wyników. Najpierw uruchom porownaj_przyklady.bat.")
        return
    Przeglad(d).mainloop()


if __name__ == "__main__":
    main()
