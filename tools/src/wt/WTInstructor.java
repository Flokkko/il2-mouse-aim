package wt;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.PrintWriter;

import com.maddox.JGP.Vector3d;
import com.maddox.il2.fm.Controls;
import com.maddox.il2.fm.FlightModelMain;

/**
 * 3D Predictive-Orientation Mouse Aim Flight Instructor for IL-2 Sturmovik 1946 (Java 1.3.1).
 *
 * - Pitch & Roll: Multi-step SO(3) predictive orientation rollout + roll-alignment pull gate +
 *   AoA weathercock feedforward + smooth integrating AoA stall governor.
 * - Yaw: Decoupled proportional + zero-lag fm.getW() damping + AoS weathercock lock +
 *   banked top-rudder + rudder actuator-lag lead using ct.getRudder().
 * - Hot-polls WTMouseAim/gains.ini every 200 ms for live tuning and black-box optimization.
 */
public class WTInstructor {
    private final Vector3d fwd = new Vector3d();
    private final Vector3d left = new Vector3d();
    private final Vector3d up = new Vector3d();
    private final Vector3d right = new Vector3d();
    private final Vector3d c0 = new Vector3d();
    private final Vector3d c1 = new Vector3d();
    private final Vector3d c2 = new Vector3d();

    private final Vector3d prevFwd = new Vector3d();
    private final Vector3d prevLeft = new Vector3d();
    private boolean hasPrevBasis = false;

    private double filtPitchRate = 0.0;
    private double filtYawRate = 0.0;
    private double filtRollRate = 0.0;
    private double instYawRate = 0.0;
    private int wYawSign = 0;

    private double prevPitchRate = 0.0;
    private double prevYawRate = 0.0;
    private double prevRollRate = 0.0;
    private double filtPitchAcc = 0.0;
    private double filtYawAcc = 0.0;
    private double filtRollAcc = 0.0;
    private double prevAoA = 0.0;
    private double filtAoARate = 0.0;
    private boolean hasPrevAoA = false;

    // Integrators / ramp states
    private double elevTrim = 0.0;
    private double rudTrim = 0.0;
    private double smoothElevCap = 0.96;
    private double manualPitchRamp = 0.0;
    private double manualYawRamp = 0.0;

    // Live-tunable controller parameters (loaded/polled from WTMouseAim/gains.ini)
    public int predSteps = 8;
    public double predStepDt = 0.018;
    public double predElevCoeff = 24.0;
    public double predAilCoeff = 17.6;
    public double predRudCoeff = 8.5;
    public double predAccWeight = 0.08;
    public double predLevelGain = 3.9;
    public double predLevelDeg = 5.5;
    public double maxAutoElev = 0.96;
    public double pitchDampTurn = 0.35;
    public double pitchDampFine = 2.64;
    public double rollDamp = 1.15;
    public double yawDampFine = 2.10;
    public double yawDampBank = 1.60;
    public double rudLeadGain = 0.75;
    public double aoaFFGain = 2.27;
    public double aosFFGain = 3.00;
    public double bankTopRudGain = 7.50;
    public double bankGravRudGain = 0.28;
    public double aoaLimitStart = 0.84;
    public double qHighExp = 1.15;
    public double refSensPitch = 0.0;
    public double qRefSpeed = 380.0;
    public double qScaleExp = 0.50;

    private long lastGainsPollMs = 0L;
    private long lastGainsMtime = -1L;
    private String activePlaneId = "_default";
    private String activeGainsPath = "WTMouseAim/planes/_default.ini";
    private double lastOverspeedFrac = 0.0;
    public boolean headlessMode = false;
    private final double[] tmpCmds = new double[3];

    // Status & telemetry fields
    public boolean stallLimiting = false;
    public float lastElevator = 0.0f;
    public float lastAileron = 0.0f;
    public float lastRudder = 0.0f;
    public double lastTotalErrDeg = 0.0;
    public double lastPitchErrDeg = 0.0;
    public double lastYawErrDeg = 0.0;
    public double lastRollErrDeg = 0.0;
    public double lastPitchRateDeg = 0.0;
    public double lastYawRateDeg = 0.0;
    public double lastRollRateDeg = 0.0;
    public double lastNoseAzDeg = 0.0;
    public double lastNoseElDeg = 0.0;
    public double lastPitchInteg = 0.0;
    public double lastYawInteg = 0.0;

    public WTInstructor() {
        resetToDefaultGains();
    }

    public String getActivePlaneId() {
        return activePlaneId;
    }

