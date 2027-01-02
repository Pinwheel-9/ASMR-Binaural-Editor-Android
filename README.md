<div align="center">

# ASMR Binaural Editor (Android)

왼쪽 귀 장면과 오른쪽 귀 장면을 겹쳐, 양쪽에서 동시에 들리는 음원을 만드는 안드로이드 앱입니다<br>
An Android app that layers left-ear and right-ear ASMR scenes so both ears are heard at once.

Languages: 한국어 · English · 日本語 · 中文

[한국어](#korean) | [English](#english)

[APK 다운로드 / Download APK](https://github.com/Pinwheel-9/ASMR-Binaural-Editor-Android/releases/latest) · [윈도우판 / Windows version](https://github.com/Pinwheel-9/ASMR-Binaural-Editor)

</div>

<a id="korean"></a>

## 개요

[윈도우판 ASMR Binaural Editor](https://github.com/Pinwheel-9/ASMR-Binaural-Editor)를 안드로이드로 옮긴 앱입니다. **미미나메(귀 핥기) ASMR**처럼 좌우 귀의 장면이 번갈아 녹음된 스테레오 음원을 폰에서 분석하고 편집해, 원하는 형식으로 저장합니다.

> [!NOTE]
> **주요 용도:** 좌우 귀의 소리가 번갈아 녹음된 스테레오 ASMR 음원의 자동 분석과 편집입니다.<br>
> KU100이나 3Dio 같은 특정 장비의 녹음에 한정되지 않고, 좌우가 구분되는 스테레오 음원이면 사용할 수 있습니다.<br>
> 일반적인 3D 공간음향 렌더러나 모노 음원을 바이노럴로 바꾸는 앱은 아닙니다.

- **폰 안에서 처리:** 분석과 편집은 폰에서 하며 음원을 서버로 올리지 않습니다.
- **인터넷 연결:** 처음 한 번 음성 인식 모델(약 210MB)을 받을 때와 업데이트를 확인할 때 필요합니다.
- **PC 불필요:** 폰만으로 만들 수 있습니다. PC판의 프리셋과 학습 결과를 가져올 수도 있습니다.
- **개발 보조:** 개발 과정에서 Claude(Anthropic)를 활용했습니다.

## 할 수 있는 것

- 왼쪽 장면과 오른쪽 장면 겹치기
- CV 두 명의 음원을 왼쪽 귀와 오른쪽 귀에 나눠 담기
- 겹치지 않고 원본의 좌우 소리를 그대로 둔 채 지울 부분만 빼기(음원 하나)
- 소리가 한쪽 귀에서 가운데를 지나 반대쪽 귀로 움직이는 뇌 핥기(脳舐め) 효과
- 말소리, 음악, 중앙에서 나는 소리 자동 제거
- 만든 결과를 파형으로 검토하고 구간 넣고 빼기
- 프리셋 12종과 직접 만든 프리셋
- 여러 음원을 대기열에 넣어 차례대로 처리, 일시정지와 이어 하기
- 내 음원으로 판정 학습(폰에서 학습하거나 PC에서 학습해 가져오기)
- 음원의 말을 txt, srt 파일로 받아쓰기
- 여러 조각 파일 이어 붙이기, 긴 음원 나누기
- 앱 안에서 바로 듣기(반복 재생, 취침 타이머)
- 다른 앱의 `공유`로 음원 보내기

말소리 인식은 일본어, 한국어, 영어, 중국어를 따로 설정하지 않고 처리합니다. 화면 언어는 폰 언어를 따르며 `앱 관리 > 언어`에서 바꿀 수 있습니다. 지원하지 않는 언어에서는 영어로 나옵니다.

## 프리셋

| 프리셋 | 특징 |
|---|---|
| 자연스럽게 | 기본 균형 |
| 원래 순서 그대로 | 각 귀의 장면을 녹음 순서대로 겹침 |
| 좌우 균형 우선 | 양쪽 귀에 비슷한 소리가 나오게 맞춤 |
| 원본 템포 | 말·노래·중앙 소리만 지우고 미미나메와 바람을 녹음 순서대로 이어 붙임 |
| 수면 | 부드럽고 느린 핥기 위주, 작은 음량 |
| 깊은 수면 | 아주 작은 음량, 미미후 없음 |
| 일정하게 | 빠르기와 또렷함이 중간인 소리 위주, 미미후 없음 |
| 자극 강하게 | 빠르고 또렷하고 밝은 소리 위주, 큰 음량, 미미후 없음 |
| 미미후 많이 | 바람 사이 간격이 짧음 |
| 뇌 핥기 | 원본 순서로 이어 붙이고 소리가 양쪽 귀를 계속 왕복 |
| 단일 음성 잡음 제거 | 겹치지 않고 원본 좌우 소리와 순서를 유지하며 말·노래·중앙 소리·무음을 삭제(음원 하나 전용) |
| 단일 음성 깊은 수면 | 음원 하나를 원본 템포로 조용하게. 말이 섞여도 핥기를 끝까지 남기고 끊기는 끝은 이어 붙임 |

### 원본 템포

겹친 결과가 빠르게 느껴질 때 고르세요. 설정은 `세부 설정 > 원본 템포`에 모여 있습니다.

- `순서대로 잇기`: 원본 템포로 이어 붙이기, 잘린 자리에 두는 틈(음수면 그 길이만큼 겹쳐 넘김), 남길 무음 최대 길이
- `끊김 줄이기`: 말이 섞여도 핥기가 끝날 때까지 남기기, 말하기 전 핥기가 쉬는 곳에서 자르기, 끊기는 끝에 이어 붙일 핥기
- 핥기는 CV가 핥기를 멈춘 곳에서만 나눠 고르며, 좌우는 녹음된 그대로입니다.

## 어떤 음원에 맞나

- 왼쪽과 오른쪽 장면이 번갈아 나오는 바이노럴(더미헤드) 녹음용입니다.
- 한쪽 귀만 있는 녹음은 겹칠 수 없습니다. 이때는 `CV 2명`에서 파일 두 개를 고르거나, 겹치지 않는 `단일 음성 잡음 제거` 프리셋을 쓰세요.
- 좌우를 겹치면 결과가 원본보다 짧아지며 보통 절반 이하입니다.
- 이어폰이나 헤드폰으로 듣는 것을 전제로 합니다.

| 구분 | 형식 |
|---|---|
| 입력 (음성) | m4a, mp3, aac, ogg, opus, wav, flac, mka, wma |
| 입력 (영상, 소리만 사용) | mp4, mkv, webm, ts, mov, flv |
| 출력 | m4a(기본), mp3, ogg, opus, aac, flac, wav |

## 설치

| 항목 | 내용 |
|---|---|
| 운영체제 | Android 8.0 이상 |
| CPU | 64비트 ARM(arm64-v8a). 32비트 폰은 지원하지 않음 |
| 결과 자동 저장 | Android 10 이상. 그 아래는 `다른 위치에 저장` 사용 |
| 인터넷 | 모델을 처음 받을 때 필요(와이파이 권장) |
| 저장 공간 | 원본 1시간당 임시 파일 약 5GB(여유를 둔 추정) |
| GPU | 쓰지 않음(CPU로 분석) |

1. [최신 릴리스](https://github.com/Pinwheel-9/ASMR-Binaural-Editor-Android/releases/latest)에서 `ASMR-Binaural-Editor-버전.apk`를 받습니다.
2. APK를 누릅니다. 설치가 막히면 안내에 따라 해당 브라우저나 파일 앱의 `출처를 알 수 없는 앱 설치`를 허용합니다.
3. 앱을 켜고 알림 권한을 허용합니다.
4. `백그라운드 실행 허용` 창이 뜨면 허용합니다. 긴 작업이 중간에 멈추는 것을 막습니다.
5. 처음 작업할 때 음성 인식 모델을 한 번 받습니다.

**업데이트:** 앱을 켤 때 새 버전이 있으면 알려 주며, 받아서 덮어 설치합니다. `앱 관리 > 업데이트 확인`으로 직접 확인할 수도 있습니다. 설정, 프리셋, 학습 답은 남습니다.

### 사용하는 프로그램

| 이름 | 용도 | 라이선스 |
|---|---|---|
| [Python](https://www.python.org/) 3.12 · [Chaquopy](https://chaquo.com/chaquopy/) | 편집 엔진 실행 | PSF · MIT |
| [NumPy](https://numpy.org/) | 소리 데이터 계산 | BSD |
| [FFmpeg](https://ffmpeg.org/) 7.1.1 | 음원·영상 읽기, 결과 저장 | LGPL |
| [LAME](https://lame.sourceforge.io/) | mp3 저장 | LGPL |
| [libogg · libvorbis · Opus](https://github.com/xiph) | ogg, opus 저장 | BSD |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | 인식 모델 실행 | Apache 2.0 |
| [SenseVoice-Small](https://github.com/FunAudioLLM/SenseVoice) | 말소리 인식 | FunASR Model License 1.1 |
| [CED-Mini](https://github.com/RicherMans/CED) | 소리 종류 분류 | Apache 2.0 |
| [Kotlin 표준 라이브러리](https://kotlinlang.org/) | sherpa-onnx 실행에 필요 | Apache 2.0 |

## 사용법

### 만들기

1. `만들기` 탭에서 방식을 고릅니다.

| 방식 | 하는 일 |
|---|---|
| 음원 1명 | 음원 하나에서 왼쪽·오른쪽 장면을 겹칩니다. `조각 파일 합치기`를 끄면 파일마다 따로 만듭니다. |
| CV 2명 | CV 두 명의 음원을 왼쪽 귀와 오른쪽 귀에 나눠 담습니다. |
| 이어 붙이기 | 여러 조각을 번호 순서대로 한 파일로 붙입니다. 빠른 붙이기(다시 압축 안 함)와 음량 맞추기를 고를 수 있습니다. |
| 받아쓰기 | 음원의 말을 글(.txt)과 자막(.srt)으로 적습니다. |

2. 음원을 고릅니다. 여러 개를 골랐다면 `순서·빼기`에서 순서를 바꿀 수 있습니다.
3. 프리셋을 고릅니다. 필요하면 `세부 설정`을 바꿉니다.
4. `전체 만들기`를 누릅니다.

처음 쓰는 음원이면 `앱 관리 > 선택한 음원으로 2분 샘플 만들기`로 먼저 들어 보세요.

### 진행과 결과

- `진행` 탭에서 진행률, 로그, 대기열을 봅니다. 앱이나 알림에서 일시정지하고 이어 할 수 있습니다.
- 화면을 꺼도 처리가 이어집니다. 화면을 켜 두면 더 빠를 수 있습니다.
- 앱이 꺼졌다 켜지면 중단된 작업을 이어서 할지 묻습니다.
- 끝나면 알림과 알람 소리로 알려 줍니다.
- 결과는 `Music/ASMR Binaural Editor`에, 받아쓴 글은 `다운로드/ASMR Binaural Editor`에 자동 저장됩니다.
- `보관함` 탭에서 만든 음원을 듣고, 공유하고, 이름을 바꾸거나 지웁니다.

### 세부 설정

남길 소리, 원본 템포, 지울 소리, 좌우 겹치기, 뇌 핥기, 좌우 CV·채우기, 장면 사이 쉼, 자르기·잇기, 미미후, 시작·끝·음량, 분석으로 나뉩니다.

- 항목 이름(ⓘ)을 누르면 설명이 나옵니다. 색이 바뀐 항목은 직접 고친 값입니다.
- 값을 바꾸면 프리셋이 `커스텀`이 됩니다. `＋ 지금 설정을 내 프리셋으로 저장`으로 남겨 두세요. 내 프리셋(★)은 길게 눌러 지웁니다.

### 앱 관리

| 항목 | 내용 |
|---|---|
| 알림과 백그라운드 | 배터리 제한 해제, 알림·알람 소리 |
| 미리 들어 보기 | 2분 샘플, 긴 음원 나누기(14분씩 m4a 256k) |
| 판정 학습 | 학습 문제, 폰에서 학습, PC 학습 파일 가져오기 |
| 저장 공간 | 임시 파일 크기 확인과 삭제 |
| 앱 | 속도 최적화(1~2분), 지난 결과 열기, 업데이트 확인, 언어 |

### 상황별 권장 저장 형식

| 상황 | 저장 형식 | 비트레이트 |
|---|---|---|
| 여러 기기에서 재생 | m4a | 192 또는 256 |
| 용량 아끼기 | opus | 192 |
| 원본 비트레이트에 맞추기 | m4a 또는 opus | 원본과 같게 |
| 나중에 다시 편집 | wav | 해당 없음 |

- 겹치면서 다시 압축하므로 손실 압축 형식은 원본과 완전히 같지 않습니다. 비트레이트를 원본보다 높여도 음질이 좋아지지 않습니다.
- `약 20분씩 나눠 저장`을 켜면 긴 결과를 1부·2부로 나눕니다.

## 검토하고 고치기

완료 화면의 `검토하고 다시 만들기`에서 빠진 소리를 되살리거나 남은 말을 뺍니다.

- 전체·확인할 곳·포함·미포함으로 골라 보고, 시간순·긴 것부터·판정별로 정렬합니다.
- 행을 누르면 넣기·빼기, 색 글자(▾)를 누르면 판정 바꾸기, ▶로 그 부분만 듣습니다.
- `바꾼 대로 다시 만들기`로 반영합니다.
- `시간으로 직접 빼기·넣기`에서는 원본 시각을 적어 뺄 구간, 넣을 구간, 미미후 구간, 귀를 지정합니다.

## 학습 사용법

자동 판정이 마음에 들지 않을 때 쓰는 기능입니다.

1. `만들기`에서 음원을 고른 뒤 `앱 관리 > 새 음원으로 학습 문제 만들기`를 누릅니다.
2. `학습 문제 풀기`에서 6초씩 듣고 답합니다. 답은 바로 저장됩니다.
3. `앱 관리 > 폰에서 학습`을 누릅니다.

- 검토 화면에서 판정을 바꾼 뒤 `바꾼 판정 학습하기`를 눌러도 됩니다(4초 이상인 행).
- 되돌리려면 `앱 관리 > 앱에 든 판정으로 되돌리기`를 누릅니다.

## PC판과 함께 쓰기

| 할 일 | 방법 |
|---|---|
| 프리셋 옮기기 | `내 프리셋 내보내기` / `프리셋 가져오기`. PC판과 같은 파일 형식입니다. |
| PC에서 학습한 판정 쓰기 | PC판 `app` 폴더의 `wave_model.npz`, `ear_model.npz`, `learned.json`을 폰으로 옮겨 `PC에서 학습한 판정 가져오기` |
| 폰에서 푼 답을 PC에서 쓰기 | `앱 관리 > 학습 답 내보내기 (PC용)` |

PC판과 달리 GPU 분석, 램·저장 공간 방식 선택, 임시 파일 드라이브 선택은 없습니다.

## 자주 묻는 질문

**결과 파일은 어디에 있나요?**<br>
`Music/ASMR Binaural Editor` 폴더와 앱의 `보관함`에 있습니다.

**원본 파일이 바뀌나요?**<br>
아니요. 원본은 읽기만 하고 결과는 새 파일로 저장합니다.

**작업이 중간에 멈춰요.**<br>
`앱 관리`에서 배터리 제한을 해제하세요. 긴 음원은 남은 저장 공간도 확인하세요.

**처음 분석이 오래 걸려요.**<br>
긴 음원은 시간이 걸립니다. `앱 관리 > 이 폰에 맞게 속도 최적화`를 한 번 실행해 두세요.

**남겨야 할 소리가 지워졌어요.**<br>
`검토하고 다시 만들기`에서 그 구간을 포함으로 바꾸세요.

**APK가 덮어 설치되지 않아요.**<br>
서명이 다른 예전 시험판이 깔려 있을 수 있습니다. 앱을 지우고 다시 설치하세요. 지우면 앱 안의 설정, 프리셋, 학습 답이 사라지니 필요한 것은 먼저 내보내세요.

**버그는 어디에 알리나요?**<br>
[Issues](../../issues)에 폰 기종, Android 버전, 앱 버전, 어떤 작업을 했는지 적어 주세요. 로그를 첨부할 때는 파일 이름을 먼저 확인하고, 음원 파일은 올리지 마세요.

## 주의 사항

- 권리가 있는 음원만 사용하세요. 구매한 작품을 편집해 배포하면 저작권 침해가 될 수 있습니다.
- 자동 판정은 틀릴 수 있습니다. 잠들기 전에 들을 때는 결과를 먼저 확인하고 작은 음량으로 시작하세요.
- 말 제거 규칙은 주로 일본어 음원으로 맞췄습니다. 다른 언어는 검토 화면에서 확인해 주세요.
- 긴 작업은 배터리를 많이 쓰고 폰이 뜨거워질 수 있습니다.
- 보증 없이 제공되며, 사용 중 생긴 문제의 책임은 사용자에게 있습니다.

## 직접 빌드

`android-engine` 폴더를 `main` 브랜치에 푸시하면 GitHub Actions의 `Android APK`가 APK를 만듭니다. 저장소 비밀값 `ANDROID_KEY`(서명 키의 base64)가 있으면 다음 버전 번호의 릴리스까지 만들고, 없으면 Actions의 `asmr-apk`로만 받을 수 있습니다.

## 라이선스

> [!IMPORTANT]
> 현재 공개 버전은 [PolyForm Noncommercial 1.0.0](LICENSE.txt)에 따라 비상업적 용도로 제공됩니다. 별도 허가 없는 상업적 이용은 허용되지 않습니다. 저작권은 제작자에게 있습니다.

| 용도 | 가능 여부 |
|---|---|
| 개인적, 비상업적 사용 | 가능 |
| 비상업적 수정과 재배포 (라이선스와 저작권 표시 포함) | 가능 |
| 상업적 이용 (판매, 유료 서비스, 수익 목적의 작업 등) | 불가 |

음성 인식 모델 등 외부 구성요소는 각자의 라이선스를 따릅니다.

---

<a id="english"></a>

## Overview

This is the Android port of [ASMR Binaural Editor for Windows](https://github.com/Pinwheel-9/ASMR-Binaural-Editor). It analyzes and edits stereo ASMR recordings on your phone, particularly **ear-licking (miminame) ASMR** where left-ear and right-ear scenes alternate, and saves the result in the format you choose.

> [!NOTE]
> **Main use:** automatic analysis and editing of stereo ASMR in which the left and right ears are recorded in turn.<br>
> It is not limited to particular microphones such as the KU100 or 3Dio. Any stereo file with distinct left and right channels works.<br>
> It is not a general 3D spatial audio renderer, and it does not turn mono audio into binaural audio.

- **Processed on the phone:** your audio is not uploaded to a server.
- **Internet:** needed once to download the recognition models (about 210 MB), and to check for updates.
- **No PC needed:** presets and training results from the Windows version can be imported.
- **Development aid:** Claude (Anthropic) was used during development.

## Features

- Layers left-ear and right-ear scenes
- Puts two CVs' recordings on the left and right ears
- Keeps the original left/right sound and only cuts what should go (single source)
- Brain licking effect: the sound travels from one ear through the center to the other
- Removes speech, music and center sounds automatically
- Review with a waveform view and include or exclude ranges
- 12 presets plus your own
- Queue of files, with pause and resume
- Training on your own audio, on the phone or imported from a PC
- Transcribes speech to txt and srt files
- Joins file parts and splits long audio
- Built-in player with repeat and sleep timer
- Accepts audio sent from other apps with `Share`

Speech recognition handles Japanese, Korean, English and Chinese without any setting. The UI follows the phone language and can be changed in `Manage > Language`. Other languages see English.

## Presets

| Preset | What it does |
|---|---|
| Natural | Default balance |
| Original order | Layers each ear's scenes in recording order |
| Balanced L/R | Matches similar sounds on both ears |
| Original tempo | Removes only talking, songs and center sounds, and joins ear licking and blows in recording order |
| Sleep | Mostly soft, slow licking at a lower volume |
| Deep sleep | Very quiet, no ear blows |
| Steady | Mostly medium speed and sharpness, no ear blows |
| Intense | Mostly fast, sharp, bright sounds, louder, no ear blows |
| More ear blows | Shorter gaps between ear blows |
| Brain licking | Joins in the original order while the sound keeps travelling between both ears |
| Single-voice noise removal | No layering: keeps the original left/right sound and order, and removes talking, songs, center sounds and silence (single source only) |
| Single-voice deep sleep | One source, quiet, at the original tempo; finishes licks that talk overlaps and fills where licking breaks off |

### Original tempo

Choose this if layered results feel too fast. Its settings are under `Settings > Original tempo`.

- `Joining in order`: join at the original tempo, gap at cuts (a negative value crossfades over that length), longest silence to keep
- `Fewer breaks`: keep licking to its end even if talk overlaps, cut before talk where the licking pauses, licking appended where it breaks off
- Licking is split only where the CV stops, and left and right stay as recorded.

## Which recordings fit

- Made for binaural (dummy head) recordings where left and right scenes alternate.
- A recording with only one ear cannot be layered. Pick two files under `Two CVs`, or use the `Single-voice noise removal` preset.
- Layered results are shorter than the source, usually half or less.
- Meant to be heard on earphones or headphones.

| Type | Formats |
|---|---|
| Input (audio) | m4a, mp3, aac, ogg, opus, wav, flac, mka, wma |
| Input (video, sound only) | mp4, mkv, webm, ts, mov, flv |
| Output | m4a (default), mp3, ogg, opus, aac, flac, wav |

## Installation

| Item | Requirement |
|---|---|
| OS | Android 8.0 or later |
| CPU | 64-bit ARM (arm64-v8a). 32-bit phones are not supported |
| Automatic saving of results | Android 10 or later. On older versions use `Save elsewhere` |
| Internet | For the first model download (Wi-Fi recommended) |
| Storage | About 5 GB of temporary files per hour of source (a generous estimate) |
| GPU | Not used (analysis runs on the CPU) |

1. Download `ASMR-Binaural-Editor-version.apk` from the [latest release](https://github.com/Pinwheel-9/ASMR-Binaural-Editor-Android/releases/latest).
2. Open the APK. If installation is blocked, allow `Install unknown apps` for your browser or file manager.
3. Open the app and allow notifications.
4. Allow running in the background when asked, so long jobs are not stopped.
5. The recognition models are downloaded once, on the first job.

**Updating:** the app tells you at startup when a new version exists, then downloads and installs it over the old one. You can also use `Manage > Check for updates`. Settings, presets and training answers are kept.

The app includes or downloads Python and Chaquopy, NumPy, FFmpeg (LGPL), LAME, libogg, libvorbis, Opus, sherpa-onnx, SenseVoice-Small, CED-Mini and the Kotlin standard library, each under its own license.

## Usage

### Create

1. On the `Create` tab, pick a mode.

| Mode | What it does |
|---|---|
| One voice | Layers the left and right scenes of one recording. Turn off `Merge parts` to get one result per file. |
| Two CVs | Puts two CVs' recordings on the left and right ears. |
| Concatenate | Joins parts in number order, with optional fast join (no re-encoding) and loudness matching. |
| Transcribe | Writes the speech out as .txt and .srt. |

2. Pick the audio.
3. Pick a preset, and change `Settings` if needed.
4. Tap `Make full version`.

For a new recording, try `Manage > Make a 2-min sample of the selected audio` first.

### Progress and results

- The second tab shows progress, the log and the queue. Pause and resume from the app or the notification.
- Processing continues with the screen off. It may be faster with the screen on.
- If the app was closed, it asks at the next start whether to resume unfinished jobs.
- A notification and an alarm sound tell you when it is done.
- Results are saved to `Music/ASMR Binaural Editor`, transcripts to `Download/ASMR Binaural Editor`.
- The `Library` tab plays, shares, renames and deletes finished audio.

### Settings

Settings are grouped into Keep, Original tempo, Remove, L/R layering, Brain licking, Separate CVs · Fill, Scene rests, Cut & join, Ear blowing, Start/End/Level and Analysis.

- Tap an item name (ⓘ) for its description. A changed color marks a value you edited.
- Editing a value turns the preset into `Custom`. Keep it with `＋ Save current settings as a preset`, and long-press your preset (★) to delete it.

## Review and fix

Use `Review and remake` on the result screen to bring back missing sounds or remove leftover speech.

- Filter and sort the rows, tap a row to include or exclude it, change its verdict, or play just that part with ▶.
- Apply with `Remake with changes`.
- `Remove or add by time` takes source timestamps for ranges to remove, keep, treat as ear blows, or assign to an ear.

## Training

1. Pick audio on `Create`, then tap `Manage > Make training questions from new audio`.
2. In `Answer training questions`, listen to 6-second clips and answer.
3. Tap `Manage > Train on phone`.

- You can also use `Learn changed verdicts` on the review screen (rows of 4 s or more).
- `Restore built-in detection` undoes imported or phone-trained detection.

## Using it with the Windows version

| Task | How |
|---|---|
| Move presets | `Export my presets` / `Import Preset`. The file format matches the Windows version. |
| Use detection trained on a PC | Copy `wave_model.npz`, `ear_model.npz` and `learned.json` from the PC `app` folder, then `Import detection trained on PC` |
| Use phone answers on a PC | `Manage > Export answers (for PC)` |

GPU analysis, the RAM/disk choice and the temporary drive choice exist only on Windows.

## FAQ

**Where are the results?**<br>
In `Music/ASMR Binaural Editor` and the app's `Library`.

**Is the source file changed?**<br>
No. It is only read, and results are saved as new files.

**A job stops halfway.**<br>
Remove the battery restriction under `Manage`, and check free storage for long recordings.

**The APK does not install over the old one.**<br>
An earlier test build with a different signature may be installed. Uninstall and install again. Export your presets and answers first, because uninstalling removes them.

**Where do I report bugs?**<br>
Open an [issue](../../issues) with your phone model, Android version, app version and what you did. Check file names in logs before attaching them, and do not upload audio.

## Cautions

- Use only audio you have the rights to. Editing and sharing purchased works may infringe copyright.
- Automatic detection can be wrong. Check a result before falling asleep to it, and start at a low volume.
- The speech removal rules were tuned mainly on Japanese audio.
- Long jobs use a lot of battery and can warm up the phone.
- Provided without warranty.

## Building

Pushing `android-engine` to the `main` branch runs the `Android APK` workflow in GitHub Actions. With the repository secret `ANDROID_KEY` (base64 of the signing key) it also publishes a release with the next version number; without it the APK is only available as the `asmr-apk` artifact.

## License

The current public release is provided for non-commercial use under the [PolyForm Noncommercial 1.0.0](LICENSE.txt) license. Commercial use is not allowed without separate permission. External components such as the recognition models follow their own licenses.
