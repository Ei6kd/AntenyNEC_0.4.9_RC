# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Zapis liczb i komunikatow, wspolny dla okien programu."""
import numpy as np

TLO, TEKST, SZARY, SIATKA = "#ffffff", "#1a1a1a", "#5c5b57", "#dddcd6"


def liczba(s, nazwa, lo=None, hi=None):
    try:
        x = float(str(s).strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{nazwa}: wpisz liczbę.") from None
    if not np.isfinite(x):          # float() przyjmuje tez „nan” i „inf”
        raise ValueError(f"{nazwa}: wpisz liczbę.")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ValueError(f"{nazwa}: dozwolony zakres {lo:g}–{hi:g}.")
    return x


def kat(x):
    """Kat bez zbednych zer, ale tez bez ukrytego zaokraglenia."""
    return pl(x, 0) if abs(x - round(x)) < 0.05 else pl(x, 1)


def pl(x, n=1):
    return f"{x:.{n}f}".replace(".", ",").replace("-", "−")


def przec(x):
    return f"{x:g}".replace(".", ",")


def om(z):
    """Impedancja: 50,8 + j5,8 Ω."""
    return f"{pl(z.real, 1)} {'+' if z.imag >= 0 else '−'} j{pl(abs(z.imag), 1)} Ω"


def opis_os(e):
    """Blad systemu plikow po polsku."""
    return {FileNotFoundError: "nie ma takiego pliku lub folderu", PermissionError: "brak dostępu, plik może być otwarty w innym programie"}.get(type(e), str(e))