    public void resetToDefaultGains() {
        predSteps = 8;
        predStepDt = 0.018;
        predElevCoeff = 24.0;
        predAilCoeff = 17.6;
        predRudCoeff = 8.5;
        predAccWeight = 0.08;
        predLevelGain = 3.9;
        predLevelDeg = 5.5;
        maxAutoElev = 0.96;
        pitchDampTurn = 0.35;
        pitchDampFine = 2.64;
        rollDamp = 1.15;
        yawDampFine = 2.10;
        yawDampBank = 1.60;
        rudLeadGain = 0.75;
        aoaFFGain = 2.27;
        aosFFGain = 3.00;
        bankTopRudGain = 7.50;
        bankGravRudGain = 0.28;
        aoaLimitStart = 0.84;
        qHighExp = 1.15;
        refSensPitch = 0.0;
        qRefSpeed = 380.0;
        qScaleExp = 0.50;

        File defFile = new File("WTMouseAim/planes/_default.ini");
        if (defFile.exists()) {
            loadGainsFromFile(defFile);
        } else {
            try {
                new File("WTMouseAim/planes").mkdirs();
                saveGainsToFile(defFile);
            } catch (Throwable ignore) {}
        }
    }

    /**
     * Switches active aircraft profile to WTMouseAim/planes/<planeId>.ini.
     * Returns true if an existing profile for this aircraft was loaded, false if a fresh default file was created.
     */
    public boolean setActiveAircraft(String planeId) {
        if (planeId == null || planeId.length() == 0) {
            planeId = "_default";
        }
        writeCurrentPlaneMarker(planeId);
        if (planeId.equals(activePlaneId) && lastGainsMtime > 0L) {
            return true;
        }
        activePlaneId = planeId;
        StringBuffer pb = new StringBuffer(64);
        pb.append("WTMouseAim/planes/").append(planeId).append(".ini");
        activeGainsPath = pb.toString();

        try {
            new File("WTMouseAim/planes").mkdirs();
        } catch (Throwable ignore) {}

        // Always reset to clean baseline defaults first so previous plane's gains never leak!
        resetToDefaultGains();
        File pf = new File(activeGainsPath);
        if (pf.exists()) {
            loadGainsFromFile(pf);
            lastGainsMtime = pf.lastModified();
            return true;
        } else {
            saveGainsToFile(pf);
            lastGainsMtime = pf.lastModified();
            return false;
        }
    }

