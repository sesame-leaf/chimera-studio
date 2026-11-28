import pytest

from chimera_studio.cli import main

STAGES = ["separate", "transcribe", "render", "video", "all"]


def test_help_lists_every_stage(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for stage in STAGES + ["apply-patches"]:
        assert stage in out


def test_no_command_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


@pytest.mark.parametrize("stage", STAGES)
def test_unimplemented_stages_fail_clearly(stage: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([stage]) == 1
    assert "not implemented" in capsys.readouterr().err


def test_apply_patches_command(tmp_path, capsys: pytest.CaptureFixture[str], monkeypatch) -> None:
    calls = []

    class Result:
        applied = ["0001-x.patch"]
        skipped = ["0002-y.patch"]

    def fake_apply(repo, patches):
        calls.append((repo, patches))
        return Result()

    monkeypatch.setattr("chimera_studio.cli.apply_patches", fake_apply)

    assert main(["apply-patches", "--repo", str(tmp_path / "r"), "--patches", str(tmp_path / "p")]) == 0
    assert calls == [(tmp_path / "r", tmp_path / "p")]
    out = capsys.readouterr().out
    assert "applied 0001-x.patch" in out
    assert "skipped 0002-y.patch" in out
