# IL-2 Sturmovik 1946 — 3D Mouse Aim Mod

![3D Mouse Aim in-game preview](docs/preview.gif)

## Manually tuning / Adding plane support
if a plane doesnt feel right (it wobbles or stalls or overturns) it probably means that its tuning values are bad or that it has not yet been tuned.
this is where the tuning workbench comes in. it can be opened using **`Launch Workbench.bat`**.

![autotuner preview](docs/autotuner.gif)

tuning usually goes like:
1. start a QMB with the aircraft you desire to tune
2. set preset to slot 1 (bf109) (or whichever you want, but this is the one ive been using so far)
3. on the auto-optimize bar, set full (22p) (this calibrates gains for all control surfaces), CMA-ES (this is the method of autocalibration, default is best)
4. set evals to any value >= 30 (this is how many times the auto optimizer is gonna play with the settings)
5. set sim speed to whatever (i usually do 4096x, even tho it goes as fast as my pc can go)
6. press start optimize, focus game window, and wait for it to go through all the evaluation steps (usually 1 evaluation/s at full speed)
7. once finished, you can exit the tuner (it autosaves live) OR you can copy the current plane`s tuning settings to other similar planes (usually planes from the same series ex bf109E1,E2,E3,etc)
8. ???
9. profit $$$

tuning .ini's for each plane can be found in the /planes folder

(theres also a batch autotune feature, but ill leave that one for you to figure out :))) )

## Requirements
- **IL-2 Sturmovik 1946 (4.12.2m)** with **SAS ModAct 5.x** (`#SAS`) or **B.A.T. 4.x** (`#WAW3`, `#DOF3`, `#TGA3`, `#JTW3`)
- **Python 3** (for `Install.bat` and the optional tuning workbench)
- *Java / JDK is **not** required to install or play* — `wtmouseaim.jar` and `tools\bridge\Main3DBridge.class` come prebuilt. (JDK 8+ is only needed if you modify the Java source and rebuild with `tools\build_mod.bat`.)

## Install (Normal ModAct & B.A.T.)

![Download & Install](docs/install.gif)

1. Download or clone this repository into your IL-2 1946 root directory as **`WTMouseAim\`** (e.g. `...\IL 2 Sturmovik 1946\WTMouseAim\`).
2. Double-click **`Install.bat`** inside `WTMouseAim\`.
   - Automatically detects and patches **SAS ModAct** (`#SAS\00_WTMouseAim\`) and/or all installed **B.A.T.** modules (`#WAW3\!00_WTMouseAim\`, `#DOF3\!00_WTMouseAim\`, `#TGA3\!00_WTMouseAim\`, `#JTW3\!00_WTMouseAim\`) from your local game files.
3. **Mouse mode (`conf.ini` -> `[rts]`):** Both **`mouseUse=2`** (DirectInput, IL-2's default) and **`mouseUse=1`** (Windows mouse, convenient for frequent Alt-Tab in windowed mode) are **automatically detected and supported** — no `conf.ini` edit is required.
4. Launch IL-2 and fly!

## Controls

All keyboard bindings are configurable in `MouseAim.ini`.

| Input | Action |
| :--- | :--- |
| **Mouse** | Steer aiming circle (works in **F2** external view & **F1** cockpit view) |
| **Middle Mouse** or **M** | Toggle Mouse Aim ON / OFF |
| **Left Mouse (LMB)** | Fire guns (disabled automatically in bomber gunner seats) |
| **Scroll Wheel** | Throttle Up / Down |
| **Z** | Zoom (hold, or toggle via `ZoomToggle=1` in `MouseAim.ini`) |
| **C** | Free Look (hold to look around without moving the aiming circle) |
| **Q / E** | Manual Roll Left / Right (instant full deflection) |
| **W / S** | Manual Pitch Down / Up (smooth keyboard override) |
| **A / D** | Manual Rudder Left / Right (smooth keyboard override) |

## Configuration & Per-Aircraft Tuning
- **`MouseAim.ini`** — mouse sensitivity, FOV, external camera distance/height, dynamic speed FOV, and keybindings.
- **`planes\<PLANE_ID>.ini`** — **2,278 pre-tuned aircraft profiles** covering Stock/`#SAS` and all 4 B.A.T. eras (`#DOF3` WWI, `#TGA3` Golden Age, `#WAW3` WWII, `#JTW3` Jet Age), automatically loaded (or created from `planes\_default.ini`) whenever you spawn into an aircraft.
- **`Launch Workbench.bat`** — opens the 60 FPS live telemetry & tuning workbench (`tools\live_graph.py`) with gain sliders, bulk-paste across aircraft variants, and an automated black-box optimizer (**TuRBO** & **CMA-ES**) supporting both live flight and zero-render **Fast-Sim** (`WTFastSim`).
- **`Launch 6-Worker Batch Tuner.bat`** — runs up to 16 parallel `il2fb.exe` workers at 640×480 with batched **TuRBO / CMA-ES** Fast-Sim to auto-tune entire aircraft series in minutes.

## Building from Source (Optional)
If you edit any Java file in `tools\src\wt\`, run:
```powershell
tools\build_mod.bat
```
This compiles with `javac --release 8`, downgrades bytecode to Java 1.3.1 (`v45.3`), verifies against IL-2's `lib\rt.jar`, and updates `wtmouseaim.jar` (hot-reloading live if IL-2 is running).


## License
Released into the public domain under **The Unlicense** — do whatever you want with it. See [LICENSE](LICENSE).
