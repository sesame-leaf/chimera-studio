# PLAN

chimera-studio: 악보(MusicXML)의 모든 파트를 CHIMERA가 합성해서 부른 음악과 파트별 알파 채널 영상을 출력하는 CLI. 악보는 외부에서 구한 MusicXML을 쓰거나, mp3에서 자동으로 만든 초안을 사람이 MuseScore에서 고쳐서 씀.

진행 상태 표기: `[ ]` 미착수 · `[~]` 진행 중 · `[x]` 완료

## 결정 사항

| 항목 | 결정 |
|---|---|
| 입력 (2026-11-29) | 두 경로를 모두 지원함: 외부 MusicXML을 직접 쓰는 경로와, mp3 → separate → transcribe로 초안을 만들어 사람이 고치는 경로. 자동 추출은 한계가 있어 초안 용도임 |
| 파트 나누기 (2026-11-29) | 모든 악보는 render 전에 split을 거쳐 "머리 하나가 부를 단선율 하나 = 파일 하나"로 나눔. 이미 단선율인 악보(transcribe 결과 등)는 그대로 나옴. 사람이 고친 악보에 화음이나 겹친 선율이 생길 수 있어서 경로를 나누지 않음 |
| 화음 (2026-11-29) | 화음은 음 개수만큼 머리를 나누어 부름. 예: 4음 화음 → 머리 4개 |
| 원본 연동 | `vendor/chimera-vocal-synth` git submodule + `patches/`의 패치 파일. 원본 코드를 직접 수정하지 않음 |
| 구현 언어 | 조율 CLI는 Python. 원본 Rust CLI(`chimera`)와 bun 도구는 하위 프로세스로 호출 |
| 개발 방식 | TDD |
| 최종 음악 | CHIMERA가 합성한 소리만 섞음. 원곡 음원은 출력에 들어가지 않음 |
| 가사 | 사용자가 가사 텍스트를 입력. 음성 인식(Whisper 등)은 선택 기능 |
| 가사 언어 | 한국어, 영어 |
| 음원 분리 | Demucs `htdemucs_6s` 단일 모델로 시작 (아래 "보류된 대안" 참고) |
| 음표 추출 | 단선율 stem(vocals, bass)은 librosa pYIN으로 추출. 품질에 따라 basic-pitch 도입을 검토함. torch를 쓰지 않음 |
| 드럼 | 악보의 드럼 파트(음높이가 없는 타악기 파트)를 타격 이벤트로 변환해서 `render beatbox`로 합성. 원본 변환기는 음높이 없는 파트를 거부하므로 별도 경로가 필요함 |
| 중간 산출물 | 단계마다 파일로 저장하고, 중간 파일부터 다시 실행할 수 있음. MusicXML은 MuseScore에서 사람이 수정하는 지점 |
| 박자 정보 | 템포 변화(템포 맵)를 보존함 |
| `.tele` | 버전 번호를 넣고 문서화함. 외형 설정은 `.tele`에 넣지 않고 별도 설정 파일로 분리 |
| 영상 형식 | 기본 ProRes 4444 `.mov`, 옵션으로 WebM(VP9 알파) |

## 파이프라인과 CLI

```
[초안 경로, 선택]  mp3 → separate → transcribe ─┐
                                               ├→ 악보(MusicXML) ← 사람이 MuseScore에서 편집
[직접 경로]       외부 MusicXML ────────────────┘
                                               ↓
                    split: 머리 하나가 부를 단선율 하나 = 파일 하나
                                               ↓
                    render: 파트별 WAV + .tele, 합친 음악
                                               ↓
                    video: 파트별 알파 채널 영상
```

CLI (인자 형식은 구현하면서 바뀔 수 있음):

