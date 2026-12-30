package wt;

import java.io.FileWriter;
import java.io.PrintWriter;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;

import com.maddox.JGP.Point3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.ai.World;
import com.maddox.il2.engine.Actor;
import com.maddox.il2.engine.Orient;
import com.maddox.il2.fm.FlightModel;
import com.maddox.il2.fm.FlightModelMain;
import com.maddox.il2.game.Main3D;
import com.maddox.il2.objects.air.Aircraft;
import com.maddox.rts.Time;

/**
 * 3D Mouse Aim 1:1 Mouse Aim Master Controller for IL-2 Sturmovik 1946 (Java 1.3.1 compatible).
 *
 * Entry points invoked from surgical hooks in Main3D and FlightModelMain:
 *   - WTBridge -> onPreRenderHUD(Main3D)
 *   - WTBridge -> onRenderHUD(Main3D)
 *   - WTBridge -> onFlightTick(FlightModelMain, float)
 */
public class WTMouseAim {
    private static WTMouseAim instance = null;
    private static String runtimeDir = "WTMouseAim/runtime";
    private static boolean isParallelWorker = false;

    public static String getRuntimeDir() {
        return runtimeDir;
    }

    public static String runtimeFile(String name) {
        StringBuffer sb = new StringBuffer(runtimeDir.length() + name.length() + 2);
        sb.append(runtimeDir).append('/').append(name);
        return sb.toString();
    }

    public final WTConfig cfg = new WTConfig();
    private final WTInstructor instructor = new WTInstructor();
    private final WTCameraHook cameraHook;
    private final WTHud hud = new WTHud();
    private final WTAutoTest autoTest = new WTAutoTest();
    private final double[] autoTestAngles = new double[2];

    private boolean initialized = false;
    private boolean disposed = false;
    private boolean mouseListenerRegistered = false;
    private boolean kbListenerRegistered = false;
    private boolean enabled = true;

    // 3D world-space aim angles (radians):
    // aimAz: 0 = +X (East), +pi/2 = +Y (North), -pi/2 = -Y (South)
    // aimPitch: [-88 deg .. +88 deg]
    private double aimAz = 0.0;
    private double aimPitch = 0.0;
    private boolean pitchWrapInverted = false;
    private long lastVertMoveMs = 0L;
    private final Vector3d aimDir = new Vector3d(1.0, 0.0, 0.0);

    // Free look state
    private boolean freeLookHeld = false;
    private double freeAz = 0.0;
    private double freePitch = 0.0;

    // Zoom state
    private boolean zoomActive = false;
    private float currentFOV = 75.0f;
    private long lastFrameRealTime = 0L;

    // Fire / throttle state
    private boolean lmbHeld = false;
    private int pendingWheelClicks = 0;
    private boolean hotKeyExecLookedUp = false;
    private Method hotKeyExecM = null;
    private long lastAbsMoveMs = 0L;
    private boolean hasLastAbs = false;
    private int lastAbsX = 0;
    private int lastAbsY = 0;
    private int lastAbsZ = 0;
    private boolean mouseWinReflectDone = false;
    private Object mouseWinObj = null;
    private Object mouseDXObj = null;
    private Method mouseDXIsCreatedM = null;
    private boolean useMouseWinMode = false;
    private java.lang.reflect.Field mouseWinOnlyAbsF = null;
    private Method mouseWinSetCursorM = null;
    private Object mouseAdapterObj = null;
    private Method mouseSetCursorM = null;
    private Object mainWindowObj = null;
    private Method mainWindowFocusedM = null;
    private Method mainWindowPosXM = null;
    private Method mainWindowPosYM = null;
    private Method mainWindowWidthM = null;
    private Method mainWindowHeightM = null;
    private boolean winCursorLocked = false;
    private java.awt.Robot cursorRobot = null;
    private boolean pendingWarp = false;
    private long lastWarpMs = 0L;
    private long lastWheelMs = 0L;
    private long lastAbsApplyMs = 0L;
    private int prevApplyAbsX = 0;
    private int prevApplyAbsY = 0;
    private double prevApplyAimAz = 0.0;
    private double prevApplyAimPitch = 0.0;
    private double prevApplyFreeAz = 0.0;
    private double prevApplyFreePitch = 0.0;

    // Manual override keys
    private boolean keyPitchDown = false;
    private boolean keyPitchUp = false;
    private boolean keyRollLeft = false;
    private boolean keyRollRight = false;
    private boolean keyYawLeft = false;
    private boolean keyYawRight = false;

    // Track current player aircraft & camera hook attachment
    private Aircraft lastPlayer = null;
    private FlightModelMain lastSyncedFM = null;
    private boolean cameraAttached = false;
    private boolean inCockpitView = false;
    private boolean inGunnerSeat = false;
    private int prevCockpitIdx = -1;
    private boolean gunnerReflectDone = false;
    private java.lang.reflect.Field cockpitCurField = null;
    private Method cockpitCurIndxM = null;
    private Class cockpitGunnerCls = null;
    private java.lang.reflect.Field overLoadField = null;
    private Method overLoadSetShowM = null;
    private boolean f2OverLoadShown = false;
    private boolean padReflectDone = false;
    private java.lang.reflect.Field guiPadField = null;
    private Method guiPadIsActiveM = null;
    private boolean deadReflectDone = false;
    private Method worldIsPlayerDeadM = null;
    private java.lang.reflect.Field fmAsField = null;
    private Method asIsPilotDeadM = null;
    private boolean cockpitMouseLocked = false;
    private boolean prevFreeLookInCockpit = false;
    private boolean hookPilotLookedUp = false;
    private Object hookPilotCurrent = null;
    private Method hookPilotUseMouseM = null;
    private Method hookPilotResetM = null;
    private Method hookPilotViewSetM = null;
    private Method hookPilotDoAimM = null;
    private double f1HeadAzDeg = 0.0;
    private double f1HeadElDeg = 0.0;
    private double f1FreeAzDeg = 0.0;
    private double f1FreeElDeg = 0.0;
    private final Vector3d f1CamLeft = new Vector3d(0.0, 1.0, 0.0);
    private final Vector3d f1CamUp = new Vector3d(0.0, 0.0, 1.0);
    private final Point3d tmpCamPt = new Point3d();
    private final Orient tmpCamOr = new Orient();

    // Dynamic F2 camera FOV effect state
    private float filtDynamicFOV = 0.0f;

    // HUD toast state
    private String statusToast = null;
    private long toastEndTime = 0L;

    // 50Hz debug telemetry logger
    private PrintWriter debugLog = null;
    private long debugStartTime = 0L;
    private long lastDebugLogTime = 0L;

    // External time-compression & automated mission switching
    private long lastSpeedPollMs = 0L;
    private long lastSpeedMtime = -1L;
    private boolean timeSpeedReflectDone = false;
    private Method timeSetSpeedM = null;
    private Method timeGetSpeedM = null;
    private java.lang.reflect.Field timeSpeedField = null;
    private long lastMissionPollMs = 0L;
    private boolean flyableDumped = false;
    private boolean missionSwitchPending = false;
    private long missionSwitchStartMs = 0L;
    private Method timeSetPauseM = null;

    // Scratch vectors
    private final Vector3d tmpC0 = new Vector3d();
    private final Vector3d tmpC1 = new Vector3d();
    private final Vector3d tmpC2 = new Vector3d();
    private final Vector3d tmpFwd = new Vector3d();
    private final Point3d zeroPt = new Point3d();
    private final Orient zeroOr = new Orient();

    private WTMouseAim() {
        this.cameraHook = new WTCameraHook(this);
    }

    public static synchronized WTMouseAim get() {
        if (instance == null) {
            instance = new WTMouseAim();
            instance.init();
        }
        return instance;
    }

    // Static reflection-friendly entry points called by Main3D / FlightModelMain bridge
    public static void preRenderHUD(Object main3dObj) {
        try {
            if (main3dObj instanceof Main3D) {
                get().onPreRenderHUD((Main3D) main3dObj);
            }
        } catch (Throwable t) {
            logOnce("preRenderHUD error", t);
        }
    }

    public static void renderHUD(Object main3dObj) {
        try {
            if (main3dObj instanceof Main3D) {
                get().onRenderHUD((Main3D) main3dObj);
            }
        } catch (Throwable t) {
            logOnce("renderHUD error", t);
        }
    }

    public static void flightTick(Object fmObj, float dt) {
        try {
            if (fmObj instanceof FlightModelMain) {
                get().onFlightTick((FlightModelMain) fmObj, dt);
            }
        } catch (Throwable t) {
            logOnce("flightTick error", t);
        }
    }

    public static void shutdown() {
        try {
            if (instance != null) {
                instance.onShutdown();
            }
        } catch (Throwable ignore) {}
    }

    private void onShutdown() {
        disposed = true;
        clearManualKeys();
        lmbHeld = false;
        zoomActive = false;
        freeLookHeld = false;
        if (cockpitMouseLocked) {
            setCockpitHookMouse(true, false);
            cockpitMouseLocked = false;
        }
        if (f2OverLoadShown) {
            setOverLoadShow(Main3D.cur3D(), false);
            f2OverLoadShown = false;
        }
        if (winCursorLocked) {
            setWinCursorLock(false);
            winCursorLocked = false;
        }
        if (debugLog != null) {
            try {
                debugLog.flush();
                debugLog.close();
            } catch (Throwable ignore) {}
            debugLog = null;
        }
        System.out.println("[WTMouseAim] Previous instance shut down for hot-reload.");
    }

