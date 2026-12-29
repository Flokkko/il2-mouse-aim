# IL-2 Sturmovik 1946 — 3D Mouse Aim Mod

![3D Mouse Aim in-game preview](docs/preview.gif)

## Requirements
- IL-2 Sturmovik 1946 (4.12.2m) with SAS ModAct 5.x or B.A.T. 4.x (`#SAS`, `#WAW3`, `#DOF3`, `#TGA3`, `#JTW3`)
- JDK 8+ (`javac`, `jar`) and Python 3

## Folder Layout
This repository is structured directly as your `<IL-2>\WTMouseAim\` folder:
- `Launch Workbench.bat` — 60 FPS live telemetry, gain sliders, bulk-paste, and black-box optimizer UI
- `MouseAim.ini` — sensitivity, FOV, camera distance/height, and keybinds
- `planes\<PLANE_ID>.ini` — per-aircraft controller parameter files (auto-loaded & auto-created per plane)
- `presets\` — saved UI preset slots
- `tools\` — Java source (`src\wt\`), `build_mod.bat`, `patch_il2.py`, and Python workbench/optimizer scripts

## Build & Install

1. Clone or copy this repository into `<IL-2 1946>\WTMouseAim\`.
2. First-time setup (generates the `00_WTMouseAim` bridge from your local `XTD` / `STD` files):
   ```powershell
   $env:IL2_DIR = "C:\Program Files (x86)\Steam\steamapps\common\IL 2 Sturmovik 1946"
   python tools\patch_il2.py
   ```
3. Build & hot-deploy `wtmouseaim.jar`:
   ```powershell
   tools\build_mod.bat
   ```
4. Recommended `conf.ini` (`[rts]`):
   ```ini
   mouseUse=1
   DisableIME=1
   ```

## Controls

| Input | Action |
| :--- | :--- |
| **Mouse** | Aim |
| **Middle Mouse** | Toggle Mouse Aim ON / OFF |
| **LMB** | Fire |
| **Scroll Wheel** | Throttle |
| **Z** | Zoom |
| **C** | Free Look |
| **Q / E** | Roll Left / Right |
| **W / S** | Pitch Down / Up |
| **A / D** | Rudder Left / Right |

## License
MIT — see [LICENSE](LICENSE).
