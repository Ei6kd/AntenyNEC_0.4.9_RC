# Reguła projektu AntenyNEC

> **Dokładność naukowa i funkcjonalność użytkowania.**
> Wynik ma być prawdziwy, a użytkownik ma widzieć, co oznacza i od czego zależy.

Obie części obowiązują jednocześnie. Gdy się wykluczają, pierwszeństwo ma prawdziwość wyniku, a program wyjaśnia użytkownikowi, dlaczego coś ogranicza.

## 1. Dokładność naukowa

1. **Bez cichych zmian.** Każde zaokrąglenie, pominięcie lub założenie jest pokazane użytkownikowi. Wpisana wartość jest liczona dokładnie albo program mówi, że użył innej.
2. **Warunki przy wyniku.** Częstotliwość, rodzaj ziemi i silnik są podane na każdym wykresie charakterystyk i w każdym eksporcie danych.
3. **Bez porównywania różnych warunków po cichu.** Gdy anteny liczono inaczej, wykres zawiera ostrzeżenie.
4. **Wynik nieustalony nie udaje pewnego.** Służą do tego test średniego zysku (dobry 0,95–1,05) i test zbieżności na 3–4 podziałach (zysk 0,1 dB, impedancja 5 %, SWR 0,025 współczynnika odbicia, rezonans 0,25 %). Progi są umowne i ustalone z góry. Zysk, impedancja i SWR mają osobne oceny.
5. **Silnik sprawdzany z teorią.** Po każdej zmianie obliczeń test na antenach wzorcowych musi przejść w całości.
6. **Odróżnianie obliczenia od pomiaru.** Program opisuje model, nie prawdziwą antenę. Mówi, czego model nie obejmuje.
7. **Odmowa zamiast zgadywania.** Pliku, którego program nie rozumie, nie wczytuje „na oko”.
8. **Progi mają podane źródło.** Jeśli próg jest umowny, jest to napisane.
9. **Wynik niekompletny jest oznaczony.** Gdy program pomija część pliku zmieniającą wynik, pyta o zgodę i trwale oznacza wynik.
10. **Trzy różne dowody.** Zgodność z innym programem NEC2 sprawdza wykonanie, zgodność z inną metodą (momwire, MMANA) sprawdza obliczenie, a dopiero pomiar sprawdza zgodność z prawdziwą anteną. Nie wolno ich mieszać.

## 2. Funkcjonalność użytkowania

1. **Każde ustawienie daje widoczny skutek** albo komunikat, dlaczego skutku nie ma.
2. **Każde ustawienie ma opis**, co zmienia i na którym wykresie.
3. **Widać, czy wykres jest aktualny.** Po zmianie ustawień pojawia się ostrzeżenie do czasu ponownego obliczenia.
4. **Komunikat o błędzie mówi, co zrobić**, po polsku i bez żargonu.
5. **Ta sama skala podczas porównywania.** Wykres nie zmienia skali, gdy zmienia się tylko kierunek.
6. **Program działa na laptopie** (1366 × 768) i nie zawiesza okna podczas obliczeń.
7. **Pliki użytkownika są nietykalne.** Program nie nadpisuje pliku źródłowego.

## 3. Lista kontrolna przed wydaniem wersji

- [ ] Test na antenach wzorcowych: wszystko zgodne
- [ ] Wyniki przykładów zgodne z poprzednią wersją albo różnica wyjaśniona
- [ ] Każde ustawienie zmienione w oknie: jest skutek lub komunikat
- [ ] Błędne wpisy (litery, zero, wartości ujemne) nie zawieszają programu
- [ ] Uszkodzone i nieznane pliki są odrzucane z wyjaśnieniem
- [ ] Okno sprawdzone przy 1366 × 768
- [ ] Sprawdzone na Windows przez użytkownika
- [ ] Lista zmian i znane ograniczenia dopisane do `CZYTAJ_TO.txt`
- [ ] Uzupełnione `podsumowanie_sesji.md`

## 4. Stan wersji 0.4.9_RC2

| Punkt | Stan |
|---|---|
| Pomiar prawdziwej anteny | **brak**, odłożony; dokładność nie jest potwierdzona pomiarem |
| Instalacja na komputerze bez Pythona | działa na czystym Windows 11 (maszyna wirtualna, zwykłe konto); Windows 10 i inne antywirusy niesprawdzone |
| Testy regresji | 135 z 135 |
| Uszkodzone pliki | ok. 41 tys. losowo zepsutych plików: tylko zrozumiałe komunikaty, bez zawieszeń |
| Data ważności wersji testowej | 30.04.2027 (`waznosc.py`); w wersji oficjalnej ustawić `WAZNA_DO = None` |
| Porównanie z silnikiem NEC2 `nec2dxs1K5.exe` z 4nec2 | 308 modeli: zysk do 0,1 dB we wszystkich, impedancja do 1 % w 299 |
| Porównanie z EZNEC 7.0 | 32 modele: 31 do 1 % i 0,05 dB; Elevrad2 (radiale 1,8 cm nad gruntem) 5,4 %, z ostrzeżeniem |
| Silnik momwire 0.110.0 | przy skokach średnicy zgodny z MMANA i stabilny przy zagęszczaniu; niesprawdzony pomiarem |
| Skok średnicy rur | korekcja Leesona dla prostych elementów bliskich rezonansu, w pozostałych przypadkach ostrzeżenie z powodem |
| Pomiar .s1p | odczyt sprawdzony na 37 plikach z analizatora VNWA (bez pomiaru anteny) |
| Rozkład prądu | zgodny z silnikiem 4nec2 do 0,04 % |
| Napięcie na drucie | prawo indukcji spełnione do 0,2 % na segment (kontrola wewnętrzna, wolna przestrzeń); nad gruntem rzeczywistym przybliżone |
