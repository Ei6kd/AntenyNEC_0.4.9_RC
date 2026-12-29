# -*- coding: utf-8 -*-
"""Szybki test przed wydaniem: bledy naprawione w 0.4, nowosci 0.4.1 - 0.4.9_RC2 i przyklady z wynikami wzorcowymi.

Wartosci 4NEC2 pochodza z silnika nec2dxs dostarczanego z 4nec2, nie z tego programu.
Uruchomienie: testuj.bat
"""
import math
import os
import sys
import tempfile
import types
import unittest

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TU))
import numpy as np

import czytniki
import kabel
import pomiar
import prady
import silnik
import waznosc
import wymiary

PRZ = os.path.join(os.path.dirname(TU), "przyklady")
DATA_RC, waznosc.WAZNA_DO = waznosc.WAZNA_DO, None       # testy maja dzialac takze po terminie; date sprawdza WersjaTestowa


def z_tekstu(t):
    with tempfile.TemporaryDirectory() as k:
        p = os.path.join(k, "a.nec")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(t)
        return czytniki.wczytaj(p)


class Naprawione(unittest.TestCase):
    def test_karta_EK_dziala(self):
        t = "CE\nGW 1 21 0 0 -.25 0 0 .25 .02\nGE 0\n%sEX 0 1 11 0 1 0\nFR 0 1 0 0 299.8 0\nEN\n"
        for ek, wz in (("", 134.559 - 4.783j), ("EK\n", 118.831 + 16.141j)):        # 4NEC2
            z = silnik.oblicz(z_tekstu(t % ek))["Z"][0]
            self.assertLess(abs(z - wz) / abs(wz), 0.005, (ek, z))

    def test_podzial_zalezy_od_czestotliwosci(self):
        p = os.path.join(PRZ, "01_pol_fali_27.2.maa")
        m = czytniki.wczytaj(p, 90, 144.0)
        for d in m.druty:           # wyjatek: gruby, krotki odcinek, ktorego nie wolno dzielic ponizej 2 promieni
            h = d.dl / d.seg
            self.assertTrue(h * 144 / silnik.C_MHZ < 1 / 89 or h < 4 * d.r, (d, h))
        self.assertEqual(m.f, 27.2)

    def test_za_dlugie_segmenty_ostrzegaja(self):
        p = os.path.join(PRZ, "12_dwie_5-8_obok_siebie_1_lambda.nec")
        self.assertFalse(czytniki.wczytaj(p).ostrzezenia)
        self.assertTrue(any("1/10 fali" in o for o in czytniki.wczytaj(p, 90, 300.0).ostrzezenia))

    def test_GE1_bez_GN(self):
        m = z_tekstu("CE\nGW 1 21 0 0 1 0 0 1.5 .001\nGE 1\nEX 0 1 11 0 1 0\nFR 0 1 0 0 299.8 0\nEN\n")
        self.assertEqual(m.ziemia, "wolna")
        self.assertTrue(m.ostrzezenia)
        self.assertAlmostEqual(silnik.oblicz(m)["max"], 2.18, delta=0.03)            # 4NEC2

    def test_symbole_i_wyrazenia(self):
        o = czytniki.oblicz_wyr
        self.assertAlmostEqual(o("2*in+as", {"in": 0.0254, "as": 1.0}), 1.0508)
        self.assertAlmostEqual(o("5/in", {}), 5 / 0.0254)
        self.assertAlmostEqual(o("1.5e-3*sin(30)", {}), 0.75e-3)
        self.assertAlmostEqual(o("5mm", {}), 0.005)
        self.assertAlmostEqual(o("1.e-3+a_1", {"a_1": 1.0}), 1.001)
        for zly in ("nieznany+1", "__import__(1)", "2+"):
            with self.assertRaises(czytniki.BladPliku):
                o(zly, {})

    def test_eksport_mowi_o_zmianach(self):
        m = czytniki.wczytaj(os.path.join(PRZ, "02_piec_osmych_27.2.maa"))
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "x.nec")
            uw = " ".join(czytniki.zapisz_nec(m, p, "mininec", 13, 0.005, 11.0))
            self.assertIn("Sommerfeld", uw)
            self.assertIn("27.2 MHz", uw)
            self.assertEqual(czytniki.wczytaj(p).ziemia, "sommerfeld")

    def test_opis_warunkow(self):
        import anteny_gui
        a = dict(ziemia="sommerfeld", eps=13, sigma=.005, czubek=18)
        t = anteny_gui.opis_warunkow([a], "27,2 MHz")
        self.assertIn("εr 13, σ 5 mS/m", t)
        self.assertNotIn("UWAGA", t)
        t = anteny_gui.opis_warunkow([a, dict(a, eps=80, czubek=10)], "27,2 MHz")
        self.assertIn("UWAGA", t)
        self.assertIn("grunt, wysokość", t)


class Polaryzacja(unittest.TestCase):
    """Dipole o znanej polaryzacji: 0.1-0.3 pokazywaly dipol poziomy jako pionowy."""
    def test_skladowe_V_i_H(self):
        s = 0.25 / 2 ** 0.5
        for (y, z), v, h in (((0.25, 0), -99, 2.18), ((0, 0.25), 2.18, -99), ((s, s), -0.83, -0.83)):
            m = z_tekstu(f"CE\nGW 1 21 0 {-y} {-z} 0 {y} {z} .001\nGE 0\nEX 0 1 11 0 1 0\nFR 0 1 0 0 299.8 0\nEN\n")
            r = silnik.oblicz(m)
            for pole, wz in (("v", v), ("h", h)):
                g = float(silnik.zysk_w(r, 0, 0, pole))
                self.assertTrue(g < -60 if wz == -99 else abs(g - wz) < 0.02, (y, z, pole, g))
            self.assertAlmostEqual(float(silnik.zysk_w(r, 0, 0)), 2.18, delta=0.02)

    def test_swr_zgodny_z_tabela(self):
        p = os.path.join(PRZ, "02_piec_osmych_27.2.maa")
        st, w = silnik.zadanie("swr", p, 90, dict(f1=27.2, f2=27.41, n=2, ziemia="wolna", f_podzial=27.2))
        self.assertEqual(st, "ok")
        z = silnik.zadanie("char", p, 90, dict(f=27.2, ziemia="wolna"))[1]["Z"][0]
        self.assertLess(abs(w[1][0] - z), 1e-6 * abs(z))


class Podzial(unittest.TestCase):
    """Podzial "jak MMANA". Wzorzec: tabele pradow i liczba punktow z MMANA-GALbasic 3.5."""
    LAM = silnik.C_MHZ / 27.2

    def test_dlugosci_segmentow(self):
        pm = czytniki.podzial_mmana
        for par, dl, r, seg, n in (((800, 80, 2, 2), .05, .002, -1, 4), ((800, 80, 2, 2), .5, .002, -1, 12), ((800, 80, 2, 2), 1.7, .002, -1, 18), ((800, 80, 2, 2), 7, .002, -1, 56),
                                   ((800, 80, 2, 2), 7, .002, -2, 54), ((800, 80, 2, 2), 7, .002, 0, 50), ((800, 80, 2, 2), 7, .03, -1, 52), ((400, 40, 2, 1), 7, .002, -1, 32), ((800, 80, 1.2, 4), 7, .002, -1, 72)):
            s = pm(dl, r, seg, self.LAM, *par)
            self.assertEqual(len(s), n, (par, dl, seg))
            self.assertAlmostEqual(sum(s), dl, places=9)
        for x, wz in zip(pm(7, .002, -1, self.LAM, 800, 80, 2, 2), (.014, .014, .027, .055, .110, .143)):
            self.assertAlmostEqual(x, wz, delta=0.0011)

    def test_podzial_daje_wiarygodny_model(self):
        for p in ("01_pol_fali_27.2.maa", "02_piec_osmych_27.2.maa", "07_2x5-8_kolinearna.maa"):
            m = czytniki.wczytaj(os.path.join(PRZ, p), "mmana")
            for i, d in enumerate(m.druty):         # ciaglosc: odcinki jednego drutu stykaja sie koncami
                if i and m.druty[i - 1].tag == d.tag:
                    self.assertLess(np.linalg.norm(np.subtract(m.druty[i - 1].p2, d.p1)), 1e-9)
            self.assertAlmostEqual(silnik.oblicz(m, ziemia="wolna")["agt"], 1.0, delta=0.08, msg=p)

    def test_5_8_blisko_MMANA_i_gestego_podzialu(self):
        m = czytniki.wczytaj(os.path.join(PRZ, "02_piec_osmych_27.2.maa"), "mmana")
        self.assertLess(abs(silnik.oblicz(m, ziemia="wolna")["Z"][0] - (50.0 + 5.1j)), 10)        # MMANA; podzial 90 daje 47,5+j17,8


class Skoki(unittest.TestCase):
    """Korekcja skokow srednicy. Wzorzec: impedancje z EZNEC Pro/2+ 7.0.4 (NEC-2D z jego wlasna korekcja), wolna przestrzen, 14,2 MHz."""
    RURY = [(1.2192, .03175), (1.8288, .0254), (2.3368, .022225), (3.4036, .01905), (3.9116, .015875), (5.1, .0127)]     # (do, srednica) [m]

    @staticmethod
    def model(rury, skala=1.0, pion=False):
        M, z0 = czytniki.Model(plik="proba", format="proba", f=14.2, ziemia="idealna" if pion else "wolna"), 0.0
        pk = lambda y: (0.0, 0.0, y) if pion else (0.0, y, 0.0)
        for n, (z, sr) in enumerate(rury):
            z *= skala
            if n == 0:
                M.druty.append(czytniki.Drut(pk(0.0 if pion else -z), pk(z), sr / 2, max(3, round(z / .25)) if pion else max(3, int(2 * z / .25) | 1), 1))
            else:
                for zn in (1,) if pion else (1, -1):
                    M.druty.append(czytniki.Drut(pk(zn * z0), pk(zn * z), sr / 2, max(1, round((z - z0) / .25)), len(M.druty) + 1))
            z0 = z
        M.zrodla.append(czytniki.Zrodlo([(0, 1 if pion else (M.druty[0].seg + 1) // 2, 1.0)]))
        return M

    def test_jak_EZNEC(self):
        for skala, pion, wz in ((1.0, False, 64.98 - 32.43j), (1.12, False, 94.22 + 88.35j), (.88, False, 44.59 - 150.4j), (1.0, True, 32.66 - 16.13j)):
            m = self.model(self.RURY, skala, pion)
            r = silnik.oblicz(m, popraw=False)
            self.assertLess(abs(r["Z"][0] - wz), 1.5, (skala, pion, r["Z"][0]))
            self.assertTrue(r["skoki"])
            self.assertGreater(abs(silnik.oblicz(m, popraw=False, skoki=False)["Z"][0] - wz), 10)      # bez korekcji blad jest duzy
            self.assertEqual(m.druty[0].r, self.RURY[0][1] / 2)      # model wejsciowy bez zmian

    def test_jednakowa_srednica_bez_zmian(self):
        m = self.model([(2.5, .02), (5.1, .02)])
        self.assertIs(czytniki.skoki(m)[0], m)
        self.assertEqual(czytniki.skoki(m)[1:], ([], []))

    def test_nie_koryguje_i_ostrzega(self):
        def powod(m, tekst, **k):
            m2, _, ost = czytniki.skoki(m, **k)
            self.assertIs(m2, m)
            self.assertIn(tekst, " ".join(ost))
        powod(self.model(self.RURY, 1.3), "rezonansu")
        powod(self.model(self.RURY, pion=True), "połowy elementu są różne", ziemia="wolna")
        m = self.model(self.RURY)
        m.zrodla[0].czlony = [(1, 1, 1.0)]
        powod(m, "nie leży w środku")
        m = self.model(self.RURY)
        m.druty[3].r *= 1.5
        powod(m, "połowy elementu są różne")
        m = self.model(self.RURY)
        d = m.druty[-1]
        m.druty[-1] = czytniki.Drut(d.p1, (0.5, d.p2[1], 0.0), d.r, d.seg, d.tag)
        powod(m, "zagięty")
        for p in ("01_pol_fali_27.2.maa", "07_2x5-8_kolinearna.maa"):
            self.assertTrue(any("Nieskorygowany" in u for u in silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, p)))["uwagi"]), p)
        self.assertEqual(czytniki.skoki(czytniki.wczytaj(os.path.join(PRZ, "02_piec_osmych_27.2.maa")))[2], [])

    def test_tabela_rur_MMANA(self):
        """Uklad rur sprawdzony w MMANA-GALbasic 3.5: ta sama impedancja (70,89 + j10,50) dla tabeli i dla osobnych drutow."""
        import tempfile
        for typ, wz in ((0, [(0, .85, .005), (.85, 2.05, .015), (2.05, 3.05, .03), (3.05, 4.25, .015), (4.25, 5.1, .005)]), (1, [(0, 1, .03), (1, 2.2, .015), (2.2, 5.1, .005)])):
            for t in (typ, typ + 2):
                with tempfile.TemporaryDirectory() as k:
                    p = os.path.join(k, "a.maa")
                    with open(p, "w") as fh:
                        fh.write("a\n*\n14.2\n***Wires***\n2\n0.0, -5.1, 0.0, 0.0, 0.0, 0.0, 0.01, -1\n0.0, 0.0, 0.0, 0.0, 5.1, 0.0, -0.001, -1\n***Source***\n1, 1\nw1e1, 0.0, 1.0\n***Load***\n0, 1\n"
                                 "***Segmentation***\n400, 40, 2.0, 1\n***G/H/M/R/AzEl/X***\n0, 0.0, 0, 50.0, 120, 60, 0.0\n$$$ Taper $$$\n1\n"
                                 f"-0.001, {t}, 1.0, 0.03, 1.2, 0.015, 99999.9, 0.005\n")
                    D = czytniki.wczytaj(p).druty[1:]
                self.assertEqual(len(D), len(wz), t)
                for d, (a, b, r) in zip(D, wz):
                    for x, y in ((d.p1[1], a), (d.p2[1], b), (d.r, r)):
                        self.assertAlmostEqual(x, y, places=6)

    def test_przemiatanie_i_zbieznosc_tez_koryguja(self):
        m = self.model(self.RURY)
        z = silnik.oblicz(m)["Z"][0]
        self.assertLess(abs(silnik.przemiataj(m, 14.1, 14.3, 3)[1][1] - z), 0.01)
        q = silnik.zbieznosc(m)
        self.assertLess(q["d_z"], 0.05)


class Podrecznik(unittest.TestCase):
    """Wartosci z ksiazki Z. Bienkowski, E. Lipinski, Anteny KF i UKF, WKL 1978, odczytane z tabl. 5.8 i rys. 5.61.

    To dane przyblizone (rozklad pradu sinusoidalny, odczyt z wykresu), dlatego tolerancje sa szerokie.
    """
    @staticmethod
    def dipole(srodki, os_z, napiecia, n=21, L=0.475, a=0.0005):
        gw = "".join(f"GW {i} {n} {0 if os_z else s} 0 {(s if os_z else 0) - L / 2} {0 if os_z else s} 0 {(s if os_z else 0) + L / 2} {a}\n" for i, s in enumerate(srodki, 1))
        ex = "".join(f"EX 0 {i} {(n + 1) // 2} 0 {v} 0\n" for i, v in enumerate(napiecia, 1))
        return silnik.oblicz(z_tekstu(f"CE\n{gw}GE 0\n{ex}FR 0 1 0 0 299.792458 0\nEN\n"))

    def test_zysk_kolinearnych(self):
        for n, wz in ((2, 1.8), (3, 3.2), (4, 4.5), (6, 6.2), (8, 7.5)):
            g = self.dipole([i * 0.5 for i in range(n)], True, [1] * n)["max"] - 2.15
            self.assertAlmostEqual(g, wz, delta=0.5, msg=f"{n} dipoli")

    def test_dwa_rownolegle(self):
        for s, v, wz in ((0.1, 1, 140), (0.7, 1, 46), (1.0, 1, 75), (0.7, -1, 100), (1.0, -1, 68)):
            self.assertAlmostEqual(self.dipole([0, s], False, [1, v])["Z"][0].real, wz, delta=8, msg=f"S = {s}, faza {v}")


class Silnik(unittest.TestCase):
    def test_anteny_wzorcowe(self):
        for opis, x, wz, tol, _ in silnik.test_wzorcowy():
            self.assertLessEqual(abs(x - wz), tol, opis)

    def test_dwie_5_8_jak_4nec2(self):
        r = silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, "12_dwie_5-8_obok_siebie_1_lambda.nec")), popraw=False)
        self.assertLess(abs(r["Z"][0] - (55.4885 - 0.6994j)), 0.1)
        self.assertAlmostEqual(r["max"], 5.01, delta=0.02)
        for az, g in ((0, 3.89), (30, 3.10), (60, -24.40), (90, 3.89)):
            self.assertAlmostEqual(float(silnik.zysk_w(r, 0, az)), g, delta=0.05)

    def test_interpolacja_przy_glebokim_zerze(self):
        m = czytniki.wczytaj(os.path.join(PRZ, "12_dwie_5-8_obok_siebie_1_lambda.nec"))
        r = silnik.oblicz(m)
        d = silnik.oblicz(m, dph=0.5)          # wzorzec: gesta siatka, katy wprost
        for az in (57, 59, 61, 60.5, 63, 119):
            j = int(round(az * 2))
            wz = float(silnik._db(d["gv"][90, j] + d["gh"][90, j])) if d["dth"] == 1 else float(silnik.zysk_w(d, 0, az))
            self.assertAlmostEqual(float(silnik.zysk_w(r, 0, az)), wz, delta=0.1, msg=str(az))

    def test_RxAGT_mniej_zalezy_od_podzialu(self):
        p = os.path.join(PRZ, "02_piec_osmych_27.2.maa")
        w = [silnik.oblicz(czytniki.wczytaj(p, g), ziemia="wolna") for g in (45, 90)]
        surowe = abs(w[0]["Z"][0].real / w[1]["Z"][0].real - 1)
        popr = abs(w[0]["Zk"].real / w[1]["Zk"].real - 1)
        self.assertLess(popr, 0.02)
        self.assertGreater(surowe, 3 * popr)

    def test_szeroki_uklad(self):
        """Dwa dipole co 30 dlugosci fali: sredni zysk jak pojedynczego dipola, bez bledu zbyt rzadkiej siatki."""
        lam = silnik.C_MHZ / 100
        dr = [czytniki.Drut((x, 0, -lam / 4), (x, 0, lam / 4), .001, 21, i) for i, x in ((1, 0), (2, 30 * lam))]
        zr = [czytniki.Zrodlo([(i, 11, 1.0)]) for i in (0, 1)]
        a1 = silnik.oblicz(czytniki.Model(f=100., druty=dr[:1], zrodla=zr[:1]))["agt"]
        r = silnik.oblicz(czytniki.Model(f=100., druty=dr, zrodla=zr), dth=0.5)
        self.assertLess(abs(r["agt"] - a1), 0.001)
        self.assertLess(abs(r["max"] - 5.16), 0.05)       # dwa slabo sprzezone dipole: 2,15 + 3,01 dB

    def test_LD5_na_czesci_drutu(self):
        t = "CE\nGW 1 21 0 0 -.25 0 0 .25 .001\nGE 0\nLD 5 1 %s 5.8e7\nEX 0 1 11 0 1 0\nFR 0 1 0 0 299.8 0\nEN\n"
        self.assertTrue(any("LD 5" in x for x in z_tekstu(t % "1 5").ostrzezenia))
        for caly in ("0 0", "1 21"):
            self.assertFalse(z_tekstu(t % caly).ostrzezenia)

    def test_brak_szacunku_dla_sieci(self):
        self.assertIsNone(silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, "12_dwie_5-8_obok_siebie_1_lambda.nec")))["Zk"])

    def test_wszystkie_przyklady(self):
        for n in sorted(os.listdir(PRZ)):
            with self.subTest(n):
                m = czytniki.wczytaj(os.path.join(PRZ, n))
                r = silnik.oblicz(m, h=m.wysokosc if m.ziemia != "wolna" else 0.0)       # jak okno: wysokosc z pliku
                self.assertTrue(np.isfinite(r["max"]))


