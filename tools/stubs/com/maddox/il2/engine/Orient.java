package com.maddox.il2.engine;
import com.maddox.JGP.Tuple3d;
import com.maddox.JGP.Vector3d;

public class Orient {
    public Orient() {}
    public Orient(float az, float tan, float kr) {}
    public float getAzimut() { return 0f; }
    public float getTangage() { return 0f; }
    public float getKren() { return 0f; }
    public void set(float az, float tan, float kr) {}
    public void setAT0(Vector3d v) {}
    public void transform(Tuple3d t) {}
    public void transformInv(Tuple3d t) {}
}
