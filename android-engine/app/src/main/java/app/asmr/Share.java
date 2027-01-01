package app.asmr;
import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

public class Share extends Activity {          // 다른 앱의 '공유'를 받아 이 앱의 화면으로 넘김(공유한 앱 안에 화면이 하나 더 생기지 않게)
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        Intent in = getIntent();
        if ((in.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) == 0) {
            Intent go = new Intent(in).setClass(this, Main.class).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP
                | Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            try { startActivity(go); }
            catch (SecurityException e) { Lang.load(this); Toast.makeText(this, Lang.t("보낸 음원을 읽을 권한이 없습니다."), Toast.LENGTH_LONG).show(); }
        }
        finish();
    }
}
