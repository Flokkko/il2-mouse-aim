package wt;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.PrintWriter;

/**
 * Configuration loader/writer for MouseAim.ini (Java 1.3.1 compatible).
 */
public class WTConfig {
    public boolean enabledByDefault = true;
    public float mouseSensX = 0.14f;
    public float mouseSensY = 0.14f;
    public float f1FreeLookSens = 0.35f;
    public boolean invertMouseY = false;
    public float zoomSensScale = 0.45f;

    public float cameraDistance = 17.5f;
    public float cameraHeight = 3.8f;
    public float cameraSmoothness = 14.0f;
    public float normalFOV = 85.0f;
    public float cockpitFOV = 120.0f;
    public float gunnerFOV = 100.0f;
    public float zoomFOV = 35.0f;
    public float zoomSpeed = 12.0f;
    public boolean zoomToggle = false;
    public boolean dynamicF2FOV = true;
    public float speedFOVMax = 8.0f;
    public float gForceFOVMax = 2.5f;
    public float accelFOVMax = 1.5f;
    public float gunFOVPunch = 0.0f;

    public float convergenceDist = 350.0f;
    public float instructorStrength = 1.0f;
    public float autoLevelStrength = 1.0f;
    public boolean stallProtection = false;
    public float aoaMarginDeg = 2.5f;

    public boolean autoFireOnLMB = true;
    public boolean scrollThrottle = true;
    public float scrollThrottleStep = 0.05f;

    // Virtual key codes (matching IL-2 VK / ASCII uppercase)
    public int toggleKey = 77;     // M
    public int freeLookKey = 67;   // C
    public int zoomKey = 90;       // Z
    public int pitchDownKey = 87;  // W
    public int pitchUpKey = 83;    // S
    public int rollLeftKey = 81;   // Q
    public int rollRightKey = 69;  // E
    public int yawLeftKey = 65;    // A
    public int yawRightKey = 68;   // D

    public float hudCircleRadius = 24.0f;
    public float hudReticleSize = 10.0f;
    public boolean showHudStatus = true;

    public boolean invertElevator = false;
    public boolean invertAileron = false;
    public boolean invertRudder = false;

    public void loadOrCreate(String path) {
        File f = new File(path);
        if (!f.exists()) {
            writeDefault(f);
            return;
        }
        BufferedReader br = null;
        try {
            br = new BufferedReader(new FileReader(f));
            String line;
            while ((line = br.readLine()) != null) {
                line = line.trim();
                if (line.length() == 0 || line.charAt(0) == ';' || line.charAt(0) == '#' || line.charAt(0) == '[') {
                    continue;
                }
                int eq = line.indexOf('=');
                if (eq <= 0) continue;
                String k = line.substring(0, eq).trim();
                String v = line.substring(eq + 1).trim();
                int semi = v.indexOf(';');
                if (semi >= 0) v = v.substring(0, semi).trim();
                applyPair(k, v);
            }
        } catch (Throwable t) {
            // Keep defaults on error
        } finally {
            if (br != null) {
                try { br.close(); } catch (Throwable ignore) {}
            }
        }
    }

    private void applyPair(String k, String v) {
        try {
            if ("EnabledByDefault".equalsIgnoreCase(k)) enabledByDefault = parseBool(v);
            else if ("MouseSensitivityX".equalsIgnoreCase(k)) mouseSensX = Float.parseFloat(v);
            else if ("MouseSensitivityY".equalsIgnoreCase(k)) mouseSensY = Float.parseFloat(v);
            else if ("F1FreeLookSensitivity".equalsIgnoreCase(k)) f1FreeLookSens = Float.parseFloat(v);
            else if ("InvertMouseY".equalsIgnoreCase(k)) invertMouseY = parseBool(v);
            else if ("ZoomSensitivityScale".equalsIgnoreCase(k)) zoomSensScale = Float.parseFloat(v);
            else if ("CameraDistance".equalsIgnoreCase(k)) cameraDistance = Float.parseFloat(v);
            else if ("CameraHeight".equalsIgnoreCase(k)) cameraHeight = Float.parseFloat(v);
            else if ("CameraSmoothness".equalsIgnoreCase(k)) cameraSmoothness = Float.parseFloat(v);
            else if ("NormalFOV".equalsIgnoreCase(k)) normalFOV = Float.parseFloat(v);
            else if ("CockpitFOV".equalsIgnoreCase(k)) cockpitFOV = Float.parseFloat(v);
            else if ("GunnerFOV".equalsIgnoreCase(k)) gunnerFOV = Float.parseFloat(v);
            else if ("ZoomFOV".equalsIgnoreCase(k)) zoomFOV = Float.parseFloat(v);
            else if ("ZoomSpeed".equalsIgnoreCase(k)) zoomSpeed = Float.parseFloat(v);
            else if ("ZoomToggle".equalsIgnoreCase(k)) zoomToggle = parseBool(v);
            else if ("DynamicF2FOV".equalsIgnoreCase(k)) dynamicF2FOV = parseBool(v);
            else if ("SpeedFOVMax".equalsIgnoreCase(k)) speedFOVMax = Float.parseFloat(v);
            else if ("GForceFOVMax".equalsIgnoreCase(k)) gForceFOVMax = Float.parseFloat(v);
            else if ("AccelFOVMax".equalsIgnoreCase(k)) accelFOVMax = Float.parseFloat(v);
            else if ("GunFOVPunch".equalsIgnoreCase(k)) gunFOVPunch = Float.parseFloat(v);
            else if ("ConvergenceDistance".equalsIgnoreCase(k)) convergenceDist = Float.parseFloat(v);
            else if ("InstructorStrength".equalsIgnoreCase(k)) instructorStrength = Float.parseFloat(v);
            else if ("AutoLevelStrength".equalsIgnoreCase(k)) autoLevelStrength = Float.parseFloat(v);
            else if ("StallProtection".equalsIgnoreCase(k)) stallProtection = parseBool(v);
            else if ("AoAMarginDeg".equalsIgnoreCase(k)) aoaMarginDeg = Float.parseFloat(v);
            else if ("AutoFireOnLMB".equalsIgnoreCase(k)) autoFireOnLMB = parseBool(v);
            else if ("ScrollThrottle".equalsIgnoreCase(k)) scrollThrottle = parseBool(v);
            else if ("ScrollThrottleStep".equalsIgnoreCase(k)) scrollThrottleStep = Float.parseFloat(v);
            else if ("ToggleKey".equalsIgnoreCase(k)) toggleKey = parseKey(v, toggleKey);
            else if ("FreeLookKey".equalsIgnoreCase(k)) freeLookKey = parseKey(v, freeLookKey);
            else if ("ZoomKey".equalsIgnoreCase(k)) zoomKey = parseKey(v, zoomKey);
            else if ("PitchDownKey".equalsIgnoreCase(k)) pitchDownKey = parseKey(v, pitchDownKey);
            else if ("PitchUpKey".equalsIgnoreCase(k)) pitchUpKey = parseKey(v, pitchUpKey);
            else if ("RollLeftKey".equalsIgnoreCase(k)) rollLeftKey = parseKey(v, rollLeftKey);
            else if ("RollRightKey".equalsIgnoreCase(k)) rollRightKey = parseKey(v, rollRightKey);
            else if ("YawLeftKey".equalsIgnoreCase(k)) yawLeftKey = parseKey(v, yawLeftKey);
            else if ("YawRightKey".equalsIgnoreCase(k)) yawRightKey = parseKey(v, yawRightKey);
            else if ("HudCircleRadius".equalsIgnoreCase(k)) hudCircleRadius = Float.parseFloat(v);
            else if ("HudReticleSize".equalsIgnoreCase(k)) hudReticleSize = Float.parseFloat(v);
            else if ("ShowHudStatus".equalsIgnoreCase(k)) showHudStatus = parseBool(v);
            else if ("InvertElevator".equalsIgnoreCase(k)) invertElevator = parseBool(v);
            else if ("InvertAileron".equalsIgnoreCase(k)) invertAileron = parseBool(v);
            else if ("InvertRudder".equalsIgnoreCase(k)) invertRudder = parseBool(v);
        } catch (Throwable ignore) {
        }
    }