    private void init() {
        if (initialized) return;
        initialized = true;
        // Claim a parallel worker slot atomically (supports simultaneous parallel launches!)
        // Checks WTMouseAim/runtime/claim_w0.txt .. claim_w11.txt using atomic File.renameTo(),
        // with fallback to legacy next_worker_id.txt.
        try {
            String wid = null;
            for (int slot = 0; slot < 16; slot++) {
                StringBuffer sbSrc = new StringBuffer(44);
                sbSrc.append("WTMouseAim/runtime/claim_w").append(slot).append(".txt");
                java.io.File src = new java.io.File(sbSrc.toString());
                if (src.exists()) {
                    StringBuffer sbDst = new StringBuffer(52);
                    sbDst.append("WTMouseAim/runtime/claimed_w").append(slot).append('_').append(System.currentTimeMillis()).append(".txt");
                    java.io.File dst = new java.io.File(sbDst.toString());
                    if (src.renameTo(dst)) {
                        try { dst.delete(); } catch (Throwable ignore) {}
                        wid = String.valueOf(slot);
                        break;
                    }
                }
            }
            if (wid == null) {
                java.io.File wf = new java.io.File("WTMouseAim/runtime/next_worker_id.txt");
                if (wf.exists() && wf.length() > 0L) {
                    java.io.BufferedReader br = null;
                    try {
                        br = new java.io.BufferedReader(new java.io.FileReader(wf));
                        wid = br.readLine();
                    } finally {
                        if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
                    }
                    try { wf.delete(); } catch (Throwable ignore) {}
                }
            }
            if (wid != null) {
                wid = wid.trim();
                if (wid.length() > 0) {
                    StringBuffer rb = new StringBuffer(36);
                    rb.append("WTMouseAim/runtime/w").append(wid);
                    runtimeDir = rb.toString();
                    isParallelWorker = true;
                }
            }
        } catch (Throwable ignore) {}
        try {
            new java.io.File("WTMouseAim/planes").mkdirs();
            new java.io.File(runtimeDir).mkdirs();
            new java.io.File("WTMouseAim/presets").mkdirs();
        } catch (Throwable ignore) {}
        cfg.loadOrCreate("WTMouseAim/MouseAim.ini");
        enabled = cfg.enabledByDefault;
        currentFOV = cfg.normalFOV;
        System.out.println(enabled
            ? "[WTMouseAim] Initialized Mouse Aim Mod (enabled=true)"
            : "[WTMouseAim] Initialized Mouse Aim Mod (enabled=false)");
    }

    private void ensureListeners() {
        ClassLoader cl = this.getClass().getClassLoader();
        Class msgAddCls = null;
        Method postM = null;
        try {
            msgAddCls = Class.forName("com.maddox.rts.MsgAddListener");
            postM = findPostMethod(msgAddCls);
        } catch (Throwable t) {
            logOnce("MsgAddListener lookup error", t);
            return;
        }
        if (postM == null) return;

        // 1. Register Mouse listener independently
        if (!mouseListenerRegistered) {
            try {
                Class mouseCls = Class.forName("com.maddox.rts.Mouse");
                Class mouseListenerCls = Class.forName("com.maddox.rts.MsgMouseListener");
                Method mouseAdapterM = mouseCls.getMethod("adapter", new Class[0]);
                Object mouseAdapter = mouseAdapterM.invoke(null, new Object[0]);
                if (mouseAdapter != null) {
                    Object mouseProxy = Proxy.newProxyInstance(
                        cl,
                        new Class[] { mouseListenerCls },
                        new InvocationHandler() {
                            public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                                String m = method.getName();
                                if ("equals".equals(m)) return (args != null && args.length == 1 && proxy == args[0]) ? Boolean.TRUE : Boolean.FALSE;
                                if ("hashCode".equals(m)) return new Integer(System.identityHashCode(proxy));
                                if ("toString".equals(m)) return "WTMouseProxy";
                                handleMouseEvent(m, args);
                                return null;
                            }
                        }
                    );
                    postM.invoke(null, new Object[] { new Integer(0), mouseAdapter, mouseProxy, null });
                    mouseListenerRegistered = true;
                    System.out.println("[WTMouseAim] Registered MsgMouseListener on Mouse.adapter().");
                }
            } catch (Throwable t) {
                logOnce("mouseListener error", t);
            }
        }