```
chimera-studio separate   song.mp3                     → WORK/stems/*.wav
chimera-studio transcribe WORK --lyrics lyrics.txt     → WORK/scores/*.musicxml   (초안)
chimera-studio split      score.musicxml... --work WORK → WORK/voices/*.musicxml (+ 드럼 파트는 비트박스 입력)
chimera-studio render     WORK                         → WORK/parts/*.wav, *.tele, WORK/mix.wav
chimera-studio video      WORK [--look x.toml]         → WORK/parts/*.mov (또는 --webm)
```

render 단계 내부: 단선율 MusicXML → `bun tools/musicxml-to-notes.ts` → notes JSON → `chimera render notes <in.json> <out> <body> --tele <out>.tele`. 드럼 파트 → 비트박스 입력 → `chimera render beatbox`(패치 필요)

## 원본 조사 결과 (submodule `68b4bc7` 기준)

- `render notes <in.json> <out> [male|female|child] [--artic tracks.json] [--tele voice.tele]`가 존재함. 출력 이름은 확장자 없는 stem이고, `--float`로 32비트 WAV를 출력함.
- notes JSON 형식: `{"bpm", "lyrics", "notes": [[midi, beats], ...]}`. midi ≤ 0은 쉼표. `"lang": "tr"`은 라틴 문자를 터키어로 읽게 함. `render notes`에서는 한글 가사를 언어 프런트엔드가 처리함. 단, `musicxml-to-notes.ts`는 라틴 문자만 남기므로 패치가 필요함 (3단계).
- `musicxml-to-notes.ts`는 `<lyric>`을 읽어서 가사를 포함함. 가사가 없는 음은 앞 모음을 끄는 멜리스마로 처리함. 첫 음에 가사가 없으면 실패함.
- **템포:** `musicxml-to-notes.ts`는 첫 `<sound tempo>`만 사용하고, 템포가 바뀌면 경고만 출력함. JSON에도 `bpm`이 하나뿐임 → 패치 필요.
- **`.tele`:** `crates/chimera-cli/src/render.rs`의 `TeleRecorder`에 형식이 문서화되어 있음. 매직 `CHTL`, `TELE_VERSION = 1`, 48바이트 헤더, `hop = 768` 샘플마다 한 프레임(약 62.5 fps). 체형 값(bodyFemale, bodyChild)은 소리에 영향을 주는 물리 값이므로 헤더에 포함되어 있음.
- **비트박스:** `render beatbox [outdir] [preset | pattern] [body] [bpm] [bars]`. 프리셋이나 패턴 문자열을 반복하는 방식이라, 곡 전체의 타격 이벤트 타임라인을 입력하는 방법이 없음 → 패치 또는 별도 입력 경로 필요.

- **원본 테스트의 기존 실패:** 2코어 CPU 환경에서 `bun test tests`를 실행하면, 패치 없이도 5개가 실패함. 실패하는 테스트는 `wasm engine`의 네이티브 비교와 240 bpm 비트, `nerve x-ray`의 일부 항목임. `nerve x-ray`는 실행할 때마다 실패 항목이 바뀌므로 시간 제한 초과로 추정함. 패치를 검증할 때는 이 실패를 기준선으로 삼음.

## 단계별 작업

### 0. 기반
- [x] submodule 추가 (`vendor/chimera-vocal-synth`)
- [x] Python 패키지 골격 (`pyproject.toml`, `src/chimera_studio/`, `tests/`)과 CLI 진입점
- [x] 패치 적용 기능: `chimera-studio apply-patches`가 `patches/*.patch`를 submodule에 파일명 순서로 적용하고, 이미 적용된 패치는 건너뜀
- [x] 실행 환경 준비 스크립트 `scripts/setup.sh`: Rust(wasm32 타깃 포함), bun, Python 패키지 설치, 패치 적용, 원본 CLI와 WASM 빌드. `musicxml-to-notes.ts`가 WASM 빌드를 사용하므로 WASM도 빌드함. 새 환경에서 clone부터 실행해서 검증했고, 다시 실행하면 재컴파일 없이 끝남

