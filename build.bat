@echo off
REM Builds dist\UnderlayNotes.exe. Run by double-clicking. Needs Python 3.11-3.13 from python.org.
REM Tools are started as "python -m ..." on purpose: python.exe is signed, while the small
REM pyinstaller.exe / pip-audit.exe launchers in .venv are not, and Smart App Control blocks those.
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
  echo Python is not installed. Get it from https://www.python.org/downloads/windows/
  echo and tick "Add python.exe to PATH" during setup. Then run this again.
  pause
  exit /b 1
)

if not exist .venv (
  echo Creating a private Python environment in .venv ...
  py -3 -m venv .venv || goto fail
)
call .venv\Scripts\activate.bat

REM The exe can't be replaced while it is running: check that first. The three Keep Engine 1.x
REM exes are removed too (Underlay Notes replaces all of them); same check for those.
for %%F in (dist\UnderlayNotes.exe dist\KeepEngine.exe dist\KeepEngine-NL.exe dist\KeepEngine-Google.exe) do (
  if exist "%%F" (
    del /q "%%F" 2>nul
    if exist "%%F" (
      echo.
      echo %%F is still running, so it can't be replaced.
      echo Close it first: right-click the yellow tray icon and choose Quit / Afsluiten.
      echo Then run build.bat again.
      pause
      exit /b 1
    )
  )
)

echo Installing pinned dependencies ...
python -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-build.txt || goto fail

echo Checking dependencies for known vulnerabilities (pip-audit) ...
python -m pip_audit -r requirements.txt -r requirements-build.txt
if errorlevel 1 (
  echo.
  echo pip-audit found a problem or could not check. The build is stopped.
  echo Update the version in requirements*.txt to the fixed one, then run this again.
  pause
  exit /b 1
)

echo Running tests ...
REM own temp folder: pytest's shared temp folder in %TEMP% can't always be cleaned up on Windows
python -m pytest -q -p no:cacheprovider --basetemp=.pytest_tmp tests || goto fail
rmdir /s /q .pytest_tmp 2>nul

set PYI_OPTS=--noconfirm --onefile --windowed --icon icon.ico --exclude-module tkinter --exclude-module unittest ^
  --exclude-module pkg_resources ^
  --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32timezone ^
  --collect-submodules icalendar --collect-data icalendar --collect-submodules recurring_ical_events ^
  --collect-submodules x_wr_timezone --collect-data tzdata --add-data "keep_engine/fonts:keep_engine/fonts"

REM The app's own Google / Microsoft sign-in keys (see README, "Sign-in keys"). Bundled only if present.
set PYI_DATA=
if exist client_google.json set PYI_DATA=%PYI_DATA% --add-data "client_google.json:."
if exist client_microsoft.txt set PYI_DATA=%PYI_DATA% --add-data "client_microsoft.txt:."
if not exist client_google.json echo Note: no client_google.json here, so Google sign-in asks for a client file.
if not exist client_microsoft.txt echo Note: no client_microsoft.txt here, so Microsoft sign-in is not available.

echo Building the exe ...
REM temporary build files go to %TEMP%: Google Drive or OneDrive can lock them in a synced folder
python -m PyInstaller --clean --workpath "%TEMP%\UnderlayNotes-build" %PYI_OPTS% %PYI_DATA% --name UnderlayNotes run.py || goto fail

for /f "delims=" %%v in ('python -c "import keep_engine; print(keep_engine.__version__)"') do set APPVER=%%v

