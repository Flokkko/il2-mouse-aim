import ctypes
import json
import os
import shutil
import subprocess
import threading
import time
import tkinter as tk
from collections import deque
try:
    import winsound
except ImportError:
    winsound = None

import optimize_gains as optmod

GAME_DIR = optmod.GAME_DIR
MOD_DIR = optmod.MOD_DIR
PLANES_DIR = optmod.PLANES_DIR
PRESETS_DIR = optmod.PRESETS_DIR
RUNTIME_DIR = optmod.RUNTIME_DIR
TRIG_PATH = optmod.TRIG_PATH
PROFILES_PATH = os.path.join(PRESETS_DIR, "profiles.json")
TRACE_PATH = optmod.TRACE_PATH
DEBUG_PATH = optmod.DEBUG_PATH
BUILD_JAR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build", "wtmouseaim.jar")
LIVE_JAR = os.path.join(MOD_DIR, "wtmouseaim.jar")

BG = "#12151a"
PANEL_BG = "#181c24"
SIDE_BG = "#151921"
CARD_BG = "#1d222c"
SECT_BG = "#16202c"
GRID_COL = "#262c38"
ZERO_COL = "#3c4556"
TEXT_COL = "#d7dde8"
MUTED_COL = "#8b95a5"
ACCENT = "#4fc3f7"
WARN_COL = "#ffb74d"

MAX_PTS = 2200

# Ordered in recommended tuning sequence:
# (section, key, label, default_val, min_val, max_val, step, is_int, help_text)
PARAM_SPECS = [
    # --- STEP 1: Predictive Lookahead ---
    ("STEP 1 · LOOKAHEAD TIMING", "predSteps", "1. Rollout Steps", 8, 4, 20, 1, True,
     "Number of 3D future-orientation prediction steps.\n"
     "• Higher = brakes earlier (smoother, less overshoot, slower snap).\n"
     "• Lower = brakes later (snappier, more overshoot).\n"
     "Tune first alongside Rollout dt to set overall braking horizon (Steps × dt ≈ 0.14–0.24 s)."),

    ("STEP 1 · LOOKAHEAD TIMING", "predStepDt", "2. Rollout dt (s)", 0.018, 0.008, 0.045, 0.001, False,
     "Time per prediction step (seconds).\n"
     "• Higher = longer lookahead (softer, earlier braking).\n"
     "• Lower = tighter, more aggressive snap onto the aiming circle.\n"
     "Keep Steps × dt around 0.14–0.20 s for crisp fighters, 0.22–0.28 s for heavy planes."),

    ("STEP 1 · LOOKAHEAD TIMING", "predAccWeight", "3. Ang. Accel Weight", 0.08, 0.00, 0.40, 0.01, False,
     "How much angular acceleration is projected into the future rollout.\n"
     "• Higher = anticipates fast pitch/roll acceleration (earlier braking).\n"
     "• Too high = amplifies noise/jitter and causes 2 Hz ringing.\n"
     "Start low (0.04–0.12); raise slightly only if plane overshoots rapid snaps."),

    # --- STEP 2: Primary Axis Gains ---
    ("STEP 2 · AXIS GAINS (SNAP SPEED)", "predElevCoeff", "4. Elevator Gain", 24.0, 4.0, 36.0, 0.5, False,
     "Proportional pitch command strength from predicted vertical error.\n"
     "• Higher = faster nose-up/down snap and stronger dogfight pull.\n"
     "• Too high = pitch bounce/oscillation or stalling twitchy planes (e.g. Spitfire).\n"
     "Raise until pitch snaps crisply, then tame overshoot in Step 3."),

    ("STEP 2 · AXIS GAINS (SNAP SPEED)", "predAilCoeff", "5. Aileron Gain", 17.6, 3.0, 30.0, 0.5, False,
     "Proportional roll command strength when banking into turns.\n"
     "• Higher = faster 100% aileron roll-in on horizontal/diagonal turns.\n"
     "• Too high = over-rolling past 90° and roll oscillation (common on Spitfire).\n"
     "Tune together with Roll Damping (Step 3)."),

    ("STEP 2 · AXIS GAINS (SNAP SPEED)", "predRudCoeff", "6. Rudder Gain", 8.5, 2.0, 20.0, 0.5, False,
     "Decoupled proportional yaw gain for wings-level fine gunnery aim.\n"
     "• Higher = snappier horizontal fine aim (<10°).\n"
     "• Too high = yaw overshoot / sway (keep 7–11 for fighters).\n"
     "Decoupled from Lookahead Steps/dt so changing Step 1 will NOT cause yaw wobble."),

    ("STEP 2 · AXIS GAINS (SNAP SPEED)", "maxAutoElev", "7. Max Auto Elevator", 0.96, 0.35, 1.00, 0.02, False,
     "Hard ceiling on automatic elevator pull (0.0 to 1.0).\n"
     "• Higher = maximum possible instantaneous turn rate in dogfights.\n"
     "• Lower = gentler turns, prevents violent AoA spikes on sensitive planes."),

    # --- STEP 3: Viscous Damping ---
    ("STEP 3 · DAMPING (KILL WOBBLE)", "rollDamp", "8. Roll Damping", 1.15, 0.10, 3.00, 0.05, False,
     "Opposes roll rate directly to stop over-rolling.\n"
     "• Higher = crisp deadbeat roll stop (fixes Spitfire over-rolling!).\n"
     "• Lower = faster roll acceleration but more roll overshoot."),

    ("STEP 3 · DAMPING (KILL WOBBLE)", "pitchDampFine", "9. Pitch Damp (Fine)", 2.64, 0.30, 5.00, 0.05, False,
     "Viscous pitch-rate damping active near the aim circle (<8° error).\n"
     "• Higher = kills 1–2 Hz pitch bobbing and locks nose rock-steady for gunnery.\n"
     "• Too high = sluggish final 1° settling."),

    ("STEP 3 · DAMPING (KILL WOBBLE)", "pitchDampTurn", "10. Pitch Damp (Turn)", 0.35, 0.00, 2.50, 0.05, False,
     "Viscous pitch-rate damping during hard dogfight turns (>22° error).\n"
     "• Lower = stronger, faster pitch pull in turns.\n"
     "• Higher = smoother turn entry and less high-speed bounce."),

    ("STEP 3 · DAMPING (KILL WOBBLE)", "yawDampFine", "11. Yaw Damp (Fine)", 2.10, 0.30, 5.00, 0.05, False,
     "Zero-lag viscous yaw-rate damping during wings-level fine gunnery aim.\n"
     "• Higher = kills left-right nose sway after 6° snaps (keep 1.8–2.6).\n"
     "• Too high (>3.2) = can excite rudder actuator lag ringing."),

    ("STEP 3 · DAMPING (KILL WOBBLE)", "yawDampBank", "12. Yaw Damp (Banked)", 1.60, 0.30, 5.00, 0.05, False,
     "Zero-lag viscous yaw-rate damping while banked in a turn.\n"
     "• Higher = suppresses Dutch-roll yaw oscillation during hard turns (keep 1.3–2.2).\n"
     "• Lower = freer nose yaw response while banked."),

    ("STEP 3 · DAMPING (KILL WOBBLE)", "rudLeadGain", "12b. Rudder Lag Lead", 0.75, 0.00, 0.90, 0.05, False,
     "Cancels IL-2's ~80 ms rudder surface slew lag using actual ct.getRudder().\n"
     "• 0.65–0.85 = eliminates 2 Hz rudder pumping & overshoot across all planes.\n"
     "• 0.00 = disables actuator lead (reverts to raw lagged rudder)."),

    # --- STEP 4: Weathercock Feedforward ---
    ("STEP 4 · WEATHERCOCK LOCK", "aoaFFGain", "13. AoA Weathercock FF", 2.27, 0.00, 5.00, 0.05, False,
     "Feedforward elevator (+k × AoA) canceling static pitch stability.\n"
     "• Holds nose glued at 0.0° while the flight path catches up after a pitch snap.\n"
     "• Too low = nose drifts back off target right after reaching it.\n"
     "• Too high = pitch overshoot or runaway pull near high AoA."),

    ("STEP 4 · WEATHERCOCK LOCK", "aosFFGain", "14. AoS Weathercock FF", 3.00, 0.00, 7.00, 0.05, False,
     "Feedforward rudder (+k × AoS) canceling weathercock yaw stability in fine aim.\n"
     "• Holds nose locked dead-on during 5–10° horizontal snaps while sideslip decays.\n"
     "• Too high = rudder over-corrects and oscillates."),

    # --- STEP 5: Banked Turns & Leveling ---
    ("STEP 5 · BANKED TURNS & LEVELING", "bankTopRudGain", "15. Bank Top-Rud Gain", 7.5, 0.00, 16.0, 0.25, False,
     "Proportional top-rudder authority when wings are banked.\n"
     "• Higher = pulls the '+' nose cross cleanly back up into the aiming circle in banked turns.\n"
     "• Too high = nose hunts up/down sideways during steep banks."),

    ("STEP 5 · BANKED TURNS & LEVELING", "bankGravRudGain", "16. Bank Gravity FF", 0.28, 0.00, 0.70, 0.02, False,
     "Direct gravity-cancellation top-rudder proportional to bank angle.\n"
     "• Pre-applies top rudder in 90° turns so gravity never drops the nose below the circle.\n"
     "• Too high = nose climbs above the circle in steep turns."),

    ("STEP 5 · BANKED TURNS & LEVELING", "predLevelGain", "17. Wings-Level Gain", 3.90, 0.50, 10.0, 0.1, False,
     "How briskly wings roll back level once the nose is on target.\n"
     "• Higher = faster roll-out to horizon-level.\n"
     "• Lower = gentler roll-out that won't disturb fine gunnery aim."),

    ("STEP 5 · BANKED TURNS & LEVELING", "predLevelDeg", "18. Level Blend (deg)", 5.50, 1.50, 14.0, 0.25, False,
     "Error angle (degrees) below which the plane blends from banking to wings-level.\n"
     "• Higher = starts leveling wings earlier as you approach target.\n"
     "• Lower = stays banked longer for sharper turn-in, then levels late."),

    # --- STEP 6: Stall & High-Speed Envelope ---
    ("STEP 6 · STALL & SPEED ENVELOPE", "aoaLimitStart", "19. AoA Governor Frac", 0.84, 0.50, 0.98, 0.01, False,
     "Target AoA ceiling as a fraction of aircraft AOA_Crit (integrating governor).\n"
     "• Lower (e.g. 0.74–0.78) = safer stall margin on twitchy planes like Spitfire.\n"
     "• Higher (e.g. 0.84–0.90) = harder sustained turn rate on forgiving planes (Bf-109)."),

    ("STEP 6 · STALL & SPEED ENVELOPE", "qHighExp", "20. High-Speed q Exp", 1.15, 0.20, 2.00, 0.05, False,
     "How steeply gains scale down above 380 km/h ((380 / IAS)^qHighExp).\n"
     "• Higher = calmer, less bouncy pitch/roll in fast dives (500–700 km/h).\n"
     "• Lower = stiffer high-speed controls (more aggressive dive pullouts)."),

    ("STEP 6 · STALL & SPEED ENVELOPE", "refSensPitch", "21. Ref SensPitch (0=off)", 0.0, 0.0, 1.00, 0.02, False,
     "Per-aircraft pitch scaling reference (0 = disabled).\n"
     "• When > 0, scales down elevator authority on planes whose fm.SensPitch > refSensPitch.\n"
     "• Example: set ~0.55–0.60 if a specific plane has overly twitchy elevator response."),
]

DEFAULT_PROFILE = {spec[1]: spec[3] for spec in PARAM_SPECS}

