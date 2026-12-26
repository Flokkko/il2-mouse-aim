# IL-2 Sturmovik 1946 — 3D Mouse Aim & Aircraft Labels Mod

A 3D **Mouse Aim flight controller**, **F1/F2 chase & cockpit camera**, and separate **Aircraft Labels (`WTLabels`)** mod for **IL-2 Sturmovik 1946 (4.12.2m + SAS ModAct 5.x)**, built for IL-2's embedded Java 1.3.1 JVM with lock-free live hot-reloading.

> **Disclaimer:** This repository contains **only original source code and build/patching scripts**. No copyrighted IL-2 Sturmovik 1946, Maddox Games, or SAS ModAct binaries are included.

---

## Features

### 1. 3D Mouse Aim (`WTMouseAim`)
- **3D Predictive Orientation Rollout Controller:** Implements a 10-step $SO(3)$ predictive orientation rollout with angular acceleration, zero-lag rate damping, dynamic-pressure scaling, Dutch-roll yaw damping, and an aircraft-adaptive smooth elevator cushion (works across Bf-109, Spitfire, etc. without choppy bang-bang stall bouncing).
- **F2 Chase Camera:** Horizon-level 3rd-person chase camera (`kren = 0`), speed-driven FOV (`85° → 93°`), ultra-subtle slow air-current idle motion, full-FPS `+` nose crosshair and simple white aiming circle.
- **F1 Cockpit Support:** Screen-aligned mouse aim (accounts for cockpit roll/pitch), automatic gunsight alignment (`doAim(true)` for offset sights like the Bf-109 Revi), smooth cockpit head-tracking toward the aiming circle, synchronized interior+exterior `Z` zoom, hidden `+` marker, and smooth high-sensitivity `C` free-look.
- **Live Hot-Reloading:** Replaces `WTMouseAim/wtmouseaim.jar` on the fly without restarting IL-2.

### 2. Separate Aircraft Labels Mod (`WTLabels`)
- Independent hot-reloading UI mod (`WTLabels/wtlabels.jar` + `WTLabels.ini`).
- Displays **Plane Type** above, subtle marker diamond on, and **Range in km** (`2.72 km`) below friendly (blue), wingman (green), and enemy (red) aircraft using full-FPS interpolated `getRender()` positions.
- Smoothly fades out near max range and progressively below `2.0 km` for uncluttered close-in dogfights.

---

## Default Controls

| Input | Action |
| :--- | :--- |
| **Mouse** | Steer 3D aiming circle |
| **Middle Mouse (`MMB`)** | Toggle Mouse Aim ON / OFF |
| **`LMB`** | Fire weapons |
| **`Scroll Wheel`** | Throttle up / down |
| **`Z`** | Zoom (smooth exterior + F1 interior FOV) |
| **`C`** | Free Look (while off-screen, `W/S/A/D` moves the aiming circle with your nose) |
| **`Q` / `E`** | Manual Roll Left / Right (instant full deflection) |
| **`W` / `S`** | Manual Pitch Down / Up (smooth ramped, stall-cushioned) |
| **`A` / `D`** | Manual Rudder Left / Right (smooth ramped) |

---

## Requirements & Build

- **IL-2 Sturmovik 1946 (4.12.2m)** with **SAS ModAct 5.x** (`#SAS` enabled in `il2fb.ini`).
- **JDK 8+** (`javac`, `jar`) and **Python 3** (used to downgrade `.class` files to Java 1.3.1 `v45.3` and verify against IL-2's `lib/rt.jar`).

### Build & Install

```powershell
# Build both jars, verify Java 1.3.1 compatibility, and run unit tests:
.\build.ps1

# Build and install/hot-reload directly into IL-2:
.\build.ps1 -Install -IL2Dir "C:\Program Files (x86)\Steam\steamapps\common\IL 2 Sturmovik 1946"
```

For first-time installation, run `scripts/patch_il2.py` to generate the `#SAS/00_WTMouseAim` bridge classes from your local `#SAS/XTD` installation (see `bridge/com/maddox/il2/game/Main3DBridge.java`).

---

## Configuration

- **`MouseAim.ini`** — Mouse sensitivity, `F1FreeLookSensitivity`, `NormalFOV`, `CockpitFOV`, `ZoomFOV`, `CameraHeight`, `SpeedFOVMax`, and keybindings.
- **`WTLabels.ini`** — Max friendly/enemy ranges, close-in fade distances (`NearFadeStartKm`, `NearFadeEndKm`), font (`arialSmall`), and toggle flags.

## License

MIT License — see [LICENSE](LICENSE).
