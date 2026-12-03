"""CRC32-protected COM1 request/response frames, one request at a time."""

from enum import IntEnum
import struct
import time
import zlib


MAX_PAYLOAD = 131072
CHUNK = 16
ACK = b"\x06"
READY = b"TH READY 1\n"
HEADER = struct.Struct("<2sBII")


class Command(IntEnum):
    PING = 1
    EXEC = 2
    READ = 3
    WRITE = 4
    MEM = 5
    BATCH = 6
    TOOL = 7
    TOOL_LIST = 8


class WireError(RuntimeError):
    pass


class GuestError(WireError):
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload
        super().__init__(f"Guest status {status}: {payload.decode('ascii', errors='replace')}")


class Session:
    def __init__(self, serial):
        self.serial = serial
        self.recent = bytearray()

    def _receive(self, size, deadline):
        data = bytearray()
        while len(data) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"COM1 timed out after receiving {len(data)}/{size} bytes")
            self.serial.settimeout(remaining)
            chunk = self.serial.recv(size - len(data))
            if not chunk:
                raise WireError("COM1 closed")
            data.extend(chunk)
            self.recent.extend(chunk)
            del self.recent[:-4096]
        return bytes(data)

    def wait_ready(self, deadline):
        pending = bytearray()
        while not pending.endswith(READY):
            pending.extend(self._receive(1, deadline))
            del pending[:-len(READY)]

    def _send(self, payload, deadline):
        self.serial.settimeout(max(0.001, deadline - time.monotonic()))
        self.serial.sendall(payload)
        if self._receive(1, deadline) != ACK:
            raise WireError("Guest refused a COM1 chunk")

    def request(self, cmd, data=b"", *, timeout=10, deadline=None, damage_crc=False):
        if len(data) > MAX_PAYLOAD:
            raise ValueError("Payload exceeds frame limit")
        deadline = time.monotonic() + timeout if deadline is None else deadline
        crc = zlib.crc32(data, zlib.crc32(struct.pack("<BI", cmd, len(data)))) ^ damage_crc
        self._send(HEADER.pack(b"TH", cmd, len(data), crc), deadline)
        for start in range(0, len(data), CHUNK):
            self._send(data[start:start + CHUNK], deadline)
        magic, status, size, expected = HEADER.unpack(self._receive(HEADER.size, deadline))
        if magic != b"TR" or size > MAX_PAYLOAD:
            raise WireError(f"Invalid COM1 response header: {magic!r}, {size}")
        response = self._receive(size, deadline)
        if zlib.crc32(response, zlib.crc32(struct.pack("<BI", status, size))) != expected:
            raise WireError("Guest reply CRC32 failed")
        if status:
            raise GuestError(status, response)
        return response

    def ping(self, **limit):
        if self.request(Command.PING, **limit) != b"PONG":
            raise WireError("Unexpected PING response")

    def execute(self, source, **limit):
        return self.request(Command.EXEC, source.encode("ascii"), **limit)

    def read(self, path, **limit):
        return self.request(Command.READ, path.encode("ascii"), **limit)

    def write(self, path, data, **limit):
        self.request(Command.WRITE, path.encode("ascii") + b"\0" + data, **limit)

    def memory(self, **limit):
        return struct.unpack("<qq", self.request(Command.MEM, **limit))

    def execute_batch(self, sources, **limit):
        blocks = [source.encode("ascii") for source in sources]
        if len(blocks) > 128 or any(not 1 <= len(block) <= 4096 or b"\0" in block for block in blocks):
            raise ValueError("Expected up to 128 nonempty HolyC blocks of at most 4096 bytes each")
        data = struct.pack("<H", len(blocks))
        data += b"".join(struct.pack("<H", len(block)) + block for block in blocks)
        return self.request(Command.BATCH, data, **limit)

    def supports_batch(self):
        try:
            self.execute_batch([])
        except GuestError as exc:
            if exc.status != 2:
                raise
            return False
        return True

    def call_tool(self, name, **limit):
        return struct.unpack("<q", self.request(Command.TOOL, name.encode("ascii"), **limit))[0]

    def list_tools(self):
        return self.request(Command.TOOL_LIST).decode("ascii").splitlines()