### 1. separate
- [x] Demucs `htdemucs_6s`로 vocals, drums, bass, guitar, piano, other 분리. `chimera-studio separate SONG [--work DIR]`가 `<work>/stems/<stem>.wav`를 만듦 (work 기본값은 곡 파일 이름). Demucs 4.1.0과 torch 2.14 CPU 환경에서, 4초 길이의 wav와 mp3를 각각 약 10초 만에 분리함
- [ ] 분리 품질 확인 후 보컬 전용 모델 도입 여부 결정

### 2. transcribe
> **2026-11-29 결정: 자동 악보 추출 개선은 여기서 멈춤.** 공개된 최신 추출기인 MuScriptor도 분리된 보컬에서 악기 음을 따라가고, 원곡에서는 드럼을 거의 놓쳤음. 시험곡을 들어 비교한 결과 보컬은 지금의 pYIN 방식이 MuScriptor보다 원곡에 가까웠음. 자동 추출에는 노력으로 넘기 어려운 한계가 있다고 판단함. transcribe는 현재 상태로 두고, 결과 MusicXML은 사람이 MuseScore에서 고치는 것을 전제로 함. 아래의 미완료 항목은 보류함.

`chimera-studio transcribe WORK [--lyrics FILE]`가 `<work>/stems/`를 읽어 `<work>/scores/<stem>.musicxml`을 만듦. 4/4박자, 한 박 = 4분음표, 격자 = 16분음표로 가정함. 작성한 MusicXML은 원본 `musicxml-to-notes.ts`로 다시 읽히는 것을 통합 테스트로 확인함.

