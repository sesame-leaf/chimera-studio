"""Apply this project's patches to the upstream chimera-vocal-synth submodule."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path


class PatchError(RuntimeError):
    pass


@dataclass
class PatchResult:
    applied: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _git_apply(repo: Path, patch: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), "apply", *flags, str(patch.resolve())],
        capture_output=True,
        text=True,
    )


def apply_patches(repo: Path, patches: Path) -> PatchResult:
    """Apply every `*.patch` in `patches` to `repo`, in filename order.

    A patch that is already applied is skipped, so running this again is safe. A patch that
    neither applies nor is already applied raises `PatchError`; `git apply` is all-or-nothing per
    patch, so that patch leaves the tree untouched.
    """
    result = PatchResult()
    for patch in sorted(Path(patches).glob("*.patch")):
        if _git_apply(repo, patch, "--check", "--reverse").returncode == 0:
            result.skipped.append(patch.name)
            continue
        applied = _git_apply(repo, patch)
        if applied.returncode != 0:
            raise PatchError(f"{patch.name} does not apply to {repo}:\n{applied.stderr.strip()}")
        result.applied.append(patch.name)
    return result
