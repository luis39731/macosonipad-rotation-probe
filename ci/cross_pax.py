"""Read the two reviewed Linux fixtures with macOS tar on one temporary APFS volume."""
import json
import os
from pathlib import Path
import platform
import plistlib
import stat
import subprocess
import tempfile
import unicodedata

from experiment5 import TOOLS, digest, read_attr, report, run

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/cross-pax"
NAMES = ("gnu-preserve", "bsd-pax")


def nfc(text):
    return unicodedata.normalize("NFC", text)


def snapshot(root):
    rows, links, metadata = {}, {}, {}
    for p in sorted(root.rglob("*")):
        raw = p.relative_to(root).as_posix()
        key = nfc(raw)
        if key in rows:
            raise ValueError("Unicode name collision")
        s = p.lstat()
        row = rows[key] = dict(mode=oct(s.st_mode), mtime=s.st_mtime_ns // 10**9)
        meta = metadata[key] = dict(path=raw, uid=s.st_uid, gid=s.st_gid, flags=s.st_flags)
        if stat.S_ISLNK(s.st_mode):
            row["target"] = os.readlink(p)
            continue
        if not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)):
            raise ValueError(f"Unexpected file type: {key}")
        meta["acl"] = run("/bin/ls", "-lde", p).decode().splitlines()[1:]
        attrs = run(TOOLS["xattr"], p).decode().splitlines()
        meta["attribute_names"] = attrs
        row["xattrs"] = {k: read_attr(p, k).hex() for k in attrs if k.startswith("user.")}
        if stat.S_ISREG(s.st_mode):
            row.update(size=s.st_size, sha256=digest(p))
            links.setdefault((s.st_dev, s.st_ino), []).append(key)
            if key == "sparse":
                meta["allocated_bytes"] = s.st_blocks * 512
                row["sparse"] = meta["allocated_bytes"] < s.st_size
    for group in links.values():
        for key in group:
            rows[key]["linked_paths"] = sorted(group)
    return rows, metadata


def compare(source, actual, metadata):
    diffs = []
    for path in sorted(source.keys() | actual.keys()):
        if path not in source or path not in actual:
            diffs.append(f"{path}: " + ("extra" if path in actual else "missing"))
            continue
        for field, value in source[path].items():
            if field in ("uid", "gid", "acl"):
                continue
            got = actual[path].get(field)
            if value != got:
                diffs.append(f"{path} {field}: {value!r} -> {got!r}")
    owners = sorted({(source[k]["uid"], source[k]["gid"], v["uid"], v["gid"])
                     for k, v in metadata.items() if k in source})
    report(f"- Ownership (Linux UID/GID, macOS UID/GID): {owners}")
    for key in ("alias", "nested/payload"):
        report(f"- {key} Linux ACL: {source[key]['acl']}; macOS ACL: {metadata.get(key, {}).get('acl')}")
    report(f"- APFS sparse allocation: {metadata.get('sparse', {}).get('allocated_bytes')} bytes")
    report(f"- Comparable differences: {len(diffs)}")
    for diff in diffs:
        report(f"  - {diff}")
    return diffs


def extract(name, mount, info):
    report(f"### {name}")
    archive = FIXTURES / (name + ".tar")
    record = info["archives"][name]
    if archive.stat().st_size != record["bytes"] or digest(archive) != record["sha256"]:
        raise ValueError("archive integrity mismatch")
    dst = mount / name
    dst.mkdir()
    env = os.environ.copy()
    for var in ("TAR_OPTIONS", "COPYFILE_DISABLE"):
        env.pop(var, None)
    result = subprocess.run(["/usr/bin/tar", "-xpf", archive, "-C", dst],
                            env=env, capture_output=True, text=True, timeout=90)
    report(f"- tar exit code: {result.returncode}")
    if result.stderr:
        print(result.stderr)
        report("- Extraction diagnostics in full log")
    actual, metadata = snapshot(dst)
    print(json.dumps(dict(writer=name, actual=actual, macOS=metadata), sort_keys=True))
    diffs = compare(info["source"], actual, metadata)
    return result.returncode == 0 and not diffs


def main():
    if platform.system() != "Darwin" or platform.machine() != "arm64" or os.getuid() == 0:
        raise SystemExit("Requires unprivileged ARM64 macOS")
    info = json.loads((FIXTURES / "manifest.json").read_text())
    report("## Linux PAX to APFS on macOS " + platform.mac_ver()[0])
    report(run(TOOLS["tar"], "--version").decode().splitlines()[0])
    report(f"Linux sparse allocation: {info['source_sparse_bytes']} bytes")
    report("ACL models and owners are reported separately. Apple-only metadata was not seeded.")
    tmp = Path(tempfile.mkdtemp(prefix="cross-pax-", dir=os.environ["RUNNER_TEMP"])).resolve()
    mount, image = tmp / "mounted", tmp / "test.sparseimage"
    mounted = False
    passed = []
    try:
        mount.mkdir()
        run(TOOLS["hdiutil"], "create", "-size", "512m", "-type", "SPARSE",
            "-fs", "APFS", "-volname", "CrossPAX", image)
        run(TOOLS["hdiutil"], "attach", "-nobrowse", "-owners", "on", "-mountpoint", mount, image)
        mounted = True
        volume = plistlib.loads(run(TOOLS["diskutil"], "info", "-plist", mount))
        if (not os.path.ismount(mount) or volume.get("FilesystemType") != "apfs"
                or volume.get("VolumeName") != "CrossPAX" or Path(volume["MountPoint"]).resolve() != mount):
            raise RuntimeError("Unexpected volume")
        for name in NAMES:
            try:
                passed.append(extract(name, mount, info))
            except (ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
                report(f"- {name} measurement incomplete: {exc}")
                passed.append(False)
    finally:
        if mounted:
            run(TOOLS["hdiutil"], "detach", mount)
        if mount.exists():
            mount.rmdir()
        image.unlink(missing_ok=True)
        tmp.rmdir()
        report("Temporary filesystem and image removed.")
    if not all(passed):
        raise SystemExit("Comparable differences or incomplete extraction; see results above")


if __name__ == "__main__":
    main()
