"""One disposable synthetic APFS volume. No device discovery or privileged operations."""
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import pwd
import shutil
import stat
import subprocess
import tempfile

MIB = 1 << 20
TOOLS = {name: Path('/usr/bin') / name for name in ('hdiutil', 'tar', 'ditto', 'rsync', 'xattr')}
TOOLS['diskutil'] = Path('/usr/sbin/diskutil')
for name in ('newfs_apfs', 'apfs_prepare_cryptex'):
    TOOLS[name] = Path('/System/Library/Filesystems/apfs.fs/Contents/Resources') / name
issues = []


def report(line):
    print(line)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as out:
            print(line, file=out)


def issue(text):
    issues.append(text)
    report('- **Incomplete or different:** ' + text)


def run(*args, disable=False):
    env = os.environ.copy()
    env.pop('COPYFILE_DISABLE', None)
    if disable:
        env['COPYFILE_DISABLE'] = '1'
    proc = subprocess.run(args, env=env, stdout=subprocess.PIPE, check=True)
    return proc.stdout


def attempt(label, action):
    try:
        action()
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        issue(f'{label}: {exc}')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(MIB), b''):
            h.update(block)
    return h.hexdigest()


def measure(label, image, mount=None):
    run('/bin/sync')
    info = image.stat()
    free = shutil.disk_usage(image.parent).free
    inside = shutil.disk_usage(mount) if mount else None
    report(f'- {label}: image length {info.st_size:,} B, allocated {info.st_blocks * 512:,} B, '
           f'host free {free:,} B' + (f', APFS total {inside.total:,} B, free {inside.free:,} B' if inside else ''))


def read_attr(path, name):
    raw = run(TOOLS['xattr'], '-px', name, path)
    return bytes.fromhex(raw.decode('ascii'))


def seed(root):
    root.mkdir()
    folder = root / 'directory'
    folder.mkdir()
    folder.chmod(0o750)
    data = folder / 'sample'
    data.write_bytes(b'Synthetic metadata sample\n')
    data.chmod(0o751)
    os.link(data, root / 'hardlink')
    (root / 'relative').symlink_to('directory/sample')
    (root / 'empty').touch()
    (root / 'name with spaces').write_text('example')
    with (root / 'sparse').open('wb') as out:
        out.seek(32 * MIB - 1)
        out.write(b'Z')
    # All optional metadata belongs to our own synthetic files.
    for name, payload in [('org.example.probe', b'\x00test\xff'),
                          ('com.apple.ResourceFork', b'synthetic resource fork')]:
        def attr():
            run(TOOLS['xattr'], '-wx', name, payload.hex(), data)
            if read_attr(data, name) != payload:
                raise RuntimeError('readback mismatch')
        attempt(name, attr)
    def hidden():
        os.chflags(data, data.stat().st_flags | stat.UF_HIDDEN)
        if not data.stat().st_flags & stat.UF_HIDDEN:
            raise RuntimeError('hidden flag not set')
    def acl():
        run('/bin/chmod', '+a', f'user:{pwd.getpwuid(os.getuid()).pw_name} allow read', data)
        if not acl_entries(data):
            raise RuntimeError('ACL not present')
    attempt('user hidden flag', hidden)
    attempt('owner read ACL', acl)
    for path in (data, root / 'empty', root / 'sparse', folder):
        os.utime(path, (1700000000, 1700000000))


def acl_entries(path):
    return run('/bin/ls', '-lde', path).decode().splitlines()[1:]


def snapshot(root):
    result = {}
    for p in sorted(root.rglob('*')):
        s = p.lstat()
        key = str(p.relative_to(root))
        result[key] = row = dict(mode=oct(s.st_mode), uid=s.st_uid, gid=s.st_gid)
        if p.is_symlink():
            row['target'] = os.readlink(p)
            continue
        row.update(mtime=int(s.st_mtime), flags=s.st_flags, acl=acl_entries(p))
        for name in sorted(run(TOOLS['xattr'], p).decode().splitlines()):
            row[name] = hashlib.sha256(read_attr(p, name)).hexdigest()
        if p.is_file():
            row.update(size=s.st_size, sha256=digest(p))
        if key == 'sparse':
            row['has_holes'] = s.st_blocks * 512 < s.st_size
            print(f'{root.name} sparse file allocation: {s.st_blocks * 512} B')
    result['hardlink']['same_inode'] = (root / 'hardlink').samefile(root / 'directory/sample')
    return result