# Per-step quick presets (only modifies parameters belonging to that step!)
STEP_PRESETS = {
    "STEP 1 · LOOKAHEAD TIMING": [
        ("Snappy",  {"predSteps": 7,  "predStepDt": 0.016, "predAccWeight": 0.06}),
        ("Default", {"predSteps": 8,  "predStepDt": 0.018, "predAccWeight": 0.08}),
        ("Smooth",  {"predSteps": 11, "predStepDt": 0.024, "predAccWeight": 0.10}),
        ("Heavy",   {"predSteps": 12, "predStepDt": 0.028, "predAccWeight": 0.08}),
    ],
    "STEP 2 · AXIS GAINS (SNAP SPEED)": [
        ("Spitfire", {"predElevCoeff": 17.0, "predAilCoeff": 12.0, "predRudCoeff": 7.5, "maxAutoElev": 0.88}),
        ("Default",  {"predElevCoeff": 24.0, "predAilCoeff": 17.6, "predRudCoeff": 8.5, "maxAutoElev": 0.96}),
        ("Hot",      {"predElevCoeff": 28.0, "predAilCoeff": 22.0, "predRudCoeff": 10.5, "maxAutoElev": 0.98}),
        ("Heavy",    {"predElevCoeff": 14.0, "predAilCoeff": 10.0, "predRudCoeff": 6.5, "maxAutoElev": 0.85}),
    ],
    "STEP 3 · DAMPING (KILL WOBBLE)": [
        ("Light",       {"rollDamp": 0.70, "pitchDampFine": 1.90, "pitchDampTurn": 0.25, "yawDampFine": 1.60, "yawDampBank": 1.20, "rudLeadGain": 0.65}),
        ("Default",     {"rollDamp": 1.15, "pitchDampFine": 2.64, "pitchDampTurn": 0.35, "yawDampFine": 2.10, "yawDampBank": 1.60, "rudLeadGain": 0.75}),
        ("Anti-Wobble", {"rollDamp": 1.55, "pitchDampFine": 3.30, "pitchDampTurn": 0.60, "yawDampFine": 2.50, "yawDampBank": 2.00, "rudLeadGain": 0.80}),
    ],
    "STEP 4 · WEATHERCOCK LOCK": [
        ("Off",     {"aoaFFGain": 0.00, "aosFFGain": 0.00}),
        ("Soft",    {"aoaFFGain": 1.30, "aosFFGain": 2.00}),
        ("Default", {"aoaFFGain": 2.27, "aosFFGain": 3.00}),
        ("Strong",  {"aoaFFGain": 3.00, "aosFFGain": 4.00}),
    ],
    "STEP 5 · BANKED TURNS & LEVELING": [
        ("Calm",     {"bankTopRudGain": 5.5, "bankGravRudGain": 0.20, "predLevelGain": 2.6, "predLevelDeg": 6.5}),
        ("Default",  {"bankTopRudGain": 7.5, "bankGravRudGain": 0.28, "predLevelGain": 3.9, "predLevelDeg": 5.5}),
        ("Locked +", {"bankTopRudGain": 10.0, "bankGravRudGain": 0.36, "predLevelGain": 4.5, "predLevelDeg": 4.5}),
    ],
    "STEP 6 · STALL & SPEED ENVELOPE": [
        ("Safe/Spit", {"aoaLimitStart": 0.75, "qHighExp": 1.30, "refSensPitch": 0.56}),
        ("Default",   {"aoaLimitStart": 0.84, "qHighExp": 1.15, "refSensPitch": 0.00}),
        ("Max Pull",  {"aoaLimitStart": 0.90, "qHighExp": 1.00, "refSensPitch": 0.00}),
    ],
}

SLOT_NAMES = [
    "Default (Current)",
    "Slot 1 (Bf-109)",
    "Slot 2 (Spitfire)",
    "Slot 3 (Heavy/Bomber)",
    "Slot 4",
    "Slot 5",
]

TUNING_GUIDE_TEXT = (
    "RECOMMENDED 6-STEP TUNING ORDER\n"
    "──────────────────────────────────────────────\n"
    "Step 1 · Lookahead Timing (1–3)\n"
    "  Set Rollout Steps × dt (~0.14–0.22 s). Shorter = snappier;\n"
    "  longer = smoother braking. Keep Accel Weight low (0.05–0.12).\n\n"
    "Step 2 · Axis Gains (4–7)\n"
    "  Raise Elevator, Aileron, Rudder until snaps feel fast enough\n"
    "  (ignore small overshoot for now — you'll damp it next).\n\n"
    "Step 3 · Damping (8–12)\n"
    "  Increase Roll Damp until wings stop over-rolling; raise Pitch\n"
    "  & Yaw Fine Damp until the Error/Rate graphs flatten smoothly.\n\n"
    "Step 4 · Weathercock Lock (13–14)\n"
    "  Tune AoA & AoS FF so the nose stays glued at 0.0° right after\n"
    "  a pitch or 6° yaw snap instead of drifting back.\n\n"
    "Step 5 · Banked Turns & Leveling (15–18)\n"
    "  Raise Bank Top-Rud & Gravity FF if '+' drops below the circle\n"
    "  in steep turns; tune Wings-Level Gain for calm roll-outs.\n\n"
    "Step 6 · Stall & Speed Envelope (19–21)\n"
    "  Lower AoA Governor Frac (e.g. 0.76) if a plane stalls in turns;\n"
    "  raise High-Speed q Exp if dives feel bouncy above 450 km/h."
)


class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.win = None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)
        widget.bind("<Button-1>", self.toggle)

    def toggle(self, event=None):
        if self.win is not None:
            self.hide()
        else:
            self.show(event)

    def show(self, event=None):
        if self.win is not None:
            return
        x = self.widget.winfo_rootx() - 335
        y = self.widget.winfo_rooty() + 20
        if x < 10:
            x = self.widget.winfo_rootx() + 20
        sw = self.widget.winfo_screenheight()
        if y > sw - 180:
            y = max(20, self.widget.winfo_rooty() - 140)
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        self.win.wm_geometry(f"+{x}+{y}")
        self.win.attributes("-topmost", True)
        frm = tk.Frame(self.win, bg="#0e1116", highlightbackground=ACCENT, highlightthickness=1, padx=10, pady=8)
        frm.pack()
        tk.Label(
            frm, text=self.text, bg="#0e1116", fg="#e6ecf5",
            font=("Segoe UI", 8), justify=tk.LEFT, wraplength=320
        ).pack()

    def hide(self, event=None):
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None


