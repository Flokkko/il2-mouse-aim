@echo off
setlocal
cd /d "%~dp0"
if exist build_mod rmdir /s /q build_mod
mkdir build_mod
if not exist build mkdir build
echo [1/4] Compiling Java source (--release 8)...
powershell -NoProfile -Command "javac --release 8 -cp stubs -d build_mod (Get-ChildItem -Recurse src\wt\*.java | ForEach-Object { $_.FullName })"
if errorlevel 1 exit /b 1
echo [2/4] Downgrading bytecode to Java 1.3.1 (v45.3)...
python -B downgrade13.py build_mod
if errorlevel 1 exit /b 1
echo [3/4] Packaging wtmouseaim.jar...
jar cf build\wtmouseaim.jar -C build_mod wt
if errorlevel 1 exit /b 1
if exist ..\..\lib\rt.jar (
  echo Verifying against IL-2 lib\rt.jar...
  python -B verify_rt13.py build\wtmouseaim.jar
  if errorlevel 1 exit /b 1
)
echo [4/4] Deploying to ..\wtmouseaim.jar...
copy /y build\wtmouseaim.jar ..\wtmouseaim.jar >nul
rmdir /s /q build_mod
echo DONE! wtmouseaim.jar updated.
