# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
"""Czytniki plikow antenowych: MMANA-GAL (.maa), NEC / 4nec2 (.nec), EZNEC (.ez).

Kazdy czytnik zwraca obiekt Model. Wszystkie wymiary w metrach, kat w stopniach.

Uklad binarny .ez opracowano na podstawie otwartych opisow i czytnikow:
  Ez2Nec (HanleyStrappman, Apache-2.0) i antennaknobs (Steven Burns, MIT).
Kod ponizej napisano od nowa.
"""
import ast
import cmath
import math
import os
import re
import struct
import warnings
from dataclasses import dataclass, field, replace

C_MHZ = 299.792458


class BladPliku(Exception):
    """Pliku nie da sie wczytac. Tresc jest pokazywana uzytkownikowi."""


MAKS_SEG = 100000       # wiekszego modelu i tak nie da sie policzyc; chroni tez przed zawieszeniem na uszkodzonym pliku


def _granica(n):
    if n > MAKS_SEG:
        raise BladPliku(f"Model ma ponad {MAKS_SEG} segmentów albo elementów. Program tylu nie policzy. Sprawdź liczby w pliku.")


@dataclass
class Drut:
    p1: tuple
    p2: tuple
    r: float
    seg: int
    tag: int = 0
    rho: float = 0.0          # opornosc wlasciwa [ohm*m], 0 = bez strat

    @property
    def dl(self):
        return math.dist(self.p1, self.p2)


@dataclass
class Zrodlo:
    """czlony: [(drut, segment, znak)]; jeden, albo dwa po obu stronach polaczenia."""
    czlony: list
    wartosc: complex = 1 + 0j
    prad: bool = False        # True = zrodlo pradowe
    opis: str = ""


@dataclass
class Obciazenie:
    """Impedancja w szereg z segmentem. z(f_MHz) -> complex."""
    drut: int
    seg: int
    z: object
    opis: str = ""
    rlc: dict = None          # wartosci do edycji (wymiary.z_elementu) albo None


@dataclass
class Siec:
    """Dwuwrotnik: y(f_MHz) -> ((y11,y12),(y21,y22)). Port: (drut,seg) lub ('V',n)."""
    a: object
    b: object                 # None = jednowrotnik, liczy sie tylko y11
    y: object
    opis: str = ""


@dataclass
class Model:
    plik: str = ""
    format: str = ""
    tytul: str = ""
    f: float = 0.0
    druty: list = field(default_factory=list)
    zrodla: list = field(default_factory=list)
    obciazenia: list = field(default_factory=list)
    sieci: list = field(default_factory=list)
    ziemia: str = "wolna"     # wolna | idealna | sommerfeld | mininec
    eps: float = 13.0
    sigma: float = 0.005
    wysokosc: float = 0.0     # dodatkowa wysokosc (MMANA), juz NIE dodana do drutow
    ek: bool = False
    wys: dict = None          # wynik wysokosci()
    pierwotne: dict = None    # druty, zrodla i obciazenia z pliku, przed zmiana wymiarow (wymiary.py)
    czest: list = field(default_factory=list)      # czestotliwosci z kart FR pliku .nec, gdy jest ich kilka
    zmiany: list = field(default_factory=list)     # opis zmian wymiarow
    uwagi: list = field(default_factory=list)      # informacje
    ostrzezenia: list = field(default_factory=list)  # wynik moze byc inny niz w oryginale
    niepelny: list = field(default_factory=list)     # czesci pliku zmieniajace pole lub impedancje, ktorych program nie liczy

    def info(self, t):
        if t not in self.uwagi:
            self.uwagi.append(t)

    def ostrzez(self, t):
        if t not in self.ostrzezenia:
            self.ostrzezenia.append(t)

    def pomin(self, t):
        """Pominieta czesc pliku, ktora zmienia wynik elektryczny: wynik jest niekompletny."""
        self.ostrzez(t)
        if t not in self.niepelny:
            self.niepelny.append(t)


# ------------------------------------------------------------------ wspolne
def _blisko(a, b, tol=1e-4):
    return math.dist(a, b) <= tol


def _polaczone(druty, i, koniec2):
    """Inne konce drutow stykajace sie z koncem drutu i: [(j, koniec2_j)]."""
    p = druty[i].p2 if koniec2 else druty[i].p1
    out = []
    for j, d in enumerate(druty):
        for k2, q in ((False, d.p1), (True, d.p2)):
            if (j, k2) != (i, koniec2) and _blisko(p, q):
                out.append((j, k2))
    return out


def punkt_zasilania(m, nr=0):
    """Polozenie zrodla nr w ukladzie modelu: ((x, y, z), opis) albo (None, powod).

    Zrodlo na styku drutow lub przy ziemi: punkt styku, a nie srodek pierwszego segmentu, zeby wynik nie zalezal
    od podzialu. Zrodlo w srodku drutu: srodek segmentu. Zrodlo w wezle wirtualnym (EZNEC): miejsce, w ktorym
    linia albo siec laczy sie z drutem.
    """
    if nr >= len(m.zrodla):
        return None, "model nie ma źródła"
    cz, opis = [c[:2] for c in m.zrodla[nr].czlony], ""
    if cz[0][0] == "V":
        byly, kol, cel = {cz[0]}, [cz[0]], None
        while kol and cel is None:
            w = kol.pop(0)
            for q in m.sieci:
                for a, b in ((q.a, q.b), (q.b, q.a)):
                    if a == w and b is not None and b not in byly:
                        byly.add(b)
                        kol.append(b)
                        if b[0] != "V" and cel is None:
                            cel = b
        if cel is None:
            return None, "źródło nie jest połączone z żadnym drutem"
        cz, opis = [cel], "przez linię zasilającą"
    if len(cz) == 2:
        a, b = (m.druty[c[0]] for c in cz)
        d, p = min(((math.dist(p, q), p) for p in (a.p1, a.p2) for q in (b.p1, b.p2)), key=lambda t: t[0])
        if d <= 1e-3:
            return tuple(map(float, p)), opis
    i, s = cz[0]
    d = m.druty[i]
    if d.seg > 1:
        for k2, ok in ((False, s == 1), (True, s == d.seg)):
            p = d.p2 if k2 else d.p1
            if ok and (_polaczone(m.druty, i, k2) or (m.ziemia != "wolna" and abs(p[2]) < 1e-6)):
                return tuple(map(float, p)), opis
    t = (s - 0.5) / d.seg
    return tuple(float(u + (v - u) * t) for u, v in zip(d.p1, d.p2)), opis


def wysokosci(m):
    """Wysokosci w ukladzie modelu [m], bez dodatkowego podniesienia: dol, zas (None = brak), czubek i opis zasilania."""
    z = [q[2] for d in m.druty for q in (d.p1, d.p2)]
    p, opis = punkt_zasilania(m)
    return dict(dol=float(min(z)), zas=p[2] if p else None, czubek=float(max(z)), opis=opis)


def czlony_na_koncu(druty, i, koniec2):
    """Zrodlo dokladnie na koncu drutu: dwa pol-zrodla, gdy styka sie jeden inny drut."""
    sa = druty[i].seg if koniec2 else 1
    h = _polaczone(druty, i, koniec2)
    if len(h) == 1:
        j, jk2 = h[0]
        sb = druty[j].seg if jk2 else 1
        return [(i, sa, 1.0), (j, sb, 1.0 if koniec2 != jk2 else -1.0)]
    return [(i, sa, 1.0)]


def z_szereg(r, l, c):
    def z(f):
        w = 2e6 * math.pi * f
        return complex(r, w * l) + (1 / (1j * w * c) if c else 0)
    return z


def z_rownolegle(r, l, c):
    def z(f):
        w = 2e6 * math.pi * f
        y = (1 / r if r else 0) + (1 / (1j * w * l) if l else 0) + (1j * w * c if c else 0)
        return 1 / y if y else complex(1e12)
    return z


def z_pulapka(r, l, c):
    """R i L w szereg, rownolegle C."""
    def z(f):
        w = 2e6 * math.pi * f
        zl = complex(r, w * l)
        if not c:
            return zl
        y = 1j * w * c + (1 / zl if zl else 1e12)
        return 1 / y if y else complex(1e12)
    return z


def y_linia(z0, dl, vf=1.0, odwrocona=False, y1=0j, y2=0j, tlum=0.0, f_tlum=0.0):
    """Linia dlugosci dl [m]; dl < 0 = dlugosc elektryczna w stopniach; tlum w dB/m."""
    def y(f):
        beta = 2 * math.pi * f / (C_MHZ * vf)
        d = dl if dl >= 0 else math.radians(-dl) / beta
        a = tlum / 8.685889638 * (math.sqrt(f / f_tlum) if f_tlum else 1.0)
        g = complex(a, beta) * d
        zc = z0 * complex(1.0, -a / beta)
        if abs(cmath.sinh(g)) < 1e-9:
            g += 1e-7
        y11 = 1 / (zc * cmath.tanh(g))
        y12 = -1 / (zc * cmath.sinh(g))
        if odwrocona:
            y12 = -y12
        return ((y11 + y1, y12), (y12, y11 + y2))
    return y


def y_odcinek(z0, dl, vf, zwarty, tlum=0.0, f_tlum=0.0):
    ly = y_linia(z0, dl, vf, tlum=tlum, f_tlum=f_tlum)

    def y(f):
        (a, b), (_, d) = ly(f)
        yw = a if zwarty else a - b * b / d
        return ((yw, 0), (0, 0))
    return y


def _tekst(plik):
    with open(plik, "rb") as fh:
        b = fh.read()
    for k in ("utf-8-sig", "cp1250"):
        try:
            return b.decode(k)
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1")


# --------------------------------------------------------------------- .maa
KR = 2.0          # najkrotszy segment przy polaczeniu = KR promieni najgrubszego stykajacego sie drutu