class WykresSWR(unittest.TestCase):
    def test_return_loss(self):
        for s, rl in ((1.5, 13.979), (2.0, 9.542), (3.0, 6.021), (10.0, 1.743)):       # wartosci tablicowe
            self.assertAlmostEqual(float(silnik.return_loss(50 * s + 0j, 50.0)), rl, 2)
            self.assertAlmostEqual(float(silnik.swr(np.array([50 * s + 0j]), 50.0)[0]), s, 6)
        self.assertEqual(float(silnik.return_loss(50 + 0j, 50.0)), float("inf"))

    def test_uklad_zastepczy(self):
        q = silnik.zastepcze(50 + 50j, 27.2)            # rachunek reczny
        self.assertAlmostEqual(q["Rp"], 100)
        self.assertAlmostEqual(q["Xp"], 100)
        self.assertAlmostEqual(q["Ls"] * 1e6, 0.29257, 4)
        self.assertIsNone(q["Cs"])
        q = silnik.zastepcze(50 - 25j, 27.2)
        self.assertAlmostEqual(q["Rp"], 62.5)
        self.assertAlmostEqual(q["Xp"], -125)
        self.assertAlmostEqual(q["Cs"] * 1e12, 234.05, 1)
        self.assertIsNone(q["Ls"])
        for z in (12 + 340j, 701 - 324j, 0.5 - 3j):     # oba uklady maja te sama impedancje
            q = silnik.zastepcze(z, 27.2)
            self.assertAlmostEqual(1 / (1 / q["Rp"] + 1 / (1j * q["Xp"])), z)

    def test_wykres_smitha(self):
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        try:
            o.withdraw()
            z = np.array([50 + 0j, 100 + 0j, 0.001 + 0j, 50 + 50j, 25 - 25j])
            a = o.anteny[0]
            a.swr, a.war_swr = (np.linspace(26, 28, 5), z), dict(ziemia="wolna", eps=13, sigma=.005, czubek=10)
            o.karty.select(list(o.fig).index("smith"))
            o.update()
            k = o._sm_os.lines[0]
            for x, y, wz in zip(k.get_xdata(), k.get_ydata(), (0, 1 / 3, -1, 0.2 + 0.4j, -0.2 - 0.4j)):
                self.assertAlmostEqual(complex(x, y), wz, 3)
            self.assertEqual(o._sm_odczyt(0.22, 0.41)[1:], (27.5, 50 + 50j))
            t = G.opis_smith("x", 27.5, 50 + 50j, 50.0)
            self.assertEqual([w.split()[0] for w in t[1:]], ["f", "SWR", "RL", "Rs", "Xs", "Rp", "Xp", "Ls", "Cs"])
            self.assertTrue(o._sm_os.format_coord(1 / 3, 0).startswith("Kursor: Rs 100,0"))
        finally:
            o.zamknij()

    def test_duzy_swr_nie_jest_ucinany(self):
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "07_2x5-8_kolinearna.maa")])
        try:
            o.withdraw()
            fs = np.linspace(26, 28, 5)
            z = np.array([5 + 300j, 50 + 0j, 100 + 0j, 2500 + 0j, 800 - 300j])
            o.karty.select(3)
            o.update()
            a = o.anteny[0]
            a.swr, a.war_swr = (fs, z), dict(ziemia="wolna")
            wz = silnik.swr(z, 50.0)
            o.opis = None
            G.opis_warunkow, stary = (lambda *q: ""), G.opis_warunkow
            try:
                o._r_swr()
            finally:
                G.opis_warunkow = stary
            y = o.fig["swr"].axes[0].lines[0].get_ydata()
            self.assertTrue(np.allclose(y, wz))
            lo, hi, log = o._sw_teraz
            self.assertTrue(lo == 1 and hi >= wz.max() and log)
            w = o._swr_odczyt(27.1)[0]          # najblizszy policzony punkt, bez interpolacji
            self.assertEqual((w[1], w[2]), (27.0, 100 + 0j))
            self.assertAlmostEqual(w[3], 2.0, 6)
            self.assertAlmostEqual(w[4], 9.542, 2)
        finally:
            o.zamknij()

    def test_pomoc_opisuje_program(self):
        """Kazda etykieta okna i kazda pozycja menu musi wystepowac w pomocy."""
        import tkinter as tk
        import anteny_gui as G
        import kreator
        PASMA = {n for n, _ in kreator.PASMA}
        with open(G.PLIK_POMOCY, encoding="utf-8-sig") as fh:
            t = " ".join(fh.read().split()).lower()
        o = G.Okno([os.path.join(PRZ, "02_piec_osmych_27.2.maa")])
        try:
            o.withdraw()
            o.okno_wymiary()
            o.okno_kabla()
            o.okno_kreatora()
            o.okno_sekcji()
            o.okno_dopasowania()
            o.okno_rezonansow()
            nap = []

            def zbierz(w):
                for d in w.winfo_children():
                    if isinstance(d, tk.Menu):
                        nap.extend(d.entrycget(i, "label") for i in range((d.index("end") or -1) + 1) if d.type(i) in ("command", "cascade"))
                    elif d.winfo_class() in ("TButton", "TCheckbutton", "TLabelframe"):
                        nap.append(str(d.cget("text")))
                    elif d.winfo_class() == "TCombobox":
                        nap.extend(v for v in d.cget("values") if not str(v).lstrip("-").isdigit() and v not in kabel.BAZA and v not in PASMA and v != o.anteny[0].nazwa)
                    zbierz(d)
            zbierz(o)
            nap += [o.karty.tab(i, "text") for i in range(o.karty.index("end"))]
            nap = {str(n).split("(")[0].split(" – przesuń")[0].strip(" .…?").lower() for n in nap}
            self.assertGreater(len(nap), 30)
            self.assertEqual([n for n in sorted(nap) if n and n not in t], [])
        finally:
            o.zamknij()


class Czestotliwosc(unittest.TestCase):
    """0.4.7: kilka czestotliwosci w pliku .nec i kat maksimum dipola w wolnej przestrzeni."""
    G = "CE\nGW 1 21 0 -10 10 0 10 10 .001\nGE 0\nEX 0 1 11 0 1 0\nFR 0 5 0 0 7 .05\n"

    def test_wybor(self):
        m = z_tekstu(self.G + "RP 0 91 1 1000 0 0 1 1\nEN\n")
        self.assertEqual((m.f, m.czest), (7.0, [7.0, 7.05, 7.1, 7.15, 7.2]))
        self.assertTrue(any("kilka częstotliwości" in x for x in m.ostrzezenia))
        m = z_tekstu(self.G + "XQ\nFR 0 1 0 0 7.1 0\nRP 0 91 1 1000 0 0 1 1\nEN\n")       # RP ma wlasna karte FR
        self.assertEqual((m.f, m.ostrzezenia), (7.1, []))
        m = z_tekstu(self.G + "XQ\nFR 0 1 0 0 9 0\nLD 5 0 0 0 1e6\nRP 0 91 1 1000 0 0 1 1\nEN\n")      # dalej inny uklad
        self.assertEqual(m.f, 7.0)
        self.assertEqual(z_tekstu(self.G.replace("0 5 0 0 7 .05", "0 1 0 0 7 0") + "RP 0 91 1 1000 0 0 1 1\nEN\n").ostrzezenia, [])

    def test_pierscien(self):
        for s in silnik.SILNIKI:
            m = z_tekstu(self.G + "EN\n")
            r = silnik.oblicz(m, prady=False, silnik=s)
            self.assertTrue(r["pierscien"])
            self.assertAlmostEqual(r["elew"], 0, 6)
            self.assertAlmostEqual(abs(np.cos(np.radians(r["azym"]))), 1, 6)            # prostopadle do drutu
            self.assertFalse(silnik.oblicz(m, prady=False, silnik=s, ziemia="mininec")["pierscien"])
        self.assertFalse(silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, "02_piec_osmych_27.2.maa")), prady=False)["pierscien"])


class Dopasowanie(unittest.TestCase):
    """0.4.7. Uklady sprawdzone wzorami podrecznikowymi, cewka suma pojedynczych zwojow (wzor Maxwella)."""
    def test_uklady(self):
        import dopasowanie as D
        rng = np.random.default_rng(1)
        for _ in range(200):
            z = complex(10 ** rng.uniform(0, 3.5), rng.uniform(-1, 1) * 10 ** rng.uniform(0, 3.5))
            L = D.uklady_L(z, 27.2, 50.0)
            self.assertIn(len(L), (2, 4), z)
            for el in L:
                self.assertLess(abs(D.przenies(el, z, 27.2)[-1] - 50), 1e-6 * max(1, abs(z)))
                self.assertAlmostEqual(D.obciazenia(el, z, 27.2, 0, 100)[1], 1, 6)          # bez strat cala moc dochodzi do anteny
        # 200 om -> 50 om: znane z podrecznikow Q = sqrt(3), X = 86,6 om w szereg i 115,5 om rownolegle
        x = sorted(abs(D._imp(e, 27.2, 0).imag) for e in D.uklady_L(200, 27.2, 50.0)[0])
        self.assertAlmostEqual(x[0], 86.603, 2)
        self.assertAlmostEqual(x[1], 115.470, 2)
        lin = [dict(t="TL", z0=75.0, dl=silnik.C_MHZ / 27.2 / 4 * .66, vf=.66)]
        self.assertAlmostEqual(D.przenies(lin, 112.5, 27.2)[-1].real, 50, 6)
        self.assertAlmostEqual(D.obciazenia(lin, 80 + 30j, 27.2, 0, 100)[1], 1, 6)

    def test_straty(self):
        import dopasowanie as D
        el = [dict(t="L", w=100 / (2e6 * np.pi * 27.2), s=True)]          # X = 100, Q = 100, czyli 1 om w szereg z 49 om
        ob, spr = D.obciazenia(el, 49 - 100j, 27.2, 100, 100)
        self.assertAlmostEqual(spr, .98, 6)
        self.assertAlmostEqual(ob[0][1], 2 ** .5, 6)

    def test_cewka(self):
        import math
        import dopasowanie as D

        def M(R, z):
            k = 2 * R / math.sqrt(4 * R * R + z * z)
            K, E = D._KE(k)
            return 4e-7 * math.pi * R * ((2 / k - k) * K - 2 / k * E)
        K, E = D._KE(math.sqrt(.5))
        self.assertAlmostEqual(K, 1.8540746773, 9)
        self.assertAlmostEqual(E, 1.3506438810, 9)
        for N, S, p, d in ((8, .042, .003, .002), (20, .03, .0015, .001), (50, .05, .0011, .001), (4, .05, .006, .002)):
            wz = N * 4e-7 * math.pi * S / 2 * (math.log(8 * S / d) - 2) + 2 * sum((N - i) * M(S / 2, i * p) for i in range(1, N))
            self.assertLess(abs(D.indukcyjnosc(N, S, p, d) / wz - 1), .003)
            w = D.nawoj(wz, S - d, d, p - d)
            self.assertAlmostEqual(w["N"], N, delta=.02 * N)
        self.assertIsNone(D.nawoj(1e-2, .01, .002, .001))


class Rezonanse(unittest.TestCase):
    def test_dipol(self):
        m = z_tekstu("CE\nGW 1 41 0 -.25 0 0 .25 0 .0005\nGE 0\nEX 0 1 21 0 1 0\nFR 0 1 0 0 300 0\nEN\n")
        cale = silnik.rezonanse(m, 200, 1000)
        W = [silnik.rezonanse(m, a, b) for a, b in silnik.pasy_rezonansow(200, 1000)]
        f, z, N = silnik.scal_pasy(W)
        self.assertEqual([x[2] for x in N], ["szeregowy", "równoległy", "szeregowy"])
        self.assertTrue(np.all(np.diff(f) > 0))
        for p, q in zip(N, cale[2]):
            self.assertAlmostEqual(p[0], q[0], delta=.01)
        for x, zz, _ in N:
            y = silnik.przemiataj(m, x, x, 1)[1][0]
            self.assertLess(abs(y - zz) / abs(y), 1e-6)
            self.assertLess(abs(y.imag), 1e-2 * abs(y))
        (fm, s), = [q for q in silnik.minima_swr(f, z, 73.0) if q[0] < 400]
        g = np.linspace(fm * .98, fm * 1.02, 81)
        self.assertAlmostEqual(s, silnik.swr(silnik.przemiataj(m, g[0], g[-1], 81)[1], 73.0).min(), delta=.01)

    def test_granica_pasow(self):
        a = (np.array([1.0, 2]), np.array([50 - 5j, 50 - 1j]), [])
        b = (np.array([2.0, 3]), np.array([50 + 1j, 50 + 5j]), [])
        self.assertEqual(silnik.scal_pasy([a, b])[2], [(2.0, 50 + 0j, "szeregowy")])


class Kreator(unittest.TestCase):
    def test_typy(self):
        """Kazdy typ po dostrojeniu ma te impedancje takze po zapisie i ponownym wczytaniu pliku."""
        import kreator as K
        for typ, f in (("gp", 27.2), ("dipol", 7.1), ("jpole", 145.0), ("gp58", 27.2), ("yagi", 27.2)):
            r = K.zaprojektuj(typ, K.startowe(typ, f), f, cewka=typ == "gp58")
            with tempfile.TemporaryDirectory() as k:
                p = os.path.join(k, "a.maa")
                with open(p, "w", encoding="cp1250", newline="") as fh:
                    fh.write(K.tekst(typ, r["w"], f, "t", cewka=r["cewka"]))
                m = czytniki.wczytaj(p, r["gest"])
            q = silnik.oblicz(m, silnik="momwire", prady=False, dth=5, dph=10)
            self.assertLess(abs(q["Z"][0] - r["z"]), .1, typ)
            self.assertLess(abs(r["z"].imag), .5, typ)
            self.assertAlmostEqual(q["agt"], 1, delta=.01)
            if typ == "jpole":
                self.assertAlmostEqual(r["z"].real, 50, delta=.7)
            if typ == "yagi":
                self.assertGreater(q["max"], 8)
                self.assertGreater(q["fb"], 15)
                self.assertAlmostEqual(q["azym"], 0, 3)

    def test_yagi_liczba_elementow(self):
        import kreator as K
        zysk = []
        for n in K.YAGI:
            w = dict(fi=8.5, elementy=K.YAGI[n])            # wymiary w dlugosciach fali
            q = silnik.oblicz(K._model("yagi", w, 299.792458), prady=False, dth=5, dph=10)
            zysk.append(float(silnik.zysk_w(q, 0, 0)))
        self.assertEqual(zysk, sorted(zysk))

    def test_bledy(self):
        import kreator as K
        w = K.startowe("jpole", 145.0)
        for z in (dict(ods=1.0), dict(tap=2000.0), dict(dl=0.0)):
            with self.assertRaises(czytniki.BladPliku):
                K.sprawdz("jpole", {**w, **z})
        with self.assertRaises(czytniki.BladPliku):             # radiale pod ziemia
            K.zaprojektuj("gp", K.startowe("gp", 27.2), 27.2, ziemia=2, h=1.0)


class OknaNarzedzi(unittest.TestCase):
    def test_calosc(self):
        """Kreator -> obliczenia -> dopasowanie -> karta PDF -> rezonanse, z przerywaniem i zmiana danych."""
        import time
        from tkinter import filedialog
        import anteny_gui as G
        o, bl, stare = G.Okno([]), [], filedialog.asksaveasfilename
        o.withdraw()
        o.report_callback_exception = lambda *a: bl.append(a[1])

        def czekaj():
            t = time.time()
            while (o.zadania or o._tlo) and time.time() - t < 90:
                o.update()
                time.sleep(.02)
            self.assertFalse(o.zadania or o._tlo)
            for _ in range(10):
                o.update()
        with tempfile.TemporaryDirectory() as k:
            try:
                filedialog.asksaveasfilename = lambda **kw: os.path.join(k, kw["initialfile"])
                o.okno_kreatora()
                o.v_kr["h"].set("x")
                o.kr_policz()
                self.assertIn("Wysokość zasilania", o.txt_kr.get("1.0", "end"))
                self.assertFalse(o._tlo)
                o.v_kr["h"].set("15")
                o.kr_policz()
                self.assertTrue(o._tlo)
                o.oblicz()
                self.assertIn("Trwają", o.stan.cget("text"))
                o.kr_policz()                       # przerwanie
                czekaj()
                self.assertIn("przerwano", o.txt_kr.get("1.0", "end"))
                self.assertEqual(str(o.b_krz.cget("state")), "disabled")
                o.kr_policz()
                czekaj()
                self.assertEqual(str(o.b_krz.cget("state")), "normal")
                o.v_kr["fi"].set("20")              # zmiana danych: stary wynik nie moze zostac zapisany
                self.assertEqual(str(o.b_krz.cget("state")), "disabled")
                o.kr_policz()
                czekaj()
                o.kr_zapisz()
                self.assertEqual(len(o.anteny), 1)
                self.assertLess(abs(o.anteny[0].m.druty[0].r - .01), 1e-9)
                o.kr_zapisz()                       # tego samego pliku nie wolno nadpisac
                self.assertIn("już na liście", o.txt_kr.get("1.0", "end"))
                o.zapisz_pdf()
                self.assertIn("Oblicz", o.stan.cget("text"))
                o.okno_dopasowania()
                self.assertIn("Najpierw policz", o.op_dop.cget("text"))
                o.oblicz()
                czekaj()
                self.assertGreater(len(o._dop_w), 3)
                o.licz_swr()
                czekaj()
                n = next(i for i, w in enumerate(o._dop_w) if w[0].startswith("układ L"))
                o.tab_dop.selection_set(str(n))
                o.update()
                self.assertIn("Nawiń", o.op_dw.cget("text"))
                o.v_z0.set("75")
                o.rysuj()
                self.assertIn("Cel: 75", o.op_dop.cget("text"))
                self.assertTrue(o.anteny[0].dop.startswith("układ L"))
                o.v_dq.set("abc")
                o._dop_odswiez()
                self.assertIn("Dobroć", o.op_dop.cget("text"))
                o.zapisz_pdf()
                self.assertIn("Dobroć", o.stan.cget("text"))
                o.v_dq.set("200")
                o._dop_odswiez()
                self.assertIn("Cel: 75", o.op_dop.cget("text"))
                o.zapisz_pdf()
                pdf = next(x for x in os.listdir(k) if x.endswith(".pdf"))
                with open(os.path.join(k, pdf), "rb") as fh:
                    b = fh.read()
                self.assertTrue(b.startswith(b"%PDF") and b.rstrip().endswith(b"%%EOF"))
                o.okno_rezonansow()
                o.v_r1.set("20")
                o.v_r2.set("500")
                o.rez_szukaj()
                self.assertIn("za szeroki", o.op_rez.cget("text"))
                o.v_r2.set("40")
                o.rez_szukaj()
                czekaj()
                self.assertEqual([t for _, _, t in o._rez["zera"]], ["szeregowy"])
                o.tab_rez.selection_set("0")
                o._rez_uzyj()
                o.zapisz_pdf()                      # inna czestotliwosc: wynik nieaktualny
                self.assertIn("zmieniono", o.stan.cget("text"))
                o.rez_szukaj()
                o.okno_rez.destroy()                # zamkniecie okna w trakcie liczenia
                czekaj()
                o.usun()
                o.rysuj()
                self.assertIn("Najpierw policz", o.op_dop.cget("text"))
                self.assertEqual(bl, [])
            finally:
                filedialog.asksaveasfilename = stare
                o.zamknij()

    def test_karta_pdf_dla_przykladow(self):
        import karta_pdf
        import anteny_gui as G
        P = [os.path.join(PRZ, n) for n in ("07_2x5-8_kolinearna.maa", "11m_Gain_Master_EZNEC.ez", "13_dwie_5-8_obok_siebie_0.65_lambda.nec")]
        o = G.Okno(P)
        try:
            o.withdraw()
            for i, a in enumerate(o.anteny):
                r = silnik.oblicz(a.m, prady=False, dth=5)
                a.wynik, a.podpis = dict(r, **{k: v for k, v in o._wys_wyniku(a, r["h"]).items() if k != "czubek"}), o._podpis(a)
                d = o._pdf_dane(a)
                self.assertTrue(d["elementy"] and d["dopasowanie"])
                if i == 1:              # Gain Master: kondensator, wiec bez opisu cewki
                    self.assertFalse(any("Nawiń" in t for t in d["obciazenia"]))
                with tempfile.TemporaryDirectory() as k:
                    karta_pdf.zapisz(os.path.join(k, "a.pdf"), d)
                    self.assertGreater(os.path.getsize(os.path.join(k, "a.pdf")), 10000)
        finally:
            o.zamknij()


