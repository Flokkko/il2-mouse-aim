# IL-2 Sturmovik 1946 — 3D Mouse Aim & Aircraft Labels Mod

## Requirements
- IL-2 Sturmovik 1946 (4.12.2m) with SAS ModAct 5.x (`#SAS` enabled in `il2fb.ini`)
- JDK 8+ (`javac`, `jar`) and Python 3

## Build & Install

1. First-time setup (generates `#SAS\00_WTMouseAim` bridge from your local `#SAS\XTD` files):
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
   mouseUse=2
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

## Configuration
- `MouseAim.ini` — sensitivity, FOV, camera height/distance, keybindings
- `WTLabels.ini` — label range, close-in fade distance, font, toggles

## License
MIT — see [LICENSE](LICENSE).
