package com.maddox.il2.fm;
public class Controls {
    public float ElevatorControl;
    public float AileronControl;
    public float RudderControl;
    public float PowerControl;
    public boolean[] WeaponControl;
    public boolean bHasElevatorControl;
    public boolean bHasAileronControl;
    public boolean bHasRudderControl;
    public float getRudder() { return RudderControl; }
    public float getElevator() { return ElevatorControl; }
    public float getAileron() { return AileronControl; }
    public float getTrimRudderControl() { return 0.0f; }
}
