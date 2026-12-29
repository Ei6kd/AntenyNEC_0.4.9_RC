# -*- coding: utf-8 -*-
"""Porownanie AntenyNEC z oryginalnym silnikiem NEC2 z 4nec2 na jego wlasnej bibliotece modeli.

Uzycie: testuj_4nec2.bat [folder 4nec2]     (domyslnie C:\\4nec2). Pliki w 4nec2 sa tylko czytane.
Porownywane sa modele do 600 segmentow, tylko z kart zwyklego NEC2. Symbole SY sa rozwijane przed wyslaniem.
"""
import collections
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import czytniki as c

KAT = sys.argv[1] if len(sys.argv) > 1 else r"C:\4nec2"
LICZ = "import sys;sys.path.insert(0,sys.argv[1]);import silnik as s,czytniki as c;r=s.oblicz(c.wczytaj(sys.argv[2]),popraw=False,skoki=False);z=r['Z'][0];print(z.real,z.imag,*[float(s.zysk_w(r,90-t,p)) for t in range(0,91 if r['ziemia']!='wolna' else 181,10) for p in range(0,360,30)])"


def rozwin(tekst, m):
    """Czysty NEC2: bez symboli, jednostek i komentarzy. None, gdy model wychodzi poza NEC2."""
    sym, out, fr = {}, ["CE"], False
    for x in tekst.splitlines():
        x = re.split(r"['!]", x, maxsplit=1)[0].strip()
        k = x[:2].upper()
        if not x or k in ("CM", "CE", "PL", "PT", "PQ", "KH"):
            continue
        if k in ("RP", "XQ", "NE", "NH", "EN"):
            break
        if k == "SY":
            for cz in c._dziel(x[2:].strip(), ","):
                if "=" in cz:
                    a, b = cz.split("=", 1)
                    sym[a.strip().lower()] = c.oblicz_wyr(b.replace(" ", ""), sym)
            continue
        pola = c._dziel(x[2:].strip(), " ,\t")
        if any(p.endswith("%") for p in pola) or k in ("GF", "GD", "SP", "SM"):
            return None
        v = [c.oblicz_wyr(p, sym) for p in pola]
        if (k == "LD" and v[0] > 5) or (k == "EX" and v[0] != 0) or (k == "GN" and (v[0] == 0 or (len(v) > 1 and v[1] > 0))):
            return None
        if k == "FR":
            if fr:
                continue
            fr = True
            v = [0, 1, 0, 0, m.f, 0]
        ni = {"GW": 2, "GM": 2, "GX": 2, "GR": 2, "GH": 2, "GA": 2, "GE": 1, "GC": 2, "GS": 2}.get(k, 4)
        out.append(k + " " + " ".join(str(int(q)) if i < ni else f"{q:.8g}" for i, q in enumerate(v)))
    return "\n".join(out) + f"\nRP 0 {10 if m.ziemia != 'wolna' else 19} 12 1000 0 0 10 30\nEN\n"


def jeden(p):
    try:
        m = c.wczytaj(p)
        if not m.zrodla:
            return p, "bez zrodla", None
        if sum(d.seg for d in m.druty) > 600:
            return p, "ponad 600 segmentow", None
        t = rozwin(c._tekst(p), m)
    except (c.BladPliku, ValueError, IndexError):
        return p, "nie wczytano", None
    if t is None:
        return p, "karty spoza porownania", None
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        with tempfile.TemporaryDirectory() as k:
            with open(os.path.join(k, "a.nec"), "w", newline="\r\n") as fh:
                fh.write(t)
            subprocess.run([os.path.join(KAT, "exe", "nec2dxs1K5.exe")], input="a.nec\na.out\n", text=True, capture_output=True, cwd=k, timeout=60)
            with open(os.path.join(k, "a.out"), errors="replace") as fh:
                o = fh.read()
        a = re.search(r"ANTENNA INPUT PARAMETERS.*?\n((?:.*\n){3,6})", o)
        q = next(q for q in (re.findall(r"[-+]?\d*\.\d+E[-+]\d+", x) for x in a.group(1).splitlines()) if len(q) >= 6)
        z = complex(float(q[4]), float(q[5]))
        g = {(float(x[0]), float(x[1])): float(x[4]) for x in (y.split() for y in o[o.rfind("RADIATION PATTERNS"):].splitlines()
             if re.match(r"\s+\d+\.\d\d\s+\d+\.\d\d\s+-?\d", y))}
    except (subprocess.TimeoutExpired, OSError, AttributeError, StopIteration, ValueError):
        return p, "4nec2 nie policzyl", None
    try:
        w = subprocess.run([sys.executable, "-c", LICZ, os.path.dirname(os.path.dirname(os.path.abspath(__file__))), p],
                           text=True, capture_output=True, timeout=300, env=env)      # najwieksze modele licza sie ok. 100 s
        w = [float(x) for x in w.stdout.split()]
        zz = complex(w[0], w[1])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return p, "AntenyNEC nie policzyl", None
    moje = dict(zip(((float(t), float(f)) for t in range(0, 91 if m.ziemia != "wolna" else 181, 10) for f in range(0, 360, 30)), w[2:]))
    mx = max(g.values(), default=-999)
    dg = max((abs(moje[k] - v) for k, v in g.items() if k in moje and v > mx - 20), default=999)
    return p, "porownany", (abs(zz - z) / abs(z), dg, z, zz)


def main():
    pliki = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(KAT, "models")) for f in fs if f.lower().endswith(".nec")]
    if not pliki:
        sys.exit(f"Nie znaleziono modeli w {KAT}. Podaj folder 4nec2.")
    with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) - 1))) as e:
        W = list(e.map(jeden, pliki))
    print("Pliki:", dict(collections.Counter(w[1] for w in W)))
    P = sorted((w for w in W if w[2]), key=lambda w: -max(w[2][0], w[2][1] / 10))
    print(f"Porownano {len(P)}. Impedancja do 1 %: {sum(w[2][0] <= .01 for w in P)}, zysk we wszystkich kierunkach do 0,1 dB: {sum(w[2][1] <= .1 for w in P)}")
    print("Najwieksze roznice (impedancja 4nec2 -> AntenyNEC, najwieksza roznica zysku do 20 dB ponizej maksimum):")
    for p, _, (dz, dg, z, zz) in P[:12]:
        print(f"  {100 * dz:7.2f} %  {dg:6.2f} dB  {z:.2f} -> {zz:.2f}  {os.path.relpath(p, KAT)}")
    for p, op, _ in W:
        if op == "AntenyNEC nie policzyl":
            print("  NIE POLICZONO:", os.path.relpath(p, KAT))


if __name__ == "__main__":
    main()
