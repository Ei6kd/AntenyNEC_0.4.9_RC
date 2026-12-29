# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Zmiana wymiarow anteny bez zmiany pliku: dlugosci i promienie drutow, cewki i kondensatory, skala calosci.

Zmiany opisuje slownik (albo None):
  skala  liczba, mnozy odleglosci od punktu zasilania; promienie, cewki i linie zostaja bez zmian
  druty  {numer drutu od 0: {"dl": dlugosc [m], "r": promien [m]}}
  obc    {numer obciazenia od 0: {"L": [H], "C": [F], "Q", "R", "X"}}

Dlugosc: drut zachowuje kierunek. Jeden jego koniec stoi, a drugi odsuwa sie razem ze wszystkim, co jest do niego
przylaczone. Stoi strona ze zrodlem (gdy zrodla nie ma: uziemiona, potem dluzsza). Gdy obie strony sa jednakowe,
np. dipol albo element Yagi, drut wydluza sie symetrycznie od srodka.
"""
import math

from czytniki import BladPliku, z_pulapka, z_rownolegle, z_szereg

TOL = 1e-4              # konce blizej niz 0,1 mm uznaje sie za polaczone, jak w czytnikach
MAKS_KONTROLI = 2000    # najwiecej segmentow przy kontroli wyniku strojenia
MAKS_DRUTOW = 600       # powyzej (siatki) nie ma edycji pojedynczych drutow, zostaje skala


def wezly(druty):
    """Numer wezla kazdego konca: [(wezel p1, wezel p2)] i polozenia wezlow."""
    kom, poz, out = {}, [], []
    for p1, p2, *_ in druty:
        w = []
        for p in (p1, p2):
            k = tuple(int(math.floor(x / (4 * TOL))) for x in p)
            n = next((n for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)
                      for n in kom.get((k[0] + a, k[1] + b, k[2] + c), ()) if math.dist(poz[n], p) <= TOL), None)
            if n is None:
                n = len(poz)
                poz.append(tuple(p))
                kom.setdefault(k, []).append(n)
            w.append(n)
        out.append(tuple(w))
    return out, poz


class Graf:
    """Polaczenia drutow. druty = [(p1, p2, r)], porty = [(drut, polozenie 0..1)], zrodla na poczatku."""
    def __init__(self, druty, porty=(), uziem=False):
        self.druty, self.porty = druty, list(porty)
        self.w, self.poz = wezly(druty)
        self.sas = [[] for _ in self.poz]
        for i, (a, b) in enumerate(self.w):
            self.sas[a].append(i)
            self.sas[b].append(i)
        self.ziemia = {n for n, p in enumerate(self.poz) if uziem and abs(p[2]) < 1e-6}

    def dl(self, i):
        return math.dist(*self.druty[i][:2])

    def strona(self, start, bez):
        """Wezly i druty osiagalne z wezla start bez drutu bez."""
        W, D, kol = {start}, set(), [start]
        while kol:
            for j in self.sas[kol.pop()]:
                if j != bez and j not in D:
                    D.add(j)
                    for n in self.w[j]:
                        if n not in W:
                            W.add(n)
                            kol.append(n)
        return W, D

    def ruch(self, i):
        """Co przesuwa zmiana dlugosci drutu i: [(wezly, znak)] razy kierunek p1->p2, albo None (drut w petli).
        znak +-1 = caly przyrost, +-0,5 = polowa na kazda strone."""
        a, b = self.w[i]
        A, dA = self.strona(a, i)
        if b in A:
            return None
        B, dB = self.strona(b, i)

        def waga(W, D):
            return (any(j in D for j, _ in self.porty[:1]), any(j in D for j, _ in self.porty), bool(W & self.ziemia), round(sum(map(self.dl, D)), 3))
        t = next((t for j, t in self.porty if j == i), None)
        qa, qb = waga(A, dA), waga(B, dB)
        if t is not None and (t < .25 or t > .75):      # zrodlo przy koncu drutu: ten koniec stoi
            return [(B, 1.0)] if t < .25 else [(A, -1.0)]
        if qa == qb:
            return [(A, -.5), (B, .5)]
        return [(B, 1.0)] if qa > qb else [(A, -1.0)]


def zastosuj(druty, porty, uziem, zm):
    """Nowa lista [(p1, p2, r)] po zmianach."""
    s = zm.get("skala") or 1.0
    if not 0.01 <= s <= 100:
        raise BladPliku("Skala anteny musi być w zakresie 0,01–100.")
    D = [tuple(d[:3]) for d in druty]
    if s != 1:
        i, t = porty[0] if porty else (0, .5)
        o = [u + (v - u) * t for u, v in zip(*D[i][:2])]
        if uziem:
            o[2] = 0.0          # wysokosc nad ziemia tez sie skaluje, a uziemienia zostaja przy ziemi
        q = lambda p: tuple(c + (x - c) * s for c, x in zip(o, p))
        D = [(q(a), q(b), r) for a, b, r in D]
    ed = {int(k): v for k, v in (zm.get("druty") or {}).items()}
    if any(not 0 <= i < len(D) for i in ed):
        raise BladPliku("Zmienione wymiary dotyczą drutu, którego nie ma w pliku. Plik zmienił się na dysku: naciśnij „Przywróć wszystko” w oknie „Wymiary”.")
    g = None
    if any("dl" in v for v in ed.values()):
        g = Graf(D, porty, uziem)
        prz = [[0.0, 0.0, 0.0] for _ in g.poz]
        for i, v in ed.items():
            if "dl" not in v:
                continue
            L, L0 = v["dl"], g.dl(i)
            if L <= 0 or L0 <= 0:
                raise BladPliku(f"Drut {i + 1}: długość musi być większa od zera.")
            m = g.ruch(i)
            if m is None:
                raise BladPliku(f"Drut {i + 1} jest częścią zamkniętej pętli. Jego długości nie da się zmienić osobno; użyj skali całej anteny.")
            k = [(y - x) / L0 * (L - L0) for x, y in zip(*D[i][:2])]
            for W, zn in m:
                for n in W:
                    for c in range(3):
                        prz[n][c] += zn * k[c]
        D = [tuple(tuple(x + d for x, d in zip(p, prz[n])) for p, n in zip(q[:2], w)) + (q[2],) for q, w in zip(D, g.w)]
    for i, v in ed.items():
        if "r" in v:
            if not v["r"] > 0:
                raise BladPliku(f"Drut {i + 1}: promień musi być większy od zera.")
            D[i] = (*D[i][:2], v["r"])
    return D


def z_elementu(e):
    """Impedancja obciazenia z jego opisu: typ M (MMANA), S (szereg), P (rownolegle), T (pulapka), Z (stale R + jX)."""
    t = e["typ"]
    if t == "Z":
        return lambda f, z=complex(e["R"], e["X"]): z
    if t == "M":
        L, C, Q = e["L"], e["C"], e["Q"]

        def z(f):
            w = 2e6 * math.pi * f
            if not L:
                return 1 / (1j * w * C) if C else 0j
            return z_pulapka(w * L / Q if Q > 0 else 0.0, L, C)(f)
        return z
    baza, R, fr = {"S": z_szereg, "P": z_rownolegle, "T": z_pulapka}[t], e["R"], e.get("fr")
    return lambda f: baza(R if not fr else R * fr / f if t == "P" else R * math.sqrt(f / fr), e["L"], e["C"])(f)


POLA = {"M": ("L", "C", "Q"), "S": ("L", "C", "R"), "P": ("L", "C", "R"), "T": ("L", "C", "R"), "Z": ("R", "X")}
JEDN = {"L": ("µH", 1e-6), "C": ("pF", 1e-12), "Q": ("", 1.0), "R": ("Ω", 1.0), "X": ("Ω", 1.0)}


def zmien_obciazenia(m, zm):
    for k, v in (zm.get("obc") or {}).items():
        k = int(k)
        if not (0 <= k < len(m.obciazenia)) or not m.obciazenia[k].rlc or any(p not in POLA[m.obciazenia[k].rlc["typ"]] for p in v):
            raise BladPliku("Zmienione wymiary dotyczą cewki lub kondensatora, którego nie ma w pliku. Naciśnij „Przywróć wszystko” w oknie „Wymiary”.")
        q = m.obciazenia[k]
        q.rlc = {**q.rlc, **v}
        q.z = z_elementu(q.rlc)
        q.opis = q.opis.split(": ")[0] + ": " + opis_obc(q.rlc)


def _l(x, n=6):
    return f"{x:.{n}g}".replace(".", ",")


def opis_obc(e):
    return ", ".join(f"{p} = {_l(e[p] / JEDN[p][1])} {JEDN[p][0]}".strip() for p in POLA[e["typ"]])


def opis_zmian(pw, zm):
    """Lista zmian do karty „Dane i uwagi”: [tekst]."""
    w = []
    if zm.get("skala"):
        w.append(f"cała antena: skala {_l(zm['skala'])}")
    s = zm.get("skala") or 1.0
    grupy = {}
    for i, v in sorted((zm.get("druty") or {}).items()):
        a, b, r = pw["druty"][i]
        t = []
        if "dl" in v:
            t.append(f"długość {_l(math.dist(a, b) * s, 5)} → {_l(v['dl'], 5)} m")
        if "r" in v:
            t.append(f"promień {_l(r * 1000, 5)} → {_l(v['r'] * 1000, 5)} mm")
        grupy.setdefault(", ".join(t), []).append(str(i + 1))
    w += [("drut " if len(n) == 1 else "druty ") + ", ".join(n) + ": " + t for t, n in grupy.items()]
    for k, v in sorted((zm.get("obc") or {}).items()):
        op, e = pw["obc"][k]
        w.append(op.split(": ")[0] + ": " + ", ".join(f"{p} {_l(e[p] / JEDN[p][1])} → {_l(x / JEDN[p][1])} {JEDN[p][0]}".strip() for p, x in v.items()))
    return w


def elementy(pw, razem=True):
    """Lista elementow do edycji, wedlug wymiarow z pliku: [dict(nazwa, nr, dl, r, petla)] i czy model nie jest za duzy.
    razem: jednakowe druty (dlugosc, promien, kat wzniesienia, rola) sa jednym elementem."""
    D = pw["druty"]
    if len(D) > MAKS_DRUTOW:
        return [], True
    g, G = Graf(D, pw["porty"], pw["uziem"]), {}
    zrodlo = {i for i, _ in pw["porty"][:1]}
    for i, (a, b, r) in enumerate(D):
        L, m = g.dl(i), g.ruch(i)
        if L <= 0:
            continue
        kon = m and len(m) == 1
        W = m[0][0] if kon else ()
        stoi = (g.w[i][0] if g.w[i][1] in W else g.w[i][1]) if kon else None
        wolny = bool(kon and len(W) == 1)
        el = math.degrees(math.asin(max(-1, min(1, (b[2] - a[2]) / L)))) * (-1 if kon and g.w[i][0] in W else 1)
        el = el if kon else abs(el)
        # sekcje rur: cofamy sie po prostej do piasty (radiale) albo do srodkowej rury (dipol, Yagi)
        sekcja, j, n, kr = False, i, stoi, 0
        while kon and j is not None and n is not None and kr <= len(D):
            q = _dalej(D, g, j, n)
            if q is None:
                break
            sekcja, kr = True, kr + 1
            n, j = g.w[q][1] if g.w[q][0] == n else g.w[q][0], q
            mq = g.ruch(q)
            if mq and len(mq) == 2:                 # srodkowa rura: oba konce elementu sa jednym elementem
                el = abs(el)
                break
        piasta = n if kon and n is not None and len(g.sas[n]) > 2 else None
        dalsza = kon and not wolny and len(W) > 1 and _dalej(D, g, i, g.w[i][1] if g.w[i][0] == stoi else g.w[i][0]) is not None
        sekcja = sekcja or dalsza
        k = (round(L, 3), round(r, 6), round(el), m is None, wolny, i in zrodlo, piasta is not None) if razem else i
        e = G.setdefault(k, dict(nr=[], dl=L, r=r, petla=m is None, wolny=wolny, el=el, zr=i in zrodlo, stoi=[], pia=[], sek=sekcja))
        e["nr"].append(i)
        e["stoi"].append(stoi)
        e["pia"].append(piasta)
    out = []
    for e in G.values():
        pion = abs(e["el"]) > 60
        if e["r"] == 0:
            n = "Izolator"
        elif e["petla"]:
            n = "Drut w pętli"
        elif e["wolny"] and not pion and len(e["nr"]) >= 3 and max(e["stoi"].count(s) for s in e["stoi"]) >= 3:
            n = "Radiale"
        elif e["sek"] and not pion and len(e["nr"]) >= 3 and max(e["pia"].count(s) if s is not None else 0 for s in e["pia"]) >= 3:
            n = "Radiale, ostatnia sekcja" if e["wolny"] else "Radiale, sekcja"
        else:
            n = "Pionowy" if pion else "Poziomy" if abs(e["el"]) < 10 else "Ukośny"
            n += ", ze źródłem" if e["zr"] else ", koniec wolny" if e["wolny"] else ""
        nr = [i + 1 for i in e["nr"]]
        out.append(dict(nazwa=f"{n} ({'drut' if len(nr) == 1 else 'druty'} {zakresy(nr)})", **{k: e[k] for k in ("nr", "dl", "r", "petla")}))
    return out, False


def _dalej(D, g, i, n):
    """Drut przylaczony w wezle n na przedluzeniu drutu i (tylko on jeden), albo None."""
    S = [j for j in g.sas[n] if j != i]
    if len(S) != 1:
        return None
    j = S[0]
    k = g.w[j][1] if g.w[j][0] == n else g.w[j][0]
    p = g.w[i][1] if g.w[i][0] == n else g.w[i][0]
    a, b = math.dist(g.poz[p], g.poz[n]), math.dist(g.poz[n], g.poz[k])
    return j if abs(math.dist(g.poz[p], g.poz[k]) - a - b) < 1e-6 * (a + b) + 1e-9 and a > 0 and b > 0 else None


def wsuwane(D):
    """Numery drutow, ktore sa przedluzeniem grubszej rury (antena skladana z sekcji)."""
    if len(D) > MAKS_DRUTOW:
        return set()
    g, W = Graf(D), set()
    for i, d in enumerate(D):
        for n in set(g.w[i]):
            j = _dalej(D, g, i, n)
            if j is not None and D[j][2] > d[2] * 1.001 > 0:
                W.add(i)
    return W


def zakresy(n):
    """[1, 2, 3, 7] -> „1–3, 7”."""
    w = []
    for x in n:
        if w and w[-1][1] == x - 1:
            w[-1][1] = x
        else:
            w.append([x, x])
    return ", ".join(str(a) if a == b else f"{a}–{b}" if b > a + 1 else f"{a}, {b}" for a, b in w)


def nierowne_radiale(pw):
    """Ostrzezenie o radialach roznej grubosci wychodzacych z jednego punktu, albo None.

    Radial = drut o wolnym koncu, odchylony od pionu, jeden z co najmniej 3 o tej samej dlugosci (2 %) i nachyleniu (3 st.)."""
    D = pw["druty"]
    if len(D) > MAKS_DRUTOW:
        return None
    w, poz = wezly(D)
    sas = [[] for _ in poz]
    for i, (a, b) in enumerate(w):
        sas[a].append(i)
        sas[b].append(i)
    for n, S in enumerate(sas):
        R = []
        for i in S:
            k = w[i][1] if w[i][0] == n else w[i][0]
            L = math.dist(*D[i][:2])
            if len(sas[k]) > 1 or L <= 0 or D[i][2] <= 0:
                continue
            el = math.degrees(math.asin(max(-1, min(1, (poz[k][2] - poz[n][2]) / L))))
            if abs(el) < 75:
                R.append((i, L, el, D[i][2]))
        for _, L, el, _ in R:
            G = [q for q in R if abs(q[1] / L - 1) < .02 and abs(q[2] - el) < 3]
            if len(G) < 3 or max(q[3] for q in G) <= 1.02 * min(q[3] for q in G):
                continue
            gr = {}
            for i, _, _, r in G:
                gr.setdefault(round(r * 1000, 4), []).append(i + 1)
            return ("Radiale mają różne promienie: " + "; ".join(f"{_l(r)} mm – {'drut' if len(v) == 1 else 'druty'} {zakresy(v)}" for r, v in sorted(gr.items()))
                    + ". Prąd dzieli się wtedy nierówno i antena może nie być dookólna. W MMANA kolumna R to promień, a nie średnica. "
                      "Jeśli radiale mają być jednakowe, popraw plik albo ustaw jeden promień w oknie „Wymiary”.")
    return None


# ------------------------------------------------------------------ strojenie
def ustaw(zm, el, x):
    """Kopia zmian z wartoscia x elementu el = dict(rodzaj="druty"|"obc"|"skala", nr=[...], pole="dl"|"r"|"L"...)."""
    w = {k: ({i: dict(v) for i, v in d.items()} if isinstance(d, dict) else d) for k, d in (zm or {}).items()}
    if el["rodzaj"] == "skala":
        w["skala"] = x
        return w
    d = w.setdefault(el["rodzaj"], {})
    for i in el["nr"]:
        d.setdefault(i, {})[el["pole"]] = x
    return w


def stroj(plik, gestosc, f, zmiany, el, lo, hi, krok, cel, z0, **par):
    """Szuka wartosci elementu w zakresie lo..hi: cel „X” = reaktancja zero, „SWR” = najmniejszy SWR przy f [MHz].
    krok = dokladnosc wyniku (np. 0,001 m). Zwraca slownik; kazda podana impedancja jest policzona, nie interpolowana."""
    import czytniki
    import silnik
    W, bledy = {}, []

    def licz(x):
        x = round(round(x / krok) * krok, 12)
        if x not in W:
            try:
                m = czytniki.wczytaj(plik, gestosc, f, ustaw(zmiany, el, x))
                W[x] = complex(silnik.przemiataj(m, f, f, 1, f_kor=f, **par)[1][0])
            except Exception as e:          # np. antena siega pod ziemie: ten punkt odpada
                bledy.append(str(e))
                W[x] = None
        return W[x]
    swr = lambda z: float(silnik.swr(z, z0)) if z is not None and z.real > 0 else 1e9
    for i in range(17):
        licz(lo + (hi - lo) * i / 16)
    P = sorted(x for x in W if W[x] is not None)
    if len(P) < 3:
        raise BladPliku("Strojenie nie jest możliwe w tym zakresie. " + (bledy[0] if bledy else ""))
    zera = []
    if cel == "X":
        for a, b in zip(P, P[1:]):
            if W[a].imag == 0 or W[a].imag * W[b].imag < 0:
                zera.append((a, b))
        kand = []
        for a, b in zera:
            for _ in range(24):
                if b - a <= krok * 1.01:
                    break
                x = round(round((a + b) / 2 / krok) * krok, 12)
                if x in (a, b) or licz(x) is None:
                    break
                a, b = (x, b) if W[a].imag * W[x].imag > 0 else (a, x)
            kand.append(min((a, b), key=lambda x: abs(W[x].imag)))
        # skok znaku przez nieskonczonosc nie jest rezonansem
        kand = [x for x in kand if abs(W[x].imag) < 0.5 * abs(W[x])]
        naj = min(kand, key=lambda x: swr(W[x])) if kand else min(P, key=lambda x: abs(W[x].imag))
        ok = bool(kand)
    else:
        sz = (hi - lo) / 16
        naj = min(P, key=lambda x: swr(W[x]))
        while sz > krok:
            sz /= 4
            for k in range(-4, 5):
                x = naj + k * sz
                if lo <= x <= hi:
                    licz(x)
            naj = min((x for x in W if W[x] is not None), key=lambda x: swr(W[x]))
        ok = True
    # kontrola: ta sama antena na gestszym podziale; wynik strojenia nie jest dokladniejszy niz ta roznica
    zg = kr = None
    try:
        zm = ustaw(zmiany, el, naj)
        m = czytniki.wczytaj(plik, gestosc, f, zm)
        n = sum(d.seg for d in m.druty)
        kr = 3 if 3 * n <= MAKS_KONTROLI else 2 if 2 * n <= MAKS_KONTROLI else None
        if kr:
            if isinstance(gestosc, str) and gestosc.startswith("x"):
                g = f"x{int(gestosc[1:]) * kr}"
            else:
                g = (90 if gestosc == "mmana" else gestosc) * kr
            zg = complex(silnik.przemiataj(czytniki.wczytaj(plik, g, f, zm), f, f, 1, f_kor=f, **par)[1][0])
    except Exception:                       # gestszy model nie zawsze da sie policzyc; brak kontroli jest pokazany
        zg = None
    P = sorted(x for x in W if W[x] is not None)
    return dict(zg=zg, krotnosc=kr, x=naj, z=W[naj], swr=swr(W[naj]), ok=ok, brzeg=naj <= P[0] + krok / 2 or naj >= P[-1] - krok / 2, ile=len(W), bledy=len([1 for z in W.values() if z is None]),
                zera=len(zera), punkty=[(x, W[x]) for x in P])
