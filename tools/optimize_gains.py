import argparse
import csv
import glob
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import numpy as np
from scipy.optimize import minimize

_HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(_HERE).lower() == "tools" and os.path.basename(os.path.dirname(_HERE)).lower() == "wtmouseaim":
    MOD_DIR = os.path.dirname(_HERE)
    GAME_DIR = os.path.dirname(MOD_DIR)
else:
    GAME_DIR = r"D:\SteamLibrary\steamapps\common\IL 2 Sturmovik 1946"
    MOD_DIR = os.path.join(GAME_DIR, "WTMouseAim")

PLANES_DIR = os.path.join(MOD_DIR, "planes")
PRESETS_DIR = os.path.join(MOD_DIR, "presets")
BEST_OPT_DIR = os.path.join(PRESETS_DIR, "best_opt")
RUNTIME_DIR = os.path.join(MOD_DIR, "runtime")

CURRENT_PLANE_PATH = os.path.join(RUNTIME_DIR, "current_plane.txt")
FLYABLE_PLANES_PATH = os.path.join(RUNTIME_DIR, "flyable_planes.txt")
LOAD_MISSION_PATH = os.path.join(RUNTIME_DIR, "load_mission.txt")
LOAD_MISSION_STATUS_PATH = os.path.join(RUNTIME_DIR, "load_mission_status.txt")
PROFILES_PATH = os.path.join(PRESETS_DIR, "profiles.json")
GAINS_PATH = os.path.join(PLANES_DIR, "_default.ini")
BEST_OPT_PATH = os.path.join(BEST_OPT_DIR, "_default.ini")
TRIG_PATH = os.path.join(RUNTIME_DIR, "run_test.txt")
FAST_TRIG_PATH = os.path.join(RUNTIME_DIR, "run_fast_sim.txt")
FAST_SIM_MS_PATH = os.path.join(RUNTIME_DIR, "fast_sim_ms.txt")
SCORE_PATH = os.path.join(RUNTIME_DIR, "score.txt")
TRACE_PATH = os.path.join(RUNTIME_DIR, "trace.csv")
DEBUG_PATH = os.path.join(RUNTIME_DIR, "debug.csv")
AIRCRAFT_LOG_PATH = os.path.join(RUNTIME_DIR, "aircraft.txt")
TIMESPEED_PATH = os.path.join(RUNTIME_DIR, "timespeed.txt")
HIST_PATH = os.path.join(RUNTIME_DIR, "opt_history.csv")

# (key, default, min_val, max_val, is_int)
ALL_PARAMS = [
    ("predSteps",     8.0,    4.0,  16.0, True),
    ("predStepDt",    0.018,  0.010, 0.036, False),
    ("predAccWeight", 0.08,   0.00,  0.22, False),
    ("predElevCoeff", 24.0,   8.0,  34.0, False),
    ("predAilCoeff",  17.6,   6.0,  28.0, False),
    ("predRudCoeff",  8.5,    3.0,  18.0, False),
    ("maxAutoElev",     0.96,   0.55,  1.00, False),
    ("rollDamp",        1.15,   0.25,  2.60, False),
    ("pitchDampFine",   2.64,   0.60,  4.80, False),
    ("pitchDampTurn",   0.35,   0.00,  2.00, False),
    ("yawDampFine",     2.10,   0.50,  4.50, False),
    ("yawDampBank",     1.60,   0.40,  4.00, False),
    ("rudLeadGain",     0.75,   0.00,  0.90, False),
    ("aoaFFGain",       2.27,   0.00,  4.50, False),
    ("aosFFGain",       3.00,   0.00,  6.00, False),
    ("bankTopRudGain",  7.50,   1.00, 15.00, False),
    ("bankGravRudGain", 0.28,   0.00,  0.60, False),
    ("predLevelGain", 3.90,   1.00,  8.00, False),
    ("predLevelDeg",  5.50,   2.00, 11.00, False),
    ("aoaLimitStart",   0.84,   0.60,  0.95, False),
    ("qHighExp",        1.15,   0.40,  1.80, False),
    ("refSensPitch",    0.00,   0.00,  0.90, False),
]

PARAM_META = {k: (d, lo, hi, is_int) for (k, d, lo, hi, is_int) in ALL_PARAMS}
PARAM_ORDER = [p[0] for p in ALL_PARAMS]

SCOPES = {
    "Yaw Only (6p)": [
        "predRudCoeff", "yawDampFine", "yawDampBank",
        "rudLeadGain", "aosFFGain", "bankTopRudGain",
    ],
    "Pitch & Stall (7p)": [
        "predSteps", "predStepDt", "predAccWeight",
        "predElevCoeff", "pitchDampFine", "pitchDampTurn", "aoaFFGain",
    ],
    "Roll & Turns (6p)": [
        "predAilCoeff", "rollDamp", "bankTopRudGain",
        "bankGravRudGain", "predLevelGain", "predLevelDeg",
    ],
    "Core All-Axis (15p)": [
        "predSteps", "predStepDt", "predAccWeight",
        "predElevCoeff", "predAilCoeff", "predRudCoeff",
        "rollDamp", "pitchDampFine", "pitchDampTurn",
        "yawDampFine", "yawDampBank", "rudLeadGain",
        "aoaFFGain", "aosFFGain", "bankTopRudGain",
    ],
    "Full (22p)": list(PARAM_ORDER),
}

METHODS = [
    "CMA-ES",
    "TuRBO",
    "Nelder-Mead",
    "Powell",
    "(1+1)-ES",
]

YAW_STAGES = {"03_FineRight6", "04_FineLeft6", "16_FineSettle"}
PITCH_STAGES = {"01_FinePitchUp5", "02_FinePitchDn5", "05_PitchUp18", "06_PitchDn18", "07_LevelRecov"}
TURN_STAGES = {
    "08_DiagR30_Dn12", "09_DiagL30_Up12", "10_DiagL30_Dn12", "11_DiagR30_Up10",
    "12_HardRight45", "13_HardLeft45", "14_SustRight90", "15_SustLeft90",
}
LEVEL_TURN_STAGES = {"12_HardRight45", "13_HardLeft45", "14_SustRight90", "15_SustLeft90"}
SUSTAINED_TURN_STAGES = {"14_SustRight90", "15_SustLeft90"}


def sanitize_plane_id(plane_id):
    if not plane_id:
        return "_default"
    s = "".join(
        ch if (ch.isalnum() or ch in ("_", "-")) else "_"
        for ch in str(plane_id).strip()
    )
    return s if s else "_default"


def get_current_plane_id():
    if os.path.exists(CURRENT_PLANE_PATH):
        try:
            with open(CURRENT_PLANE_PATH, "r", encoding="ascii", errors="ignore") as f:
                raw = f.readline().strip()
            if raw:
                return sanitize_plane_id(raw)
        except Exception:
            pass
    return "_default"


def plane_ini_path(plane_id=None):
    pid = sanitize_plane_id(plane_id or get_current_plane_id())
    return os.path.join(PLANES_DIR, f"{pid}.ini")


def plane_best_path(plane_id=None):
    pid = sanitize_plane_id(plane_id or get_current_plane_id())
    return os.path.join(BEST_OPT_DIR, f"{pid}.ini")


def list_plane_ids():
    os.makedirs(PLANES_DIR, exist_ok=True)
    ids = set()
    try:
        for fn in os.listdir(PLANES_DIR):
            if fn.lower().endswith(".ini") and not fn.startswith("."):
                ids.add(sanitize_plane_id(fn[:-4]))
    except Exception:
        pass
    ids.add("_default")
    cur = get_current_plane_id()
    if cur:
        ids.add(cur)
    rest = sorted(x for x in ids if x != "_default")
    return ["_default"] + rest


def list_saved_plane_inis():
    """Returns set of plane IDs that already have a .ini file in WTMouseAim/planes/."""
    os.makedirs(PLANES_DIR, exist_ok=True)
    out = set()
    try:
        for fn in os.listdir(PLANES_DIR):
            if fn.lower().endswith(".ini") and not fn.startswith("."):
                out.add(sanitize_plane_id(fn[:-4]))
    except Exception:
        pass
    return out


def discover_all_game_planes():
    """
    Scans all B.A.T. / SAS / MODS air.ini files, WTMouseAim_aircraft.txt, and WTMouseAim/planes/*.ini.
    Returns dict: plane_id -> {"title": str, "modules": list[str], "has_ini": bool}
    """
    saved = list_saved_plane_inis()
    catalog = {}

    def _register(pid, title="", mod_tag=""):
        pid = sanitize_plane_id(pid)
        if not pid or pid == "Placeholder":
            return
        rec = catalog.get(pid)
        if rec is None:
            rec = {"title": title or pid, "modules": [], "has_ini": (pid in saved)}
            catalog[pid] = rec
        else:
            if (not rec["title"] or rec["title"] == pid) and title:
                rec["title"] = title
        if mod_tag and mod_tag not in rec["modules"]:
            rec["modules"].append(mod_tag)

    # 1. Scan all air.ini files in #DOF3, #TGA3, #WAW3, #JTW3, #SAS, MODS, etc.
    patterns = [
        os.path.join(GAME_DIR, "*", "STD", "com", "maddox", "il2", "objects", "air.ini"),
        os.path.join(GAME_DIR, "MODS", "*", "com", "maddox", "il2", "objects", "air.ini"),
        os.path.join(GAME_DIR, "FILES", "com", "maddox", "il2", "objects", "air.ini"),
    ]
    air_files = []
    for pat in patterns:
        air_files.extend(glob.glob(pat))

    for af in sorted(set(air_files)):
        rel = os.path.relpath(af, GAME_DIR)
        top_mod = rel.split(os.sep)[0]
        try:
            with open(af, "r", encoding="latin-1", errors="ignore") as f:
                for ln in f:
                    s = ln.strip()
                    if not s or s[0] in (";", "#", "*", "[", "/"):
                        continue
                    parts = s.split()
                    if len(parts) < 2:
                        continue
                    disp, cls_tok = parts[0], parts[1]
                    if cls_tok.startswith("air.") and cls_tok != "air.Placeholder":
                        _register(cls_tok[4:], title=disp, mod_tag=top_mod)
        except Exception:
            pass

    # 2. Scan runtime/aircraft.txt (planes flown previously)
    for ac_log in (AIRCRAFT_LOG_PATH, os.path.join(GAME_DIR, "WTMouseAim_aircraft.txt")):
        if os.path.exists(ac_log):
            try:
                with open(ac_log, "r", encoding="ascii", errors="ignore") as f:
                    for ln in f:
                        parts = ln.strip().split()
                        if parts:
                            cn = parts[0].split(".")[-1]
                            _register(cn, title=cn, mod_tag="flown")
            except Exception:
                pass

    # 3. Ensure every existing .ini in WTMouseAim/planes/ and current plane are included
    for pid in saved:
        if pid != "_default":
            _register(pid, title=pid)
    cur = get_current_plane_id()
    if cur and cur != "_default":
        _register(cur, title=cur)

    for pid, rec in catalog.items():
        rec["has_ini"] = (pid in saved)
    return catalog


