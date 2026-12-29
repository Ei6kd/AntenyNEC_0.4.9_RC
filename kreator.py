# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Kreator anten: z typu, czestotliwosci i srednic robi plik .maa (MMANA-GAL i AntenyNEC) i dostraja jego wymiary.

Wymiary startowe sa przyblizone; dopiero stroj() liczy je silnikiem. Punkt zasilania lezy w z = 0, a wysokosc nad
ziemia jest zapisana osobno (pole H w pliku), wiec mozna ja pozniej zmienic w programie.
"""
import math
import os
import tempfile

from czytniki import C_MHZ, BladPliku, wczytaj

PASMA = [("11 m (CB)", 27.2), ("160 m", 1.85), ("80 m", 3.65), ("60 m", 5.36), ("40 m", 7.1), ("30 m", 10.125), ("20 m", 14.175), ("17 m", 18.118),
         ("15 m", 21.225), ("12 m", 24.94), ("10 m", 28.5), ("6 m", 50.15), ("4 m", 70.2), ("2 m", 145.0), ("70 cm", 433.0)]
TYPY = [("GP ćwierćfalowa (λ/4)", "gp"), ("GP 5/8 fali", "gp58"), ("Dipol półfalowy", "dipol"), ("J-Pole", "jpole"), ("Yagi", "yagi")]
MATERIALY = [("aluminium", 4), ("miedź", 2), ("bez strat", 0)]
ZIEMIE_K = [("wolna przestrzeń", 0), ("rzeczywista (jak MMANA)", 2), ("idealna", 1)]
POLARYZACJE = [("pionowa", "v"), ("pozioma", "h")]

# Yagi: (polozenie, dlugosc) kolejnych elementow w dlugosciach fali: reflektor, promiennik, direktory. Srednica 0,0085 fali.
# Wlasna optymalizacja (NEC2, wolna przestrzen): zysk przy przodzie/tyle ok. 15-24 dB (2 elementy: 8 dB) i R ok. 18-29 om w pasmie +-1 %.
YAGI_D = 0.0085
YAGI = {2: [(0, .4801), (.124, .46)],
        3: [(0, .4880), (.160, .46), (.336, .4271)],
        4: [(0, .4957), (.180, .46), (.382, .4344), (.648, .4223)],
        5: [(0, .4713), (.248, .46), (.393, .4429), (.668, .4273), (.949, .4122)],
        6: [(0, .4666), (.214, .46), (.378, .4377), (.655, .4258), (.965, .4126), (1.277, .4094)]}

# pola kreatora: klucz -> (etykieta, najmniej, najwiecej)
POLA = {"dl": ("Długość promiennika [m]", .01, 500), "fi": ("Średnica promiennika [mm]", .1, 300), "n": ("Liczba radiali", 2, 36), "rdl": ("Długość radiali [m]", .01, 500),
        "rfi": ("Średnica radiali [mm]", .1, 100), "kat": ("Kąt radiali w dół [°]", 0, 80), "V": ("Kąt między ramionami [°]", 60, 180),
        "dop": ("Długość linii dopasowania [m]", .01, 200), "ods": ("Odstęp przewodów [mm]", 1, 1000), "tap": ("Zasilanie nad zwarciem [mm]", 1, 5000),
        "el": ("Liczba elementów", 2, 6)}
UZYTE = {"gp": ("dl", "fi", "n", "rdl", "rfi", "kat"), "gp58": ("dl", "fi", "n", "rdl", "rfi", "kat"), "dipol": ("dl", "fi", "V"),
         "jpole": ("dl", "fi", "dop", "ods", "tap"), "yagi": ("el", "fi")}


# Sekcje rur: w["sp"] (promiennik) i w["sr"] (radiale) = [(dlugosc m, srednica mm)] od zasilania na zewnatrz. Dlugosc ostatniej
# sekcji jest reszta do dlugosci calkowitej i tylko ona zmienia sie przy strojeniu. Dipol i Yagi: sekcje jednego ramienia.
MAKS_SEKCJI = 10
TELESKOP, ROWNO = "teleskop (ścianka i luz)", "równomiernie do ostatniej"


def srednice(n, d1, sposob=TELESKOP, scianka=1.5, luz=.2, ostatnia=None):
    """Srednice n sekcji [mm], pierwsza przy zasilaniu."""
    n = int(n)
    if not 1 <= n <= MAKS_SEKCJI:
        raise BladPliku(f"Liczba sekcji: dozwolony zakres 1–{MAKS_SEKCJI}.")
    if n == 1:
        return [d1]
    if sposob == ROWNO:
        if not 0 < ostatnia <= d1:
            raise BladPliku("Średnica ostatniej sekcji musi być większa od zera i nie większa niż pierwszej.")
        return [round(d1 + (ostatnia - d1) * i / (n - 1), 2) for i in range(n)]
    k = 2 * scianka + luz
    w = [round(d1 - k * i, 2) for i in range(n)]
    if w[-1] <= 2 * scianka or w[-1] <= 0:
        ile = sum(d1 - k * i > max(2 * scianka, 0) + 1e-9 for i in range(MAKS_SEKCJI))
        t = lambda x: f"{x:g}".replace(".", ",")
        raise BladPliku(f"Rura {n}. sekcji byłaby zbyt cienka. " + (f"Od średnicy {t(d1)} mm największa możliwa liczba sekcji to {ile}. " if ile > 1 else f"Średnica {t(d1)} mm wystarcza tylko na jedną sekcję. ")
                        + f"Na {n} sekcji pierwsza rura musi mieć ponad {t(round(2 * scianka + k * (n - 1), 2))} mm.")
    return w


def dlugosci(n, L, lam):
    """Rowny podzial dlugosci L [m] na n sekcji; ostatnia jest reszta."""
    d = round(L / n, 3 if lam > 3 else 4)
    return [d] * (int(n) - 1) + [round(L - d * (int(n) - 1), 6)]


def _odcinki(sek, L):
    """[(od, do, srednica)] wzdluz elementu o dlugosci L; ostatnia sekcja dochodzi do L."""
    out, a = [], 0.0
    for i, (dl, fi) in enumerate(sek):
        b = L if i == len(sek) - 1 else a + dl
        if b - a < 3 * fi / 1000 - 1e-9:
            raise BladPliku(f"Sekcja {i + 1} jest za krótka ({max(b - a, 0) * 1000:.0f} mm). Musi mieć co najmniej trzy swoje średnice. Skróć pozostałe sekcje albo zmniejsz ich liczbę.")
        out.append((a, b, fi))
        a = b
    return out


def dlugosc_sekcjonowana(typ, w, ktory):
    """Dlugosc [m], ktora skladaja sekcje: "sp" caly promiennik (dipol, Yagi: ramie), "sr" radial."""
    if ktory == "sr":
        return w["rdl"]
    return min(d for _, d in w["elementy"]) / 2 if typ == "yagi" else w["dl"] / 2 if typ == "dipol" else w["dl"]


def startowe(typ, f):
    """Przyblizone wymiary dla czestotliwosci f [MHz]."""
    lam = C_MHZ / f
    fi = min(30.0, max(2.0, round(lam * 1.1))) if typ != "dipol" else 2.0
    w = dict(fi=fi)
    if typ in ("gp", "gp58"):
        w.update(dl=round(lam * (.238 if typ == "gp" else .625), 3), n=4, rdl=round(lam * .25, 3), rfi=max(1.0, round(fi / 2.5, 1)), kat=35.0 if typ == "gp" else 0.0)
    elif typ == "dipol":
        w.update(dl=round(lam * .48, 3), V=180.0)
    elif typ == "jpole":
        w.update(dl=round(lam * .48, 3), fi=max(1.0, round(fi / 2, 1)), dop=round(lam * .238, 3), ods=round(max(fi / 2 * 4, lam * 12.5), 1))
        w["tap"] = round(w["dop"] * 1000 * .09, 1)
    else:
        w["el"] = 3
    return w


def sprawdz(typ, w):
    for k in UZYTE[typ]:
        n, lo, hi = POLA[k]
        if not lo <= w[k] <= hi:
            raise BladPliku(f"{n}: dozwolony zakres {lo:g}–{hi:g}.")
    if typ == "jpole":
        if w["ods"] < 2 * w["fi"]:
            raise BladPliku("Odstęp przewodów musi być co najmniej dwa razy większy od średnicy, bo silniki nie liczą poprawnie bliższych przewodów.")
        if not w["tap"] / 1000 < .9 * w["dop"]:
            raise BladPliku("Zasilanie nad zwarciem musi leżeć w obrębie linii dopasowania.")
    for k, n in (("sp", "Promiennik"), ("sr", "Radiale")):
        for i, (dl, fi) in enumerate(w.get(k) or ()):
            if not .1 <= fi <= 300:
                raise BladPliku(f"{n}, sekcja {i + 1}: średnica musi być w zakresie 0,1–300 mm.")
        if w.get(k) and not (k == "sp" and typ == "yagi" and not w.get("elementy")):
            try:
                _odcinki(w[k], dlugosc_sekcjonowana(typ, w, k))
            except BladPliku as e:
                raise BladPliku(f"{n}: {e}")


def geometria(typ, w):
    """[(p1, p2, srednica mm)], zrodlo w zapisie MMANA. Punkt zasilania w z = 0."""
    fi, D = w["fi"], []
    sp, sr = w.get("sp") or [(0, fi)], w.get("sr") or [(0, w.get("rfi"))]

    def pret(p, k, L, sek):
        """Element od punktu p w kierunku k (wektor jednostkowy), podzielony na sekcje."""
        q = lambda t: tuple(x + t * y for x, y in zip(p, k))
        return [(p if a == 0 else q(a), q(b), d) for a, b, d in _odcinki(sek, L)]

    def symetryczny(p, k, L):
        """Element zasilany lub zamocowany w srodku: srodkowa rura w calosci, potem sekcje w obie strony."""
        q = lambda t: tuple(x + t * y for x, y in zip(p, k))
        (_, b, d), *r = _odcinki(sp, L / 2)
        return [(q(-b), q(b), d)] + [(q(z * a), q(z * c), e) for a, c, e in r for z in (-1, 1)]
    if typ in ("gp", "gp58"):
        D += pret((0, 0, 0), (0, 0, 1), w["dl"], sp)
        a, n = math.radians(w["kat"]), int(w["n"])
        for i in range(n):
            b = 2 * math.pi * i / n
            D += pret((0, 0, 0), (math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), -math.sin(a)), w["rdl"], sr)
        return D, "w1b"
    if typ == "dipol":
        if w["V"] > 179.9:
            return symetryczny((0, 0, 0), (0, 1, 0), w["dl"]), "w1c"
        a = math.radians(w["V"] / 2)
        return pret((0, 0, 0), (0, -math.sin(a), -math.cos(a)), w["dl"] / 2, sp) + pret((0, 0, 0), (0, math.sin(a), -math.cos(a)), w["dl"] / 2, sp), "w1b"
    if typ == "jpole":
        t, s, g = w["tap"] / 1000, w["ods"] / 1000, w["dop"]
        return [((0, 0, 0), (s, 0, 0), fi), ((0, 0, -t), (0, 0, 0), fi), ((0, 0, 0), (0, 0, g - t), fi), *pret((0, 0, g - t), (0, 0, 1), w["dl"], sp),
                ((0, 0, -t), (s, 0, -t), fi), ((s, 0, -t), (s, 0, 0), fi), ((s, 0, 0), (s, 0, g - t), fi)], "w1c"
    pion = w.get("pol", "h") == "v"
    for x, dl in w["elementy"]:
        D += symetryczny((x, 0, 0), (0, 0, 1) if pion else (0, 1, 0), dl)
    return D, f"w{2 * len(sp)}c"


ZAKLADKA = "SEKCJE zakladka: promiennik {:g} mm, radiale {:g} mm"        # wiersz komentarza, czyta go karta budowy


def tekst(typ, w, f, tytul, ziemia=0, h=0.0, mat=4, cewka=0.0, Q=200.0, opis=""):
    """Tresc pliku .maa. cewka [H] w szereg z promiennikiem, w tym samym miejscu co zrodlo."""
    D, zr = geometria(typ, w)
    g = lambda x: f"{round(x, 6) + 0.0:.6g}" if abs(x) > 1e-9 else "0.0"
    o = [tytul, "*", f"{f:g}", "***Wires***", str(len(D))]
    o += [",\t".join([*(g(x) for x in (*a, *b)), f"{fi / 2000:.6g}", "-1"]) for a, b, fi in D]
    o += ["***Source***", "1,\t1", f"{zr},\t0.0,\t1.0", "***Load***"]
    o += ["1,\t1", f"{zr},\t0,\t{cewka * 1e6:.5g},\t0.0,\t{Q:g}"] if cewka > 0 else ["0,\t1"]
    o += ["***Segmentation***", "800,\t80,\t2.0,\t2", "***G/H/M/R/AzEl/X***", f"{ziemia},\t{h:g},\t{mat},\t50.0,\t120,\t60,\t0.0", "###Comment###", *(opis.splitlines() or [""])]
    return "\r\n".join(o) + "\r\n"


def _model(typ, w, f, gestosc=90, **kw):
    fd, p = tempfile.mkstemp(suffix=".maa")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(tekst(typ, w, f, "kreator", **kw))
        return wczytaj(p, gestosc)
    finally:
        os.unlink(p)


def _zero(fn, x0, dx, tol):
    """Miejsce zerowe fn (sieczne z ograniczonym krokiem). Zwraca x albo None."""
    a, fa = x0, fn(x0)
    b = x0 + dx
    for _ in range(25):
        fb = fn(b)
        if abs(b - a) < tol:
            return b
        if fb == fa:
            return None
        c = b - fb * (b - a) / (fb - fa)
        c = min(max(c, b - 4 * abs(dx)), b + 4 * abs(dx))
        if not .5 * x0 < c < 1.6 * x0:
            return None
        a, fa, b = b, fb, c
    return None


def _przeskaluj_yagi(n, lam, fi, sp=None):
    """Dlugosci elementow dla innej srednicy albo z sekcji rur: kazdy element zachowuje reaktancje, jaka ma sam w wolnej przestrzeni."""
    import silnik

    sek = [(a / lam, b / lam) for a, b in sp] if sp else None

    def x(dl, d, s=None):
        m = _model("dipol", dict(dl=dl, fi=d * 1000, V=180.0, sp=s), 299.792458)          # wymiary w dlugosciach fali
        return complex(silnik.przemiataj(m, m.f, m.f, 1, silnik="momwire")[1][0]).imag
    d = fi / 1000 / lam
    if d > .03:
        raise BladPliku("Elementy są za grube dla tej częstotliwości (najwyżej 0,03 długości fali).")
    w = []
    for poz, dl in YAGI[n]:
        c = x(dl, YAGI_D)
        q = _zero(lambda y: x(y, d, sek) - c, dl, .002, 1e-5)
        if q is None:
            raise BladPliku("Nie udało się przeliczyć długości elementów dla tej średnicy.")
        w.append((poz * lam, q * lam))
    return w


def zaprojektuj(typ, w, f, z0=50.0, stroj=True, cewka=False, ziemia=0, h=0.0, mat=4, Q=200.0, silnik="momwire"):
    """Dostraja wymiary i liczy impedancje. Zwraca dict(w, z, gest, kontrola, nec2, cewka, uwagi).

    Strojenie: GP i dipol – dlugosc promiennika do X = 0; J-Pole – promiennik i punkt zasilania do z0 + j0;
    Yagi – promiennik do X = 0 (reflektor i direktory bez zmian); 5/8 – dlugosc zostaje, X znosi cewka."""
    import silnik as S
    w, lam, uw = dict(w), C_MHZ / f, []
    sprawdz(typ, w)
    kw = dict(ziemia=ziemia, h=h, mat=mat)
    if typ == "yagi" and not w.get("elementy"):
        w["elementy"] = _przeskaluj_yagi(int(w["el"]), lam, w["fi"], w.get("sp"))
        sprawdz(typ, w)
    if ziemia:
        dol = h + min(min(a[2], b[2]) for a, b, _ in geometria(typ, w)[0])
        if dol < .05:
            raise BladPliku(f"Najniższy punkt anteny wypada na {dol:.2f} m. Zwiększ wysokość zasilania.".replace(".", ",", 1))

    lp = sum(math.dist(a, b) for a, b, _ in geometria(typ, w)[0]) / lam
    GEST = 270 if 270 * lp <= 500 else max(90, int(500 / lp / 30) * 30)       # gesty podzial do strojenia, najwyzej ok. 500 segmentow

    def z(v, gest=GEST, sil=silnik, L=0.0):
        m = _model(typ, v, f, gest, cewka=L, Q=Q, **kw)
        return complex(S.przemiataj(m, f, f, 1, h=h if ziemia else 0.0, silnik=sil)[1][0])
    if stroj and typ in ("gp", "dipol", "yagi"):
        def zm(x):
            if typ == "yagi":
                e = list(w["elementy"])
                e[1] = (e[1][0], x)
                return dict(w, elementy=e)
            return dict(w, dl=x)
        x0 = w["elementy"][1][1] if typ == "yagi" else w["dl"]
        x = _zero(lambda y: z(zm(y)).imag, x0, x0 * .01, 2e-5 * lam)
        if x is None:
            raise BladPliku("Strojenie nie znalazło rezonansu w pobliżu podanych wymiarów. Naciśnij „Wymiary startowe” i spróbuj ponownie.")
        w = zm(round(x, 3 if lam > 3 else 4))
    elif stroj and typ == "jpole":
        zp = lambda a, b: z(dict(w, dl=a, tap=b))
        g = lambda q: (q - z0) / (q + z0)
        a, b = w["dl"], w["tap"]
        q = g(zp(a, b))
        for _ in range(30):
            if abs(q) < .004:
                break
            da, db = a * .002, b * .02
            j1, j2 = (g(zp(a + da, b)) - q) / da, (g(zp(a, b + db)) - q) / db
            det = j1.real * j2.imag - j1.imag * j2.real
            if det == 0:
                break
            ka, kb = -(q.real * j2.imag - q.imag * j2.real) / det, -(j1.real * q.imag - j1.imag * q.real) / det
            s = min(1.0, .06 * a / (abs(ka) + 1e-12), .4 * b / (abs(kb) + 1e-12))
            while s > .02:                      # krok, ktory nie poprawia, jest skracany
                a2, b2 = a + s * ka, b + s * kb
                q2 = g(zp(a2, b2)) if 1 < b2 < 900 * w["dop"] else 9
                if abs(q2) < abs(q):
                    break
                s /= 2
            else:
                break
            a, b, q = a2, b2, q2
        if abs(q) > .05 or not .8 * w["dl"] < a < 1.2 * w["dl"]:
            raise BladPliku("Nie udało się dostroić J-Pole do podanej impedancji. Zmień odstęp przewodów albo długość linii dopasowania.")
        w.update(dl=round(a, 3 if lam > 3 else 4), tap=round(b, 1))
    zz, L = z(w), 0.0
    if typ == "gp58" and cewka:
        if zz.imag < 0:
            L = float(f"{-zz.imag / (2e6 * math.pi * f):.4g}")
            zz = z(w, L=L)
        else:
            uw.append("Reaktancja jest dodatnia, więc cewka nie jest potrzebna.")
    # to samo na podziale domyslnym programu (90 na fale): te liczby uzytkownik zobaczy po „Oblicz”
    kon, nec = None, None
    try:
        kon, nec = z(w, 90, L=L), z(w, 90, "nec2", L)
    except Exception:
        uw.append("Nie wszystkie obliczenia kontrolne się udały.")
    if any(q is not None and abs(q - zz) / abs(zz + z0) > .04 for q in (kon, nec)):
        uw.append("Przy domyślnych ustawieniach (90 segmentów na falę, NEC2) impedancja wyjdzie wyraźnie inna. Dokładniejszy jest wynik strojenia. "
                  f"Żeby go zobaczyć w głównym oknie, wybierz silnik momwire i wpisz {GEST} segmentów na falę.")
    # czulosc: ostatnia sekcja (dipol i Yagi: na obu koncach promiennika) dluzsza o krok
    czul, kr = None, .01 if lam > 3 else .001
    try:
        v = dict(w)
        if typ == "yagi":
            v["elementy"] = [(p, d + (2 * kr if i == 1 else 0)) for i, (p, d) in enumerate(w["elementy"])]
        else:
            v["dl"] = w["dl"] + (2 * kr if typ == "dipol" else kr)
        czul = kr, z(v, L=L) - zz
    except Exception:
        uw.append("Nie udało się policzyć wpływu długości ostatniej sekcji.")
    return dict(w=w, z=zz, gest=GEST, kontrola=kon, nec2=nec, cewka=L, uwagi=uw, silnik=silnik, czulosc=czul)


def opis_wymiarow(typ, w):
    """[(nazwa, wartosc z jednostka)] do okna i komentarza w pliku."""
    n = lambda x, k=3: f"{x:.{k}f}".rstrip("0").rstrip(".").replace(".", ",") if k else f"{x:.0f}"
    sek = []
    for k, t in (("sp", "sekcje promiennika" if typ not in ("dipol", "yagi") else "sekcje od środka"), ("sr", "sekcje radiali")):
        if w.get(k):
            if k == "sp" and typ == "yagi":
                o = [(n(dl) + " m" if i < len(w[k]) - 1 else "reszta", fi) for i, (dl, fi) in enumerate(w[k])]
            else:
                o = [(n(b - a) + " m", fi) for a, b, fi in _odcinki(w[k], dlugosc_sekcjonowana(typ, w, k))]
            sek.append((t, ", ".join(f"{a} śr. {n(fi, 2)} mm" for a, fi in o)))
    if typ == "yagi":
        N = ["reflektor", "promiennik"] + [f"direktor {i}" for i in range(1, 9)]
        return [(N[i], f"{n(dl)} m, położenie {n(x)} m") for i, (x, dl) in enumerate(w["elementy"])] + ([] if w.get("sp") else [("średnica elementów", n(w["fi"]) + " mm")]) + sek
    return [(POLA[k][0].split(" [")[0], n(w[k], 0 if k == "n" else 3) + (" " + POLA[k][0].split("[")[1][:-1] if "[" in POLA[k][0] else "")) for k in UZYTE[typ]
            if not (k == "fi" and w.get("sp") and typ != "jpole" or k == "rfi" and w.get("sr"))] + sek
