"""Exercise the JPEG optimizer with synthetic encoder and scoring tools."""

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "cjpeg-dssim.sh"


@pytest.fixture
def jpeg_tools(tmp_path, monkeypatch):
    tools = tmp_path / "bin"
    tools.mkdir()

    def install(name, body):
        command = tools / name
        command.write_text("#!/bin/sh\nset -eu\n" + body)
        command.chmod(0o755)

    install(
        "mozjpeg",
        """
printf '%s\n' "$2" >> qualities
printf 'encoded at %s' "$2"
""",
    )
    install(
        "convert",
        """
if [ "$1" = - ]; then
    cat
else
    printf '%s\n' "$1" >> decodes
    case "$2" in
        png:-) cat "$1";;
        png:*) cat "$1" > "${2#png:}";;
    esac
fi
""",
    )
    install(
        "dssim",
        """
cat "$1" > /dev/null
cat >> /dev/null
printf '%s\n' "$1" >> references
sed -n "$(wc -l < references | tr -d ' ')p" scores
""",
    )
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setenv("TMPDIR", str(temporary))
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    return temporary


def prepare(directory, scores):
    directory.mkdir()
    (directory / "clip.jpg").write_bytes(b"original")
    (directory / "scores").write_text("\n".join(scores) + "\n")
    return directory


def optimize(directory):
    return subprocess.run(
        ["bash", str(SCRIPT), "mozjpeg", "clip.jpg"],
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize(
    ("scores", "trials", "chosen"),
    [
        (["0.014250"], [80], 80),
        (["0.010", "0.016500", "0.015"], [80, 70, 75], 75),
        (["0.020", "0.017"] + ["0.018"] * 5, [80, 90, 95, 97, 98, 99, 100], 90),
    ],
)
def test_final_quality_was_measured(jpeg_tools, tmp_path, scores, trials, chosen):
    directory = prepare(tmp_path / "case", scores)
    result = optimize(directory)

    assert result.returncode == 0, result.stderr
    assert (directory / "qualities").read_text().splitlines() == list(map(str, [*trials, chosen]))
    assert (directory / "clip_cjpeg_dssim.jpg").read_bytes() == f"encoded at {chosen}".encode()


def test_reference_is_decoded_once_and_private_to_each_search(jpeg_tools, tmp_path):
    directories = [prepare(tmp_path / str(index), ["0.020"] * 7) for index in range(2)]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(optimize, directories))

    reference_paths = []
    for directory, result in zip(directories, results):
        assert result.returncode == 0, result.stderr
        assert (directory / "decodes").read_text().splitlines() == ["clip.jpg"]
        references = (directory / "references").read_text().splitlines()
        assert len(references) == 7
        assert len(set(references)) == 1
        reference_paths.append(Path(references[0]))
    assert len(set(reference_paths)) == 2
    assert all(path.is_relative_to(jpeg_tools) for path in reference_paths)
    assert not list(jpeg_tools.iterdir())
