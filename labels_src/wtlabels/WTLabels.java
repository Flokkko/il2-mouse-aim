package wtlabels;

import java.lang.reflect.Method;
import java.util.HashMap;
import java.util.List;

import com.maddox.JGP.Point3d;
import com.maddox.il2.ai.World;
import com.maddox.il2.engine.Actor;
import com.maddox.il2.engine.Engine;
import com.maddox.il2.engine.Mat;
import com.maddox.il2.engine.Render;
import com.maddox.il2.engine.TTFont;
import com.maddox.il2.game.Main3D;
import com.maddox.il2.objects.air.Aircraft;

/**
 * Standalone 3D Aircraft Labels UI Mod for IL-2 Sturmovik 1946 (Java 1.3.1).
 *
 * Displays crisp aircraft labels for Friendly (Blue), Wingman/Squad (Green), and Enemy (Red):
 *   - Plane Type centered above the aircraft
 *   - Subtle marker dot/diamond on the aircraft
 *   - Range in km (e.g. "2.72 km") centered below the aircraft
 *   - Smooth distance fade near max range + drop shadow for bright-sky readability
 */
public class WTLabels {
    private static WTLabels instance = null;

    private final WTLabelsConfig cfg = new WTLabelsConfig();
    private boolean initialized = false;
    private TTFont font = null;

    private final Point3d scr = new Point3d();
    private final Point3d tmpPos = new Point3d();
    private final Point3d tmpCam = new Point3d();
    private final float[] diamondXYZ = new float[5 * 3];

    // Cached Class -> clean aircraft display name (zero per-frame reflection!)
    private final HashMap nameCache = new HashMap();
    private boolean reflectLookedUp = false;
    private Method propStringValueM = null;
    private Method i18nPlaneM = null;
    private Method getArmyM = null;
    private Method isAliveM = null;
    private Method getWingM = null;

    // Aircraft label RGB components (packed into IL-2 OpenGL 0xAABBGGRR with dynamic alpha)
    // Enemy Red (#E83A3A)
    private static final int ENEMY_R = 0xE8, ENEMY_G = 0x3A, ENEMY_B = 0x3A;
    // Friendly Blue (#4E96FF)
    private static final int FRIEND_R = 0x4E, FRIEND_G = 0x96, FRIEND_B = 0xFF;
    // Squad/Wingman Green (#6CE65A)
    private static final int SQUAD_R = 0x6C, SQUAD_G = 0xE6, SQUAD_B = 0x5A;

    private WTLabels() {}

    public static synchronized WTLabels get() {
        if (instance == null) {
            instance = new WTLabels();
            instance.init();
        }
        return instance;
    }

    public static void renderHUD(Object main3dObj) {
        try {
            if (main3dObj instanceof Main3D) {
                get().onRenderHUD((Main3D) main3dObj);
            }
        } catch (Throwable ignore) {
        }
    }

    public static void shutdown() {
        instance = null;
    }

    private void init() {
        if (initialized) return;
        initialized = true;
        cfg.loadOrCreate("WTLabels.ini");
        System.out.println(cfg.enabled
            ? "[WTLabels] Initialized Aircraft Labels Mod (enabled=true)"
            : "[WTLabels] Initialized Aircraft Labels Mod (enabled=false)");
    }

