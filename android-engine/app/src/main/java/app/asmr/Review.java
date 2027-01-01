package app.asmr;
import android.app.AlertDialog;
import android.app.Dialog;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import org.json.*;
import java.util.*;

class Review extends BaseAdapter {      // 검토 창: 행마다 포함 체크, 판정 바꾸기, 듣기
    static final String[] FILTERS = {"전체", "확인할 곳", "포함", "미포함"};
    final Main app; final java.io.File dir;
    final JSONObject info, data, changes = new JSONObject();          // changes: {행 번호: {k, on}} 바꾼 것만
    final JSONArray rows, kinds; final PyObject py;
    final List<Integer> at = new ArrayList<>();
    final Button[] chips = new Button[FILTERS.length];
    final Handler h = new Handler(Looper.getMainLooper());
    Dialog dialog; TextView summary; int filter, playing = -1; MediaPlayer player; android.media.AudioFocusRequest held;
    final android.media.AudioManager.OnAudioFocusChangeListener lost = x -> { if (x < 0) { stop(); notifyDataSetChanged(); } };
    final Runnable quiet = () -> { stop(); notifyDataSetChanged(); };

    static void open(Main app, java.io.File dir) {
        try { new Review(app, dir).show(); }
        catch (Exception e) { app.toast("검토 자료를 열지 못했습니다: " + e.getMessage()); }
    }
    Review(Main app, java.io.File dir) throws Exception {
        this.app = app; this.dir = dir;
        info = Main.info(dir);
        py = Python.getInstance().getModule("reviewing");
        data = new JSONObject(py.callAttr("load", dir.getPath(), info.getString("segs"), info.optString("labels")).toString());
        rows = data.getJSONArray("rows"); kinds = data.getJSONArray("kinds");
    }