def guess_plane_family_prefix(plane_id):
    pid = sanitize_plane_id(plane_id)
    if not pid or pid == "_default":
        return ""
    m = re.match(r"^([A-Za-z]{1,4}_\d+)([A-Za-z])\w+$", pid)
    if m:
        return m.group(1) + m.group(2)
    m = re.match(r"^([A-Za-z]{1,4}_\d+)[A-Za-z]*$", pid)
    if m:
        return m.group(1)
    m = re.match(r"^([A-Za-z]{4,})\d.*$", pid)
    if m:
        return m.group(1)
    return pid[:max(3, len(pid) - 2)]


def bulk_write_plane_gains(params, target_plane_ids, best_params=None, tuned_evals=None):
    """Atomically writes `params` to WTMouseAim/planes/<pid>.ini for every pid in target_plane_ids."""
    clean = clamp_full_params(params)
    clean_best = clamp_full_params(best_params) if best_params else None
    written = []
    for raw_id in target_plane_ids:
        pid = sanitize_plane_id(raw_id)
        if not pid:
            continue
        write_gains_ini(clean, plane_ini_path(pid), tuned_evals=tuned_evals)
        if clean_best is not None:
            write_gains_ini(clean_best, plane_best_path(pid), tuned_evals=tuned_evals)
        written.append(pid)
    return written


def get_active_mod_folder():
    """Reads il2fb.ini ModType=N to identify the currently active module (#SAS, #DOF3, #TGA3, #WAW3, #JTW3)."""
    ini_path = os.path.join(GAME_DIR, "il2fb.ini")
    if not os.path.isfile(ini_path):
        return None
    try:
        mod_map = {}
        cur_idx = None
        mod_type = None
        with open(ini_path, "r", encoding="latin-1", errors="ignore") as f:
            for raw in f:
                ln = raw.strip()
                if not ln or ln.startswith(";"):
                    continue
                if ln.startswith("[Modtype_") and ln.endswith("]"):
                    try:
                        cur_idx = int(ln[9:-1])
                    except ValueError:
                        cur_idx = None
                elif ln.startswith("["):
                    cur_idx = None
                elif "=" in ln:
                    k, v = ln.split("=", 1)
                    k, v = k.strip(), v.strip()
                    if cur_idx is not None and k.lower() == "mods":
                        mod_map[cur_idx] = v
                    elif k.lower() == "modtype":
                        try:
                            mod_type = int(v)
                        except ValueError:
                            pass
        res = mod_map.get(mod_type)
        if res and res.lower() != "none":
            return res
    except Exception:
        pass
    return None


def get_flyable_plane_ids():
    """Returns set of flyable aircraft class IDs dumped by IL-2 (or None if not yet dumped)."""
    if not os.path.isfile(FLYABLE_PLANES_PATH):
        return None
    out = set()
    try:
        with open(FLYABLE_PLANES_PATH, "r", encoding="ascii", errors="ignore") as f:
            for ln in f:
                s = sanitize_plane_id(ln.strip())
                if s and s != "_default":
                    out.add(s)
    except Exception:
        return None
    return out if out else None


def load_preset_slot_params(slot_name="Slot 1 (Bf-109)"):
    """Loads starting parameters from presets/profiles.json (defaulting to Slot 1)."""
    base = {k: d for (k, d, _, _, _) in ALL_PARAMS}
    if os.path.isfile(PROFILES_PATH):
        try:
            with open(PROFILES_PATH, "r", encoding="utf-8") as f:
                profs = json.load(f)
            if isinstance(profs, dict):
                if slot_name in profs and isinstance(profs[slot_name], dict):
                    return clamp_full_params(profs[slot_name])
                # Fallback: match by prefix e.g. "Slot 1"
                for k, v in profs.items():
                    if k.lower().startswith(slot_name.lower()) and isinstance(v, dict):
                        return clamp_full_params(v)
        except Exception:
            pass
    return clamp_full_params(base)


def aircraft_series_key(plane_id, title=""):
    """
    Groups aircraft variants that share the same designation/version series, while keeping
    major versions separate (e.g. BF_109E1/E3/E4/E7 -> BF_109E, BF_109G2/G6/G10 -> BF_109G,
    JU_87A1/A2 -> JU_87A, JU_87D1/D3/D5 -> JU_87D, SpitfireMkIXc/e -> SPITFIRE_MKIX).
    """
    pid = sanitize_plane_id(plane_id).upper()
    t = (title or "").strip().upper()

    # 1. British Mark-series in title (e.g. SpitfireMkIXc, HurricaneMkIIb, TempestMkV)
    m = re.match(r"^([A-Z0-9_-]+?)MK[-_]?([IVX]+|\d+)", t)
    if m:
        base = re.sub(r"[^A-Z0-9]+", "_", m.group(1)).strip("_")
        return f"{base}_MK{m.group(2)}"

    # 2. Classic designation + number + version letter (e.g. BF_109E4 -> BF_109E, FW_190A8 -> FW_190A,
    #    JU_87D3J -> JU_87D, HS_126A1 -> HS_126A, P_51D20NA -> P_51D, P_47D27 -> P_47D, F_4E -> F_4E)
    m = re.match(r"^([A-Z]{1,4}_?\d{1,3})_?([A-Z])(?:\d.*|_.*)?$", pid)
    if m:
        return f"{m.group(1)}{m.group(2)}"

    # 3. Title-based fallback for designation + number + version letter (e.g. Bf-109G-6_Erla -> BF_109G, Ju-87D-5 -> JU_87D)
    m = re.match(r"^([A-Z]{1,4})[-_ ]?(\d{1,3})[-_ ]?([A-Z])(?:\b|[-_/\d])", t)
    if m:
        return f"{m.group(1)}_{m.group(2)}{m.group(3)}"

    # 4. Spitfire/Hurricane/Tempest class-ID numbers (e.g. SPITFIRE925LBSCW -> SPITFIRE9, SPITFIRE16ECLP25 -> SPITFIRE16)
    m = re.match(r"^([A-Z]{4,})(\d{1,2})(?:[A-Z].*)?$", pid)
    if m:
        return f"{m.group(1)}{m.group(2)}"

    # 5. Model + number without series letter (e.g. A6M2N -> A6M2, A6M5C -> A6M5, F4U1D -> F4U1, I_16TYPE24 -> I_16)
    m = re.match(r"^([A-Z]\d[A-Z]\d|[A-Z]{1,4}_?\d{1,3})(?:_.*|[A-Z].*)?$", pid)
    if m:
        return m.group(1)

    return pid


def build_autotune_queue(active_module_only=True, filter_text="", min_evals=30, include_existing=False):
    """
    Builds the automated tuning queue:
      - Only flyable aircraft (from flyable_planes.txt if IL-2 has dumped it, else active module air.ini)
      - Groups by designation/version series (aircraft_series_key)
      - Unless include_existing=True, excludes any aircraft that already has a completed .ini (tunedEvals >= min_evals)
      - Returns (tune_queue, sibling_fill_queue, stats)
        * tune_queue: series to tune representative & copy to all members
        * sibling_fill_queue: series where >=1 member ALREADY has a completed .ini & >=1 sibling is missing/incomplete
    """
    catalog = discover_all_game_planes()
    saved = list_saved_plane_inis()
    req_evals = max(1, int(min_evals))
    completed = set() if include_existing else {pid for pid in saved if read_ini_evals(plane_ini_path(pid)) >= req_evals}
    active_mod = get_active_mod_folder() if active_module_only else None
    flyable = get_flyable_plane_ids()
    # Ignore stale flyable_planes.txt if it was dumped from a different B.A.T. module (<25% overlap with active module)
    if flyable is not None and active_mod:
        mod_pids = [pid for pid, rec in catalog.items() if pid != "_default" and active_mod in rec["modules"]]
        if mod_pids:
            overlap = sum(1 for pid in mod_pids if pid in flyable)
            if (overlap / float(len(mod_pids))) < 0.85:
                flyable = None

    q_raw = (filter_text or "").strip().lower()
    or_groups = [[tok for tok in grp.split() if tok] for grp in q_raw.split("|")]

    series_members = {}
    for pid, rec in catalog.items():
        if pid == "_default":
            continue
        if active_mod and rec["modules"] and active_mod not in rec["modules"]:
            continue
        if flyable is not None and pid not in flyable:
            continue
        if q_raw:
            hay = f"{pid} {rec['title']} {' '.join(rec['modules'])}".lower()
            if not any(all(tok in hay for tok in grp) for grp in or_groups if grp):
                continue
        skey = aircraft_series_key(pid, rec["title"])
        series_members.setdefault(skey, []).append((pid, rec["title"], pid in completed))

    tune_queue = []
    sibling_fill_queue = []
    for skey in sorted(series_members.keys()):
        members = sorted(series_members[skey], key=lambda x: (len(x[0]), x[0]))
        existing = [m for m in members if m[2]]
        missing = [m for m in members if not m[2]]
        if not missing:
            continue
        if existing:
            sibling_fill_queue.append({
                "series": skey,
                "source": existing[0][0],
                "targets": [m[0] for m in missing],
                "title": existing[0][1],
            })
        else:
            tune_queue.append({
                "series": skey,
                "rep": missing[0][0],
                "targets": [m[0] for m in missing],
                "title": missing[0][1],
            })

    stats = {
        "active_mod": active_mod or "ALL",
        "flyable_known": flyable is not None,
        "flyable_count": len(flyable) if flyable is not None else 0,
        "tune_series": len(tune_queue),
        "tune_planes": sum(len(x["targets"]) for x in tune_queue),
        "fill_series": len(sibling_fill_queue),
        "fill_planes": sum(len(x["targets"]) for x in sibling_fill_queue),
    }
    return tune_queue, sibling_fill_queue, stats


