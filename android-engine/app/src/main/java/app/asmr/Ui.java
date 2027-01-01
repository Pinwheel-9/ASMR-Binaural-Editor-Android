package app.asmr;
import android.animation.*;
import android.content.Context;
import android.graphics.*;
import android.graphics.drawable.*;
import android.os.SystemClock;
import android.view.*;
import android.view.animation.*;
import android.widget.*;

final class Ui {          // 화면 꾸밈 부품: 배경 블롭, 누름·등장 움직임, 아이콘, 탭 막대, 진행 링, 파형, 로그 창
    static final int PINK = 0xFFFF9BCB, BLUE = 0xFF7FB5FF, ORANGE = 0xFFFFB372, GOOD = 0xFF7EE0B0, LINE = 0x1FFFFFFF;

    static int dp(Context c, float v) { return Math.round(v * c.getResources().getDisplayMetrics().density); }
    static int alpha(int color, int a) { return (color & 0x00FFFFFF) | (a << 24); }

    // ───── 배경·모양 ─────
    static GradientDrawable box(Context c, int color, float radius, int stroke) {
        GradientDrawable g = new GradientDrawable(); g.setColor(color); g.setCornerRadius(dp(c, radius));
        if (stroke != 0) g.setStroke(Math.max(1, dp(c, 1)), stroke);
        return g;
    }
    static GradientDrawable gradient(Context c, int from, int to, float radius) {
        GradientDrawable g = new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, new int[]{from, to});
        g.setCornerRadius(dp(c, radius)); return g;
    }
    static Drawable ripple(Drawable d) { return new RippleDrawable(android.content.res.ColorStateList.valueOf(0x33FFFFFF), d, null); }

    // ───── 움직임 ─────
    static void press(View v) {          // 누르면 살짝 눌렸다가 튕겨 올라옴
        StateListAnimator s = new StateListAnimator();
        s.addState(new int[]{android.R.attr.state_pressed}, scale(v, 0.95f, 80, null));
        s.addState(new int[]{}, scale(v, 1f, 260, new OvershootInterpolator(3f)));
        v.setStateListAnimator(s);
    }
    private static Animator scale(View v, float to, long ms, TimeInterpolator how) {
        ObjectAnimator a = ObjectAnimator.ofPropertyValuesHolder(v, PropertyValuesHolder.ofFloat("scaleX", to), PropertyValuesHolder.ofFloat("scaleY", to));
        a.setDuration(ms); if (how != null) a.setInterpolator(how); return a;
    }
    static void enter(ViewGroup box) {          // 화면을 바꾸면 위에서부터 차례로 떠오름
        for (int i = 0; i < box.getChildCount(); i++) {
            View v = box.getChildAt(i);
            v.setAlpha(0f); v.setTranslationY(dp(box.getContext(), 16));
            v.animate().alpha(1f).translationY(0).setStartDelay(Math.min(i, 9) * 40L).setDuration(300).setInterpolator(new DecelerateInterpolator());
        }
    }
    static void pop(View v) {
        v.setScaleX(0.6f); v.setScaleY(0.6f); v.setAlpha(0f);
        v.animate().scaleX(1f).scaleY(1f).alpha(1f).setDuration(380).setInterpolator(new OvershootInterpolator(2.2f));
    }

    static class Blobs extends View {          // 천천히 떠다니는 색 덩어리. 작업 중에는 CPU를 아끼려고 드물게 그림
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RadialGradient[] shade = new RadialGradient[4];
        private final int[] color = {0x4DB69CFF, 0x38FF9BCB, 0x307FB5FF, 0x266EE7D8};
        private final float[][] at = {{0.08f, 0.10f, 0.75f}, {0.95f, 0.30f, 0.65f}, {0.15f, 0.72f, 0.70f}, {0.88f, 0.92f, 0.60f}};      // x, y, 크기
        Blobs(Context c) { super(c); setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO); }
        @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
            for (int i = 0; i < 4; i++) shade[i] = new RadialGradient(0, 0, Math.max(1, w * at[i][2]), color[i], color[i] & 0x00FFFFFF, Shader.TileMode.CLAMP);
        }
        @Override protected void onDraw(Canvas canvas) {
            int w = getWidth(), h = getHeight();
            if (shade[0] == null) return;
            canvas.drawColor(Main.BG);
            boolean move = ValueAnimator.areAnimatorsEnabled();
            double t = move ? SystemClock.uptimeMillis() / 1000.0 : 0;
            for (int i = 0; i < 4; i++) {
                float x = at[i][0] * w + (float) Math.sin(t * (0.23 + i * 0.05) + i * 2) * w * 0.14f;
                float y = at[i][1] * h + (float) Math.cos(t * (0.17 + i * 0.04) + i) * h * 0.07f;
                float r = w * at[i][2] * (1f + 0.08f * (float) Math.sin(t * 0.4 + i));
                paint.setShader(shade[i]);
                canvas.save(); canvas.translate(x, y); canvas.scale(r / (w * at[i][2]), r / (w * at[i][2])); canvas.drawCircle(0, 0, w * at[i][2], paint); canvas.restore();
            }
            if (move) postInvalidateDelayed(Work.busy ? 250 : 50);
        }
    }

    // ───── 아이콘(24×24 선 그림) ─────
    static final int MAKE = 0, ACTIVITY = 1, FOLDER = 2, GRID = 3, SLIDERS = 4, PLAY = 5, PAUSE = 6, PLUS = 7, CHECK = 8, CROSS = 9,
        BULB = 10, PERSON = 11, PEOPLE = 12, LINK = 13, WORDS = 14, FILE = 15, CHEVRON = 16, BOLT = 17, BELL = 18, CHIP = 19, DOWN = 20;
    static class Icon extends Drawable {
        private final int kind, size; private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Icon(Context c, int kind, int color, float dpSize) {
            this.kind = kind; size = dp(c, dpSize);
            p.setColor(color); p.setStrokeWidth(1.9f); p.setStrokeCap(Paint.Cap.ROUND); p.setStrokeJoin(Paint.Join.ROUND);
        }
        void color(int c) { p.setColor(c); invalidateSelf(); }
        @Override public int getIntrinsicWidth() { return size; }
        @Override public int getIntrinsicHeight() { return size; }
        @Override public void setAlpha(int a) { p.setAlpha(a); }
        @Override public void setColorFilter(ColorFilter f) { p.setColorFilter(f); }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
        private void line(Canvas c, float... v) {
            Path path = new Path(); path.moveTo(v[0], v[1]);
            for (int i = 2; i + 1 < v.length; i += 2) path.lineTo(v[i], v[i + 1]);
            c.drawPath(path, p);
        }
        @Override public void draw(Canvas c) {
            Rect b = getBounds(); float k = Math.min(b.width(), b.height()) / 24f;
            c.save(); c.translate(b.exactCenterX() - 12 * k, b.exactCenterY() - 12 * k); c.scale(k, k);
            p.setStyle(Paint.Style.STROKE);
            switch (kind) {
                case MAKE: c.drawArc(4, 4, 20, 20, 180, 180, false, p); line(c, 4, 12, 4, 17); line(c, 20, 12, 20, 17);
                    p.setStyle(Paint.Style.FILL); c.drawRoundRect(3, 13, 8, 20, 2, 2, p); c.drawRoundRect(16, 13, 21, 20, 2, 2, p); break;
                case ACTIVITY: line(c, 3, 12, 7, 12, 10, 5, 14, 19, 17, 12, 21, 12); break;
                case FOLDER: { Path f = new Path(); f.moveTo(3, 7); f.lineTo(3, 18); f.quadTo(3, 20, 5, 20); f.lineTo(19, 20); f.quadTo(21, 20, 21, 18); f.lineTo(21, 9); f.quadTo(21, 7, 19, 7);
                    f.lineTo(12, 7); f.lineTo(10, 4); f.lineTo(5, 4); f.quadTo(3, 4, 3, 6); f.close(); c.drawPath(f, p); break; }
                case GRID: for (int x = 0; x < 2; x++) for (int y = 0; y < 2; y++) c.drawRoundRect(4 + x * 9, 4 + y * 9, 11 + x * 9, 11 + y * 9, 2, 2, p); break;
                case SLIDERS: line(c, 4, 7, 20, 7); line(c, 4, 17, 20, 17); p.setStyle(Paint.Style.FILL); c.drawCircle(9, 7, 3, p); c.drawCircle(15, 17, 3, p); break;
                case PLAY: { p.setStyle(Paint.Style.FILL_AND_STROKE); line(c, 8, 5, 19, 12, 8, 19, 8, 5); break; }
                case PAUSE: p.setStyle(Paint.Style.FILL); c.drawRoundRect(6, 5, 10, 19, 1.5f, 1.5f, p); c.drawRoundRect(14, 5, 18, 19, 1.5f, 1.5f, p); break;
                case PLUS: line(c, 12, 5, 12, 19); line(c, 5, 12, 19, 12); break;
                case CHECK: line(c, 5, 13, 10, 18, 19, 7); break;
                case CROSS: line(c, 6, 6, 18, 18); line(c, 18, 6, 6, 18); break;
                case BULB: c.drawArc(6, 3, 18, 15, 130, 280, false, p); line(c, 8.2f, 13.6f, 10, 16, 14, 16, 15.8f, 13.6f); line(c, 10, 19, 14, 19); line(c, 11, 21.5f, 13, 21.5f); break;
                case PERSON: c.drawCircle(12, 8, 4, p); c.drawArc(4.5f, 14, 19.5f, 27, 200, 140, false, p); break;
                case PEOPLE: c.drawCircle(8.5f, 9, 3.3f, p); c.drawCircle(16.5f, 9, 3.3f, p); c.drawArc(2.5f, 14, 14.5f, 25, 205, 130, false, p); c.drawArc(10.5f, 14, 22.5f, 25, 260, 75, false, p); break;
                case LINK: c.save(); c.rotate(-45, 12, 12); c.drawRoundRect(2.5f, 9, 13.5f, 15, 3, 3, p); c.drawRoundRect(10.5f, 9, 21.5f, 15, 3, 3, p); c.restore(); break;
                case WORDS: line(c, 4, 6, 20, 6); line(c, 4, 11, 20, 11); line(c, 4, 16, 14, 16); break;
                case FILE: line(c, 6, 3, 14, 3, 19, 8, 19, 21, 6, 21, 6, 3); line(c, 14, 3, 14, 8, 19, 8); break;
                case CHEVRON: line(c, 9, 6, 15, 12, 9, 18); break;
                case BOLT: line(c, 13, 3, 5, 14, 11, 14, 10, 21, 19, 10, 13, 10, 13, 3); break;
                case BELL: c.drawArc(6, 4, 18, 16, 180, 180, false, p); line(c, 6, 10, 6, 15, 4, 18, 20, 18, 18, 15, 18, 10); line(c, 10, 21, 14, 21); break;
                case CHIP: c.drawRoundRect(6, 6, 18, 18, 2, 2, p); c.drawRect(10, 10, 14, 14, p);
                    for (int i = 9; i <= 15; i += 6) { line(c, i, 3, i, 6); line(c, i, 18, i, 21); line(c, 3, i, 6, i); line(c, 18, i, 21, i); } break;
                case DOWN: line(c, 6, 9, 12, 15, 18, 9); break;
            }
            c.restore();
        }
    }
    static ImageView icon(Context c, int kind, int color, float dpSize) {
        ImageView v = new ImageView(c); v.setImageDrawable(new Icon(c, kind, color, dpSize)); return v;
    }

    static class Logo extends View {          // 좌우 귀에서 번지는 소리 물결
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Logo(Context c) { super(c); setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO); }
        @Override protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight();
            p.setStyle(Paint.Style.FILL); p.setShader(new LinearGradient(0, 0, w, h, Main.ACCENT, PINK, Shader.TileMode.CLAMP));
            c.drawRoundRect(0, 0, w, h, w * 0.3f, h * 0.3f, p);
            p.setShader(null); p.setColor(Main.BG);
            float[] tall = {0.22f, 0.46f, 0.66f, 0.30f, 0.66f, 0.46f, 0.22f};
            for (int i = 0; i < tall.length; i++) {
                float x = w * (0.2f + i * 0.1f);
                c.drawRoundRect(x - w * 0.03f, h * (0.5f - tall[i] / 2), x + w * 0.03f, h * (0.5f + tall[i] / 2), w * 0.03f, w * 0.03f, p);
            }
        }
    }

    // ───── 미끄러지는 선택 표시가 있는 탭 막대(아래 탭·작업 종류) ─────
    static class Tabs extends LinearLayout {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final ImageView[] icons; private final TextView[] names; private final View[] cells;
        private float pos = 0; private int at = 0; private ValueAnimator move; private final boolean bottom;
        int badge, badgeAt = -1; boolean pulse;
        Tabs(Context c, String[] label, int[] kind, boolean bottom, java.util.function.IntConsumer click) {
            super(c); this.bottom = bottom; setWillNotDraw(false);
            icons = new ImageView[label.length]; names = new TextView[label.length]; cells = new View[label.length];
            for (int i = 0; i < label.length; i++) {
                final int n = i;
                LinearLayout cell = new LinearLayout(c); cell.setOrientation(VERTICAL); cell.setGravity(Gravity.CENTER_HORIZONTAL);
                cell.setPadding(0, dp(c, bottom ? 8 : 9), 0, dp(c, bottom ? 8 : 8)); cell.setContentDescription(Lang.t(label[i]));
                icons[i] = icon(c, kind[i], Main.SUB, bottom ? 22 : 20); cell.addView(icons[i], new LayoutParams(dp(c, 48), dp(c, bottom ? 26 : 22)));
                names[i] = new TextView(c); names[i].setText(Lang.t(label[i])); names[i].setTextSize(bottom ? 11 : 12); names[i].setGravity(Gravity.CENTER);
                names[i].setPadding(0, dp(c, 3), 0, 0); names[i].setSingleLine(true); cell.addView(names[i], new LayoutParams(-1, -2));
                cell.setOnClickListener(v -> { v.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP); click.accept(n); });
                press(cell); cells[i] = cell; addView(cell, new LayoutParams(0, -2, 1));
            }
        }
        void set(int i) { at = i; pos = i; paint(); }
        void select(int i) {
            if (i == at) return;
            at = i;
            if (move != null) move.cancel();
            move = ValueAnimator.ofFloat(pos, i); move.setDuration(320); move.setInterpolator(new OvershootInterpolator(1.1f));
            move.addUpdateListener(a -> { pos = (float) a.getAnimatedValue(); invalidate(); });
            move.start(); paint();
        }
        private void paint() {
            for (int i = 0; i < names.length; i++) {
                boolean on = i == at;
                ((Icon) icons[i].getDrawable()).color(on ? Main.ACCENT : Main.SUB);
                names[i].setTextColor(on ? Main.TEXT : Main.SUB); names[i].setTypeface(on ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
                cells[i].setSelected(on);
            }
            invalidate();
        }
        @Override protected void onDraw(Canvas c) {
            float w = (float) getWidth() / names.length, x = pos * w;
            p.setStyle(Paint.Style.FILL);
            if (bottom) {          // 아이콘 뒤의 알약 모양
                float cx = x + w / 2, half = dp(getContext(), 28);
                p.setColor(0x33B69CFF); c.drawRoundRect(cx - half, dp(getContext(), 6), cx + half, dp(getContext(), 36), dp(getContext(), 15), dp(getContext(), 15), p);
            } else {
                float in = dp(getContext(), 4);
                p.setColor(0x38B69CFF); c.drawRoundRect(x + in, in, x + w - in, getHeight() - in, dp(getContext(), 13), dp(getContext(), 13), p);
            }
        }
        @Override protected void dispatchDraw(Canvas c) {
            super.dispatchDraw(c);
            if (badgeAt < 0 || (badge == 0 && !pulse)) return;          // 진행 탭의 남은 작업 수와 깜빡이는 점
            float w = (float) getWidth() / names.length, x = badgeAt * w + w / 2 + dp(getContext(), 16), y = dp(getContext(), 11);
            float wave = pulse && ValueAnimator.areAnimatorsEnabled() ? (SystemClock.uptimeMillis() % 1400) / 1400f : 0;
            p.setStyle(Paint.Style.FILL);
            if (pulse) { p.setColor(alpha(PINK, (int) (120 * (1 - wave)))); c.drawCircle(x, y, dp(getContext(), 7 + 7 * wave), p); }
            p.setColor(PINK); c.drawCircle(x, y, dp(getContext(), 7), p);
            if (badge > 0) {
                p.setColor(Main.BG); p.setTextSize(dp(getContext(), 10)); p.setTextAlign(Paint.Align.CENTER); p.setFakeBoldText(true);
                c.drawText(badge > 9 ? "9+" : "" + badge, x, y + dp(getContext(), 3.5f), p); p.setFakeBoldText(false);
            }
            if (pulse && ValueAnimator.areAnimatorsEnabled()) postInvalidateDelayed(100);
        }
    }

    static class Flow extends ViewGroup {          // 글자 길이에 맞춰 옆으로 채우고 넘치면 다음 줄
        Flow(Context c) { super(c); }
        @Override protected void onMeasure(int ws, int hs) {
            int room = MeasureSpec.getSize(ws), x = 0, y = 0, tall = 0, gap = dp(getContext(), 6);
            for (int i = 0; i < getChildCount(); i++) {
                View v = getChildAt(i);
                v.measure(MeasureSpec.makeMeasureSpec(room, MeasureSpec.AT_MOST), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                if (x > 0 && x + v.getMeasuredWidth() > room) { x = 0; y += tall + gap; tall = 0; }
                x += v.getMeasuredWidth() + gap; tall = Math.max(tall, v.getMeasuredHeight());
            }
            setMeasuredDimension(room, y + tall);
        }
        @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int room = r - l, x = 0, y = 0, tall = 0, gap = dp(getContext(), 6);
            for (int i = 0; i < getChildCount(); i++) {
                View v = getChildAt(i);
                if (x > 0 && x + v.getMeasuredWidth() > room) { x = 0; y += tall + gap; tall = 0; }
                v.layout(x, y, x + v.getMeasuredWidth(), y + v.getMeasuredHeight());
                x += v.getMeasuredWidth() + gap; tall = Math.max(tall, v.getMeasuredHeight());
            }
        }
    }

    static class Ring extends View {          // 진행률 고리. 값이 바뀌면 부드럽게 따라감
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private float goal = -1, now = 0;
        boolean paused;
        private SweepGradient sweep;
        Ring(Context c) { super(c); }
        @Override protected void onSizeChanged(int w, int h, int ow, int oh) { sweep = null; }
        void set(int percent) {          // -1: 얼마나 남았는지 모르는 단계
            goal = percent;
            setContentDescription(percent < 0 ? "처리 중" : "처리 " + percent + "퍼센트");
            invalidate();
        }
        @Override protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight(), stroke = dp(getContext(), 11), r = Math.min(w, h) / 2 - stroke, cx = w / 2, cy = h / 2;
            boolean move = ValueAnimator.areAnimatorsEnabled();
            long ms = paused ? 0 : SystemClock.uptimeMillis();
            if (goal >= 0) now = move ? now + (goal - now) * 0.18f : goal;
            if (sweep == null) sweep = new SweepGradient(cx, cy, new int[]{Main.ACCENT, PINK, BLUE, Main.ACCENT}, null);
            p.setStyle(Paint.Style.STROKE); p.setStrokeCap(Paint.Cap.ROUND); p.setStrokeWidth(stroke); p.setShader(null);
            p.setColor(LINE); c.drawCircle(cx, cy, r, p);
            float from = goal < 0 ? (ms % 1600) / 1600f * 360 : -90, arc = goal < 0 ? 90 : Math.max(2, now * 3.6f);
            c.save(); c.rotate(from, cx, cy);
            p.setShader(sweep);
            p.setStrokeWidth(stroke * 2.1f); p.setAlpha(40); c.drawArc(cx - r, cy - r, cx + r, cy + r, 0, arc, false, p);          // 번지는 빛
            p.setStrokeWidth(stroke); p.setAlpha(255); c.drawArc(cx - r, cy - r, cx + r, cy + r, 0, arc, false, p);
            c.restore();
            p.setShader(null); p.setStyle(Paint.Style.FILL); p.setTextAlign(Paint.Align.CENTER);
            p.setColor(Main.TEXT); p.setTextSize(r * 0.52f); p.setFakeBoldText(true);
            c.drawText(goal < 0 ? "…" : Math.round(now) + "%", cx, cy + r * 0.18f, p); p.setFakeBoldText(false);
            if (move && !paused) postInvalidateDelayed(40);
        }
    }

    static class Wave extends View {          // 왼쪽(파랑)·오른쪽(주황) 파형. live 가 아니면 멈춘 그림
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private boolean live;
        Wave(Context c, boolean live) { super(c); this.live = live; setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO); }
        void live(boolean on) { if (on != live) { live = on; invalidate(); } }
        @Override protected void onDraw(Canvas c) {
            int w = getWidth(), h = getHeight(), step = dp(getContext(), 7), n = Math.max(1, w / step);
            boolean move = live && ValueAnimator.areAnimatorsEnabled();
            double t = move ? SystemClock.uptimeMillis() / 220.0 : 1.7;
            p.setStyle(Paint.Style.FILL);
            for (int i = 0; i < n; i++) {
                float x = i * step + step / 2f, edge = (float) Math.sin(Math.PI * (i + 0.5) / n);
                float l = edge * (0.25f + 0.75f * (float) Math.abs(Math.sin(i * 0.45 + t) * Math.cos(i * 0.17 - t * 0.6)));
                float r = edge * (0.25f + 0.75f * (float) Math.abs(Math.sin(i * 0.38 - t * 0.9 + 1.4) * Math.cos(i * 0.21 + t * 0.5)));
                p.setColor(alpha(BLUE, 190)); c.drawRoundRect(x - step * 0.28f, h / 2f - 1 - l * h * 0.48f, x + step * 0.28f, h / 2f - 1, step, step, p);
                p.setColor(alpha(ORANGE, 190)); c.drawRoundRect(x - step * 0.28f, h / 2f + 1, x + step * 0.28f, h / 2f + 1 + r * h * 0.48f, step, step, p);
            }
            if (move) postInvalidateDelayed(66);
        }
    }

    static class Mark extends View {          // 완료 체크·실패 표시를 그려 나감
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final boolean good; private float t = 0;
        Mark(Context c, boolean good) {
            super(c); this.good = good; setContentDescription(good ? "성공" : "실패");
            ValueAnimator a = ValueAnimator.ofFloat(0, 1); a.setDuration(650); a.setInterpolator(new DecelerateInterpolator());
            a.addUpdateListener(x -> { t = (float) x.getAnimatedValue(); invalidate(); }); a.start();
        }
        @Override protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight(), s = Math.min(w, h), cx = w / 2, cy = h / 2, r = s * 0.36f;
            int color = good ? GOOD : Main.BAD;
            p.setStyle(Paint.Style.FILL); p.setColor(alpha(color, (int) (40 * (1 - t) + 14))); c.drawCircle(cx, cy, r + s * 0.13f * t, p);
            p.setColor(alpha(color, 45)); c.drawCircle(cx, cy, r, p);
            p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(s * 0.07f); p.setStrokeCap(Paint.Cap.ROUND); p.setStrokeJoin(Paint.Join.ROUND); p.setColor(color);
            Path path = new Path();
            if (good) { path.moveTo(cx - r * 0.45f, cy + r * 0.02f); path.lineTo(cx - r * 0.1f, cy + r * 0.38f); path.lineTo(cx + r * 0.5f, cy - r * 0.32f); }
            else { path.moveTo(cx - r * 0.35f, cy - r * 0.35f); path.lineTo(cx + r * 0.35f, cy + r * 0.35f); path.moveTo(cx + r * 0.35f, cy - r * 0.35f); path.lineTo(cx - r * 0.35f, cy + r * 0.35f); }
            PathMeasure m = new PathMeasure(path, false); Path shown = new Path();
            do { m.getSegment(0, m.getLength() * t, shown, true); } while (m.nextContour());
            c.drawPath(shown, p);
        }
    }

    static class LogView extends ScrollView {          // 진행 기록. 맨 아래를 보고 있으면 새 줄을 따라감
        private final TextView text; private boolean follow = true; private String now = "";
        LogView(Context c) {
            super(c);
            text = new TextView(c); text.setTypeface(Typeface.MONOSPACE); text.setTextSize(11); text.setTextColor(0xFFCFC9E0);
            text.setLineSpacing(dp(c, 2), 1f); text.setPadding(dp(c, 12), dp(c, 10), dp(c, 12), dp(c, 10));
            addView(text); setBackground(box(c, 0xB30B0910, 14, LINE));
        }
        void set(String s) {
            if (s.equals(now)) return;
            now = s; text.setText(s);
            if (follow) post(() -> scrollTo(0, Math.max(0, text.getHeight() - getHeight())));
        }
        @Override public boolean onInterceptTouchEvent(MotionEvent e) { hold(e); return super.onInterceptTouchEvent(e); }
        @Override public boolean onTouchEvent(MotionEvent e) {
            hold(e);
            boolean used = super.onTouchEvent(e);
            if (e.getAction() == MotionEvent.ACTION_UP || e.getAction() == MotionEvent.ACTION_CANCEL) post(this::check);
            return used;
        }
        private void hold(MotionEvent e) {          // 로그 안에서 끌 때 바깥 화면이 같이 움직이지 않게
            if (text.getHeight() > getHeight()) getParent().requestDisallowInterceptTouchEvent(true);
            if (e.getAction() == MotionEvent.ACTION_DOWN) follow = false;
        }
        private void check() { follow = getScrollY() >= text.getHeight() - getHeight() - dp(getContext(), 24); }
        @Override protected void onScrollChanged(int l, int t, int ol, int ot) { super.onScrollChanged(l, t, ol, ot); check(); }
    }
}