    private void onRenderHUD(Main3D main3d) {
        if (!cfg.enabled || main3d == null || main3d.renderHUD == null) return;
        Aircraft player = World.getPlayerAircraft();
        if (player == null || !Actor.isValid(player)) return;

        int vw = main3d.renderHUD.getViewPortWidth();
        int vh = main3d.renderHUD.getViewPortHeight();
        if (vw <= 0 || vh <= 0) return;

        ensureReflect();
        ensureFont();
        if (font == null) return;

        if (main3d.camera3D != null && main3d.camera3D.pos != null) {
            main3d.camera3D.pos.getRender(tmpCam);
        } else if (player.pos != null) {
            player.pos.getRender(tmpCam);
        } else {
            return;
        }
        Point3d camPt = tmpCam;

        int playerArmy = invokeInt(getArmyM, player, 0);
        Object playerWing = invokeObj(getWingM, player);

        List targets = Engine.targets();
        if (targets == null) return;

        int matFlags = Mat.MODULATE | Mat.NOTEXTURE | Mat.BLEND;
        int n = targets.size();

        for (int i = 0; i < n; i++) {
            Object obj = targets.get(i);
            if (!(obj instanceof Aircraft)) continue;
            Aircraft ac = (Aircraft) obj;
            if (ac == player) continue;
            if (!Actor.isValid(ac)) continue;
            if (!invokeBool(isAliveM, ac, true)) continue;
            if (ac.pos == null) continue;

            ac.pos.getRender(tmpPos);
            Point3d p = tmpPos;

            int army = invokeInt(getArmyM, ac, 0);
            if (army <= 0) continue;
            boolean isFriendly = (army == playerArmy);
            if (isFriendly && !cfg.showFriendly) continue;
            if (!isFriendly && !cfg.showEnemy) continue;

            double dx = p.x - camPt.x;
            double dy = p.y - camPt.y;
            double dz = p.z - camPt.z;
            double distM = Math.sqrt(dx * dx + dy * dy + dz * dz);
            double distKm = distM * 0.001;

            double maxKm = isFriendly ? (double) cfg.maxFriendlyRangeKm : (double) cfg.maxEnemyRangeKm;
            if (distKm > maxKm || distM < 5.0) continue;

            if (!main3d.project2d(p, scr)) continue;
            if (scr.z <= 0.0 || scr.z >= 1.0) continue;
            float sx = (float) scr.x;
            float sy = (float) scr.y;
            if (sx < -40.0f || sx > (float) (vw + 40) || sy < -40.0f || sy > (float) (vh + 40)) continue;

            // Smooth alpha fade: far edge (outer 25% of maxRange) AND close-in (<2.0 km -> 0.35 km)
            double alphaF = 1.0;
            double fadeStart = maxKm * 0.75;
            if (distKm > fadeStart) {
                alphaF = 1.0 - (distKm - fadeStart) / (maxKm - fadeStart);
            }
            if (cfg.nearFadeStartKm > cfg.nearFadeEndKm && distKm < (double) cfg.nearFadeStartKm) {
                double nearF = (distKm - (double) cfg.nearFadeEndKm) / ((double) cfg.nearFadeStartKm - (double) cfg.nearFadeEndKm);
                if (nearF < 0.0) nearF = 0.0;
                if (nearF < alphaF) alphaF = nearF;
            }
            if (alphaF < 0.0) alphaF = 0.0;
            int a = (int) Math.round(alphaF * 242.0);
            if (a < 10) continue;

            boolean isWingman = isFriendly && cfg.showWingmanGreen && playerWing != null && playerWing == invokeObj(getWingM, ac);
            int r, g, b;
            if (isWingman) {
                r = SQUAD_R; g = SQUAD_G; b = SQUAD_B;
            } else if (isFriendly) {
                r = FRIEND_R; g = FRIEND_G; b = FRIEND_B;
            } else {
                r = ENEMY_R; g = ENEMY_G; b = ENEMY_B;
            }
            int col = packABGR(a, r, g, b);
            int shadowCol = packABGR((int) Math.round(alphaF * 175.0), 0, 0, 0);

            // 1. Subtle target dot/diamond on the aircraft
            if (cfg.showDot) {
                Render.drawBeginLines(-1);
                float d = (distKm < 1.5 && !isFriendly) ? 3.5f : 2.5f;
                drawDiamond(sx, sy, d, 1.5f, col, matFlags);
                Render.drawEnd();
            }

            // 2. Plane Type centered ABOVE the aircraft
            if (cfg.showPlaneType) {
                String typeName = getPlaneDisplayName(ac);
                if (typeName != null && typeName.length() > 0) {
                    float tw = font.width(typeName);
                    float tx = sx - tw * 0.5f;
                    float ty = sy + cfg.labelOffsetUp;
                    if (cfg.showShadow) {
                        font.output(shadowCol, tx + 1.0f, ty - 1.0f, 0.0f, typeName);
                    }
                    font.output(col, tx, ty, 0.0f, typeName);
                }
            }

            // 3. Distance in km (e.g. "2.72 km") centered BELOW the aircraft
            if (cfg.showRangeKm) {
                String distStr = formatKm(distKm);
                float dw = font.width(distStr);
                float dxPos = sx - dw * 0.5f;
                float dyPos = sy - cfg.labelOffsetDown;
                if (cfg.showShadow) {
                    font.output(shadowCol, dxPos + 1.0f, dyPos - 1.0f, 0.0f, distStr);
                }
                font.output(col, dxPos, dyPos, 0.0f, distStr);
            }
        }
    }

