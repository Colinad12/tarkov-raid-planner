# Laedt das portable ("embeddable") Python von python.org in einen Ordner. Kein Installer, keine Admin-Rechte.
# Aufruf: powershell -File get-python.ps1 -Target <Ordner>
# Bricht bei neuen Python-Versionen zuerst: $Version muss auf python.org als embed-amd64.zip existieren.
param([Parameter(Mandatory = $true)][string]$Target, [string]$Version = "3.13.9")

$ErrorActionPreference = "Stop"
$url = "https://www.python.org/ftp/python/$Version/python-$Version-embed-amd64.zip"
$zip = Join-Path ([System.IO.Path]::GetTempPath()) ("python-embed-" + [guid]::NewGuid().ToString("N") + ".zip")
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Write-Host "Lade $url ..."
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    if ((Get-Item $zip).Length -lt 5MB) { throw "Die Datei ist zu klein, der Download ist unvollstaendig." }
    if (Test-Path $Target) { Remove-Item $Target -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $Target -Force
    $exe = Join-Path $Target "python.exe"
    $version = & $exe -c "import sys; print(sys.version.split()[0])"
    if ($LASTEXITCODE -ne 0) { throw "python.exe laesst sich nicht starten." }
    Write-Host "Python $version bereit in $Target"
} catch {
    Write-Host "Fehler: $($_.Exception.Message)"
    if (Test-Path $Target) { Remove-Item $Target -Recurse -Force -ErrorAction SilentlyContinue }
    exit 1
} finally {
    if (Test-Path $zip) { Remove-Item $zip -Force -ErrorAction SilentlyContinue }
}
