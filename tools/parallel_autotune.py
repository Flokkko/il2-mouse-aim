import atexit
import ctypes
import json
import os
import queue
import re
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

BG = "#12151a"
CARD_BG = "#1d222c"
TEXT_COL = "#d7dde8"
MUTED_COL = "#8b95a5"
ACCENT = "#4fc3f7"
WARN_COL = "#ffb74d"

SLOT_NAMES = [
    "Default (Current)",
    "Slot 1 (Bf-109)",
    "Slot 2 (Spitfire)",
    "Slot 3 (Heavy/Bomber)",
    "Slot 4",
    "Slot 5",
]

LAUNCH_LOCK = threading.Lock()
ACTIVE_LAUNCHES = [0]
NEXT_WORKER_ID_PATH = os.path.join(optmod.RUNTIME_DIR, "next_worker_id.txt")
RES_BACKUP_PATH = os.path.join(optmod.RUNTIME_DIR, "conf_res_backup.json")
WORKER_RES = (640, 480)


def _patch_conf_window(width=None, height=None, fullscreen=None, draw_unfocused=None):
    conf_path = os.path.join(optmod.GAME_DIR, "conf.ini")
    if not os.path.isfile(conf_path):
        return None
    try:
        with open(conf_path, "r", encoding="latin-1", errors="ignore") as f:
            lines = f.readlines()
        in_win = False
        orig = {}
        out = []
        for ln in lines:
            s = ln.strip()
            if s.startswith("[") and s.endswith("]"):
                in_win = (s.lower() == "[window]")
                out.append(ln)
                continue
            if in_win and "=" in ln:
                k, v = ln.split("=", 1)
                kl = k.strip().lower()
                eol = "\r\n" if ln.endswith("\r\n") else "\n"
                if kl == "width":
                    orig["width"] = v.strip()
                    if width is not None:
                        ln = f"width={width}{eol}"
                elif kl == "height":
                    orig["height"] = v.strip()
                    if height is not None:
                        ln = f"height={height}{eol}"
                elif kl == "fullscreen":
                    orig["FullScreen"] = v.strip()
                    if fullscreen is not None:
                        ln = f"FullScreen={fullscreen}{eol}"
                elif kl == "drawifnotfocused":
                    orig["DrawIfNotFocused"] = v.strip()
                    if draw_unfocused is not None:
                        ln = f"DrawIfNotFocused={draw_unfocused}{eol}"
            out.append(ln)
        with open(conf_path, "w", encoding="latin-1", newline="") as f:
            f.writelines(out)
        return orig
    except Exception:
        return None


def set_worker_low_res():
    """Saves original conf.ini [window] resolution (once) and switches to 640x480 windowed for worker launch."""
    os.makedirs(optmod.RUNTIME_DIR, exist_ok=True)
    orig = _patch_conf_window(width=WORKER_RES[0], height=WORKER_RES[1], fullscreen=0, draw_unfocused=1)
    if orig and not os.path.isfile(RES_BACKUP_PATH):
        # Never overwrite backup with 640x480 if a previous backup exists
        if str(orig.get("width", "")) != str(WORKER_RES[0]) or str(orig.get("height", "")) != str(WORKER_RES[1]):
            try:
                with open(RES_BACKUP_PATH, "w", encoding="ascii") as f:
                    json.dump(orig, f)
            except Exception:
                pass


def restore_conf_res():
    """Restores original conf.ini [window] resolution from backup if present."""
    if not os.path.isfile(RES_BACKUP_PATH):
        return
    try:
        with open(RES_BACKUP_PATH, "r", encoding="ascii") as f:
            orig = json.load(f)
        _patch_conf_window(
            width=orig.get("width"),
            height=orig.get("height"),
            fullscreen=orig.get("FullScreen"),
        )
        try:
            os.remove(RES_BACKUP_PATH)
        except OSError:
            pass
    except Exception:
        pass


atexit.register(restore_conf_res)


def write_worker_mission(worker_id, plane_id):
    pid = optmod.sanitize_plane_id(plane_id)
    mis_rel = f"WTAutoTune/tune_w{worker_id}.mis"
    mis_abs = os.path.join(optmod.GAME_DIR, "Missions", "WTAutoTune", f"tune_w{worker_id}.mis")
    os.makedirs(os.path.dirname(mis_abs), exist_ok=True)
    mod = (optmod.get_active_mod_folder() or "").upper()
    if mod == "#DOF3":
        alt_m, spd_kmh = 1200.0, 125.0
    elif mod == "#TGA3":
        alt_m, spd_kmh = 1800.0, 220.0
    elif mod == "#JTW3":
        alt_m, spd_kmh = 2500.0, 440.0
    else:
        alt_m, spd_kmh = 2200.0, 340.0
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
        f"  NORMFLY 15000.0 15000.0 {alt_m:.1f} {spd_kmh:.1f} &0\r\n"
        f"  NORMFLY 35000.0 15000.0 {alt_m:.1f} {spd_kmh:.1f} &0\r\n"
        "[NStationary]\r\n"
        "[Buildings]\r\n"
        "[Bridge]\r\n"
        "[House]\r\n"
    )
    with open(mis_abs, "w", encoding="ascii", newline="") as f:
        f.write(mis_txt)
    return pid, mis_rel


def kill_pid(proc):
    if proc is None:
        return
    try:
        if proc.poll() is None:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                creationflags=0x08000000,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except Exception:
        pass


