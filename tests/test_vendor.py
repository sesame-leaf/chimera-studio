import subprocess
from pathlib import Path

import pytest

from chimera_studio.vendor import PatchError, apply_patches


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "upstream"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.email", "test@example.com")
    git(r, "config", "user.name", "test")
    (r / "a.txt").write_text("one\ntwo\nthree\n")
    (r / "b.txt").write_text("alpha\n")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "base")
    return r


def make_patch(repo: Path, out: Path, path: str, new_text: str) -> Path:
    """Write a patch that changes `path` to `new_text`, then restore the repo."""
    (repo / path).write_text(new_text)
    out.write_text(git(repo, "diff"))
    git(repo, "checkout", "--", path)
    return out


def test_applies_a_patch(repo: Path, tmp_path: Path) -> None:
    patches = tmp_path / "patches"
    patches.mkdir()
    make_patch(repo, patches / "0001-a.patch", "a.txt", "one\nTWO\nthree\n")

    result = apply_patches(repo, patches)

    assert (repo / "a.txt").read_text() == "one\nTWO\nthree\n"
    assert result.applied == ["0001-a.patch"]
    assert result.skipped == []


def test_second_run_skips_already_applied_patches(repo: Path, tmp_path: Path) -> None:
    patches = tmp_path / "patches"
    patches.mkdir()
    make_patch(repo, patches / "0001-a.patch", "a.txt", "one\nTWO\nthree\n")
    apply_patches(repo, patches)

    result = apply_patches(repo, patches)

    assert (repo / "a.txt").read_text() == "one\nTWO\nthree\n"
    assert result.applied == []
    assert result.skipped == ["0001-a.patch"]


def test_applies_patches_in_filename_order(repo: Path, tmp_path: Path) -> None:
    patches = tmp_path / "patches"
    patches.mkdir()
    # 0002 only applies on top of 0001
    make_patch(repo, patches / "0001-a.patch", "a.txt", "one\nTWO\nthree\n")
    (repo / "a.txt").write_text("one\nTWO\nthree\n")
    git(repo, "add", "a.txt")  # diff 0002 against the state after 0001
    make_patch(repo, patches / "0002-a.patch", "a.txt", "one\nTWO\nTHREE\n")
    git(repo, "reset", "-q")
    git(repo, "checkout", "--", "a.txt")

    result = apply_patches(repo, patches)

    assert (repo / "a.txt").read_text() == "one\nTWO\nTHREE\n"
    assert result.applied == ["0001-a.patch", "0002-a.patch"]


def test_ignores_files_that_are_not_patches(repo: Path, tmp_path: Path) -> None:
    patches = tmp_path / "patches"
    patches.mkdir()
    (patches / "README.md").write_text("notes\n")

    result = apply_patches(repo, patches)

    assert result.applied == [] and result.skipped == []


def test_conflicting_patch_raises_and_leaves_the_file_unchanged(repo: Path, tmp_path: Path) -> None:
    patches = tmp_path / "patches"
    patches.mkdir()
    make_patch(repo, patches / "0001-b.patch", "b.txt", "beta\n")
    (repo / "b.txt").write_text("gamma\n")  # upstream moved on

    with pytest.raises(PatchError, match="0001-b.patch"):
        apply_patches(repo, patches)

    assert (repo / "b.txt").read_text() == "gamma\n"
