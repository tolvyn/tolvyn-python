"""Item SK, 27 Nov: 0.1.14 was released with its CHANGELOG heading still "— unreleased". The release workflow's first
job stops unless the CHANGELOG's top heading is the tag's version with a date ("## 0.1.14 — 2026-11-27", or with a v),
before anything is built or published. These tests run that step's own script."""
import os
import pathlib
import subprocess

import pytest

WF = (pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
STEP = "      - name: The CHANGELOG's top heading is this tag's version, dated\n"


def check_script():
    """The step's run: | block as the runner gets it, its indentation removed."""
    at = WF.find(STEP)
    assert at >= 0, "the release workflow has no CHANGELOG check"
    lines = WF[at + len(STEP):].split("\n")
    assert lines[:2] == ["        shell: bash", "        run: |"], "the CHANGELOG check is not a bash run: | block"
    body = []
    for line in lines[2:]:
        if not line.startswith(" " * 10):
            break
        body.append(line[10:])
    return "\n".join(body) + "\n"


def test_the_changelog_check_is_in_the_first_job():
    at = WF.find(STEP)
    assert 0 <= at < WF.find("\n    needs:")


@pytest.mark.parametrize("top,tag,passes", [
    ("## 1.3.2 — 2026-11-27", "v1.3.2", True),
    ("## v1.3.2 — 2026-11-27", "v1.3.2", True),
    ("## 1.3.2 — unreleased", "v1.3.2", False),
    ("## 1.3.1 — 2026-11-27", "v1.3.2", False),
    ("## 1.3.20 — 2026-11-27", "v1.3.2", False),
    ("## 1.3.2 — 2026-11-27", "v1.3.20", False),
    ("## 1.3.2", "v1.3.2", False),
    ("## 1.3.2 — 2026-11-27 (draft)", "v1.3.2", False),
    ("## 1.3.2 — 27 Nov 2026", "v1.3.2", False),
    ("## 1.3.3 — unreleased\n\n## 1.3.2 — 2026-11-27", "v1.3.2", False),
    ("", "v1.3.2", False),
])
def test_the_release_needs_the_tags_version_dated_at_the_top_of_the_changelog(tmp_path, top, tag, passes):
    (tmp_path / "CHANGELOG.md").write_text(f"# Changelog\n\n{top}\n\n- an entry\n", encoding="utf-8")
    r = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", check_script()], cwd=tmp_path,
                       env={"PATH": os.environ["PATH"], "GITHUB_REF_NAME": tag}, capture_output=True, encoding="utf-8")
    first = top.split("\n")[0]
    want = (f"CHANGELOG: {first}\n" if passes else
            f"CHANGELOG.md's top heading must be '## <version> — YYYY-MM-DD' for {tag}; it is '{first}'\n")
    assert (r.returncode == 0, r.stdout + r.stderr) == (passes, want)
