"""Run the survival gate and fitness benchmark on actual cold boots."""

import json
import secrets
import statistics
import time

from .generation_manager import PHASE3_NAMES
from .journal import Journal, autopsy
from .protocol import Command, GuestError, Session
from .vm_runtime import Vm


MEM_TEST = ('U0 ThGateAlloc(){U8 *p=MAlloc(4096);I64 i,n=0;'
            'for(i=0;i<4096;i++)p[i]=i&255;'
            'for(i=0;i<4096;i++)n+=p[i];Free(p);"ALLOC=%d\\n",n;}ThGateAlloc;')
COMPILER_TEST = (
    'I64 thGateErr=Cmp("C:/Compiler/Compiler.PRJ.Z",NULL,"C:/Tmp/ThCheck.BIN.Z");'
    'I64 thGateSize=0;CBinFile *thGateBin=FileRead("C:/Tmp/ThCheck.BIN.Z",&thGateSize);'
    'if(thGateBin){'
    '"COMPILER=%d SIZE=%d VALID=%d\\n",thGateErr,thGateSize,'
    'thGateBin->bin_signature==BIN_SIGNATURE_VAL && thGateBin->file_size==thGateSize;'
    'Free(thGateBin);}'
)
NONCE_PATH = "C:/Tmp/ThState.BIN"
BENCH_PATH = "C:/Tmp/ThTransfer.BIN"


