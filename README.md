# AntenyNEC

Darmowy program dla Windows do liczenia i porównywania anten, po polsku. Otwiera modele z MMANA-GAL, 4nec2 i EZNEC i pokazuje do 8 anten na jednym wykresie.

*[English summary below](#english)*

> **Wersja testowa 0.4.9_RC2.** Liczy anteny do **30.04.2027**, potem trzeba pobrać nowszą. Wersja oficjalna będzie darmowa i bez daty końca.
> Wyniki porównano z innymi programami, ale **nie z pomiarem prawdziwej anteny**.

## Co potrafi

- **Charakterystyki** w pionie i poziomie, zysk w dBi i dBd
- **SWR, Return Loss i wykres Smitha**, także razem z pomiarem z analizatora (`.s1p`)
- **Prąd i napięcie** wzdłuż promiennika i przeciwwag, na rysunku i w tabeli
- **Wysokość** ustawiana osobno dla każdej anteny, cztery rodzaje ziemi
- **Kreator** anten GP 1/4, GP 5/8, dipol, J-Pole i Yagi, także z rur teleskopowych
- **Strojenie wymiarów, dopasowanie, straty w kablu i pasmo pracy**
- **Dwa silniki obliczeń**, NEC2 i momwire, które można porównać
- **Ocena wiarygodności wyniku**: test zbieżności, test średniego zysku i ostrzeżenia
- Zapis do PNG, CSV, TXT, `.nec` oraz karty budowy PDF

| Program | Pliki |
|---|---|
| MMANA-GAL | `.maa` |
| NEC, 4nec2 | `.nec`, `.inp` |
| EZNEC | `.ez` |
| Analizatory antenowe | `.s1p`, `.s2p` (tylko S11) |

## Instalacja

Potrzebny jest Windows 10 lub 11 (64 bity), internet i ok. 0,5 GB na dysku. Uprawnienia administratora nie są potrzebne.

1. Wejdź w [Releases](../../releases) i rozwiń listę **Assets** (jest zwinięta). Pobierz `AntenyNEC_0.4.9_RC2.zip`, a nie „Source code”.
2. Kliknij ZIP prawym przyciskiem i wybierz „Wyodrębnij wszystkie…”. Program nie działa ze środka ZIP-a.
3. Uruchom `uruchom.bat`. Windows może pokazywać go jako „uruchom”. Przy pytaniu o nieznanego wydawcę wybierz „Uruchom”, bo program nie ma płatnego podpisu cyfrowego.
4. Za pierwszym razem program pokaże listę składników i **poprosi o zgodę na instalację**. Są to biblioteki z pypi.org oraz Python z python.org, jeśli go brakuje. Bez zgody nic się nie zainstaluje, ale program się nie uruchomi.

Instalację sprawdzono na czystym Windows 11 bez Pythona, na zwykłym koncie bez uprawnień administratora.

Przykładowe anteny są w folderze `przyklady`. Pełną pomoc otwiera klawisz **F1**.

**Usuwanie:** skasuj folder programu i folder `%LOCALAPPDATA%\AntenyNEC`. Pythona, jeśli nie jest potrzebny, odinstaluj w Ustawieniach Windows.

## Zgłaszanie błędów i pomysłów

W programie wybierz **Pomoc > „Zgłoś błąd lub pomysł…”**. Program przygotuje tekst, który możesz przeczytać i wysłać na adres **ei6kd@yahoo.ie**. Sam niczego nie wysyła.

Bardzo przyda się też pomiar prawdziwej anteny (`.s1p`) razem z jej modelem.

## Dokładność

| Porównanie | Wynik |
|---|---|
| Silnik NEC2 z 4nec2, 308 modeli | zysk do 0,1 dB we wszystkich, impedancja do 1% w 299 |
| EZNEC 7.0, 32 modele | 31 zgodnych do 1% i 0,05 dB |

To dowodzi zgodności z programami używającymi tej samej metody, a nie z prawdziwą anteną. Impedancja może być niepewna, zwłaszcza przy rurach o różnych średnicach i zasilaniu przy radialach. Program wtedy ostrzega. Przed budową sprawdź antenę pomiarem.

## Czego program nie liczy

- drutów zakopanych w ziemi i płatów powierzchniowych (SP/SM)
- izolacji drutów i pułapek LD 6 z 4nec2: pyta o zgodę i oznacza wynik jako niekompletny
- modeli wymagających NEC-4 lub NEC-5

Pełna lista jest w `CZYTAJ_TO.txt`.

## Licencja

Copyright © 2026 Robert Goryl EI6KD. Program jest na licencji **GNU GPL 3**, bez gwarancji: [LICENCJA.txt](LICENCJA.txt), [LICENSE.txt](LICENSE.txt). Swoje wyniki i wykresy możesz swobodnie publikować.

Program korzysta z [PyNEC / nec2++](https://github.com/tmolteno/python-necpp) i [momwire](https://github.com/stevenmburns/momwire). Pełna lista: [LICENCJE_INNYCH.txt](LICENCJE_INNYCH.txt).

MMANA-GAL, 4nec2 i EZNEC to nazwy należące do ich właścicieli. AntenyNEC nie jest z nimi powiązany.

## English

AntenyNEC is a free Windows program for modeling and comparing antennas. The interface and help are in Polish only.

- Opens MMANA-GAL (`.maa`), NEC/4nec2 (`.nec`, `.inp`) and EZNEC (`.ez`) models, up to 8 antennas on one chart
- Radiation patterns, SWR, Smith chart, currents and voltages, `.s1p` measurements
- Two engines: NEC2 (PyNEC) and momwire

This is a release candidate: it stops calculating after **30 April 2027**. The final version will be free with no end date. Results have been compared with other programs, not with a measured antenna.

**Install:** open [Releases](../../releases), expand **Assets**, download `AntenyNEC_0.4.9_RC2.zip`, extract it and run `uruchom.bat`. On first run it asks for consent before installing Python and the required libraries.

**Feedback:** ei6kd@yahoo.ie. **License:** GNU GPL 3, no warranty.
