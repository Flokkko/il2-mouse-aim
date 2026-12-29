@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo   IL-2 Sturmovik 1946 - 3D Mouse Aim Mod Installer
echo   Auto-detects SAS ModAct (#SAS) and B.A.T. (#WAW/#DOF/#TGA/#JTW)
echo ============================================================
echo.
python -B tools\patch_il2.py %*
echo.
pause
