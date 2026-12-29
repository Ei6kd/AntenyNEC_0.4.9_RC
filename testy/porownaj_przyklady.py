# -*- coding: utf-8 -*-
"""Srodowisko testowe: dokladnosc wynikow i wykresow dla anten z folderu przyklady.

Wzorzec: silnik nec2dxs z 4nec2 (niezalezny.py) i zapisane wyniki MMANA-GAL (.mab).
Sprawdza prawdziwe okno programu: tabele, dane krzywych, piksele wykresu i wykres SWR.
Wynik: wyniki/RAPORT.html, wyniki/roznice.csv i wykresy PNG. Progi sa umowne.
"""
import csv
import glob
import hashlib
import io
import html
import os
import pickle
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor

TU = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TU), TU]
import numpy as np

import czytniki
import niezalezny
import silnik

PRZ, WYN = os.path.join(os.path.dirname(TU), "przyklady"), os.path.join(TU, "wyniki")
EPS, SIG = 13.0, 0.005
ZIEMIE = ("wolna", "idealna", "mininec", "sommerfeld")
KIER = {"wolna": ((0, 0), (-3, 37), (25, 90))}          # (wzniesienie, azymut); 37 st. lezy miedzy punktami siatki programu
KIER.update({z: ((8, 0), (15, 37), (41, 90)) for z in ZIEMIE[1:]})
PROG = dict(krzywa=0.05, gleboko=0.3, Z=0.5, piksel=0.3, tabela=0.011, kat=0.15)
MMANA = {"01_pol_fali_27.2.maa": ("*DOBRY.mab", None), "02_piec_osmych_27.2.maa": ("*dwa TEST FB.mab", 1.093e-6)}
KAT_MMANA = os.environ.get("KATALOG_MMANA", r"C:\MMANA-GALBasic3")


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-12))


def wysokosc(m, z):
    return 0.0 if z == "wolna" else m.wysokosc


def z_pamieci(m, h, opis, fn):
    """Wzorzec z 4nec2 liczony jest raz. Klucz: komplet kart, warunki i kod wzorca, wiec zmiana czegokolwiek liczy go od nowa."""
    with open(niezalezny.__file__, "rb") as fh:
        kod = fh.read()
    k = hashlib.sha256(repr((niezalezny.karty(m, h), m.f, EPS, SIG, opis, kod)).encode()).hexdigest()[:24]
    p = os.path.join(WYN, "pamiec", k + ".pickle")
    if os.path.exists(p):
        with open(p, "rb") as fh:
            return pickle.load(fh)
    w = fn()
    with open(p + f".{os.getpid()}", "wb") as fh:
        pickle.dump(w, fh)
    os.replace(p + f".{os.getpid()}", p)
    return w


def zadanie(a):
    rodzaj, p, z = a
    m = czytniki.wczytaj(os.path.join(PRZ, p))
    if rodzaj in ("wzorzec", "swr"):       # wzorzec liczy ten sam model co program, po korekcji skokow srednicy
        m = czytniki.skoki(m, m.f if rodzaj == "wzorzec" else (26.96 + 27.41) / 2, z, wysokosc(m, z) if rodzaj == "wzorzec" else 0.0)[0]
    if rodzaj == "wzorzec":
        return z_pamieci(m, wysokosc(m, z), (rodzaj, z, KIER[z]), lambda: niezalezny.licz(m, z, EPS, SIG, wysokosc(m, z), KIER[z]))
    if rodzaj == "swr":
        return z_pamieci(m, 0.0, (rodzaj, z, 26.96, 27.41, 4), lambda: niezalezny.przemiataj(m, 26.96, 27.41, 4, z, EPS, SIG, 0.0))
    if rodzaj == "krzywa":          # krzywa programu do wykresu w raporcie
        r = silnik.oblicz(m, ziemia=z, eps=EPS, sigma=SIG, h=wysokosc(m, z))
        e = np.arange(-90 if z == "wolna" else 1, 90.1, 0.5)
        return e, silnik.zysk_w(r, e, KIER[z][0][1])
    if rodzaj == "zbieznosc":
        kod = b""
        for q in (silnik, czytniki):            # zmiana silnika lub czytnika programu uniewaznia zapamietany wynik
            with open(q.__file__, "rb") as fh:
                kod += fh.read()
        return z_pamieci(m, 0.0, (rodzaj, hashlib.sha256(kod).hexdigest()), lambda: silnik.zbieznosc(m, ziemia="wolna"))
    wz, L = MMANA[p]
    pl = glob.glob(os.path.join(KAT_MMANA, "ANT", "HF simple", "Vertical 1", wz))
    if not pl:
        return None
    with open(pl[0], "rb") as fh:
        b = fh.read()
    F = lambda o: struct.unpack_from("<f", b, o)[0]
    o = next(o for o in range(0x90, len(b) - 100) if 1 < F(o - 4) < 1000 and abs(F(o + 28) - 50) < 1e-3 and F(o + 0x44) == F(o + 12) != 0 and 0 <= F(o + 20) <= 90)
    if L:
        m.obciazenia[0].z = czytniki.z_szereg(0, L, 0)      # cewka z pliku MMANA
    r = silnik.oblicz(m, f=F(o - 4), ziemia="mininec", eps=EPS, sigma=SIG, h=F(o - 8))
    e = np.arange(91.0)
    return dict(f=F(o - 4), h=F(o - 8), Z=complex(F(o), F(o + 4)), g=F(o + 12), el=F(o + 20), krzywa=np.frombuffer(b, "<f4", 91, o + 0x50).copy(),
                Z2=r["Z"][0], Zk=r["Zk"], g2=r["max"], el2=r["elew"], krzywa2=silnik.zysk_w(r, e, 0.0))


