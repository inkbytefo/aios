"""Copy-on-write generation tree with immutable, hashed promotions."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


PHASE3_BASE = "gen_005"
PHASE3_NAMES = tuple(f"gen_{index:03d}" for index in range(6, 10))


class Generations:
    def __init__(self, directory):
        self.state = Path(directory).resolve()
        self.state.mkdir(parents=True, exist_ok=True)
        self.db = self.state / "generations.json"
        self.img = os.environ.get("TEMPLE_QEMU_IMG", "qemu-img")

    @contextmanager
    def locked(self):
        with (self.state / "generations.lock").open("a") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield

    def tool(self, *args):
        result = subprocess.run([self.img, *map(str, args)], cwd=self.state, text=True,
                                capture_output=True)
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout).strip())
        return result.stdout

    @staticmethod
    def sha(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def _data(self):
        if self.db.exists():
            return json.loads(self.db.read_text())
        return {"current": None, "generations": {}}

    def _save(self, data):
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.state,
                                         delete=False) as stream:
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name, self.db)

    def generation(self, name):
        if not re.fullmatch(r"gen_\d{3,}", name):
            raise ValueError("Expected an ID such as gen_001")
        return self.state / f"{name}.qcow2"

    def status(self):
        return self._data()

    def current(self):
        return self._data()["current"]

    def verified_disk(self, name):
        data = self._data()["generations"]
        item = name
        while item is not None:
            disk = self.generation(item)
            if item not in data or disk.stat().st_mode & 0o222:
                raise RuntimeError(f"{item} is not an immutable promoted disk")
            if self.sha(disk) != data[item]["sha256"]:
                raise RuntimeError(f"Hash mismatch for {item}")
            item = data[item]["parent"]
        return self.generation(name)

    def overlay(self, base, destination):
        self.tool("create", "-f", "qcow2", "-F", "qcow2",
                  "-b", os.path.relpath(base, destination.parent), destination)

    @contextmanager
    def disposable(self, base, prefix):
        scratch = Path(tempfile.mkdtemp(prefix=prefix + "-", dir=self.state))
        try:
            overlay = scratch / "disk.qcow2"
            self.overlay(base, overlay)
            yield overlay
        finally:
            shutil.rmtree(scratch)

    def branch(self, name, parent=None):
        parent = parent or self.current()
        if not parent:
            raise RuntimeError("No promoted base image")
        disk = self.generation(name)
        if disk.exists():
            raise FileExistsError(disk)
        self.overlay(self.verified_disk(parent), disk)
        return disk

    def parent(self, disk):
        info = json.loads(self.tool("info", "--output=json", disk))
        filename = info.get("backing-filename")
        if filename is None:
            return None
        path = (disk.parent / filename).resolve()
        if path != self.generation(path.stem):
            raise RuntimeError(f"Unexpected backing image: {path}")
        return path.stem

    def required_parent(self, name):
        current = self.current()
        if name in PHASE3_NAMES:
            index = PHASE3_NAMES.index(name)
            predecessor = PHASE3_NAMES[index - 1] if index else PHASE3_BASE
            if current != predecessor:
                raise RuntimeError(f"{name} requires {predecessor} to be current")
            return PHASE3_BASE
        return current

    def promote(self, name, result):
        disk = self.generation(name)
        data = self._data()
        if name in data["generations"] or result["disk_sha256"] != self.sha(disk):
            raise RuntimeError("Promotion must use a successful gate for the exact candidate")
        parent = self.parent(disk)
        if parent != self.required_parent(name):
            raise RuntimeError("Candidate has an unexpected backing generation")
        self.tool("check", disk)
        disk.chmod(0o444)
        data["generations"][name] = {"parent": parent, "sha256": result["disk_sha256"],
                                     "fitness": result["fitness"]}
        data["current"] = name
        self._save(data)
        self.write_checksums()

    def write_checksums(self):
        lines = [f"{item['sha256']}  {name}.qcow2\n"
                 for name, item in sorted(self._data()["generations"].items())]
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=self.state,
                                         delete=False) as stream:
            stream.writelines(lines)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name, self.state / "SHA256SUMS.txt")

    def discard(self, name):
        if name in self._data()["generations"]:
            raise RuntimeError("Cannot discard a promoted generation")
        self.generation(name).unlink()
