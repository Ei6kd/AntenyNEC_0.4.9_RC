# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
"""Odczyt pomiaru impedancji anteny z analizatora: Touchstone .s1p oraz S11 z .s2p."""
import math
import os

import numpy as np

from czytniki import BladPliku

JEDN = {"HZ": 1e-6, "KHZ": 1e-3, "MHZ": 1.0, "GHZ": 1e3}


class Pomiar:
    """f [MHz], z [Ω] w kolejnosci rosnacej czestotliwosci."""
    def __init__(self, plik, f, z, r0, uwagi):
        self.plik, self.nazwa = plik, os.path.basename(plik)
        self.f, self.z, self.r0, self.uwagi = f, z, r0, uwagi

    @property
    def swr(self):              # ten sam uklad danych co policzona krzywa anteny
        return self.f, self.z


def wczytaj(plik):
    """Czyta pomiar. Kazdy blad tresci pliku zglasza jako BladPliku."""
    try:
        return _wczytaj(plik)
    except (BladPliku, OSError):
        raise
    except Exception as e:
        raise BladPliku(f"Plik pomiaru jest uszkodzony albo ma nietypowy zapis ({type(e).__name__}: {str(e)[:80]}).") from e


def _wczytaj(plik):
    roz = os.path.splitext(plik)[1].lower()
    if roz not in (".s1p", ".s2p"):
        raise BladPliku(f"Nieobsługiwane rozszerzenie pomiaru: {roz or '(brak)'}. Obsługiwane: .s1p i .s2p (tylko S11).")
    with open(plik, "rb") as fh:
        tekst = fh.read().decode("latin-1")
    if tekst.startswith("\xef\xbb\xbf"):
        tekst = tekst[3:]
    ile = 2 if roz == ".s1p" else 8         # liczb po czestotliwosci
    jedn, par, zapis, r0, opcje, w2 = "GHZ", "S", "MA", 50.0, False, False      # domyslne wedlug Touchstone
    L, uwagi, dane = [], [], True
    for nr, x in enumerate(tekst.splitlines(), 1):
        x = x.split("!", 1)[0].strip()
        if not x:
            continue
        if x.startswith("#"):
            if opcje:           # norma: licza sie tylko pierwsze opcje
                continue
            opcje, t = True, x[1:].upper().split()
            i = 0
            while i < len(t):
                if t[i] in JEDN:
                    jedn = t[i]
                elif t[i] in ("S", "Y", "Z"):
                    par = t[i]
                elif t[i] in ("RI", "MA", "DB"):
                    zapis = t[i]
                elif t[i] == "R" and i + 1 < len(t):
                    i += 1
                    try:
                        r0 = float(t[i])
                    except ValueError:
                        raise BladPliku(f"Wiersz {nr}: nieczytelna impedancja odniesienia „{t[i]}”.") from None
                else:
                    raise BladPliku(f"Wiersz {nr}: nieobsługiwana opcja „{t[i]}”. Program czyta parametry S, Z i Y jako RI, MA lub DB.")
                i += 1
            continue
        if x.startswith("["):   # slowa kluczowe Touchstone 2.0
            k, _, v = x[1:].partition("]")
            k, w2 = k.strip().lower(), True
            if k == "reference" and v.split():
                r0 = float(v.split()[0])
            elif k == "number of ports" and v.strip() != str(1 if roz == ".s1p" else 2):
                raise BladPliku(f"Liczba portów w pliku ({v.strip()}) nie pasuje do rozszerzenia {roz}.")
            elif k in ("noise data", "end"):
                dane = False
            continue
        if not dane:
            continue
        try:
            q = [float(v) for v in x.split()]
        except ValueError:
            raise BladPliku(f"Wiersz {nr}: oczekiwano liczb, jest „{x[:40]}”. Liczby w pliku .s1p muszą mieć kropkę dziesiętną.") from None
        if roz == ".s2p" and len(q) == 5:       # za parametrami S moga byc dane szumowe
            break
        if len(q) != 1 + ile:
            raise BladPliku(f"Wiersz {nr}: jest {len(q)} liczb, a powinno być {1 + ile}. Czy to na pewno plik {roz}?")
        if not all(map(math.isfinite, q)):
            continue
        L.append(q[:3])
    if not L:
        raise BladPliku("W pliku nie ma punktów pomiarowych.")
    if not 0 < r0 < math.inf:
        raise BladPliku("Impedancja odniesienia w pliku musi być większa od zera.")
    d = np.array(L)
    f, a, b = d[:, 0] * JEDN[jedn], d[:, 1], d[:, 2]
    if zapis == "RI":
        g = a + 1j * b
    else:
        g = (10 ** (a / 20) if zapis == "DB" else a) * np.exp(1j * np.radians(b))
    if par == "S":
        poza = int((np.abs(g) > 1).sum())
        if poza:
            uwagi.append(f"Punktów z |S11| większym od 1: {poza} z {len(g)}. Antena nie może odbić więcej, niż dostaje, więc sprawdź kalibrację analizatora.")
        with np.errstate(divide="ignore", invalid="ignore"):
            z = r0 * (1 + g) / np.where(np.abs(1 - g) < 1e-9, 1e-9, 1 - g)
    elif par == "Z":
        z = g if w2 else g * r0             # w wersji 1 wartosci sa podzielone przez R
    else:
        z = 1 / np.where(np.abs(g) < 1e-12, 1e-12, g) * (1 if w2 else r0)
    if not opcje:
        uwagi.append("Plik nie ma wiersza z opcjami „#”. Przyjęto GHz, S, MA i 50 Ω, tak jak każe format Touchstone.")
    if roz == ".s2p":
        uwagi.append("Z pliku .s2p użyto tylko S11.")
    f, i = np.unique(f, return_index=True)
    if len(f) < len(d):
        uwagi.append(f"Pominięto {len(d) - len(f)} powtórzonych częstotliwości.")
    if f[0] <= 0:
        f, i = f[f > 0], i[f > 0]
    if not len(f):
        raise BladPliku("W pliku nie ma punktów o dodatniej częstotliwości.")
    return Pomiar(plik, f, z[i], r0, uwagi)