def piksele(kanwa, ax, kolor, katy):
    """Odczytuje poziom krzywej z obrazu: srodek kolorowej linii wzdluz promienia [dB]."""
    import matplotlib.colors as mc
    B = np.asarray(kanwa.buffer_rgba())[:, :, :3].astype(float)
    kol = np.array(mc.to_rgb(kolor)) * 255
    chrom = kol.max() - kol.min()
    lo, hi = ax.get_ylim()
    out = []
    for k in katy:
        r = np.linspace(lo, hi, 4000)
        xy = ax.transData.transform(np.c_[np.full(r.size, np.radians(k)), r])
        x, y = xy[:, 0] - 0.5, B.shape[0] - xy[:, 1] - 0.5
        i, j = np.floor(y).astype(int), np.floor(x).astype(int)
        u, v = (y - i)[:, None], (x - j)[:, None]
        P = (1 - u) * ((1 - v) * B[i, j] + v * B[i, j + 1]) + u * ((1 - v) * B[i + 1, j] + v * B[i + 1, j + 1])
        w = np.clip((P.max(1) - P.min(1)) / chrom, 0, 1)      # siatka i napisy sa szare: waga 0
        w[w < 0.15] = 0
        gdzie = np.flatnonzero(w > 0)
        if len(gdzie):          # tylko zewnetrzna linia; przy srodku kola zbiegaja sie linie z innych katow
            w[r < r[gdzie[-1]] - 5 * (hi - lo) / 200] = 0
        out.append((r * w).sum() / w.sum() if w.sum() > 0 else np.nan)
    return np.array(out)


class Przerwano(Exception):
    pass


class Postep:
    """Male okno z postepem i przyciskiem Przerwij. Okno programu, na ktorym trwa pomiar, jest niewidoczne."""
    def __init__(self, o, ile):
        import tkinter as tk
        from tkinter import ttk
        self.o, self.stop, self.t0, self.n = o, False, time.time(), 0
        # niewidoczne i zablokowane: klikniecie, zmiana karty lub rozmiaru nie moze zepsuc pomiaru
        o.attributes("-alpha", 0.0)
        o.attributes("-disabled", True)
        self.w = w = tk.Toplevel(o)
        w.title("AntenyNEC – test dokładności")
        w.geometry("520x150+60+60")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.przerwij)
        self.t = ttk.Label(w, text="Przygotowanie…", padding=(16, 14, 16, 6), wraplength=480)
        self.t.pack(anchor="w")
        self.b = ttk.Progressbar(w, maximum=ile, length=488)
        self.b.pack(padx=16)
        d = ttk.Frame(w, padding=(16, 10))
        d.pack(fill="x")
        ttk.Label(d, text="Wykresy obejrzysz po zakończeniu testu.").pack(side="left")
        self.p = ttk.Button(d, text="Przerwij", command=self.przerwij)
        self.p.pack(side="right")
        o.update()

    def przerwij(self):
        self.stop = True
        self.p.config(state="disabled", text="Przerywam…")

    def opis(self, t, krok=1):
        self.n += krok
        self.b.config(value=self.n)
        self.t.config(text=t)
        print(f"{time.time() - self.t0:5.0f} s  {t}", flush=True)
        self.oddech()

    def oddech(self):
        self.o.update()
        if self.stop:
            raise Przerwano

    def czekaj(self, f):
        """Wynik z innego procesu bez zawieszania okna."""
        while not f.done():
            self.oddech()
            time.sleep(0.03)
        return f.result()


