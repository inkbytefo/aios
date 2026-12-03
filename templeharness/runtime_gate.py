"""Acceptance evidence for the new runtime features, over real COM1 and QMP."""

import json
import statistics
import time

from .gate import _assert, ready
from .protocol import GuestError, Status


FIB = """I64 ToolMain()
{
  I64 i,a=0,b=1,next;
  for (i=0;i<20;i++) {
    next=a+b;
    a=b;
    b=next;
  }
  return a;
}
"""


def _milliseconds(operation):
    start = time.monotonic_ns()
    value = operation()
    return value, round((time.monotonic_ns() - start) / 1e6, 3)


def snapshot(vm, wire, journal, slug, boot_ms, memory_info):
    source = 'I64 thGateSnapshot=17;"SNAP=%d\\n",thGateSnapshot;'
    _assert(wire.execute(source) == b"SNAP=17\n", "Snapshot seed failed")
    _, save = _milliseconds(lambda: vm.qmp.savevm("gate_memory"))
    _assert(wire.execute("thGateSnapshot=93;") == b"", "Snapshot mutation failed")
    _, load = _milliseconds(lambda: vm.qmp.loadvm("gate_memory"))
    _assert(wire.execute('"SNAP=%d\\n",thGateSnapshot;') == b"SNAP=17\n",
            "Snapshot did not restore live HolyC state")
    row = {"ram_mib": vm.ram, "cold_boot_to_ready_ms": boot_ms,
           "free_ram_bytes": memory_info["contiguous_free_bytes"],
           "savevm_ms": save, "loadvm_ms": load}
    journal.observation(vm.qmp, slug, "QMP · RAM snapshot",
                        f"PID {vm.process.pid}. Canlı HolyC değeri 93’ten 17’ye döndü.\n\n"
                        f"```json\n{json.dumps(row, indent=2)}\n```")
    return row


def _expect_error(call, status):
    try:
        call()
    except GuestError as exc:
        _assert(exc.status == status, f"Expected {status.name}, got {exc}")
        return exc
    raise RuntimeError(f"Expected {status.name}, got success")


def first_boot(name, vm, wire, journal):
    if name != "gen_009":
        return
    initial = wire.list_tools()
    _expect_error(lambda: wire.register_tool("BAD_SYNTAX", b"I64 ToolMain(){return ThGateUndefinedSymbol;}"),
                  Status.TOOL_COMPILE_ERROR)
    _assert(wire.list_tools() == initial, "Rejected source modified the live tool table")
    _expect_error(lambda: wire.read("C:/Home/Tools/BAD_SYNTAX.HC"), Status.FAILURE)
    wire.register_tool("FIB_BENCH", FIB.encode("ascii"))
    _assert(wire.call_tool("FIB_BENCH") == 6765, "Registered Fibonacci function failed")
    _expect_error(lambda: wire.register_tool("FIB_BENCH", b"I64 ToolMain(){return 1;}"),
                  Status.BAD_REQUEST)
    _assert(wire.read("C:/Home/Tools/FIB_BENCH.HC") == FIB.encode("ascii"), "Persisted source differs")
    journal.observation(vm.qmp, "gen_009_tool_registered", "gen_009 · Araç disk kaydı",
                        f"PID {vm.process.pid}. FIB_BENCH sonucu 6765. Hatalı kaynak ve yinelenen ad reddedildi.")


def _watchdog(vm, wire, journal, name):
    pid = vm.process.pid
    wire.execute('"BEFORE=%d\\n",1;')
    if name == "gen_009":
        wire.execute('I64 ThGateLive(){return 19;}ThRegisterTool("GATE.LIVE",&ThGateLive);')
        _assert(wire.call_tool("GATE.LIVE") == 19, "Worker-owned live tool was not callable")
    error, request_ms = _milliseconds(lambda: _expect_error(
        lambda: wire.execute('while (TRUE) {}', timeout_ms=150), Status.TASK_TIMEOUT))
    recovery_ms = int(error.fields["recovery_us"]) / 1000
    wire.ping()
    if name == "gen_009":
        _assert("GATE.LIVE" not in wire.list_tools(), "Killed worker left a stale tool pointer")
    _assert(wire.execute('"AFTER=%d\\n",6*7;') == b"AFTER=42\n", "JIT failed after task timeout")
    _assert(vm.process.pid == pid and vm.process.poll() is None, "QEMU PID changed after watchdog")
    _assert(100 <= request_ms < 2000 and recovery_ms < 1000, "Unexpected watchdog latency")
    journal.observation(vm.qmp, f"{name}_watchdog", f"{name} · Görev watchdog",
                        f"PID {pid}. 150 ms süre sınırı, COM1 toplamı {request_ms} ms, "
                        f"Kill ve temizleme {recovery_ms} ms. Aynı süreç PONG ve AFTER=42 verdi.")
    return {"task_watchdog_recovery_ms": recovery_ms, "task_timeout_round_trip_ms": request_ms,
            "task_watchdog_pid": pid}


