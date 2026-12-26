package com.maddox.il2.fm;
import com.maddox.JGP.Point3d;
import com.maddox.JGP.Vector3d;
import com.maddox.il2.engine.Orientation;

public class FlightModelMain {
    public Controls CT;
    public Gear Gears;
    public Point3d Loc;
    public Orientation Or;
    public Vector3d Vwld;
    public Vector3d W;
    public float SensYaw;
    public float SensPitch;
    public float SensRoll;
    public float AOA_Crit;
    public float Wingspan;
    public float Length;
    public float q_;
    public float getSpeed() { return 0f; }
    public float getSpeedKMH() { return 0f; }
    public float getAOA() { return 0f; }
    public float getAOS() { return 0f; }
    public float getAltitude() { return 0f; }
    public float getOverload() { return 1f; }
    public boolean isReadyToDie() { return false; }
    public Vector3d getW() { return W; }
}
