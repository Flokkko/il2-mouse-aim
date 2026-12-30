package wt;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.PrintWriter;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;

import com.maddox.JGP.Point3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.engine.Orient;
import com.maddox.il2.fm.FlightModelMain;

/**
 * 9-Stage Sim-Time Automated In-Game Calibration & Graphing Harness (Java 1.3.1).
 *
 * Uses in-game simulation time (Time.current()) so 1x / 4x / 8x / 16x / 32x time compression
 * executes the EXACT same 0.030s physics ticks. Resets aircraft state cleanly before each run
 * (Z=2200m, level wings, heading=0, speed=108 m/s ~ 389 km/h) and logs every physics tick to
 * WTMouseAim_trace.csv for external Python graphing + WTMouseAim_score.txt for optimization.
 */
public class WTAutoTest {
    private boolean running = false;
    private long startSimMs = 0L;
    private double baseAz = 0.0;
    private double basePitch = 0.0;
    private String runId = "0";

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

    private int curStage = -1;
    private double stageStartSec = 0.0;
    private double[] timeTo2Deg = new double[NUM_STAGES];
    private double[] timeTo05Deg = new double[NUM_STAGES];
    private double[] finalErrSum = new double[NUM_STAGES];
    private double[] finalWobbleMax = new double[NUM_STAGES];
    private double[] maxOvershoot = new double[NUM_STAGES];
    private int[] finalSamples = new int[NUM_STAGES];
    private double[] minErrSeen = new double[NUM_STAGES];
    private long lastPollRealMs = 0L;

    private PrintWriter traceWriter = null;
    private int traceFlushTick = 0;
    private boolean resetReflectDone = false;
    private Method fmSetM = null;
    private Constructor vec3fCtor = null;
    private java.lang.reflect.Field fmVmaxField = null;
    private FlightModelMain lastResetFm = null;
    private double anchorX = 0.0;
    private double anchorY = 0.0;
    private boolean hasAnchor = false;

    public boolean isRunning() {
        return running;
    }

