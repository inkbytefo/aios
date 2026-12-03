"""Reproducible transformations applied to writable guest generations."""

from . import ROOT
from .bootstrap import DAEMON, HOME
from .gate import ready
from .journal import Journal, autopsy
from .protocol import Session
from .recovery import confirm_recovery
from .vm_runtime import Vm


DASHBOARD = "C:/Home/Dashboard.HC"


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise RuntimeError(f"Expected one guest source match for {before!r}")
    return source.replace(before, after)


def _install(com, path, data):
    com.write(path, data, timeout=45)
    if com.read(path, timeout=45) != data:
        raise RuntimeError(f"Guest source readback failed: {path}")


def _guest(name, filename):
    return (ROOT / "guest" / name / filename).read_bytes()


def _dashboard(com):
    source = com.read("C:/StartOS.HC.Z")
    for line in (b'sys_winmgr_task=Spawn(&WinMgrTask,NULL,"Window Mgr");',
                 b'WallPaperInit;'):
        source = replace_once(source, line, b"")
    _install(com, "C:/StartOS.HC.Z", source)

    daemon = com.read(DAEMON)
    daemon = replace_once(daemon, b"CTask *th_capture;", b"""CTask *th_capture;
U0 (*th_idle)()=NULL;
I64 th_requests=0,th_crc_errors=0,th_last_status=0;""")
    daemon = replace_once(daemon, b"""  while (!(InU8(TH_UART+5)&1))
    Yield;""", b"""  while (!(InU8(TH_UART+5)&1)) {
    if (th_idle)
      (*th_idle)();
    Yield;
  }""")
    daemon = replace_once(daemon, b"  header[0]='T';", b"  th_last_status=status;\n  header[0]='T';")
    daemon = replace_once(daemon, b"    if (crc!=*(header+5)(U32 *))\n      ThReply(TH_BAD_CRC);",
                          b"""    th_requests++;
    if (crc!=*(header+5)(U32 *)) {
      th_crc_errors++;
      ThReply(TH_BAD_CRC);
    }""")
    _install(com, DAEMON, daemon)
    _install(com, DASHBOARD, _guest("gen_002", "Dashboard.HC"))
    _install(com, HOME, _guest("gen_002", "HomeSys.HC"))


def _batch(com):
    daemon = com.read(DAEMON)
    start = daemon.index(b"U0 ThExecute(")
    end = daemon.index(b"U0 ThDispatch(", start)
    daemon = (daemon[:start] + _guest("gen_003", "Capture.HC") +
              _guest("gen_003", "Batch.HC") + b"\n" + daemon[end:])
    anchor = b"    default:\n      ThReply(TH_BAD_REQUEST);"
    daemon = replace_once(daemon, anchor, b"""    case 6:
      ThBatch(p,n);
      break;
""" + anchor)
    _install(com, DAEMON, daemon)
    dashboard = replace_once(com.read(DASHBOARD), b"GEN 002", b"GEN 003")
    _install(com, DASHBOARD, dashboard)


def _kernel(com):
    cfg_path = "C:/Kernel/KCfg.HC.Z"
    kernel_path = "C:/Kernel/KMain.HC.Z"
    config = com.read(cfg_path)
    start = config.index(b"CKCfg *KCfgNew()")
    end = config.index(b"U0 KCfgDel(", start)
    _install(com, cfg_path, config[:start] + _guest("gen_004", "KernelConfig.HC") +
             b"\n" + config[end:])
    _install(com, kernel_path, _guest("gen_004", "KernelBudget.HC") +
             b"\n" + com.read(kernel_path))

    dashboard = replace_once(com.read(DASHBOARD), b"GEN 003", b"GEN 004")
    dashboard = replace_once(dashboard, b"    th_canvas=DCNew(GR_WIDTH,GR_HEIGHT);",
                             b"    GrSetUpTables;\n    th_canvas=DCNew(GR_WIDTH,GR_HEIGHT);")
    _install(com, DASHBOARD, dashboard)
    daemon = b"extern I64 ThKernelCacheBudget();\n" + com.read(DAEMON)
    daemon = replace_once(daemon, b"""  if (th_capture==Fs && ch)
    ThStdoutByte(ch);
  return FALSE;""", b"""  if (th_capture!=Fs)
    return FALSE;
  if (ch)
    ThStdoutByte(ch);
  return TRUE;""")
    daemon = replace_once(daemon, b"""  if (th_capture==Fs)
    while (*p)
      ThStdoutByte(*p++);
  return FALSE;""", b"""  if (th_capture!=Fs)
    return FALSE;
  while (*p)
    ThStdoutByte(*p++);
  return TRUE;""")
    _install(com, DAEMON, daemon)

    before = com.execute('I64 n;U8 *p=FileRead("C:/Kernel.BIN.C",&n);'
                         'if(p){"KERNEL=%d:%08X\\n",n,~ThCrcUpdate(0xFFFFFFFF,p,n)(U32);Free(p);}')
    log = com.execute("BootHDIns('C');", timeout=90)
    after = com.execute('I64 n;U8 *p=FileRead("C:/Kernel.BIN.C",&n);'
                        'if(p){"KERNEL=%d:%08X\\n",n,~ThCrcUpdate(0xFFFFFFFF,p,n)(U32);Free(p);}')
    if (b"Modifying partition boot record." not in log or not after.startswith(b"KERNEL=")
            or before == after or log.count(b"Errs:0") < 2):
        raise RuntimeError(f"BootHDIns failed: before={before!r} after={after!r} log={log[-1200:]!r}")
    return (log + b"\nPrevious " + before + b"New " + after).decode("ascii", errors="replace")