def main():
    import tkinter.messagebox as mb
    for n in ("showerror", "showwarning", "showinfo"):          # ukryte okno nie moze czekac na klikniecie
        setattr(mb, n, lambda tytul="", tresc="", **k: print(f"Program: {tytul}: {tresc}", flush=True))
    pula = None
    os.makedirs(os.path.join(WYN, "pamiec"), exist_ok=True)
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    try:
        pula = ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 5)))
        kod = test(pula)
    except Przerwano:
        print("\nTest przerwano. Poprzedni raport i przegląd zostały bez zmian.")
        kod = 2
    except (Exception, SystemExit) as e:            # kod 3: awaria, a nie wynik poza progiem
        if not isinstance(e, SystemExit):
            import traceback
            traceback.print_exc()
        print(f"\nTest nie doszedł do końca: {e}\nTe wyniki nie są kompletne. Uruchom test ponownie.")
        kod = 3
    finally:
        if pula:
            procesy = list((getattr(pula, "_processes", None) or {}).values())
            pula.shutdown(wait=False, cancel_futures=True)
            for q in procesy:
                q.terminate()
    sys.exit(kod)


def sprawdz_pliki():
    """Dzieli pliki na mozliwe do porownania i pominiete, z powodem."""
    dobre, zle = [], {}
    for p in sorted(f for f in os.listdir(PRZ) if f.lower().endswith((".maa", ".nec", ".inp", ".ez"))):
        try:
            m = czytniki.wczytaj(os.path.join(PRZ, p))
            niezalezny.karty(m, 0.0)
            dobre.append(p)
        except Exception as e:
            zle[p] = str(e) or repr(e)
    return dobre, zle


def test(pula):
    t0 = time.time()
    pliki, pominiete = sprawdz_pliki()
    if not pliki:
        raise SystemExit("W folderze przyklady nie ma anten do porownania.")
    for p, d in pominiete.items():
        print(f"POMINIETO {p}: {d}")
    Zad = [("wzorzec", p, z) for z in ZIEMIE for p in pliki] + [("swr", p, "wolna") for p in pliki] \
        + [("mmana", p, "") for p in pliki if p in MMANA] + [("zbieznosc", p, "") for p in pliki] \
        + [("krzywa", p, z) for p in pliki for z in ("wolna", "sommerfeld")]
    fu = {a: pula.submit(zadanie, a) for a in Zad}

    import anteny_gui as G
    import waznosc
    waznosc.WAZNA_DO = None         # test programu ma dzialac takze po dacie konca wersji testowej
    W, T, K, PX, S, obrazy, kolory, kroki = [], [], [], [], [], {}, {}, []      # liczby, tabela, krzywe, piksele, SWR
    # program przyjmuje najwyzej 8 anten naraz
    grupy = [pliki[i:i + len(G.KOLORY)] for i in range(0, len(pliki), len(G.KOLORY))]
    root = None
    for nr, grupa in enumerate(grupy):
        root = G.Okno([os.path.join(PRZ, p) for p in grupa])
        root.geometry("1366x700+0+0")
        post = Postep(root, 13 + 2 * (nr == len(grupy) - 1))
        try:
            pomiar(root, G, post, fu, grupa, nr, W, T, K, PX, S, obrazy, kroki)
            kolory.update({a.nazwa: a.kolor for a in root.anteny})
            if nr == len(grupy) - 1:
                post.opis("Czekam na test zbieżności…")
                ZB = {p: post.czekaj(fu["zbieznosc", p, ""]) for p in pliki}
                MM = {p: post.czekaj(fu["mmana", p, ""]) for p in pliki if p in MMANA}
                WZ = {(p, z): post.czekaj(fu["wzorzec", p, z]) for p in pliki for z in ZIEMIE}
                KR = {(p, z): post.czekaj(fu["krzywa", p, z]) for p in pliki for z in ("wolna", "sommerfeld")}
                post.opis("Zapisuję raport…")
                kod = raport(KR, pliki, kolory, W, T, K, PX, S, ZB, MM, WZ, obrazy, time.time() - t0, pominiete)
                import przeglad
                with open(przeglad.DANE + ".nowy", "wb") as fh:
                    pickle.dump(dict(data=time.strftime("%d.%m.%Y %H:%M"), kod=przeglad.kod_programu(), kroki=kroki), fh)
                os.replace(przeglad.DANE + ".nowy", przeglad.DANE)
        finally:
            root.zamknij()
    return kod