- [x] 보컬: librosa pYIN으로 단선율 음높이 추출 → 반음 단위로 반올림 → 60 ms보다 짧은 흔들림은 앞 음에 합침 → MusicXML. 합성한 음으로만 검증했고, 실제 곡으로는 검증하지 않음
- [x] 베이스: 보컬과 같은 방식이며, 음역만 다름
- [ ] 화음 악기(piano, guitar, other): 다성 추출 후 단선율 여러 개로 분할 (선율 하나 = 머리 하나). basic-pitch는 Python 3.13에서 설치되지 않음(구버전 numpy 빌드 실패). 사용하려면 별도 Python 3.11 환경이 필요하거나, Python 3.13을 지원하는 다른 추출기를 찾아야 함
- [ ] 드럼: 타격 이벤트 추출 → 비트박스 입력 형식
- [x] 템포 맵: drums stem에서 librosa 비트 추적으로 박 시각을 찾고, 마디마다 평균 템포를 `<sound tempo>`로 기록함. 악보는 곡이 시작되기 직전의 박에서 시작함
- [x] 가사 정렬(1차): 원본 `chimera syllables`로 가사를 음절로 나누고, 음표에 앞에서부터 하나씩 배정함. 남는 음표는 앞 모음을 끌고, 남는 음절은 경고로 알림. 가사가 없으면 보컬은 "la"로 부름
- [ ] 가사 정렬(개선): 쉼표와 가사 줄바꿈을 프레이즈 경계로 삼아 정렬. 지금은 한 음절이 어긋나면 그 뒤가 모두 밀림
- [~] 악기 파트의 의성 음절: 지금은 모든 음에 "du"를 붙임. 악기별 음절 선택은 미정
- [ ] 보컬이 여러 명인 곡: 지금은 vocals stem 하나에서 단선율 하나만 추출하므로, 화음을 넣는 코러스나 듀엣의 두 번째 목소리는 사라지거나 메인 선율과 섞임. 보컬을 사람별로 나누는 방법(보컬 전용 분리 모델, 다성 추출 후 성부 분리)과, 가사 파일에서 코러스를 표시하는 형식(예: 괄호 안 가사는 코러스)을 정해야 함
- [ ] 박자표 추정: 지금은 4/4로 고정함
- [~] MuseScore 호환: 첫 버전은 음표 종류(`<type>`)가 없고 5/16처럼 음표 하나로 쓸 수 없는 길이가 있어서, MuseScore가 마디를 17/16, 19/16으로 읽고 손상된 파일로 판단했음. 모든 음표와 쉼표를 단순/점 음표 값으로 쪼개고 `<type>`을 쓰도록 고침. MuseScore에서 다시 열어 보는 확인이 남음
- [x] 평가 명령 `chimera-studio evaluate WORK`: 악보를 오차 없는 악기로 연주한 음높이 곡선을 만들고, stem에서 측정한 음높이 곡선과 시간 구간마다 비교함(음 검출률, 잘못된 검출률, 음높이 정확도, 옥타브 무시 정확도). transcribe가 `<work>/analysis/`에 음높이 곡선과 악보 시작 시각을 저장함
- [x] 음 나누기 개선: 중앙값 평활화, 히스테리시스(0.8반음), 60 ms 공백 메우기, 120 ms 미만 음 병합. 찾은 템포가 90 bpm 미만이면 두 배로 봄. 첫 시험곡에서 보컬 음높이 정확도 73.6% → 77.7%, 잘못된 검출률 25.9% → 16.7%, 베이스 83.8% → 88.4%. 격자에 맞추기 전에는 보컬 82.3%이므로, 남은 손실의 대부분은 16분음표 격자 맞춤에서 생김
- [~] 실제 곡으로 추출 품질 확인. 품질이 부족하면 보컬과 베이스에도 basic-pitch 도입을 검토함. 첫 시험곡(188초, 2코어 CPU): separate 약 5분, transcribe 약 2분 20초, 파트 하나 렌더링 약 2분. 발견한 문제:
  - (아래는 개선 전 기록이며, 개선 결과는 위 "음 나누기 개선" 항목에 있음)
  - 보컬 음표가 지나치게 잘게 쪼개짐: 가사는 341음절인데 음표는 456개이고, 음표 조각의 74%가 16분음표 하나 길이임. 비브라토나 음 사이를 미끄러지는 소리가 반음 경계를 넘을 때마다 새 음표가 생기는 것으로 추정함 → 음높이 평활화, 히스테리시스, 인접한 짧은 음 병합 검토
  - 음표가 음절보다 많아서, 가사가 앞에서부터 밀려 배정됨 → 시각 기반 정렬(Whisper 단어 시각) 검토
  - 보컬 음역이 MIDI 36~82로 나옴. 낮은 쪽은 옥타브 오류나 반주 소리가 섞인 것으로 추정함
  - 템포가 마디마다 63~78 bpm 사이에서 흔들려서 템포 변경이 46번 기록됨. 비트 추적의 오차로 보임 → 평활화 필요. 67 bpm이 실제 템포의 절반일 가능성도 있음(그러면 격자가 실제로는 8분음표 단위가 됨)
- [x] 끊김 노이즈: 소절 끝에서 목소리가 숨소리로 흐려질 때 pYIN이 음높이를 계속 이어 붙여(흔히 한 옥타브 아래) 갑자기 낮은 음이 생겼음. stem별로 목소리 확률과 음량 기준으로 구간을 걸러 내고(보컬 0.05와 -60 dB, 베이스는 음량만), 소절 끝의 0.3초 미만이고 5반음 이상 떨어지는 꼬리 음을 지움. 시험곡 보컬 음표 446 → 368개(가사 341음절). 귀로 확인하는 작업이 남음
- [x] MuScriptor 시험(T4 GPU, large 모델, Python 3.12 별도 환경): 원곡 전체는 약 4분, 보컬 stem은 약 1분 40초 걸림. 귀로 비교한 결과 보컬은 pYIN 방식이 더 가까웠고, MuScriptor는 보컬에서도 악기 음을 따라가는 경우가 있었음. 원곡에서는 어쿠스틱 기타 707음, 목소리 181음, 드럼 3음만 나왔고 베이스와 피아노 트랙은 없었음. 보컬 stem에서는 목소리 375음이 나옴. pYIN 곡선과 비교하면 시간을 0.5초 밀었을 때 음높이 일치가 66.5%로 가장 높았음(시간 정렬이나 분석 스크립트의 MIDI 해석 문제로 추정하며, 확인하지 않음). 가중치 라이선스는 CC BY-NC 4.0(비상업)이고 Hugging Face 인증이 필요함. 악기 stem별 시험은 하지 않음
- [ ] (선택) 음성 인식으로 가사 초안 생성

