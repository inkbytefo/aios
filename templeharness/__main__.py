"""Command line entry point for TempleHarness."""

import argparse
import json
from pathlib import Path
import sys

from . import ROOT
from .bootstrap import provision
from .evolution import STEPS, evolve
from .gate import ready, run_gate
from .generation_manager import Generations
from .journal import Journal
from .protocol import Session
from .recovery import confirm_recovery, exercise
from .vm_runtime import Vm


def _print(value):
    print(json.dumps(value, indent=2))


def _setup(manager, source):
    stock = Path(source).resolve(strict=True)
    destination = manager.generation("gen_000")
    if destination.exists():
        raise FileExistsError(destination)
    journal = Journal(ROOT)
    journal.note("Altın imaj kurulumu", "Kurulu TempleOS diski üzerinden daemon içeren kurulum katmanı açılıyor.")
    with manager.disposable(stock, "provision") as layer:
        provision(layer, manager.img)
        manager.tool("convert", "-c", "-f", "qcow2", "-O", "qcow2", layer, destination)
    try:
        result = run_gate(manager, "gen_000", ROOT)
        manager.promote("gen_000", result)
    except Exception:
        manager.discard("gen_000")
        raise
    journal.note("gen_000 · Altın imaj", f"Doğrulanmış bağımsız qcow2 salt okunur. SHA-256 `{result['disk_sha256']}`.")
    return result


def _operate(manager, args):
    base = manager.generation(args.gen)
    with manager.disposable(base, "session") as disk:
        with Vm(disk, disk.parent / "qemu.log") as vm:
            wire = Session(vm.serial)
            ready(vm, wire, 15)
            if args.command == "exec":
                sys.stdout.buffer.write(wire.execute(args.source))
            elif args.command == "read":
                sys.stdout.buffer.write(wire.read(args.guest_path))
            elif args.command == "tool":
                _print(wire.call_tool(args.name))
            elif args.command == "tools":
                _print(wire.list_tools())
            elif args.command == "batch":
                sys.stdout.buffer.write(wire.execute_batch(args.source))
            elif args.command == "mem":
                ram, tasks = wire.memory()
                _print({"free_ram_bytes": ram, "active_task_count": tasks})


def _apply(manager, args):
    disk = manager.generation(args.gen)
    if manager.parent(disk) != manager.current() or disk.stat().st_mode & 0o222 == 0:
        raise RuntimeError("Apply requires a writable candidate of the current generation")
    with Vm(disk, manager.state / f"{args.gen}.log") as vm:
        wire = Session(vm.serial)
        ready(vm, wire, 15)
        for name, path in args.file:
            data = Path(path).read_bytes()
            wire.write(name, data, timeout=45)
            if wire.read(name, timeout=45) != data:
                raise RuntimeError(f"Guest readback mismatched: {name}")
        if args.source:
            sys.stdout.buffer.write(wire.execute(args.source, timeout=90))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=ROOT / "state")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    setup = commands.add_parser("setup")
    setup.add_argument("stock_qcow2", type=Path)
    for name in ("branch", "verify", "promote", "discard", "chaos", "mem", "exec", "read",
                 "apply", "evolve", "tool", "tools", "batch"):
        command = commands.add_parser(name)
        command.add_argument("gen", choices=STEPS if name == "evolve" else None)
        if name == "tool":
            command.add_argument("name")
        elif name == "batch":
            command.add_argument("source", nargs="+")
        elif name == "exec":
            command.add_argument("source")
        elif name == "read":
            command.add_argument("guest_path")
        elif name == "apply":
            command.add_argument("--file", nargs=2, action="append", metavar=("GUEST_PATH", "LOCAL_PATH"),
                                 default=[])
            command.add_argument("--source")
    args = parser.parse_args(argv)
    manager = Generations(args.state)
    try:
        with manager.locked():
            if args.command == "setup":
                _print(_setup(manager, args.stock_qcow2))
            elif args.command == "status":
                _print(manager.status())
            elif args.command == "branch":
                print(manager.branch(args.gen))
            elif args.command == "discard":
                manager.discard(args.gen)
            elif args.command == "chaos":
                _print(exercise(manager, ROOT, args.gen))
            elif args.command in {"verify", "promote"}:
                parent = manager.current()
                if args.command == "promote":
                    disk = manager.generation(args.gen)
                    if not parent or manager.parent(disk) != parent or disk.stat().st_mode & 0o222 == 0:
                        raise RuntimeError("Promotion requires a writable child of the active generation")
                try:
                    result = run_gate(manager, args.gen, ROOT)
                except Exception:
                    if args.command == "promote":
                        manager.discard(args.gen)
                        Journal(ROOT).note(f"{args.gen} · Reddedildi",
                                           f"Bozuk overlay atıldı. Sağlıklı nesil {parent}.")
                        confirm_recovery(manager, ROOT, parent, args.gen)
                    raise
                if args.command == "promote":
                    manager.promote(args.gen, result)
                    Journal(ROOT).note(f"{args.gen} · Terfi", f"SHA-256 `{result['disk_sha256']}`.")
                _print(result)
            elif args.command == "apply":
                _apply(manager, args)
            elif args.command == "evolve":
                _print(evolve(manager, args.gen))
            else:
                _operate(manager, args)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"templeharness: {exc}\n")


if __name__ == "__main__":
    main()