        // 2. Register Keyboard listener independently
        if (!kbListenerRegistered) {
            try {
                Class kbCls = Class.forName("com.maddox.rts.Keyboard");
                Class kbListenerCls = Class.forName("com.maddox.rts.MsgKeyboardListener");
                Method kbAdapterM = kbCls.getMethod("adapter", new Class[0]);
                Object kbAdapter = kbAdapterM.invoke(null, new Object[0]);
                if (kbAdapter != null) {
                    Object kbProxy = Proxy.newProxyInstance(
                        cl,
                        new Class[] { kbListenerCls },
                        new InvocationHandler() {
                            public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                                String m = method.getName();
                                if ("equals".equals(m)) return (args != null && args.length == 1 && proxy == args[0]) ? Boolean.TRUE : Boolean.FALSE;
                                if ("hashCode".equals(m)) return new Integer(System.identityHashCode(proxy));
                                if ("toString".equals(m)) return "WTKeyboardProxy";
                                handleKeyboardEvent(m, args);
                                return null;
                            }
                        }
                    );
                    postM.invoke(null, new Object[] { new Integer(0), kbAdapter, kbProxy, null });
                    kbListenerRegistered = true;
                    System.out.println("[WTMouseAim] Registered MsgKeyboardListener on Keyboard.adapter().");
                }
            } catch (Throwable t) {
                logOnce("kbListener error", t);
            }
        }
    }

    private static Method findPostMethod(Class msgAddCls) {
        Method[] methods = msgAddCls.getMethods();
        for (int i = 0; i < methods.length; i++) {
            Method m = methods[i];
            if ("post".equals(m.getName()) && m.getParameterTypes().length == 4) {
                Class[] p = m.getParameterTypes();
                if (p[0] == Integer.TYPE) {
                    return m;
                }
            }
        }
        return null;
    }

    private boolean isPadMapOpen() {
        try {
            if (!padReflectDone) {
                padReflectDone = true;
                Class guiCls = Class.forName("com.maddox.il2.gui.GUI");
                guiPadField = guiCls.getField("pad");
                Class padCls = Class.forName("com.maddox.il2.gui.GUIPad");
                guiPadIsActiveM = padCls.getMethod("isActive", new Class[0]);
            }
            if (guiPadField != null && guiPadIsActiveM != null) {
                Object padObj = guiPadField.get(null);
                if (padObj != null) {
                    Object res = guiPadIsActiveM.invoke(padObj, new Object[0]);
                    if (res instanceof Boolean && ((Boolean) res).booleanValue()) {
                        return true;
                    }
                }
            }
        } catch (Throwable ignore) {}
        return false;
    }

    private boolean isPlayerPilotDead(FlightModel fm) {
        if (fm == null || fm.isReadyToDie()) return true;
        try {
            if (!deadReflectDone) {
                deadReflectDone = true;
                try {
                    Class wCls = Class.forName("com.maddox.il2.ai.World");
                    worldIsPlayerDeadM = wCls.getMethod("isPlayerDead", new Class[0]);
                } catch (Throwable ignore) {}
                try {
                    Class fmCls = Class.forName("com.maddox.il2.fm.FlightModelMain");
                    fmAsField = fmCls.getField("AS");
                    Class asCls = Class.forName("com.maddox.il2.fm.AircraftState");
                    asIsPilotDeadM = asCls.getMethod("isPilotDead", new Class[] { Integer.TYPE });
                } catch (Throwable ignore) {}
            }
            if (worldIsPlayerDeadM != null) {
                Object r = worldIsPlayerDeadM.invoke(null, new Object[0]);
                if (r instanceof Boolean && ((Boolean) r).booleanValue()) return true;
            }
            if (fmAsField != null && asIsPilotDeadM != null) {
                Object asObj = fmAsField.get(fm);
                if (asObj != null) {
                    Object r = asIsPilotDeadM.invoke(asObj, new Object[] { new Integer(0) });
                    if (r instanceof Boolean && ((Boolean) r).booleanValue()) return true;
                }
            }
        } catch (Throwable ignore) {}
        return false;
    }

    private boolean isInActiveFlight() {
        try {
            if (Time.isPaused()) return false;
            if (isPadMapOpen()) return false;
            Aircraft player = World.getPlayerAircraft();
            if (player == null || !Actor.isValid(player)) return false;
            FlightModel fm = World.getPlayerFM();
            if (fm == null || fm.CT == null || fm.isReadyToDie()) return false;
            Main3D m3d = Main3D.cur3D();
            if (m3d == null) return false;
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    private void handleMouseEvent(String name, Object[] args) {
        if (disposed || !isInActiveFlight() || args == null) return;

        if ("msgMouseMove".equals(name) && enabled && args.length >= 2) {
            int dx = ((Integer) args[0]).intValue();
            int dy = ((Integer) args[1]).intValue();
            int dz = (args.length >= 3 && args[2] instanceof Integer) ? ((Integer) args[2]).intValue() : 0;
            long nowMs = System.currentTimeMillis();
            if (dz != 0) {
                lastWheelMs = nowMs;
                if (useMouseWinMode) {
                    rollbackPreWheel(nowMs);
                    if (cfg.scrollThrottle) queueScrollThrottle(dz);
                    return;
                }
                if (cfg.scrollThrottle) queueScrollThrottle(dz);
                if (dx == 0 && dy == 0) return;
                dz = 0;
            }
            // Under mouseUse=1 (MouseWin), msgMouseAbsMove drives aiming cleanly; ignore msgMouseMove (dx, dy).
            // Under mouseUse=2 (DirectInput / MouseDX), useMouseWinMode is false -> msgMouseMove drives aiming directly!
            if (useMouseWinMode && (winCursorLocked || hasLastAbs)) {
                return;
            }
            processMouseDelta(dx, dy, dz);
        } else if ("msgMouseAbsMove".equals(name) && enabled && args.length >= 2) {
            // Under mouseUse=2 (DirectInput / MouseDX), relative msgMouseMove drives aiming cleanly; ignore msgMouseAbsMove!
            if (!useMouseWinMode) {
                return;
            }
            int x = ((Integer) args[0]).intValue();
            int y = ((Integer) args[1]).intValue();
            int z = (args.length >= 3 && args[2] instanceof Integer) ? ((Integer) args[2]).intValue() : lastAbsZ;
            int dz = hasLastAbs ? (z - lastAbsZ) : 0;
            lastAbsZ = z;
            long nowMs = System.currentTimeMillis();
            lastAbsMoveMs = nowMs;

            // Scroll wheel events in MouseWin emit a bogus msgMouseAbsMove using desktop screen coords instead of
            // client coords (jumping by exact windowPosX/Y, then jumping back on next move). Ignore & keep lastAbsX/Y!
            if (dz != 0) {
                lastWheelMs = nowMs;
                // If MouseWin fired its bogus screen-coord msgMouseAbsMove right BEFORE this wheel event, roll it back!
                if ((nowMs - lastAbsApplyMs) <= 35L) {
                    lastAbsX = prevApplyAbsX;
                    lastAbsY = prevApplyAbsY;
                    aimAz = prevApplyAimAz;
                    aimPitch = prevApplyAimPitch;
                    freeAz = prevApplyFreeAz;
                    freePitch = prevApplyFreePitch;
                    updateAimDirVector();
                    lastAbsApplyMs = 0L;
                }
                if (cfg.scrollThrottle) queueScrollThrottle(dz);
                return;
            }
            if ((nowMs - lastWheelMs) < 90L) {
                return;
            }

            if (!hasLastAbs) {
                hasLastAbs = true;
                lastAbsX = x;
                lastAbsY = y;
                if (dz != 0 && cfg.scrollThrottle) queueScrollThrottle(dz);
                return;
            }

            int w = getMainWindowInt(mainWindowWidthM, 1920);
            int h = getMainWindowInt(mainWindowHeightM, 1080);
            int cw = w / 2;
            int ch = h / 2;

            int dx = x - lastAbsX;
            int dy = y - lastAbsY; // MouseWin msgMouseAbsMove Y is bottom-up: moving UP increases y -> +dy!

            // Absorb the Robot.mouseMove warp back to center (handles both normal & DPI-scaled landing)
            if (pendingWarp && winCursorLocked) {
                boolean nearCenter = (Math.abs(x - cw) <= 120 && Math.abs(y - ch) <= 120);
                boolean jumpedInwardX = (Math.abs(dx) > 200 && Math.abs(x - cw) < Math.abs(lastAbsX - cw));
                boolean jumpedInwardY = (Math.abs(dy) > 140 && Math.abs(y - ch) < Math.abs(lastAbsY - ch));
                if (nearCenter || jumpedInwardX || jumpedInwardY) {
                    lastAbsX = x;
                    lastAbsY = y;
                    pendingWarp = false;
                    if (dz != 0 && cfg.scrollThrottle) queueScrollThrottle(dz);
                    return;
                }
                if ((nowMs - lastWarpMs) > 200L) {
                    pendingWarp = false;
                }
            }

            // Guard against MouseWin WM_MOUSEWHEEL emitting desktop screen coords (shifted by +/-(winX+border, -(winY+titlebar)))
            int winX = getMainWindowInt(mainWindowPosXM, 0);
            int winY = getMainWindowInt(mainWindowPosYM, 0);
            if (winX != 0 || winY != 0) {
                boolean matchFwd = (dx >= winX - 24 && dx <= winX + 32) && (dy <= -(winY - 12) && dy >= -(winY + 52));
                boolean matchRev = (dx <= -(winX - 24) && dx >= -(winX + 32)) && (dy >= (winY - 12) && dy <= (winY + 52));
                if (matchFwd || matchRev) {
                    return;
                }
            }

            // Snapshot pre-apply state so if a WM_MOUSEWHEEL msgMouseMove arrives right after this, we can roll back cleanly
            prevApplyAbsX = lastAbsX;
            prevApplyAbsY = lastAbsY;
            prevApplyAimAz = aimAz;
            prevApplyAimPitch = aimPitch;
            prevApplyFreeAz = freeAz;
            prevApplyFreePitch = freePitch;
            lastAbsApplyMs = nowMs;

            lastAbsX = x;
            lastAbsY = y;

            // Extra safety: never apply an impossible single-poll jump (>300px) to the aim circle
            if (Math.abs(dx) < 300 && Math.abs(dy) < 300) {
                processMouseDelta(dx, dy, dz);
            } else if (dz != 0 && cfg.scrollThrottle) {
                queueScrollThrottle(dz);
            }

            // Wide free zone (~60% of window); recenter via Robot when cursor drifts >30% of window from center
            // Never warp cursor in bomber gunner seat (IL-2's native turret mouse uses cursor directly!)
            if (winCursorLocked && !inGunnerSeat && cursorRobot != null && !pendingWarp) {
                int limX = Math.max(240, (w * 3) / 10);
                int limY = Math.max(180, (h * 3) / 10);
                if (Math.abs(x - cw) > limX || Math.abs(y - ch) > limY) {
                    int wx = getMainWindowInt(mainWindowPosXM, 0) + cw;
                    int wy = getMainWindowInt(mainWindowPosYM, 0) + ch;
                    pendingWarp = true;
                    lastWarpMs = nowMs;
                    cursorRobot.mouseMove(wx, wy);
                }
            }
        } else if ("msgMouseButton".equals(name) && args.length >= 2) {
            int btn = ((Integer) args[0]).intValue();
            boolean pressed = ((Boolean) args[1]).booleanValue();
            if (btn == 2 && pressed && isInActiveFlight()) {
                enabled = !enabled;
                if (enabled) {
                    syncAimToPlayer();
                    showToast("3D Mouse Aim MOUSE AIM: ON", 2000L);
                } else {
                    clearManualKeys();
                    lmbHeld = false;
                    zoomActive = false;
                    freeLookHeld = false;
                    showToast("3D Mouse Aim MOUSE AIM: OFF", 2000L);
                }
                return;
            }
            if (enabled && !inGunnerSeat && btn == 0 && cfg.autoFireOnLMB) {
                lmbHeld = pressed;
            }
        }
    }

    private void processMouseDelta(int dx, int dy, int dz) {
        if (dz != 0 && cfg.scrollThrottle) {
            queueScrollThrottle(dz);
        }

        // In bomber gunner seat: mouse aims the turret, NEVER moves the pilot aim reticle!
        if (inGunnerSeat) {
            return;
        }

        double scale = zoomActive ? (double) cfg.zoomSensScale : 1.0;
        double sx = Math.toRadians((double) cfg.mouseSensX) * scale;
        double sy = Math.toRadians((double) cfg.mouseSensY) * scale;
        if (cfg.invertMouseY) sy = -sy;

        if (freeLookHeld) {
            if (inCockpitView) {
                double f1s = (double) cfg.f1FreeLookSens * scale;
                double f1sy = cfg.invertMouseY ? -f1s : f1s;
                f1FreeAzDeg = clamp(f1FreeAzDeg + (double) dx * f1s, -155.0, 155.0);
                f1FreeElDeg = clamp(f1FreeElDeg + (double) dy * f1sy, -45.0, 85.0);
            } else {
                freeAz = wrapAngle(freeAz - (double) dx * sx);
                freePitch = clamp(freePitch + (double) dy * sy, -1.52, 1.52);
            }
        } else if (inCockpitView) {
            if (dx != 0) {
                rotateAroundAxis(aimDir, f1CamUp, -(double) dx * sx);
            }
            if (dy != 0) {
                rotateAroundAxis(aimDir, f1CamLeft, -(double) dy * sy);
            }
            double len = Math.sqrt(aimDir.x * aimDir.x + aimDir.y * aimDir.y + aimDir.z * aimDir.z);
            if (len > 1e-9) {
                aimDir.x /= len;
                aimDir.y /= len;
                aimDir.z /= len;
            }
            aimAz = Math.atan2(aimDir.y, aimDir.x);
            aimPitch = Math.asin(clamp(aimDir.z, -0.999, 0.999));
        } else {
            long nowM = System.currentTimeMillis();
            if (pitchWrapInverted && Math.abs(aimPitch) < 1.35 && (nowM - lastVertMoveMs) > 200L) {
                pitchWrapInverted = false;
            }
            if (dy != 0) {
                lastVertMoveMs = nowM;
            }
            aimAz = wrapAngle(aimAz - (double) dx * sx);
            double dPitch = (double) dy * sy;
            aimPitch += pitchWrapInverted ? -dPitch : dPitch;
            double halfPi = Math.PI * 0.5;
            if (aimPitch > halfPi) {
                aimPitch = Math.PI - aimPitch;
                aimAz = wrapAngle(aimAz + Math.PI);
                pitchWrapInverted = !pitchWrapInverted;
            } else if (aimPitch < -halfPi) {
                aimPitch = -Math.PI - aimPitch;
                aimAz = wrapAngle(aimAz + Math.PI);
                pitchWrapInverted = !pitchWrapInverted;
            }
            updateAimDirVector();
        }
    }

    private void handleKeyboardEvent(String name, Object[] args) {
        if (disposed || args == null || args.length < 2) return;
        if (!"msgKeyboardKey".equals(name)) return;
        int key = ((Integer) args[0]).intValue();
        boolean pressed = ((Boolean) args[1]).booleanValue();

        if (!enabled) return;

        if (key == cfg.freeLookKey) {
            if (pressed && !freeLookHeld) {
                freeAz = aimAz;
                freePitch = aimPitch;
            }
            freeLookHeld = pressed;
        } else if (key == cfg.zoomKey) {
            if (cfg.zoomToggle) {
                if (pressed) zoomActive = !zoomActive;
            } else {
                zoomActive = pressed;
            }
        } else if (key == cfg.pitchDownKey) {
            keyPitchDown = pressed;
        } else if (key == cfg.pitchUpKey) {
            keyPitchUp = pressed;
        } else if (key == cfg.rollLeftKey) {
            keyRollLeft = pressed;
        } else if (key == cfg.rollRightKey) {
            keyRollRight = pressed;
        } else if (key == cfg.yawLeftKey) {
            keyYawLeft = pressed;
        } else if (key == cfg.yawRightKey) {
            keyYawRight = pressed;
        }
    }

    private void clearManualKeys() {
        keyPitchDown = false;
        keyPitchUp = false;
        keyRollLeft = false;
        keyRollRight = false;
        keyYawLeft = false;
        keyYawRight = false;
    }

    private void syncAimToPlayer() {
        FlightModel fm = World.getPlayerFM();
        if (fm != null && fm.Or != null) {
            tmpC0.set(1.0, 0.0, 0.0);
            tmpC1.set(0.0, 1.0, 0.0);
            tmpC2.set(0.0, 0.0, 1.0);
            fm.Or.transformInv(tmpC0);
            fm.Or.transformInv(tmpC1);
            fm.Or.transformInv(tmpC2);
            tmpFwd.set(tmpC0.x, tmpC1.x, tmpC2.x);
            double len = Math.sqrt(tmpFwd.x * tmpFwd.x + tmpFwd.y * tmpFwd.y + tmpFwd.z * tmpFwd.z);
            if (len > 1e-6) {
                tmpFwd.x /= len;
                tmpFwd.y /= len;
                tmpFwd.z /= len;
            }
            aimAz = Math.atan2(tmpFwd.y, tmpFwd.x);
            aimPitch = Math.asin(clamp(tmpFwd.z, -0.999, 0.999));
            pitchWrapInverted = false;
            updateAimDirVector();
            cameraHook.resetToDirection(aimDir);
            instructor.reset();
        }
    }

    private void updateAimDirVector() {
        double cp = Math.cos(aimPitch);
        aimDir.set(Math.cos(aimAz) * cp, Math.sin(aimAz) * cp, Math.sin(aimPitch));
    }

    public boolean isFreeLookActive() {
        return freeLookHeld;
    }

    public boolean isZoomActive() {
        return zoomActive;
    }

    public void getCameraTargetDir(Vector3d out) {
        if (freeLookHeld) {
            double cp = Math.cos(freePitch);
            out.set(Math.cos(freeAz) * cp, Math.sin(freeAz) * cp, Math.sin(freePitch));
        } else {
            out.set(aimDir);
        }
    }

    private void onPreRenderHUD(Main3D main3d) {
        ensureListeners();
        pollTimeSpeed();
        if (!flyableDumped) {
            dumpFlyablePlanesOnce();
        }
        pollLoadMission();
        if (missionSwitchPending) {
            if ((System.currentTimeMillis() - missionSwitchStartMs) > 4000L) {
                missionSwitchPending = false;
            } else {
                return;
            }
        }

        Aircraft player = World.getPlayerAircraft();
        FlightModel pfmDeadCheck = World.getPlayerFM();
        FlightModelMain pfmFast = pfmDeadCheck;
        if (pfmFast == null && player != null) {
            pfmFast = player.FM;
        }
        if (isParallelWorker && pfmFast != null) {
            if (WTFastSim.pollAndRun(pfmFast, instructor, cfg)) {
                return;
            }
        }
        if (player == null || pfmDeadCheck == null || pfmDeadCheck.isReadyToDie()) {
            autoTest.checkDeadTrigger(Time.real());
        }
        if (player != lastPlayer) {
            lastPlayer = player;
            cameraAttached = false;
            clearManualKeys();
            lmbHeld = false;
            zoomActive = false;
            freeLookHeld = false;
            if (player != null) {
                boolean existed = syncAircraftProfile(player);
                if (enabled) {
                    syncAimToPlayer();
                    StringBuffer tb = new StringBuffer(80);
                    tb.append("MOUSE AIM [").append(instructor.getActivePlaneId()).append("]: ");
                    tb.append(existed ? "PROFILE LOADED" : "NEW PROFILE CREATED");
                    showToast(tb.toString(), 3000L);
                }
            }
        }

        // Auto-detect mouseUse=1 (MouseWin) vs mouseUse=2 (DirectInput / MouseDX):
        // Only engage MouseWin cursor hide/center-lock when MouseWin is actually the active driver (not MouseDX).
        ensureMouseWinReflect();
        boolean wantWinLock = useMouseWinMode && !isParallelWorker && !inGunnerSeat && enabled && isInActiveFlight() && isMainWindowFocused();
        if (wantWinLock != winCursorLocked) {
            setWinCursorLock(wantWinLock);
            winCursorLocked = wantWinLock;
            if (!wantWinLock) {
                // Release held inputs on Alt-Tab / pause / menu so keys never stick on return
                clearManualKeys();
                lmbHeld = false;
                freeLookHeld = false;
                if (!cfg.zoomToggle) zoomActive = false;
            }
        }

        boolean wantExternalHook = enabled
            && player != null
            && Actor.isValid(player)
            && main3d.camera3D != null
            && main3d.camera3D.pos != null
            && main3d.isViewOutside()
            && !main3d.isViewPadlock()
            && main3d.viewActor() == player;

        if (wantExternalHook) {
            if (!cameraAttached || main3d.camera3D.pos.base() != player) {
                if (main3d.hookView != null) {
                    main3d.hookView.use(false);
                }
                main3d.camera3D.pos.setRel(zeroPt, zeroOr);
                main3d.camera3D.pos.changeBase(player, cameraHook, false);
                main3d.camera3D.pos.resetAsBase();
                cameraAttached = true;
            }
        } else if (cameraAttached) {
            // Cleanly restore stock HookView if still viewing player outside
            if (main3d.hookView != null && main3d.camera3D != null && main3d.camera3D.pos != null) {
                if (main3d.isViewOutside() && !main3d.isViewPadlock() && player != null && main3d.viewActor() == player) {
                    main3d.hookView.use(true);
                    main3d.camera3D.pos.setRel(zeroPt, zeroOr);
                    main3d.camera3D.pos.changeBase(player, main3d.hookView, false);
                    main3d.camera3D.pos.resetAsBase();
                }
            }
            cameraAttached = false;
        }

        // Detect F1 pilot cockpit vs bomber gunner turret seat
        boolean isOutsideNow = enabled
            && player != null
            && Actor.isValid(player)
            && main3d.isViewOutside()
            && !main3d.isViewPadlock()
            && main3d.viewActor() == player;
        boolean inInternal = enabled
            && player != null
            && Actor.isValid(player)
            && !main3d.isViewOutside()
            && !main3d.isViewPadlock()
            && main3d.viewActor() == player;
        ensureGunnerReflect();
        boolean gunnerNow = inInternal && isInGunnerCockpit(main3d);
        int curIdx = inInternal ? getCockpitIndex(main3d) : -1;

        // Enable native IL-2 first-person G-force blackout/redout overlay (Main3D.overLoad) in F2 camera ONLY while pilot is alive!
        // When the pilot dies, disable OverLoad so F2 camera never turns solid black.
        boolean pilotAlive = (pfmDeadCheck != null && !isPlayerPilotDead(pfmDeadCheck));
        if (isOutsideNow && pilotAlive) {
            setOverLoadShow(main3d, true);
            f2OverLoadShown = true;
        } else if (f2OverLoadShown) {
            if (main3d.isViewOutside() || !pilotAlive) {
                setOverLoadShow(main3d, false);
            }
            f2OverLoadShown = false;
        }

        if (curIdx != prevCockpitIdx) {
            zoomActive = false; // unzoom automatically on any view switch (F1 / F2 / Gunner)
        }
        if (gunnerNow && !inGunnerSeat) {
            lmbHeld = false; // release pilot gun trigger when entering turret
        }
        prevCockpitIdx = curIdx;
        inGunnerSeat = gunnerNow;
        boolean inCockpit = inInternal && !gunnerNow;
        inCockpitView = inCockpit;

        long now = Time.real();
        double dt = (lastFrameRealTime == 0L) ? 0.016 : ((double) (now - lastFrameRealTime) * 0.001);
        lastFrameRealTime = now;
        if (dt < 0.0005) dt = 0.0005;
        if (dt > 0.1) dt = 0.1;

        if (inCockpit) {
            // Cache current F1 camera left/up vectors so mouse movement matches cockpit roll/pitch!
            if (main3d.camera3D != null && main3d.camera3D.pos != null) {
                main3d.camera3D.pos.getAbs(tmpCamPt, tmpCamOr);
                tmpC0.set(1.0, 0.0, 0.0);
                tmpC1.set(0.0, 1.0, 0.0);
                tmpC2.set(0.0, 0.0, 1.0);
                tmpCamOr.transformInv(tmpC0);
                tmpCamOr.transformInv(tmpC1);
                tmpCamOr.transformInv(tmpC2);
                f1CamLeft.set(tmpC0.y, tmpC1.y, tmpC2.y);
                f1CamUp.set(tmpC0.z, tmpC1.z, tmpC2.z);
                normalizeVec(f1CamLeft);
                normalizeVec(f1CamUp);
            }

            if (freeLookHeld) {
                if (!cockpitMouseLocked) {
                    setCockpitHookMouse(false, false);
                    setCockpitAimMode(true);
                    cockpitMouseLocked = true;
                }
                if (!prevFreeLookInCockpit) {
                    f1FreeAzDeg = f1HeadAzDeg;
                    f1FreeElDeg = f1HeadElDeg;
                    prevFreeLookInCockpit = true;
                }
                // Crisp, smooth exponential interpolation (no sliding/floaty stop)
                double flAlpha = 1.0 - Math.exp(-(double) cfg.cameraSmoothness * 3.0 * dt);
                f1HeadAzDeg += (f1FreeAzDeg - f1HeadAzDeg) * flAlpha;
                f1HeadElDeg += (f1FreeElDeg - f1HeadElDeg) * flAlpha;
                setCockpitHeadAngles((float) f1HeadAzDeg, (float) f1HeadElDeg);
            } else {
                if (!cockpitMouseLocked) {
                    setCockpitHookMouse(false, true);
                    setCockpitAimMode(true); // align pilot eye with gunsight (fixes offset Bf-109 Revi!)
                    cockpitMouseLocked = true;
                    f1HeadAzDeg = 0.0;
                    f1HeadElDeg = 0.0;
                }
                prevFreeLookInCockpit = false;
                // Smoothly turn pilot's head toward the aiming circle so it stays in view!
                FlightModel fm = World.getPlayerFM();
                if (fm != null && fm.Or != null && !Time.isPaused()) {
                    tmpC0.set(1.0, 0.0, 0.0);
                    tmpC1.set(0.0, 1.0, 0.0);
                    tmpC2.set(0.0, 0.0, 1.0);
                    fm.Or.transformInv(tmpC0);
                    fm.Or.transformInv(tmpC1);
                    fm.Or.transformInv(tmpC2);
                    double fx = tmpC0.x, fy = tmpC1.x, fz = tmpC2.x;
                    double lx = tmpC0.y, ly = tmpC1.y, lz = tmpC2.y;
                    double ux = tmpC0.z, uy = tmpC1.z, uz = tmpC2.z;
                    double lFwd  = aimDir.x * fx + aimDir.y * fy + aimDir.z * fz;
                    double lLeft = aimDir.x * lx + aimDir.y * ly + aimDir.z * lz;
                    double lUp   = aimDir.x * ux + aimDir.y * uy + aimDir.z * uz;

                    // IL-2 HookPilot.setInstantOrient(az, tangage, roll): +az = right, +tangage = up
                    double relAzDeg = Math.toDegrees(Math.atan2(-lLeft, Math.max(lFwd, 0.05)));
                    double relElDeg = Math.toDegrees(Math.atan2(lUp, Math.max(lFwd, 0.05)));
                    double targetAz = clamp(relAzDeg * 0.78, -65.0, 65.0);
                    double targetEl = clamp(relElDeg * 0.78, -22.0, 50.0);

                    double hAlpha = 1.0 - Math.exp(-12.0 * dt);
                    f1HeadAzDeg += (targetAz - f1HeadAzDeg) * hAlpha;
                    f1HeadElDeg += (targetEl - f1HeadElDeg) * hAlpha;
                    setCockpitHeadAngles((float) f1HeadAzDeg, (float) f1HeadElDeg);
                }
            }
        } else if (cockpitMouseLocked) {
            setCockpitHookMouse(true, false);
            cockpitMouseLocked = false;
            prevFreeLookInCockpit = false;
            f1HeadAzDeg = 0.0;
            f1HeadElDeg = 0.0;
        }

        // Smooth Zoom FOV interpolation (applies to BOTH exterior camera3D AND F1 interior cameraCockpit!)

        if (enabled && player != null && main3d.camera3D != null && !Time.isPaused()) {
            boolean isOutside = main3d.isViewOutside() && main3d.viewActor() == player;
            float baseFOV = zoomActive ? cfg.zoomFOV : (isOutside ? cfg.normalFOV : (inGunnerSeat ? cfg.gunnerFOV : cfg.cockpitFOV));
            float dynOffset = 0.0f;

            // Speed-only dynamic F2 external camera FOV (airspeed 200..650 km/h -> 0..+speedFOVMax)
            if (cfg.dynamicF2FOV && isOutside) {
                FlightModel fm = World.getPlayerFM();
                if (fm != null && !fm.isReadyToDie()) {
                    float spd = fm.getSpeedKMH();
                    float speedOff = cfg.speedFOVMax * smoothstepF(200.0f, 650.0f, spd);
                    float dAlpha = (float) (1.0 - Math.exp(-5.0 * dt));
                    filtDynamicFOV += (speedOff - filtDynamicFOV) * dAlpha;
                    dynOffset = filtDynamicFOV * (zoomActive ? 0.15f : 1.0f);
                }
            } else {
                filtDynamicFOV = 0.0f;
            }

            float targetFOV = baseFOV + dynOffset;
            if (targetFOV < 20.0f) targetFOV = 20.0f;
            if (targetFOV > 130.0f) targetFOV = 130.0f;
            float alpha = (float) (1.0 - Math.exp(-(double) cfg.zoomSpeed * dt));
            currentFOV += (targetFOV - currentFOV) * alpha;
            if (Math.abs(main3d.camera3D.FOV() - currentFOV) > 0.03f) {
                main3d.camera3D.set(currentFOV);
            }
            if (main3d.cameraCockpit != null && Math.abs(main3d.cameraCockpit.FOV() - currentFOV) > 0.03f) {
                main3d.cameraCockpit.set(currentFOV);
            }
        }
    }

    private void onRenderHUD(Main3D main3d) {
        Aircraft player = World.getPlayerAircraft();
        FlightModel fm = World.getPlayerFM();
        if (player == null || fm == null || fm.isReadyToDie()) return;

        float toastAlpha = 0.0f;
        if (statusToast != null) {
            long rem = toastEndTime - Time.real();
            if (rem > 0L) {
                toastAlpha = (rem > 600L) ? 1.0f : ((float) rem / 600.0f);
            } else {
                statusToast = null;
            }
        }

        hud.render(
            main3d,
            fm,
            aimDir,
            cfg,
            enabled && !inGunnerSeat && main3d.viewActor() == player,
            freeLookHeld,
            instructor.stallLimiting,
            statusToast,
            toastAlpha
        );

    }

    private void onFlightTick(FlightModelMain fm, float dt) {
        if (!enabled || fm == null || Time.isPaused()) return;
        FlightModel playerFM = World.getPlayerFM();
        if (fm != playerFM) return;
        if (fm.isReadyToDie()) return;

        // Sync aim direction & per-aircraft parameter file immediately on first tick of a new mission/aircraft
        if (missionSwitchPending) return;
        if (fm != lastSyncedFM) {
            lastSyncedFM = fm;
            syncAircraftProfile(World.getPlayerAircraft());
            logAircraftInfo(fm);
            syncAimToPlayer();
        }

        // Separate headless fast-sim runner (triggered only by WTMouseAim/runtime/run_fast_sim.txt)
        if (WTFastSim.pollAndRun(fm, instructor, cfg)) {
            return;
        }

        // Automated in-game sim-time calibration & graphing benchmark (triggered by WTMouseAim/run_test.txt)
        long nowSim = Time.current();
        long nowReal = Time.real();
        boolean wasRunning = autoTest.isRunning();
        if (autoTest.checkTrigger(nowSim, nowReal, fm, instructor)) {
            if (autoTest.step(nowSim, fm, instructor, autoTestAngles)) {
                aimAz = autoTestAngles[0];
                aimPitch = autoTestAngles[1];
                pitchWrapInverted = false;
                updateAimDirVector();
                if (!wasRunning) {
                    cameraHook.resetToDirection(aimDir);
                }
            }
        }

        // Apply scroll-wheel throttle via IL-2's native HotKeyCmd (updates target throttle cleanly with zero drift!)
        if (pendingWheelClicks != 0) {
            int clicks = pendingWheelClicks;
            pendingWheelClicks = 0;
            applyWheelThrottleCmd(clicks);
        }

        // Apply LMB gun fire (pilot guns only — in gunner seat, LMB fires turret natively!)
        if (cfg.autoFireOnLMB && !inGunnerSeat && fm.CT != null && fm.CT.WeaponControl != null) {
            if (fm.CT.WeaponControl.length > 0) fm.CT.WeaponControl[0] = lmbHeld;
            if (fm.CT.WeaponControl.length > 1) fm.CT.WeaponControl[1] = lmbHeld;
        }

        // In gunner seat OR Free Look with reticle out of sight: WASD moves the held aim direction with the nose!
        if ((inGunnerSeat || (freeLookHeld && !hud.lastAimVisible))
                && (keyPitchDown || keyPitchUp || keyYawLeft || keyYawRight) && fm.Or != null) {
            tmpC0.set(1.0, 0.0, 0.0);
            tmpC1.set(0.0, 1.0, 0.0);
            tmpC2.set(0.0, 0.0, 1.0);
            fm.Or.transformInv(tmpC0);
            fm.Or.transformInv(tmpC1);
            fm.Or.transformInv(tmpC2);
            tmpFwd.set(tmpC0.x, tmpC1.x, tmpC2.x);
            normalizeVec(tmpFwd);
            aimAz = Math.atan2(tmpFwd.y, tmpFwd.x);
            aimPitch = Math.asin(clamp(tmpFwd.z, -0.999, 0.999));
            pitchWrapInverted = false;
            updateAimDirVector();
        }

        // Run the 1:1 3D Mouse Aim Instructor + WASD/QE manual overrides
        instructor.update(
            fm,
            dt,
            aimDir,
            cfg,
            keyPitchDown,
            keyPitchUp,
            keyRollLeft,
            keyRollRight,
            keyYawLeft,
            keyYawRight
        );

        // Skip debug CSV disk writes while AutoTest is running at 32x-128x for maximum speed
        if (!autoTest.isRunning()) {
            logTelemetry(fm);
        }
    }

    private void pollTimeSpeed() {
        long now = System.currentTimeMillis();
        if ((now - lastSpeedPollMs) < 150L) return;
        lastSpeedPollMs = now;
        try {
            java.io.File f = new java.io.File(runtimeFile("timespeed.txt"));
            if (!f.exists() || f.length() == 0L) return;

            java.io.BufferedReader br = null;
            String s = null;
            try {
                br = new java.io.BufferedReader(new java.io.FileReader(f));
                s = br.readLine();
            } finally {
                if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
            }
            try { f.delete(); } catch (Throwable ignore) {}
            if (s == null) return;
            s = s.trim();
            if (s.length() == 0) return;
            float req = Float.parseFloat(s);
            if (req < 0.25f) req = 0.25f;
            if (req > 4096.0f) req = 4096.0f;
            applyTimeSpeed(req);
        } catch (Throwable ignore) {
        }
    }

    private void dumpFlyablePlanesOnce() {
        flyableDumped = true;
        PrintWriter pw = null;
        try {
            Class mainCls = Class.forName("com.maddox.il2.game.Main");
            Object mainCur = mainCls.getMethod("cur", new Class[0]).invoke(null, new Object[0]);
            if (mainCur == null) return;
            java.lang.reflect.Field acField = mainCls.getField("airClasses");
            Object listObj = acField.get(mainCur);
            if (!(listObj instanceof java.util.List)) return;
            java.util.List list = (java.util.List) listObj;

            Class propCls = Class.forName("com.maddox.rts.Property");
            Class objCls = Class.forName("java.lang.Object");
            Class strCls = Class.forName("java.lang.String");
            Method propValM = propCls.getMethod("value", new Class[] { objCls, strCls, objCls });

            new java.io.File(runtimeDir).mkdirs();
            pw = new PrintWriter(new FileWriter(runtimeFile("flyable_planes.txt"), false));
            for (int i = 0; i < list.size(); i++) {
                Object item = list.get(i);
                if (!(item instanceof Class)) continue;
                Class acCls = (Class) item;
                Object ckpt = null;
                try {
                    ckpt = propValM.invoke(null, new Object[] { acCls, "cockpitClass", null });
                } catch (Throwable ignore) {}
                if (ckpt == null) continue;
                String cn = acCls.getName();
                int dot = cn.lastIndexOf('.');
                if (dot >= 0) cn = cn.substring(dot + 1);
                if (cn.length() > 0 && !"Placeholder".equals(cn)) {
                    pw.println(cn);
                }
            }
            pw.flush();
        } catch (Throwable t) {
            logOnce("dumpFlyablePlanesOnce error", t);
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }

    private void setTimePause(boolean paused) {
        try {
            if (timeSetPauseM == null) {
                Class tCls = Class.forName("com.maddox.rts.Time");
                timeSetPauseM = tCls.getMethod("setPause", new Class[] { Boolean.TYPE });
            }
            timeSetPauseM.invoke(null, new Object[] { paused ? Boolean.TRUE : Boolean.FALSE });
        } catch (Throwable ignore) {}
    }

    private void pollLoadMission() {
        if (missionSwitchPending) return;
        long now = System.currentTimeMillis();
        if ((now - lastMissionPollMs) < 250L) return;
        lastMissionPollMs = now;
        java.io.File f = new java.io.File(runtimeFile("load_mission.txt"));
        if (!f.exists() || f.length() == 0L) return;

        String misPath = null;
        java.io.BufferedReader br = null;
        try {
            br = new java.io.BufferedReader(new java.io.FileReader(f));
            misPath = br.readLine();
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
        try { f.delete(); } catch (Throwable ignore) {}
        if (misPath == null) return;
        misPath = misPath.trim();
        if (misPath.length() == 0) return;

        // Strip accidental leading Missions/ prefix since Mission.load() prepends Missions/ automatically
        if (misPath.startsWith("Missions/") || misPath.startsWith("missions/")) {
            misPath = misPath.substring(9);
        }

        // Defer mission teardown/load to IL-2's native RTS MsgAction loop
        missionSwitchPending = true;
        missionSwitchStartMs = System.currentTimeMillis();
        applyTimeSpeed(1.0f);
        double delaySec = (World.getPlayerAircraft() == null) ? 0.6 : 0.15;
        if (World.getPlayerAircraft() != null) {
            setTimePause(true);
        }
        final String targetMis = misPath;
        try {
            new com.maddox.rts.MsgAction(64, delaySec, targetMis) {
                public void doAction(Object param) {
                    executeMissionSwitch((String) param);
                }
            };
        } catch (Throwable t) {
            missionSwitchPending = false;
            setTimePause(false);
            StringBuffer eb = new StringBuffer(64);
            eb.append("ERR MsgAction: ").append(t.getClass().getName());
            writeMissionStatus(eb.toString());
        }
    }

    private void resetTimeOverflow() {
        try {
            Class tCls = Class.forName("com.maddox.rts.Time");
            java.lang.reflect.Field[] fs = tCls.getDeclaredFields();
            for (int i = 0; i < fs.length; i++) {
                String fn = fs[i].getName().toLowerCase();
                if (fn.indexOf("overflow") >= 0) {
                    fs[i].setAccessible(true);
                    Class ft = fs[i].getType();
                    if (ft == Integer.TYPE) fs[i].setInt(null, 0);
                    else if (ft == Long.TYPE) fs[i].setLong(null, 0L);
                }
            }
        } catch (Throwable ignore) {}
    }

    private void executeMissionSwitch(String misPath) {
        String statusMsg = "OK";
        try {
            applyTimeSpeed(1.0f);
            setTimePause(true);
            resetTimeOverflow();
            clearManualKeys();
            lmbHeld = false;
            zoomActive = false;
            freeLookHeld = false;

            // Detach custom camera hook cleanly before destroying the aircraft/mission
            if (cameraAttached) {
                try {
                    Main3D m3d = Main3D.cur3D();
                    if (m3d != null && m3d.camera3D != null && m3d.camera3D.pos != null) {
                        m3d.camera3D.pos.changeBase(null, null, false);
                    }
                } catch (Throwable ignore) {}
                cameraAttached = false;
            }
            if (debugLog != null) {
                try { debugLog.flush(); debugLog.close(); } catch (Throwable ignore) {}
                debugLog = null;
            }

            StringBuffer checkPath = new StringBuffer(80);
            checkPath.append("Missions/").append(misPath);
            if (!new java.io.File(checkPath.toString()).exists()) {
                throw new java.io.FileNotFoundException(checkPath.toString());
            }

            Class mainCls = Class.forName("com.maddox.il2.game.Main");
            Object mainCur = mainCls.getMethod("cur", new Class[0]).invoke(null, new Object[0]);
            java.lang.reflect.Field misF = mainCls.getField("mission");
            Object oldMis = misF.get(mainCur);
            if (oldMis != null) {
                try {
                    Boolean isD = (Boolean) oldMis.getClass().getMethod("isDestroyed", new Class[0]).invoke(oldMis, new Object[0]);
                    if (isD == null || !isD.booleanValue()) {
                        oldMis.getClass().getMethod("destroy", new Class[0]).invoke(oldMis, new Object[0]);
                    }
                } catch (Throwable ignore) {}
            }
            try { System.gc(); } catch (Throwable ignore) {}
            Class misCls = Class.forName("com.maddox.il2.game.Mission");
            // Ensure single-player server NetServerParams + NetLocalControl (required when switching out of Intro track!)
            try {
                Boolean isSrv = (Boolean) misCls.getMethod("isServer", new Class[0]).invoke(null, new Object[0]);
                if (isSrv == null || !isSrv.booleanValue()) {
                    try {
                        Class nmtCls = Class.forName("com.maddox.il2.net.NetMissionTrack");
                        Boolean isP = (Boolean) nmtCls.getMethod("isPlaying", new Class[0]).invoke(null, new Object[0]);
                        if (isP != null && isP.booleanValue()) {
                            nmtCls.getMethod("stopPlaying", new Class[0]).invoke(null, new Object[0]);
                        }
                    } catch (Throwable ignore) {}
                    try {
                        java.lang.reflect.Field nspF = mainCls.getField("netServerParams");
                        Object oldNsp = nspF.get(mainCur);
                        if (oldNsp != null) {
                            try { oldNsp.getClass().getMethod("destroy", new Class[0]).invoke(oldNsp, new Object[0]); } catch (Throwable ignore) {}
                            nspF.set(mainCur, null);
                        }
                        Class nspCls = Class.forName("com.maddox.il2.net.NetServerParams");
                        nspCls.newInstance();
                        Object newNsp = nspF.get(mainCur);
                        if (newNsp != null) {
                            newNsp.getClass().getMethod("setMode", new Class[] { Integer.TYPE }).invoke(newNsp, new Object[] { new Integer(2) });
                        }
                        Class.forName("com.maddox.il2.net.NetLocalControl").newInstance();
                    } catch (Throwable ignore) {}
                }
            } catch (Throwable ignore) {}
            Class strCls = Class.forName("java.lang.String");
            try {
                misCls.getMethod("load", new Class[] { strCls }).invoke(null, new Object[] { misPath });
            } catch (Throwable loadErr) {
                if (misF.get(mainCur) == null) throw loadErr;
            }
            Object newMis = misF.get(mainCur);
            if (newMis != null) {
                try {
                    newMis.getClass().getMethod("doBegin", new Class[0]).invoke(newMis, new Object[0]);
                } catch (Throwable ignore) {}
            }
            setTimePause(false);
            applyTimeSpeed(1.0f);
            resetTimeOverflow();
            lastPlayer = null;
            lastSyncedFM = null;
            cameraAttached = false;
            StringBuffer okb = new StringBuffer(80);
            okb.append("OK ").append(misPath);
            statusMsg = okb.toString();
        } catch (Throwable t) {
            Throwable cause = t;
            if (t instanceof java.lang.reflect.InvocationTargetException) {
                Throwable inner = ((java.lang.reflect.InvocationTargetException) t).getTargetException();
                if (inner != null) cause = inner;
            }
            StringBuffer erb = new StringBuffer(120);
            erb.append("ERR ").append(cause.getClass().getName()).append(": ").append(cause.getMessage());
            statusMsg = erb.toString();
        } finally {
            if (!"WAIT".equals(statusMsg)) {
                missionSwitchPending = false;
                writeMissionStatus(statusMsg);
            }
        }
    }

    private static void writeMissionStatus(String statusMsg) {
        PrintWriter pw = null;
        try {
            new java.io.File(runtimeDir).mkdirs();
            pw = new PrintWriter(new FileWriter(runtimeFile("load_mission_status.txt"), false));
            pw.println(statusMsg);
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }

    private void applyTimeSpeed(float req) {
        try {
            if (!timeSpeedReflectDone) {
                timeSpeedReflectDone = true;
                Class tCls = Class.forName("com.maddox.rts.Time");
                try { timeSetSpeedM = tCls.getMethod("setSpeed", new Class[] { Float.TYPE }); } catch (Throwable ignore) {}
                try { timeGetSpeedM = tCls.getMethod("speed", new Class[0]); } catch (Throwable ignore) {}
                try {
                    timeSpeedField = tCls.getDeclaredField("speed");
                    timeSpeedField.setAccessible(true);
                } catch (Throwable ignore) {}
            }
            if (timeSetSpeedM != null) {
                timeSetSpeedM.invoke(null, new Object[] { new Float(req) });
            }
            float actual = req;
            if (timeGetSpeedM != null) {
                Object r = timeGetSpeedM.invoke(null, new Object[0]);
                if (r instanceof Number) actual = ((Number) r).floatValue();
            }
            // If Time.setSpeed() internally capped it (e.g. at 8x or 32x), set Time.speed field directly!
            if (Math.abs(actual - req) > 0.5f && timeSpeedField != null) {
                timeSpeedField.setFloat(null, req);
                if (timeGetSpeedM != null) {
                    Object r = timeGetSpeedM.invoke(null, new Object[0]);
                    if (r instanceof Number) actual = ((Number) r).floatValue();
                } else {
                    actual = req;
                }
            }
            StringBuffer msg = new StringBuffer("TIME SPEED: ");
            msg.append((int) Math.round((double) actual)).append("x");
            showToast(msg.toString(), 1500L);
            PrintWriter pw = null;
            try {
                new java.io.File(runtimeDir).mkdirs();
                pw = new PrintWriter(new FileWriter(runtimeFile("timespeed_status.txt"), false));
                pw.println(actual);
                pw.flush();
            } finally {
                if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
            }
        } catch (Throwable t) {
            logOnce("applyTimeSpeed error", t);
        }
    }

    private boolean syncAircraftProfile(Aircraft pl) {
        String pid = extractPlaneId(pl);
        return instructor.setActiveAircraft(pid);
    }

    private static String extractPlaneId(Aircraft ac) {
        if (ac == null) return "_default";
        String cn = ac.getClass().getName();
        int dot = cn.lastIndexOf('.');
        if (dot >= 0) cn = cn.substring(dot + 1);
        StringBuffer sb = new StringBuffer(cn.length());
        for (int i = 0; i < cn.length(); i++) {
            char c = cn.charAt(i);
            if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-') {
                sb.append(c);
            } else {
                sb.append('_');
            }
        }
        return (sb.length() > 0) ? sb.toString() : "_default";
    }

    private void logAircraftInfo(FlightModelMain fm) {
        if (isParallelWorker) return;
        PrintWriter pw = null;
        try {
            new java.io.File(runtimeDir).mkdirs();
            Aircraft pl = World.getPlayerAircraft();
            pw = new PrintWriter(new FileWriter(runtimeFile("aircraft.txt"), true));
            StringBuffer sb = new StringBuffer(160);
            sb.append(pl != null ? pl.getClass().getName() : "?");
            sb.append(" SensPitch=").append(fm.SensPitch);
            sb.append(" SensYaw=").append(fm.SensYaw);
            sb.append(" SensRoll=").append(fm.SensRoll);
            sb.append(" AOA_Crit=").append(fm.AOA_Crit);
            sb.append(" Wingspan=").append(fm.Wingspan);
            sb.append(" Length=").append(fm.Length);
            pw.println(sb.toString());
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }

    private void logTelemetry(FlightModelMain fm) {
        if (isParallelWorker) return;
        long now = Time.real();
        if (lastDebugLogTime != 0L && (now - lastDebugLogTime) < 20L) return; // 50 Hz
        lastDebugLogTime = now;
        try {
            if (debugLog == null) {
                new java.io.File(runtimeDir).mkdirs();
                debugLog = new PrintWriter(new FileWriter(runtimeFile("debug.csv"), false));
                debugStartTime = now;
                debugLog.println("t,spd_kmh,aoa,aos,aim_az,aim_el,nose_az,nose_el,tot_err,p_err,y_err,r_err,p_rate,y_rate,r_rate,elev,ail,rud,p_i,y_i,r_i,stall");
                debugLog.flush();
            }
            double tSec = (double) (now - debugStartTime) * 0.001;
            StringBuffer sb = new StringBuffer(192);
            appendD(sb, tSec, 2); sb.append(',');
            appendD(sb, (double) fm.getSpeedKMH(), 1); sb.append(',');
            appendD(sb, (double) fm.getAOA(), 2); sb.append(',');
            appendD(sb, (double) fm.getAOS(), 2); sb.append(',');
            appendD(sb, Math.toDegrees(aimAz), 2); sb.append(',');
            appendD(sb, Math.toDegrees(aimPitch), 2); sb.append(',');
            appendD(sb, instructor.lastNoseAzDeg, 2); sb.append(',');
            appendD(sb, instructor.lastNoseElDeg, 2); sb.append(',');
            appendD(sb, instructor.lastTotalErrDeg, 2); sb.append(',');
            appendD(sb, instructor.lastPitchErrDeg, 2); sb.append(',');
            appendD(sb, instructor.lastYawErrDeg, 2); sb.append(',');
            appendD(sb, instructor.lastRollErrDeg, 2); sb.append(',');
            appendD(sb, instructor.lastPitchRateDeg, 1); sb.append(',');
            appendD(sb, instructor.lastYawRateDeg, 1); sb.append(',');
            appendD(sb, instructor.lastRollRateDeg, 1); sb.append(',');
            appendD(sb, (double) instructor.lastElevator, 3); sb.append(',');
            appendD(sb, (double) instructor.lastAileron, 3); sb.append(',');
            appendD(sb, (double) instructor.lastRudder, 3); sb.append(',');
            appendD(sb, instructor.lastPitchInteg, 3); sb.append(',');
            appendD(sb, instructor.lastYawInteg, 3); sb.append(',');
            appendD(sb, 0.0, 3); sb.append(',');
            sb.append(instructor.stallLimiting ? '1' : '0');
            debugLog.println(sb.toString());
            debugLog.flush();
        } catch (Throwable ignore) {
        }
    }

    private static void appendD(StringBuffer sb, double v, int decimals) {
        if (v < 0.0) {
            sb.append('-');
            v = -v;
        }
        long mult = 1L;
        for (int i = 0; i < decimals; i++) mult *= 10L;
        long scaled = Math.round(v * (double) mult);
        long whole = scaled / mult;
        long frac = scaled % mult;
        sb.append(whole);
        sb.append('.');
        for (long div = mult / 10L; div >= 1L; div /= 10L) {
            sb.append((frac / div) % 10L);
        }
    }

    private void showToast(String msg, long durationMs) {
        statusToast = msg;
        toastEndTime = Time.real() + durationMs;
    }

    private void queueScrollThrottle(int dz) {
        int clicks;
        if (Math.abs(dz) >= 120) {
            clicks = dz / 120;
        } else {
            clicks = (dz > 0) ? 1 : -1;
        }
        pendingWheelClicks += clicks;
        if (pendingWheelClicks > 25) pendingWheelClicks = 25;
        if (pendingWheelClicks < -25) pendingWheelClicks = -25;
    }

    private void applyWheelThrottleCmd(int clicks) {
        try {
            if (!hotKeyExecLookedUp) {
                hotKeyExecLookedUp = true;
                Class hkcCls = Class.forName("com.maddox.rts.HotKeyCmd");
                Class strCls = Class.forName("java.lang.String");
                hotKeyExecM = hkcCls.getMethod("exec", new Class[] { strCls, strCls });
            }
            if (hotKeyExecM != null) {
                String cmd = (clicks > 0) ? "AIRCRAFT_POWER_PLUS_5" : "AIRCRAFT_POWER_MINUS_5";
                int n = (clicks > 0) ? clicks : -clicks;
                Object[] params = new Object[] { "pilot", cmd };
                for (int i = 0; i < n; i++) {
                    hotKeyExecM.invoke(null, params);
                }
            }
        } catch (Throwable ignore) {
        }
    }

    private void ensureMouseWinReflect() {
        if (mouseWinReflectDone) return;
        mouseWinReflectDone = true;
        try {
            Class rtsCls = Class.forName("com.maddox.rts.RTSConf");
            Object rtsCur = rtsCls.getField("cur").get(null);
            if (rtsCur != null) {
                mainWindowObj = rtsCls.getField("mainWindow").get(rtsCur);
                if (mainWindowObj != null) {
                    Class mwCls = mainWindowObj.getClass();
                    mainWindowFocusedM = mwCls.getMethod("isFocused", new Class[0]);
                    try { mainWindowPosXM = mwCls.getMethod("posX", new Class[0]); } catch (Throwable ignore) {}
                    try { mainWindowPosYM = mwCls.getMethod("posY", new Class[0]); } catch (Throwable ignore) {}
                    try { mainWindowWidthM = mwCls.getMethod("width", new Class[0]); } catch (Throwable ignore) {}
                    try { mainWindowHeightM = mwCls.getMethod("height", new Class[0]); } catch (Throwable ignore) {}
                }
            }
            try {
                cursorRobot = new java.awt.Robot();
            } catch (Throwable ignore) {
                cursorRobot = null;
            }
            Class mouseCls = Class.forName("com.maddox.rts.Mouse");
            mouseAdapterObj = mouseCls.getMethod("adapter", new Class[0]).invoke(null, new Object[0]);
            mouseSetCursorM = mouseCls.getMethod("setMouseCursor", new Class[] { Integer.TYPE });

            Class winCls = Class.forName("com.maddox.rts.MouseWin");
            mouseWinOnlyAbsF = winCls.getDeclaredField("bOnlyAbsMove");
            mouseWinOnlyAbsF.setAccessible(true);
            mouseWinSetCursorM = winCls.getMethod("setCursor", new Class[] { Integer.TYPE });

            Class dxCls = null;
            try {
                dxCls = Class.forName("com.maddox.rts.MouseDX");
                mouseDXIsCreatedM = dxCls.getMethod("isCreated", new Class[0]);
            } catch (Throwable ignore) {}

            Object[] roots = new Object[] { rtsCur, mouseAdapterObj };
            for (int ri = 0; ri < roots.length; ri++) {
                Object r = roots[ri];
                if (r == null) continue;
                Class sc = r.getClass();
                while (sc != null) {
                    java.lang.reflect.Field[] dfs = sc.getDeclaredFields();
                    for (int fi = 0; fi < dfs.length; fi++) {
                        try {
                            dfs[fi].setAccessible(true);
                            Object val = dfs[fi].get(r);
                            if (val != null) {
                                if (mouseWinObj == null && winCls.isInstance(val)) {
                                    mouseWinObj = val;
                                }
                                if (mouseDXObj == null && dxCls != null && dxCls.isInstance(val)) {
                                    mouseDXObj = val;
                                }
                            }
                        } catch (Throwable ignore) {}
                    }
                    sc = sc.getSuperclass();
                }
            }

            boolean dxActive = false;
            if (mouseDXObj != null && mouseDXIsCreatedM != null) {
                try {
                    Object res = mouseDXIsCreatedM.invoke(mouseDXObj, new Object[0]);
                    dxActive = (res instanceof Boolean) && ((Boolean) res).booleanValue();
                } catch (Throwable ignore) {}
            }
            int confMouseUse = readConfMouseUse();
            if (confMouseUse == 2) {
                useMouseWinMode = false;
            } else if (confMouseUse == 1) {
                useMouseWinMode = (mouseWinObj != null);
            } else {
                useMouseWinMode = (mouseWinObj != null) && !dxActive;
            }
            System.out.println(useMouseWinMode
                ? "[WTMouseAim] Detected mouseUse=1 (MouseWin) - using abs-delta + center-lock."
                : "[WTMouseAim] Detected mouseUse=2 (DirectInput / MouseDX) - using relative msgMouseMove.");
        } catch (Throwable ignore) {}
    }

    private static int readConfMouseUse() {
        java.io.BufferedReader br = null;
        try {
            java.io.File f = new java.io.File("conf.ini");
            if (!f.exists()) return -1;
            br = new java.io.BufferedReader(new java.io.FileReader(f));
            boolean inRts = false;
            String line;
            while ((line = br.readLine()) != null) {
                String t = line.trim();
                if (t.length() == 0 || t.startsWith(";") || t.startsWith("#")) continue;
                if (t.startsWith("[")) {
                    inRts = "[rts]".equalsIgnoreCase(t);
                    continue;
                }
                if (inRts && t.toLowerCase().startsWith("mouseuse=")) {
                    return Integer.parseInt(t.substring(9).trim());
                }
            }
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
        return -1;
    }

    private void rollbackPreWheel(long nowMs) {
        if ((nowMs - lastAbsApplyMs) <= 45L) {
            lastAbsX = prevApplyAbsX;
            lastAbsY = prevApplyAbsY;
            aimAz = prevApplyAimAz;
            aimPitch = prevApplyAimPitch;
            freeAz = prevApplyFreeAz;
            freePitch = prevApplyFreePitch;
            updateAimDirVector();
            lastAbsApplyMs = 0L;
        }
    }

    private boolean isMainWindowFocused() {
        try {
            ensureMouseWinReflect();
            if (mainWindowObj != null && mainWindowFocusedM != null) {
                Object res = mainWindowFocusedM.invoke(mainWindowObj, new Object[0]);
                return (res instanceof Boolean) && ((Boolean) res).booleanValue();
            }
        } catch (Throwable ignore) {}
        return true;
    }

    private int getMainWindowInt(Method m, int def) {
        try {
            if (mainWindowObj != null && m != null) {
                Object res = m.invoke(mainWindowObj, new Object[0]);
                if (res instanceof Number) return ((Number) res).intValue();
            }
        } catch (Throwable ignore) {}
        return def;
    }

    private void setWinCursorLock(boolean lock) {
        try {
            ensureMouseWinReflect();
            if (mouseWinObj != null && mouseWinOnlyAbsF != null) {
                // Keep bOnlyAbsMove=true under mouseUse=1 so ONLY msgMouseAbsMove fires (clean delta tracking, no double-fire!)
                mouseWinOnlyAbsF.setBoolean(mouseWinObj, true);
            }
            if (mouseWinObj != null && mouseWinSetCursorM != null) {
                mouseWinSetCursorM.invoke(mouseWinObj, new Object[] { new Integer(lock ? 0 : 1) });
            }
            if (mouseAdapterObj != null && mouseSetCursorM != null) {
                mouseSetCursorM.invoke(mouseAdapterObj, new Object[] { new Integer(lock ? 0 : 1) });
            }
            if (lock && cursorRobot != null) {
                int w = getMainWindowInt(mainWindowWidthM, 1920);
                int h = getMainWindowInt(mainWindowHeightM, 1080);
                int wx = getMainWindowInt(mainWindowPosXM, 0) + (w / 2);
                int wy = getMainWindowInt(mainWindowPosYM, 0) + (h / 2);
                pendingWarp = true;
                hasLastAbs = false;
                lastWarpMs = System.currentTimeMillis();
                cursorRobot.mouseMove(wx, wy);
            } else {
                pendingWarp = false;
                hasLastAbs = false;
            }
        } catch (Throwable ignore) {}
    }

    private void ensureGunnerReflect() {
        if (gunnerReflectDone) return;
        gunnerReflectDone = true;
        try {
            Class m3dCls = Class.forName("com.maddox.il2.game.Main3D");
            cockpitCurField = m3dCls.getField("cockpitCur");
            try { cockpitCurIndxM = m3dCls.getMethod("cockpitCurIndx", new Class[0]); } catch (Throwable ignore) {}
            try { overLoadField = m3dCls.getField("overLoad"); } catch (Throwable ignore) {}
            cockpitGunnerCls = Class.forName("com.maddox.il2.objects.air.CockpitGunner");
        } catch (Throwable ignore) {
        }
    }

    private void setOverLoadShow(Main3D main3d, boolean show) {
        if (main3d == null) return;
        try {
            ensureGunnerReflect();
            if (overLoadField != null) {
                Object ol = overLoadField.get(main3d);
                if (ol != null) {
                    if (overLoadSetShowM == null) {
                        overLoadSetShowM = ol.getClass().getMethod("setShow", new Class[] { Boolean.TYPE });
                    }
                    if (overLoadSetShowM != null) {
                        overLoadSetShowM.invoke(ol, new Object[] { show ? Boolean.TRUE : Boolean.FALSE });
                    }
                }
            }
        } catch (Throwable ignore) {
        }
    }

    private boolean isInGunnerCockpit(Main3D main3d) {
        try {
            ensureGunnerReflect();
            if (cockpitCurField != null && cockpitGunnerCls != null) {
                Object cur = cockpitCurField.get(main3d);
                return cur != null && cockpitGunnerCls.isInstance(cur);
            }
        } catch (Throwable ignore) {
        }
        return false;
    }

    private int getCockpitIndex(Main3D main3d) {
        try {
            if (cockpitCurIndxM != null && main3d != null) {
                Object res = cockpitCurIndxM.invoke(main3d, new Object[0]);
                if (res instanceof Number) return ((Number) res).intValue();
            }
        } catch (Throwable ignore) {}
        return 0;
    }

    private void ensureHookPilot() throws Exception {
        if (!hookPilotLookedUp) {
            hookPilotLookedUp = true;
            Class hpCls = Class.forName("com.maddox.il2.engine.hotkey.HookPilot");
            java.lang.reflect.Field curF = hpCls.getField("current");
            hookPilotCurrent = curF.get(null);
            try {
                hookPilotUseMouseM = hpCls.getMethod("useMouse", new Class[] { Boolean.TYPE });
            } catch (Throwable ignore) {}
            try {
                hookPilotResetM = hpCls.getMethod("reset", new Class[0]);
            } catch (Throwable ignore) {}
            try {
                hookPilotDoAimM = hpCls.getMethod("doAim", new Class[] { Boolean.TYPE });
            } catch (Throwable ignore) {}
            try {
                hookPilotViewSetM = hpCls.getMethod("setInstantOrient", new Class[] { Float.TYPE, Float.TYPE, Float.TYPE });
            } catch (Throwable ignore) {
                try {
                    hookPilotViewSetM = hpCls.getMethod("viewSet", new Class[] { Float.TYPE, Float.TYPE, Float.TYPE });
                } catch (Throwable ignore2) {}
            }
        }
        if (hookPilotCurrent == null) {
            Class hpCls = Class.forName("com.maddox.il2.engine.hotkey.HookPilot");
            hookPilotCurrent = hpCls.getField("current").get(null);
        }
    }

    private void setCockpitHookMouse(boolean enableMouse, boolean resetHead) {
        try {
            ensureHookPilot();
            if (hookPilotCurrent != null) {
                if (hookPilotUseMouseM != null) {
                    hookPilotUseMouseM.invoke(hookPilotCurrent, new Object[] { enableMouse ? Boolean.TRUE : Boolean.FALSE });
                }
                if (resetHead && hookPilotResetM != null) {
                    hookPilotResetM.invoke(hookPilotCurrent, new Object[0]);
                }
            }
        } catch (Throwable ignore) {
        }
    }

    private void setCockpitAimMode(boolean aimOn) {
        try {
            ensureHookPilot();
            if (hookPilotCurrent != null && hookPilotDoAimM != null) {
                hookPilotDoAimM.invoke(hookPilotCurrent, new Object[] { aimOn ? Boolean.TRUE : Boolean.FALSE });
            }
        } catch (Throwable ignore) {
        }
    }

    private void setCockpitHeadAngles(float azDeg, float elDeg) {
        try {
            ensureHookPilot();
            if (hookPilotCurrent != null && hookPilotViewSetM != null) {
                hookPilotViewSetM.invoke(hookPilotCurrent, new Object[] { new Float(azDeg), new Float(elDeg), new Float(0.0f) });
            }
        } catch (Throwable ignore) {
        }
    }

    private static void rotateAroundAxis(Vector3d v, Vector3d axis, double angleRad) {
        double c = Math.cos(angleRad);
        double s = Math.sin(angleRad);
        double omc = 1.0 - c;
        double kx = axis.x, ky = axis.y, kz = axis.z;
        double vx = v.x, vy = v.y, vz = v.z;
        // k x v
        double cx = ky * vz - kz * vy;
        double cy = kz * vx - kx * vz;
        double cz = kx * vy - ky * vx;
        // k . v
        double d = kx * vx + ky * vy + kz * vz;
        v.x = vx * c + cx * s + kx * d * omc;
        v.y = vy * c + cy * s + ky * d * omc;
        v.z = vz * c + cz * s + kz * d * omc;
    }

    private static void normalizeVec(Vector3d v) {
        double len = Math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
        if (len > 1e-9) {
            v.x /= len;
            v.y /= len;
            v.z /= len;
        }
    }

    private static double wrapAngle(double a) {
        while (a > Math.PI) a -= 2.0 * Math.PI;
        while (a < -Math.PI) a += 2.0 * Math.PI;
        return a;
    }

    private static double clamp(double v, double lo, double hi) {
        if (v < lo) return lo;
        if (v > hi) return hi;
        return v;
    }

    private static float smoothstepF(float edge0, float edge1, float x) {
        float t = (x - edge0) / (edge1 - edge0);
        if (t < 0.0f) t = 0.0f;
        if (t > 1.0f) t = 1.0f;
        return t * t * (3.0f - 2.0f * t);
    }

    private static boolean loggedError = false;
    private static void logOnce(String msg, Throwable t) {
        if (!loggedError) {
            loggedError = true;
            StringBuffer sb = new StringBuffer();
            sb.append("[WTMouseAim] ");
            sb.append(msg);
            sb.append(": ");
            sb.append(t.toString());
            System.out.println(sb.toString());
            t.printStackTrace();
        }
    }
}