def _tools(com):
    daemon = com.read(DAEMON)
    anchor = b"U0 ThDispatch(U8 cmd,U8 *p,I64 n)"
    daemon = replace_once(daemon, anchor, _guest("gen_005", "Tools.HC") + b"\n" + anchor)
    daemon = replace_once(daemon, b"  ThUartInit;\n  ThSend",
                          b"  ThUartInit;\n  ThToolsInit;\n  ThSend")
    anchor = b"    default:\n      ThReply(TH_BAD_REQUEST);"
    daemon = replace_once(daemon, anchor, b"""    case 7:
      ThCallTool(p,n);
      break;
    case 8:
      if (n)
        ThReply(TH_BAD_REQUEST);
      else
        ThListTools;
      break;
""" + anchor)
    _install(com, DAEMON, daemon)
    dashboard = replace_once(com.read(DASHBOARD), b"GEN 004", b"GEN 005")
    dashboard = replace_once(dashboard, b'"%d tasks   %5.1f s uptime   HolyC JIT",ThTaskCount,tS',
                             b'"%d tasks   %d tools   %5.1f s uptime",ThTaskCount,th_tool_count,tS')
    _install(com, DASHBOARD, dashboard)


STEPS = {
    "gen_001": (
        "İki kullanıcı oturumu ve otomatik tamamlama sözlüğü çıkarılacak.",
        lambda com: _install(com, HOME, _guest("gen_001", "HomeSys.HC")),
        lambda before, after: after["active_task_count"] < before["active_task_count"],
    ),
    "gen_002": (
        "Pencere yöneticisi ve duvar kâğıdı kaldırılacak. Daemon VGA telemetrisini kendi boşta döngüsünde çizecek.",
        _dashboard,
        lambda before, after: after["active_task_count"] < before["active_task_count"],
    ),
    "gen_003": (
        "Bir çerçevede 128 bağımsız HolyC JIT bloğuna izin vererek 100 bloklu iş yükünde seri round trip sayısını azaltacağım.",
        _batch,
        lambda before, after: after["jit_loop_ms"] < before["jit_loop_ms"] * 0.85,
    ),
    "gen_004": (
        "Çekirdeğe sorgulanabilen 8 MiB disk önbelleği bütçesi eklenecek. BootHDIns ile disk önyükleme kaydı yenilenecek.",
        _kernel,
        lambda before, after: after["free_ram_bytes"] - before["free_ram_bytes"] >= 64 * 1024**2,
    ),
    "gen_005": (
        "Adla çağrılan canlı araç kayıt defteri, derlemesiz çağrı başına gecikmeyi düşürecek.",
        _tools,
        lambda before, after: after["native_tool_ms"] < after["jit_tool_ms"] * 0.85,
    ),
}


def evolve(manager, name):
    from .gate import run_gate

    hypothesis, change, improved = STEPS[name]
    journal = Journal(ROOT)
    journal.note(f"{name} · Hipotez", hypothesis)
    parent = manager.current()
    base = manager.status()["generations"][parent]["fitness"]
    disk = manager.branch(name)
    try:
        with Vm(disk, manager.state / f"{name}-apply.log", ram=512) as vm:
            com = Session(vm.serial)
            try:
                ready(vm, com, 15)
                output = change(com)
            except Exception as exc:
                autopsy(ROOT, vm, com, f"{name}_apply", exc)
                raise
            if output:
                journal.observation(vm.qmp, f"{name}_boothdins", "BootHDIns · Sistem derlemesi",
                                    f"```text\n{output.strip()}\n```")
        result = run_gate(manager, name, ROOT)
        if name == "gen_004":
            with manager.disposable(disk, "kernel-proof") as proof:
                with Vm(proof, proof.parent / "kernel.log", ram=512) as vm:
                    com = Session(vm.serial)
                    ready(vm, com, 15)
                    value = com.execute('"CACHE_BUDGET=%d\\n",ThKernelCacheBudget();')
                    if value != b"CACHE_BUDGET=8388608\n":
                        raise RuntimeError(f"Cold boot did not expose rebuilt kernel symbol: {value!r}")
                    journal.observation(vm.qmp, "gen_004_kernel_symbol", "gen_004 · Çekirdek sembolü",
                                        "Yeni QEMU süreci, çekirdeğin ThKernelCacheBudget sembolünden 8.388.608 bayt okudu.")
        if not improved(base, result["fitness"]):
            raise RuntimeError("Candidate did not improve its hypothesis metric")
    except Exception:
        manager.discard(name)
        journal.note(f"{name} · Reddedildi", f"Overlay atıldı. Sağlıklı nesil {parent}.")
        confirm_recovery(manager, ROOT, parent, name)
        raise
    manager.promote(name, result)
    journal.note(f"{name} · Terfi", f"{parent} üzerinden doğrulanmış qcow2. SHA-256 `{result['disk_sha256']}`.")
    return result
