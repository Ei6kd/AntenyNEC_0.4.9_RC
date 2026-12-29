# SPDX-License-Identifier: GPL-3.0-only
# AntenyNEC: instalacja Pythona i bibliotek. Uruchamia ją uruchom.bat, gdy czegoś brakuje.
# Bez zgody użytkownika w oknie niczego nie pobiera, nie instaluje i nie zapisuje.
# Kod wyjścia: 0 = gotowe, 1 = błąd, 2 = użytkownik nie wyraził zgody.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Program = 'AntenyNEC'
$Dane = Join-Path $env:LOCALAPPDATA 'AntenyNEC'
$Venv = Join-Path $Dane 'venv_0.4.4'
$Wymagania = Join-Path $PSScriptRoot 'requirements.txt'
$PyWersja = '3.13.17'
$PyAdres = "https://www.python.org/ftp/python/$PyWersja/python-$PyWersja-amd64.exe"
$PySha = '5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190'

function Test-Python($exe) {
    # Nadaje się: 64-bitowy (x64) Python 3.11-3.14 z oknami tkinter i możliwością utworzenia środowiska.
    if (-not $exe -or $exe -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $exe)) { return $false }
    try {
        & $exe -c "import sys,sysconfig,tkinter,venv,ensurepip; sys.exit(not (sysconfig.get_platform()=='win-amd64' and (3,11)<=sys.version_info[:2]<=(3,14)))" 2>$null | Out-Null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Find-Python {
    $lista = @()
    foreach ($w in '3.13', '3.12', '3.14', '3.11') {
        foreach ($r in 'HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore') {
            $k = Get-ItemProperty -LiteralPath "$r\$w\InstallPath" -ErrorAction SilentlyContinue
            if ($k.ExecutablePath) { $lista += $k.ExecutablePath }
        }
    }
    $lista += @(Get-Command python.exe -All -CommandType Application -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
    foreach ($p in $lista) { if (Test-Python $p) { return $p } }
    return $null
}

function Get-Opis($python) {
    $t = "Program $Program potrzebuje dodatkowych składników, których nie ma na tym komputerze.`r`n"
    $t += "Bez Twojej zgody nic nie zostanie pobrane ani zainstalowane.`r`n`r`nCO ZOSTANIE ZAINSTALOWANE`r`n`r`n"
    $n = 1
    if (-not $python) {
        $t += "1. Python $PyWersja (64-bitowy)`r`n"
        $t += "   Język, w którym napisano program. Pobieranie ok. 30 MB, na dysku do ok. 200 MB.`r`n"
        $t += "   Źródło: python.org (oficjalny instalator, program sprawdzi jego podpis cyfrowy)`r`n"
        $t += "   Miejsce: Twoje konto Windows. Licencja: PSF (darmowa).`r`n`r`n"
        $n = 2
    }
    $t += "$n. Biblioteki Pythona`r`n"
    $t += "   PyNEC i momwire (obliczanie anten), NumPy i SciPy (matematyka), Matplotlib (wykresy)`r`n"
    $t += "   oraz mniejsze biblioteki, których one wymagają.`r`n"
    $t += "   Pobieranie ok. 90 MB, na dysku ok. 330 MB.`r`n"
    $t += "   Źródło: pypi.org (oficjalny zbiór bibliotek Pythona)`r`n"
    $t += "   Miejsce: $Venv`r`n"
    $t += "   Licencje: swobodne, m.in. GPL, MIT i BSD. Spis: LICENCJE_INNYCH.txt`r`n`r`n"
    if ($python) { $t += "Python jest już na komputerze i nie będzie zmieniany:`r`n   $python`r`n`r`n" }
    $t += "WARTO WIEDZIEĆ`r`n`r`n"
    $t += "- Potrzebny jest internet. Instalacja trwa zwykle kilka minut i odbywa się tylko raz.`r`n"
    $t += "- Nie są potrzebne uprawnienia administratora.`r`n"
    $t += "- python.org i pypi.org zobaczą adres IP komputera, jak przy każdym pobieraniu.`r`n"
    $t += "  Program nie wysyła Twoich plików ani wyników.`r`n"
    $t += "- Jeśli się nie zgodzisz, nic się nie zmieni, ale program się nie uruchomi.`r`n"
    $t += "- Jak usunąć: skasuj folder $Dane"
    if (-not $python) { $t += "`r`n  oraz odinstaluj Python $PyWersja w Ustawieniach Windows (Aplikacje)." }
    return $t
}

function Show-Zgoda($python) {
    # True tylko wtedy, gdy użytkownik sam zaznaczył pole i nacisnął „Zainstaluj”.
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()
    $o = New-Object System.Windows.Forms.Form
    $o.Text = "$Program - zgoda na instalację"
    $o.AutoScaleDimensions = New-Object System.Drawing.SizeF(96, 96)
    $o.AutoScaleMode = 'Dpi'
    $o.ClientSize = New-Object System.Drawing.Size(660, 640)
    $o.MinimumSize = New-Object System.Drawing.Size(520, 400)
    $o.StartPosition = 'CenterScreen'
    $o.Font = New-Object System.Drawing.Font('Segoe UI', 10)
    $o.MaximizeBox = $false; $o.MinimizeBox = $false

    $n = New-Object System.Windows.Forms.Label
    $n.Text = 'Potrzebna jest Twoja zgoda na instalację'
    $n.Font = New-Object System.Drawing.Font('Segoe UI', 14, [System.Drawing.FontStyle]::Bold)
    $n.SetBounds(16, 12, 628, 32)
    $n.Anchor = 'Top,Left,Right'

    $t = New-Object System.Windows.Forms.TextBox
    $t.Multiline = $true; $t.ReadOnly = $true; $t.ScrollBars = 'Vertical'; $t.TabStop = $false
    $t.BackColor = [System.Drawing.Color]::White
    $t.Text = Get-Opis $python
    $t.SetBounds(16, 50, 628, 488)
    $t.Anchor = 'Top,Bottom,Left,Right'

    $z = New-Object System.Windows.Forms.CheckBox
    if ($python) { $z.Text = 'Zgadzam się na pobranie i instalację bibliotek' }
    else { $z.Text = 'Zgadzam się na pobranie i instalację Pythona oraz bibliotek' }
    $z.SetBounds(18, 548, 620, 28)
    $z.Anchor = 'Bottom,Left,Right'

    $i = New-Object System.Windows.Forms.Button
    $i.Text = 'Zainstaluj'; $i.Enabled = $false; $i.DialogResult = 'OK'
    $i.SetBounds(360, 588, 135, 36); $i.Anchor = 'Bottom,Right'
    $a = New-Object System.Windows.Forms.Button
    $a.Text = 'Nie zgadzam się'; $a.DialogResult = 'Cancel'
    $a.SetBounds(505, 588, 139, 36); $a.Anchor = 'Bottom,Right'
    $z.Add_CheckedChanged({ $i.Enabled = $z.Checked }.GetNewClosure())

    $o.Controls.AddRange(@($z, $i, $a, $n, $t))
    $o.CancelButton = $a
    $o.Add_Shown({ $o.TopMost = $true; $o.Activate(); $o.TopMost = $false; [void]$z.Focus() }.GetNewClosure())
    $w = $o.ShowDialog()
    $tak = ($w -eq [System.Windows.Forms.DialogResult]::OK) -and $z.Checked
    $o.Dispose()
    return $tak
}

function Show-Komunikat($tekst, $ikona) {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($tekst, $Program, 'OK', $ikona)
}

function Get-Plik($adres, $cel) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $adres -OutFile $cel -UseBasicParsing
}

function Test-Instalator($plik) {
    if ((Get-FileHash -LiteralPath $plik -Algorithm SHA256).Hash -ne $PySha) { return $false }
    $p = Get-AuthenticodeSignature -LiteralPath $plik
    return ($p.Status -eq 'Valid') -and ($p.SignerCertificate.Subject -like 'CN=Python Software Foundation,*')
}

function Start-Instalator($plik) {
    $a = '/passive InstallAllUsers=0 InstallLauncherAllUsers=0 Include_launcher=0 PrependPath=0 AssociateFiles=0 Shortcuts=0 Include_test=0 Include_tcltk=1 Include_pip=1'
    return (Start-Process -FilePath $plik -ArgumentList $a -Wait -PassThru).ExitCode
}

function Install-Python {
    $k = Join-Path ([IO.Path]::GetTempPath()) ("AntenyNEC_" + [Guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $k)
    try {
        $plik = Join-Path $k "python-$PyWersja-amd64.exe"
        Write-Host "Pobieram Python $PyWersja z python.org (ok. 30 MB)..."
        try { Get-Plik $PyAdres $plik } catch { throw "Nie udało się pobrać Pythona. Sprawdź internet i spróbuj ponownie.`n`n$($_.Exception.Message)" }
        if (-not (Test-Instalator $plik)) { throw 'Pobrany instalator Pythona nie przeszedł kontroli podpisu, więc go nie uruchomiono. Spróbuj ponownie później.' }
        Write-Host 'Instaluję Python. Postęp widać w osobnym oknie...'
        $kod = Start-Instalator $plik
        if ($kod -eq 1602) { throw 'Instalacja Pythona została przerwana.' }
        if ($kod -notin 0, 1641, 3010) { throw "Instalator Pythona zgłosił błąd $kod. Możesz zainstalować Python 3.13 (64-bitowy) ręcznie z python.org i ponownie uruchomić uruchom.bat." }
    } finally { Remove-Item -LiteralPath $k -Recurse -Force -ErrorAction SilentlyContinue }
}

function Install-Biblioteki($python) {
    if (Test-Path -LiteralPath $Venv) {
        # Niedokończona lub uszkodzona instalacja z wcześniejszej próby.
        try { Remove-Item -LiteralPath $Venv -Recurse -Force } catch { throw "Nie można odświeżyć bibliotek. Zamknij wszystkie okna AntenyNEC i spróbuj ponownie.`n`n$Venv" }
    }
    [void](New-Item -ItemType Directory -Path $Dane -Force)
    Write-Host 'Przygotowuję folder na biblioteki...'
    & $python -m venv $Venv | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Nie udało się utworzyć folderu na biblioteki:`n$Venv" }
    Write-Host 'Pobieram i instaluję biblioteki z pypi.org (ok. 90 MB)...'
    $log = Join-Path $Dane 'instalacja.log'
    # Polskie litery w ścieżkach mają być czytelne także w komunikatach pip.
    $env:PYTHONUTF8 = '1'
    try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
    & (Join-Path $Venv 'Scripts\python.exe') -m pip install --disable-pip-version-check --only-binary=:all: --log $log -r $Wymagania | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Nie udało się zainstalować bibliotek. Sprawdź internet i miejsce na dysku, potem spróbuj ponownie.`n`nSzczegóły: $log" }
    & (Join-Path $Venv 'Scripts\python.exe') -c "import tkinter,numpy,matplotlib,PyNEC,momwire" | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Biblioteki zainstalowano, ale nie dają się uruchomić.`n`nSzczegóły: $log" }
    Set-Content -LiteralPath (Join-Path $Venv 'gotowe.txt') -Value 'ok' -Encoding ASCII
}

function Start-Instalacja {
    try {
        if (-not [Environment]::Is64BitOperatingSystem) { throw 'Program wymaga 64-bitowego systemu Windows.' }
        Write-Host 'Sprawdzam, czego brakuje...'
        $python = Find-Python
        Write-Host 'Otworzyło się okno z pytaniem o zgodę na instalację. Odpowiedz w nim.'
        if (-not (Show-Zgoda $python)) {
            Write-Host 'Brak zgody. Niczego nie pobrano ani nie zainstalowano.'
            Show-Komunikat "Nie wyrażono zgody, więc niczego nie zainstalowano.`n`nProgram nie może działać bez tych składników. Jeśli zmienisz zdanie, uruchom ponownie uruchom.bat." 'Information'
            return 2
        }
        if (-not $python) {
            Install-Python
            $python = Find-Python
            if (-not $python) { throw 'Python został zainstalowany, ale program nie może go znaleźć. Uruchom komputer ponownie i jeszcze raz otwórz uruchom.bat.' }
        }
        Install-Biblioteki $python
        Write-Host 'Instalacja zakończona.'
        return 0
    } catch {
        Write-Host "BŁĄD: $($_.Exception.Message)"
        Show-Komunikat $_.Exception.Message 'Error'
        return 1
    }
}

if ($MyInvocation.InvocationName -ne '.') { exit (Start-Instalacja) }
