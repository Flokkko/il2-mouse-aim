# IL-2 Sturmovik 1946 — 3D Mouse Aim Mod

![3D Mouse Aim in-game preview](docs/preview.gif)

## Requirements
- IL-2 Sturmovik 1946 (4.12.2m) with SAS ModAct 5.x or B.A.T. 4.x (`#SAS`, `#WAW3`, `#DOF3`, `#TGA3`, `#JTW3`)
- JDK 8+ (`javac`, `jar`) and Python 3

## Build & Install

1. First-time setup (generates `00_WTMouseAim` bridge from your local `XTD` / `STD` files):
   ```powershell
   $env:IL2_DIR = "C:\Program Files (x86)\Steam\steamapps\common\IL 2 Sturmovik 1946"
   python scripts\patch_il2.py
   ```

2. Build and install (hot-reloads live if IL-2 is running):
   ```powershell
   .\build.ps1 -Install -IL2Dir "C:\Program Files (x86)\Steam\steamapps\common\IL 2 Sturmovik 1946"
   ```

3. Recommended `conf.ini` (`[rts]`):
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

## Configuration & Per-Aircraft Tuning
- `WTMouseAim\MouseAim.ini` — sensitivity, FOV, camera height/distance, keybindings
- `WTMouseAim\planes\<PLANE_ID>.ini` — per-aircraft controller parameters (auto-loaded / auto-created per aircraft)
- `tools\live_graph.py` — 60 FPS telemetry workbench, live gain sliders, bulk-paste across aircraft variants, and automated black-box optimizer (`tools\optimize_gains.py`)

## License
MIT — see [LICENSE](LICENSE).
