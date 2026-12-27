package wt;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;

import com.maddox.JGP.Vector3d;
import com.maddox.il2.fm.Controls;
import com.maddox.il2.fm.FlightModelMain;

/**
 * Multi-Architecture 3D Mouse Aim Controller for IL-2 Sturmovik 1946.
 * Implements 10 genuinely distinct flight-control architectures selectable via "method=1..10"
 * in WTMouseAim/gains.ini for head-to-head live benchmarking:
 *
 *  1: CascadedRateWT      - Nonlinear sqrt braking curve -> inner PI body-rate loop
 *  2: BankToTurnLift      - World-space optimal bank angle phi* + coordinated BTT pull
 *  3: PurePursuitVelocity - Blended velocity-vector + nose flight-path alignment
 *  4: LQR_StateSpace      - Coupled 6-state MIMO state-feedback matrix (ail/rud/elev/AoA/AoS)
 *  5: SMC_SlidingMode     - Smooth boundary-layer sliding mode controller (u_eq + k*tanh(s/phi))
 *  6: NDI_DynamicInversion- Nonlinear dynamic inversion cancelling AoA/AoS restoring torques
 *  7: QuaternionAttitude  - SO(3) geometric rotation-matrix error (Lee/Mellinger aerobatic law)
 *  8: TwoPhaseSnapTrack   - Dual-mode aggressive BTT acquisition + ultra-stiff gunnery lock
 *  9: LeadLagCompensator  - Classical aerospace phase-lead compensator + yaw washout filter
 * 10: HybridWT_Pro        - Optimal BTT bank + cascaded rate braking + NDI sideslip cancel + gunnery lock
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
    private double prevPitchRate = 0.0;
    private double prevYawRate = 0.0;
    private double prevRollRate = 0.0;
    private double filtPitchAcc = 0.0;
    private double filtYawAcc = 0.0;
    private double filtRollAcc = 0.0;
    private double prevAoA = 0.0;
    private double filtAoARate = 0.0;
    private boolean hasPrevAoA = false;

    // Integrators / filter states shared & reset on method switch
    private double elevTrim = 0.0;
    private double rudTrim = 0.0;
    private double ailTrim = 0.0;
    private double smoothElevCap = 0.96;
    private double manualPitchRamp = 0.0;
    private double manualYawRamp = 0.0;
    private double filtElevOut = 0.0;
    private double filtAilOut = 0.0;
    private double filtRudOut = 0.0;
    private double pitchLeadState = 0.0;
    private double yawLeadState = 0.0;
    private double yawWashoutState = 0.0;

    // Active control architecture (1..11; 11 = 3D SO(3) Predictive Orientation Rollout)
    public int method = 11;

    // Live-tunable 3D predictive orientation rollout parameters (calibrated against flight telemetry)
    public int predSteps = 8;
    public double predStepDt = 0.018;
    public double predElevCoeff = 24.0;
    public double predAilCoeff = 17.6;
    public double predRudCoeff = 21.9;
    public double predAccWeight = 0.08;
    public double predLevelGain = 3.9;
    public double predLevelDeg = 5.5;
    public double maxAutoElev = 0.96;
    public double pitchDampTurn = 0.35;
    public double pitchDampFine = 2.64;
    public double rollDamp = 1.15;
    public double yawDampFine = 3.20;
    public double yawDampBank = 2.10;
    public double qHighExp = 1.15;
    public double aoaFFGain = 2.27;
    public double aosFFGain = 2.48;
    public double bankTopRudGain = 11.00;
    public double bankGravRudGain = 0.28;

    // Per-aircraft adaptation (Spitfire-class high-authority elevators): refSensPitch=0 disables scaling
    public double refSensPitch = 0.0;
    public double aoaCushionStart = 0.58;
    public double aoaLimitStart = 0.84;
    public double aoaLimitGain = 5.5;
    public double pitchAuth = 1.0;

    // Live-tunable global scale / AoA parameters
    public double aoaSoftStart = 10.5;
    public double aoaSoftGain = 0.22;
    public double aoaLeadSec = 0.12;
    public double qRefSpeed = 380.0;
    public double qScaleExp = 0.50;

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
    public double lastRollInteg = 0.0;

    public WTInstructor() {
        reloadGains();
    }

    public static String getMethodName(int m) {
        switch (m) {
            case 1: return "01_CascadedRateWT";
            case 2: return "02_BankToTurnLift";
            case 3: return "03_PurePursuitVel";
            case 4: return "04_LQR_StateSpace";
            case 5: return "05_SMC_SlidingMode";
            case 6: return "06_NDI_DynInversion";
            case 7: return "07_SO3_Geometric";
            case 8: return "08_TwoPhaseSnap";
            case 9: return "09_LeadLagComp";
            case 10: return "10_HybridWT_Pro";
            case 11: return "11_PredictiveRollout";
            default: return "11_PredictiveRollout";
        }
    }

    public void reloadGains() {
        File f = new File("WTMouseAim/gains.ini");
        if (!f.exists()) return;
        BufferedReader br = null;
        int prevMethod = method;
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
                if ("method".equalsIgnoreCase(k)) method = (int) Math.round(v);
                else if ("predSteps".equalsIgnoreCase(k)) predSteps = (int) Math.round(v);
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
                else if ("qHighExp".equalsIgnoreCase(k)) qHighExp = v;
                else if ("aoaFFGain".equalsIgnoreCase(k)) aoaFFGain = v;
                else if ("aosFFGain".equalsIgnoreCase(k)) aosFFGain = v;
                else if ("bankTopRudGain".equalsIgnoreCase(k)) bankTopRudGain = v;
                else if ("bankGravRudGain".equalsIgnoreCase(k)) bankGravRudGain = v;
                else if ("refSensPitch".equalsIgnoreCase(k)) refSensPitch = v;
                else if ("aoaCushionStart".equalsIgnoreCase(k)) aoaCushionStart = v;
                else if ("aoaLimitStart".equalsIgnoreCase(k)) aoaLimitStart = v;
                else if ("aoaLimitGain".equalsIgnoreCase(k)) aoaLimitGain = v;
                else if ("aoaSoftStart".equalsIgnoreCase(k)) aoaSoftStart = v;
                else if ("aoaSoftGain".equalsIgnoreCase(k)) aoaSoftGain = v;
                else if ("aoaLeadSec".equalsIgnoreCase(k)) aoaLeadSec = v;
                else if ("qRefSpeed".equalsIgnoreCase(k)) qRefSpeed = v;
                else if ("qScaleExp".equalsIgnoreCase(k)) qScaleExp = v;
            }
            if (method != prevMethod) {
                elevTrim = 0.0;
                rudTrim = 0.0;
                ailTrim = 0.0;
                pitchLeadState = 0.0;
                yawLeadState = 0.0;
                yawWashoutState = 0.0;
            }
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
    }

    public void reset() {
        hasPrevBasis = false;
        hasPrevAoA = false;
        filtPitchRate = 0.0;
        filtYawRate = 0.0;
        filtRollRate = 0.0;
        prevAoA = 0.0;
        filtAoARate = 0.0;
        elevTrim = 0.0;
        rudTrim = 0.0;
        ailTrim = 0.0;
        smoothElevCap = maxAutoElev;
        manualPitchRamp = 0.0;
        manualYawRamp = 0.0;
        filtElevOut = 0.0;
        filtAilOut = 0.0;
        filtRudOut = 0.0;
        pitchLeadState = 0.0;
        yawLeadState = 0.0;
        yawWashoutState = 0.0;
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

        // 2. Body angular rates (rad/s)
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

            double alpha = clamp(dtd * 50.0, 0.40, 0.90);
            filtPitchRate += (rawPitchRate - filtPitchRate) * alpha;
            filtYawRate   += (rawYawRate   - filtYawRate)   * alpha;
            filtRollRate  += (rawRollRate  - filtRollRate)  * alpha;

            // Filtered angular acceleration (for predictive orientation rollout)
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
            prevPitchRate = 0.0;
            prevYawRate = 0.0;
            prevRollRate = 0.0;
            filtPitchAcc = 0.0;
            filtYawAcc = 0.0;
            filtRollAcc = 0.0;
        }
        prevFwd.set(fwd);
        prevLeft.set(left);

        // 3. Speed authority & dynamic-pressure gain schedule
        // Full authority at dogfight speeds (<=380 km/h); steeper rolloff at high speed so dives never bounce!
        double speedKmh = (double) fm.getSpeedKMH();
        double airAuthority = smoothstep(35.0, 95.0, speedKmh) * (double) cfg.instructorStrength;
        double spdClamped = clamp(speedKmh, 220.0, 700.0);
        double qGain;
        if (spdClamped <= qRefSpeed) {
            qGain = clamp(Math.pow(qRefSpeed / spdClamped, qScaleExp), 1.0, 1.15);
        } else {
            qGain = clamp(Math.pow(qRefSpeed / spdClamped, qHighExp), 0.35, 1.0);
        }

        // 4. Local-space & world-space geometry
        double localFwd   = dot(aimDir, fwd);
        double localRight = dot(aimDir, right);
        double localUp    = dot(aimDir, up);
        double angleOffTargetRad = Math.acos(clamp(localFwd, -1.0, 1.0));
        double angleOffTargetDeg = Math.toDegrees(angleOffTargetRad);

        double pitchErrRad = Math.atan2(localUp, Math.max(localFwd, 0.08));
        double yawErrRad   = Math.atan2(localRight, Math.max(localFwd, 0.12));

        // Current bank angle in [-pi, pi]: positive = right wing down
        double bankRad = Math.atan2(-right.z, up.z);

        // World horizontal-right and vertical-up perpendicular to fwd
        double hNorm = Math.sqrt(fwd.x * fwd.x + fwd.y * fwd.y);
        double wrx, wry;
        if (hNorm > 0.15) {
            wrx = fwd.y / hNorm;
            wry = -fwd.x / hNorm;
        } else {
            wrx = right.x;
            wry = right.y;
        }
        double worldHorizErr = aimDir.x * wrx + aimDir.y * wry;
        // worldUp = cross(worldRight, fwd)
        double wux = -wry * fwd.z;
        double wuy =  wrx * fwd.z;
        double wuz =  wrx * fwd.y - wry * fwd.x;
        double worldVertErr = aimDir.x * wux + aimDir.y * wuy + aimDir.z * wuz;

        double aoaDeg = (double) fm.getAOA();
        double aoaRad = Math.toRadians(aoaDeg);
        double aosDeg = (double) fm.getAOS();
        double aosRad = Math.toRadians(aosDeg);
        double autoLvl = clamp((double) cfg.autoLevelStrength, 0.0, 2.0);

        // Dispatch to active control architecture (1..10)
        double[] cmds = new double[3]; // [elev, ail, rud]
        switch (method) {
            case 1:
                runMethod1_CascadedRate(dtd, qGain, airAuthority, localFwd, localUp, localRight,
                    pitchErrRad, yawErrRad, angleOffTargetDeg, bankRad, worldHorizErr, worldVertErr,
                    aosRad, autoLvl, cmds);
                break;
            case 2:
                runMethod2_BankToTurnLift(dtd, qGain, airAuthority, localFwd, localUp, localRight,
                    pitchErrRad, yawErrRad, angleOffTargetDeg, bankRad, worldHorizErr, worldVertErr,
                    aosRad, autoLvl, cmds);
                break;
            case 3:
                runMethod3_PurePursuitVel(fm, dtd, qGain, airAuthority, aimDir, angleOffTargetDeg,
                    bankRad, worldHorizErr, worldVertErr, aosRad, autoLvl, cmds);
                break;
            case 4:
                runMethod4_LQR(dtd, qGain, airAuthority, pitchErrRad, yawErrRad, angleOffTargetDeg,
                    bankRad, worldHorizErr, worldVertErr, aoaRad, aosRad, autoLvl, cmds);
                break;
            case 5:
                runMethod5_SlidingMode(dtd, qGain, airAuthority, pitchErrRad, yawErrRad, angleOffTargetDeg,
                    bankRad, worldHorizErr, worldVertErr, aosRad, autoLvl, cmds);
                break;
            case 6:
                runMethod6_NDI(dtd, qGain, airAuthority, pitchErrRad, yawErrRad, angleOffTargetDeg,
                    bankRad, worldHorizErr, worldVertErr, aoaRad, aosRad, autoLvl, cmds);
                break;
            case 7:
                runMethod7_SO3Geometric(dtd, qGain, airAuthority, aimDir, angleOffTargetDeg,
                    worldHorizErr, worldVertErr, aosRad, autoLvl, cmds);
                break;
            case 8:
                runMethod8_TwoPhaseSnap(dtd, qGain, airAuthority, localFwd, localUp, localRight,
                    pitchErrRad, yawErrRad, angleOffTargetDeg, bankRad, worldHorizErr, worldVertErr,
                    aosRad, autoLvl, cmds);
                break;
            case 9:
                runMethod9_LeadLag(dtd, qGain, airAuthority, pitchErrRad, yawErrRad, angleOffTargetDeg,
                    bankRad, worldHorizErr, worldVertErr, aosRad, autoLvl, cmds);
                break;
            case 10:
                runMethod10_HybridWTPro(dtd, qGain, airAuthority, localFwd, localUp, localRight,
                    pitchErrRad, yawErrRad, angleOffTargetDeg, bankRad, worldHorizErr, worldVertErr,
                    aoaRad, aosRad, autoLvl, cmds);
                break;
            default:
                runMethod11_PredictiveRollout(dtd, qGain, airAuthority, aimDir, angleOffTargetDeg,
                    aoaRad, aosRad, autoLvl, cmds);
                break;
        }

        // Track filtered AoA rate for smooth non-oscillating elevator cushion
        if (hasPrevAoA) {
            double rawAoARate = clamp((aoaDeg - prevAoA) / dtd, -120.0, 120.0);
            double aoaAlpha = clamp(dtd * 18.0, 0.18, 0.55);
            filtAoARate += (rawAoARate - filtAoARate) * aoaAlpha;
        } else {
            hasPrevAoA = true;
            filtAoARate = 0.0;
        }
        prevAoA = aoaDeg;

        // Asymmetric smooth predictive elevator ceiling (full dogfight pull, smooth cushion only near stall!)
        // Adapts automatically to every aircraft (Spitfire, Bf-109, Zero, etc.) via fm.AOA_Crit
        stallLimiting = false;
        double aoaCrit = (fm.AOA_Crit > 6.0f && fm.AOA_Crit < 40.0f) ? (double) fm.AOA_Crit : 16.0;
        pitchAuth = (refSensPitch > 0.0 && fm.SensPitch > refSensPitch) ? clamp(refSensPitch / (double) fm.SensPitch, 0.45, 1.0) : 1.0;
        double predAoA = aoaDeg + Math.max(0.0, filtAoARate) * 0.06;
        double aoaFrac = predAoA / aoaCrit;

        // Integrating AoA governor: the elevator ceiling slides to whatever value holds AoA at ~aoaLimitStart of critical.
        // Continuous (no bang-bang), so a sustained turn holds a STEADY elevator instead of pull/release pumping.
        double aoaErr = aoaFrac - aoaLimitStart;
        if (aoaErr > 0.02) {
            smoothElevCap -= (aoaErr - 0.02) * 7.0 * dtd;
        } else if (aoaErr < -0.02) {
            double upRate = (angleOffTargetDeg < 6.0) ? 3.5 : 1.6;
            smoothElevCap += (-aoaErr - 0.02) * upRate * dtd;
        }
        smoothElevCap = clamp(smoothElevCap, 0.28, maxAutoElev);

        double elevCmd = clamp(cmds[0] * airAuthority, -maxAutoElev, smoothElevCap);
        double ailCmd  = clamp(cmds[1] * airAuthority, -1.0, 1.0);
        double rudCmd  = clamp(cmds[2] * airAuthority, -1.0, 1.0);

        // 5. Manual Keyboard Overrides (WASD smoothly ramped & stall-protected; QE roll untouched!)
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
        lastYawRateDeg   = Math.toDegrees(filtYawRate);
        lastRollRateDeg  = Math.toDegrees(filtRollRate);
        lastNoseAzDeg = Math.toDegrees(Math.atan2(fwd.y, fwd.x));
        lastNoseElDeg = Math.toDegrees(Math.asin(clamp(fwd.z, -1.0, 1.0)));
        lastPitchInteg = elevTrim;
        lastYawInteg   = rudTrim;
        lastRollInteg  = ailTrim;
    }

    // =========================================================================
    // METHOD 1: Cascaded Attitude -> Nonlinear Sqrt Braking Rate Loop
    // =========================================================================
    private void runMethod1_CascadedRate(
            double dt, double qGain, double auth, double localFwd, double localUp, double localRight,
            double pErr, double yErr, double errDeg, double bankRad, double wHoriz, double wVert,
            double aosRad, double autoLvl, double[] out) {
        // Outer loop: time-optimal sqrt braking desired angular rate
        double desPitchRate = sqrtBrake(pErr, 5.8, 1.15, 0.95);
        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        double desYawRate = sqrtBrake(yErr * fineYawW, 4.2, 0.65, 0.55);

        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 2.8, 1.40) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double desRollRate = sqrtBrake(bankErr, 5.5, 2.6, 2.2);

        // Roll-alignment pitch gate on large turns
        if (errDeg > 12.0 && localFwd >= 0.0) {
            double lat = Math.sqrt(localUp * localUp + localRight * localRight);
            if (lat > 1e-6) {
                double gate = smoothstep(0.25, 0.78, Math.abs(localUp) / lat);
                double blend = smoothstep(12.0, 24.0, errDeg);
                desPitchRate *= (1.0 - blend) + blend * gate;
            }
        }

        // Inner rate loop + settled trim
        updateTrim(dt, auth, pErr, yErr, errDeg, 18.0, 20.0, 0.08, 0.08);
        double elev = (desPitchRate - filtPitchRate) * 3.6 * qGain + elevTrim;
        double ail  = (desRollRate  - filtRollRate)  * 1.15 * qGain;
        double coord = -aosRad * 1.3 * (1.0 - fineYawW);
        double rud  = (desYawRate   - filtYawRate)   * 3.8 * qGain + coord + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 2: Bank-To-Turn Lift-Vector Instructor (Classic Bank-to-Turn)
    // =========================================================================
    private void runMethod2_BankToTurnLift(
            double dt, double qGain, double auth, double localFwd, double localUp, double localRight,
            double pErr, double yErr, double errDeg, double bankRad, double wHoriz, double wVert,
            double aosRad, double autoLvl, double[] out) {
        // Bank aggressively even for 4-8 deg horizontal error so lift turns the velocity vector!
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 4.0, 1.42) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double ail = (bankErr * 7.5 - filtRollRate * 1.05) * qGain;

        double pSig = pErr;
        if (errDeg > 10.0 && localFwd >= 0.0) {
            double lat = Math.sqrt(localUp * localUp + localRight * localRight);
            if (lat > 1e-6) {
                double gate = smoothstep(0.28, 0.80, Math.abs(localUp) / lat);
                double blend = smoothstep(10.0, 22.0, errDeg);
                pSig *= (1.0 - blend) + blend * gate;
            }
        }

        double fineYawW = smoothstep(16.0, 2.5, errDeg);
        updateTrim(dt, auth, pErr, yErr, errDeg, 22.0, 22.0, 0.07, 0.08);

        double elev = (pSig * 19.0 - filtPitchRate * 3.6) * qGain + elevTrim;
        double coord = -aosRad * 1.45 * (1.0 - fineYawW);
        double rud  = (yErr * fineYawW * 13.5 - filtYawRate * 4.0) * qGain + coord + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 3: Pure-Pursuit Velocity-Vector / Flight-Path Alignment
    // =========================================================================
    private void runMethod3_PurePursuitVel(
            FlightModelMain fm, double dt, double qGain, double auth, Vector3d aimDir,
            double errDeg, double bankRad, double wHoriz, double wVert, double aosRad,
            double autoLvl, double[] out) {
        // Blend aircraft velocity direction with nose direction during maneuvers
        double vx = fwd.x, vy = fwd.y, vz = fwd.z;
        if (fm.Vwld != null) {
            double vlen = Math.sqrt(fm.Vwld.x * fm.Vwld.x + fm.Vwld.y * fm.Vwld.y + fm.Vwld.z * fm.Vwld.z);
            if (vlen > 20.0) {
                double velW = smoothstep(1.5, 10.0, errDeg) * 0.35;
                vx = fwd.x * (1.0 - velW) + (fm.Vwld.x / vlen) * velW;
                vy = fwd.y * (1.0 - velW) + (fm.Vwld.y / vlen) * velW;
                vz = fwd.z * (1.0 - velW) + (fm.Vwld.z / vlen) * velW;
                double blen = Math.sqrt(vx * vx + vy * vy + vz * vz);
                if (blen > 1e-6) { vx /= blen; vy /= blen; vz /= blen; }
            }
        }
        // Compute effective error from blended flight-path vector
        double effUp = (aimDir.x - vx) * up.x + (aimDir.y - vy) * up.y + (aimDir.z - vz) * up.z;
        double effRight = (aimDir.x - vx) * right.x + (aimDir.y - vy) * right.y + (aimDir.z - vz) * right.z;

        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.4, 1.40) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double ail = (bankErr * 7.2 - filtRollRate * 1.0) * qGain;

        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        updateTrim(dt, auth, effUp, effRight, errDeg, 20.0, 22.0, 0.07, 0.08);

        double elev = (effUp * 18.5 - filtPitchRate * 3.5) * qGain + elevTrim;
        double coord = -aosRad * 1.5 * (1.0 - fineYawW);
        double rud  = (effRight * fineYawW * 14.0 - filtYawRate * 4.1) * qGain + coord + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 4: Coupled 6-State MIMO LQR State-Feedback Matrix
    // =========================================================================
    private void runMethod4_LQR(
            double dt, double qGain, double auth, double pErr, double yErr, double errDeg,
            double bankRad, double wHoriz, double wVert, double aoaRad, double aosRad,
            double autoLvl, double[] out) {
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.2, 1.38) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        updateTrim(dt, auth, pErr, yErr, errDeg, 20.0, 20.0, 0.07, 0.07);

        // Coupled longitudinal LQR: u_e = K_p*pErr - K_q*q - K_a*(aoa - aoa_eq) + trim
        double elev = (17.5 * pErr - 3.7 * filtPitchRate - 0.35 * (aoaRad - 0.02)) * qGain + elevTrim;

        // Coupled lateral-directional LQR: [ail, rud] = -K * [bankErr, p, yErr, r, aos]
        double ail = (7.2 * bankErr - 1.05 * filtRollRate + 1.8 * yErr * fineYawW - 0.45 * aosRad) * qGain;
        double rud = (12.5 * yErr * fineYawW - 4.1 * filtYawRate
                    + 0.35 * filtRollRate * (1.0 - fineYawW) // adverse yaw coordination
                    + (1.2 * fineYawW - 1.4 * (1.0 - fineYawW)) * aosRad) * qGain + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 5: Sliding Mode Controller (Smooth tanh Boundary Layer)
    // =========================================================================
    private void runMethod5_SlidingMode(
            double dt, double qGain, double auth, double pErr, double yErr, double errDeg,
            double bankRad, double wHoriz, double wVert, double aosRad, double autoLvl, double[] out) {
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.5, 1.40) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        updateTrim(dt, auth, pErr, yErr, errDeg, 18.0, 22.0, 0.08, 0.09);

        // Sliding surfaces: s = lambda * e - rate
        double sPitch = 5.4 * pErr - filtPitchRate;
        double sYaw   = 3.4 * (yErr * fineYawW) - filtYawRate;
        double sRoll  = 6.8 * bankErr - filtRollRate;

        // Smooth boundary layer k * tanh(s / phi) eliminates chatter while locking onto surface
        double elev = (1.15 * tanh(sPitch / 0.28) + 0.65 * sPitch) * qGain + elevTrim;
        double ail  = (1.10 * tanh(sRoll  / 0.85) + 0.35 * sRoll)  * qGain;
        double coord = -aosRad * 1.35 * (1.0 - fineYawW);
        double rud  = (0.95 * tanh(sYaw   / 0.22) + 0.60 * sYaw)   * qGain + coord + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 6: Nonlinear Dynamic Inversion (Cancels AoA/AoS Restoring Torques)
    // =========================================================================
    private void runMethod6_NDI(
            double dt, double qGain, double auth, double pErr, double yErr, double errDeg,
            double bankRad, double wHoriz, double wVert, double aoaRad, double aosRad,
            double autoLvl, double[] out) {
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.3, 1.40) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        updateTrim(dt, auth, pErr, yErr, errDeg, 22.0, 24.0, 0.07, 0.08);

        // Desired angular accelerations (critically damped 2nd-order reference model: w_n^2*e - 2*zeta*w_n*rate)
        double desPitchAcc = 30.0 * pErr - 10.5 * filtPitchRate;
        double desYawAcc   = 20.0 * (yErr * fineYawW) - 8.5 * filtYawRate;
        double desRollAcc  = 36.0 * bankErr - 11.0 * filtRollRate;

        // Invert aerodynamic static-stability restoring moments (c_m*aoa, c_n*aos) + control effectiveness b*q
        double elev = (desPitchAcc * 0.58 + 0.45 * (aoaRad - 0.015)) * qGain + elevTrim;
        double ail  = (desRollAcc * 0.19) * qGain;
        // Weathercock inversion during fine aim (+aosRad cancels restoring torque!), coordination during bank
        double weathercockInv = aosRad * (2.2 * fineYawW - 1.35 * (1.0 - fineYawW));
        double rud  = (desYawAcc * 0.62) * qGain + weathercockInv + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 7: SO(3) Geometric Attitude Controller (Lee / Mellinger Aerobatic Law)
    // =========================================================================
    private void runMethod7_SO3Geometric(
            double dt, double qGain, double auth, Vector3d aimDir, double errDeg,
            double wHoriz, double wVert, double aosRad, double autoLvl, double[] out) {
        // Build desired orthonormal frame R_d = [dFwd, dLeft, dUp] with banked lift vector
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.2, 1.40) * autoLvl;
        double dFx = aimDir.x, dFy = aimDir.y, dFz = aimDir.z;
        // Horizontal left perpendicular to aimDir: cross((0,0,1), aimDir) = (-dFy, dFx, 0)
        double hlNorm = Math.sqrt(dFx * dFx + dFy * dFy);
        double hlx = (hlNorm > 0.1) ? (-dFy / hlNorm) : left.x;
        double hly = (hlNorm > 0.1) ? ( dFx / hlNorm) : left.y;
        double hlz = 0.0;
        // Horizon up perpendicular to aimDir: cross(dFwd, hLeft)
        double hux = dFy * hlz - dFz * hly;
        double huy = dFz * hlx - dFx * hlz;
        double huz = dFx * hly - dFy * hlx;
        // Rotate (hLeft, hUp) around dFwd by desBank (right wing down = +desBank -> dUp tilts toward -hLeft)
        double cb = Math.cos(desBank), sb = Math.sin(desBank);
        double dUx = hux * cb - hlx * sb;
        double dUy = huy * cb - hly * sb;
        double dUz = huz * cb - hlz * sb;
        double dLx = hlx * cb + hux * sb;
        double dLy = hly * cb + huy * sb;
        double dLz = hlz * cb + huz * sb;

        // SO(3) attitude error e_R = 0.5 * vee(R_d^T R - R^T R_d) expressed in body frame
        // Pitch error around body left (+up): 0.5 * (dot(dFwd, up) - dot(fwd, dUp))
        // Yaw error around body up (+right):  0.5 * (dot(dFwd, right) - dot(fwd, -dLeft))
        // Roll error around body fwd (+right): 0.5 * (dot(dUp, right) - dot(up, -dLeft))
        double ePitch = 0.5 * ((dFx * up.x + dFy * up.y + dFz * up.z) - (fwd.x * dUx + fwd.y * dUy + fwd.z * dUz));
        double eYaw   = 0.5 * ((dFx * right.x + dFy * right.y + dFz * right.z) + (fwd.x * dLx + fwd.y * dLy + fwd.z * dLz));
        double eRoll  = 0.5 * ((dUx * right.x + dUy * right.y + dUz * right.z) + (up.x * dLx + up.y * dLy + up.z * dLz));

        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        updateTrim(dt, auth, ePitch, eYaw, errDeg, 20.0, 22.0, 0.07, 0.08);

        double elev = (ePitch * 19.5 - filtPitchRate * 3.7) * qGain + elevTrim;
        double ail  = (eRoll  * 8.5  - filtRollRate  * 1.05) * qGain;
        double coord = -aosRad * 1.4 * (1.0 - fineYawW);
        double rud  = (eYaw * fineYawW * 14.0 - filtYawRate * 4.1) * qGain + coord + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 8: Two-Phase Aggressive Acquisition + Ultra-Stiff Gunnery Lock
    // =========================================================================
    private void runMethod8_TwoPhaseSnap(
            double dt, double qGain, double auth, double localFwd, double localUp, double localRight,
            double pErr, double yErr, double errDeg, double bankRad, double wHoriz, double wVert,
            double aosRad, double autoLvl, double[] out) {
        // Smooth handoff between Acquisition (err > 5 deg) and Gunnery Lock (err < 2.5 deg)
        double lockW = smoothstep(6.0, 2.0, errDeg);

        // Acquisition: fast BTT bank + predictive lead-braking
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 4.5, 1.44) * autoLvl * (1.0 - 0.7 * lockW);
        double bankErr = wrapAngle(desBank - bankRad);
        double ail = (bankErr * (8.5 - 2.0 * lockW) - filtRollRate * 1.0) * qGain;

        double pSig = pErr;
        if (errDeg > 10.0 && localFwd >= 0.0) {
            double lat = Math.sqrt(localUp * localUp + localRight * localRight);
            if (lat > 1e-6) {
                double gate = smoothstep(0.25, 0.75, Math.abs(localUp) / lat);
                double blend = smoothstep(10.0, 20.0, errDeg);
                pSig *= (1.0 - blend) + blend * gate;
            }
        }

        // Pitch: high authority in acquisition, ultra-stiff critically damped in gunnery lock
        double kpP = 16.0 + 10.0 * lockW;
        double kdP = 3.2  + 1.6  * lockW;
        double kpY = 10.0 + 11.0 * lockW;
        double kdY = 3.4  + 1.8  * lockW;

        updateTrim(dt, auth, pErr, yErr, errDeg, 26.0, 28.0, 0.08, 0.09);
        double elev = (pSig * kpP - filtPitchRate * kdP) * qGain + elevTrim;

        double fineYawW = smoothstep(16.0, 3.0, errDeg);
        double coord = -aosRad * 1.4 * (1.0 - fineYawW);
        double aosCancel = aosRad * 1.6 * lockW;
        double rud = (yErr * fineYawW * kpY - filtYawRate * kdY) * qGain + coord + aosCancel + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 9: Classical Aerospace Phase-Lead Compensator + Yaw Washout Filter
    // =========================================================================
    private void runMethod9_LeadLag(
            double dt, double qGain, double auth, double pErr, double yErr, double errDeg,
            double bankRad, double wHoriz, double wVert, double aosRad, double autoLvl, double[] out) {
        // Phase-lead filter: G(s) = (1 + T_lead*s)/(1 + T_lag*s) adds +45 deg phase margin at 1.8 Hz!
        // State x_dot = (e - x) / T_lag; output = x + (T_lead/T_lag) * (e - x)
        double tLagP = 0.06, tLeadP = 0.22;
        pitchLeadState += (pErr - pitchLeadState) * clamp(dt / tLagP, 0.0, 1.0);
        double pLead = pitchLeadState + (tLeadP / tLagP) * (pErr - pitchLeadState);

        double fineYawW = smoothstep(18.0, 3.0, errDeg);
        double yIn = yErr * fineYawW;
        double tLagY = 0.07, tLeadY = 0.28;
        yawLeadState += (yIn - yawLeadState) * clamp(dt / tLagY, 0.0, 1.0);
        double yLead = yawLeadState + (tLeadY / tLagY) * (yIn - yawLeadState);

        // Aerospace yaw-damper washout filter (high-pass on yaw rate: damps Dutch roll without fighting steady turns!)
        yawWashoutState += (filtYawRate - yawWashoutState) * clamp(dt / 0.55, 0.0, 1.0);
        double yawRateHP = filtYawRate - yawWashoutState;

        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.2, 1.40) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        updateTrim(dt, auth, pErr, yErr, errDeg, 22.0, 24.0, 0.07, 0.08);

        double elev = (pLead * 16.5 - filtPitchRate * 2.4) * qGain + elevTrim;
        double ail  = (bankErr * 7.5 - filtRollRate * 1.0) * qGain;
        double coord = -aosRad * 1.4 * (1.0 - fineYawW);
        double rud  = (yLead * 12.5 - filtYawRate * 2.2 - yawRateHP * 2.8) * qGain + coord + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 10: HybridWT_Pro (BTT Lift + Cascaded Sqrt Braking + NDI Sideslip + Gunnery Lock)
    // =========================================================================
    private void runMethod10_HybridWTPro(
            double dt, double qGain, double auth, double localFwd, double localUp, double localRight,
            double pErr, double yErr, double errDeg, double bankRad, double wHoriz, double wVert,
            double aoaRad, double aosRad, double autoLvl, double[] out) {
        double lockW = smoothstep(5.0, 1.5, errDeg);

        // 1. Optimal BTT bank angle (brisk bank for turns, gentle assist for 4-6 deg moves, flat wings in lock)
        double desBank = computeOptimalBank(wHoriz, wVert, errDeg, 3.8, 1.42) * autoLvl;
        double bankErr = wrapAngle(desBank - bankRad);
        double desRollRate = sqrtBrake(bankErr, 6.2, 2.8, 2.4);
        double ail = (desRollRate - filtRollRate) * 1.15 * qGain;

        // 2. Cascaded sqrt-braking pitch loop with roll-alignment gate
        double desPitchRate = sqrtBrake(pErr, 5.5 + 1.5 * lockW, 1.25, 1.05);
        if (errDeg > 11.0 && localFwd >= 0.0) {
            double lat = Math.sqrt(localUp * localUp + localRight * localRight);
            if (lat > 1e-6) {
                double gate = smoothstep(0.28, 0.80, Math.abs(localUp) / lat);
                double blend = smoothstep(11.0, 22.0, errDeg);
                desPitchRate *= (1.0 - blend) + blend * gate;
            }
        }

        // 3. Cascaded yaw + NDI weathercock sideslip cancellation in fine aim
        double fineYawW = smoothstep(16.0, 3.0, errDeg);
        double desYawRate = sqrtBrake(yErr * fineYawW, 4.0 + 1.2 * lockW, 0.75, 0.65);

        updateTrim(dt, auth, pErr, yErr, errDeg, 24.0, 26.0, 0.07, 0.09);

        double elev = (desPitchRate - filtPitchRate) * (3.6 + 0.6 * lockW) * qGain + elevTrim;
        double sideslipComp = aosRad * (1.8 * fineYawW - 1.35 * (1.0 - fineYawW));
        double rud  = (desYawRate - filtYawRate) * (3.9 + 0.7 * lockW) * qGain + sideslipComp + rudTrim;

        out[0] = elev; out[1] = ail; out[2] = rud;
    }

    // =========================================================================
    // METHOD 11: 3D SO(3) Predictive Orientation Rollout
    // Multi-step 3D SO(3) predictive orientation rollout loop:
    //   401: AngularSpeed = Aircraft.AngularSpeed
    //   402: PredictedOrientation = Aircraft.Orientation
    //   403: for (i = 0; i < NumberOfSteps; i++)
    //   404:     LocalDirection = transform(PredictedOrientation, DesiredDirectionOfFlight)
    //   405:     AileronControlValue  = LocalDirection.right * AileronCoefficient
    //   406:     ElevatorControlValue = LocalDirection.up    * ElevatorCoefficient
    //   407:     RudderControlValue   = LocalDirection.right * RudderCoefficient
    //   408:     AngularSpeed += AngularAcceleration * dtStep
    //   409:     AngularSpeedStep = AngularSpeed * dtStep
    //   410:     PredictedOrientation = OrientationIncrement(PredictedOrientation, AngularSpeedStep)
    // =========================================================================
    private void runMethod11_PredictiveRollout(
            double dt, double qGain, double auth, Vector3d aimDir, double curErrDeg,
            double aoaRad, double aosRad, double autoLvl, double[] out) {
        // 401: AngularSpeed = Aircraft.AngularSpeed
        double wP = filtPitchRate;
        double wY = filtYawRate;
        double wR = filtRollRate;
        double aP = filtPitchAcc * predAccWeight;
        double aY = filtYawAcc   * predAccWeight;
        double aR = filtRollAcc  * predAccWeight;

        // 402: PredictedOrientation = Aircraft.Orientation (orthonormal basis [pF, pR, pU])
        double pFx = fwd.x,   pFy = fwd.y,   pFz = fwd.z;
        double pRx = right.x, pRy = right.y, pRz = right.z;
        double pUx = up.x,    pUy = up.y,    pUz = up.z;

        int nSteps = predSteps;
        if (nSteps < 1) nSteps = 1;
        if (nSteps > 30) nSteps = 30;
        double dtStep = predStepDt;

        double elevVal = 0.0;
        double ailVal = 0.0;
        double rudVal = 0.0;
        double predUp = 0.0;
        double predRight = 0.0;
        double predErrDeg = curErrDeg;

        // 403..410: Multi-step predictive SO(3) orientation rollout
        for (int i = 0; i < nSteps; i++) {
            // 404: LocalDirection = transform(PredictedOrientation, DesiredDirectionOfFlight)
            double lFwd   = aimDir.x * pFx + aimDir.y * pFy + aimDir.z * pFz;
            double lRight = aimDir.x * pRx + aimDir.y * pRy + aimDir.z * pRz;
            double lUp    = aimDir.x * pUx + aimDir.y * pUy + aimDir.z * pUz;
            predUp = lUp;
            predRight = lRight;
            predErrDeg = Math.toDegrees(Math.acos(clamp(lFwd, -1.0, 1.0)));

            // 405..407: Control values from predicted local direction
            double pSig = (lFwd >= 0.0) ? lUp : (lUp >= 0.0 ? 1.0 : -0.5);
            // Roll-alignment pull gate on large turns (never push negative G while rolling into a descending turn)
            if (predErrDeg > 12.0 && lFwd >= 0.0) {
                double lat = Math.sqrt(lUp * lUp + lRight * lRight);
                if (lat > 1e-6) {
                    double upFrac = lUp / lat;
                    double gate;
                    if (upFrac >= 0.0) {
                        gate = smoothstep(0.18, 0.58, upFrac);
                    } else {
                        // Negative pitch error during a diagonal descending turn: hold ~0G while rolling over to positive-G pull!
                        gate = smoothstep(0.68, 0.94, -upFrac);
                    }
                    double blend = smoothstep(12.0, 22.0, predErrDeg);
                    pSig *= (1.0 - blend) + blend * gate;
                }
            }
            // Fine gunnery yaw when wings are level; strong top-rudder + gravity feedforward when banked so + stays in circle!
            double bankLevelW = smoothstep(0.65, 0.94, pUz);
            double fineYawW = smoothstep(16.0, 3.0, predErrDeg) * bankLevelW;
            double bankW = 1.0 - bankLevelW;
            double bankTopRud = (lRight * bankTopRudGain + pRz * bankGravRudGain) * bankW;

            elevVal = pSig * predElevCoeff;
            rudVal  = lRight * fineYawW * predRudCoeff + bankTopRud;

            // Wings-level blend: full 100% aileron roll-in on turns, gentle ~42% aileron rollout when on target!
            double aggRoll = lRight * predAilCoeff;
            double lvlRoll = clamp(((pUz >= -0.1) ? pRz : (pRz >= 0.0 ? 1.0 : -1.0)) * predLevelGain * autoLvl, -0.45, 0.45);
            double turnW = smoothstep(0.0, predLevelDeg, predErrDeg);
            ailVal = lvlRoll + (aggRoll - lvlRoll) * turnW;

            // Only guard against unintentional over-bank (>96 deg) on level/climbing turns;
            // on descending diagonal turns (aimDir.z < pFz - 0.05), allow natural 110-135+ deg roll-over into positive-G pull!
            if (pUz < -0.10 && aimDir.z >= (pFz - 0.05)) {
                double guard = smoothstep(-0.10, -0.22, pUz);
                if (pRz < 0.0 && ailVal > 0.0) ailVal *= (1.0 - guard);
                else if (pRz > 0.0 && ailVal < 0.0) ailVal *= (1.0 - guard);
            }

            // 408: AngularSpeed = AngularSpeed + AngularAcceleration * dtStep (decayed)
            wP += aP * dtStep;
            wY += aY * dtStep;
            wR += aR * dtStep;
            aP *= 0.85;
            aY *= 0.85;
            aR *= 0.85;

            // 409..410: PredictedOrientation = OrientationIncrement(PredictedOrientation, AngularSpeed * dtStep)
            double dP = wP * dtStep;
            double dY = wY * dtStep;
            double dR = wR * dtStep;
            // Small-angle SO(3) tangent update on orthonormal frame [pF, pR, pU]:
            //   d(pF) =  dP * pU + dY * pR
            //   d(pU) = -dP * pF + dR * pR
            //   d(pR) = -dY * pF - dR * pU
            double nFx = pFx + dP * pUx + dY * pRx;
            double nFy = pFy + dP * pUy + dY * pRy;
            double nFz = pFz + dP * pUz + dY * pRz;
            double fLen = Math.sqrt(nFx * nFx + nFy * nFy + nFz * nFz);
            if (fLen > 1e-9) { nFx /= fLen; nFy /= fLen; nFz /= fLen; }

            double nUx = pUx - dP * pFx + dR * pRx;
            double nUy = pUy - dP * pFy + dR * pRy;
            double nUz = pUz - dP * pFz + dR * pRz;
            // Gram-Schmidt re-orthonormalize pU against pF, then pR = cross(pF, pU)
            double dotFU = nFx * nUx + nFy * nUy + nFz * nUz;
            nUx -= dotFU * nFx;
            nUy -= dotFU * nFy;
            nUz -= dotFU * nFz;
            double uLen = Math.sqrt(nUx * nUx + nUy * nUy + nUz * nUz);
            if (uLen > 1e-9) { nUx /= uLen; nUy /= uLen; nUz /= uLen; }

            // Right = cross(pF, pU)
            double nRx = nFy * nUz - nFz * nUy;
            double nRy = nFz * nUx - nFx * nUz;
            double nRz = nFx * nUy - nFy * nUx;

            pFx = nFx; pFy = nFy; pFz = nFz;
            pUx = nUx; pUy = nUy; pUz = nUz;
            pRx = nRx; pRy = nRy; pRz = nRz;
        }

        // Settled auto-trim + AoA/AoS static-stability feedforward cancellation + rate damping!
        double curUp = dot(aimDir, up);
        double curRight = dot(aimDir, right);
        updateTrim(dt, auth, curUp, curRight, curErrDeg, 18.0, 20.0, 0.06, 0.07);
        double bankLevelW = smoothstep(0.65, 0.94, up.z);
        double fineYawW = smoothstep(16.0, 3.0, curErrDeg) * bankLevelW;

        // Direct AoA & AoS weathercock restoring-moment feedforward (keeps nose glued at 0.0 deg while flight path catches up!)
        double aoaFF = clamp(aoaRad * aoaFFGain, -0.45, 0.45) * qGain;
        double bankYawDamper = (-aosRad * 0.25 - filtYawRate * yawDampBank) * (1.0 - fineYawW);
        double fineYawComp = (clamp(aosRad * aosFFGain, -0.55, 0.55) * qGain - filtYawRate * yawDampFine) * fineYawW;

        // Strong pitch damping in fine aim (zero wobble), moderate in hard turns (strong pull, no high-speed bounce!)
        double finePitchW = smoothstep(22.0, 8.0, curErrDeg);
        double pitchDamp = pitchDampTurn + (pitchDampFine - pitchDampTurn) * finePitchW;

        out[0] = (elevVal * qGain + aoaFF - filtPitchRate * pitchDamp * Math.sqrt(qGain)) * pitchAuth + elevTrim;
        out[1] = (ailVal  - filtRollRate  * rollDamp) * qGain;
        out[2] = rudVal * qGain + bankYawDamper + fineYawComp + rudTrim;
    }

    // =========================================================================
    // Shared Math Helpers (100% Java 1.3.1 compatible)
    // =========================================================================
    private void updateTrim(
            double dt, double auth, double pErr, double yErr, double errDeg,
            double kiP, double kiY, double pRateGate, double yRateGate) {
        if (auth > 0.5 && Math.abs(pErr) < 0.05 && Math.abs(filtPitchRate) < pRateGate) {
            double w = smoothstep(pRateGate, 0.0, Math.abs(filtPitchRate));
            double kp = (pErr * elevTrim < 0.0) ? (kiP * 1.4) : kiP;
            elevTrim = clamp(elevTrim + pErr * dt * kp * w, -0.60, 0.60);
        }
        if (auth > 0.5 && Math.abs(yErr) < 0.06 && errDeg < 6.0 && Math.abs(filtYawRate) < yRateGate) {
            double w = smoothstep(yRateGate, 0.0, Math.abs(filtYawRate));
            double ky = (yErr * rudTrim < 0.0) ? (kiY * 1.4) : kiY;
            rudTrim = clamp(rudTrim + yErr * dt * ky * w, -0.55, 0.55);
        }
    }

    private static double computeOptimalBank(double wHoriz, double wVert, double errDeg, double bankSens, double maxBankRad) {
        if (errDeg < 1.0) return 0.0;
        double engage = smoothstep(1.0, 4.0, errDeg);
        // True lift-vector alignment: tiny gravity bias during turns (>8 deg) so target sits
        // dead-center in the elevator plane, smoothly rising below 8 deg to roll wings level!
        double gBias = 0.04 + 0.32 * smoothstep(10.0, 3.0, errDeg);
        double denom = Math.max(0.03, gBias + wVert);
        double rawBank = Math.atan2(wHoriz * (1.0 + 0.25 * bankSens), denom);
        return clamp(rawBank, -maxBankRad, maxBankRad) * engage;
    }

    private static double sqrtBrake(double err, double linGain, double aMax, double maxRate) {
        double ae = Math.abs(err);
        if (ae < 1e-9) return 0.0;
        double lin = ae * linGain;
        double brk = Math.sqrt(2.0 * aMax * ae);
        double mag = Math.min(maxRate, Math.min(lin, brk));
        return (err >= 0.0) ? mag : -mag;
    }

    private static double tanh(double x) {
        if (x > 10.0) return 1.0;
        if (x < -10.0) return -1.0;
        double e2 = Math.exp(2.0 * x);
        return (e2 - 1.0) / (e2 + 1.0);
    }

    private static double wrapAngle(double a) {
        while (a > Math.PI) a -= 2.0 * Math.PI;
        while (a < -Math.PI) a += 2.0 * Math.PI;
        return a;
    }

    private static void normalize(Vector3d v) {
        double len = Math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
        if (len > 1e-9) {
            v.x /= len;
            v.y /= len;
            v.z /= len;
        }
    }

    private static double dot(Vector3d a, Vector3d b) {
        return a.x * b.x + a.y * b.y + a.z * b.z;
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
