# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 개요

chimera-studio는 mp3 한 곡을 입력받아, 모든 파트를 [CHIMERA](https://github.com/jamesondh/chimera-vocal-synth)(물리 모델링 음성 합성기)로 합성한 음악과 파트별 알파 채널 영상을 출력하는 CLI입니다. 진행 계획과 결정 사항은 [PLAN.md](PLAN.md)에서 추적하며, 작업을 진행하면 PLAN.md의 체크리스트도 함께 갱신해야 합니다.

파이프라인: mp3 → 음원 분리(Demucs) → 파트별 MusicXML → `musicxml-to-notes.ts` → `chimera render notes --tele` → 파트별 WAV와 `.tele` → 합성 음악과 알파 채널 영상

## 원본 연동 규칙

- 원본은 `vendor/chimera-vocal-synth` git submodule입니다. submodule 안의 파일을 직접 수정해서 커밋하지 않고, 변경 사항은 `patches/`에 패치 파일로 둡니다.
- 원본에 이미 있는 도구(MusicXML 변환, 오프라인 렌더링, `.tele` 기록, 3D 머리 렌더러 등)는 다시 만들지 않습니다. 부족한 부분만 패치합니다.
- 원본 자체의 규칙은 `vendor/chimera-vocal-synth/CLAUDE.md`와 `AGENTS.md`에 있습니다.
- 조율 CLI는 Python으로 작성하고, 원본 Rust CLI와 bun 도구는 하위 프로세스로 호출합니다.

## 설계 원칙

- 단계(`separate`, `transcribe`, `render`, `video`)마다 결과를 파일로 저장하고, 중간 파일부터 다시 실행할 수 있어야 합니다. MusicXML은 사람이 MuseScore에서 수정하는 지점입니다.
- 템포 변화(템포 맵)를 보존해야 합니다. 원본 `musicxml-to-notes.ts`는 첫 템포만 사용하므로 주의합니다.
- `.tele`는 음향 상태만 담습니다. 머리 외형 설정은 별도 설정 파일로 분리합니다. `.tele` v1 형식은 `vendor/chimera-vocal-synth/crates/chimera-cli/src/render.rs`의 `TeleRecorder`에 문서화되어 있습니다.

## 실행 환경

빌드와 테스트는 Colab에서 실행합니다. `.claude/skills/colab-operator/SKILL.md`에 `colab` CLI 사용법이 정의되어 있습니다.

- 세션은 과금되는 VM이므로, 작업이 끝나면 `colab stop`으로 반드시 해제합니다.
- 세션 생성 시에는 항상 `-s <name>`으로 이름을 지정합니다. 테스트에는 GPU가 필요 없으므로 CPU 세션을 재사용합니다.
- 에이전트 환경에서는 `--auth=adc` 인증이 가장 안정적이며, `colab repl`이나 인자 없는 `colab ssh`처럼 TTY가 필요한 명령은 사용하지 않습니다.