def compare(label, expected, actual):
    differences = []
    for name in sorted(expected.keys() | actual.keys()):
        if name not in expected or name not in actual:
            differences.append(name + (' missing' if name not in actual else ' extra'))
            continue
        a, b = expected[name], actual[name]
        for key in sorted(a.keys() | b.keys()):
            if a.get(key) != b.get(key):
                differences.append(f'{name} {key}: {a.get(key)} -> {b.get(key)}')
    if differences:
        issue(f'{label}: {len(differences)} differences')
        for d in differences:
            report('  - ' + d)
    else:
        report(f'- {label}: all measured fields match')


def transfer(label, mount, expected):
    src, dst = mount / 'source', mount / label
    dst.mkdir()
    if label == 'ditto':
        run(TOOLS['ditto'], src, dst)
    elif label == 'rsync':
        run(TOOLS['rsync'], '-aH', str(src) + '/', str(dst) + '/')
    else:
        archive = mount / (label + '.tar')
        run(TOOLS['tar'], '--format', 'pax', '-cf', archive, '-C', src, '.',
            disable=label == 'upstream-pax')
        report(f'- {label} archive: {archive.stat().st_size:,} B')
        run(TOOLS['tar'], '-xpf', archive, '-C', dst)
    compare(label, expected, snapshot(dst))


def main():
    if platform.system() != 'Darwin' or platform.machine() != 'arm64' or os.getuid() == 0:
        raise SystemExit('Requires an unprivileged ARM64 macOS runner')
    report('## Synthetic APFS diagnostics')
    report('- macOS ' + platform.mac_ver()[0])
    for name, path in TOOLS.items():
        report(f'- {path}: ' + ('executable' if os.access(path, os.X_OK) else 'absent or inaccessible'))
    for name in ('tar', 'rsync'):
        if os.access(TOOLS[name], os.X_OK):
            print(run(TOOLS[name], '--version').decode().splitlines()[0])
    tmp = Path(tempfile.mkdtemp(prefix='fs5-', dir=os.environ['RUNNER_TEMP'])).resolve()
    image, mount = tmp / 'probe.sparseimage', tmp / 'mount'
    mounted = False
    try:
        free = shutil.disk_usage(tmp).free
        report(f'- Initial host free: {free:,} B')
        if free < 4 * 1024 * MIB:
            raise RuntimeError('Less than 4 GiB available for this bounded probe')
        run(TOOLS['hdiutil'], 'create', '-size', '64g', '-type', 'SPARSE', '-fs', 'APFS',
            '-volname', 'SyntheticProbe', image)
        measure('Created', image)
        for phase in ('initial', 'remount'):
            mount.mkdir(exist_ok=True)
            run(TOOLS['hdiutil'], 'attach', '-nobrowse', '-owners', 'on', '-mountpoint', mount, image)
            mounted = True
            info = plistlib.loads(run(TOOLS['diskutil'], 'info', '-plist', mount))
            if (not os.path.ismount(mount) or info.get('VolumeName') != 'SyntheticProbe'
                    or info.get('FilesystemType') != 'apfs' or Path(info['MountPoint']).resolve() != mount):
                raise RuntimeError('Unexpected mounted filesystem')
            measure(phase, image, mount)
            src, bulk = mount / 'source', mount / 'bulk'
            if phase == 'initial':
                seed(src)
                expected = snapshot(src)
                if not expected['sparse']['has_holes']:
                    issue('Sparse fixture is fully allocated')
                print('Source metadata:', expected)
                measure('Fixtures', image, mount)
                with bulk.open('wb') as out:
                    for i in range(512):
                        out.write(os.urandom(MIB))
                        if i in (63, 255, 511):
                            out.flush()
                            os.fsync(out.fileno())
                            measure(f'{i+1} MiB written', image, mount)
                bulk_hash = digest(bulk)
            else:
                if digest(bulk) != bulk_hash:
                    issue('Bulk data checksum mismatch after remount')
                else:
                    report('- Bulk SHA-256 verified after remount')
                compare('Remount', expected, snapshot(src))
                bulk.unlink()
                measure('After bulk deletion', image, mount)
                for label in ('upstream-pax', 'default-pax', 'ditto', 'rsync'):
                    attempt(label, lambda: transfer(label, mount, expected))
                measure('After archive and copy tests', image, mount)
            run(TOOLS['hdiutil'], 'detach', mount)
            mounted = False
            measure('Detached after ' + phase, image)
    finally:
        if mounted:
            run(TOOLS['hdiutil'], 'detach', mount)
        if mount.exists():
            mount.rmdir()
        image.unlink(missing_ok=True)
        tmp.rmdir()
        report(f'- After cleanup host free: {shutil.disk_usage(tmp.parent).free:,} B')
    if issues:
        raise SystemExit(f'{len(issues)} differences or incomplete checks; see summary')
    report('All measured synthetic checks passed. No OS installation tested.')


if __name__ == '__main__':
    main()
