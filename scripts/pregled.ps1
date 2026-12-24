# Lokalni pregled sajta jednom komandom (docs/PREGLED.md), iz korena repoa:
#
#   powershell -ExecutionPolicy Bypass -File scripts\pregled.ps1           # upali i otvori pregledac
#   powershell -ExecutionPolicy Bypass -File scripts\pregled.ps1 -Ugasi    # ugasi sve sto je upalila
#
#   powershell -ExecutionPolicy Bypass -File scripts\pregled.ps1 -BezPregledaca    # upali, a pregledac ne otvara
#
# Radi samo nad bazom za pregled (port 5435). Razvojnu (5432) i test bazu (5433) ne dira.
# Gasi samo programe koje je sama pokrenula: pamti njihov broj i vreme pokretanja.
param([switch]$Ugasi, [switch]$BezPregledaca)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$web = Join-Path $root "apps\web"
$data = if ($env:DATA_DIR) { $env:DATA_DIR } else { Join-Path $root "podaci" }
$logs = Join-Path $data "dnevnici\pregled"
$stateFile = Join-Path $logs "pokrenuto.json"
$compose = @("compose", "-f", (Join-Path $root "docker-compose.yml"), "--profile", "preview")
$ownerUrl = "postgresql://kudaputujem_preview:kudaputujem_preview@localhost:5435/kudaputujem_preview"
$site = "http://localhost:3000"

function Fail([string]$text) {
    Write-Host "GRESKA: $text" -ForegroundColor Red
    exit 1
}

# Windows PowerShell pravi gresku od svakog reda koji program ispise na stderr, pa odlucuje samo izlazni kod.
function Invoke-Native([string]$what, [scriptblock]$command) {
    $ErrorActionPreference = "Continue"
    $output = & $command 2>&1 | ForEach-Object { "$_" }
    if ($LASTEXITCODE -ne 0) {
        $output | Select-Object -Last 20 | Write-Host
        throw "$what nije uspelo (kod $LASTEXITCODE)."
    }
    return $output
}

function Test-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
    $ErrorActionPreference = "Continue"
    docker info *> $null
    return $LASTEXITCODE -eq 0
}

function Get-Started {
    if (-not (Test-Path $stateFile)) { return @() }
    $alive = @()
    foreach ($entry in @(Get-Content -Raw $stateFile | ConvertFrom-Json | ForEach-Object { $_ })) {
        $process = Get-Process -Id $entry.id -ErrorAction SilentlyContinue
        # Windows ponovo koristi brojeve programa, pa se poredi i vreme pokretanja.
        if ($process -and $process.StartTime.ToFileTimeUtc() -eq $entry.started) { $alive += $entry }
    }
    return $alive
}

function Stop-Preview {
    foreach ($entry in @(Get-Started)) {
        $ErrorActionPreference = "Continue"
        taskkill /PID $entry.id /T /F *> $null
        $ErrorActionPreference = "Stop"
        Write-Host "Ugaseno: $($entry.name)"
    }
    if (Test-Path $stateFile) { Remove-Item $stateFile }
    if (Test-Docker) {
        $null = Invoke-Native "Gasenje baze za pregled" { docker @compose rm -sf postgres-preview }
        Write-Host "Ugasena baza za pregled."
    } else {
        Write-Host "Docker ne radi, pa ni baza za pregled."
    }
}

function Start-Logged([string]$name, [string]$file, [string[]]$arguments, [string]$folder) {
    $process = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory $folder `
        -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs "$name.log") `
        -RedirectStandardError (Join-Path $logs "$name-greske.log")
    $script:started += @{ id = $process.Id; name = $name; started = $process.StartTime.ToFileTimeUtc() }
    ConvertTo-Json @($script:started) | Set-Content -Encoding ascii $stateFile
    return $process
}

function Wait-Url([string]$name, [string]$url, $process, [int]$seconds) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        if ($process.HasExited) { break }
        try {
            if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 $url).StatusCode -eq 200) { return }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    Get-Content (Join-Path $logs "$name.log"), (Join-Path $logs "$name-greske.log") -Tail 20 |
        Write-Host
    throw "$name se nije javio na $url. Dnevnici: $logs"
}