def read_worker_plane(w_dir):
    cp = os.path.join(w_dir, "current_plane.txt")
    if os.path.isfile(cp):
        try:
            with open(cp, "r", encoding="ascii", errors="ignore") as f:
                s = f.readline().strip()
            if s:
                return optmod.sanitize_plane_id(s)
        except OSError:
            pass
    return ""


def set_conf_intro(enable):
    conf_path = os.path.join(optmod.GAME_DIR, "conf.ini")
    if not os.path.isfile(conf_path):
        return
    try:
        with open(conf_path, "r", encoding="latin-1", errors="ignore") as f:
            txt = f.read()
        target = "Intro=1" if enable else "Intro=0"
        other = "Intro=0" if enable else "Intro=1"
        if other in txt:
            txt = txt.replace(other, target, 1)
            with open(conf_path, "w", encoding="latin-1", newline="") as f:
                f.write(txt)
    except Exception:
        pass


def ensure_multiple_instances():
    """Ensure MultipleInstances=1 in il2fb.ini (IL-2 Selector resets it to 0 on module switch!)."""
    ini_path = os.path.join(optmod.GAME_DIR, "il2fb.ini")
    if not os.path.isfile(ini_path):
        return
    try:
        with open(ini_path, "r", encoding="latin-1", errors="ignore") as f:
            txt = f.read()
        if "MultipleInstances=0" in txt:
            txt = txt.replace("MultipleInstances=0", "MultipleInstances=1", 1)
            with open(ini_path, "w", encoding="latin-1", newline="") as f:
                f.write(txt)
    except Exception:
        pass


def launch_worker_il2(worker_id, plane_id, w_dir, stop_event, on_log, timeout_sec=110.0):
    """
    Parallel-safe launch of one il2fb.exe worker claiming slot w<worker_id> via atomic claim_w<id>.txt!
    All workers boot simultaneously (0.35s stagger on Popen so OpenGL initializes cleanly).
    conf.ini Intro=1 and 640x480 are ref-counted via ACTIVE_LAUNCHES and restored once all launching workers finish booting.
    """
    pid, mis_rel = write_worker_mission(worker_id, plane_id)
    os.makedirs(w_dir, exist_ok=True)
    il2_exe = os.path.join(optmod.GAME_DIR, "il2fb.exe")
    claim_path = os.path.join(optmod.RUNTIME_DIR, f"claim_w{worker_id}.txt")

    if stop_event.is_set():
        return None, "stopped"

    for fn in ("current_plane.txt", "load_mission.txt", "load_mission_status.txt", "run_fast_sim.txt", "run_fast_sim_batch.txt", "batch_scores.txt", "run_test.txt", "score.txt"):
        fp = os.path.join(w_dir, fn)
        if os.path.exists(fp):
            try:
                os.remove(fp)
            except OSError:
                pass

    launch_ts = time.time()
    proc = None
    with LAUNCH_LOCK:
        if stop_event.is_set():
            return None, "stopped"
        if ACTIVE_LAUNCHES[0] == 0:
            set_worker_low_res()
            set_conf_intro(True)
        ACTIVE_LAUNCHES[0] += 1
        optmod.atomic_write_text(claim_path, f"{worker_id}\n")
        optmod.atomic_write_text(os.path.join(w_dir, "load_mission.txt"), mis_rel + "\n")
        on_log(f"[W{worker_id}] Launching il2fb.exe (640x480, parallel) -> {pid}...")
        proc = subprocess.Popen([il2_exe], cwd=optmod.GAME_DIR)
        time.sleep(0.35)  # Tiny stagger so Windows/OpenGL creates each window cleanly

    try:
        cp_path = os.path.join(w_dir, "current_plane.txt")
        while (time.time() - launch_ts) < timeout_sec:
            if stop_event.is_set():
                kill_pid(proc)
                return None, "stopped"
            if proc.poll() is not None:
                return None, f"il2fb exited early (code {proc.returncode})"
            if os.path.isfile(cp_path):
                try:
                    if os.path.getmtime(cp_path) >= launch_ts and read_worker_plane(w_dir) == pid:
                        time.sleep(0.4)
                        return proc, "OK"
                except OSError:
                    pass
            time.sleep(0.25)

        kill_pid(proc)
        return None, f"timeout launching W{worker_id} for {pid}"
    finally:
        if os.path.exists(claim_path):
            try:
                os.remove(claim_path)
            except OSError:
                pass
        with LAUNCH_LOCK:
            ACTIVE_LAUNCHES[0] = max(0, ACTIVE_LAUNCHES[0] - 1)
            if ACTIVE_LAUNCHES[0] == 0:
                set_conf_intro(False)
                restore_conf_res()


def switch_worker_mission(worker_id, plane_id, w_dir, proc, stop_event, timeout_sec=35.0):
    pid, mis_rel = write_worker_mission(worker_id, plane_id)
    st_path = os.path.join(w_dir, "load_mission_status.txt")
    lm_path = os.path.join(w_dir, "load_mission.txt")
    if os.path.exists(st_path):
        try:
            os.remove(st_path)
        except OSError:
            pass
    optmod.atomic_write_text(lm_path, mis_rel + "\n")

    t0 = time.time()
    saw_ok = False
    while (time.time() - t0) < timeout_sec:
        if stop_event.is_set():
            return False, "stopped"
        if proc is not None and proc.poll() is not None:
            return False, "process_died"
        if not saw_ok and os.path.isfile(st_path):
            try:
                st = open(st_path, "r", encoding="ascii", errors="ignore").readline().strip()
                if st.startswith("ERR"):
                    return False, st
                if st.startswith("OK"):
                    saw_ok = True
            except OSError:
                pass
        if saw_ok and read_worker_plane(w_dir) == pid:
            time.sleep(0.25)
            return True, "OK"
        time.sleep(0.1)
    return False, f"timeout switching W{worker_id} -> {pid}"


