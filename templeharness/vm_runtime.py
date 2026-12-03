"""QEMU process, loopback transports, and QMP control."""

from __future__ import annotations

from contextlib import ExitStack
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import threading
import time


class QmpError(RuntimeError):
    pass


def _listener():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    sock.settimeout(0.2)
    return sock


class Qmp:
    def __init__(self, sock):
        self.sock = sock
        self.events = []
        self.replies = queue.Queue()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        if "QMP" not in self._receive(3):
            raise QmpError("Missing QMP greeting")
        self.execute("qmp_capabilities")

    def _read(self):
        try:
            with self.sock.makefile("rb") as stream:
                for line in stream:
                    packet = json.loads(line)
                    if "event" in packet:
                        self.events.append(packet)
                    else:
                        self.replies.put(packet)
        except (OSError, ValueError):
            pass
        finally:
            self.replies.put(None)

    def _receive(self, timeout):
        try:
            result = self.replies.get(timeout=timeout)
        except queue.Empty as exc:
            self.sock.shutdown(socket.SHUT_RDWR)
            raise QmpError("QMP response timed out") from exc
        if result is None:
            raise QmpError("QMP connection closed")
        if "error" in result:
            raise QmpError(str(result["error"]))
        return result

    def execute(self, name, arguments=None, *, timeout=5):
        packet = {"execute": name}
        if arguments is not None:
            packet["arguments"] = arguments
        self.sock.sendall(json.dumps(packet).encode() + b"\r\n")
        return self._receive(timeout)["return"]

    def hmp(self, command, *, timeout=10):
        return self.execute("human-monitor-command", {"command-line": command}, timeout=timeout)

    def registers(self):
        return self.hmp("info registers")

    def reset(self):
        self.execute("system_reset")

    def savevm(self, tag):
        return self._snapshot("savevm", tag)

    def loadvm(self, tag):
        return self._snapshot("loadvm", tag)

    def _snapshot(self, command, tag):
        if not tag.isascii() or not tag.replace("_", "").isalnum():
            raise ValueError("Invalid snapshot tag")
        output = self.hmp(f"{command} {tag}", timeout=30)
        if output.strip():
            raise QmpError(output)

    def key(self, *keys):
        self.execute("send-key", {
            "keys": [{"type": "qcode", "data": key} for key in keys],
            "hold-time": 8,
        })
        time.sleep(0.016)

    def type_line(self, line):
        plain = dict(zip(" -=[];'/.,`", ("spc", "minus", "equal", "bracket_left",
                     "bracket_right", "semicolon", "apostrophe", "slash", "dot", "comma", "grave")))
        shifted = dict(zip("!@#$%^&*()_+{}:\"?<>~", (
            "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "minus", "equal",
            "bracket_left", "bracket_right", "semicolon", "apostrophe", "slash", "comma",
            "dot", "grave")))
        plain[chr(92)] = "backslash"
        shifted["|"] = "backslash"
        for char in line:
            if char in shifted or char.isupper():
                self.key("shift", shifted.get(char, char.lower()))
            else:
                self.key(plain.get(char, char))
        self.key("ret")


class Vm:
    def __init__(self, disk, log, *, qemu=None, ram=2048):
        self.disk = Path(disk).resolve()
        self.log = Path(log)
        self.qemu = qemu or os.environ.get("TEMPLE_QEMU", "qemu-system-x86_64")
        self.ram = ram

    def __enter__(self):
        self.stack = ExitStack()
        try:
            return self._start()
        except BaseException:
            self.stack.close()
            raise

    def _start(self):
        with _listener() as qmp_listener, _listener() as serial_listener:
            qmp_port = qmp_listener.getsockname()[1]
            serial_port = serial_listener.getsockname()[1]
            args = [
                self.qemu, "-machine", "pc,accel=tcg", "-cpu", "qemu64", "-m", str(self.ram),
                "-smp", "1", "-vga", "std", "-display", "none", "-net", "none", "-no-reboot",
                "-action", "shutdown=pause", "-boot", "order=c",
                "-drive", "file=" + str(self.disk).replace(",", ",,") + ",format=qcow2,if=ide",
                "-chardev", f"socket,id=control,host=127.0.0.1,port={qmp_port},nodelay=on",
                "-mon", "chardev=control,mode=control",
                "-chardev", f"socket,id=wire,host=127.0.0.1,port={serial_port},nodelay=on",
                "-serial", "chardev:wire", "-parallel", "none",
            ]
            firmware = os.environ.get("TEMPLE_QEMU_FIRMWARE")
            if firmware:
                path = Path(firmware)
                args.extend(["-L", str(path / "qemu"), "-bios", str(path / "seabios/bios-256k.bin")])
                vga = path / "seabios/vgabios-stdvga.bin"
                args.extend(["-global", f"VGA.romfile={vga}"])
            self.log.parent.mkdir(parents=True, exist_ok=True)
            out = self.stack.enter_context(self.log.open("wb"))
            self.started = time.monotonic()
            self.process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
            self.stack.callback(self._terminate)
            self.qmp_socket = self._accept(qmp_listener)
            self.stack.callback(self.qmp_socket.close)
            self.serial = self._accept(serial_listener)
            self.stack.callback(self.serial.close)
            self.qmp = Qmp(self.qmp_socket)
            self.stack.callback(self._quit)
        return self

    def _accept(self, listener):
        while time.monotonic() - self.started < 6:
            if self.process.poll() is not None:
                raise RuntimeError(f"QEMU exited with {self.process.returncode}. See {self.log}")
            try:
                conn, _ = listener.accept()
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                return conn
            except TimeoutError:
                continue
        raise TimeoutError(f"QEMU did not connect. See {self.log}")

    def _quit(self):
        if self.process.poll() is None:
            try:
                self.qmp.execute("quit", timeout=2)
            except (QmpError, OSError):
                pass
        try:
            self.qmp_socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.qmp.thread.join(timeout=1)

    def _terminate(self):
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def __exit__(self, *exc):
        self.stack.close()