def _state(vm, wire, journal, name):
    error = _expect_error(lambda: wire.execute("U0 ThGateThrow(){throw('TEST');}ThGateThrow;"),
                          Status.RUNTIME_EXCEPT)
    fields = error.fields
    _assert(int(fields["code"], 16) == int.from_bytes(b"TEST", "little"), "Unexpected HolyC exception")
    _assert(any(value.split(",")[0] != "0x0000000000000000" for key, value in fields.items()
                if key.startswith("frame.")), "Exception omitted the call trace")
    _assert(any("ThGateThrow" in value for key, value in fields.items() if key.startswith("frame.")),
            "Exception omitted the known HolyC symbol")
    _assert(wire.execute('"AFTER_EXCEPT=%d\\n",6*7;') == b"AFTER_EXCEPT=42\n",
            "JIT failed after the exception")
    memory = wire.memory_info()
    dump, rtt = _milliseconds(wire.state_dump)
    _assert(dump["generation"] == name and int(dump["uptime_ms"]) > 0, "Invalid runtime identity")
    _assert(int(dump["last_error_status"]) == Status.RUNTIME_EXCEPT and
            int(dump["last_exception"], 16) == int(fields["code"], 16), "Lost last exception")
    _assert(all(int(dump[key]) == expected for key, expected in memory.items()), "MEM/STATE_DUMP differs")
    _assert(sum(key.startswith("task.") for key in dump) == int(dump["active_task_count"]),
            "STATE_DUMP task list differs from count")
    _assert(int(dump["recoveries"]) >= 1 and int(dump["crc_errors"]) >= 1, "Lost live counters")
    time.sleep(0.85)
    journal.observation(vm.qmp, f"{name}_state_dump", f"{name} · STATE_DUMP ve istisna",
                        f"COM1 RTT {rtt} ms. Aşağıdaki seri sayaçlarıyla aynı canlı VGA karesi.\n\n"
                        f"```text\n{error.payload.decode('ascii')}{json.dumps(dump, indent=2)}\n```")
    return {"state_dump_rtt_ms": rtt}


def second_boot(name, vm, wire, journal, expected_arena_bytes):
    memory = wire.memory_info()
    _assert(name != "gen_006" or vm.ram != 2048 or memory["contiguous_free_bytes"] > 1.8 * 1024**3,
            f"2 GiB profile had less than 1.80 GiB contiguous free: {memory}")
    _assert(0 < memory["used_pool_bytes"] < memory["total_pool_bytes"], "Invalid page pool use")
    metrics = {"total_pool_bytes": memory["total_pool_bytes"], "used_pool_bytes": memory["used_pool_bytes"]}
    if name >= "gen_007":
        metrics.update(_watchdog(vm, wire, journal, name))
    if name >= "gen_008":
        metrics.update(_state(vm, wire, journal, name))
    if name == "gen_009":
        _assert("FIB_BENCH" in wire.list_tools(), "Cold boot did not reload the persistent tool")
        times = []
        for _ in range(51):
            value, elapsed = _milliseconds(lambda: wire.call_tool("FIB_BENCH"))
            _assert(value == 6765, "Cold-boot Fibonacci result differs")
            times.append(elapsed)
        native = round(statistics.median(times), 3)
        _assert(native < 1.25, f"Persistent tool median too high: {native} ms")
        wire.remove_tool("FIB_BENCH")
        _assert("FIB_BENCH" not in wire.list_tools(), "Removed tool remains live")
        _expect_error(lambda: wire.read("C:/Home/Tools/FIB_BENCH.HC"), Status.FAILURE)
        wire.register_tool("FIB_BENCH", FIB.encode("ascii"))

        wire.execute('I64 ThGateArena(){U8 *p=ThArenaAlloc(1048576);'
                     'if(!p)return -1;MemSet(p,42,1048576);return p[1048575];}')
        allocation = '"ARENA=%d\\n",ThGateArena;'
        _assert(wire.execute(allocation) == b"ARENA=42\n", "Arena warm-up failed")
        wire.arena(reset=True)
        before = wire.memory_info()
        info = wire.arena()
        _assert(info["capacity_bytes"] >= 1048576 and info["used_bytes"] == 0, "Invalid empty arena")
        if expected_arena_bytes is not None:
            _assert(info["capacity_bytes"] == expected_arena_bytes, "Unexpected configured arena capacity")
        count = min(8, info["capacity_bytes"] // 1048576)
        for _ in range(count):
            _assert(wire.execute(allocation) == b"ARENA=42\n", "Arena allocation failed")
        used = wire.arena()
        reset = wire.arena(reset=True)
        after = wire.memory_info()
        _assert(used["used_bytes"] == count * 1048576 and reset["used_bytes"] == 0,
                "Arena reset did not return to zero")
        _assert(before == after, f"Arena changed main heap accounting: {before} vs {after}")
        journal.note("gen_009 · Kalıcı araç ve arena",
                     f"Yeni PID {vm.process.pid} diskten FIB_BENCH yükledi. 51 COM1 araç çağrısı "
                     f"medyanı {native} ms. Silme ve yeniden kayıt doğrulandı. {count} MiB arenadan "
                     f"ayrıldı ve {reset['reset_us']} µs içinde sıfırlandı. Ana bellek ölçümü {after}.")
        metrics.update(native_tool_ms=native, arena_reset_us=reset["reset_us"],
                       arena_capacity_bytes=info["capacity_bytes"])
    return metrics