REM ---- code signing (only when a certificate is set up; see README, "Code signing") ----
set THUMB=%UNDERLAY_SIGN_THUMBPRINT%
if "%THUMB%"=="" if exist signing-thumbprint.txt set /p THUMB=<signing-thumbprint.txt
set TSURL=%UNDERLAY_SIGN_TIMESTAMP%
if "%TSURL%"=="" set TSURL=http://timestamp.digicert.com
set SIGNTOOL=
if "%THUMB%"=="" goto nosign
for /f "delims=" %%i in ('where signtool 2^>nul') do if not defined SIGNTOOL set "SIGNTOOL=%%i"
if not defined SIGNTOOL call :find_signtool
if not defined SIGNTOOL goto pssign
echo Signing the exe ...
"%SIGNTOOL%" sign /sha1 %THUMB% /fd sha256 /tr %TSURL% /td sha256 /d "Underlay Notes" dist\UnderlayNotes.exe || goto fail
goto signed
:pssign
REM No Windows SDK: sign.ps1 uses the signer built into Windows PowerShell instead.
echo signtool.exe not found, so Windows' built-in PowerShell signing is used (that is fine).
set PSSIGN=1
echo Signing the exe ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign.ps1" -Thumbprint %THUMB% -Timestamp %TSURL% "%~dp0dist\UnderlayNotes.exe" || goto fail
goto signed
:nosign
echo Note: not signed (no certificate set up). Windows will warn people who download it.
:signed

REM ---- installer (only when Inno Setup 6 is installed: jrsoftware.org) ----
set ISCC=
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
REM Inno Setup 7 (the version jrsoftware.org recommends now) works too
for %%D in ("%LOCALAPPDATA%\Programs" "%ProgramFiles(x86)%" "%ProgramFiles%") do (
  for %%N in ("Inno Setup 7" "Inno Setup 7 (x64)" "Inno Setup 7 (x86)") do (
    if not defined ISCC if exist "%%~D\%%~N\ISCC.exe" set "ISCC=%%~D\%%~N\ISCC.exe"
  )
)
if not defined ISCC for /f "delims=" %%i in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%i"
if not defined ISCC for /d %%D in ("%LOCALAPPDATA%\Programs\Inno Setup*" "%ProgramFiles%\Inno Setup*" "%ProgramFiles(x86)%\Inno Setup*") do if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
if not defined ISCC goto noinstaller
echo Building the installer ...
if defined SIGNTOOL goto iscc_signed
if defined PSSIGN goto iscc_pssigned
"%ISCC%" /Q /DMyAppVersion=%APPVER% installer\UnderlayNotes.iss || goto fail
goto installer_built
:iscc_pssigned
"%ISCC%" /Q /DMyAppVersion=%APPVER% /DSIGN "/Ssigntool=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q%~dp0sign.ps1$q -Thumbprint %THUMB% -Timestamp %TSURL% $f" installer\UnderlayNotes.iss || goto fail
goto installer_built
:iscc_signed
"%ISCC%" /Q /DMyAppVersion=%APPVER% /DSIGN "/Ssigntool=$q%SIGNTOOL%$q sign /sha1 %THUMB% /fd sha256 /tr %TSURL% /td sha256 /d $qUnderlay Notes$q $f" installer\UnderlayNotes.iss || goto fail
:installer_built
REM the checksum file the app's updater checks the download against
python -c "import hashlib,sys; p=sys.argv[1]; open(p+'.sha256','w').write(hashlib.sha256(open(p,'rb').read()).hexdigest()+'  '+p.split('\\')[-1]+'\n')" dist\UnderlayNotes-Setup-%APPVER%.exe || goto fail
echo.
echo Done:
echo   %~dp0dist\UnderlayNotes.exe                  (the app on its own)
echo   %~dp0dist\UnderlayNotes-Setup-%APPVER%.exe   (the installer to hand out)
echo   %~dp0dist\UnderlayNotes-Setup-%APPVER%.exe.sha256
echo To publish an update: make a GitHub release named v%APPVER% and attach the installer and the .sha256 file.
goto done
:noinstaller
echo.
echo Done: %~dp0dist\UnderlayNotes.exe
echo NO INSTALLER was made: Inno Setup was not found.
echo Install Inno Setup 6 or 7 from jrsoftware.org/isdl.php and run this again.
:done
echo The first start moves Keep Engine's notes and settings over by itself.
pause
exit /b 0

:find_signtool
for /f "delims=" %%i in ('dir /b /s /o:-n "%ProgramFiles(x86)%\Windows Kits\10\bin\signtool.exe" 2^>nul ^| findstr /i "\\x64\\"') do if not defined SIGNTOOL set "SIGNTOOL=%%i"
exit /b 0

:fail
echo.
echo Something went wrong (see the messages above).
pause
exit /b 1
