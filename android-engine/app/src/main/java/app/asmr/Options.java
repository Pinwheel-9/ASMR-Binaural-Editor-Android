package app.asmr;
import android.app.Activity;
import android.os.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import com.chaquo.python.Python;
import org.json.*;
import java.util.*;

public class Options extends Activity {          // 설정 화면: 첫 화면에서 분류를 고르면 그 항목만 따로 보여 줌. 항목 목록은 Python(settings.py)이 PC판 정의에서 만들어 줌
    static final String PREFS = "settings", KEY = "json";
    JSONObject schema, own;                      // own: 직접 고친 값만
    String preset, format, kbps;
    String page;                                 // 보고 있는 분류. null 이면 첫 화면
    int homeY;                                   // 첫 화면에서 보던 위치
    String shownPage = "";
    TextView note;
    ScrollView scroll;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        try {
            String saved = getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY, "");
            schema = new JSONObject(Python.getInstance().getModule("settings").callAttr("schema", saved).toString());
            own = schema.getJSONObject("values");
            preset = schema.getString("preset"); format = schema.getString("format"); kbps = schema.getString("kbps");
            if (b != null) { page = b.getString("page"); homeY = b.getInt("homeY"); }
            render();
        } catch (Exception e) {
            TextView t = new TextView(this); t.setText(Lang.t("설정을 열지 못했습니다: " + e.getMessage())); setContentView(t);
        }
    }
    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); b.putString("page", page); b.putInt("homeY", homeY); }
    @Override public void onBackPressed() { if (page != null && own != null) go(null); else super.onBackPressed(); }
    @Override public boolean onOptionsItemSelected(MenuItem m) {          // 위쪽 ← 버튼
        if (m.getItemId() != android.R.id.home) return super.onOptionsItemSelected(m);
        onBackPressed(); return true;
    }
    void go(String to) {
        if (page == null && scroll != null) homeY = scroll.getScrollY();
        page = to; scroll = null;
        try { render(); } catch (JSONException e) { throw new RuntimeException(e); }
    }

    JSONObject presetValues() throws JSONException {
        JSONArray a = schema.getJSONArray("presets");
        for (int i = 0; i < a.length(); i++)
            if (a.getJSONObject(i).getString("name").equals(preset)) return a.getJSONObject(i);
        return a.getJSONObject(0);
    }
    Object base(String key) throws JSONException {       // 고치지 않았을 때의 값
        JSONObject v = presetValues().getJSONObject("values");
        return v.has(key) ? v.get(key) : schema.getJSONObject("defaults").get(key);
    }
    boolean custom() throws JSONException {
        return own.length() > 0;          // 만들기 화면·결과 이름과 같은 기준
    }
    void showNote() throws JSONException {
        if (note == null) return;
        String text = presetValues().getString("note");
        if (custom()) text = "직접 고친 값이 있습니다(커스텀).\n" + text;
        note.setText(Lang.t(text));
    }

    TextView label(LinearLayout box, String text, float size) {
        TextView t = new TextView(this); t.setText(Lang.t(text)); t.setTextSize(size); t.setPadding(0, 16, 0, 4);
        t.setTextColor(size >= 17 ? Main.ACCENT : size <= 13 ? Main.SUB : Main.TEXT);
        box.addView(t); return t;
    }
    <T extends View> T round(T v, int color) {
        android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
        g.setColor(color); g.setCornerRadius(dp(18)); g.setStroke(Math.max(1, dp(1)), Ui.LINE); v.setBackground(g); v.setPadding(dp(14), dp(10), dp(14), dp(12)); return v;
    }
    LinearLayout card(LinearLayout box) {
        LinearLayout c = new LinearLayout(this); c.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.topMargin = dp(10); box.addView(c, p);
        return round(c, Main.GLASS);
    }
    interface Picked { void pick(int i) throws JSONException; }
    void spinner(LinearLayout box, String[] shown, final int at, final Picked done) {
        Spinner s = new Spinner(this);
        ArrayAdapter<String> a = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, shown);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        s.setAdapter(a); s.setSelection(at); box.addView(s);
        final int[] now = {at};
        s.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> p, View v, int i, long id) {
                if (i == now[0]) return;
                now[0] = i;
                try { done.pick(i); } catch (JSONException e) { throw new RuntimeException(e); }
            }
            public void onNothingSelected(AdapterView<?> p) {}
        });
    }
    static String[] strings(JSONArray a) throws JSONException {
        String[] r = new String[a.length()];
        for (int i = 0; i < r.length; i++) r[i] = a.getString(i);
        return r;
    }

    void set(String key, Object value) {
        try {
            Object b = base(key);
            boolean same = same(String.valueOf(b), String.valueOf(value));
            if (same || "".equals(value)) own.remove(key); else own.put(key, value);
            showNote();
        } catch (JSONException e) { throw new RuntimeException(e); }
    }

    static boolean same(String a, String b) {          // "5" 와 "5.0" 은 같은 값
        try { return Double.parseDouble(a) == Double.parseDouble(b); }
        catch (NumberFormatException e) { return a.equals(b); }
    }

    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    void item(LinearLayout box, JSONObject it) throws JSONException {          // 이름과 값을 한 줄에. 설명은 이름을 눌러야 보임
        final String key = it.getString("key");
        Object now = own.has(key) ? own.get(key) : base(key);
        final String name = it.getString("label"), help = it.getString("help");
        LinearLayout line = new LinearLayout(this); line.setGravity(Gravity.CENTER_VERTICAL); line.setMinimumHeight(dp(52)); box.addView(line);
        TextView t = new TextView(this); t.setText(Lang.t(help.isEmpty() ? name : name + "  ⓘ")); t.setTextSize(15); t.setTextColor(Main.TEXT); t.setPadding(0, dp(8), dp(12), dp(8));
        line.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
        if (own.has(key)) t.setTextColor(Main.ACCENT);          // 직접 고친 항목
        TextView as = null;
        if (it.getBoolean("flag")) {
            final boolean invert = it.getBoolean("invert");
            Switch s = new Switch(this); s.setContentDescription(Lang.t(name));
            int[][] states = {{android.R.attr.state_checked}, {}};
            s.setThumbTintList(new android.content.res.ColorStateList(states, new int[]{Main.ACCENT, 0xFFCFC9E0}));
            s.setTrackTintList(new android.content.res.ColorStateList(states, new int[]{0x88B69CFF, 0x44FFFFFF}));
            s.setChecked(Boolean.parseBoolean(String.valueOf(now)) != invert);
            s.setOnCheckedChangeListener((b, on) -> { set(key, on != invert); t.setTextColor(own.has(key) ? Main.ACCENT : Main.TEXT); });
            line.addView(s);
        } else {
            EditText e = new EditText(this); e.setText(String.valueOf(now)); e.setSingleLine(true); e.setGravity(Gravity.END); e.setContentDescription(Lang.t(name));
            e.setSelectAllOnFocus(true);
            e.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_SIGNED | InputType.TYPE_NUMBER_FLAG_DECIMAL);
            if (name.contains("초)")) { as = new TextView(this); as.setTextSize(12); as.setTextColor(Main.SUB); as.setGravity(Gravity.END); convert(as, String.valueOf(now)); }
            final TextView shown = as;
            e.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
                public void onTextChanged(CharSequence s, int a, int b, int c) {}
                public void afterTextChanged(Editable s) {
                    set(key, s.toString().trim()); t.setTextColor(own.has(key) ? Main.ACCENT : Main.TEXT);
                    if (shown != null) convert(shown, s.toString().trim());
                }
            });
            line.addView(e, new LinearLayout.LayoutParams(dp(88), -2));
        }
        if (as != null) box.addView(as);
        if (!help.isEmpty()) {
            final TextView h = label(box, help, 12); h.setPadding(0, 0, 0, dp(10)); h.setVisibility(View.GONE);
            t.setOnClickListener(v -> h.setVisibility(h.getVisibility() == View.GONE ? View.VISIBLE : View.GONE));
        }
    }

    static void convert(TextView t, String value) {          // 60초부터 "= 3분 20초"
        double v = 0;
        try { v = Double.parseDouble(value); } catch (NumberFormatException e) {}
        t.setText(Lang.t(v >= 60 ? "= " + Main.span(Math.round(v)) : "")); t.setVisibility(v >= 60 ? View.VISIBLE : View.GONE);
    }

    void render() throws JSONException {
        final int y = page != null ? 0 : scroll == null ? homeY : scroll.getScrollY();
        final LinearLayout box = new LinearLayout(this); box.setOrientation(LinearLayout.VERTICAL); box.setPadding(dp(16), dp(4), dp(16), dp(32));
        box.setFocusableInTouchMode(true);                  // 열자마자 자판이 뜨지 않게
        JSONObject group = null;
        JSONArray groups = schema.getJSONArray("groups");
        for (int i = 0; i < groups.length(); i++) if (groups.getJSONObject(i).getString("title").equals(page)) group = groups.getJSONObject(i);
        if (group == null) { page = null; home(box, groups); } else category(box, group);
        setTitle(page == null ? "설정" : page);
        if (getActionBar() != null) getActionBar().setDisplayHomeAsUpEnabled(true);
        scroll = new ScrollView(this); scroll.addView(box);
        FrameLayout back = new FrameLayout(this); back.addView(new Ui.Blobs(this), -1, -1); back.addView(scroll, -1, -1); setContentView(back);
        box.requestFocus();
        scroll.post(() -> scroll.scrollTo(0, y));
        if (!java.util.Objects.equals(page, shownPage)) { shownPage = page; Ui.enter(box); }          // 분류를 옮길 때만 움직임
    }

    void home(LinearLayout box, JSONArray groups) throws JSONException {          // 자주 쓰는 것 + 분류 목록
        TextView help = label(box, "항목 이름(ⓘ)을 누르면 설명이 나옵니다. 색이 바뀐 항목은 직접 고친 값입니다.", 12); help.setPadding(dp(4), dp(8), dp(4), 0);
        LinearLayout c = card(box);
        label(c, "프리셋", 17);
        JSONArray presets = schema.getJSONArray("presets");
        final String[] names = new String[presets.length()];
        for (int i = 0; i < names.length; i++) names[i] = presets.getJSONObject(i).getString("name");
        spinner(c, names, Arrays.asList(names).indexOf(preset), new Picked() { public void pick(int i) throws JSONException {
            preset = names[i];
            JSONObject v = presetValues().getJSONObject("values");     // PC판처럼 프리셋에 든 값만 새로 덮음
            for (Iterator<String> k = v.keys(); k.hasNext(); ) own.remove(k.next());
            render();
        }});
        note = label(c, "", 13); showNote();

        c = card(box);
        label(c, "저장 형식", 17);
        final String[] formats = strings(schema.getJSONArray("formats"));
        spinner(c, formats, Arrays.asList(formats).indexOf(format), new Picked() { public void pick(int i) { format = formats[i]; } });
        label(c, "비트레이트 (wav·flac 제외)", 15);
        final String[] rates = strings(schema.getJSONArray("bitrates"));
        String[] shown = new String[rates.length];
        for (int i = 0; i < rates.length; i++) shown[i] = rates[i].equals("source") ? "원본과 같게" : rates[i] + "kbps";
        spinner(c, shown, Arrays.asList(rates).indexOf(kbps), new Picked() { public void pick(int i) { kbps = rates[i]; } });
        JSONArray top = schema.getJSONArray("top");
        for (int i = 0; i < top.length(); i++) item(c, top.getJSONObject(i));

        label(box, "세부 설정", 17).setPadding(dp(4), dp(20), 0, 0);
        for (int i = 0; i < groups.length(); i++) {
            JSONObject g = groups.getJSONObject(i);
            final String title = g.getString("title");
            int changed = 0;
            JSONArray parts = g.getJSONArray("sections");
            for (int p = 0; p < parts.length(); p++) {
                JSONArray items = parts.getJSONObject(p).getJSONArray("items");
                for (int k = 0; k < items.length(); k++) if (own.has(items.getJSONObject(k).getString("key"))) changed++;
            }
            LinearLayout row = new LinearLayout(this); row.setGravity(Gravity.CENTER_VERTICAL); round(row, Main.CARD);
            row.setPadding(dp(16), 0, dp(16), 0); row.setMinimumHeight(dp(50));
            LinearLayout.LayoutParams gap = new LinearLayout.LayoutParams(-1, -2); gap.topMargin = dp(8); box.addView(row, gap);
            TextView t = new TextView(this); t.setText(Lang.t(title)); t.setTextSize(14); t.setTextColor(Main.TEXT); row.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
            TextView n = new TextView(this); n.setText(Lang.t((changed > 0 ? "바꿈 " + changed + "  " : "") + "›")); n.setTextSize(changed > 0 ? 14 : 20);
            n.setTextColor(changed > 0 ? Main.ACCENT : Main.SUB); row.addView(n);
            row.setBackground(Ui.ripple(row.getBackground())); row.setOnClickListener(v -> go(title)); Ui.press(row);
        }

        Button reset = new Button(this); reset.setText(Lang.t("고친 값을 프리셋대로 되돌리기")); round(reset, Main.SOFT).setAllCaps(false); reset.setTextSize(14); reset.setTextColor(Main.TEXT); Ui.press(reset);
        LinearLayout.LayoutParams gap = new LinearLayout.LayoutParams(-1, -2); gap.topMargin = dp(20); box.addView(reset, gap);
        reset.setOnClickListener(v -> {
            own = new JSONObject();
            try { render(); } catch (JSONException e) { throw new RuntimeException(e); }
        });
    }

    void category(LinearLayout box, JSONObject group) throws JSONException {          // 한 분류의 항목만
        note = null;
        JSONArray parts = group.getJSONArray("sections");
        for (int p = 0; p < parts.length(); p++) {
            JSONObject part = parts.getJSONObject(p);
            LinearLayout c = card(box);
            label(c, part.getString("title"), 13).setTextColor(Main.ACCENT);
            JSONArray items = part.getJSONArray("items");
            for (int k = 0; k < items.length(); k++) item(c, items.getJSONObject(k));
        }
    }

    @Override protected void onPause() {            // 화면을 벗어날 때 저장
        super.onPause();
        if (own == null) return;
        try {
            String text = new JSONObject().put("preset", preset).put("format", format).put("kbps", kbps)
                .put("custom", custom()).put("values", own).toString();
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY, text).apply();
            String wrong = Python.getInstance().getModule("settings").callAttr("check", text).toString();
            if (!wrong.isEmpty()) Toast.makeText(this, Lang.t(wrong), Toast.LENGTH_LONG).show();
        } catch (JSONException e) { throw new RuntimeException(e); }
    }
}
