package app.asmr;
import android.app.*;
import android.content.Intent;
import android.content.ContentValues;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.provider.MediaStore;
import android.content.pm.ServiceInfo;
import android.database.Cursor;
import android.net.Uri;
import android.os.*;
import android.provider.OpenableColumns;
import com.chaquo.python.Python;
import java.io.*;

public class Work extends Service {      // 화면을 끄거나 다른 앱으로 가도 처리가 이어지도록, 알림을 띄운 서비스에서 실행
    static volatile boolean busy, cancel;
    static volatile String status = "";
    static volatile File result;
    static volatile File[] results;          // 나눠 저장·받아쓰기처럼 결과가 여러 파일일 때
    static volatile long started;
    static class Job {                       // 대기열 한 칸. 목록은 화면 스레드에서만 바꿈
        final Intent in; int state; boolean old; String message = "", saved = ""; File file; File[] files;   // state: 0 대기, 1 진행, 2 끝
        Job(Intent i) { in = i; }
        private final StringBuilder log = new StringBuilder();          // 진행 로그(PC판의 '진행 상황' 칸)
        private String phase = ""; private int usable; private long begin;
        synchronized void start() { begin = SystemClock.elapsedRealtime(); }
        synchronized void add(String line) {          // 시작부터 지난 시간과 함께 쌓음
            int now = cores();
            if (now > 0 && now != usable) { String was = usable == 0 ? "" : usable + "개 → "; usable = now; put("쓸 수 있는 코어 " + was + now + "개"); }
            put(line);
        }
        private void put(String line) {
            long s = (SystemClock.elapsedRealtime() - begin) / 1000;
            log.append(String.format(java.util.Locale.US, "%02d:%02d  ", s / 60, s % 60)).append(line).append('\n');
            if (log.length() > 60000) log.delete(0, log.indexOf("\n", log.length() - 50000) + 1);          // 오래된 줄부터 버림
        }
        synchronized boolean phase(String name) { if (name.equals(phase)) return false; phase = name; return true; }
        synchronized String log() { return log.toString(); }
        boolean bench() { return "bench".equals(in.getAction()); }
        boolean sample() { return in.getBooleanExtra("sample", false); }
        boolean dictate() { return in.getBooleanExtra("dictate", false); }
        String title() { return bench() ? "속도 최적화" : in.getStringExtra("title"); }
    }
    static final java.util.List<Job> jobs = new java.util.ArrayList<>();
    static Job current; static volatile int version;
    boolean fresh;
    final java.util.Map<String, String> where = new java.util.HashMap<>();
    File outDir;                             // 지금 작업의 결과 폴더
    String warn = "", cutNote = "";          // 저장 공간 경고, 샘플 자르기 실패 안내
    static final String CHANNEL = "work";

    public class Step {
        public void step(final String s) { say("처리 중 " + s.replaceFirst(" ", "% ")); }
        public void check() { if (cancel) throw new RuntimeException("취소했습니다"); }
        public void line(final String s) { Job job = current; if (job != null) job.add("  " + s.replaceAll("/data/(user/\\d+|data)/[\\w.]+/(cache|files)/", "")); }          // 앱 안의 긴 경로는 줄임
    }

    static int cores() {          // 지금 이 앱이 쓸 수 있는 코어 수. 못 읽으면 0
        try (BufferedReader r = new BufferedReader(new FileReader("/proc/self/status"))) {
            for (String l; (l = r.readLine()) != null; ) if (l.startsWith("Cpus_allowed_list:")) {
                int n = 0;
                for (String part : l.substring(18).trim().split(",")) { String[] ends = part.split("-"); n += Integer.parseInt(ends[ends.length - 1]) - Integer.parseInt(ends[0]) + 1; }
                return n;
            }
        } catch (Exception e) {}
        return 0;
    }

