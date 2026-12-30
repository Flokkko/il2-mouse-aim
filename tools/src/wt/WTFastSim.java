package wt;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.PrintWriter;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;

import com.maddox.JGP.Point3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.engine.Actor;
import com.maddox.il2.engine.Orient;
import com.maddox.il2.fm.FlightModelMain;

/**
 * Standalone In-Process Headless Fast-Sim Runner (Java 1.3.1 compatible).
 *
 * Triggered by WTMouseAim/runtime/run_fast_sim.txt containing:
 *   <runId>|<scopeMode>|<writeTrace>
 *   where scopeMode: 0=full/core, 1=yaw, 2=pitch, 3=roll; writeTrace: 0=no CSV (fastest), 1=write trace.csv.
 *
 * Computes the exact 6-term black-box physics cost directly in Java memory (~20-45 ms per full 55.5s eval).
 */
public class WTFastSim {
    private static final float SIM_DT = 0.030f;
    private static final double SETTLE_LEAD_SEC = 0.80;
    private static final int NUM_STAGES = 16;

    private static final String[] STAGE_NAMES = new String[] {
        "01_FinePitchUp5",
        "02_FinePitchDn5",
        "03_FineRight6",
        "04_FineLeft6",
        "05_PitchUp18",
        "06_PitchDn18",
        "07_LevelRecov",
        "08_DiagR30_Dn12",
        "09_DiagL30_Up12",
        "10_DiagL30_Dn12",
        "11_DiagR30_Up10",
        "12_HardRight45",
        "13_HardLeft45",
        "14_SustRight90",
        "15_SustLeft90",
        "16_FineSettle"
    };
    private static final double[] STAGE_END_SEC = new double[] {
        2.4, 5.0, 7.6, 10.2, 13.2, 16.4, 19.2, 22.8,
        26.6, 30.2, 34.0, 37.8, 41.6, 46.8, 52.2, 54.7
    };
    private static final double[] STAGE_DAZ_DEG = new double[] {
        0.0, 0.0, -6.0, 0.0, 0.0, 0.0, 0.0, -30.0,
        0.0, 30.0, 0.0, -45.0, 0.0, -90.0, 0.0, -4.0
    };
    private static final double[] STAGE_DPITCH_DEG = new double[] {
        5.0, -5.0, 0.0, 0.0, 18.0, -18.0, 0.0, -12.0,
        12.0, -12.0, 10.0, 0.0, 0.0, 0.0, 0.0, 2.0
    };

    private static long lastPollMs = 0L;
    private static boolean reflectDone = false;
    private static Method fmSetM = null;
    private static Constructor vec3fCtor = null;
    private static Field fmActorField = null;
    private static Method posSetAbsM = null;

    private static FlightModelMain lastFm = null;
    private static double anchorX = 0.0;
    private static double anchorY = 0.0;
    private static boolean hasAnchor = false;

    public static boolean pollAndRun(FlightModelMain fm, WTInstructor inst, WTConfig cfg) {
        if (fm == null || inst == null || cfg == null) return false;
        long now = System.currentTimeMillis();
        if ((now - lastPollMs) < 5L) return false;
        lastPollMs = now;

        // 1. Check batched CMA-ES generation trigger first (zero per-eval IPC/render overhead!)
        File bTrig = new File(WTMouseAim.runtimeFile("run_fast_sim_batch.txt"));
        if (bTrig.exists() && bTrig.length() > 0L) {
            runBatchFile(fm, inst, cfg, bTrig);
            return true;
        }

        // 2. Single-eval trigger (used by baseline eval, compare_fast_sim.py, and single-eval callers)
        File trig = new File(WTMouseAim.runtimeFile("run_fast_sim.txt"));
        if (!trig.exists() || trig.length() == 0L) return false;

        String raw = readTrim(trig);
        try { trig.delete(); } catch (Throwable ignore) {}
        if (raw == null || raw.length() == 0) return false;

        String runId = raw;
        int scopeMode = 0; // 0=full/core, 1=yaw, 2=pitch, 3=roll
        boolean writeTrace = false;
        int p1 = raw.indexOf('|');
        if (p1 > 0) {
            runId = raw.substring(0, p1);
            int p2 = raw.indexOf('|', p1 + 1);
            if (p2 > p1) {
                try { scopeMode = Integer.parseInt(raw.substring(p1 + 1, p2)); } catch (Throwable ignore) {}
                writeTrace = "1".equals(raw.substring(p2 + 1).trim());
            } else {
                try { scopeMode = Integer.parseInt(raw.substring(p1 + 1)); } catch (Throwable ignore) {}
            }
        }

        inst.reloadGains();
        runHeadlessEval(fm, inst, cfg, runId, scopeMode, writeTrace, null, null);
        return true;
    }