class ParallelBatchApp:
    def __init__(self, root):
        self.root = root
        self.root.title("IL-2 Mouse Aim — 6-Worker Parallel Fast-Sim Batch Tuner")
        self.root.configure(bg=BG)
        self.root.geometry("1040x860")

        self.running = False
        self.stop_event = None
        self.worker_procs = {}
        self.worker_skip_events = {}
        self.worker_stop_events = {}
        self.active_wids = set()
        self.skipped_q_indices = set()
        self.worker_cards = {}
        self.work_q = None
        self.count_lock = threading.Lock()
        self.live_evals = 30
        self.live_restart = 50
        self.live_base_params = None
        self.live_method = "TuRBO"
        self.queue_items = []
        self.series_done_count = 0
        self.planes_done_count = 0
        self.total_series = 0
        self.batch_start_ts = 0.0
        self.last_progress_ts = time.time()
        self.last_alert_ts = 0.0

        self.build_ui()
        self.refresh_queue_preview()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(500, self.watchdog_tick)

    def build_ui(self):
        top = tk.Frame(self.root, bg=CARD_BG, padx=12, pady=10, highlightbackground="#2b3342", highlightthickness=1)
        top.pack(fill=tk.X, padx=10, pady=(10, 6))

        tk.Label(
            top,
            text="MULTI-INSTANCE PARALLEL FAST-SIM BATCH TUNER (ZERO-CSV · ISOLATED WORKERS · AUTO-RESTART)",
            bg=CARD_BG, fg=WARN_COL, font=("Segoe UI", 9, "bold")
        ).pack(anchor="w")

        r1 = tk.Frame(top, bg=CARD_BG)
        r1.pack(fill=tk.X, pady=(8, 4))

        tk.Label(r1, text="Workers:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        tk.Button(
            r1, text="-", command=self.on_remove_worker,
            bg="#3b2626", fg="#ffab91", activebackground="#593636", activeforeground="#ffffff",
            relief=tk.FLAT, width=2, font=("Consolas", 9, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT, padx=(0, 2))
        self.workers_var = tk.StringVar(value="6")
        tk.Entry(r1, textvariable=self.workers_var, width=3, bg="#0f131a", fg="#ffffff",
                 insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold"), justify="center").pack(side=tk.LEFT, padx=(0, 2))
        tk.Button(
            r1, text="+", command=self.on_add_worker,
            bg="#1e462a", fg="#a5d6a7", activebackground="#2b663d", activeforeground="#ffffff",
            relief=tk.FLAT, width=2, font=("Consolas", 9, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Start Preset:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        self.slot_var = tk.StringVar(value=SLOT_NAMES[1])
        sm = tk.OptionMenu(r1, self.slot_var, *SLOT_NAMES)
        sm.config(bg="#1e3148", fg="#ffffff", activebackground="#2b4563", activeforeground="#ffffff",
                  highlightthickness=0, relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2)
        sm["menu"].config(bg="#1e3148", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff")
        sm.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Method:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        self.method_var = tk.StringVar(value="TuRBO")
        mm = tk.OptionMenu(r1, self.method_var, "TuRBO", "CMA-ES")
        mm.config(bg="#26384d", fg="#ffffff", activebackground="#354f6b", activeforeground="#ffffff",
                  highlightthickness=0, relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2)
        mm["menu"].config(bg="#26384d", fg="#ffffff", activebackground="#354f6b", activeforeground="#ffffff")
        mm.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Evals/Series:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        self.evals_var = tk.StringVar(value="30")
        self.evals_var.trace_add("write", self.on_evals_changed)
        tk.Entry(r1, textvariable=self.evals_var, width=4, bg="#0f131a", fg="#ffffff",
                 insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold"), justify="center").pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(r1, text="Restart/Worker:", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        self.restart_var = tk.StringVar(value="50")
        tk.Entry(r1, textvariable=self.restart_var, width=4, bg="#0f131a", fg="#ffffff",
                 insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold"), justify="center").pack(side=tk.LEFT, padx=(0, 10))

        self.fill_sib_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            r1, text="Auto-fill siblings", variable=self.fill_sib_var,
            bg=CARD_BG, fg=TEXT_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=TEXT_COL, font=("Segoe UI", 8)
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.include_existing_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            r1, text="Include existing .ini", variable=self.include_existing_var,
            command=self.refresh_queue_preview,
            bg=CARD_BG, fg=WARN_COL, selectcolor="#12151a",
            activebackground=CARD_BG, activeforeground=WARN_COL, font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)

        r2 = tk.Frame(top, bg=CARD_BG)
        r2.pack(fill=tk.X, pady=(4, 4))
        tk.Label(r2, text="Filter (optional):", bg=CARD_BG, fg=TEXT_COL, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 6))
        self.flt_var = tk.StringVar(value="")
        tk.Entry(r2, textvariable=self.flt_var, bg="#0f131a", fg="#ffffff",
                 insertbackground="#ffffff", relief=tk.FLAT, font=("Consolas", 9, "bold")).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8), ipady=2)

        tk.Button(
            r2, text="Refresh Queue", command=self.refresh_queue_preview,
            bg="#263849", fg="#ffffff", activebackground="#365068", activeforeground="#ffffff",
            relief=tk.FLAT, padx=10, pady=4, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.start_btn = tk.Button(
            r2, text="Start 6-Worker Batch", command=self.on_toggle_start,
            bg="#1e5631", fg="#ffffff", activebackground="#2b7a46", activeforeground="#ffffff",
            relief=tk.FLAT, padx=14, pady=4, font=("Segoe UI", 9, "bold"), cursor="hand2"
        )
        self.start_btn.pack(side=tk.LEFT)

        self.global_var = tk.StringVar(value="")
        tk.Label(top, textvariable=self.global_var, bg="#121822", fg="#81c784",
                 font=("Consolas", 9, "bold"), padx=8, pady=4, anchor="w").pack(fill=tk.X, pady=(6, 0))

        # Worker cards container (2 columns x 3 rows so 6 workers fit compactly above the Queue List!)
        self.cards_frame = tk.Frame(self.root, bg=BG)
        self.cards_frame.pack(fill=tk.X, padx=10, pady=(0, 6))
        self.rebuild_worker_cards(6)

        # Live Highlighted Untuned Series Queue List
        q_card = tk.Frame(self.root, bg=CARD_BG, padx=10, pady=8, highlightbackground="#2b3342", highlightthickness=1)
        q_card.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))
        q_hdr = tk.Frame(q_card, bg=CARD_BG)
        q_hdr.pack(fill=tk.X, pady=(0, 4))
        tk.Label(
            q_hdr,
            text="SERIES QUEUE (green = tuned · light green = active worker [W# eval/30] · amber = skipped)",
            bg=CARD_BG, fg=ACCENT, font=("Segoe UI", 8, "bold")
        ).pack(side=tk.LEFT)
        tk.Button(
            q_hdr, text="Skip Selected", command=self.on_skip_selected_queue,
            bg="#4a3818", fg="#ffd580", activebackground="#664d22", activeforeground="#ffffff",
            relief=tk.FLAT, padx=8, pady=1, font=("Segoe UI", 8, "bold"), cursor="hand2"
        ).pack(side=tk.RIGHT)

        qw = tk.Frame(q_card, bg="#0f131a", highlightbackground="#263244", highlightthickness=1)
        qw.pack(fill=tk.BOTH, expand=True)
        qsb = tk.Scrollbar(qw, orient="vertical")
        self.q_lb = tk.Listbox(
            qw, bg="#0f131a", fg=TEXT_COL, selectbackground="#243b55", selectforeground="#ffffff",
            selectmode=tk.EXTENDED, activestyle="none", highlightthickness=0, relief=tk.FLAT, font=("Consolas", 9), yscrollcommand=qsb.set
        )
        qsb.config(command=self.q_lb.yview)
        self.q_lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        qsb.pack(side=tk.RIGHT, fill=tk.Y)

        # Compact Live Activity Log at bottom
        log_card = tk.Frame(self.root, bg=CARD_BG, padx=10, pady=6, highlightbackground="#2b3342", highlightthickness=1)
        log_card.pack(fill=tk.X, padx=10, pady=(0, 10))
        tk.Label(log_card, text="LIVE WORKER LOG", bg=CARD_BG, fg=MUTED_COL, font=("Segoe UI", 7, "bold")).pack(anchor="w", pady=(0, 2))

        lw = tk.Frame(log_card, bg="#0f131a", highlightbackground="#263244", highlightthickness=1)
        lw.pack(fill=tk.X)
        sb = tk.Scrollbar(lw, orient="vertical")
        self.log_box = tk.Listbox(
            lw, height=5, bg="#0f131a", fg=TEXT_COL, selectbackground="#243b55", selectforeground="#ffffff",
            activestyle="none", highlightthickness=0, relief=tk.FLAT, font=("Consolas", 8), yscrollcommand=sb.set
        )
        sb.config(command=self.log_box.yview)
        self.log_box.pack(side=tk.LEFT, fill=tk.X, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _add_worker_card(self, wid):
        if wid in self.worker_cards:
            return
        c = tk.Frame(self.cards_frame, bg=CARD_BG, padx=7, pady=4, highlightbackground="#2b3342", highlightthickness=1)
        hdr = tk.Frame(c, bg=CARD_BG)
        hdr.pack(fill=tk.X)
        st_var = tk.StringVar(value=f"W{wid}: Idle")
        tk.Label(hdr, textvariable=st_var, bg=CARD_BG, fg="#cfe8ff", font=("Consolas", 8, "bold"), anchor="w").pack(side=tk.LEFT, fill=tk.X, expand=True)
        cnt_var = tk.StringVar(value="0")
        tk.Button(
            hdr, text="Skip", command=lambda idx=wid: self.on_skip_worker(idx),
            bg="#4a3818", fg="#ffd580", activebackground="#664d22", activeforeground="#ffffff",
            relief=tk.FLAT, padx=5, pady=0, font=("Segoe UI", 7, "bold"), cursor="hand2"
        ).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Label(hdr, textvariable=cnt_var, bg=CARD_BG, fg="#81c784", font=("Consolas", 8, "bold")).pack(side=tk.RIGHT)

        cv = tk.Canvas(c, bg="#0f131a", height=16, highlightthickness=1, highlightbackground="#263244")
        cv.pack(fill=tk.X, pady=(2, 0))
        card = {"frame": c, "status": st_var, "count": cnt_var, "canvas": cv, "done": 0, "total": self.live_evals, "label": "Idle", "tuned": 0}
        cv.bind("<Configure>", lambda ev, idx=wid: self.draw_worker_bar(idx, ev.width))
        self.worker_cards[wid] = card
        self._relayout_worker_cards()

    def _remove_worker_card(self, wid):
        card = self.worker_cards.pop(wid, None)
        if card is not None:
            try:
                card["frame"].destroy()
            except Exception:
                pass
            self._relayout_worker_cards()

    def _relayout_worker_cards(self):
        wids = sorted(self.worker_cards.keys())
        cols = 4 if len(wids) > 10 else (3 if len(wids) > 6 else (2 if len(wids) > 1 else 1))
        for c_i in range(4):
            self.cards_frame.columnconfigure(c_i, weight=(1 if c_i < cols else 0), uniform=("wcol" if c_i < cols else ""))
        for pos, wid in enumerate(wids):
            r_i, c_i = divmod(pos, cols)
            self.worker_cards[wid]["frame"].grid(row=r_i, column=c_i, sticky="ew", padx=(0 if c_i == 0 else 4, 0), pady=2)

    def rebuild_worker_cards(self, n):
        for w in self.cards_frame.winfo_children():
            w.destroy()
        self.worker_cards = {}
        for i in range(n):
            self._add_worker_card(i)

    def draw_worker_bar(self, idx, width=None):
        if idx not in self.worker_cards:
            return
        card = self.worker_cards[idx]
        cv = card["canvas"]
        w = max(120, width if width is not None else cv.winfo_width())
        h = 18
        cv.delete("all")
        tot = max(1, int(card["total"]))
        done = max(0, min(tot, int(card["done"])))
        pad = 3
        gap = 2 if tot <= 45 else 1
        avail = max(20, w - pad * 2 - gap * (tot - 1))
        sw = avail / float(tot)
        for i in range(tot):
            x0 = pad + i * (sw + gap)
            x1 = x0 + sw
            if i < done:
                fill_c, out_c = "#43a047", "#66bb6a"
            elif i == done and self.running and done < tot:
                fill_c, out_c = "#9e6b1e", "#ffb74d"
            else:
                fill_c, out_c = "#1a212d", "#263244"
            cv.create_rectangle(x0, 2, x1, h - 2, fill=fill_c, outline=out_c, width=1)
        cv.create_text(w / 2.0, h / 2.0, text=card["label"], fill="#ffffff", font=("Consolas", 8, "bold"))

    def log(self, msg):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        def _u():
            self.log_box.insert("end", line)
            if self.log_box.size() > 600:
                self.log_box.delete(0, 100)
            self.log_box.see("end")
        self.root.after(0, _u)

    @staticmethod
    def fmt_dur(sec):
        if sec is None or sec < 0 or sec > 359999:
            return "--"
        s = int(round(sec))
        h, m, r = s // 3600, (s % 3600) // 60, s % 60
        if h > 0:
            return f"{h}h {m:02d}m {r:02d}s"
        if m > 0:
            return f"{m}m {r:02d}s"
        return f"{r}s"

    def format_queue_row(self, idx_1, item, status_tag="", extra=""):
        preview = ", ".join(item["targets"][:4])
        if len(item["targets"]) > 4:
            preview += f" (+{len(item['targets']) - 4})"
        return f"{idx_1:3d}. [{status_tag:^9}] {item['series']:<18} rep={item['rep']:<18} ({len(item['targets']):2d}) -> {preview}{extra}"

    def update_queue_row(self, idx_1, status_tag, fg_col, bg_col, extra="", see=False):
        def _u():
            pos = idx_1 - 1
            if pos < 0 or pos >= len(self.queue_items):
                return
            try:
                yview = self.q_lb.yview()
                self.q_lb.delete(pos)
                self.q_lb.insert(pos, self.format_queue_row(idx_1, self.queue_items[pos], status_tag, extra))
                self.q_lb.itemconfig(pos, fg=fg_col, bg=bg_col)
                self.q_lb.yview_moveto(yview[0])
                if see:
                    self.q_lb.see(pos)
            except Exception:
                pass
        self.root.after(0, _u)

    def on_evals_changed(self, *_):
        try:
            v = int(self.evals_var.get().strip())
        except Exception:
            return
        if 4 <= v <= 500 and v != self.live_evals:
            self.live_evals = v
            if self.running:
                self.log(f"[Live] Evals/Series updated to {v} (applies to each worker's next plane).")

    def on_add_worker(self):
        if not self.running:
            try:
                cur = int(self.workers_var.get().strip())
            except Exception:
                cur = 6
            nxt = min(16, max(1, cur + 1))
            self.workers_var.set(str(nxt))
            self.rebuild_worker_cards(nxt)
            return
        with self.count_lock:
            free_wids = [i for i in range(16) if i not in self.active_wids]
            if not free_wids:
                self.log("Max 16 workers already running.")
                return
            wid = free_wids[0]
            self.active_wids.add(wid)
            self.worker_stop_events[wid] = threading.Event()
            self.worker_skip_events[wid] = threading.Event()
            new_cnt = len(self.active_wids)
        self.workers_var.set(str(new_cnt))
        self._add_worker_card(wid)
        self.log(f"[Live] + Added Worker W{wid} ({new_cnt} active workers).")
        threading.Thread(target=self._run_worker_loop, args=(wid,), daemon=True).start()

    def on_remove_worker(self):
        if not self.running:
            try:
                cur = int(self.workers_var.get().strip())
            except Exception:
                cur = 6
            nxt = max(1, min(16, cur - 1))
            self.workers_var.set(str(nxt))
            self.rebuild_worker_cards(nxt)
            return
        with self.count_lock:
            if len(self.active_wids) <= 1:
                self.log("At least 1 worker must remain (use Stop & Close Workers to stop all).")
                return
            wid = max(self.active_wids)
            ev = self.worker_stop_events.get(wid)
            if ev is not None:
                ev.set()
        self.log(f"[Live] - Stopping Worker W{wid} (its current plane will return to queue if unfinished)...")

    def on_skip_worker(self, wid):
        ev = self.worker_skip_events.get(wid)
        if self.running and ev is not None:
            ev.set()
            self.log(f"[W{wid}] Skip requested — aborting current plane & moving to next...")

    def on_skip_selected_queue(self):
        sel = list(self.q_lb.curselection())
        if not sel:
            return
        for pos in sel:
            q_idx = pos + 1
            self.skipped_q_indices.add(q_idx)
            self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
        self.log(f"Marked {len(sel)} selected series as SKIP.")

    def refresh_queue_preview(self):
        self.skipped_q_indices = set()
        try:
            min_ev = max(1, int(self.evals_var.get().strip()))
        except Exception:
            min_ev = 30
        tq, fq, st = optmod.build_autotune_queue(
            active_module_only=True,
            filter_text=self.flt_var.get(),
            min_evals=min_ev,
            include_existing=self.include_existing_var.get(),
        )
        self.preview_tq = tq
        self.preview_fq = fq
        self.queue_items = list(tq)
        self.q_lb.delete(0, "end")
        for idx, item in enumerate(tq, start=1):
            self.q_lb.insert("end", self.format_queue_row(idx, item))
        self.global_var.set(
            f"Module: {st['active_mod']}  |  Untuned Queue: {st['tune_series']} series ({st['tune_planes']} planes)  |  "
            f"Sibling Auto-Fill: {st['fill_planes']} plane(s)  |  Ready"
        )

    def update_global_eta(self):
        elapsed = max(0.1, time.time() - self.batch_start_ts)
        done = self.series_done_count
        tot = max(1, self.total_series)
        rem = max(0, tot - done)
        if done > 0:
            rate = done / elapsed
            eta = rem / max(1e-6, rate)
            rate_s = f"{rate * 60.0:.1f} series/min"
        else:
            eta = None
            rate_s = "starting..."
        self.global_var.set(
            f"Done: {done}/{tot} series ({self.planes_done_count} planes)  |  "
            f"Rate: {rate_s}  |  ETA: {self.fmt_dur(eta)}  |  Elapsed: {self.fmt_dur(elapsed)}"
        )

    def on_toggle_start(self):
        if self.running:
            self.stop_event.set()
            self.start_btn.config(text="Stopping...", bg="#5c2828")
            self.log("Stopping all workers after current eval & closing worker IL-2 instances...")
            return

        try:
            n_workers = max(1, min(16, int(self.workers_var.get().strip())))
        except ValueError:
            n_workers = 6
            self.workers_var.set("6")
        try:
            ev_n = max(4, min(500, int(self.evals_var.get().strip())))
        except ValueError:
            ev_n = 30
            self.evals_var.set("30")
        try:
            rst_n = max(0, int(self.restart_var.get().strip()))
        except ValueError:
            rst_n = 50
            self.restart_var.set("50")

        self.refresh_queue_preview()
        tq = list(self.preview_tq)
        fq = list(self.preview_fq)
        if not tq and not (self.fill_sib_var.get() and fq):
            self.log("Nothing to tune — all matching aircraft series already have .ini files!")
            return

        ensure_multiple_instances()
        self.live_evals = ev_n
        self.live_restart = rst_n
        self.live_base_params = optmod.load_preset_slot_params(self.slot_var.get())
        self.live_method = self.method_var.get()
        self.rebuild_worker_cards(n_workers)
        self.running = True
        self.stop_event = threading.Event()
        self.worker_procs = {}
        self.worker_stop_events = {i: threading.Event() for i in range(n_workers)}
        self.worker_skip_events = {i: threading.Event() for i in range(n_workers)}
        self.active_wids = set(range(n_workers))
        self.series_done_count = 0
        self.planes_done_count = 0
        self.total_series = len(tq)
        self.batch_start_ts = time.time()
        self.last_progress_ts = time.time()
        self.last_alert_ts = 0.0
        self.start_btn.config(text="Stop & Close Workers", bg="#7a2626", activebackground="#9e3333")

        do_fill = self.fill_sib_var.get()

        # Optional sibling auto-fill before workers start
        if do_fill and fq:
            filled = 0
            for item in fq:
                src_path = optmod.plane_ini_path(item["source"])
                src_p = optmod.read_gains_ini(src_path)
                src_ev = optmod.read_ini_evals(src_path, default_existing=30)
                bp = optmod.plane_best_path(item["source"])
                src_bp = optmod.read_gains_ini(bp) if os.path.isfile(bp) else None
                filled += len(optmod.bulk_write_plane_gains(src_p, item["targets"], best_params=src_bp, tuned_evals=src_ev))
            if filled > 0:
                self.log(f"Auto-filled {filled} missing sibling .ini file(s) from already-tuned series.")

        self.work_q = queue.Queue()
        for q_idx, item in enumerate(tq, start=1):
            self.work_q.put((q_idx, item))

        for wid in range(n_workers):
            threading.Thread(target=self._run_worker_loop, args=(wid,), daemon=True).start()

    def _run_worker_loop(self, wid):
        w_dir = os.path.join(optmod.RUNTIME_DIR, f"w{wid}")
        os.makedirs(w_dir, exist_ok=True)
        proc = None
        since_restart = 0
        skip_ev = self.worker_skip_events[wid]
        w_stop_ev = self.worker_stop_events[wid]
        base_params = self.live_base_params
        chosen_method = self.live_method
        rst_n = self.live_restart

        class _WorkerStop:
            def is_set(self_inner):
                return self.stop_event.is_set() or w_stop_ev.is_set() or skip_ev.is_set()

        w_stop = _WorkerStop()

        def _set_card(status_txt, done_ev=None, label_txt=None, tot_ev=None):
            def _u():
                card = self.worker_cards.get(wid)
                if card is not None:
                    card["status"].set(f"W{wid} (PID {proc.pid if proc else '-'}): {status_txt}")
                    if done_ev is not None:
                        card["done"] = done_ev
                    if tot_ev is not None:
                        card["total"] = tot_ev
                    if label_txt is not None:
                        card["label"] = label_txt
                    self.draw_worker_bar(wid)
            self.root.after(0, _u)

        removed_by_user = False
        try:
            while not self.stop_event.is_set() and not w_stop_ev.is_set():
                skip_ev.clear()
                try:
                    q_idx, item = self.work_q.get_nowait()
                except queue.Empty:
                    break

                if q_idx in self.skipped_q_indices:
                    continue

                ev_n = max(4, min(500, int(self.live_evals)))
                skey = item["series"]
                rep = item["rep"]
                targets = item["targets"]
                rep_ini = optmod.plane_ini_path(rep)
                had_prev_ini = os.path.isfile(rep_ini) and optmod.read_ini_evals(rep_ini, default_existing=30) >= ev_n
                if not had_prev_ini:
                    optmod.write_gains_ini(base_params, rep_ini, tuned_evals=0)
                self.update_queue_row(q_idx, f"W{wid} LOAD", "#fff59d", "#2b2514", see=True)

                def _requeue_if_removed():
                    if w_stop_ev.is_set() and not self.stop_event.is_set():
                        if not had_prev_ini:
                            try: os.remove(rep_ini)
                            except OSError: pass
                        self.work_q.put((q_idx, item))
                        self.update_queue_row(q_idx, "", TEXT_COL, "#0f131a")
                        return True
                    return False

                need_launch = (proc is None) or (proc.poll() is not None) or (rst_n > 0 and since_restart >= rst_n)
                if need_launch:
                    if proc is not None:
                        _set_card(f"Restarting IL-2 after {since_restart} planes...", 0, "Restarting IL-2...", ev_n)
                        kill_pid(proc)
                        proc = None
                        time.sleep(1.0)
                    _set_card(f"Launching IL-2 -> {rep} ({skey})...", 0, f"Launching {rep}...", ev_n)
                    proc, reason = launch_worker_il2(wid, rep, w_dir, w_stop, self.log)
                    self.worker_procs[wid] = proc
                    if proc is None:
                        if _requeue_if_removed():
                            removed_by_user = True
                            break
                        if skip_ev.is_set():
                            skip_ev.clear()
                            self.log(f"[W{wid}] SKIP {skey} ({rep}): skipped by user")
                            self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
                            if not had_prev_ini:
                                try: os.remove(rep_ini)
                                except OSError: pass
                            continue
                        if reason != "stopped":
                            self.log(f"[W{wid}] SKIP {skey} ({rep}): {reason}")
                            self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
                            if not had_prev_ini:
                                try: os.remove(rep_ini)
                                except OSError: pass
                        continue
                    since_restart = 0
                else:
                    _set_card(f"Switching -> {rep} ({skey})...", 0, f"Loading {rep}...", ev_n)
                    ok, reason = switch_worker_mission(wid, rep, w_dir, proc, w_stop)
                    if not ok:
                        if self.stop_event.is_set():
                            break
                        if _requeue_if_removed():
                            removed_by_user = True
                            break
                        if skip_ev.is_set():
                            skip_ev.clear()
                            self.log(f"[W{wid}] SKIP {skey} ({rep}): skipped by user")
                            self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
                            if not had_prev_ini:
                                try: os.remove(rep_ini)
                                except OSError: pass
                            continue
                        kill_pid(proc)
                        proc = None
                        proc, reason = launch_worker_il2(wid, rep, w_dir, w_stop, self.log)
                        self.worker_procs[wid] = proc
                        if proc is None:
                            if _requeue_if_removed():
                                removed_by_user = True
                                break
                            if skip_ev.is_set():
                                skip_ev.clear()
                                self.log(f"[W{wid}] SKIP {skey} ({rep}): skipped by user")
                                self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
                                if not had_prev_ini:
                                    try: os.remove(rep_ini)
                                    except OSError: pass
                                continue
                            if reason != "stopped":
                                self.log(f"[W{wid}] SKIP {skey} ({rep}): {reason}")
                                self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
                                if not had_prev_ini:
                                    try: os.remove(rep_ini)
                                    except OSError: pass
                            continue
                        since_restart = 0

                since_restart += 1
                self.last_progress_ts = time.time()

                def _on_ev_start(ev_i, ev_tot, _p):
                    self.last_progress_ts = time.time()
                    _set_card(f"Tuning {rep} ({skey})", ev_i - 1, f"{rep} — {ev_i - 1}/{ev_tot}", ev_tot)
                    self.update_queue_row(q_idx, f"W{wid} {ev_i - 1}/{ev_tot}", "#a5d6a7", "#172d20")

                def _on_ev_done(ev_i, ev_tot, cost, best_c, _bc, _bd, _bbd, _p, _ib):
                    self.last_progress_ts = time.time()
                    _set_card(f"Tuning {rep} ({skey}) | Best: {best_c:.2f}", ev_i, f"{rep} — {ev_i}/{ev_tot} (Best {best_c:.2f})", ev_tot)
                    self.update_queue_row(q_idx, f"W{wid} {ev_i}/{ev_tot}", "#a5d6a7", "#172d20")

                def _respawn_dead(dead_pid):
                    nonlocal proc, since_restart
                    ok_r, _ = switch_worker_mission(wid, dead_pid, w_dir, proc, w_stop)
                    if not ok_r and not w_stop.is_set():
                        kill_pid(proc)
                        proc, _ = launch_worker_il2(wid, dead_pid, w_dir, w_stop, self.log)
                        self.worker_procs[wid] = proc
                        since_restart = 0

                opt = optmod.BlackBoxOptimizer(
                    base_params=base_params,
                    plane_id=rep,
                    scope_name="Full (22p)",
                    method=chosen_method,
                    max_evals=ev_n,
                    timeout_sec=25.0,
                    initial_delay_sec=0.0,
                    stop_event=w_stop,
                    on_eval_start=_on_ev_start,
                    on_eval_done=_on_ev_done,
                    on_crash_respawn=_respawn_dead,
                    fast_sim=True,
                    runtime_dir=w_dir,
                )
                best_p, best_c, _ = opt.run()

                if w_stop_ev.is_set() and not self.stop_event.is_set():
                    if opt.eval_count < ev_n:
                        _requeue_if_removed()
                    else:
                        optmod.bulk_write_plane_gains(best_p, targets, best_params=best_p, tuned_evals=opt.eval_count)
                    removed_by_user = True
                    break

                if skip_ev.is_set() and not self.stop_event.is_set():
                    skip_ev.clear()
                    self.log(f"[W{wid}] SKIP {skey} ({rep}): skipped by user (eval {opt.eval_count}/{ev_n})")
                    self.update_queue_row(q_idx, "SKIP", "#ffb74d", "#332214")
                    if not had_prev_ini:
                        try: os.remove(rep_ini)
                        except OSError: pass
                    continue

                if self.stop_event.is_set() and opt.eval_count < 3:
                    if not had_prev_ini:
                        try: os.remove(rep_ini)
                        except OSError: pass
                    break

                written = optmod.bulk_write_plane_gains(best_p, targets, best_params=best_p, tuned_evals=opt.eval_count)
                with self.count_lock:
                    self.series_done_count += 1
                    self.planes_done_count += len(written)
                self.last_progress_ts = time.time()
                self.log(f"[W{wid}] ✓ {skey} ({rep}) Best={best_c:.2f} -> saved {len(written)} plane(s)")
                self.update_queue_row(q_idx, f"✓{opt.eval_count}/{ev_n}", "#66bb6a", "#13331e", f"  [W{wid} Best: {best_c:.2f}]")

                def _mark_card():
                    card = self.worker_cards.get(wid)
                    if card is not None:
                        card["tuned"] += 1
                        card["count"].set(f"Tuned: {card['tuned']}")
                    self.update_global_eta()
                self.root.after(0, _mark_card)
                _set_card(f"✓ {skey} done (Best {best_c:.2f})", opt.eval_count, f"✓ {rep} — {opt.eval_count}/{ev_n} (Best {best_c:.2f})", ev_n)
        finally:
            kill_pid(proc)
            self.worker_procs.pop(wid, None)
            with self.count_lock:
                self.active_wids.discard(wid)
                rem_workers = len(self.active_wids)
                all_done = (rem_workers <= 0)
            if removed_by_user:
                def _rm_ui():
                    self._remove_worker_card(wid)
                    self.workers_var.set(str(max(1, rem_workers)))
                self.root.after(0, _rm_ui)
            else:
                _set_card("Stopped / Done", None, "Done")
            if all_done:
                def _finish():
                    self.running = False
                    cnt = max(1, len(self.worker_cards))
                    self.start_btn.config(text=f"Start {cnt}-Worker Batch", bg="#1e5631", activebackground="#2b7a46")
                    self.update_global_eta()
                    self.log(f"ALL WORKERS FINISHED! Tuned {self.series_done_count} series ({self.planes_done_count} planes).")
                self.root.after(0, _finish)

    def watchdog_tick(self):
        if self.running:
            now_t = time.time()
            self.update_global_eta()
            if (now_t - self.last_progress_ts) >= 90.0 and (now_t - self.last_alert_ts) >= 120.0:
                self.last_alert_ts = now_t
                self.log("⚠ No worker progress for 90s — check IL-2 worker windows!")
                try:
                    if winsound is not None:
                        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                except Exception:
                    pass
        self.root.after(1000, self.watchdog_tick)

    def on_close(self):
        if self.stop_event is not None:
            self.stop_event.set()
        for p in list(self.worker_procs.values()):
            kill_pid(p)
        restore_conf_res()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    ParallelBatchApp(root)
    root.mainloop()