class SekcjeRur(unittest.TestCase):
    """0.4.8: promiennik i radiale z rur o malejacej srednicy."""
    def test_srednice(self):
        import kreator as K
        self.assertEqual(K.srednice(5, 30.0), [30.0, 26.8, 23.6, 20.4, 17.2])
        self.assertEqual(K.srednice(5, 30.0, K.ROWNO, ostatnia=12.0), [30.0, 25.5, 21.0, 16.5, 12.0])
        self.assertEqual(K.srednice(1, 5.0), [5.0])
        with self.assertRaisesRegex(czytniki.BladPliku, "liczba sekcji to 3.*ponad 15,8 mm"):
            K.srednice(5, 12.0)
        self.assertEqual(len(K.srednice(3, 12.0)), 3)           # tyle, ile podal komunikat
        self.assertEqual(len(K.srednice(5, 15.9)), 5)
        for a in ((5, 30.0, K.ROWNO, 1.5, .2, 31.0), (11, 90.0), (2, 4.8)):
            with self.assertRaises(czytniki.BladPliku):
                K.srednice(*a)
        for n in range(1, 11):
            self.assertAlmostEqual(sum(K.dlugosci(n, 6.889, 11.0)), 6.889, 9)

    @staticmethod
    def _w(typ, f, fi, n, rowne=False):
        import kreator as K
        w, lam = K.startowe(typ, f), silnik.C_MHZ / f
        w["fi"] = fi
        L = .23 * lam if typ == "yagi" else K.dlugosc_sekcjonowana(typ, w, "sp")
        if n > 1:
            w["sp"] = list(zip(K.dlugosci(n, L, lam), [fi] * n if rowne else K.srednice(n, fi)))
            if "rdl" in w:
                w["sr"] = list(zip(K.dlugosci(n, w["rdl"], lam), [w["rfi"]] * n if rowne else K.srednice(n, w["rfi"], K.ROWNO, ostatnia=2.0)))
        return w

    def test_rowne_jak_jedna_rura(self):
        """Sekcje o jednakowej srednicy to ta sama antena co jedna rura, w obu silnikach."""
        import kreator as K
        for typ in ("gp", "gp58", "dipol", "jpole", "yagi"):
            Z = []
            for n in (1, 3):
                w = self._w(typ, 27.2, 20.0, n, True)
                if typ == "yagi":
                    w["elementy"] = [(0, 5.4), (1.76, 5.2), (3.7, 4.9)]
                m = K._model(typ, w, 27.2, 270)
                Z.append([silnik.przemiataj(m, 27.2, 27.2, 1, silnik=s)[1][0] for s in ("momwire", "nec2")])
            for a, b, s in zip(*Z, ("momwire", "nec2")):
                self.assertLess(abs(a - b) / abs(a), .01, (typ, s))

    def test_strojenie_i_plik(self):
        """Stroi sie tylko ostatnia sekcja, a zapisany plik ma te same rury i impedancje."""
        import kreator as K
        import wymiary
        for typ in ("gp", "dipol", "yagi"):
            w = self._w(typ, 27.2, 30.0, 4)
            r = K.zaprojektuj(typ, w, 27.2)
            self.assertEqual(r["w"]["sp"], w["sp"])
            self.assertLess(abs(r["z"].imag), .5)
            m = K._model(typ, r["w"], 27.2, r["gest"])
            self.assertLess(abs(silnik.przemiataj(m, 27.2, 27.2, 1, silnik="momwire")[1][0] - r["z"]), .05)
            D = m.pierwotne["druty"]
            for (dl, fi) in w["sp"][1:-1]:
                self.assertTrue(any(abs(math.dist(a, b) - dl) < 1e-5 and abs(q * 2000 - fi) < 1e-3 for a, b, q in D))
            kr, dz = r["czulosc"]
            self.assertEqual(kr, .01)
            self.assertTrue(.5 < dz.imag < 10, dz)
            # okno „Wymiary”: ostatnia sekcja promiennika to jeden wiersz i zmienia dlugosc calej anteny
            e = [e for e in wymiary.elementy(m.pierwotne)[0] if "koniec wolny" in e["nazwa"]][0]
            self.assertEqual(len(e["nr"]), 1 if typ == "gp" else 2)
            q = wymiary.zastosuj(D, m.pierwotne["porty"], False, {"druty": {i: {"dl": e["dl"] + .05} for i in e["nr"]}})
            self.assertAlmostEqual(sum(math.dist(*d[:2]) for d in q) - sum(math.dist(*d[:2]) for d in D), .05 * len(e["nr"]), 6)
            if typ == "gp":
                self.assertEqual([len(x["nr"]) for x in wymiary.elementy(m.pierwotne)[0] if x["nazwa"].startswith("Radiale")], [4] * 4)

    def test_za_krotka(self):
        import kreator as K
        w = dict(K.startowe("gp", 27.2), sp=[(1.3, 20.0), (1.3, 15.0), (0, 10.0)])
        with self.assertRaisesRegex(czytniki.BladPliku, "Promiennik: Sekcja 3 jest za krótka"):
            K.zaprojektuj("gp", w, 27.2)

    def test_okno(self):
        import kreator as K
        import karta_pdf
        import anteny_gui as G
        o, bl = G.Okno([]), []
        o.withdraw()
        o.report_callback_exception = lambda *a: bl.append(a[1])
        try:
            o.okno_kreatora()
            o.okno_sekcji()
            o.v_kr["typ"].set("GP 5/8 fali")
            o._kr_startowe()
            self.assertNotIn("sp", o._kr_dane()["w"])
            o.v_sek["p"]["n"].set("5")
            o._sek_przelicz("p")
            self.assertIn("zbyt cienka", o.op_sek.cget("text"))
            with self.assertRaises(ValueError):
                o._kr_dane()
            o.v_kr["fi"].set("30")
            D = [b.get() for _, b in o.v_sekw["p"][:5]]
            self.assertEqual(D, ["30", "26,8", "23,6", "20,4", "17,2"])
            L = float(o.v_kr["dl"].get().replace(",", "."))
            suma = lambda: sum(float(a.get().replace(",", ".")) for a, _ in o.v_sekw["p"][:5])
            o.v_sekw["p"][0][0].set("2")                          # inna sekcja: suma bez zmian
            self.assertAlmostEqual(suma(), L, 4)
            self.assertAlmostEqual(float(o.v_kr["dl"].get().replace(",", ".")), L, 6)
            o.v_sekw["p"][4][0].set("0,5")                        # ostatnia: zmienia dlugosc calkowita
            self.assertAlmostEqual(float(o.v_kr["dl"].get().replace(",", ".")), suma(), 4)
            o.v_sekw["p"][0][1].set("32")
            self.assertEqual(o.v_kr["fi"].get(), "32")
            o.v_sekw["p"][2][1].set("abc")
            with self.assertRaisesRegex(ValueError, "średnica sekcji 3"):
                o._kr_dane()
            o._sek_przelicz("p")
            self.assertIn("zastąpiono", o.op_sek.cget("text"))
            self.assertEqual(o.v_sekw["p"][2][1].get(), "25,6")
            for typ, _ in K.TYPY:                               # kazdy typ daje poprawne dane i rysunek
                o.v_kr["typ"].set(typ)
                o._kr_startowe()
                o.v_kr["fi"].set("40")
                d = o._kr_dane()
                self.assertEqual(len(d["w"]["sp"]), 5)
                K.sprawdz(d["typ"], d["w"]) if d["typ"] != "jpole" else None
            # karta PDF: lista rur z zakladka zapisana w pliku
            o.v_kr["typ"].set("GP 5/8 fali")
            o._kr_startowe()
            o.v_kr["fi"].set("30")
            d = o._kr_dane()
            with tempfile.TemporaryDirectory() as k:
                p = os.path.join(k, "a.maa")
                with open(p, "w", encoding="cp1250", newline="") as fh:
                    fh.write(K.tekst("gp58", d["w"], 27.2, "t", opis=K.ZAKLADKA.format(120, 50)))
                o.dodaj([p])
                a = o.anteny[0]
                r = silnik.oblicz(a.m, prady=False, dth=5)
                a.wynik, a.podpis = dict(r, **{q: v for q, v in o._wys_wyniku(a, r["h"]).items() if q != "czubek"}), o._podpis(a)
                q = o._pdf_dane(a)
                t = " ".join(q["materialy"])
                self.assertIn("średnica 26,8 mm: 1 szt. po 1,498 m (w tym zakładka 120 mm)", t)
                self.assertIn("średnica 30 mm: 1 szt. po 1,378 m", t)
                karta_pdf.zapisz(os.path.join(k, "a.pdf"), q)
            self.assertEqual(bl, [])
        finally:
            o.zamknij()


class WysokoscWKreatorze(unittest.TestCase):
    """0.4.8 wydanie 2: przy wybranej ziemi kreator liczyl antene zawsze na 0 m."""
    def test_ziemia(self):
        import kreator as K
        for typ in ("gp", "gp58", "dipol", "jpole", "yagi"):
            for z, zs in ((2, "mininec"), (1, "idealna")):
                Z = []
                for h in (4.0, 15.0):
                    w = SekcjeRur._w(typ, 27.2, 30.0 if typ != "jpole" else 20.0, 3)
                    if typ == "yagi":
                        w["elementy"] = [(0, 5.5), (1.76, 5.28), (3.7, 5.0)]
                    r = K.zaprojektuj(typ, w, 27.2, stroj=False, ziemia=z, h=h)
                    m = K._model(typ, r["w"], 27.2, r["gest"], ziemia=z, h=h)
                    self.assertEqual((m.wysokosc, m.ziemia), (h, zs))
                    q = silnik.przemiataj(m, 27.2, 27.2, 1, h=h, silnik="momwire")[1][0]
                    self.assertLess(abs(q - r["z"]), 1e-6 * abs(q), (typ, z, h))
                    Z.append(r["z"])
                self.assertGreater(abs(Z[0] - Z[1]), .05, typ)             # wysokosc ma wplyw

    def test_plik_z_wolnej_przestrzeni(self):
        """Wysokosc zapisana dla wolnej przestrzeni dziala po wybraniu ziemi w glownym oknie."""
        import anteny_gui as G
        import kreator as K
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.maa")
            with open(p, "w", encoding="cp1250", newline="") as fh:
                fh.write(K.tekst("gp58", K.startowe("gp58", 27.2), 27.2, "t", h=15.0))
            o = G.Okno([p])
            try:
                o.withdraw()
                for n, z in G.ZIEMIE:
                    o.v_z.set(n)
                    q = o._parametry(o.anteny[0])
                    self.assertEqual(q["h"], 0.0 if z in (None, "wolna") else 15.0)
                q.pop("silnik"), q.pop("zmiany")
                self.assertGreater(silnik.oblicz(o.anteny[0].m, prady=False, dth=5, dph=10, **q)["Z"][0].real, 1)
            finally:
                o.zamknij()


class PasmoIDopasowanie(unittest.TestCase):
    """0.4.8 wydanie 3: pasmo pracy, kursor w oknie dopasowania, antena z ukladem na karcie SWR."""
    def test_pasmo_wzor(self):
        """Szeregowy obwod RLC, R = 50 om: SWR = 2 przy |X| = 50/sqrt(2), brzegi ze wzoru."""
        from narzedzia_gui import odczyt_pasma, opis_pasma
        L, f0 = 2e-6, 27.2
        C = 1 / ((2e6 * np.pi * f0) ** 2 * L)
        z = lambda f: 50 + 1j * (2e6 * np.pi * f * L - 1 / (2e6 * np.pi * f * C))
        f = np.linspace(24, 31, 701)
        q = odczyt_pasma(f, z(f), 50.0, 2.0)
        k = 50 / 2 ** .5 / (2e6 * np.pi * L) / 2
        for b, w in zip(q["pasmo"], (np.hypot(f0, k) - k, np.hypot(f0, k) + k)):
            self.assertAlmostEqual(b, w, 3)
        self.assertAlmostEqual(q["f"], f0, 6)
        self.assertEqual((q["pasmo"][2:], q["inne"]), ((False, False), 0))
        f = np.linspace(27, 27.4, 41)
        q = odczyt_pasma(f, z(f), 50.0, 2.0)
        self.assertEqual(q["pasmo"][2:], (True, True))
        self.assertTrue(opis_pasma(q["pasmo"])[0].startswith("< ") and opis_pasma(q["pasmo"])[1].startswith("ponad"))
        self.assertIsNone(odczyt_pasma(f, z(f) + 200, 50.0, 2.0)["pasmo"])
        self.assertEqual(odczyt_pasma(np.arange(5.), np.array([50, 500, 50, 500, 50.]), 50, 2)["inne"], 2)
        self.assertEqual(odczyt_pasma(np.arange(3.), np.array([-55, 90, -60.]), 50, 2)["i"], 1)       # ujemne Rs to nie dopasowanie

    def test_okno(self):
        import time
        from types import SimpleNamespace as NS
        import anteny_gui as G
        import dopasowanie as D
        o, bl = G.Okno([os.path.join(PRZ, "02_piec_osmych_27.2.maa")]), []
        o.withdraw()
        o.report_callback_exception = lambda *a: bl.append(a[1])

        def czekaj():
            t = time.time()
            o.update()
            while (o.zadania or o._pas) and time.time() - t < 60:
                o.update()
                time.sleep(.02)
            self.assertFalse(o.zadania or o._pas)
            for _ in range(10):
                o.update()
        try:
            o.okno_dopasowania()
            o.licz_pasmo(True)
            self.assertIn("Najpierw", o.stan.cget("text"))
            o.dop_przenies()
            self.assertIn("Najpierw", o.stan.cget("text"))
            o.oblicz()
            czekaj()
            o.tab_dop.selection_set("0")
            o.update()
            self.assertEqual(str(o.b_dpr.cget("state")), "disabled")
            o.tab_dop.selection_set("1")
            o.update()
            o.licz_pasmo(True)
            czekaj()
            b = o._dop_w[1][6]
            self.assertFalse(b[2] or b[3])
            self.assertEqual(o.v_fn.get(), "201")
            self.assertIn("Najmniejszy SWR", o.op_dw.cget("text"))
            # brzegi pasma policzone jeszcze raz wprost silnikiem
            a = o.anteny[0]
            for f in b[:2]:
                z = silnik.przemiataj(a.m, f, f, 1, f_kor=27.2)[1][0]
                self.assertAlmostEqual(float(silnik.swr(D.przenies(o._dop_w[1][1], z, f, 200)[-1], 50)), 2, 2)
            # kursor
            ramki = []
            o._ramka = lambda c, f, nap, gdzie: ramki.append(nap)
            x = o._dop_os[0]
            o._dop_tlo = o.pl_dop.copy_from_bbox(o.fig_dop.bbox)
            n = len(x.lines)
            o._dop_kursor(NS(inaxes=x, xdata=27.2, x=100, y=50))
            self.assertEqual([len(r) for r in ramki], [3])
            self.assertRegex(ramki[0][0][0], "27,(19|20)")
            self.assertEqual(len(x.lines), n)
            o._dop_kursor(NS(inaxes=None, xdata=None, x=0, y=0))
            self.assertEqual(len(ramki), 1)
            # przeniesienie
            o.dop_przenies()
            czekaj()
            self.assertEqual(o._karta(), "swr")
            self.assertEqual([q.nazwa[:6] for q in o._swr_dane()], ["02_pie", "[dop.]"])
            d = a.dsw
            for f, z, w in list(zip(d.swr[0], a.swr[1], d.swr[1]))[::40]:
                self.assertLess(abs(D.przenies(d.uklad, z, f, 200)[-1] - w), 1e-9)
            self.assertEqual(len(o.tab_pas.get_children()), 2)
            self.assertEqual(len(o._swr_odczyt(27.2)), 2)
            self.assertIn("model z dopasowaniem", "\n".join(o._csv_swr()))
            o.karty.select(list(o.fig).index("smith"))
            o.update()
            o.rysuj()
            o.v_kd.set("20")                    # kabel dziala na wejsciu ukladu, nie na zaciskach anteny
            o.v_msc.set(G.MSC[1])
            k = o._kabel()
            self.assertLess(abs(o._krzywa(d)[1][5] - kabel.przy_nadajniku(complex(d.swr[1][5]), float(d.swr[0][5]), k)), 1e-9)
            o.v_kd.set("")
            o.v_msc.set(G.MSC[0])
            o.karty.select(list(o.fig).index("swr"))
            o.v_dbez.set(False)
            o.rysuj()
            self.assertEqual(o._swr_dane(), [d])
            o.v_prog.set("1,5")
            o.licz_pasmo()
            czekaj()
            p = o.tab_pas.item(o.tab_pas.get_children()[0], "values")
            self.assertNotIn("<", p[4])
            self.assertIn("SWR do 1,5", o.stan.cget("text"))
            o.licz_pasmo()
            o.przerwij()
            self.assertIsNone(o._pas)
            o.v_prog.set("x")
            o.rysuj()
            self.assertIn("Pasmo dla SWR do", o.stan.cget("text"))
            o.licz_pasmo()
            self.assertFalse(o.zadania)
            o.v_prog.set("2")
            o.dop_usun()
            self.assertIsNone(a.dsw)
            self.assertEqual(str(o.b_udop.cget("state")), "disabled")
            self.assertEqual(bl, [])
        finally:
            o.zamknij()


