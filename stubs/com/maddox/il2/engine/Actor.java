package com.maddox.il2.engine;
import com.maddox.JGP.Point3d;

public class Actor {
    public ActorPos pos;
    public boolean isAlive() { return true; }
    public static boolean isValid(Actor a) { return a != null; }
}