    private static void runBatchFile(FlightModelMain fm, WTInstructor inst, WTConfig cfg, File bTrig) {
        long tBatch0 = System.currentTimeMillis();
        java.util.ArrayList lines = new java.util.ArrayList();
        BufferedReader br = null;
        try {
            br = new BufferedReader(new FileReader(bTrig));
            String ln;
            while ((ln = br.readLine()) != null) {
                ln = ln.trim();
                if (ln.length() > 0) lines.add(ln);
            }
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
        try { bTrig.delete(); } catch (Throwable ignore) {}
        if (lines.size() < 2) return;

        String hdr = (String) lines.get(0);
        String batchId = hdr;
        int scopeMode = 0;
        int hp = hdr.indexOf('|');
        if (hp > 0) {
            batchId = hdr.substring(0, hp);
            try { scopeMode = Integer.parseInt(hdr.substring(hp + 1).trim()); } catch (Throwable ignore) {}
        }

        StringBuffer outBuf = new StringBuffer(lines.size() * 96);
        int ran = 0;
        boolean prevHeadless = inst.headlessMode;
        inst.headlessMode = true;
        try {
            for (int i = 1; i < lines.size(); i++) {
                String row = (String) lines.get(i);
                int sep = row.indexOf('|');
                if (sep <= 0) continue;
                String candId = row.substring(0, sep).trim();
                String kvCsv = row.substring(sep + 1).trim();
                inst.applyKeyValueCsv(kvCsv);
                runHeadlessEval(fm, inst, cfg, candId, scopeMode, false, outBuf, candId);
                ran++;
            }
        } finally {
            inst.headlessMode = prevHeadless;
            resetState(fm, inst, true);
        }

        outBuf.append("BATCH_ID,").append(batchId).append('\n');
        PrintWriter pw = null;
        try {
            new File(WTMouseAim.getRuntimeDir()).mkdirs();
            pw = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("batch_scores.txt"), false));
            pw.print(outBuf.toString());
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }

