#!/bin/bash
# Write a release folder and its tarball: the adapter, the public suite's source, the generated tasks.
#   ./release.sh OUT_DIR      (run by `make release`, which sets SUITE, PYTHON and the simulator's environment)
# Takes the adapter's files from git and the suite's files from the suite's git commit; changes neither tree.
set -euo pipefail
out=${1:?usage: release.sh OUT_DIR}
name=ternfield-harbor-v3
tarball=$name-${RELEASE_TAG:-$(date +%Y-%m)}.tar.gz
repo=$(cd "$(dirname "$0")" && pwd)
suite=${SUITE:?set SUITE to a git checkout of the public suite}
python=${PYTHON:?set PYTHON to an interpreter that has the packages of the suite}

mkdir -p "$out"
out=$(cd "$out" && pwd)
rm -rf "$out/$name" "$out/$tarball"
mkdir -p "$out/$name/suite"
git -C "$repo" ls-files -z | grep -zv -e '^AGENTS.md$' -e '^internal_names.txt$' -e '^\.gitignore$' \
    | tar -C "$repo" --null -T - -cf - | tar -C "$out/$name" -xf -
git -C "$suite" archive HEAD LICENSE THIRD_PARTY.md README.md pyproject.toml uv.lock ternfield | tar -C "$out/$name/suite" -xf -
git -C "$suite" rev-parse HEAD > "$out/$name/suite/COMMIT"

# The tasks, generated from the release's own copy of the suite, outside both trees.
scratch=$(mktemp -d)
(cd "$scratch" && PYTHONPATH="$out/$name:$out/$name/suite" PYTHONDONTWRITEBYTECODE=1 \
    "$python" "$out/$name/make_tasks.py" --out "$out/$name/tasks" > "$out/make_tasks.log")
rm -rf "$scratch"
find "$out/$name" -name __pycache__ -prune -exec rm -rf {} +

tar -C "$out" --sort=name --owner=0 --group=0 --numeric-owner -czf "$out/$tarball" "$name"
echo "$out/$tarball: $(stat -c %s "$out/$tarball") bytes, $(tar -tzf "$out/$tarball" | grep -vc '/$') files, sha256 $(sha256sum "$out/$tarball" | cut -d' ' -f1)"
