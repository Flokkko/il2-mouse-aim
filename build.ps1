param(
    [string]$IL2Dir = $env:IL2_DIR,
    [switch]$Install
)

if (-not $IL2Dir) {
    $IL2Dir = 'C:\Program Files (x86)\Steam\steamapps\common\IL 2 Sturmovik 1946'
}
$env:IL2_DIR = $IL2Dir

$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force build\classes, build\labels_classes, build\test | Out-Null

Write-Host '[1/5] Compiling WTMouseAim...'
javac --release 8 -cp stubs -d build\classes src\wt\*.java
python scripts\downgrade13.py build\classes
jar cf build\wtmouseaim.jar -C build\classes wt

Write-Host '[2/5] Compiling WTLabels...'
javac --release 8 -cp stubs -d build\labels_classes labels_src\wtlabels\*.java
python scripts\downgrade13.py build\labels_classes
jar cf build\wtlabels.jar -C build\labels_classes wtlabels

if (Test-Path "$IL2Dir\lib\rt.jar") {
    Write-Host '[3/5] Verifying Java 1.3.1 bytecode compatibility against IL-2 lib\rt.jar...'
    python scripts\verify_rt13.py build\wtmouseaim.jar
    python scripts\verify_rt13.py build\wtlabels.jar
} else {
    Write-Host '[3/5] Skipping rt.jar check (set -IL2Dir to your IL-2 1946 folder to enable).'
}

Write-Host '[4/5] Running unit tests...'
javac --release 8 -cp "stubs;build\wtmouseaim.jar" -d build\test test\wt\WTTest.java
java -cp "build\test;build\classes" wt.WTTest

if ($Install) {
    Write-Host "[5/5] Installing (hot-reloadable) into $IL2Dir ..."
    New-Item -ItemType Directory -Force "$IL2Dir\WTMouseAim", "$IL2Dir\WTLabels" | Out-Null
    Copy-Item -Force build\wtmouseaim.jar "$IL2Dir\WTMouseAim\wtmouseaim.jar"
    Copy-Item -Force build\wtlabels.jar "$IL2Dir\WTLabels\wtlabels.jar"
    if (-not (Test-Path "$IL2Dir\MouseAim.ini")) { Copy-Item config\MouseAim.ini "$IL2Dir\MouseAim.ini" }
    if (-not (Test-Path "$IL2Dir\WTLabels.ini")) { Copy-Item config\WTLabels.ini "$IL2Dir\WTLabels.ini" }
    Write-Host 'Installed! If this is your first install, also run scripts\patch_il2.py to install the #SAS\00_WTMouseAim bridge.'
} else {
    Write-Host '[5/5] Build complete: build\wtmouseaim.jar and build\wtlabels.jar'
}
