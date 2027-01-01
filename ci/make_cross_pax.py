"""Omarchy only. Reuse the standalone checker and publish no user names."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent / "linux-pax-fidelity"))
import fidelity as linux


def main():
    if sys.platform != "linux" or not os.getuid():
        raise SystemExit("Run unprivileged on Linux")
    dest = REPO / "fixtures/cross-pax"
    dest.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        root = Path(tmp)
        src = root / "src"
        linux.seed(src)
        baseline = linux.snapshot(src)
        data = baseline["alias"]
        if not (baseline["sparse"]["sparse"] and "user:65534:r--" in data["acl"]
                and linux.ATTR in data["xattrs"] and len(data["linked_paths"]) == 2):
            raise ValueError("incomplete source fixture")
        info = {"source": baseline, "source_sparse_bytes": linux.sparse_bytes(src), "archives": {}}
        for name in ("gnu-preserve", "bsd-pax"):
            tool, flags, restore = linux.PROFILES[name]
            archive = dest / (name + ".tar")
            identity = ["--numeric-owner"] if tool == "tar" else ["--uname", "fixture", "--gname", "fixture"]
            create = linux.run(tool, "--format", "pax", *flags, *identity, "-cf", archive, "-C", src, ".")
            raw = archive.read_bytes()
            if any(s in raw for s in (Path.home().as_posix().encode(), Path.home().name.encode())):
                raise ValueError("local identity found in archive")
            record = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                      "writer": linux.run(tool, "--version").stdout.splitlines()[0],
                      "warnings": create.stderr.splitlines(), "linux_readers": {}}
            for reader in ("gnu-delayed", "bsd-pax"):
                extractor, options = linux.READERS[reader]
                out = root / (name + reader)
                out.mkdir()
                result = linux.run(extractor, *options, "-xpf", archive, "-C", out)
                diff = linux.differences(baseline, linux.snapshot(out))
                record["linux_readers"][reader] = dict(changes=diff, sparse_bytes=linux.sparse_bytes(out),
                                                       warnings=result.stderr.splitlines())
                print(name, reader, diff, result.stderr.strip())
            info["archives"][name] = record
            print(name, record["bytes"], record["sha256"])
        if linux.snapshot(src) != baseline:
            raise ValueError("fixture changed")
        (dest / "manifest.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
