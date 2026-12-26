param(
    [string]$IL2Dir = $env:IL2_DIR,
    [switch]$Install
)

if (-not $IL2Dir) {
    $IL2Dir = 'C:\Program Files (x86)\Steam\steamapps\common\IL 2 Sturmovik 1946'
}
$env:IL2_DIR = $IL2Dir

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force build\classes, build\test | Out-Null

Write-Host '[1/4] Compiling WTMouseAim...'
javac --release 8 -cp stubs -d build\classes src\wt\*.java
python scripts\downgrade13.py build\classes
jar cf build\wtmouseaim.jar -C build\classes wt

if (Test-Path "$IL2Dir\lib\rt.jar") {
    Write-Host '[2/4] Verifying Java 1.3.1 bytecode compatibility against IL-2 lib\rt.jar...'
    python scripts\verify_rt13.py build\wtmouseaim.jar
} else {
    Write-Host '[2/4] Skipping rt.jar check (set -IL2Dir to your IL-2 1946 folder to enable).'
}

Write-Host '[3/4] Running unit tests...'
javac --release 8 -cp "stubs;build\wtmouseaim.jar" -d build\test test\wt\WTTest.java
java -cp "build\test;build\classes" wt.WTTest

if ($Install) {
    Write-Host "[4/4] Installing (hot-reloadable) into $IL2Dir ..."
    New-Item -ItemType Directory -Force "$IL2Dir\WTMouseAim" | Out-Null
    Copy-Item -Force build\wtmouseaim.jar "$IL2Dir\WTMouseAim\wtmouseaim.jar"
    if (-not (Test-Path "$IL2Dir\MouseAim.ini")) { Copy-Item config\MouseAim.ini "$IL2Dir\MouseAim.ini" }
    Write-Host 'Installed! If this is your first install, also run scripts\patch_il2.py to install the #SAS\00_WTMouseAim bridge.'
} else {
    Write-Host '[4/4] Build complete: build\wtmouseaim.jar'
}