def podzial_mmana(dl, r, seg, lam, dm1, dm2, sc, ec, dmin=0.0):
    """Dlugosci segmentow, jakie MMANA-GAL przyjmuje przy automatycznym podziale (seg <= 0).

    Regule odczytano z tabel pradow zapisanych przez MMANA-GALbasic 3.5: na koncu drutu EC najkrotszych
    segmentow (lambda/DM1, lecz nie mniej niz srednica drutu), potem kazdy nastepny SC razy dluzszy,
    az do lambda/DM2; srodek jest dzielony rowno. seg: -1 oba konce, -2 poczatek, -3 koniec, 0 rowno.
    dmin: dodatkowe ograniczenie dla NEC, ktorego MMANA nie ma.
    """
    dmax, d0 = lam / dm2, max(lam / dm1, 2 * r, dmin)
    _granica(dl / dmax)
    if seg == 0:
        n = 2 * max(1, int(dl / 2 / dmax + 0.5))
        return [dl / n] * n
    cal = dl if seg in (-2, -3) else dl / 2
    ile = max(2, int(ec))
    if (ile + 0.5) * d0 >= cal:         # za krotki na zageszczanie
        n = max(1, int(cal / d0 + 0.5))
        _granica(n)
        kon, sr = [], [cal / n] * n
    else:
        kon, zost, q = [d0] * ile, cal - ile * d0, d0 * max(sc, 1.0001)
        while q <= dmax and zost / q >= 2.5:
            _granica(len(kon))
            kon.append(q)
            zost -= q
            q *= max(sc, 1.0001)
        n = max(1, int(zost / dmax) if q > dmax else math.ceil(zost / q))
        sr = [zost / n] * n
    if seg == -2:
        return kon + sr
    if seg == -3:
        return sr + kon[::-1]
    return kon + sr + sr + kon[::-1]


