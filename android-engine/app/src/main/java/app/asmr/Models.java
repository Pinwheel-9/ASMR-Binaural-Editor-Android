package app.asmr;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;

class Models {     // 음성 인식 모델은 APK 에 넣지 않고 처음 필요할 때 한 번 받음 (안드로이드 코드를 안 써서 PC에서도 시험 가능)
    static final String BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/";
    static class Pack {
        final String path, sha; final long size; final String[] files;
        Pack(String path, long size, String sha, String... files) { this.path = path; this.size = size; this.sha = sha; this.files = files; }
        boolean has(File root) { for (String f : files) if (!new File(root, f).exists()) return false; return true; }
    }
    static final String ASR = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17", TAG = "sherpa-onnx-ced-mini-audio-tagging-2024-04-19";
    static final Pack[] PACKS = {
        new Pack("asr-models/" + ASR + ".tar.bz2", 163002883L, "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e",
            ASR + "/model.int8.onnx", ASR + "/tokens.txt"),
        new Pack("audio-tagging-models/" + TAG + ".tar.bz2", 47658399L, "bec8bfa0af2c20ec3a9e7c6dd6c92d0fb6e96d6b25370ebe7a48e7283a60a02c",
            TAG + "/model.int8.onnx", TAG + "/class_labels_indices.csv")};

    static long missing(File root) { long n = 0; for (Pack p : PACKS) if (!p.has(root)) n += p.size; return n; }   // 더 받아야 할 크기

    // url 을 to 에 받고 크기와 SHA-256 을 확인. 실패하면 to 를 지움
    static void fetch(String url, File to, long size, String sha, java.util.function.LongConsumer got) throws Exception {
        boolean ok = false;
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(15000); c.setReadTimeout(30000); c.setRequestProperty("User-Agent", "ASMR-Binaural-Editor");
            if (c.getResponseCode() != 200) throw new IOException("서버 응답 " + c.getResponseCode());
            MessageDigest d = MessageDigest.getInstance("SHA-256");
            long total = 0;
            try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(to)) {
                byte[] b = new byte[1 << 16];
                for (int n; (n = in.read(b)) > 0; ) { out.write(b, 0, n); d.update(b, 0, n); total += n; got.accept(total); }
            }
            StringBuilder hex = new StringBuilder();
            for (byte v : d.digest()) hex.append(String.format("%02x", v & 255));
            if (total != size || !hex.toString().equals(sha)) throw new IOException("받은 파일이 손상되었습니다.");
            ok = true;
        } finally { if (!ok) to.delete(); }
    }
}
