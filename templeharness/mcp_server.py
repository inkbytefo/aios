"""Standard MCP stdio front end for an isolated TempleHarness QEMU session."""

import argparse
from base64 import b64encode
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent

from . import ROOT
from .gate import ready
from .generation_manager import Generations
from .protocol import GuestError, Session, WireError
from .vision import capture, pixel_difference
from .vm_runtime import Vm


HOLYC_REFERENCE = {
    "syntax": 'HolyC uses I64, U8, F64, Bool and U0 (void). Cast with value(I64). '
              'A bare string expression prints via Print. Example: "value=%d\\n",6*7; '
              'Functions without arguments can be called without parentheses. Use if/else for selection. '
              'HolyC has neither the ternary operator nor continue.',
    "kernel": "MAlloc(bytes) and Free(ptr) manage the task heap. ThArenaAlloc(bytes) allocates "
              "16-byte aligned scratch space. Use FileRead(path,&size), FileWrite(path,ptr,size) "
              "and Free for file buffers. Use tS for uptime and Yield to hand off execution.",
    "tools": "A persistent tool declares I64 ToolMain(). TOOL_CALL returns its I64 result. "
             "On gen_010, a tool can read UTF-8 JSON from th_tool_arg and th_tool_arg_size. "
             "LLM_GENERATE accepts prompt, max_tokens and temperature through tool_call. "
             "Greedy decoding uses temperature 0.",
    "runtime": "Use exec_holyc for bounded JIT experiments, state_dump for counters and "
               "capture_screen for VGA. Arena reset invalidates outstanding arena pointers. "
               "Snapshot tags are ASCII letters, digits and underscores. Work inside the isolated VM.",
}


class LiveRuntime:
    """Own the writable session overlay, QEMU process and screenshot history."""

    def __init__(self, state, generation=None, *, ram=2048, session_disk=None):
        self.manager = Generations(state)
        self.name = generation or self.manager.current()
        self.ram = ram
        self.session_disk = session_disk
        self.stack = ExitStack()
        self.vm = None
        self.wire = None
        self.last_screen = None
        self.boot_ms = None

    def __enter__(self):
        try:
            base = self.manager.verified_disk(self.name)
            if self.session_disk:
                self.disk = self.session_disk.resolve()
                if not self.disk.exists():
                    self.manager.overlay(base, self.disk)
                if self.manager.parent(self.disk) != self.name or not self.disk.stat().st_mode & 0o200:
                    raise ValueError("Session disk must be a writable overlay of the selected generation")
            else:
                self.disk = self.stack.enter_context(self.manager.disposable(base, "mcp"))
            self.scratch = Path(self.stack.enter_context(TemporaryDirectory(prefix="temple-mcp-")))
            self.stack.callback(self.stop)
            return self
        except BaseException:
            self.stack.close()
            raise

    def __exit__(self, *exc):
        self.stack.close()

    def stop(self):
        if self.vm:
            vm, self.vm = self.vm, None
            self.wire = None
            vm.__exit__(None, None, None)

    def ensure_running(self):
        if self.vm and self.vm.process.poll() is None:
            return
        self.stop()
        vm = Vm(self.disk, self.scratch / "qemu.log", ram=self.ram).__enter__()
        try:
            wire = Session(vm.serial)
            self.boot_ms = ready(vm, wire, 15)
        except BaseException:
            vm.__exit__(None, None, None)
            raise
        self.vm, self.wire = vm, wire

    def transact(self, operation):
        self.ensure_running()
        try:
            return operation(self.wire)
        except GuestError:
            raise
        except (OSError, WireError):
            self.stop()
            raise

    def status(self):
        self.ensure_running()
        return {"generation": self.name, "ram_mib": self.ram, "pid": self.vm.process.pid,
                "boot_ms": self.boot_ms, **self.vm.qmp.execute("query-status")}

    def screenshot(self, diff_with_last):
        self.ensure_running()
        path = self.scratch / ("a.png" if self.last_screen != self.scratch / "a.png" else "b.png")
        capture(self.vm.qmp, path)
        changed = None
        if diff_with_last and self.last_screen:
            changed = pixel_difference(self.last_screen, path)
        self.last_screen = path
        return [
            TextContent(type="text", text=json.dumps({"changed_pixel_ratio": changed})),
            ImageContent(type="image", mimeType="image/png", data=b64encode(path.read_bytes()).decode()),
        ]