def wczytaj_maa(plik, gestosc=90, f=None, zmiany=None):
    """gestosc = liczba segmentow na dlugosc fali albo "mmana" (podzial wedlug ustawien DM1, DM2, SC, EC z pliku).

    f = czestotliwosc obliczen [MHz]; wyzsza niz w pliku zageszcza podzial."""
    linie = [x.strip() for x in _tekst(plik).splitlines()]
    m = Model(plik=plik, format="MMANA-GAL .maa")
    if len(linie) < 5:
        raise BladPliku("Plik .maa jest za krótki.")
    m.tytul = linie[0]

    def pola(s):
        return [x for x in re.split(r"[,\t ]+", s.strip()) if x]

    def l(x, d=0.0):
        try:
            v = float(x)
        except (TypeError, ValueError):
            return d
        if not math.isfinite(v):
            raise BladPliku(f"Nieprawidłowa liczba w pliku: {x}")
        return v

    # naglowki sekcji: kolejnosc jest stala, nazwy bywaja tlumaczone
    gw = [i for i, s in enumerate(linie) if re.match(r"^\*+[^*]+\*+$", s)]
    if not gw:
        raise BladPliku("Nie znaleziono sekcji ***Wires***. To nie wygląda na plik MMANA.")
    i_f = next((i for i in range(1, gw[0]) if linie[i] == "*"), None)
    m.f = l(linie[i_f + 1]) if i_f is not None else l(linie[gw[0] - 1])
    if m.f <= 0:
        raise BladPliku("Brak częstotliwości w pliku .maa.")
    sekcje = {}
    nazwy = ["wires", "source", "load", "segm", "g/h"]
    for k, i in enumerate(gw):
        n = linie[i].strip("* ").lower()
        klucz = next((x for x in nazwy if n.startswith(x)), nazwy[k] if k < len(nazwy) else n)
        sekcje[klucz] = i

    def liczba(i):
        p = pola(linie[i + 1])
        return int(l(p[0])) if p else 0

    # tabela rur stopniowanych
    stop = {}
    for i, s in enumerate(linie):
        if s.startswith("$$$"):
            for t in linie[i + 2:i + 2 + liczba(i)]:
                p = [l(x) for x in pola(t)]
                if len(p) >= 4:
                    stop[round(p[0], 6)] = (int(p[1]), list(zip(p[2::2], p[3::2])))
            break

    lam = C_MHZ / max(m.f, f or 0)
    jak_mmana = gestosc == "mmana"
    dm = (800.0, 80.0, 2.0, 2.0)
    if jak_mmana and "segm" in sekcje:
        p = [l(x) for x in pola(linie[sekcje["segm"] + 1])]
        if len(p) >= 4 and p[0] >= p[1] > 0 and p[2] >= 1 and p[3] >= 1:
            dm = tuple(p[:4])
        else:
            m.ostrzez("Ustawienia podziału w pliku są niepełne lub błędne: przyjęto DM1 = 800, DM2 = 80, SC = 2, EC = 2.")
    grubsze = []
    wezly = {}                      # drut MMANA -> dlugosci segmentow MMANA
    lanc = []                       # drut MMANA -> [indeksy drutow modelu]
    iw = sekcje["wires"]
    nw = liczba(iw)
    surowe = []
    for t in linie[iw + 2:iw + 2 + nw]:
        p = [l(x) for x in pola(t)]
        if len(p) < 7:
            raise BladPliku("Niepełny opis drutu: " + t)
        surowe.append(p)

    # druty, na ktorych srodku jest zrodlo lub obciazenie, dostaja nieparzysta liczbe segmentow
    poz = re.compile(r"^w(\d+)([bce])(-?\d+)?$", re.I)
    nieparz = set()
    for kl in ("source", "load"):
        if kl in sekcje:
            for t in linie[sekcje[kl] + 2:sekcje[kl] + 2 + liczba(sekcje[kl])]:
                g = poz.match((pola(t) or [""])[0])
                if g and g.group(2).lower() == "c":
                    nieparz.add(int(g.group(1)) - 1)

    # wymiary z pliku i ich zmiany; dzieki temu podzial na segmenty jest taki, jakby zmieniono sam plik
    prt = []
    if "source" in sekcje:
        for t in linie[sekcje["source"] + 2:sekcje["source"] + 2 + liczba(sekcje["source"])]:
            g = poz.match((pola(t) or [""])[0])
            if g and 0 <= int(g.group(1)) - 1 < len(surowe):
                prt.append((int(g.group(1)) - 1, {"b": 0.0, "c": 0.5, "e": 1.0}[g.group(2).lower()]))
    uziem = "g/h" in sekcje and int(l((pola(linie[sekcje["g/h"] + 1]) or ["0"])[0])) in (1, 2)
    m.pierwotne = dict(druty=[(tuple(p[:3]), tuple(p[3:6]), p[6]) for p in surowe], porty=prt, uziem=uziem, wiersze=(iw + 2, sekcje.get("load")))
    if zmiany:
        import wymiary
        if any(p[6] <= 0 and "r" in (zmiany.get("druty") or {}).get(i, {}) for i, p in enumerate(surowe)):
            raise BladPliku("Promienia rury stopniowanej ani izolatora nie da się zmienić w programie.")
        surowe = [[*a, *b, r, *p[7:]] for (a, b, r), p in zip(wymiary.zastosuj(m.pierwotne["druty"], prt, uziem, zmiany), surowe)]

    def dodaj_mmana(a, b, r, seg, nr):
        """Drut z zageszczonymi koncami: kazda grupa rownych segmentow to osobny odcinek NEC."""
        d = math.dist(a, b)
        # segment lezacy w calosci wewnatrz grubszego drutu, z ktorym sie styka, psuje obliczenia NEC
        gr = max([q[6] for q in surowe if q[6] > r and any(_blisko(x, y) for x in (a, b) for y in (q[:3], q[3:6]))], default=0.0)
        s = podzial_mmana(d, r, seg, lam, *dm, KR * gr)
        if gr and KR * gr > max(lam / dm[0], 2 * r):
            grubsze.append(nr + 1)
        wezly[nr] = s
        grupy = []
        for x in s:
            if grupy and abs(grupy[-1][0] - x) < 1e-9 * d:
                grupy[-1][1] += 1
            else:
                grupy.append([x, 1])
        if nr in nieparz and sum(g[1] for g in grupy) % 2 == 0 and len(grupy) % 2:
            # MMANA wstawia zrodlo w wezel miedzy segmentami, NEC w segment: srodek musi miec ich liczbe nieparzysta
            g = grupy[len(grupy) // 2]
            q = g[0] * g[1]
            g[1] += 1 if q / (g[1] + 1) >= 2 * r or g[1] == 1 else -1
            g[0] = q / g[1]
        out, z = [], 0.0
        pkt = lambda t: tuple(a[k] + (b[k] - a[k]) * t / d for k in range(3))
        for i, (x, n) in enumerate(grupy):
            z2 = d if i == len(grupy) - 1 else z + x * n
            m.druty.append(Drut(tuple(a) if i == 0 else pkt(z), tuple(b) if z2 == d else pkt(z2), r, n, nr + 1))
            out.append(len(m.druty) - 1)
            z = z2
        return out

    def dodaj(a, b, r, seg, nr):
        d = math.dist(a, b)
        if seg <= 0 and jak_mmana:      # odcinek rury stopniowanej
            seg = max(1, math.ceil(d / lam * dm[1] - 1e-9))
            seg = max(1, min(seg, int(d / (2.0 * r)) or 1))
        if seg <= 0:
            seg = max(1, math.ceil(d / lam * gestosc - 1e-9))
            if r > 0:
                seg = max(1, min(seg, int(d / (2.0 * r)) or 1))
        if nr in nieparz and seg % 2 == 0:
            seg += 1
        m.druty.append(Drut(tuple(a), tuple(b), r, seg, nr + 1))
        return len(m.druty) - 1

    for nr, p in enumerate(surowe):
        a, b, r = p[:3], p[3:6], p[6]
        seg = int(p[7]) if len(p) > 7 else -1
        if r == 0:
            m.info(f"Drut {nr + 1} ma promień 0 (izolator) i został pominięty.")
            lanc.append([])
            continue
        dl = math.dist(a, b)
        if dl < 1e-7:
            m.ostrzez(f"Drut {nr + 1} ma zerową długość i został pominięty.")
            lanc.append([])
            continue
        if r > 0:
            lanc.append(dodaj_mmana(a, b, r, seg, nr) if jak_mmana and seg <= 0 else [dodaj(a, b, r, seg, nr)])
            continue
        if round(r, 6) not in stop:
            raise BladPliku(f"Drut {nr + 1}: brak tabeli rur stopniowanych dla R = {r}.")
        typ, rury = stop[round(r, 6)]
        # Typy wedlug MMANA-GAL: 0 i 2 = symetrycznie od srodka, 1 i 3 = od konca 1 do konca 2 (2 i 3: podzial rowny).
        # W symetrycznych pierwsza dlugosc to cala rura srodkowa, a nastepne przypadaja na kazda strone.
        sym = typ in (0, 2)
        cal = dl / 2 if sym else dl
        if sym and rury:
            rury = [(rury[0][0] / 2, rury[0][1]), *rury[1:]]
        odc, s = [], 0.0
        for lg, rr in rury:
            k = min(lg, cal - s)
            if k > 1e-6:
                odc.append((s, s + k, rr))
                s += k
        if sym:                     # symetrycznie od srodka
            lewa = [(cal - z2, cal - z1, rr) for z1, z2, rr in reversed(odc[1:])]
            srodek = [(cal - odc[0][1], cal + odc[0][1], odc[0][2])]
            prawa = [(cal + z1, cal + z2, rr) for z1, z2, rr in odc[1:]]
            odc = lewa + srodek + prawa
        pkt = lambda t: [a[k] + (b[k] - a[k]) * t / dl for k in range(3)]
        lanc.append([dodaj(pkt(z1), pkt(z2), rr, 0, nr) for z1, z2, rr in odc])
        if len(odc) > 1:
            m.info(f"Drut {nr + 1}: rura stopniowana podzielona na {len(odc)} odcinki o różnych promieniach.")

    def miejsce(t):
        """'w3c' -> (indeks drutu, segment, na_koncu: None/False/True)"""
        g = poz.match(t)
        if not g:
            raise BladPliku("Nieznane położenie: " + t)
        w, gdzie, od = int(g.group(1)) - 1, g.group(2).lower(), int(g.group(3) or 0)
        if not (0 <= w < len(lanc)) or not lanc[w]:
            raise BladPliku(f"Źródło lub obciążenie na nieistniejącym drucie {w + 1}.")
        ks = lanc[w]
        if od and w in wezly:           # przesuniecie liczone w segmentach MMANA, jak w oryginale
            s = wezly[w]
            n = {"b": abs(od), "c": len(s) // 2 + od, "e": len(s) - abs(od)}[gdzie]
            if not 0 < n < len(s):
                raise BladPliku(f"{t}: przesunięcie wychodzi poza drut {w + 1}.")
            pol, z = sum(s[:n]), 0.0
            for k in ks:
                d = m.druty[k]
                if z + d.dl >= pol - 1e-9:
                    break
                z += d.dl
            m.info(f"{t}: położenie według podziału MMANA, z dokładnością do pół segmentu.")
            return k, min(d.seg, max(1, int((pol - z) / d.dl * d.seg - 1e-6) + 1)), None
        if gdzie == "c":
            pol, s = sum(m.druty[k].dl for k in ks) / 2, 0.0
            for k in ks:
                d = m.druty[k]
                if s + d.dl >= pol - 1e-9:
                    seg = min(d.seg, int((pol - s) / d.dl * d.seg) + 1)
                    break
                s += d.dl
            if od:
                m.ostrzez(f"{t}: przesunięcie o {od} przeliczono na segmenty NEC; w MMANA podział jest inny.")
                seg = min(max(1, seg + od), d.seg)
            return k, seg, None
        k = ks[-1] if gdzie == "e" else ks[0]
        n = m.druty[k].seg
        if od:
            m.ostrzez(f"{t}: przesunięcie o {od} przeliczono na segmenty NEC; w MMANA podział jest inny.")
            return k, (max(1, n - abs(od)) if gdzie == "e" else min(n, 1 + abs(od))), None
        return k, (n if gdzie == "e" else 1), gdzie == "e"

    # zrodla
    i = sekcje.get("source")
    if i is not None:
        for t in linie[i + 2:i + 2 + liczba(i)]:
            p = pola(t)
            if len(p) < 3:
                continue
            k, s, konc = miejsce(p[0])
            cz = [(k, s, 1.0)] if konc is None else czlony_na_koncu(m.druty, k, konc)
            m.zrodla.append(Zrodlo(cz, cmath.rect(l(p[2], 1.0), math.radians(l(p[1]))), False, p[0]))
    # obciazenia
    i = sekcje.get("load")
    if i is not None and liczba(i):
        q = pola(linie[i + 1])
        wl = len(q) < 2 or int(l(q[1], 1)) != 0
        for nw_, t in enumerate(linie[i + 2:i + 2 + liczba(i)], i + 2):
            p = pola(t)
            if len(p) < 3:
                continue
            if not wl:
                m.info(f"Obciążenie {p[0]} jest w pliku wyłączone.")
                continue
            k, s, _ = miejsce(p[0])
            typ, v = int(l(p[1])), [l(x) for x in p[2:]]
            v += [0.0] * 4
            if typ == 0:
                L, Cc, Q = v[0] * 1e-6, v[1] * 1e-12, v[2]

                def z(f, L=L, Cc=Cc, Q=Q):
                    w = 2e6 * math.pi * f
                    r = w * L / Q if Q > 0 else 0.0
                    if not L:
                        return 1 / (1j * w * Cc) if Cc else 0j
                    return z_pulapka(r, L, Cc)(f)
                op = f"L={v[0]:g} µH, C={v[1]:g} pF, Q={v[2]:g}"
                rlc = dict(typ="M", L=L, C=Cc, Q=Q)
            elif typ == 1:
                z = lambda f, zz=complex(v[0], v[1]): zz
                op = f"{v[0]:g} {v[1]:+g}j Ω"
                rlc = dict(typ="Z", R=v[0], X=v[1])
            else:
                m.pomin(f"Obciążenie {p[0]} typu {typ} (współczynniki S) nie jest obsługiwane i zostało pominięte.")
                continue
            rlc["wiersz"] = nw_
            m.obciazenia.append(Obciazenie(k, s, z, p[0] + ": " + op, rlc))
    # ziemia, wysokosc, material
    i = sekcje.get("g/h")
    if i is not None:
        p = [l(x) for x in pola(linie[i + 1])] + [0.0] * 4
        m.ziemia = {0: "wolna", 1: "idealna", 2: "mininec"}.get(int(p[0]), "wolna")
        m.wysokosc = p[1]
        rho = {1: 1.72e-8, 2: 1.72e-8, 3: 2.82e-8, 4: 2.82e-8, 5: 1e-7, 6: 1e-7}.get(int(p[2]), 0.0)
        for d in m.druty:
            d.rho = rho
        if int(p[2]) in (5, 6):
            m.ostrzez("Drut stalowy: program uwzględnia oporność, ale nie przenikalność magnetyczną. Straty będą zaniżone.")
        if m.ziemia == "mininec":
            m.info("Plik .maa nie zawiera parametrów gruntu: przyjęto εr = 13, σ = 5 mS/m (zmienisz je w programie).")
    if jak_mmana:
        m.info(f"Podział na segmenty jak w MMANA: DM1 = {dm[0]:g}, DM2 = {dm[1]:g}, SC = {dm[2]:g}, EC = {dm[3]:g} przy {max(m.f, f or 0):g} MHz. "
               "Drut ze źródłem lub obciążeniem w środku ma o jeden segment inaczej, bo NEC wstawia źródło w segment, a MMANA w węzeł.")
        if grubsze:
            m.info(f"Najkrótsze segmenty wydłużono do średnicy grubszego drutu, z którym się stykają (drutów: {len(grubsze)}). MMANA tego nie robi, ale NEC2 tego wymaga.")
        if stop:
            m.info("Rury stopniowane podzielono równo (λ/DM2), bez zagęszczania przy zmianach średnicy.")
    else:
        m.info(f"Druty podzielono na segmenty automatycznie ({gestosc} na długość fali przy {max(m.f, f or 0):g} MHz), bo MMANA używa innego podziału niż NEC.")
    if not m.zrodla:
        m.ostrzez("W pliku nie ma źródła zasilania.")
    return m


# --------------------------------------------------------------------- .nec
_JEDN = {"mm": 1e-3, "cm": 1e-2, "in": 0.0254, "ft": 0.3048, "nh": 1e-9, "uh": 1e-6, "mh": 1e-3,
         "pf": 1e-12, "nf": 1e-9, "uf": 1e-6, "pi": math.pi}


def _awg(n):
    return 0.127e-3 * 92 ** ((36 - n) / 39) / 2


_FUN = {
    "sin": lambda x: math.sin(math.radians(x)), "cos": lambda x: math.cos(math.radians(x)),
    "tan": lambda x: math.tan(math.radians(x)), "atn": lambda x: math.degrees(math.atan(x)),
    "atan": lambda x: math.degrees(math.atan(x)), "asin": lambda x: math.degrees(math.asin(x)),
    "acos": lambda x: math.degrees(math.acos(x)), "sqr": math.sqrt, "sqrt": math.sqrt,
    "exp": math.exp, "log": math.log, "ln": math.log, "log10": math.log10, "abs": abs,
    "int": lambda x: float(math.floor(x)), "fix": lambda x: float(int(x)),
    "sgn": lambda x: float((x > 0) - (x < 0)), "min": min, "max": max,
    "mod": lambda a, b: math.fmod(a, b),
}
_LICZBA = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([ed][+-]?\d+)?$", re.I)


def oblicz_wyr(s, sym):
    """Wyrazenie w stylu 4nec2: symbole, + - * / ^, funkcje (katy w stopniach), #12 = drut AWG."""
    s = s.strip().lower()
    if _LICZBA.match(s):
        v = float(s.replace("d", "e"))
        if not math.isfinite(v):
            raise BladPliku("Liczba poza zakresem: " + s)
        return v
    if re.search(r"#\s*\.", s):
        raise BladPliku(f"Zapis „{s}” jest niejasny: # oznacza w 4nec2 numer grubości drutu (AWG), który jest liczbą całkowitą. Program nie zgaduje znaczenia; wpisz wartość w metrach.")
    s = re.sub(r"#(\d+)", lambda g: repr(_awg(int(g.group(1)))), s).replace("^", "**")
    s = re.sub(r"(?<![\w.])(\d+\.?\d*|\.\d+)(mm|cm|in|ft|nh|uh|mh|pf|nf|uf)\b", r"(\1*\2)", s)
    # przedrostek, bo symbole "in", "as", "if"... sa slowami kluczowymi Pythona
    s0, s = s, re.sub(r"(?<![\w.])[a-z_]\w*", lambda g: "s_" + g.group(0), s)

    def e(n):
        if isinstance(n, ast.Expression):
            return e(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            naz = n.id[2:]
            if naz in sym:
                return sym[naz]
            if naz in _JEDN:
                return _JEDN[naz]
            if naz == "nofile":
                raise BladPliku("to zapis NEC-5, którego ta wersja nie obsługuje")
            raise BladPliku(f"Nieznany symbol: {naz}")
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = e(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp):
            a, b = e(n.left), e(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                return a / b
            if isinstance(n.op, ast.Pow) and abs(b) <= 64:
                return a ** b
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id[2:] in _FUN and not n.keywords:
            return float(_FUN[n.func.id[2:]](*[e(x) for x in n.args]))
        raise BladPliku("Nie rozumiem wyrażenia: " + s0)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")         # np. „2or”: Python ostrzega w konsoli, a blad i tak zglaszamy nizej
            v = e(ast.parse(s, mode="eval"))
        if isinstance(v, complex) or not math.isfinite(v):          # np. pierwiastek z liczby ujemnej
            raise ValueError
        return v
    except (SyntaxError, ValueError, ZeroDivisionError, TypeError, OverflowError, RecursionError):
        raise BladPliku("Błąd w wyrażeniu: " + s0) from None


def _dziel(s, znaki):
    """Dzieli po podanych znakach, ale nie wewnatrz nawiasow."""
    out, cur, gl = [], "", 0
    for c in s:
        gl += (c == "(") - (c == ")")
        if c in znaki and gl <= 0:
            if cur:
                out.append(cur)
            cur = ""
        else:
            cur += c
    return out + ([cur] if cur else [])


_POMIJANE = {"RP", "XQ", "NE", "NH", "PT", "PQ", "KH", "CP", "PL", "NX", "WG", "OP", "IS", "VC", "JN", "UM", "MP",
             "PS", "LE", "LH", "EN", "GF", "CW", "SP", "SM", "SC"}


def wczytaj_nec(plik, gestosc=90, f=None):
    m = Model(plik=plik, format="NEC / 4nec2 .nec")
    sym, kom, W, ex, ld, tl, nt = {}, [], [], [], [], [], []
    ge, gn, czest, wyk, gotowe = 0, None, [], 0, False
    fr, fr_rp, inne, sam_rp = [], None, False, False         # ostatnia karta FR; FR obowiazujaca przy pierwszej RP po samym XQ
    druty_gc = None

    def obrot(p, rx, ry, rz, t):
        x, y, z = p
        a, b, g = map(math.radians, (rx, ry, rz))
        y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
        x, z = x * math.cos(b) + z * math.sin(b), -x * math.sin(b) + z * math.cos(b)
        x, y = x * math.cos(g) - y * math.sin(g), x * math.sin(g) + y * math.cos(g)
        return (x + t[0], y + t[1], z + t[2])

    def kopia(d, fn, dt, r=None):
        return Drut(fn(d.p1), fn(d.p2), d.r if r is None else r, d.seg, d.tag + dt if d.tag else 0)

    for nr, surowa in enumerate(_tekst(plik).splitlines(), 1):
        s = surowa.strip()
        if not s:
            continue
        k = s[:2].upper()
        if k in ("CM", "CE"):
            if s[2:].strip():
                kom.append(s[2:].strip())
            continue
        s = re.split(r"['!]", s, maxsplit=1)[0].strip()
        if not s:
            continue
        k = s[:2].upper()
        try:
            if k == "SY":
                for czesc in _dziel(s[2:].strip(), ","):
                    if "=" in czesc:
                        n, w = czesc.split("=", 1)
                        sym[n.strip().lower()] = oblicz_wyr(w.replace(" ", ""), sym)
                continue
            if k in _POMIJANE:
                v = []
            else:       # zapis 4nec2 "50%" (polozenie na drucie) koduje liczba ujemna
                v = [-oblicz_wyr(x[:-1], sym) / 100 if x.endswith("%") else oblicz_wyr(x, sym)
                     for x in _dziel(s[2:].strip(), " ,\t")]
        except BladPliku as e:
            raise BladPliku(f"Wiersz {nr}: {e}") from None
        n_ = len(v)
        v += [0.0] * (14 - n_)
        if k in ("GW", "GA", "GH", "GM", "GR", "FR"):
            _granica(v[1])
        _granica(sum(d.seg for d in W) if k in ("GX", "GM", "GR") else len(W))
        if gotowe and k in ("EX", "LD", "TL", "NT", "GN", "GD", "EK"):
            inne = True             # dalsze przebiegi dotycza juz innego ukladu
        if k == "GW":
            if v[8] == 0:
                druty_gc = v
                continue
            if v[1] < 1:
                m.ostrzez(f"Wiersz {nr}: drut bez segmentów pominięty.")
                continue
            W.append(Drut(tuple(v[2:5]), tuple(v[5:8]), abs(v[8]), int(v[1]), int(v[0])))
        elif k == "GC":
            if druty_gc is None:
                raise BladPliku(f"Wiersz {nr}: GC bez poprzedzającego GW.")
            g, nseg = druty_gc, int(druty_gc[1])
            q, r1, r2 = v[2] or 1.0, v[3], v[4]
            dl0 = [q ** i for i in range(nseg)]
            suma, poz = sum(dl0), 0.0
            for i, d in enumerate(dl0):
                a, b = poz / suma, (poz + d) / suma
                poz += d
                pk = lambda t: tuple(g[2 + j] + (g[5 + j] - g[2 + j]) * t for j in range(3))
                rr = r1 * (r2 / r1) ** (i / (nseg - 1)) if nseg > 1 and r1 > 0 and r2 > 0 else r1
                W.append(Drut(pk(a), pk(b), rr, 1, int(g[0])))
            druty_gc = None
        elif k == "GA":
            ns = int(v[1])
            kt = [math.radians(v[3] + (v[4] - v[3]) * i / ns) for i in range(ns + 1)]
            for a, b in zip(kt, kt[1:]):
                W.append(Drut((v[2] * math.cos(a), 0.0, v[2] * math.sin(a)),
                              (v[2] * math.cos(b), 0.0, v[2] * math.sin(b)), v[5], 1, int(v[0])))
        elif k == "GH":
            ns, S, HL = int(v[1]), v[2], v[3]
            if not HL or not S:
                raise BladPliku(f"Wiersz {nr}: płaska spirala GH (HL = 0) nie jest obsługiwana.")

            def pk(i):
                zz = abs(HL) * i / ns
                t = zz / abs(HL)
                kat = 2 * math.pi * zz / abs(S)
                a = v[4] + ((v[6] or v[4]) - v[4]) * t
                b = (v[5] or v[4]) + ((v[7] or v[5] or v[4]) - (v[5] or v[4])) * t
                x, y = a * math.cos(kat), b * math.sin(kat)
                return (y, x, zz) if HL < 0 else (x, y, zz)
            for i in range(ns):
                W.append(Drut(pk(i), pk(i + 1), v[8], 1, int(v[0])))
        elif k == "GS":
            sk = v[2]
            for d in W:
                d.p1, d.p2 = tuple(sk * x for x in d.p1), tuple(sk * x for x in d.p2)
                d.r *= sk
        elif k == "GM":
            it, ile, t, its = int(v[0]), int(v[1]), v[5:8], int(v[8])
            i0 = next((i for i, d in enumerate(W) if d.tag == its), 0) if its else 0
            fn = lambda p: obrot(p, v[2], v[3], v[4], t)
            if ile == 0:
                W[i0:] = [kopia(d, fn, it) for d in W[i0:]]
            else:
                ost = W[i0:]
                for _ in range(ile):
                    ost = [kopia(d, fn, it) for d in ost]
                    W += ost
                    _granica(len(W))
        elif k == "GX":
            it, c = int(v[0]), f"{int(v[1]):03d}"
            for os_, zn in ((2, c[2]), (1, c[1]), (0, c[0])):
                if zn != "0":
                    fn = lambda p, o=os_: tuple(-x if j == o else x for j, x in enumerate(p))
                    W += [kopia(d, fn, it) for d in W]
                    it *= 2
        elif k == "GR":
            it, ile = int(v[0]), int(v[1])
            baza = list(W)
            for i in range(1, ile):
                fn = lambda p, a=360.0 * i / ile: obrot(p, 0, 0, a, (0, 0, 0))
                W += [kopia(d, fn, it * i) for d in baza]
                _granica(len(W))
        elif k in ("SP", "SM", "SC"):
            raise BladPliku("Model zawiera płaty powierzchniowe (SP/SM). Ta wersja obsługuje tylko druty.")
        elif k in ("GF", "CW"):
            raise BladPliku(f"Karta {k} nie jest obsługiwana.")
        elif k == "GE":
            ge = int(v[0])
        elif k == "EK":
            m.ek = int(v[0]) != -1
        elif k == "FR":
            n = max(1, int(v[1]))
            fr = [round(v[4] * v[5] ** i if int(v[0]) == 1 else v[4] + v[5] * i, 9) for i in range(n)]
            if not gotowe and not czest:
                czest = fr
        elif k == "GN":
            if not gotowe:
                gn = (int(v[0]), v[4], v[5], int(v[1]))
        elif k == "GD" and not gotowe and gn and gn[0] == 1 and v[4] > 1:
            gn = (3, v[4], v[5], 0)
        elif k == "EX":
            if not gotowe:
                ex.append((nr, v))
        elif k == "LD":
            if not gotowe:
                ld.append((nr, v, n_))
        elif k == "TL":
            if not gotowe:
                tl.append((nr, v))
        elif k == "NT":
            if not gotowe:
                nt.append((nr, v))
        elif k in ("RP", "XQ", "NE", "NH"):
            if k == "RP" and not sam_rp:
                sam_rp = True
                if gotowe and fr != czest and not inne:
                    fr_rp = fr
            wyk += 1
            gotowe = True
        elif k == "EN":
            break
        elif k in ("PT", "PQ", "KH", "CP", "PL", "NX", "WG", "GD", "OP", "IS", "VC", "JN", "UM", "MP", "PS", "LE", "LH"):
            if k == "NX":
                break
            if k in ("IS", "UM", "JN", "VC", "MP"):
                m.pomin(f"Karta {k} (NEC-4/NEC-5) została pominięta.")
        else:
            m.pomin(f"Wiersz {nr}: nieznana karta „{k}” pominięta.")

    if not W:
        raise BladPliku("W pliku nie ma żadnego drutu (GW).")
    _granica(sum(d.seg for d in W))
    if any(d.r <= 0 for d in W):
        raise BladPliku("Drut o zerowym promieniu. Możliwe, że to zapis NEC-4, którego ta wersja nie obsługuje.")
    m.druty = W
    m.tytul = kom[0] if kom else os.path.basename(plik)
    if not czest or czest[0] <= 0:
        m.ostrzez("Brak karty FR: przyjęto 299,8 MHz. Ustaw własną częstotliwość.")
        czest = [299.8]
    m.f = czest[0]
    if fr_rp and fr_rp[0] > 0:
        m.f = fr_rp[0]
        m.info(f"Charakterystykę w pliku (karta RP) poprzedza osobna karta FR: przyjęto {m.f:g} MHz, a nie {czest[0]:g} MHz z początku przemiatania.")
    m.czest = sorted({x for x in (*czest, *(fr_rp or ())) if x > 0})
    if len(czest) > 1 and not fr_rp:
        m.ostrzez(f"Plik zawiera kilka częstotliwości ({czest[0]:g}–{czest[-1]:g} MHz), a program liczy dla pierwszej: {czest[0]:g} MHz. Inną wybierz z listy pola „Częstotliwość”.")
    if wyk > 1:
        m.info("Plik zlicza kilka przebiegów; użyto danych pierwszego.")

    def segm(tag, seg, nr):
        tag = int(tag)
        if seg < 0:
            n = sum(d.seg for d in W if tag in (0, d.tag))
            seg = min(n, max(1, round(-seg * n + 0.5)))
        seg, ile = int(seg), 0
        for i, d in enumerate(W):
            if tag == 0 or d.tag == tag:
                if seg <= ile + d.seg:
                    return i, max(1, seg - ile)
                ile += d.seg
        raise BladPliku(f"Wiersz {nr}: nie ma segmentu {seg} na drucie o numerze (tag) {tag}.")

    for nr, v in ex:
        typ = int(v[0])
        if typ in (0, 4, 5, 6):
            war = complex(v[4], v[5])
            if typ == 4:
                m.ostrzez("EX 4: potraktowano jako źródło prądowe na segmencie (zapis NEC-5).")
            m.zrodla.append(Zrodlo([(*segm(v[1], v[2], nr), 1.0)], war if war else 1 + 0j, typ in (4, 6),
                                   f"EX {typ}, tag {int(v[1])}, seg. {int(v[2])}"))
        else:
            m.pomin(f"Wiersz {nr}: pobudzenie EX {typ} (fala płaska) pominięte.")
    for nr, v, n_ in ld:
        typ = int(v[0])
        if typ == -1:
            m.obciazenia.clear()
            for d in W:
                d.rho = 0.0
            continue
        tag, s1, s2 = int(v[1]), int(v[2]), int(v[3])
        if s1 == 0 and s2 == 0:
            cele = [(i, s) for i, d in enumerate(W) if tag in (0, d.tag) for s in range(1, d.seg + 1)]
        else:
            cele = [segm(tag, s, nr) for s in range(max(1, s1), max(s1, s2) + 1)]
        if typ == 5:
            for i in {i for i, _ in cele}:
                if sum(1 for j, _ in cele if j == i) < W[i].seg:
                    m.ostrzez(f"Wiersz {nr}: oporność materiału (LD 5) podano dla części drutu {i + 1}, a program przyjął ją dla całego. Straty mogą być zawyżone.")
                W[i].rho = 1 / v[4] if v[4] > 0 else 0.0
            continue
        if typ not in (0, 1, 2, 3, 4):
            m.pomin(f"Wiersz {nr}: obciążenie LD {typ} "
                      + {6: "(pułapka LC w 4nec2)", 7: "(izolacja drutu w 4nec2)"}.get(typ, "") + " pominięte.")
            continue
        for i, s in cele:
            r, l_, c = v[4:7]
            if typ in (2, 3):
                h = W[i].dl / W[i].seg
                if typ == 2:
                    r, l_, c = r * h, l_ * h, (c / h if c else 0)
                else:
                    r, l_, c = r * h, l_ * h, (c / h if c else 0)
            z = (lambda f, zz=complex(r, l_): zz) if typ == 4 else (z_szereg if typ in (0, 2) else z_rownolegle)(r, l_, c)
            rlc = dict(typ="Z", R=r, X=l_) if typ == 4 else dict(typ="SP"[typ], R=r, L=l_, C=c) if typ < 2 else None
            m.obciazenia.append(Obciazenie(i, s, z, f"LD {typ}, tag {W[i].tag}, seg. {s}", rlc))
    srodek = lambda ps: tuple(W[ps[0]].p1[j] + (W[ps[0]].p2[j] - W[ps[0]].p1[j]) * (ps[1] - .5) / W[ps[0]].seg for j in range(3))
    for nr, v in tl:
        a, b = segm(v[0], v[1], nr), segm(v[2], v[3], nr)
        dl = v[5] or math.dist(srodek(a), srodek(b))
        m.sieci.append(Siec(a, b, y_linia(abs(v[4]), dl, 1.0, v[4] < 0, complex(v[6], v[7]), complex(v[8], v[9])),
                            f"Linia {abs(v[4]):g} Ω, {dl:.3f} m"))
    for nr, v in nt:
        a, b = segm(v[0], v[1], nr), segm(v[2], v[3], nr)
        y = ((complex(v[4], v[5]), complex(v[6], v[7])), (complex(v[6], v[7]), complex(v[8], v[9])))
        m.sieci.append(Siec(a, b, lambda f, y=y: y, "Sieć NT"))
    if gn is None or gn[0] == -1:
        m.ziemia = "wolna"
        if gn is None and ge in (1, -1):
            m.ostrzez("Karta GE zapowiada ziemię, ale brakuje karty GN. Przyjęto wolną przestrzeń, tak jak silnik NEC2 w 4nec2.")
    else:
        m.ziemia = {1: "idealna", 2: "sommerfeld", 0: "sommerfeld", 3: "mininec"}.get(gn[0], "sommerfeld")
        if gn[0] == 0:
            m.info("Grunt GN 0 (przybliżenie współczynników odbicia) policzono dokładniejszą metodą Sommerfelda.")
        if gn[0] != 1 and gn[1] > 0:
            m.eps, m.sigma = gn[1], gn[2]
        if gn[3] > 0:
            m.pomin("Uproszczona siatka radiali z karty GN została pominięta.")
    if not m.zrodla:
        m.ostrzez("W pliku nie ma źródła zasilania (EX).")
    return m


# ---------------------------------------------------------------------- .ez
def wczytaj_ez(plik, gestosc=90, f=None):
    with open(plik, "rb") as fh:
        b = fh.read()
    m = Model(plik=plik, format="EZNEC .ez")
    i16 = lambda o: struct.unpack_from("<h", b, o)[0]
    i32 = lambda o: struct.unpack_from("<i", b, o)[0]

    def fl(o):
        v = float("%.7g" % struct.unpack_from("<f", b, o)[0])
        if not math.isfinite(v):
            raise BladPliku("Plik EZNEC jest uszkodzony (nieprawidłowa liczba).")
        return v
    zn = lambda o: chr(b[o]) if b[o] else " "
    try:
        if len(b) < 340 or i16(0x44 + 2) == 0 or abs(struct.unpack_from("<f", b, 0x05)[0]) > 1e6:
            raise BladPliku("To nie wygląda na plik EZNEC.")
        if b[0x40] != 5:
            raise BladPliku("Nieznana odmiana pliku EZNEC. Zapisz model w EZNEC jako .nec i otwórz ten plik.")
        nr, nmed, nw, ns, nl, ntl = i16(0), i16(2), i16(0x30), i16(0x32), i16(0x34), i16(0x78)
        if min(nr, nw, ns, nl, ntl) < 0 or max(nw, ns, nl, ntl) > nr or nw < 1 or 0xBA + 170 * nr > len(b):
            raise BladPliku("Plik EZNEC jest uszkodzony (niespójna liczba elementów).")
        m.f = fl(0x05)
        m.tytul = b[0x12:0x30].decode("cp1250", "replace").strip(" \0") or os.path.basename(plik)
        # bloki dodatkowe
        bl, p = {}, 0xBA + 170 * nr + 324
        while p + 4 <= len(b):
            t, dl = struct.unpack_from("<HH", b, p)
            if dl < 4 or p + dl > len(b):
                break
            bl[t] = p + 7           # za naglowkiem (4 bajty) i "00 00 wersja"
            p += dl
        nvirt = i32(bl[18]) if 18 in bl else 0
        wirt = nvirt > 0
        nu = nw - 1 if wirt else nw
        R = lambda k: 0xBA + 170 * k
        strata = 13 in bl and i32(bl[13])
        for k in range(nw):
            o = R(k)
            seg = i16(o + 0x1E)
            sr = fl(o + 0x18)
            if k < nu:
                if seg < 1 or sr <= 0:
                    raise BladPliku(f"Drut {k + 1}: błędna liczba segmentów lub średnica.")
                d = Drut(tuple(fl(o + 4 * j) for j in range(3)), tuple(fl(o + 12 + 4 * j) for j in range(3)), sr / 2, seg, k + 1)
                d.rho = fl(bl[13] + 4 + 8 * (k if strata > 1 else 0)) if strata else fl(0x62)
                if strata and fl(bl[13] + 8 + 8 * (k if strata > 1 else 0)) not in (0.0, 1.0):
                    m.ostrzez("Materiał magnetyczny drutu potraktowano jak niemagnetyczny.")
                m.druty.append(d)
        nsw = i16(R(nw - 1) + 0x1E) if wirt else 0
        if 12 in bl:
            for k in range(min(nu, i32(bl[12]))):
                if fl(bl[12] + 4 + 12 * k + 4) > 0:
                    m.pomin("Izolacja drutów została pominięta (NEC2 jej nie zna). Rezonans może wyjść nieco wyżej.")
                    break

        def nseg(pct, n):
            return min(n, max(1, round(pct / 100.0 * n + 0.5)))

        def port(w, pct):
            if wirt and w == nw:
                return ("V", i32(bl[18] + 8 + 4 * (nseg(pct, nsw) - 1)))
            if not 1 <= w <= nu:
                raise BladPliku(f"Element odwołuje się do nieistniejącego drutu {w}.")
            return (w - 1, nseg(pct, m.druty[w - 1].seg))

        for k in range(ns):
            o = R(k) + 0x20
            w, pct, amp, faza, typ = i16(o), fl(o + 2), fl(o + 6), fl(o + 10), zn(o + 14)
            if typ not in "VIWJ":
                raise BladPliku(f"Nieznany typ źródła: {typ}")
            pr = port(w, pct)
            cz = [(*pr, 1.0)]
            if typ in "WJ" and pr[0] != "V":
                d = m.druty[pr[0]]
                if pct <= 0 or pct >= 100:
                    cz = czlony_na_koncu(m.druty, pr[0], pct >= 100)
                else:
                    kn = min(max(1, round(pct / 100 * d.seg)), d.seg - 1)
                    if d.seg > 1:
                        cz = [(pr[0], kn, 1.0), (pr[0], kn + 1, 1.0)]
            m.zrodla.append(Zrodlo(cz, cmath.rect(amp or 1.0, math.radians(faza)), typ in "IJ",
                                   f"drut {w}, {pct:g} %" if pr[0] != "V" else f"węzeł V{pr[1]}"))
        lt = zn(0x75)
        if nl and lt == " ":
            lt = "L" if zn(0x50) == "S" else "Z"
        for k in range(nl):
            o = R(k)
            pr = port(i16(o + 0x2F), fl(o + 0x31))
            if lt == "Z":
                z = lambda f, zz=complex(fl(o + 0x35), fl(o + 0x39)): zz
                op = f"{fl(o + 0x35):g} {fl(o + 0x39):+g}j Ω"
                rlc = dict(typ="Z", R=fl(o + 0x35), X=fl(o + 0x39))
            elif lt == "R":
                rr, L, Cc, fr = (struct.unpack_from("<4f", b, o + 0x87))
                kind = zn(o + 0x86)
                z = _z_rlc(kind, rr, L, Cc, fr)
                op = f"R={rr:g} Ω, L={L * 1e6:.4g} µH, C={Cc * 1e12:.4g} pF"
                rlc = dict(typ=kind, R=rr, L=L, C=Cc, fr=fr)
            elif lt == "L":
                li, mi = struct.unpack_from("<6f", b, o + 0x3D), struct.unpack_from("<6f", b, o + 0x55)

                def z(f, li=li, mi=mi):
                    s = 2e6j * math.pi * f
                    return sum(c * s ** i for i, c in enumerate(li)) / sum(c * s ** i for i, c in enumerate(mi))
                op, rlc = "transmitancja Laplace'a", None
            else:
                raise BladPliku(f"Nieznany typ obciążenia: {lt}")
            if zn(o + 0x85) == "P" or pr[0] == "V":
                m.sieci.append(Siec(pr, None, lambda f, z=z: ((1 / (z(f) or 1e-9), 0), (0, 0)), "Obciążenie równoległe " + op))
                if pr[0] == "V" and zn(o + 0x85) != "P":
                    m.ostrzez("Obciążenie szeregowe w węźle wirtualnym potraktowano jako równoległe.")
            else:
                m.obciazenia.append(Obciazenie(*pr, z, f"drut {pr[0] + 1}: " + op, rlc))
        pkt = lambda q: tuple(m.druty[q[0]].p1[j] + (m.druty[q[0]].p2[j] - m.druty[q[0]].p1[j]) * (q[1] - .5) / m.druty[q[0]].seg for j in range(3))
        nstr = i32(bl[14]) if 14 in bl else 0
        for k in range(ntl):
            o = R(k) + 0x6D
            w2 = i16(o + 6)
            z0, dl, vf = fl(o + 12), fl(o + 16), fl(o + 20) or 1.0
            tlum, ft = (fl(bl[14] + 4 + 4 * k), fl(bl[14] + 4 + 4 * nstr + 4 * k)) if k < nstr else (0.0, 0.0)
            a = port(i16(o), fl(o + 2))
            if w2 in (-1, -2):
                m.sieci.append(Siec(a, None, y_odcinek(abs(z0), dl, vf, w2 == -1, tlum, ft),
                                    f"Odcinek {'zwarty' if w2 == -1 else 'otwarty'} {abs(z0):g} Ω, {dl:g} m, VF {vf:g}"))
                continue
            c = port(w2, fl(o + 8))
            if dl == 0:
                if "V" in (a[0], c[0]):
                    raise BladPliku("Linia bez długości podłączona do węzła wirtualnego.")
                dl = math.dist(pkt(a), pkt(c))
            m.sieci.append(Siec(a, c, y_linia(abs(z0), dl, vf, z0 < 0, tlum=tlum, f_tlum=ft),
                                f"Linia {abs(z0):g} Ω, {dl:.3f} {'m' if dl > 0 else '(stopnie)'}, VF {vf:g}"))

        def porty(o, n, k):
            mm = n + 1
            return [port(i32(o + 4 + 4 * i), fl(o + 4 + 8 * mm + 4 * i)) for i in (2 * k, 2 * k + 1)]

        if 15 in bl:                # transformatory
            o, n = bl[15], i32(bl[15])
            for k in range(1, n + 1):
                z1, z2 = (fl(o + 4 + 16 * (n + 1) + 4 * i) for i in (2 * k, 2 * k + 1))
                q = math.sqrt(z1 / abs(z2)) * (-1 if z2 < 0 else 1)
                g = 500.0 / z1
                m.sieci.append(Siec(*porty(o, n, k), lambda f, g=g, q=q: ((g, -g * q), (-g * q, g * q * q)),
                                    f"Transformator {z1:g}:{abs(z2):g} Ω"))
        if 16 in bl:                # sieci Y
            o, n = bl[16], i32(bl[16])
            for k in range(1, n + 1):
                v = [fl(o + 4 + 16 * (n + 1) + 28 * k + 4 * i) for i in range(7)]
                y12 = complex(v[2], v[3]) * (-1 if v[6] == -1 else 1)
                y = ((complex(v[0], v[1]), y12), (y12, complex(v[4], v[5])))
                m.sieci.append(Siec(*porty(o, n, k), lambda f, y=y: y, "Sieć Y"))
        if 17 in bl:      # sieci L: galaz szeregowa miedzy portami, poprzeczna na porcie 2
            o, n = bl[17], i32(bl[17])
            mm = n + 1
            rlc = zn(0x59) == "R" and i32(o + 4 + 32 * mm)
            for k in range(1, n + 1):
                gal = []
                for j in (0, 1):
                    if rlc:
                        v = struct.unpack_from("<8f", b, o + 8 + 32 * mm + 32 * k)
                        t = zn(o + 8 + 64 * mm + 2 * k + j)
                        gal.append(_z_rlc(t, v[j], v[2 + j], v[4 + j], v[6 + j]))
                    else:
                        zz = complex(fl(o + 4 + 16 * mm + 16 * k + 8 * j), fl(o + 8 + 16 * mm + 16 * k + 8 * j))
                        gal.append(lambda f, zz=zz: zz)

                def yl(f, g=gal):
                    za, zb = (x(f) for x in g)
                    ya, yb = 1 / (za if abs(za) > 1e-3 else 1e-3), 1 / (zb if abs(zb) > 1e-3 else 1e-3)
                    return ((ya, -ya), (-ya, ya + yb))
                m.sieci.append(Siec(*porty(o, n, k), yl, "Sieć L"))
        zg = zn(0x36)
        if zg == "F":
            m.ziemia = "wolna"
        elif zg == "P":
            m.ziemia = "idealna"
        elif zg == "R":
            m.ziemia = "mininec" if zn(0x7B) == "M" else "sommerfeld"
            m.sigma, m.eps = fl(0xAA), fl(0xAE)
            if nmed > 1:
                m.pomin("Drugi ośrodek gruntu został pominięty.")
            if i16(0x37) > 0:
                m.pomin("Uproszczona siatka radiali NEC została pominięta.")
        else:
            raise BladPliku("Nieznany typ ziemi w pliku EZNEC.")
    except (struct.error, IndexError):
        raise BladPliku("Plik EZNEC jest niepełny lub uszkodzony.") from None
    if wirt:
        m.info(f"Model używa węzłów wirtualnych EZNEC ({nvirt}).")
    if not m.zrodla:
        m.ostrzez("W pliku nie ma źródła zasilania.")
    m.info("Czytnik .ez opiera się na nieoficjalnym opisie formatu. Ważne modele porównaj z wynikiem EZNEC.")
    return m


def _z_rlc(kind, r, l, c, fr):
    baza = {"S": z_szereg, "P": z_rownolegle, "T": z_pulapka}.get(kind)
    if baza is None:
        raise BladPliku(f"Nieznane połączenie RLC: {kind}")

    def z(f):
        rr = r if not fr else (r * fr / f if kind == "P" else r * math.sqrt(f / fr))
        return baza(rr, l, c)(f)
    return z


# --------------------------------------------------------------------------
def zagesc(m, k=3):
    """Kopia modelu z k razy gestszym podzialem (k nieparzyste). Druty, ktorych segmenty stalyby sie
    krotsze niz 2 promienie, dostaja mniejsza krotnosc (najwieksza nieparzysta) albo zostaja bez zmian. Zwraca (model, liczba segmentow, ile pominieto)."""
    import copy
    w = copy.copy(m)
    kr = [next(q for q in range(k, 0, -2) if q == 1 or d.dl / d.seg / q >= 2 * d.r) for d in m.druty]
    w.druty = [Drut(d.p1, d.p2, d.r, d.seg * q, d.tag, d.rho) for d, q in zip(m.druty, kr)]

    def srodek(i, s):
        return kr[i] * (s - 1) + (kr[i] + 1) // 2

    def konce(d, s):
        return [tuple(d.p1[j] + (d.p2[j] - d.p1[j]) * t / d.seg for j in range(3)) for t in (s - 1, s)]

    def port(p):
        return p if p is None or p[0] == "V" else (p[0], srodek(*p))
    w.zrodla = []
    for z in m.zrodla:
        cz = z.czlony
        if len(cz) == 2 and cz[0][0] != "V":    # zrodlo na polaczeniu: segmenty stykajace sie z polaczeniem
            (a, sa, za), (b, sb, zb) = cz
            _, ea, eb = min((math.dist(p, q), i, j) for i, p in enumerate(konce(m.druty[a], sa)) for j, q in enumerate(konce(m.druty[b], sb)))
            nowe = [(i, kr[i] * (s - 1) + 1 if e == 0 else kr[i] * s, zn) for i, s, zn, e in ((a, sa, za, ea), (b, sb, zb, eb))]
        else:
            nowe = [(*port((i, s)), zn) for i, s, zn in cz]
        w.zrodla.append(Zrodlo(nowe, z.wartosc, z.prad, z.opis))
    w.obciazenia = [Obciazenie(q.drut, srodek(q.drut, q.seg), q.z, q.opis, q.rlc) for q in m.obciazenia]
    w.sieci = [Siec(port(q.a), port(q.b), q.y, q.opis) for q in m.sieci]
    return w, sum(d.seg for d in w.druty), sum(1 for q in kr if q < k)


PROG_SKOKU = 1.02       # od takiego stosunku promieni polaczenie uznaje sie za skok srednicy (umowny)


def _walec_zastepczy(cz, h):
    """Jednolity pret (promien, dlugosc) zamiast polowy elementu z rur o roznych promieniach.

    cz = [(od, do, promien)] liczone od srodka (albo od ziemi), h = dlugosc polowy.
    Metoda Leesona: impedancja charakterystyczna odcinka K = 120 (ln(2h/a) - 1 - ln(2)/2) wedlug Siegela i Labusa
    dla cwiercfali; promien ze sredniej ln(a), dlugosc z przesuniecia rezonansu: dh = calka (K - K0) cos(2kz) dz / K0.
    """
    k = math.pi / 2 / h
    l0 = sum((b - a) * math.log(r) for a, b, r in cz) / h
    k0 = math.log(2 * h) - l0 - 1 - 0.5 * math.log(2)
    dh = -sum((math.log(r) - l0) * (math.sin(2 * k * b) - math.sin(2 * k * a)) / (2 * k) for a, b, r in cz) / k0
    return math.exp(l0), h + dh


def skoki(m, f=None, ziemia=None, h=0.0):
    """Korekcja skokow srednicy, ktorych NEC2 nie liczy poprawnie. Zwraca (model, [co skorygowano], [ostrzezenia]).

    Model wejsciowy pozostaje bez zmian. Koryguje tylko proste elementy bliskie rezonansu (do 15 %): symetryczne
    polfalowe z wolnymi koncami oraz cwiercfalowe stojace na ziemi, z zasilaniem i obciazeniem tylko w srodku (przy ziemi).
    """
    from collections import defaultdict
    f, ziemia = f or m.f, ziemia or m.ziemia
    D, wez = m.druty, defaultdict(list)
    kl = lambda p: tuple(round(x, 4) + 0.0 for x in p)
    for i, d in enumerate(D):
        for p in (d.p1, d.p2):
            wez[kl(p)].append(i)
    iloraz = lambda v: max(D[i].r for i in v) / max(min(D[i].r for i in v), 1e-12)
    grunt = lambda q: ziemia != "wolna" and abs(q[2] + h) < 1e-3
    miejsca = [q for q, v in wez.items() if len(v) == 2 and v[0] != v[1] and iloraz(v) >= PROG_SKOKU]
    if not miejsca and not any(len(v) > 2 and iloraz(v) >= 2 for v in wez.values()):
        return m, [], []
    porty = [(w, g) for s in m.zrodla for w, g, _ in s.czlony] + [(o.drut, o.seg) for o in m.obciazenia] \
        + [p for s in m.sieci for p in (s.a, s.b) if p is not None]
    porty = [p for p in porty if p[0] != "V"]

    def lancuch(q0):
        """Druty od wezla q0 w obie strony: (lista drutow, [konce], powod) - powod, gdy nie da sie skorygowac."""
        druty, konce = [], []
        for i in wez[q0]:
            q = q0
            while True:
                if i in druty:
                    return druty, konce, "druty tworzą pętlę"
                druty.append(i)
                a, b = kl(D[i].p1), kl(D[i].p2)
                dalej = b if a == q else a
                s = wez[dalej]
                if len(s) != 2 or grunt(dalej):
                    konce.append(dalej)
                    if len(s) > 2:
                        return druty, konce, "element łączy się z kilkoma drutami naraz"
                    break
                i, q = (s[1] if s[0] == i else s[0]), dalej
        p, k = konce
        L = math.dist(p, k)
        if any(abs(math.dist(p, x) + math.dist(x, k) - L) > 1e-4 * L for i in druty for x in (D[i].p1, D[i].p2)):
            return druty, konce, "element jest zagięty"
        return druty, konce, ""

    nowe, opisy, zle, zrobione = {}, [], defaultdict(list), set()
    for q0 in miejsca:
        if q0 in zrobione:
            continue
        dr, konce, powod = lancuch(q0)
        zrobione.update(kl(p) for i in dr for p in (D[i].p1, D[i].p2) if len(wez[kl(p)]) == 2)
        zrobione.add(q0)
        if not powod:
            p, k = konce
            na_ziemi = [grunt(p), grunt(k)]
            if all(na_ziemi):
                powod = "oba końce dotykają ziemi"
            else:
                if na_ziemi[1]:
                    p, k = k, p
                L, stoi = math.dist(p, k), any(na_ziemi)
                polowa = L if stoi else L / 2
                sr = p if stoi else tuple((x + y) / 2 for x, y in zip(p, k))
                os_ = tuple((y - x) / L for x, y in zip(p, k))
                wzd = lambda x: sum((x[n] - sr[n]) * os_[n] for n in range(3))
                odc = [(*sorted((wzd(D[i].p1), wzd(D[i].p2))), D[i].r) for i in dr]
                strona = lambda zn: sorted((max(0.0, a), b, r) for a, b, r in (odc if zn > 0 else [(-b, -a, r) for a, b, r in odc]) if b > 1e-4)

                def promien(cz, x):
                    return next((r for a, b, r in cz if a - 1e-9 <= x <= b + 1e-9), 0.0)
                A, B = strona(1), strona(1 if stoi else -1)
                gran = sorted({0.0, *(x for a, b, _ in A + B for x in (a, b))})
                srodki = [(a + b) / 2 for a, b in zip(gran, gran[1:]) if b - a > 1e-3 * polowa]
                w = 4 * polowa * f / C_MHZ
                if any(abs(promien(A, x) - promien(B, x)) > 0.02 * promien(A, x) for x in srodki):
                    powod = "połowy elementu są różne"
                elif not 0.85 <= w <= 1.15:
                    powod = "długość odbiega od rezonansu o ponad 15 %"
                else:
                    for i, g in porty:
                        if i in dr:
                            d = D[i]
                            x = wzd(tuple(u + (v - u) * (g - 0.5) / d.seg for u, v in zip(d.p1, d.p2)))
                            if abs(x) > 0.75 * d.dl / d.seg:
                                powod = "źródło, obciążenie lub linia nie leży " + ("przy ziemi" if stoi else "w środku elementu")
        if powod:
            zle[powod].append(q0)
            continue
        a, h2 = _walec_zastepczy(A, polowa)
        s = h2 / polowa
        for i in dr:
            d = D[i]
            prz = lambda x: tuple(c + (y - c) * s for c, y in zip(sr, x))
            nowe[i] = replace(d, p1=prz(d.p1), p2=prz(d.p2), r=a)
        rr = [D[i].r * 2000 for i in dr]
        opisy.append(f"druty {', '.join(str(i + 1) for i in sorted(dr))}: średnice {max(rr):.4g}–{min(rr):.4g} mm liczone jako {2000 * a:.4g} mm, długość × {s:.4f}"
                     + (" (duży skok, korekcja przybliżona)" if max(rr) > 3 * min(rr) else ""))
    ost = []
    for powod, v in zle.items():
        i, j = wez[v[0]][:2]
        ost.append(f"Nieskorygowany skok średnicy ({len(v)} {'element' if len(v) == 1 else 'elementy/ów'}, np. druty nr {i + 1} i {j + 1}: {D[i].r * 2000:.4g} i {D[j].r * 2000:.4g} mm), bo {powod}. "
                   "NEC2 liczy takie połączenia niedokładnie: impedancja, SWR i przód/tył mogą być błędne, nawet gdy test zbieżności wypada dobrze. Porównaj z MMANA albo z wariantem o jednakowej średnicy.")
    n = sum(1 for v in wez.values() if len(v) > 2 and iloraz(v) >= 2)
    if n:
        opisy.append(f"Uwaga: w {n} węzłach łączących co najmniej 3 druty średnice różnią się 2 razy lub więcej. NEC2 liczy je mniej dokładnie, a korekcja ich nie obejmuje.")
    if not nowe:
        return m, opisy, ost
    return replace(m, druty=[nowe.get(i, d) for i, d in enumerate(D)]), opisy, ost


def _zmien_wymiary(m, zmiany):
    """.nec i .ez: zapamietuje wymiary z pliku i wprowadza zmiany. Liczba segmentow drutu zostaje, jak po zmianie samego pliku."""
    import wymiary
    prt = [(i, (s - 0.5) / m.druty[i].seg) for z in m.zrodla for i, s, _ in z.czlony if i != "V"]
    prt += [(p[0], (p[1] - 0.5) / m.druty[p[0]].seg) for q in m.sieci for p in (q.a, q.b) if p is not None and p[0] != "V"]
    m.pierwotne = dict(druty=[(tuple(d.p1), tuple(d.p2), d.r) for d in m.druty], porty=prt, uziem=m.ziemia != "wolna")
    if zmiany:
        for d, (a, b, r) in zip(m.druty, wymiary.zastosuj(m.pierwotne["druty"], prt, m.pierwotne["uziem"], zmiany)):
            d.p1, d.p2, d.r = a, b, r
        if m.sieci and ("skala" in zmiany or any("dl" in v for v in (zmiany.get("druty") or {}).values())):
            m.info("Zmieniono wymiary drutów, ale długości linii i sieci w modelu pozostały takie jak w pliku.")


def wczytaj(plik, gestosc=90, f=None, zmiany=None):
    """Czyta model. Kazdy blad tresci pliku zglasza jako BladPliku, a zly wymiar podany w programie jako ValueError."""
    try:
        m = _wczytaj(plik, gestosc, f, zmiany)
    except (BladPliku, OSError):
        raise
    except Exception as e:
        if zmiany and isinstance(e, ValueError):
            raise
        raise BladPliku(f"Plik jest uszkodzony albo ma nietypowy zapis, którego program nie rozumie ({type(e).__name__}: {str(e)[:80]}).") from e
    if not m.druty:
        raise BladPliku("W pliku nie ma żadnego drutu.")
    if not 1e-4 <= m.f <= 1e6:
        raise BladPliku(f"Częstotliwość w pliku ({m.f:g} MHz) jest poza zakresem programu.")
    if min(d.r for d in m.druty) < 1e-9:
        raise BladPliku("Drut ma promień bliski zera. Sprawdź promienie w pliku.")
    if not all(math.isfinite(x) for d in m.druty for x in (*d.p1, *d.p2, d.r)):
        raise BladPliku("Współrzędna lub promień drutu nie jest prawidłową liczbą.")
    _granica(sum(d.seg for d in m.druty))
    return m


def _wczytaj(plik, gestosc, f, zmiany):
    roz = os.path.splitext(plik)[1].lower()
    fn = {".maa": wczytaj_maa, ".mma": wczytaj_maa, ".nec": wczytaj_nec, ".inp": wczytaj_nec, ".ez": wczytaj_ez}.get(roz)
    if fn is None:
        raise BladPliku(f"Nieobsługiwane rozszerzenie: {roz or '(brak)'}. Obsługiwane: .maa, .nec, .ez")
    if os.path.getsize(plik) == 0:
        raise BladPliku("Plik jest pusty.")
    k = 1
    if isinstance(gestosc, str) and gestosc.startswith("x"):        # "x3" = podzial z pliku zageszczony 3 razy (.nec, .ez)
        k, gestosc = int(gestosc[1:]), 90
    g = 90 if gestosc == "auto" else gestosc
    if fn is wczytaj_maa:
        m = fn(plik, g, f, zmiany)
    else:
        m = fn(plik, g, f)
        _zmien_wymiary(m, zmiany)
    import wymiary
    m.pierwotne["obc"] = [(q.opis, q.rlc) for q in m.obciazenia]
    if zmiany:
        wymiary.zmien_obciazenia(m, zmiany)
        m.zmiany = wymiary.opis_zmian(m.pierwotne, zmiany)
    dr = [(a, b, (zmiany or {}).get("druty", {}).get(i, {}).get("r", r)) for i, (a, b, r) in enumerate(m.pierwotne["druty"])]
    rad = wymiary.nierowne_radiale(dict(m.pierwotne, druty=dr))
    if rad:
        m.ostrzez(rad)
    m.wys = wysokosci(m) if m.druty else None           # z podzialu zapisanego w pliku, przed zageszczeniem
    if k > 1:
        czas = m
        m, ile, pom = zagesc(m, k)
        m.uwagi = list(czas.uwagi) + [f"Automatyczny dobór podziału: segmenty z pliku zagęszczono {k} razy, razem {ile}" + (f" ({pom} grubych drutów mniej albo wcale)." if pom else ".")]
        m.ostrzezenia, m.niepelny, m.wys = list(czas.ostrzezenia), list(czas.niepelny), czas.wys
    lam = C_MHZ / (f or m.f)
    grube = [i for i, d in enumerate(m.druty, 1) if d.dl / d.seg < 1.0 * d.r]
    dlugie = [i for i, d in enumerate(m.druty, 1) if d.dl / d.seg > 0.105 * lam]
    if grube:
        m.ostrzez(f"Segmenty krótsze od promienia drutu ({len(grube)} drutów, np. nr {grube[0]}): NEC2 może dać błędny wynik.")
    if dlugie:
        m.ostrzez(f"Segmenty dłuższe niż 1/10 fali ({len(dlugie)} drutów, np. nr {dlugie[0]}) przy {f or m.f:g} MHz: wynik jest zgrubny.")
    if sum(d.seg for d in m.druty) > 4000:
        m.ostrzez("Bardzo duży model: obliczenia mogą trwać wiele minut.")
    return m


def podzial(m, f):
    """Kontrola segmentow: najkrotszy segment w promieniach drutu, najdluzszy i najkrotszy w dlugosciach fali oraz polozenie zrodel.

    zrodla = opisy zrodel na segmencie, ktory styka sie z co najmniej 3 innymi drutami albo z drutem o innym promieniu.
    W takich miejscach impedancja NEC2 najbardziej zalezy od podzialu (anteny 02 i 07, sprawdzone 29.12.2026)."""
    lam = C_MHZ / f
    da = [(d.dl / d.seg / d.r, i) for i, d in enumerate(m.druty, 1)]
    dl = [(d.dl / d.seg / lam, i) for i, d in enumerate(m.druty, 1)]
    ile = sum(d.seg for d in m.druty if d.dl / d.seg < 8 * d.r)
    zr = []
    for nr, z in enumerate(m.zrodla, 1):
        for w, s, _ in z.czlony:
            if w == "V":
                continue
            d, kon = m.druty[w], []
            if s == 1:
                kon.append(False)
            if s == d.seg:
                kon.append(True)
            for k in kon:
                P = [m.druty[j] for j, _ in _polaczone(m.druty, w, k)]
                r = max([max(p.r / d.r, d.r / p.r) for p in P], default=1.0)
                if len(P) >= 3:
                    zr.append(f"źródło {nr} leży przy węźle, w którym drut {w + 1} łączy się z {len(P)} innymi")
                elif r >= PROG_SKOKU:
                    zr.append(f"źródło {nr} leży przy skoku średnicy (drut {w + 1})")
    return dict(da=min(da), dl_min=min(dl), dl_max=max(dl), krotkie=ile, seg=sum(d.seg for d in m.druty), ek=bool(m.ek), zrodla=list(dict.fromkeys(zr)))


def zapisz_maa(zrodlo, plik, zmiany):
    """Kopia pliku MMANA ze zmienionymi wymiarami. Wszystko inne, takze ustawienia i ziemia, zostaje jak w zrodle."""
    m = wczytaj(zrodlo, 90, None, zmiany)
    import wymiary
    with open(zrodlo, "rb") as fh:
        b = fh.read()
    for kod in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            W = b.decode(kod).splitlines()
            break
        except UnicodeDecodeError:
            pass

    def podmien(nr, nowe):
        """nowe = {numer pola: wartosc}; odstepy i pozostale pola zostaja bez zmian."""
        k = [-1]

        def f(g):
            k[0] += 1
            return f"{nowe[k[0]]:.9g}" if k[0] in nowe else g.group(0)
        W[nr] = re.sub(r"[^,\t ]+", f, W[nr])
    pw = m.pierwotne
    for i, (s, n) in enumerate(zip(pw["druty"], wymiary.zastosuj(pw["druty"], pw["porty"], pw["uziem"], zmiany or {}))):
        x, y = (*s[0], *s[1], s[2]), (*n[0], *n[1], n[2])
        zm = {k: v for k, (u, v) in enumerate(zip(x, y)) if abs(u - v) > 1e-12}
        if zm:
            podmien(pw["wiersze"][0] + i, zm)
    for k in (zmiany or {}).get("obc") or {}:
        e = m.obciazenia[int(k)].rlc
        podmien(e["wiersz"], {2 + i: e[p] / wymiary.JEDN[p][1] for i, p in enumerate(wymiary.POLA[e["typ"]])})
    if W:
        W[0] += " (wymiary zmienione w AntenyNEC)"
    with open(plik, "w", encoding="utf-8" if kod == "utf-8-sig" and not b.startswith(b"\xef\xbb\xbf") else kod, newline="\r\n", errors="replace") as fh:
        fh.write("\n".join(W) + "\n")


def zapisz_nec(m, plik, ziemia=None, eps=None, sigma=None, h=0.0):
    """Zapis modelu jako zwykly plik NEC2 (bez linii i sieci). Zwraca liste uwag: co w pliku jest inne niz w programie."""
    uw = []
    zi, eps, sigma = ziemia or m.ziemia, eps or m.eps, sigma if sigma is not None else m.sigma
    o = ["CM " + (m.tytul or os.path.basename(m.plik))[:70], "CM Zapisane przez AntenyNEC"]
    if zi == "mininec":
        uw.append("Ziemię „jak MMANA” zapisano jako Sommerfelda (GN 2), bo NEC2 nie ma takiego trybu. Wynik może się nieco różnić.")
        o.append("CM UWAGA: ziemie 'jak MMANA' zapisano jako Sommerfelda (GN 2)")
    if m.obciazenia:
        uw.append(f"Cewki i kondensatory zapisano jako stałą impedancję dla {m.f:g} MHz. Przemiatanie SWR z tego pliku będzie niedokładne.")
        o.append(f"CM UWAGA: obciazenia LD 4 wazne tylko dla {m.f:g} MHz")
    if m.sieci:
        uw.append("Linie i sieci NIE zostały zapisane.")
        o.append("CM UWAGA: pominieto linie i sieci")
    for t in m.niepelny:
        uw.append("Plik jest niekompletny tak samo jak model w programie: " + t)
    if m.niepelny:
        o.append("CM UWAGA: MODEL NIEKOMPLETNY, pominieto czesc pliku zrodlowego")
    if skoki(m, m.f, zi, h)[0] is not m:
        uw.append("Zapisano prawdziwe średnice rur, bez korekcji skoków średnicy. Zwykły NEC2 poda z tego pliku inny wynik niż program.")
        o.append("CM UWAGA: prawdziwe srednice, bez korekcji skokow srednicy")
    if any(s.prad for s in m.zrodla):
        uw.append("Źródło prądowe zapisano jako EX 6. Rozumie je 4nec2, ale nie sam silnik NEC2.")
    o.append("CE")
    for i, d in enumerate(m.druty, 1):
        o.append(f"GW {i} {d.seg} " + " ".join(f"{x:.6g}" for x in (*d.p1[:2], d.p1[2] + h, *d.p2[:2], d.p2[2] + h, d.r)))
    o.append("GE 0" if zi == "wolna" else "GE 1")
    for i, d in enumerate(m.druty, 1):
        if d.rho:
            o.append(f"LD 5 {i} 0 0 {1 / d.rho:.5g}")
    for q in m.obciazenia:
        z = q.z(m.f)
        o.append(f"LD 4 {q.drut + 1} {q.seg} {q.seg} {z.real:.6g} {z.imag:.6g}")
    o.append({"wolna": "GN -1", "idealna": "GN 1"}.get(zi, f"GN 2 0 0 0 {eps:g} {sigma:g}"))
    if m.ek:
        o.append("EK")
    for s in m.zrodla:
        for w, g, znak in s.czlony:
            if w == "V":
                raise BladPliku("Modelu z węzłami wirtualnymi nie można zapisać jako prosty plik .nec.")
            v = s.wartosc * znak / (1 if s.prad else len(s.czlony))
            o.append(f"EX {6 if s.prad else 0} {w + 1} {g} 0 {v.real:.6g} {v.imag:.6g}")
    o += [f"FR 0 1 0 0 {m.f:g} 0", "RP 0 181 73 1000 0 0 1 5", "EN"]
    with open(plik, "w", encoding="cp1250", errors="replace", newline="\r\n") as fh:
        fh.write("\n".join(o) + "\n")
    return uw
