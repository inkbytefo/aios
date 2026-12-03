"""Exercise the watchdog with an isolated guest hang and CPU triple fault."""

from .gate import _assert, ready
from .journal import Journal, autopsy
from .protocol import GuestError, Session, WireError
from .vm_runtime import Vm


FAULTS = {
    "infinite_loop": "while (TRUE) {}",
    "triple_fault": (
        "U0 ThFault(){asm { CLI; XOR RAX,RAX; PUSH RAX; PUSH RAX;"
        " LIDT U64 [RSP]; MOV RAX,0x0000800000000000; MOV U8 [RAX],1; }} ThFault;"
    ),
}
MARKER = "C:/Tmp/ThChaos.BIN"


def confirm_recovery(manager, root, name, label):
    base = manager.verified_disk(name)
    with manager.disposable(base, "rollback") as disk:
        with Vm(disk, disk.parent / "rollback.log") as vm:
            wire = Session(vm.serial)
            boot_ms = ready(vm, wire, 15)
            _assert(wire.execute('"RECOVERED=%d\\n",6*7;') == b"RECOVERED=42\n",
                    "JIT failed on recovered generation")
            Journal(root).observation(vm.qmp, f"rollback_{label}", f"Kurtarma · {label}",
                                      f"{name} yeni PID {vm.process.pid} ile {boot_ms} ms içinde "
                                      "PONG ve JIT çıktısı verdi.")


def exercise(manager, root, name):
    base = manager.verified_disk(name)
    fingerprint = manager.sha(base)
    journal = Journal(root)
    reports = {}
    for label, source in FAULTS.items():
        journal.note(f"Kaos testi · {label}",
                     f"{name} üzerinden geçici bir overlay açıyorum. "
                     "COM1 watchdog süresi 2 saniye.")
        with manager.disposable(base, label) as disk:
            with Vm(disk, disk.parent / "crash.log") as vm:
                wire = Session(vm.serial)
                ready(vm, wire, 15)
                wire.write(MARKER, label.encode())
                wire.execute(f'"CHAOS {label}\\n";')
                try:
                    wire.execute(source, timeout=2)
                except GuestError:
                    raise
                except (TimeoutError, WireError) as exc:
                    report = autopsy(root, vm, wire, label, f"COM1 watchdog: {exc}")
                    reports[label] = report.relative_to(root).as_posix()
                else:
                    raise RuntimeError(f"Fault {label} returned normally")
                if label == "triple_fault":
                    _assert(any(event["event"] in {"RESET", "SHUTDOWN"} for event in vm.qmp.events),
                            "QEMU did not report CPU reset or shutdown")
        _assert(not disk.exists(), "Faulted overlay remains")
        with manager.disposable(base, "recovery") as healed:
            with Vm(healed, healed.parent / "recovery.log") as vm:
                wire = Session(vm.serial)
                boot_ms = ready(vm, wire, 15)
                try:
                    wire.read(MARKER)
                except GuestError as exc:
                    _assert(exc.status == 3, "Unexpected marker lookup status")
                else:
                    raise RuntimeError("Discarded fault marker survived a rollback")
                _assert(wire.execute('"RECOVERED=%d\\n",6*7;') == b"RECOVERED=42\n",
                        "JIT failed on recovered generation")
                journal.observation(vm.qmp, f"recovered_{label}", f"Kurtarma · {label}",
                                    f"Bozuk katman atıldı. {name} üzerinden yeni PID {vm.process.pid} "
                                    f"{boot_ms} ms içinde PONG ve geçerli JIT çıktısı verdi.")
    _assert(manager.sha(base) == fingerprint, "Golden disk changed during chaos")
    return reports
