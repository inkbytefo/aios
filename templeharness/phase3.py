"""Guest transformations for the four runtime generations based on gen_005."""

from . import ROOT
from .bootstrap import DAEMON
from .evolution import DASHBOARD, _install, replace_once
from .gate import ready, run_gate
from .generation_manager import PHASE3_BASE
from .journal import Journal, autopsy
from .protocol import Session
from .recovery import confirm_recovery
from .runtime_gate import snapshot
from .vm_runtime import Vm


NOTES = {
    "gen_006": "2 GiB profili ve ortak MEM/VGA sayfa havuzu muhasebesi. Snapshot süreleri iki profilde ölçülecek.",
    "gen_007": "EXEC, daemon'un izlediği bir HolyC işçi görevinde çalışacak. Süre aşımında yalnızca işçi sonlandırılacak.",
    "gen_008": "HolyC istisnası COM1 üzerinden sayısal kod ve sembollü çağrı izi döndürecek. STATE_DUMP ve VGA ortak sayaçları kullanacak.",
    "gen_009": "Derlenmiş araçlar diskten yeniden yüklenecek. Sabit boyutlu arena tahsisleri sabit zamanda sıfırlanabilecek.",
}


def _source(gen, filename):
    return (ROOT / "guest" / f"gen_{gen:03d}" / filename).read_bytes() + b"\n"


def _dispatch(daemon, opcode, body):
    anchor = b"    default:\n      ThReply(TH_BAD_REQUEST);"
    return replace_once(daemon, anchor, f"    case {opcode}:\n".encode() + body +
                        b"      break;\n" + anchor)


def _memory(daemon, dashboard):
    daemon = replace_once(daemon, b"U0 ThCaptureStart()", _source(6, "Memory.HC") +
                          b"U0 ThCaptureStart()")
    daemon = replace_once(daemon, b"I64 size, stats[2];", b"I64 size, stats[4], pool[3];")
    daemon = replace_once(daemon,
                          b"      stats[0]=MaxI64(ThLargestRun(sys_code_bp),ThLargestRun(sys_data_bp));",
                          b"      ThPoolStats(pool);\n      stats[0]=pool[1];\n"
                          b"      stats[2]=pool[0];\n      stats[3]=pool[2];")
    start = dashboard.index(b"  free_bytes=MaxI64")
    end = dashboard.index(b"\n\n", start)
    dashboard = dashboard[:start] + b"  ThPoolStats(stats);" + dashboard[end:]
    dashboard = replace_once(dashboard, b"I64 free_bytes,total_bytes,width;", b"I64 stats[3],width;")
    dashboard = replace_once(dashboard, b"free_bytes>>20,total_bytes>>20", b"stats[1]>>20,stats[0]>>20")
    dashboard = replace_once(dashboard, b"if (total_bytes)", b"if (stats[0])")
    dashboard = replace_once(dashboard, b"544*free_bytes/total_bytes", b"ClampI64(544*stats[2]/stats[0],0,544)")
    return daemon, dashboard


def _worker(daemon, dashboard):
    start = daemon.index(b"U0 ThExecute(")
    end = daemon.index(b"// A batch", start)
    daemon = daemon[:start] + _source(7, "Worker.HC") + daemon[end:]
    daemon = _dispatch(daemon, 9, b"""      if (n<5 || StrLen(p+4)!=n-4 || !*(p(U32 *)) ||
          *(p(U32 *))>TH_EXEC_MAX_MS)
        ThReply(TH_BAD_REQUEST);
      else
        ThExecute(p+4,*(p(U32 *)));
""")
    dashboard = replace_once(dashboard, b'"%d tasks   %d tools   %5.1f s uptime",ThTaskCount,th_tool_count,tS',
                             b'"%d tasks   %d tools   %d recoveries",ThTaskCount,th_tool_count,th_recoveries')
    return daemon, dashboard


def _state(daemon, dashboard):
    daemon = replace_once(daemon, b"th_last_status=0;", b"th_last_status=0,th_last_error=0;")
    daemon = replace_once(daemon, b"  th_last_status=status;", b"  th_last_status=status;\n"
                          b"  if (status) th_last_error=status;")
    start = daemon.index(b"U8 ThEvaluate(")
    end = daemon.index(b"U0 ThCaptureReply(", start)
    daemon = daemon[:start] + _source(8, "Exception.HC") + daemon[end:]
    anchor = b"U0 ThDispatch(U8 cmd,U8 *p,I64 n)"
    daemon = replace_once(daemon, anchor, _source(8, "State.HC") + anchor)
    daemon = _dispatch(daemon, 10, b"      if (n) ThReply(TH_BAD_REQUEST);\n      else ThStateDump;\n")
    dashboard = replace_once(dashboard, b'"%d frames   %d CRC rejects   status %d"',
                             b'"%d frames   %d CRC rejects   last error %d"')
    dashboard = replace_once(dashboard, b"th_requests,th_crc_errors,th_last_status",
                             b"th_requests,th_crc_errors,th_last_error")
    dashboard = replace_once(dashboard, b"  dc->color=TH_DASH_LINE;",
                             b'  GrPrint(dc,48,388,"Uptime %5.1f s",tS);\n  dc->color=TH_DASH_LINE;')
    return daemon, dashboard