def pomiar(o, G, post, fu, pliki, nr, W, T, K, PX, S, obrazy, kroki):
    """Pomiar na prawdziwym oknie programu (niewidocznym)."""
    if len(o.anteny) != len(pliki):
        raise SystemExit("Program nie wczytal wszystkich plikow.")
    def licz_okno(ziemia):
        o.v_z.set(next(n for n, k in G.ZIEMIE if k == ziemia))
        o.v_eps.set(str(EPS))
        o.v_sig.set(str(SIG * 1000))
        o.oblicz()
        while o.zadania:
            post.oddech()
            time.sleep(0.02)
        zle = [a.nazwa + ": " + a.blad for a in o.anteny if a.blad]
        if zle:
            raise SystemExit("Program nie policzyl: " + "; ".join(zle))

    def kierunek(el, az):
        o.v_auto.set(False)
        o.v_els.set(el)
        o.v_azs.set(az)

    def rysuj(karta):
        if o.karty.index("current") != karta:
            o.karty.select(karta)
            o.update()
        o.rysuj()
        o.update_idletasks()
    for z in ZIEMIE:
        post.opis(f"Obliczenia: {silnik.ZIEMIE[z]}")
        licz_okno(z)
        post.opis(f"Wzorzec 4nec2: {silnik.ZIEMIE[z]}")
        Wz = {p: post.czekaj(fu["wzorzec", p, z]) for p in pliki}
        post.opis(f"Porównanie wykresów: {silnik.ZIEMIE[z]}")
        for a in o.anteny:
            r, w = a.wynik, Wz[a.nazwa]
            A = np.array([silnik.zysk_w(r, 90.0 - t, np.arange(0, 360, 2)) for t in range(w["gv"].shape[0])])
            B = db((w["gv"] + w["gh"]) / w["agt"])
            D = np.abs(A - B)
            if z != "wolna":            # sam horyzont nad ziemia: zysk dazy do zera
                D, B = D[:-1], B[:-1]
            mx = B.max()
            W.append(dict(antena=a.nazwa, ziemia=z, Z=w["Z"], Z2=r["Z"], dZ=max(100 * abs(x - y) / abs(y) for x, y in zip(r["Z"], w["Z"])),
                          agt=w["agt"], agt2=r["agt"], d20=D[B > mx - 20].max(), d40=D[B > mx - 40].max(), rms=float(np.sqrt((D[B > mx - 20] ** 2).mean())), n=D.size))
        for el, az in KIER[z]:
            kierunek(el, az)
            for a in o.anteny:
                w = Wz[a.nazwa]
                kroki.append(dict(antena=a.nazwa, ziemia=silnik.ZIEMIE[z], wolna=z == "wolna", kier=(el, az), kolor=a.kolor, f=a.wynik["f"],
                                  szczyt=float(db((w["gv"] + w["gh"]).max() / w["agt"]))))
            nowe = {k["antena"]: k for k in kroki[-len(o.anteny):]}
            for pole, skl in (("całkowite", (0, 1)), ("pionowe (V)", (0,)), ("poziome (H)", (1,))):
                if pole != "całkowite" and (el, az) != KIER[z][1]:
                    continue
                for jedn in ("dBi", "dBd"):
                    if jedn == "dBd" and (el, az) != KIER[z][0]:
                        continue
                    o.v_pole.set(pole)
                    o.v_jedn.set(jedn)
                    o._r_char()             # te same funkcje, ktore rysuja w oknie; bez malowania na ekranie
                    ax = o.fig["char"].axes
                    o._r_pion()
                    axp = o.fig["pion"].axes[0]
                    for n, a in enumerate(o.anteny):
                        poz, pio = Wz[a.nazwa]["ciecia"][el, az]
                        k = 0.0 if jedn == "dBi" else G.DBD
                        q = lambda M: db(M[..., list(skl)].sum(axis=-1) / Wz[a.nazwa]["agt"]) - k
                        szczyt = db((Wz[a.nazwa]["gv"] + Wz[a.nazwa]["gh"]).max() / Wz[a.nazwa]["agt"]) - k
                        lin = lambda X: [x for x in X.lines if x.get_color() == a.kolor and len(x.get_xdata()) > 2][0]
                        for wyk, L, stopnie in (("POZIOM", lin(ax[0]), True), ("PION", lin(ax[1]), True), ("PION prosty", lin(axp), False)):
                            x, y = np.asarray(L.get_xdata(), float), np.asarray(L.get_ydata(), float)
                            x = np.degrees(x) if stopnie else x
                            dol = y.min()
                            ok = np.abs(x - np.round(x)) < 1e-6
                            x, y = np.round(x[ok]).astype(int), y[ok]
                            if wyk == "POZIOM":
                                wz = q(poz)[x % 360]
                            elif wyk == "PION":
                                wz = np.where(x <= 90, q(pio[0])[np.clip(90 - x, 0, len(pio[0]) - 1)], q(pio[1])[np.clip(x - 90, 0, len(pio[1]) - 1)])
                            else:
                                wz = q(pio[0])[90 - x]
                            brzeg = np.zeros(len(x), bool) if z == "wolna" else ((x % 180 == 0) if wyk != "POZIOM" else np.zeros(len(x), bool))
                            if pole == "całkowite" and jedn == "dBi" and wyk != "PION prosty":
                                nowe[a.nazwa][wyk] = (x, y, np.where(brzeg, y, wz))
                            d = np.abs(y - wz)
                            for prog, nazwa in ((20, "krzywa"), (40, "gleboko")):
                                m = (wz > szczyt - prog) & (y > dol + 1e-9) & ~brzeg
                                if m.any():
                                    K.append(dict(antena=a.nazwa, ziemia=z, wykres=wyk, kier=(el, az), pole=pole, jedn=jedn, zakres=nazwa, n=int(m.sum()), d=float(d[m].max())))
            o.v_pole.set("całkowite")
            o.v_jedn.set("dBi")
        # tabela i kropki dla pierwszego kierunku
        el, az = KIER[z][0]
        kierunek(el, az)
        rysuj(0)
        L = lambda s: float(s.replace("°", "").replace(",", ".").replace("−", "-").replace(">", ""))
        for i, a in enumerate(o.anteny):
            w, v = Wz[a.nazwa], o.lista.item(str(i), "values")
            g = float(db(w["ciecia"][el, az][0][az].sum() / w["agt"]))
            s = float(silnik.swr(np.array(w["Z"][0]), 50.0))
            T.append(dict(antena=a.nazwa, ziemia=z, maks=(L(v[2]), w["maks"] - float(db(w["agt"]))), kat=(L(v[3]), w["elew"]), dbi=(L(v[4]), g), dbd=(L(v[5]), g - 2.15), swr=(L(v[6]), s)))
        # piksele: kazda antena osobno, tak jak widzi ja uzytkownik
        if z in ("wolna", "sommerfeld"):
            for a in o.anteny:
                for b in o.anteny:
                    b.widoczna = b is a
                rysuj(0)
                kan, ax = o.plotno["char"], o.fig["char"].axes
                kan.draw()
                poz, pio = Wz[a.nazwa]["ciecia"][el, az]
                for wyk, x_, ref in (("POZIOM", ax[0], db(poz.sum(1) / Wz[a.nazwa]["agt"])), ("PION", ax[1], None)):
                    if ref is None:
                        kt = np.arange(3, 178)
                        full = db(np.r_[pio[0].sum(1)[90::-1], pio[1].sum(1)[1:91]] / Wz[a.nazwa]["agt"])       # katy 0..180
                        ref = np.r_[full, np.full(180, np.nan)]
                    else:
                        kt = np.arange(0, 360)
                    nach = np.abs(np.gradient(ref))
                    # pomijane sa tez miejsca do 3 st. od stromych: promien przecina tam dwa fragmenty linii
                    nach = np.max([np.roll(np.nan_to_num(nach, nan=99.0), q) for q in range(-3, 4)], axis=0)
                    dol = x_.get_ylim()[0]
                    kier0 = az if wyk == "POZIOM" else el
                    kt = np.array([k for k in kt if nach[k] < 0.3 and ref[k] > dol + 4 and min(abs(k - kier0), 360 - abs(k - kier0)) > 6])
                    if not len(kt):
                        continue
                    y = piksele(kan, x_, a.kolor, kt)
                    d = np.abs(y - ref[kt])
                    skala = (x_.get_ylim()[1] - dol) / (x_.get_window_extent().height / (1 if x_.get_thetamax() - x_.get_thetamin() < 359 else 2))
                    PX.append(dict(antena=a.nazwa, ziemia=z, wykres=wyk, n=len(kt), sr=float(np.nanmean(d)), d=float(np.nanmax(d)), brak=int(np.isnan(y).sum()), px=skala))
            for b in o.anteny:
                b.widoczna = True
            rysuj(0)
            obrazy[z, nr] = "okno_%s%s.png" % (z, "_%d" % (nr + 1) if nr else "")
            bufor = io.BytesIO()            # na dysk dopiero z raportem: przerwany test niczego nie nadpisuje
            o.fig["char"].savefig(bufor, dpi=110)
            obrazy[z, nr] = (obrazy[z, nr], bufor.getvalue())
    # SWR
    post.opis("SWR")
    licz_okno("wolna")
    o.karty.select(3)
    o.v_f1.set("26.96")
    o.v_f2.set("27.41")
    o.v_fn.set("4")
    o.licz_swr()
    while o.zadania:
        post.oddech()
        time.sleep(0.02)
    rysuj(3)
    x, y = o.fig["swr"].axes
    for n, a in enumerate(o.anteny):
        zw = post.czekaj(fu["swr", a.nazwa, "wolna"])
        s, R, X = x.lines[n].get_ydata(), y.lines[2 * n].get_ydata(), y.lines[2 * n + 1].get_ydata()
        S.append(dict(antena=a.nazwa, dswr=float(np.abs(np.minimum(s, 10) - np.minimum(silnik.swr(zw, 50.0), 10)).max()), dZ=float((np.abs(R + 1j * X - zw) / np.abs(zw)).max() * 100), swr=(float(s.min()), float(s.max()))))


