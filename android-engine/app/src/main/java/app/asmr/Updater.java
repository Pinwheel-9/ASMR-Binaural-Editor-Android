package app.asmr;
import android.app.*;
import android.content.*;
import android.content.pm.PackageInstaller;
import org.json.*;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;

class Updater {          // GitHub 릴리스의 APK 로 앱을 업데이트. 설치는 안드로이드가 한 번 확인받음
    static final String LATEST = "https://api.github.com/repos/Pinwheel-9/ASMR-Binaural-Editor-Android/releases/latest";
    static boolean checked, working;
    static Intent pending;          // 앱이 뒤에 있을 때 받은 설치 확인 창
    static volatile boolean stop;

    static long number(String v) {          // v1.2.3 → 10203 (workflow 의 versionCode 와 같은 식)
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("v?(\\d+)\\.(\\d+)(?:\\.(\\d+))?").matcher(v.trim());
        if (!m.matches()) return -1;
        return Long.parseLong(m.group(1)) * 10000 + Long.parseLong(m.group(2)) * 100 + (m.group(3) == null ? 0 : Long.parseLong(m.group(3)));
    }
    static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000); c.setReadTimeout(30000); c.setRequestProperty("User-Agent", "ASMR-Binaural-Editor");
        return c;
    }
    static void say(Main a, boolean show, String s) { if (show) a.runOnUiThread(() -> a.toast(s)); }

    static void check(Main a, boolean manual) {
        new Thread(() -> {
            try {
                String mine = a.getPackageManager().getPackageInfo(a.getPackageName(), 0).versionName;
                HttpURLConnection c = open(LATEST);
                if (c.getResponseCode() == 404) { say(a, manual, "아직 릴리스가 없습니다."); return; }
                ByteArrayOutputStream b = new ByteArrayOutputStream(); Main.copy(c.getInputStream(), b);
                JSONObject r = new JSONObject(b.toString("UTF-8"));
                String tag = r.getString("tag_name");
                if (number(tag) <= number(mine)) { say(a, manual, "최신 버전입니다."); return; }
                JSONArray files = r.getJSONArray("assets");
                for (int i = 0; i < files.length(); i++) {
                    JSONObject f = files.getJSONObject(i);
                    if (!f.getString("name").endsWith(".apk")) continue;
                    a.runOnUiThread(() -> {
                        if (a.isFinishing() || a.isDestroyed()) return;
                        new AlertDialog.Builder(a).setTitle(Lang.t("새 버전 " + tag))
                            .setMessage(Lang.t("받을 크기 " + Main.size(f.optLong("size")) + " · 와이파이를 권장합니다."))
                            .setNegativeButton(Lang.t("나중에"), null).setPositiveButton(Lang.t("업데이트"), (d, w) -> get(a, f)).show();
                    });
                    return;
                }
                say(a, manual, tag + " APK를 아직 만드는 중입니다. 잠시 뒤 다시 확인하세요.");
            } catch (Exception e) { say(a, manual, "업데이트 확인 실패: " + e.getMessage()); }
        }).start();
    }

    static void get(Main a, JSONObject f) {          // 받으면서 바로 설치 세션에 씀(임시 파일 없음)
        if (working) return;
        if (Work.busy) { a.toast("작업이 끝난 뒤에 업데이트하세요."); return; }
        working = true; stop = false;
        AlertDialog box = new AlertDialog.Builder(a).setMessage(Lang.t("업데이트 받는 중… 0%")).setCancelable(false)
            .setNegativeButton(Lang.t("취소"), (d, w) -> stop = true).show();
        Context c = a.getApplicationContext();
        new Thread(() -> {
            PackageInstaller.Session s = null;
            try {
                PackageInstaller installer = c.getPackageManager().getPackageInstaller();
                s = installer.openSession(installer.createSession(new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)));
                MessageDigest sha = MessageDigest.getInstance("SHA-256");
                long size = f.getLong("size"), got = 0, shown = 0;
                try (InputStream in = open(f.getString("browser_download_url")).getInputStream(); OutputStream out = s.openWrite("app", 0, size)) {
                    byte[] buf = new byte[1 << 16];
                    for (int n; (n = in.read(buf)) > 0; ) {
                        if (stop) throw new IOException("취소했습니다.");
                        out.write(buf, 0, n); sha.update(buf, 0, n); got += n;
                        long now = got * 100 / size;
                        if (now != shown) { shown = now; a.runOnUiThread(() -> box.setMessage(Lang.t("업데이트 받는 중… " + now + "%"))); }
                    }
                    s.fsync(out);
                }
                StringBuilder hex = new StringBuilder();
                for (byte v : sha.digest()) hex.append(String.format("%02x", v & 255));
                String want = f.optString("digest");
                if (got != size || want.startsWith("sha256:") && !want.substring(7).equalsIgnoreCase(hex.toString())) throw new IOException("받은 파일이 손상되었습니다.");
                if (Work.busy) throw new IOException("작업 중에는 설치할 수 없습니다.");
                s.commit(PendingIntent.getBroadcast(c, 7, new Intent(c, Installed.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE).getIntentSender());
                s.close();
            } catch (Exception e) {
                if (s != null) s.abandon();
                say(a, true, "업데이트 실패: " + e.getMessage());
            } finally {
                working = false;
                a.runOnUiThread(() -> { if (!a.isDestroyed()) box.dismiss(); });
            }
        }).start();
    }

    static void result(Context c, Intent i) {          // 설치 프로그램이 돌려주는 상태
        int state = i.getIntExtra(PackageInstaller.EXTRA_STATUS, -999);
        if (state == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent ask = ((Intent) i.getParcelableExtra(Intent.EXTRA_INTENT)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (Main.front) { c.startActivity(ask); return; }
            pending = ask;                                  // 뒤에서는 창을 띄울 수 없어 알림을 누르면 이어감
            NotificationManager m = c.getSystemService(NotificationManager.class);
            m.createNotificationChannel(new NotificationChannel("update", Lang.t("업데이트"), NotificationManager.IMPORTANCE_HIGH));
            m.notify(3, new Notification.Builder(c, "update").setSmallIcon(android.R.drawable.stat_sys_download_done)
                .setContentTitle(Lang.t("업데이트를 받았습니다")).setContentText(Lang.t("눌러서 설치하세요.")).setAutoCancel(true)
                .setContentIntent(PendingIntent.getActivity(c, 3, new Intent(c, Main.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)).build());
        } else if (state != PackageInstaller.STATUS_SUCCESS && state != PackageInstaller.STATUS_FAILURE_ABORTED)
            android.widget.Toast.makeText(c, Lang.t("설치 실패: " + i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)), android.widget.Toast.LENGTH_LONG).show();
    }
}
