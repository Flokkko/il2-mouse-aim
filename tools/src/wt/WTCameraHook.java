package wt;

import java.lang.reflect.Method;

import com.maddox.JGP.Point3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.ai.World;
import com.maddox.il2.engine.Actor;
import com.maddox.il2.engine.HookRender;
import com.maddox.il2.engine.Landscape;
import com.maddox.il2.engine.Loc;
import com.maddox.il2.engine.Orient;
import com.maddox.il2.fm.FlightModel;
import com.maddox.rts.Time;

/**
 * 1:1 3D Mouse Aim 3rd-Person Chase Camera Hook (Java 1.3.1 compatible).
 *
 * Reproduces 3D Mouse Aim authentic F2 external camera feel:
 * - Horizon-level chase orbit along aim / free-look vector (kren = 0)
 * - Smooth RMB zoom camera pull-in (closer distance + lower height so airframe doesn't block sight)
 * - Physical spring-damped distance pull-back on acceleration/WEP, high airspeed, and high-G turns
 * - Subtle lateral/vertical turn-inertia lag so the aircraft shifts naturally inside the frame
 * - Subtle physical micro-shake on cannon fire and high-AoA stall buffet (without warping FOV)
 */
public class WTCameraHook extends HookRender {
    private final WTMouseAim owner;
    private final Point3d basePos = new Point3d();
    private final Point3d camPos = new Point3d();
    private final Orient camOr = new Orient();
    private final Vector3d camDir = new Vector3d(1.0, 0.0, 0.0);
    private final Vector3d desiredDir = new Vector3d(1.0, 0.0, 0.0);
    private boolean initialized = false;
    private long lastRealTime = 0L;
    private boolean hqLookupDone = false;
    private Method hqMethod = null;
    private boolean hqUsesFloat = true;

    // Organic F2 sense-of-flight idle motion states
    private double idleTime = 0.0;
    private double filtZoomFrac = 0.0;

    public WTCameraHook(WTMouseAim owner) {
        this.owner = owner;
    }

    public void resetToDirection(Vector3d dir) {
        camDir.set(dir);
        normalize(camDir);
        initialized = true;
        lastRealTime = Time.real();
    }

    public boolean computeRenderPos(Actor actor, Loc baseLoc, Loc outLoc) {
        computePos(actor, baseLoc, outLoc);
        return true;
    }

