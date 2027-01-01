package app.asmr;
import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.graphics.drawable.Icon;
import android.media.*;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.net.Uri;
import android.os.*;
import java.io.IOException;

public class Playback extends Service {          // 결과 재생: 상태창 미디어 플레이어, 다른 앱이 소리를 내면 멈춤
    static MediaPlayer player; static String key = "", title = "";
    static Playback on; static Context app; static AudioFocusRequest held; static boolean resume;
    static final AudioAttributes SOUND = new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build();
    static final AudioManager.OnAudioFocusChangeListener FOCUS = change -> {
        if (change == AudioManager.AUDIOFOCUS_GAIN) { if (resume) play(); }
        else if (change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) { boolean was = playing() || resume; halt(); resume = was; }   // 통화·알람: 끝나면 이어서
        else if (change == AudioManager.AUDIOFOCUS_LOSS) pause();                                                                // 유튜브·음악: 멈춘 채로
    };
    MediaSession session; boolean shown;
    static boolean loop; static int sleepMin;
    static final Handler later = new Handler(Looper.getMainLooper());
    static final Runnable sleep = () -> { sleepMin = 0; pause(); };
    static void repeat() { loop = !loop; if (player != null) player.setLooping(loop); }
    static void timer() {          // 끔 → 15 → 30 → 60 → 90분
        sleepMin = sleepMin == 0 ? 15 : sleepMin == 15 ? 30 : sleepMin == 30 ? 60 : sleepMin == 60 ? 90 : 0;
        later.removeCallbacks(sleep); if (sleepMin > 0) later.postDelayed(sleep, sleepMin * 60000L);
    }
    static void remember() {          // 이어 듣기: 음원마다 멈춘 위치
        if (player == null || app == null) return;
        int at = player.getCurrentPosition(), length = player.getDuration();
        SharedPreferences.Editor e = app.getSharedPreferences("pos", MODE_PRIVATE).edit();
        if (at > 5000 && at < length - 5000) e.putString(key, at + ":" + length); else e.remove(key);
        e.apply();
    }
    final BroadcastReceiver unplugged = new BroadcastReceiver() { @Override public void onReceive(Context c, Intent i) { pause(); } };

    static AudioFocusRequest ask(Context c, int kind, AudioManager.OnAudioFocusChangeListener l) {
        AudioFocusRequest r = new AudioFocusRequest.Builder(kind).setAudioAttributes(SOUND).setOnAudioFocusChangeListener(l).build();
        return c.getSystemService(AudioManager.class).requestAudioFocus(r) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED ? r : null;
    }
    static void give(Context c, AudioFocusRequest r) { if (r != null) c.getSystemService(AudioManager.class).abandonAudioFocusRequest(r); }

    static boolean is(String k) { return player != null && key.equals(k); }
    static boolean playing() { return player != null && player.isPlaying(); }
    static void load(Context c, Uri from, String k, String name, int at) throws IOException {
        app = c.getApplicationContext(); release();
        MediaPlayer p = new MediaPlayer();
        try { p.setAudioAttributes(SOUND); p.setWakeMode(app, PowerManager.PARTIAL_WAKE_LOCK); p.setDataSource(app, from); p.prepare(); }
        catch (IOException | RuntimeException e) { p.release(); stop(); throw e; }
        String[] last = app.getSharedPreferences("pos", MODE_PRIVATE).getString(k, "").split(":");
        if (at == 0 && last.length == 2 && Integer.parseInt(last[1]) == p.getDuration()) at = Integer.parseInt(last[0]);
        p.setLooping(loop); p.seekTo(at); p.setOnCompletionListener(m -> pause()); p.setOnSeekCompleteListener(m -> show());
        player = p; key = k; title = name;
        play();
        if (on == null) app.startForegroundService(new Intent(app, Playback.class));
    }
    static void play() {
        if (player == null) return;
        give(app, held); held = ask(app, AudioManager.AUDIOFOCUS_GAIN, FOCUS);
        resume = false;
        if (held != null) player.start();
        show();
    }
    static void halt() { if (playing()) player.pause(); show(); }
    static void pause() { resume = false; halt(); remember(); if (app != null) give(app, held); held = null; }
    static void toggle() { if (playing()) pause(); else play(); }
    static void seek(int ms) { if (player != null) player.seekTo(Math.max(0, Math.min(player.getDuration(), ms))); }
    static void skip(int ms) { if (player != null) seek(player.getCurrentPosition() + ms); }
    static void release() {
        remember(); resume = false; if (app != null) give(app, held); held = null;
        if (player != null) { player.release(); player = null; }
        key = "";
    }
    static void stop() { release(); if (on != null) on.end(); }
    static void show() { if (on != null) on.post(); }

