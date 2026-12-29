package wt;

import com.maddox.JGP.Point3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.ai.World;
import com.maddox.il2.engine.Mat;
import com.maddox.il2.engine.Orient;
import com.maddox.il2.engine.Render;
import com.maddox.il2.engine.TTFont;
import com.maddox.il2.fm.FlightModel;
import com.maddox.il2.game.Main3D;
import com.maddox.il2.objects.air.Aircraft;

/**
 * 1:1 3D Mouse Aim Mouse Aim HUD Renderer (Java 1.3.1 compatible).
 *
 * Draws:
 *  1. Large white 3D Mouse Aim Aiming Circle + 4 cardinal ticks + center dot at the 3D aim point
 *  2. Crisp Aircraft Nose / Boresight '+' Crosshair at the aircraft's forward convergence point
 *  3. Off-screen directional indicator chevron when aim point is outside viewport (e.g. Free Look)
 *  4. Subtle status toast (MOUSE AIM ON/OFF, FREE LOOK, INSTRUCTOR)
 */
public class WTHud {
    private static final int CIRCLE_SEGS = 32;
    // LINE_LOOP / LINE_STRIP vertex buffers (3 floats per vertex: x, y, z)
    private final float[] circleXYZ = new float[(CIRCLE_SEGS + 1) * 3];
    private final float[] segXYZ = new float[2 * 3];
    private final float[] triXYZ = new float[4 * 3];

    private final Point3d aimWorld = new Point3d();
    private final Point3d aimScr = new Point3d();
    private final Point3d noseWorld = new Point3d();
    private final Point3d noseScr = new Point3d();
    private final Point3d renderPos = new Point3d();
    private final Orient renderOr = new Orient();
    private final Vector3d c0 = new Vector3d();
    private final Vector3d c1 = new Vector3d();
    private final Vector3d c2 = new Vector3d();
    private final Vector3d fwd = new Vector3d();

    private TTFont font = null;
    public boolean lastAimVisible = true;

    // Color constants (IL-2 Render.drawLines uses 0xAABBGGRR or 0xAARRGGBB; pure white/gray is identical in both!)
    private static final int COL_WHITE      = 0xE6FFFFFF;
    private static final int COL_WHITE_SOFT = 0xB8E8E8E8;
    private static final int COL_NOSE       = 0xF0FFFFFF;
    private static final int COL_SHADOW     = 0x80000000;
    private static final int COL_WARN       = 0xE633CCFF; // warm amber/cyan readable in both formats

