"""Run the survival gate and fitness benchmark on actual cold boots."""

import json
import secrets
import statistics
import time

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
    started = time.monotonic()
    for i in range(100):
        output = wire.execute(f'"J=%d\\n",{i}+17;')
        _assert(output == f"J={i+17}\n".encode(), f"Wrong JIT output at block {i}")
    jit_ms = (time.monotonic() - started) * 1000
    return {
        "cold_boot_to_ready_ms": ready_ms,
        "free_ram_bytes": memory[0],
        "com1_rtt_ms": round(statistics.median(rtts), 3),
        "com1_throughput_kbps": round(len(trial) * 16 / (1000 * (write_seconds + read_seconds)), 3),
        "com1_write_ms": round(write_seconds * 1000, 3),
        "com1_read_ms": round(read_seconds * 1000, 3),
        "jit_loop_ms": round(jit_ms, 3),
        "active_task_count": memory[1],
    }


def _crc_negative(wire):
    try:
        wire.request(Command.PING, damage_crc=True)
    except GuestError as exc:
        _assert(exc.status == 1, f"Expected CRC rejection, got {exc.status}")
    else:
        raise RuntimeError("Guest accepted a corrupted CRC")
    wire.ping()


def run_gate(manager, name, root, *, boot_timeout=15, compiler_timeout=30):
    disk = manager.generation(name)
    fingerprint = manager.sha(disk)
    journal = Journal(root)
    nonce = secrets.token_bytes(32)
    with manager.disposable(disk, "gate") as trial:
        with Vm(trial, trial.parent / "first-qemu.log") as vm:
            wire = Session(vm.serial)
            try:
                boot_ms = ready(vm, wire, boot_timeout)
                memory = wire.memory()
                _assert(memory[0] > 0 and memory[1] > 0, f"Invalid live system metrics: {memory}")
                journal.observation(vm.qmp, f"{name}_cold_boot", f"{name} · İlk soğuk açılış",
                                    f"PID {vm.process.pid}. İlk doğrulanmış PONG {boot_ms} ms.")
                _assert(wire.execute(MEM_TEST) == b"ALLOC=522240\n", "Guest JIT/heap check failed")
                wire.write(NONCE_PATH, nonce)
                _assert(wire.read(NONCE_PATH) == nonce, "Guest nonce readback differs")
                _crc_negative(wire)
                compiler = wire.execute(COMPILER_TEST, timeout=compiler_timeout)
                _assert(b"COMPILER=0 SIZE=" in compiler and b" VALID=1\n" in compiler,
                        f"Compiler self-build failed: {compiler[-400:]!r}")
                journal.observation(vm.qmp, f"{name}_compiler", f"{name} · HolyC derleyici doğrulaması",
                                    f"```text\n{compiler.decode('ascii', errors='replace').strip()}\n```")
            except Exception as exc:
                autopsy(root, vm, wire, f"{name}_first_boot", exc)
                raise
        _assert(vm.process.poll() is not None, "First QEMU PID remains alive")
        with Vm(trial, trial.parent / "second-qemu.log") as vm:
            wire = Session(vm.serial)
            try:
                second_ms = ready(vm, wire, boot_timeout)
                _assert(wire.read(NONCE_PATH) == nonce, "Cold-reboot persistence check failed")
                fitness = benchmark(wire, boot_ms, memory)
                journal.observation(vm.qmp, f"{name}_fitness", f"{name} · Kalıcılık ve fitness",
                                    f"Yeni PID {vm.process.pid} ile ikinci soğuk açılış {second_ms} ms. "
                                    f"Disk nonce değeri birebir eşleşti.\n\n"
                                    f"```json\n{json.dumps(fitness, indent=2)}\n```")
            except Exception as exc:
                autopsy(root, vm, wire, f"{name}_second_boot", exc)
                raise
    _assert(fingerprint == manager.sha(disk), "Validation changed the candidate disk")
    return {"disk_sha256": fingerprint, "fitness": fitness}
