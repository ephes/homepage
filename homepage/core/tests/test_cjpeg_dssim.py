"""Exercise the JPEG optimizer with synthetic encoder and scoring tools."""

import os
import subprocess
import sys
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
if [ -f bad_output ]; then
    case "$(cat bad_output)" in
        partial) printf partial; exit 17;;
        invalid) printf partial; exit 0;;
        empty) exit 0;;
    esac
fi
printf 'call %d encoded at %s' "$(wc -l < qualities)" "$2"
if [ -f encoder_failure ]; then exit 17; fi
""",
    )
    install(
        "convert",
        """
if [ "$1" = -regard-warnings ]; then shift; fi
if [ "$2" = null: ]; then
    case "$1" in
        jpeg:*) grep -q '^call [0-9][0-9]* encoded at [0-9][0-9]*$' "${1#jpeg:}";;
    esac
elif [ "$1" = - ]; then
    cat
    if [ -f converter_failure ]; then exit 18; fi
else
    printf '%s\n' "$1" >> decodes
    case "$2" in
        png:-) cat "$1";;
        png:*) cat "$1" > "${2#png:}";;
    esac
    if [ -f reference_failure ]; then exit 18; fi
    if [ -f interrupt_reference ]; then kill -TERM "$PPID"; fi
fi
""",
    )
    install(
        "dssim",
        """
cat "$1" > /dev/null
encoded=$(cat)
printf '%s\n' "$encoded" >> measured
printf '%s\n' "$1" >> references
if [ -f target_quality ]; then
    awk -v quality="${encoded##* }" -v target="$(cat target_quality)" 'BEGIN {
        score = 0.015 + (target - quality) * 0.003
        print (score < 0 ? 0 : score)
    }'
elif [ -f all_scores ]; then
    cat scores
else
    sed -n "$(wc -l < references | tr -d ' ')p" scores
fi
if [ -f scorer_failure ]; then exit 19; fi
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


