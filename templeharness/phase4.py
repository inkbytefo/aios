"""Install the on-disk MiniLM runtime and validate its real output."""

from hashlib import sha256
import json
import time

from . import ROOT
from .bootstrap import DAEMON, edit_fat_overlay
from .evolution import DASHBOARD, _install, replace_once
from .gate import ready, run_gate
from .journal import Journal, autopsy
from .minilm import Model
from .phase3 import _dispatch
from .protocol import Session
from .recovery import confirm_recovery
from .vm_runtime import Vm

NAME = "gen_010"
PARENT = "gen_009"
MODEL_DISK_PATH = "/Home/Models/minilm.bin"
TOOL_SOURCE = b"I64 ToolMain(){return MlTool;}"

PROMPTS = (("Once upon a time", 32), ("One day, Lily", 24), ("", 12),
           ("Once upon a time", 84))


def _prepare(wire):
    daemon = wire.read(DAEMON)
    daemon = replace_once(daemon, b'"gen_009"', b'"gen_010"')
    daemon = replace_once(daemon, b"#define TH_OK 0", b"#define TH_OK 0\n#define TH_PROGRESS 8")
    daemon = replace_once(daemon, b"if (status) th_last_error=status;",
                          b"if (status && status!=TH_PROGRESS) th_last_error=status;")
    include = b"\n".join((ROOT / "guest" / file).read_bytes()
                         for file in ("ToolInvoke.HC", "MiniLM.HC"))
    anchor = b"U0 ThDispatch(U8 cmd,U8 *p,I64 n)"
    daemon = replace_once(daemon, anchor, include + b"\n" + anchor)
    daemon = _dispatch(daemon, 15, b"      ThInvokeTool(p,n);\n")
    dashboard = replace_once(wire.read(DASHBOARD), b'"GEN 009"', b'"GEN 010"')
    dashboard = replace_once(dashboard, b"  DCBlotColor4(", b"  MlPanel(dc);\n  DCBlotColor4(")
    _install(wire, DAEMON, daemon)
    _install(wire, DASHBOARD, dashboard)


def _install_model(manager, disk, path):
    data = path.read_bytes()

    def write(fs):
        fs.makedirs("/Home/Models", recreate=True)
        fs.writebytes(MODEL_DISK_PATH, data)
        if fs.readbytes(MODEL_DISK_PATH) != data:
            raise RuntimeError("FAT32 model readback differs")

    edit_fat_overlay(disk, manager.img, write)


def evolve_model(manager, path):
    if manager.current() != PARENT:
        raise RuntimeError(f"{NAME} requires {PARENT} as the current generation")
    model = Model(path)
    journal = Journal(ROOT)
    journal.note(f"{NAME} · Hipotez", "Diskteki THLM1 paketinden çalışan HolyC Transformer, "
                 "Python ile aynı greedy token kimliklerini üretmeli.")
    disk = manager.branch(NAME)
    try:
        with Vm(disk, manager.state / f"{NAME}-apply.log") as vm:
            wire = Session(vm.serial)
            try:
                ready(vm, wire, 15)
                _prepare(wire)
                journal.observation(vm.qmp, f"{NAME}_weights", "THLM1 · Ağırlık dönüşümü",
                                    f"Paket {path.stat().st_size} bayt. SHA-256 "
                                    f"`{sha256(path.read_bytes()).hexdigest()}`. "
                                    f"Mimari {model.config}. QMP karesi kurulumun gen_009 adımından.")
            except Exception as exc:
                autopsy(ROOT, vm, wire, f"{NAME}_apply", exc)
                raise
        _install_model(manager, disk, path)
        with Vm(disk, manager.state / f"{NAME}-register.log") as vm:
            wire = Session(vm.serial)
            try:
                ready(vm, wire, 15)
                wire.register_tool("LLM_GENERATE", TOOL_SOURCE)
                if "LLM_GENERATE" not in wire.list_tools():
                    raise RuntimeError("LLM_GENERATE registration missing")
                journal.observation(vm.qmp, f"{NAME}_registered", "MiniLM · Kalıcı araç kaydı",
                                    f"PID {vm.process.pid}. TOOL_REGISTER ile LLM_GENERATE kaydedildi.")
            except Exception as exc:
                autopsy(ROOT, vm, wire, f"{NAME}_register", exc)
                raise
        result = run_gate(manager, NAME, ROOT, model_reference=model)
    except Exception:
        manager.discard(NAME)
        journal.note(f"{NAME} · Reddedildi", f"Overlay atıldı. Sağlıklı nesil {PARENT}.")
        confirm_recovery(manager, ROOT, PARENT, NAME)
        raise
    manager.promote(NAME, result)
    journal.note(f"{NAME} · Terfi", f"{PARENT} üzerine salt okunur overlay. SHA-256 "
                 f"`{result['disk_sha256']}`.")
    return result


def verify_tokens(vm, wire, journal, model):
    if "LLM_GENERATE" not in wire.list_tools():
        raise RuntimeError("Cold boot did not reload LLM_GENERATE")
    reports = []
    for index, (prompt, count) in enumerate(PROMPTS):
        before = wire.arena()["used_bytes"]
        stream = []

        def progress(payload):
            stream.append(int(payload.strip().split(b"=", 1)[1]))
            if index == 0 and len(stream) == 8:
                journal.observation(vm.qmp, f"{NAME}_live_tokens", "MiniLM · Canlı token çıkışı",
                                    f"PID {vm.process.pid}. COM1 akışında sekizinci token, ID {stream[-1]}.")

        result = wire.generate(prompt, count, on_progress=progress)
        reference = model.generate(prompt, count)
        if (result["tokens"] != reference or stream != reference or
                result["prompt_tokens"] != model.encode(prompt) or result["count"] != len(reference) or
                result["text"] != prompt + model.decode(reference)):
            raise RuntimeError(f"HolyC and Python token mismatch for {prompt!r}: "
                               f"{result['tokens']} versus {reference}, text {result['text']!r}")
        if wire.arena()["used_bytes"] != before:
            raise RuntimeError("MiniLM did not release its arena allocation")
        reports.append({"prompt": prompt, "requested": count, **result})
        if index == 0:
            time.sleep(0.85)
            journal.observation(vm.qmp, f"{NAME}_minilm", "MiniLM · 640×480 kokpit",
                                f"PID {vm.process.pid}. Gerçek guest üretimi ve Python referansı birebir.\n\n"
                                f"```json\n{json.dumps(reports[0], indent=2)}\n```")
    journal.note("MiniLM · Python/HolyC token karşılaştırması",
                 f"```json\n{json.dumps(reports, indent=2)}\n```")
    return {"minilm_tokens_per_second": reports[0]["tokens_per_second"],
            "minilm_arena_bytes": reports[0]["arena_bytes"],
            "minilm_exact_tokens": sum(r["count"] for r in reports),
            "minilm_cases": reports}
