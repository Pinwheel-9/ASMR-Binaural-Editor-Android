package app.asmr;
import android.content.*;

public class Installed extends BroadcastReceiver {          // 업데이트 설치 상태를 받음
    @Override public void onReceive(Context c, Intent i) { Updater.result(c, i); }
}