    private static boolean parseBool(String v) {
        return "1".equals(v) || "true".equalsIgnoreCase(v) || "yes".equalsIgnoreCase(v);
    }

    private static int parseKey(String v, int def) {
        if (v == null || v.length() == 0) return def;
        if (v.length() == 1) {
            char c = Character.toUpperCase(v.charAt(0));
            if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) {
                return (int) c;
            }
        }
        try {
            return Integer.parseInt(v);
        } catch (Throwable t) {
            return def;
        }
    }

    private void writeDefault(File f) {
        PrintWriter pw = null;
        try {
            pw = new PrintWriter(new FileWriter(f));
            pw.println("; 3D Mouse Aim Mod Configuration for IL-2 Sturmovik 1946");
            pw.println("[MouseAim]");
            pw.println("EnabledByDefault=1");
            pw.println("MouseSensitivityX=0.14");
            pw.println("MouseSensitivityY=0.14");
            pw.println("F1FreeLookSensitivity=0.35");
            pw.println("InvertMouseY=0");
            pw.println("ZoomSensitivityScale=0.45");
            pw.println("");
            pw.println("[Camera]");
            pw.println("CameraDistance=17.5");
            pw.println("CameraHeight=3.8");
            pw.println("CameraSmoothness=14.0");
            pw.println("NormalFOV=85.0");
            pw.println("CockpitFOV=120.0");
            pw.println("GunnerFOV=100.0");
            pw.println("ZoomFOV=35.0");
            pw.println("ZoomSpeed=12.0");
            pw.println("ZoomToggle=0");
            pw.println("DynamicF2FOV=1");
            pw.println("SpeedFOVMax=8.0");
            pw.println("GForceFOVMax=2.5");
            pw.println("AccelFOVMax=1.5");
            pw.println("GunFOVPunch=0.0");
            pw.println("");
            pw.println("[Instructor]");
            pw.println("ConvergenceDistance=350.0");
            pw.println("InstructorStrength=1.0");
            pw.println("AutoLevelStrength=1.0");
            pw.println("StallProtection=1");
            pw.println("AoAMarginDeg=2.5");
            pw.println("InvertElevator=0");
            pw.println("InvertAileron=0");
            pw.println("InvertRudder=0");
            pw.println("");
            pw.println("[Controls]");
            pw.println("AutoFireOnLMB=1");
            pw.println("ScrollThrottle=1");
            pw.println("ScrollThrottleStep=0.05");
            pw.println("ToggleKey=M");
            pw.println("FreeLookKey=C");
            pw.println("ZoomKey=Z");
            pw.println("PitchDownKey=W");
            pw.println("PitchUpKey=S");
            pw.println("RollLeftKey=Q");
            pw.println("RollRightKey=E");
            pw.println("YawLeftKey=A");
            pw.println("YawRightKey=D");
            pw.println("");
            pw.println("[HUD]");
            pw.println("HudCircleRadius=24.0");
            pw.println("HudReticleSize=10.0");
            pw.println("ShowHudStatus=1");
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) {
                try { pw.close(); } catch (Throwable ignore) {}
            }
        }
    }
}
