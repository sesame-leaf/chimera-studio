# chimera-studio

chimera-studio는 악보(MusicXML)의 모든 파트를 [CHIMERA](https://github.com/jamesondh/chimera-vocal-synth)로 합성하는 CLI입니다. CHIMERA는 물리 모델링 방식의 음성 합성기입니다. 최종 출력은 CHIMERA가 합성한 음악과, 파트별 알파 채널 영상입니다. 악보는 외부에서 구한 MusicXML을 쓰거나, mp3에서 자동으로 만든 초안을 MuseScore에서 고쳐서 씁니다.

> 이 프로젝트는 개발 단계입니다. 현재는 영상 생성(`video`)과 드럼 합성을 뺀 나머지가 동작합니다. 자세한 내용은 [진행 상태](#진행-상태)를 참고하세요.

## 원본 CHIMERA와의 관계

chimera-studio는 원본 CHIMERA를 대체하지 않고, 원본 위에 곡 단위 작업 흐름을 더하는 확장 프로젝트입니다.

- 원본은 `vendor/chimera-vocal-synth`에 git submodule로 들어 있습니다. 원본 코드는 직접 수정하지 않고, 필요한 변경은 `patches/`의 패치 파일로 관리합니다.
- 원본에 이미 있는 도구(MusicXML 변환, 오프라인 렌더링, `.tele` 기록, 3D 머리 렌더러 등)는 다시 만들지 않고 그대로 사용합니다. 부족한 부분만 패치합니다.
- 조율 CLI는 Python으로 작성되어 있으며, 원본의 Rust CLI(`chimera`)와 bun 도구는 하위 프로세스로 호출합니다.
- 최종 음악에는 CHIMERA가 합성한 소리만 들어갑니다. 원곡 음원은 출력에 섞이지 않습니다.
- 원본 CHIMERA는 MIT 라이선스로 배포됩니다(`vendor/chimera-vocal-synth/LICENSE`).

## 파이프라인

단계마다 결과를 파일로 저장하므로, 중간 파일부터 다시 실행할 수 있습니다.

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

1. **separate** (초안 경로): Demucs `htdemucs_6s` 모델로 곡을 vocals, drums, bass, guitar, piano, other 여섯 개 스템으로 분리합니다.
2. **transcribe** (초안 경로): 드럼 스템에서 박의 시각(템포 맵)을 찾고, 보컬과 베이스 스템에서 음높이를 추출해서 MusicXML 악보를 만듭니다. 사용자가 입력한 가사 텍스트는 보컬 음표에 음절 단위로 배정합니다. 자동 추출에는 한계가 있으므로, 결과는 MuseScore에서 고쳐 쓰는 초안으로 봐야 합니다. 화음 악기와 드럼은 변환하지 않습니다.
3. **split**: 악보를 "머리 하나가 부를 단선율 하나"씩 파일로 나눕니다. 여러 파트, 한 보표에 겹친 선율, 화음을 나누고, 드럼 파트는 비트박스용 타격 목록으로 따로 내보냅니다. 화음은 위의 음부터 1번, 2번, … 머리에 배정하고, 1번 머리만 원래 가사를 부르며 나머지 머리는 "u"로 부릅니다.
4. **render**: 각 단선율 악보를 원본의 `tools/musicxml-to-notes.ts`로 notes JSON으로 바꾸고, `chimera render notes ... --tele`로 파트별 WAV와 `.tele`를 만든 다음, 모든 파트를 더해서 `mix.wav`를 만듭니다. 드럼 합성은 아직 지원하지 않습니다.
5. **video** (계획): `.tele` 파일을 원본의 three.js 머리 렌더러로 그려서 파트별 알파 채널 영상을 만듭니다. 기본 형식은 ProRes 4444 `.mov`이고, 옵션으로 WebM(VP9 알파)을 지원할 예정입니다.

`.tele`는 CHIMERA가 렌더링 중에 기록하는 음향 상태 파일입니다. v1 형식은 원본의 `crates/chimera-cli/src/render.rs`에 있는 `TeleRecorder`에 문서화되어 있습니다.

## 진행 상태

계획과 결정 사항은 [PLAN.md](PLAN.md)에서 추적합니다. 현재 상태는 다음과 같습니다.

| 단계 | 상태 |
|---|---|
| 0. 기반 (submodule, 패키지 골격, `apply-patches`, `scripts/setup.sh`) | 완료 |
| 1. separate | 동작함 |
| 2. transcribe | 보컬과 베이스는 동작함(초안 수준). 개선은 중단했습니다 |
| 2b. split | 동작함. 실제 MuseScore 악보로는 아직 검증하지 않았습니다 |
| 3. render | 동작함. 드럼(비트박스) 합성은 미구현입니다 |
| 4. video | 미착수 |

CLI에는 `video`와 `all` 명령이 등록되어 있지만, 실행하면 `not implemented yet`을 출력하고 종료 코드 1로 끝납니다.

## 설치

### 요구 사항

- Python 3.11 이상
- git
- `curl` (Rust와 bun이 설치되어 있지 않을 때 `scripts/setup.sh`가 이를 사용해서 설치합니다)

### 설치 절차

submodule까지 함께 받아야 하므로 `--recurse-submodules`로 clone합니다.

```bash
git clone --recurse-submodules https://github.com/sesame-leaf/chimera-studio.git
cd chimera-studio
scripts/setup.sh
```

`scripts/setup.sh`는 다음 작업을 순서대로 수행합니다. 이미 끝난 단계는 건너뛰므로 다시 실행해도 안전합니다.

1. submodule이 비어 있으면 `git submodule update --init --recursive`를 실행합니다.
2. Rust가 없으면 rustup으로 설치하고, `wasm32-unknown-unknown` 타깃을 추가합니다.
3. bun이 없으면 설치합니다.
4. `pip install -e ".[dev,separate,transcribe]"`로 이 패키지를 설치합니다. 이때 pytest, Demucs, librosa가 함께 설치됩니다.
5. `chimera-studio apply-patches`로 `patches/`의 패치를 submodule에 적용합니다.
6. submodule 안에서 `bun install`, `cargo build --release -p chimera-cli`, `bun run wasm`을 실행해서 원본 CLI와 WASM을 빌드합니다. `musicxml-to-notes.ts`가 WASM 빌드를 사용하기 때문에 WASM도 빌드합니다.

빌드가 끝나면 원본 CLI는 `vendor/chimera-vocal-synth/target/release/chimera`에 생성됩니다.

## 사용법

### 음원 분리

```bash
chimera-studio separate song.mp3
```

Demucs `htdemucs_6s`로 곡을 분리해서 `<work>/stems/<stem>.wav` 여섯 개를 만들고, 스템 이름과 파일 경로를 한 줄씩 출력합니다. 작업 디렉터리(`<work>`)는 기본적으로 곡 파일 이름에서 확장자를 뺀 이름입니다. 위 예시에서는 `song/stems/`에 결과가 생성됩니다. 다른 위치를 쓰려면 `--work`를 지정합니다.

```bash
chimera-studio separate song.mp3 --work work/song
```

같은 작업 디렉터리에서 다시 실행하면 이전 스템은 새 결과로 교체됩니다.

### 악보 변환

```bash
chimera-studio transcribe song --lyrics lyrics.txt
```

`separate`가 만든 작업 디렉터리(`song/`)의 스템을 읽어서 `song/scores/vocals.musicxml`과 `song/scores/bass.musicxml`을 만듭니다. 가사 파일은 UTF-8 텍스트이며, 한국어와 영어를 쓸 수 있습니다. 가사는 원본 CHIMERA의 `chimera syllables`로 음절을 나눈 뒤, 보컬 음표에 앞에서부터 하나씩 배정합니다.

- 음절보다 음표가 많으면, 남는 음표는 마지막 음절의 모음을 길게 끕니다.
- 음표보다 음절이 많으면, 남는 음절을 경고로 출력합니다.
- `--lyrics`를 생략하면 보컬은 모든 음을 "la"로 부릅니다. 베이스는 모든 음을 "du"로 부릅니다.

악보는 4/4박자, 16분음표 격자로 작성합니다. 찾은 템포가 90bpm보다 느리면 실제 박의 절반을 찾은 것으로 보고 템포를 두 배로 씁니다. 자동 변환 결과에는 오류가 있을 수 있으므로, MuseScore에서 열어 고친 뒤 다음 단계로 넘기는 것을 전제로 합니다.

### 악보 평가

```bash
chimera-studio evaluate song
```

`transcribe`가 만든 악보를 원래 스템과 비교해서 점수를 출력하고, `song/analysis/report.json`에 저장합니다. 악보를 오차 없는 악기로 연주했을 때의 음높이를, 스템에서 측정한 음높이와 시간 구간마다 비교합니다.

| 열 | 뜻 |
|---|---|
| `recall` | 스템에서 소리가 나는 구간 중, 악보에도 음이 있는 구간의 비율 |
| `false+` | 스템이 조용한 구간 중, 악보에 음이 있는 구간의 비율 |
| `pitch` | 스템에서 소리가 나는 구간 중, 악보의 음높이가 반음의 절반 이내로 맞는 구간의 비율 |
| `chroma` | `pitch`와 같지만, 옥타브 차이는 맞은 것으로 계산한 비율 |

변환 방식을 바꿨을 때 결과가 좋아졌는지 숫자로 확인하는 용도입니다.

### 악보 나누기

```bash
chimera-studio split score.musicxml --work song
```

악보를 머리 하나가 부를 단선율 파일로 나눠서 `song/voices/<이름>.musicxml`에 씁니다. `.mxl`(압축된 MusicXML)도 읽고, 악보 파일을 여러 개 줄 수도 있습니다. 파일 이름은 파트 이름을 바탕으로 정하며, 한 보표의 선율마다 `-v<N>`, 화음의 줄마다 `-<k>`(1이 맨 위)가 붙습니다. 예를 들어 `piano-v1-2`는 피아노 첫 번째 선율에서 위에서 두 번째 음입니다. 드럼 파트는 `song/voices/<이름>.drums.json`으로 내보냅니다. 실행할 때마다 `voices/`의 이전 결과를 지우고 새로 씁니다.

`transcribe`가 만든 초안은 이미 단선율이므로 그대로 나옵니다. 그래도 MuseScore에서 고치는 동안 화음이 생길 수 있으므로, 언제나 split을 거친 뒤 render로 넘깁니다.

### 합성

```bash
chimera-studio render song --body bass=male
```

`song/voices/*.musicxml`을 하나씩 CHIMERA로 불러서 `song/parts/<이름>.wav`와 `.tele`를 만들고, 모든 파트를 더해서 `song/mix.wav`를 만듭니다. 합이 너무 커서 소리가 찢어질 때는 전체 크기를 줄입니다.

- `--body 이름=체형`으로 파트마다 목소리 체형을 정합니다. 체형은 `male`, `female`, `child` 중 하나이며, 기본값은 `female`입니다. 여러 번 줄 수 있습니다.
- 악보 중간에 템포가 바뀌어도 그 변화를 따라 부릅니다(패치 `0002`).
- 드럼 파트(`*.drums.json`)는 아직 합성하지 않고, 건너뛰었다고 알립니다.
- CHIMERA는 마지막 음 뒤에 약 0.7초의 꼬리를 붙입니다. 2코어 CPU에서 파트 하나를 렌더링하는 데 곡 길이의 약 0.8배가 걸립니다.

### 패치 적용

```bash
chimera-studio apply-patches
```

`patches/*.patch`를 파일명 순서대로 submodule에 적용합니다. 이미 적용된 패치는 `skipped`로 표시하고 건너뜁니다. 적용할 수 없는 패치가 있으면 오류를 출력하고 종료 코드 1로 끝나며, 그 패치는 submodule에 반영되지 않습니다. `--repo`와 `--patches`로 대상 저장소와 패치 디렉터리를 바꿀 수 있습니다. `scripts/setup.sh`가 이 명령을 실행하므로, 보통은 직접 실행할 필요가 없습니다.

### 계획된 명령

아래 명령은 **계획** 단계이며 아직 동작하지 않습니다. 인자 형식은 PLAN.md의 설계안이고, 구현하면서 바뀔 수 있습니다.

```
# 계획: 아직 구현되지 않았습니다
chimera-studio video      parts/*.tele [--look x.toml] → parts/*.mov (또는 --webm)
chimera-studio all        song.mp3 --lyrics lyrics.txt → 전체 실행
```

## 원본 연동 방식

원본 저장소는 `vendor/chimera-vocal-synth` submodule로 고정되어 있습니다(현재 커밋 `68b4bc7`). submodule 안의 파일을 직접 수정해서 커밋하지 않고, 변경 사항은 모두 `patches/`에 `git diff` 형식의 패치 파일로 둡니다. 패치는 `chimera-studio apply-patches`가 파일명 순서대로 적용하므로, 패치 파일 이름은 `0001-`, `0002-`처럼 번호로 시작합니다.

### 현재 패치 목록

| 패치 | 목적 |
|---|---|
| `0001-musicxml-to-notes-non-latin-lyrics.patch` | `tools/musicxml-to-notes.ts`가 한국어 가사를 처리하도록 합니다. 원래 코드는 `replace(/[^A-Za-z']/g, "")`로 라틴 문자 외의 글자를 지웠기 때문에, 한글 가사가 "has no letters" 오류로 중단되었습니다. 필터를 유니코드 문자 클래스(`\p{L}\p{M}`)로 바꾸고, `tests/musicxml-to-notes.test.ts`에 한국어 가사 테스트 3개를 추가합니다. |
| `0002-musicxml-to-notes-tempo-changes.patch` | 원래 변환기는 파트 전체를 첫 템포로 불렀습니다. 템포가 바뀌는 파트는 bpm 60(1박 = 1초)으로 쓰고, 각 음의 길이를 그 음이 놓인 템포에서의 초로 바꿔서, 템포 변화가 그대로 유지되게 합니다. 템포가 하나뿐이거나 `--bpm`을 주면 이전과 같습니다. 테스트 4개를 추가합니다. |

비트박스 이벤트 타임라인 입력을 위한 패치도 계획되어 있습니다(PLAN.md 3단계).

## 개발

개발 규칙은 [CLAUDE.md](CLAUDE.md)에 정리되어 있으며, 원본 자체의 규칙은 `vendor/chimera-vocal-synth/CLAUDE.md`와 `AGENTS.md`에 있습니다. 이 프로젝트는 TDD로 개발합니다. 작업을 진행하면 PLAN.md의 체크리스트도 함께 갱신해야 합니다.

### 소스 구성

- `src/chimera_studio/cli.py`: CLI 진입점과 하위 명령 정의
- `src/chimera_studio/separate.py`: 1단계 음원 분리(Demucs 호출)
- `src/chimera_studio/transcribe/`: 2단계 악보 변환. 템포 맵(`tempo.py`, `beats.py`), 음높이 추출(`pitch.py`), 16분음표 격자 맞춤(`quantize.py`), 가사 배정(`lyrics.py`), MusicXML 작성(`musicxml.py`), 전체 흐름(`pipeline.py`)으로 나뉩니다.
- `src/chimera_studio/split.py`: 악보를 단선율 파일로 나누기
- `src/chimera_studio/render.py`: CHIMERA 합성과 섞기
- `src/chimera_studio/evaluate.py`: 악보와 스템을 비교하는 평가
- `src/chimera_studio/upstream.py`: 원본 checkout과 빌드 결과물의 경로
- `src/chimera_studio/vendor.py`: submodule에 패치를 적용하는 기능
- `tests/`: pytest 테스트
- `patches/`: 원본에 적용하는 패치 파일
- `scripts/setup.sh`: 실행 환경 준비 스크립트

### 테스트 실행

```bash
pytest
```

실제 외부 도구를 실행하는 느린 테스트에는 `integration` 마커가 붙어 있습니다. 통합 테스트는 실제 Demucs와 librosa를 실행하고, 원본의 `chimera` CLI와 `musicxml-to-notes.ts`로 결과를 검증합니다. 필요한 도구(Demucs, librosa, ffmpeg, bun, 원본 빌드)가 없으면 해당 테스트는 건너뜁니다.

```bash
# 빠른 단위 테스트만 실행합니다
pytest -m "not integration"

# 통합 테스트만 실행합니다
pytest -m integration
```

원본 저장소의 테스트는 submodule 안에서 `bun test tests`로 실행합니다. PLAN.md에 따르면 2코어 CPU 환경에서는 패치 없이도 5개 테스트가 실패하며, 패치를 검증할 때는 이 실패를 기준선으로 삼습니다.
