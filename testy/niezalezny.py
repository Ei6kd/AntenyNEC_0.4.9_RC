# -*- coding: utf-8 -*-
"""Niezalezne obliczenie anteny silnikiem nec2dxs z 4nec2 (Fortran), do sprawdzania AntenyNEC.

Z programu brana jest tylko geometria po podziale na segmenty. Niezalezne sa: silnik, linie (karty TL),
ziemia "jak MMANA" (GN 1 + GD, RP 3), zysk (z pola E i mocy) i test sredniego zysku.
Pliki .nec sa wysylane z ich wlasnych kart, z pominieciem czytnika geometrii programu.
"""
import math
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import czytniki as c

KAT = os.environ.get("KATALOG_4NEC2", r"C:\4nec2")


def _obc(z, f):
    w = 2e6 * math.pi * f
    if z.imag >= 0:
        return f"{z.real:.8g} {z.imag / w:.8g} 0"
    return f"{z.real:.8g} 0 {-1 / (w * z.imag):.8g}"


def karty(m, h):
    """Karty geometrii, obciazen, linii i zrodel (bez GE, GN, FR, RP)."""
    if m.plik.lower().endswith(".nec"):
        from porownaj_z_4nec2 import rozwin
        L = [x for x in rozwin(c._tekst(m.plik), m).splitlines() if x[:2] not in ("CE", "GE", "GN", "FR", "RP", "EN")]
        geo = [x for x in L if x[0] == "G"]
        return geo + ([f"GM 0 0 0 0 0 0 0 {h:.8g} 0"] if h else []), [x for x in L if x[0] != "G"]
    g, r = [], []
    for i, d in enumerate(m.druty, 1):
        g.append(f"GW {i} {d.seg} {d.p1[0]:.8g} {d.p1[1]:.8g} {d.p1[2] + h:.8g} {d.p2[0]:.8g} {d.p2[1]:.8g} {d.p2[2] + h:.8g} {d.r:.8g}")
        if d.rho:
            r.append(f"LD 5 {i} 0 0 {1 / d.rho:.8g}")
    for q in m.obciazenia:
        r.append(f"LD 0 {q.drut + 1} {q.seg} {q.seg} " + _obc(complex(q.z(m.f)), m.f))
    # wezly wirtualne EZNEC i konce odcinkow: mikroskopijne druciki z dala od anteny
    wirt, nast = {}, [900]

    def drucik():
        nast[0] += 1
        x = 30 + 10 * (nast[0] - 900)
        g.append(f"GW {nast[0]} 1 {x} 0 10 {x} 0 10.01 1e-5")
        return f"{nast[0]} 1"

    def port(p):
        if p[0] != "V":
            return f"{p[0] + 1} {p[1]}"
        if p not in wirt:
            wirt[p] = drucik()
        return wirt[p]
    for s in m.sieci:
        q = re.match(r"(Linia|Odcinek zwarty) ([\d.]+) Ω, ([\d.]+) m, VF ([\d.]+)$", s.opis)
        if not q:
            raise ValueError("Element bez niezaleznego odpowiednika: " + s.opis)
        z0, dl = float(q[2]), float(q[3]) / float(q[4])
        r.append(f"TL {port(s.a)} {drucik() if s.b is None else port(s.b)} {z0} {dl:.8g} 0 0 " + ("1e10 0" if s.b is None else "0 0"))
    for z in m.zrodla:
        if len(z.czlony) != 1:
            raise ValueError("Zrodlo na polaczeniu drutow")
        r.append(f"EX 0 {port(z.czlony[0][:2])} 0 {z.wartosc.real:.8g} {z.wartosc.imag:.8g}")
    return g, r


def uruchom(t):
    with tempfile.TemporaryDirectory() as k:
        with open(os.path.join(k, "a.nec"), "w", newline="\r\n") as fh:
            fh.write(t)
        subprocess.run([os.path.join(KAT, "exe", "nec2dxs3k0.exe")], input="a.nec\na.out\n", text=True, capture_output=True, cwd=k, timeout=120)
        with open(os.path.join(k, "a.out"), errors="replace") as fh:
            o = fh.read()
    if "ERROR" in o:
        raise ValueError("nec2dxs: " + o[max(0, o.find("ERROR") - 200):o.find("ERROR") + 200])
    return o


def impedancje(o):
    out = []
    for blok in o.split("ANTENNA INPUT PARAMETERS")[1:]:
        w = []
        for x in blok.splitlines()[1:12]:
            q = re.findall(r"[-+]?\d*\.\d+E[-+]\d+", x)
            if len(q) >= 6:
                w.append(complex(float(q[4]), float(q[5])))
            elif w:
                break
        out.append(w)
    return out


