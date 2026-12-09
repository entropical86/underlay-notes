@echo off
REM Builds (and signs) only the installer from the already built and signed dist\UnderlayNotes.exe.
REM Retries a few times: antivirus scanning can briefly lock the new setup file
REM ("EndUpdateResource failed ... (110)").
setlocal
cd /d "%~dp0"
if not exist dist\UnderlayNotes.exe (
  echo dist\UnderlayNotes.exe is missing. Run build.bat first.
  goto fail
)
call .venv\Scripts\activate.bat
for /f "delims=" %%v in ('python -c "import keep_engine; print(keep_engine.__version__)"') do set APPVER=%%v

set THUMB=%UNDERLAY_SIGN_THUMBPRINT%
if "%THUMB%"=="" if exist signing-thumbprint.txt set /p THUMB=<signing-thumbprint.txt
set TSURL=%UNDERLAY_SIGN_TIMESTAMP%
if "%TSURL%"=="" set TSURL=http://timestamp.digicert.com

set ISCC=
for %%D in ("%LOCALAPPDATA%\Programs" "%ProgramFiles(x86)%" "%ProgramFiles%") do (
  for %%N in ("Inno Setup 6" "Inno Setup 7" "Inno Setup 7 (x64)" "Inno Setup 7 (x86)") do (
    if not defined ISCC if exist "%%~D\%%~N\ISCC.exe" set "ISCC=%%~D\%%~N\ISCC.exe"
  )
)
if not defined ISCC for /f "delims=" %%i in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%i"
if not defined ISCC (
  echo Inno Setup was not found. Install it from jrsoftware.org/isdl.php
  goto fail
)

set TRIES=0
:again
set /a TRIES+=1
echo Building the installer %APPVER% (attempt %TRIES%) ...
del /q "dist\UnderlayNotes-Setup-%APPVER%.exe" 2>nul
if "%THUMB%"=="" (
  "%ISCC%" /Q /DMyAppVersion=%APPVER% installer\UnderlayNotes.iss
) else (
  "%ISCC%" /Q /DMyAppVersion=%APPVER% /DSIGN "/Ssigntool=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q%~dp0sign.ps1$q -Thumbprint %THUMB% -Timestamp %TSURL% $f" installer\UnderlayNotes.iss
)
if not errorlevel 1 goto built
if %TRIES% GEQ 4 goto fail
echo Trying again in 15 seconds ...
timeout /t 15 /nobreak >nul
goto again

:built
python -c "import hashlib,sys; p=sys.argv[1]; open(p+'.sha256','w').write(hashlib.sha256(open(p,'rb').read()).hexdigest()+'  '+p.split('\\')[-1]+'\n')" dist\UnderlayNotes-Setup-%APPVER%.exe || goto fail
echo.
echo Checking the signatures ...
powershell -NoProfile -Command "Get-AuthenticodeSignature dist\UnderlayNotes.exe, dist\UnderlayNotes-Setup-%APPVER%.exe | Format-Table @{n='File';e={Split-Path -Leaf $_.Path}}, Status, @{n='Signed by';e={$_.SignerCertificate.Subject}} -AutoSize -Wrap"
echo.
echo Done:
echo   %~dp0dist\UnderlayNotes-Setup-%APPVER%.exe
echo   %~dp0dist\UnderlayNotes-Setup-%APPVER%.exe.sha256
pause
exit /b 0

:fail
echo.
echo Something went wrong (see the messages above).
pause
exit /b 1