class FastLiveGraph:
    def __init__(self, root):
        self.root = root
        self.root.title("IL-2 Mouse Aim — 60 FPS Telemetry & Tuning Workbench")
        self.root.configure(bg=BG)
        self.root.geometry("1640x920")

        optmod.ensure_default_plane_ini()
        self.profiles = self.load_profiles()
        self.active_plane_id = optmod.get_current_plane_id()
        self.last_polled_game_plane = self.active_plane_id
        self.last_plane_poll_ts = 0.0
        self.known_plane_ids = []
        self.plane_var = tk.StringVar(value=self.active_plane_id)
        self.follow_game_plane = tk.BooleanVar(value=True)
        self.plane_menu = None

        self.active_slot = tk.StringVar(value=SLOT_NAMES[0])
        self.auto_apply = tk.BooleanVar(value=False)
        self.slider_vars = {}
        self.val_labels = {}
        self.best_labels = {}
        self.mark_canvases = {}
        self.best_params_live = {}
        self.tooltips = []
        self.pending_auto_apply = 0.0
        self.suppress_slider_cb = False

        # Top toolbar
        top = tk.Frame(root, bg=BG, padx=10, pady=6)
        top.pack(fill=tk.X)

        self.status_var = tk.StringVar(value="Waiting for IL-2 telemetry...")
        tk.Label(
            top, textvariable=self.status_var, bg=BG, fg=TEXT_COL,
            font=("Consolas", 10, "bold"), anchor="w"
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.mk_btn(top, "Run 16-Stage Test (3s)", self.on_trigger, "#263849", "#365068").pack(side=tk.RIGHT, padx=(6, 0))
        self.mk_btn(top, "Hot-Reload JAR", self.on_hotreload_jar, "#3b2c4a", "#523d66").pack(side=tk.RIGHT, padx=(6, 0))
        self.mk_btn(top, "Apply Gains", self.on_apply_gains, "#1f4a36", "#2b664b").pack(side=tk.RIGHT, padx=(6, 0))

        # Quick time-compression buttons (supports unlocked up to 1024x!)
        spd_frm = tk.Frame(top, bg=BG)
        spd_frm.pack(side=tk.RIGHT, padx=(0, 8))
        tk.Label(spd_frm, text="Sim:", bg=BG, fg=MUTED_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 3))
        for sp in (1, 16, 64, 256, 1024, 4096):
            bg_c = "#2c3545" if sp <= 64 else "#4a3320"
            ac_c = "#3d4a60" if sp <= 64 else "#6b492e"
            tk.Button(
                spd_frm, text=f"{sp}x", command=lambda v=sp: self.on_set_timespeed(v),
                bg=bg_c, fg="#ffffff", activebackground=ac_c, activeforeground="#ffffff",
                relief=tk.FLAT, padx=4, pady=3, font=("Consolas", 8, "bold"), cursor="hand2"
            ).pack(side=tk.LEFT, padx=1)

        # Automated Black-Box Optimizer toolbar (2 clean rows: controls+ETA, and persistent Current Best)
        obar_wrap = tk.Frame(root, bg="#171d27", padx=10, pady=5, highlightbackground="#263244", highlightthickness=1)
        obar_wrap.pack(fill=tk.X, padx=8, pady=(0, 6))

        obar = tk.Frame(obar_wrap, bg="#171d27")
        obar.pack(fill=tk.X)

        tk.Label(obar, text="AUTO-OPTIMIZE", bg="#171d27", fg=WARN_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 8))

        self.opt_scope = tk.StringVar(value="Full (22p)")
        s_menu = tk.OptionMenu(obar, self.opt_scope, *list(optmod.SCOPES.keys()))
        s_menu.config(bg="#232c3b", fg="#ffffff", activebackground="#334057", activeforeground="#ffffff",
                      highlightthickness=0, relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2)
        s_menu["menu"].config(bg="#232c3b", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        s_menu.pack(side=tk.LEFT, padx=(0, 6))

        self.opt_method = tk.StringVar(value="CMA-ES")
        m_menu = tk.OptionMenu(obar, self.opt_method, *optmod.METHODS)
        m_menu.config(bg="#232c3b", fg="#ffffff", activebackground="#334057", activeforeground="#ffffff",
                      highlightthickness=0, relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2)
        m_menu["menu"].config(bg="#232c3b", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        m_menu.pack(side=tk.LEFT, padx=(0, 6))

        tk.Label(obar, text="Evals:", bg="#171d27", fg=MUTED_COL, font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(2, 3))
        self.opt_evals = tk.StringVar(value="60")
        tk.Entry(
            obar, textvariable=self.opt_evals, width=5, bg="#0f131a", fg="#ffffff",
            insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold"), justify="center"
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.opt_fast_sim = tk.BooleanVar(value=True)
        tk.Checkbutton(
            obar, text="Fast-Sim", variable=self.opt_fast_sim,
            bg="#171d27", fg="#81c784", selectcolor="#0f131a",
            activebackground="#171d27", activeforeground="#a5d6a7",
            font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.opt_btn = self.mk_btn(obar, "Start Optimize", self.on_toggle_optimize, "#1e5631", "#2b7a46")
        self.opt_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.mk_btn(obar, "Load Best", self.on_load_best, "#254434", "#325e48").pack(side=tk.LEFT, padx=(0, 6))

        self.mk_btn(obar, "Batch Auto-Tune...", self.open_batch_autotune_dialog, "#593d18", "#7a5422").pack(side=tk.LEFT, padx=(0, 10))

        self.opt_info = tk.StringVar(
            value="Idle — Pick scope & method, click Start Optimize, then focus IL-2 & enable 8x/16x/32x time compression."
        )
        tk.Label(obar, textvariable=self.opt_info, bg="#171d27", fg="#cfe8ff", font=("Consolas", 8), anchor="w").pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )

        # Row 2: persistent Current Best cost breakdown + ETA/elapsed readout
        obar2 = tk.Frame(obar_wrap, bg="#171d27")
        obar2.pack(fill=tk.X, pady=(4, 0))

        self.opt_eta_var = tk.StringVar(value="ETA: --  |  Elapsed: --")
        tk.Label(obar2, textvariable=self.opt_eta_var, bg="#121822", fg=WARN_COL,
                 font=("Consolas", 8, "bold"), padx=6, pady=1, anchor="w").pack(side=tk.LEFT, padx=(0, 10))

        self.opt_best_var = tk.StringVar(
            value="★ BEST: (none yet — green ★ values & ▼ markers appear on every slider once a best is found)"
        )
        tk.Label(obar2, textvariable=self.opt_best_var, bg="#171d27", fg="#81c784",
                 font=("Consolas", 8, "bold"), anchor="w").pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.opt_thread = None
        self.opt_stop_event = None
        self.opt_running = False
        self.opt_start_ts = 0.0
        self.opt_eval_times = deque(maxlen=12)
        self.opt_last_eval_ts = 0.0
        self.opt_cur_eval = 0
        self.opt_total_evals = 0
        self.opt_best_eval_idx = 0
        self.last_telemetry_ts = time.time()
        self.last_alert_ts = 0.0
        self.stall_alert_sec = 45.0

        # Main split: Left = 60 FPS Canvas, Right = Sliders & Profiles
        main = tk.Frame(root, bg=BG)
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        self.canvas = tk.Canvas(main, bg=BG, highlightthickness=0)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Right sidebar
        side = tk.Frame(main, bg=SIDE_BG, width=376, highlightbackground="#2b3342", highlightthickness=1)
        side.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        side.pack_propagate(False)

        self.build_sidebar(side)

        # Incremental file tailing state
        self.active_path = None
        self.is_trace = False
        self.file_pos = 0
        self.header_idx = {}
        self.countdown_end = 0.0

        self.clear_buffers()
        self.last_stage = ""
        self.last_ias = 0.0
        self.last_alt = 0.0

        self.panels = [
            {
                "title": "1. Nose vs Aim Reticle Error (deg)",
                "ymin": -15.0, "ymax": 25.0,
                "series": [
                    ("tot", "#4fc3f7", 2.0, "Total Err"),
                    ("pe",  "#ffb74d", 1.2, "Pitch Err"),
                    ("ye",  "#81c784", 1.2, "Yaw Err"),
                ],
                "lock_band": True,
            },
            {
                "title": "2. Angular Rates (deg/s)",
                "ymin": -60.0, "ymax": 60.0,
                "series": [
                    ("pr", "#ffb74d", 1.5, "Pitch Rate"),
                    ("yr", "#81c784", 1.5, "Yaw Rate"),
                    ("rr", "#ce93d8", 1.1, "Roll Rate"),
                ],
            },
            {
                "title": "3. AoA / AoS (deg) & Bank (scaled ÷5)",
                "ymin": -15.0, "ymax": 26.0,
                "series": [
                    ("aoa",  "#ef5350", 1.8, "AoA"),
                    ("crit", "#ff8a80", 1.1, "AOA_Crit"),
                    ("aos",  "#26c6da", 1.3, "AoS"),
                    ("bank", "#90a4ae", 1.1, "Bank/5"),
                ],
            },
            {
                "title": "4. Controls [-1 .. +1]",
                "ymin": -1.05, "ymax": 1.05,
                "series": [
                    ("el", "#ffb74d", 1.6, "Elevator"),
                    ("ai", "#ce93d8", 1.3, "Aileron"),
                    ("ru", "#81c784", 1.3, "Rudder"),
                ],
            },
        ]

        self.canvas_ready = False
        self.last_w = 0
        self.last_h = 0
        self.line_ids = {}
        self.panel_rects = []

        self.load_initial_gains()

        self.canvas.bind("<Configure>", self.on_resize)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(16, self.tick)

    def mk_btn(self, parent, text, cmd, bg, active_bg):
        return tk.Button(
            parent, text=text, command=cmd,
            bg=bg, fg="#ffffff", activebackground=active_bg,
            activeforeground="#ffffff", relief=tk.FLAT, padx=10, pady=4,
            font=("Segoe UI", 9, "bold"), cursor="hand2"
        )

    def build_sidebar(self, side):
        # Per-aircraft file & profile header card
        pcard = tk.Frame(side, bg=CARD_BG, padx=8, pady=8)
        pcard.pack(fill=tk.X, padx=6, pady=6)

        ahdr = tk.Frame(pcard, bg=CARD_BG)
        ahdr.pack(fill=tk.X)
        tk.Label(ahdr, text="AIRCRAFT FILE (WTMouseAim/planes/)", bg=CARD_BG, fg=WARN_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        guide_lbl = tk.Label(
            ahdr, text=" ? Tuning Guide ", bg="#263849", fg="#ffffff",
            font=("Segoe UI", 8, "bold"), cursor="question_arrow", padx=4, pady=1
        )
        guide_lbl.pack(side=tk.RIGHT)
        self.tooltips.append(Tooltip(guide_lbl, TUNING_GUIDE_TEXT))

        arow = tk.Frame(pcard, bg=CARD_BG)
        arow.pack(fill=tk.X, pady=(4, 2))
        init_planes = optmod.list_plane_ids()
        self.known_plane_ids = list(init_planes)
        self.plane_menu = tk.OptionMenu(arow, self.plane_var, *init_planes, command=self.on_select_plane)
        self.plane_menu.config(
            bg="#1e3148", fg="#ffffff", activebackground="#2b4563", activeforeground="#ffffff",
            highlightthickness=0, relief=tk.FLAT, font=("Consolas", 9, "bold"), anchor="w"
        )
        self.plane_menu["menu"].config(bg="#1e3148", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        self.plane_menu.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        tk.Button(
            arow, text="↻", command=self.refresh_plane_list_manual,
            bg="#263849", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff",
            relief=tk.FLAT, padx=6, pady=2, font=("Segoe UI", 9, "bold"), cursor="hand2"
        ).pack(side=tk.RIGHT)

        fchk = tk.Checkbutton(
            pcard, text="Auto-switch to plane currently flown in IL-2", variable=self.follow_game_plane,
            bg=CARD_BG, fg=TEXT_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL,
            font=("Segoe UI", 8)
        )
        fchk.pack(anchor="w", pady=(0, 3))

        self.mk_btn(
            pcard, "Bulk Paste to Multiple Planes...", self.open_bulk_paste_dialog,
            "#2a435f", "#395b80"
        ).pack(fill=tk.X, pady=(0, 6))

        tk.Frame(pcard, bg="#2b3342", height=1).pack(fill=tk.X, pady=(0, 5))

        phdr = tk.Frame(pcard, bg=CARD_BG)
        phdr.pack(fill=tk.X)
        tk.Label(phdr, text="COPY / PASTE PRESET SLOTS", bg=CARD_BG, fg=ACCENT, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)

        opt = tk.OptionMenu(pcard, self.active_slot, *SLOT_NAMES, command=self.on_select_slot)
        opt.config(
            bg="#262d3a", fg="#ffffff", activebackground="#333c4d", activeforeground="#ffffff",
            highlightthickness=0, relief=tk.FLAT, font=("Segoe UI", 9, "bold"), anchor="w"
        )
        opt["menu"].config(bg="#262d3a", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        opt.pack(fill=tk.X, pady=(4, 6))

        brow = tk.Frame(pcard, bg=CARD_BG)
        brow.pack(fill=tk.X)
        self.mk_btn(brow, "Save to Slot", self.on_save_slot, "#28425e", "#375a80").pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.mk_btn(brow, "Reset Default", self.on_reset_default, "#4a2c2c", "#663d3d").pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(4, 0))

        chk = tk.Checkbutton(
            pcard, text="Auto-Apply sliders live to IL-2", variable=self.auto_apply,
            bg=CARD_BG, fg=TEXT_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL,
            font=("Segoe UI", 8)
        )
        chk.pack(anchor="w", pady=(6, 2))

        self.tune_status = tk.StringVar(value="Hover or click '?' on any gain for info")
        tk.Label(pcard, textvariable=self.tune_status, bg=CARD_BG, fg=MUTED_COL, font=("Consolas", 8), anchor="w").pack(fill=tk.X)

        # Scrollable slider list
        sc_wrap = tk.Frame(side, bg=SIDE_BG)
        sc_wrap.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 6))

        sc_canvas = tk.Canvas(sc_wrap, bg=SIDE_BG, highlightthickness=0)
        sb = tk.Scrollbar(sc_wrap, orient="vertical", command=sc_canvas.yview)
        inner = tk.Frame(sc_canvas, bg=SIDE_BG)

        inner.bind("<Configure>", lambda e: sc_canvas.configure(scrollregion=sc_canvas.bbox("all")))
        sc_canvas.create_window((0, 0), window=inner, anchor="nw", width=348)
        sc_canvas.configure(yscrollcommand=sb.set)

        sc_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        def _on_wheel(ev):
            sc_canvas.yview_scroll(int(-1 * (ev.delta / 120)), "units")
        sc_canvas.bind("<Enter>", lambda e: sc_canvas.bind_all("<MouseWheel>", _on_wheel))
        sc_canvas.bind("<Leave>", lambda e: sc_canvas.unbind_all("<MouseWheel>"))

        last_section = None
        for section, key, label, def_v, lo, hi, step, is_int, help_txt in PARAM_SPECS:
            if section != last_section:
                last_section = section
                sh = tk.Frame(inner, bg=SECT_BG, padx=7, pady=4)
                sh.pack(fill=tk.X, pady=(7, 2), padx=2)
                tk.Label(sh, text=section, bg=SECT_BG, fg=WARN_COL, font=("Segoe UI", 7, "bold")).pack(anchor="w")
                sp_list = STEP_PRESETS.get(section)
                if sp_list:
                    prow = tk.Frame(sh, bg=SECT_BG)
                    prow.pack(fill=tk.X, pady=(3, 0))
                    for pname, pdict in sp_list:
                        pb = tk.Button(
                            prow, text=pname,
                            command=lambda pd=pdict, sec=section, pn=pname: self.apply_step_preset(sec, pn, pd),
                            bg="#223042", fg="#d7dde8", activebackground="#334c69", activeforeground="#ffffff",
                            relief=tk.FLAT, padx=6, pady=1, font=("Segoe UI", 7, "bold"), cursor="hand2"
                        )
                        pb.pack(side=tk.LEFT, padx=(0, 4))

            row = tk.Frame(inner, bg=CARD_BG, padx=7, pady=4)
            row.pack(fill=tk.X, pady=2, padx=2)

            hdr = tk.Frame(row, bg=CARD_BG)
            hdr.pack(fill=tk.X)

            info_ico = tk.Label(
                hdr, text="?", bg="#273242", fg=ACCENT,
                font=("Consolas", 8, "bold"), width=2, cursor="question_arrow"
            )
            info_ico.pack(side=tk.LEFT, padx=(0, 6))
            self.tooltips.append(Tooltip(info_ico, f"{label}  (Default: {def_v})\nDouble-click slider to reset.\n\n{help_txt}"))

            tk.Label(hdr, text=label, bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
            v_lbl = tk.Label(hdr, text="", bg=CARD_BG, fg=ACCENT, font=("Consolas", 8, "bold"), cursor="hand2")
            v_lbl.pack(side=tk.RIGHT)
            self.val_labels[key] = v_lbl

            b_lbl = tk.Label(hdr, text="", bg=CARD_BG, fg="#81c784", font=("Consolas", 8, "bold"), cursor="hand2")
            b_lbl.pack(side=tk.RIGHT, padx=(0, 6))
            self.best_labels[key] = b_lbl

            var = tk.DoubleVar(value=float(def_v))
            self.slider_vars[key] = var

            s = tk.Scale(
                row, from_=lo, to=hi, resolution=step, orient=tk.HORIZONTAL,
                variable=var, showvalue=False, bg=CARD_BG, fg=TEXT_COL,
                troughcolor="#101318", activebackground=ACCENT,
                highlightthickness=0, sliderlength=14, width=10,
                command=lambda val, k=key, ii=is_int: self.on_slider_change(k, val, ii)
            )
            s.pack(fill=tk.X)

            # Visual default (amber ▲) + current-best (green ▼) marker bar directly underneath slider trough
            mark_c = tk.Canvas(row, bg=CARD_BG, height=9, highlightthickness=0)
            mark_c.pack(fill=tk.X)
            self.mark_canvases[key] = (mark_c, float(def_v), float(lo), float(hi), is_int)

            def _draw_marker(ev, k=key):
                self.redraw_slider_marker(k, ev.width)

            mark_c.bind("<Configure>", _draw_marker)

            # Double-clicking slider, value label, or default marker snaps back to default!
            def _reset_one(ev, k=key, dv=def_v, ii=is_int):
                self.slider_vars[k].set(float(dv))
                self.update_val_label(k, dv, ii)
                if self.auto_apply.get():
                    self.pending_auto_apply = time.time() + 0.05
                self.tune_status.set(f"Reset {k} -> default ({dv})")
                return "break"

            def _apply_best_one(ev, k=key, ii=is_int):
                if k in self.best_params_live:
                    bv = self.best_params_live[k]
                    self.slider_vars[k].set(float(bv))
                    self.update_val_label(k, bv, ii)
                    if self.auto_apply.get():
                        self.pending_auto_apply = time.time() + 0.05
                    self.tune_status.set(f"Set {k} -> best ({bv})")
                return "break"

            s.bind("<Double-Button-1>", _reset_one)
            v_lbl.bind("<Double-Button-1>", _reset_one)
            mark_c.bind("<Double-Button-1>", _reset_one)
            mark_c.bind("<Button-1>", _reset_one)
            b_lbl.bind("<Button-1>", _apply_best_one)

            self.update_val_label(key, def_v, is_int)

    def apply_step_preset(self, section, preset_name, pdict):
        self.suppress_slider_cb = True
        try:
            spec_map = {sp[1]: sp[7] for sp in PARAM_SPECS}
            for k, v in pdict.items():
                if k in self.slider_vars:
                    self.slider_vars[k].set(float(v))
                    self.update_val_label(k, v, spec_map.get(k, False))
        finally:
            self.suppress_slider_cb = False
        short_sec = section.split("·")[0].strip()
        self.on_apply_gains(note=f"{short_sec} preset '{preset_name}' applied!")

    def update_val_label(self, key, val, is_int):
        txt = f"{int(round(float(val)))}" if is_int else f"{float(val):.3f}"
        self.val_labels[key].config(text=txt)

    def redraw_slider_marker(self, key, width=None):
        info = self.mark_canvases.get(key)
        if not info:
            return
        mc, def_v, lo, hi, is_int = info
        w = max(20, width if width is not None else mc.winfo_width())
        if w <= 20:
            w = 330
        mc.delete("all")
        span = max(1e-9, hi - lo)
        # Amber ▲ = Default value
        f_def = (def_v - lo) / span
        mx = 7.0 + max(0.0, min(1.0, f_def)) * (w - 14.0)
        mc.create_polygon(mx, 1, mx - 3.5, 8, mx + 3.5, 8, fill=WARN_COL, outline="")
        # Bright green ▼ = Current Optimizer Best value
        if key in self.best_params_live:
            bv = float(self.best_params_live[key])
            f_best = (bv - lo) / span
            bx = 7.0 + max(0.0, min(1.0, f_best)) * (w - 14.0)
            mc.create_polygon(bx, 8, bx - 3.5, 1, bx + 3.5, 1, fill="#66bb6a", outline="")

    def clear_best_markers(self):
        self.best_params_live = {}
        for _, key, _, _, _, _, _, _, _ in PARAM_SPECS:
            if key in self.best_labels:
                self.best_labels[key].config(text="")
            self.redraw_slider_marker(key)

    def update_best_markers(self, best_params):
        if not best_params:
            self.clear_best_markers()
            return
        self.best_params_live = dict(best_params)
        for _, key, _, _, _, _, _, is_int, _ in PARAM_SPECS:
            if key in self.best_params_live:
                bv = float(self.best_params_live[key])
                btxt = f"★{int(round(bv))}" if is_int else f"★{bv:.2f}"
                if key in self.best_labels:
                    self.best_labels[key].config(text=btxt)
                self.redraw_slider_marker(key)

    @staticmethod
    def fmt_duration(sec):
        if sec is None or sec < 0 or sec > 359999:
            return "--"
        s = int(round(sec))
        h = s // 3600
        m = (s % 3600) // 60
        r = s % 60
        if h > 0:
            return f"{h}h {m:02d}m {r:02d}s"
        if m > 0:
            return f"{m}m {r:02d}s"
        return f"{r}s"

    def on_load_best(self):
        if self.opt_running:
            self.opt_info.set("Stop optimizer first before loading best manually.")
            return
        best_path = optmod.plane_best_path(self.active_plane_id)
        if not self.best_params_live and os.path.exists(best_path):
            self.best_params_live = optmod.read_gains_ini(best_path)
        if not self.best_params_live:
            self.tune_status.set(f"No ★ BEST saved yet for [{self.active_plane_id}]")
            return
        self.set_slider_params(self.best_params_live)
        self.update_best_markers(self.best_params_live)
        self.on_apply_gains(note=f"Loaded & applied ★ BEST -> [{self.active_plane_id}]!")

    def on_slider_change(self, key, val, is_int):
        self.update_val_label(key, val, is_int)
        if not self.suppress_slider_cb and self.auto_apply.get():
            self.pending_auto_apply = time.time() + 0.12

    def get_current_params(self):
        out = {}
        for _, key, _, _, _, _, _, is_int, _ in PARAM_SPECS:
            v = float(self.slider_vars[key].get())
            out[key] = int(round(v)) if is_int else round(v, 4)
        return out

    def set_slider_params(self, params):
        self.suppress_slider_cb = True
        try:
            for _, key, _, def_v, _, _, _, is_int, _ in PARAM_SPECS:
                v = params.get(key, DEFAULT_PROFILE.get(key, def_v))
                self.slider_vars[key].set(float(v))
                self.update_val_label(key, v, is_int)
        finally:
            self.suppress_slider_cb = False

    def load_profiles(self):
        profs = {
            "Default (Current)": dict(DEFAULT_PROFILE),
            "Slot 1 (Bf-109)": dict(DEFAULT_PROFILE),
            "Slot 2 (Spitfire)": dict(DEFAULT_PROFILE, predElevCoeff=18.5, predAilCoeff=12.5, predRudCoeff=7.5, rollDamp=1.45, pitchDampFine=2.90, aoaLimitStart=0.78, refSensPitch=0.55),
            "Slot 3 (Heavy/Bomber)": dict(DEFAULT_PROFILE, predElevCoeff=14.0, predAilCoeff=10.0, predRudCoeff=6.5, pitchDampFine=2.20, rollDamp=0.85, yawDampFine=1.70, yawDampBank=1.30, aoaLimitStart=0.80),
            "Slot 4": dict(DEFAULT_PROFILE),
            "Slot 5": dict(DEFAULT_PROFILE),
        }
        if os.path.exists(PROFILES_PATH):
            try:
                with open(PROFILES_PATH, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    for k, v in saved.items():
                        if k != "Default (Current)" and isinstance(v, dict):
                            profs[k] = v
            except Exception:
                pass
        return profs

    def save_profiles_file(self):
        try:
            os.makedirs(PRESETS_DIR, exist_ok=True)
            with open(PROFILES_PATH, "w", encoding="utf-8") as f:
                json.dump(self.profiles, f, indent=2)
        except Exception as e:
            self.tune_status.set(f"Profile save err: {e}")

    def refresh_plane_dropdown(self):
        planes = optmod.list_plane_ids()
        if self.active_plane_id not in planes:
            planes.append(self.active_plane_id)
        if planes == self.known_plane_ids or self.plane_menu is None:
            return
        self.known_plane_ids = list(planes)
        menu = self.plane_menu["menu"]
        menu.delete(0, "end")
        for pid in planes:
            menu.add_command(label=pid, command=lambda v=pid: self.on_select_plane(v))

    def refresh_plane_list_manual(self):
        self.known_plane_ids = []
        self.refresh_plane_dropdown()
        game_pid = optmod.get_current_plane_id()
        if self.follow_game_plane.get() and game_pid != self.active_plane_id:
            self.load_plane_gains(game_pid, from_game=True)
        else:
            self.load_plane_gains(self.active_plane_id, from_game=False)

    def on_select_plane(self, plane_id):
        if self.opt_running:
            self.plane_var.set(self.active_plane_id)
            self.opt_info.set("Stop optimizer before switching aircraft files.")
            return
        self.load_plane_gains(plane_id, from_game=False)

    def load_plane_gains(self, plane_id, from_game=False):
        pid = optmod.sanitize_plane_id(plane_id)
        self.active_plane_id = pid
        self.plane_var.set(pid)
        self.pending_auto_apply = 0.0
        self.refresh_plane_dropdown()

        p_path = optmod.plane_ini_path(pid)
        if os.path.exists(p_path):
            params = optmod.read_gains_ini(p_path)
        else:
            def_path = optmod.ensure_default_plane_ini()
            params = optmod.read_gains_ini(def_path)
            optmod.write_gains_ini(params, p_path)
            self.known_plane_ids = []
            self.refresh_plane_dropdown()

        self.set_slider_params(params)

        best_path = optmod.plane_best_path(pid)
        if os.path.exists(best_path):
            bp = optmod.read_gains_ini(best_path)
            self.update_best_markers(bp)
            self.opt_best_var.set(f"★ BEST [{pid}]: loaded saved best (green ★ values & ▼ markers on sliders)")
        else:
            self.clear_best_markers()
            self.opt_best_var.set(f"★ BEST [{pid}]: (none yet for this aircraft)")

        src_tag = "auto-switched from IL-2" if from_game else "loaded"
        self.tune_status.set(f"[{pid}.ini] {src_tag}")

    def open_bulk_paste_dialog(self):
        if self.opt_running:
            self.opt_info.set("Stop optimizer first before bulk pasting parameters.")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("Bulk Paste Parameters to Multiple Aircraft")
        dlg.configure(bg=BG)
        dlg.geometry("760x660")
        dlg.transient(self.root)
        dlg.grab_set()

        catalog = optmod.discover_all_game_planes()
        all_pids = sorted(catalog.keys(), key=lambda k: (0 if catalog[k]["has_ini"] else 1, k.lower()))

        # 1. Source parameter set selector
        src_card = tk.Frame(dlg, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        src_card.pack(fill=tk.X, padx=10, pady=(10, 6))

        tk.Label(
            src_card, text="1. PARAMETER SET SOURCE TO COPY FROM",
            bg=CARD_BG, fg=WARN_COL, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w")

        saved_inis = sorted(optmod.list_saved_plane_inis())
        src_choices = [f"Current Sliders ([{self.active_plane_id}])"]
        for pid in saved_inis:
            src_choices.append(f"Plane File: {pid}.ini")
        for sname in SLOT_NAMES:
            src_choices.append(f"Preset Slot: {sname}")

        src_var = tk.StringVar(value=src_choices[0])
        srow = tk.Frame(src_card, bg=CARD_BG)
        srow.pack(fill=tk.X, pady=(4, 2))
        src_menu = tk.OptionMenu(srow, src_var, *src_choices)
        src_menu.config(
            bg="#1e3148", fg="#ffffff", activebackground="#2b4563", activeforeground="#ffffff",
            highlightthickness=0, relief=tk.FLAT, font=("Consolas", 9, "bold"), anchor="w"
        )
        src_menu["menu"].config(bg="#1e3148", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        src_menu.pack(side=tk.LEFT, fill=tk.X, expand=True)

        copy_best_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            src_card,
            text="Also copy ★ BEST marker backup to target planes (if source has one)",
            variable=copy_best_var, bg=CARD_BG, fg=TEXT_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL, font=("Segoe UI", 8)
        ).pack(anchor="w", pady=(2, 0))

        # 2. Search / Filter & Quick-Select controls
        flt_card = tk.Frame(dlg, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        flt_card.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        fhdr = tk.Frame(flt_card, bg=CARD_BG)
        fhdr.pack(fill=tk.X)
        tk.Label(
            fhdr,
            text=f"2. SELECT TARGET AIRCRAFT ({len(all_pids)} planes discovered across IL-2 / B.A.T. & planes/ folder)",
            bg=CARD_BG, fg=ACCENT, font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)

        frow = tk.Frame(flt_card, bg=CARD_BG)
        frow.pack(fill=tk.X, pady=(6, 4))
        tk.Label(frow, text="Filter:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 6))

        init_prefix = optmod.guess_plane_family_prefix(self.active_plane_id)
        filter_var = tk.StringVar(value=init_prefix)
        filter_ent = tk.Entry(
            frow, textvariable=filter_var, bg="#0f131a", fg="#ffffff",
            insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 10, "bold")
        )
        filter_ent.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6), ipady=3)

        only_ini_var = tk.BooleanVar(value=False)
        only_sel_var = tk.BooleanVar(value=False)

        tk.Button(
            frow, text="Similar to Active",
            command=lambda: filter_var.set(optmod.guess_plane_family_prefix(self.active_plane_id)),
            bg="#263849", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff",
            relief=tk.FLAT, padx=8, pady=2, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT, padx=(0, 4))

        tk.Button(
            frow, text="Show All",
            command=lambda: filter_var.set(""),
            bg="#2c3545", fg="#ffffff", activebackground="#3d4a60", activeforeground="#ffffff",
            relief=tk.FLAT, padx=8, pady=2, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT)

        crow = tk.Frame(flt_card, bg=CARD_BG)
        crow.pack(fill=tk.X, pady=(2, 6))

        tk.Checkbutton(
            crow, text="Only planes with existing .ini", variable=only_ini_var,
            bg=CARD_BG, fg=MUTED_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL, font=("Segoe UI", 8)
        ).pack(side=tk.LEFT, padx=(0, 10))

        tk.Checkbutton(
            crow, text="Only selected", variable=only_sel_var,
            bg=CARD_BG, fg=MUTED_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL, font=("Segoe UI", 8)
        ).pack(side=tk.LEFT)

        shown_lbl = tk.Label(crow, text="", bg=CARD_BG, fg=MUTED_COL, font=("Consolas", 8))
        shown_lbl.pack(side=tk.RIGHT)

        # Action bar for bulk selection (persistent across searches!)
        sbar = tk.Frame(flt_card, bg=CARD_BG)
        sbar.pack(fill=tk.X, pady=(0, 4))

        selected_ids = set()
        visible_pids = []
        last_clicked_idx = [None]

        # Scrollable checklist listbox (click to toggle, Shift+click to range-toggle; never wipes selection!)
        lb_wrap = tk.Frame(flt_card, bg="#0f131a", highlightbackground="#263244", highlightthickness=1)
        lb_wrap.pack(fill=tk.BOTH, expand=True)

        lb_scroll = tk.Scrollbar(lb_wrap, orient="vertical")
        lb = tk.Listbox(
            lb_wrap, bg="#0f131a", fg=TEXT_COL,
            selectbackground="#243b55", selectforeground="#ffffff",
            activestyle="none", highlightthickness=0, relief=tk.FLAT,
            font=("Consolas", 9), yscrollcommand=lb_scroll.set
        )
        lb_scroll.config(command=lb.yview)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lb_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Bottom summary & Paste button
        bot = tk.Frame(dlg, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        bot.pack(fill=tk.X, padx=10, pady=(0, 10))

        sel_summary_var = tk.StringVar(value="Selected (0): none — click planes above or click '+ Select All Shown'")
        tk.Label(
            bot, textvariable=sel_summary_var, bg=CARD_BG, fg="#81c784",
            font=("Consolas", 8, "bold"), anchor="w", justify=tk.LEFT, wraplength=720
        ).pack(fill=tk.X, pady=(0, 6))

        btn_row = tk.Frame(bot, bg=CARD_BG)
        btn_row.pack(fill=tk.X)

        paste_btn = tk.Button(
            btn_row, text="Paste Parameters to 0 Selected Planes",
            bg="#1e5631", fg="#ffffff", activebackground="#2b7a46", activeforeground="#ffffff",
            relief=tk.FLAT, padx=14, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        paste_btn.pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            btn_row, text="Cancel", command=dlg.destroy,
            bg="#3b2c2c", fg="#ffffff", activebackground="#543d3d", activeforeground="#ffffff",
            relief=tk.FLAT, padx=12, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
        ).pack(side=tk.RIGHT)

        def _format_row(pid):
            rec = catalog[pid]
            mark = "[✓]" if pid in selected_ids else "[ ]"
            ini_tag = "[INI]" if rec["has_ini"] else "     "
            mods = ",".join(rec["modules"][:2]) if rec["modules"] else ""
            title = rec["title"]
            return f" {mark} {pid:<22}  {title:<26} {ini_tag}  {mods}"

        def _update_summary():
            n = len(selected_ids)
            paste_btn.config(text=f"Paste Parameters to {n} Selected Plane{'s' if n != 1 else ''}")
            if n == 0:
                sel_summary_var.set("Selected (0): none — click rows to toggle, Shift+click for range, or '+ Select All Shown'")
            else:
                ordered = sorted(selected_ids)
                preview = ", ".join(ordered[:12])
                if n > 12:
                    preview += f", ... (+{n - 12} more)"
                sel_summary_var.set(f"Selected ({n}): {preview}")

        def _refresh_row_visual(idx):
            if 0 <= idx < len(visible_pids):
                pid = visible_pids[idx]
                yview = lb.yview()
                lb.delete(idx)
                lb.insert(idx, _format_row(pid))
                if pid in selected_ids:
                    lb.itemconfig(idx, fg="#81c784", bg="#17281e")
                elif catalog[pid]["has_ini"]:
                    lb.itemconfig(idx, fg="#cfe8ff", bg="#0f131a")
                else:
                    lb.itemconfig(idx, fg=TEXT_COL, bg="#0f131a")
                lb.yview_moveto(yview[0])

        def _rebuild_list(*_):
            q_raw = filter_var.get().strip().lower()
            # Support '|' OR-groups and space-separated AND-tokens
            or_groups = [[tok for tok in grp.split() if tok] for grp in q_raw.split("|")]
            req_ini = only_ini_var.get()
            req_sel = only_sel_var.get()

            visible_pids.clear()
            lb.delete(0, "end")

            for pid in all_pids:
                rec = catalog[pid]
                if req_ini and not rec["has_ini"]:
                    continue
                if req_sel and pid not in selected_ids:
                    continue
                if q_raw:
                    hay = f"{pid} {rec['title']} {' '.join(rec['modules'])}".lower()
                    matched = any(all(tok in hay for tok in grp) for grp in or_groups if grp)
                    if not matched:
                        continue
                visible_pids.append(pid)

            for i, pid in enumerate(visible_pids):
                lb.insert("end", _format_row(pid))
                if pid in selected_ids:
                    lb.itemconfig(i, fg="#81c784", bg="#17281e")
                elif catalog[pid]["has_ini"]:
                    lb.itemconfig(i, fg="#cfe8ff", bg="#0f131a")

            shown_lbl.config(text=f"Showing {len(visible_pids)} / {len(all_pids)}  (tip: use '|' for OR, e.g. bf_109e | bf_109f)")
            _update_summary()

        def _on_list_click(ev):
            if not visible_pids:
                return "break"
            idx = lb.nearest(ev.y)
            if idx < 0 or idx >= len(visible_pids):
                return "break"
            pid = visible_pids[idx]
            shift_held = bool(ev.state & 0x0001)
            if shift_held and last_clicked_idx[0] is not None and 0 <= last_clicked_idx[0] < len(visible_pids):
                a, b = sorted((last_clicked_idx[0], idx))
                target_state = (pid not in selected_ids)
                for j in range(a, b + 1):
                    p_j = visible_pids[j]
                    if target_state:
                        selected_ids.add(p_j)
                    else:
                        selected_ids.discard(p_j)
                _rebuild_list()
            else:
                if pid in selected_ids:
                    selected_ids.remove(pid)
                else:
                    selected_ids.add(pid)
                _refresh_row_visual(idx)
                _update_summary()
            last_clicked_idx[0] = idx
            return "break"

        lb.bind("<Button-1>", _on_list_click)

        def _select_all_shown():
            for pid in visible_pids:
                selected_ids.add(pid)
            _rebuild_list()

        def _unselect_shown():
            for pid in visible_pids:
                selected_ids.discard(pid)
            _rebuild_list()

        def _clear_all():
            selected_ids.clear()
            _rebuild_list()

        tk.Button(
            sbar, text="+ Select All Shown", command=_select_all_shown,
            bg="#214632", fg="#ffffff", activebackground="#2e6346", activeforeground="#ffffff",
            relief=tk.FLAT, padx=10, pady=3, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            sbar, text="- Unselect Shown", command=_unselect_shown,
            bg="#353c4a", fg="#ffffff", activebackground="#485266", activeforeground="#ffffff",
            relief=tk.FLAT, padx=10, pady=3, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            sbar, text="Clear All", command=_clear_all,
            bg="#4a2c2c", fg="#ffffff", activebackground="#663d3d", activeforeground="#ffffff",
            relief=tk.FLAT, padx=10, pady=3, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT)

        tk.Label(
            sbar, text="Click rows to check/uncheck · Shift+Click for range · Selections persist across searches",
            bg=CARD_BG, fg=MUTED_COL, font=("Segoe UI", 8)
        ).pack(side=tk.RIGHT)

        def _resolve_source():
            choice = src_var.get()
            src_best = None
            if choice.startswith("Current Sliders"):
                src_params = self.get_current_params()
                if self.best_params_live:
                    src_best = dict(self.best_params_live)
                else:
                    bp = optmod.plane_best_path(self.active_plane_id)
                    if os.path.exists(bp):
                        src_best = optmod.read_gains_ini(bp)
                src_label = f"sliders ({self.active_plane_id})"
            elif choice.startswith("Plane File: "):
                src_pid = choice[len("Plane File: "):-4]
                src_params = optmod.read_gains_ini(optmod.plane_ini_path(src_pid))
                bp = optmod.plane_best_path(src_pid)
                if os.path.exists(bp):
                    src_best = optmod.read_gains_ini(bp)
                src_label = f"{src_pid}.ini"
            else:
                slot_name = choice[len("Preset Slot: "):]
                src_params = dict(self.profiles.get(slot_name, DEFAULT_PROFILE))
                src_label = slot_name
            if not copy_best_var.get():
                src_best = None
            return src_params, src_best, src_label

        def _do_paste():
            if not selected_ids:
                sel_summary_var.set("Pick at least 1 target aircraft first (click rows or '+ Select All Shown')!")
                return
            src_params, src_best, src_label = _resolve_source()
            written = optmod.bulk_write_plane_gains(src_params, sorted(selected_ids), best_params=src_best)
            self.known_plane_ids = []
            self.refresh_plane_dropdown()
            if self.active_plane_id in selected_ids:
                self.load_plane_gains(self.active_plane_id, from_game=False)
            self.tune_status.set(f"Bulk pasted {src_label} -> {len(written)} planes!")
            dlg.destroy()

        paste_btn.config(command=_do_paste)

        filter_var.trace_add("write", _rebuild_list)
        only_ini_var.trace_add("write", _rebuild_list)
        only_sel_var.trace_add("write", _rebuild_list)

        _rebuild_list()
        filter_ent.focus_set()
        filter_ent.icursor("end")

    def open_batch_autotune_dialog(self):
        if self.opt_running:
            self.opt_info.set("Stop current optimization first before opening Batch Auto-Tune.")
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("Automated Batch Aircraft Tuner (Untuned Designation Series)")
        dlg.configure(bg=BG)
        dlg.geometry("820x660")
        dlg.transient(self.root)

        top_c = tk.Frame(dlg, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        top_c.pack(fill=tk.X, padx=10, pady=(10, 6))

        tk.Label(
            top_c,
            text="AUTOMATICALLY TUNE UNTUNED AIRCRAFT SERIES (SKIPS EXISTING .INI FILES · COPIES TO SAME SERIES)",
            bg=CARD_BG, fg=WARN_COL, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w")

        r1 = tk.Frame(top_c, bg=CARD_BG)
        r1.pack(fill=tk.X, pady=(6, 4))

        tk.Label(r1, text="Start Preset:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        slot_var = tk.StringVar(value=SLOT_NAMES[1])  # Default: Slot 1 (Bf-109)
        sm = tk.OptionMenu(r1, slot_var, *SLOT_NAMES)
        sm.config(bg="#1e3148", fg="#ffffff", activebackground="#2b4563", activeforeground="#ffffff",
                  highlightthickness=0, relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2)
        sm["menu"].config(bg="#1e3148", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        sm.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Evals/Series:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        evals_var = tk.StringVar(value="30")
        tk.Entry(
            r1, textvariable=evals_var, width=5, bg="#0f131a", fg="#ffffff",
            insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold"), justify="center"
        ).pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Sim Speed:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        spd_var = tk.StringVar(value="1024")
        sp_m = tk.OptionMenu(r1, spd_var, "64", "256", "512", "1024", "4096")
        sp_m.config(bg="#232c3b", fg="#ffffff", activebackground="#334057", activeforeground="#ffffff",
                    highlightthickness=0, relief=tk.FLAT, font=("Consolas", 8, "bold"), padx=6, pady=2)
        sp_m["menu"].config(bg="#232c3b", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        sp_m.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Restart/Planes:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        restart_var = tk.StringVar(value="70")
        tk.Entry(
            r1, textvariable=restart_var, width=4, bg="#0f131a", fg="#ffffff",
            insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold"), justify="center"
        ).pack(side=tk.LEFT, padx=(0, 10))

        fill_sib_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            r1, text="Auto-fill missing siblings", variable=fill_sib_var,
            bg=CARD_BG, fg=TEXT_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL, font=("Segoe UI", 8)
        ).pack(side=tk.LEFT, padx=(0, 8))

        fast_sim_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            r1, text="Fast-Sim (Zero-Render)", variable=fast_sim_var,
            bg=CARD_BG, fg="#81c784", selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground="#a5d6a7", font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)

        r2 = tk.Frame(top_c, bg=CARD_BG)
        r2.pack(fill=tk.X, pady=(2, 2))
        tk.Label(r2, text="Filter (optional):", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 6))
        flt_var = tk.StringVar(value="")
        flt_ent = tk.Entry(
            r2, textvariable=flt_var, bg="#0f131a", fg="#ffffff",
            insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold")
        )
        flt_ent.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6), ipady=2)

        active_mod_only = tk.BooleanVar(value=True)
        tk.Checkbutton(
            r2, text="Active IL-2 module only", variable=active_mod_only,
            bg=CARD_BG, fg=MUTED_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL, font=("Segoe UI", 8)
        ).pack(side=tk.LEFT, padx=(0, 8))

        include_existing_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            r2, text="Include existing .ini", variable=include_existing_var,
            bg=CARD_BG, fg="#ffb74d", selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground="#ffb74d", font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)

        stats_var = tk.StringVar(value="")
        tk.Label(top_c, textvariable=stats_var, bg=CARD_BG, fg="#81c784", font=("Consolas", 8, "bold"), anchor="w").pack(fill=tk.X, pady=(4, 0))

        # Queue preview listbox
        mid = tk.Frame(dlg, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        q_hdr = tk.Frame(mid, bg=CARD_BG)
        q_hdr.pack(fill=tk.X, pady=(0, 4))
        tk.Label(
            q_hdr, text="SERIES QUEUE (green = tuned · amber = skipped · live [eval/30] progress on active row)",
            bg=CARD_BG, fg=ACCENT, font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)
        skip_sel_btn = tk.Button(
            q_hdr, text="Skip Selected", bg="#4a3818", fg="#ffd580",
            activebackground="#664d22", activeforeground="#ffffff",
            relief=tk.FLAT, padx=8, pady=1, font=("Segoe UI", 8, "bold"), cursor="hand2"
        )
        skip_sel_btn.pack(side=tk.RIGHT)

        lb_wrap = tk.Frame(mid, bg="#0f131a", highlightbackground="#263244", highlightthickness=1)
        lb_wrap.pack(fill=tk.BOTH, expand=True)
        sb = tk.Scrollbar(lb_wrap, orient="vertical")
        q_lb = tk.Listbox(
            lb_wrap, bg="#0f131a", fg=TEXT_COL, selectbackground="#243b55", selectforeground="#ffffff",
            selectmode=tk.EXTENDED, activestyle="none", highlightthickness=0, relief=tk.FLAT, font=("Consolas", 9), yscrollcommand=sb.set
        )
        sb.config(command=q_lb.yview)
        q_lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        # Live 30-segment green eval progress bar
        seg_canvas = tk.Canvas(mid, bg="#0f131a", height=24, highlightthickness=1, highlightbackground="#263244")
        seg_canvas.pack(fill=tk.X, pady=(6, 0))
        seg_state = {"done": 0, "total": 30, "label": "Idle — 0 / 30 evals"}

        def _redraw_segments(ev=None):
            w = max(120, seg_canvas.winfo_width() if ev is None else ev.width)
            h = 24
            seg_canvas.delete("all")
            tot = max(1, int(seg_state["total"]))
            done = max(0, min(tot, int(seg_state["done"])))
            pad = 4
            gap = 2 if tot <= 45 else 1
            avail = max(20, w - pad * 2 - gap * (tot - 1))
            sw = avail / float(tot)
            for i in range(tot):
                x0 = pad + i * (sw + gap)
                x1 = x0 + sw
                if i < done:
                    fill_c = "#43a047"
                    out_c = "#66bb6a"
                elif i == done and self.opt_running and done < tot:
                    fill_c = "#9e6b1e"
                    out_c = "#ffb74d"
                else:
                    fill_c = "#1a212d"
                    out_c = "#263244"
                seg_canvas.create_rectangle(x0, 3, x1, h - 3, fill=fill_c, outline=out_c, width=1)
            seg_canvas.create_text(
                w / 2.0, h / 2.0, text=seg_state["label"],
                fill="#ffffff", font=("Consolas", 8, "bold")
            )

        seg_canvas.bind("<Configure>", _redraw_segments)

        # Bottom controls & status
        bot = tk.Frame(dlg, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        bot.pack(fill=tk.X, padx=10, pady=(0, 10))

        log_var = tk.StringVar(value="Make sure IL-2 is currently in flight (any mission/QMB) before clicking Start Batch Auto-Tune.")
        tk.Label(bot, textvariable=log_var, bg=CARD_BG, fg="#cfe8ff", font=("Consolas", 8), anchor="w", wraplength=780, justify=tk.LEFT).pack(fill=tk.X, pady=(0, 3))

        batch_eta_var = tk.StringVar(value="Batch ETA: --  |  Series ETA: --  |  Elapsed: --")
        tk.Label(bot, textvariable=batch_eta_var, bg="#121822", fg=WARN_COL, font=("Consolas", 8, "bold"), padx=6, pady=2, anchor="w").pack(fill=tk.X, pady=(0, 6))

        brow = tk.Frame(bot, bg=CARD_BG)
        brow.pack(fill=tk.X)

        state = {"tune_q": [], "fill_q": [], "row_status": {}}

        def _format_queue_row(idx_1, item, status_tag="     ", extra=""):
            preview = ", ".join(item["targets"][:4])
            if len(item["targets"]) > 4:
                preview += f" (+{len(item['targets']) - 4})"
            return f"{idx_1:3d}. [{status_tag:^7}] {item['series']:<18} rep={item['rep']:<18} ({len(item['targets']):2d}) -> {preview}{extra}"

        def _update_queue_row(idx_1, status_tag, fg_col, bg_col, extra=""):
            pos = idx_1 - 1
            tq_cur = state["tune_q"]
            if pos < 0 or pos >= len(tq_cur):
                return
            try:
                yview = q_lb.yview()
                q_lb.delete(pos)
                q_lb.insert(pos, _format_queue_row(idx_1, tq_cur[pos], status_tag, extra))
                q_lb.itemconfig(pos, fg=fg_col, bg=bg_col)
                q_lb.yview_moveto(yview[0])
                q_lb.see(pos)
            except Exception:
                pass

        def _refresh_queue(*_):
            try:
                min_ev = max(1, int(evals_var.get().strip()))
            except Exception:
                min_ev = 30
            tq, fq, st = optmod.build_autotune_queue(
                active_module_only=active_mod_only.get(),
                filter_text=flt_var.get(),
                min_evals=min_ev,
                include_existing=include_existing_var.get(),
            )
            state["tune_q"] = tq
            state["fill_q"] = fq
            state["row_status"] = {}
            fly_note = f"flyable={st['flyable_count']}" if st["flyable_known"] else "flyable=all air.ini (spawn in IL-2 once to filter AI-only)"
            stats_var.set(
                f"Module: {st['active_mod']} ({fly_note})  |  "
                f"To Tune: {st['tune_series']} series ({st['tune_planes']} planes)  |  "
                f"Sibling Auto-Fill: {st['fill_planes']} plane(s)"
            )
            q_lb.delete(0, "end")
            for idx, item in enumerate(tq, start=1):
                q_lb.insert("end", _format_queue_row(idx, item))
            _redraw_segments()

        def _start_batch():
            if self.opt_running:
                if self.opt_stop_event is not None:
                    self.opt_stop_event.set()
                log_var.set("Stopping batch auto-tuner after current eval...")
                return
            tq = list(state["tune_q"])
            fq = list(state["fill_q"])
            if not tq and not (fill_sib_var.get() and fq):
                log_var.set("Nothing to tune — all matching aircraft series already have .ini files!")
                return
            try:
                ev_n = max(4, min(500, int(evals_var.get().strip())))
            except ValueError:
                ev_n = 30
                evals_var.set("30")
            try:
                sp_n = int(spd_var.get().strip())
            except ValueError:
                sp_n = 1024
            try:
                rst_n = max(0, int(restart_var.get().strip()))
            except ValueError:
                rst_n = 70
                restart_var.set("70")

            self.opt_stop_event = threading.Event()
            self.opt_running = True
            self.last_telemetry_ts = time.time()
            self.last_alert_ts = 0.0
            self.opt_btn.config(text="Stop Optimize", bg="#7a2626", activebackground="#9e3333")
            start_btn.config(text="Stop Batch Auto-Tune", bg="#7a2626", activebackground="#9e3333")

            scope = self.opt_scope.get()
            method = self.opt_method.get()
            chosen_slot = slot_var.get()
            do_fill = fill_sib_var.get()

            batch_start_ts = time.time()
            series_start_ts = [batch_start_ts]
            last_ev_ts = [batch_start_ts]
            eval_dts = deque(maxlen=24)
            series_dts = deque(maxlen=10)
            cur_s_idx = [0]
            total_s = len(tq)
            seg_state["done"] = 0
            seg_state["total"] = ev_n
            seg_state["label"] = f"Starting — 0 / {ev_n} evals"
            _redraw_segments()

            def _update_batch_eta(ev_idx=0, ev_tot=ev_n):
                now_t = time.time()
                elapsed = max(0.0, now_t - batch_start_ts)
                avg_ev = (sum(eval_dts) / len(eval_dts)) if eval_dts else 0.0
                avg_ser = (sum(series_dts) / len(series_dts)) if series_dts else 0.0
                rem_ev_cur = max(0, ev_tot - ev_idx)
                rem_ser_after = max(0, total_s - max(1, cur_s_idx[0]))

                ser_eta = (avg_ev * rem_ev_cur) if avg_ev > 0.0 else None
                if avg_ser > 0.0:
                    tot_eta = (ser_eta or 0.0) + avg_ser * rem_ser_after
                    rate_str = f" ({self.fmt_duration(avg_ser)}/series)"
                elif avg_ev > 0.0:
                    est_ser = avg_ev * ev_tot + 3.0
                    tot_eta = avg_ev * rem_ev_cur + est_ser * rem_ser_after
                    rate_str = f" (~{avg_ev:.1f}s/eval)"
                else:
                    tot_eta = None
                    rate_str = ""

                txt = (
                    f"Batch [{max(1, cur_s_idx[0])}/{total_s}] · Eval {ev_idx}/{ev_tot}  |  "
                    f"Batch ETA: {self.fmt_duration(tot_eta)}{rate_str}  |  "
                    f"Series ETA: {self.fmt_duration(ser_eta)}  |  Elapsed: {self.fmt_duration(elapsed)}"
                )
                try:
                    batch_eta_var.set(txt)
                except Exception:
                    pass
                self.opt_eta_var.set(txt)

            def _on_status(msg):
                self.last_telemetry_ts = time.time()
                is_spawn = "] Spawning " in msg
                is_skip = "] SKIP " in msg
                if is_spawn or is_skip:
                    try:
                        cur_s_idx[0] = int(msg.split("[", 1)[1].split("/", 1)[0])
                    except Exception:
                        pass
                if is_spawn:
                    series_start_ts[0] = time.time()
                    last_ev_ts[0] = time.time()
                def _u():
                    try:
                        log_var.set(msg)
                        if is_spawn and cur_s_idx[0] >= 1:
                            item = state["tune_q"][cur_s_idx[0] - 1]
                            seg_state["done"] = 0
                            seg_state["total"] = ev_n
                            seg_state["label"] = f"Spawning {item['rep']} ({item['series']}) — 0 / {ev_n}"
                            _redraw_segments()
                            _update_queue_row(cur_s_idx[0], f"0/{ev_n}", "#fff59d", "#2b2514")
                        elif is_skip and cur_s_idx[0] >= 1:
                            _update_queue_row(cur_s_idx[0], "SKIP", "#ffb74d", "#332214")
                    except Exception:
                        pass
                    self.opt_info.set(msg)
                    _update_batch_eta(0, ev_n)
                self.root.after(0, _u)

            def _on_ev_start(idx, total, params):
                self.last_telemetry_ts = time.time()
                if idx == 1:
                    last_ev_ts[0] = time.time()
                def _u():
                    self.set_slider_params(params)
                    if cur_s_idx[0] >= 1 and cur_s_idx[0] <= len(state["tune_q"]):
                        item = state["tune_q"][cur_s_idx[0] - 1]
                        seg_state["done"] = idx - 1
                        seg_state["total"] = total
                        seg_state["label"] = f"{item['rep']} ({item['series']}) — {idx - 1} / {total} evals"
                        _redraw_segments()
                        _update_queue_row(cur_s_idx[0], f"{idx - 1}/{total}", "#a5d6a7", "#172d20")
                    _update_batch_eta(idx - 1, total)
                self.root.after(0, _u)

            def _on_ev_done(idx, total, cost, best_cost, base_cost, bd, best_bd, params, is_best):
                now_t = time.time()
                self.last_telemetry_ts = now_t
                dt = now_t - last_ev_ts[0]
                last_ev_ts[0] = now_t
                if 0.05 < dt < 120.0:
                    eval_dts.append(dt)
                def _u():
                    if is_best:
                        self.update_best_markers(params)
                    if cur_s_idx[0] >= 1 and cur_s_idx[0] <= len(state["tune_q"]):
                        item = state["tune_q"][cur_s_idx[0] - 1]
                        seg_state["done"] = idx
                        seg_state["total"] = total
                        seg_state["label"] = f"{item['rep']} ({item['series']}) — {idx} / {total} evals  (Best: {best_cost:.2f})"
                        _redraw_segments()
                        _update_queue_row(cur_s_idx[0], f"{idx}/{total}", "#a5d6a7", "#172d20")
                    _update_batch_eta(idx, total)
                    self.opt_best_var.set(
                        f"★ BATCH BEST: {best_cost:.2f} (cur {cost:.2f}) | "
                        f"Trk:{best_bd.get('track',0):.1f} Wob:{best_bd.get('wobble',0):.1f} "
                        f"Pmp:{best_bd.get('pump',0):.1f} Bnk:{best_bd.get('bank',0):.1f}"
                    )
                self.root.after(0, _u)

            def _on_series_done(s_idx, s_tot, skey, rep, written, best_c, best_bd):
                self.last_telemetry_ts = time.time()
                dt_s = time.time() - series_start_ts[0]
                if 1.0 < dt_s < 1800.0:
                    series_dts.append(dt_s)
                cur_s_idx[0] = s_idx
                def _u():
                    self.known_plane_ids = []
                    self.refresh_plane_dropdown()
                    seg_state["done"] = ev_n
                    seg_state["total"] = ev_n
                    seg_state["label"] = f"✓ {rep} ({skey}) — {ev_n} / {ev_n} DONE (Best: {best_c:.2f})"
                    _redraw_segments()
                    _update_queue_row(s_idx, f"✓{ev_n}/{ev_n}", "#66bb6a", "#13331e", f"  [Best: {best_c:.2f}]")
                    self.tune_status.set(f"Batch [{s_idx}/{s_tot}] {skey}: {len(written)} .ini saved (cost {best_c:.2f})")
                    _update_batch_eta(ev_n, ev_n)
                self.root.after(0, _u)

            def _worker():
                runner = optmod.BatchAutoTuner(
                    tune_queue=tq,
                    sibling_fill_queue=fq,
                    fill_existing_siblings=do_fill,
                    start_slot=chosen_slot,
                    scope_name=scope,
                    method=method,
                    evals_per_series=ev_n,
                    sim_speed=sp_n,
                    restart_every=rst_n,
                    fast_sim=fast_sim_var.get(),
                    stop_event=self.opt_stop_event,
                    on_status=_on_status,
                    on_eval_start=_on_ev_start,
                    on_eval_done=_on_ev_done,
                    on_series_done=_on_series_done,
                )
                res = runner.run()

                def _done():
                    self.opt_running = False
                    self.opt_btn.config(text="Start Optimize", bg="#1e5631", activebackground="#2b7a46")
                    summary = (
                        f"BATCH DONE! Tuned {res['tuned_series']} series ({res['tuned_planes']} planes), "
                        f"auto-filled {res['filled_siblings']} siblings, skipped {len(res['skipped'])}."
                    )
                    self.opt_info.set(summary)
                    try:
                        log_var.set(summary)
                        start_btn.config(text="Start Batch Auto-Tune", bg="#1e5631", activebackground="#2b7a46")
                        _refresh_queue()
                    except Exception:
                        pass
                self.root.after(0, _done)

            threading.Thread(target=_worker, daemon=True).start()

        start_btn = tk.Button(
            brow, text="Start Batch Auto-Tune", command=_start_batch,
            bg="#1e5631", fg="#ffffff", activebackground="#2b7a46", activeforeground="#ffffff",
            relief=tk.FLAT, padx=14, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        start_btn.pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            brow, text="Refresh Queue", command=_refresh_queue,
            bg="#263849", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff",
            relief=tk.FLAT, padx=10, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            brow, text="Close", command=dlg.destroy,
            bg="#3b2c2c", fg="#ffffff", activebackground="#543d3d", activeforeground="#ffffff",
            relief=tk.FLAT, padx=12, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2"
        ).pack(side=tk.RIGHT)

        def _skip_selected():
            sel = list(q_lb.curselection())
            if not sel:
                return
            for pos in sorted(sel, reverse=True):
                if 0 <= pos < len(state["tune_q"]):
                    state["tune_q"].pop(pos)
            q_lb.delete(0, "end")
            for idx, item in enumerate(state["tune_q"], start=1):
                q_lb.insert("end", _format_queue_row(idx, item))
            log_var.set(f"Skipped {len(sel)} selected series ({len(state['tune_q'])} remaining in queue).")

        skip_sel_btn.config(command=_skip_selected)

        flt_var.trace_add("write", _refresh_queue)
        active_mod_only.trace_add("write", _refresh_queue)
        include_existing_var.trace_add("write", _refresh_queue)
        _refresh_queue()
        flt_ent.focus_set()

    def load_initial_gains(self):
        self.load_plane_gains(self.active_plane_id, from_game=False)

    def poll_active_plane(self):
        if self.opt_running:
            return
        now = time.time()
        if (now - self.last_plane_poll_ts) < 0.25:
            return
        self.last_plane_poll_ts = now
        self.refresh_plane_dropdown()
        game_pid = optmod.get_current_plane_id()
        if game_pid != self.last_polled_game_plane:
            self.last_polled_game_plane = game_pid
            if self.follow_game_plane.get() and game_pid != self.active_plane_id:
                self.load_plane_gains(game_pid, from_game=True)

    def on_select_slot(self, slot_name):
        p = self.profiles.get(slot_name, DEFAULT_PROFILE)
        self.set_slider_params(p)
        self.on_apply_gains(note=f"Applied {slot_name} -> [{self.active_plane_id}.ini]")

    def on_save_slot(self):
        slot = self.active_slot.get()
        if slot == "Default (Current)":
            self.tune_status.set("Pick Slot 1-5 to save preset (plane .ini saves on Apply)")
            return
        self.profiles[slot] = self.get_current_params()
        self.save_profiles_file()
        self.tune_status.set(f"Saved [{self.active_plane_id}] sliders -> {slot}")

    def on_reset_default(self):
        self.active_slot.set("Default (Current)")
        self.set_slider_params(DEFAULT_PROFILE)
        self.on_apply_gains(note=f"Reset [{self.active_plane_id}.ini] to clean Default!")

    def on_apply_gains(self, note=None):
        params = self.get_current_params()
        target_path = optmod.plane_ini_path(self.active_plane_id)
        try:
            optmod.write_gains_ini(params, target_path)
            self.refresh_plane_dropdown()
            ts = time.strftime("%H:%M:%S")
            self.tune_status.set(note if note else f"Saved -> planes/{self.active_plane_id}.ini @ {ts}")
        except Exception as e:
            self.tune_status.set(f"Apply err: {e}")

    def on_hotreload_jar(self):
        try:
            if os.path.exists(BUILD_JAR) and os.path.abspath(BUILD_JAR) != os.path.abspath(LIVE_JAR):
                shutil.copy2(BUILD_JAR, LIVE_JAR)
            elif os.path.exists(LIVE_JAR):
                os.utime(LIVE_JAR, None)
            else:
                self.tune_status.set("wtmouseaim.jar not found")
                return
            ts = time.strftime("%H:%M:%S")
            self.tune_status.set(f"Hot-reloaded wtmouseaim.jar @ {ts}")
        except Exception as e:
            self.tune_status.set(f"Hot-reload err: {e}")

    def on_set_timespeed(self, mult):
        try:
            optmod.atomic_write_text(optmod.TIMESPEED_PATH, f"{mult}\n")
            self.tune_status.set(f"Requested IL-2 time compression: {mult}x")
        except Exception as e:
            self.tune_status.set(f"Time speed err: {e}")

    def clear_buffers(self):
        self.buf = {
            k: deque(maxlen=MAX_PTS)
            for k in ("t", "tot", "pe", "ye", "pr", "yr", "rr", "aoa", "crit", "aos", "bank", "el", "ai", "ru")
        }

    def on_trigger(self):
        if self.opt_running:
            self.opt_info.set("Optimizer already running — click Stop Optimize first.")
            return
        self.on_apply_gains()
        self.countdown_end = time.time() + 3.0
        self.status_var.set("Focus IL-2! Starting 16-Stage Test in 3.0s...")

    def on_toggle_optimize(self):
        if self.opt_running:
            if self.opt_stop_event is not None:
                self.opt_stop_event.set()
            self.opt_info.set("Stopping optimizer after current eval (will restore best gains)...")
            return

        try:
            max_evals = max(4, min(5000, int(self.opt_evals.get().strip())))
        except ValueError:
            max_evals = 60
            self.opt_evals.set("60")

        # Sync to IL-2's active plane if Auto-switch is checked right before optimizing
        if self.follow_game_plane.get():
            game_pid = optmod.get_current_plane_id()
            if game_pid != self.active_plane_id:
                self.load_plane_gains(game_pid, from_game=True)

        plane_id = self.active_plane_id
        scope = self.opt_scope.get()
        method = self.opt_method.get()
        base_params = self.get_current_params()

        self.opt_stop_event = threading.Event()
        self.opt_running = True
        self.last_telemetry_ts = time.time()
        self.last_alert_ts = 0.0
        self.opt_start_ts = time.time() + 3.0
        self.opt_last_eval_ts = self.opt_start_ts
        self.opt_eval_times.clear()
        self.opt_cur_eval = 0
        self.opt_total_evals = max_evals
        self.opt_best_eval_idx = 0
        self.opt_btn.config(text="Stop Optimize", bg="#7a2626", activebackground="#9e3333")
        self.opt_info.set(f"[{plane_id}] Focus IL-2 & enable time compression! Starting {method} [{scope}] ({max_evals} evals) in 3s...")
        self.opt_eta_var.set("ETA: estimating...  |  Elapsed: 0s")
        self.opt_best_var.set(f"★ BEST [{plane_id}]: running baseline Eval 1...")

        def _on_start(idx, total, params):
            def _ui():
                self.opt_cur_eval = idx
                self.set_slider_params(params)
                self.opt_info.set(f"[{plane_id} · {method} · {scope}] Running Eval {idx}/{total}...")
            self.root.after(0, _ui)

        def _on_done(idx, total, cost, best_cost, base_cost, bd, best_bd, params, is_best):
            now_ts = time.time()
            dt_ev = now_ts - self.opt_last_eval_ts
            self.opt_last_eval_ts = now_ts
            if 0.05 < dt_ev < 120.0:
                self.opt_eval_times.append(dt_ev)
            avg_ev = (sum(self.opt_eval_times) / len(self.opt_eval_times)) if self.opt_eval_times else 0.0
            elapsed = max(0.0, now_ts - self.opt_start_ts)
            eta = avg_ev * max(0, total - idx) if avg_ev > 0.0 else None

            def _ui():
                pct = ((base_cost - best_cost) / base_cost * 100.0) if (base_cost and base_cost > 1e-6 and base_cost < 9000) else 0.0
                star = " ★ NEW BEST!" if is_best else ""
                self.opt_info.set(
                    f"[{plane_id}] Eval {idx}/{total} | Cur:{cost:.2f}{star} | "
                    f"Trk:{bd.get('track',0):.1f} Ov:{bd.get('over',0):.1f} Wob:{bd.get('wobble',0):.1f} "
                    f"Pmp:{bd.get('pump',0):.1f} Bnk:{bd.get('bank',0):.1f} Stl:{bd.get('stall',0):.1f}"
                )
                spd_str = f" ({avg_ev:.1f}s/eval)" if avg_ev > 0.0 else ""
                self.opt_eta_var.set(
                    f"ETA: {self.fmt_duration(eta)}{spd_str}  |  Elapsed: {self.fmt_duration(elapsed)}"
                )
                if is_best:
                    self.opt_best_eval_idx = idx
                    self.update_best_markers(params)
                self.opt_best_var.set(
                    f"★ BEST [{plane_id}] (#{self.opt_best_eval_idx}): {best_cost:.2f} ({pct:+.1f}% vs {base_cost:.2f}) | "
                    f"Trk:{best_bd.get('track',0):.1f} Ov:{best_bd.get('over',0):.1f} "
                    f"Wob:{best_bd.get('wobble',0):.1f} Pmp:{best_bd.get('pump',0):.1f} "
                    f"Bnk:{best_bd.get('bank',0):.1f} Stl:{best_bd.get('stall',0):.1f} | "
                    f"T<0.5:{best_bd.get('t05',0):.2f}s · Err:{best_bd.get('final_err',0):.2f}°"
                )
            self.root.after(0, _ui)

        use_fast = self.opt_fast_sim.get()
        init_delay = 0.0 if use_fast else 3.0

        def _worker():
            opt = optmod.BlackBoxOptimizer(
                base_params=base_params,
                plane_id=plane_id,
                scope_name=scope,
                method=method,
                max_evals=max_evals,
                initial_delay_sec=init_delay,
                stop_event=self.opt_stop_event,
                on_eval_start=_on_start,
                on_eval_done=_on_done,
                fast_sim=use_fast,
            )
            best_p, best_c, best_bd = opt.run()

            def _finish():
                self.opt_running = False
                self.opt_btn.config(text="Start Optimize", bg="#1e5631", activebackground="#2b7a46")
                self.set_slider_params(best_p)
                self.update_best_markers(best_p)
                elapsed = max(0.0, time.time() - self.opt_start_ts)
                base_c = opt.baseline_cost or best_c
                pct = ((base_c - best_c) / base_c * 100.0) if (base_c and base_c > 1e-6 and base_c < 9000) else 0.0
                self.opt_eta_var.set(f"ETA: 0s (Done)  |  Total: {self.fmt_duration(elapsed)}")
                self.opt_info.set(
                    f"DONE [{plane_id}] ({opt.eval_count} evals) — Saved best gains directly to planes/{plane_id}.ini!"
                )
                self.opt_best_var.set(
                    f"★ FINAL BEST [{plane_id}] (#{self.opt_best_eval_idx}): {best_c:.2f} ({pct:+.1f}% vs {base_c:.2f}) | "
                    f"Trk:{best_bd.get('track',0):.1f} Ov:{best_bd.get('over',0):.1f} "
                    f"Wob:{best_bd.get('wobble',0):.1f} Pmp:{best_bd.get('pump',0):.1f} "
                    f"Bnk:{best_bd.get('bank',0):.1f} Stl:{best_bd.get('stall',0):.1f} | "
                    f"T<0.5:{best_bd.get('t05',0):.2f}s · Err:{best_bd.get('final_err',0):.2f}°"
                )
                self.tune_status.set(f"Opt best ({best_c:.2f}) saved -> planes/{plane_id}.ini")
            self.root.after(0, _finish)

        self.opt_thread = threading.Thread(target=_worker, daemon=True)
        self.opt_thread.start()

    def on_close(self):
        if self.opt_stop_event is not None:
            self.opt_stop_event.set()
        self.root.destroy()

    def on_resize(self, event):
        if event.width > 100 and event.height > 100:
            if event.width != self.last_w or event.height != self.last_h:
                self.last_w = event.width
                self.last_h = event.height
                self.rebuild_static_chrome()

    def rebuild_static_chrome(self):
        c = self.canvas
        c.delete("all")
        self.line_ids.clear()
        self.panel_rects = []

        w, h = self.last_w, self.last_h
        pad_l, pad_r, pad_t, pad_b, gap = 52, 12, 6, 10, 10
        ph = (h - pad_t - pad_b - gap * 3) / 4.0

        for pi, p in enumerate(self.panels):
            x0 = pad_l
            x1 = w - pad_r
            y0 = pad_t + pi * (ph + gap)
            y1 = y0 + ph
            self.panel_rects.append((x0, y0, x1, y1))

            c.create_rectangle(x0, y0, x1, y1, fill=PANEL_BG, outline="#2b3342", width=1)

            if p.get("lock_band"):
                by_hi = self.map_y(0.5, p["ymin"], p["ymax"], y0, y1)
                by_lo = self.map_y(-0.5, p["ymin"], p["ymax"], y0, y1)
                c.create_rectangle(x0 + 1, by_hi, x1 - 1, by_lo, fill="#1e3628", outline="")

            ymin, ymax = p["ymin"], p["ymax"]
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                val = ymin + (ymax - ymin) * frac
                gy = y1 - frac * (y1 - y0)
                c.create_line(x0, gy, x1, gy, fill=GRID_COL, width=1)
                lbl = f"{val:.1f}" if abs(ymax - ymin) <= 3.0 else f"{val:.0f}"
                c.create_text(x0 - 6, gy, text=lbl, fill=MUTED_COL, font=("Consolas", 8), anchor="e")

            if ymin < 0.0 < ymax:
                zy = self.map_y(0.0, ymin, ymax, y0, y1)
                c.create_line(x0, zy, x1, zy, fill=ZERO_COL, width=1)

            c.create_text(x0 + 8, y0 + 10, text=p["title"], fill=TEXT_COL, font=("Segoe UI", 8, "bold"), anchor="w")
            lx = x1 - 8
            for key, col, lw, lname in reversed(p["series"]):
                tid = c.create_text(lx, y0 + 10, text=lname, fill=col, font=("Consolas", 8, "bold"), anchor="e")
                bbox = c.bbox(tid)
                lx = (bbox[0] - 12) if bbox else (lx - 70)

            for key, col, lw, lname in p["series"]:
                dash = (4, 3) if key == "crit" else None
                lid = c.create_line(x0, y0, x0, y0, fill=col, width=lw, dash=dash)
                self.line_ids[(pi, key)] = lid

        self.canvas_ready = True

    @staticmethod
    def map_y(val, ymin, ymax, y0, y1):
        if val < ymin: val = ymin
        elif val > ymax: val = ymax
        return y1 - (val - ymin) / (ymax - ymin) * (y1 - y0)

    def pick_source(self):
        tm = os.path.getmtime(TRACE_PATH) if os.path.exists(TRACE_PATH) else 0.0
        dm = os.path.getmtime(DEBUG_PATH) if os.path.exists(DEBUG_PATH) else 0.0
        if tm > 0 and (tm >= dm - 1.5 or (time.time() - tm) < 12.0):
            return TRACE_PATH, True
        if dm > 0:
            return DEBUG_PATH, False
        return None, False

    def poll_csv(self):
        path, is_trace = self.pick_source()
        if not path:
            return False
        try:
            sz = os.path.getsize(path)
        except OSError:
            return False

        if path != self.active_path or sz < self.file_pos:
            self.active_path = path
            self.is_trace = is_trace
            self.file_pos = 0
            self.header_idx = {}
            self.clear_buffers()

        if sz == self.file_pos:
            return False

        try:
            with open(path, "r", encoding="ascii", errors="ignore") as f:
                if self.file_pos == 0:
                    hdr = f.readline().strip()
                    if not hdr:
                        return False
                    cols = hdr.split(",")
                    self.header_idx = {k: i for i, k in enumerate(cols)}
                    if not is_trace and sz > 95000:
                        f.seek(sz - 95000)
                        f.readline()
                else:
                    f.seek(self.file_pos)
                chunk = f.read()
                self.file_pos = f.tell()
        except OSError:
            return False

        if not chunk:
            return False

        idx = self.header_idx
        ncols = len(idx)
        added = False
        b = self.buf
        for ln in chunk.splitlines():
            parts = ln.split(",")
            if len(parts) < ncols:
                continue
            try:
                if is_trace:
                    t_v = float(parts[idx["sim_t"]])
                    self.last_stage = parts[idx["stage"]]
                    self.last_ias = float(parts[idx["ias"]])
                    self.last_alt = float(parts[idx["alt"]])
                    aoa_v = float(parts[idx["aoa"]])
                    crit_v = float(parts[idx["aoa_crit"]])
                    aos_v = float(parts[idx["aos"]])
                    bank_v = float(parts[idx["bank_deg"]]) * 0.2
                else:
                    t_v = float(parts[idx["t"]])
                    self.last_stage = "Free Flight"
                    self.last_ias = float(parts[idx["spd_kmh"]])
                    aoa_v = float(parts[idx["aoa"]])
                    crit_v = 16.8
                    aos_v = float(parts[idx["aos"]])
                    bank_v = float(parts[idx["r_err"]]) * 0.2 if "r_err" in idx else 0.0

                tot_v = float(parts[idx["tot_err"]])
                pe_v = float(parts[idx["p_err"]])
                ye_v = float(parts[idx["y_err"]])
                pr_v = float(parts[idx["p_rate"]])
                yr_v = float(parts[idx["y_rate"]])
                rr_v = float(parts[idx["r_rate"]])
                el_v = float(parts[idx["elev"]])
                ai_v = float(parts[idx["ail"]])
                ru_v = float(parts[idx["rud"]])

                b["t"].append(t_v)
                b["tot"].append(tot_v)
                b["pe"].append(pe_v)
                b["ye"].append(ye_v)
                b["pr"].append(pr_v)
                b["yr"].append(yr_v)
                b["rr"].append(rr_v)
                b["aoa"].append(aoa_v)
                b["crit"].append(crit_v)
                b["aos"].append(aos_v)
                b["bank"].append(bank_v)
                b["el"].append(el_v)
                b["ai"].append(ai_v)
                b["ru"].append(ru_v)
                added = True
            except (ValueError, KeyError):
                continue
        if added:
            self.last_telemetry_ts = time.time()
        return added

    def redraw_lines(self):
        t_arr = self.buf["t"]
        n = min(len(v) for v in self.buf.values()) if self.buf else 0
        if not self.canvas_ready or n < 2:
            return

        tmin = t_arr[0]
        tmax = max(t_arr[-1], tmin + 4.0)
        inv_span = 1.0 / (tmax - tmin)
        c = self.canvas
        step = max(1, n // max(300, self.last_w - 80))

        for pi, p in enumerate(self.panels):
            x0, y0, x1, y1 = self.panel_rects[pi]
            pw = x1 - x0
            ymin, ymax = p["ymin"], p["ymax"]
            ph = y1 - y0
            inv_y = ph / (ymax - ymin)

            for key, _, _, _ in p["series"]:
                ys = self.buf[key]
                coords = []
                for i in range(0, n, step):
                    x = x0 + (t_arr[i] - tmin) * inv_span * pw
                    v = ys[i]
                    if v < ymin: v = ymin
                    elif v > ymax: v = ymax
                    y = y1 - (v - ymin) * inv_y
                    coords.append(x)
                    coords.append(y)
                if (n - 1) % step != 0:
                    x = x0 + (t_arr[-1] - tmin) * inv_span * pw
                    v = ys[-1]
                    if v < ymin: v = ymin
                    elif v > ymax: v = ymax
                    y = y1 - (v - ymin) * inv_y
                    coords.append(x)
                    coords.append(y)
                c.coords(self.line_ids[(pi, key)], *coords)

        mode = "16-STAGE TEST" if self.is_trace else "LIVE FLIGHT"
        self.status_var.set(
            f"[{mode} · {self.active_plane_id}]  {self.last_stage:<16} | IAS: {self.last_ias:4.0f} km/h | "
            f"Err: {self.buf['tot'][-1]:5.2f}° | AoA: {self.buf['aoa'][-1]:+5.1f}° | "
            f"Elev: {self.buf['el'][-1]:+.2f}  Ail: {self.buf['ai'][-1]:+.2f}  Rud: {self.buf['ru'][-1]:+.2f}"
        )

    def send_attention_alert(self, title, message):
        """Sends a native Windows notification, plays alert sound, and flashes the taskbar icon."""
        try:
            if winsound is not None:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass
        try:
            class FLASHWINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_uint),
                    ("hwnd", ctypes.c_void_p),
                    ("dwFlags", ctypes.c_uint),
                    ("uCount", ctypes.c_uint),
                    ("dwTimeout", ctypes.c_uint),
                ]
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            fw = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x00000003 | 0x0000000C, 6, 0)
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(fw))
        except Exception:
            pass
        try:
            safe_t = title.replace("'", "''")
            safe_m = message.replace("'", "''")
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "Add-Type -AssemblyName System.Drawing; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                "$n.Icon = [System.Drawing.SystemIcons]::Warning; "
                "$n.Visible = $true; "
                f"$n.ShowBalloonTip(8000, '{safe_t}', '{safe_m}', [System.Windows.Forms.ToolTipIcon]::Warning); "
                "Start-Sleep -Seconds 9; $n.Dispose()"
            )
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                creationflags=0x08000000,
            )
        except Exception:
            pass

    def tick(self):
        self.poll_active_plane()

        # Telemetry stall watchdog while optimizing / batch tuning
        if self.opt_running:
            now_t = time.time()
            silent_s = now_t - self.last_telemetry_ts
            if silent_s >= self.stall_alert_sec and (now_t - self.last_alert_ts) >= 90.0:
                self.last_alert_ts = now_t
                self.opt_info.set(
                    f"⚠ NO TELEMETRY FOR {int(silent_s)}s — IL-2 may be paused, unfocused, or crashed! Check IL-2."
                )
                self.send_attention_alert(
                    "IL-2 Mouse Aim — Attention Needed",
                    f"No telemetry received for {int(silent_s)}s. IL-2 may have paused, stalled, or crashed."
                )

        if self.pending_auto_apply > 0.0 and time.time() >= self.pending_auto_apply:
            self.pending_auto_apply = 0.0
            self.on_apply_gains()

        if self.countdown_end > 0.0:
            rem = self.countdown_end - time.time()
            if rem > 0.0:
                self.status_var.set(f"Focus IL-2! Starting 16-Stage Test in {rem:.1f}s...")
            else:
                self.countdown_end = 0.0
                try:
                    rid = f"live_{int(time.time())}"
                    optmod.atomic_write_text(TRIG_PATH, rid + "\n")
                    self.status_var.set(f"GO! Running 16-Stage Test ({rid})...")
                except Exception as e:
                    self.status_var.set(f"Trigger error: {e}")
        else:
            if self.poll_csv():
                self.redraw_lines()

        self.root.after(16, self.tick)


if __name__ == "__main__":
    root = tk.Tk()
    FastLiveGraph(root)
    root.mainloop()
