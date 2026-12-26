package wt;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.lang.reflect.Method;
import java.net.URL;
import java.net.URLClassLoader;

/**
 * Independent lock-free hot-reloading bridge for the separate WTLabels mod
 * ("WTLabels/wtlabels.jar"). Polls lastModified() every ~1s, copies to
 * "WTLabels/_active_<ts>.jar" so wtlabels.jar is always writable live on Windows.
 */
public class WTLabelsBridge {
    private static URLClassLoader loader = null;
    private static Method renderHudM = null;
    private static Method shutdownM = null;
    private static long lastJarMod = -1L;
    private static long lastPollMs = 0L;

    public static void onRenderHUD(Object main3d) {
        long now = System.currentTimeMillis();
        if (now - lastPollMs >= 1000L) {
            lastPollMs = now;
            checkReload();
        }
        if (renderHudM != null) {
            try {
                renderHudM.invoke(null, new Object[] { main3d });
            } catch (Throwable ignore) {}
        }
    }

    public static void shutdown() {
        if (shutdownM != null) {
            try { shutdownM.invoke(null, new Object[0]); } catch (Throwable ignore) {}
        }
        renderHudM = null;
        shutdownM = null;
        loader = null;
        lastJarMod = -1L;
    }

    private static void checkReload() {
        try {
            File jar = new File("WTLabels/wtlabels.jar");
            if (!jar.exists()) return;
            long mod = jar.lastModified();
            if (mod == lastJarMod && renderHudM != null) return;

            if (shutdownM != null) {
                try { shutdownM.invoke(null, new Object[0]); } catch (Throwable ignore) {}
            }

            File dir = jar.getParentFile();
            StringBuffer nameBuf = new StringBuffer("_active_");
            nameBuf.append(System.currentTimeMillis());
            nameBuf.append(".jar");
            File active = new File(dir, nameBuf.toString());
            copyFile(jar, active);

            // Clean up older _active_*.jar files that Windows lets us delete
            File[] list = dir.listFiles();
            if (list != null) {
                for (int i = 0; i < list.length; i++) {
                    String fn = list[i].getName();
                    if (fn.startsWith("_active_") && fn.endsWith(".jar") && !fn.equals(active.getName())) {
                        try { list[i].delete(); } catch (Throwable ignore) {}
                    }
                }
            }

            URL url = active.toURL();
            ClassLoader parent = Class.forName("com.maddox.il2.game.Main3D").getClassLoader();
            URLClassLoader cl = new URLClassLoader(new URL[] { url }, parent);
            Class cls = cl.loadClass("wtlabels.WTLabels");
            Class objCls = Class.forName("java.lang.Object");
            Method rM = cls.getMethod("renderHUD", new Class[] { objCls });
            Method sM = cls.getMethod("shutdown", new Class[0]);

            loader = cl;
            renderHudM = rM;
            shutdownM = sM;
            lastJarMod = mod;
            System.out.println("[WTLabelsBridge] Hot-loaded WTLabels/wtlabels.jar");
        } catch (Throwable t) {
            StringBuffer eb = new StringBuffer("[WTLabelsBridge] Load error: ");
            eb.append(t.toString());
            System.out.println(eb.toString());
        }
    }

    private static void copyFile(File src, File dst) throws Exception {
        FileInputStream fis = null;
        FileOutputStream fos = null;
        try {
            fis = new FileInputStream(src);
            fos = new FileOutputStream(dst);
            byte[] buf = new byte[8192];
            int r;
            while ((r = fis.read(buf)) > 0) {
                fos.write(buf, 0, r);
            }
            fos.flush();
        } finally {
            if (fis != null) { try { fis.close(); } catch (Throwable ignore) {} }
            if (fos != null) { try { fos.close(); } catch (Throwable ignore) {} }
        }
    }
}
