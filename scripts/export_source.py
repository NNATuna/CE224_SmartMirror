"""Export current project source for a new repository, without changing Git state.

Uses working-tree content, including untracked custom source, rather than HEAD.
Applies ignore rules to tracked files too, so old runtime data stays out.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def git(*args, input=None):
    return subprocess.run(
        ["git", *args], cwd=ROOT, input=input, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=True,
    ).stdout


def source_paths():
    candidates = sorted(set(filter(None, git(
        "ls-files", "--cached", "--others", "--exclude-standard", "-z",
    ).split(b"\0"))))
    checked = subprocess.run(
        ["git", "check-ignore", "--no-index", "-z", "--stdin"],
        cwd=ROOT, input=b"\0".join(candidates) + b"\0",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if checked.returncode not in (0, 1):
        raise RuntimeError(checked.stderr.decode(errors="replace"))
    ignored = set(checked.stdout.split(b"\0"))
    return [os.fsdecode(name) for name in candidates if name not in ignored
            and ((ROOT / os.fsdecode(name)).is_file()
                 or (ROOT / os.fsdecode(name)).is_symlink())]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "verification/reports/exports/smart-mirror-source.zip")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Output already exists; choose another --output path.")
    paths = source_paths()
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = []
    try:
        with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in paths:
                path = ROOT / name
                if path.resolve() == output:
                    continue
                if path.is_symlink():
                    data = os.fsencode(os.readlink(path))
                    info = zipfile.ZipInfo(name)
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(info, data)
                    kind = "symlink"
                else:
                    data = path.read_bytes()
                    info = zipfile.ZipInfo.from_file(path, arcname=name)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, data)
                    kind = "file"
                manifest.append({"path": name, "type": kind, "bytes": len(data),
                                 "sha256": hashlib.sha256(data).hexdigest()})
            archive.writestr("SOURCE_MANIFEST.json", json.dumps(
                {"format": 1, "files": manifest}, ensure_ascii=False, indent=2,
            ) + "\n")
    except BaseException:
        # This file was created by this invocation; discard incomplete output only.
        output.unlink(missing_ok=True)
        raise
    print(f"Exported {len(manifest)} source files to {output}")
    print("Git index, commits and remotes were not changed.")


if __name__ == "__main__":
    main()
