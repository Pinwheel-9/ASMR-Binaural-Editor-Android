package app.asmr;
import android.app.Dialog;
import android.content.Context;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import com.chaquo.python.Python;
import org.json.*;
import java.io.*;
import java.util.*;

class Learn {          // 학습 문제: 6초를 듣고 답을 고름. 답은 모아서 PC판에서 학습
    static final String[] SIDES = {"왼쪽", "오른쪽", "둘 다"}, ASK_EAR = {"손+미미나메", "미미나메만", "복수 사운드"};
    final Main app; final JSONObject info; final JSONArray items, choices; int n;
    final Handler h = new Handler(Looper.getMainLooper());
    final Runnable quiet = this::stop;
    final AudioManager.OnAudioFocusChangeListener lost = x -> { if (x < 0) stop(); };
    MediaPlayer player; AudioFocusRequest held; LinearLayout box;

    static File store(Context c) { return new File(c.getFilesDir(), "answers.json"); }
    static JSONObject answers(Context c) {
        try (InputStream in = new FileInputStream(store(c))) {
            ByteArrayOutputStream b = new ByteArrayOutputStream(); Main.copy(in, b);
            return new JSONObject(b.toString("UTF-8"));
        } catch (Exception e) { return new JSONObject(); }
    }
    static String export(Context c) {
        JSONObject all = answers(c); JSONArray out = new JSONArray();
        for (Iterator<String> k = all.keys(); k.hasNext(); ) out.put(all.optJSONObject(k.next()));
        return out.toString();
    }
    static void open(Main app, File dir) {
        try {
            Learn l = new Learn(app, dir);
            if (l.items.length() == 0) app.toast("물어볼 구간이 없습니다."); else l.show();
        } catch (Exception e) { app.toast("문제를 만들지 못했습니다: " + e.getMessage()); }
    }
    Learn(Main app, File dir) throws Exception {
        this.app = app; info = Main.info(dir);
        JSONObject q = new JSONObject(Python.getInstance().getModule("reviewing")
            .callAttr("questions", dir.getPath(), info.getString("segs"), info.optString("labels")).toString());
        items = q.getJSONArray("items"); choices = q.getJSONArray("choices");
        JSONObject done = answers(app);          // 안 푼 문제부터
        while (n < items.length() - 1 && done.has(id(items.getJSONObject(n)))) n++;
    }
    static String id(JSONObject q) { return q.optString("file") + "@" + q.optDouble("start"); }

    void show() {
        box = app.column(); box.setPadding(app.dp(14), app.dp(12), app.dp(14), app.dp(20));
        ScrollView sv = new ScrollView(app); sv.setBackgroundColor(Main.BG); sv.addView(box);
        Dialog d = new Dialog(app, R.style.App_Main);
        d.setContentView(sv); d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        d.setOnDismissListener(x -> { stop(); app.render(); });
        draw(d); d.show();
    }
    void draw(Dialog d) {
        box.removeAllViews();
        JSONObject q = items.optJSONObject(n), a = answers(app).optJSONObject(id(q));
        String picked = a == null ? "" : a.optString("label"), side = a == null ? "" : a.optString("ear");
        app.text(box, "학습 문제 " + (n + 1) + " / " + items.length(), 20, Main.TEXT);
        app.text(box, Main.clock(q.optDouble("at")) + " · " + q.optString("who") + " · 프로그램 판정: " + q.optString("kind"), 13, Main.SUB);
        ProgressBar done = new ProgressBar(app, null, android.R.attr.progressBarStyleHorizontal);
        done.setMax(items.length()); done.setProgress(n + 1); done.setProgressTintList(android.content.res.ColorStateList.valueOf(Main.ACCENT)); box.addView(done, -1, app.dp(12));
        app.tip(box, Ui.BULB, "답을 고르면 바로 저장되고 다음 문제로 넘어갑니다. 모은 답은 '앱 관리'에서 내보냅니다.", Main.ACCENT);
        button(box, "▶ 6초 듣기", true, v -> listen(q));
        LinearLayout line = null;
        for (int i = 0; i < choices.length(); i++) {
            JSONObject c = choices.optJSONObject(i); String name = c.optString("name");
            if (i % 2 == 0) { line = app.row(); box.addView(line); }
            app.chip(line, c.optString("shown"), name.equals(picked), 1, v -> answer(d, q, name, ""));
        }
        if (Arrays.asList(ASK_EAR).contains(picked)) {
            app.text(box, "미미나메는 어느 귀인가요? (모르면 '다음')", 14, Main.TEXT);
            line = app.row(); box.addView(line);
            for (String s : SIDES) app.chip(line, s, s.equals(side), 1, v -> answer(d, q, picked, s));
        }
        line = app.row(); box.addView(line);
        app.chip(line, "◀ 이전", false, 1, v -> move(d, -1));
        app.chip(line, "다음 ▶", false, 1, v -> move(d, 1));
        if (a != null) app.chip(line, "답 지우기", false, 1, v -> forget(d, q));
        app.chip(line, "닫기", false, 1, v -> d.dismiss());
    }
    void button(LinearLayout to, String label, boolean main, View.OnClickListener on) { to.addView(app.make(label, main, on), -1, app.dp(52)); }
    void move(Dialog d, int by) {
        stop();
        if (n + by >= items.length()) { app.toast("마지막 문제입니다. 답은 '앱 관리'에서 내보내세요."); return; }
        n = Math.max(0, n + by); draw(d); listen(items.optJSONObject(n));
    }
    void answer(Dialog d, JSONObject q, String label, String side) {
        try {
            JSONObject all = answers(app), a = new JSONObject().put("file", q.getString("file")).put("start", q.getDouble("start")).put("label", label);
            if (!side.isEmpty()) a.put("ear", side);
            a.put("uri", info.getJSONObject("paths").optString(q.optString("key")));
            all.put(id(q), a);
            try (OutputStream out = new FileOutputStream(store(app))) { out.write(all.toString().getBytes("UTF-8")); }
        } catch (Exception e) { app.toast("답을 저장하지 못했습니다: " + e.getMessage()); return; }
        if (side.isEmpty() && Arrays.asList(ASK_EAR).contains(label)) draw(d);
        else if (n < items.length() - 1) move(d, 1); else { draw(d); move(d, 1); }
    }
    void forget(Dialog d, JSONObject q) {
        JSONObject all = answers(app); all.remove(id(q));
        try (OutputStream out = new FileOutputStream(store(app))) { out.write(all.toString().getBytes("UTF-8")); }
        catch (Exception e) { app.toast("답을 저장하지 못했습니다: " + e.getMessage()); }
        draw(d);
    }
    void stop() { h.removeCallbacks(quiet); if (player != null) { player.release(); player = null; } Playback.give(app, held); held = null; }
    void listen(JSONObject q) {
        stop();
        try {
            player = new MediaPlayer(); player.setAudioAttributes(Playback.SOUND);
            player.setDataSource(app, Uri.parse(info.getJSONObject("paths").getString(q.getString("key")))); player.prepare();
            player.seekTo((long) (q.getDouble("start") * 1000), MediaPlayer.SEEK_CLOSEST);
            Playback.pause(); held = Playback.ask(app, AudioManager.AUDIOFOCUS_GAIN_TRANSIENT, lost);
            if (held == null) throw new IllegalStateException("다른 앱이 소리를 쓰는 중입니다.");
            player.start(); h.postDelayed(quiet, 6000);
        } catch (Exception e) { stop(); app.toast("들을 수 없습니다: " + e.getMessage()); }
    }
}
