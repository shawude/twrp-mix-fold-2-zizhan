#!/usr/bin/env python3
"""Read a recovery image, verify ELF dependencies and only invoke linker64 --list.
No target program is executed. Only known TeamWin linker64 is allowed to run.
The image stays read-only. Temporary files live in a disposable private folder.
"""
import argparse
import ctypes
import functools
import hashlib
import os
from pathlib import Path
import re
import resource
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
PIN = 'aab181f1b8cd0ef45b3e12cf3bafde758ae796951d09981ca1b879deed135e8a'
CORE = 'system/bin/recovery'
LOADER = 'system/bin/linker64'
LIMIT = 350 << 20
SEARCH = ('system/lib64', 'vendor/lib64/hw')
VENDOR = ('vendor/lib64', 'system/lib64', 'vendor/lib64/hw', 'odm/lib64')
AUX = ('system/lib64/libfscrypttwrp.so',
       'system/bin/android.hardware.security.keymint-service-qti',
       'system/bin/android.hardware.gatekeeper@1.0-service-qti',
       'system/bin/android.hardware.gatekeeper-service-qti',
       'system/bin/qseecomd')
ENV = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def unpack(data):
    if data.startswith(b'070701'):
        return data
    if data.startswith(b'\x1f\x8b'):
        z = zlib.decompressobj(31)
        raw = z.decompress(data, LIMIT + 1)
        check(len(raw) <= LIMIT and z.eof and not z.unused_data, 'invalid gzip size or stream')
        return raw
    check(data[:4] == b'\x02!L\x18', 'need a legacy LZ4, gzip or plain newc ramdisk')
    lz4 = ctypes.CDLL('liblz4.so.1')
    buf = ctypes.create_string_buffer(8 << 20)
    raw = bytearray()
    p = 4
    while p < len(data):
        n, = struct.unpack_from('<I', data, p)
        p += 4
        if not n and p == len(data):
            break
        check(0 < n < 9 << 20 and p+n <= len(data), 'LZ4 block bounds')
        size = lz4.LZ4_decompress_safe(data[p:p+n], buf, n, len(buf))
        check(0 < size <= len(buf) and len(raw)+size <= LIMIT, 'LZ4 decode or size error')
        raw.extend(buf.raw[:size])
        p += n
    return raw


def extract(image, root):
    check(image.is_file() and image.stat().st_size <= 256 << 20, 'need a raw recovery file')
    blob = image.read_bytes()
    check(blob[:8] == b'ANDROID!' and struct.unpack_from('<I', blob, 40)[0] == 4, 'not Android v4')
    kernel, size = struct.unpack_from('<II', blob, 8)
    check(not kernel and 4096 + size <= len(blob), 'unexpected kernel or ramdisk size')
    print('Image SHA-256', hashlib.sha256(blob).hexdigest())
    raw = unpack(blob[4096:4096+size])
    del blob
    p = 0
    done = False
    seen = set()
    while p + 110 <= len(raw):
        h = raw[p:p+110]
        check(re.fullmatch(rb'070701[a-fA-F0-9]{104}', h), 'invalid newc header')
        n, length, mode = (int(h[k:k+8], 16) for k in (94, 54, 14))
        p += 110
        check(1 <= n <= 4096 and p+n <= len(raw) and not raw[p+n-1], 'bad newc name')
        name = raw[p:p+n-1].decode('utf-8').removeprefix('./')
        p = (p+n+3) & ~3
        check(p+length <= len(raw), 'truncated newc entry')
        start = p
        p = (p+length+3) & ~3
        if name == 'TRAILER!!!':
            check(not length and not any(raw[p:]), 'extra data after archive')
            done = True
            break
        if name not in (LOADER, CORE, 'system/etc/ld.config.txt', 'system/etc/init/hw/init.rc', *AUX) and \
                not re.fullmatch(r'(system|vendor|odm)/lib64/(hw/)?[a-zA-Z0-9_+@.-]+\.so', name):
            continue
        check(name not in seen, f'duplicate {name}')
        seen.add(name)
        if not stat.S_ISREG(mode):
            continue  # Never follow CPIO symlinks or create devices.
        if name in (LOADER, CORE):
            check(mode & 0o111, f'{name} not executable in ramdisk')
        dest = root/name
        dest.parent.mkdir(exist_ok=True, parents=True)
        with dest.open('xb') as fp:
            fp.write(memoryview(raw)[start:start+length])
        dest.chmod(0o400)
    check(done, 'missing CPIO trailer')
    check((root/CORE).is_file() and (root/LOADER).is_file(), 'missing recovery or linker64')
    cfg = root/'system/etc/ld.config.txt'
    if cfg.is_file():
        (root/'linkerconfig').mkdir()
        shutil.copyfile(cfg, root/'linkerconfig/ld.config.txt')


