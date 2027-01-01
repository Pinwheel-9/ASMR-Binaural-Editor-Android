package app.asmr;
import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONObject;
import java.io.*;
import java.util.*;
import java.util.regex.*;

final class Lang {          // 화면 번역: 코드는 한국어 원문, 보여 줄 때만 바꿈(PC판 i18n.py 의 tr 과 같은 규칙)
    static final String[] CODES = {"auto", "ko", "en", "ja", "zh"};
    static final String[] NAMES = {"시스템 언어", "한국어", "English", "日本語", "中文"};
    private static final Pattern HANGUL = Pattern.compile("[가-힣]"), SEP = Pattern.compile("\n| · |, |\\s*→\\s*"), SLOT = Pattern.compile("\\{(\\d*)\\}"), UNIT = Pattern.compile(" ?\\((초|dB|개|0~1|최대 dB)\\)$");
    private static final Map<String, String> exact = new HashMap<>(), cache = new HashMap<>();
    private static final List<Object[]> patterns = new ArrayList<>();
    private static final List<String> prefixes = new ArrayList<>();

    private static final Pattern SPAN = Pattern.compile("(?:\\d+(?:시간|분|초) ?)+");
    static String choice(Context c) { return c.getSharedPreferences("ui", Context.MODE_PRIVATE).getString("lang", "auto"); }
    static void load(Context c) {
        String code = choice(c);
        if (code.equals("auto")) code = Locale.getDefault().getLanguage();
        if (!Arrays.asList(CODES).contains(code)) code = "en";
        Map<String, String> found = new LinkedHashMap<>();
        if (!code.equals("ko")) for (String name : new String[]{code, "app_" + code}) try (InputStream in = c.getAssets().open("lang/" + name + ".json")) {
            ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] part = new byte[8192];
            for (int n; (n = in.read(part)) > 0; ) b.write(part, 0, n);
            JSONObject all = new JSONObject(b.toString("UTF-8").replace("\uFEFF", ""));
            if (all.has("strings")) all = all.getJSONObject("strings");
            for (Iterator<String> k = all.keys(); k.hasNext(); ) { String key = k.next(); found.put(key, all.getString(key)); }
        } catch (Exception e) {}
        use(found);
    }
    static synchronized void use(Map<String, String> found) {
        exact.clear(); cache.clear(); patterns.clear(); prefixes.clear();
        for (Map.Entry<String, String> e : found.entrySet()) {
            if (e.getValue().isEmpty()) continue;
            exact.put(e.getKey(), e.getValue());
            if (UNIT.matcher(e.getKey()).find()) exact.putIfAbsent(UNIT.matcher(e.getKey()).replaceAll(""), e.getValue().replaceAll(" ?\\([^()]*\\)$", ""));
        }
        for (Map.Entry<String, String> e : new ArrayList<>(exact.entrySet())) exact.putIfAbsent(e.getKey().trim(), e.getValue().trim());
        for (Map.Entry<String, String> e : exact.entrySet()) {
            String key = e.getKey();
            if (key.contains("{}") && HANGUL.matcher(key).find()) {
                StringBuilder rx = new StringBuilder(); int literal = 0;
                String[] parts = key.split("\\{\\}", -1);
                for (int i = 0; i < parts.length; i++) { if (i > 0) rx.append("(.*?)"); rx.append(Pattern.quote(parts[i])); literal += parts[i].length(); }
                patterns.add(new Object[]{literal, Pattern.compile(rx.toString(), key.contains("\n") ? Pattern.DOTALL : 0), e.getValue()});
            } else if (key.length() >= 6) prefixes.add(key);
        }
        patterns.sort((a, b) -> (int) b[0] - (int) a[0]);
        prefixes.sort((a, b) -> b.length() - a.length());
    }
    static synchronized String t(String s) {
        if (s == null || exact.isEmpty() || !HANGUL.matcher(s).find()) return s;
        String out = cache.get(s);
        if (out == null) { out = tr(s); if (cache.size() > 4000) cache.clear(); cache.put(s, out); }
        return out;
    }
    static CharSequence t(CharSequence s) {          // 바뀐 것이 없으면 색 꾸밈이 남도록 원래 것을 돌려줌
        if (s == null) return null;
        String was = s.toString(), now = t(was);
        return now.equals(was) ? s : now;
    }
    private static String tr(String text) {
        if (!HANGUL.matcher(text).find()) return text;
        String hit = exact.get(text);
        if (hit != null) return hit;
        String core = text.trim();
        if (!core.equals(text)) { int at = text.indexOf(core); return text.substring(0, at) + tr(core) + text.substring(at + core.length()); }
        if (SPAN.matcher(text).matches() && exact.containsKey("@h"))          // 걸린 시간 '1시간 2분 3초'
            return text.replace("시간", exact.get("@h")).replace("분", exact.get("@m")).replace("초", exact.get("@s"));
        for (Object[] p : patterns) {
            Matcher m = ((Pattern) p[1]).matcher(text);
            if (!m.matches()) continue;
            Matcher slot = SLOT.matcher((String) p[2]); StringBuffer b = new StringBuffer(); int next = 0;
            while (slot.find()) {
                int i = slot.group(1).isEmpty() ? next++ : Integer.parseInt(slot.group(1));
                slot.appendReplacement(b, Matcher.quoteReplacement(i < m.groupCount() ? tr(m.group(i + 1)) : ""));
            }
            slot.appendTail(b); return b.toString();
        }
        if ("▶▼●−+✓✕＋★".indexOf(text.charAt(0)) >= 0 && text.length() > 1) return text.charAt(0) + tr(text.substring(1));
        int colon = text.indexOf(": ");
        if (colon > 0 && colon < text.length() - 2) {
            String head = text.substring(0, colon), tail = text.substring(colon + 2), h = tr(head), u = tr(tail), label = exact.get(text.substring(0, colon + 1));
            if (label != null) return label + " " + u;
            if (!h.equals(head) || !u.equals(tail)) return h + ": " + u;
        }
        Matcher sep = SEP.matcher(text);
        if (sep.find()) {
            StringBuilder b = new StringBuilder(); int last = 0;
            do { b.append(tr(text.substring(last, sep.start()))).append(sep.group()); last = sep.end(); } while (sep.find());
            return b.append(tr(text.substring(last))).toString();
        }
        for (String k : prefixes) if (text.startsWith(k)) return exact.get(k) + " " + tr(text.substring(k.length()).trim());
        return text;
    }
}
