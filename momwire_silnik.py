# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
"""Drugi silnik programu: momwire (metoda momentow, funkcje sklejane 2. stopnia; licencja MIT).

Z momwire pochodza tylko macierz admitancji portow i prady w drutach. Obwod zasilania, obciazenia skupione, pole dalekie,
test sredniego zysku i napiecia liczy program, tak samo dla obu silnikow.
"""
import math
import os
import warnings

# Program liczy kilka modeli naraz w osobnych procesach: kazdy dostaje tylko czesc rdzeni.
for _n in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_n, str(max(1, (os.cpu_count() or 4) // 4)))

import numpy as np

C_MHZ = 299.792458
ETA0 = 376.730313668
GAUSS = (0.5 - 0.5 / math.sqrt(3), 0.5 + 0.5 / math.sqrt(3))       # 2 punkty calkowania w kazdym segmencie


class BladMomwire(Exception):
    pass


def _import():
    try:
        from momwire.deck import build_solver, parse
    except ImportError as e:
        raise BladMomwire(f"Brak biblioteki momwire ({e}). Uruchom program przez uruchom.bat z tego folderu albo wybierz silnik NEC2.") from None
    return build_solver, parse


def _po_polsku(e):
    """Odmowa silnika momwire jako zrozumialy komunikat."""
    n, t = type(e).__name__, " ".join(str(e).split())
    if isinstance(e, MemoryError):
        return "Za mało pamięci dla tego modelu w silniku momwire. Zmniejsz liczbę segmentów albo wybierz silnik NEC2."
    if n == "StandOffFloorError":
        return "Silnik momwire nie liczy drutu leżącego tak blisko gruntu (odległość rzędu promienia drutu). Podnieś antenę albo wybierz silnik NEC2."
    return f"Silnik momwire nie policzył tego modelu: {t[:300]}" + ("…" if len(t) > 300 else "")


def impedancja_drutu(f, r, rho):
    """Impedancja wewnetrzna okraglego drutu [ohm/m] dla dowolnej glebokosci wnikania pradu (funkcje Bessela)."""
    from scipy.special import ive
    g = np.sqrt(2j * math.pi * f * 1e6 * 4e-7 * math.pi / rho)
    return complex(g * rho / (2 * math.pi * r) * ive(0, g * r) / ive(1, g * r))


class Uklad:
    """Rozwiazany model: macierz Y portow i prady dla dowolnych napiec portow."""

    def __init__(self, m, f, ziemia, eps, sigma, h, porty, bez_strat=False):
        build_solver, parse = _import()
        self.m, self.f, self.ziemia, self.eps, self.sigma, self.h = m, f, ziemia, float(eps), float(sigma), h
        self.lam, self.porty = C_MHZ / f, list(porty)
        ob = {}
        for q in m.obciazenia:
            z = complex(q.z(f))
            ob[(q.drut, q.seg)] = ob.get((q.drut, q.seg), 0) + (1j * z.imag if bez_strat else z)
        # szczeliny: porty zasilania, potem miejsca obciazen bez portu
        self.szcz = self.porty + [p for p, z in ob.items() if p not in self.porty and z]
        self.ZL = np.array([ob.get(p, 0) for p in self.szcz], complex)
        w = ["CE"]
        for i, d in enumerate(m.druty, 1):
            w.append(f"GW {i} {d.seg} " + " ".join(f"{float(x):.15g}" for x in (d.p1[0], d.p1[1], d.p1[2] + h, d.p2[0], d.p2[1], d.p2[2] + h, d.r)))
        w.append("GE 0" if ziemia == "wolna" else "GE 1")
        if not bez_strat:
            # nie karta LD 5: momwire czyta ja jak nec2c, wzorem waznym tylko przy glebokosci wnikania << promien
            for i, d in enumerate(m.druty, 1):
                if d.rho:
                    z = impedancja_drutu(f, d.r, d.rho)
                    w.append(f"LD 2 {i} 0 0 {z.real:.12g} {z.imag / (2e6 * math.pi * f):.12g} 0")
        w.append({"wolna": "GN -1", "idealna": "GN 1", "mininec": "GN 1"}.get(ziemia) or f"GN 2 0 0 0 {self.eps:.12g} {self.sigma:.12g}")
        if m.ek:
            w.append("EK 0")
        w += [f"EX 0 {a + 1} {s} 0 1 0" for a, s in self.szcz] + [f"FR 0 1 0 0 {f:.12g} 0", "XQ", "EN"]
        with warnings.catch_warnings(record=True) as ost:
            warnings.simplefilter("always")
            try:
                b = build_solver(parse("\n".join(w)), basis="bs2")
                s = b.solver.compute_port_solution()
            except Exception as e:
                raise BladMomwire(_po_polsku(e)) from e
        self.uwagi = sorted({" ".join(str(x.message).split()) for x in ost} | {" ".join(str(x).split()) for x in b.advisories})
        self.solver = b.solver
        self._geometria()
        # momwire idzie po drutach we wlasnym kierunku: znak napiecia i pradu portu wraca do kierunku drutu z pliku
        self.nr = [self.start[a] + s - 1 for a, s in self.szcz]
        idx = [b.ports.feed_ports[k] for k in range(len(self.szcz))]
        q = self.znak[self.nr]
        Y = np.asarray(s.y)[np.ix_(idx, idx)] * q[:, None] * q[None, :]
        self._c = np.asarray(s.coeffs)[:, idx] * q[None, :]
        self._Y = np.linalg.solve(np.eye(len(q)) + Y * self.ZL[None, :], Y)     # obciazenia w szereg ze szczelinami
        if not np.isfinite(self._Y).all():
            raise BladMomwire("Silnik momwire zwrócił błędne liczby. Sprawdź geometrię modelu albo wybierz silnik NEC2.")

    def Y(self):
        n = len(self.porty)
        return self._Y[:n, :n]

    def _geometria(self):
        """Polozenie kazdego segmentu modelu na lamanych momwire: numer lamanej, dlugosc luku i zwrot."""
        A, B, W = [], [], []
        self.start = np.cumsum([0] + [d.seg for d in self.m.druty])
        for i, d in enumerate(self.m.druty):
            p, q = np.array(d.p1, float) + (0, 0, self.h), np.array(d.p2, float) + (0, 0, self.h)
            t = np.arange(d.seg + 1)[:, None] / d.seg
            P = p + (q - p) * t
            A.append(P[:-1])
            B.append(P[1:])
            W += [i] * d.seg
        self.A, self.B = np.concatenate(A), np.concatenate(B)
        self.dl = np.linalg.norm(self.B - self.A, axis=1)
        self.t = (self.B - self.A) / self.dl[:, None]
        C, n = (self.A + self.B) / 2, len(self.dl)
        self.lam_nr, self.luk, self.znak, naj = np.full(n, -1), np.zeros(n), np.ones(n), np.full(n, np.inf)
        for w, L in enumerate(self.solver.wires_polylines):
            L = np.asarray(L, float)
            s0 = 0.0
            for p, q in zip(L[:-1], L[1:]):
                dl = float(np.linalg.norm(q - p))
                if dl <= 0:
                    continue
                e = (q - p) / dl
                x = (C - p) @ e
                odl = np.linalg.norm(C - p - x[:, None] * e, axis=1)
                kos = self.t @ e
                ok = (x > 0) & (x < dl) & (abs(kos) > 0.999) & (odl < naj)
                self.lam_nr[ok], self.luk[ok], self.znak[ok], naj[ok] = w, s0 + x[ok], np.sign(kos[ok]), odl[ok]
                s0 += dl
        if (naj > 1e-3 * self.dl).any():
            raise BladMomwire("Nie udało się dopasować prądów silnika momwire do drutów modelu. Wybierz silnik NEC2.")

    def prad(self, V, x):
        """Prad w punktach x (ulamki dlugosci segmentu od jego poczatku): tablica [segment, punkt], kierunek jak w pliku."""
        Vs = np.zeros(len(self.szcz), complex)
        Vs[:len(V)] = V
        Vs = Vs - self.ZL * (self._Y @ Vs)          # napiecie na samej szczelinie, bez spadku na obciazeniu
        c = self._c @ Vs
        s = self.luk[:, None] + (np.asarray(x)[None, :] - 0.5) * self.dl[:, None] * self.znak[:, None]
        out, S, gdzie = np.zeros(s.shape, complex), [], []
        for w, L in enumerate(self.solver.wires_polylines):
            k = np.nonzero(self.lam_nr == w)[0]
            v = s[k].ravel()
            o = np.argsort(v, kind="stable")
            dlug = float(np.linalg.norm(np.diff(np.asarray(L, float), axis=0), axis=1).sum())
            S.append(np.clip(v[o], 0.0, dlug))
            gdzie.append((k, o))
        for (k, o), I in zip(gdzie, self.solver.currents_at_knots(c, S)):
            q = np.zeros(len(o), complex)
            q[o] = np.asarray(I)
            out[k] = q.reshape(len(k), -1)
        return out * self.znak[:, None]

    def moc(self, V):
        """Moc oddana przez porty [W], amplitudy szczytowe."""
        return float((V * np.conj(self.Y() @ V)).real.sum()) / 2

    def pole(self, V, th, ph, ziemia=None):
        """Zysk [liniowo] skladowej pionowej i poziomej, tablice [theta, phi], wzgledem mocy z portow."""
        ziemia = ziemia or self.ziemia
        I = self.prad(V, GAUSS)
        r = np.concatenate([self.A + g * (self.B - self.A) for g in GAUSS])
        M = np.concatenate([I[:, i, None] * self.t * (self.dl / 2)[:, None] for i in range(2)])
        k = 2 * math.pi / self.lam
        lustro = np.array([-1.0, -1.0, 1.0])
        cf, sf = np.cos(np.radians(ph)), np.sin(np.radians(ph))
        rx = np.outer(cf, r[:, 0]) + np.outer(sf, r[:, 1])
        ec = self.eps - 60j * self.sigma * self.lam
        gv, gh = np.zeros((2, len(th), len(ph)))
        for i, a in enumerate(np.radians(th)):
            st, ct = math.sin(a), math.cos(a)
            E, pz = np.exp(1j * k * st * rx), np.exp(1j * k * ct * r[:, 2])
            theta = np.stack((ct * cf, ct * sf, np.full(len(cf), -st)), 1)
            D = E @ (M * pz[:, None])
            et, ef = (D * theta).sum(1), -D[:, 0] * sf + D[:, 1] * cf
            if ziemia != "wolna":
                O = E @ (M * lustro * np.conj(pz)[:, None])         # odbicie jak od idealnej ziemi
                ot, of = (O * theta).sum(1), -O[:, 0] * sf + O[:, 1] * cf
                rv, rh = 1.0, -1.0
                if ziemia != "idealna":                             # wspolczynniki Fresnela
                    w = np.sqrt(ec - st ** 2)
                    rv, rh = (ec * ct - w) / (ec * ct + w), (ct - w) / (ct + w)
                et, ef = et + rv * ot, ef - rh * of
            gv[i], gh[i] = np.abs(et) ** 2, np.abs(ef) ** 2
        n = ETA0 * k * k / (8 * math.pi * self.moc(V))
        return gv * n, gh * n

    def sredni_zysk(self, V, dph):
        """Moc wypromieniowana / moc z portow. Tylko wolna przestrzen albo idealna ziemia."""
        pol = self.ziemia != "wolna"
        P = np.concatenate((self.A, self.B))
        roz = np.ptp(P, axis=0)
        if pol:
            roz[2] = 2 * P[:, 2].max()
        n = max(48, int(1.3 * 2 * math.pi * float(np.linalg.norm(roz)) / self.lam) + 32)
        x, w = np.polynomial.legendre.leggauss(n)
        if pol:
            x, w = (x + 1) / 2, w / 2
        a, b = self.pole(V, np.degrees(np.arccos(x)), np.arange(0, 360, dph))
        return float(((a + b).mean(1) * w).sum() / 2)

    def prady_ladunki(self, V):
        """(prad w srodku segmentu [A], srednia gestosc ladunku segmentu [C/m]) z rownania ciaglosci."""
        I = self.prad(V, (0.0, 0.5, 1.0))
        return I[:, 1], 1j * (I[:, 2] - I[:, 0]) / self.dl / (2e6 * math.pi * self.f)
