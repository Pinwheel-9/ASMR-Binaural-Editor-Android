package app.asmr;
import java.io.*;

class Kill {          // 이 앱이 띄운 자식 프로세스(ffmpeg)를 찾아 끝냄 (안드로이드 코드를 안 써서 PC에서도 시험 가능)
    static void children(int parent, java.util.function.IntConsumer kill) {
        String[] names = new File("/proc").list();
        if (names == null) return;
        for (String n : names) {
            if (!n.matches("\\d+")) continue;
            try (BufferedReader r = new BufferedReader(new FileReader("/proc/" + n + "/stat"))) {
                String s = r.readLine();          // "번호 (이름) 상태 부모번호 …"
                if (Integer.parseInt(s.substring(s.lastIndexOf(')') + 2).split(" ")[1]) == parent) kill.accept(Integer.parseInt(n));
            } catch (Exception e) {}              // 그새 끝난 프로세스는 건너뜀
        }
    }
}