def raport(KR, pliki, kolory, W, T, K, PX, S, ZB, MM, WZ, obrazy, czas, pominiete):
    from matplotlib.figure import Figure
    for n, b in obrazy.values():
        with open(os.path.join(WYN, n), "wb") as fh:
            fh.write(b)
    pl = lambda x, n=2: f"{x:.{n}f}".replace(".", ",").replace("-", "−")
    zz = lambda z: f"{pl(z.real, 2)} {'+' if z.imag >= 0 else '−'} j{pl(abs(z.imag), 2)}"
    # wykres: krzywa programu i punkty 4nec2
    f = Figure(figsize=(13, 3.1 * len(pliki)), layout="constrained")
    ax = f.subplots(len(pliki), 2, sharex="col")
    for i, p in enumerate(pliki):
        for j, z in enumerate(("wolna", "sommerfeld")):
            el, az = KIER[z][0]
            w = WZ[p, z]
            ax[i, j].plot(*KR[p, z], color=kolory[p], lw=2, label="AntenyNEC")
            g = db(w["ciecia"][el, az][1][0].sum(1) / w["agt"])
            t = 90 - np.arange(len(g))
            ax[i, j].plot(t[::5], g[::5], "o", ms=4, mfc="white", mec="#1a1a1a", label="silnik 4nec2")
            ax[i, j].set_ylim(max(g.max() - 32, -40), np.ceil(g.max()) + 1)
            ax[i, j].set_title(f"{p}: {silnik.ZIEMIE[z]}", fontsize=10)
            ax[i, j].grid(color="#dddcd6", lw=.8)
            ax[i, j].spines[["top", "right"]].set_visible(False)
            ax[i, j].set_ylabel("zysk [dBi]")
    ax[0, 0].legend(frameon=False, fontsize=9, loc="lower center")
    for x in ax[-1]:
        x.set_xlabel("kąt względem horyzontu [°], azymut 0°")
    f.savefig(os.path.join(WYN, "krzywe_program_i_4nec2.png"), dpi=100)
    MMk = {p: q for p, q in MM.items() if q}
    if MMk:
        f = Figure(figsize=(13, 4), layout="constrained")
        for x, (p, q) in zip(np.atleast_1d(f.subplots(1, len(MMk))), MMk.items()):
            e = np.arange(1, 91)
            x.plot(e, q["krzywa2"][1:], color=kolory[p], lw=2, label="AntenyNEC")
            x.plot(e[::3], q["krzywa"][1::3], "o", ms=4, mfc="white", mec="#1a1a1a", label="MMANA-GAL")
            x.set(title=f"{p}: {q['f']:g} MHz, podstawa {q['h']:g} m, ziemia rzeczywista".replace(".maa", ""), xlabel="kąt względem horyzontu [°]", ylabel="zysk [dBi]", ylim=(-25, 5))
            x.grid(color="#dddcd6", lw=.8)
            x.spines[["top", "right"]].set_visible(False)
            x.legend(frameon=False)
        f.savefig(os.path.join(WYN, "krzywe_program_i_MMANA.png"), dpi=100)
    # testy
    test = []

    def spr(nazwa, wart, prog, jedn, ile):
        test.append((nazwa, wart, prog, jedn, ile, wart <= prog))
    spr("Impedancja, wszystkie anteny i ziemie", max(w["dZ"] for w in W), PROG["Z"], "%", sum(len(w["Z"]) for w in W))
    spr("Zysk we wszystkich kierunkach, do 20 dB poniżej maksimum", max(w["d20"] for w in W), PROG["krzywa"], "dB", sum(w["n"] for w in W))
    spr("Zysk we wszystkich kierunkach, do 40 dB poniżej maksimum", max(w["d40"] for w in W), PROG["gleboko"], "dB", sum(w["n"] for w in W))
    spr("Krzywe na wykresach, do 20 dB poniżej maksimum", max(k["d"] for k in K if k["zakres"] == "krzywa"), PROG["krzywa"], "dB", sum(k["n"] for k in K if k["zakres"] == "krzywa"))
    spr("Krzywe na wykresach, do 40 dB poniżej maksimum", max(k["d"] for k in K if k["zakres"] == "gleboko"), PROG["gleboko"], "dB", sum(k["n"] for k in K if k["zakres"] == "gleboko"))
    spr("Położenie linii w pikselach obrazu", max(q["d"] for q in PX), PROG["piksel"], "dB", sum(q["n"] for q in PX))
    for k, n in (("maks", "Tabela: zysk maksymalny"), ("dbi", "Tabela: zysk w kierunku, dBi"), ("dbd", "Tabela: zysk w kierunku, dBd")):
        spr(n, max(abs(t[k][0] - t[k][1]) for t in T), PROG["tabela"], "dB", len(T))
    spr("Tabela: kąt maksimum", max(abs(t["kat"][0] - t["kat"][1]) for t in T), PROG["kat"], "°", len(T))
    spr("Tabela: SWR (błąd względny)", max(100 * abs(t["swr"][0] / t["swr"][1] - 1) for t in T if t["swr"][1] < 100), 1.0, "%", len(T))
    spr("Wykres SWR: wartość SWR", max(s["dswr"] for s in S), 0.05, "", 4 * len(S))
    spr("Wykres SWR: impedancja", max(s["dZ"] for s in S), PROG["Z"], "%", 4 * len(S))
    for p, q in MMk.items():
        ok = q["krzywa"] > q["g"] - 20
        spr(f"MMANA, cała krzywa: {p}", float(np.abs(q["krzywa"] - q["krzywa2"])[ok].max()), 0.2, "dB", int(ok.sum()))
    # kontrola czulosci: test musi wykryc sztuczny blad
    w = WZ["09_petlowe_pochylenie_0st.maa", "wolna"] if ("09_petlowe_pochylenie_0st.maa", "wolna") in WZ else next(iter(WZ.values()))
    B = db(w["gv"] + w["gh"])
    czul = float(np.abs(B - np.roll(B, 1, axis=1))[B > B.max() - 20].max())
    print(f"Czas: {czas:.0f} s\n")
    for n, w_, pr, j, ile, ok in test:
        print(f"{'OK ' if ok else 'ZLE'} {n}: {w_:.4f} {j} (prog {pr}), sprawdzonych wartosci: {ile}")
    print(f"Kontrola czulosci: obrot wzorca o 2 st. zmienia wynik o {czul:.3f} dB")
    print("Najgorsze krzywe:", sorted(((round(k["d"], 3), k["antena"][:12], k["ziemia"], k["wykres"], k["kier"], k["pole"], k["zakres"]) for k in K), reverse=True)[:6])
    print("Najgorsze piksele:", sorted(((round(k["d"], 3), round(k["sr"], 3), k["antena"][:12], k["ziemia"], k["wykres"], k["n"], k["brak"], round(k["px"], 3)) for k in PX), reverse=True)[:6])
    print("Tabela, najgorsze:", *[(k, max((round(abs(t[k][0] - t[k][1]), 4), t["antena"][:12], t["ziemia"], t[k][0], round(t[k][1], 3)) for t in T)) for k in ("maks", "kat", "dbi", "swr")])
    for p in pliki:
        q = ZB[p]
        print("Zbieznosc", p, q["seg1"], q["seg2"], "zysk", round(q["d_zysk"], 3), "char", round(q["d_char"], 3), "Z", np.round(q["z1"], 1), np.round(q["z2"], 1), round(100 * q["d_z"], 1), "%", "RxAGT", q["zk1"] and round(q["zk1"].real, 1), q["zk2"] and round(q["zk2"].real, 1))
    for p, q in MMk.items():
        print("MMANA", p, zz(q["Z"]), zz(q["Z2"]), round(q["g"], 3), round(q["g2"], 3), round(q["el"], 1), round(q["el2"], 1))
    csv_plik = os.path.join(WYN, "roznice.csv")
    try:
        open(csv_plik, "a").close()
    except PermissionError:             # plik otwarty w Excelu
        csv_plik = os.path.join(WYN, time.strftime("roznice_%Y%m%d_%H%M%S.csv"))
        print("Plik roznice.csv jest otwarty w innym programie. Zapisuję:", csv_plik)
    with open(csv_plik, "w", encoding="utf-8-sig", newline="") as fh:
        c = csv.writer(fh, delimiter=";")
        c.writerow(["antena", "ziemia", "R_4nec2", "X_4nec2", "R_program", "X_program", "roznica_Z_%", "AGT_4nec2", "AGT_program", "roznica_zysku_do_20dB", "roznica_do_40dB", "RMS_do_20dB"])
        for w in W:
            c.writerow([w["antena"], w["ziemia"], *(pl(v, 4).replace("−", "-") for v in (w["Z"][0].real, w["Z"][0].imag, w["Z2"][0].real, w["Z2"][0].imag, w["dZ"], w["agt"], w["agt2"], w["d20"], w["d40"], w["rms"]))])
    tab = lambda nag, w: "<div class=t><table><tr>" + "".join(f"<th>{html.escape(x)}</th>" for x in nag) + "</tr>" + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in w) + "</table></div>"
    ile = sum(t[5] for t in test)
    H = f"""<!doctype html><html lang=pl><meta charset=utf-8><meta name=viewport content="width=device-width"><title>AntenyNEC – dokładność wyników i wykresów</title>
<style>body{{font:16px/1.5 Segoe UI,sans-serif;max-width:1100px;margin:32px auto;padding:0 16px;color:#1a1a1a}}table{{border-collapse:collapse;font-size:14px}}.t{{overflow-x:auto}}td,th{{border-bottom:1px solid #dddcd6;padding:5px 12px 5px 0;text-align:left}}img{{max-width:100%}}.z{{color:#b3261e;font-weight:600}}</style>
<h1>Dokładność wyników i wykresów</h1><p>Zgodnych testów: {ile} z {len(test)}. Wzorzec: silnik nec2dxs z 4nec2 i zapisane wyniki MMANA-GAL. Data: {time.strftime('%d.%m.%Y %H:%M')}.
Grunt εr {EPS:g}, σ {SIG * 1000:g} mS/m. Progi są umowne.</p>
<p>Zgodność z 4nec2 dowodzi, że program poprawnie liczy i rysuje model NEC2. Nie dowodzi, że model wiernie opisuje prawdziwą antenę.</p>
{"".join(f"<p class=z>Pominięto {html.escape(p)}: {html.escape(d)}</p>" for p, d in pominiete.items())}
<h2>Testy</h2>{tab(["Test", "Największa różnica", "Próg", "Sprawdzonych wartości", "Wynik"], [(html.escape(n), f"{pl(w_, 3)} {j}", f"{pl(pr, 3)} {j}", ile_, "zgodne" if ok else "<span class=z>niezgodne</span>") for n, w_, pr, j, ile_, ok in test])}
<h2>Program i silnik 4nec2</h2>{tab(["Antena", "Ziemia", "4nec2 [Ω]", "Program [Ω]", "Różnica Z", "AGT", "Różnica zysku do 20 dB", "do 40 dB"], [(w["antena"], silnik.ZIEMIE[w["ziemia"]], "<br>".join(map(zz, w["Z"])), "<br>".join(map(zz, w["Z2"])), pl(w["dZ"], 3) + " %", pl(w["agt2"], 3), pl(w["d20"], 4) + " dB", pl(w["d40"], 4) + " dB") for w in W])}
<h2>Niepewność z podziału na segmenty</h2><p>Drugie obliczenie z ok. 3 razy gęstszym podziałem, wolna przestrzeń. To główne źródło niepewności impedancji.</p>
{tab(["Antena", "Segmentów", "Zmiana zysku", "Największa zmiana krzywej", "Z [Ω]", "Zmiana Z", "R × AGT [Ω]"], [(p, f"{q['seg1']} → {q['seg2']}", pl(q["d_zysk"], 3) + " dB", pl(q["d_char"], 3) + " dB", f"{zz(q['z1'])} → {zz(q['z2'])}", pl(100 * q["d_z"], 1) + " %", f"{pl(q['zk1'].real, 1)} → {pl(q['zk2'].real, 1)}" if q["zk1"] and q["zk2"] else "–") for p, q in ZB.items()])}
<h2>Krzywe: program i 4nec2</h2><img src=krzywe_program_i_4nec2.png alt="Krzywe programu i punkty z 4nec2">"""
    if MMk:
        H += "<h2>Program i MMANA-GAL</h2>" + tab(["Antena", "MMANA Z [Ω]", "Program Z [Ω]", "MMANA zysk", "Program zysk", "Kąt MMANA / program"], [(p, zz(q["Z"]), zz(q["Z2"]), pl(q["g"]) + " dBi", pl(q["g2"]) + " dBi", f"{pl(q['el'], 1)}° / {pl(q['el2'], 1)}°") for p, q in MMk.items()]) + "<img src=krzywe_program_i_MMANA.png alt='Krzywe programu i punkty z MMANA'>"
    H += "<h2>Wykresy z okna programu</h2>" + "".join(f"<p>{silnik.ZIEMIE[z]}</p><img src={n} alt='Wykres z okna programu'>" for (z, _), (n, _b) in obrazy.items())
    with open(os.path.join(WYN, "RAPORT.html"), "w", encoding="utf-8") as fh:
        fh.write(H)
    print("\nRaport:", os.path.join(WYN, "RAPORT.html"))
    return 0 if ile == len(test) else 1


if __name__ == "__main__":
    main()
