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
    Dialog dialog; TextView summary; Wave view; int filter, playing = -1, shownRow = -1;
    static final String[] ORDERS = {"시간순", "긴 것부터", "판정별"};
    static int order;          // 다음에 열어도 그대로
    MediaPlayer player; android.media.AudioFocusRequest held;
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
        LinearLayout tools = app.row(); root.addView(tools);
        final Button sort = app.make("정렬: " + ORDERS[order], false, null);
        sort.setOnClickListener(v -> { order = (order + 1) % ORDERS.length; sort.setText(Lang.t("정렬: " + ORDERS[order])); fill(); });
        for (Button b : new Button[]{sort, app.make("보이는 행 한꺼번에", false, v -> all())}) {
            b.setTextSize(12); LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, app.dp(38), 1); p.setMargins(app.dp(3), app.dp(6), app.dp(3), 0); tools.addView(b, p);
        }
        summary = app.text(root, "", 13, Main.SUB); summary.setPadding(app.dp(4), app.dp(8), 0, app.dp(4));
        app.tip(root, Ui.BULB, "행을 누르면 넣기·빼기, 색 글자(▾)를 누르면 판정 바꾸기, ▶ 로 그 부분만 듣습니다.", Main.ACCENT);
        ListView list = new ListView(app); list.setAdapter(this); list.setDivider(null); list.setDividerHeight(app.dp(6)); root.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
        view = new Wave(app); view.setVisibility(View.GONE); root.addView(view, -1, app.dp(96));
        root.addView(app.make("바꾼 대로 다시 만들기", true, v -> apply()), -1, app.dp(48));
        root.addView(app.make("바꾼 판정 학습하기", false, v -> teach()), -1, app.dp(44));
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
        new AlertDialog.Builder(app).setMessage(Lang.t("바꾼 내용을 버리고 닫을까요?")).setNegativeButton(Lang.t("계속 검토"), null)
            .setPositiveButton(Lang.t("버리고 닫기"), (d, w) -> dialog.dismiss()).show();
    }
    void teach() {          // 판정을 바꾼 행을 학습 답에 넣고 폰에서 학습. 검토 창은 그대로 둠
        if (Work.busy) { app.toast("작업이 끝난 뒤에 할 수 있습니다."); return; }
        try {
            JSONArray got = new JSONArray(py.callAttr("changed", dir.getPath(), info.getString("segs"), info.optString("labels"), changes.toString()).toString());
            if (got.length() == 0) { app.toast("학습할 판정 변경이 없습니다(4초 이상인 행)."); return; }
            JSONObject all = Learn.answers(app);
            for (int i = 0; i < got.length(); i++) {
                JSONObject a = got.getJSONObject(i);
                a.put("uri", info.getJSONObject("paths").optString((String) a.remove("key")));
                all.put(Learn.id(a), a);
            }
            try (java.io.OutputStream out = new java.io.FileOutputStream(Learn.store(app))) { out.write(all.toString().getBytes("UTF-8")); }
            app.startForegroundService(new android.content.Intent(app, Work.class).putExtra("learn", Learn.export(app)).putExtra("title", "판정 학습"));
            app.toast("바꾼 " + got.length() + "곳을 학습합니다.");
        } catch (Exception e) { app.toast("학습을 시작하지 못했습니다: " + e.getMessage()); }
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
    void setOn(int i, boolean on) { select(i); setOn(i, on, true); }
    void setOn(int i, boolean on, boolean draw) {
        try {
            JSONObject c = changes.optJSONObject("" + i);
            if (c == null) { c = new JSONObject(); changes.put("" + i, c); }
            c.remove("on");
            if (on != on(i)) c.put("on", on);
            if (c.length() == 0) changes.remove("" + i);
        } catch (JSONException e) { app.toast(e.getMessage()); }
        if (draw) { count(); notifyDataSetChanged(); }
    }
    void choose(int i) {          // 판정 바꾸기. 판정의 규칙대로 포함·미포함도 바뀜
        select(i);
        boolean original = row(i).optString("who").equals("원본");
        List<String> names = new ArrayList<>(), shown = new ArrayList<>();
        for (int k = 0; k < kinds.length(); k++) {
            JSONObject o = kinds.optJSONObject(k);
            if (!original && o.optString("name").equals("미미후")) continue;
            names.add(o.optString("name")); shown.add(o.optString("shown") + (o.optBoolean("on") ? "  · 살림" : "  · 지움"));
        }
        new AlertDialog.Builder(app).setTitle(Lang.t("판정 바꾸기")).setItems(shown.stream().map(x -> Lang.t(x)).toArray(String[]::new), (d, w) -> {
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
        if (order == 1) at.sort((x, y) -> Double.compare(length(y), length(x)));
        if (order == 2) at.sort(java.util.Comparator.comparing((Integer i) -> kind(i)));          // 같은 판정 안에서는 시간순
        for (int i = 0; i < chips.length; i++) { chips[i].setBackground(app.skin(i == filter)); chips[i].setTextColor(i == filter ? Main.BG : Main.TEXT); }
        count(); notifyDataSetChanged();
    }
    double length(int i) { return row(i).optDouble("b") - row(i).optDouble("a"); }
    void all() {          // 지금 보기에 있는 행을 모두 넣거나 뺌
        if (at.isEmpty()) return;
        final List<Integer> shown = new ArrayList<>(at);
        new AlertDialog.Builder(app).setTitle(Lang.t("보이는 " + shown.size() + "개 행"))
            .setItems(new String[]{Lang.t("모두 포함"), Lang.t("모두 미포함"), Lang.t("바꾼 것 되돌리기")}, (d, w) -> {
                for (int i : shown) if (w == 2) changes.remove("" + i); else setOn(i, w == 0, false);
                fill();
            }).show();
    }
    void count() {
        int n = 0, doubt = 0; double kept = 0, cut = 0;
        for (int i = 0; i < rows.length(); i++) if (row(i).optString("note").contains("애매")) doubt++;
        for (int i = 0; i < rows.length(); i++) {
            double len = row(i).optDouble("b") - row(i).optDouble("a");
            if (on(i)) { n++; kept += len; } else cut += len;
        }
        int[] many = {rows.length(), doubt, n, rows.length() - n};          // 보기 단추에 개수 표시
        for (int i = 0; i < chips.length; i++) chips[i].setText(Lang.t(FILTERS[i]) + " " + many[i]);
        summary.setText(Lang.t("포함 " + n + "개 " + Main.span((long) kept) + " · 미포함 " + (rows.length() - n) + "개 " + Main.span((long) cut) + (changes.length() > 0 ? " · 바꾼 곳 " + changes.length() : "")));
    }

    // ───── 듣기 ─────
    void stop() { h.removeCallbacks(quiet); if (player != null) { player.release(); player = null; } Playback.give(app, held); held = null; playing = -1; }
    void select(int i) {          // 고른 행의 파형(앞뒤 2초 포함)
        if (shownRow == i) return;
        shownRow = i;
        JSONObject r = row(i);
        double from = Math.max(0, r.optDouble("a") - 2), to = r.optDouble("b") + 2;
        String got = py.callAttr("wave", dir.getPath(), r.optString("who"), from, to).toString();
        view.set(got, from, to, r.optDouble("a"), r.optDouble("b"));
        view.setVisibility(got.isEmpty() ? View.GONE : View.VISIBLE);
    }
    void listen(int i) {
        boolean same = playing == i;
        stop();
        select(i);
        if (!same) play(i, row(i).optDouble("a"), row(i).optDouble("b"));
        notifyDataSetChanged();
    }
    void play(int i, double from, double to) {
        try {
            JSONObject r = row(i);
            JSONArray parts = data.getJSONObject("src").getJSONArray(r.getString("who"));
            int k = 0;
            while (k < parts.length() - 1 && from >= parts.getJSONArray(k).getDouble(1) + parts.getJSONArray(k).getDouble(2)) k++;
            player = new MediaPlayer();
            player.setDataSource(app, Uri.parse(info.getJSONObject("paths").getString(parts.getJSONArray(k).getString(0).replaceFirst("^.*/in/", ""))));
            player.prepare();
            player.seekTo((long) ((from - parts.getJSONArray(k).getDouble(1)) * 1000), MediaPlayer.SEEK_CLOSEST);
            Playback.pause(); held = Playback.ask(app, android.media.AudioManager.AUDIOFOCUS_GAIN_TRANSIENT, lost);
            if (held == null) throw new IllegalStateException("다른 앱이 소리를 쓰는 중입니다.");
            player.start(); playing = i;
            h.postDelayed(quiet, (long) ((to - from) * 1000));
            view.follow(player, parts.getJSONArray(k).getDouble(1));
        } catch (Exception e) { stop(); app.toast("들을 수 없습니다: " + e.getMessage()); }
    }

    class Wave extends View {          // 위: 왼쪽 귀, 아래: 오른쪽 귀. 노란 칸이 고른 행. 누르면 그 위치부터 재생
        final android.graphics.Paint p = new android.graphics.Paint();
        int[][] v = new int[2][0]; double from, to, a, b, base; MediaPlayer following;
        Wave(android.content.Context c) { super(c); }
        void set(String text, double from, double to, double a, double b) {
            this.from = from; this.to = to; this.a = a; this.b = b; v = new int[2][0];
            String[] sides = text.split(";");
            if (sides.length == 2) for (int s = 0; s < 2; s++) {
                String[] n = sides[s].split(",");
                v[s] = new int[n.length];
                for (int i = 0; i < n.length; i++) v[s][i] = Integer.parseInt(n[i]);
            }
            this.to = Math.max(from + 0.1, to); invalidate();
        }
        void follow(MediaPlayer m, double base) { following = m; this.base = base; invalidate(); }
        float x(double t) { return (float) ((t - from) / (to - from) * getWidth()); }
        @Override protected void onDraw(android.graphics.Canvas c) {
            float half = getHeight() / 2f;
            p.setColor(0x33FFD54F); c.drawRect(x(a), 0, x(b), getHeight(), p);
            for (int s = 0; s < 2; s++) {
                p.setColor(s == 0 ? 0xFF7FB2FF : 0xFFFFAB70);
                float mid = half * s + half / 2, w = (float) getWidth() / Math.max(1, v[s].length);
                for (int i = 0; i < v[s].length; i++) { float h = Math.max(1, v[s][i] / 255f * half * 0.48f); c.drawRect(i * w, mid - h, i * w + Math.max(1, w * 0.8f), mid + h, p); }
            }
            if (following != null && following == player) {
                float at = x(base + following.getCurrentPosition() / 1000.0);
                p.setColor(0xFFFFFFFF); c.drawRect(at - 1, 0, at + 2, getHeight(), p);
                postInvalidateDelayed(50);
            }
        }
        @Override public boolean onTouchEvent(MotionEvent e) {
            if (e.getAction() == MotionEvent.ACTION_UP && shownRow >= 0) {
                int i = shownRow; Review.this.stop();
                Review.this.play(i, from + Math.max(0, Math.min(1, e.getX() / getWidth())) * (to - from), to);
                Review.this.notifyDataSetChanged();
            }
            return true;
        }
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
        v.time.setText(Lang.t(Main.clock(r.optDouble("a")) + "~" + Main.clock(r.optDouble("b")) + (who.equals("원본") ? "" : " · " + who)));
        JSONObject k = kindInfo(kind(i));
        v.kind.setText(Lang.t((k == null ? kind(i) : k.optString("shown")) + " ▾"));
        v.kind.setOnClickListener(w -> choose(i));
        v.note.setText(Lang.t(changes.has("" + i) ? "바꿈" : r.optString("note")));
        v.note.setVisibility(v.note.getText().length() == 0 ? View.GONE : View.VISIBLE);
        v.play.setText(Lang.t(playing == i ? "■" : "▶"));
        v.play.setOnClickListener(w -> listen(i));
        old.setOnClickListener(w -> setOn(i, !on(i)));
        old.setAlpha(on(i) ? 1f : 0.6f);
        return old;
    }
}
