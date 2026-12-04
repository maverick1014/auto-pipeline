#!/usr/bin/env python3
"""Play's 16 KB page-size gate, run locally BEFORE uploading.

Google Play rejects an update targeting Android 15+ whose 64-bit native libraries are
not 16 KB-aligned. On the review page it reads "Your app does not support 16 KB memory
page sizes", the Save button greys out, and nothing there says which library. This says
which: it parses every .so in an AAB/APK and reports the smallest PT_LOAD p_align.
64-bit ABIs (arm64-v8a, x86_64) must be >= 16384; 32-bit ones are not gated.

    python3 store-check-16kb.py <file.aab|file.apk>

Exit 0 when every 64-bit lib is aligned, 1 when one is below 16384 (each prints as a BAD
line with its path), 2 on a file that cannot be read.
"""
import struct
import sys
import zipfile

LIMIT = 16384


def min_load_align(data):
    """The smallest p_align of the PT_LOAD segments of an ELF image, or None."""
    if data[:4] != b"\x7fELF":
        return None
    is64 = data[4] == 2
    if is64:
        e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    else:
        e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x2A)
    aligns = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type = struct.unpack_from("<I", data, off)[0]
        if is64:
            p_align = struct.unpack_from("<Q", data, off + 48)[0]
        else:
            p_align = struct.unpack_from("<I", data, off + 28)[0]
        if p_type == 1:
            aligns.append(p_align)
    return min(aligns) if aligns else None


def main(path):
    bad = 0
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as err:
        print("cannot read %s: %s" % (path, err))
        return 2
    with z:
        for n in z.namelist():
            if not n.endswith(".so") or "lib/" not in n:
                continue
            a = min_load_align(z.read(n))
            sixty_four = any(abi in n for abi in ("arm64-v8a", "x86_64"))
            is_bad = sixty_four and a is not None and a < LIMIT
            bad += is_bad
            print("%s %s  p_align=%s" % ("BAD " if is_bad else "ok  ", n, a))
    print("%d 64-bit lib(s) below 16 KB" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: store-check-16kb.py <file.aab|file.apk>")
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