def write_autotune_mission(plane_id):
    pid = sanitize_plane_id(plane_id)
    mis_rel = "WTAutoTune/tune.mis"
    mis_abs = os.path.join(GAME_DIR, "Missions", "WTAutoTune", "tune.mis")
    os.makedirs(os.path.dirname(mis_abs), exist_ok=True)

    mis_txt = (
        "[MAIN]\r\n"
        "  MAP Wake/load.ini\r\n"
        "  TIME 12.0\r\n"
        "  CloudType 0\r\n"
        "  CloudHeight 3000.0\r\n"
        "  player g0100\r\n"
        "  army 2\r\n"
        "  playerNum 0\r\n"
        "[Wing]\r\n"
        "  g0100\r\n"
        "[g0100]\r\n"
        "  Planes 1\r\n"
        "  Skill 1\r\n"
        f"  Class air.{pid}\r\n"
        "  Fuel 100\r\n"
        "  weapons default\r\n"
        "[g0100_Way]\r\n"
        "  NORMFLY 15000.0 15000.0 2200.0 340.0 &0\r\n"
        "  NORMFLY 35000.0 15000.0 2200.0 340.0 &0\r\n"
        "[NStationary]\r\n"
        "[Buildings]\r\n"
        "[Bridge]\r\n"
        "[House]\r\n"
    )
    with open(mis_abs, "w", encoding="ascii", newline="") as f:
        f.write(mis_txt)
    return pid, mis_rel


def is_il2_running():
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq il2fb.exe", "/NH"],
            creationflags=0x08000000,
            stderr=subprocess.DEVNULL,
        ).decode("ascii", errors="ignore")
        return "il2fb.exe" in out.lower()
    except Exception:
        return True