# Chrome kad postoji; podrazumevani pregledac samo ako ga nema.
function Open-Site {
    if ($BezPregledaca) { return }
    $places = @()
    foreach ($hive in "HKCU:", "HKLM:") {
        $key = "$hive\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
        if (Test-Path $key) { $places += (Get-Item $key).GetValue("") }
    }
    foreach ($base in $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA) {
        if ($base) { $places += Join-Path $base "Google\Chrome\Application\chrome.exe" }
    }
    $chrome = $places | Where-Object { $_ -and (Test-Path $_.Trim('"')) } | Select-Object -First 1
    if ($chrome) { Start-Process -FilePath $chrome.Trim('"') -ArgumentList $site } else { Start-Process $site }
}

if ($Ugasi) {
    try { Stop-Preview } catch { Fail $_.Exception.Message }
    exit 0
}

if (@(Get-Started).Count -eq 2) {
    Write-Host "Pregled vec radi: $site"
    Open-Site
    exit 0
}

# Sve provere idu pre prvog pokretanja: posle neuspele provere nista nije upaljeno.
if (-not (Test-Docker)) { Fail "Docker ne radi. Pokrenuti Docker Desktop, pa ponoviti." }
if (-not (Test-Path $python)) { Fail "Nema .venv u korenu (README.md)." }
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { Fail "Nema programa node." }

$busy = $false
foreach ($port in 8080, 3000) {
    $owners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique)
    foreach ($owner in $owners) {
        $busy = $true
        $program = Get-CimInstance Win32_Process -Filter "ProcessId=$owner"
        Write-Host "Port $port drzi program $owner ($($program.Name)): $($program.CommandLine)"
    }
}
$holder = "$(docker ps --filter publish=5435 --format '{{.Names}}')"
if ($holder -and $holder -ne "kudaputujem-postgres-preview") {
    $busy = $true
    Write-Host "Port 5435 drzi kontejner $holder"
} elseif (-not $holder -and (Get-NetTCPConnection -LocalPort 5435 -State Listen -ErrorAction SilentlyContinue)) {
    $busy = $true
    Write-Host "Port 5435 drzi drugi program."
}
if ($busy) { Fail "Port je zauzet. Ugasiti taj program u njegovom prozoru, pa ponoviti. Nista nije pokrenuto." }

New-Item -ItemType Directory -Force $logs | Out-Null
$script:started = @()
$names = "DATABASE_URL", "INGEST_DATABASE_URL", "PREVIEW_TODAY", "API_BASE_URL", "PYTHONUTF8"
$before = @{}
foreach ($name in $names) { $before[$name] = [Environment]::GetEnvironmentVariable($name) }
try {
    Write-Host "1/4 Baza za pregled..."
    $null = Invoke-Native "Pokretanje baze" { docker @compose up -d --wait postgres-preview }
    $env:PYTHONUTF8 = "1"
    $env:DATABASE_URL = $ownerUrl
    Push-Location (Join-Path $root "apps\api")
    try { $null = Invoke-Native "Migracija" { & $python -m alembic upgrade head } } finally { Pop-Location }

    Write-Host "2/4 Ponude iz sacuvanih strana..."
    Invoke-Native "Upis ponuda" { & $python (Join-Path $root "apps\api\scripts\preview_seed.py") } | Write-Host

    Write-Host "3/4 API na 8080..."
    $env:DATABASE_URL = "postgresql://kudaputujem_api:kudaputujem_api@localhost:5435/kudaputujem_preview"
    $env:INGEST_DATABASE_URL = "postgresql://kudaputujem_ingest:kudaputujem_ingest@localhost:5435/kudaputujem_preview"
    $env:PREVIEW_TODAY = "2026-08-16"
    $api = Start-Logged "api" $python @("-m", "uvicorn", "travelapi.app:app", "--port", "8080") $root
    Wait-Url "api" "http://127.0.0.1:8080/health" $api 60

    Write-Host "4/4 Sajt na 3000 (prvo otvaranje traje do minut)..."
    if (-not (Test-Path (Join-Path $web "node_modules\next"))) {
        Push-Location $web
        try { $null = Invoke-Native "npm install" { npm.cmd install } } finally { Pop-Location }
    }
    $env:API_BASE_URL = "http://localhost:8080"
    $next = Start-Logged "sajt" $node.Source @("node_modules\next\dist\bin\next", "dev", "--turbopack") $web
    Wait-Url "sajt" $site $next 180
} catch {
    $reason = $_.Exception.Message
    try { Stop-Preview } catch { Write-Host $_.Exception.Message }
    Fail $reason
} finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $before[$name]) }
}

Write-Host ""
Write-Host "Pregled radi: $site" -ForegroundColor Green
Write-Host "Gasenje: powershell -ExecutionPolicy Bypass -File scripts\pregled.ps1 -Ugasi"
Open-Site