class SzukaniePasma(unittest.TestCase):
    def test_granice(self):
        import time
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "01_pol_fali_27.2.maa")])
        o.withdraw()
        try:
            for prog, t in (("2", "nie obejmuje częstotliwości anteny"), ("1,01", "brak, najmniejszy SWR")):
                o.v_prog.set(prog)
                o.licz_pasmo()
                k = time.time()
                while (o.zadania or o._pas) and time.time() - k < 80:
                    o.update()
                    time.sleep(.02)
                self.assertIsNone(o._pas)
                self.assertIn(t, o.stan.cget("text"))
        finally:
            o.zamknij()


class DrutNaZiemi(unittest.TestCase):
    """0.4.7 wydanie 2: radiale na z = 0 nad ziemia. Wczesniej komunikat mylnie winil podzial na segmenty."""
    def test_komunikat(self):
        import kreator as K
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.maa")
            with open(p, "w", encoding="cp1250", newline="") as fh:
                fh.write(K.tekst("gp58", K.startowe("gp58", 27.2), 27.2, "t"))
            for s in silnik.SILNIKI:
                for z in silnik.ZIEMIE:
                    for h in (0.0, 1e-5):
                        if z == "wolna":
                            continue
                        for rodzaj, par in (("char", dict(prady=False)), ("swr", dict(f1=27.0, f2=27.4, n=2))):
                            stan, t = silnik.zadanie(rodzaj, p, 30, dict(par, ziemia=z, h=h, silnik=s))
                            self.assertEqual(stan, "blad")
                            self.assertIn("leży na powierzchni ziemi", t)
                            self.assertIn("razem takich drutów: 4", t)
                self.assertEqual(silnik.zadanie("char", p, 30, dict(ziemia="wolna", h=0.0, silnik=s, prady=False, dth=5, dph=10))[0], "ok")
                self.assertEqual(silnik.zadanie("char", p, 30, dict(ziemia="idealna", h=1.0, silnik=s, prady=False, dth=5, dph=10))[0], "ok")

    def test_koniec_moze_dotykac(self):
        """Pionowy unipol stojacy na ziemi i drut ukosny od ziemi licza sie jak dotad."""
        for x in (0, 3):
            m = z_tekstu(f"CE\nGW 1 15 0 0 0 {x} 0 2.5 .005\nGE 1\nGN 1\nEX 0 1 1 0 1 0\nFR 0 1 0 0 27.2 0\nEN\n")
            for s in silnik.SILNIKI:
                self.assertGreater(silnik.oblicz(m, prady=False, silnik=s, dth=5, dph=10)["Z"][0].real, 1)

    def test_kreator_przypomina(self):
        import anteny_gui as G
        import kreator as K
        o = G.Okno([])
        try:
            o.withdraw()
            o.okno_kreatora()
            for z, h, jest in ((K.ZIEMIE_K[0][0], "0", True), (K.ZIEMIE_K[0][0], "15", False), (K.ZIEMIE_K[1][0], "15", False)):
                o.v_kr["ziemia"].set(z)
                o.v_kr["h"].set(h)
                d = o._kr_dane()
                o._kr_gotowe(dict(d, z0=50.0), [dict(w=d["w"], z=50 + 0j, gest=270, nec2=None, cewka=0.0, uwagi=[])], None)
                self.assertEqual("punkt zasilania na [m]" in o.txt_kr.get("1.0", "end"), jest)
                self.assertEqual("15 m jest zapisana" in o.txt_kr.get("1.0", "end"), z == K.ZIEMIE_K[0][0] and h == "15")
                self.assertEqual(str(o.e_krh.cget("state")), "normal")
            self.assertIn("punkt zasilania na [m]", [n for n, _ in G.WYS])
        finally:
            o.zamknij()


class CewkaWKarcie(unittest.TestCase):
    def test_opis(self):
        import anteny_gui as G
        o = G.Okno([])
        try:
            o.withdraw()
            q = czytniki.Obciazenie(0, 1, None, "", dict(typ="M", L=1.531e-6, C=0.0, Q=200))
            self.assertIn("Nawiń 5,8 zwoju", o._cewka_opis(q, 27.2)[0])
            self.assertEqual(o._cewka_opis(czytniki.Obciazenie(0, 1, None, "", dict(typ="M", L=1e-6, C=1e-11, Q=0)), 27.2), [])
            self.assertEqual(o._cewka_opis(czytniki.Obciazenie(0, 1, None, "", None), 27.2), [])
        finally:
            o.zamknij()


class Wiarygodnosc(unittest.TestCase):
    """0.4.9: ocena zbieznosci, kontrola segmentow i wynik niekompletny."""
    DIP = "CM t\nCE\nGW 1 21 0 0 -2.6 0 0 2.6 .005\nGE 0\n%sGN -1\nEX 0 1 11 0 1 0\nFR 0 1 0 0 27.2 0\nRP 0 91 1 1000 0 0 1 1\nEN\n"

    @staticmethod
    def poziomy(Z, G=None, agt=None, seg=None):
        n = len(Z)
        return dict(f=27.0, poziomy=[dict(Z=[z], max=g, agt=a, seg=s, rez=None) for z, g, a, s in
                                     zip(Z, G or [2.0] * n, agt or [1.0] * n, seg or [50 * 2 ** i for i in range(n)])])

    def ocena(self, *a, **k):
        return silnik.ocena_zbieznosci(self.poziomy(*a, **k))["status"]

    def test_statusy(self):
        self.assertEqual(self.ocena([50 + 0j, 50.5 + 0j, 50.6 + 0j]), "zbieżny")
        self.assertEqual(self.ocena([50 + 0j, 60 + 0j, 60.5 + 0j]), "częściowo zbieżny")         # ustala sie pozniej
        self.assertEqual(self.ocena([50 + 0j, 60 + 0j, 70 + 0j]), "częściowo zbieżny")           # zysk staly
        self.assertEqual(self.ocena([50 + 0j, 60 + 0j, 70 + 0j], G=[2, 2.3, 2.6]), "niezbieżny")
        self.assertEqual(self.ocena([50 + 0j]), "nieoceniony")
        self.assertEqual(self.ocena([50 + 0j, 50 + 0j]), "nieoceniony")
        self.assertEqual(self.ocena([50 + 0j, 70 + 0j]), "częściowo zbieżny")

    def test_brak_falszywego_uspokojenia(self):
        z = [50 + 0j] * 3
        self.assertEqual(self.ocena(z, seg=[82, 126, 142]), "nieoceniony")                       # za waski zakres podzialow
        self.assertEqual(self.ocena(z, agt=[0.9, 1.0, 1.0]), "częściowo zbieżny")
        self.assertEqual(self.ocena(z, agt=[1.0, 1.0, None]), "częściowo zbieżny")

    def test_prosty_dipol_jest_zbiezny(self):
        for s in ("nec2", "momwire"):
            q = silnik.zbieznosc(z_tekstu(self.DIP % ""), silnik=s)
            self.assertEqual([p["gest"] for p in q["poziomy"]], ["x1", "x3", "x5"])
            self.assertEqual(silnik.ocena_zbieznosci(q)["status"], "zbieżny", s)
            self.assertLess(abs(q["poziomy"][-1]["agt"] - 1), .01)

    def test_przesuniecie_rezonansu(self):
        """Szacunek z nachylenia reaktancji zgadza sie z rezonansem znalezionym przemiataniem."""
        m = z_tekstu((self.DIP % "").replace("27.2", "27.9"))
        q = silnik.zbieznosc(m)
        fs, z = silnik.przemiataj(m, 27, 29, 81)
        f0 = float(np.interp(0, z.imag, fs))
        self.assertLess(abs(f0 - 27.9 - q["poziomy"][0]["rez"]), .02)

    def test_zageszczanie_jest_monotoniczne(self):
        m = z_tekstu((self.DIP % "").replace(" .005", " .03"))      # segment 0,248 m = 8,3 promienia: x5 niemozliwe, x3 tak
        self.assertEqual([czytniki.zagesc(m, k)[1] for k in (1, 3, 5)], [21, 63, 63])

    def test_podzial(self):
        m = z_tekstu(self.DIP % "")
        q = czytniki.podzial(m, 27.2)
        self.assertAlmostEqual(q["da"][0], 5.2 / 21 / .005, 6)
        self.assertAlmostEqual(q["dl_max"][0], 5.2 / 21 * 27.2 / 299.792458, 6)
        self.assertEqual((q["seg"], q["krotkie"], q["zrodla"]), (21, 0, []))
        q = czytniki.podzial(czytniki.wczytaj(os.path.join(PRZ, "02_piec_osmych_27.2.maa")), 27.2)
        self.assertTrue(any("węźle" in x for x in q["zrodla"]))

    def test_powody_dwoch_silnikow(self):
        r = silnik.oblicz(z_tekstu(self.DIP % ""), prady=False)
        self.assertEqual(silnik.powody_dwoch(r), [])
        r = silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, "07_2x5-8_kolinearna.maa")), prady=False)
        self.assertIn("skok średnicy rur", silnik.powody_dwoch(r))

    def test_niekompletny(self):
        for k in ("LD 6 1 5 5 100 1e-6 1e-11\n", "LD 7 1 0 0 2.3 .006\n"):
            m = z_tekstu(self.DIP % k)
            self.assertEqual(len(m.niepelny), 1, k)
            self.assertIn(m.niepelny[0], m.ostrzezenia)
        self.assertEqual(z_tekstu(self.DIP % "LD 5 1 0 0 3e7\n").niepelny, [])
        for n in os.listdir(PRZ):
            if n.endswith((".maa", ".nec", ".ez")):
                self.assertEqual(czytniki.wczytaj(os.path.join(PRZ, n)).niepelny, [], n)
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.nec")
            with open(p, "w") as fh:
                fh.write(self.DIP % "LD 7 1 0 0 2.3 .006\n")
            self.assertEqual(len(czytniki.wczytaj(p, "x3").niepelny), 1)
            q = os.path.join(k, "b.nec")
            self.assertTrue(czytniki.zapisz_nec(czytniki.wczytaj(p), q))
            with open(q, encoding="utf-8") as fh:
                self.assertIn("NIEKOMPLETNY", fh.read())

    def test_krzyzyk_nie_jest_zgadywany(self):
        with self.assertRaises(czytniki.BladPliku) as e:
            z_tekstu("SY L=#.4\n" + self.DIP % "")
        self.assertIn("AWG", str(e.exception))


