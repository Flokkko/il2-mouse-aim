package wt;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.PrintWriter;

/**
 * 8-Stage Automated In-Game Calibration Benchmark (~18 seconds, heading & altitude neutral).
 * Triggered when "WTMouseAim/run_test.txt" exists. Writes quantitative scorecard
 * to "WTMouseAim_score.txt" with RUN_ID handshake for closed-loop automated optimization.
 */
public class WTAutoTest {
    private boolean running = false;
    private long startMs = 0L;
    private double baseAz = 0.0;
    private double basePitch = 0.0;
    private String runId = "0";

    private static final int NUM_STAGES = 9;
    private static final String[] STAGE_NAMES = new String[] {
        "01_PitchUp15",
        "02_PitchDown15",
        "03_LevelRecov",
        "04_FineRight6",
        "05_FineLeft6",
        "06_Right25_Dn10",
        "07_Return_Up10",
        "08_RightTurn45",
        "09_LeftTurn45"
    };
    private static final double[] STAGE_END_SEC = new double[] {
        3.0, 6.0, 8.5, 11.5, 14.5, 18.3, 22.1, 26.5, 30.9
    };
    // Symmetric offsets: net heading change = 0, net pitch change ~ 0 (symmetric 9-stage benchmark)
    private static final double[] STAGE_DAZ_DEG = new double[] {
        0.0, 0.0, 0.0, -6.0, 0.0, -25.0, 0.0, -45.0, 0.0
    };
    private static final double[] STAGE_DPITCH_DEG = new double[] {
        15.0, -15.0, 0.0, 0.0, 0.0, -10.0, 0.0, 0.0, 0.0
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
    private long lastPollMs = 0L;

    public boolean isRunning() {
        return running;
    }

    public boolean checkTrigger(long nowMs, double curAz, double curPitch, float altMeters, WTInstructor inst) {
        if (running) return true;
        if ((nowMs - lastPollMs) < 100L) return false;
        lastPollMs = nowMs;
        File trig = new File("WTMouseAim/run_test.txt");
        if (trig.exists()) {
            String id = readTrim(trig);
            try { trig.delete(); } catch (Throwable ignore) {}
            inst.reloadGains();
            start(nowMs, curAz, curPitch, altMeters, id);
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
        return "0";
    }

    private void start(long nowMs, double curAz, double curPitch, float altMeters, String id) {
        running = true;
        startMs = nowMs;
        baseAz = curAz;
        // Keep altitude safely in [1600m, 3400m] even with descending diagonal stages
        if (altMeters < 1600.0f) basePitch = Math.toRadians(7.0);
        else if (altMeters > 3400.0f) basePitch = Math.toRadians(-4.0);
        else basePitch = Math.toRadians(1.5);
        runId = id;
        curStage = -1;
        for (int i = 0; i < NUM_STAGES; i++) {
            timeTo2Deg[i] = -1.0;
            timeTo05Deg[i] = -1.0;
            finalErrSum[i] = 0.0;
            finalWobbleMax[i] = 0.0;
            maxOvershoot[i] = 0.0;
            finalSamples[i] = 0;
            minErrSeen[i] = 999.0;
        }
    }

    public boolean step(long nowMs, WTInstructor inst, double[] outAngles) {
        if (!running) return false;
        double elapsed = (double) (nowMs - startMs) * 0.001;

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

        if (stageT > 0.06) {
            double err = inst.lastTotalErrDeg;
            if (err < minErrSeen[st]) minErrSeen[st] = err;
            if (timeTo2Deg[st] < 0.0 && err <= 2.0) timeTo2Deg[st] = stageT;
            if (timeTo05Deg[st] < 0.0 && err <= 0.5) timeTo05Deg[st] = stageT;

            // True overshoot: max bounce-back AFTER reaching within 0.5 deg of target
            if (minErrSeen[st] < 0.5) {
                double bounce = err - minErrSeen[st];
                if (bounce > maxOvershoot[st]) maxOvershoot[st] = bounce;
            }

            // Final 1.2s settling window (gives plenty of time to stabilize and catches slow oscillations)
            if (stageT >= stageDur - 1.20) {
                finalErrSum[st] += err;
                finalSamples[st]++;
                double rateMag = Math.abs(inst.lastPitchRateDeg) + Math.abs(inst.lastYawRateDeg);
                if (rateMag > finalWobbleMax[st]) finalWobbleMax[st] = rateMag;
            }
        }

        return true;
    }

    private void finish() {
        running = false;
        PrintWriter pw = null;
        try {
            pw = new PrintWriter(new FileWriter("WTMouseAim_score.txt", false));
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

    private static double wrapAngle(double a) {
        while (a > Math.PI) a -= 2.0 * Math.PI;
        while (a < -Math.PI) a += 2.0 * Math.PI;
        return a;
    }
}
