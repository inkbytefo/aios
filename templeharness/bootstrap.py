"""Provision the initial guest on an overlay while QEMU is stopped."""

import mmap
from pathlib import Path
import struct
import subprocess
import tempfile

from . import ROOT


DAEMON = "C:/Home/HarnessDaemon.HC"
HOME = "C:/Home/HomeSys.HC.Z"


def _tool(command, *args, cwd=None):
    return subprocess.run([command, *map(str, args)], cwd=cwd, check=True, capture_output=True)


def _partition(raw):
    with raw.open("rb") as stream:
        sector = stream.read(512)
    start, length = struct.unpack_from("<II", sector, 454)
    if sector[510:] != b"\x55\xaa" or sector[450] not in {0x0B, 0x0C} or not start or not length:
        raise RuntimeError("Expected a FAT32 first partition on the installed TempleOS disk")
    if (start + length) * 512 > raw.stat().st_size:
        raise RuntimeError("FAT32 partition extends past end of the disk")
    return start * 512


def temple_archive(source):
    return struct.pack("<qqB", 17 + len(source), len(source), 1) + source


def provision(disk, qemu_img):
    def install(fs):
        fs.writebytes("/Home/HarnessDaemon.HC", (ROOT / "guest/HarnessDaemon.HC").read_bytes())
        home = (b'#include "C:/Home/HarnessDaemon.HC"\nThStart;\n'
                b'#include "C:/HomeSys.HC.Z"\n')
        fs.writebytes("/Home/HomeSys.HC.Z", temple_archive(home))

    edit_fat_overlay(disk, qemu_img, install, install_boot=True)


def edit_fat_overlay(disk, qemu_img, edit, *, install_boot=False):
    """Patch only changed raw clusters into a stopped writable qcow2 layer."""
    from pyfatfs.PyFatFS import PyFatFS

    qemu_io = str(Path(qemu_img).with_name("qemu-io")) if "/" in qemu_img else "qemu-io"
    with tempfile.TemporaryDirectory(dir=disk.parent) as directory:
        scratch = Path(directory)
        original, modified = scratch / "original.raw", scratch / "modified.raw"
        _tool(qemu_img, "convert", "-f", "qcow2", "-O", "raw", disk, original)
        _tool(qemu_img, "convert", "-f", "qcow2", "-O", "raw", disk, modified)
        offset = _partition(modified)
        with PyFatFS(str(modified), offset=offset) as fs:
            edit(fs)

        if install_boot:
            _tool("as", "--32", "-o", "chain.o", ROOT / "guest/ChainC.S", cwd=scratch)
            _tool("objcopy", "-O", "binary", "-j", ".text", "chain.o", "chain.bin", cwd=scratch)
            chain = (scratch / "chain.bin").read_bytes()
            if len(chain) > 440:
                raise RuntimeError("MBR program exceeds boot-code area")
            with modified.open("r+b") as raw:
                raw.write(chain.ljust(440, b"\0"))

        # Only changed blocks land in the overlay. The stock disk is never writable.
        with original.open("rb") as old, modified.open("rb") as new:
            with mmap.mmap(old.fileno(), 0, access=mmap.ACCESS_READ) as before:
                with mmap.mmap(new.fileno(), 0, access=mmap.ACCESS_READ) as after:
                    commands = []
                    for start in range(0, len(before), 65536):
                        end = min(start + 65536, len(before))
                        current = after[start:end]
                        if before[start:end] != current:
                            name = f"block_{start}"
                            (scratch / name).write_bytes(current)
                            commands += ["-c", f"write -s {name} {start} {len(current)}"]
                    _tool(qemu_io, "-f", "qcow2", *commands, disk, cwd=scratch)
        _tool(qemu_img, "compare", "-f", "qcow2", "-F", "raw", disk, modified)