class OknoWiarygodnosc(unittest.TestCase):
    """0.4.9: zgoda na model niekompletny, znak na wykresach, propozycja drugiego silnika, zapis danych."""
    def setUp(self):
        import anteny_gui as G
        self.G, self.k = G, tempfile.TemporaryDirectory()
        self.p = os.path.join(self.k.name, "izol.nec")
        with open(self.p, "w") as fh:
            fh.write(Wiarygodnosc.DIP % "LD 7 1 0 0 2.3 .006\n")
        self.pyt, self.odp, self._ask, self._sav = [], True, G.messagebox.askyesno, G.filedialog.asksaveasfilename
        G.messagebox.askyesno = lambda t, x, **k: (self.pyt.append(x), self.odp)[1]
        self.o = G.Okno([self.p])
        self.o.withdraw()

    def tearDown(self):
        self.G.messagebox.askyesno, self.G.filedialog.asksaveasfilename = self._ask, self._sav
        self.o.zamknij()
        self.k.cleanup()

    czekaj = lambda self: Okno.czekaj(self)

    def znak(self, k):
        return any(t.get_text() == "WYNIK NIEKOMPLETNY" for t in self.o.fig[k].texts)

    def test_odmowa(self):
        self.odp = False
        self.o.oblicz()
        self.czekaj()
        a = self.o.anteny[0]
        self.assertEqual((len(self.pyt), a.wynik), (1, None))
        self.assertIn("izolacja", self.pyt[0])
        self.assertIn("Nie policzono", a.blad)
        self.o.licz_swr()
        self.czekaj()
        self.assertIsNone(a.swr)

    def test_zgoda_i_znaki(self):
        o = self.o
        o.oblicz()
        self.czekaj()
        o.v_fn.set("5")
        o.licz_swr()
        self.czekaj()
        self.assertEqual(len(self.pyt), 1)                  # o te sama antene pyta raz
        for i, k in enumerate(o.fig):
            o.karty.select(i)
            o.rysuj()
            self.assertEqual(self.znak(k), k != "geo", k)
        o.karty.select(len(o.fig))
        o.rysuj()
        t = o.txt.get("1.0", "end")
        for x in ("WYNIK NIEKOMPLETNY", "OCENA WYNIKU", "KONTROLA OBLICZEŃ", "SHA-256", "PyNEC 2."):
            self.assertIn(x, t)
        self.assertTrue(o.anteny[0].nazwa.startswith("[niepełny] "))
        self.assertIn(";tak;AntenyNEC 0.4.9_RC2;", o._csv_swr()[1])
        self.assertIn(";tak;AntenyNEC 0.4.9_RC2;", o._csv_prady()[1])
        self.assertEqual(o._csv_swr()[0].count(";"), o._csv_swr()[1].count(";"))
        self.assertEqual(o._csv_prady()[0].count(";"), o._csv_prady()[1].count(";"))
        import hashlib
        c, d = os.path.join(self.k.name, "c.csv"), os.path.join(self.k.name, "d.txt")
        o.karty.select(0)
        self.G.filedialog.asksaveasfilename = lambda **k: c
        o.zapisz_csv()
        with open(c, encoding="utf-8-sig") as fh:
            w = fh.read().split("\n")
        self.assertEqual(w[0].count(";"), w[1].count(";"))
        with open(self.p, "rb") as fh:
            self.assertIn(hashlib.sha256(fh.read()).hexdigest(), w[1])
        self.G.filedialog.asksaveasfilename = lambda **k: d
        o.zapisz_opis()
        with open(d, encoding="utf-8-sig") as fh:
            self.assertIn("KONTROLA OBLICZEŃ", fh.read())

    def test_propozycja_i_zbieznosc(self):
        o = self.o
        o.lista.selection_set("0")
        o.usun()
        o.dodaj([os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        o.oblicz()
        self.czekaj()
        self.assertTrue(o.b_oba.winfo_manager())
        self.assertIn("drugim silnikiem", o.stan.cget("text"))
        self.assertEqual(o.v_sil.get(), "NEC2")             # program sam niczego nie przelacza
        o.licz_zbieznosc()
        self.czekaj()
        t = o.txt.get("1.0", "end")
        self.assertIn("TEST ZBIEŻNOŚCI, silnik NEC2: CZĘŚCIOWO ZBIEŻNY", t)
        self.assertIn("Rezonans przesunął się", t)
        o.b_oba.invoke()
        self.czekaj()
        self.assertFalse(o.b_oba.winfo_manager())
        self.assertIsNotNone(o.anteny[0].drugi.wynik)
        self.assertEqual(self.pyt, [])


class UszkodzonePliki(unittest.TestCase):
    """0.4.9_RC: zly plik konczy sie zrozumialym BladPliku, a nie zawieszeniem ani wyjatkiem Pythona."""
    MAA = "t\n*\n27.2\n***Wires***\n1\n0,0,0,0,0,5,%s,-1\n***Source***\n1,0\nw1c,0,1\n***Load***\n0,1\n***Segmentation***\n800,80,2,2\n***G/H/M/R/AzEl/X***\n0,0,0,50,0,0,0\n"

    def zly(self, tekst, roz=".nec", g=90):
        import time
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a" + roz)
            with open(p, "w") as fh:
                fh.write(tekst)
            t = time.time()
            with self.assertRaises(czytniki.BladPliku) as e:
                pomiar.wczytaj(p) if roz == ".s1p" else czytniki.wczytaj(p, g)
            self.assertLess(time.time() - t, 5)
        return str(e.exception)

    def test_za_duzy_model(self):
        for w in ("GW 1 999999999 0 0 0 0 0 5 .01\n", "GA 1 999999999 1 0 90 .01\n", "GH 1 999999999 1 5 1 1 1 1 .01\n",
                  "GW 1 9 0 0 0 0 0 5 .01\nGM 0 999999999 0 0 0 1 0 0\n", "GW 1 9 0 0 0 0 0 5 .01\nGR 0 999999999\n",
                  "GW 1 9 0 0 0 0 0 5 .01\n" + "GX 0 111\n" * 12):
            self.assertIn("segment", self.zly(w + "GE 0\nEN\n"), w)
        self.zly("GW 1 9 0 0 0 0 0 5 .01\nGE 0\nFR 0 999999999 0 0 27 1\nEN\n")
        for g in (90, "mmana"):
            self.zly((self.MAA % ".01").replace("0,0,5", "0,0,1e12"), ".maa", g)
            self.zly((self.MAA % ".01").replace(",-1\n", ",999999999\n"), ".maa", g)

    def test_nieprawidlowe_liczby(self):
        for w in ("GW 1 9 0 0 1e999 0 0 5 .01\n", "SY A=(-8)^0.5\nGW 1 9 0 0 A 0 0 5 .01\n", "SY A=1/0\nGW 1 9 0 0 A 0 0 5 .01\n", "GW 1 9 0 0 0 0 0 5 1e-300\n"):
            self.zly(w + "GE 0\nEX 0 1 5 0 1\nFR 0 1 0 0 27\nEN\n")
        self.zly(self.MAA % "nan", ".maa")
        self.zly((self.MAA % ".01").replace("0,0,5", "0,0,inf"), ".maa")
        self.zly((self.MAA % ".01").replace("0,0,5", "0,0,0"), ".maa")         # jedyny drut ma dlugosc 0
        self.zly("t\n*\n27\n***Wires***", ".maa")                           # urwany plik
        self.zly("# MHz S RI R nan\n27 0 0\n", ".s1p")
        self.zly("[Reference] abc\n27 0 0\n", ".s1p")

    def test_poprawny_plik_bez_zmian(self):
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.maa")
            with open(p, "w") as fh:
                fh.write(self.MAA % ".01")
            self.assertEqual(czytniki.wczytaj(p).druty[0].dl, 5)


class WersjaTestowa(unittest.TestCase):
    """0.4.9_RC: data waznosci i zgloszenie bledu."""
    def setUp(self):
        import datetime
        import anteny_gui as G
        self.D, self.G = datetime.date, G
        self.stare = waznosc.WAZNA_DO, waznosc.dzis, G.messagebox.showinfo
        waznosc.WAZNA_DO, self.info = self.D(2027, 4, 30), []
        G.messagebox.showinfo = lambda t, x="", **k: self.info.append((t, x))

    def tearDown(self):
        waznosc.WAZNA_DO, waznosc.dzis, self.G.messagebox.showinfo = self.stare

    def dzien(self, *d):
        waznosc.dzis = lambda: self.D(*d)

    def test_data_w_programie(self):
        self.assertEqual(DATA_RC, self.D(2027, 4, 30))
        for n in ("CZYTAJ_TO.txt", "pomoc.txt"):
            with open(os.path.join(os.path.dirname(PRZ), n), encoding="utf-8-sig") as fh:
                t = fh.read()
                self.assertIn("30.04.2027", t, n)
                self.assertIn(waznosc.ADRES_ZGLOSZEN, t, n)

    def test_pierwsze_uruchomienie(self):
        """0.4.9_RC2: przyklady pod reka, okno miesci sie na malym ekranie, wersje bibliotek maja gorna granice."""
        o = self.G.Okno([])
        o.withdraw()
        try:
            self.assertEqual(os.path.normcase(o._folder_anten()), os.path.normcase(PRZ))
            o.folder = TU
            self.assertEqual(o._folder_anten(), TU)
        finally:
            o.zamknij()
        try:
            self.G.Okno.winfo_screenwidth, self.G.Okno.winfo_screenheight = lambda s: 1024, lambda s: 768
            o = self.G.Okno([])
            o.update()
            self.assertLessEqual(o.winfo_height() + 61, 768 - 48)        # ramka, menu i pasek zadan
            o.zamknij()
        finally:
            del self.G.Okno.winfo_screenwidth, self.G.Okno.winfo_screenheight
        with open(os.path.join(os.path.dirname(TU), "requirements.txt")) as fh:
            w = [x for x in fh.read().split("\n") if x and x[0] != "#"]
        self.assertTrue(all("==" in x or "<=" in x for x in w), w)

    def test_terminy(self):
        for d, n, kon, jest in (((2027, 4, 16), 15, False, False), ((2027, 4, 17), 14, False, True), ((2027, 4, 30), 1, False, True), ((2027, 5, 1), 0, True, True), ((2030, 1, 1), None, True, True)):
            self.dzien(*d)
            if n is not None:
                self.assertEqual(waznosc.zostalo(), n)
            self.assertEqual((waznosc.wygasla(), waznosc.komunikat() is not None), (kon, jest), d)
        waznosc.WAZNA_DO = None                 # wersja oficjalna
        self.assertEqual((waznosc.zostalo(), waznosc.wygasla(), waznosc.komunikat()), (None, False, None))

    def test_po_terminie(self):
        """Nic nie liczy, ale pliki sie otwieraja i zapisuja. Dzien wczesniej wszystko dziala."""
        self.dzien(2027, 5, 1)
        o = self.G.Okno([os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        o.withdraw()
        try:
            self.assertEqual(len(o.anteny), 1)
            for fn in (o.oblicz, o.licz_swr, o.licz_zbieznosc, o.licz_wzorzec, o.policz_oboma, o.licz_pasmo):
                fn()
                self.assertEqual((o.zadania, o.pula, o._pas), ({}, None, None), fn.__name__)
            wyn = []
            self.assertFalse(o._w_tle([("kreator", "", 0, {})], lambda w, b: wyn.append((w, b))))
            self.assertIn("30.04.2027", wyn[0][1])
            self.assertEqual(len(self.info), 7)
            self.assertIn("nietknięte", self.info[0][1])
            o.okno_wymiary()
            o.lista.selection_set("0")
            o.update()
            o.stroj()
            self.assertIsNone(o.pula)
            with tempfile.TemporaryDirectory() as k:
                self.assertIsNotNone(czytniki.zapisz_nec(o.anteny[0].m, os.path.join(k, "a.nec")))
            self.dzien(2027, 4, 30)
            o.oblicz()
            Okno.czekaj(types.SimpleNamespace(o=o))
            self.assertIsNotNone(o.anteny[0].wynik)
        finally:
            o.zamknij()

    def test_zgloszenie(self):
        self.dzien(2027, 1, 1)
        dom, sch = os.path.expanduser("~"), []
        o = self.G.Okno([os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        o.withdraw()
        zap, o.clipboard_append = self.G.filedialog.asksaveasfilename, sch.append
        try:
            o.oblicz()
            Okno.czekaj(types.SimpleNamespace(o=o))
            try:
                raise RuntimeError("proba " + os.path.join(dom, "x"))
            except RuntimeError as e:
                import contextlib
                import io
                with contextlib.redirect_stderr(io.StringIO()):
                    o._wyjatek(type(e), e, e.__traceback__)
            o._stan("Zły wpis", True)
            o.okno_zgloszenia()
            o.t_opis.insert("end", "Opis żółty")
            o.update()
            self.assertIn("Opis żółty", o.t_zgl.get("1.0", "end"))       # podglad odswieza sie sam
            t = o.tresc_zgloszenia(o.t_opis.get("1.0", "end"))
            for x in ("Opis żółty", "ei6kd@yahoo.ie", "AntenyNEC 0.4.9_RC2", "GP_5-8_4nec2_symbole.nec", "RuntimeError", "Zły wpis", "wynik NEC2", "PyNEC 2."):
                self.assertIn(x, t)
            for x in (dom, dom.replace("\\", "/"), os.path.basename(dom)):         # bez folderow i nazwy uzytkownika
                self.assertNotIn(x.lower(), t.lower().replace(waznosc.ADRES_ZGLOSZEN, ""))      # adres autora moze zawierac te sama nazwe
            self.assertNotIn("TREŚĆ PLIKU", t)
            o.lista.selection_set("0")
            o.v_zgl_m.set(True)
            o.b_zgl[1].invoke()
            self.assertIn("TREŚĆ PLIKU", sch[0])
            self.assertIn("GW", sch[0])
            with tempfile.TemporaryDirectory() as k:
                p = os.path.join(k, "z.txt")
                self.G.filedialog.asksaveasfilename = lambda **q: p
                o.b_zgl[0].invoke()
                with open(p, encoding="utf-8-sig") as fh:
                    self.assertIn("Opis żółty", fh.read())
        finally:
            self.G.filedialog.asksaveasfilename = zap
            o.zamknij()


class Okno(unittest.TestCase):
    """Zachowanie okna: zolty pasek, korekcja srednic na wykresie SWR, awaria silnika."""
    def setUp(self):
        import anteny_gui as G
        self.G = G
        self.o = G.Okno([os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        self.o.withdraw()

    def tearDown(self):
        self.o.zamknij()

    def czekaj(self):
        import time
        t = time.time()
        while self.o.zadania or time.time() - t < 0.2:
            self.o.update()
            time.sleep(0.01)

    def pasek(self):
        return bool(self.o.baner.winfo_manager())

    def test_pasek_znika_po_oblicz(self):
        o = self.o
        o.oblicz()
        self.czekaj()
        o.karty.select(3)
        o.v_fn.set("3")
        o.licz_swr()
        self.czekaj()
        self.assertFalse(self.pasek())
        for k in (0, 3):
            o.karty.select(k)
            o.v_z.set("idealna" if k else "rzeczywista (jak MMANA)")
            self.czekaj()
            self.assertTrue(self.pasek())
            o.oblicz()
            self.czekaj()
            for i in range(o.karty.index("end")):
                o.karty.select(i)
                self.czekaj()
                self.assertFalse(self.pasek(), (k, i))
            self.assertEqual(o.anteny[0].war_swr["ziemia"], o.anteny[0].wynik["ziemia"])

    def test_pion_pokazuje_cale_krzywe(self):
        o = self.o
        o.dodaj([os.path.join(PRZ, "02_piec_osmych_27.2.maa")])
        for z in ("wolna przestrzeń", "rzeczywista (jak MMANA)"):
            o.v_z.set(z)
            o.oblicz()
            self.czekaj()
            o.karty.select(1)
            self.czekaj()
            for j in ("dBi", "dBd"):
                o.v_jedn.set(j)
                o.rysuj()
                x = o.fig["pion"].axes[0]
                lo, hi = x.get_ylim()
                for a, k in zip(o.anteny, [q for q in x.lines if len(q.get_xdata()) > 10]):
                    y = k.get_ydata()
                    wz = silnik.zysk_w(a.wynik, k.get_xdata(), a.wynik["azym"]) - o._off()
                    self.assertTrue(np.allclose(y, wz))         # dane bez ucinania
                    self.assertLessEqual(y.max(), hi)
                    self.assertFalse(((y < lo) & (y > y.max() - 55)).any())     # poza skala tylko teoretyczne zera
        o.v_pmin.set("-125")
        o._pion_pole()
        self.assertEqual(o.fig["pion"].axes[0].get_ylim()[0], -125)
        self.assertNotIn("Poza skalą", o.info_pi.cget("text"))
        o._pion_calosc()
        self.assertGreater(o.fig["pion"].axes[0].get_ylim()[0], -65)

    def test_kursor_pion(self):
        o = self.o
        o.oblicz()
        self.czekaj()
        o.karty.select(1)
        r = o.anteny[0].wynik
        i = 60                          # policzony kat: odczyt musi byc rowny wartosci z siatki
        j = int(round(r["azym"] / r["dph"]))
        a, az, g = o._pion_odczyt(90 - r["th"][i])[0]
        self.assertAlmostEqual(g, 10 * np.log10(r["gv"][i, j] + r["gh"][i, j]), 6)

    def test_geometria_wybor_anten(self):
        o = self.o
        o.dodaj([os.path.join(PRZ, "02_piec_osmych_27.2.maa"), os.path.join(PRZ, "01_pol_fali_27.2.maa")])
        o.karty.select(2)
        self.czekaj()
        f = o.fig["geo"]
        self.assertEqual(len(f.axes), 3)
        self.assertEqual(len({round(float(np.ptp(x.get_zlim())), 6) for x in f.axes}), 1)      # wspolna skala
        o.anteny[1].widoczna = False
        o.rysuj()
        self.assertEqual(len(f.axes), 2)
        o.cb_geo.current(1)
        o._geo_wybor()
        self.assertEqual(len(f.axes), 1)
        o.cb_geo.current(3)             # druga antena z listy, choc bez zaznaczenia
        o._geo_wybor()
        self.assertIs(o.wybrana(), o.anteny[1])
        self.assertEqual(len([q for q in f.axes[0].lines if len(q.get_xdata())]), len(o.anteny[1].m.druty))

    def test_pasek_znika_po_usunieciu(self):
        self.o.oblicz()
        self.czekaj()
        self.o.v_z.set("idealna")
        self.assertTrue(self.pasek())
        self.o.usun()
        self.assertFalse(self.pasek())

    def test_wyjscie_z_pola_kata_nic_nie_zmienia(self):
        o = self.o
        o.oblicz()
        self.czekaj()
        o._wpis(o.v_els, o.v_el, -90, 90)
        o._wpis(o.v_azs, o.v_az, 0, 359)
        self.assertTrue(o.v_auto.get())

    def test_korekcja_srednic_nie_zalezy_od_zakresu_SWR(self):
        rury = ((-5.0, -2.5, .008), (-2.5, 2.5, .0125), (2.5, 5.0, .008))
        t = "CE\n" + "".join(f"GW {i} {n} {a} 0 0 {b} 0 0 {r}\n" for i, ((a, b, r), n) in enumerate(zip(rury, (10, 21, 10)), 1)) \
            + "GE 0\nEX 0 2 11 0 1 0\nFR 0 1 0 0 14.2 0\nEN\n"
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "rury.nec")
            with open(p, "w") as fh:
                fh.write(t)
            o = self.o
            o.usun()
            o.dodaj([p])
            o.oblicz()
            self.czekaj()
            o.v_f1.set("14.2")
            o.v_f2.set("21.3")
            o.v_fn.set("2")
            o.licz_swr()
            self.czekaj()
            a = o.anteny[0]
            self.assertTrue(a.wynik["skoki"])
            self.assertLess(abs(a.swr[1][0] - a.wynik["Z"][0]), 0.01)
            surowe = silnik.przemiataj(a.m, 14.2, 21.3, 2, skoki=False)[1][0]
            self.assertGreater(abs(surowe - a.wynik["Z"][0]), 0.5)      # bez korekcji wynik jest wyraznie inny

    def test_awaria_silnika_wskazuje_wlasciwy_model(self):
        with tempfile.TemporaryDirectory() as k:
            with open(os.path.join(k, "udawany_silnik.py"), "w") as fh:
                fh.write("import os, silnik\norg = silnik.zadanie\n\n\ndef zadanie(r, p, g, q):\n    if 'awaria' in p:\n        os._exit(3)\n    return org(r, p, g, q)\n")
            zly = os.path.join(k, "awaria.nec")
            with open(os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec"), "rb") as a, open(zly, "wb") as b:
                b.write(a.read())
            sys.path.insert(0, k)
            stary = silnik.zadanie
            try:
                import udawany_silnik
                silnik.zadanie = udawany_silnik.zadanie
                self.o.dodaj([zly])
                self.o.oblicz()
                self.czekaj()
            finally:
                silnik.zadanie = stary
                sys.path.remove(k)
            dobra, zla = self.o.anteny
            self.assertTrue(dobra.wynik and not dobra.blad)
            self.assertIn("awaryjnie", zla.blad)


class Pomiary(unittest.TestCase):
    """Odczyt Touchstone (0.4.3, wydanie 2)."""
    Z = np.array([25 + 10j, 50 - 30j, 120 + 80j])

    def czytaj(self, tresc, roz=".s1p"):
        import tempfile
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a" + roz)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(tresc)
            return pomiar.wczytaj(p)

    def test_wszystkie_zapisy(self):
        for r0 in (50.0, 75.0):
            g = (self.Z - r0) / (self.Z + r0)
            for par, w in (("S", g), ("Z", self.Z / r0), ("Y", r0 / self.Z)):
                for zap, fn in (("RI", lambda v: (v.real, v.imag)), ("MA", lambda v: (abs(v), np.degrees(np.angle(v)))),
                                ("DB", lambda v: (20 * np.log10(abs(v)), np.degrees(np.angle(v))))):
                    for j, m in (("Hz", 1e6), ("kHz", 1e3), ("MHz", 1.0), ("GHz", 1e-3)):
                        t = f"! analizator\n# {j} {par} {zap} R {r0:g}\n" + "".join("%.12g %.12g %.12g ! uwaga\n" % (f * m, *fn(v)) for f, v in zip((26.0, 27.0, 28.0), w))
                        q = self.czytaj(t)
                        np.testing.assert_allclose(q.f, (26, 27, 28), rtol=1e-9)
                        np.testing.assert_allclose(q.z, self.Z, rtol=1e-8)

    def test_domyslne_i_kolejnosc(self):
        q = self.czytaj("0.028 0 0\n0.027 0.5 180\n")
        np.testing.assert_allclose(q.f, (27, 28))
        np.testing.assert_allclose(q.z, (50 / 3, 50), rtol=1e-9)
        self.assertTrue(any("nie ma wiersza" in u for u in q.uwagi))

    def test_s2p_i_ostrzezenia(self):
        q = self.czytaj("# MHz S RI R 50\n27 1.2 0 9 9 9 9 9 9\n28 1 0 9 9 9 9 9 9\n", ".s2p")
        self.assertTrue(any("S11" in u and "większym od 1" in u for u in q.uwagi))
        self.assertTrue(np.isfinite(q.z).all())             # rozwarcie nie moze dac nieskonczonosci
        self.assertGreater(abs(q.z[1]), 1e8)

    def test_bledy(self):
        for t in ("", "# MHz S RI R 50\n", "# MHz S RI R 50\n27,0 0,1 0,2\n", "# MHz S RI R 50\n27 0.1\n", "# MHz H RI R 50\n27 0 0\n", "# MHz S RI R 0\n27 0 0\n"):
            with self.assertRaises(czytniki.BladPliku):
                self.czytaj(t)


class Punkty(unittest.TestCase):
    def test_zalecane(self):
        self.assertEqual([silnik.zalecane_punkty(27.2 * a, 27.2 * b) for a, b in ((.98, 1.02), (.9, 1.1), (.85, 1.15), (1, 2), (1, 8))], [41, 101, 201, 401, 1000])

    def test_czesci_przebiegu(self):
        """Przebieg podzielony na procesy daje dokladnie te same liczby co jeden."""
        m = czytniki.wczytaj(os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec"))
        f, z = silnik.przemiataj(m, 26, 29, 30, ziemia="wolna")
        for k in (3, 4):
            q = [silnik.przemiataj(m, 26, 29, 30, ziemia="wolna", czesc=(i, k)) for i in range(k)]
            for i in range(k):
                self.assertTrue((q[i][0] == f[i::k]).all() and (q[i][1] == z[i::k]).all())

    def test_tysiac_w_oknie(self):
        import time
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "11m_Gain_Master_EZNEC.ez")])
        try:
            o.withdraw()
            o.v_f1.set("26")
            o.v_f2.set("29")
            self.assertEqual(o._zalecane(), 101)
            for n, ok in (("1000", True), ("1001", False)):
                o.anteny[0].swr = None
                o.v_fn.set(n)
                o.licz_swr()
                t = time.time()
                while o.zadania or time.time() - t < .2:
                    o.update()
                    time.sleep(.01)
                s = o.anteny[0].swr
                self.assertEqual(s is not None, ok)
                if ok:
                    self.assertEqual(len(s[0]), 1000)
                    self.assertTrue((np.diff(s[0]) > 0).all())
        finally:
            o.zamknij()


class Automat(unittest.TestCase):
    """Automatyczny dobor podzialu i zakres niepewnosci."""
    def test_mmana_miesci_sie_w_zakresie(self):
        """Antena 02: MMANA podaje 50,0 + j5,1 Ω."""
        r = silnik.dobierz(os.path.join(PRZ, "02_piec_osmych_27.2.maa"), h=0.0, prady=False)
        a, b, c, d = r["dobor"]["zakres"][0]
        self.assertTrue(a <= 50.0 <= b and c <= 5.1 <= d, r["dobor"])
        self.assertLess(abs(r["Z"][0] - (50.0 + 5.1j)), 2.0)
        self.assertLess(abs(r["agt"] - 1), 0.015)
        self.assertFalse(r["dobor"]["skok"])
        m = czytniki.wczytaj(os.path.join(PRZ, "02_piec_osmych_27.2.maa"), r["dobor"]["gest"])
        self.assertAlmostEqual(abs(silnik.oblicz(m, h=0.0)["Z"][0] - r["Z"][0]), 0, 9)       # zwykle obliczenie z tym podzialem daje to samo

    def test_ez_i_brzeg(self):
        p = os.path.join(PRZ, "11m_Gain_Master_EZNEC.ez")
        st, r = silnik.zadanie("char", p, "auto", dict(h=0.0))
        self.assertEqual(st, "ok")
        d = r["dobor"]
        self.assertEqual((d["gest"], d["seg"]), ("x5", 145))
        self.assertTrue(d["brzeg"])
        self.assertGreater(d["zakres"][0][1], r["Z"][0].real + 1)      # zakres siega tez w strone dalszego dryfu
        st, (fs, z) = silnik.zadanie("swr", p, "auto", dict(f1=27.0, f2=27.4, n=3, h=0.0, f_podzial=r["f"], f_kor=r["f"]))
        self.assertEqual(st, "ok")
        z2 = silnik.zadanie("swr", p, "x5", dict(f1=27.0, f2=27.4, n=3, h=0.0, f_podzial=r["f"], f_kor=r["f"]))[1][1]
        np.testing.assert_allclose(z, z2)

    def test_zakres_swr(self):
        self.assertEqual(silnik.swr_zakres((40, 60, -5, 5), 50.0)[0], 1.0)
        a, b = silnik.swr_zakres((100, 200, 0, 0), 50.0)
        self.assertAlmostEqual(a, 2.0, 9)
        self.assertAlmostEqual(b, 4.0, 9)


class Prady(unittest.TestCase):
    """Rozklad pradu i napiecia (0.4.3)."""
    @staticmethod
    def dipol(dl, n, r=.001, ziemia="wolna", z0=0.0):
        lam = silnik.C_MHZ / 100
        return silnik.oblicz(czytniki.Model(f=100., ziemia=ziemia, druty=[czytniki.Drut((0, 0, z0 - dl * lam / 2), (0, 0, z0 + dl * lam / 2), r, n, 1)],
                                            zrodla=[czytniki.Zrodlo([(0, (n + 1) // 2, 1.0)])]))

    def test_moc_i_skala(self):
        r = self.dipol(0.47, 41)
        q = r["prady"]
        u, i = q["zrodla"][0]
        self.assertAlmostEqual((u * np.conj(i)).real, 1.0, 9)       # 1 W, wartosci skuteczne
        self.assertAlmostEqual(abs(i), 1 / np.sqrt(r["Z"][0].real), 9)
        self.assertAlmostEqual(abs(q["I"][20]), abs(i), 6)          # prad segmentu zrodla
        self.assertAlmostEqual(np.angle(q["I"][20]), 0, 6)

    def test_prad_dipola_sinusoidalny(self):
        """Cienki dipol polfalowy: prad zgodny z przyblizeniem cos(kz) z teorii."""
        q = self.dipol(0.5, 81, 1e-6)["prady"]
        z = np.linspace(-.25, .25, 163)[1::2]
        self.assertLess(np.abs(np.abs(q["I"]) / np.abs(q["I"]).max() - np.cos(2 * np.pi * z)).max(), 0.05)

    def test_napiecie_krotkiego_dipola(self):
        """Quasi-statyka: ramiona maja potencjal +-U/2, a skok w szczelinie jest rowny napieciu zrodla."""
        q = self.dipol(0.05, 41)["prady"]
        u = abs(q["zrodla"][0][0])
        self.assertLess(abs(abs(q["U"][21] - q["U"][19]) / u - 1), 0.02)
        self.assertLess(np.abs(np.abs(q["U"][25:38]) / u - 0.5).max(), 0.03)

    def test_napiecie_nie_zalezy_od_podzialu(self):
        a, b = (np.abs(self.dipol(0.47, n)["prady"]["U"]).max() for n in (41, 121))
        self.assertLess(abs(b / a - 1), 0.05)

    def test_odbicie_w_idealnej_ziemi(self):
        """Dipol nad idealna ziemia = dipol i jego lustrzane odbicie w wolnej przestrzeni."""
        q = self.dipol(0.47, 41, ziemia="idealna", z0=1.0)["prady"]
        lam = silnik.C_MHZ / 100
        dr = [czytniki.Drut((0, 0, s - .235 * lam), (0, 0, s + .235 * lam), .001, 41, i) for i, s in ((1, 1.0), (2, -1.0))]
        w = silnik.oblicz(czytniki.Model(f=100., druty=dr, zrodla=[czytniki.Zrodlo([(i, 21, 1.0)]) for i in (0, 1)]))["prady"]
        k = np.sqrt(2)                          # 1 W dzieli sie tam na dwa dipole
        self.assertLess(np.abs(q["U"] - k * w["U"][:41]).max() / np.abs(q["U"]).max(), 0.002)
        self.assertLess(np.abs(q["I"] - k * w["I"][:41]).max() / np.abs(q["I"]).max(), 0.002)

    def test_przewody(self):
        for n, ile, dl in (("12_dwie_5-8_obok_siebie_1_lambda.nec", 2, 7.0), ("02_piec_osmych_27.2.maa", 1, None)):
            m = czytniki.wczytaj(os.path.join(PRZ, n))
            q = silnik.oblicz(m)["prady"]
            P = prady.przewody(q["druty"], [p for p in q["porty"] if p[0] != "V"], q["I"], q["h"])
            self.assertEqual(sum(p["promiennik"] for p in P), ile)
            if dl:
                self.assertAlmostEqual(P[0]["dl"], dl, 2)
            self.assertEqual(sorted(i for p in P for i in p["seg"]), list(range(sum(d.seg for d in m.druty))))    # kazdy segment raz
            self.assertTrue(all((np.diff(p["s"]) > 0).all() for p in P))

    def test_okno(self):
        import time
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        try:
            o.withdraw()
            o.v_moc.set("4")
            o.karty.select(list(o.fig).index("prady"))
            o.v_prw.set("Wykres wzdłuż przewodu")
            o.oblicz()
            t = time.time()
            while o.zadania or time.time() - t < .3:
                o.update()
                time.sleep(.01)
            q = o.anteny[0].wynik["prady"]
            a, _, s, I, U = o._pr_odczyt(0.0)[0]
            self.assertAlmostEqual(abs(I), 2 * abs(q["I"][0]), 9)       # pierwiastek z 4 W
            self.assertAlmostEqual(abs(U), 2 * abs(q["U"][0]), 9)
            o.v_rms.set("szczytowe")
            o.rysuj()
            self.assertAlmostEqual(abs(o._pr_odczyt(0.0)[0][3]), 2 * 2 ** .5 * abs(q["I"][0]), 9)
            self.assertEqual(len(o._csv_prady()), 1 + len(q["I"]))
            # rysunek anteny i tabela: kazdy segment raz, te same liczby co z silnika
            o.v_prw.set("Rysunek anteny")
            for kr in ("prąd", "napięcie", "prąd i napięcie"):
                o.v_prk.set(kr)
                o.rysuj()
                o.plotno["prady"].draw()
            m = 2 * 2 ** .5
            self.assertEqual(sorted(p[4] for p in o._pr_pkt), list(range(len(q["I"]))))
            for p in o._pr_pkt:
                self.assertAlmostEqual(abs(p[8]), m * abs(q["I"][p[4]]), 9)
                self.assertAlmostEqual(abs(p[9]), m * abs(q["U"][p[4]]), 9)
            o.v_prt.set(True)               # na malym ekranie tabela jest domyslnie ukryta i nieodswiezana
            o.rysuj()
            t = o.tab_pr
            w = [i for g in t.get_children() for i in t.get_children(g)]
            self.assertEqual(sorted(map(int, w)), list(range(len(q["I"]))))
            for i in w:
                v = t.item(i, "values")
                for x, y in ((v[1], abs(q["I"][int(i)])), (v[3], abs(q["U"][int(i)]))):
                    self.assertLess(abs(float(str(x).replace(",", ".")) - m * y), 0.006 * m * y + 1e-6)
            # odchylenie krzywej od drutu jest proporcjonalne do pradu (promiennik pionowy, bez skrotu perspektywy)
            o.v_prk.set("prąd")
            o.rysuj()
            P = [p for p in o._pr_pkt if p[3]["promiennik"]]
            d = np.array([np.hypot(*(p[6][0] - p[5])) for p in P]) / np.array([abs(p[8]) for p in P])
            self.assertLess(np.ptp(d) / d.mean(), 1e-9)
            # kursor na drucie wskazuje jego segment, klikniecie zaznacza go w tabeli
            o.plotno["prady"].draw()
            s = P[len(P) // 2]
            X, Y = s[0].transData.transform(s[5])
            from types import SimpleNamespace as N
            e = N(x=X, y=Y, inaxes=s[0], button=1, dblclick=False, key=None)
            self.assertEqual(o._pr_blisko(e)[4], s[4])
            o._pr_wcisnij(e)
            o._pr_pusc(e)
            self.assertEqual(t.selection(), (str(s[4]),))
            # charakterystyki: odczyt pod kursorem = zysk silnika w tym kierunku
            o.karty.select(0)
            o.rysuj()
            r = o.anteny[0].wynik
            for n, st, el, az in ((0, 70.0, r["elew"], 70.0), (1, 30.0, 30.0, r["azym"]), (1, 150.0, 30.0, r["azym"] + 180)):
                self.assertAlmostEqual(o._char_odczyt(n, st)[0][2], float(silnik.zysk_w(r, el, az)), 6)
            # pomiar szerszy niz obliczenia, CSV z oboma krzywymi
            f = np.linspace(1, 60, 60)
            q = pomiar.Pomiar("p.s1p", f, 50 + 1j * (f - 27), 50.0, [])
            q.kolor = "#111111"
            o.anteny[0].swr, o.anteny[0].war_swr = (np.array([27.0, 27.5, 28.0]), np.array([50, 50 + 5j, 50 + 9j])), r
            o.anteny[0].podpis_swr, o.anteny[0].gest_swr = o._podpis(o.anteny[0], True), 90
            o.pomiary = [q]
            o.karty.select(list(o.fig).index("swr"))
            o.rysuj()
            self.assertEqual((o._sw_wid, o._sw_pelny), ((27.0, 28.0), (1.0, 60.0)))
            self.assertEqual([x[1] for x in o._swr_odczyt(27.02)], [27.0, 27.0])
            w = o._csv_swr()
            self.assertEqual(len(w), 1 + 3 + 60)
            self.assertEqual({len(x.split(";")) for x in w}, {27})
            self.assertEqual(w[1].split(";")[3:7], ["1,0000", "", "50,000", "0,000"])      # RL idealnego dopasowania nie jest liczba
            o.karty.select(list(o.fig).index("smith"))
            o.rysuj()
        finally:
            o.zamknij()


class UsuwaniePomiarow(unittest.TestCase):
    """Usuwanie pomiarow z obu kart bez zamykania programu (0.4.4, wydanie 2)."""
    def test_usun_jeden_i_wszystkie(self):
        import tempfile
        import anteny_gui as G
        o = G.Okno([])
        try:
            o.withdraw()
            with tempfile.TemporaryDirectory() as k:
                P = [os.path.join(k, f"p{i}.s1p") for i in range(4)]
                for i, p in enumerate(P):
                    with open(p, "w", encoding="utf-8") as fh:
                        fh.write(f"# MHz S RI R 50\n26 0.{i + 1} 0\n27 0.{i + 1} 0.1\n28 0.{i + 1} 0.2\n")
                for karta in ("smith", "swr"):
                    o.karty.select(list(o.fig).index(karta))
                    self.assertEqual({str(b["state"]) for b in o.b_usp}, {"disabled"})
                    o.dodaj_pomiar(P)
                    self.assertEqual(o._karta(), karta)
                    self.assertEqual([str(b["state"]) for b in o.b_usp], ["normal"] * 2)
                    m = o.nametowidget(o.b_usp[0]["menu"])
                    o.tk.call(m["postcommand"])
                    self.assertEqual([m.entrycget(i, "label") for i in range(4)], ["p0.s1p", "p1.s1p", "p2.s1p", "p3.s1p"])
                    self.assertEqual(m.entrycget(5, "label"), "Wszystkie pomiary")
                    m.invoke(1)                 # srodkowy; reszta zostaje na wykresie i w swoich kolorach
                    self.assertEqual([q.nazwa for q in o.pomiary], ["p0.s1p", "p2.s1p", "p3.s1p"])
                    t = [x.get_text() for x in o.fig[karta].legends[0].get_texts()] if o.fig[karta].legends else [x.get_label() for a in o.fig[karta].axes for x in a.lines]
                    self.assertTrue(any("p2" in x for x in t))
                    self.assertFalse(any("p1" in x for x in t), t)
                    o.dodaj_pomiar([P[1]])      # wolne miejsce i kolor po usunietym
                    self.assertEqual(len({q.kolor for q in o.pomiary}), 4)
                    o.tk.call(m["postcommand"])
                    m.invoke(5)
                    self.assertEqual(o.pomiary, [])
                    self.assertFalse(any(x.get_label().startswith("p") for a in o.fig[karta].axes for x in a.lines))
                self.assertTrue(all(map(os.path.exists, P)))
        finally:
            o.zamknij()


class Wysokosci(unittest.TestCase):
    """Wysokosc kazdej anteny osobno i punkt zasilania na podanej wysokosci (0.4.5)."""
    def test_punkt_zasilania(self):
        D, Z, S = czytniki.Drut, czytniki.Zrodlo, czytniki.Siec
        pion, rad = D((0, 0, 5), (0, 0, 8), .01, 9), D((0, 0, 5), (2, 0, 4.5), .01, 9)
        w = lambda **k: czytniki.wysokosci(czytniki.Model(f=27., **k))
        self.assertEqual(w(druty=[pion, rad], zrodla=[Z([(0, 1, 1.0)])]), dict(dol=4.5, zas=5.0, czubek=8.0, opis=""))      # styk, nie srodek segmentu
        self.assertAlmostEqual(w(druty=[pion], zrodla=[Z([(0, 5, 1.0)])])["zas"], 6.5)            # srodek drutu
        self.assertAlmostEqual(w(druty=[pion], zrodla=[Z([(0, 1, 1.0)])])["zas"], 5 + 1 / 6)      # wolny koniec: srodek segmentu
        q = D((0, 0, 0), (0, 0, 3), .01, 9)
        self.assertEqual(w(druty=[q], zrodla=[Z([(0, 1, 1.0)])], ziemia="mininec")["zas"], 0.0)   # styk z ziemia
        d = [D((0, 0, 6), (0, 3, 5), .01, 7), D((0, -3, 5), (0, 0, 6), .01, 7)]
        self.assertEqual(w(druty=d, zrodla=[Z([(0, 1, 1.0), (1, 7, 1.0)])])["zas"], 6.0)           # zrodlo na polaczeniu dwoch drutow
        s = [S(("V", 1), ("V", 2), None), S(("V", 2), (0, 5), None)]
        r = w(druty=[pion], zrodla=[Z([("V", 1, 1.0)])], sieci=s)
        self.assertAlmostEqual(r["zas"], 6.5)
        self.assertIn("linię", r["opis"])
        self.assertIsNone(w(druty=[pion], zrodla=[Z([("V", 1, 1.0)])])["zas"])
        self.assertIsNone(w(druty=[pion])["zas"])

    def test_nie_zalezy_od_podzialu(self):
        for n in sorted(os.listdir(PRZ)):
            W = [czytniki.wczytaj(os.path.join(PRZ, n), g).wys for g in ((60, 90, 200, "mmana") if n.endswith(".maa") else (90, "x3", "x5"))]
            for q in W[1:]:
                self.assertEqual(q, W[0], n)

    def okno(self, *n):
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, x) for x in n])
        o.withdraw()
        o.bledy = []
        o.report_callback_exception = lambda *a: o.bledy.append(a)
        return G, o

    def czekaj(self, o):
        import time
        t = time.time()
        while o.zadania and time.time() - t < 90:
            o.update()
            time.sleep(.02)
        self.assertFalse(o.zadania)

    def test_kazdy_sposob(self):
        G, o = self.okno("GP_5-8_4nec2_symbole.nec", "09_petlowe_pochylenie_0st.maa", "11m_Gain_Master_EZNEC.ez")
        try:
            for z in ("idealna", "sommerfeld", "mininec"):
                o.v_z.set({b: a for a, b in G.ZIEMIE}[z])
                for i, (naz, tryb) in enumerate(G.WYS):
                    o.v_wt.set(naz)
                    o.v_h.set("12,5")
                    for a in o.anteny:
                        w, h = a.wysokosci(), o._parametry(a)["h"]
                        self.assertAlmostEqual(h, {"plik": a.m.wysokosc, "dodaj": a.m.wysokosc + 12.5}.get(tryb, 12.5 - (w.get(tryb) or 0)), 9)
            o.v_z.set({b: a for a, b in G.ZIEMIE}["wolna"])
            self.assertEqual([o._parametry(a)["h"] for a in o.anteny], [0.0] * 3)
        finally:
            o.zamknij()

    def test_osobno(self):
        """Trzy anteny na trzech wysokosciach: kazda liczona dokladnie tak, jak osobno w silniku."""
        G, o = self.okno("GP_5-8_4nec2_symbole.nec", "11m_Gain_Master_EZNEC.ez", "GP_5-8_4nec2_symbole.nec")
        try:
            self.assertEqual(o.anteny[2].nazwa, "GP_5-8_4nec2_symbole.nec (2)")
            o.v_z.set("rzeczywista (Sommerfeld)" if "rzeczywista (Sommerfeld)" in dict(G.ZIEMIE) else {b: a for a, b in G.ZIEMIE}["sommerfeld"])
            o.okno_wysokosci()
            q = o._wys_pola
            naz = {b: a for a, b in G.WYS}
            q[0]["t"].set(naz["zas"])
            self.assertEqual(q[0]["x"].get(), "11,05")      # zaczyna od obecnej wysokosci
            q[0]["x"].set("10")
            q[1]["t"].set(naz["zas"])
            q[1]["x"].set("10,0")
            q[2]["t"].set(naz["dol"])
            q[2]["x"].set("6")
            self.assertEqual(o.b_wys["text"], "Osobno: 3")
            h = [o._parametry(a)["h"] for a in o.anteny]
            for x, y in zip(h, (-1.05, 1.55, -5.0)):
                self.assertAlmostEqual(x, y, 9)
            self.assertEqual([l["text"] for l in q[0]["l"]], ["9,95", "10,00", "16,95"])
            o.oblicz()
            self.czekaj(o)
            for a, hh in zip(o.anteny, h):
                r = silnik.oblicz(czytniki.wczytaj(a.m.plik, 90), ziemia="sommerfeld", eps=a.m.eps, sigma=a.m.sigma, h=hh, prady=False)
                self.assertEqual(a.wynik["max"], r["max"])
                self.assertEqual(a.wynik["Z"][0], r["Z"][0])
            self.assertAlmostEqual(o.anteny[0].wynik["zas"], 10.0, 9)
            self.assertNotEqual(o.anteny[0].wynik["max"], o.anteny[2].wynik["max"])
            # zmiana jednej anteny uniewaznia tylko jej wynik
            o._wys_krok(o.anteny[2], 1)
            self.assertEqual(o.anteny[2].wys, ("dol", "6,5"))
            self.assertEqual([o._nieaktualna(a) for a in o.anteny], [False, False, True])
            o._wys_krok(o.anteny[2], -1)
            self.assertFalse(any(o._nieaktualna(a) for a in o.anteny))
            for i in range(o.karty.index("end")):
                o.karty.select(i)
                o.rysuj()
                o.update()
            t = o.txt.get("1.0", "end")
            self.assertIn("Punkt zasilania:", t)
            self.assertEqual({len(x.split(";")) for x in o._csv_prady()}, {26})
            # wspolne pole nie rusza anten z wlasna wysokoscia
            o.v_wt.set(naz["czubek"])
            o.v_h.set("30")
            self.assertEqual([o._parametry(a)["h"] for a in o.anteny], h)
            o._wys_wspolna()
            for a in o.anteny:
                self.assertAlmostEqual(a.wysokosci()["czubek"] + o._parametry(a)["h"], 30.0, 9)
            self.assertEqual(o.b_wys["text"], "Osobno…")
            # bledne liczby: czytelny komunikat z nazwa anteny, zadnych obliczen
            q[1]["t"].set(naz["dodaj"])
            for zly in ("abc", "nan", "1e9", "-"):
                q[1]["x"].set(zly)
                self.assertRaisesRegex(ValueError, "Gain_Master", o._parametry, o.anteny[1])
                self.assertEqual(q[1]["l"][0]["text"], "?")
                o.oblicz()
                self.assertFalse(o.zadania)
            q[1]["x"].set("2")
            o.v_fn.set("3")
            o.licz_swr()
            self.czekaj(o)
            self.assertEqual(len(o._swr_dane()), 3)
            o.karty.select(list(o.fig).index("swr"))
            q[1]["x"].set("-20")
            self.assertIn("pod ziemią", o.info_wys["text"])
            o.oblicz()
            self.czekaj(o)
            self.assertIn("pod ziemię", o.anteny[1].blad)
            self.assertIsNone(o.anteny[1].swr)
            self.assertFalse(o.baner.winfo_manager())
            self.assertTrue(o.anteny[0].wynik and o.anteny[2].wynik)
            o.lista.selection_set("0")
            o.usun()
            self.assertEqual([p["a"] for p in o._wys_pola], o.anteny)
            self.assertEqual(o.anteny[0].wys, ("dodaj", "-20"))
            self.assertEqual(o.bledy, [])
        finally:
            o.zamknij()

    def test_automatyczny_podzial_i_swr(self):
        """Zageszczenie podzialu nie przesuwa anteny, a krzywa SWR ma te sama wysokosc co tabela, dla obu silnikow."""
        G, o = self.okno("11m_Gain_Master_EZNEC.ez")
        try:
            o.v_seg.set(G.AUTO)
            o.v_sil.set(G.SIL[2][0])
            o.v_fn.set("3")
            o.anteny[0].wys = ("zas", "9")
            o.oblicz()
            self.czekaj(o)
            o.licz_swr()
            self.czekaj(o)
            L = o._gotowe()
            self.assertEqual(len(L), 2)
            for a in L:
                self.assertAlmostEqual(a.wynik["zas"], 9.0, 9)
                self.assertAlmostEqual(a.war_swr["zas"], 9.0, 9)
                self.assertFalse(o._nieaktualna(a) or o._nieaktualna(a, True))
                self.assertLess(abs(a.swr[1][1] - a.wynik["Z"][0]), 1e-6 * abs(a.wynik["Z"][0]))
            self.assertEqual({len(x.split(";")) for x in o._csv_swr()}, {27})
            self.assertEqual(o.bledy, [])
        finally:
            o.zamknij()

    def test_tytul(self):
        import anteny_gui as G
        a = dict(ziemia="sommerfeld", eps=13, sigma=.005, czubek=18, zas=10.0)
        t = G.opis_warunkow([a, dict(a, czubek=15)], "")
        self.assertIn("zasilanie na 10 m", t)
        self.assertNotIn("UWAGA", t)
        self.assertIn("UWAGA", G.opis_warunkow([a, dict(a, czubek=15, zas=9.0)], ""))


class Momwire(unittest.TestCase):
    """Drugi silnik obliczen (0.4.4)."""
    MMANA = (("01_pol_fali_27.2.maa", 659.7 + 99.8j, 0.04), ("02_piec_osmych_27.2.maa", 50.0 + 5.1j, 0.06), ("07_2x5-8_kolinearna.maa", 290.5 - 422.0j, 0.04))

    def test_wzorce_teorii(self):
        for opis, x, wz, tol, _ in silnik.test_wzorcowy("momwire"):
            self.assertLessEqual(abs(x - wz), tol, opis)

    def test_skoki_srednicy_jak_mmana(self):
        """Impedancje odczytane z okna MMANA-GAL w wolnej przestrzeni. NEC2 myli sie tu do kilkuset omow."""
        for n, wz, tol in self.MMANA:
            r = silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, n), 90), ziemia="wolna", silnik="momwire", prady=False)
            self.assertLess(abs(r["Z"][0] - wz) / abs(wz), tol, (n, r["Z"]))
            self.assertAlmostEqual(r["agt"], 1.0, delta=0.002, msg=n)
            self.assertFalse(any("Nieskorygowany" in u for u in r["uwagi"]))

    def test_nec2_bez_zmian(self):
        """Wybor silnika nie zmienia NEC2; wartosci z 0.4.3."""
        for n, wz in (("02_piec_osmych_27.2.maa", 47.48 + 17.78j), ("GP_5-8_4nec2_symbole.nec", 57.39 - 16.98j), ("11m_Gain_Master_EZNEC.ez", 47.65 - 0.15j)):
            r = silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, n), 90), prady=False)
            self.assertEqual(r["silnik"], "nec2")
            self.assertLess(abs(r["Z"][0] - wz), 0.02, n)

    def test_kierunek_drutu_bez_znaczenia(self):
        """Zrodla na drutach zapisanych w przeciwnych kierunkach: momwire sam odwraca niektore druty."""
        D, Z = czytniki.Drut, czytniki.Zrodlo
        W = []
        for odwr in (False, True):
            d2 = ((0, 3.6, 0), (0, 0, 3.6)) if odwr else ((0, 0, 3.6), (0, 3.6, 0))
            m = czytniki.Model(f=14., druty=[D((0, -3.6, 0), (0, 0, 3.6), .001, 5, 1), D(*d2, .001, 5, 1)], zrodla=[Z([(0, 3, 1.0)]), Z([(1, 3, 1.0)], wartosc=-1 if odwr else 1)])
            for s in silnik.SILNIKI:
                W.append(silnik.oblicz(m, silnik=s))
        for r in W[1:]:
            self.assertLess(abs(r["Z"][0] - W[0]["Z"][0]) / abs(W[0]["Z"][0]), 0.03)
            self.assertLess(abs(r["max"] - W[0]["max"]), 0.02)
        self.assertLess(abs(W[1]["Z"][0] - W[3]["Z"][0]), 1e-6 * abs(W[1]["Z"][0]))
        a, b = (w["prady"]["I"][5:] for w in (W[1], W[3]))
        self.assertTrue(np.allclose(a, -b[::-1], rtol=1e-6, atol=1e-9))

    def test_grunty_prady_i_straty(self):
        """Tam, gdzie NEC2 jest dokladny (AGT = 1), oba silniki daja to samo: zysk, straty, prady, napiecia."""
        lam = silnik.C_MHZ / 100
        for z in silnik.ZIEMIE:
            m = czytniki.Model(f=100., ziemia=z, druty=[czytniki.Drut((0, -.24 * lam, .3 * lam), (0, .24 * lam, .3 * lam), 1e-4 * lam, 41, rho=1.7e-6)], zrodla=[czytniki.Zrodlo([(0, 21, 1.0)])],
                               obciazenia=[czytniki.Obciazenie(0, 30, lambda f: 5 + 40j, "cewka")])
            a, b = (silnik.oblicz(m, silnik=s) for s in silnik.SILNIKI)
            self.assertLess(abs(a["Z"][0] - b["Z"][0]) / abs(a["Z"][0]), 0.01, z)
            self.assertAlmostEqual(a["sprawnosc"], b["sprawnosc"], delta=0.002, msg=z)
            el, az = np.arange(5, 90, 5.)[:, None], np.arange(0, 360, 20.)[None]
            for pole in "cvh":
                p, q = silnik.zysk_w(a, el, az, pole), silnik.zysk_w(b, el, az, pole)
                w = p > a["max"] - 25
                self.assertLess(np.abs(p - q)[w].max(initial=0), 0.05, (z, pole))
            self.assertLess(np.abs(a["prady"]["I"] - b["prady"]["I"]).max() / np.abs(a["prady"]["I"]).max(), 0.02, z)
            self.assertLess(np.abs(a["prady"]["U"] - b["prady"]["U"]).max() / np.abs(a["prady"]["U"]).max(), 0.05, z)
            self.assertAlmostEqual(sum(x[3] for x in b["prady"]["obciazenia"]), abs(b["prady"]["obciazenia"][0][1]) ** 2 * 5, 9)

    def test_linie_i_podzial_przebiegu(self):
        m = czytniki.wczytaj(os.path.join(PRZ, "11m_Gain_Master_EZNEC.ez"))
        z = silnik.oblicz(m, silnik="momwire", prady=False)["Z"][0]
        f, k = silnik.przemiataj(m, 27.0, 27.4, 3, silnik="momwire")
        self.assertLess(abs(k[1] - z), 1e-6)
        c = np.concatenate([silnik.przemiataj(m, 27.0, 27.4, 3, silnik="momwire", czesc=(i, 2))[1] for i in range(2)])
        self.assertTrue(np.allclose(np.sort_complex(c), np.sort_complex(k), rtol=1e-9))

    def test_ostrzezenia(self):
        r = silnik.oblicz(czytniki.wczytaj(os.path.join(PRZ, "07_2x5-8_kolinearna.maa"), 60), ziemia="wolna", prady=False)
        self.assertTrue(any("obydwoma silnikami" in u for u in r["uwagi"]))
        m = czytniki.Model(f=7., ziemia="sommerfeld", druty=[czytniki.Drut((0, 0, 0), (0, 0, 10), .01, 11, 0)], zrodla=[czytniki.Zrodlo([(0, 1, 1.0)])])
        self.assertTrue(any("NIEPEWNE" in u for u in silnik.oblicz(m, prady=False)["uwagi"]))
        z = [silnik.oblicz(q, silnik="momwire", prady=False)["Z"][0] for q in (m, czytniki.zagesc(m)[0])]
        self.assertLess(abs(z[0] - z[1]) / abs(z[0]), 0.03)

    def test_bledy_po_polsku(self):
        import momwire_silnik
        m = czytniki.wczytaj(os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec"))
        with self.assertRaisesRegex(silnik.BladObliczen, "pod ziemi"):
            silnik.oblicz(m, h=-50.0, silnik="momwire")
        with self.assertRaisesRegex(silnik.BladObliczen, "Nieznany silnik"):
            silnik.oblicz(m, silnik="inny")

        def brak():
            raise momwire_silnik.BladMomwire("Brak biblioteki momwire")
        stary, momwire_silnik._import = momwire_silnik._import, brak
        try:
            st, t = silnik.zadanie("char", m.plik, 90, dict(silnik="momwire"))
        finally:
            momwire_silnik._import = stary
        self.assertEqual(st, "blad")
        self.assertIn("Brak biblioteki", t)

    def test_okno_oba_silniki(self):
        import time
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "11m_Gain_Master_EZNEC.ez"), os.path.join(PRZ, "01_pol_fali_27.2.maa")])
        bledy = []
        o.report_callback_exception = lambda *a: bledy.append(a)

        def czekaj():
            t = time.time()
            while o.zadania and time.time() - t < 90:
                o.update()
                time.sleep(.02)
            self.assertFalse(o.zadania)
        try:
            o.withdraw()
            o.v_seg.set("60")
            o.v_sil.set(G.SIL[2][0])
            o.v_fn.set("5")
            o.oblicz()
            czekaj()
            self.assertEqual([a.wynik["silnik"] for a in o._gotowe()], ["nec2", "momwire"] * 2)
            self.assertIn("Silniki różnią się", o.stan.cget("text"))
            o.licz_swr()
            czekaj()
            self.assertEqual(len(o._swr_dane()), 4)
            for a in o._swr_dane():             # srodek krzywej SWR = impedancja z tabeli
                self.assertLess(abs(a.swr[1][2] - a.wynik["Z"][0]), 1e-6 * abs(a.wynik["Z"][0]), a.nazwa)
            w = o._csv_swr()
            self.assertEqual({len(x.split(";")) for x in w}, {27})
            self.assertEqual({x.split(";")[18] for x in w[1:]}, {"NEC2", "momwire"})
            self.assertEqual({x.split(";")[-6] for x in o._csv_prady()[1:]}, {"NEC2", "momwire"})
            for i in range(o.karty.index("end")):
                o.karty.select(i)
                o.rysuj()
                o.update()
            self.assertIn("PORÓWNANIE SILNIKÓW", o.txt.get("1.0", "end"))
            o.anteny[0].widoczna = False        # ukrycie anteny ukrywa oba wyniki
            self.assertEqual(len(o._gotowe()), 2)
            o.anteny[0].widoczna = True
            self.assertFalse(o._nieaktualna(o.anteny[0]) or o._nieaktualna(o.anteny[0].drugi))
            o.v_sil.set("momwire")
            self.assertTrue(o._nieaktualna(o.anteny[0]) and o._nieaktualna(o.anteny[0].drugi))
            o.oblicz()
            czekaj()                            # odswieza tez krzywe SWR
            self.assertEqual([a.wynik["silnik"] for a in o._gotowe()], ["momwire"] * 2)
            self.assertEqual([a.war_swr["silnik"] for a in o._swr_dane()], ["momwire"] * 2)
            self.assertFalse(any(o._nieaktualna(a, True) for a in o._swr_dane()))
            self.assertEqual(bledy, [])
        finally:
            o.zamknij()


class Wymiary(unittest.TestCase):
    """Zmiana wymiarow i strojenie (0.4.6). Wzorzec: ten sam plik zmieniony recznie w edytorze tekstu."""
    def rowne(self, a, b, msg=""):
        self.assertEqual([d.seg for d in a.druty], [d.seg for d in b.druty], msg)
        for x, y in zip(a.druty, b.druty):
            self.assertLess(max(abs(u - v) for u, v in zip((*x.p1, *x.p2, x.r), (*y.p1, *y.p2, y.r))), 1e-9, msg)
        self.assertEqual([z.czlony for z in a.zrodla], [z.czlony for z in b.zrodla])
        for x, y in zip(a.obciazenia, b.obciazenia):
            self.assertLess(abs(x.z(27.2) - y.z(27.2)), 1e-9)

    def test_jak_plik_zmieniony_recznie_maa(self):
        p = os.path.join(PRZ, "02_piec_osmych_27.2.maa")
        with open(p, encoding="utf-8") as fh:
            T = fh.read()
        t2 = T.replace("1.063", "1.2")
        self.assertNotEqual(T, t2)
        W = t2.split("\n")
        i = next(i for i, s in enumerate(W) if s.startswith("***Wires"))
        f = W[i + 3].split(",")                             # drut 2: promiennik, od 0,05 do 7,0 m
        self.assertAlmostEqual(float(f[5]), 7.0)
        f[5], f[6] = "6.75", "0.0125"
        W[i + 3] = ",\t".join(x.strip() for x in f)
        zm = dict(druty={1: dict(dl=6.7, r=.0125)}, obc={0: dict(L=1.2e-6)})
        with tempfile.TemporaryDirectory() as k:
            q, z = os.path.join(k, "r.maa"), os.path.join(k, "z.maa")
            with open(q, "w", encoding="utf-8") as fh:
                fh.write("\n".join(W))
            czytniki.zapisz_maa(p, z, zm)
            for g in (90, 200, "mmana"):
                a = czytniki.wczytaj(p, g, None, zm)
                self.rowne(a, czytniki.wczytaj(q, g), g)
                self.rowne(a, czytniki.wczytaj(z, g), g)
            self.assertEqual(silnik.oblicz(czytniki.wczytaj(p, 90, None, zm), prady=False)["Z"], silnik.oblicz(czytniki.wczytaj(q, 90), prady=False)["Z"])
            with open(z, encoding="utf-8") as fh:           # poza zmienionymi liczbami plik jest ten sam
                N = fh.read().split("\n")
            rozne = [i for i, (x, y) in enumerate(zip(T.replace("\r", "").split("\n"), N)) if x != y.replace("\r", "")]
            self.assertEqual(len(rozne), 3, rozne)
        with open(p, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), T)

    def test_jak_plik_zmieniony_recznie_nec(self):
        p = os.path.join(PRZ, "12_dwie_5-8_obok_siebie_1_lambda.nec")
        with open(p, encoding="utf-8") as fh:
            T = fh.read()
        t2 = T.replace("SY H=7.0", "SY H=6.8").replace("SY RAD=2.75", "SY RAD=2.6").replace("CEW=1.05e-6", "CEW=1.1e-6")
        a0 = czytniki.wczytaj(p)
        R = a0.obciazenia[0].rlc["R"] * 1.1 / 1.05
        E = {e["nazwa"]: e["nr"] for e in wymiary.elementy(a0.pierwotne)[0]}
        pr, ra = (next(v for k, v in E.items() if k.startswith(n)) for n in ("Pionowy", "Radiale"))
        self.assertEqual((len(pr), len(ra)), (2, 32))
        zm = dict(druty={**{i: dict(dl=6.8) for i in pr}, **{i: dict(dl=2.6) for i in ra}}, obc={i: dict(L=1.1e-6, R=R) for i in (0, 1)})
        with tempfile.TemporaryDirectory() as k:
            q = os.path.join(k, "r.nec")
            with open(q, "w", encoding="utf-8") as fh:
                fh.write(t2)
            self.rowne(czytniki.wczytaj(p, 90, None, zm), czytniki.wczytaj(q))
            self.rowne(czytniki.wczytaj(p, "x3", None, zm), czytniki.wczytaj(q, "x3"))

    def test_bez_zmian_nic_sie_nie_zmienia(self):
        for n in sorted(os.listdir(PRZ)):
            p = os.path.join(PRZ, n)
            a = czytniki.wczytaj(p)
            for zm in ({}, dict(skala=1.0), dict(druty={i: dict(dl=d[0]) for i, d in enumerate([(np.linalg.norm(np.subtract(*q[:2])),) for q in a.pierwotne["druty"]]) if wymiary.Graf(a.pierwotne["druty"]).ruch(i)})):
                self.rowne(a, czytniki.wczytaj(p, 90, None, zm), n)

    def test_zapis_nec_ze_zmianami(self):
        p = os.path.join(PRZ, "02_piec_osmych_27.2.maa")
        m = czytniki.wczytaj(p, 90, None, dict(druty={1: dict(dl=6.7)}, obc={0: dict(L=1.2e-6)}))
        with tempfile.TemporaryDirectory() as k:
            q = os.path.join(k, "z.nec")
            czytniki.zapisz_nec(m, q)
            a, b = (silnik.oblicz(x, f=27.2, prady=False)["Z"][0] for x in (m, czytniki.wczytaj(q)))
        self.assertLess(abs(a - b), 1e-3 * abs(a))

    def test_ktory_koniec_sie_przesuwa(self):
        """Dipol i element Yagi symetrycznie, promiennik od zrodla, pietro kolinearne razem z gora, petla wcale."""
        Z = wymiary.zastosuj
        dip = [((0, -5, 0), (0, 5, 0), .01)]
        self.assertEqual(Z(dip, [(0, .5)], False, dict(druty={0: dict(dl=12.)}))[0][:2], ((0, -6, 0), (0, 6, 0)))
        self.assertEqual(Z(dip, [(0, .01)], False, dict(druty={0: dict(dl=12.)}))[0][:2], ((0, -5, 0), (0, 7, 0)))
        w = [((0, 0, 0), (0, 0, 2), .01), ((0, 0, 2), (0, 0, 5), .01), ((1, 0, 0), (0, 0, 0), .01)]
        n = Z(w, [(0, .02)], False, dict(druty={0: dict(dl=3.), 2: dict(dl=2.)}))
        self.assertEqual([x[:2] for x in n], [((0, 0, 0), (0, 0, 3)), ((0, 0, 3), (0, 0, 6)), ((2, 0, 0), (0, 0, 0))])
        kw = [((0, 0, 0), (0, 1, 0), .01), ((0, 1, 0), (0, 1, 1), .01), ((0, 1, 1), (0, 0, 1), .01), ((0, 0, 1), (0, 0, 0), .01)]
        with self.assertRaisesRegex(czytniki.BladPliku, "pętli"):
            Z(kw, [(0, .5)], False, dict(druty={0: dict(dl=2.)}))
        maszt = [((0, 0, 0), (0, 0, 10), .01)]                  # uziemiony, bez zrodla: rosnie do gory
        self.assertEqual(Z(maszt, [], True, dict(druty={0: dict(dl=12.)}))[0][:2], ((0, 0, 0), (0, 0, 12)))
        s = Z(kw, [(0, .5)], False, dict(skala=2.0))
        self.assertAlmostEqual(sum(np.linalg.norm(np.subtract(*d[:2])) for d in s), 8.0)
        self.assertEqual(s[0][2], .01)

    def test_skala_przesuwa_rezonans(self):
        """Prawo skalowania: dipol wiekszy k razy (z rura) ma te sama impedancje przy f / k."""
        t = "CE\nGW 1 21 0 0 -2.6 0 0 2.6 .001\nGE 0\nEX 0 1 11 0 1 0\nFR 0 1 0 0 27.2 0\nEN\n"
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.nec")
            with open(p, "w") as fh:
                fh.write(t)
            a = silnik.oblicz(czytniki.wczytaj(p), prady=False)["Z"][0]
            b = silnik.oblicz(czytniki.wczytaj(p, 90, None, dict(skala=1.25, druty={0: dict(r=.00125)})), f=27.2 / 1.25, prady=False)["Z"][0]
        self.assertLess(abs(a - b), 1e-3 * abs(a))

    def test_bledy(self):
        p = os.path.join(PRZ, "02_piec_osmych_27.2.maa")
        for zm in (dict(druty={99: dict(dl=1.)}), dict(druty={1: dict(dl=-1.)}), dict(druty={1: dict(r=0.)}), dict(skala=1e4), dict(obc={7: dict(L=1e-6)}), dict(obc={0: dict(R=1.)})):
            with self.assertRaises(czytniki.BladPliku, msg=str(zm)):
                czytniki.wczytaj(p, 90, None, zm)
        with self.assertRaisesRegex(czytniki.BladPliku, "stopniowan"):
            czytniki.wczytaj(os.path.join(PRZ, "01_pol_fali_27.2.maa"), 90, None, dict(druty={5: dict(r=.01)}))

    def test_radiale_roznej_grubosci(self):
        o = czytniki.wczytaj(os.path.join(PRZ, "01_pol_fali_27.2.maa")).ostrzezenia
        self.assertTrue(any("5 mm – druty 2–5; 15 mm – druty 7–10" in x for x in o), o)
        for n in sorted(os.listdir(PRZ)):
            if not n.startswith("01"):
                self.assertFalse(any("Radiale" in x for x in czytniki.wczytaj(os.path.join(PRZ, n)).ostrzezenia), n)
        zm = dict(druty={i: dict(r=.005) for i in range(6, 10)})      # po wyrownaniu w programie ostrzezenie znika
        self.assertFalse(any("Radiale" in x for x in czytniki.wczytaj(os.path.join(PRZ, "01_pol_fali_27.2.maa"), 90, None, zm).ostrzezenia))

    def test_strojenie(self):
        t = "CE\nGW 1 21 0 0 -2.5 0 0 2.5 .001\nGE 0\nEX 0 1 11 0 1 0\nFR 0 1 0 0 27.2 0\nEN\n"
        el = dict(rodzaj="druty", nr=[0], pole="dl")
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.nec")
            with open(p, "w") as fh:
                fh.write(t)
            for s in silnik.SILNIKI:
                w = wymiary.stroj(p, 90, 27.2, None, el, 4.5, 6.0, .001, "X", 73.0, silnik=s)
                self.assertTrue(w["ok"] and not w["brzeg"])
                self.assertAlmostEqual(w["x"] / (silnik.C_MHZ / 27.2), 0.4817, delta=0.004)      # polfalowy cienki dipol w rezonansie
                self.assertLess(abs(w["z"].imag), 0.7)
                z = silnik.oblicz(czytniki.wczytaj(p, 90, None, dict(druty={0: dict(dl=w["x"])})), silnik=s, prady=False)["Z"][0]
                self.assertLess(abs(z - w["z"]), 1e-6 * abs(z))
                self.assertEqual(w["krotnosc"], 3)
                self.assertLess(abs(w["zg"] - silnik.oblicz(czytniki.wczytaj(p, 270, None, dict(druty={0: dict(dl=w["x"])})), silnik=s, prady=False)["Z"][0]), 25)
            g = wymiary.stroj(p, 90, 27.2, None, el, 4.5, 6.0, .001, "SWR", 73.0)
            P = [silnik.swr(silnik.oblicz(czytniki.wczytaj(p, 90, None, dict(druty={0: dict(dl=x)})), prady=False)["Z"][0], 73.0) for x in np.linspace(4.5, 6, 61)]
            self.assertLessEqual(g["swr"], min(P) + 1e-6)
            self.assertFalse(wymiary.stroj(p, 90, 27.2, None, el, 4.5, 4.8, .001, "X", 73.0)["ok"])

    def test_okno(self):
        import time
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "02_piec_osmych_27.2.maa"), os.path.join(PRZ, "GP_5-8_4nec2_symbole.nec")])
        bledy = []
        o.report_callback_exception = lambda *a: bledy.append(a)

        def czekaj():
            t = time.time()
            while (o.zadania or o._stroi) and time.time() - t < 90:
                o.update()
                time.sleep(.02)
            self.assertFalse(o.zadania or o._stroi)
        try:
            o.withdraw()
            o.lista.selection_set("0")
            o.oblicz()
            czekaj()
            z0 = o.anteny[0].wynik["Z"][0]
            o.okno_wymiary()
            o.update()
            T = o.tab_wym
            naz = {T.item(i)["values"][0].split(" (")[0]: i for i in T.get_children()}
            T.selection_set(naz["Radiale"])
            o.update()
            o._wym_pola[0]["v"].set("2,5")          # bez Enter: wybor innego elementu nie gubi liczby
            T.selection_set(naz["Pionowy, koniec wolny"])
            o.update()
            a = o.anteny[0]
            self.assertEqual({v["dl"] for v in a.zmiany["druty"].values()}, {2.5})
            self.assertEqual(len(a.zmiany["druty"]), 16)
            self.assertTrue(a.nazwa.startswith("[zm.] "))
            self.assertTrue(o._nieaktualna(a) and not o._nieaktualna(o.anteny[1]))
            o._wym_pola[0]["v"].set("6,8")
            o._tabela()                             # odswiezenie listy nie kasuje wpisywanej liczby
            o.update()
            self.assertEqual(o._wym_pola[0]["v"].get(), "6,8")
            o._wym_wpis()
            o._wym_krok(1)
            self.assertAlmostEqual(a.zmiany["druty"][1]["dl"], 6.85)
            o._wym_pola[0]["v"].set("abc")
            o._wym_wpis()
            self.assertIn("wpisz liczbę", o.info_wym["text"])
            self.assertAlmostEqual(a.zmiany["druty"][1]["dl"], 6.85)
            o._wym_pokaz()
            o.oblicz()
            czekaj()
            self.assertNotEqual(a.wynik["Z"][0], z0)
            r = silnik.oblicz(czytniki.wczytaj(a.m.plik, 90, None, a.zmiany), prady=False)
            self.assertEqual(a.wynik["Z"][0], r["Z"][0])
            for i in range(o.karty.index("end")):
                o.karty.select(i)
                o.rysuj()
                o.update()
            self.assertIn("ZMIENIONE WYMIARY", o.txt.get("1.0", "end"))
            o._wym_kopia()
            self.assertEqual([b._nazwa for b in o.anteny[::2]], ["02_piec_osmych_27.2.maa", "02_piec_osmych_27.2.maa (2)"])
            self.assertEqual(o.anteny[2].zmiany, a.zmiany)
            b = o.anteny[2]
            self.assertIs(o._wym_a, b)
            o._wym_cofnij(True)
            self.assertIsNone(b.zmiany)
            self.assertIsNotNone(a.zmiany)
            # strojenie cewki w oknie
            i = next(i for i in T.get_children() if str(T.item(i)["values"][0]).startswith("Cewka"))
            T.selection_set(i)
            o.update()
            o.v_s1.set("0,5")
            o.v_s2.set("1,5")
            o.stroj()
            self.assertTrue(o._stroi, o.info_wym["text"])
            czekaj()
            self.assertIn("obc", b.zmiany, o.info_wym["text"])
            o.oblicz()
            czekaj()
            self.assertLess(abs(b.wynik["Z"][0].imag), 0.5)
            o.stroj()                               # przerwanie nic nie zmienia
            zm = repr(b.zmiany)
            o.stroj()
            self.assertFalse(o._stroi)
            self.assertEqual(repr(b.zmiany), zm)
            o.lista.selection_set("2")
            o.usun()
            o.update()
            self.assertIsNot(o._wym_a, b)
            self.assertEqual(bledy, [])
        finally:
            o.zamknij()