    public boolean checkDeadTrigger(long nowRealMs) {
        if ((nowRealMs - lastPollRealMs) < 150L) return false;
        lastPollRealMs = nowRealMs;
        File trig = new File(WTMouseAim.runtimeFile("run_test.txt"));
        if (!trig.exists() || trig.length() == 0L) return false;
        String id = readTrim(trig);
        if (id == null || id.length() == 0) return false;
        try { trig.delete(); } catch (Throwable ignore) {}
        running = false;
        closeTrace();
        PrintWriter pw = null;
        try {
            new File(WTMouseAim.getRuntimeDir()).mkdirs();
            pw = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("score.txt"), false));
            pw.println("Stage,TimeTo2Deg,TimeTo05Deg,FinalAvgErrDeg,FinalMaxWobbleDegS,OvershootDeg,MinErrDeg");
            pw.println("AVERAGE,-1.00,-1.00,99.00,99.00,99.00,99.00");
            StringBuffer rb = new StringBuffer(48);
            rb.append("RUN_ID,").append(id);
            pw.println(rb.toString());
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
        return true;
    }

    public boolean checkTrigger(long nowSimMs, long nowRealMs, FlightModelMain fm, WTInstructor inst) {
        if (running) return true;
        if ((nowRealMs - lastPollRealMs) < 100L) return false;
        lastPollRealMs = nowRealMs;
        File trig = new File("WTMouseAim/runtime/run_test.txt");
        if (!trig.exists()) {
            trig = new File("WTMouseAim/run_test.txt");
        }
        if (trig.exists() && trig.length() > 0L) {
            String id = readTrim(trig);
            if (id == null || id.length() == 0) return false;
            try { trig.delete(); } catch (Throwable ignore) {}
            inst.reloadGains();
            start(nowSimMs, fm, id, inst);
            return true;
        }
        return false;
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

    private void resetAircraftState(FlightModelMain fm, WTInstructor inst) {
        if (fm == null) return;
        try {
            if (!resetReflectDone) {
                resetReflectDone = true;
                Class p3dCls = Class.forName("com.maddox.JGP.Point3d");
                Class orCls = Class.forName("com.maddox.il2.engine.Orient");
                Class v3fCls = Class.forName("com.maddox.JGP.Vector3f");
                Class fmCls = Class.forName("com.maddox.il2.fm.FlightModelMain");
                fmSetM = fmCls.getMethod("set", new Class[] { p3dCls, orCls, v3fCls });
                vec3fCtor = v3fCls.getConstructor(new Class[] { Float.TYPE, Float.TYPE, Float.TYPE });
                try { fmVmaxField = fmCls.getField("Vmax"); } catch (Throwable ignore) {}
            }
            if (fm != lastResetFm) {
                lastResetFm = fm;
                hasAnchor = false;
            }
            if (!hasAnchor && fm.Loc != null) {
                anchorX = fm.Loc.x;
                anchorY = fm.Loc.y;
                hasAnchor = true;
            }
            if (fmSetM != null && vec3fCtor != null && hasAnchor) {
                float resetSpeedMs = 108.0f;
                if (fmVmaxField != null) {
                    try {
                        float vm = fmVmaxField.getFloat(fm);
                        if (vm > 220.0f) vm = vm / 3.6f; // convert km/h -> m/s
                        if (vm > 40.0f) {
                            resetSpeedMs = vm * 0.72f;
                            if (resetSpeedMs < 62.0f) resetSpeedMs = 62.0f;
                            if (resetSpeedMs > 185.0f) resetSpeedMs = 185.0f;
                        }
                    } catch (Throwable ignore) {}
                }
                Point3d pt = new Point3d(anchorX, anchorY, 2200.0);
                Orient or = new Orient(0.0f, 0.0f, 0.0f);
                Object vel = vec3fCtor.newInstance(new Object[] { new Float(resetSpeedMs), new Float(0.0f), new Float(0.0f) });
                fmSetM.invoke(fm, new Object[] { pt, or, vel });
            }
            if (fm.CT != null && fm.CT.PowerControl < 0.6f) {
                fm.CT.PowerControl = 0.85f;
            }
            Vector3d fmW = fm.getW();
            if (fmW != null) {
                fmW.set(0.0, 0.0, 0.0);
            }
        } catch (Throwable ignore) {
        } finally {
            inst.reset();
        }
    }

    private void start(long nowSimMs, FlightModelMain fm, String id, WTInstructor inst) {
        running = true;
        startSimMs = nowSimMs;
        runId = id;
        curStage = -1;

        resetAircraftState(fm, inst);
        baseAz = 0.0;
        basePitch = 0.0;

        for (int i = 0; i < NUM_STAGES; i++) {
            timeTo2Deg[i] = -1.0;
            timeTo05Deg[i] = -1.0;
            finalErrSum[i] = 0.0;
            finalWobbleMax[i] = 0.0;
            maxOvershoot[i] = 0.0;
            finalSamples[i] = 0;
            minErrSeen[i] = 999.0;
        }

        closeTrace();
        try {
            new File("WTMouseAim/runtime").mkdirs();
            traceWriter = new PrintWriter(new FileWriter("WTMouseAim/runtime/trace.csv", false));
            traceWriter.println("sim_t,stage,ias,alt,aoa,aoa_crit,aos,bank_deg,aim_az,aim_el,nose_az,nose_el,tot_err,p_err,y_err,p_rate,y_rate,r_rate,elev,ail,rud");
            traceWriter.flush();
        } catch (Throwable ignore) {
            traceWriter = null;
        }
    }

    public boolean step(long nowSimMs, FlightModelMain fm, WTInstructor inst, double[] outAngles) {
        if (!running) return false;
        double rawElapsed = (double) (nowSimMs - startSimMs) * 0.001;

        // Initial 0.8s level-flight settle lead-in after state reset
        if (rawElapsed < SETTLE_LEAD_SEC) {
            outAngles[0] = baseAz;
            outAngles[1] = basePitch;
            writeTraceRow(rawElapsed - SETTLE_LEAD_SEC, "00_Settle", fm, inst, outAngles[0], outAngles[1]);
            return true;
        }

        double elapsed = rawElapsed - SETTLE_LEAD_SEC;
        int st = -1;
        for (int i = 0; i < NUM_STAGES; i++) {
            if (elapsed < STAGE_END_SEC[i]) {
                st = i;
                break;
            }
        }
        if (st == -1) {
            finish();
            return false;
        }

        if (st != curStage) {
            curStage = st;
            stageStartSec = (st == 0) ? 0.0 : STAGE_END_SEC[st - 1];
        }

        double stageT = elapsed - stageStartSec;
        double stageDur = STAGE_END_SEC[st] - stageStartSec;

        outAngles[0] = wrapAngle(baseAz + Math.toRadians(STAGE_DAZ_DEG[st]));
        outAngles[1] = basePitch + Math.toRadians(STAGE_DPITCH_DEG[st]);

        writeTraceRow(elapsed, STAGE_NAMES[st], fm, inst, outAngles[0], outAngles[1]);

        if (stageT > 0.06) {
            double err = inst.lastTotalErrDeg;
            if (err < minErrSeen[st]) minErrSeen[st] = err;
            if (timeTo2Deg[st] < 0.0 && err <= 2.0) timeTo2Deg[st] = stageT;
            if (timeTo05Deg[st] < 0.0 && err <= 0.5) timeTo05Deg[st] = stageT;

            if (minErrSeen[st] < 0.5) {
                double bounce = err - minErrSeen[st];
                if (bounce > maxOvershoot[st]) maxOvershoot[st] = bounce;
            }

            if (stageT >= stageDur - 1.20) {
                finalErrSum[st] += err;
                finalSamples[st]++;
                double rateMag = Math.abs(inst.lastPitchRateDeg) + Math.abs(inst.lastYawRateDeg);
                if (rateMag > finalWobbleMax[st]) finalWobbleMax[st] = rateMag;
            }
        }

        return true;
    }

    private void writeTraceRow(double simT, String stage, FlightModelMain fm, WTInstructor inst, double aimAz, double aimEl) {
        if (traceWriter == null || fm == null) return;
        try {
            double bankDeg = (fm.Or != null) ? (double) fm.Or.getKren() : 0.0;
            StringBuffer sb = new StringBuffer(192);
            sb.append(fmt(simT)).append(',').append(stage).append(',');
            sb.append(fmt((double) fm.getSpeedKMH())).append(',');
            sb.append(fmt((double) fm.getAltitude())).append(',');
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
            traceWriter.println(sb.toString());
            traceFlushTick++;
            if ((traceFlushTick & 15) == 0) {
                traceWriter.flush();
            }
        } catch (Throwable ignore) {
        }
    }

    private void closeTrace() {
        if (traceWriter != null) {
            try {
                traceWriter.flush();
                traceWriter.close();
            } catch (Throwable ignore) {}
            traceWriter = null;
        }
    }

    private void finish() {
        running = false;
        closeTrace();
        PrintWriter pw = null;
        try {
            new File("WTMouseAim/runtime").mkdirs();
            pw = new PrintWriter(new FileWriter("WTMouseAim/runtime/score.txt", false));
            pw.println("Stage,TimeTo2Deg,TimeTo05Deg,FinalAvgErrDeg,FinalMaxWobbleDegS,OvershootDeg,MinErrDeg");
            double sumT2 = 0.0, sumT05 = 0.0, sumErr = 0.0, sumWob = 0.0, sumOv = 0.0, sumMin = 0.0;
            for (int i = 0; i < NUM_STAGES; i++) {
                double stageDur = STAGE_END_SEC[i] - ((i == 0) ? 0.0 : STAGE_END_SEC[i - 1]);
                double avg = (finalSamples[i] > 0) ? (finalErrSum[i] / (double) finalSamples[i]) : 99.0;
                sumT2 += (timeTo2Deg[i] >= 0.0 ? timeTo2Deg[i] : stageDur + 1.0);
                sumT05 += (timeTo05Deg[i] >= 0.0 ? timeTo05Deg[i] : stageDur + 1.0);
                sumErr += avg;
                sumWob += finalWobbleMax[i];
                sumOv += maxOvershoot[i];
                sumMin += minErrSeen[i];

                StringBuffer sb = new StringBuffer();
                sb.append(STAGE_NAMES[i]).append(',');
                sb.append(fmt(timeTo2Deg[i])).append(',');
                sb.append(fmt(timeTo05Deg[i])).append(',');
                sb.append(fmt(avg)).append(',');
                sb.append(fmt(finalWobbleMax[i])).append(',');
                sb.append(fmt(maxOvershoot[i])).append(',');
                sb.append(fmt(minErrSeen[i]));
                pw.println(sb.toString());
            }
            double n = (double) NUM_STAGES;
            StringBuffer tot = new StringBuffer("AVERAGE,");
            tot.append(fmt(sumT2 / n)).append(',');
            tot.append(fmt(sumT05 / n)).append(',');
            tot.append(fmt(sumErr / n)).append(',');
            tot.append(fmt(sumWob / n)).append(',');
            tot.append(fmt(sumOv / n)).append(',');
            tot.append(fmt(sumMin / n));
            pw.println(tot.toString());
            StringBuffer rid = new StringBuffer("RUN_ID,");
            rid.append(runId);
            pw.println(rid.toString());
            pw.flush();
        } catch (Throwable t) {
            t.printStackTrace();
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }

    private static String fmt(double v) {
        long scaled = Math.round(v * 100.0);
        boolean neg = scaled < 0L;
        if (neg) scaled = -scaled;
        long w = scaled / 100L;
        long f = scaled % 100L;
        StringBuffer sb = new StringBuffer();
        if (neg) sb.append('-');
        sb.append(w).append('.');
        if (f < 10L) sb.append('0');
        sb.append(f);
        return sb.toString();
    }

    private static String fmt3(double v) {
        long scaled = Math.round(v * 1000.0);
        boolean neg = scaled < 0L;
        if (neg) scaled = -scaled;
        long w = scaled / 1000L;
        long f = scaled % 1000L;
        StringBuffer sb = new StringBuffer();
        if (neg) sb.append('-');
        sb.append(w).append('.');
        if (f < 100L) sb.append('0');
        if (f < 10L) sb.append('0');
        sb.append(f);
        return sb.toString();
    }

    private static double wrapAngle(double a) {
        while (a > Math.PI) a -= 2.0 * Math.PI;
        while (a < -Math.PI) a += 2.0 * Math.PI;
        return a;
    }
}