def restart_il2_and_spawn(plane_id, timeout_sec=110.0, stop_event=None, on_status=None):
    """
    Cleanly restarts il2fb.exe to flush 32-bit native memory, injects a temporary startup
    command in `rcu` so IL-2 boots straight into `WTAutoTune/tune.mis` for `plane_id`,
    waits for spawn, and always restores the original `rcu`.
    """
    pid, mis_rel = write_autotune_mission(plane_id)
    il2_exe = os.path.join(GAME_DIR, "il2fb.exe")
    if not os.path.isfile(il2_exe):
        return False, f"il2fb.exe not found at {il2_exe}"

    if on_status:
        on_status(f"Restarting IL-2 (clearing 32-bit RAM) & auto-loading {pid}...")

    # 1. Terminate existing il2fb.exe and wait for full exit
    try:
        subprocess.run(
            ["taskkill", "/IM", "il2fb.exe", "/F"],
            creationflags=0x08000000,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass
    t_kill = time.time()
    while is_il2_running() and (time.time() - t_kill) < 8.0:
        if stop_event is not None and stop_event.is_set():
            return False, "stopped"
        time.sleep(0.3)
    time.sleep(1.0)

    # Clear stale trigger/status files
    for p in (LOAD_MISSION_PATH, LOAD_MISSION_STATUS_PATH, TRIG_PATH, TIMESPEED_PATH):
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass

    # 2. Temporarily set Intro=1 and pre-stage load_mission.txt so WTMouseAim switches straight into tune.mis on frame 1!
    conf_path = os.path.join(GAME_DIR, "conf.ini")
    def _set_intro(en):
        if not os.path.isfile(conf_path):
            return
        try:
            txt = open(conf_path, "r", encoding="latin-1", errors="ignore").read()
            t, o = ("Intro=1", "Intro=0") if en else ("Intro=0", "Intro=1")
            if o in txt:
                with open(conf_path, "w", encoding="latin-1", newline="") as f:
                    f.write(txt.replace(o, t, 1))
        except Exception:
            pass

    launch_ts = time.time()
    try:
        atomic_write_text(LOAD_MISSION_PATH, mis_rel + "\n")
        _set_intro(True)
        subprocess.Popen([il2_exe], cwd=GAME_DIR)

        # 3. Wait for IL-2 to boot and spawn `pid` (current_plane.txt updated after launch_ts)
        while (time.time() - launch_ts) < timeout_sec:
            if stop_event is not None and stop_event.is_set():
                return False, "stopped"
            if os.path.isfile(CURRENT_PLANE_PATH):
                try:
                    mt = os.path.getmtime(CURRENT_PLANE_PATH)
                    if mt >= launch_ts and get_current_plane_id() == pid:
                        time.sleep(0.8)
                        return True, "OK"
                except OSError:
                    pass
            time.sleep(0.4)
        return False, f"timeout waiting for restarted IL-2 to spawn {pid}"
    finally:
        _set_intro(False)


def spawn_aircraft_mission(plane_id, time_speed=1024, timeout_sec=28.0, stop_event=None):
    """
    Generates a clean 1-plane mid-air mission on Wake/load.ini for `plane_id`,
    requests IL-2 to load it via WTMouseAim/runtime/load_mission.txt, and waits for spawn.
    """
    pid, mis_rel = write_autotune_mission(plane_id)

    # Clear previous status
    if os.path.exists(LOAD_MISSION_STATUS_PATH):
        try:
            os.remove(LOAD_MISSION_STATUS_PATH)
        except OSError:
            pass

    atomic_write_text(LOAD_MISSION_PATH, mis_rel + "\n")

    t0 = time.time()
    saw_ok = False
    while time.time() - t0 < timeout_sec:
        if stop_event is not None and stop_event.is_set():
            return False, "stopped"
        if not saw_ok and os.path.isfile(LOAD_MISSION_STATUS_PATH):
            try:
                with open(LOAD_MISSION_STATUS_PATH, "r", encoding="ascii", errors="ignore") as f:
                    st = f.readline().strip()
                if st.startswith("ERR"):
                    return False, st
                if st.startswith("OK"):
                    saw_ok = True
            except OSError:
                pass
        if saw_ok and get_current_plane_id() == pid:
            # Stay at 1x during spawn so the aircraft never flies off-map before Eval 1 starts!
            time.sleep(0.4)
            return True, "OK"
        time.sleep(0.15)

    return False, f"timeout waiting for {pid} to spawn (saw_ok={saw_ok}, current={get_current_plane_id()})"


class BatchAutoTuner:
    """
    Fully automated multi-aircraft tuning pipeline:
      1. Optionally fills missing siblings in already-tuned series from their existing sibling .ini.
      2. For each untuned designation/version series, spawns its representative aircraft in IL-2,
         runs `evals_per_series` (default 30) CMA-ES evaluations starting from `start_slot` (default Slot 1),
         saves the tuned .ini, and copies it to all sibling variants in that series.
    """
    def __init__(
        self,
        tune_queue,
        sibling_fill_queue=None,
        fill_existing_siblings=True,
        start_slot="Slot 1 (Bf-109)",
        scope_name="Full (22p)",
        method="CMA-ES",
        evals_per_series=30,
        sim_speed=1024,
        restart_every=70,
        fast_sim=True,
        stop_event=None,
        on_status=None,
        on_eval_start=None,
        on_eval_done=None,
        on_series_done=None,
    ):
        self.tune_queue = list(tune_queue)
        self.sibling_fill_queue = list(sibling_fill_queue or [])
        self.fill_existing_siblings = fill_existing_siblings
        self.start_slot = start_slot
        self.base_params = load_preset_slot_params(start_slot)
        self.scope_name = scope_name
        self.method = method
        self.evals_per_series = max(4, int(evals_per_series))
        self.sim_speed = sim_speed
        self.restart_every = max(0, int(restart_every))
        self.fast_sim = bool(fast_sim)
        self.stop_event = stop_event or threading.Event()
        self.on_status = on_status
        self.on_eval_start = on_eval_start
        self.on_eval_done = on_eval_done
        self.on_series_done = on_series_done

    def _emit(self, msg):
        if self.on_status:
            self.on_status(msg)
        else:
            print(msg, flush=True)

    def run(self):
        filled_count = 0
        if self.fill_existing_siblings and self.sibling_fill_queue:
            for item in self.sibling_fill_queue:
                if self.stop_event.is_set():
                    break
                src_pid = item["source"]
                src_p = read_gains_ini(plane_ini_path(src_pid))
                bp_path = plane_best_path(src_pid)
                src_bp = read_gains_ini(bp_path) if os.path.isfile(bp_path) else None
                written = bulk_write_plane_gains(src_p, item["targets"], best_params=src_bp)
                filled_count += len(written)
            if filled_count > 0:
                self._emit(f"Auto-filled {filled_count} missing sibling .ini file(s) from already-tuned series.")

        tuned_series = 0
        tuned_planes = 0
        planes_since_restart = 0
        skipped = []
        total = len(self.tune_queue)

        for idx, item in enumerate(self.tune_queue, start=1):
            if self.stop_event.is_set():
                break
            skey = item["series"]
            rep = item["rep"]
            targets = item["targets"]
            self._emit(f"[{idx}/{total}] Spawning {rep} (series {skey}, {len(targets)} plane(s))...")

            # Pre-seed rep's .ini with starting preset (Slot 1) and tunedEvals=0 so interrupted runs re-queue cleanly
            write_gains_ini(self.base_params, plane_ini_path(rep), tuned_evals=0)

            need_restart = (
                (self.restart_every > 0 and planes_since_restart >= self.restart_every)
                or (not is_il2_running())
            )
            if need_restart:
                ok, reason = restart_il2_and_spawn(
                    rep, stop_event=self.stop_event, on_status=self._emit
                )
                if ok:
                    planes_since_restart = 0
            else:
                ok, reason = spawn_aircraft_mission(rep, time_speed=self.sim_speed, stop_event=self.stop_event)
                # If IL-2 died mid-spawn, auto-restart once and retry this plane cleanly!
                if not ok and reason != "stopped" and not is_il2_running():
                    ok, reason = restart_il2_and_spawn(
                        rep, stop_event=self.stop_event, on_status=self._emit
                    )
                    if ok:
                        planes_since_restart = 0

            if not ok:
                if reason == "stopped":
                    break
                self._emit(f"[{idx}/{total}] SKIP {skey} ({rep}): {reason}")
                # Remove the pre-seeded un-tuned .ini so it isn't mistaken for a tuned plane
                try:
                    os.remove(plane_ini_path(rep))
                except OSError:
                    pass
                skipped.append((skey, rep, reason))
                continue

            planes_since_restart += 1

            self._emit(f"[{idx}/{total}] Tuning {rep} ({skey}) — {self.evals_per_series} evals from {self.start_slot}...")
            speed_applied = [False]

            def _wrapped_eval_start(ev_i, ev_tot, params):
                if (not self.fast_sim) and (not speed_applied[0]) and self.sim_speed and self.sim_speed > 1:
                    speed_applied[0] = True
                    # Trigger high speed right as Eval 1 starts (after plane is safely alive at 1x)
                    def _bump():
                        time.sleep(0.15)
                        atomic_write_text(TIMESPEED_PATH, f"{int(self.sim_speed)}\n")
                    threading.Thread(target=_bump, daemon=True).start()
                if self.on_eval_start:
                    self.on_eval_start(ev_i, ev_tot, params)

            def _respawn_dead(pid):
                self._emit(f"[{idx}/{total}] {pid} crashed during eval — respawning fresh aircraft...")
                speed_applied[0] = False
                spawn_aircraft_mission(pid, time_speed=1, stop_event=self.stop_event)

            opt = BlackBoxOptimizer(
                base_params=self.base_params,
                plane_id=rep,
                scope_name=self.scope_name,
                method=self.method,
                max_evals=self.evals_per_series,
                timeout_sec=25.0,
                initial_delay_sec=0.0,
                stop_event=self.stop_event,
                on_eval_start=_wrapped_eval_start,
                on_eval_done=self.on_eval_done,
                on_crash_respawn=_respawn_dead,
                fast_sim=self.fast_sim,
            )
            best_p, best_c, best_bd = opt.run()

            # Drop speed back to 1x immediately after Eval 30 finishes when running live time-compression
            if not self.fast_sim:
                try:
                    atomic_write_text(TIMESPEED_PATH, "1\n")
                    time.sleep(0.25)
                except Exception:
                    pass

            if self.stop_event.is_set() and opt.eval_count < 3:
                try:
                    os.remove(plane_ini_path(rep))
                except OSError:
                    pass
                break

            # Copy tuned parameters & best backup to ALL untuned variants in this designation/version series!
            written = bulk_write_plane_gains(best_p, targets, best_params=best_p, tuned_evals=opt.eval_count)
            tuned_series += 1
            tuned_planes += len(written)
            self._emit(
                f"[{idx}/{total}] DONE {skey} ({rep}) | Best={best_c:.2f} -> saved {len(written)} plane(s): {', '.join(written[:6])}"
                + (f" (+{len(written)-6} more)" if len(written) > 6 else "")
            )
            if self.on_series_done:
                self.on_series_done(idx, total, skey, rep, written, best_c, best_bd)

        return {
            "tuned_series": tuned_series,
            "tuned_planes": tuned_planes,
            "filled_siblings": filled_count,
            "skipped": skipped,
        }


def clamp_full_params(params):
    out = {}
    for k, d, lo, hi, is_int in ALL_PARAMS:
        v = float(params.get(k, d))
        v = max(lo, min(hi, v))
        out[k] = float(int(round(v))) if is_int else round(v, 4)
    return out


def read_gains_ini(path=None):
    if path is None:
        path = plane_ini_path()
    vals = {k: d for (k, d, _, _, _) in ALL_PARAMS}
    if not os.path.exists(path):
        return clamp_full_params(vals)
    try:
        with open(path, "r", encoding="ascii") as f:
            for ln in f:
                ln = ln.strip()
                if not ln or ln.startswith("#") or ln.startswith(";") or "=" not in ln:
                    continue
                k, v = ln.split("=", 1)
                k = k.strip()
                if k in PARAM_META:
                    vals[k] = float(v.strip())
    except Exception:
        pass
    return clamp_full_params(vals)


def atomic_write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.makedirs(RUNTIME_DIR, exist_ok=True)
    # Stage temp file in RUNTIME_DIR so WTMouseAim/, planes/, and presets/ stay 100% clean
    tmp = os.path.join(RUNTIME_DIR, f".tmp_{os.path.basename(path)}_{os.getpid()}_{threading.get_ident()}")
    with open(tmp, "w", encoding="ascii") as f:
        f.write(text)
        f.flush()
    os.replace(tmp, path)


def read_ini_evals(path=None, default_existing=30):
    """Reads tunedEvals=<N> from a plane .ini (0 if missing, default_existing=30 if legacy file without key)."""
    if path is None:
        path = plane_ini_path()
    if not os.path.exists(path):
        return 0
    try:
        with open(path, "r", encoding="ascii", errors="ignore") as f:
            for ln in f:
                s = ln.strip()
                if s.startswith("tunedEvals="):
                    return max(0, int(s.split("=", 1)[1].strip()))
    except Exception:
        pass
    return int(default_existing)


def write_gains_ini(params, path=None, tuned_evals=None):
    if path is None:
        path = plane_ini_path()
    if tuned_evals is None and os.path.exists(path):
        tuned_evals = read_ini_evals(path, default_existing=30)
    clean = clamp_full_params(params)
    lines = ["method=11"]
    for k, _, _, _, is_int in ALL_PARAMS:
        if is_int:
            lines.append(f"{k}={int(round(clean[k]))}")
        else:
            lines.append(f"{k}={clean[k]:.4f}")
    if tuned_evals is not None:
        lines.append(f"tunedEvals={max(0, int(tuned_evals))}")
    atomic_write_text(path, "\n".join(lines) + "\n")
    return clean


def ensure_default_plane_ini():
    def_path = plane_ini_path("_default")
    if not os.path.exists(def_path):
        defaults = {k: d for (k, d, _, _, _) in ALL_PARAMS}
        write_gains_ini(defaults, def_path)
    return def_path


def parse_score_file(score_path, expected_run_id=None):
    if not os.path.exists(score_path):
        return None
    try:
        with open(score_path, "r", encoding="ascii") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return None
    if len(lines) < 3 or not lines[-1].startswith("RUN_ID,"):
        return None
    run_id = lines[-1].split(",", 1)[1].strip()
    if expected_run_id is not None and run_id != str(expected_run_id):
        return None

    stages = {}
    avg = None
    fast_cost = None
    fast_bd = None
    unreached = 0
    for ln in lines[1:-1]:
        parts = ln.split(",")
        if parts[0] == "FAST_COST" and len(parts) >= 11:
            try:
                fast_cost = float(parts[1])
                fast_bd = {
                    "total": round(fast_cost, 3),
                    "track": round(float(parts[2]), 2),
                    "over": round(float(parts[3]), 2),
                    "wobble": round(float(parts[4]), 2),
                    "pump": round(float(parts[5]), 2),
                    "bank": round(float(parts[6]), 2),
                    "stall": round(float(parts[7]), 2),
                    "t05": round(float(parts[8]), 2),
                    "final_err": round(float(parts[9]), 2),
                    "unreached": int(round(float(parts[10]))),
                }
            except ValueError:
                pass
            continue
        if len(parts) < 7:
            continue
        name = parts[0]
        vals = [float(x) for x in parts[1:7]]
        rec = {
            "t2": vals[0],
            "t05": vals[1],
            "final_err": vals[2],
            "wobble": vals[3],
            "overshoot": vals[4],
            "min_err": vals[5],
        }
        if name == "AVERAGE":
            avg = rec
        else:
            stages[name] = rec
            if vals[1] < 0.0:
                unreached += 1
    if avg is None:
        return None
    return {"run_id": run_id, "avg": avg, "stages": stages, "unreached": unreached, "fast_cost": fast_cost, "fast_bd": fast_bd}


def evaluate_trace_cost(trace_path=TRACE_PATH, score_path=SCORE_PATH, expected_run_id=None, scope_name="Core All-Axis (15p)"):
    """
    Rich physics-based black-box cost function computed from BOTH WTMouseAim_trace.csv
    (per-tick 33Hz trajectories) and WTMouseAim_score.txt (stage summary).

    Components:
      - track:  ITAE + settle time (T<2, T<0.5) + final error
      - over:   pitch/yaw overshoot
      - wobble: post-snap angular-rate total variation (kills ringing/oscillation)
      - pump:   post-snap control-surface total variation (kills 2 Hz rudder/elev pumping!)
      - bank:   banked-turn cross-in-circle lateral error |y_err| + over-bank guard
      - stall:  AoA > 88% AOA_Crit safety hinge + crash/low-speed guard
    """
    sc = parse_score_file(score_path, expected_run_id)
    if sc is None:
        return 9999.0, {"error": "score_missing"}

    if not os.path.exists(trace_path):
        return 9999.0, {"error": "trace_missing"}

    # Parse trace rows grouped by stage (skip 00_Settle)
    by_stage = {}
    min_alt = 99999.0
    min_ias = 99999.0
    total_rows = 0
    try:
        with open(trace_path, "r", encoding="ascii") as f:
            reader = csv.DictReader(f)
            for row in reader:
                st = row.get("stage", "")
                if not st or st == "00_Settle":
                    continue
                t = float(row["sim_t"])
                ias = float(row["ias"])
                alt = float(row["alt"])
                aoa = float(row["aoa"])
                aoa_crit = max(8.0, float(row["aoa_crit"]))
                aos = float(row["aos"])
                bank = float(row["bank_deg"])
                aim_el = float(row["aim_el"])
                nose_el = float(row["nose_el"])
                tot_err = float(row["tot_err"])
                p_err = float(row["p_err"])
                y_err = float(row["y_err"])
                p_rate = float(row["p_rate"])
                y_rate = float(row["y_rate"])
                r_rate = float(row["r_rate"])
                elev = float(row["elev"])
                ail = float(row["ail"])
                rud = float(row["rud"])

                min_alt = min(min_alt, alt)
                min_ias = min(min_ias, ias)
                total_rows += 1
                by_stage.setdefault(st, []).append(
                    (t, aoa, aoa_crit, aos, bank, tot_err, p_err, y_err, p_rate, y_rate, r_rate, elev, ail, rud, aim_el, nose_el)
                )
    except Exception as e:
        return 9999.0, {"error": f"trace_parse:{e}"}

    if total_rows < 200 or min_alt < 400.0 or min_ias < 95.0:
        return 9999.0, {"error": f"crashed_or_short(rows={total_rows},alt={min_alt:.0f},ias={min_ias:.0f})"}

    # Scope-aware stage & axis weights so scoped optimization focuses cleanly on target axes
    yaw_only = (scope_name == "Yaw Only (6p)")
    pitch_only = (scope_name == "Pitch & Stall (7p)")
    roll_only = (scope_name == "Roll & Turns (6p)")

    j_track = 0.0
    j_over = 0.0
    j_wobble = 0.0
    j_pump = 0.0
    j_bank = 0.0
    j_stall = 0.0
    w_sum = 0.0

    for st_name, pts in by_stage.items():
        if len(pts) < 10:
            continue
        t0 = pts[0][0]
        dur = max(0.5, pts[-1][0] - t0)

        # Stage weight
        sw = 1.0
        if yaw_only:
            if st_name in YAW_STAGES:
                sw = 3.0
            elif st_name in TURN_STAGES:
                sw = 1.2
            else:
                sw = 0.4
        elif pitch_only:
            sw = 2.5 if st_name in PITCH_STAGES else 0.7
        elif roll_only:
            sw = 2.5 if st_name in TURN_STAGES else 0.4
        w_sum += sw

        # 1. Tracking ITAE + score metrics
        itae = 0.0
        for i in range(1, len(pts)):
            dt = max(0.001, pts[i][0] - pts[i - 1][0])
            ts = pts[i][0] - t0
            err_used = abs(pts[i][7]) if (yaw_only and st_name in YAW_STAGES) else pts[i][5]
            itae += (ts / dur) * err_used * dt
        itae /= dur

        st_sc = sc["stages"].get(st_name)
        st_track = 1.8 * itae
        st_over = 0.0
        if st_sc is not None:
            t2 = st_sc["t2"] if st_sc["t2"] >= 0.0 else dur + 1.0
            t05 = st_sc["t05"] if st_sc["t05"] >= 0.0 else dur + 1.5
            st_track += 0.9 * t2 + 1.4 * t05 + 4.5 * st_sc["final_err"] + 2.5 * st_sc["min_err"]
            st_over += 3.5 * st_sc["overshoot"]
        j_track += sw * st_track
        j_over += sw * st_over

        # 2. Post-snap wobble (angular rate TV + oscillation reversals) & control pumping (surface TV + reversals)
        p_tv = 0.0; y_tv = 0.0; r_tv = 0.0
        el_tv = 0.0; ai_tv = 0.0; ru_tv = 0.0
        p_rev = 0.0; y_rev = 0.0; r_rev = 0.0
        el_rev = 0.0; ru_rev = 0.0
        n_post = 0
        # Also banked cross-in-circle lateral error, nose sag below aim, & stall hinge
        lat_sum = 0.0; sag_sum = 0.0; overbank_sum = 0.0; stall_sum = 0.0
        n_all = len(pts)

        for i in range(1, len(pts)):
            ts = pts[i][0] - t0
            aoa, aoa_crit, aos, bank = pts[i][1], pts[i][2], pts[i][3], pts[i][4]
            y_err = pts[i][7]
            aim_el, nose_el = pts[i][14], pts[i][15]

            # AoA stall safety hinge (above 88% of critical AoA)
            aoa_frac = aoa / aoa_crit
            if aoa_frac > 0.88:
                stall_sum += ((aoa_frac - 0.88) * 18.0) ** 2

            # Banked turn alignment (keep '+' cross inside circle, prevent nose sagging below aim, avoid >98 deg overbank)
            if st_name in TURN_STAGES and ts > 0.60:
                lat_sum += abs(y_err)
                sag = max(0.0, aim_el - nose_el)
                sag_sum += sag
                if st_name in LEVEL_TURN_STAGES and abs(bank) > 98.0:
                    overbank_sum += (abs(bank) - 98.0) * 0.4

            # Post-snap & mid-turn oscillation / pumping (after 0.45s snap)
            if ts > 0.45:
                dp = pts[i][8] - pts[i - 1][8]
                dy = pts[i][9] - pts[i - 1][9]
                dr = pts[i][10] - pts[i - 1][10]
                delv = pts[i][11] - pts[i - 1][11]
                dail = pts[i][12] - pts[i - 1][12]
                drud = pts[i][13] - pts[i - 1][13]

                p_tv += abs(dp); y_tv += abs(dy); r_tv += abs(dr)
                el_tv += abs(delv); ai_tv += abs(dail); ru_tv += abs(drud)

                # Explicit sign-reversal (true oscillation/wobble/pumping, ignores smooth monotonic braking!)
                if i >= 2:
                    dp0 = pts[i - 1][8] - pts[i - 2][8]
                    dy0 = pts[i - 1][9] - pts[i - 2][9]
                    dr0 = pts[i - 1][10] - pts[i - 2][10]
                    de0 = pts[i - 1][11] - pts[i - 2][11]
                    du0 = pts[i - 1][13] - pts[i - 2][13]
                    if dp * dp0 < 0.0:
                        p_rev += min(abs(dp), abs(dp0))
                    if dy * dy0 < 0.0:
                        y_rev += min(abs(dy), abs(dy0))
                    if dr * dr0 < 0.0:
                        r_rev += min(abs(dr), abs(dr0))
                    if delv * de0 < 0.0:
                        el_rev += min(abs(delv), abs(de0))
                    if drud * du0 < 0.0:
                        ru_rev += min(abs(drud), abs(du0))
                n_post += 1

        if n_post > 0:
            p_tv /= n_post; y_tv /= n_post; r_tv /= n_post
            el_tv /= n_post; ai_tv /= n_post; ru_tv /= n_post
            p_rev /= n_post; y_rev /= n_post; r_rev /= n_post
            el_rev /= n_post; ru_rev /= n_post
            # Boost mid-turn oscillation sensitivity on sustained 90-deg turns
            turn_mult = 1.45 if st_name in SUSTAINED_TURN_STAGES else 1.0
            if yaw_only:
                st_wob = (3.0 * y_tv + 8.0 * y_rev + 0.4 * p_tv + 0.15 * r_tv) * turn_mult
                st_pmp = (85.0 * ru_tv + 180.0 * ru_rev + 10.0 * el_tv + 5.0 * ai_tv) * turn_mult
            elif pitch_only:
                st_wob = (2.4 * p_tv + 6.5 * p_rev + 0.5 * y_tv + 0.15 * r_tv) * turn_mult
                st_pmp = (55.0 * el_tv + 140.0 * el_rev + 15.0 * ru_tv + 5.0 * ai_tv) * turn_mult
            elif roll_only:
                st_wob = (0.9 * r_tv + 2.5 * r_rev + 1.8 * y_tv + 4.5 * y_rev + 0.8 * p_tv) * turn_mult
                st_pmp = (45.0 * ai_tv + 45.0 * ru_tv + 100.0 * ru_rev + 15.0 * el_tv) * turn_mult
            else:
                st_wob = (1.4 * p_tv + 4.5 * p_rev + 2.0 * y_tv + 6.0 * y_rev + 0.30 * r_tv + 1.0 * r_rev) * turn_mult
                st_pmp = (40.0 * el_tv + 110.0 * el_rev + 60.0 * ru_tv + 140.0 * ru_rev + 20.0 * ai_tv) * turn_mult
            j_wobble += sw * st_wob
            j_pump += sw * st_pmp

        if st_name in TURN_STAGES:
            j_bank += sw * (1.2 * (lat_sum / max(1, n_all)) + 1.4 * (sag_sum / max(1, n_all)) + 1.5 * (overbank_sum / max(1, n_all)))
        j_stall += sw * (stall_sum / max(1, n_all))

    if w_sum <= 0.0:
        return 9999.0, {"error": "no_stages"}

    j_track /= w_sum
    j_over /= w_sum
    j_wobble /= w_sum
    j_pump /= w_sum
    j_bank /= w_sum
    j_stall /= w_sum

    # Small extra penalty for unreached stages
    j_unreach = 0.8 * sc["unreached"] if not yaw_only else 0.4 * sum(
        1 for st in YAW_STAGES if sc["stages"].get(st, {}).get("t05", -1) < 0
    )
    total = j_track + j_over + j_wobble + j_pump + j_bank + j_stall + j_unreach
    breakdown = {
        "total": round(total, 3),
        "track": round(j_track, 2),
        "over": round(j_over, 2),
        "wobble": round(j_wobble, 2),
        "pump": round(j_pump, 2),
        "bank": round(j_bank, 2),
        "stall": round(j_stall, 2),
        "t05": round(sc["avg"]["t05"], 2),
        "final_err": round(sc["avg"]["final_err"], 2),
        "unreached": sc["unreached"],
    }
    return total, breakdown


class OptimizationStopped(Exception):
    pass


class BlackBoxOptimizer:
    def __init__(
        self,
        base_params,
        plane_id=None,
        scope_name="Full (22p)",
        method="CMA-ES",
        max_evals=60,
        timeout_sec=110.0,
        initial_delay_sec=3.0,
        stop_event=None,
        on_eval_start=None,
        on_eval_done=None,
        on_log=None,
        on_crash_respawn=None,
        fast_sim=False,
        runtime_dir=None,
    ):
        self.base_params = clamp_full_params(base_params)
        self.plane_id = sanitize_plane_id(plane_id or get_current_plane_id())
        self.gains_path = plane_ini_path(self.plane_id)
        self.best_opt_path = plane_best_path(self.plane_id)
        self.scope_name = scope_name
        self.active_keys = list(SCOPES.get(scope_name, SCOPES["Full (22p)"]))
        self.method = method
        self.max_evals = max(4, int(max_evals))
        self.timeout_sec = timeout_sec
        self.initial_delay_sec = initial_delay_sec
        self.stop_event = stop_event or threading.Event()
        self.on_eval_start = on_eval_start
        self.on_eval_done = on_eval_done
        self.on_log = on_log
        self.on_crash_respawn = on_crash_respawn
        self.fast_sim = bool(fast_sim)
        rdir = runtime_dir or RUNTIME_DIR
        self.trig_path = os.path.join(rdir, "run_test.txt")
        self.fast_trig_path = os.path.join(rdir, "run_fast_sim.txt")
        self.fast_batch_trig_path = os.path.join(rdir, "run_fast_sim_batch.txt")
        self.fast_batch_score_path = os.path.join(rdir, "batch_scores.txt")
        self.score_path = os.path.join(rdir, "score.txt")
        self.trace_path = os.path.join(rdir, "trace.csv")

        self.eval_count = 0
        self.best_cost = float("inf")
        self.best_params = dict(self.base_params)
        self.best_breakdown = {}
        self.baseline_cost = None
        self.history = []

    def _log(self, msg):
        if self.on_log:
            self.on_log(msg)
        else:
            print(msg, flush=True)

    def _vec_to_params(self, u):
        p = dict(self.base_params)
        for i, k in enumerate(self.active_keys):
            _, lo, hi, is_int = PARAM_META[k]
            ui = float(np.clip(u[i], 0.0, 1.0))
            val = lo + ui * (hi - lo)
            p[k] = float(int(round(val))) if is_int else round(val, 4)
        return p

    def _params_to_vec(self, p):
        u = np.zeros(len(self.active_keys), dtype=float)
        for i, k in enumerate(self.active_keys):
            _, lo, hi, _ = PARAM_META[k]
            u[i] = (float(p[k]) - lo) / max(1e-9, hi - lo)
        return np.clip(u, 0.0, 1.0)

    def _append_history(self, idx, cost, bd, params, is_best):
        new_file = not os.path.exists(HIST_PATH)
        has_plane_col = True
        if not new_file:
            try:
                with open(HIST_PATH, "r", encoding="ascii", errors="ignore") as rf:
                    first_ln = rf.readline()
                has_plane_col = first_ln.startswith("timestamp,plane,")
            except Exception:
                has_plane_col = False
        try:
            with open(HIST_PATH, "a", newline="", encoding="ascii") as f:
                w = csv.writer(f)
                if new_file:
                    w.writerow(
                        ["timestamp", "plane", "eval", "scope", "method", "is_best", "cost",
                         "track", "over", "wobble", "pump", "bank", "stall", "t05", "final_err"]
                        + PARAM_ORDER
                    )
                if has_plane_col:
                    prefix = [time.strftime("%Y-%m-%d %H:%M:%S"), self.plane_id, idx, self.scope_name, self.method]
                else:
                    prefix = [time.strftime("%Y-%m-%d %H:%M:%S"), idx, f"{self.plane_id}:{self.scope_name}", self.method]
                w.writerow(
                    prefix + [
                        1 if is_best else 0, f"{cost:.4f}",
                        bd.get("track", ""), bd.get("over", ""), bd.get("wobble", ""),
                        bd.get("pump", ""), bd.get("bank", ""), bd.get("stall", ""),
                        bd.get("t05", ""), bd.get("final_err", "")
                    ]
                    + [params[k] for k in PARAM_ORDER]
                )
        except Exception:
            pass

    def evaluate_u(self, u):
        if self.stop_event.is_set() or self.eval_count >= self.max_evals:
            raise OptimizationStopped()

        self.eval_count += 1
        idx = self.eval_count
        params = self._vec_to_params(u)

        if self.on_eval_start:
            self.on_eval_start(idx, self.max_evals, params)

        # Write candidate gains to active plane's .ini file with in-progress eval count (idx-1), then trigger IL-2
        write_gains_ini(params, self.gains_path, tuned_evals=idx - 1)
        run_id = f"opt_{int(time.time() * 1000)}_{idx}"
        if self.fast_sim:
            smode = 1 if self.scope_name == "Yaw Only (6p)" else (2 if self.scope_name == "Pitch & Stall (7p)" else (3 if self.scope_name == "Roll & Turns (6p)" else 0))
            atomic_write_text(self.fast_trig_path, f"{run_id}|{smode}|0\n")
        else:
            atomic_write_text(self.trig_path, run_id + "\n")

        # Wait for WTAutoTest / WTFastSim to emit RUN_ID,<run_id> in score.txt
        t0 = time.time()
        cost = 9999.0
        bd = {"error": "timeout"}
        while time.time() - t0 < self.timeout_sec:
            if self.stop_event.is_set():
                raise OptimizationStopped()
            sc = parse_score_file(self.score_path, expected_run_id=run_id)
            if sc is not None:
                if sc["avg"]["final_err"] >= 98.0 and len(sc["stages"]) == 0:
                    cost = 9999.0
                    bd = {"error": "aircraft_dead"}
                    break
                if self.fast_sim and sc.get("fast_cost") is not None:
                    cost = sc["fast_cost"]
                    bd = sc["fast_bd"]
                    break
                # Tiny settle so trace CSV handle is completely released on Windows
                time.sleep(0.03 if self.fast_sim else 0.08)
                cost, bd = evaluate_trace_cost(self.trace_path, self.score_path, expected_run_id=run_id, scope_name=self.scope_name)
                break
            time.sleep(0.01 if self.fast_sim else 0.15)

        if cost >= 9000.0 and self.on_crash_respawn is not None and not self.stop_event.is_set():
            self.on_crash_respawn(self.plane_id)

        if self.baseline_cost is None:
            self.baseline_cost = cost

        is_best = cost < self.best_cost
        if is_best:
            self.best_cost = cost
            self.best_params = dict(params)
            self.best_breakdown = dict(bd)
            write_gains_ini(self.best_params, self.best_opt_path, tuned_evals=idx)

        self.history.append((idx, cost, bd, params, is_best))
        self._append_history(idx, cost, bd, params, is_best)

        if self.on_eval_done:
            self.on_eval_done(idx, self.max_evals, cost, self.best_cost, self.baseline_cost, bd, self.best_breakdown, params, is_best)
        else:
            tag = " ★ NEW BEST" if is_best else ""
            self._log(
                f"[{self.plane_id}] Eval {idx:2d}/{self.max_evals} | cost={cost:6.2f} (best={self.best_cost:6.2f}) | "
                f"trk={bd.get('track',0):.1f} ov={bd.get('over',0):.1f} wob={bd.get('wobble',0):.1f} "
                f"pmp={bd.get('pump',0):.1f} bnk={bd.get('bank',0):.1f} stl={bd.get('stall',0):.1f}{tag}"
            )
        return cost

    def evaluate_batch_u(self, cand_u_list):
        """Evaluates an entire CMA-ES generation in a single Java WTFastSim batch call (zero per-eval IPC/render wait)."""
        if not cand_u_list:
            return []
        if self.stop_event.is_set():
            raise OptimizationStopped()

        smode = 1 if self.scope_name == "Yaw Only (6p)" else (2 if self.scope_name == "Pitch & Stall (7p)" else (3 if self.scope_name == "Roll & Turns (6p)" else 0))
        batch_id = f"bat_{int(time.time() * 1000)}_{self.eval_count + 1}"
        cand_params = []
        lines = [f"{batch_id}|{smode}"]
        for ci, u in enumerate(cand_u_list):
            p = self._vec_to_params(u)
            cand_params.append(p)
            kv = []
            for k, _, _, _, is_int in ALL_PARAMS:
                kv.append(f"{k}={int(round(p[k]))}" if is_int else f"{k}={p[k]:.4f}")
            lines.append(f"{ci}|" + ",".join(kv))

        if self.on_eval_start:
            self.on_eval_start(self.eval_count + 1, self.max_evals, cand_params[0])

        atomic_write_text(self.fast_batch_trig_path, "\n".join(lines) + "\n")

        t0 = time.time()
        batch_timeout = max(self.timeout_sec, 6.0 * len(cand_u_list))
        parsed = None
        while (time.time() - t0) < batch_timeout:
            if self.stop_event.is_set():
                raise OptimizationStopped()
            if os.path.exists(self.fast_batch_score_path):
                try:
                    with open(self.fast_batch_score_path, "r", encoding="ascii") as f:
                        flines = [ln.strip() for ln in f if ln.strip()]
                    if flines and flines[-1] == f"BATCH_ID,{batch_id}":
                        parsed = {}
                        for ln in flines[:-1]:
                            if ln.startswith("CAND,"):
                                parts = ln.split(",")
                                if len(parts) >= 12:
                                    cid = int(parts[1])
                                    tot = float(parts[2])
                                    bd = {
                                        "total": round(tot, 3),
                                        "track": round(float(parts[3]), 2),
                                        "over": round(float(parts[4]), 2),
                                        "wobble": round(float(parts[5]), 2),
                                        "pump": round(float(parts[6]), 2),
                                        "bank": round(float(parts[7]), 2),
                                        "stall": round(float(parts[8]), 2),
                                        "t05": round(float(parts[9]), 2),
                                        "final_err": round(float(parts[10]), 2),
                                        "unreached": int(float(parts[11])),
                                    }
                                    parsed[cid] = (tot, bd)
                        break
                except Exception:
                    pass
            time.sleep(0.005)

        costs = []
        any_new_best = False
        for ci, params in enumerate(cand_params):
            self.eval_count += 1
            idx = self.eval_count
            if parsed is not None and ci in parsed:
                cost, bd = parsed[ci]
            else:
                cost, bd = 9999.0, {"error": "batch_timeout"}

            if self.baseline_cost is None:
                self.baseline_cost = cost
            is_best = (cost < self.best_cost)
            if is_best:
                self.best_cost = cost
                self.best_params = dict(params)
                self.best_breakdown = dict(bd)
                any_new_best = True

            self.history.append((idx, cost, bd, params, is_best))
            self._append_history(idx, cost, bd, params, is_best)
            costs.append(cost)

            if self.on_eval_done:
                self.on_eval_done(idx, self.max_evals, cost, self.best_cost, self.baseline_cost, bd, self.best_breakdown, params, is_best)
            else:
                tag = " ★ NEW BEST" if is_best else ""
                self._log(
                    f"[{self.plane_id}] Eval {idx:2d}/{self.max_evals} | cost={cost:6.2f} (best={self.best_cost:6.2f}) | "
                    f"trk={bd.get('track',0):.1f} ov={bd.get('over',0):.1f} wob={bd.get('wobble',0):.1f} "
                    f"pmp={bd.get('pump',0):.1f} bnk={bd.get('bank',0):.1f} stl={bd.get('stall',0):.1f}{tag}"
                )

        if any_new_best:
            write_gains_ini(self.best_params, self.best_opt_path, tuned_evals=self.eval_count)
        return costs

    def _run_cma_es(self, x0):
        """Pure-NumPy Covariance Matrix Adaptation Evolution Strategy in [0, 1]^d."""
        n = len(x0)
        mean = np.array(x0, dtype=float)
        sigma = 0.16
        lam = max(6, 4 + int(3.0 * math.log(max(2, n))))
        mu = lam // 2

        weights = np.array([math.log(mu + 0.5) - math.log(i + 1) for i in range(mu)], dtype=float)
        weights /= np.sum(weights)
        mueff = 1.0 / np.sum(weights ** 2)

        cc = (4.0 + mueff / n) / (n + 4.0 + 2.0 * mueff / n)
        cs = (mueff + 2.0) / (n + mueff + 5.0)
        c1 = 2.0 / ((n + 1.3) ** 2 + mueff)
        cmu = min(1.0 - c1, 2.0 * (mueff - 2.0 + 1.0 / mueff) / ((n + 2.0) ** 2 + mueff))
        damps = 1.0 + 2.0 * max(0.0, math.sqrt((mueff - 1.0) / (n + 1.0)) - 1.0) + cs
        chiN = math.sqrt(n) * (1.0 - 1.0 / (4.0 * n) + 1.0 / (21.0 * n * n))

        pc = np.zeros(n)
        ps = np.zeros(n)
        C = np.eye(n)
        B = np.eye(n)
        D = np.ones(n)

        # Always evaluate starting point first as baseline!
        self.evaluate_u(mean)

        gen = 0
        while self.eval_count < self.max_evals and not self.stop_event.is_set():
            gen += 1
            cand_x = []
            cand_z = []
            cand_f = []
            k_gen = min(lam, self.max_evals - self.eval_count)
            for _ in range(k_gen):
                z = np.random.randn(n)
                y = B @ (D * z)
                x = np.clip(mean + sigma * y, 0.0, 1.0)
                cand_x.append(x)
                cand_z.append(z)

            if self.fast_sim and len(cand_x) > 1:
                cand_f = self.evaluate_batch_u(cand_x)
            else:
                for x in cand_x:
                    if self.eval_count >= self.max_evals or self.stop_event.is_set():
                        break
                    cand_f.append(self.evaluate_u(x))

            if len(cand_f) < mu:
                break

            order = np.argsort(cand_f)
            sel_x = np.array([cand_x[i] for i in order[:mu]])
            old_mean = mean.copy()
            mean = np.sum(weights[:, None] * sel_x, axis=0)
            y_w = (mean - old_mean) / max(1e-9, sigma)

            # Inverse square root of C
            invsqrtC = B @ np.diag(1.0 / np.maximum(D, 1e-8)) @ B.T
            ps = (1.0 - cs) * ps + math.sqrt(cs * (2.0 - cs) * mueff) * (invsqrtC @ y_w)
            ps_norm = float(np.linalg.norm(ps))
            hsig = 1.0 if ps_norm / math.sqrt(max(1e-9, 1.0 - (1.0 - cs) ** (2 * gen))) < (1.4 + 2.0 / (n + 1.0)) * chiN else 0.0
            pc = (1.0 - cc) * pc + hsig * math.sqrt(cc * (2.0 - cc) * mueff) * y_w

            # Rank-1 and Rank-mu covariance update
            artmp = (sel_x - old_mean) / max(1e-9, sigma)
            C = (
                (1.0 - c1 - cmu) * C
                + c1 * (np.outer(pc, pc) + (1.0 - hsig) * cc * (2.0 - cc) * C)
                + cmu * (artmp.T @ np.diag(weights) @ artmp)
            )
            C = 0.5 * (C + C.T)
            eigvals, B = np.linalg.eigh(C)
            D = np.sqrt(np.maximum(eigvals, 1e-10))

            # Step-size adaptation (CSA)
            sigma *= math.exp((cs / damps) * (ps_norm / chiN - 1.0))
            sigma = float(np.clip(sigma, 0.02, 0.35))

    def _run_turbo(self, x0):
        """
        Pure-NumPy TuRBO-1 (Trust-Region Bayesian Optimization with Matérn-5/2 GP + Batched Thompson Sampling).
        Much more sample-efficient than CMA-ES on 20-60 eval budgets in 22D, and natively supports batched WTFastSim!
        """
        n = len(x0)
        x0 = np.clip(np.array(x0, dtype=float), 0.0, 1.0)
        q_batch = 6 if self.fast_sim else 1
        L = 0.30
        L_min, L_max = 0.03, 0.80
        succ_tol, fail_tol = 2, 3
        succ_count, fail_count = 0, 0
        prob_perturb = min(1.0, 14.0 / max(1, n))

        X_obs = []
        Y_obs = []

        # 1. Always evaluate baseline x0 first
        f0 = self.evaluate_u(x0)
        X_obs.append(x0.copy())
        Y_obs.append(float(f0))

        # 2. Initial local Latin-Hypercube-like design around x0 inside initial trust region
        n_init = min(max(4, q_batch), self.max_evals - self.eval_count)
        if n_init > 0 and not self.stop_event.is_set():
            lb = np.clip(x0 - 0.5 * L, 0.0, 1.0)
            ub = np.clip(x0 + 0.5 * L, 0.0, 1.0)
            # Stratified random draws per dimension
            init_cands = []
            perms = [np.random.permutation(n_init) for _ in range(n)]
            for i in range(n_init):
                u = np.array([(perms[d][i] + np.random.rand()) / float(n_init) for d in range(n)], dtype=float)
                init_cands.append(np.clip(lb + u * (ub - lb), 0.0, 1.0))
            if self.fast_sim and len(init_cands) > 1:
                init_f = self.evaluate_batch_u(init_cands)
            else:
                init_f = [self.evaluate_u(c) for c in init_cands]
            for c, fv in zip(init_cands, init_f):
                X_obs.append(c.copy())
                Y_obs.append(float(fv))

        def _matern52(A, B, lengthscale):
            diff = (A[:, None, :] - B[None, :, :]) / max(1e-6, lengthscale)
            r = np.sqrt(np.maximum(np.sum(diff * diff, axis=2), 1e-18))
            s5 = math.sqrt(5.0) * r
            return (1.0 + s5 + (5.0 / 3.0) * r * r) * np.exp(-s5)

        # 3. Main TuRBO loop: fit GP surrogate -> batched Thompson Sampling inside trust region
        while self.eval_count < self.max_evals and not self.stop_event.is_set():
            X_arr = np.array(X_obs, dtype=float)
            Y_arr = np.array(Y_obs, dtype=float)
            best_idx = int(np.argmin(Y_arr))
            x_center = X_arr[best_idx].copy()
            prev_best = float(Y_arr[best_idx])

            # Winsorize crash penalties (9999.0) so they inform the GP as "bad" without distorting scale
            good_mask = Y_arr < 5000.0
            if np.any(good_mask):
                g_vals = Y_arr[good_mask]
                g_med = float(np.median(g_vals))
                g_std = max(float(np.std(g_vals)), 1.0)
                cap_val = float(np.max(g_vals)) + 2.5 * g_std
                Y_clean = np.minimum(Y_arr, cap_val)
            else:
                Y_clean = Y_arr.copy()
            y_mean = float(np.mean(Y_clean))
            y_std = max(float(np.std(Y_clean)), 1e-6)
            y_norm = (Y_clean - y_mean) / y_std

            # Candidate pool inside trust region around x_center (sparse perturbation mask)
            lb = np.clip(x_center - 0.5 * L, 0.0, 1.0)
            ub = np.clip(x_center + 0.5 * L, 0.0, 1.0)
            n_pool = 360
            U_rand = np.random.rand(n_pool, n)
            X_pool = lb[None, :] + U_rand * (ub - lb)[None, :]
            mask = np.random.rand(n_pool, n) < prob_perturb
            # Guarantee at least 1 perturbed dim per candidate
            empty_rows = ~np.any(mask, axis=1)
            if np.any(empty_rows):
                mask[empty_rows, np.random.randint(0, n, size=int(np.sum(empty_rows)))] = True
            X_cand = np.where(mask, X_pool, x_center[None, :])

            # Fit Matérn-5/2 GP with adaptive lengthscale tied to trust-region width
            ls = max(0.15, 0.65 * L * math.sqrt(float(n)))
            K = _matern52(X_arr, X_arr, ls) + 1e-3 * np.eye(len(X_arr))
            try:
                L_chol = np.linalg.cholesky(K)
                alpha = np.linalg.solve(L_chol.T, np.linalg.solve(L_chol, y_norm))
                K_s = _matern52(X_cand, X_arr, ls)
                mu = K_s @ alpha
                V = np.linalg.solve(L_chol, K_s.T)
                var = np.maximum(1.0 - np.sum(V * V, axis=0), 1e-6)
                std = np.sqrt(var)

                # Pre-filter to top-60 promising candidates by LCB, then run exact correlated Thompson Sampling!
                lcb = mu - 1.5 * std
                top_m = min(60, n_pool)
                top_idx = np.argpartition(lcb, top_m - 1)[:top_m]
                X_top = X_cand[top_idx]
                mu_top = mu[top_idx]
                K_tt = _matern52(X_top, X_top, ls)
                V_top = V[:, top_idx]
                Cov_top = K_tt - (V_top.T @ V_top)
                Cov_top = 0.5 * (Cov_top + Cov_top.T) + 1e-5 * np.eye(top_m)
                L_post = np.linalg.cholesky(Cov_top)

                k_gen = min(q_batch, self.max_evals - self.eval_count)
                chosen = []
                used_local = set()
                for _ in range(k_gen):
                    sample = mu_top + L_post @ np.random.randn(top_m)
                    order = np.argsort(sample)
                    pick = int(order[0])
                    for oi in order:
                        if int(oi) not in used_local:
                            pick = int(oi)
                            break
                    used_local.add(pick)
                    chosen.append(X_top[pick].copy())
            except np.linalg.LinAlgError:
                # Safe fallback if covariance matrix is ill-conditioned
                k_gen = min(q_batch, self.max_evals - self.eval_count)
                chosen = [X_cand[i].copy() for i in range(k_gen)]

            if self.fast_sim and len(chosen) > 1:
                batch_f = self.evaluate_batch_u(chosen)
            else:
                batch_f = []
                for c in chosen:
                    if self.eval_count >= self.max_evals or self.stop_event.is_set():
                        break
                    batch_f.append(self.evaluate_u(c))

            if not batch_f:
                break

            for c, fv in zip(chosen, batch_f):
                X_obs.append(c.copy())
                Y_obs.append(float(fv))

            # Update trust region length L
            if min(batch_f) < (prev_best - 1e-3):
                succ_count += 1
                fail_count = 0
                if succ_count >= succ_tol:
                    L = min(L_max, L * 1.5)
                    succ_count = 0
            else:
                fail_count += 1
                succ_count = 0
                if fail_count >= fail_tol:
                    L = max(L_min, L * 0.5)
                    fail_count = 0

    def _run_one_plus_one_es(self, x0):
        """Fast (1+1)-ES with 1/5th success rule — shows quick improvements immediately."""
        n = len(x0)
        cur_x = np.array(x0, dtype=float)
        cur_f = self.evaluate_u(cur_x)
        sigma = 0.14
        while self.eval_count < self.max_evals and not self.stop_event.is_set():
            # Perturb either 1-3 coordinates (fast local) or all coordinates
            mask = np.ones(n)
            if n > 4 and np.random.rand() < 0.5:
                mask = np.zeros(n)
                idx = np.random.choice(n, size=min(3, n), replace=False)
                mask[idx] = 1.0
            cand = np.clip(cur_x + sigma * mask * np.random.randn(n), 0.0, 1.0)
            fval = self.evaluate_u(cand)
            if fval < cur_f:
                cur_x = cand
                cur_f = fval
                sigma = min(0.30, sigma * 1.18)
            else:
                sigma = max(0.025, sigma * 0.92)

    def _run_nelder_mead(self, x0):
        n = len(x0)
        simplex = np.zeros((n + 1, n), dtype=float)
        simplex[0] = x0
        for i in range(n):
            v = np.array(x0, dtype=float)
            step = 0.14 if v[i] < 0.80 else -0.14
            v[i] = np.clip(v[i] + step, 0.0, 1.0)
            simplex[i + 1] = v
        minimize(
            self.evaluate_u,
            x0,
            method="Nelder-Mead",
            options={"initial_simplex": simplex, "maxfev": self.max_evals, "xatol": 0.01, "fatol": 0.05},
        )

    def _run_powell(self, x0):
        bounds = [(0.0, 1.0)] * len(x0)
        minimize(
            self.evaluate_u,
            x0,
            method="Powell",
            bounds=bounds,
            options={"maxfev": self.max_evals, "xtol": 0.02, "ftol": 0.05},
        )

    def run(self):
        # Optional one-time countdown so user can focus IL-2 and hit 8x/16x time compression
        if self.initial_delay_sec > 0.0:
            t_end = time.time() + self.initial_delay_sec
            while time.time() < t_end:
                if self.stop_event.is_set():
                    return self.best_params, self.best_cost, self.best_breakdown
                time.sleep(0.1)

        x0 = self._params_to_vec(self.base_params)
        try:
            if self.method == "CMA-ES":
                self._run_cma_es(x0)
            elif self.method == "TuRBO":
                self._run_turbo(x0)
            elif self.method == "Nelder-Mead":
                self._run_nelder_mead(x0)
            elif self.method == "Powell":
                self._run_powell(x0)
            else:
                self._run_one_plus_one_es(x0)
        except OptimizationStopped:
            pass
        finally:
            # Always restore best-found gains to the active aircraft's .ini file with completed eval count!
            write_gains_ini(self.best_params, self.gains_path, tuned_evals=self.eval_count)
        return self.best_params, self.best_cost, self.best_breakdown


def main():
    ap = argparse.ArgumentParser(description="IL-2 Mouse Aim Automated Black-Box Optimizer")
    ap.add_argument("--plane", default=None, help="Aircraft ID (defaults to WTMouseAim/current_plane.txt)")
    ap.add_argument("--scope", default="Full (22p)", choices=list(SCOPES.keys()))
    ap.add_argument("--method", default="CMA-ES", choices=METHODS)
    ap.add_argument("--evals", type=int, default=60)
    ap.add_argument("--delay", type=float, default=3.0)
    ap.add_argument("--test-cost", action="store_true", help="Score current WTMouseAim_trace.csv without running IL-2")
    args = ap.parse_args()

    if args.test_cost:
        cost, bd = evaluate_trace_cost(TRACE_PATH, SCORE_PATH, expected_run_id=None, scope_name=args.scope)
        print(f"[{args.scope}] Cost = {cost:.3f} | Breakdown: {bd}")
        return

    ensure_default_plane_ini()
    pid = sanitize_plane_id(args.plane or get_current_plane_id())
    gpath = plane_ini_path(pid)
    base = read_gains_ini(gpath)
    print(f"Starting {args.method} on [{pid}] '{args.scope}' for {args.evals} evals (focus IL-2 & enable time compression!)...")
    opt = BlackBoxOptimizer(
        base, plane_id=pid, scope_name=args.scope, method=args.method,
        max_evals=args.evals, initial_delay_sec=args.delay
    )
    best_p, best_c, best_bd = opt.run()
    print(f"\nDONE [{pid}]! Best cost = {best_c:.3f} (baseline = {opt.baseline_cost:.3f}) | {best_bd}")
    print(f"Restored best gains to {opt.gains_path} and saved backup to {opt.best_opt_path}")


if __name__ == "__main__":
    main()