    @Override public void onCreate() {
        super.onCreate(); on = this;
        getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel("play", Lang.t("재생"), NotificationManager.IMPORTANCE_LOW));
        session = new MediaSession(this, "asmr");
        session.setCallback(new MediaSession.Callback() {
            @Override public void onPlay() { play(); }
            @Override public void onPause() { pause(); }
            @Override public void onStop() { Playback.stop(); }
            @Override public void onSeekTo(long at) { seek((int) at); }
            @Override public void onCustomAction(String a, Bundle b) { act(a); }
        });
        session.setActive(true);
        registerReceiver(unplugged, new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY));          // 이어폰이 빠지면 멈춤
    }
    static void act(String a) {
        if ("toggle".equals(a)) toggle(); else if ("back".equals(a)) skip(-10000); else if ("fwd".equals(a)) skip(10000); else if ("stop".equals(a)) stop();
    }
    @Override public int onStartCommand(Intent i, int flags, int id) {
        Lang.load(this);
        on = this; post();          // 먼저 알림을 띄워야 함
        if (i != null) act(i.getAction());
        if (player == null) end();
        return START_NOT_STICKY;
    }
    Notification.Action button(int icon, String label, String action) {
        return new Notification.Action.Builder(Icon.createWithResource(this, icon), Lang.t(label),
            PendingIntent.getService(this, 0, new Intent(this, Playback.class).setAction(action), PendingIntent.FLAG_IMMUTABLE)).build();
    }
    void post() {
        boolean now = playing();
        int at = player == null ? 0 : player.getCurrentPosition(), length = player == null ? 0 : player.getDuration();
        session.setMetadata(new MediaMetadata.Builder().putString(MediaMetadata.METADATA_KEY_TITLE, title)
            .putString(MediaMetadata.METADATA_KEY_ARTIST, "ASMR Binaural Editor").putLong(MediaMetadata.METADATA_KEY_DURATION, length).build());
        session.setPlaybackState(new PlaybackState.Builder()
            .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_PLAY_PAUSE | PlaybackState.ACTION_SEEK_TO | PlaybackState.ACTION_STOP)
            .addCustomAction("back", "10초 뒤로", android.R.drawable.ic_media_rew)
            .addCustomAction("fwd", "10초 앞으로", android.R.drawable.ic_media_ff)
            .addCustomAction("stop", "닫기", android.R.drawable.ic_menu_close_clear_cancel)
            .setState(now ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED, at, now ? 1f : 0f).build());
        Notification n = new Notification.Builder(this, "play").setSmallIcon(android.R.drawable.ic_media_play)
            .setContentTitle(Lang.t(title)).setContentText(Lang.t("ASMR Binaural Editor")).setVisibility(Notification.VISIBILITY_PUBLIC).setOnlyAlertOnce(true)
            .setContentIntent(PendingIntent.getActivity(this, 4, new Intent(this, Main.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE))
            .addAction(button(android.R.drawable.ic_media_rew, "10초 뒤로", "back"))
            .addAction(button(now ? android.R.drawable.ic_media_pause : android.R.drawable.ic_media_play, now ? "일시정지" : "재생", "toggle"))
            .addAction(button(android.R.drawable.ic_media_ff, "10초 앞으로", "fwd"))
            .addAction(button(android.R.drawable.ic_menu_close_clear_cancel, "닫기", "stop"))
            .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken()).setShowActionsInCompactView(0, 1, 2))
            .build();
        if (shown) getSystemService(NotificationManager.class).notify(4, n);
        else if (Build.VERSION.SDK_INT >= 29) startForeground(4, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
        else startForeground(4, n);
        shown = true;
    }
    void end() { shown = false; if (on == this) on = null; stopForeground(STOP_FOREGROUND_REMOVE); stopSelf(); }
    @Override public void onTaskRemoved(Intent i) { Playback.stop(); }          // 최근 앱에서 밀어 없애면 끔
    @Override public void onDestroy() { if (on == this) on = null; unregisterReceiver(unplugged); session.release(); super.onDestroy(); }
    @Override public IBinder onBind(Intent i) { return null; }
}
