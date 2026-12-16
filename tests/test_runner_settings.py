"""Tests for runner settings validation and shell-safe quoting."""
from __future__ import annotations

from pathlib import Path
import shlex

import pytest

from rocketcfd.gui.job_runner import DockerExecutionBackend, select_execution_backend
from rocketcfd.openfoam import runner
from rocketcfd.openfoam.safe_settings import validated_runner_setting
from rocketcfd.openfoam.settings import WslSettings


@pytest.mark.parametrize("key", ["openfoam_bashrc", "case_root", "wsl_distro", "docker_image"])
@pytest.mark.parametrize(
    "bad_value",
    [
        "; rm -rf ~",
        "$(id)",
        "`id`",
        "a'b",
        "a\nb",
        "--privileged",
        "",
        "x" * 300,
    ],
)
def test_validated_runner_setting_rejects_injection(key: str, bad_value: str) -> None:
    """Refuse shell metacharacters, flags, newlines, empty strings, and overly long values."""
    with pytest.raises(ValueError, match="not allowed"):
        validated_runner_setting(key, bad_value)


@pytest.mark.parametrize(
    ("key", "good_value"),
    [
        ("openfoam_bashrc", "/usr/lib/openfoam/openfoam2412/etc/bashrc"),
        ("case_root", "Z" + r":\rocketcfd\cases dir"),
        ("case_root", "~/rocketcfd-openfoam-cases"),
        ("wsl_distro", "Ubuntu-22.04"),
        ("docker_image", "microfluidica/openfoam:2412"),
    ],
)
def test_validated_runner_setting_accepts_valid(key: str, good_value: str) -> None:
    """Allow safe path and distro/image strings across both path and name keys."""
    assert validated_runner_setting(key, good_value) == good_value


def test_wsl_command_quotes_bashrc_with_spaces(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep spaces inside a single shell argument when constructing WSL bash scripts."""
    captured_cmds: list[list[str]] = []

    def _fake_stream(cmd: list[str], on_line: object, display_cmd: str) -> None:
        del on_line, display_cmd
        captured_cmds.append(cmd)

    monkeypatch.setattr(runner, "stream_process", _fake_stream)
    monkeypatch.setattr(runner, "to_wsl_path", lambda path: f"/mnt/d/cases/{Path(path).name}")
    spaced_bashrc = "/opt/openfoam install/v2412/etc/bashrc"
    wsl_cfg = WslSettings(distro="Ubuntu-24.04", openfoam_bashrc=spaced_bashrc, case_root=tmp_path)
    runner.run_commands(["blockMesh"], tmp_path, wsl_cfg, lambda _line: None)

    assert len(captured_cmds) == 1
    bash_script = captured_cmds[0][-1]
    tokens = shlex.split(bash_script)
    assert spaced_bashrc in tokens


def test_select_execution_backend_docker_carries_and_validates_image() -> None:
    """Carry custom docker_image into DockerSettings and reject unsafe values."""
    backend = select_execution_backend("docker", {"docker_image": "x/y:1"})
    assert isinstance(backend, DockerExecutionBackend)
    assert backend.settings.image == "x/y:1"

    with pytest.raises(ValueError, match="not allowed"):
        select_execution_backend("docker", {"docker_image": "; rm -rf /"})
