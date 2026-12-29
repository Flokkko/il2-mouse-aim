package com.maddox.il2.game;
import com.maddox.JGP.Point3d;
import com.maddox.il2.engine.Actor;
import com.maddox.il2.engine.Camera3D;
import com.maddox.il2.engine.Render;
import com.maddox.il2.engine.hotkey.HookView;

public class Main3D {
    public static class RenderHUD extends Render {}
    public HookView hookView;
    public Camera3D camera3D;
    public Camera3D cameraCockpit;
    public RenderHUD renderHUD;
    public static Main3D cur3D() { return null; }
    public boolean isViewOutside() { return false; }
    public boolean isViewPadlock() { return false; }
    public Actor viewActor() { return null; }
    public boolean project2d(double x, double y, double z, Point3d out) { return false; }
    public boolean project2d(Point3d in, Point3d out) { return false; }
}
