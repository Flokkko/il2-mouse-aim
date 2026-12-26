package com.maddox.il2.game;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.lang.reflect.Method;
import java.net.URL;
import java.net.URLClassLoader;

/**
 * Hot-reloadable bridge transplanted into Main3D.class (Java 1.3.1 compatible).
 *
 * Copies WTMouseAim/wtmouseaim.jar to a timestamped temp jar before loading so Windows
 * never locks WTMouseAim/wtmouseaim.jar. Polls lastModified() ~once per second and
 * seamlessly hot-reloads the mod mid-flight without restarting IL-2 1946!
 */
public class Main3DBridge {
    private static boolean _wtInitDone;
    private static long _wtLastJarMod;
    private static long _wtLastCheckMs;
    private static Method _wtPreRender;
    private static Method _wtRender;
    private static Method _wtFlightTick;
    private static Method _wtShutdown;

    private static void _wtCleanupOldTempJars(File dir) {
        try {
            File[] files = dir.listFiles();
            if (files == null) return;
            for (int i = 0; i < files.length; i++) {
                String n = files[i].getName();
                if (n.startsWith("_active_") && n.endsWith(".jar")) {
                    files[i].delete();
                }
            }
        } catch (Throwable ignore) {}
    }

    private static File _wtCopyToTemp(File src) throws Exception {
        File dir = src.getParentFile();
        if (dir == null) dir = new File(".");
        StringBuffer sb = new StringBuffer("_active_");
        sb.append(System.currentTimeMillis());
        sb.append(".jar");
        File dst = new File(dir, sb.toString());
        FileInputStream fis = null;
        FileOutputStream fos = null;
        try {
            fis = new FileInputStream(src);
            fos = new FileOutputStream(dst);
            byte[] buf = new byte[8192];
            int n;
            while ((n = fis.read(buf)) > 0) {
                fos.write(buf, 0, n);
            }
            fos.flush();
        } finally {
            if (fis != null) { try { fis.close(); } catch (Throwable ignore) {} }
            if (fos != null) { try { fos.close(); } catch (Throwable ignore) {} }
        }
        return dst;
    }

    private static void _wtLoadJar(File jar) {
        try {
            if (_wtShutdown != null) {
                try { _wtShutdown.invoke(null, new Object[0]); } catch (Throwable ignore) {}
            }
            File copy = _wtCopyToTemp(jar);
            Class m3dCls = Class.forName("com.maddox.il2.game.Main3D");
            URL[] urls = new URL[] { copy.getCanonicalFile().toURL() };
            URLClassLoader ucl = new URLClassLoader(urls, m3dCls.getClassLoader());
            Class wtCls = ucl.loadClass("wt.WTMouseAim");
            Class objCls = Class.forName("java.lang.Object");
            _wtPreRender = wtCls.getMethod("preRenderHUD", new Class[] { objCls });
            _wtRender = wtCls.getMethod("renderHUD", new Class[] { objCls });
            _wtFlightTick = wtCls.getMethod("flightTick", new Class[] { objCls, Float.TYPE });
            _wtShutdown = wtCls.getMethod("shutdown", new Class[0]);
            _wtLastJarMod = jar.lastModified();
            System.out.println("[WTMouseAim] Loaded/Hot-reloaded wtmouseaim.jar successfully.");
        } catch (Throwable t) {
            t.printStackTrace();
        }
    }

    private static void _wtEnsureInit() {
        long now = System.currentTimeMillis();
        if (_wtInitDone) {
            // Poll once per second for hot-reload
            if ((now - _wtLastCheckMs) < 1000L) return;
            _wtLastCheckMs = now;
            File jar = new File("WTMouseAim/wtmouseaim.jar");
            if (jar.exists()) {
                long mod = jar.lastModified();
                if (mod != _wtLastJarMod && jar.length() > 1000L) {
                    _wtLoadJar(jar);
                }
            }
            return;
        }
        _wtInitDone = true;
        _wtLastCheckMs = now;
        File jar = new File("WTMouseAim/wtmouseaim.jar");
        if (!jar.exists()) {
            jar = new File("wtmouseaim.jar");
        }
        if (!jar.exists()) {
            System.out.println("[WTMouseAim] ERROR: WTMouseAim/wtmouseaim.jar not found!");
            return;
        }
        File dir = jar.getParentFile();
        if (dir != null) _wtCleanupOldTempJars(dir);
        _wtLoadJar(jar);
    }

    public static void _wtOnPreRender(Object m3d) {
        _wtEnsureInit();
        if (_wtPreRender != null) {
            try {
                _wtPreRender.invoke(null, new Object[] { m3d });
            } catch (Throwable ignore) {}
        }
    }

    public static void _wtOnRender(Object m3d) {
        if (!_wtInitDone) _wtEnsureInit();
        if (_wtRender != null) {
            try {
                _wtRender.invoke(null, new Object[] { m3d });
            } catch (Throwable ignore) {}
        }
    }

    public static void _wtOnFlightTick(Object fm, float dt) {
        if (!_wtInitDone) _wtEnsureInit();
        if (_wtFlightTick != null) {
            try {
                _wtFlightTick.invoke(null, new Object[] { fm, new Float(dt) });
            } catch (Throwable ignore) {}
        }
    }
}
