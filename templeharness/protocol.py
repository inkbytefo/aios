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
    EXEC_TIMED = 9
    STATE_DUMP = 10
    TOOL_REGISTER = 11
    TOOL_REMOVE = 12
    ARENA_INFO = 13
    ARENA_RESET = 14
    TOOL_INVOKE = 15


class Status(IntEnum):
    BAD_CRC = 1
    BAD_REQUEST = 2
    FAILURE = 3
    STDOUT_TRUNCATED = 4
    TASK_TIMEOUT = 5
    RUNTIME_EXCEPT = 6
    TOOL_COMPILE_ERROR = 7
    PROGRESS = 8


class WireError(RuntimeError):
    pass


class GuestError(WireError):
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload
        label = Status(status).name if status in Status._value2member_map_ else str(status)
        super().__init__(f"Guest status {label}: {payload.decode('ascii', errors='replace')}")

    @property
    def fields(self):
        return key_values(self.payload)


def key_values(payload):
    return dict(line.split("=", 1) for line in payload.decode("ascii").splitlines())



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

    def request(self, cmd, data=b"", *, timeout=10, deadline=None, damage_crc=False, on_progress=None):
        if len(data) > MAX_PAYLOAD:
            raise ValueError("Payload exceeds frame limit")
        deadline = time.monotonic() + timeout if deadline is None else deadline
        crc = zlib.crc32(data, zlib.crc32(struct.pack("<BI", cmd, len(data)))) ^ damage_crc
        self._send(HEADER.pack(b"TH", cmd, len(data), crc), deadline)
        for start in range(0, len(data), CHUNK):
            self._send(data[start:start + CHUNK], deadline)
        while True:
            magic, status, size, expected = HEADER.unpack(self._receive(HEADER.size, deadline))
            if magic != b"TR" or size > MAX_PAYLOAD:
                raise WireError(f"Invalid COM1 response header: {magic!r}, {size}")
            response = self._receive(size, deadline)
            if zlib.crc32(response, zlib.crc32(struct.pack("<BI", status, size))) != expected:
                raise WireError("Guest reply CRC32 failed")
            if status == Status.PROGRESS and cmd == Command.TOOL_INVOKE:
                if on_progress:
                    on_progress(response)
                continue
            if status:
                raise GuestError(status, response)
            return response

    def ping(self, **limit):
        if self.request(Command.PING, **limit) != b"PONG":
            raise WireError("Unexpected PING response")

    def execute(self, source, *, timeout_ms=None, **limit):
        data = source.encode("ascii")
        if timeout_ms is None:
            return self.request(Command.EXEC, data, **limit)
        if not 1 <= timeout_ms <= 120_000:
            raise ValueError("Guest execution timeout must be between 1 and 120000 ms")
        limit.setdefault("timeout", timeout_ms / 1000 + 5)
        return self.request(Command.EXEC_TIMED, struct.pack("<I", timeout_ms) + data, **limit)


    def read(self, path, **limit):
        return self.request(Command.READ, path.encode("ascii"), **limit)

    def write(self, path, data, **limit):
        self.request(Command.WRITE, path.encode("ascii") + b"\0" + data, **limit)

    def memory(self, **limit):
        stats = self.memory_info(**limit)
        return stats["contiguous_free_bytes"], stats["active_task_count"]

    def memory_info(self, **limit):
        response = self.request(Command.MEM, **limit)
        names = ("contiguous_free_bytes", "active_task_count", "total_pool_bytes", "used_pool_bytes")
        if len(response) not in (16, 32):
            raise WireError(f"Unexpected MEM response size {len(response)}")
        return dict(zip(names, struct.unpack(f"<{len(response) // 8}q", response)))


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
        return struct.unpack("<q", self.request(Command.TOOL, name.upper().encode("ascii"), **limit))[0]

    def list_tools(self, **limit):
        return self.request(Command.TOOL_LIST, **limit).decode("ascii").splitlines()


    def state_dump(self, **limit):
        return key_values(self.request(Command.STATE_DUMP, **limit))

    def register_tool(self, name, source, **limit):
        self.request(Command.TOOL_REGISTER, name.upper().encode("ascii") + b"\0" + source, **limit)

    def remove_tool(self, name, **limit):
        self.request(Command.TOOL_REMOVE, name.upper().encode("ascii"), **limit)

    def arena(self, *, reset=False, **limit):
        response = self.request(Command.ARENA_RESET if reset else Command.ARENA_INFO, **limit)
        capacity, used, reset_us = struct.unpack("<qqq", response)
        stats = {"capacity_bytes": capacity, "used_bytes": used}
        if reset:
            stats["reset_us"] = reset_us
        return stats


    def invoke_tool(self, name, argument, **limit):
        response = self.request(Command.TOOL_INVOKE, name.upper().encode("ascii") + b"\0" + argument,
                                **limit)
        if len(response) < 8:
            raise WireError("Invalid tool result")
        return struct.unpack_from("<q", response)[0], response[8:]

    def generate(self, prompt, max_tokens=32, temperature=0, **limit):
        raw = prompt.encode("utf-8")
        if not 1 <= max_tokens <= 128 or not 0 <= temperature <= 5 or len(raw) > 480 or b"\0" in raw:
            raise ValueError("MiniLM expects 1–128 tokens, temperature 0–5 and up to 480 UTF-8 prompt bytes")
        limit.setdefault("timeout", 120)
        argument = struct.pack("<HHd", max_tokens, len(raw), temperature) + raw
        count, output = self.invoke_tool("LLM_GENERATE", argument, **limit)
        if count < 0:
            raise WireError(f"MiniLM generation failed ({count}): {output.decode('ascii', errors='replace')}")
        fields = key_values(output)
        return {"count": count, "tokens": list(map(int, fields["tokens"].split())),
                "prompt_tokens": list(map(int, fields["prompt_tokens"].split())),
                "tokens_per_second": float(fields["tokens_per_second"]),
                "arena_bytes": int(fields["arena_bytes"]),
                "text": bytes.fromhex(fields["text_hex"]).decode("utf-8", errors="replace")}
