# -*- coding: utf-8 -*-
"""Porownanie z EZNEC Pro/2+ 7.0.4 na modelach z jego biblioteki.

Wyniki EZNEC (wzorzec_eznec.csv) odczytano z okien programu EZNEC. Same modele czytane sa z folderu EZNEC uzytkownika
i nie sa dolaczone do projektu. EZNEC nie poprawia zysku testem sredniego zysku, wiec tutaj tez jest to wylaczone.
Uzycie: python porownaj_z_eznec.py [folder EZNEC]
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TU))
PROG_Z, PROG_G = 1.0, 0.05          # [%], [dB]; progi umowne
ZNANE = {"Elevrad2.ez": "radiale 1,8 cm nad gruntem, EZNEC i 4nec2 tez sie roznia"}


def licz(a):
    import czytniki
    import silnik
    plik, z, el, az, g = a
    try:
        r = silnik.oblicz(czytniki.wczytaj(plik), popraw=False)
        wz = [complex(x) for x in z.split()]
        dz = max(100 * abs(x - y) / abs(y) for x, y in zip(r["Z"], wz)) if len(wz) == len(r["Z"]) else 999.0
        return dz, abs(float(silnik.zysk_w(r, float(el), float(az))) - float(g)), r["uwagi"], ""
    except Exception as e:
        return 999.0, 999.0, [], str(e)


def main():
    kat = sys.argv[1] if len(sys.argv) > 1 else r"C:\EZNEC 7.0"
    with open(os.path.join(TU, "wzorzec_eznec.csv"), encoding="utf-8") as fh:
        W = [w.strip().split(";") for w in fh.readlines()[1:]]
    L = [(os.path.join(kat, w[0]), *w[1:]) for w in W]
    L = [w for w in L if os.path.exists(w[0]) and os.path.basename(w[0]).upper() != "LAST.EZ"]      # LAST.EZ nadpisuje sam EZNEC przy kazdej pracy
    if not L:
        print(f"Nie znaleziono modeli EZNEC w {kat}. Podaj folder jako argument.")
        return 2
    zle = 0
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 1))) as x:
        for w, (dz, dg, uw, blad) in zip(L, x.map(licz, L)):
            n = os.path.basename(w[0])
            ok = dz <= PROG_Z and dg <= PROG_G
            zn = ZNANE.get(n, "")
            zle += not ok and not zn
            print(f"{'OK ' if ok else 'ZN ' if zn else 'ZLE'} {n:44} impedancja {dz:7.3f} %   zysk {dg:6.3f} dB  {blad or zn}" + ("  [program ostrzega]" if uw else ""))
    print(f"\nModeli: {len(L)}, niezgodnych: {zle}. Progi umowne: {PROG_Z:g} % i {PROG_G:g} dB. ZN = znana rozbieznosc.")
    return 1 if zle else 0


if __name__ == "__main__":
    sys.exit(main())
