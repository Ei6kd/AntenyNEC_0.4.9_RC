# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Robert Goryl EI6KD
"""Data waznosci wersji testowej (RC) i adresy dla uzytkownika.

Wersja oficjalna: WAZNA_DO = None i program dziala bez ograniczen.
"""
import datetime
import os
import platform
import re

WAZNA_DO = datetime.date(2027, 4, 30)       # ostatni dzien, w ktorym program liczy; None = bez konca
PRZYPOMNIENIE = 14                          # tyle dni wczesniej zaczyna przypominac
# Gdy adres jest pusty, program odsyla do miejsca, z ktorego uzytkownik ma program.
ADRES_POBIERANIA = "https://github.com/Ei6kd/AntenyNEC_0.4.9_RC/releases"
ADRES_ZGLOSZEN = "ei6kd@yahoo.ie"

dzis = datetime.date.today


def data():
    return f"{WAZNA_DO:%d.%m.%Y}" if WAZNA_DO else ""


def zostalo():
    """Ile dni zostalo, liczac dzisiejszy; 0 lub mniej = po terminie; None = bez konca."""
    return (WAZNA_DO - dzis()).days + 1 if WAZNA_DO else None


def wygasla():
    return WAZNA_DO is not None and zostalo() <= 0


def _skad():
    return f"Nową wersję pobierz stąd: {ADRES_POBIERANIA}" if ADRES_POBIERANIA else "Nowej wersji szukaj tam, skąd masz ten program."


def komunikat():
    """Tekst do okna przy starcie albo None, gdy nie ma o czym mowic."""
    n = zostalo()
    if n is None or n > PRZYPOMNIENIE:
        return None
    if n > 0:
        ile = "Dziś jest ostatni dzień działania tej wersji testowej." if n == 1 else f"Ta wersja testowa działa do {data()}. Zostało dni: {n}, licząc dzisiejszy."
        return f"{ile}\n\n{_skad()}"
    return (f"Ta wersja testowa działała do {data()} i już nie liczy anten.\n\n{_skad()}\n\n"
            "Pliki anten są nietknięte. Nadal możesz je otwierać, oglądać geometrię, zapisywać jako .nec lub .maa i czytać pomoc.\n"
            "Jeśli data w komputerze jest błędna, popraw ją i uruchom program ponownie.")


def bez_danych(t):
    """Usuwa z tekstu folder domowy i nazwe uzytkownika komputera."""
    dom = os.path.expanduser("~")
    for x in {dom, dom.replace("\\", "/"), dom.replace("\\", "\\\\")}:
        if len(x) > 3:
            t = re.sub(re.escape(x), "~", t, flags=re.I)
    return re.sub(r"(?i)([a-z]:[\\/]+(?:users|użytkownicy)[\\/]+)[^\\/\r\n\"']+", r"\1…", t)


def system():
    return f"{platform.system()} {platform.release()} ({platform.version()}), Python {platform.python_version()}, procesorów logicznych: {os.cpu_count()}"