    private void drawDiamond(float cx, float cy, float r, float w, int color, int matFlags) {
        diamondXYZ[0]  = cx;     diamondXYZ[1]  = cy + r; diamondXYZ[2]  = 0.0f;
        diamondXYZ[3]  = cx + r; diamondXYZ[4]  = cy;     diamondXYZ[5]  = 0.0f;
        diamondXYZ[6]  = cx;     diamondXYZ[7]  = cy - r; diamondXYZ[8]  = 0.0f;
        diamondXYZ[9]  = cx - r; diamondXYZ[10] = cy;     diamondXYZ[11] = 0.0f;
        diamondXYZ[12] = cx;     diamondXYZ[13] = cy + r; diamondXYZ[14] = 0.0f;
        Render.drawLines(diamondXYZ, 5, w, color, matFlags, 3);
    }

    private String getPlaneDisplayName(Aircraft ac) {
        Class cls = ac.getClass();
        String cached = (String) nameCache.get(cls);
        if (cached != null) return cached;

        String name = null;
        try {
            if (propStringValueM != null) {
                Object key = propStringValueM.invoke(null, new Object[] { cls, "keyName", null });
                if (key instanceof String && ((String) key).length() > 0) {
                    String keyStr = (String) key;
                    if (i18nPlaneM != null) {
                        Object loc = i18nPlaneM.invoke(null, new Object[] { keyStr });
                        if (loc instanceof String && ((String) loc).length() > 0) {
                            name = (String) loc;
                        }
                    }
                    if (name == null) name = keyStr;
                }
            }
        } catch (Throwable ignore) {
        }

        if (name == null || name.length() == 0) {
            String cn = cls.getName();
            int dot = cn.lastIndexOf('.');
            if (dot >= 0) cn = cn.substring(dot + 1);
            name = cn.replace('_', '-');
        }
        nameCache.put(cls, name);
        return name;
    }

    private static String formatKm(double km) {
        long scaled = Math.round(km * 100.0);
        if (scaled < 0L) scaled = 0L;
        long w = scaled / 100L;
        long f = scaled % 100L;
        StringBuffer sb = new StringBuffer(10);
        sb.append(w).append('.');
        if (f < 10L) sb.append('0');
        sb.append(f).append(" km");
        return sb.toString();
    }

    private static int packABGR(int a, int r, int g, int b) {
        return ((a & 0xFF) << 24) | ((b & 0xFF) << 16) | ((g & 0xFF) << 8) | (r & 0xFF);
    }

    private void ensureFont() {
        if (font != null) return;
        try { font = TTFont.get(cfg.fontName); } catch (Throwable ignore) {}
        if (font == null) {
            try { font = TTFont.get("arialSmall"); } catch (Throwable ignore) {}
        }
        if (font == null) {
            try { font = TTFont.get("courSmall"); } catch (Throwable ignore) {}
        }
        if (font == null) {
            try { font = TTFont.get("arial10"); } catch (Throwable ignore) {}
        }
    }

    private void ensureReflect() {
        if (reflectLookedUp) return;
        reflectLookedUp = true;
        try {
            Class objCls = Class.forName("java.lang.Object");
            Class strCls = Class.forName("java.lang.String");
            Class propCls = Class.forName("com.maddox.rts.Property");
            propStringValueM = propCls.getMethod("stringValue", new Class[] { objCls, strCls, strCls });
        } catch (Throwable ignore) {}
        try {
            Class strCls = Class.forName("java.lang.String");
            Class i18nCls = Class.forName("com.maddox.il2.game.I18N");
            i18nPlaneM = i18nCls.getMethod("plane", new Class[] { strCls });
        } catch (Throwable ignore) {}
        try {
            Class actCls = Class.forName("com.maddox.il2.engine.Actor");
            getArmyM = actCls.getMethod("getArmy", new Class[0]);
            isAliveM = actCls.getMethod("isAlive", new Class[0]);
        } catch (Throwable ignore) {}
        try {
            Class airCls = Class.forName("com.maddox.il2.objects.air.Aircraft");
            getWingM = airCls.getMethod("getWing", new Class[0]);
        } catch (Throwable ignore) {}
    }

    private static int invokeInt(Method m, Object target, int def) {
        if (m == null || target == null) return def;
        try {
            Object res = m.invoke(target, new Object[0]);
            if (res instanceof Number) return ((Number) res).intValue();
        } catch (Throwable ignore) {}
        return def;
    }

    private static boolean invokeBool(Method m, Object target, boolean def) {
        if (m == null || target == null) return def;
        try {
            Object res = m.invoke(target, new Object[0]);
            if (res instanceof Boolean) return ((Boolean) res).booleanValue();
        } catch (Throwable ignore) {}
        return def;
    }

    private static Object invokeObj(Method m, Object target) {
        if (m == null || target == null) return null;
        try {
            return m.invoke(target, new Object[0]);
        } catch (Throwable ignore) {}
        return null;
    }
}