### 2b. split
악보 하나(여러 파트, 화음, 한 보표에 겹친 선율 포함 가능)를 머리 하나가 부를 단선율 파일 여러 개로 나눔. 원본 `musicxml-to-notes.ts`가 받아들이는 형식(한 파트, 한 성부, 화음 없음)으로 출력함.
`chimera-studio split SCORE... --work WORK`가 `WORK/voices/<이름>.musicxml`(머리 하나당 파일 하나)과 `WORK/voices/<이름>.drums.json`(드럼)을 만듦. `.musicxml`, `.xml`, `.mxl`을 읽음. 이름 규칙: 파트 이름의 영문 slug(영문 글자가 없으면 파트 id), 성부가 여럿이면 `-v<번호>`, 화음 선율이면 `-<k>`(1이 맨 위). 이름이 겹치면 같은 파일에서는 `-<파트 id>`, 다른 파일에서는 `-<파일 이름>`을 붙임.

- [x] 여러 파트가 든 악보 → 파트별 파일. 각 출력은 `P1` 파트 하나만 가짐
- [x] 한 보표에 겹친 선율(MusicXML `<voice>`, `<backup>`) → 성부별 파일. 성부가 비는 구간은 쉼표로 채움. 큰보표(`<staves>`)는 성부의 보표에 맞는 음자리표 하나만 남김
- [x] 화음 → 음 개수만큼 단선율로 나눔. 파트 안에서 가장 큰 화음의 음 개수만큼 머리를 만들고, 각 화음의 음을 위에서부터 순서대로 1번, 2번, … 머리에 배정함. 음이 모자라는 머리는 그동안 쉼표 (2026-11-29 결정). 붙임줄은 같은 머리가 같은 음을 이어 갈 때만 남김
- [x] 가사: 1번 머리(맨 위 음)가 원래 가사를 그대로 부르고, 화음을 나눠 새로 생긴 머리에는 의성 음절 "u"를 붙임 (2026-11-29 결정). 추가로 정한 규칙: 가사가 전혀 없는 성부(악기 파트)는 모든 머리가 음마다 "u"를 부름. 첫 음에 가사가 없으면 그 음에 "u"를 붙임(원본 변환기가 첫 음의 가사를 요구함). 붙임줄로 이어지는 음에는 음절을 붙이지 않음
- [x] 드럼 파트(음높이 없는 타악기, 또는 타악기 음자리표) → `<이름>.drums.json`: `tempos`, `beats_per_measure`, `hits`([박 위치, 악기 이름])를 4분음표 박 단위로 기록함. 악기 이름은 악보의 score-instrument 이름이고, 없으면 표시 음높이(예: "E5")
- [x] 템포 표시, 박자표, 조표, 마디 번호, 도돌이표·괄호(barline)는 모든 출력 파일에 유지. 꾸밈음, 빔, 코드 기호(`<harmony>`)는 버림
- [ ] 드럼 hits에는 도돌이표를 펼치지 않음. 음높이 파트는 원본 변환기가 도돌이표를 펼치므로, 도돌이표가 있는 곡에서는 드럼과 어긋남
- [ ] 한 화음 안에서 음 길이가 서로 다르면 첫 음의 길이를 따름. 드문 경우라 처리하지 않음
- [ ] 실제 MuseScore 악보(여러 파트, 큰보표, 셋잇단음표)로 검증

