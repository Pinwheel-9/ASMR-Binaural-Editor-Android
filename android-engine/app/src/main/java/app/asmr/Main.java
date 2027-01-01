package app.asmr;
import android.app.Activity;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.*;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import com.chaquo.python.Python;
import org.json.*;
import java.io.*;
import java.util.*;

public class Main extends Activity {      // 화면 세 가지: 준비 → 처리 중 → 완료
    static final int BG = 0xFF121018, CARD = 0xFF1D1A26, SOFT = 0xFF2A2637, ACCENT = 0xFFB69CFF, TEXT = 0xFFF2EFF8, SUB = 0xFF9B95AC;
    static final int SETUP = 0, WORKING = 1, DONE = 2;
    static volatile boolean saving;
    static final List<Uri> first = new ArrayList<>(), second = new ArrayList<>();   // 1명 또는 왼쪽, 오른쪽
    static Work.Job viewed; static File viewFile; static String shown = ""; int seen;
    static boolean join, fast, level, duo, showResult, wasSample, wasBench, details; static int tab;

    final Handler ui = new Handler(Looper.getMainLooper());
    final Runnable tick = new Runnable() { public void run() { update(); ui.postDelayed(this, 500); } };
    LinearLayout body, bar, nav; int screen = -1;
    ProgressBar progress; TextView percent, stage, clock; SeekBar seek; Button play; MediaPlayer player;
    Uri playing; SeekBar libSeek; TextView libTime; Button libPlay;          // 보관함에서 듣는 음원

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        LinearLayout root = column(); root.setBackgroundColor(BG);
        LinearLayout head = row(); head.setPadding(dp(20), dp(14), dp(12), dp(6)); head.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = text(head, "ASMR Binaural Editor", 20, TEXT); title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
        TextView gear = text(head, "⚙ 세부 설정", 15, ACCENT); gear.setPadding(dp(12), dp(12), dp(8), dp(12));
        gear.setOnClickListener(v -> { startActivity(new Intent(this, Options.class)); });
        root.addView(head);
        ScrollView sv = new ScrollView(this); body = column(); body.setPadding(dp(16), 0, dp(16), dp(20)); sv.addView(body);
        root.addView(sv, new LinearLayout.LayoutParams(-1, 0, 1));
        bar = row(); bar.setPadding(dp(12), dp(8), dp(12), dp(14)); root.addView(bar);     // 주요 버튼은 항상 아래에 고정
        nav = row(); nav.setBackgroundColor(CARD); root.addView(nav);
        setContentView(root);
        if (!Updater.checked && getSharedPreferences("ui", MODE_PRIVATE).getBoolean("update", true)) { Updater.checked = true; Updater.check(this, false); }
        SharedPreferences p = getSharedPreferences("ui", MODE_PRIVATE);
        if (!unrestricted() && !p.getBoolean("asked", false)) {          // 처음 한 번만 안내
            p.edit().putBoolean("asked", true).apply();
            new android.app.AlertDialog.Builder(this).setTitle("백그라운드 실행 허용")
                .setMessage("긴 음원을 처리하는 동안 폰이 앱을 멈추지 않도록 배터리 제한을 해제해 주세요.")
                .setPositiveButton("허용하기", (d, w) -> askBattery()).setNegativeButton("나중에", null).show();
        }
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 9);
    }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); Updater.result(this, i); }
    @Override protected void onResume() {
        super.onResume();
        if (!Work.busy && Work.result == null) {          // 앱이 꺼졌다 켜져도 지난 결과를 열 수 있게
            String last = getSharedPreferences("work", MODE_PRIVATE).getString("result", null);
            if (last != null && new File(last).exists()) Work.result = new File(last);
        }
        render(); ui.post(tick);
    }
    @Override protected void onPause() { ui.removeCallbacks(tick); super.onPause(); }
    @Override protected void onDestroy() { if (player != null) player.release(); super.onDestroy(); }

    // ───── 화면 그리기 ─────
    @Override public void onBackPressed() {      // 완료 화면에서 뒤로 가기는 앱 종료가 아니라 처음 화면으로
        if (screen == DONE) { stop(); showResult = false; render(); } else if (screen == SETUP && tab != 0) { stop(); tab = 0; render(); } else super.onBackPressed();
    }
    int now() { return showResult ? DONE : SETUP; }
    void render() {
        screen = now(); seen = Work.version; progress = null; libSeek = null; body.removeAllViews(); bar.removeAllViews();
        nav.removeAllViews(); nav.setVisibility(screen == SETUP ? View.VISIBLE : View.GONE);
        bar.setVisibility(screen != SETUP || tab == 0 ? View.VISIBLE : View.GONE);
        String[] tabs = {"♫\n만들기", "◔\n진행", "▤\n보관함", "☰\n앱 관리"};
        for (int i = 0; i < 4; i++) {
            final int at = i;
            TextView t = text(nav, tabs[i], 13, tab == i ? ACCENT : SUB); t.setGravity(Gravity.CENTER); t.setPadding(0, dp(8), 0, dp(10));
            t.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
            t.setOnClickListener(v -> { if (at != tab) stop(); tab = at; render(); });
        }
        if (screen == DONE) done(); else if (tab == 0) setup(); else if (tab == 1) queue(); else if (tab == 2) library(); else manage();
        update();
    }
    void setup() {
        LinearLayout tabs = row(); body.addView(tabs);
        chip(tabs, "음원 1명", !duo && !join, 1, v -> { duo = join = false; render(); });
        chip(tabs, "CV 2명 (좌·우)", duo, 1, v -> { duo = true; join = false; render(); });
        chip(tabs, "이어 붙이기", join, 1, v -> { join = true; duo = false; render(); });
        step("1. 음원 고르기");
        if (join) {
            fileCard("이어 붙일 음원(2개 이상, 이름 번호 순)", first, 1);
            LinearLayout c = card();
            option(c, "빠른 붙이기 (다시 압축 안 함)", fast, on -> fast = on);
            option(c, "음량 맞추기 (빠른 붙이기에선 제외)", level, on -> level = on);
            action(Work.busy ? "대기열에 추가" : "이어 붙이기", true, first.size() > 1, v -> start(false));
            return;
        }
        fileCard(duo ? "왼쪽 음원" : "음원", first, 1);
        if (duo) fileCard("오른쪽 음원", second, 2);
        if (Models.missing(new File(getFilesDir(), "models")) > 0) text(card(), "처음 작업할 때 음성 인식 모델(약 210MB)을 한 번 받습니다. 와이파이를 권장합니다.", 13, SUB);
        step("2. 프리셋");
        presets();
        boolean ready = !first.isEmpty() && (!duo || !second.isEmpty());
        action(Work.busy ? "대기열에 추가" : "전체 만들기", true, ready, v -> start(false));
    }
    void option(LinearLayout box, String label, boolean on, java.util.function.Consumer<Boolean> set) {
        Switch w = new Switch(this); w.setText(label); w.setTextColor(TEXT); w.setChecked(on);
        w.setOnCheckedChangeListener((x, v) -> set.accept(v)); box.addView(w);
    }
    void library() {                          // 자동 저장한 결과 목록
        step("만든 음원 · Music/ASMR Binaural Editor");
        int n = 0;
        if (Build.VERSION.SDK_INT >= 29) {
            Uri base = android.provider.MediaStore.Audio.Media.getContentUri(android.provider.MediaStore.VOLUME_EXTERNAL_PRIMARY);
            try (android.database.Cursor q = getContentResolver().query(base, new String[]{"_id", "_display_name", "_size"},
                    "relative_path LIKE ?", new String[]{"Music/ASMR Binaural Editor%"}, "date_added DESC")) {
                while (q != null && q.moveToNext()) {
                    n++;
                    Uri u = ContentUris.withAppendedId(base, q.getLong(0)); String file = q.getString(1);
                    LinearLayout c = card();
                    text(c, file, 15, TEXT).setMaxLines(2);
                    text(c, size(q.getLong(2)), 12, SUB);
                    boolean here = u.equals(playing) && player != null;
                    Button b = button(c, here && player.isPlaying() ? "❚❚ 일시정지" : "▶ 재생", true, v -> listen(u));
                    if (here) {
                        libPlay = b; libSeek = seekBar(c); libSeek.setMax(player.getDuration()); libSeek.setProgress(player.getCurrentPosition());
                        libTime = text(c, time(player.getCurrentPosition()) + " / " + time(player.getDuration()), 13, SUB); libTime.setGravity(Gravity.END);
                    }
                    LinearLayout r = row(); c.addView(r);
                    chip(r, "다른 앱", false, 1, v -> { if (here && player != null) player.pause(); open(new Intent(Intent.ACTION_VIEW).setDataAndType(u, mime(file))); });
                    chip(r, "공유", false, 1, v -> open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("audio/*")
                        .putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), "공유")));
                    chip(r, "삭제", false, 1, v -> confirm(file + "\n이 파일을 지울까요?", () -> { if (u.equals(playing)) stop(); getContentResolver().delete(u, null, null); }));
                }
            } catch (Exception e) { text(body, "목록을 읽지 못했습니다: " + e.getMessage(), 13, SUB); }
        }
        if (n == 0) text(card(), "아직 만든 음원이 없습니다.", 15, SUB);
    }
    void listen(Uri u) {          // 같은 음원이면 재생·일시정지, 다른 음원이면 바꿔 틂
        if (u.equals(playing) && player != null) { if (player.isPlaying()) player.pause(); else player.start(); update(); return; }
        stop();
        try { player = new MediaPlayer(); player.setDataSource(this, u); player.prepare(); player.start(); playing = u; }
        catch (Exception e) { stop(); toast("재생하지 못했습니다: " + e.getMessage()); }
        render();
    }
    SeekBar seekBar(LinearLayout box) {          // 끌면 그 위치로 이동
        SeekBar s = new SeekBar(this); s.setProgressTintList(ColorStateList.valueOf(ACCENT)); s.setThumbTintList(ColorStateList.valueOf(ACCENT));
        box.addView(s, -1, dp(40));
        s.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar x, int at, boolean user) { if (user && player != null) player.seekTo(at); }
            public void onStartTrackingTouch(SeekBar x) {} public void onStopTrackingTouch(SeekBar x) {}
        });
        return s;
    }
    void manage() {
        step("알림과 백그라운드");
        LinearLayout c = card();
        link(c, unrestricted() ? "✓ 배터리 제한 해제됨" : "배터리 제한 해제하기", v -> askBattery());
        Switch alarm = new Switch(this); alarm.setText("완료되면 알람 소리"); alarm.setTextColor(TEXT); alarm.setTextSize(15);
        alarm.setChecked(getSharedPreferences("ui", MODE_PRIVATE).getBoolean("alarm", true));
        alarm.setOnCheckedChangeListener((x, on) -> getSharedPreferences("ui", MODE_PRIVATE).edit().putBoolean("alarm", on).apply());
        c.addView(alarm);
        link(c, "알림 · 알람 소리 바꾸기", v -> open(new Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName())));
        link(c = card(), "선택한 음원으로 2분 샘플 만들기", v -> {
            if (join || first.isEmpty() || duo && second.isEmpty()) toast("'만들기'에서 음원을 먼저 고르세요."); else start(true); });
        step("저장 공간");
        c = card();
        text(c, "임시 파일 " + size(used(getCacheDir())) + " · 남은 공간 " + size(getCacheDir().getUsableSpace()), 14, TEXT);
        link(c, "임시 파일(캐시) 삭제", v -> { if (Work.busy) toast("작업이 끝난 뒤에 지울 수 있습니다."); else confirm("캐시를 지울까요?\n자동 저장한 음원은 남고, 샘플과 '지난 결과'는 지워집니다.", () -> {
            stop(); wipe(getCacheDir()); Work.result = null; getSharedPreferences("work", MODE_PRIVATE).edit().clear().apply();
        }); });
        step("앱");
        c = card();
        link(c, "이 폰에 맞게 속도 최적화 (1~2분)", v -> {
            if (Work.busy) { toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
            stop(); tab = 1;
            startForegroundService(new Intent(this, Work.class).setAction("bench")); render();
        });
        if (Work.result != null) link(c, "지난 결과 열기", v -> { showResult = true; wasSample = wasBench = false; shown = ""; viewed = null; viewFile = Work.result; render(); });
        link(c, "업데이트 확인", v -> Updater.check(this, true));
        option(c, "앱을 켤 때 새 버전 확인", getSharedPreferences("ui", MODE_PRIVATE).getBoolean("update", true),
            on -> getSharedPreferences("ui", MODE_PRIVATE).edit().putBoolean("update", on).apply());
        try { text(c, "버전 " + getPackageManager().getPackageInfo(getPackageName(), 0).versionName, 13, SUB); } catch (Exception e) {}
    }
    boolean unrestricted() { return getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(getPackageName()); }
    void askBattery() {
        open(unrestricted() ? new Intent(android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
            : new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())));
    }
    void open(Intent i) {
        try { startActivity(i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)); }
        catch (ActivityNotFoundException e) { toast("열 수 있는 앱이 없습니다."); }
    }
    void confirm(String message, Runnable yes) {
        new android.app.AlertDialog.Builder(this).setMessage(message).setNegativeButton("취소", null)
            .setPositiveButton("삭제", (d, w) -> { yes.run(); render(); }).show();
    }
    static long used(File f) {
        File[] l = f.listFiles();
        if (l == null) return f.length();
        long sum = 0; for (File x : l) if (!java.nio.file.Files.isSymbolicLink(x.toPath())) sum += used(x); return sum;
    }
    static String size(long b) { return b >= 1e9 ? String.format(Locale.US, "%.1fGB", b / 1e9) : String.format(Locale.US, "%.1fMB", b / 1e6); }
    void fileCard(String title, List<Uri> list, int req) {
        LinearLayout c = card();
        text(c, list.isEmpty() ? "＋ " + title + " 선택" : title + " · " + list.size() + "개", 17, ACCENT);
        for (int i = 0; i < Math.min(5, list.size()); i++) {
            TextView t = text(c, (i + 1) + ". " + name(list.get(i)), 13, TEXT);
            t.setSingleLine(true); t.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE); t.setPadding(0, dp(4), 0, 0);
        }
        text(c, list.isEmpty() ? "조각 파일은 길게 눌러 여러 개를 고르세요" : (list.size() > 5 ? "외 " + (list.size() - 5) + "개 · " : "") + "눌러서 다시 고르기", 12, SUB);
        if (list.size() > 1) link(c, "⇅ 순서 바꾸기", v -> reorder(list));
        c.setOnClickListener(v -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), req));
    }
    void reorder(List<Uri> list) {          // ▲▼ 로 조각 순서를 바꿈
        LinearLayout box = column(); box.setPadding(dp(16), dp(8), dp(12), dp(8)); box.setBackgroundColor(CARD);
        Runnable[] draw = new Runnable[1];
        draw[0] = () -> {
            box.removeAllViews();
            for (int i = 0; i < list.size(); i++) {
                final int at = i;
                LinearLayout r = row(); r.setGravity(Gravity.CENTER_VERTICAL); box.addView(r);
                TextView t = text(r, (i + 1) + ". " + name(list.get(i)), 13, TEXT);
                t.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
                for (int step : new int[]{-1, 1}) {
                    int to = at + step;
                    Button b = make(step < 0 ? "▲" : "▼", false, v -> { Collections.swap(list, at, to); draw[0].run(); });
                    b.setMinWidth(0); b.setMinimumWidth(0); b.setEnabled(to >= 0 && to < list.size()); b.setAlpha(b.isEnabled() ? 1f : 0.3f);
                    LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(48), dp(46)); p.setMargins(dp(4), dp(4), 0, 0); r.addView(b, p);
                }
            }
        };
        draw[0].run();
        ScrollView sv = new ScrollView(this); sv.addView(box);
        new android.app.AlertDialog.Builder(this).setTitle("순서 바꾸기").setView(sv).setPositiveButton("완료", null)
            .setNeutralButton("이름 순으로", (d, w) -> list.sort(Comparator.comparing((Uri u) -> Work.order(name(u)))))
            .setOnDismissListener(d -> render()).show();
    }
    void presets() {
        try {
            JSONObject schema = new JSONObject(Python.getInstance().getModule("settings").callAttr("schema", settings()).toString());
            String picked = schema.getString("preset"); JSONArray all = schema.getJSONArray("presets");
            boolean custom = schema.getJSONObject("values").length() > 0;      // 프리셋과 다른 값이 있으면 커스텀
            SharedPreferences sp = getSharedPreferences(Options.PREFS, MODE_PRIVATE);
            LinearLayout line = null;
            String note = "";
            for (int i = 0; i < all.length(); i++) {
                JSONObject p = all.getJSONObject(i); String n = p.getString("name"); boolean on = n.equals(picked);
                if (on) note = p.optString("note");
                if (i % 2 == 0) { line = row(); body.addView(line); }
                chip(line, n, on && !custom, 1, v -> {
                    if (custom) sp.edit().putString("saved_custom", settings()).apply();   // 커스텀 값 보관
                    try {       // 설정 화면과 같은 규칙: 프리셋에 든 값만 새로 덮음
                        getSharedPreferences(Options.PREFS, MODE_PRIVATE).edit().putString(Options.KEY, new JSONObject()
                            .put("preset", n).put("format", schema.getString("format")).put("kbps", schema.getString("kbps"))
                            .put("custom", false).put("values", new JSONObject()).toString()).apply();
                    } catch (JSONException e) { toast(e.getMessage()); }
                    render();
                });
            }
            String saved = sp.getString("saved_custom", "");
            if (custom || !saved.isEmpty()) {
                if (all.length() % 2 == 0) { line = row(); body.addView(line); }
                chip(line, "커스텀", custom, 1, v -> {
                    if (!custom) sp.edit().putString(Options.KEY, saved).apply();
                    render();
                });
            }
            if (custom) note = "직접 바꾼 설정을 사용합니다.";
            text(body, note + "\n저장 형식: " + schema.getString("format") + " (설정에서 변경)", 13, SUB).setPadding(dp(4), dp(8), dp(4), 0);
        } catch (Exception e) { text(body, "프리셋을 불러오지 못했습니다: " + e.getMessage(), 13, SUB); }
    }
    void queue() {
        Work.Job run = Work.current;
        if (run != null) {
            LinearLayout c = card();
            text(c, "진행 중 · " + run.title(), 14, SUB);
            percent = text(c, "", 40, ACCENT);
            progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
            progress.setProgressTintList(ColorStateList.valueOf(ACCENT)); c.addView(progress, -1, dp(14));
            stage = text(c, "", 15, TEXT); clock = text(c, "", 13, SUB);
            link(c, "이 작업 취소", v -> { Work.cancel = true; toast("현재 단계가 끝나면 멈춥니다."); });
        }
        for (Work.Job j : Work.jobs) if (j.state == 0) {
            LinearLayout c = card(); text(c, "대기 · " + j.title(), 15, TEXT);
            link(c, "대기열에서 빼기", v -> { Work.jobs.remove(j); Work.version++; render(); });
        }
        for (Work.Job j : Work.jobs) if (j.state == 2) {
            LinearLayout c = card(); text(c, j.title(), 15, TEXT); text(c, j.message.split("\n")[0], 13, SUB).setMaxLines(2);
            link(c, "결과 보기", v -> { stop(); viewed = j; viewFile = j.file; shown = j.message; wasSample = j.sample(); wasBench = j.bench(); details = false; showResult = true; render(); });
        }
        if (Work.jobs.isEmpty()) text(card(), "작업이 없습니다. '만들기'에서 추가하세요.", 15, SUB);
    }
    void done() {
        String[] part = shown.split("\n\n", 2);
        boolean ok = !wasBench && viewFile != null && viewFile.exists();
        LinearLayout c = card();
        text(c, wasBench ? "속도 최적화" : ok ? (wasSample ? "샘플이 준비됐습니다" : "완성됐습니다") : "결과", 22, TEXT).setTypeface(Typeface.DEFAULT_BOLD);
        if (ok) text(c, viewFile.getName(), 14, SUB);
        text(c, part[0], 14, TEXT).setPadding(0, dp(10), 0, 0);
        if (part.length > 1) {
            link(c, details ? "자세히 접기" : "자세히 보기", v -> { details = !details; render(); });
            if (details) text(c, part[1], 12, SUB).setTextIsSelectable(true);
        }
        if (ok) {
            c = card();
            seek = new SeekBar(this); seek.setProgressTintList(ColorStateList.valueOf(ACCENT)); seek.setThumbTintList(ColorStateList.valueOf(ACCENT));
            c.addView(seek, -1, dp(40));
            if (player != null) seek.setMax(player.getDuration());
            clock = text(c, "0:00", 13, SUB); clock.setGravity(Gravity.END);
            seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                public void onProgressChanged(SeekBar s, int at, boolean user) { if (user && player != null) player.seekTo(at); }
                public void onStartTrackingTouch(SeekBar s) {} public void onStopTrackingTouch(SeekBar s) {}
            });
            play = button(c, "▶ 재생", true, v -> toggle());
            LinearLayout two = row(); c.addView(two);
            String saved = viewed != null ? viewed.saved : getSharedPreferences("work", MODE_PRIVATE).getString("saved", "");
            if (!saved.isEmpty()) chip(two, "공유", false, 1, v -> startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND)
                .setType("audio/*").putExtra(Intent.EXTRA_STREAM, Uri.parse(saved)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), "결과 공유")));
            chip(two, "다른 위치에 저장", false, 1, v -> startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType(mime(viewFile.getName())).putExtra(Intent.EXTRA_TITLE, viewFile.getName()), 3));
        }
        action("처음으로", !wasSample, true, v -> { stop(); showResult = false; render(); });
        if (wasSample && ok && viewed != null) action("이 설정으로 전체 만들기", true, true, v -> { stop(); startForegroundService(new Intent(viewed.in).putExtra("sample", false).putExtra("title", viewed.title().replace(" · 샘플", ""))); showResult = false; tab = 1; render(); });
    }
    void update() {                          // 0.5초마다: 바뀌는 값만 갱신
        if (screen != now() || seen != Work.version) { render(); return; }
        if (screen == SETUP && progress != null) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("^처리 중 (\\d+)% (.*)").matcher(Work.status);
            boolean known = m.find();
            progress.setIndeterminate(!known); if (known) progress.setProgress(Integer.parseInt(m.group(1)));
            percent.setText(known ? m.group(1) + "%" : "…"); stage.setText(known ? m.group(2) : Work.status);
            clock.setText(time(SystemClock.elapsedRealtime() - Work.started) + " 지남");
        } else if (screen == SETUP && libSeek != null && player != null) {
            libSeek.setProgress(player.getCurrentPosition()); libTime.setText(time(player.getCurrentPosition()) + " / " + time(player.getDuration()));
            libPlay.setText(player.isPlaying() ? "❚❚ 일시정지" : "▶ 재생");
        } else if (screen == DONE && player != null) {
            seek.setProgress(player.getCurrentPosition()); clock.setText(time(player.getCurrentPosition()) + " / " + time(player.getDuration()));
            play.setText(player.isPlaying() ? "❚❚ 일시정지" : "▶ 재생");
        }
    }

    // ───── 동작 ─────
    void start(boolean sample) {
        if (saving) return;
        if (!join && duo && settings().contains("잡음 제거")) { toast("단일 음성 잡음 제거 프리셋은 CV 2명에 쓸 수 없습니다."); return; }
        List<Uri> all = new ArrayList<>(first); if (duo) all.addAll(second);
        stop(); showResult = false; tab = 1;
        String title = (join ? "이어 붙이기 · " : "") + name(all.get(0)) + (all.size() > 1 ? " 외 " + (all.size() - 1) + "개" : "") + (sample ? " · 샘플" : "");
        ClipData clip = ClipData.newRawUri("audio", all.get(0));
        for (int i = 1; i < all.size(); i++) clip.addItem(new ClipData.Item(all.get(i)));
        Intent go = new Intent(this, Work.class).putExtra("settings", settings()).putExtra("sample", sample).putExtra("title", title).putExtra("join", join && !sample).putExtra("fast", fast).putExtra("level", level)
            .putExtra("left", duo ? first.size() : 0).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        go.setClipData(clip); startForegroundService(go); render();
    }
    @Override protected void onActivityResult(int req, int res, Intent data) {
        if (res != RESULT_OK || data == null) return;
        if (req == 3) {
            if (viewFile == null) return;
            final Uri to = data.getData(); final File from = viewFile; saving = true;
            new Thread(() -> {
                String msg = "저장했습니다";
                try { copy(new FileInputStream(from), getContentResolver().openOutputStream(to, "wt")); }
                catch (Throwable e) { msg = "저장 실패: " + e.getMessage(); }
                saving = false; final String m = msg; ui.post(() -> toast(m));
            }).start();
            return;
        }
        List<Uri> list = req == 1 ? first : second; list.clear();
        ClipData c = data.getClipData();
        if (c != null) for (int i = 0; i < c.getItemCount(); i++) list.add(c.getItemAt(i).getUri());
        else list.add(data.getData());
        list.sort(Comparator.comparing((Uri u) -> Work.order(name(u))));
        render();
    }
    void stop() { if (player != null) { player.release(); player = null; } playing = null; libSeek = null; }
    void toggle() {
        try {
            if (player == null) {
                player = new MediaPlayer(); player.setDataSource(viewFile.getPath()); player.prepare();
                seek.setMax(player.getDuration()); player.seekTo(seek.getProgress());
            }
            if (player.isPlaying()) player.pause(); else player.start();
            update();
        } catch (IOException e) { stop(); toast("재생하지 못했습니다: " + e.getMessage()); }
    }

    // ───── 부품 ─────
    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
    String settings() { return getSharedPreferences(Options.PREFS, MODE_PRIVATE).getString(Options.KEY, ""); }
    void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }
    static String time(long ms) { return String.format(Locale.US, "%d:%02d", ms / 60000, ms / 1000 % 60); }
    String name(Uri u) {
        try (android.database.Cursor c = getContentResolver().query(u, new String[]{android.provider.OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) return c.getString(0);
        } catch (Exception e) {}
        return "audio";
    }
    LinearLayout column() { LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); return l; }
    LinearLayout row() { return new LinearLayout(this); }
    Drawable shape(int color) {
        GradientDrawable g = new GradientDrawable(); g.setColor(color); g.setCornerRadius(dp(18));
        return new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF), g, null);
    }
    TextView text(LinearLayout box, String s, float size, int color) {
        TextView t = new TextView(this); t.setText(s); t.setTextSize(size); t.setTextColor(color); box.addView(t); return t;
    }
    void step(String s) { text(body, s, 13, SUB).setPadding(dp(4), dp(18), 0, 0); }
    LinearLayout card() {
        LinearLayout c = column(); c.setPadding(dp(18), dp(16), dp(18), dp(16)); c.setBackground(shape(CARD));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.topMargin = dp(10); body.addView(c, p); return c;
    }
    void link(LinearLayout box, String s, View.OnClickListener click) {
        TextView t = text(box, s, 15, ACCENT); t.setPadding(0, dp(14), 0, dp(6)); t.setOnClickListener(click);
    }
    Button make(String s, boolean main, View.OnClickListener click) {
        Button b = new Button(this); b.setText(s); b.setAllCaps(false); b.setTextSize(15); b.setTextColor(main ? BG : TEXT);
        b.setBackground(shape(main ? ACCENT : SOFT)); b.setStateListAnimator(null); b.setOnClickListener(click); return b;
    }
    Button button(LinearLayout box, String s, boolean main, View.OnClickListener click) {
        Button b = make(s, main, click); box.addView(b, -1, dp(54)); return b;
    }
    void chip(LinearLayout line, String s, boolean on, int weight, View.OnClickListener click) {
        Button b = make(s, on, click); b.setPadding(dp(16), 0, dp(16), 0);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(weight == 0 ? -2 : 0, dp(46), weight);
        p.setMargins(dp(4), dp(8), dp(4), 0); line.addView(b, p);
    }
    void action(String s, boolean main, boolean on, View.OnClickListener click) {
        Button b = make(s, main, click); b.setEnabled(on); b.setAlpha(on ? 1f : 0.4f);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, dp(56), 1); p.setMargins(dp(4), 0, dp(4), 0); bar.addView(b, p);
    }

    static String mime(String name) {
        return name.endsWith(".mp3") ? "audio/mpeg" : name.endsWith(".ogg") || name.endsWith(".opus") ? "audio/ogg" : name.endsWith(".mka") ? "audio/x-matroska" : name.endsWith(".flac") ? "audio/flac" : name.endsWith(".wav") ? "audio/x-wav" : name.endsWith(".aac") ? "audio/aac" : "audio/mp4";
    }
    static void copy(InputStream in, OutputStream out) throws IOException {
        try (InputStream i = in; OutputStream o = out) {
            byte[] b = new byte[1 << 16];
            for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
        }
    }
    static void wipe(File d) {
        File[] l = d.listFiles();
        if (l != null) for (File f : l) { if (f.isDirectory() && !java.nio.file.Files.isSymbolicLink(f.toPath())) wipe(f); f.delete(); }
    }
}
