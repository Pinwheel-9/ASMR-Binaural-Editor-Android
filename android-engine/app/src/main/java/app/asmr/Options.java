package app.asmr;
import android.app.Activity;
import android.os.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import com.chaquo.python.Python;
import org.json.*;
import java.util.*;

public class Options extends Activity {          // 설정 화면: 항목 목록은 Python(settings.py)이 PC판 정의에서 만들어 줌
    static final String PREFS = "settings", KEY = "json";
    JSONObject schema, own;                      // own: 직접 고친 값만
    String preset, format, kbps;
    final Set<String> open = new HashSet<>();
    TextView note;
    ScrollView scroll;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        try {
            String saved = getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY, "");
            schema = new JSONObject(Python.getInstance().getModule("settings").callAttr("schema", saved).toString());
            own = schema.getJSONObject("values");
            preset = schema.getString("preset"); format = schema.getString("format"); kbps = schema.getString("kbps");
            if (b != null && b.getStringArrayList("open") != null) open.addAll(b.getStringArrayList("open"));
            render();
        } catch (Exception e) {
            TextView t = new TextView(this); t.setText("설정을 열지 못했습니다: " + e.getMessage()); setContentView(t);
        }
    }
    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); b.putStringArrayList("open", new ArrayList<>(open)); }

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
        JSONObject v = presetValues().getJSONObject("values");
        for (Iterator<String> it = own.keys(); it.hasNext(); ) if (v.has(it.next())) return true;
        return false;
    }
    void showNote() throws JSONException {
        String text = presetValues().getString("note");
        if (custom()) text = "직접 고친 값이 있습니다(커스텀).\n" + text;
        note.setText(text);
    }

    TextView label(LinearLayout box, String text, float size) {
        TextView t = new TextView(this); t.setText(text); t.setTextSize(size); t.setPadding(0, 16, 0, 4);
        t.setTextColor(size >= 17 ? Main.ACCENT : size <= 13 ? Main.SUB : Main.TEXT);
        box.addView(t); return t;
    }
    <T extends View> T round(T v, int color) {
        android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
        g.setColor(color); g.setCornerRadius(48); v.setBackground(g); v.setPadding(40, 24, 40, 32); return v;
    }
    LinearLayout card(LinearLayout box) {
        LinearLayout c = new LinearLayout(this); c.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2); p.topMargin = 36; box.addView(c, p);
        return round(c, Main.CARD);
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

    void item(LinearLayout box, JSONObject it) throws JSONException {
        final String key = it.getString("key");
        Object now = own.has(key) ? own.get(key) : base(key);
        if (it.getBoolean("flag")) {
            final boolean invert = it.getBoolean("invert");
            Switch s = new Switch(this); s.setText(it.getString("label")); s.setTextSize(15); s.setPadding(0, 16, 0, 4);
            s.setChecked(Boolean.parseBoolean(String.valueOf(now)) != invert);
            s.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
                public void onCheckedChanged(CompoundButton b, boolean on) { set(key, on != invert); }
            });
            box.addView(s);
        } else {
            label(box, it.getString("label"), 15);
            EditText e = new EditText(this); e.setText(String.valueOf(now)); e.setSingleLine(true);
            e.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_SIGNED | InputType.TYPE_NUMBER_FLAG_DECIMAL);
            e.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
                public void onTextChanged(CharSequence s, int a, int b, int c) {}
                public void afterTextChanged(Editable s) { set(key, s.toString().trim()); }
            });
            box.addView(e);
        }
        String help = it.getString("help");
        if (!help.isEmpty()) label(box, help, 12).setPadding(0, 0, 0, 8);
    }

    void render() throws JSONException {
        final int y = scroll == null ? 0 : scroll.getScrollY();
        final LinearLayout box = new LinearLayout(this); box.setOrientation(LinearLayout.VERTICAL); box.setPadding(48, 32, 48, 96);
        box.setFocusableInTouchMode(true);                  // 열자마자 자판이 뜨지 않게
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
        label(c, "비트레이트 (m4a·aac)", 17);
        final String[] rates = strings(schema.getJSONArray("bitrates"));
        String[] shown = new String[rates.length];
        for (int i = 0; i < rates.length; i++) shown[i] = rates[i].equals("source") ? "원본과 같게" : rates[i] + "kbps";
        spinner(c, shown, Arrays.asList(rates).indexOf(kbps), new Picked() { public void pick(int i) { kbps = rates[i]; } });
        JSONArray top = schema.getJSONArray("top");
        for (int i = 0; i < top.length(); i++) item(c, top.getJSONObject(i));

        Button reset = new Button(this); reset.setText("고친 값을 프리셋대로 되돌리기"); box.addView(reset); round(reset, Main.SOFT).setAllCaps(false);
        reset.setOnClickListener(new View.OnClickListener() { public void onClick(View v) {
            own = new JSONObject();
            try { render(); } catch (JSONException e) { throw new RuntimeException(e); }
        }});

        label(box, "세부 설정", 17);
        JSONArray groups = schema.getJSONArray("groups");
        for (int i = 0; i < groups.length(); i++) {
            final JSONObject g = groups.getJSONObject(i);
            final String title = g.getString("title");
            final Button head = new Button(this); head.setAllCaps(false);
            final LinearLayout inner = new LinearLayout(this); inner.setOrientation(LinearLayout.VERTICAL);
            round(head, Main.SOFT).setGravity(Gravity.START); head.setTextColor(Main.TEXT); round(inner, Main.CARD);
            LinearLayout.LayoutParams gap = new LinearLayout.LayoutParams(-1, -2); gap.topMargin = 24;
            box.addView(head, gap); box.addView(inner);
            final Runnable fill = new Runnable() { public void run() {
                boolean on = open.contains(title);
                head.setText((on ? "▼ " : "▶ ") + title);
                inner.removeAllViews();
                inner.setVisibility(on ? View.VISIBLE : View.GONE);
                if (!on) return;
                try {
                    JSONArray parts = g.getJSONArray("sections");
                    for (int p = 0; p < parts.length(); p++) {
                        JSONObject part = parts.getJSONObject(p);
                        label(inner, "■ " + part.getString("title"), 15);
                        JSONArray items = part.getJSONArray("items");
                        for (int k = 0; k < items.length(); k++) item(inner, items.getJSONObject(k));
                    }
                } catch (JSONException e) { throw new RuntimeException(e); }
            }};
            head.setOnClickListener(new View.OnClickListener() { public void onClick(View v) {
                if (!open.remove(title)) open.add(title);
                fill.run();
            }});
            fill.run();
        }
        scroll = new ScrollView(this); scroll.addView(box); setContentView(scroll);
        scroll.post(new Runnable() { public void run() { scroll.scrollTo(0, y); } });
    }

    @Override protected void onPause() {            // 화면을 벗어날 때 저장
        super.onPause();
        if (own == null) return;
        try {
            String text = new JSONObject().put("preset", preset).put("format", format).put("kbps", kbps)
                .put("custom", custom()).put("values", own).toString();
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY, text).apply();
            String wrong = Python.getInstance().getModule("settings").callAttr("check", text).toString();
            if (!wrong.isEmpty()) Toast.makeText(this, wrong, Toast.LENGTH_LONG).show();
        } catch (JSONException e) { throw new RuntimeException(e); }
    }
}