    public void render(
            Main3D main3d,
            FlightModel fm,
            Vector3d aimDir,
            WTConfig cfg,
            boolean enabled,
            boolean freeLook,
            boolean stallLimiting,
            String statusToast,
            float toastAlpha) {
        if (main3d == null || main3d.renderHUD == null) return;

        int vw = main3d.renderHUD.getViewPortWidth();
        int vh = main3d.renderHUD.getViewPortHeight();
        if (vw <= 0 || vh <= 0) return;

        int matFlags = Mat.MODULATE | Mat.NOTEXTURE | Mat.BLEND;

        if (enabled && fm != null && fm.Loc != null && fm.Or != null) {
            // 1. Project 3D Aim Direction from the rendered camera position at far distance (5000m)
            //    This eliminates 30Hz physics fm.Loc vs 60-144Hz render-camera jitter completely!
            Point3d camPt = (main3d.camera3D != null && main3d.camera3D.pos != null)
                ? main3d.camera3D.pos.getAbsPoint()
                : fm.Loc;
            double farDist = 5000.0;
            aimWorld.set(
                camPt.x + aimDir.x * farDist,
                camPt.y + aimDir.y * farDist,
                camPt.z + aimDir.z * farDist
            );
            boolean aimVis = main3d.project2d(aimWorld, aimScr)
                && aimScr.z > 0.0 && aimScr.z < 1.0
                && aimScr.x >= 4.0 && aimScr.x <= (double) (vw - 4)
                && aimScr.y >= 4.0 && aimScr.y <= (double) (vh - 4);
            lastAimVisible = aimVis;

            // 2. Project Aircraft Nose / Boresight '+' using full-FPS interpolated render pose!
            double conv = (double) cfg.convergenceDist;
            c0.set(1.0, 0.0, 0.0);
            c1.set(0.0, 1.0, 0.0);
            c2.set(0.0, 0.0, 1.0);
            Aircraft player = World.getPlayerAircraft();
            if (player != null && player.pos != null) {
                player.pos.getRender(renderPos, renderOr);
                renderOr.transformInv(c0);
                renderOr.transformInv(c1);
                renderOr.transformInv(c2);
                fwd.set(c0.x, c1.x, c2.x);
                noseWorld.set(
                    renderPos.x + fwd.x * conv,
                    renderPos.y + fwd.y * conv,
                    renderPos.z + fwd.z * conv
                );
            } else {
                fm.Or.transformInv(c0);
                fm.Or.transformInv(c1);
                fm.Or.transformInv(c2);
                fwd.set(c0.x, c1.x, c2.x);
                noseWorld.set(
                    fm.Loc.x + fwd.x * conv,
                    fm.Loc.y + fwd.y * conv,
                    fm.Loc.z + fwd.z * conv
                );
            }
            boolean noseVis = main3d.project2d(noseWorld, noseScr)
                && noseScr.z > 0.0 && noseScr.z < 1.0
                && noseScr.x >= 4.0 && noseScr.x <= (double) (vw - 4)
                && noseScr.y >= 4.0 && noseScr.y <= (double) (vh - 4);

            Render.drawBeginLines(-1);

            // Draw Nose Boresight '+' Crosshair in external view only (F1 cockpit has its own gunsight)
            if (noseVis && main3d.isViewOutside()) {
                float nx = (float) noseScr.x;
                float ny = (float) noseScr.y;
                float sz = cfg.hudReticleSize;
                float gap = 3.0f;
                drawCrosshair(nx, ny, sz, gap, 3.0f, COL_SHADOW, matFlags);
                drawCrosshair(nx, ny, sz, gap, 1.5f, COL_NOSE, matFlags);
            }

            // Draw simple crisp 3D Mouse Aim aiming circle (subtle dark backing + white ring)
            if (aimVis) {
                float ax = (float) aimScr.x;
                float ay = (float) aimScr.y;
                float r = cfg.hudCircleRadius;

                drawCircle(ax, ay, r, 2.8f, COL_SHADOW, matFlags);
                drawCircle(ax, ay, r, 1.5f, COL_WHITE, matFlags);
            } else {
                // Off-screen edge arrow pointing back toward the aim circle
                float cx = vw * 0.5f;
                float cy = vh * 0.5f;
                float dx = (float) aimScr.x - cx;
                float dy = (float) aimScr.y - cy;
                if (aimScr.z >= 1.0 || aimScr.z <= 0.0) {
                    dx = -dx;
                    dy = -dy;
                }
                float len = (float) Math.sqrt(dx * dx + dy * dy);
                if (len > 1.0f) {
                    dx /= len;
                    dy /= len;
                    float margin = 42.0f;
                    float ex = cx + dx * (Math.min(cx, cy) - margin);
                    float ey = cy + dy * (Math.min(cx, cy) - margin);
                    float px = -dy;
                    float py = dx;
                    triXYZ[0] = ex + dx * 10.0f; triXYZ[1] = ey + dy * 10.0f; triXYZ[2] = 0.0f;
                    triXYZ[3] = ex - dx * 6.0f + px * 7.0f; triXYZ[4] = ey - dy * 6.0f + py * 7.0f; triXYZ[5] = 0.0f;
                    triXYZ[6] = ex - dx * 6.0f - px * 7.0f; triXYZ[7] = ey - dy * 6.0f - py * 7.0f; triXYZ[8] = 0.0f;
                    triXYZ[9] = triXYZ[0]; triXYZ[10] = triXYZ[1]; triXYZ[11] = 0.0f;
                    Render.drawLines(triXYZ, 4, 2.0f, COL_WHITE, matFlags, 3);
                }
            }

            Render.drawEnd();
        }

        // 3. Status text / toast (if enabled)
        if (cfg.showHudStatus) {
            ensureFont();
            if (font != null) {
                if (toastAlpha > 0.02f && statusToast != null) {
                    int a = (int) (toastAlpha * 230.0f);
                    if (a > 255) a = 255;
                    int col = (a << 24) | 0x00FFFFFF;
                    float tw = font.width(statusToast);
                    font.output(col, (vw - tw) * 0.5f, vh * 0.16f, 0.0f, statusToast);
                }
                if (enabled && freeLook) {
                    String s = "FREE LOOK";
                    float tw = font.width(s);
                    font.output(COL_WHITE_SOFT, (vw - tw) * 0.5f, vh * 0.11f, 0.0f, s);
                }
                if (enabled && stallLimiting) {
                    String s = "INSTRUCTOR";
                    float tw = font.width(s);
                    font.output(COL_WARN, (vw - tw) * 0.5f, vh * 0.08f, 0.0f, s);
                }
            }
        }
    }

    private void drawCircle(float cx, float cy, float r, float width, int color, int matFlags) {
        for (int i = 0; i <= CIRCLE_SEGS; i++) {
            double ang = (2.0 * Math.PI * (double) i) / (double) CIRCLE_SEGS;
            int idx = i * 3;
            circleXYZ[idx]     = cx + (float) (Math.cos(ang) * (double) r);
            circleXYZ[idx + 1] = cy + (float) (Math.sin(ang) * (double) r);
            circleXYZ[idx + 2] = 0.0f;
        }
        // mode 3 = GL_LINE_STRIP (closed because vertex[CIRCLE_SEGS] == vertex[0])
        Render.drawLines(circleXYZ, CIRCLE_SEGS + 1, width, color, matFlags, 3);
    }

    private void drawCrosshair(float cx, float cy, float sz, float gap, float width, int color, int matFlags) {
        drawSegment(cx - sz, cy, cx - gap, cy, width, color, matFlags);
        drawSegment(cx + gap, cy, cx + sz, cy, width, color, matFlags);
        drawSegment(cx, cy - sz, cx, cy - gap, width, color, matFlags);
        drawSegment(cx, cy + gap, cx, cy + sz, width, color, matFlags);
    }

    private void drawSegment(float x0, float y0, float x1, float y1, float width, int color, int matFlags) {
        segXYZ[0] = x0; segXYZ[1] = y0; segXYZ[2] = 0.0f;
        segXYZ[3] = x1; segXYZ[4] = y1; segXYZ[5] = 0.0f;
        Render.drawLines(segXYZ, 2, width, color, matFlags, 3);
    }

    private void ensureFont() {
        if (font == null) {
            try {
                font = TTFont.get("arialSmallZ");
                if (font == null) font = TTFont.get("arial");
            } catch (Throwable ignore) {
            }
        }
    }
}
