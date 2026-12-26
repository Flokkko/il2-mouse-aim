package wtlabels;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.io.PrintWriter;

/**
 * Configuration for WTLabels (3D aircraft labels mod).
 * Stored in "WTLabels.ini" in the IL-2 1946 root directory.
 */
public class WTLabelsConfig {
    public boolean enabled = true;
    public float maxEnemyRangeKm = 10.0f;
    public float maxFriendlyRangeKm = 12.0f;
    public float nearFadeStartKm = 2.0f;
    public float nearFadeEndKm = 0.35f;
    public boolean showEnemy = true;
    public boolean showFriendly = true;
    public boolean showWingmanGreen = true;
    public boolean showPlaneType = true;
    public boolean showRangeKm = true;
    public boolean showDot = true;
    public boolean showShadow = true;
    public float labelOffsetUp = 8.0f;
    public float labelOffsetDown = 12.0f;
    public String fontName = "arialSmall";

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
                apply(k, v);
            }
        } catch (Throwable ignore) {
        } finally {
            if (br != null) { try { br.close(); } catch (Throwable ignore) {} }
        }
    }

    private void apply(String k, String v) {
        try {
            if ("Enabled".equalsIgnoreCase(k)) enabled = parseBool(v);
            else if ("MaxEnemyRangeKm".equalsIgnoreCase(k)) maxEnemyRangeKm = Float.parseFloat(v);
            else if ("MaxFriendlyRangeKm".equalsIgnoreCase(k)) maxFriendlyRangeKm = Float.parseFloat(v);
            else if ("NearFadeStartKm".equalsIgnoreCase(k)) nearFadeStartKm = Float.parseFloat(v);
            else if ("NearFadeEndKm".equalsIgnoreCase(k)) nearFadeEndKm = Float.parseFloat(v);
            else if ("ShowEnemy".equalsIgnoreCase(k)) showEnemy = parseBool(v);
            else if ("ShowFriendly".equalsIgnoreCase(k)) showFriendly = parseBool(v);
            else if ("ShowWingmanGreen".equalsIgnoreCase(k)) showWingmanGreen = parseBool(v);
            else if ("ShowPlaneType".equalsIgnoreCase(k)) showPlaneType = parseBool(v);
            else if ("ShowRangeKm".equalsIgnoreCase(k)) showRangeKm = parseBool(v);
            else if ("ShowDot".equalsIgnoreCase(k)) showDot = parseBool(v);
            else if ("ShowShadow".equalsIgnoreCase(k)) showShadow = parseBool(v);
            else if ("LabelOffsetUp".equalsIgnoreCase(k)) labelOffsetUp = Float.parseFloat(v);
            else if ("LabelOffsetDown".equalsIgnoreCase(k)) labelOffsetDown = Float.parseFloat(v);
            else if ("FontName".equalsIgnoreCase(k) && v.length() > 0) fontName = v;
        } catch (Throwable ignore) {
        }
    }

    private static boolean parseBool(String v) {
        return "1".equals(v) || "true".equalsIgnoreCase(v) || "yes".equalsIgnoreCase(v);
    }

    private void writeDefault(File f) {
        PrintWriter pw = null;
        try {
            pw = new PrintWriter(new FileWriter(f));
            pw.println("; Aircraft Labels Mod (WTLabels) for IL-2 Sturmovik 1946");
            pw.println("[WTLabels]");
            pw.println("Enabled=1");
            pw.println("MaxEnemyRangeKm=10.0");
            pw.println("MaxFriendlyRangeKm=12.0");
            pw.println("NearFadeStartKm=2.0");
            pw.println("NearFadeEndKm=0.35");
            pw.println("ShowEnemy=1");
            pw.println("ShowFriendly=1");
            pw.println("ShowWingmanGreen=1");
            pw.println("ShowPlaneType=1");
            pw.println("ShowRangeKm=1");
            pw.println("ShowDot=1");
            pw.println("ShowShadow=1");
            pw.println("LabelOffsetUp=8.0");
            pw.println("LabelOffsetDown=12.0");
            pw.println("FontName=arialSmall");
            pw.flush();
        } catch (Throwable ignore) {
        } finally {
            if (pw != null) { try { pw.close(); } catch (Throwable ignore) {} }
        }
    }
}
