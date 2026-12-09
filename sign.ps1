# Signs one file with the code signing certificate (Certum, via SimplySign Desktop), using the
# signer built into Windows PowerShell. build.bat uses this when signtool.exe (Windows SDK) isn't
# installed; Inno Setup calls it for the installer and the uninstaller.
# Usage: sign.ps1 -Thumbprint <thumbprint> [-Timestamp <url>] <file>
param(
    [Parameter(Mandatory = $true)][string]$Thumbprint,
    [string]$Timestamp = 'http://time.certum.pl',
    [Parameter(Mandatory = $true, Position = 0)][string]$File
)
$ErrorActionPreference = 'Stop'
$Thumbprint = $Thumbprint.Trim().Replace(' ', '').ToUpper()

$cert = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert -ErrorAction SilentlyContinue |
    Where-Object { $_.Thumbprint -eq $Thumbprint } | Select-Object -First 1
if (-not $cert) {
    Write-Host 'The code signing certificate was not found.' -ForegroundColor Red
    Write-Host 'Open SimplySign Desktop, right-click its tray icon, choose "Connect to SimplySign",'
    Write-Host 'log in with a code from the SimplySign app on your phone, then run build.bat again.'
    exit 1
}
if (-not (Test-Path -LiteralPath $File)) { Write-Host "File not found: $File" -ForegroundColor Red; exit 1 }

# The timestamp server is sometimes briefly unreachable: try a few times, with a fallback server.
$servers = @($Timestamp, $Timestamp, 'http://timestamp.digicert.com', 'http://time.certum.pl') | Select-Object -Unique
$servers = @($Timestamp) + $servers
foreach ($ts in $servers) {
    try {
        $r = Set-AuthenticodeSignature -LiteralPath $File -Certificate $cert -TimestampServer $ts -HashAlgorithm SHA256
        if ($r.Status -eq 'Valid' -and $r.TimeStamperCertificate) {
            Write-Host "Signed: $(Split-Path -Leaf $File)  (timestamp: $ts)" -ForegroundColor Green
            exit 0
        }
        Write-Host "Attempt with $ts gave: $($r.Status) $($r.StatusMessage)" -ForegroundColor Yellow
    } catch {
        Write-Host "Attempt with $ts failed: $_" -ForegroundColor Yellow
    }
    Start-Sleep -Seconds 3
}
Write-Host "Signing failed: $File" -ForegroundColor Red
Write-Host 'If SimplySign Desktop disconnected, reconnect it and run build.bat again.'
exit 1
