package wt;

import com.maddox.JGP.Tuple3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.engine.Orientation;
import com.maddox.il2.fm.Controls;
import com.maddox.il2.fm.FlightModelMain;

public class WTTest {
    // Identity orientation mock for testing in standalone Java 1.3.1 JVM
    static class TestOr extends Orientation {
        public void transformInv(Tuple3d t) {
            // Identity: world == body (+X fwd, +Y left, +Z up)
        }
    }

    static class TestFM extends FlightModelMain {
        float speedKmh = 350.0f;
        float aoa = 2.0f;
        float aos = 0.0f;
        public float getSpeedKMH() { return speedKmh; }
        public float getSpeed() { return speedKmh / 3.6f; }
        public float getAOA() { return aoa; }
        public float getAOS() { return aos; }
    }

    public static void main(String[] args) {
        WTConfig cfg = new WTConfig();
        cfg.loadOrCreate("test_MouseAim.ini");
        if (!cfg.enabledByDefault) throw new RuntimeException("Default config failed");

        WTInstructor inst = new WTInstructor();
        TestFM fm = new TestFM();
        fm.CT = new Controls();
        fm.Or = new TestOr();
        fm.q_ = 4500.0f;
        fm.SensPitch = 0.55f;
        fm.SensRoll = 0.38f;
        fm.SensYaw = 0.50f;
        fm.AOA_Crit = 16.0f;

        // 1. Aim straight ahead (+X) at 0 deg AoA -> ~0 control
        fm.aoa = 0.0f;
        Vector3d aim = new Vector3d(1.0, 0.0, 0.0);
        inst.update(fm, 0.02f, aim, cfg, false, false, false, false, false, false);
        assertNear("straight elev", fm.CT.ElevatorControl, 0.0f, 0.05f);
        assertNear("straight ail",  fm.CT.AileronControl,  0.0f, 0.05f);
        assertNear("straight rud",  fm.CT.RudderControl,   0.0f, 0.05f);

        // 2. Aim 15 deg UP -> positive elevator
        double a15 = Math.toRadians(15.0);
        aim.set(Math.cos(a15), 0.0, Math.sin(a15));
        inst.update(fm, 0.02f, aim, cfg, false, false, false, false, false, false);
        if (fm.CT.ElevatorControl <= 0.1f) throw new RuntimeException("Expected +elev on pitch up: " + fm.CT.ElevatorControl);

        // 3. Aim 45 deg RIGHT (-Y in IL-2 right-handed frame) -> positive aileron (roll right)
        double a45 = Math.toRadians(45.0);
        aim.set(Math.cos(a45), -Math.sin(a45), 0.0);
        inst.update(fm, 0.02f, aim, cfg, false, false, false, false, false, false);
        if (fm.CT.AileronControl <= 0.2f) throw new RuntimeException("Expected +ail on right turn: " + fm.CT.AileronControl);

        // 4. Aim 45 deg LEFT (+Y) -> negative aileron (roll left)
        aim.set(Math.cos(a45), Math.sin(a45), 0.0);
        inst.update(fm, 0.02f, aim, cfg, false, false, false, false, false, false);
        if (fm.CT.AileronControl >= -0.2f) throw new RuntimeException("Expected -ail on left turn: " + fm.CT.AileronControl);

        // 5. Fine 0.5 deg RIGHT micro-gunnery aim -> positive rudder, wings level
        double aFine = Math.toRadians(0.5);
        aim.set(Math.cos(aFine), -Math.sin(aFine), 0.0);
        inst.update(fm, 0.02f, aim, cfg, false, false, false, false, false, false);
        if (fm.CT.RudderControl <= 0.01f) throw new RuntimeException("Expected +rud on fine right aim: " + fm.CT.RudderControl);
        assertNear("fine aim wings level", fm.CT.AileronControl, 0.0f, 0.05f);

        // 6. Smooth unchopped auto-elevator cap (no AoA instructor interference)
        fm.aoa = 15.0f;
        aim.set(Math.cos(a15), 0.0, Math.sin(a15));
        inst.update(fm, 0.02f, aim, cfg, false, false, false, false, false, false);
        if (inst.stallLimiting) throw new RuntimeException("Expected stallLimiting=false (no instructor)");
        if (fm.CT.ElevatorControl > 0.97f) throw new RuntimeException("Expected smooth auto-elevator cap <= 0.96: " + fm.CT.ElevatorControl);

        // 7. Manual keyboard override (Roll Left full -1.0 untouched + smooth ramped Pitch Up)
        fm.aoa = 2.0f;
        inst.update(fm, 0.02f, aim, cfg, false, true, true, false, false, false);
        if (fm.CT.ElevatorControl <= 0.01f || fm.CT.ElevatorControl > 0.97f) {
            throw new RuntimeException("Expected smooth ramped manual pitch up: " + fm.CT.ElevatorControl);
        }
        assertNear("manual roll left", fm.CT.AileronControl, -1.0f, 0.001f);

        System.out.println("ALL 7 MOUSE AIM CONTROLLER TESTS PASSED ON JAVA 1.3.1!");
    }

    private static void assertNear(String name, float val, float exp, float tol) {
        if (Math.abs(val - exp) > tol) {
            throw new RuntimeException(name + " expected " + exp + " got " + val);
        }
    }
}