@functools.lru_cache(maxsize=None)
def elf(file):
    check(file.is_file(), f'missing {file.name}')
    with file.open('rb') as stream:
        header = stream.read(64)
    check(header[:7] == b'\x7fELF\x02\x01\x01' and struct.unpack_from('<HH', header, 16) == (3, 183),
          f'{file.name} is not an ARM64 ELF DYN object')
    r = subprocess.run(['readelf', '-W', '-d', '-l', '--dyn-syms', file], env=ENV,
                       capture_output=True, text=True, timeout=10, check=True)
    deps = re.findall(r'\(NEEDED\).*?\[(.*?)\]', r.stdout)
    check(all(re.fullmatch(r'[a-zA-Z0-9_+@.-]+\.so', s) for s in deps), 'nonstandard dependency name')
    if file.name == 'recovery':
        check('Requesting program interpreter: /system/bin/linker64' in r.stdout, 'unexpected interpreter')
    imp, exp = set(), set()
    for line in r.stdout.splitlines():
        fields = line.replace('<OS specific>: 10', 'IFUNC').split()
        if len(fields) < 8 or not fields[0][:-1].isdigit():
            continue
        sym = fields[7]
        if fields[6] == 'UND':
            if fields[4] == 'GLOBAL':
                imp.add(sym)
        elif fields[4] in ('GLOBAL','WEAK') and fields[5] in ('DEFAULT','PROTECTED'):
            exp.add(sym.replace('@@', '@'))
            if '@@' in sym:
                exp.add(sym.split('@')[0])
    return deps, imp, exp


def visit(root, target, search):
    pending = [root/target]
    paths = {'ld-android.so': root/LOADER}
    while pending:
        current = pending.pop()
        for name in elf(current)[0]:
            if name in paths:
                continue
            path = next((root/d/name for d in search if (root/d/name).is_file()), None)
            check(path, f'{current.name} needs {name}, absent in selected library paths')
            paths[name] = path
            pending.append(path)
    objects = [root/target, *paths.values()]
    exports = set().union(*(elf(p)[2] for p in objects))
    for obj in objects:
        missing = sorted(elf(obj)[1]-exports)
        check(not missing, f'{obj.name} unresolved {missing[:6]}')
    paths.pop('ld-android.so')
    return paths, sum(len(elf(obj)[1]) for obj in objects)


def inspect(root, target, search, qemu):
    paths, nsyms = visit(root, target, search)
    if target == CORE:
        check({'libc.so', 'libc++.so', 'libcrypto.so', 'libminuitwrp.so'} <= paths.keys(),
              'not the expected TWRP core library set')
        ui = paths['libminuitwrp.so']
        n = len(elf(root/CORE)[1] & elf(ui)[2])
        check(n > 0, 'no UI interface required')
        print(f'UI entry points {n}  SHA-256 {hashlib.sha256(ui.read_bytes()).hexdigest()}')
    if qemu:
        dirs = ':'.join(str(root/d) for d in search)
        # One exact, Android 12L-specific --list call, with no arguments to the program.
        proc = subprocess.run([qemu, '-L', root, '-E', 'LD_LIBRARY_PATH='+dirs,
                               root/LOADER, '--list', root/target],
                              env=ENV, cwd=root, text=True, capture_output=True, timeout=20)
        check(proc.returncode == 0, f'{target} linker64 --list failed ({proc.returncode}): {proc.stderr[:1200]}')
        actual = {}
        for line in proc.stdout.splitlines():
            m = re.fullmatch(r'\s*(\S+) => (.+) \(0x[0-9a-f]+\)', line)
            check(m, f'unexpected linker64 output {line}')
            name, path = m.groups()
            if name == 'linux-vdso.so.1' and path == '[vdso]':
                continue
            check(name not in actual, f'duplicate provider for {name}')
            actual[name] = Path(path)
        differences = [name for name in paths.keys()|actual.keys() if actual.get(name) != paths.get(name)]
        check(not differences, f'ELF / --list providers disagree: {sorted(differences)}')
        if proc.stderr.strip():
            print('  linker diagnostic:', proc.stderr.splitlines()[0])
    print(f'PASS {target}: {len(paths)} shared objects, {nsyms} strong import records')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--qemu', default=os.environ.get('QEMU_AARCH64','qemu-aarch64'))
    parser.add_argument('--static-only', action='store_true')
    parser.add_argument('--strict-aux', action='store_true', help='require all optional vendor probes')
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    os.umask(0o077)
    qemu = None if args.static_only else shutil.which(args.qemu)
    if not args.static_only:
        check(qemu, 'qemu-aarch64 unavailable, specify --qemu PATH or --static-only')
        qemu = Path(qemu).resolve()
    with tempfile.TemporaryDirectory(prefix='elf-', dir=HERE) as folder:
        root = Path(folder)
        extract(args.image, root)
        digest = hashlib.sha256((root/LOADER).read_bytes()).hexdigest()
        print('linker64 SHA-256', digest)
        if qemu:
            check(digest == PIN, 'unknown linker64, only --static-only permitted')
            (root/LOADER).chmod(0o500)
        print('Mode:', 'pinned linker64 --list and readelf' if qemu else 'static readelf only')
        inspect(root, CORE, SEARCH, qemu)
        for filename in ('libminuitwrp.so', 'libcrypto.so', 'libcrypto_utils.so', 'libfscrypttwrp.so'):
            inspect(root, 'system/lib64/' + filename, SEARCH, qemu)
        print('Additional service paths: /vendor/lib64, /system/lib64, /vendor/lib64/hw, /odm/lib64')
        warnings = 0
        for name in AUX[1:]:
            if not (root/name).exists():
                print('SKIP absent',name)
                continue
            try:
                inspect(root, name, VENDOR, qemu)
            except ValueError as e:
                print(f'WARN {name}: {e}')
                warnings += 1
        check(not (args.strict_aux and warnings), 'one or more auxiliary ELF checks failed')
        print(f'Core checks passed. {warnings} auxiliary warning(s). No recovery or services started.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError, struct.error, zlib.error) as exc:
        sys.exit(f'FAIL {exc}')
