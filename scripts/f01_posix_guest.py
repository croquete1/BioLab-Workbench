"""Fixed Linux guest for the POSIX capacity probe. No external command or source input."""

import re

INIT = b"""#!/bin/busybox sh
set -eu
export PATH=/bin LC_ALL=C
umask 077
/bin/busybox --install -s /bin
chmod 0555 / /bin /lib /lib64
mount -t proc -o ro,nosuid,nodev,noexec,hidepid=2 proc /proc
mount -t devtmpfs -o nosuid,noexec devtmpfs /dev
ulimit -c 0
ulimit -u 128
ulimit -n 512
for stage in fill read; do
    mount -t ext4 -o rw,nosuid,nodev,noexec,noatime,errors=remount-ro /dev/vda /work
    if [ "$stage" = fill ]; then chown 65534:65534 /work; fi
    cd /work
    /setpriv --reuid=65534 --regid=65534 --clear-groups --bounding-set=-all \\
        --inh-caps=-all --ambient-caps=-all --no-new-privs /bin/sh -eu /probe "$stage" </dev/null
    cd /
    umount /work
done
echo F01_POSIX_UNMOUNTED
reboot -f
"""

PROBE = rb"""
test "$(id -u)" = 65534
test "$(id -g)" = 65534
test "$(ulimit -u)" = 128
test "$(grep -c '^Cap.*:[[:space:]]*0000000000000000$' /proc/self/status)" = 5
grep -q '^NoNewPrivs:[[:space:]]*1$' /proc/self/status
grep -q '^/dev/vda /work ext4 rw,nosuid,nodev,noexec,' /proc/mounts
test ! -r /dev/vda
test ! -w /dev/vda
test ! -w /probe
test ! -w /
test "$(stat -f -c %S .)" = 4096
available() {
    echo "$(($(stat -f -c %a .) * 4096))"
}
if [ "$1" = fill ]; then
    test "$(available)" = 10737418240
    echo "F01_POSIX_READY $(available)"
    written=0
    i=0
    while [ "$i" -lt 80 ]; do
        dd if=/dev/zero of="part.$i" bs=4M count=32 conv=fsync 2>/dev/null
        printf '%04d' "$i" | dd of="part.$i" conv=notrunc,fsync 2>/dev/null
        size=$(stat -c %s "part.$i")
        test "$size" = 134217728
        written=$((written+size))
        i=$((i+1))
    done
    test "$(stat -f -c %a .)" = 0
    if reason=$(dd if=/dev/zero of=excess bs=1 count=1 conv=fsync 2>&1); then exit 1; fi
    case "$reason" in *'No space left on device'*) ;; *) exit 1 ;; esac
    test "$(stat -c %s excess)" = 0
    rm excess
    echo "F01_POSIX_FULL $written $(available)"
    exit 0
fi

test "$1" = read
test "$(stat -f -c %a .)" = 0
i=0
while [ "$i" -lt 80 ]; do
    test "$(stat -c %s "part.$i")" = 134217728
    test "$(head -c 4 "part.$i")" = "$(printf '%04d' "$i")"
    records=$(dd if="part.$i" of=/dev/null bs=4M 2>&1)
    case "$records" in *'32+0 records out'*) ;; *) exit 1 ;; esac
    i=$((i+1))
done
echo "F01_POSIX_REREAD $i"
rm part.79
sync
test "$(stat -f -c %a .)" = 32768
tree=$(mktemp -d ./build.XXXXXXXX)
cd "$tree"
mkdir -p 'src/lib/a/b/c' 'object files'
printf '%s\n' 'function sum(x, y) { return x + y } BEGIN { print sum(2, 3) }' > src/lib/a/b/c/unit.awk
ln -s /probe outside
if (printf x >outside) 2>/dev/null; then exit 1; fi
rm outside
export TMPDIR="$PWD/object files"
printf '%s\n' 'int f01_add(int x, int y);' > src/lib/a/b/c/add.hpp
printf '%s\n' '#include "lib/a/b/c/add.hpp"' 'int f01_add(int x, int y) { return x + y; }' > src/add.cpp
printf '%s\n' '#include "lib/a/b/c/add.hpp"' 'int example() { return f01_add(2, 3); }' > src/use.cpp
object() {
    g++ -B/bin/ -std=c++17 -ffreestanding -nostdinc -nostdinc++ -fno-exceptions -fno-rtti \
        -Werror -frandom-seed="$1" -MMD -MF "object files/$1.d" \
        -c "src/$1.cpp" -o "object files/$1.o"
    grep -Fq 'src/lib/a/b/c/add.hpp' "object files/$1.d"
    test -s "object files/$1.o"
}
for pass in 1 2; do
    object add &
    first=$!
    object use
    wait "$first"
    ld.bfd -r -Map "object files/link.map" -o "object files/linked.o" "object files/add.o" "object files/use.o"
    grep -Fq 'object files/add.o' 'object files/link.map'
    grep -Fq 'object files/use.o' 'object files/link.map'
    test -s 'object files/linked.o'
    sha256sum 'object files/add.o' 'object files/use.o' 'object files/add.d' 'object files/use.d' \
        'object files/link.map' 'object files/linked.o' > "manifest.$pass"
    rm 'object files/add.o' 'object files/use.o' 'object files/add.d' 'object files/use.d' \
        'object files/link.map' 'object files/linked.o'
done
cmp manifest.1 manifest.2
set -- $(sha256sum manifest.1)
echo "F01_POSIX_CXX $1"
rm manifest.1 manifest.2 src/add.cpp src/use.cpp src/lib/a/b/c/add.hpp
compile() {
    tmp=$(mktemp './object files/temp.XXXXXXXX')
    mawk -W dump -f src/lib/a/b/c/unit.awk > "$tmp"
    test -s "$tmp"
    mv "$tmp" "object files/$1"
}
compile left &
first=$!
compile right
wait "$first"
cd 'object files'
cmp left right
ln left alias
printf A | dd of=alias bs=1 seek=7 conv=notrunc,fsync 2>/dev/null
test "$(dd if=left bs=1 skip=7 count=1 2>/dev/null)" = A
truncate -s 8 alias
test "$(stat -c %s left)" = 8
mv right left
test "$(stat -c %s alias)" = 8
set -- $(sha256sum left)
echo "F01_POSIX_OUTPUT $1"
rm alias left
cd ..
rm src/lib/a/b/c/unit.awk
rmdir src/lib/a/b/c src/lib/a/b src/lib/a src/lib src 'object files'
cd /work
rmdir "$tree"
rm part.*
sync
test "$(available)" = 10737418240
echo "F01_POSIX_RECOVERED $(available)"
"""

