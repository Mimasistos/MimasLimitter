# MimasLimitter: exe + kurulum dosyası üretir. Çıktı: ..\dist\MimasLimitter-Setup-<sürüm>.exe
# Gerekli: python -m pip install -r ..\requirements.txt pyinstaller ; winget install JRSoftware.InnoSetup
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$proj = Split-Path $here -Parent
$b = Join-Path $env:TEMP "mimas_build"   # kısa yol (Windows 260 karakter sınırı)
Remove-Item -Recurse -Force $b -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $b | Out-Null

python "$here\make_assets.py"
$dll = python -c "import pydivert,os;print(os.path.join(os.path.dirname(pydivert.__file__),'windivert_dll'))"

python -m PyInstaller --noconfirm --clean --windowed --uac-admin --name MimasLimitter `
  --icon "$here\app.ico" --version-file "$here\version_info.txt" `
  --paths $proj `
  --add-data "$dll\WinDivert64.dll;pydivert\windivert_dll" `
  --add-data "$dll\WinDivert64.sys;pydivert\windivert_dll" `
  --exclude-module pydivert.tests --exclude-module pytest `
  --distpath "$b\dist" --workpath "$b\work" --specpath $b "$proj\mimaslimitter.py"

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
  Where-Object { Test-Path $_ } | Select-Object -First 1
& $iscc /Q "/DSourceDir=$b\dist\MimasLimitter" "$here\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup derlemesi başarısız" }
Write-Host "Hazır: $proj\dist"