        long elapsedMs = System.currentTimeMillis() - tBatch0;
        long avgMs = (ran > 0) ? (elapsedMs / (long) ran) : elapsedMs;
        PrintWriter mw = null;
        try {
            mw = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("fast_sim_ms.txt"), false));
            mw.println(avgMs);
            mw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (mw != null) { try { mw.close(); } catch (Throwable ignore) {} }
        }
    }

    private static boolean isYawStage(int st) { return st == 2 || st == 3 || st == 15; }
    private static boolean isPitchStage(int st) { return st == 0 || st == 1 || st == 4 || st == 5 || st == 6; }
    private static boolean isTurnStage(int st) { return st >= 7 && st <= 14; }
    private static boolean isLevelTurnStage(int st) { return st >= 11 && st <= 14; }
    private static boolean isSustainedTurnStage(int st) { return st == 13 || st == 14; }

    private static void ensureReflect() {
        if (reflectDone) return;
        reflectDone = true;
        try {
            Class p3dCls = Class.forName("com.maddox.JGP.Point3d");
            Class orCls = Class.forName("com.maddox.il2.engine.Orient");
            Class v3fCls = Class.forName("com.maddox.JGP.Vector3f");
            Class fmCls = Class.forName("com.maddox.il2.fm.FlightModelMain");
            fmSetM = fmCls.getMethod("set", new Class[] { p3dCls, orCls, v3fCls });
            vec3fCtor = v3fCls.getConstructor(new Class[] { Float.TYPE, Float.TYPE, Float.TYPE });
            try { fmActorField = fmCls.getField("actor"); } catch (Throwable ignore) {}
            try {
                Class apCls = Class.forName("com.maddox.il2.engine.ActorPos");
                posSetAbsM = apCls.getMethod("setAbs", new Class[] { p3dCls, orCls });
            } catch (Throwable ignore) {}
        } catch (Throwable ignore) {}
    }

    private static void resetState(FlightModelMain fm, WTInstructor inst, boolean syncVisual) {
        ensureReflect();
        try {
            if (fm != lastFm) {
                lastFm = fm;
                hasAnchor = false;
            }
            if (!hasAnchor && fm.Loc != null) {
                anchorX = fm.Loc.x;
                anchorY = fm.Loc.y;
                hasAnchor = true;
            }
            float resetSpeedMs = 108.0f;
            float vm = fm.Vmax;
            if (vm > 15.0f) {
                resetSpeedMs = vm * 0.72f;
                if (resetSpeedMs < 28.0f) resetSpeedMs = 28.0f;
                if (resetSpeedMs > 260.0f) resetSpeedMs = 260.0f;
            }
            if (fmSetM != null && vec3fCtor != null && hasAnchor) {
                Point3d pt = new Point3d(anchorX, anchorY, 2200.0);
                Orient or = new Orient(0.0f, 0.0f, 0.0f);
                Object vel = vec3fCtor.newInstance(new Object[] { new Float(resetSpeedMs), new Float(0.0f), new Float(0.0f) });
                fmSetM.invoke(fm, new Object[] { pt, or, vel });
            }
            if (fm.CT != null) {
                if (fm.CT.PowerControl < 0.6f) {
                    fm.CT.PowerControl = 0.85f;
                }
                fm.CT.ElevatorControl = 0.0f;
                fm.CT.AileronControl = 0.0f;
                fm.CT.RudderControl = 0.0f;
            }
            Vector3d fmW = fm.getW();
            if (fmW != null) {
                fmW.set(0.0, 0.0, 0.0);
            }
            if (syncVisual) {
                syncActorPos(fm);
            }
        } catch (Throwable ignore) {
        } finally {
            inst.reset();
        }
    }

    private static void syncActorPos(FlightModelMain fm) {
        if (fmActorField == null || posSetAbsM == null || fm.Loc == null || fm.Or == null) return;
        try {
            Object aObj = fmActorField.get(fm);
            if (aObj instanceof Actor) {
                Actor ac = (Actor) aObj;
                if (ac.pos != null) {
                    posSetAbsM.invoke(ac.pos, new Object[] { fm.Loc, fm.Or });
                }
            }
        } catch (Throwable ignore) {}
    }

    private static void runHeadlessEval(
            FlightModelMain fm, WTInstructor inst, WTConfig cfg,
            String runId, int scopeMode, boolean writeTrace,
            StringBuffer batchOut, String candId) {
        long tWall0 = System.currentTimeMillis();
        boolean isBatch = (batchOut != null);
        boolean prevHeadless = inst.headlessMode;
        inst.headlessMode = true;
        resetState(fm, inst, false);

        // Per-stage score metrics
        double[] timeTo2Deg = new double[NUM_STAGES];
        double[] timeTo05Deg = new double[NUM_STAGES];
        double[] finalErrSum = new double[NUM_STAGES];
        double[] finalWobbleMax = new double[NUM_STAGES];
        double[] maxOvershoot = new double[NUM_STAGES];
        int[] finalSamples = new int[NUM_STAGES];
        double[] minErrSeen = new double[NUM_STAGES];

        // Per-stage in-memory cost accumulators (1:1 match to optimize_gains.py evaluate_trace_cost)
        int[] stCount = new int[NUM_STAGES];
        double[] stT0 = new double[NUM_STAGES];
        double[] stTLast = new double[NUM_STAGES];
        double[] stItaeRaw = new double[NUM_STAGES];
        double[] stPTv = new double[NUM_STAGES];
        double[] stYTv = new double[NUM_STAGES];
        double[] stRTv = new double[NUM_STAGES];
        double[] stElTv = new double[NUM_STAGES];
        double[] stAiTv = new double[NUM_STAGES];
        double[] stRuTv = new double[NUM_STAGES];
        double[] stPRev = new double[NUM_STAGES];
        double[] stYRev = new double[NUM_STAGES];
        double[] stRRev = new double[NUM_STAGES];
        double[] stElRev = new double[NUM_STAGES];
        double[] stRuRev = new double[NUM_STAGES];
        int[] stNPost = new int[NUM_STAGES];
        double[] stLatSum = new double[NUM_STAGES];
        double[] stSagSum = new double[NUM_STAGES];
        double[] stOverbankSum = new double[NUM_STAGES];
        double[] stStallSum = new double[NUM_STAGES];

        for (int i = 0; i < NUM_STAGES; i++) {
            timeTo2Deg[i] = -1.0;
            timeTo05Deg[i] = -1.0;
            minErrSeen[i] = 999.0;
        }

        PrintWriter traceWriter = null;
        if (writeTrace) {
            try {
                new File(WTMouseAim.getRuntimeDir()).mkdirs();
                traceWriter = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("trace.csv"), false));
                traceWriter.println("sim_t,stage,ias,alt,aoa,aoa_crit,aos,bank_deg,aim_az,aim_el,nose_az,nose_el,tot_err,p_err,y_err,p_rate,y_rate,r_rate,elev,ail,rud");
            } catch (Throwable ignore) {
                traceWriter = null;
            }
        }

        double totalSimSec = SETTLE_LEAD_SEC + STAGE_END_SEC[NUM_STAGES - 1];
        int totalTicks = (int) Math.ceil(totalSimSec / (double) SIM_DT);
        Vector3d aimDir = new Vector3d();
        int curStage = -1;
        double stageStartSec = 0.0;

        int totalRows = 0;
        double minAlt = 99999.0;
        double minIas = 99999.0;

        // Previous-tick state within current stage for TV & sign-reversal terms
        double prevT = 0.0;
        double prevPR = 0.0, prevYR = 0.0, prevRR = 0.0, prevEl = 0.0, prevAi = 0.0, prevRu = 0.0;
        double prevDP = 0.0, prevDY = 0.0, prevDR = 0.0, prevDE = 0.0, prevDU = 0.0;

        try {
            for (int tick = 0; tick < totalTicks; tick++) {
                double rawElapsed = (double) tick * (double) SIM_DT;
                String stageLabel;
                double aimAz = 0.0;
                double aimEl = 0.0;
                int st = -1;

                if (rawElapsed < SETTLE_LEAD_SEC) {
                    stageLabel = "00_Settle";
                } else {
                    double elapsed = rawElapsed - SETTLE_LEAD_SEC;
                    for (int i = 0; i < NUM_STAGES; i++) {
                        if (elapsed < STAGE_END_SEC[i]) {
                            st = i;
                            break;
                        }
                    }
                    if (st < 0) break;
                    if (st != curStage) {
                        curStage = st;
                        stageStartSec = elapsed;
                    }
                    stageLabel = STAGE_NAMES[st];
                    aimAz = Math.toRadians(STAGE_DAZ_DEG[st]);
                    aimEl = Math.toRadians(STAGE_DPITCH_DEG[st]);
                }

                double cp = Math.cos(aimEl);
                aimDir.set(Math.cos(aimAz) * cp, Math.sin(aimAz) * cp, Math.sin(aimEl));

                inst.update(fm, SIM_DT, aimDir, cfg, false, false, false, false, false, false);
                fm.update(SIM_DT);

                double simT = rawElapsed - SETTLE_LEAD_SEC;
                double ias = (double) fm.getSpeedKMH();
                double alt = (fm.Loc != null) ? fm.Loc.z : 0.0;
                double aoa = (double) fm.getAOA();
                double aoaCrit = Math.max(8.0, (double) fm.AOA_Crit);
                double bankDeg = (fm.Or != null) ? (double) fm.Or.getKren() : 0.0;
                double aimElDeg = Math.toDegrees(aimEl);
                double noseElDeg = inst.lastNoseElDeg;
                double totErr = inst.lastTotalErrDeg;
                double yErr = inst.lastYawErrDeg;
                double pRate = inst.lastPitchRateDeg;
                double yRate = inst.lastYawRateDeg;
                double rRate = inst.lastRollRateDeg;
                double elev = (double) inst.lastElevator;
                double ail = (double) inst.lastAileron;
                double rud = (double) inst.lastRudder;

                if (st >= 0) {
                    totalRows++;
                    if (alt < minAlt) minAlt = alt;
                    if (ias < minIas) minIas = ias;

                    double stElapsed = simT - stageStartSec;
                    double stageDur = STAGE_END_SEC[st] - ((st == 0) ? 0.0 : STAGE_END_SEC[st - 1]);
                    if (totErr < minErrSeen[st]) minErrSeen[st] = totErr;
                    if (timeTo2Deg[st] < 0.0 && totErr < 2.0) timeTo2Deg[st] = stElapsed;
                    if (timeTo05Deg[st] < 0.0 && totErr < 0.5) timeTo05Deg[st] = stElapsed;
                    if (timeTo2Deg[st] >= 0.0 && stElapsed > timeTo2Deg[st] + 0.15) {
                        if (totErr > maxOvershoot[st]) maxOvershoot[st] = totErr;
                    }
                    if (stElapsed >= (stageDur - 0.8)) {
                        finalErrSum[st] += totErr;
                        finalSamples[st]++;
                        double wob = Math.sqrt(pRate * pRate + yRate * yRate);
                        if (wob > finalWobbleMax[st]) finalWobbleMax[st] = wob;
                    }

                    int k = stCount[st];
                    if (k == 0) {
                        stT0[st] = simT;
                    } else {
                        double dt = simT - prevT;
                        if (dt < 0.001) dt = 0.001;
                        double ts = simT - stT0[st];
                        double errUsed = (scopeMode == 1 && isYawStage(st)) ? Math.abs(yErr) : totErr;
                        stItaeRaw[st] += ts * errUsed * dt;

                        double aoaFrac = aoa / aoaCrit;
                        if (aoaFrac > 0.88) {
                            double h = (aoaFrac - 0.88) * 18.0;
                            stStallSum[st] += h * h;
                        }

                        if (isTurnStage(st) && ts > 0.60) {
                            stLatSum[st] += Math.abs(yErr);
                            double sag = aimElDeg - noseElDeg;
                            if (sag > 0.0) stSagSum[st] += sag;
                            if (isLevelTurnStage(st) && Math.abs(bankDeg) > 98.0) {
                                stOverbankSum[st] += (Math.abs(bankDeg) - 98.0) * 0.4;
                            }
                        }

                        double dp = pRate - prevPR;
                        double dy = yRate - prevYR;
                        double dr = rRate - prevRR;
                        double delv = elev - prevEl;
                        double dail = ail - prevAi;
                        double drud = rud - prevRu;

                        if (ts > 0.45) {
                            stPTv[st] += Math.abs(dp);
                            stYTv[st] += Math.abs(dy);
                            stRTv[st] += Math.abs(dr);
                            stElTv[st] += Math.abs(delv);
                            stAiTv[st] += Math.abs(dail);
                            stRuTv[st] += Math.abs(drud);

                            if (k >= 2) {
                                if (dp * prevDP < 0.0) stPRev[st] += Math.min(Math.abs(dp), Math.abs(prevDP));
                                if (dy * prevDY < 0.0) stYRev[st] += Math.min(Math.abs(dy), Math.abs(prevDY));
                                if (dr * prevDR < 0.0) stRRev[st] += Math.min(Math.abs(dr), Math.abs(prevDR));
                                if (delv * prevDE < 0.0) stElRev[st] += Math.min(Math.abs(delv), Math.abs(prevDE));
                                if (drud * prevDU < 0.0) stRuRev[st] += Math.min(Math.abs(drud), Math.abs(prevDU));
                            }
                            stNPost[st]++;
                        }
                        prevDP = dp; prevDY = dy; prevDR = dr; prevDE = delv; prevDU = drud;
                    }
                    stTLast[st] = simT;
                    stCount[st] = k + 1;
                    prevT = simT;
                    prevPR = pRate; prevYR = yRate; prevRR = rRate;
                    prevEl = elev; prevAi = ail; prevRu = rud;
                }

                if (traceWriter != null) {
                    writeTraceRow(traceWriter, simT, stageLabel, fm, inst, aimAz, aimEl);
                }

                if (fm.isReadyToDie() || alt < 300.0) {
                    break;
                }
            }
        } catch (Throwable ignore) {
        } finally {
            inst.headlessMode = prevHeadless;
            if (traceWriter != null) {
                try { traceWriter.flush(); traceWriter.close(); } catch (Throwable ignore) {}
            }
            if (!isBatch) {
                resetState(fm, inst, true);
            }
        }

        // Compute exact 6-term cost in memory (1:1 with optimize_gains.py evaluate_trace_cost)
        double sumT2 = 0.0, sumT05 = 0.0, sumErr = 0.0, sumWob = 0.0, sumOv = 0.0, sumMin = 0.0;
        int unreached = 0;
        int yawUnreached = 0;
        double[] stAvgErr = new double[NUM_STAGES];
        for (int i = 0; i < NUM_STAGES; i++) {
            double stageDur = STAGE_END_SEC[i] - ((i == 0) ? 0.0 : STAGE_END_SEC[i - 1]);
            stAvgErr[i] = (finalSamples[i] > 0) ? (finalErrSum[i] / (double) finalSamples[i]) : 99.0;
            sumT2 += (timeTo2Deg[i] >= 0.0 ? timeTo2Deg[i] : stageDur + 1.0);
            sumT05 += (timeTo05Deg[i] >= 0.0 ? timeTo05Deg[i] : stageDur + 1.0);
            sumErr += stAvgErr[i];
            sumWob += finalWobbleMax[i];
            sumOv += maxOvershoot[i];
            sumMin += minErrSeen[i];
            if (timeTo05Deg[i] < 0.0) {
                unreached++;
                if (isYawStage(i)) yawUnreached++;
            }
        }

        double jTrack = 0.0, jOver = 0.0, jWobble = 0.0, jPump = 0.0, jBank = 0.0, jStall = 0.0, wSum = 0.0;
        double totalCost = 9999.0;
        if (totalRows >= 200 && minAlt >= 400.0 && minIas >= 95.0) {
            for (int st = 0; st < NUM_STAGES; st++) {
                if (stCount[st] < 10) continue;
                double dur = stTLast[st] - stT0[st];
                if (dur < 0.5) dur = 0.5;

                double sw = 1.0;
                if (scopeMode == 1) {
                    sw = isYawStage(st) ? 3.0 : (isTurnStage(st) ? 1.2 : 0.4);
                } else if (scopeMode == 2) {
                    sw = isPitchStage(st) ? 2.5 : 0.7;
                } else if (scopeMode == 3) {
                    sw = isTurnStage(st) ? 2.5 : 0.4;
                }
                wSum += sw;

                double itae = stItaeRaw[st] / (dur * dur);
                double t2 = (timeTo2Deg[st] >= 0.0) ? timeTo2Deg[st] : (dur + 1.0);
                double t05 = (timeTo05Deg[st] >= 0.0) ? timeTo05Deg[st] : (dur + 1.5);
                jTrack += sw * (1.8 * itae + 0.9 * t2 + 1.4 * t05 + 4.5 * stAvgErr[st] + 2.5 * minErrSeen[st]);
                jOver += sw * (3.5 * maxOvershoot[st]);

                int np = stNPost[st];
                if (np > 0) {
                    double invP = 1.0 / (double) np;
                    double pTv = stPTv[st] * invP, yTv = stYTv[st] * invP, rTv = stRTv[st] * invP;
                    double elTv = stElTv[st] * invP, aiTv = stAiTv[st] * invP, ruTv = stRuTv[st] * invP;
                    double pRev = stPRev[st] * invP, yRev = stYRev[st] * invP, rRev = stRRev[st] * invP;
                    double elRev = stElRev[st] * invP, ruRev = stRuRev[st] * invP;
                    double turnMult = isSustainedTurnStage(st) ? 1.45 : 1.0;
                    double stWob, stPmp;
                    if (scopeMode == 1) {
                        stWob = (3.0 * yTv + 8.0 * yRev + 0.4 * pTv + 0.15 * rTv) * turnMult;
                        stPmp = (85.0 * ruTv + 180.0 * ruRev + 10.0 * elTv + 5.0 * aiTv) * turnMult;
                    } else if (scopeMode == 2) {
                        stWob = (2.4 * pTv + 6.5 * pRev + 0.5 * yTv + 0.15 * rTv) * turnMult;
                        stPmp = (55.0 * elTv + 140.0 * elRev + 15.0 * ruTv + 5.0 * aiTv) * turnMult;
                    } else if (scopeMode == 3) {
                        stWob = (0.9 * rTv + 2.5 * rRev + 1.8 * yTv + 4.5 * yRev + 0.8 * pTv) * turnMult;
                        stPmp = (45.0 * aiTv + 45.0 * ruTv + 100.0 * ruRev + 15.0 * elTv) * turnMult;
                    } else {
                        stWob = (1.4 * pTv + 4.5 * pRev + 2.0 * yTv + 6.0 * yRev + 0.30 * rTv + 1.0 * rRev) * turnMult;
                        stPmp = (40.0 * elTv + 110.0 * elRev + 60.0 * ruTv + 140.0 * ruRev + 20.0 * aiTv) * turnMult;
                    }
                    jWobble += sw * stWob;
                    jPump += sw * stPmp;
                }

                double invAll = 1.0 / (double) Math.max(1, stCount[st]);
                if (isTurnStage(st)) {
                    jBank += sw * (1.2 * (stLatSum[st] * invAll) + 1.4 * (stSagSum[st] * invAll) + 1.5 * (stOverbankSum[st] * invAll));
                }
                jStall += sw * (stStallSum[st] * invAll);
            }
            if (wSum > 0.0) {
                jTrack /= wSum; jOver /= wSum; jWobble /= wSum;
                jPump /= wSum; jBank /= wSum; jStall /= wSum;
                double jUnreach = (scopeMode == 1) ? (0.4 * (double) yawUnreached) : (0.8 * (double) unreached);
                totalCost = jTrack + jOver + jWobble + jPump + jBank + jStall + jUnreach;
            }
        }

        double n = (double) NUM_STAGES;
        if (isBatch) {
            batchOut.append("CAND,").append(candId).append(',');
            batchOut.append(fmt3(totalCost)).append(',');
            batchOut.append(fmt(jTrack)).append(',');
            batchOut.append(fmt(jOver)).append(',');
            batchOut.append(fmt(jWobble)).append(',');
            batchOut.append(fmt(jPump)).append(',');
            batchOut.append(fmt(jBank)).append(',');
            batchOut.append(fmt(jStall)).append(',');
            batchOut.append(fmt(sumT05 / n)).append(',');
            batchOut.append(fmt(sumErr / n)).append(',');
            batchOut.append(unreached).append('\n');
            return;
        }

        // Emit score.txt + FAST_COST line
        PrintWriter pw = null;
        try {
            new File(WTMouseAim.getRuntimeDir()).mkdirs();
            pw = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("score.txt"), false));
            pw.println("Stage,TimeTo2Deg,TimeTo05Deg,FinalAvgErrDeg,FinalMaxWobbleDegS,OvershootDeg,MinErrDeg");
            for (int i = 0; i < NUM_STAGES; i++) {
                StringBuffer sb = new StringBuffer(96);
                sb.append(STAGE_NAMES[i]).append(',');
                sb.append(fmt(timeTo2Deg[i])).append(',');
                sb.append(fmt(timeTo05Deg[i])).append(',');
                sb.append(fmt(stAvgErr[i])).append(',');
                sb.append(fmt(finalWobbleMax[i])).append(',');
                sb.append(fmt(maxOvershoot[i])).append(',');
                sb.append(fmt(minErrSeen[i]));
                pw.println(sb.toString());
            }
            StringBuffer ab = new StringBuffer(96);
            ab.append("AVERAGE,");
            ab.append(fmt(sumT2 / n)).append(',');
            ab.append(fmt(sumT05 / n)).append(',');
            ab.append(fmt(sumErr / n)).append(',');
            ab.append(fmt(sumWob / n)).append(',');
            ab.append(fmt(sumOv / n)).append(',');
            ab.append(fmt(sumMin / n));
            pw.println(ab.toString());

            StringBuffer fc = new StringBuffer(128);
            fc.append("FAST_COST,");
            fc.append(fmt3(totalCost)).append(',');
            fc.append(fmt(jTrack)).append(',');
            fc.append(fmt(jOver)).append(',');
            fc.append(fmt(jWobble)).append(',');
            fc.append(fmt(jPump)).append(',');
            fc.append(fmt(jBank)).append(',');
            fc.append(fmt(jStall)).append(',');
            fc.append(fmt(sumT05 / n)).append(',');
            fc.append(fmt(sumErr / n)).append(',');
            fc.append(unreached);
            pw.println(fc.toString());

            StringBuffer rb = new StringBuffer(48);
            rb.append("RUN_ID,").append(runId);
            pw.println(rb.toString());
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }

        long elapsedMs = System.currentTimeMillis() - tWall0;
        PrintWriter mw = null;
        try {
            mw = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("fast_sim_ms.txt"), false));
            mw.println(elapsedMs);
            mw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (mw != null) { try { mw.close(); } catch (Throwable ignore) {} }
        }
    }

    private static void writeTraceRow(PrintWriter tw, double simT, String stage, FlightModelMain fm, WTInstructor inst, double aimAz, double aimEl) {
        double bankDeg = (fm.Or != null) ? (double) fm.Or.getKren() : 0.0;
        double alt = (fm.Loc != null) ? fm.Loc.z : 0.0;
        StringBuffer sb = new StringBuffer(200);
        sb.append(fmt(simT)).append(',');
        sb.append(stage).append(',');
        sb.append(fmt((double) fm.getSpeedKMH())).append(',');
        sb.append(fmt(alt)).append(',');
        sb.append(fmt((double) fm.getAOA())).append(',');
        sb.append(fmt((double) fm.AOA_Crit)).append(',');
        sb.append(fmt((double) fm.getAOS())).append(',');
        sb.append(fmt(bankDeg)).append(',');
        sb.append(fmt(Math.toDegrees(aimAz))).append(',');
        sb.append(fmt(Math.toDegrees(aimEl))).append(',');
        sb.append(fmt(inst.lastNoseAzDeg)).append(',');
        sb.append(fmt(inst.lastNoseElDeg)).append(',');
        sb.append(fmt(inst.lastTotalErrDeg)).append(',');
        sb.append(fmt(inst.lastPitchErrDeg)).append(',');
        sb.append(fmt(inst.lastYawErrDeg)).append(',');
        sb.append(fmt(inst.lastPitchRateDeg)).append(',');
        sb.append(fmt(inst.lastYawRateDeg)).append(',');
        sb.append(fmt(inst.lastRollRateDeg)).append(',');
        sb.append(fmt3((double) inst.lastElevator)).append(',');
        sb.append(fmt3((double) inst.lastAileron)).append(',');
        sb.append(fmt3((double) inst.lastRudder));
        tw.println(sb.toString());
    }

    private static String readTrim(File f) {
        BufferedReader br = null;
        try {
            br = new BufferedReader(new FileReader(f));
            String s = br.readLine();
            if (s != null) {
                s = s.trim();
                if (s.length() > 0) return s;
            }
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
        return null;
    }

    private static String fmt(double v) {
        StringBuffer sb = new StringBuffer(16);
        if (v < 0.0) { sb.append('-'); v = -v; }
        long s = Math.round(v * 100.0);
        long w = s / 100L;
        long f = s % 100L;
        sb.append(w).append('.');
        if (f < 10L) sb.append('0');
        sb.append(f);
        return sb.toString();
    }

    private static String fmt3(double v) {
        StringBuffer sb = new StringBuffer(16);
        if (v < 0.0) { sb.append('-'); v = -v; }
        long s = Math.round(v * 1000.0);
        long w = s / 1000L;
        long f = s % 1000L;
        sb.append(w).append('.');
        if (f < 100L) sb.append('0');
        if (f < 10L) sb.append('0');
        sb.append(f);
        return sb.toString();
    }
}