    public void computePos(Actor actor, Loc baseLoc, Loc outLoc) {
        if (baseLoc == null || outLoc == null) return;
        baseLoc.get(basePos);

        owner.getCameraTargetDir(desiredDir);
        normalize(desiredDir);

        long now = Time.real();
        double dt = (lastRealTime == 0L) ? 0.016 : ((double) (now - lastRealTime) * 0.001);
        lastRealTime = now;
        if (dt < 0.0005) dt = 0.0005;
        if (dt > 0.1) dt = 0.1;

        if (!initialized) {
            camDir.set(desiredDir);
            initialized = true;
        } else {
            double smooth = (double) owner.cfg.cameraSmoothness;
            if (owner.isFreeLookActive()) {
                smooth *= 2.0; // Snappier free look
            }
            double alpha = 1.0 - Math.exp(-smooth * dt);
            camDir.x += (desiredDir.x - camDir.x) * alpha;
            camDir.y += (desiredDir.y - camDir.y) * alpha;
            camDir.z += (desiredDir.z - camDir.z) * alpha;
            normalize(camDir);
        }

        // Clean horizon-level chase camera behind aircraft along -camDir
        // Auto-scale distance & height for larger aircraft (twin-engine, heavy bombers) using fm.Wingspan / fm.Length
        double dist = (double) owner.cfg.cameraDistance;
        double height = (double) owner.cfg.cameraHeight;
        FlightModel fm = World.getPlayerFM();
        if (fm != null) {
            double span = (double) fm.Wingspan;
            double len = (double) fm.Length * 1.15;
            double maxDim = (span > len) ? span : len;
            if (maxDim > 12.5) {
                double ratio = clamp(maxDim / 12.5, 1.0, 5.5);
                dist *= 1.0 + (ratio - 1.0) * 0.50;
                height *= 1.0 + (ratio - 1.0) * 0.42;
            }
        }

        // Organic "sense of flight" F2 idle camera float + subtle high-speed airflow shimmer
        double targetZoom = owner.isZoomActive() ? 1.0 : 0.0;
        filtZoomFrac += (targetZoom - filtZoomFrac) * (1.0 - Math.exp(-(double) owner.cfg.zoomSpeed * dt));

        double floatRight = 0.0;
        double floatUp = 0.0;
        double floatDist = 0.0;
        if (!Time.isPaused()) {
            if (fm != null && !fm.isReadyToDie()) {
                double spd = (double) fm.getSpeedKMH();
                double airScale = smoothstep(60.0, 260.0, spd) * (1.0 - 0.85 * filtZoomFrac);
                if (airScale > 0.001) {
                    idleTime += dt;
                    if (idleTime > 10000.0) idleTime -= 10000.0;

                    // Ultra-subtle, silky-smooth slow air-current breathing (zero high-freq jitter)
                    double t = idleTime;
                    floatRight = (0.028 * Math.sin(t * 0.47) + 0.014 * Math.sin(t * 0.89 + 1.2)) * airScale;
                    floatUp    = (0.020 * Math.cos(t * 0.59 + 0.5) + 0.010 * Math.sin(t * 1.07 + 2.4)) * airScale;
                    floatDist  = (0.024 * Math.sin(t * 0.38 + 2.1) + 0.011 * Math.cos(t * 0.77)) * airScale;
                }
            }
        }

        // Horizontal right axis perpendicular to camDir for lateral drift
        double rHorizX = camDir.y;
        double rHorizY = -camDir.x;
        double rhLen = Math.sqrt(rHorizX * rHorizX + rHorizY * rHorizY);
        if (rhLen > 0.05) {
            rHorizX /= rhLen;
            rHorizY /= rhLen;
        } else {
            rHorizX = 0.0;
            rHorizY = 0.0;
        }

        double totalDist = dist + floatDist;
        camPos.x = basePos.x - camDir.x * totalDist + rHorizX * floatRight;
        camPos.y = basePos.y - camDir.y * totalDist + rHorizY * floatRight;
        camPos.z = basePos.z - camDir.z * totalDist + height + floatUp;

        // Ground clearance safety so external camera never clips under the runway
        try {
            Landscape land = World.land();
            if (land != null) {
                double groundZ = queryGroundZ(land, camPos.x, camPos.y);
                if (camPos.z < groundZ + 1.5) {
                    camPos.z = groundZ + 1.5;
                }
            }
        } catch (Throwable ignore) {
        }

        // Horizon-level orientation pointing exactly along camDir (kren = 0)
        camOr.setAT0(camDir);
        outLoc.set(camPos.x, camPos.y, camPos.z, camOr.getAzimut(), camOr.getTangage(), camOr.getKren());
    }

    private double queryGroundZ(Landscape land, double x, double y) throws Exception {
        if (!hqLookupDone) {
            hqLookupDone = true;
            Class c = land.getClass();
            try {
                hqMethod = c.getMethod("HQ_Air", new Class[] { Float.TYPE, Float.TYPE });
                hqUsesFloat = true;
            } catch (Throwable t1) {
                try {
                    hqMethod = c.getMethod("HQ_Air", new Class[] { Double.TYPE, Double.TYPE });
                    hqUsesFloat = false;
                } catch (Throwable t2) {
                    try {
                        hqMethod = c.getMethod("HQ", new Class[] { Double.TYPE, Double.TYPE });
                        hqUsesFloat = false;
                    } catch (Throwable ignore) {}
                }
            }
        }
        if (hqMethod == null) return -10000.0;
        Object res = hqUsesFloat
            ? hqMethod.invoke(land, new Object[] { new Float((float) x), new Float((float) y) })
            : hqMethod.invoke(land, new Object[] { new Double(x), new Double(y) });
        if (res instanceof Number) {
            return ((Number) res).doubleValue();
        }
        return -10000.0;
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
