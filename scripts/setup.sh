#!/usr/bin/env bash
# Prepare a machine to run chimera-studio: toolchains, the patched upstream, and its builds.
# Safe to run again; every step skips what is already done.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
vendor="$root/vendor/chimera-vocal-synth"
cd "$root"

step() { printf '\n== %s\n' "$*"; }

step "upstream submodule"
if [ ! -e "$vendor/Cargo.toml" ]; then
  git submodule update --init --recursive
fi

step "rust (with the wasm32 target)"
if ! command -v cargo >/dev/null; then
  if [ ! -x "$HOME/.cargo/bin/cargo" ]; then
    curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
  fi
  export PATH="$HOME/.cargo/bin:$PATH"
fi
rustup target add wasm32-unknown-unknown

step "bun"
if ! command -v bun >/dev/null; then
  if [ ! -x "$HOME/.bun/bin/bun" ]; then
    curl -fsSL https://bun.sh/install | bash
  fi
  export PATH="$HOME/.bun/bin:$PATH"
fi

step "python package"
python3 -m pip install -q -e ".[dev,separate,transcribe]"

step "patches"
python3 -m chimera_studio.cli apply-patches

step "upstream builds (native CLI and wasm)"
(
  cd "$vendor"
  bun install --frozen-lockfile
  cargo build --release -p chimera-cli
  bun run wasm
)

step "done"
echo "chimera CLI: $vendor/target/release/chimera"
