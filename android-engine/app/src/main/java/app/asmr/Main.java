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
    static final int BG = 0xFF121018, CARD = 0xFF1D1A26, SOFT = 0xFF2A2637, GLASS = 0xE61D1A26, ACCENT = 0xFFB69CFF, TEXT = 0xFFF2EFF8, SUB = 0xFF9B95AC, BAD = 0xFFFF8F8F;
    static final int SETUP = 0, WORKING = 1, DONE = 2;
    static volatile boolean saving;
    static boolean front;          // 화면이 앞에 떠 있는지
    static final List<Uri> first = new ArrayList<>(), left = new ArrayList<>(), second = new ArrayList<>();   // 1명·이어 붙이기, CV 왼쪽, CV 오른쪽
    static boolean merge;          // 음원 1명에서 여러 파일을 하나로 합칠지(조각 파일)
    static Work.Job viewed; static File viewFile; static String shown = ""; int seen;
    static boolean join, fast, level, duo, dictate, split, showResult, wasSample, wasBench, details; static int tab;
    static File[] viewFiles;          // 지금 보는 결과의 모든 파일(나눠 저장, 받아쓰기)
    static String exporting = "";     // 내보낼 프리셋 글

    final Handler ui = new Handler(Looper.getMainLooper());
    final Runnable tick = new Runnable() { public void run() { update(); ui.postDelayed(this, 500); } };
    ScrollView page; String shownAt = "";          // 탭·화면이 바뀌었는지 보는 값
    LinearLayout body, bar, nav; int screen = -1;
    TextView stage, clock, cores; SeekBar seek; Button play; Ui.Wave wave;
    Uri playing; SeekBar libSeek; TextView libTime; ImageView libPlay;          // 보관함에서 듣는 음원
    Ui.Tabs menu; Ui.Ring ring; Ui.LogView logView; Work.Job running;          // 진행 탭에 그려 둔 것
    LinearLayout mini; TextView miniName; ImageView miniPlay;                   // 아래쪽 작은 재생 막대
    static int lastMode; static boolean logBig, doneLog; static Work.Job logOpen;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        Lang.load(this);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);          // 앱을 보고 있는 동안 화면이 꺼지지 않게
        goTo(getIntent());
        split = getSharedPreferences("ui", MODE_PRIVATE).getBoolean("split", false);
        FrameLayout back = new FrameLayout(this); back.addView(new Ui.Blobs(this), -1, -1);
        LinearLayout root = column(); back.addView(root, -1, -1);
        header(root);
        ScrollView sv = new ScrollView(this); page = sv; body = column(); body.setPadding(dp(14), 0, dp(14), dp(20)); sv.addView(body);
        root.addView(sv, new LinearLayout.LayoutParams(-1, 0, 1));
        miniBar(root);
        bar = row(); bar.setPadding(dp(11), dp(6), dp(11), dp(10)); root.addView(bar);     // 주요 버튼은 항상 아래에 고정
        menu = new Ui.Tabs(this, new String[]{"만들기", "진행", "보관함", "앱 관리"}, new int[]{Ui.MAKE, Ui.ACTIVITY, Ui.FOLDER, Ui.GRID}, true, i -> { tab = i; render(); });
        menu.setBackgroundColor(0xF21D1A26); menu.badgeAt = 1; menu.set(tab); nav = menu; root.addView(nav);
        setContentView(back);
        if (!Updater.checked && getSharedPreferences("ui", MODE_PRIVATE).getBoolean("update", true)) { Updater.checked = true; Updater.check(this, false); }
        SharedPreferences p = getSharedPreferences("ui", MODE_PRIVATE);
        if (!unrestricted() && !p.getBoolean("asked", false)) {          // 처음 한 번만 안내
            p.edit().putBoolean("asked", true).apply();
            new android.app.AlertDialog.Builder(this).setTitle(Lang.t("백그라운드 실행 허용"))
                .setMessage(Lang.t("긴 음원을 처리하는 동안 폰이 앱을 멈추지 않도록 배터리 제한을 해제해 주세요."))
                .setPositiveButton(Lang.t("허용하기"), (d, w) -> askBattery()).setNegativeButton(Lang.t("나중에"), null).show();
        }
        if (Build.VERSION.SDK_INT >= 33) requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 9);
    }
    void header(LinearLayout root) {
        LinearLayout head = row(); head.setPadding(dp(16), dp(12), dp(12), dp(8)); head.setGravity(Gravity.CENTER_VERTICAL);
        head.addView(new Ui.Logo(this), dp(36), dp(36));
        LinearLayout names = column(); names.setPadding(dp(10), 0, 0, 0); head.addView(names, new LinearLayout.LayoutParams(0, -2, 1));
        TextView title = text(names, "ASMR Binaural Editor", 17, TEXT); title.setTypeface(Typeface.DEFAULT_BOLD); title.setSingleLine(true);
        title.getPaint().setShader(new android.graphics.LinearGradient(0, 0, dp(200), 0, TEXT, ACCENT, android.graphics.Shader.TileMode.CLAMP));
        text(names, "좌우 귀 음원 편집", 11, SUB);
        TextView gear = new TextView(this); gear.setText(Lang.t("세부 설정")); gear.setTextSize(12); gear.setTextColor(TEXT); gear.setGravity(Gravity.CENTER_VERTICAL);
        gear.setCompoundDrawablesWithIntrinsicBounds(new Ui.Icon(this, Ui.SLIDERS, ACCENT, 16), null, null, null); gear.setCompoundDrawablePadding(dp(6));
        gear.setBackground(Ui.ripple(Ui.box(this, GLASS, 18, Ui.LINE))); gear.setPadding(dp(12), dp(9), dp(14), dp(9));
        gear.setOnClickListener(v -> startActivity(new Intent(this, Options.class))); Ui.press(gear);
        head.addView(gear);
        root.addView(head);
    }
    void miniBar(LinearLayout root) {          // 다른 탭에서도 듣던 음원을 멈추거나 닫을 수 있게
        mini = row(); mini.setGravity(Gravity.CENTER_VERTICAL); mini.setPadding(dp(8), dp(4), dp(8), dp(4));
        mini.setBackground(Ui.box(this, 0xF22A2637, 16, Ui.LINE)); mini.setVisibility(View.GONE);
        miniPlay = round(Ui.PLAY, false); miniPlay.setContentDescription(Lang.t("재생 또는 일시정지")); miniPlay.setOnClickListener(v -> { Playback.toggle(); update(); });
        mini.addView(miniPlay, dp(38), dp(38));
        miniName = text(mini, "", 13, TEXT); miniName.setSingleLine(true); miniName.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE);
        miniName.setPadding(dp(10), dp(8), dp(8), dp(8)); miniName.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
        miniName.setOnClickListener(v -> { showResult = false; tab = 2; render(); });
        ImageView x = Ui.icon(this, Ui.CROSS, SUB, 16); x.setPadding(dp(9), dp(9), dp(9), dp(9)); x.setContentDescription(Lang.t("재생 닫기"));
        x.setOnClickListener(v -> { stop(); render(); }); mini.addView(x, dp(38), dp(38));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.setMargins(dp(14), dp(4), dp(14), 0); root.addView(mini, p);
    }
    void live() {          // 탭의 작업 수, 작은 재생 막대
        int n = 0; for (Work.Job j : Work.jobs) if (j.state != 2) n++;
        if (menu.badge != n || menu.pulse != Work.busy) { menu.badge = n; menu.pulse = Work.busy; menu.invalidate(); }
        boolean show = screen == SETUP && tab != 2 && Playback.player != null;
        mini.setVisibility(show ? View.VISIBLE : View.GONE);
        if (show) {
            if (!Playback.title.contentEquals(miniName.getText())) miniName.setText(Lang.t(Playback.title));
            glyph(miniPlay, Playback.playing() ? Ui.PAUSE : Ui.PLAY);
        }
    }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); goTo(i); }
    void goTo(Intent i) { if ("queue".equals(i.getAction())) { tab = 1; showResult = false; screen = -1; } else shared(i); }
    @SuppressWarnings("deprecation")
    void shared(Intent i) {          // 다른 앱에서 '공유'로 보낸 음원을 '만들기'에 고른 상태로
        boolean one = Intent.ACTION_SEND.equals(i.getAction());
        if (!one && !Intent.ACTION_SEND_MULTIPLE.equals(i.getAction()) || (i.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return;
        List<Uri> got = new ArrayList<>();
        if (one) got.add(i.getParcelableExtra(Intent.EXTRA_STREAM));
        else { ArrayList<Uri> all = i.getParcelableArrayListExtra(Intent.EXTRA_STREAM); if (all != null) got.addAll(all); }
        got.removeIf(u -> u == null || !"content".equals(u.getScheme()));          // 앱 안의 파일 경로는 받지 않음
        i.setAction(null);          // 화면이 다시 만들어질 때 또 넣지 않게
        if (got.isEmpty()) return;
        got.sort(Comparator.comparing((Uri u) -> Work.order(name(u))));
        first.clear(); first.addAll(got); duo = false; tab = 0; showResult = false; screen = -1;
    }
    @Override protected void onResume() {
        super.onResume();
        Work.offer(this);
        front = true;
        if (Updater.pending != null) {          // 뒤에 있을 때 받아 둔 업데이트 설치
            Intent ask = Updater.pending; Updater.pending = null;
            getSystemService(android.app.NotificationManager.class).cancel(3); startActivity(ask);
        }
        if (!Work.busy && Work.result == null) {          // 앱이 꺼졌다 켜져도 지난 결과를 열 수 있게
            String last = getSharedPreferences("work", MODE_PRIVATE).getString("result", null);
            if (last != null && new File(last).exists()) Work.result = new File(last);
        }
        render(); ui.post(tick);
    }
    @Override protected void onPause() { front = false; ui.removeCallbacks(tick); super.onPause(); }

    // ───── 화면 그리기 ─────
    @Override public void onBackPressed() {      // 완료 화면에서 뒤로 가기는 앱 종료가 아니라 처음 화면으로
        if (screen == DONE) { showResult = false; render(); } else if (screen == SETUP && tab != 0) { tab = 0; render(); } else super.onBackPressed();
    }
    int now() { return showResult ? DONE : SETUP; }
    void render() {
        Work.persist(this);
        screen = now(); seen = Work.version; ring = null; logView = null; running = null; wave = null; libSeek = null; body.removeAllViews(); bar.removeAllViews();
        nav.setVisibility(screen == SETUP ? View.VISIBLE : View.GONE);
        menu.select(tab);
        bar.setVisibility(screen != SETUP || tab == 0 ? View.VISIBLE : View.GONE);
        if (screen == DONE) done(); else if (tab == 0) setup(); else if (tab == 1) queue(); else if (tab == 2) library(); else manage();
        String here = screen + ":" + tab;
        if (!here.equals(shownAt)) { shownAt = here; page.scrollTo(0, 0); Ui.enter(body); }
        update();
    }
    void setup() {
        int mode = duo ? 1 : join ? 2 : dictate ? 3 : 0;
        Ui.Tabs modes = new Ui.Tabs(this, new String[]{"음원 1명", "CV 2명", "이어 붙이기", "받아쓰기"}, new int[]{Ui.PERSON, Ui.PEOPLE, Ui.LINK, Ui.WORDS}, false,
            i -> { duo = i == 1; join = i == 2; dictate = i == 3; render(); });
        modes.setBackground(Ui.box(this, GLASS, 17, Ui.LINE));
        body.addView(modes, -1, -2); modes.set(lastMode); modes.select(mode); lastMode = mode;
        String[] about = {"음원 하나에서 왼쪽·오른쪽 장면을 겹쳐 양쪽 귀에서 들리게 만듭니다.", "CV 두 명의 음원을 왼쪽 귀와 오른쪽 귀에 나눠 담습니다.",
            "여러 조각을 번호 순서대로 한 파일로 붙입니다.", "음원의 말을 글(.txt)과 자막(.srt)으로 받아 적습니다."};
        TextView said = text(body, about[mode], 12, SUB); said.setPadding(dp(6), dp(8), dp(6), 0);
        step("1. 음원 고르기");
        if (dictate) {
            fileCard("받아쓸 음원", first, 1);
            tip(body, Ui.BULB, "글에는 시각과 좌우가 붙습니다. 작은 속삭임은 틀릴 수 있습니다. 일본어·한국어·영어·중국어를 알아듣습니다.", ACCENT);
            modelNote();
            action(first.size() > 1 ? first.size() + "개 대기열에 넣기" : Work.busy ? "대기열에 추가" : "받아쓰기", true, !first.isEmpty(), v -> start(false));
            return;
        }
        if (join) {
            fileCard("이어 붙일 음원 (2개 이상)", first, 1);
            step("2. 붙이는 방법");
            LinearLayout c = card();
            option(c, "빠른 붙이기 (다시 압축 안 함)", fast, on -> fast = on);
            text(c, "훨씬 빠르지만 형식이 서로 같은 파일만 됩니다.", 11, SUB);
            option(c, "음량 맞추기 (빠른 붙이기에선 제외)", level, on -> level = on);
            action(Work.busy ? "대기열에 추가" : "이어 붙이기", true, first.size() > 1, v -> start(false));
            return;
        }
        fileCard(duo ? "왼쪽 음원" : "음원", duo ? left : first, duo ? 4 : 1);
        if (duo) fileCard("오른쪽 음원", second, 2);
        else if (first.size() > 1) option(card(), "조각 파일 합치기 (끄면 파일마다 따로 만듦)", merge, on -> { merge = on; render(); });
        modelNote();
        step("2. 프리셋");
        presets();
        LinearLayout c = card();
        option(c, "약 20분씩 나눠 저장", split, on -> { split = on; getSharedPreferences("ui", MODE_PRIVATE).edit().putBoolean("split", on).apply(); });
        text(c, "긴 음원을 1부·2부… 여러 파일로 저장합니다.", 11, SUB);
        tip(body, Ui.BULB, "처음 쓰는 음원이면 '앱 관리 > 2분 샘플'로 먼저 들어 보세요.", ACCENT);
        boolean ready = duo ? !left.isEmpty() && !second.isEmpty() : !first.isEmpty();
        int each = !duo && !merge ? first.size() : 1;
        action(each > 1 ? each + "개 대기열에 넣기" : Work.busy ? "대기열에 추가" : "전체 만들기", true, ready, v -> start(false));
    }
    void modelNote() {
        if (Models.missing(new File(getFilesDir(), "models")) > 0) tip(body, Ui.BELL, "처음 작업할 때 음성 인식 모델(약 210MB)을 한 번 받습니다. 와이파이를 권장합니다.", Ui.ORANGE);
    }
    Switch option(LinearLayout box, String label, boolean on, java.util.function.Consumer<Boolean> set) {
        Switch w = new Switch(this); w.setText(Lang.t(label)); w.setTextColor(TEXT); w.setTextSize(14); w.setChecked(on); w.setMinHeight(dp(44));
        tint(w);
        w.setOnCheckedChangeListener((x, v) -> set.accept(v)); box.addView(w, -1, -2); return w;
    }
    void tint(Switch w) {
        int[][] states = {{android.R.attr.state_checked}, {}};
        w.setThumbTintList(new ColorStateList(states, new int[]{ACCENT, 0xFFCFC9E0}));
        w.setTrackTintList(new ColorStateList(states, new int[]{0x88B69CFF, 0x44FFFFFF}));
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
                    boolean here = Playback.is(u.toString()); if (here) playing = u;
                    LinearLayout top = row(); top.setGravity(Gravity.CENTER_VERTICAL); c.addView(top);
                    ImageView b = round(here && Playback.playing() ? Ui.PAUSE : Ui.PLAY, here); b.setContentDescription(Lang.t(file + " 재생 또는 일시정지"));
                    b.setOnClickListener(v -> listen(u)); top.addView(b, dp(44), dp(44));
                    LinearLayout mid = column(); mid.setPadding(dp(12), 0, 0, 0); top.addView(mid, new LinearLayout.LayoutParams(0, -2, 1));
                    clip(text(mid, file, 14, TEXT), 2);
                    text(mid, size(q.getLong(2)) + (here ? " · 선택됨" : ""), 11, here ? ACCENT : SUB);
                    if (here) {
                        libPlay = b; libSeek = seekBar(c); libSeek.setMax(Playback.player.getDuration()); libSeek.setProgress(Playback.player.getCurrentPosition());
                        libTime = text(c, time(Playback.player.getCurrentPosition()) + " / " + time(Playback.player.getDuration()), 12, SUB); libTime.setGravity(Gravity.END);
                        skips(c);
                    }
                    LinearLayout r = row(); c.addView(r);
                    chip(r, "다른 앱", false, 1, v -> { if (here) Playback.pause(); open(new Intent(Intent.ACTION_VIEW).setDataAndType(u, mime(file))); });
                    chip(r, "공유", false, 1, v -> open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("audio/*")
                        .putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), Lang.t("공유"))));
                    chip(r, "이름 변경", false, 1, v -> rename(u, file));
                    chip(r, "삭제", false, 1, v -> confirm(file + "\n이 파일을 지울까요?", () -> { if (Playback.is(u.toString())) stop(); getContentResolver().delete(u, null, null); }));
                }
            } catch (Exception e) { text(body, "목록을 읽지 못했습니다: " + e.getMessage(), 13, SUB); }
        }
        if (n == 0) empty(Ui.FOLDER, "아직 만든 음원이 없습니다.", "만든 음원은 여기에 자동으로 모입니다.");
        else tip(body, Ui.BULB, "화면이나 탭을 옮겨도 계속 재생됩니다. 최근 앱에서 밀어 없애면 꺼집니다.", ACCENT);
        words();
    }
    void words() {          // 받아쓰기로 저장한 글·자막
        if (Build.VERSION.SDK_INT < 29) return;
        Uri base = android.provider.MediaStore.Downloads.getContentUri(android.provider.MediaStore.VOLUME_EXTERNAL_PRIMARY);
        try (android.database.Cursor q = getContentResolver().query(base, new String[]{"_id", "_display_name"},
                "relative_path LIKE ?", new String[]{"Download/ASMR Binaural Editor%"}, "date_added DESC")) {
            if (q == null || q.getCount() == 0) return;
            step("받아쓴 글 · 다운로드/ASMR Binaural Editor");
            while (q.moveToNext()) {
                Uri u = ContentUris.withAppendedId(base, q.getLong(0)); String file = q.getString(1);
                LinearLayout c = card();
                text(c, file, 15, TEXT).setMaxLines(2);
                LinearLayout r = row(); c.addView(r);
                chip(r, "열기", false, 1, v -> open(new Intent(Intent.ACTION_VIEW).setDataAndType(u, "text/plain")));
                chip(r, "공유", false, 1, v -> open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), Lang.t("공유"))));
                chip(r, "삭제", false, 1, v -> confirm(file + "\n이 파일을 지울까요?", () -> getContentResolver().delete(u, null, null)));
            }
        } catch (Exception e) { text(body, "받아쓴 글 목록을 읽지 못했습니다: " + e.getMessage(), 13, SUB); }
    }
    void skips(LinearLayout box) {
        LinearLayout r = row(); box.addView(r);
        String[] label = {"−1분", "−10초", "+10초", "+1분"}; int[] by = {-60000, -10000, 10000, 60000};
        for (int i = 0; i < 4; i++) {
            final int ms = by[i];
            chip(r, label[i], false, 1, v -> {
                if (screen == DONE && !Playback.is(viewFile.getPath())) toast("먼저 재생을 눌러 주세요."); else { Playback.skip(ms); update(); }
            });
        }
        LinearLayout two = row(); box.addView(two);
        chip(two, Playback.loop ? "반복 재생 켬" : "반복 재생 끔", Playback.loop, 1, v -> { Playback.repeat(); render(); });
        chip(two, Playback.sleepMin == 0 ? "취침 타이머 끔" : Playback.sleepMin + "분 뒤 멈춤", Playback.sleepMin > 0, 1, v -> { Playback.timer(); render(); });
    }
    void rename(Uri u, String file) {
        int dot = file.lastIndexOf('.'); String ext = dot < 0 ? "" : file.substring(dot);
        android.widget.EditText e = new android.widget.EditText(this); e.setText(file.substring(0, file.length() - ext.length())); e.setSingleLine(true);
        new android.app.AlertDialog.Builder(this).setTitle(Lang.t("이름 바꾸기")).setView(e).setNegativeButton(Lang.t("취소"), null).setPositiveButton(Lang.t("바꾸기"), (d, w) -> {
            String to = e.getText().toString().trim().replace('/', '_');
            if (to.isEmpty()) return;
            android.content.ContentValues v = new android.content.ContentValues(); v.put(android.provider.MediaStore.MediaColumns.DISPLAY_NAME, to + ext);
            try { getContentResolver().update(u, v, null, null); } catch (Exception x) { toast("이름을 바꾸지 못했습니다: " + x.getMessage()); }
            render();
        }).show();
    }
    void listen(Uri u) {          // 같은 음원이면 재생·일시정지, 다른 음원이면 바꿔 틂
        if (Playback.is(u.toString())) { Playback.toggle(); update(); return; }
        try { Playback.load(this, u, u.toString(), name(u), 0); playing = u; }
        catch (Exception e) { toast("재생하지 못했습니다: " + e.getMessage()); }
        render();
    }
    SeekBar seekBar(LinearLayout box) {          // 끌면 그 위치로 이동
        SeekBar s = new SeekBar(this); s.setProgressTintList(ColorStateList.valueOf(ACCENT)); s.setThumbTintList(ColorStateList.valueOf(ACCENT));
        box.addView(s, -1, dp(40));
        s.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar x, int at, boolean user) { if (user) Playback.seek(at); }
            public void onStartTrackingTouch(SeekBar x) {} public void onStopTrackingTouch(SeekBar x) {}
        });
        return s;
    }
    void manage() {
        step("사용 방법");
        LinearLayout c = card();
        String[] how = {"'만들기'에서 음원과 프리셋을 고르고 '전체 만들기'를 누릅니다.", "'진행'에서 진행률과 로그를 봅니다. 여러 개를 넣으면 차례대로 처리합니다.",
            "결과는 '보관함'과 Music 폴더에 자동 저장됩니다.", "마음에 안 드는 곳은 완료 화면의 '검토하고 다시 만들기'에서 고칩니다."};
        for (int i = 0; i < how.length; i++) {
            LinearLayout r = row(); r.setPadding(0, dp(4), 0, dp(4)); c.addView(r);
            TextView n = text(r, "" + (i + 1), 11, BG); n.setTypeface(Typeface.DEFAULT_BOLD); n.setGravity(Gravity.CENTER);
            n.setBackground(Ui.gradient(this, ACCENT, Ui.PINK, 10)); n.setLayoutParams(new LinearLayout.LayoutParams(dp(20), dp(20)));
            TextView t = text(r, how[i], 13, TEXT); t.setPadding(dp(10), 0, 0, 0);
        }
        step("알림과 백그라운드");
        c = card();
        entry(c, unrestricted() ? Ui.CHECK : Ui.BOLT, unrestricted() ? Ui.GOOD : Ui.ORANGE, unrestricted() ? "배터리 제한 해제됨" : "배터리 제한 해제하기",
            unrestricted() ? "화면을 꺼도 처리가 이어집니다." : "해제하지 않으면 긴 작업이 중간에 멈출 수 있습니다.", v -> askBattery());
        option(c, "완료되면 알람 소리", getSharedPreferences("ui", MODE_PRIVATE).getBoolean("alarm", true),
            on -> getSharedPreferences("ui", MODE_PRIVATE).edit().putBoolean("alarm", on).apply());
        entry(c, Ui.BELL, ACCENT, "알림 · 알람 소리 바꾸기", "폰의 알림 설정을 엽니다.", v -> open(new Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName())));
        step("미리 들어 보기");
        entry(card(), Ui.PLAY, ACCENT, "선택한 음원으로 2분 샘플 만들기", "전체를 만들기 전에 프리셋이 맞는지 확인합니다.", v -> {
            if (join || dictate || (duo ? left.isEmpty() || second.isEmpty() : first.isEmpty())) toast("'만들기'에서 음원을 먼저 고르세요."); else start(true); });
        entry(card(), Ui.FOLDER, Ui.BLUE, "긴 음원 나누기 (14분씩)", "'만들기'에서 고른 음원을 m4a 256k 조각으로 나눠 저장합니다.", v -> {
            if (join || dictate || duo || first.isEmpty()) { toast("'만들기'의 '음원 1명'에서 음원을 먼저 고르세요."); return; }
            for (Uri u : first) {
                Intent go = new Intent(this, Work.class).putExtra("cut", true).putExtra("title", "나누기 · " + name(u)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                go.setClipData(ClipData.newRawUri("audio", u)); if (!resend(go)) break;
            }
            showResult = false; tab = 1; render(); });
        step("판정 학습");
        c = card();
        File[] mineModels = new File(getFilesDir(), "learned").listFiles(File::isFile);
        boolean imported = mineModels != null && mineModels.length > 0;
        if (imported) { StringBuilder s = new StringBuilder("가져온 학습 파일 사용 중:"); for (File f : mineModels) s.append("\n· ").append(f.getName()); text(c, s.toString(), 13, TEXT); }
        else text(c, "앱에 든 판정을 사용 중입니다. PC판에서 학습했다면 app 폴더의 wave_model.npz, ear_model.npz, learned.json 을 폰으로 옮겨 가져올 수 있습니다.", 12, SUB);
        entry(c, Ui.BULB, Ui.PINK, "새 음원으로 학습 문제 만들기", "'만들기'에서 고른 음원을 분석해 물어볼 구간을 만듭니다. 음원은 저장하지 않습니다.", v -> {
            if (join || dictate || duo || first.isEmpty()) { toast("'만들기'의 '음원 1명'에서 음원을 먼저 고르세요."); return; }
            List<Uri> all = merge ? new ArrayList<>(first) : Collections.singletonList(first.get(0));
            ClipData clip = ClipData.newRawUri("audio", all.get(0));
            for (int i = 1; i < all.size(); i++) clip.addItem(new ClipData.Item(all.get(i)));
            Intent go = new Intent(this, Work.class).putExtra("settings", settings()).putExtra("ask", true)
                .putExtra("title", name(all.get(0)) + " · 학습 문제").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            go.setClipData(clip); resend(go); render(); });
        File quiz = new File(getFilesDir(), "quiz");
        if (new File(quiz, "review.json").exists()) link(c, "새 음원 학습 문제 풀기", v -> { Playback.pause(); Learn.open(this, quiz); });
        int solved = Learn.answers(this).length();
        if (solved > 0) link(c, "학습 답 " + solved + "개 내보내기 (PC용)", v -> {
            exporting = Learn.export(this);
            startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/json")
                .putExtra(Intent.EXTRA_TITLE, "phone_answers.json"), 5);
        });
        if (solved > 0) link(c, "학습 답 모두 지우기", v -> confirm("폰에 모은 학습 답을 지울까요?", () -> Learn.store(this).delete()));
        if (solved > 0) link(c, "폰에서 학습 (답 " + solved + "개)", v -> {
            if (Work.busy) { toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
            startForegroundService(new Intent(this, Work.class).putExtra("learn", Learn.export(this)).putExtra("title", "판정 학습"));
            showResult = false; tab = 1; render(); });
        link(c, "PC에서 학습한 판정 가져오기", v -> {
            if (Work.busy) { toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), 7);
        });
        if (imported) link(c, "앱에 든 판정으로 되돌리기", v -> {
            if (Work.busy) { toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
            confirm("가져온 학습 파일을 지울까요?", () -> wipe(new File(getFilesDir(), "learned")));
        });
        step("저장 공간");
        c = card();
        long taken = used(getCacheDir()), free = getCacheDir().getUsableSpace(), whole = Math.max(1, getCacheDir().getTotalSpace());
        text(c, "임시 파일 " + size(taken) + " · 남은 공간 " + size(free), 13, TEXT);
        ProgressBar gauge = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        gauge.setProgressTintList(ColorStateList.valueOf(ACCENT)); gauge.setProgress((int) ((whole - free) * 100 / whole)); c.addView(gauge, -1, dp(14));
        link(c, "임시 파일(캐시) 삭제", v -> { if (Work.busy) toast("작업이 끝난 뒤에 지울 수 있습니다."); else confirm("캐시를 지울까요?\n자동 저장한 음원은 남고, 샘플과 '지난 결과'는 지워집니다.", () -> {
            stop(); wipe(getCacheDir()); Work.result = null; getSharedPreferences("work", MODE_PRIVATE).edit().clear().apply();
        }); });
        step("앱");
        c = card();
        link(c, "이 폰에 맞게 속도 최적화 (1~2분)", v -> {
            if (Work.busy) { toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
            tab = 1;
            startForegroundService(new Intent(this, Work.class).setAction("bench")); render();
        });
        if (Work.result != null) link(c, "지난 결과 열기", v -> {
            showResult = true; wasSample = wasBench = false; shown = ""; viewed = null; viewFile = Work.result; viewFiles = null;
            String parts = getSharedPreferences("work", MODE_PRIVATE).getString("parts", "");
            if (!parts.isEmpty()) { String[] p = parts.split("\n"); viewFiles = new File[p.length]; for (int i = 0; i < p.length; i++) viewFiles[i] = new File(p[i]); }
            render();
        });
        link(c, "업데이트 확인", v -> Updater.check(this, true));
        link(c, "언어: " + Lang.NAMES[Math.max(0, Arrays.asList(Lang.CODES).indexOf(Lang.choice(this)))], v -> {
            String[] names = Lang.NAMES.clone(); names[0] = Lang.t(names[0]);
            new android.app.AlertDialog.Builder(this).setTitle(Lang.t("언어")).setItems(names, (d, w) -> {
                getSharedPreferences("ui", MODE_PRIVATE).edit().putString("lang", Lang.CODES[w]).apply(); recreate(); }).show(); });
        option(c, "앱을 켤 때 새 버전 확인", getSharedPreferences("ui", MODE_PRIVATE).getBoolean("update", true),
            on -> getSharedPreferences("ui", MODE_PRIVATE).edit().putBoolean("update", on).apply());
        try { text(c, "버전 " + getPackageManager().getPackageInfo(getPackageName(), 0).versionName, 12, SUB); } catch (Exception e) {}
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
        new android.app.AlertDialog.Builder(this).setMessage(Lang.t(message)).setNegativeButton(Lang.t("취소"), null)
            .setPositiveButton(Lang.t("삭제"), (d, w) -> { yes.run(); render(); }).show();
    }
    static long used(File f) {
        File[] l = f.listFiles();
        if (l == null) return f.length();
        long sum = 0; for (File x : l) if (!java.nio.file.Files.isSymbolicLink(x.toPath())) sum += used(x); return sum;
    }
    static String size(long b) { return b >= 1e9 ? String.format(Locale.US, "%.1fGB", b / 1e9) : String.format(Locale.US, "%.1fMB", b / 1e6); }
    void fileCard(String title, List<Uri> list, int req) {
        int color = req == 4 ? Ui.BLUE : req == 2 ? Ui.ORANGE : ACCENT;          // 왼쪽 파랑, 오른쪽 주황(장면 지도와 같음)
        LinearLayout c = card();
        if (list.isEmpty()) {
            android.graphics.drawable.GradientDrawable g = Ui.box(this, GLASS, 18, 0);
            g.setStroke(dp(1), Ui.alpha(color, 150), dp(6), dp(4)); c.setBackground(Ui.ripple(g));
        }
        LinearLayout top = row(); top.setGravity(Gravity.CENTER_VERTICAL); c.addView(top);
        ImageView i0 = Ui.icon(this, list.isEmpty() ? Ui.PLUS : Ui.FILE, color, 20); i0.setScaleType(ImageView.ScaleType.CENTER);
        i0.setBackground(Ui.box(this, Ui.alpha(color, 38), 14, 0)); top.addView(i0, dp(44), dp(44));
        LinearLayout mid = column(); mid.setPadding(dp(12), 0, 0, 0); top.addView(mid, new LinearLayout.LayoutParams(0, -2, 1));
        TextView head = text(mid, list.isEmpty() ? title + " 선택" : title + " · " + list.size() + "개", 15, TEXT); head.setTypeface(Typeface.DEFAULT_BOLD);
        text(mid, list.isEmpty() ? (req == 1 ? "길게 눌러 여러 개를 고를 수 있어요" : "파일 하나만 고릅니다") : "눌러서 다시 고르기", 11, SUB);
        for (int i = 0; i < Math.min(5, list.size()); i++) {
            TextView t = text(c, (i + 1) + ". " + name(list.get(i)), 12, TEXT);
            t.setSingleLine(true); t.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE); t.setPadding(0, dp(i == 0 ? 10 : 4), 0, 0);
        }
        if (list.size() > 5) text(c, "외 " + (list.size() - 5) + "개", 11, SUB);
        if (!list.isEmpty()) {
            LinearLayout r = row(); c.addView(r);
            if (req == 1) chip(r, "＋ 더 넣기", false, 1, v -> pick(8, true));
            if (list.size() > 1) chip(r, "순서·빼기", false, 1, v -> reorder(list));
            chip(r, "비우기", false, 1, v -> { list.clear(); render(); });
        }
        c.setOnClickListener(v -> pick(req, req == 1)); Ui.press(c);
    }
    void pick(int req, boolean many) {
        startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, many), req);
    }
    void reorder(List<Uri> list) {          // ▲▼ 로 조각 순서를 바꿈
        LinearLayout box = column(); box.setPadding(dp(16), dp(8), dp(12), dp(8));
        Runnable[] draw = new Runnable[1];
        draw[0] = () -> {
            box.removeAllViews();
            for (int i = 0; i < list.size(); i++) {
                final int at = i;
                LinearLayout r = row(); r.setGravity(Gravity.CENTER_VERTICAL); box.addView(r);
                TextView t = text(r, (i + 1) + ". " + name(list.get(i)), 13, TEXT);
                t.setMaxLines(3); t.setEllipsize(android.text.TextUtils.TruncateAt.END);
                t.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
                for (int step : new int[]{-1, 1}) {
                    int to = at + step;
                    Button b = make(step < 0 ? "▲" : "▼", false, v -> { Collections.swap(list, at, to); draw[0].run(); });
                    b.setMinWidth(0); b.setMinimumWidth(0); b.setEnabled(to >= 0 && to < list.size()); b.setAlpha(b.isEnabled() ? 1f : 0.3f);
                    LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(48), dp(46)); p.setMargins(dp(4), dp(4), 0, 0); r.addView(b, p);
                }
                Button out = make("✕", false, v -> { list.remove(at); draw[0].run(); });
                out.setMinWidth(0); out.setMinimumWidth(0); out.setContentDescription(Lang.t("빼기"));
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(48), dp(46)); p.setMargins(dp(4), dp(4), 0, 0); r.addView(out, p);
            }
        };
        draw[0].run();
        ScrollView sv = new ScrollView(this); sv.addView(box);
        new android.app.AlertDialog.Builder(this).setTitle(Lang.t("순서 바꾸기 · 빼기")).setView(sv).setPositiveButton(Lang.t("완료"), null)
            .setNeutralButton(Lang.t("이름 순으로"), (d, w) -> list.sort(Comparator.comparing((Uri u) -> Work.order(name(u)))))
            .setOnDismissListener(d -> render()).show();
    }
    void presets() {
        try {
            JSONObject schema = new JSONObject(Python.getInstance().getModule("settings").callAttr("schema", settings()).toString());
            String picked = schema.getString("preset"); JSONArray all = schema.getJSONArray("presets");
            boolean custom = schema.getJSONObject("values").length() > 0;      // 프리셋과 다른 값이 있으면 커스텀
            SharedPreferences sp = getSharedPreferences(Options.PREFS, MODE_PRIVATE);
            LinearLayout box = card();
            Ui.Flow flow = new Ui.Flow(this); box.addView(flow, -1, -2);
            String note = "";
            for (int i = 0; i < all.length(); i++) {
                JSONObject p = all.getJSONObject(i); String n = p.getString("name"); boolean on = n.equals(picked);
                if (on) note = p.optString("note");
                pill(flow, n, on && !custom, v -> {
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
                pill(flow, "커스텀", custom, v -> {
                    if (!custom) try {          // 지금 고른 저장 형식·비트레이트는 그대로 둠
                        sp.edit().putString(Options.KEY, new JSONObject(saved).put("format", schema.getString("format")).put("kbps", schema.getString("kbps")).toString()).apply();
                    } catch (JSONException e) { toast(e.getMessage()); }
                    render();
                });
            }
            if (custom) note = "직접 바꾼 설정을 사용합니다.";
            JSONObject mine = mine();
            for (java.util.Iterator<String> k = mine.keys(); k.hasNext(); ) {
                final String n = k.next(), value = mine.getString(n);
                boolean using = same(value, settings());
                if (using) note = "내 프리셋 '" + n + "'을(를) 사용합니다.";
                Button b = pill(flow, "★ " + n, using, v -> {
                    try { sp.edit().putString(Options.KEY, new JSONObject(value).put("format", schema.getString("format")).put("kbps", schema.getString("kbps")).toString()).apply(); }
                    catch (JSONException e) { toast(e.getMessage()); }
                    render();
                });
                b.setOnLongClickListener(v -> {
                    v.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
                    confirm("내 프리셋 '" + n + "'을(를) 지울까요?", () -> { JSONObject left = mine(); left.remove(n); sp.edit().putString("mine", left.toString()).apply(); render(); });
                    return true;
                });
            }
            TextView about = text(box, note, 12, TEXT); about.setPadding(0, dp(10), 0, 0);
            text(box, "저장 형식: " + schema.getString("format") + " (세부 설정에서 변경)", 11, SUB);
            if (mine.length() > 0) tip(box, Ui.BULB, "★ 내 프리셋은 길게 누르면 지울 수 있어요.", Ui.PINK);
            else tip(box, Ui.BULB, "세부 설정에서 값을 바꾸면 '커스텀'이 됩니다. 내 프리셋(★)으로 저장해 두면 길게 눌러 지울 수 있어요.", Ui.PINK);
            if (custom) link(box, "＋ 지금 설정을 내 프리셋으로 저장", v -> savePreset());
            LinearLayout files = row(); box.addView(files);
            chip(files, "프리셋 가져오기", false, 1, v -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*"), 6));
            if (mine.length() > 0) chip(files, "내 프리셋 내보내기", false, 1, v -> exportPresets());
        } catch (Exception e) { text(body, "프리셋을 불러오지 못했습니다: " + e.getMessage(), 13, SUB); }
    }
    JSONObject mine() {
        try { return new JSONObject(getSharedPreferences(Options.PREFS, MODE_PRIVATE).getString("mine", "{}")); }
        catch (JSONException e) { return new JSONObject(); }
    }
    void exportPresets() {
        try { exporting = Python.getInstance().getModule("settings").callAttr("export_presets", mine().toString()).toString(); }
        catch (Exception e) { toast(plain(e)); return; }
        startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/json")
            .putExtra(Intent.EXTRA_TITLE, "presets.json"), 5);
    }
    void importPresets(Uri from) {
        try {
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            try (InputStream in = getContentResolver().openInputStream(from)) {
                byte[] block = new byte[1 << 14];
                for (int n; (n = in.read(block)) > 0; ) { b.write(block, 0, n); if (b.size() > 1 << 20) throw new IOException("프리셋 파일이 아닙니다."); }
            }
            JSONObject got = new JSONObject(Python.getInstance().getModule("settings").callAttr("import_presets", b.toString("UTF-8")).toString());
            JSONObject mine = mine();
            List<String> clash = new ArrayList<>();
            for (Iterator<String> k = got.keys(); k.hasNext(); ) { String n = k.next(); if (mine.has(n) && !same(mine.getString(n), got.getString(n))) clash.add(n); }
            if (clash.isEmpty()) { addPresets(got, clash, true); return; }
            new android.app.AlertDialog.Builder(this).setTitle(Lang.t("이름이 같은 프리셋"))
                .setMessage(Lang.t("값이 다른 프리셋이 있습니다. 덮어쓸까요?\n\n" + String.join("\n", clash)))
                .setPositiveButton(Lang.t("덮어쓰기"), (d, w) -> addPresets(got, clash, true))
                .setNegativeButton(Lang.t("새 이름만 넣기"), (d, w) -> addPresets(got, clash, false)).show();
        } catch (Exception e) { toast(plain(e)); }
    }
    void addPresets(JSONObject got, List<String> clash, boolean over) {
        try {
            JSONObject mine = mine(); int n = 0;
            for (Iterator<String> k = got.keys(); k.hasNext(); ) { String name = k.next(); if (over || !clash.contains(name)) { mine.put(name, got.getString(name)); n++; } }
            getSharedPreferences(Options.PREFS, MODE_PRIVATE).edit().putString("mine", mine.toString()).apply();
            toast("프리셋 " + n + "개를 가져왔습니다.");
        } catch (JSONException e) { toast(e.getMessage()); }
        render();
    }
    void importModels(List<Uri> from) {
        if (Work.busy) { toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
        File folder = new File(getFilesDir(), "learned"), temp = new File(getCacheDir(), "import.tmp");
        StringBuilder said = new StringBuilder();
        for (Uri u : from) {
            String file = name(u);
            try {
                copy(getContentResolver().openInputStream(u), new FileOutputStream(temp));
                said.append("가져옴: ").append(Python.getInstance().getModule("learn_files").callAttr("add", temp.getPath(), file, folder.getPath()).toString()).append('\n');
            } catch (Exception e) { said.append(plain(e)).append('\n'); }
            temp.delete();
        }
        toast(said.toString().trim()); render();
    }
    static String plain(Exception e) { return String.valueOf(e.getMessage()).replaceFirst("^(com\\.chaquo\\.python\\.PyException: )?ValueError: ", ""); }
    static boolean same(String a, String b) {          // 저장 형식은 빼고 프리셋과 고친 값만 비교
        try {
            JSONObject x = new JSONObject(a), y = new JSONObject(b), p = x.getJSONObject("values"), q = y.getJSONObject("values");
            if (!x.optString("preset").equals(y.optString("preset")) || p.length() != q.length()) return false;
            for (java.util.Iterator<String> k = p.keys(); k.hasNext(); ) { String key = k.next(); if (!q.has(key) || !Options.same(String.valueOf(p.get(key)), String.valueOf(q.get(key)))) return false; }
            return true;
        } catch (JSONException e) { return false; }
    }
    void savePreset() {
        android.widget.EditText name = new android.widget.EditText(this); name.setSingleLine(true); name.setHint(Lang.t("프리셋 이름"));
        new android.app.AlertDialog.Builder(this).setTitle(Lang.t("내 프리셋 저장")).setView(name).setNegativeButton(Lang.t("취소"), null)
            .setPositiveButton(Lang.t("저장"), (d, w) -> {
                String n = name.getText().toString().trim();
                if (n.isEmpty()) { toast("이름을 입력해 주세요."); return; }
                try { getSharedPreferences(Options.PREFS, MODE_PRIVATE).edit().putString("mine", mine().put(n, settings()).toString()).apply(); }
                catch (JSONException e) { toast(e.getMessage()); }
                render();
            }).show();
    }
    void maps(File folder) {          // 장면 지도
        File[] runs = folder.listFiles(File::isDirectory);
        if (runs == null) return;
        LinearLayout c = null;
        for (File run : runs) {
            File[] found = run.listFiles((d, n) -> n.endsWith("scenes.png"));
            if (found == null || run.getName().startsWith("_")) continue;
            for (File f : found) {
                android.graphics.Bitmap map = android.graphics.BitmapFactory.decodeFile(f.getPath());
                if (map == null) continue;
                if (c == null) { c = card(); text(c, "장면 지도 · 파랑 왼쪽, 주황 오른쪽, 회색 지움", 12, SUB); }
                String side = f.getName().replace("scenes.png", "").replace("_", "");
                if (!side.isEmpty()) text(c, side + " 음원", 13, SUB);
                android.widget.ImageView v = new android.widget.ImageView(this); v.setImageBitmap(map); v.setScaleType(android.widget.ImageView.ScaleType.FIT_XY);
                c.addView(v, -1, dp(44));
            }
        }
    }
    void normalJoin(Work.Job j) {
        if (resend(new Intent(j.in).putExtra("fast", false))) { Work.jobs.remove(j); Work.version++; }
        render();
    }
    void queue() {
        Work.Job run = Work.current;
        if (run != null) {
            running = run;
            tip(body, Ui.BOLT, "이 화면을 켜 두면 폰이 코어를 다 쓸 수 있어 더 빨라요. 화면을 끄거나 다른 앱으로 가도 계속 처리하지만 느려질 수 있어요.", Ui.ORANGE);
            if (!unrestricted()) { View t = tip(body, Ui.BELL, "배터리 제한이 걸려 있어 중간에 멈출 수 있어요. 눌러서 해제하세요.", BAD); t.setOnClickListener(v -> askBattery()); Ui.press(t); }
            LinearLayout c = card();
            clip(text(c, "진행 중 · " + run.title(), 13, SUB), 2);
            ring = new Ui.Ring(this); ring.paused = Work.paused; c.addView(ring, -1, dp(164));
            c.addView(new Ui.Wave(this, !Work.paused), -1, dp(34));
            stage = text(c, "", 14, TEXT); stage.setGravity(Gravity.CENTER); stage.setPadding(0, dp(10), 0, 0); stage.setTypeface(Typeface.DEFAULT_BOLD);
            LinearLayout two = row(); two.setGravity(Gravity.CENTER); two.setPadding(0, dp(6), 0, 0); c.addView(two);
            clock = badge(two, ACCENT); cores = badge(two, Ui.GOOD);
            LinearLayout act = row(); act.setPadding(0, dp(4), 0, 0); c.addView(act);
            if (!run.bench()) chip(act, Work.paused ? "▶ 계속" : "❚❚ 일시정지", Work.paused, 1,
                v -> startService(new Intent(this, Work.class).setAction(Work.paused ? "resume" : "pause")));
            chip(act, "작업 취소", false, 1, v -> new android.app.AlertDialog.Builder(this).setMessage(Lang.t("이 작업을 취소할까요? 만들던 내용은 지워집니다."))
                .setNegativeButton(Lang.t("계속 작업"), null).setPositiveButton(Lang.t("작업 취소"), (d, w) -> {
                    if (Work.current == run) { Work.cancelNow(); toast("취소하는 중…"); } }).show());
            ((TextView) act.getChildAt(act.getChildCount() - 1)).setTextColor(BAD);
            if (Work.paused) tip(c, Ui.BULB, "멈췄습니다. '계속'을 누르면 이어서 처리합니다.", ACCENT);
            step("진행 로그");
            logView = logBox(body, logBig ? 440 : 200);
            LinearLayout r = row(); body.addView(r);
            chip(r, logBig ? "작게 보기" : "크게 보기", false, 1, v -> { logBig = !logBig; render(); });
            chip(r, "복사", false, 1, v -> copyText(run.log()));
            chip(r, "공유", false, 1, v -> shareText(run.log()));
        }
        int waiting = 0;
        for (Work.Job j : Work.jobs) if (j.state == 0) {
            if (waiting++ == 0) step("대기열");
            LinearLayout c = card(); clip(text(c, waiting + ". " + j.title(), 14, TEXT), 2);
            LinearLayout r = row(); c.addView(r);
            chip(r, "대기열에서 빼기", false, 1, v -> { Work.jobs.remove(j); Work.version++; render(); });
            if (j.in.hasExtra("settings") && !j.in.getBooleanExtra("join", false) && !j.dictate()) chip(r, "지금 설정 적용", false, 1, v -> {
                if (j.in.getIntExtra("left", 0) > 0 && settings().contains("잡음 제거")) { toast("단일 음성 잡음 제거 프리셋은 CV 2명에 쓸 수 없습니다."); return; }
                j.in.putExtra("settings", settings()); toast("이 항목에 지금 설정을 적용했습니다."); });
            int first = 0;
            while (first < Work.jobs.size() && Work.jobs.get(first).state != 0) first++;
            final int top = first;
            if (Work.jobs.indexOf(j) > top) chip(r, "먼저 하기", false, 1, v -> { Work.jobs.remove(j); Work.jobs.add(Math.min(top, Work.jobs.size()), j); Work.version++; render(); });
        }
        int over = 0;
        for (Work.Job j : Work.jobs) if (j.state == 2) {
            if (over++ == 0) step("끝난 작업");
            boolean failed = j.message.startsWith("실패"), stopped = j.message.startsWith("취소");
            LinearLayout c = card();
            TextView s = text(c, failed ? "✕ 실패" : stopped ? "취소됨" : "✓ 완료", 12, failed ? BAD : stopped ? SUB : Ui.GOOD); s.setTypeface(Typeface.DEFAULT_BOLD);
            clip(text(c, j.title(), 14, TEXT), 2);
            if (!stopped) clip(text(c, units(j.message.split("\n\n")[0].replaceFirst("^실패: ", "")), 12, SUB), failed ? 4 : 2);
            LinearLayout r = row(); c.addView(r);
            if (!stopped) chip(r, failed ? "자세히" : "결과 보기", !failed, 1, v -> { viewed = j; viewFile = j.file; viewFiles = j.files; shown = j.message; wasSample = j.sample(); wasBench = j.bench(); details = false; doneLog = false; showResult = true; render(); });
            if (failed && j.message.contains("빠른 이어 붙이기 불가")) button(c, "일반 방식으로 붙이기", true, v -> normalJoin(j));
            if (failed || stopped) {
                chip(r, "다시 시도", false, 1, v -> again(j));
                chip(r, "지우기", false, 1, v -> { Work.jobs.remove(j); Work.version++; render(); });
            }
            chip(r, logOpen == j ? "로그 닫기" : "로그", false, 1, v -> { logOpen = logOpen == j ? null : j; render(); });
            if (logOpen == j) {
                logBox(c, 200).set(tail(j.log()));
                LinearLayout two = row(); c.addView(two);
                chip(two, "복사", false, 1, v -> copyText(j.log()));
                chip(two, "공유", false, 1, v -> shareText(j.log()));
            }
        }
        if (over > 1) link(card(), "끝난 항목 " + over + "개 목록에서 지우기", v -> { Work.jobs.removeIf(j -> j.state == 2); Work.version++; render(); });
        if (Work.jobs.isEmpty()) empty(Ui.ACTIVITY, "작업이 없습니다.", "'만들기'에서 음원을 골라 추가하세요.");
        else tip(body, Ui.BULB, "작업 중에도 '만들기'에서 더 넣으면 차례대로 처리합니다. 앱을 강제로 끄면 대기열은 사라집니다.", ACCENT);
    }
    Ui.LogView logBox(LinearLayout box, int tall) {
        Ui.LogView l = new Ui.LogView(this);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, dp(tall)); p.topMargin = dp(8); box.addView(l, p); return l;
    }
    static String tail(String s) {          // 화면에는 끝부분만(복사·공유는 전체)
        return s.length() <= 8000 ? s : s.substring(s.indexOf('\n', s.length() - 8000) + 1);
    }
    void copyText(String s) {
        getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("log", s)); toast("로그를 복사했습니다.");
    }
    void shareText(String s) { open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, s), Lang.t("로그 공유"))); }
    static JSONObject info(File dir) throws IOException, JSONException {          // 다시 만들기에 필요한 기록
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        copy(new FileInputStream(new File(dir, "review.json")), b);
        return new JSONObject(b.toString("UTF-8"));
    }
    void rebuild(File dir, JSONObject info, String segs, String labels) throws JSONException {
        JSONArray uris = info.getJSONArray("uris");
        ClipData clip = ClipData.newRawUri("audio", Uri.parse(uris.getString(0)));
        for (int i = 1; i < uris.length(); i++) clip.addItem(new ClipData.Item(Uri.parse(uris.getString(i))));
        Intent go = new Intent(this, Work.class).putExtra("settings", info.getString("settings")).putExtra("segs", segs).putExtra("labels", labels)
            .putExtra("reuse", dir.getPath()).putExtra("split", info.optBoolean("split")).putExtra("left", info.getInt("left"))
            .putExtra("title", info.getString("title") + " · 수정").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        go.setClipData(clip); resend(go); render();
    }
    void ranges(File dir) {
        final boolean duo;
        try { duo = info(dir).getInt("left") > 0; } catch (Exception e) { toast(e.getMessage()); return; }
        String[] hint = {"뺄 구간  예: 1:20-2:05", "넣을 구간", "미미후로 넣을 구간", "미미후에서 뺄 구간", "귀 지정  예: 0:00-2:35 R, 2:35-5:00 L"};
        android.widget.EditText[] in = new android.widget.EditText[hint.length];
        LinearLayout box = column(); box.setPadding(dp(16), 0, dp(16), 0);
        for (int i = 0; i < hint.length; i++) {
            in[i] = new android.widget.EditText(this); in[i].setHint(Lang.t(hint[i])); in[i].setTextSize(15);
            if (!duo || i < 2) box.addView(in[i]);          // 미미후·귀 지정은 음원 1명만(PC판과 같음)
        }
        ScrollView sv = new ScrollView(this); sv.addView(box);
        new android.app.AlertDialog.Builder(this).setTitle(Lang.t("원본 시간 기준 (분:초 또는 시:분:초)")).setView(sv).setNegativeButton(Lang.t("닫기"), null)
            .setPositiveButton(Lang.t("다시 만들기"), (d, w) -> {
                Object[] t = new Object[hint.length];
                StringBuilder all = new StringBuilder();
                for (int i = 0; i < hint.length; i++) { t[i] = in[i].getText().toString(); all.append(t[i]); }
                if (all.toString().trim().isEmpty()) return;
                try {
                    JSONObject info = info(dir);
                    rebuild(dir, info, Python.getInstance().getModule("reviewing")
                        .callAttr("ranges", info.getString("segs"), t[0], t[1], duo, t[2], t[3], t[4]).toString(), info.optString("labels"));
                } catch (Exception e) { toast(plain(e)); }
            }).show();
    }
    static String clock(double s) {          // 재생 위치: 분:초, 1시간부터 시:분:초
        long t = (long) s;
        return t < 3600 ? String.format(Locale.US, "%d:%02d", t / 60, t % 60) : String.format(Locale.US, "%d:%02d:%02d", t / 3600, t / 60 % 60, t % 60);
    }
    static String span(long s) { return (s >= 3600 ? s / 3600 + "시간 " : "") + (s >= 60 ? s / 60 % 60 + "분 " : "") + s % 60 + "초"; }          // 걸린 시간·길이
    static String units(String text) {          // 기록에 있는 60초 이상의 "N초"를 시·분·초로
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("(?<![\\d.~:])(\\d+(?:\\.\\d+)?)초").matcher(text);
        StringBuffer out = new StringBuffer();
        while (m.find()) {
            double v = Double.parseDouble(m.group(1));
            m.appendReplacement(out, v < 60 ? m.group() : span(Math.round(v)));
        }
        m.appendTail(out); return out.toString();
    }
    void again(Work.Job j) {          // 같은 음원·설정으로 대기열에 다시 넣음
        if (resend(new Intent(j.in))) { Work.jobs.remove(j); Work.version++; }
        render();
    }
    boolean resend(Intent go) {          // 앱을 닫았다 열면 음원을 읽을 권한이 끝나 있을 수 있음
        go.removeExtra("dir"); go.removeExtra("resumed");          // 새 실행은 앞 작업의 결과 폴더·이어 하기 표시를 물려받지 않음
        try { startForegroundService(go); }
        catch (SecurityException e) { toast("음원을 읽을 권한이 끝났습니다. '만들기'에서 다시 골라 주세요."); return false; }
        showResult = false; tab = 1; return true;
    }
    static void clip(TextView t, int lines) { t.setMaxLines(lines); t.setEllipsize(android.text.TextUtils.TruncateAt.END); }
    void done() {
        String[] part = shown.split("\n\n", 2);
        boolean ok = !wasBench && viewFile != null && viewFile.exists(), failed = part[0].startsWith("실패");
        LinearLayout c = card();
        boolean words = ok && viewFile.getName().endsWith(".txt");
        Ui.Mark mark = new Ui.Mark(this, !failed); c.addView(mark, -1, dp(92));
        TextView head = text(c, failed ? "실패했습니다" : wasBench ? "속도 최적화" : ok ? (wasSample ? "샘플이 준비됐습니다" : words ? "받아썼습니다" : "완성됐습니다") : "결과", 20, TEXT);
        head.setTypeface(Typeface.DEFAULT_BOLD); head.setGravity(Gravity.CENTER);
        if (ok) text(c, viewFile.getName(), 12, SUB).setGravity(Gravity.CENTER);
        text(c, units(part[0].replaceFirst("^실패: ", "")), 13, TEXT).setPadding(0, dp(10), 0, 0);
        if (part.length > 1) {
            link(c, details ? "자세히 접기" : "자세히 보기", v -> { details = !details; render(); });
            if (details) text(c, units(part[1]), 12, SUB).setTextIsSelectable(true);
        }
        if (viewed != null && !viewed.log().isEmpty()) {
            Work.Job job = viewed;
            link(c, doneLog ? "작업 로그 접기" : "작업 로그 보기", v -> { doneLog = !doneLog; render(); });
            if (doneLog) {
                logBox(c, 240).set(tail(job.log()));
                LinearLayout r = row(); c.addView(r);
                chip(r, "복사", false, 1, v -> copyText(job.log()));
                chip(r, "공유", false, 1, v -> shareText(job.log()));
            }
        }
        File dir = ok ? viewFile.getParentFile() : null;
        while (dir != null && !new File(dir, "review.json").exists()) dir = dir.getParentFile();
        final File folder = dir;
        if (folder != null) maps(folder);
        if (failed && viewed != null && shown.contains("빠른 이어 붙이기 불가")) button(card(), "일반 방식으로 붙이기", true, v -> normalJoin(viewed));
        if (folder != null) {
            step("더 다듬기");
            LinearLayout more = card();
            entry(more, Ui.CHECK, ACCENT, "검토하고 다시 만들기", "빠진 소리를 되살리거나 남은 말을 뺍니다.", v -> { Playback.pause(); Review.open(this, folder); });
            entry(more, Ui.BULB, Ui.PINK, "학습 문제 풀기", "6초씩 듣고 답하면 PC판 학습에 쓸 수 있습니다.", v -> { Playback.pause(); Learn.open(this, folder); });
            entry(more, Ui.SLIDERS, Ui.BLUE, "시간으로 직접 빼기·넣기", "원본 시각을 적어서 구간을 지정합니다.", v -> ranges(folder));
        }
        String all = viewed != null ? viewed.saved : getSharedPreferences("work", MODE_PRIVATE).getString("saved", "");
        String[] uris = all.split("\n", -1);
        int at = viewFiles == null ? 0 : Math.max(0, Arrays.asList(viewFiles).indexOf(viewFile));
        String saved = at < uris.length ? uris[at] : "";
        if (ok && !words && viewFiles != null && viewFiles.length > 1) {          // 나눠 저장한 파일 고르기
            c = card(); text(c, "나눈 파일 " + viewFiles.length + "개", 13, SUB);
            LinearLayout line = null;
            for (int i = 0; i < viewFiles.length; i++) {
                final File piece = viewFiles[i];
                if (i % 3 == 0) { line = row(); c.addView(line); }
                chip(line, (i + 1) + "부", i == at, 1, v -> { viewFile = piece; render(); });
            }
        }
        if (words) transcript(uris);
        if (ok && !words) {
            step("듣기");
            c = card();
            wave = new Ui.Wave(this, false); c.addView(wave, -1, dp(44));
            seek = new SeekBar(this); seek.setProgressTintList(ColorStateList.valueOf(ACCENT)); seek.setThumbTintList(ColorStateList.valueOf(ACCENT));
            c.addView(seek, -1, dp(40));
            if (Playback.is(viewFile.getPath())) seek.setMax(Playback.player.getDuration());
            clock = text(c, "0:00", 13, SUB); clock.setGravity(Gravity.END);
            seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                public void onProgressChanged(SeekBar s, int at, boolean user) { if (user && Playback.is(viewFile.getPath())) Playback.seek(at); }
                public void onStartTrackingTouch(SeekBar s) {} public void onStopTrackingTouch(SeekBar s) {}
            });
            play = button(c, "▶ 재생", true, v -> toggle());
            skips(c);
            LinearLayout two = row(); c.addView(two);
            if (!saved.isEmpty()) chip(two, "공유", false, 1, v -> startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND)
                .setType("audio/*").putExtra(Intent.EXTRA_STREAM, Uri.parse(saved)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), Lang.t("결과 공유"))));
            chip(two, "다른 위치에 저장", false, 1, v -> saveAs());
        }
        if (failed && viewed != null) action("다시 시도", true, true, v -> again(viewed));
        action("처음으로", !wasSample && !failed, true, v -> { showResult = false; render(); });
        if (wasSample && ok && viewed != null) action("이 설정으로 전체 만들기", true, true, v -> { resend(new Intent(viewed.in).putExtra("sample", false).putExtra("title", viewed.title().replace(" · 샘플", ""))); render(); });
    }
    void saveAs() {
        startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE).setType(mime(viewFile.getName())).putExtra(Intent.EXTRA_TITLE, viewFile.getName()), 3);
    }
    void transcript(String[] uris) {          // 받아쓴 글 미리 보기와 공유
        LinearLayout c = card();
        String words = "";
        try (InputStreamReader in = new InputStreamReader(new FileInputStream(viewFile), "UTF-8")) {
            char[] b = new char[20000]; int total = 0;
            for (int n; total < b.length && (n = in.read(b, total, b.length - total)) > 0; ) total += n;
            words = new String(b, 0, total).replace("\uFEFF", "") + (in.read() >= 0 ? "\n… (뒷부분은 저장한 파일에서 보세요)" : "");
        } catch (IOException e) { words = "글을 읽지 못했습니다: " + e.getMessage(); }
        text(c, words, 13, TEXT).setTextIsSelectable(true);
        c = card();
        LinearLayout two = row(); c.addView(two);
        String[] label = {"글(.txt) 공유", "자막(.srt) 공유"}, type = {"text/plain", "application/x-subrip"};
        for (int i = 0; i < 2 && i < uris.length; i++) {
            if (uris[i].isEmpty()) continue;
            final Uri u = Uri.parse(uris[i]); final String kind = type[i];
            chip(two, label[i], false, 1, v -> open(Intent.createChooser(new Intent(Intent.ACTION_SEND).setType(kind)
                .putExtra(Intent.EXTRA_STREAM, u).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), Lang.t("공유"))));
        }
        link(c, "글을 다른 위치에 저장", v -> saveAs());
    }
    void update() {                          // 0.5초마다: 바뀌는 값만 갱신
        if (screen != now() || seen != Work.version) { render(); return; }
        live();
        if (screen == SETUP && ring != null) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("^처리 중 (\\d+)% (.*)").matcher(Work.status);
            boolean known = m.find();
            String doing = known ? m.group(2) : Work.status;
            ring.set(known ? Integer.parseInt(m.group(1)) : -1); stage.setText(Lang.t(Work.paused ? "일시정지" : doing));
            long gone = (Work.clock() - Work.started) / 1000;
            clock.setText(Lang.t(span(gone) + " 지남"));
            int usable = Work.cores(), all = Runtime.getRuntime().availableProcessors();
            cores.setVisibility(usable > 0 ? View.VISIBLE : View.GONE);
            cores.setText(Lang.t("코어 " + usable + " / " + Math.max(usable, all) + "개"));
            logView.set(tail(running.log()) + "▸ " + doing + (known ? " " + m.group(1) + "%" : ""));          // 마지막 줄은 지금 하는 일
        } else if (screen == SETUP && libSeek != null) {
            if (playing == null || !Playback.is(playing.toString())) { render(); return; }
            MediaPlayer m = Playback.player;
            libSeek.setProgress(m.getCurrentPosition()); libTime.setText(Lang.t(time(m.getCurrentPosition()) + " / " + time(m.getDuration())));
            glyph(libPlay, m.isPlaying() ? Ui.PAUSE : Ui.PLAY);
        } else if (screen == DONE && seek != null && viewFile != null) {
            boolean mine = Playback.is(viewFile.getPath());
            if (wave != null) wave.live(mine && Playback.playing());
            if (!mine) { play.setText(Lang.t("▶ 재생")); return; }
            MediaPlayer m = Playback.player;
            seek.setMax(m.getDuration()); seek.setProgress(m.getCurrentPosition()); clock.setText(Lang.t(time(m.getCurrentPosition()) + " / " + time(m.getDuration())));
            play.setText(Lang.t(m.isPlaying() ? "❚❚ 일시정지" : "▶ 재생"));
        }
    }

    // ───── 동작 ─────
    void start(boolean sample) {
        if (saving) return;
        if (dictate) {          // 파일마다 대기열 한 칸
            showResult = false; tab = 1;
            for (Uri u : first) enqueue(Collections.singletonList(u), 0, false);
            render(); return;
        }
        if (!join && duo && settings().contains("잡음 제거")) { toast("단일 음성 잡음 제거 프리셋은 CV 2명에 쓸 수 없습니다."); return; }
        showResult = false; tab = 1;
        if (!join && !duo && !merge && first.size() > 1) {          // 파일마다 대기열 한 칸. 샘플은 첫 파일만
            for (Uri u : first) { if (!enqueue(Collections.singletonList(u), 0, sample) || sample) break; }
        } else {
            List<Uri> all = new ArrayList<>(duo ? left : first); if (duo) all.addAll(second);
            enqueue(all, duo ? left.size() : 0, sample);
        }
        render();
    }
    boolean enqueue(List<Uri> all, int lefts, boolean sample) {
        String title = (join ? "이어 붙이기 · " : dictate ? "받아쓰기 · " : "") + name(all.get(0)) + (all.size() > 1 ? " 외 " + (all.size() - 1) + "개" : "") + (sample ? " · 샘플" : "");
        ClipData clip = ClipData.newRawUri("audio", all.get(0));
        for (int i = 1; i < all.size(); i++) clip.addItem(new ClipData.Item(all.get(i)));
        Intent go = new Intent(this, Work.class).putExtra("settings", settings()).putExtra("sample", sample).putExtra("title", title).putExtra("join", join && !sample).putExtra("fast", fast).putExtra("level", level)
            .putExtra("left", lefts).putExtra("split", split).putExtra("dictate", dictate).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        go.setClipData(clip); return resend(go);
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
        if (req == 5) {          // 프리셋 내보내기
            try (OutputStream out = getContentResolver().openOutputStream(data.getData(), "wt")) { out.write(exporting.getBytes("UTF-8")); toast("저장했습니다."); }
            catch (Exception e) { toast("저장 실패: " + e.getMessage()); }
            return;
        }
        if (req == 6) { importPresets(data.getData()); return; }
        if (req == 7) {
            List<Uri> picked = new ArrayList<>();
            if (data.getClipData() != null) for (int i = 0; i < data.getClipData().getItemCount(); i++) picked.add(data.getClipData().getItemAt(i).getUri());
            else picked.add(data.getData());
            importModels(picked); return;
        }
        List<Uri> list = req == 1 || req == 8 ? first : req == 4 ? left : second, got = new ArrayList<>();
        ClipData c = data.getClipData();
        if (c != null) for (int i = 0; i < c.getItemCount(); i++) got.add(c.getItemAt(i).getUri());
        else got.add(data.getData());
        got.sort(Comparator.comparing((Uri u) -> Work.order(name(u))));
        if (req != 8) list.clear(); else got.removeAll(list);          // 더 넣기: 직접 바꾼 순서는 두고 뒤에 붙임
        list.addAll(got);
        for (Uri u : list) try { getContentResolver().takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION); } catch (SecurityException x) {}
        render();
    }
    void stop() { Playback.stop(); playing = null; libSeek = null; }
    void toggle() {
        String k = viewFile.getPath();
        try {
            if (Playback.is(k)) Playback.toggle(); else Playback.load(this, Uri.fromFile(viewFile), k, viewFile.getName(), seek.getProgress());
            update();
        } catch (Exception e) { toast("재생하지 못했습니다: " + e.getMessage()); }
    }

    // ───── 부품 ─────
    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
    String settings() { return getSharedPreferences(Options.PREFS, MODE_PRIVATE).getString(Options.KEY, ""); }
    void toast(String s) { Toast.makeText(this, Lang.t(s), Toast.LENGTH_LONG).show(); }
    static String time(long ms) { return clock(ms / 1000); }
    String name(Uri u) {
        try (android.database.Cursor c = getContentResolver().query(u, new String[]{android.provider.OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) return c.getString(0);
        } catch (Exception e) {}
        return "audio";
    }
    LinearLayout column() { LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); return l; }
    LinearLayout row() { return new LinearLayout(this); }
    Drawable shape(int color) { return Ui.ripple(Ui.box(this, color, 16, Ui.LINE)); }
    Drawable skin(boolean main) {          // 단추 바탕. 위아래 2dp 는 누를 수만 있는 여백
        Drawable d = main ? Ui.gradient(this, ACCENT, Ui.PINK, 13) : Ui.box(this, SOFT, 13, Ui.LINE);
        return Ui.ripple(new InsetDrawable(d, 0, dp(2), 0, dp(2)));
    }
    TextView text(LinearLayout box, String s, float size, int color) {
        TextView t = new TextView(this); t.setText(Lang.t(s)); t.setTextSize(size); t.setTextColor(color); box.addView(t); return t;
    }
    void step(String s) {          // 작은 제목. "1. " 로 시작하면 번호를 동그라미에 넣음
        s = Lang.t(s);
        LinearLayout r = row(); r.setGravity(Gravity.CENTER_VERTICAL); r.setPadding(dp(4), dp(16), 0, dp(1)); body.addView(r);
        boolean numbered = s.length() > 3 && Character.isDigit(s.charAt(0)) && s.charAt(1) == '.';
        if (numbered) {
            TextView n = text(r, s.substring(0, 1), 11, BG); n.setTypeface(Typeface.DEFAULT_BOLD); n.setGravity(Gravity.CENTER);
            n.setBackground(Ui.gradient(this, ACCENT, Ui.PINK, 10)); n.setLayoutParams(new LinearLayout.LayoutParams(dp(20), dp(20)));
        } else { View v = new View(this); v.setBackground(Ui.gradient(this, ACCENT, Ui.PINK, 2)); r.addView(v, dp(4), dp(14)); }
        TextView t = text(r, numbered ? s.substring(3) : s, 13, TEXT); t.setTypeface(Typeface.DEFAULT_BOLD); t.setPadding(dp(8), 0, 0, 0);
    }
    LinearLayout card() {
        LinearLayout c = column(); c.setPadding(dp(14), dp(12), dp(14), dp(12)); c.setBackground(Ui.box(this, GLASS, 18, Ui.LINE));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.topMargin = dp(8); body.addView(c, p); return c;
    }
    void link(LinearLayout box, String s, View.OnClickListener click) {          // 눌러서 실행하는 한 줄
        LinearLayout r = row(); r.setGravity(Gravity.CENTER_VERTICAL); r.setMinimumHeight(dp(42)); r.setBackground(Ui.ripple(Ui.box(this, 0, 10, 0)));
        TextView t = text(r, s, 14, ACCENT); t.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1)); t.setPadding(0, dp(6), dp(8), dp(6));
        r.addView(Ui.icon(this, Ui.CHEVRON, SUB, 16));
        r.setOnClickListener(click); Ui.press(r); box.addView(r, -1, -2);
    }
    void entry(LinearLayout box, int icon, int color, String title, String about, View.OnClickListener click) {          // 아이콘·이름·설명
        LinearLayout r = row(); r.setGravity(Gravity.CENTER_VERTICAL); r.setPadding(0, dp(7), 0, dp(7)); r.setBackground(Ui.ripple(Ui.box(this, 0, 10, 0)));
        ImageView i = Ui.icon(this, icon, color, 18); i.setScaleType(ImageView.ScaleType.CENTER); i.setBackground(Ui.box(this, Ui.alpha(color, 38), 12, 0));
        r.addView(i, dp(36), dp(36));
        LinearLayout mid = column(); mid.setPadding(dp(12), 0, dp(8), 0); r.addView(mid, new LinearLayout.LayoutParams(0, -2, 1));
        text(mid, title, 14, TEXT); text(mid, about, 11, SUB);
        r.addView(Ui.icon(this, Ui.CHEVRON, SUB, 16));
        r.setOnClickListener(click); Ui.press(r); box.addView(r, -1, -2);
    }
    LinearLayout tip(LinearLayout box, int icon, String s, int color) {          // 알아 둘 점
        LinearLayout r = row(); r.setPadding(dp(12), dp(9), dp(12), dp(9)); r.setBackground(Ui.box(this, Ui.alpha(color, 30), 14, Ui.alpha(color, 70)));
        r.addView(Ui.icon(this, icon, color, 16));
        TextView t = text(r, s, 12, TEXT); t.setPadding(dp(9), 0, 0, 0); t.setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.topMargin = dp(8); box.addView(r, p); return r;
    }
    void empty(int icon, String title, String about) {          // 목록이 비었을 때
        LinearLayout c = card(); c.setGravity(Gravity.CENTER_HORIZONTAL); c.setPadding(dp(16), dp(28), dp(16), dp(20));
        ImageView i = Ui.icon(this, icon, ACCENT, 34); i.setScaleType(ImageView.ScaleType.CENTER); i.setBackground(Ui.box(this, 0x26B69CFF, 40, 0));
        c.addView(i, dp(76), dp(76));
        TextView t = text(c, title, 15, TEXT); t.setGravity(Gravity.CENTER); t.setPadding(0, dp(12), 0, dp(2)); t.setTypeface(Typeface.DEFAULT_BOLD);
        text(c, about, 12, SUB).setGravity(Gravity.CENTER);
        c.addView(new Ui.Wave(this, false), -1, dp(30));
        button(c, "만들기로 가기", true, v -> { tab = 0; render(); });
    }
    TextView badge(LinearLayout line, int color) {
        TextView t = text(line, "", 12, color); t.setPadding(dp(10), dp(4), dp(10), dp(4)); t.setBackground(Ui.box(this, Ui.alpha(color, 30), 12, 0));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-2, -2); p.setMargins(dp(3), 0, dp(3), 0); t.setLayoutParams(p); return t;
    }
    ImageView round(int icon, boolean on) {          // 동그란 아이콘 단추
        ImageView v = Ui.icon(this, icon, on ? BG : ACCENT, 20); v.setScaleType(ImageView.ScaleType.CENTER); v.setTag(on ? "on" + icon : "off" + icon);
        v.setBackground(Ui.ripple(on ? Ui.gradient(this, ACCENT, Ui.PINK, 30) : Ui.box(this, 0x2EB69CFF, 30, 0))); Ui.press(v); return v;
    }
    void glyph(ImageView v, int icon) {          // 동그란 단추의 그림만 바꿈
        boolean on = String.valueOf(v.getTag()).startsWith("on");
        String tag = (on ? "on" : "off") + icon;
        if (tag.equals(v.getTag())) return;
        v.setTag(tag); v.setImageDrawable(new Ui.Icon(this, icon, on ? BG : ACCENT, 20));
    }
    Button make(String s, boolean main, View.OnClickListener click) {
        Button b = new Button(this); b.setText(Lang.t(s)); b.setAllCaps(false); b.setTextSize(14); b.setTextColor(main ? BG : TEXT);
        if (main) b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setBackground(skin(main)); b.setMinHeight(0); b.setMinimumHeight(0); b.setPadding(dp(8), 0, dp(8), 0); b.setOnClickListener(click); Ui.press(b); return b;
    }
    Button button(LinearLayout box, String s, boolean main, View.OnClickListener click) {
        Button b = make(s, main, click);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, dp(46)); p.topMargin = dp(8); box.addView(b, p); return b;
    }
    void chip(LinearLayout line, String s, boolean on, int weight, View.OnClickListener click) {
        Button b = make(s, on, click); b.setTextSize(13); b.setMinWidth(0); b.setMinimumWidth(0); b.setPadding(dp(6), 0, dp(6), 0);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(weight == 0 ? -2 : 0, dp(40), weight);
        p.setMargins(dp(3), dp(6), dp(3), 0); line.addView(b, p);
    }
    Button pill(ViewGroup flow, String s, boolean on, View.OnClickListener click) {          // 글자 길이만 한 선택 단추
        s = Lang.t(s);
        Button b = make(on ? "✓ " + s : s, on, click); b.setTextSize(13); b.setMinWidth(0); b.setMinimumWidth(0);
        b.setMinHeight(dp(40)); b.setMinimumHeight(dp(40)); b.setPadding(dp(14), dp(4), dp(14), dp(4)); flow.addView(b); return b;
    }
    void action(String s, boolean main, boolean on, View.OnClickListener click) {
        Button b = make(s, main, click); b.setEnabled(on); b.setAlpha(on ? 1f : 0.4f);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, dp(50), 1); p.setMargins(dp(3), 0, dp(3), 0); bar.addView(b, p);
    }

    static String mime(String name) {
        return name.endsWith(".txt") ? "text/plain" : name.endsWith(".srt") ? "application/x-subrip" : name.endsWith(".mp3") ? "audio/mpeg" : name.endsWith(".ogg") || name.endsWith(".opus") ? "audio/ogg" : name.endsWith(".mka") ? "audio/x-matroska" : name.endsWith(".flac") ? "audio/flac" : name.endsWith(".wav") ? "audio/x-wav" : name.endsWith(".aac") ? "audio/aac" : "audio/mp4";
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
