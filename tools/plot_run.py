import csv
import os
import shutil
import sys
import time
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

_HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(_HERE).lower() == "tools" and os.path.basename(os.path.dirname(_HERE)).lower() == "wtmouseaim":
    MOD_DIR = os.path.dirname(_HERE)
    GAME_DIR = os.path.dirname(MOD_DIR)
else:
    GAME_DIR = r"D:\SteamLibrary\steamapps\common\IL 2 Sturmovik 1946"
    MOD_DIR = os.path.join(GAME_DIR, "WTMouseAim")

RUNTIME_DIR = os.path.join(MOD_DIR, "runtime")
TRIG_PATH = os.path.join(RUNTIME_DIR, "run_test.txt")
SCORE_PATH = os.path.join(RUNTIME_DIR, "score.txt")
TRACE_PATH = os.path.join(RUNTIME_DIR, "trace.csv")
OUT_DIR = os.path.join(RUNTIME_DIR, "graphs")

def parse_score(expected_rid):
    if not os.path.exists(SCORE_PATH):
        return None
    try:
        with open(SCORE_PATH, "r", encoding="ascii") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return None
    if len(lines) < 3 or not lines[-1].startswith("RUN_ID,"):
        return None
    if lines[-1].split(",", 1)[1].strip() != expected_rid:
        return None
    return lines[1:-1]

def trigger_and_wait(label, timeout_s=60.0):
    rid = f"plot_{int(time.time())}_{label}"
    with open(TRIG_PATH, "w", encoding="ascii") as f:
        f.write(rid + "\n")
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        score = parse_score(rid)
        if score is not None:
            wall_s = time.time() - t0
            print(f"[PlotRun] Completed '{label}' in {wall_s:.2f}s wall time!", flush=True)
            for ln in score:
                print("  " + ln, flush=True)
            os.makedirs(OUT_DIR, exist_ok=True)
            dst_csv = os.path.join(OUT_DIR, f"{label}.csv")
            shutil.copy2(TRACE_PATH, dst_csv)
            return dst_csv
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for run '{label}' — is IL-2 unpaused and in flight?")

def load_trace(csv_path):
    cols = {}
    with open(csv_path, "r", encoding="ascii") as f:
        r = csv.DictReader(f)
        for k in r.fieldnames:
            cols[k] = []
        for row in r:
            for k, v in row.items():
                cols[k].append(v if k == "stage" else float(v))
    return cols