class Kabel(unittest.TestCase):
    """Kabel zasilajacy (0.4.6)."""
    def test_wzory(self):
        k = kabel.zrob(kabel.WLASNY, 100 / 27.2 * silnik.C_MHZ / 100 * .25 * .66, 50.0, .66, 0.0, 27.2)       # cwierc fali, bez strat
        self.assertLess(abs(kabel.przy_nadajniku(100 + 0j, 27.2, k) - 25), 1e-9)
        self.assertAlmostEqual(kabel.straty(100 + 0j, 27.2, k)[1], 0.0, 9)
        k = kabel.zrob("RG-58 C/U", 30)
        for z in (50 + 0j, 12 - 60j, 900 + 300j):
            self.assertLess(abs(kabel.przy_antenie(kabel.przy_nadajniku(z, 27.2, k), 27.2, k) - z), 1e-9 * abs(z))
        d, s = kabel.straty(50 + 0j, 27.2, k)
        self.assertAlmostEqual(d, s, 2)
        # wzor z podrecznikow (ARRL): strata przy SWR
        a, g = 10 ** (d / 10), abs((100 - 50) / (100 + 50))
        self.assertAlmostEqual(kabel.straty(100 + 0j, 27.2, k)[1], 10 * np.log10((a * a - g * g) / (a * (1 - g * g))), delta=0.1)
        # odbicie maleje o dwie straty dopasowania
        gz = abs((kabel.przy_nadajniku(100 + 0j, 27.2, k) - 50) / (kabel.przy_nadajniku(100 + 0j, 27.2, k) + 50))
        self.assertAlmostEqual(gz, g / a, delta=0.012)

    def test_simnec(self):
        """Wzorzec: klasa ac6la.Compute z SimNEC 5.6a1 wywolana bezposrednio (impedancja falowa i dB/100 m)."""
        for n, f, zc, a in (("Belden 8262 (RG-58C/U) AC6LA", 3.6, 51.2577 - 1.1902j, 2.57585), ("Belden 8262 (RG-58C/U) AC6LA", 27.2, 50.4604 - .4042j, 7.64238),
                            ("Wireman (552 LL)", 3.6, 380.3502 - 6.1516j, 1.17932), ("UTP (Cat 3)", 27.2, 101.4387 - .4911j, 19.09563), ("Times (LMR-400)", 27.2, 50.1832 - .1813j, 2.14534)):
            k = kabel.zrob(n, 100)
            self.assertLess(abs(kabel._linia(k, f)[0] - zc), 1.5e-4)
            self.assertAlmostEqual(kabel.tlumienie(k, f), a, 5)
            self.assertAlmostEqual(kabel.straty(kabel._linia(k, f)[0], f, k)[0], a, 5)
            self.assertLess(abs(kabel.przy_antenie(kabel.przy_nadajniku(30 - 20j, f, k), f, k) - (30 - 20j)), 1e-6)
        self.assertEqual(len(kabel.BAZA), 153 + len(kabel.Z_KARTY))
        for n, x in kabel.Z_KARTY.items():              # Belden H1000: karta producenta
            k = kabel.zrob(n, 100)
            for f, a in x[5].items():
                self.assertLess(abs(kabel.tlumienie(k, f) / a - 1), (x[4] + .5) / 100, (n, f))
            self.assertAlmostEqual(kabel.tlumienie(k, 27), 2.02, delta=.05)
        for n, (z, v, K, mn) in kabel.BAZA.items():
            self.assertTrue(10 <= z <= 1000 and .3 <= v <= 1 and min(K) >= 0, n)
            for f in (1.8, 27.2, 432.0):
                self.assertTrue(kabel.ocena(n, f)[0])
                d, s = kabel.straty(100 + 30j, f, kabel.zrob(n, 10))
                self.assertGreaterEqual(s, -1e-9, n)
        self.assertTrue(set(kabel.SPRAWDZONE) | set(kabel.WATPLIWE) <= set(kabel.BAZA))
        self.assertTrue(kabel.ocena("CommScope 830BM (75ohm) aprox", 27)[1])
        self.assertEqual(kabel.BAZA["M&P (HyperFlex 10)"][1], .87)
        # RG-58 i RG-213: SimNEC i karty Beldena zgodne przy 27 MHz
        for a, b in (("RG-58 C/U", "Belden 8262 (RG-58C/U) KN5L"), ("RG-213/U", "Belden 8267 (RG-213/U) KN5L"), ("LMR-400", "Times (LMR-400)")):
            self.assertLess(abs(kabel.tlumienie(kabel.zrob(a, 1), 27) / kabel.tlumienie(kabel.zrob(b, 1), 27) - 1), .05)

    def test_okno_simnec(self):
        import anteny_gui as G
        o = G.Okno([])
        bledy = []
        o.report_callback_exception = lambda *a: bledy.append(a)
        try:
            o.withdraw()
            o.okno_kabla()
            o.v_ks.set("rg-213 kn5l")
            self.assertEqual(o._kable_lista(), ["Belden 8267 (RG-213/U) KN5L", kabel.WLASNY, kabel.WLASNY_K])
            o.v_ks.set("")
            self.assertEqual(len(o._kable_lista()), 6 + len(kabel.BAZA) + 2)
            o.v_kd.set("20")
            for n in o._kable_lista():
                o.v_kt.set(n)
                o._kabel_typ()
                k = o._kabel() if n != kabel.WLASNY_K else None
                self.assertTrue(k is None or k["dl"] == 20)
            o.v_kt.set("Belden 8267 (RG-213/U) KN5L")
            o._kabel_typ()
            a = o._kabel()
            o.v_kt.set(kabel.WLASNY_K)                  # przepisane wartosci daja ten sam kabel
            self.assertEqual(kabel.przy_nadajniku(90 + 9j, 27, o._kabel()), kabel.przy_nadajniku(90 + 9j, 27, a))
            o.v_kk[1].set("x")
            with self.assertRaises(ValueError):
                o._kabel()
            o.update()
            self.assertEqual(bledy, [])
        finally:
            o.zamknij()

    def test_zgodny_z_linia_w_modelu(self):
        """Ten sam kabel wstawiony do modelu jako linia daje te sama impedancje."""
        t = "CE\nGW 1 21 0 0 -2.6 0 0 2.6 .001\nGE 0\nEX 0 1 11 0 1 0\nFR 0 1 0 0 27.2 0\nEN\n"
        m = z_tekstu(t)
        z = silnik.oblicz(m, prady=False)["Z"][0]
        k = kabel.zrob("RG-213/U", 17.3)
        m.sieci = [czytniki.Siec(("V", 1), (0, 11), czytniki.y_linia(50.0, 17.3, .66, tlum=kabel.tlumienie(k, 27.2) / 100, f_tlum=0.0))]
        m.zrodla = [czytniki.Zrodlo([("V", 1, 1.0)])]
        r = silnik.oblicz(m, prady=False)
        self.assertLess(abs(r["Z"][0] - kabel.przy_nadajniku(z, 27.2, k)), 1e-6 * abs(z))
        self.assertAlmostEqual(-10 * np.log10(r["sprawnosc_sieci"]), kabel.straty(z, 27.2, k)[1], 6)

    def test_katalog(self):
        for n, (_, _, p, _) in kabel.KABLE.items():
            if isinstance(p, dict):
                for f, a in p.items():
                    self.assertLess(abs(kabel.tlumienie(kabel.zrob(n, 1), f) / a - 1), 0.06, (n, f))
        self.assertAlmostEqual(kabel.tlumienie(kabel.zrob("LMR-400", 1), 50) * .3048, 0.9, delta=0.05)      # karta: 0,9 dB/100 ft

    def test_okno(self):
        import time
        import anteny_gui as G
        o = G.Okno([os.path.join(PRZ, "02_piec_osmych_27.2.maa")])
        bledy = []
        o.report_callback_exception = lambda *a: bledy.append(a)
        try:
            o.withdraw()
            o.v_fn.set("5")
            for f in (o.oblicz, o.licz_swr):
                f()
                t = time.time()
                while o.zadania and time.time() - t < 60:
                    o.update()
                    time.sleep(.02)
            a = o.anteny[0]
            z = a.swr[1].copy()
            self.assertIs(o._krzywa(a)[1], a.swr[1])
            o.okno_kabla()
            o.v_kt.set("RG-58 C/U")
            o.v_kd.set("25")
            o.v_msc.set(G.MSC[1])
            o._miejsce()
            k = kabel.zrob("RG-58 C/U", 25)
            wz = [kabel.przy_nadajniku(complex(q), float(f), k) for f, q in zip(a.swr[0], z)]
            self.assertTrue(np.allclose(o._krzywa(a)[1], wz))
            self.assertTrue((a.swr[1] == z).all())
            for n in ("swr", "smith"):
                o.karty.select(list(o.fig).index(n))
                o.rysuj()
                o.update()
                self.assertIn("PRZY NADAJNIKU", o.fig[n]._suptitle.get_text())
            self.assertAlmostEqual(o._swr_odczyt(27.2)[0][2], wz[2], 6)
            w = o._csv_swr()
            self.assertEqual({len(x.split(";")) for x in w}, {27})
            self.assertTrue(w[1].rsplit(";", 3)[0].endswith(";przy nadajniku;RG-58 C/U. 25 m"), w[1])
            # pomiar przez kabel: wraca na zaciski anteny
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "x.s1p")
                with open(p, "w") as fh:
                    fh.write("# MHz Z RI R 1\n" + "\n".join(f"{f} {q.real} {q.imag}" for f, q in zip(a.swr[0], wz)))
                o.dodaj_pomiar([p])
            o.v_kp.set(True)
            q = o.pomiary[0]
            self.assertIs(o._krzywa(q)[1], q.z)
            o.v_msc.set(G.MSC[0])
            o._kabel_zmiana()
            self.assertTrue(np.allclose(o._krzywa(q)[1], z, rtol=1e-6))
            self.assertIn("w antenie", o.txt_kab.get("1.0", "end"))
            o.karty.select(len(o.fig))
            o.rysuj()
            t = o.txt.get("1.0", "end")
            self.assertIn("KABEL ZASILAJĄCY", t)
            self.assertIn("przeliczony przez kabel", t)
            for zly in ("abc", "-3", "nan", ""):
                o.v_kd.set(zly)
                o.rysuj()
                o.update()
            self.assertEqual(o._wiersze_kabla(a), [])
            self.assertEqual(bledy, [])
        finally:
            o.zamknij()


if __name__ == "__main__":
    unittest.main(verbosity=2)