### 3. render
- [x] 패치 `0001-musicxml-to-notes-non-latin-lyrics`: `musicxml-to-notes.ts` 한국어 가사 지원. 원래 `replace(/[^A-Za-z']/g, "")`가 라틴 문자 외의 글자를 지워서 한글 가사가 "has no letters" 오류로 중단되었음. 필터를 `\p{L}\p{M}`으로 바꾸고, 원본 테스트 파일에 한국어 테스트 3개를 추가함. 변환 결과가 `render notes --tele`까지 렌더링되는 것도 확인함
- [x] 패치 `0002-musicxml-to-notes-tempo-changes`: 템포가 바뀌는 파트는 bpm 60(1박 = 1초)으로 쓰고, 각 음의 길이를 그 음이 놓인 템포에서의 초로 바꿈. 마디 중간의 템포 변경, 붙임줄, 쉼표도 처리함. 템포가 하나이거나 `--bpm`을 주면 이전과 같음. notes JSON에 템포 맵을 넣는 방식은 Rust 수정이 필요해서 택하지 않음
- [ ] 패치: 비트박스 이벤트 타임라인 입력 (split이 만드는 `*.drums.json`을 읽도록)
- [x] `chimera-studio render WORK [--body NAME=BODY ...]`: `WORK/voices/*.musicxml`마다 변환기와 `chimera render notes --tele`를 실행해서 `WORK/parts/<이름>.wav`와 `.tele`를 만듦. 기본 체형은 female
- [x] 파트 WAV를 더해서 `WORK/mix.wav` 생성. 합이 찢어질 만큼 크면 전체 크기를 줄임
- 시험곡(보컬 female, 베이스 male, 188초): 2코어 CPU에서 4분 49초. CHIMERA는 마지막 음 뒤에 약 0.7초의 꼬리를 붙임
- [ ] 파트 수가 많을 때 렌더링 시간: 파트 하나에 곡 길이의 약 0.8배가 걸리므로, 머리가 많으면 병렬 실행을 검토함

### 4. video
- [ ] `.tele` 형식 문서(`docs/tele.md`): 원본 v1 형식 요약과, 이 프로젝트에서 확장한 내용
- [ ] 외형 설정 파일 형식 정의 (체형 외의 색상, 카메라, 해상도, fps 등)
- [ ] 원본 three.js 머리 렌더러를 헤드리스 브라우저에서 프레임 단위로 구동
- [ ] `.tele`(약 62.5 fps)를 영상 fps로 보간
- [ ] 알파 채널 프레임 → ProRes 4444 `.mov`, 옵션으로 WebM

### 5. 완성 후 검토
- [ ] torch 없이 음원을 분리하는 옵션. 음원 분리에 계속 Demucs를 쓴다면, 용량이 큰 torch에 의존하지 않고 실행하는 방법을 선택 사항으로 제공함. 후보는 Demucs를 C++로 포팅한 구현(demucs.cpp)과 ONNX Runtime으로 변환한 모델이며, `htdemucs_6s` 지원 여부와 품질 차이를 검증해야 함
- [ ] GPU가 없는 환경에서 헤드리스 WebGL 렌더링 속도 확인. 영상 렌더링이 파이프라인 전체의 병목이 될 가능성이 높으므로, 전체 파이프라인을 완성한 다음에 측정하고 개선 방법을 검토함

## 보류된 대안

- **2단계 음원 분리:** 보컬 전용 모델(예: BS-RoFormer, MDX 계열)로 보컬을 먼저 분리하고, 반주에 Demucs를 적용함. 단일 모델의 보컬 품질이 부족할 때 도입함.

## 미정 사항

- 영상 화면 구성: 3D 머리만인지, 2D 단면도와 가사 자막을 넣을지
- 영상 크기(9:16 또는 16:9)와 fps
- 파트별 체형(male/female/child) 기본값
- 템포 맵을 보존하는 구체적인 방식: notes JSON에 템포 맵을 추가하는 패치, 또는 bpm 60에 박자를 초 단위로 환산하는 방식
