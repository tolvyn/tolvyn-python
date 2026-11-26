"""Gate 2 decision 3: openai's floor is the first 1.x that numbers its retries. Fail-open goes direct only on a
request's first attempt (x-stainless-retry-count absent or 0); an openai that does not send the header makes every
retry look like a first attempt. openai-python's CHANGELOG: "## 1.47.0 (2024-09-20) ... client: send retry count
header (21b0c00)"."""
import pathlib
import re
import tomllib


def test_pyproject_asks_for_openai_1_47_0_or_later():
    deps = tomllib.loads((pathlib.Path(__file__).parent.parent / "pyproject.toml").read_text())["project"]["dependencies"]
    floors = [d for d in deps if re.match(r"openai\s*>=", d)]
    assert len(floors) == 1, deps
    version = tuple(int(x) for x in re.search(r">=\s*([0-9.]+)", floors[0]).group(1).split("."))
    assert version >= (1, 47, 0), floors[0]