def optimize(directory, script=SCRIPT):
    return subprocess.run(
        ["bash", str(script), "mozjpeg", "clip.jpg"],
        cwd=directory,
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize(
    ("scores", "trials", "chosen"),
    [
        (["0.014250"], [80], 80),
        (["1.5e-2\t/dev/stdin"], [80], 80),
        (["0.010", "0.016500", "0.015"], [80, 48, 64], 64),
        (["0.020", "0.017"] + ["0.018"] * 5, [80, 91, 96, 99, 100], 91),
    ],
)
def test_publishes_measured_winner(jpeg_tools, tmp_path, scores, trials, chosen):
    directory = prepare(tmp_path / "case", scores)
    result = optimize(directory)

    assert result.returncode == 0, result.stderr
    assert (directory / "qualities").read_text().splitlines() == list(map(str, trials))
    measured = (directory / "measured").read_bytes().splitlines()
    assert (directory / "clip_cjpeg_dssim.jpg").read_bytes() == measured[trials.index(chosen)]


@pytest.mark.parametrize("target", [1, 35, 47, 64, 69, 74, 79, 98, 100])
def test_search_reaches_target_quality(jpeg_tools, tmp_path, target):
    directory = prepare(tmp_path / "case", [])
    (directory / "target_quality").write_text(str(target))

    result = optimize(directory)

    assert result.returncode == 0, result.stderr
    trials = (directory / "references").read_text().splitlines()
    assert len(trials) <= 7
    assert (directory / "clip_cjpeg_dssim.jpg").read_bytes() == f"call {len(trials)} encoded at {target}".encode()


def test_reference_is_decoded_once_and_private_to_each_search(jpeg_tools, tmp_path):
    directories = [prepare(tmp_path / str(index), ["0.010"] * 7) for index in range(2)]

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


@pytest.mark.parametrize("failure", ["partial", "invalid", "empty"])
@pytest.mark.parametrize("overwrite", [False, True])
def test_destination_survives_bad_candidate(jpeg_tools, tmp_path, failure, overwrite):
    directory = prepare(tmp_path / "case", ["0.015"])
    source = directory / "clip.jpg"
    destination = directory / "clip_cjpeg_dssim.jpg"
    script = SCRIPT
    if overwrite:
        script = tmp_path / "overwrite.sh"
        script.write_text(SCRIPT.read_text().replace('OUTPUTFILESUFFIX="_cjpeg_dssim"', 'OUTPUTFILESUFFIX=""'))
        destination = source
    else:
        destination.write_bytes(b"previous")
    destination.chmod(0o640)
    original = destination.read_bytes()
    failure_file = directory / "bad_output"
    failure_file.write_text(failure)
    original_entries = set(directory.iterdir())

    result = optimize(directory, script)

    assert result.returncode != 0
    assert (directory / "qualities").read_text().splitlines() == ["80"]
    assert destination.read_bytes() == original
    assert source.read_bytes() == b"original"
    tool_logs = {directory / name for name in ("qualities", "decodes")}
    if failure != "partial":
        tool_logs.update({directory / "references", directory / "measured"})
    assert set(directory.iterdir()) == original_entries | tool_logs
    assert not list(jpeg_tools.iterdir())

    failure_file.unlink()
    (directory / "references").unlink(missing_ok=True)
    result = optimize(directory, script)

    assert result.returncode == 0, result.stderr
    assert destination.read_bytes() == b"call 2 encoded at 80"
    assert destination.stat().st_mode & 0o777 == 0o640
    if not overwrite:
        assert source.read_bytes() == b"original"


@pytest.mark.parametrize(
    ("score", "failure"),
    [
        ("0.015", "encoder_failure"),
        ("0.015", "converter_failure"),
        ("0.015", "scorer_failure"),
        ("", None),
        ("0.015junk", None),
        ("nan", None),
        ("1e999", None),
        ("-0.015", None),
        ("0.015\n0.016", None),
    ],
)
def test_bad_comparison_does_not_publish(jpeg_tools, tmp_path, score, failure):
    directory = prepare(tmp_path / "case", [score])
    if "\n" in score:
        (directory / "all_scores").touch()
    if failure:
        (directory / failure).touch()
    destination = directory / "clip_cjpeg_dssim.jpg"
    destination.write_bytes(b"previous")

    result = optimize(directory)

    assert result.returncode != 0
    assert "Could not measure a valid DSSIM score at quality 80" in result.stderr
    assert (directory / "qualities").read_text().splitlines() == ["80"]
    assert destination.read_bytes() == b"previous"
    assert (directory / "clip.jpg").read_bytes() == b"original"
    assert not list(jpeg_tools.iterdir())


@pytest.mark.parametrize(("fault", "status"), [("reference_failure", 1), ("interrupt_reference", 143)])
def test_reference_is_removed_when_decode_fails_or_is_interrupted(jpeg_tools, tmp_path, fault, status):
    directory = prepare(tmp_path / "case", ["0.015"])
    (directory / fault).touch()

    result = optimize(directory)

    assert result.returncode == status
    assert not (directory / "qualities").exists()
    assert not (directory / "clip_cjpeg_dssim.jpg").exists()
    assert not list(jpeg_tools.iterdir())


def test_existing_destination_symlink_keeps_its_target_and_mode(jpeg_tools, tmp_path):
    directory = prepare(tmp_path / "case", ["0.015"])
    target = tmp_path / "target.jpg"
    target.write_bytes(b"previous")
    target.chmod(0o640)
    destination = directory / "clip_cjpeg_dssim.jpg"
    destination.symlink_to("../target.jpg")

    result = optimize(directory)

    assert result.returncode == 0, result.stderr
    assert destination.is_symlink()
    assert target.read_bytes() == b"call 1 encoded at 80"
    assert target.stat().st_mode & 0o777 == 0o640


def test_failed_measurement_discards_previous_best(jpeg_tools, tmp_path):
    directory = prepare(tmp_path / "case", ["0.020", "invalid"])
    destination = directory / "clip_cjpeg_dssim.jpg"
    destination.write_bytes(b"previous")

    result = optimize(directory)

    assert result.returncode != 0
    assert (directory / "qualities").read_text().splitlines() == ["80", "91"]
    assert destination.read_bytes() == b"previous"
    assert not list(directory.glob(".cjpeg-dssim.*"))
    assert not list(jpeg_tools.iterdir())


@pytest.mark.skipif(sys.platform != "darwin", reason="uses macOS ACL inheritance")
def test_published_jpeg_takes_no_metadata_from_the_temporary_directory(jpeg_tools, tmp_path):
    subprocess.run(
        ["chmod", "+a", "everyone allow read,write,file_inherit,directory_inherit", str(jpeg_tools)], check=True
    )
    directory = prepare(tmp_path / "case", ["0.015"])

    result = optimize(directory)

    assert result.returncode == 0, result.stderr
    destination = directory / "clip_cjpeg_dssim.jpg"
    assert destination.read_bytes() == b"call 1 encoded at 80"
    listing = subprocess.run(["ls", "-le", str(destination)], capture_output=True, text=True, check=True)
    assert listing.stdout.splitlines()[1:] == []  # ACL entries follow the file line
