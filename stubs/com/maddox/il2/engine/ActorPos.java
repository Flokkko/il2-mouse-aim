package com.maddox.il2.engine;
import com.maddox.JGP.Point3d;

public class ActorPos {
    public void getAbs(Point3d p, Orient o) {}
    public void getRender(Point3d p) {}
    public void getRender(Point3d p, Orient o) {}
    public void setRel(Point3d p, Orient o) {}
    public void changeBase(Actor base, Hook hook, boolean b) {}
    public void resetAsBase() {}
    public Actor base() { return null; }
    public Hook baseHook() { return null; }
    public Point3d getAbsPoint() { return null; }
}