    private static void writeCurrentPlaneMarker(String planeId) {
        PrintWriter pw = null;
        try {
            new File(WTMouseAim.getRuntimeDir()).mkdirs();
            pw = new PrintWriter(new FileWriter(WTMouseAim.runtimeFile("current_plane.txt"), false));
            pw.println(planeId);
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }

    public void pollGainsFile() {
        long now = System.currentTimeMillis();
        if ((now - lastGainsPollMs) < 200L) return;
        lastGainsPollMs = now;
        try {
            File f = new File(activeGainsPath);
            if (f.exists()) {
                long mt = f.lastModified();
                if (mt != lastGainsMtime) {
                    lastGainsMtime = mt;
                    loadGainsFromFile(f);
                }
            }
        } catch (Throwable ignore) {
        }
    }

    public void reloadGains() {
        File f = new File(activeGainsPath);
        if (!f.exists()) return;
        lastGainsMtime = f.lastModified();
        loadGainsFromFile(f);
    }

    public void applyKeyValueCsv(String csvLine) {
        if (csvLine == null || csvLine.length() == 0) return;
        int start = 0;
        int len = csvLine.length();
        while (start < len) {
            int comma = csvLine.indexOf(',', start);
            if (comma < 0) comma = len;
            int eq = csvLine.indexOf('=', start);
            if (eq > start && eq < comma) {
                try {
                    String k = csvLine.substring(start, eq).trim();
                    double v = Double.parseDouble(csvLine.substring(eq + 1, comma).trim());
                    applySingleParam(k, v);
                } catch (Throwable ignore) {}
            }
            start = comma + 1;
        }
    }

    private void applySingleParam(String k, double v) {
        if ("predSteps".equalsIgnoreCase(k)) predSteps = (int) Math.round(v);
        else if ("predStepDt".equalsIgnoreCase(k)) predStepDt = v;
        else if ("predElevCoeff".equalsIgnoreCase(k)) predElevCoeff = v;
        else if ("predAilCoeff".equalsIgnoreCase(k)) predAilCoeff = v;
        else if ("predRudCoeff".equalsIgnoreCase(k)) predRudCoeff = v;
        else if ("predAccWeight".equalsIgnoreCase(k)) predAccWeight = v;
        else if ("predLevelGain".equalsIgnoreCase(k)) predLevelGain = v;
        else if ("predLevelDeg".equalsIgnoreCase(k)) predLevelDeg = v;
        else if ("maxAutoElev".equalsIgnoreCase(k)) maxAutoElev = v;
        else if ("pitchDampTurn".equalsIgnoreCase(k)) pitchDampTurn = v;
        else if ("pitchDampFine".equalsIgnoreCase(k)) pitchDampFine = v;
        else if ("rollDamp".equalsIgnoreCase(k)) rollDamp = v;
        else if ("yawDampFine".equalsIgnoreCase(k)) yawDampFine = v;
        else if ("yawDampBank".equalsIgnoreCase(k)) yawDampBank = v;
        else if ("rudLeadGain".equalsIgnoreCase(k)) rudLeadGain = v;
        else if ("qHighExp".equalsIgnoreCase(k)) qHighExp = v;
        else if ("aoaFFGain".equalsIgnoreCase(k)) aoaFFGain = v;
        else if ("aosFFGain".equalsIgnoreCase(k)) aosFFGain = v;
        else if ("bankTopRudGain".equalsIgnoreCase(k)) bankTopRudGain = v;
        else if ("bankGravRudGain".equalsIgnoreCase(k)) bankGravRudGain = v;
        else if ("refSensPitch".equalsIgnoreCase(k)) refSensPitch = v;
        else if ("aoaLimitStart".equalsIgnoreCase(k)) aoaLimitStart = v;
        else if ("qRefSpeed".equalsIgnoreCase(k)) qRefSpeed = v;
        else if ("qScaleExp".equalsIgnoreCase(k)) qScaleExp = v;
    }

    private void loadGainsFromFile(File f) {
        if (f == null || !f.exists()) return;
        BufferedReader br = null;
        try {
            br = new BufferedReader(new FileReader(f));
            String line;
            while ((line = br.readLine()) != null) {
                line = line.trim();
                if (line.length() == 0 || line.charAt(0) == ';' || line.charAt(0) == '#') continue;
                int eq = line.indexOf('=');
                if (eq <= 0) continue;
                String k = line.substring(0, eq).trim();
                double v = Double.parseDouble(line.substring(eq + 1).trim());
                applySingleParam(k, v);
            }
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
    }

    private void saveGainsToFile(File f) {
        PrintWriter pw = null;
        try {
            pw = new PrintWriter(new FileWriter(f.getPath(), false));
            pw.println("method=11");
            writeKVInt(pw, "predSteps", predSteps);
            writeKVDbl(pw, "predStepDt", predStepDt);
            writeKVDbl(pw, "predAccWeight", predAccWeight);
            writeKVDbl(pw, "predElevCoeff", predElevCoeff);
            writeKVDbl(pw, "predAilCoeff", predAilCoeff);
            writeKVDbl(pw, "predRudCoeff", predRudCoeff);
            writeKVDbl(pw, "maxAutoElev", maxAutoElev);
            writeKVDbl(pw, "rollDamp", rollDamp);
            writeKVDbl(pw, "pitchDampFine", pitchDampFine);
            writeKVDbl(pw, "pitchDampTurn", pitchDampTurn);
            writeKVDbl(pw, "yawDampFine", yawDampFine);
            writeKVDbl(pw, "yawDampBank", yawDampBank);
            writeKVDbl(pw, "rudLeadGain", rudLeadGain);
            writeKVDbl(pw, "aoaFFGain", aoaFFGain);
            writeKVDbl(pw, "aosFFGain", aosFFGain);
            writeKVDbl(pw, "bankTopRudGain", bankTopRudGain);
            writeKVDbl(pw, "bankGravRudGain", bankGravRudGain);
            writeKVDbl(pw, "predLevelGain", predLevelGain);
            writeKVDbl(pw, "predLevelDeg", predLevelDeg);
            writeKVDbl(pw, "aoaLimitStart", aoaLimitStart);
            writeKVDbl(pw, "qHighExp", qHighExp);
            writeKVDbl(pw, "refSensPitch", refSensPitch);
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }

    private static void writeKVInt(PrintWriter pw, String k, int v) {
        StringBuffer sb = new StringBuffer(32);
        sb.append(k).append('=').append(v);
        pw.println(sb.toString());
    }

    private static void writeKVDbl(PrintWriter pw, String k, double v) {
        StringBuffer sb = new StringBuffer(40);
        sb.append(k).append('=');
        if (v < 0.0) {
            sb.append('-');
            v = -v;
        }
        long scaled = Math.round(v * 10000.0);
        long whole = scaled / 10000L;
        long frac = scaled % 10000L;
        sb.append(whole).append('.');
        if (frac < 1000L) sb.append('0');
        if (frac < 100L) sb.append('0');
        if (frac < 10L) sb.append('0');
        sb.append(frac);
        pw.println(sb.toString());
    }

    public void reset() {
        hasPrevBasis = false;
        hasPrevAoA = false;
        filtPitchRate = 0.0;
        filtYawRate = 0.0;
        filtRollRate = 0.0;
        instYawRate = 0.0;
        prevPitchRate = 0.0;
        prevYawRate = 0.0;
        prevRollRate = 0.0;
        filtPitchAcc = 0.0;
        filtYawAcc = 0.0;
        filtRollAcc = 0.0;
        prevAoA = 0.0;
        filtAoARate = 0.0;
        elevTrim = 0.0;
        rudTrim = 0.0;
        smoothElevCap = maxAutoElev;
        manualPitchRamp = 0.0;
        manualYawRamp = 0.0;
        stallLimiting = false;
        lastElevator = 0.0f;
        lastAileron = 0.0f;
        lastRudder = 0.0f;
    }

    public void update(
            FlightModelMain fm,
            float dt,
            Vector3d aimDir,
            WTConfig cfg,
            boolean keyPitchDown,
            boolean keyPitchUp,
            boolean keyRollLeft,
            boolean keyRollRight,
            boolean keyYawLeft,
            boolean keyYawRight) {
        if (fm == null || fm.CT == null || fm.Or == null || dt <= 0.0001f || dt > 0.25f) {
            return;
        }
        if (!headlessMode) {
            pollGainsFile();
        }
        Controls ct = fm.CT;
        double dtd = (double) dt;

        // 1. Orthonormal body basis in world space
        c0.set(1.0, 0.0, 0.0);
        c1.set(0.0, 1.0, 0.0);
        c2.set(0.0, 0.0, 1.0);
        fm.Or.transformInv(c0);
        fm.Or.transformInv(c1);
        fm.Or.transformInv(c2);
        fwd.set(c0.x, c1.x, c2.x);
        left.set(c0.y, c1.y, c2.y);
        up.set(c0.z, c1.z, c2.z);
        normalize(fwd);
        normalize(left);
        normalize(up);
        right.set(-left.x, -left.y, -left.z);

        // 2. Body angular rates (rad/s) & angular acceleration
        if (hasPrevBasis) {
            double invDt = 1.0 / dtd;
            double dfx = (fwd.x - prevFwd.x) * invDt;
            double dfy = (fwd.y - prevFwd.y) * invDt;
            double dfz = (fwd.z - prevFwd.z) * invDt;
            double dlx = (left.x - prevLeft.x) * invDt;
            double dly = (left.y - prevLeft.y) * invDt;
            double dlz = (left.z - prevLeft.z) * invDt;

            double rawPitchRate = clamp(dfx * up.x + dfy * up.y + dfz * up.z, -8.0, 8.0);
            double rawYawRate   = clamp(dfx * right.x + dfy * right.y + dfz * right.z, -8.0, 8.0);
            double rawRollRate  = clamp(dlx * up.x + dly * up.y + dlz * up.z, -12.0, 12.0);

            // Zero-lag instantaneous body yaw rate from fm.getW().z (auto-sign-verified against rawYawRate)
            instYawRate = rawYawRate;
            Vector3d fmW = fm.getW();
            if (fmW != null) {
                double wz = clamp(fmW.z, -8.0, 8.0);
                if (wYawSign == 0 && Math.abs(rawYawRate) > 0.05 && Math.abs(wz) > 0.05) {
                    if (Math.abs(wz - rawYawRate) < 0.35 * Math.abs(rawYawRate)) wYawSign = 1;
                    else if (Math.abs(-wz - rawYawRate) < 0.35 * Math.abs(rawYawRate)) wYawSign = -1;
                }
                if (wYawSign != 0) {
                    instYawRate = wz * (double) wYawSign;
                }
            }

            double alpha = clamp(dtd * 50.0, 0.40, 0.90);
            filtPitchRate += (rawPitchRate - filtPitchRate) * alpha;
            filtYawRate   += (rawYawRate   - filtYawRate)   * alpha;
            filtRollRate  += (rawRollRate  - filtRollRate)  * alpha;

            double accAlpha = clamp(dtd * 18.0, 0.15, 0.50);
            filtPitchAcc += (clamp((filtPitchRate - prevPitchRate) * invDt, -25.0, 25.0) - filtPitchAcc) * accAlpha;
            filtYawAcc   += (clamp((filtYawRate   - prevYawRate)   * invDt, -25.0, 25.0) - filtYawAcc)   * accAlpha;
            filtRollAcc  += (clamp((filtRollRate  - prevRollRate)  * invDt, -40.0, 40.0) - filtRollAcc)  * accAlpha;
            prevPitchRate = filtPitchRate;
            prevYawRate   = filtYawRate;
            prevRollRate  = filtRollRate;
        } else {
            hasPrevBasis = true;
            filtPitchRate = 0.0;
            filtYawRate = 0.0;
            filtRollRate = 0.0;
            instYawRate = 0.0;
            prevPitchRate = 0.0;
            prevYawRate = 0.0;
            prevRollRate = 0.0;
            filtPitchAcc = 0.0;
            filtYawAcc = 0.0;
            filtRollAcc = 0.0;
        }
        prevFwd.set(fwd);
        prevLeft.set(left);

        // 3. Speed authority & dynamic-pressure gain schedule (uncapped 90..1800 km/h with true 1/V^2 overspeed protection)
        double speedKmh = (double) fm.getSpeedKMH();
        double airAuthority = smoothstep(35.0, 95.0, speedKmh) * (double) cfg.instructorStrength;
        double vmaxKmh = getVmaxKmh(fm);
        double effQRef = qRefSpeed;
        if (vmaxKmh > 60.0) {
            if (vmaxKmh < 340.0) {
                effQRef = clamp(vmaxKmh * 0.72, 100.0, qRefSpeed);
            } else if (vmaxKmh > 750.0) {
                effQRef = clamp(vmaxKmh * 0.65, qRefSpeed, 950.0);
            }
        }
        double spdClamped = clamp(speedKmh, 90.0, 2400.0);
        double overspeedStart = (vmaxKmh > 60.0)
            ? Math.max(effQRef * 1.18, vmaxKmh * 0.90)
            : (effQRef * 1.25);
        lastOverspeedFrac = smoothstep(overspeedStart, overspeedStart * 1.35, speedKmh);
        double qGain;
        if (spdClamped <= effQRef) {
            qGain = clamp(Math.pow(effQRef / spdClamped, qScaleExp), 1.0, 1.65);
        } else {
            double baseQ = Math.pow(effQRef / spdClamped, qHighExp);
            double fullInvQ = (effQRef * effQRef) / (spdClamped * spdClamped);
            double ovW = smoothstep(effQRef * 1.05, overspeedStart, spdClamped);
            double targetQ = baseQ + (Math.min(baseQ, fullInvQ) - baseQ) * ovW;
            if (spdClamped > overspeedStart) {
                targetQ *= (overspeedStart / spdClamped);
            }
            qGain = clamp(targetQ, 0.14, 1.0);
        }

        // 4. Local-space geometry & AoA/AoS
        double localFwd   = dot(aimDir, fwd);
        double localRight = dot(aimDir, right);
        double localUp    = dot(aimDir, up);
        double angleOffTargetDeg = Math.toDegrees(Math.acos(clamp(localFwd, -1.0, 1.0)));

        double pitchErrRad = Math.atan2(localUp, Math.max(localFwd, 0.08));
        double yawErrRad   = Math.atan2(localRight, Math.max(localFwd, 0.12));

        double aoaDeg = (double) fm.getAOA();
        double aoaRad = Math.toRadians(aoaDeg);
        double aosRad = Math.toRadians((double) fm.getAOS());
        double autoLvl = clamp((double) cfg.autoLevelStrength, 0.0, 2.0);

        // 5. Track filtered AoA rate & integrating AoA elevator governor
        if (hasPrevAoA) {
            double rawAoARate = clamp((aoaDeg - prevAoA) / dtd, -120.0, 120.0);
            double aoaAlpha = clamp(dtd * 18.0, 0.18, 0.55);
            filtAoARate += (rawAoARate - filtAoARate) * aoaAlpha;
        } else {
            hasPrevAoA = true;
            filtAoARate = 0.0;
        }
        prevAoA = aoaDeg;

        double aoaCrit = (fm.AOA_Crit > 6.0f && fm.AOA_Crit < 40.0f) ? (double) fm.AOA_Crit : 16.0;
        double pitchAuth = (refSensPitch > 0.0 && fm.SensPitch > refSensPitch)
            ? clamp(refSensPitch / (double) fm.SensPitch, 0.45, 1.0)
            : 1.0;
        double predAoA = aoaDeg + Math.max(0.0, filtAoARate) * 0.06;
        double aoaFrac = predAoA / aoaCrit;

        double aoaErr = aoaFrac - aoaLimitStart;
        if (aoaErr > 0.02) {
            smoothElevCap -= (aoaErr - 0.02) * 7.0 * dtd;
        } else if (aoaErr < -0.02) {
            double upRate = (angleOffTargetDeg < 6.0) ? 3.5 : 1.6;
            smoothElevCap += (-aoaErr - 0.02) * upRate * dtd;
        }
        smoothElevCap = clamp(smoothElevCap, 0.28, maxAutoElev);
        stallLimiting = (aoaErr > 0.02) || (smoothElevCap < maxAutoElev - 0.04);

        // 6. Compute predictive pitch/roll + decoupled yaw commands (reuse tmpCmds: zero alloc per tick)
        double[] cmds = tmpCmds;
        computePredictiveCommands(dtd, qGain, airAuthority, pitchAuth, aimDir, angleOffTargetDeg,
            localUp, localRight, aoaRad, aosRad, autoLvl, cmds);

        double elevCmd = clamp(cmds[0] * airAuthority, -maxAutoElev, smoothElevCap);
        double ailCmd  = clamp(cmds[1] * airAuthority, -1.0, 1.0);
        double rudCmd  = clamp(cmds[2] * airAuthority, -1.0, 1.0);

        // Compensate IL-2's ~75-90 ms rudder actuator slew lag using actual surface deflection ct.getRudder()
        // Shut lead down completely in overspeed so high-q phase-lagged sign reversals are never amplified
        if (rudLeadGain > 0.0 && !keyYawLeft && !keyYawRight) {
            double actRud = (double) (ct.getRudder() - ct.getTrimRudderControl());
            if (cfg.invertRudder) actRud = -actRud;
            double kLead = clamp(rudLeadGain, 0.0, 0.90) * (1.0 - lastOverspeedFrac);
            rudCmd = clamp(rudCmd + kLead * (rudCmd - actRud), -1.0, 1.0);
        }

        // 7. Manual Keyboard Overrides (WASD smoothly ramped & stall-protected; QE roll instant)
        double targetManPitch = 0.0;
        if (keyPitchUp && !keyPitchDown) targetManPitch = smoothElevCap;
        else if (keyPitchDown && !keyPitchUp) targetManPitch = -0.72;
        double mpRate = (targetManPitch != 0.0) ? 20.0 : 22.0;
        manualPitchRamp += (targetManPitch - manualPitchRamp) * (1.0 - Math.exp(-mpRate * dtd));
        if (keyPitchUp || keyPitchDown) {
            elevCmd = manualPitchRamp;
        }

        if (keyRollRight && !keyRollLeft) ailCmd = 1.0;
        else if (keyRollLeft && !keyRollRight) ailCmd = -1.0;

        double targetManYaw = 0.0;
        if (keyYawRight && !keyYawLeft) targetManYaw = 0.65;
        else if (keyYawLeft && !keyYawRight) targetManYaw = -0.65;
        double myRate = (targetManYaw != 0.0) ? 20.0 : 22.0;
        manualYawRamp += (targetManYaw - manualYawRamp) * (1.0 - Math.exp(-myRate * dtd));
        if (keyYawRight || keyYawLeft) {
            rudCmd = manualYawRamp;
        }

        float fElev = (float) clamp(cfg.invertElevator ? -elevCmd : elevCmd, -1.0, 1.0);
        float fAil  = (float) clamp(cfg.invertAileron  ? -ailCmd  : ailCmd,  -1.0, 1.0);
        float fRud  = (float) clamp(cfg.invertRudder   ? -rudCmd  : rudCmd,  -1.0, 1.0);

        ct.ElevatorControl = fElev;
        ct.AileronControl  = fAil;
        ct.RudderControl   = fRud;

        lastElevator = fElev;
        lastAileron  = fAil;
        lastRudder   = fRud;

        lastTotalErrDeg = angleOffTargetDeg;
        lastPitchErrDeg = Math.toDegrees(pitchErrRad);
        lastYawErrDeg   = Math.toDegrees(yawErrRad);
        lastRollErrDeg  = Math.toDegrees(Math.asin(clamp(right.z, -1.0, 1.0)));
        lastPitchRateDeg = Math.toDegrees(filtPitchRate);
        lastYawRateDeg   = Math.toDegrees(instYawRate);
        lastRollRateDeg  = Math.toDegrees(filtRollRate);
        lastNoseAzDeg = Math.toDegrees(Math.atan2(fwd.y, fwd.x));
        lastNoseElDeg = Math.toDegrees(Math.asin(clamp(fwd.z, -1.0, 1.0)));
        lastPitchInteg = elevTrim;
        lastYawInteg   = rudTrim;
    }

    private void computePredictiveCommands(
            double dt, double qGain, double auth, double pitchAuth, Vector3d aimDir,
            double curErrDeg, double curUp, double curRight,
            double aoaRad, double aosRad, double autoLvl, double[] out) {
        double wP = filtPitchRate;
        double wY = filtYawRate;
        double wR = filtRollRate;
        double accScale = predAccWeight * (1.0 - 0.65 * lastOverspeedFrac);
        double aP = filtPitchAcc * accScale;
        double aY = filtYawAcc   * accScale;
        double aR = filtRollAcc  * accScale;

        double pFx = fwd.x,   pFy = fwd.y,   pFz = fwd.z;
        double pRx = right.x, pRy = right.y, pRz = right.z;
        double pUx = up.x,    pUy = up.y,    pUz = up.z;

        int nSteps = predSteps;
        if (nSteps < 1) nSteps = 1;
        if (nSteps > 30) nSteps = 30;
        double dtStep = predStepDt;

        double elevVal = 0.0;
        double ailVal = 0.0;

        // Multi-step predictive SO(3) orientation rollout for Pitch & Roll
        for (int i = 0; i < nSteps; i++) {
            double lFwd   = aimDir.x * pFx + aimDir.y * pFy + aimDir.z * pFz;
            double lRight = aimDir.x * pRx + aimDir.y * pRy + aimDir.z * pRz;
            double lUp    = aimDir.x * pUx + aimDir.y * pUy + aimDir.z * pUz;
            double predErrDeg = Math.toDegrees(Math.acos(clamp(lFwd, -1.0, 1.0)));

            double pSig = (lFwd >= 0.0) ? lUp : (lUp >= 0.0 ? 1.0 : -0.5);
            // Roll-alignment pull gate on large turns (avoids negative-G push while rolling into descending turns)
            if (predErrDeg > 12.0 && lFwd >= 0.0) {
                double lat = Math.sqrt(lUp * lUp + lRight * lRight);
                if (lat > 1e-6) {
                    double upFrac = lUp / lat;
                    double gate = (upFrac >= 0.0)
                        ? smoothstep(0.18, 0.58, upFrac)
                        : smoothstep(0.68, 0.94, -upFrac);
                    double blend = smoothstep(12.0, 22.0, predErrDeg);
                    pSig *= (1.0 - blend) + blend * gate;
                }
            }
            elevVal = pSig * predElevCoeff;

            // Wings-level blend: full roll-in on turns, gentle +-0.45 rollout when on target
            double aggRoll = lRight * predAilCoeff;
            double lvlRoll = clamp(((pUz >= -0.1) ? pRz : (pRz >= 0.0 ? 1.0 : -1.0)) * predLevelGain * autoLvl, -0.45, 0.45);
            double turnW = smoothstep(0.0, predLevelDeg, predErrDeg);
            ailVal = lvlRoll + (aggRoll - lvlRoll) * turnW;

            // Guard against unintentional over-bank (>96 deg) on level/climbing turns
            if (pUz < -0.10 && aimDir.z >= (pFz - 0.05)) {
                double guard = smoothstep(-0.10, -0.22, pUz);
                if (pRz < 0.0 && ailVal > 0.0) ailVal *= (1.0 - guard);
                else if (pRz > 0.0 && ailVal < 0.0) ailVal *= (1.0 - guard);
            }

            // Integrate angular speed & orthonormal frame forward by dtStep
            wP += aP * dtStep;
            wY += aY * dtStep;
            wR += aR * dtStep;
            aP *= 0.85;
            aY *= 0.85;
            aR *= 0.85;

            double dP = wP * dtStep;
            double dY = wY * dtStep;
            double dR = wR * dtStep;

            double nFx = pFx + dP * pUx + dY * pRx;
            double nFy = pFy + dP * pUy + dY * pRy;
            double nFz = pFz + dP * pUz + dY * pRz;
            double fLen = Math.sqrt(nFx * nFx + nFy * nFy + nFz * nFz);
            if (fLen > 1e-9) { nFx /= fLen; nFy /= fLen; nFz /= fLen; }

            double nUx = pUx - dP * pFx + dR * pRx;
            double nUy = pUy - dP * pFy + dR * pRy;
            double nUz = pUz - dP * pFz + dR * pRz;
            double dotFU = nFx * nUx + nFy * nUy + nFz * nUz;
            nUx -= dotFU * nFx;
            nUy -= dotFU * nFy;
            nUz -= dotFU * nFz;
            double uLen = Math.sqrt(nUx * nUx + nUy * nUy + nUz * nUz);
            if (uLen > 1e-9) { nUx /= uLen; nUy /= uLen; nUz /= uLen; }

            double nRx = nFy * nUz - nFz * nUy;
            double nRy = nFz * nUx - nFx * nUz;
            double nRz = nFx * nUy - nFy * nUx;

            pFx = nFx; pFy = nFy; pFz = nFz;
            pUx = nUx; pUy = nUy; pUz = nUz;
            pRx = nRx; pRy = nRy; pRz = nRz;
        }

        // Settled auto-trim + AoA/AoS weathercock feedforward + rate damping
        updateTrim(dt, auth, curUp, curRight, curErrDeg, 18.0, 20.0, 0.06, 0.07);
        double bankLevelW = smoothstep(0.65, 0.94, up.z);
        double fineYawW = smoothstep(16.0, 3.0, curErrDeg) * bankLevelW;
        double bankW = 1.0 - bankLevelW;
        // Above cruise speed (qGain < 1.0), scale rate damping by qGain and taper further in deep overspeed
        // so fixed ~90 ms actuator lag cannot turn rate damping into 2.5-3 Hz positive feedback
        double dampQ = (qGain < 1.0) ? (qGain * (1.0 - 0.50 * lastOverspeedFrac)) : Math.sqrt(qGain);

        double aoaFF = clamp(aoaRad * aoaFFGain, -0.45, 0.45) * qGain;

        // Decoupled yaw law (independent of pitch/roll Steps*dt rollout, preventing phase-lag pumping)
        double fineRudP = curRight * fineYawW * predRudCoeff * qGain;
        // Gate banked lateral rudder until wings align with turn plane (|curRight| < ~20 deg) so roll-in
        // NEVER slams full bottom-rudder into the ground, plus direct anti-sag top-rudder when nose drops below aim!
        double alignW = smoothstep(0.45, 0.15, Math.abs(curRight));
        double noseSag = Math.max(0.0, aimDir.z - fwd.z);
        double antiSagRud = right.z * (bankGravRudGain + clamp(noseSag * 3.5, 0.0, 0.55)) * Math.min(1.0, qGain);
        double bankRudP = (curRight * alignW * bankTopRudGain * qGain + antiSagRud) * bankW;
        double bankYawDamper = (-aosRad * 0.25 * Math.min(1.0, qGain) - instYawRate * yawDampBank * dampQ) * (1.0 - fineYawW);
        double fineYawComp = (clamp(aosRad * aosFFGain, -0.55, 0.55) * qGain - instYawRate * yawDampFine * dampQ) * fineYawW;

        double finePitchW = smoothstep(22.0, 8.0, curErrDeg);
        double pitchDamp = pitchDampTurn + (pitchDampFine - pitchDampTurn) * finePitchW;

        out[0] = (elevVal * qGain + aoaFF - filtPitchRate * pitchDamp * dampQ) * pitchAuth + elevTrim;
        out[1] = ailVal * qGain - filtRollRate * rollDamp * dampQ;
        out[2] = fineRudP + bankRudP + bankYawDamper + fineYawComp + rudTrim;
    }

    private double getVmaxKmh(FlightModelMain fm) {
        if (fm != null && fm.Vmax > 15.0f) {
            return (double) fm.Vmax * 3.6;
        }
        return 0.0;
    }

    private void updateTrim(
            double dt, double auth, double pErr, double yErr, double errDeg,
            double kiP, double kiY, double pRateGate, double yRateGate) {
        if (auth > 0.5 && Math.abs(pErr) < 0.05 && Math.abs(filtPitchRate) < pRateGate) {
            double w = smoothstep(pRateGate, 0.0, Math.abs(filtPitchRate));
            double kp = (pErr * elevTrim < 0.0) ? (kiP * 1.4) : kiP;
            elevTrim = clamp(elevTrim + pErr * dt * kp * w, -0.60, 0.60);
        }
        if (auth > 0.5 && Math.abs(yErr) < 0.06 && errDeg < 6.0 && Math.abs(instYawRate) < yRateGate) {
            double w = smoothstep(yRateGate, 0.0, Math.abs(instYawRate));
            double ky = (yErr * rudTrim < 0.0) ? (kiY * 1.4) : kiY;
            rudTrim = clamp(rudTrim + yErr * dt * ky * w, -0.55, 0.55);
        }
    }

    private static double dot(Vector3d a, Vector3d b) {
        return a.x * b.x + a.y * b.y + a.z * b.z;
    }

    private static void normalize(Vector3d v) {
        double len = Math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
        if (len > 1e-9) {
            v.x /= len;
            v.y /= len;
            v.z /= len;
        }
    }

    private static double clamp(double v, double lo, double hi) {
        if (v < lo) return lo;
        if (v > hi) return hi;
        return v;
    }

    private static double smoothstep(double edge0, double edge1, double x) {
        double t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0);
        return t * t * (3.0 - 2.0 * t);
    }
}
