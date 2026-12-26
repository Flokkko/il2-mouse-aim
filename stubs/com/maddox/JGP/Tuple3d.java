package com.maddox.JGP;

public class Tuple3d {
    public double x, y, z;
    public void set(double x, double y, double z) { this.x = x; this.y = y; this.z = z; }
    public void set(Tuple3d t) { this.x = t.x; this.y = t.y; this.z = t.z; }
}