def plot_single(csv_path, png_path, title):
    d = load_trace(csv_path)
    t = d["sim_t"]
    fig, axes = plt.subplots(4, 1, figsize=(15, 11), sharex=True)
    fig.suptitle(title, fontsize=13, fontweight="bold")

    # Stage boundary markers
    boundaries = []
    prev_s = None
    for ti, st in zip(t, d["stage"]):
        if st != prev_s:
            boundaries.append((ti, st))
            prev_s = st

    # 1. Nose vs Aim Reticle Error
    ax = axes[0]
    ax.plot(t, d["tot_err"], label="Total Err (deg)", color="#1f77b4", lw=1.6)
    ax.plot(t, d["p_err"], label="Pitch Err (deg)", color="#ff7f0e", lw=1.0, alpha=0.8)
    ax.plot(t, d["y_err"], label="Yaw Err (deg)", color="#2ca02c", lw=1.0, alpha=0.8)
    ax.axhspan(-0.5, 0.5, color="#2ca02c", alpha=0.12, label="±0.5° lock")
    ax.axhline(0, color="gray", lw=0.6)
    ax.set_ylabel("Error (deg)")
    ax.set_ylim(-15, 25)
    ax.legend(loc="upper right", ncol=4, fontsize=8)
    ax.grid(True, alpha=0.3)

    # 2. Angular Rates (Wobble / Oscillation)
    ax = axes[1]
    ax.plot(t, d["p_rate"], label="Pitch Rate (deg/s)", color="#ff7f0e", lw=1.2)
    ax.plot(t, d["y_rate"], label="Yaw Rate (deg/s)", color="#2ca02c", lw=1.2)
    ax.plot(t, d["r_rate"], label="Roll Rate (deg/s)", color="#9467bd", lw=0.9, alpha=0.65)
    ax.axhline(0, color="gray", lw=0.6)
    ax.set_ylabel("Rate (deg/s)")
    ax.legend(loc="upper right", ncol=3, fontsize=8)
    ax.grid(True, alpha=0.3)

    # 3. AoA vs AOA_Crit & Bank Angle
    ax = axes[2]
    ax.plot(t, d["aoa"], label="AoA (deg)", color="#d62728", lw=1.5)
    ax.plot(t, d["aoa_crit"], label="AOA_Crit", color="#d62728", ls="--", lw=1.0, alpha=0.7)
    ax.plot(t, d["aos"], label="AoS (deg)", color="#17becf", lw=1.0)
    ax.set_ylabel("AoA / AoS (deg)")
    ax.grid(True, alpha=0.3)
    ax2 = ax.twinx()
    ax2.plot(t, d["bank_deg"], label="Bank (deg)", color="#7f7f7f", lw=1.0, alpha=0.65)
    ax2.set_ylabel("Bank (deg)", color="#555555")
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="upper right", ncol=4, fontsize=8)

    # 4. Control Deflections
    ax = axes[3]
    ax.plot(t, d["elev"], label="Elevator", color="#ff7f0e", lw=1.3)
    ax.plot(t, d["ail"], label="Aileron", color="#9467bd", lw=1.1)
    ax.plot(t, d["rud"], label="Rudder", color="#2ca02c", lw=1.1)
    ax.axhline(0, color="gray", lw=0.6)
    ax.set_ylim(-1.05, 1.05)
    ax.set_ylabel("Control [-1..1]")
    ax.set_xlabel("In-Game Sim Time (s)")
    ax.legend(loc="upper right", ncol=3, fontsize=8)
    ax.grid(True, alpha=0.3)

    for ax in axes:
        for bt, bname in boundaries:
            ax.axvline(bt, color="black", ls=":", lw=0.7, alpha=0.45)
    for bt, bname in boundaries:
        axes[0].text(bt + 0.1, 23.5, bname, fontsize=7, rotation=0, va="top", alpha=0.8)

    plt.tight_layout()
    plt.savefig(png_path, dpi=130)
    plt.close(fig)
    print(f"[PlotRun] Saved graph -> {os.path.abspath(png_path)}", flush=True)

def plot_compare(csv_a, csv_b, png_path):
    da = load_trace(csv_a)
    db = load_trace(csv_b)
    fig, axes = plt.subplots(3, 1, figsize=(15, 9), sharex=True)
    la, lb = os.path.basename(csv_a), os.path.basename(csv_b)
    fig.suptitle(f"Comparison: {la} vs {lb}", fontsize=13, fontweight="bold")

    axes[0].plot(da["sim_t"], da["tot_err"], label=f"{la} TotalErr", lw=1.5)
    axes[0].plot(db["sim_t"], db["tot_err"], label=f"{lb} TotalErr", ls="--", lw=1.4)
    axes[0].set_ylabel("Total Err (deg)"); axes[0].set_ylim(0, 25); axes[0].legend(); axes[0].grid(True, alpha=0.3)

    axes[1].plot(da["sim_t"], da["aoa"], label=f"{la} AoA", lw=1.4)
    axes[1].plot(db["sim_t"], db["aoa"], label=f"{lb} AoA", ls="--", lw=1.3)
    axes[1].set_ylabel("AoA (deg)"); axes[1].legend(); axes[1].grid(True, alpha=0.3)

    axes[2].plot(da["sim_t"], da["elev"], label=f"{la} Elev", lw=1.3)
    axes[2].plot(db["sim_t"], db["elev"], label=f"{lb} Elev", ls="--", lw=1.2)
    axes[2].set_ylabel("Elevator"); axes[2].set_xlabel("Sim Time (s)"); axes[2].legend(); axes[2].grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(png_path, dpi=130)
    plt.close(fig)
    print(f"[PlotRun] Saved comparison -> {os.path.abspath(png_path)}", flush=True)

if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--compare":
        plot_compare(sys.argv[2], sys.argv[3], os.path.join(OUT_DIR, "compare.png"))
    elif len(sys.argv) >= 3 and sys.argv[1] == "--plot":
        csv_p = sys.argv[2]
        plot_single(csv_p, csv_p.replace(".csv", ".png"), os.path.basename(csv_p))
    else:
        label = sys.argv[1] if len(sys.argv) > 1 else "run"
        csv_p = trigger_and_wait(label)
        plot_single(csv_p, os.path.join(OUT_DIR, f"{label}.png"), f"IL-2 1:1 Trace — {label}")