def _tabele(o):
    """Wszystkie tabele RP z wydruku: [(theta, phi, Gv, Gh)], zysk liczony z pola E (6 cyfr) i mocy zasilania."""
    P = float(re.search(r"INPUT POWER\s*=\s*([\d.E+-]+)", o)[1])
    out = []
    for blok in o.split("- RADIATION PATTERNS -")[1:]:
        W = []
        for x in blok.splitlines():
            if re.match(r"\s+-?\d+\.\d\d\s+\d+\.\d\d\s+-?\d", x):
                q = x.split()
                W.append((float(q[0]), float(q[1]), float(q[-4]), float(q[-2])))
        W = np.array(W)
        W[:, 2:] = W[:, 2:] ** 2 * 4 * math.pi / (2 * 376.730313) / P
        out.append(W)
    return out


def _db(x):
    return 10 * np.log10(np.maximum(x, 1e-12))


def licz(m, ziemia, eps, sigma, h, kierunki=()):
    """Pelne obliczenie wzorcowe.

    gv, gh: zysk surowy [theta co 1 st., azymut co 2 st.]; ciecia[(wzn, az)]: przekroje co 1 st., policzone wprost,
    bez interpolacji; maks: maksimum na siatce 0,1 st. w azymucie najsilniejszego kierunku.
    """
    g, r = karty(m, h)
    nth = 181 if ziemia == "wolna" else 91
    grunt = {"wolna": ["GN -1"], "idealna": ["GN 1"], "sommerfeld": [f"GN 2 0 0 0 {eps:g} {sigma:g}"],
             "mininec": ["GN 1", f"GD 0 0 0 0 {eps:g} {sigma:g} 0 0"]}[ziemia]
    ge = "GE 0" if ziemia == "wolna" else "GE 1"
    fr = f"FR 0 1 0 0 {m.f:.8g} 0"
    t = 3 if ziemia == "mininec" else 0
    rp = [f"RP {t} {nth} 180 1000 0 0 1 2"]
    for el, az in kierunki:
        rp += [f"RP {t} 1 360 1000 {90 - el:g} 0 0 1", f"RP {t} {nth} 2 1000 0 {az:g} 1 180"]
    T = _tabele(uruchom("\n".join(["CE", *g, ge, *grunt, *r, fr, *rp, "EN", ""])))
    o = None
    gv, gh = (T[0][:, k].reshape(180, nth).T for k in (2, 3))
    G = gv + gh
    i, j = np.unravel_index(G.argmax(), G.shape)
    if G[i, 0] > 0.98 * G[i, j]:
        j = 0
    o = uruchom("\n".join(["CE", *g, ge, *grunt, *r, fr, f"RP {t} {nth * 10 - 9} 1 1000 0 {2 * j} 0.1 0", "EN", ""]))
    M = _tabele(o)[0]
    k = (M[:, 2] + M[:, 3]).argmax()
    # Plaski szczyt: o najwiekszej z liczb decyduje zaokraglenie w pliku, dlatego kat wynika z dopasowania wielomianu.
    kat_max = float(M[k, 0])
    if 10 <= k < len(M) - 10:
        x, s = M[k - 10:k + 11, 0] - M[k, 0], M[k - 10:k + 11, 2] + M[k - 10:k + 11, 3]
        u = np.linspace(-1, 1, 2001)
        kat_max += float(u[np.polyval(np.polyfit(x, s / s.max(), 4), u).argmax()])
    # test sredniego zysku: ten sam uklad bez strat, nad idealna ziemia albo w wolnej przestrzeni
    r0 = []
    for x in r:
        q = x.split()
        if q[0] == "LD" and q[1] == "5":
            continue
        if q[0] == "LD":
            q[5] = "0"
        r0.append(" ".join(q))
    A = _tabele(uruchom("\n".join(["CE", *g, ge, "GN -1" if ziemia == "wolna" else "GN 1", *r0, fr, f"RP 0 {nth} 72 1000 0 0 1 5", "EN", ""])))[0]
    w = np.sin(np.radians(np.arange(nth)))
    if ziemia != "wolna":
        w[-1] *= 0.5
    agt = float(((A[:, 2] + A[:, 3]).reshape(72, nth).mean(axis=0) * w).sum() * math.radians(1) / 2)
    c_ = {q: (T[1 + 2 * n][:, 2:], T[2 + 2 * n][:, 2:].reshape(2, nth, 2)) for n, q in enumerate(kierunki)}
    return dict(gv=gv, gh=gh, Z=impedancje(o)[0], agt=agt, ciecia=c_, maks=float(_db(M[k, 2] + M[k, 3])), elew=90 - kat_max, az=2 * int(j))


def przemiataj(m, f1, f2, n, ziemia, eps, sigma, h):
    g, r = karty(m, h)
    grunt = {"wolna": "GN -1", "idealna": "GN 1", "mininec": "GN 1", "sommerfeld": f"GN 2 0 0 0 {eps:g} {sigma:g}"}[ziemia]
    Z = []
    for f in np.linspace(f1, f2, n):
        Z.append(impedancje(uruchom("\n".join(["CE", *g, "GE 0" if ziemia == "wolna" else "GE 1", grunt, *r, f"FR 0 1 0 0 {f:.8g} 0", "XQ", "EN", ""])))[0][0])
    return np.array(Z)