def create_server(runtime):
    server = FastMCP("TempleHarness", instructions="Persistent tools and HolyC in a local isolated QEMU guest.")

    @server.tool()
    def vm_status() -> dict:
        """Get the real QEMU PID, RAM profile and run state."""
        return runtime.status()

    @server.tool()
    def state_dump() -> dict:
        """Read live guest memory, task list, serial counters and last exception."""
        return runtime.transact(lambda wire: wire.state_dump())

    @server.tool()
    def exec_holyc(code: str, timeout_ms: int = 5000) -> dict:
        """Compile and run HolyC in the guest's watchdog-managed worker."""
        try:
            output = runtime.transact(lambda wire: wire.execute(code, timeout_ms=timeout_ms))
        except GuestError as exc:
            return {"status": str(exc).split(":")[0], "output": exc.payload.decode("ascii", errors="replace")}
        return {"status": "OK", "output": output.decode("ascii", errors="replace")}

    @server.tool()
    def tool_list() -> list[str]:
        """List native and persistent tools in the active guest."""
        return runtime.transact(lambda wire: wire.list_tools())

    @server.tool()
    def tool_register(name: str, code: str) -> dict:
        """Compile a parameterless I64 ToolMain() and register it on the session disk."""
        runtime.transact(lambda wire: wire.register_tool(name, code.encode("ascii")))
        return {"registered": name.upper()}

    @server.tool()
    def tool_call(name: str, args: dict | None = None) -> dict:
        """Invoke a native tool. LLM_GENERATE takes prompt, max_tokens and temperature."""
        if name.upper() == "LLM_GENERATE":
            options = {"prompt": "Once upon a time", **(args or {})}
            return runtime.transact(lambda wire: wire.generate(**options))
        if args:
            argument = json.dumps(args, ensure_ascii=True).encode("ascii")
            value, stdout = runtime.transact(lambda wire: wire.invoke_tool(name, argument))
            return {"result": value, "output": stdout.decode("ascii", errors="replace")}
        return {"result": runtime.transact(lambda wire: wire.call_tool(name))}

    @server.tool()
    def tool_remove(name: str) -> dict:
        """Remove a persistent tool from the session disk and live table."""
        runtime.transact(lambda wire: wire.remove_tool(name))
        return {"removed": name.upper()}

    @server.tool()
    def arena_info() -> dict:
        """Return fixed scratch arena capacity and usage in bytes."""
        return runtime.transact(lambda wire: wire.arena())

    @server.tool()
    def arena_reset() -> dict:
        """Reset guest scratch allocation and report new usage."""
        return runtime.transact(lambda wire: wire.arena(reset=True))

    @server.tool()
    def capture_screen(diff_with_last: bool = False) -> list[TextContent | ImageContent]:
        """Return a real VGA PNG and optionally the exact changed-pixel fraction."""
        return runtime.screenshot(diff_with_last)

    @server.tool()
    def snapshot_save(name: str) -> dict:
        """Save a QMP RAM and disk snapshot of the active session overlay."""
        runtime.ensure_running()
        runtime.vm.qmp.savevm(name)
        return {"saved": name}

    @server.tool()
    def snapshot_restore(name: str) -> dict:
        """Restore a named QMP snapshot and verify the COM1 connection."""
        runtime.ensure_running()
        runtime.vm.qmp.loadvm(name)
        runtime.transact(lambda wire: wire.ping())
        return {"restored": name}

    @server.tool()
    def holyc_reference(topic: str = "all") -> dict:
        """Read the built-in HolyC syntax, kernel, tools or runtime notes."""
        if topic == "all":
            return HOLYC_REFERENCE
        if topic not in HOLYC_REFERENCE:
            raise ValueError(f"Select one of: all, {', '.join(HOLYC_REFERENCE)}")
        return {topic: HOLYC_REFERENCE[topic]}

    return server


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=ROOT / "state")
    parser.add_argument("--generation")
    parser.add_argument("--ram", default=2048, type=int)
    parser.add_argument("--session-disk", type=Path)
    args = parser.parse_args(argv)
    with LiveRuntime(args.state, args.generation, ram=args.ram, session_disk=args.session_disk) as runtime:
        create_server(runtime).run(transport="stdio")


if __name__ == "__main__":
    main()