def _assert(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def ready(vm, wire, timeout):
    deadline = vm.started + timeout
    wire.wait_ready(deadline)
    wire.ping(deadline=deadline)
    return round((time.monotonic() - vm.started) * 1000, 3)


def benchmark(wire, ready_ms, memory):
    rtts = []
    for _ in range(31):
        started = time.monotonic()
        wire.ping()
        rtts.append((time.monotonic() - started) * 1000)
    trial = bytes(range(256)) * 256
    started = time.monotonic()
    wire.write(BENCH_PATH, trial, timeout=40)
    write_seconds = time.monotonic() - started
    started = time.monotonic()
    _assert(wire.read(BENCH_PATH, timeout=40) == trial, "64 KiB readback differs")
    read_seconds = time.monotonic() - started
    use_batch = wire.supports_batch()
    blocks = [f'"J=%d\\n",{i}+17;' for i in range(100)]
    expected = b"".join(f"J={i+17}\n".encode() for i in range(100))
    started = time.monotonic()
    if use_batch:
        output = wire.execute_batch(blocks)
    else:
        output = b"".join(wire.execute(block) for block in blocks)
    _assert(output == expected, "100-block JIT output differs")
    jit_ms = (time.monotonic() - started) * 1000
    return {
        "cold_boot_to_ready_ms": ready_ms,
        "free_ram_bytes": memory[0],
        "com1_rtt_ms": round(statistics.median(rtts), 3),
        "com1_throughput_kbps": round(len(trial) * 16 / (1000 * (write_seconds + read_seconds)), 3),
        "com1_write_ms": round(write_seconds * 1000, 3),
        "com1_read_ms": round(read_seconds * 1000, 3),
        "jit_loop_ms": round(jit_ms, 3),
        "jit_transport": "batch" if use_batch else "single",
        "active_task_count": memory[1],
    }


def _test_tool_registry(wire):
    tools = wire.list_tools()
    _assert(tools == ["SYS.MEM", "SYS.TASKS", "SYS.CACHE"], f"Unexpected tools {tools}")
    raw, jit = [], []
    for _ in range(51):
        started = time.monotonic()
        native = wire.call_tool("SYS.CACHE")
        raw.append((time.monotonic() - started) * 1000)
        started = time.monotonic()
        replay = wire.execute('"BUDGET=%d\\n",ThKernelCacheBudget();')
        jit.append((time.monotonic() - started) * 1000)
        _assert(native == 8388608 and replay == b"BUDGET=8388608\n", "Native and JIT results differ")
    wire.execute('I64 ThGateTool(){return 42;}ThRegisterTool("GATE.CHECK",&ThGateTool);')
    _assert(wire.call_tool("GATE.CHECK") == 42, "Live tool registration failed")
    return {"native_tool_ms": round(statistics.median(raw), 3),
            "jit_tool_ms": round(statistics.median(jit), 3)}


def _crc_negative(wire):
    try:
        wire.request(Command.PING, damage_crc=True)
    except GuestError as exc:
        _assert(exc.status == 1, f"Expected CRC rejection, got {exc.status}")
    else:
        raise RuntimeError("Guest accepted a corrupted CRC")
    wire.ping()


def run_gate(manager, name, root, *, boot_timeout=15, gate_timeout=30, ram=None, expected_arena_bytes=None, model_reference=None):
    from . import runtime_gate

    phase3 = name in PHASE3_NAMES or name == "gen_010"
    profile = ram if ram is not None else (2048 if name >= "gen_006" else 512)
    disk = manager.generation(name)
    fingerprint = manager.sha(disk)
    journal = Journal(root)
    nonce = secrets.token_bytes(32)
    with manager.disposable(disk, "gate") as trial:
        with Vm(trial, trial.parent / "first-qemu.log", ram=profile) as vm:
            wire = Session(vm.serial)
            try:
                deadline = vm.started + gate_timeout
                boot_ms = ready(vm, wire, boot_timeout)
                journal.observation(vm.qmp, f"{name}_cold_boot", f"{name} · İlk soğuk açılış",
                                    f"PID {vm.process.pid}. İlk doğrulanmış PONG {boot_ms} ms.")
                time.sleep(1)
                memory = wire.memory()
                _assert(memory[0] > 0 and memory[1] > 0, f"Invalid live system metrics: {memory}")
                _assert(wire.execute(MEM_TEST, deadline=deadline) == b"ALLOC=522240\n",
                        "Guest JIT/heap check failed")
                wire.write(NONCE_PATH, nonce, deadline=deadline)
                _assert(wire.read(NONCE_PATH, deadline=deadline) == nonce, "Guest nonce readback differs")
                _crc_negative(wire)
                compiler = wire.execute(COMPILER_TEST, deadline=deadline)
                _assert(b"COMPILER=0 SIZE=" in compiler and b" VALID=1\n" in compiler,
                        f"Compiler self-build failed: {compiler[-400:]!r}")
                if phase3:
                    runtime_gate.first_boot(name, vm, wire, journal)
                first_pid = vm.process.pid
                journal.observation(vm.qmp, f"{name}_compiler", f"{name} · HolyC derleyici doğrulaması",
                                    f"```text\n{compiler.decode('ascii', errors='replace').strip()}\n```")
            except Exception as exc:
                autopsy(root, vm, wire, f"{name}_first_boot", exc)
                raise
        _assert(vm.process.poll() is not None, "First QEMU PID remains alive")
        with Vm(trial, trial.parent / "second-qemu.log", ram=profile) as vm:
            wire = Session(vm.serial)
            try:
                second_ms = ready(vm, wire, boot_timeout)
                _assert(wire.read(NONCE_PATH) == nonce, "Cold-reboot persistence check failed")
                if phase3:
                    _assert(vm.process.pid != first_pid, "Second boot reused the QEMU PID")
                    _assert(wire.execute(MEM_TEST) == b"ALLOC=522240\n", "Second boot JIT failed")
                    _crc_negative(wire)
                    second_compiler = wire.execute(COMPILER_TEST)
                    _assert(b"COMPILER=0 SIZE=" in second_compiler and b" VALID=1\n" in second_compiler,
                            f"Second compiler self-build failed: {second_compiler[-400:]!r}")
                    journal.observation(vm.qmp, f"{name}_second_compiler",
                                        f"{name} · İkinci HolyC derleyici doğrulaması",
                                        f"PID {vm.process.pid}.\n\n```text\n"
                                        f"{second_compiler.decode('ascii').strip()}\n```")
                fitness = benchmark(wire, boot_ms, memory)
                if phase3:
                    fitness["ram_mib"] = profile
                    fitness.update(runtime_gate.second_boot(name, vm, wire, journal, expected_arena_bytes))
                    if name == "gen_010":
                        from .phase4 import verify_tokens
                        if model_reference is None:
                            raise ValueError("gen_010 requires the THLM1 reference package")
                        fitness.update(verify_tokens(vm, wire, journal, model_reference))
                    if name == "gen_006":
                        row = runtime_gate.snapshot(vm, wire, journal, "gen_006_snapshot", second_ms,
                                                    wire.memory_info())
                        fitness.update(savevm_ms=row["savevm_ms"], loadvm_ms=row["loadvm_ms"])
                if name == "gen_005":
                    fitness.update(_test_tool_registry(wire))
                if phase3 or name in {"gen_004", "gen_005"}:
                    time.sleep(0.9)
                journal.observation(vm.qmp, f"{name}_fitness", f"{name} · Kalıcılık ve fitness",
                                    f"Yeni PID {vm.process.pid} ile ikinci soğuk açılış {second_ms} ms. "
                                    f"Disk nonce değeri birebir eşleşti.\n\n"
                                    f"```json\n{json.dumps(fitness, indent=2)}\n```")
            except Exception as exc:
                autopsy(root, vm, wire, f"{name}_second_boot", exc)
                raise
    _assert(fingerprint == manager.sha(disk), "Validation changed the candidate disk")
    return {"disk_sha256": fingerprint, "fitness": fitness}
