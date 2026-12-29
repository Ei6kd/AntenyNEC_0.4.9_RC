# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Koniec waznosci wersji testowej w oknie i okno „Zglos blad lub pomysl”. Klasa dolaczana do glownego okna."""
import os
import time
import tkinter as tk
import traceback
from importlib import metadata
from tkinter import filedialog, messagebox, ttk

import czytniki
import silnik
import waznosc
from wspolne import TEKST, om, opis_os, pl, przec


def wersja(pakiet):
    try:
        return metadata.version(pakiet)
    except metadata.PackageNotFoundError:
        return "?"


class Zgloszenie:
    PROGRAM = "AntenyNEC"           # z numerem wersji, ustawia glowne okno

    def _zgl_start(self):
        self._dziennik, self.okno_zgl = [], None          # ostatnie bledy, do zgloszenia

    def _notuj(self, t):
        self._dziennik = [*self._dziennik, f"{time.strftime('%H:%M:%S')}  {t.strip()}"][-20:]

    def _notuj_wyjatek(self, typ, w, tb):
        self._notuj("".join(traceback.format_exception(typ, w, tb)[-12:]))

    def _po_terminie(self):
        """True = wersja testowa wygasla i nie wolno zaczac obliczen."""
        if not waznosc.wygasla():
            return False
        self._stan(f"Ta wersja testowa działała do {waznosc.data()} i już nie liczy. Pobierz nową.", True)
        messagebox.showinfo("Koniec wersji testowej", waznosc.komunikat(), parent=self)
        return True

    def tresc_zgloszenia(self, opis="", model=False):
        """Tekst zgloszenia, bez folderu domowego i nazwy uzytkownika. Program sam nigdzie go nie wysyla."""
        w = ["ZGŁOSZENIE: " + self.PROGRAM, *(["Wyślij na adres: " + waznosc.ADRES_ZGLOSZEN] if waznosc.ADRES_ZGLOSZEN else []), "", "OPIS", opis.strip() or "(brak opisu)", "", "PROGRAM I KOMPUTER", "  " + waznosc.system(),
             "  " + ", ".join(f"{p} {wersja(p)}" for p in ("PyNEC", "momwire", "numpy", "matplotlib")),
             f"  Ekran {self.winfo_screenwidth()} × {self.winfo_screenheight()}, okno {self.winfo_width()} × {self.winfo_height()}, skala ekranu {pl(100 * self.winfo_fpixels('1i') / 96, 0)} %",
             "", "USTAWIENIA"]
        for n, v in (("Częstotliwość", self.v_f), ("Ziemia", self.v_z), ("Grunt εr", self.v_eps), ("Grunt σ [mS/m]", self.v_sig), ("Wysokość", self.v_wt), ("Wysokość [m]", self.v_h),
                     ("Segmentów na falę", self.v_seg), ("Silnik", self.v_sil), ("Poprawka testem średniego zysku", self.v_agt), ("Korekcja Leesona", self.v_sk),
                     ("SWR względem", self.v_z0), ("SWR od", self.v_f1), ("SWR do", self.v_f2), ("Punktów SWR", self.v_fn)):
            x = v.get()
            w.append(f"  {n}: " + (("tak" if x else "nie") if isinstance(x, bool) else str(x).strip() or "(puste)"))
        w += ["  Otwarta karta: " + self.karty.tab("current", "text"), "", f"ANTENY ({len(self.anteny)})"]
        for a in self.anteny:
            w.append(f"  {a.nazwa}: {a.m.format}, {przec(a.m.f)} MHz, drutów {len(a.m.druty)}, segmentów {sum(d.seg for d in a.m.druty)}")
            for b in (a, a.drugi):
                r = b.wynik if b else None
                if r:
                    w.append(f"    wynik {silnik.SILNIKI[r['silnik']]}, {przec(r['f'])} MHz, {silnik.ZIEMIE[r['ziemia']]}: {pl(r['max'], 2)} dBi, "
                             f"{om(r['Z'][0]) if len(r['Z']) else 'bez źródła'}, test średniego zysku {pl(r['agt'], 3) if r['agt'] else '–'}")
                if b and b.blad:
                    w.append(f"    błąd: {b.blad}")
            w += [f"    ! {t}" for t in a.m.ostrzezenia[:10]]
        w += [f"  pomiar {q.nazwa}: {len(q.f)} punktów" for q in self.pomiary] + ["", "OSTATNIE KOMUNIKATY O BŁĘDACH"] + ([f"  {t}" for t in self._dziennik] or ["  brak"])
        a = self.wybrana()
        if model and a:
            w += ["", f"TREŚĆ PLIKU {os.path.basename(a.m.plik)}"]
            if a.m.plik.lower().endswith(".ez"):
                w.append("  (plik binarny EZNEC: dołącz go osobno)")
            else:
                try:
                    w.append(czytniki._tekst(a.m.plik)[:200000])
                except OSError as e:
                    w.append(f"  nie można odczytać: {opis_os(e)}")
        return waznosc.bez_danych("\n".join(x.replace("\r\n", "\n").replace("\0", "") for x in w)) + "\n"

    def okno_zgloszenia(self):
        if self._jest(self.okno_zgl):
            self.okno_zgl.lift()
            return self.okno_zgl.focus_set()
        o = self._okno("okno_zgl", "Zgłoś błąd lub pomysł", 80, 30)
        o.geometry(f"760x{min(640, self.winfo_screenheight() - 120)}")
        r = ttk.Frame(o, padding=10)
        r.pack(fill="both", expand=True)
        ttk.Label(r, text="Opisz błąd: co się stało i po jakich czynnościach. Albo napisz, jakiej funkcji brakuje:").pack(anchor="w")
        op = self.t_opis = tk.Text(r, height=6, wrap="word", font=("Segoe UI", 10))
        op.pack(fill="x", pady=(4, 8))
        d = ttk.Frame(r)
        d.pack(side="bottom", fill="x", pady=(8, 0))
        gdzie = f"Wyślij tekst na adres: {waznosc.ADRES_ZGLOSZEN}" if waznosc.ADRES_ZGLOSZEN else "Wyślij tekst tam, skąd masz ten program."
        st = self.op_zgl = ttk.Label(r, text="Program sam niczego nie wysyła. Przeczytaj treść, a potem zapisz ją lub skopiuj. " + gdzie, wraplength=730, justify="left")
        st.pack(side="bottom", anchor="w", pady=(8, 0))
        zm = self.v_zgl_m = tk.BooleanVar(value=False)

        def pokaz(e=None):
            t = self.tresc_zgloszenia(op.get("1.0", "end"), zm.get())
            y = tx.yview()[0]
            tx.config(state="normal")
            tx.delete("1.0", "end")
            tx.insert("end", t)
            tx.config(state="disabled")
            tx.yview_moveto(y)
            return t

        def zapisz():
            p = filedialog.asksaveasfilename(parent=o, defaultextension=".txt", filetypes=[("Tekst", "*.txt")], initialdir=self.folder, initialfile="zgloszenie_AntenyNEC.txt")
            if not p:
                return
            try:
                with open(p, "w", encoding="utf-8-sig") as fh:
                    fh.write(pokaz())
            except OSError as e:
                return st.config(text=f"Nie zapisano pliku: {opis_os(e)}.", foreground="#b3261e")
            st.config(text=f"Zapisano: {p}\n{gdzie}", foreground=TEKST)

        def kopiuj():
            self.clipboard_clear()
            self.clipboard_append(pokaz())
            st.config(text="Skopiowano do schowka. " + gdzie, foreground=TEKST)
        ttk.Checkbutton(r, text="Dołącz treść pliku zaznaczonej anteny (pomaga powtórzyć błąd)", variable=zm, command=pokaz).pack(anchor="w")
        ttk.Label(r, text="Treść zgłoszenia:").pack(anchor="w", pady=(8, 2))
        ra = ttk.Frame(r)
        ra.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(ra)
        sb.pack(side="right", fill="y")
        tx = self.t_zgl = tk.Text(ra, wrap="word", font=("Consolas", 9), state="disabled", yscrollcommand=sb.set, height=8)
        tx.pack(fill="both", expand=True)
        sb.config(command=tx.yview)

        def zmiana(e):              # takze po wklejeniu i wycieciu mysza
            if op.edit_modified():
                op.edit_modified(False)
                pokaz()
        op.bind("<<Modified>>", zmiana)
        self.b_zgl = [ttk.Button(d, text=t, command=c) for t, c in (("Zapisz do pliku…", zapisz), ("Kopiuj do schowka", kopiuj), ("Zamknij", o.destroy))]
        for b, s in zip(self.b_zgl, ("left", "left", "right")):
            b.pack(side=s, padx=(0, 6) if s == "left" else 0)
        pokaz()
        op.focus_set()