    static void cancelNow() {          // 돌고 있는 ffmpeg 까지 바로 끝냄. 작업이 멈출 때까지 새로 뜨는 것도 끝냄
        final Job job = current; if (job == null) return;
        cancel = true; status = "취소하는 중…"; job.add("취소하는 중…");
        new Thread(() -> {
            while (cancel && current == job) {
                Kill.children(android.os.Process.myPid(), android.os.Process::killProcess);
                SystemClock.sleep(200);
            }
        }).start();
    }

    void take(Uri u, File to) throws IOException {          // 음원 복사. 큰 파일도 중간에 취소됨
        try (InputStream in = getContentResolver().openInputStream(u); OutputStream out = new FileOutputStream(to)) {
            byte[] b = new byte[1 << 16];
            for (int n; (n = in.read(b)) > 0; ) { if (cancel) throw new IOException("취소했습니다"); out.write(b, 0, n); }
        }
    }

    @Override public IBinder onBind(Intent i) { return null; }

    NotificationManager notes() { return getSystemService(NotificationManager.class); }

    PendingIntent progressScreen() {          // 알림을 누르면 '진행' 탭으로
        return PendingIntent.getActivity(this, 0, new Intent(this, Main.class).setAction("queue")
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE);
    }

    Notification note(String text, boolean running) {          // 진행 중: 파일 이름, 진행 막대, 취소 버튼
        Notification.Builder n = new Notification.Builder(this, CHANNEL).setSmallIcon(android.R.drawable.ic_media_play)
            .setContentTitle("ASMR 편집").setContentText(text).setContentIntent(progressScreen())
            .setOngoing(running).setAutoCancel(!running).setOnlyAlertOnce(true);
        Job job = current;
        if (running && job != null) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("^처리 중 (\\d+)% (.*)").matcher(text);
            boolean known = m.find();
            n.setContentTitle(job.title()).setContentText(known ? m.group(1) + "% · " + m.group(2) : text)
                .setProgress(100, known ? Integer.parseInt(m.group(1)) : 0, !known);
            if (!cancel) n.addAction(new Notification.Action.Builder((android.graphics.drawable.Icon) null, "취소",
                PendingIntent.getService(this, 1, new Intent(this, Work.class).setAction("cancel"), PendingIntent.FLAG_IMMUTABLE)).build());
        }
        return n.build();
    }

    void say(String s) {          // 진행 알림마다 취소 여부도 확인
        if (cancel) throw new RuntimeException("취소했습니다");
        status = s; notes().notify(1, note(s, true));
        Job job = current;
        if (job != null) {          // 단계가 바뀔 때만 로그에 한 줄
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("^처리 중 \\d+% (.*)").matcher(s);
            String name = (m.find() ? m.group(1) : s).trim();
            if (job.phase(name)) job.add("▶ " + name);
        }
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        notes().createNotificationChannel(new NotificationChannel(CHANNEL, "처리 상태", NotificationManager.IMPORTANCE_LOW));
        if (intent != null && "cancel".equals(intent.getAction())) {          // 알림의 취소 버튼
            if (current == null) stopSelf(); else { cancelNow(); notes().notify(1, note(status, true)); }
            return START_NOT_STICKY;
        }
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, note(current != null ? status : "준비 중…", true), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        else startForeground(1, note(current != null ? status : "준비 중…", true));
        if (intent == null) { if (current == null) stopSelf(); return START_NOT_STICKY; }
        boolean idle = current == null;
        if (idle) {          // 성공한 항목만 비우고 실패·취소는 남겨 다시 시도할 수 있게
            jobs.removeIf(x -> x.state == 2 && !x.message.startsWith("실패") && !x.message.startsWith("취소"));
            for (Job x : jobs) x.old = true;
            result = null;
        }
        jobs.add(new Job(intent)); version++;
        if (idle) next(true);
        return START_NOT_STICKY;
    }

    void next(boolean first) {
        Job found = null; for (Job x : jobs) if (x.state == 0) { found = x; break; }
        current = found; busy = found != null; version++;
        if (found == null) { stopForeground(true); stopSelf(); return; }
        found.state = 1; fresh = first; status = "준비 중…";
        found.start(); found.add("시작 · " + found.title());
        final Job job = found; final Intent intent = found.in;
        final java.util.List<Uri> uris = new java.util.ArrayList<>();
        android.content.ClipData clip = intent.getClipData();
        if (clip != null) for (int i = 0; i < clip.getItemCount(); i++) uris.add(clip.getItemAt(i).getUri());
        else if (intent.getData() != null) uris.add(intent.getData());
        final String settings = intent.getStringExtra("settings");
        final boolean sample = intent.getBooleanExtra("sample", false);
        final int lefts = intent.getIntExtra("left", 0);
        cancel = false; warn = ""; cutNote = ""; outDir = null; results = null;
        started = SystemClock.elapsedRealtime();
        final boolean bench = "bench".equals(intent.getAction());
        final PowerManager.WakeLock lock = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "asmr:work");
        lock.acquire(6 * 60 * 60 * 1000L);          // 화면이 꺼져도 CPU는 계속 돌게 함
        new Thread() { public void run() {
            String done;
            try { done = bench ? bench() : process(uris, settings, sample, lefts); }
            catch (Throwable e) {
                if (cancel) done = "취소했습니다.";
                else {          // 첫 문단은 원인, 나머지는 '자세히 보기'
                    String[] why = String.valueOf(e.getMessage()).replaceFirst("^[\\w.]*(RuntimeError|ValueError|PyException): ", "").split("\n\n", 2);
                    done = "실패: " + warn + why[0] + keepError(e) + (why.length > 1 ? "\n\n" + why[1] : "");
                }
                if (outDir != null && job.in.getStringExtra("reuse") == null) Main.wipe(outDir);          // 만들다 만 분석 파일
            }
            for (String d : new String[]{"in", "work", "cut_in", "cut_L", "cut_R"}) Main.wipe(new File(getCacheDir(), d));   // 큰 임시 파일은 바로 지움
            final String end = done;
            new Handler(Looper.getMainLooper()).post(() -> {
                boolean stopped = cancel, last = true, failed = end.startsWith("실패");
                job.state = 2; job.message = end;
                job.add(end.split("\n\n")[0]);
                if (!bench && !stopped && !failed) { job.file = result; job.files = results; job.saved = getSharedPreferences("work", MODE_PRIVATE).getString("saved", ""); }
                lock.release();
                for (Job x : jobs) if (x.state == 0) last = false;
                next(false);
                if (!stopped && last) {          // 앞 작업의 실패도 알림에 드러나게 묶음 전체를 셈
                    int good = 0, bad = 0;
                    for (Job x : jobs) if (x.state == 2 && !x.old) { if (x.message.startsWith("실패")) bad++; else if (!x.message.startsWith("취소")) good++; }
                    finished(bad > 0 ? (good > 0 ? "완료 " + good + "개 · 실패 " + bad + "개" : failed && bad == 1 ? "실패" : "실패 " + bad + "개") + ". 눌러서 내용을 확인하세요."
                        : bench ? "속도 시험 완료" : good > 1 ? good + "개 완료. 눌러서 결과를 확인하세요." : "완료. 눌러서 결과를 확인하세요.", !bench);
                }
            });
        }}.start();
    }

    String process(java.util.List<Uri> uris, String settings, boolean sample, int lefts) throws Exception {
        boolean join = current.in.getBooleanExtra("join", false);
        notes().cancel(2);
        getSharedPreferences("work", MODE_PRIVATE).edit().clear().apply();
        String reuse = current.in.getStringExtra("reuse"), segs = current.in.getStringExtra("segs");
        if (fresh && reuse == null) Main.wipe(getCacheDir());
        where.clear();          // 같은 묶음의 앞 결과는 남김
        File in = new File(getCacheDir(), "in"), o = reuse != null ? new File(reuse) : new File(getCacheDir(), "out/" + System.currentTimeMillis()), w = new File(getCacheDir(), "work");
        in.mkdirs(); o.mkdirs(); w.mkdirs();
        outDir = o;
        long t = SystemClock.elapsedRealtime();
        if (current.dictate()) return dictate(uris.get(0), in, o, w);
        if (join) {
            StringBuilder list = new StringBuilder();
            for (int i = 0; i < uris.size(); i++) {
                say("음원 복사 중… (" + (i + 1) + "/" + uris.size() + ")");
                File dir = new File(in, "" + i); dir.mkdirs();
                File f = new File(dir, nameOf(uris.get(i)));
                take(uris.get(i), f);
                list.append(i == 0 ? "" : "\n").append(f.getPath());
            }
            String[] got = Python.getInstance().getModule("engine").callAttr("join", list.toString(), o.getPath(), w.getPath(),
                getApplicationInfo().nativeLibraryDir + "/libffmpeg.so", new File(getFilesDir(), "models").getPath(), new Step(), settings,
                current.in.getBooleanExtra("fast", false), current.in.getBooleanExtra("level", false)).toString().split("\n", 2);
            if (cancel) throw new IOException("취소했습니다");
            result = new File(got[0]); results = new File[]{result};
            tidy(o);
            getSharedPreferences("work", MODE_PRIVATE).edit().putString("result", got[0]).apply();
            return "이어 붙이기 완료. " + export(result) + "\n\n" + (got.length > 1 ? got[1] : "");
        }
        File src, right = null;
        if (lefts > 0) {
            src = gather(uris.subList(0, lefts), new File(in, "L"), sample);
            right = gather(uris.subList(lefts, uris.size()), new File(in, "R"), sample);
        } else src = gather(uris, in, sample);
        long copied = (SystemClock.elapsedRealtime() - t) / 1000;
        double need = (seconds(src) + (right == null ? 0 : seconds(right))) / 3600.0 * 5e9;    // PC판 추정: 원본 1시간당 임시 파일 5GB
        long free = getCacheDir().getUsableSpace();
        if (free < need) warn = String.format("저장 공간이 모자랄 수 있습니다(남음 %.1fGB, 예상 %.1fGB).\n", free / 1e9, need / 1e9);
        if (!warn.isEmpty()) say(warn);
        File models = models();
        say("처리 시작…");
        long t0 = SystemClock.elapsedRealtime();
        boolean split = !sample && current.in.getBooleanExtra("split", false);
        String[] made = Python.getInstance().getModule("engine").callAttr("run", src.getPath(), o.getPath(), w.getPath(),
            getApplicationInfo().nativeLibraryDir + "/libffmpeg.so", models.getPath(), new Step(), settings,
            getSharedPreferences("speed", MODE_PRIVATE).getInt("threads", 4), getSharedPreferences("speed", MODE_PRIVATE).getInt("tag_threads", 4), sample, right == null ? "" : right.getPath(), segs == null ? "" : segs,
            split, new File(getFilesDir(), "learned").getPath()).toString().split("\n", 2);
        if (cancel) throw new IOException("취소했습니다");
        src.delete(); Main.wipe(in);
        String[] paths = made[0].split("\t");
        results = new File[paths.length];
        for (int i = 0; i < paths.length; i++) results[i] = new File(paths[i]);
        result = results[0];
        if (!sample) try {
            org.json.JSONArray list = new org.json.JSONArray();
            for (Uri u : uris) list.put(u.toString());
            String text = new org.json.JSONObject().put("settings", settings).put("segs", segs == null ? "" : segs).put("left", lefts)
                .put("split", split).put("labels", current.in.getStringExtra("labels") == null ? "" : current.in.getStringExtra("labels"))
                .put("title", current.title().replace(" · 수정", "")).put("uris", list).put("paths", new org.json.JSONObject(where)).toString();
            try (OutputStream out = new FileOutputStream(new File(o, "review.json"))) { out.write(text.getBytes("UTF-8")); }
        } catch (Exception e) {}
        getSharedPreferences("work", MODE_PRIVATE).edit().putString("result", paths[0]).putString("parts", String.join("\n", paths)).apply();   // 앱이 꺼졌다 켜져도 저장 가능
        long took = (SystemClock.elapsedRealtime() - t0) / 1000;
        return warn + cutNote + "완료 (" + Main.span(took) + "). " + (sample ? "샘플입니다. '결과 듣기'로 확인한 뒤 마음에 들면 전체를 만드세요." : export(results) + (paths.length > 1 ? " " + paths.length + "개로 나눴습니다." : "")) + "\n\n"
            + "파일 복사 " + Main.span(copied) + "\n" + (made.length > 1 ? made[1] : "");
    }

    static void tidy(File o) {          // 폰에서는 다시 쓰지 않는 분석 파일은 결과가 나오면 지움
        for (String d : new String[]{"_cache", "_preview"}) { File f = new File(o, d); Main.wipe(f); f.delete(); }
    }

    File gather(java.util.List<Uri> list, File parent, boolean sample) throws Exception {
        java.util.List<Uri> uris = new java.util.ArrayList<>(list);
        java.util.Map<Uri, String> names = new java.util.HashMap<>();
        for (Uri u : uris) names.put(u, nameOf(u));
        java.util.List<Uri> sorted = new java.util.ArrayList<>(uris);
        sorted.sort(java.util.Comparator.comparing((Uri u) -> order(names.get(u))));
        boolean moved = !sorted.equals(uris);          // 화면에서 순서를 바꿨으면 번호를 붙여 그 순서를 지킴
        File dir = uris.size() > 1 ? new File(parent, names.get(uris.get(0)).replaceFirst("\\.[^.]+$", "")) : parent;
        dir.mkdirs();
        java.util.List<File> files = new java.util.ArrayList<>();
        for (int i = 0; i < uris.size(); i++) {
            say("음원 복사 중… (" + (i + 1) + "/" + uris.size() + ")");
            File f = new File(dir, (moved ? String.format(java.util.Locale.US, "%03d_", i + 1) : "") + names.get(uris.get(i)));
            if (f.exists()) f = new File(dir, i + "_" + f.getName());
            take(uris.get(i), f);
            files.add(f);
            where.put(f.getPath().substring(f.getPath().lastIndexOf("/in/") + 4), uris.get(i).toString());
        }
        if (sample) return middle(files.get(files.size() / 2), parent.getName());   // 샘플은 가운데 조각 하나로
        return files.size() > 1 ? dir : files.get(0);
    }

    String nameOf(Uri u) {
        try (Cursor c = getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst() && c.getString(0) != null) return fit(c.getString(0).replace('/', '_'), 230);
        }
        return "audio";
    }
    static String fit(String name, int room) {          // 파일 이름은 255바이트까지. 확장자와 끝의 번호는 남기고 가운데를 줄임
        if (name.getBytes(java.nio.charset.StandardCharsets.UTF_8).length <= room) return name;
        int[] c = name.codePoints().toArray();
        int keep = Math.min(20, c.length), head = c.length - keep;
        String tail = new String(c, head, keep), out;
        do out = new String(c, 0, head) + "…" + tail; while (head-- > 0 && out.getBytes(java.nio.charset.StandardCharsets.UTF_8).length > room);
        return out;
    }
    static String order(String name) {           // "2" 가 "10" 보다 앞에 오게 숫자 자릿수를 맞춤
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\d+").matcher(name);
        StringBuffer b = new StringBuffer();
        while (m.find()) m.appendReplacement(b, "000000000000".substring(Math.min(12, m.group().length())) + m.group());
        m.appendTail(b); return b.toString();
    }

    long seconds(File f) {                     // 음원 길이(초). 폴더면 안의 파일을 모두 더함
        File[] list = f.listFiles();
        if (list != null) { long sum = 0; for (File x : list) sum += seconds(x); return sum; }
        android.media.MediaMetadataRetriever m = new android.media.MediaMetadataRetriever();
        try {
            m.setDataSource(f.getPath());
            return Long.parseLong(m.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION)) / 1000;
        } catch (Exception e) { return 0; }
        finally { try { m.release(); } catch (Exception e) {} }
    }

    File middle(File src, String side) throws Exception {    // 샘플용: 가운데 10분만 다시 압축하지 않고 잘라 냄
        long sec = seconds(src);                   // 길이를 못 읽으면 0 → 전체로 만듦
        if (sec <= 600) return src;
        say("샘플 구간 자르는 중…");
        File dir = new File(getCacheDir(), "cut_" + side); dir.mkdirs();
        File to = new File(dir, src.getName());
        java.lang.Process p = new ProcessBuilder(getApplicationInfo().nativeLibraryDir + "/libffmpeg.so", "-y", "-v", "quiet",
            "-ss", String.valueOf((sec - 600) / 2), "-t", "600", "-i", src.getPath(), "-map", "0:a:0", "-c", "copy", to.getPath())
            .redirectErrorStream(true).redirectOutput(new File(dir, "log.txt")).start();
        if (p.waitFor() != 0 || to.length() == 0) { cutNote = "구간을 자르지 못해 파일 전체를 분석했습니다.\n"; return src; }
        src.delete();
        return to;
    }

    String dictate(Uri u, File in, File o, File w) throws Exception {          // 음원의 말을 .txt 와 .srt 로
        say("음원 복사 중…");
        File src = new File(in, fit(nameOf(u), 200));          // 뒤에 _transcript.txt 가 붙어도 255바이트 안
        take(u, src);
        File models = models();
        say("처리 시작…");
        long t0 = SystemClock.elapsedRealtime();
        String[] got = Python.getInstance().getModule("engine").callAttr("dictate", src.getPath(), w.getPath(),
            getApplicationInfo().nativeLibraryDir + "/libffmpeg.so", models.getPath(), new Step(),
            getSharedPreferences("speed", MODE_PRIVATE).getInt("threads", 4)).toString().split("\n", 2);
        if (cancel) throw new IOException("취소했습니다");
        File made = new File(got[0]), srtMade = new File(got[0].substring(0, got[0].length() - 4) + ".srt");
        File txt = new File(o, made.getName()), srt = new File(o, srtMade.getName());
        if (!made.renameTo(txt) || !srtMade.renameTo(srt)) throw new IOException("받아쓴 파일을 옮기지 못했습니다.");
        result = txt; results = new File[]{txt, srt};
        getSharedPreferences("work", MODE_PRIVATE).edit().putString("result", txt.getPath()).apply();
        String where = export(results);
        long took = (SystemClock.elapsedRealtime() - t0) / 1000;
        return "받아쓰기 완료 (" + Main.span(took) + ", " + got[1] + "줄). " + where + (where.startsWith("자동 저장했") ? " (다운로드/ASMR Binaural Editor)" : "");
    }

    String export(File... files) {          // 결과를 음악 폴더(받아쓰기는 다운로드)에 자동 저장. 실패해도 결과는 남음
        if (Build.VERSION.SDK_INT < 29) return "'다른 위치에 저장'을 누르세요.";
        StringBuilder saved = new StringBuilder();
        String failed = null;
        for (int i = 0; i < files.length; i++) {
            File f = files[i];
            Uri to = null;
            if (i > 0) saved.append('\n');          // 파일 순서와 줄 번호를 맞춤
            try {
                boolean words = f.getName().endsWith(".txt") || f.getName().endsWith(".srt");
                ContentValues v = new ContentValues();
                v.put(MediaStore.MediaColumns.DISPLAY_NAME, f.getName());
                v.put(MediaStore.MediaColumns.MIME_TYPE, Main.mime(f.getName()));
                v.put(MediaStore.MediaColumns.RELATIVE_PATH, (words ? "Download" : "Music") + "/ASMR Binaural Editor");
                v.put(MediaStore.MediaColumns.IS_PENDING, 1);
                to = getContentResolver().insert(words ? MediaStore.Downloads.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
                    : MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v);
                Main.copy(new FileInputStream(f), getContentResolver().openOutputStream(to));
                v.clear(); v.put(MediaStore.MediaColumns.IS_PENDING, 0);
                getContentResolver().update(to, v, null, null);
                saved.append(to);
            } catch (Exception e) {
                if (to != null) getContentResolver().delete(to, null, null);
                failed = e.getMessage();
            }
        }
        getSharedPreferences("work", MODE_PRIVATE).edit().putString("saved", saved.toString()).apply();
        return failed == null ? "자동 저장했습니다." : "자동 저장 실패(" + failed + "). '다른 위치에 저장'을 누르세요.";
    }

    String keepError(Throwable e) {          // 실패 기록을 파일로 남겨 나중에도 볼 수 있게
        String name = "ASMR-error-" + System.currentTimeMillis() + ".txt";
        try {
            OutputStream o; String where;
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues v = new ContentValues();
                v.put(MediaStore.MediaColumns.DISPLAY_NAME, name); v.put(MediaStore.MediaColumns.MIME_TYPE, "text/plain");
                o = getContentResolver().openOutputStream(getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v));
                where = "다운로드/" + name;
            } else { File f = new File(getExternalFilesDir(null), name); o = new FileOutputStream(f); where = f.getPath(); }
            try (PrintStream p = new PrintStream(o, true, "UTF-8")) { e.printStackTrace(p); }
            return "\n오류 기록 저장: " + where;
        } catch (Exception x) { return ""; }
    }

    void finished(String text, boolean mayRing) {
        boolean ring = mayRing && getSharedPreferences("ui", MODE_PRIVATE).getBoolean("alarm", true);
        if (!ring) { notes().notify(2, note(text, false)); return; }
        notes().deleteNotificationChannel("done");          // 예전 알람 소리 채널 제거
        NotificationChannel c = new NotificationChannel("done2", "완료 알림", NotificationManager.IMPORTANCE_HIGH);
        c.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),
            new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build());
        c.enableVibration(true);
        notes().createNotificationChannel(c);
        notes().notify(2, new Notification.Builder(this, "done2").setSmallIcon(android.R.drawable.ic_media_play)
            .setContentTitle("ASMR 편집").setContentText(text).setContentIntent(progressScreen()).setAutoCancel(true).build());
    }

    String bench() throws Exception {        // 이 폰에 맞는 동시 처리 수를 재서 기억해 둠
        notes().cancel(2);
        say("속도 시험 준비 중…");
        String[] got = Python.getInstance().getModule("bench").callAttr("run", models().getPath(), new Step()).toString().split("\n", 2);
        String[] n = got[0].split(" ");           // 받아쓰기, 소리 분류
        getSharedPreferences("speed", MODE_PRIVATE).edit().putInt("threads", Integer.parseInt(n[0])).putInt("tag_threads", Integer.parseInt(n[1])).apply();
        return got[1];
    }

    File models() throws Exception {          // 없는 모델만 처음 한 번 내려받아 앱 저장소에 둠 (전에 복사해 둔 것은 그대로 씀)
        File root = new File(getFilesDir(), "models");
        final long total = Models.missing(root);
        long before = 0;
        for (Models.Pack p : Models.PACKS) {
            if (p.has(root)) continue;
            root.mkdirs();
            File tar = new File(root, "download.part");
            final long done = before; final long[] shown = {-1};
            try {
                try {
                    Models.fetch(Models.BASE + p.path, tar, p.size, p.sha, got -> {
                        long now = (done + got) * 100 / total;
                        if (now != shown[0]) { shown[0] = now; say("처리 중 " + now + "% 모델 내려받는 중… (처음 한 번)"); }
                    });
                } catch (IOException e) { throw new IOException("모델을 받지 못했습니다. 인터넷 연결과 저장 공간을 확인하고 다시 시도하세요. (" + e.getMessage() + ")", e); }
                say("모델 푸는 중… (잠시 걸립니다)");
                Python.getInstance().getModule("fetch").callAttr("unpack", tar.getPath(), root.getPath(), String.join("\n", p.files), new Step());
            } finally { tar.delete(); }
            before += p.size;
        }
        return root;
    }
}
