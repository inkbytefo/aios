"""Command line entry point for TempleHarness."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys

from . import ROOT
from .bootstrap import provision
from .evolution import STEPS, evolve
from .gate import ready, run_gate
from .generation_manager import Generations, PHASE3_NAMES
from .journal import Journal
from .phase3 import evolve_runtime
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


def _writable_candidate(manager, name):
    disk = manager.generation(name)
    parent = manager.required_parent(name)
    if not parent or manager.parent(disk) != parent or disk.stat().st_mode & 0o222 == 0:
        raise RuntimeError("Operation requires a writable candidate of the healthy generation")
    manager.verified_disk(parent)
    return disk


def _operate(manager, args):
    base = manager.generation(args.gen)
    if args.command in {"tool-register", "tool-remove"}:
        layer = nullcontext(_writable_candidate(manager, args.gen))
        log = manager.state / f"{args.gen}-{args.command}.log"
    else:
        layer = manager.disposable(base, "session")
        log = None
    with layer as disk:
        with Vm(disk, log or disk.parent / "qemu.log", ram=args.ram or 2048) as vm:
            wire = Session(vm.serial)
            ready(vm, wire, 15)
            if args.command == "exec":
                sys.stdout.buffer.write(wire.execute(args.source, timeout_ms=args.timeout_ms))
            elif args.command == "read":
                sys.stdout.buffer.write(wire.read(args.guest_path))
            elif args.command in {"tool", "tool-call"}:
                _print(wire.call_tool(args.name))
            elif args.command in {"tools", "tool-list"}:
                _print(wire.list_tools())
            elif args.command == "tool-register":
                wire.register_tool(args.name, args.source.read_bytes())
                _print({"registered": args.name.upper()})
            elif args.command == "tool-remove":
                wire.remove_tool(args.name)
                _print({"removed": args.name.upper()})
            elif args.command == "batch":
                sys.stdout.buffer.write(wire.execute_batch(args.source))
            elif args.command == "mem":
                stats = wire.memory_info()
                _print({"free_ram_bytes": stats["contiguous_free_bytes"], **stats})
            elif args.command == "generate":
                _print(wire.generate(args.prompt, args.max_tokens, args.temperature))
            elif args.command == "state-dump":
                _print(wire.state_dump())
            elif args.command in {"arena-info", "arena-reset"}:
                _print(wire.arena(reset=args.command == "arena-reset"))


def _apply(manager, args):
    disk = _writable_candidate(manager, args.gen)
    with Vm(disk, manager.state / f"{args.gen}.log", ram=args.ram or 2048) as vm:
        wire = Session(vm.serial)
        ready(vm, wire, 15)
        for name, path in args.file:
            data = Path(path).read_bytes()
            wire.write(name, data, timeout=45)
            if wire.read(name, timeout=45) != data:
                raise RuntimeError(f"Guest readback mismatched: {name}")
        if args.source:
            sys.stdout.buffer.write(wire.execute(args.source, timeout=90))


def _ram(value):
    mib = int(value)
    if not 64 <= mib <= 2048:
        raise argparse.ArgumentTypeError("expected a RAM size from 64 to 2048 MiB")
    return mib


def _arena_size(value):
    mib = int(value)
    if not 1 <= mib <= 256:
        raise argparse.ArgumentTypeError("expected an arena size from 1 to 256 MiB")
    return mib


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=ROOT / "state")
    parser.add_argument("--ram", type=_ram, metavar="MIB", help="QEMU RAM in MiB (default 2048)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    setup = commands.add_parser("setup")
    setup.add_argument("stock_qcow2", type=Path)
    model = commands.add_parser("evolve-model")
    model.add_argument("model", type=Path)
    for name in ("branch", "verify", "promote", "discard", "chaos", "mem", "exec", "read",
                 "apply", "evolve", "tool", "tools", "batch", "state-dump",
                 "tool-register", "tool-list", "tool-call", "tool-remove", "arena-info", "arena-reset", "generate"):
        command = commands.add_parser(name)
        command.add_argument("gen", choices=(*STEPS, *PHASE3_NAMES) if name == "evolve" else None)
        if name in {"tool", "tool-call", "tool-register", "tool-remove"}:
            command.add_argument("name")
            if name == "tool-register":
                command.add_argument("source", type=Path)
        elif name == "generate":
            command.add_argument("prompt")
            command.add_argument("--max-tokens", type=int, default=32)
            command.add_argument("--temperature", type=float, default=0)
        elif name in {"verify", "promote"}:
            command.add_argument("--model", type=Path, help="THLM1 package for the gen_010 token gate")
        elif name == "evolve":
            command.add_argument("--arena-mib", type=_arena_size, default=16)
        elif name == "batch":
            command.add_argument("source", nargs="+")
        elif name == "exec":
            command.add_argument("source")
            command.add_argument("--timeout-ms", type=int)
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
            elif args.command == "evolve-model":
                from .phase4 import evolve_model
                _print(evolve_model(manager, args.model))
            elif args.command == "status":
                _print(manager.status())
            elif args.command == "branch":
                print(manager.branch(args.gen, parent=manager.required_parent(args.gen)))
            elif args.command == "discard":
                manager.discard(args.gen)
            elif args.command == "chaos":
                _print(exercise(manager, ROOT, args.gen))
            elif args.command in {"verify", "promote"}:
                parent = manager.current()
                if args.command == "promote":
                    _writable_candidate(manager, args.gen)
                    if args.gen in PHASE3_NAMES and args.ram not in (None, 2048):
                        raise ValueError("Phase 3 promotion requires the 2048 MiB profile")
                model_reference = None
                if args.gen == "gen_010":
                    from .minilm import Model
                    if not args.model:
                        raise ValueError("Use --model with the packed THLM1 file for gen_010")
                    model_reference = Model(args.model)
                try:
                    result = run_gate(manager, args.gen, ROOT, ram=args.ram, model_reference=model_reference)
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
                if args.gen in PHASE3_NAMES:
                    if args.ram not in (None, 2048):
                        raise ValueError("Phase 3 promotion requires the 2048 MiB profile")
                    _print(evolve_runtime(manager, args.gen, arena_mib=args.arena_mib))
                else:
                    _print(evolve(manager, args.gen))
            else:
                _operate(manager, args)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"templeharness: {exc}\n")


if __name__ == "__main__":
    main()