def _registry(daemon, dashboard, arena_mib):
    daemon = replace_once(daemon, b"I64 (*call)();\n};", b"I64 (*call)();\n  CHashTable *scope;\n  CTask *owner;\n};")
    daemon = replace_once(daemon, b"  th_tools[th_tool_count].call=call;",
                          b"  th_tools[th_tool_count].call=call;\n"
                          b"  if (Fs==th_worker) th_tools[th_tool_count].owner=Fs;")
    daemon = replace_once(daemon, b"U0 ThExecute(U8 *source",
                          b"extern U0 ThDropWorkerTools(CTask *worker);\n\n"
                          b"U0 ThExecute(U8 *source")
    daemon = replace_once(daemon, b"  if (Kill(th_worker))",
                          b"  ThDropWorkerTools(th_worker);\n  if (Kill(th_worker))")
    anchor = b"U0 ThDispatch(U8 cmd,U8 *p,I64 n)"
    arena = replace_once(_source(9, "Arena.HC"), b"#define TH_ARENA_MIB 16",
                         f"#define TH_ARENA_MIB {arena_mib}".encode())
    daemon = replace_once(daemon, anchor, _source(9, "Registry.HC") + arena + anchor)
    daemon = replace_once(daemon, b"  ThToolsInit;\n", b"  ThToolsInit;\n  ThLoadTools;\n"
                          b"  th_arena=MAllocAligned(th_arena_capacity,16);\n")
    daemon = _dispatch(daemon, 11, b"      ThPersistTool(p,n);\n")
    daemon = _dispatch(daemon, 12, b"      ThRemoveTool(p,n);\n")
    for opcode, reset in ((13, b"FALSE"), (14, b"TRUE")):
        daemon = _dispatch(daemon, opcode, b"      if (n) ThReply(TH_BAD_REQUEST);\n"
                            b"      else ThArenaInfo(" + reset + b");\n")
    dashboard = replace_once(dashboard, b'GrPrint(dc,32,440,"READY  /  COM1 0x3F8  /  CRC32  /  DISK BOOT");',
                             b'GrPrint(dc,32,440,"ARENA  %d / %d KiB   |   COM1 0x3F8",'
                             b'th_arena_used>>10,th_arena_capacity>>10);')
    return daemon, dashboard


def install(wire, generation, arena_mib):
    daemon, dashboard = wire.read(DAEMON), wire.read(DASHBOARD)
    daemon, dashboard = _memory(daemon, dashboard)
    if generation >= "gen_007":
        daemon, dashboard = _worker(daemon, dashboard)
    if generation >= "gen_008":
        daemon, dashboard = _state(daemon, dashboard)
    if generation >= "gen_009":
        daemon, dashboard = _registry(daemon, dashboard, arena_mib)
    daemon = f'U8 *th_generation_id="{generation}";\n'.encode() + daemon
    dashboard = replace_once(dashboard, b'"GEN 005"', f'"GEN {generation[-3:]}"'.encode())
    _install(wire, DAEMON, daemon)
    _install(wire, DASHBOARD, dashboard)


def evolve_runtime(manager, name, *, ram=2048, arena_mib=16):
    journal = Journal(ROOT)
    parent = manager.current()
    base = manager.verified_disk(manager.required_parent(name))
    journal.note(f"{name} · Hipotez", NOTES[name])
    baseline = None
    if name == "gen_006":
        with manager.disposable(base, "snapshot-512") as disk:
            with Vm(disk, disk.parent / "qemu.log", ram=512) as vm:
                wire = Session(vm.serial)
                try:
                    boot = ready(vm, wire, 15)
                    baseline = snapshot(vm, wire, journal, "gen_005_snapshot_512", boot, wire.memory_info())
                except Exception as exc:
                    autopsy(ROOT, vm, wire, "gen_005_snapshot_512", exc)
                    raise
    disk = manager.branch(name, parent=PHASE3_BASE)
    try:
        with Vm(disk, manager.state / f"{name}-apply.log", ram=ram) as vm:
            wire = Session(vm.serial)
            try:
                ready(vm, wire, 15)
                install(wire, name, arena_mib)
            except Exception as exc:
                autopsy(ROOT, vm, wire, f"{name}_apply", exc)
                raise
        result = run_gate(manager, name, ROOT, ram=ram,
                          expected_arena_bytes=arena_mib * 1024**2)
        if baseline:
            result["fitness"]["baseline_512m_snapshot"] = baseline
    except Exception:
        manager.discard(name)
        journal.note(f"{name} · Reddedildi", f"Overlay atıldı. Sağlıklı nesil {parent}.")
        confirm_recovery(manager, ROOT, parent, name)
        raise
    manager.promote(name, result)
    journal.note(f"{name} · Terfi", f"{PHASE3_BASE} üzerine salt okunur overlay. "
                 f"SHA-256 `{result['disk_sha256']}`.")
    return result
