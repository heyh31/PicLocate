# Run from the project root on Windows with the build environment active.
# .\scripts\build_windows.ps1 -ExifToolDir 'C:\tools\exiftool'
param(
    [Parameter(Mandatory)]
    [string] $ExifToolDir
)

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') {
    throw 'Build PicLocate.exe on Windows with 64-bit Python.'
}

$exe = Join-Path $ExifToolDir 'exiftool.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    $exe = Join-Path $ExifToolDir 'exiftool(-k).exe'
}
$support = Join-Path $ExifToolDir 'exiftool_files'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf) -or
    -not (Test-Path -LiteralPath $support -PathType Container)) {
    throw 'Select the extracted folder containing exiftool(-k).exe or exiftool.exe and exiftool_files.'
}

# Rename only the staged copy so ExifTool exits without waiting for a keypress.
$icon = (Resolve-Path -LiteralPath 'assets\piclocate.ico').Path
$web = (Resolve-Path -LiteralPath 'geolocate\web').Path
$notice = (Resolve-Path -LiteralPath 'LICENSE').Path
$stage = Join-Path ([System.IO.Path]::GetTempPath()) ("piclocate-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    Copy-Item -LiteralPath $exe -Destination (Join-Path $stage 'exiftool.exe')
    Copy-Item -LiteralPath $support -Destination $stage -Recurse -Force
    Get-ChildItem -LiteralPath $ExifToolDir -File |
        Where-Object { $_.Name -match '^(README|LICENSE|LICENCE|COPYING|NOTICE)' } |
        Copy-Item -Destination $stage

    $buildArgs = @(
        '--onefile', '--windowed', '--name', 'PicLocate', '--icon', $icon
        '--noupx', '--noconfirm', '--specpath', 'build', '--distpath', 'dist'
        '--exclude-module', 'tkinter', '--exclude-module', 'geolocate.ui'
        '--add-data', "${notice}:notices"
        '--add-data', "${web}:geolocate/web"
        '--add-data', "${stage}:vendor"
        '--collect-all', 'webview'
        '--collect-all', 'tzdata'
        'app.py'
    )
    python -m PyInstaller @buildArgs
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }
    $check = Start-Process -FilePath 'dist\PicLocate.exe' -ArgumentList '--check' -Wait -PassThru
    if ($check.ExitCode -ne 0) {
        throw "PicLocate installation check failed with exit code $($check.ExitCode)."
    }
    Copy-Item -LiteralPath 'LICENSE' -Destination 'dist\LICENSE.txt'
    Write-Host 'Built dist\PicLocate.exe and dist\LICENSE.txt'
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force
}
