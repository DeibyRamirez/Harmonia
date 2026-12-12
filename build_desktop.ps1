#Requires -Version 5.1
<#
.SYNOPSIS
    Compila la app de escritorio de Harmonia (PyInstaller + pywebview).

.DESCRIPTION
    1) Compila el frontend con Vite.
    2) Empaqueta desktop.py con PyInstaller (onedir).
    3) Conserva los datos del usuario y prepara archivos de distribución.
    4) Genera un ZIP portable limpio (sin data/, chats ni claves).

.EXAMPLE
    .\build_desktop.ps1
    .\build_desktop.ps1 -SkipZip
    .\build_desktop.ps1 -SkipBuild   # solo empaqueta lo ya compilado
#>
param(
    [switch]$SkipZip,
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Step($text) {
    Write-Host ""
    Write-Host "==> $text" -ForegroundColor Cyan
}

if (Get-Process -Name "Harmonia" -ErrorAction SilentlyContinue) {
    throw "Cierra Harmonia.exe antes de compilar."
}

$App = Join-Path $Root "dist\Harmonia"
$Backup = Join-Path $Root "dist\.harmonia_userdata_backup"
$UserItems = @("data", "media", "logs", "outputs", "agents_custom")

function Backup-UserData {
    if (Test-Path $Backup) {
        throw "Existe $Backup de una compilación anterior. Revísalo antes de continuar."
    }
    New-Item -ItemType Directory -Path $Backup -Force | Out-Null
    foreach ($Item in $UserItems) {
        $Source = Join-Path $App $Item
        if (Test-Path $Source) {
            Move-Item $Source (Join-Path $Backup $Item)
        }
    }
}

function Restore-UserData {
    if (-not (Test-Path $Backup)) { return }
    if (-not (Test-Path $App)) {
        New-Item -ItemType Directory -Path $App -Force | Out-Null
    }
    foreach ($Item in $UserItems) {
        $Source = Join-Path $Backup $Item
        if (Test-Path $Source) {
            $Destination = Join-Path $App $Item
            if (Test-Path $Destination) {
                Remove-Item $Destination -Recurse -Force
            }
            Move-Item $Source $Destination
        }
    }
    Remove-Item $Backup -Recurse -Force -ErrorAction SilentlyContinue
}

function Resolve-Python {
    $Exe = "python"
    $Prefix = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -c "import PyInstaller, PIL" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $Exe = "py"
            $Prefix = @("-3.12")
        }
    }
    return @{ Exe = $Exe; Prefix = $Prefix }
}

function Run-Python {
    param([string[]]$CmdArgs)
    & $Python.Exe @($Python.Prefix + $CmdArgs)
    if ($LASTEXITCODE -ne 0) {
        throw "Python falló (exit $LASTEXITCODE): $($CmdArgs -join ' ')"
    }
}

$Python = Resolve-Python

if ($SkipBuild) {
    Step "1-2/4 Omitiendo build (se reutiliza dist\Harmonia)"
    if (-not (Test-Path (Join-Path $App "Harmonia.exe"))) {
        throw "No existe dist\Harmonia\Harmonia.exe; ejecuta sin -SkipBuild."
    }
}
else {
    if (Test-Path $App) {
        Step "0/4 Preservando datos del usuario"
        Backup-UserData
    }
    try {
        Step "1/4 Preparando marca y compilando frontend"
        Run-Python @("scripts\prepare_brand_assets.py")
        Push-Location (Join-Path $Root "frontend")
        try {
            cmd /c "npm run build"
            if ($LASTEXITCODE -ne 0) {
                throw "El build del frontend fallo (exit $LASTEXITCODE)."
            }
        }
        finally {
            Pop-Location
        }

        Step "2/4 Empaquetando con PyInstaller"
        Run-Python @("-m", "PyInstaller", "desktop.spec", "--noconfirm", "--clean")

        if (-not (Test-Path (Join-Path $App "Harmonia.exe"))) {
            throw "No se genero dist\Harmonia\Harmonia.exe"
        }
        if (-not (Test-Path (Join-Path $App "_internal\tiktoken_ext\openai_public.py"))) {
            throw "Falta tiktoken_ext en el paquete; LiteLLM fallara con cl100k_base."
        }
        if (-not (Test-Path (Join-Path $App "_internal\assets\tiktoken"))) {
            throw "Falta la cache tiktoken offline en _internal\assets\tiktoken."
        }
    }
    finally {
        Restore-UserData
    }
}

Step "3/4 Archivos de distribucion"
foreach ($Doc in @(".env.example", "LEEME.txt", "LICENSE", "SECURITY.md")) {
    $Source = if ($Doc -eq "LEEME.txt") {
        Join-Path $Root "deploy\desktop\LEEME.txt"
    }
    else {
        Join-Path $Root $Doc
    }
    if (Test-Path $Source) {
        Copy-Item $Source (Join-Path $App $Doc) -Force
    }
}

$Exe = Get-Item (Join-Path $App "Harmonia.exe")
Write-Host ("    EXE: {0:N1} MB" -f ($Exe.Length / 1MB))

if ($SkipZip) {
    Step "4/4 Listo (sin ZIP)"
    Write-Host "    Carpeta: $App"
    exit 0
}

Step "4/4 Generando ZIP portable limpio"
$Version = "0.1.0"
$Zip = Join-Path $Root "dist\Harmonia-$Version-win64.zip"
$StageRoot = Join-Path $Root "dist\.harmonia_release"
$Stage = Join-Path $StageRoot "Harmonia"

if (Test-Path $StageRoot) { Remove-Item $StageRoot -Recurse -Force }
New-Item -ItemType Directory -Path $Stage -Force | Out-Null
Copy-Item (Join-Path $App "Harmonia.exe") $Stage
Copy-Item (Join-Path $App "_internal") $Stage -Recurse
foreach ($Doc in @(".env.example", "LEEME.txt", "LICENSE", "SECURITY.md")) {
    $Path = Join-Path $App $Doc
    if (Test-Path $Path) {
        Copy-Item $Path (Join-Path $Stage $Doc)
    }
}

if (Test-Path $Zip) { Remove-Item $Zip -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory(
    $Stage,
    $Zip,
    [System.IO.Compression.CompressionLevel]::Optimal,
    $true
)
Remove-Item $StageRoot -Recurse -Force

$ZipItem = Get-Item $Zip
$Hash = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
"$Hash  $($ZipItem.Name)" | Set-Content -Encoding ASCII "$Zip.sha256"
Write-Host ("    ZIP: {0} ({1:N1} MB)" -f $ZipItem.FullName, ($ZipItem.Length / 1MB))
Write-Host ("    SHA256: {0}" -f $Hash)
Write-Host ""
Write-Host "Listo. El ZIP es limpio; los datos de dist\Harmonia se conservaron." -ForegroundColor Green
