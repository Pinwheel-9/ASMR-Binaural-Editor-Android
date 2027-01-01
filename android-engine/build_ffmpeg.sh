#!/usr/bin/env bash
# 안드로이드용 ffmpeg. mp3·ogg·opus 인코더를 정적으로 넣음. 사용: build_ffmpeg.sh <결과 경로>
set -euo pipefail
OUT=$(realpath -m "$1")
T=$ANDROID_NDK_LATEST_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin
W=${WORK:-$PWD/ffbuild}; P=$W/deps
mkdir -p "$W" "$P" "$(dirname "$OUT")"; cd "$W"
export CC=$T/aarch64-linux-android26-clang AR=$T/llvm-ar RANLIB=$T/llvm-ranlib STRIP=$T/llvm-strip NM=$T/llvm-nm
export CFLAGS="-O2 -fPIC" PKG_CONFIG_LIBDIR=$P/lib/pkgconfig
get() { [ -f "$2" ] || curl -fsSL --retry 3 -o "$2" "$1"; [ -z "${3:-}" ] || echo "$3  $2" | sha256sum -c -; tar xf "$2"; }
lib() { (cd "$1"; shift; ./configure --host=aarch64-linux-android --prefix="$P" --disable-shared --enable-static "$@"; make -j"$(nproc)"; make install); }
X=https://github.com/xiph
get $X/ogg/releases/download/v1.3.5/libogg-1.3.5.tar.gz ogg.tgz 0eb4b4b9420a0f51db142ba3f9c64b333f826532dc0f48c6410ae51f4799b664
lib libogg-1.3.5
get $X/vorbis/releases/download/v1.3.7/libvorbis-1.3.7.tar.gz vorbis.tgz 0e982409a9c3fc82ee06e08205b1355e5c6aa4c36bca58146ef399621b0ce5ab
lib libvorbis-1.3.7 --with-ogg="$P" --disable-oggtest
get $X/opus/releases/download/v1.5.2/opus-1.5.2.tar.gz opus.tgz 65c1d2f78b9f2fb20082c38cbe47c951ad5839345876e46941612ee87f9a7ce1
lib opus-1.5.2 --disable-doc --disable-extra-programs
get http://archive.ubuntu.com/ubuntu/pool/main/l/lame/lame_3.100.orig.tar.gz lame.tgz ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e
lib lame-3.100 --disable-frontend --disable-decoder
get https://ffmpeg.org/releases/ffmpeg-7.1.1.tar.xz ffmpeg.txz
cd ffmpeg-7.1.1
./configure --target-os=android --arch=aarch64 --enable-cross-compile \
  --cc="$CC" --cxx="$T/aarch64-linux-android26-clang++" --nm="$NM" --ar="$AR" --ranlib="$RANLIB" --strip="$STRIP" \
  --disable-doc --disable-ffplay --disable-ffprobe --disable-autodetect --enable-zlib \
  --enable-libmp3lame --enable-libvorbis --enable-libopus \
  --pkg-config=pkg-config --pkg-config-flags=--static \
  --extra-cflags="-I$P/include" --extra-ldflags="-L$P/lib" --extra-libs=-lm ${FF_EXTRA:-}
make -j"$(nproc)" ffmpeg
cp ffmpeg "$OUT"
