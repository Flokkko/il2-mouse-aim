import os
import time
import optimize_gains as o


def run_fast(write_trace):
    rid = f"bench_{'csv' if write_trace else 'nocsv'}_{int(time.time() * 1000)}"
    t0 = time.time()
    o.atomic_write_text(o.FAST_TRIG_PATH, f"{rid}|0|{write_trace}\n")
    while time.time() - t0 < 20.0:
        sc = o.parse_score_file(o.SCORE_PATH, expected_run_id=rid)
        if sc is not None:
            wall_ms = (time.time() - t0) * 1000.0
            java_ms = open(o.FAST_SIM_MS_PATH).read().strip() if os.path.isfile(o.FAST_SIM_MS_PATH) else "?"
            py_cost, py_bd = (None, None)
            if write_trace:
                time.sleep(0.03)
                py_cost, py_bd = o.evaluate_trace_cost(o.TRACE_PATH, o.SCORE_PATH, expected_run_id=rid, scope_name="Full (22p)")
            return wall_ms, java_ms, sc["fast_cost"], sc["fast_bd"], py_cost, py_bd
        time.sleep(0.005)
    raise RuntimeError("Timed out waiting for WTFastSim")


def main():
    pid = o.get_current_plane_id()
    print(f"Benchmarking zero-CSV WTFastSim on [{pid}]...")

    # 1. Verify exact 1:1 agreement between Java FAST_COST and Python evaluate_trace_cost()
    w1, j1, jc, jbd, pc, pbd = run_fast(1)
    print(f"\n[1:1 Cost Verification (writeTrace=1)] wall={w1:.1f}ms, java={j1}ms")
    print(f"  Java   FAST_COST: {jc:.3f} | {jbd}")
    print(f"  Python CSV cost : {pc:.3f} | {pbd}")
    print(f"  Absolute diff   : {abs(jc - pc):.4f}")

    # 2. Benchmark 10 consecutive zero-CSV evals!
    t_b0 = time.time()
    java_times = []
    for i in range(10):
        w, j, c, _, _, _ = run_fast(0)
        java_times.append(float(j))
    tot_10 = time.time() - t_b0
    print(f"\n[Zero-CSV Speed Benchmark (10 evals)]")
    print(f"  10 evals total wall : {tot_10:.3f}s ({tot_10 * 100.0:.1f} ms/eval)")
    print(f"  Avg Java eval time  : {sum(java_times)/len(java_times):.1f} ms")
    print(f"  Est. 30 evals/plane : {tot_10 * 3.0:.2f}s!")


if __name__ == "__main__":
    main()