    void show() {
        LinearLayout root = app.column(); root.setBackgroundColor(Main.BG); root.setPadding(app.dp(12), app.dp(12), app.dp(12), app.dp(12));
        LinearLayout head = app.row(); head.setGravity(Gravity.CENTER_VERTICAL); root.addView(head);
        app.text(head, "검토", 20, Main.TEXT).setLayoutParams(new LinearLayout.LayoutParams(0, -2, 1));
        TextView x = app.text(head, "닫기", 15, Main.ACCENT); x.setPadding(app.dp(16), app.dp(10), app.dp(8), app.dp(10)); x.setOnClickListener(v -> close());
        LinearLayout bar = app.row(); root.addView(bar);
        for (int i = 0; i < FILTERS.length; i++) {
            final int n = i;
            chips[i] = app.make(FILTERS[i], false, v -> { filter = n; fill(); });
            chips[i].setPadding(0, 0, 0, 0); chips[i].setTextSize(12); chips[i].setMinWidth(0); chips[i].setMinimumWidth(0);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, app.dp(38), 1); p.setMargins(app.dp(3), app.dp(6), app.dp(3), 0); bar.addView(chips[i], p);
        }
        summary = app.text(root, "", 13, Main.SUB); summary.setPadding(app.dp(4), app.dp(8), 0, app.dp(4));
        app.tip(root, Ui.BULB, "행을 누르면 넣기·빼기, 색 글자(▾)를 누르면 판정 바꾸기, ▶ 로 그 부분만 듣습니다.", Main.ACCENT);
        ListView list = new ListView(app); list.setAdapter(this); list.setDivider(null); list.setDividerHeight(app.dp(6)); root.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
        root.addView(app.make("바꾼 대로 다시 만들기", true, v -> apply()), -1, app.dp(48));
        dialog = new Dialog(app, R.style.App_Main);
        dialog.setContentView(root);
        dialog.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        dialog.setOnKeyListener((d, key, e) -> {          // 뒤로 가기로 닫을 때도 바꾼 내용을 확인
            if (key != KeyEvent.KEYCODE_BACK) return false;
            if (e.getAction() == KeyEvent.ACTION_UP) close();
            return true;
        });
        dialog.setOnDismissListener(d -> stop());
        fill(); dialog.show();
    }
    void close() {
        if (changes.length() == 0) { dialog.dismiss(); return; }
        new AlertDialog.Builder(app).setMessage("바꾼 내용을 버리고 닫을까요?").setNegativeButton("계속 검토", null)
            .setPositiveButton("버리고 닫기", (d, w) -> dialog.dismiss()).show();
    }
    void apply() {
        if (changes.length() == 0) { app.toast("바꾼 곳이 없습니다."); return; }
        try {
            JSONObject got = new JSONObject(py.callAttr("apply", dir.getPath(), info.getString("segs"), info.optString("labels"), changes.toString()).toString());
            dialog.dismiss();
            app.rebuild(dir, info, got.getJSONObject("segs").toString(), got.getJSONArray("labels").toString());
        } catch (Exception e) { app.toast("다시 만들지 못했습니다: " + e.getMessage()); }
    }

    // ───── 행 상태 ─────
    JSONObject row(int i) { return rows.optJSONObject(i); }
    String kind(int i) { JSONObject c = changes.optJSONObject("" + i); return c != null && c.has("k") ? c.optString("k") : row(i).optString("k"); }
    JSONObject kindInfo(String name) {
        for (int i = 0; i < kinds.length(); i++) if (kinds.optJSONObject(i).optString("name").equals(name)) return kinds.optJSONObject(i);
        return null;
    }
    boolean on(int i) {
        JSONObject c = changes.optJSONObject("" + i);
        if (c != null && c.has("on")) return c.optBoolean("on");
        if (c != null && c.has("k")) return kindInfo(c.optString("k")).optBoolean("on");
        return row(i).optBoolean("on");
    }
    void setOn(int i, boolean on) {
        try {
            JSONObject c = changes.optJSONObject("" + i);
            if (c == null) { c = new JSONObject(); changes.put("" + i, c); }
            c.remove("on");
            if (on != on(i)) c.put("on", on);
            if (c.length() == 0) changes.remove("" + i);
        } catch (JSONException e) { app.toast(e.getMessage()); }
        count(); notifyDataSetChanged();
    }
    void choose(int i) {          // 판정 바꾸기. 판정의 규칙대로 포함·미포함도 바뀜
        boolean original = row(i).optString("who").equals("원본");
        List<String> names = new ArrayList<>(), shown = new ArrayList<>();
        for (int k = 0; k < kinds.length(); k++) {
            JSONObject o = kinds.optJSONObject(k);
            if (!original && o.optString("name").equals("미미후")) continue;
            names.add(o.optString("name")); shown.add(o.optString("shown") + (o.optBoolean("on") ? "  · 살림" : "  · 지움"));
        }
        new AlertDialog.Builder(app).setTitle("판정 바꾸기").setItems(shown.toArray(new String[0]), (d, w) -> {
            try {
                if (names.get(w).equals(row(i).optString("k"))) changes.remove("" + i);
                else changes.put("" + i, new JSONObject().put("k", names.get(w)));
            } catch (JSONException e) { app.toast(e.getMessage()); }
            count(); notifyDataSetChanged();
        }).show();
    }
    void fill() {
        at.clear();
        for (int i = 0; i < rows.length(); i++)
            if (filter == 0 || (filter == 1 && row(i).optString("note").contains("애매")) || (filter == 2 && on(i)) || (filter == 3 && !on(i))) at.add(i);
        for (int i = 0; i < chips.length; i++) { chips[i].setBackground(app.skin(i == filter)); chips[i].setTextColor(i == filter ? Main.BG : Main.TEXT); }
        count(); notifyDataSetChanged();
    }
    void count() {
        int n = 0; double kept = 0, cut = 0;
        for (int i = 0; i < rows.length(); i++) {
            double len = row(i).optDouble("b") - row(i).optDouble("a");
            if (on(i)) { n++; kept += len; } else cut += len;
        }
        summary.setText("포함 " + n + "개 " + Main.span((long) kept) + " · 미포함 " + (rows.length() - n) + "개 " + Main.span((long) cut) + (changes.length() > 0 ? " · 바꾼 곳 " + changes.length() : ""));
    }

    // ───── 듣기 ─────
    void stop() { h.removeCallbacks(quiet); if (player != null) { player.release(); player = null; } Playback.give(app, held); held = null; playing = -1; }
    void listen(int i) {
        boolean same = playing == i;
        stop();
        if (!same) try {
            JSONObject r = row(i);
            JSONArray parts = data.getJSONObject("src").getJSONArray(r.getString("who"));
            double from = r.getDouble("a"); int k = 0;
            while (k < parts.length() - 1 && from >= parts.getJSONArray(k).getDouble(1) + parts.getJSONArray(k).getDouble(2)) k++;
            player = new MediaPlayer();
            player.setDataSource(app, Uri.parse(info.getJSONObject("paths").getString(parts.getJSONArray(k).getString(0).replaceFirst("^.*/in/", ""))));
            player.prepare();
            player.seekTo((long) ((from - parts.getJSONArray(k).getDouble(1)) * 1000), MediaPlayer.SEEK_CLOSEST);
            Playback.pause(); held = Playback.ask(app, android.media.AudioManager.AUDIOFOCUS_GAIN_TRANSIENT, lost);
            if (held == null) throw new IllegalStateException("다른 앱이 소리를 쓰는 중입니다.");
            player.start(); playing = i;
            h.postDelayed(quiet, (long) ((r.getDouble("b") - from) * 1000));
        } catch (Exception e) { stop(); app.toast("들을 수 없습니다: " + e.getMessage()); }
        notifyDataSetChanged();
    }

    // ───── 목록 ─────
    @Override public int getCount() { return at.size(); }
    @Override public Object getItem(int n) { return at.get(n); }
    @Override public long getItemId(int n) { return at.get(n); }
    static class Holder { CheckBox box; TextView time, kind, note; Button play; }
    @Override public View getView(int n, View old, ViewGroup parent) {
        final int i = at.get(n);
        Holder v;
        if (old == null) {
            v = new Holder();
            LinearLayout line = app.row(); line.setGravity(Gravity.CENTER_VERTICAL); line.setPadding(app.dp(4), app.dp(6), app.dp(8), app.dp(6)); line.setBackground(Ui.box(app, Main.CARD, 14, Ui.LINE));
            v.box = new CheckBox(app); v.box.setFocusable(false); line.addView(v.box);
            LinearLayout mid = app.column(); line.addView(mid, new LinearLayout.LayoutParams(0, -2, 1));
            v.time = app.text(mid, "", 13, Main.SUB);
            v.kind = app.text(mid, "", 15, Main.ACCENT); v.kind.setPadding(0, app.dp(4), app.dp(12), app.dp(4));
            v.note = app.text(mid, "", 12, Main.SUB);
            v.play = app.make("▶", false, null); v.play.setMinWidth(0); v.play.setMinimumWidth(0); v.play.setFocusable(false);
            line.addView(v.play, new LinearLayout.LayoutParams(app.dp(44), app.dp(42)));
            line.setTag(v); old = line;
        } else v = (Holder) old.getTag();
        JSONObject r = row(i);
        String who = r.optString("who");
        v.box.setOnCheckedChangeListener(null); v.box.setChecked(on(i)); v.box.setOnCheckedChangeListener((b, yes) -> setOn(i, yes));
        v.time.setText(Main.clock(r.optDouble("a")) + "~" + Main.clock(r.optDouble("b")) + (who.equals("원본") ? "" : " · " + who));
        JSONObject k = kindInfo(kind(i));
        v.kind.setText((k == null ? kind(i) : k.optString("shown")) + " ▾");
        v.kind.setOnClickListener(w -> choose(i));
        v.note.setText(changes.has("" + i) ? "바꿈" : r.optString("note"));
        v.note.setVisibility(v.note.getText().length() == 0 ? View.GONE : View.VISIBLE);
        v.play.setText(playing == i ? "■" : "▶");
        v.play.setOnClickListener(w -> listen(i));
        old.setOnClickListener(w -> setOn(i, !on(i)));
        old.setAlpha(on(i) ? 1f : 0.6f);
        return old;
    }
}
