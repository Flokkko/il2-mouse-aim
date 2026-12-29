import argparse
import csv
import glob
import math
import os
import re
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
GAINS_PATH = os.path.join(PLANES_DIR, "_default.ini")
BEST_OPT_PATH = os.path.join(BEST_OPT_DIR, "_default.ini")
TRIG_PATH = os.path.join(RUNTIME_DIR, "run_test.txt")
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


def bulk_write_plane_gains(params, target_plane_ids, best_params=None):
    """Atomically writes `params` to WTMouseAim/planes/<pid>.ini for every pid in target_plane_ids."""
    clean = clamp_full_params(params)
    clean_best = clamp_full_params(best_params) if best_params else None
    written = []
    for raw_id in target_plane_ids:
        pid = sanitize_plane_id(raw_id)
        if not pid:
            continue
        write_gains_ini(clean, plane_ini_path(pid))
        if clean_best is not None:
            write_gains_ini(clean_best, plane_best_path(pid))
        written.append(pid)
    return written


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


def write_gains_ini(params, path=None):
    if path is None:
        path = plane_ini_path()
    clean = clamp_full_params(params)
    lines = ["method=11"]
    for k, _, _, _, is_int in ALL_PARAMS:
        if is_int:
            lines.append(f"{k}={int(round(clean[k]))}")
        else:
            lines.append(f"{k}={clean[k]:.4f}")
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
    unreached = 0
    for ln in lines[1:-1]:
        parts = ln.split(",")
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
    return {"run_id": run_id, "avg": avg, "stages": stages, "unreached": unreached}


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

    if total_rows < 200 or min_alt < 400.0 or min_ias < 140.0:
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

        # Write candidate gains to active plane's .ini file, then trigger IL-2 WTAutoTest atomically
        write_gains_ini(params, self.gains_path)
        run_id = f"opt_{int(time.time() * 1000)}_{idx}"
        atomic_write_text(TRIG_PATH, run_id + "\n")

        # Wait for WTAutoTest.finish() to emit RUN_ID,<run_id> in WTMouseAim_score.txt
        t0 = time.time()
        cost = 9999.0
        bd = {"error": "timeout"}
        while time.time() - t0 < self.timeout_sec:
            if self.stop_event.is_set():
                raise OptimizationStopped()
            sc = parse_score_file(SCORE_PATH, expected_run_id=run_id)
            if sc is not None:
                # Tiny settle so trace CSV handle is completely released on Windows
                time.sleep(0.08)
                cost, bd = evaluate_trace_cost(TRACE_PATH, SCORE_PATH, expected_run_id=run_id, scope_name=self.scope_name)
                break
            time.sleep(0.15)

        if self.baseline_cost is None:
            self.baseline_cost = cost

        is_best = cost < self.best_cost
        if is_best:
            self.best_cost = cost
            self.best_params = dict(params)
            self.best_breakdown = dict(bd)
            write_gains_ini(self.best_params, self.best_opt_path)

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
            for _ in range(lam):
                if self.eval_count >= self.max_evals or self.stop_event.is_set():
                    break
                z = np.random.randn(n)
                y = B @ (D * z)
                x = np.clip(mean + sigma * y, 0.0, 1.0)
                fval = self.evaluate_u(x)
                cand_x.append(x)
                cand_z.append(z)
                cand_f.append(fval)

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
            elif self.method == "Nelder-Mead":
                self._run_nelder_mead(x0)
            elif self.method == "Powell":
                self._run_powell(x0)
            else:
                self._run_one_plus_one_es(x0)
        except OptimizationStopped:
            pass
        finally:
            # Always restore best-found gains to the active aircraft's .ini file!
            write_gains_ini(self.best_params, self.gains_path)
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