QEMU = (
    "/qemu", "-L", "/fw", "-accel", "tcg,thread=single", "-machine", "microvm",
    "-cpu", "max", "-m", "768", "-smp", "1", "-no-user-config", "-nodefaults",
    "-display", "none", "-nic", "none", "-monitor", "none", "-serial", "stdio", "-no-reboot",
    "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
    "-kernel", "/kernel", "-initrd", "/initrd", "-append", "console=ttyS0,115200 panic=1 quiet loglevel=3",
    "-drive", "if=none,id=scratch,file=nbd+unix:///?socket=/dev/shm/io,format=raw,cache=writeback",
    "-device", "virtio-blk-device,drive=scratch",
)


def initramfs(files: dict[str, bytes]) -> bytes:
    """Write Linux newc with regular files and directories only."""
    entries: list[tuple[str, bytes | None]] = [(name, None) for name in ("bin", "lib", "lib64", "dev", "proc", "work")]
    entries.extend(sorted(files.items()))
    entries.extend([("init", INIT), ("probe", PROBE), ("TRAILER!!!", b"")])
    out = bytearray()
    for inode, (path, data) in enumerate(entries, start=1):
        if path in files and not re.fullmatch(r"(?:bin/|lib64/|lib/)?[a-zA-Z0-9][a-zA-Z0-9.+_-]*", path):
            raise ValueError("Invalid initramfs name")
        mode = 0o040755 if data is None else 0o100555
        name = path.encode("ascii") + b"\0"
        data = data or b""
        fields = (inode, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0)
        out.extend(b"070701" + b"".join(b"%08x" % x for x in fields) + name)
        out.extend(bytes(-len(out) % 4))
        out.extend(data)
        out.extend(bytes(-len(out) % 4))
    return bytes(out) + bytes(-len(out) % 512)
