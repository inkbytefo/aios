"""Record experiments and original QMP screenshots as they happen."""

from datetime import datetime
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .vision import capture


class Journal:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / "JOURNAL.md"
        self.screens = self.root / "screenshots"

    def note(self, title, body, screenshot=None):
        now = datetime.now(ZoneInfo("Europe/Istanbul")).strftime("%Y-%m-%d · %H:%M TRT")
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(f"\n## {now} · {title}\n\n{body.rstrip()}\n")
            if screenshot:
                relative = Path(screenshot).relative_to(self.root).as_posix()
                stream.write(f"\n![{title}]({relative})\n")

    def screen(self, qmp, slug):
        last = max((int(path.name.split("_")[0]) for path in self.screens.glob("[0-9]*_*.png")),
                   default=0)
        return capture(qmp, self.screens / f"{last+1:03d}_{slug}.png")

    def observation(self, qmp, slug, title, body):
        image = self.screen(qmp, slug)
        self.note(title, body, image)
        return image


def autopsy(root, vm, session, label, reason):
    journal = Journal(root)
    label = re.sub(r"[^a-z0-9_]+", "_", label.lower()).strip("_")
    target = Path(root) / "autopsies" / label
    suffix = 1
    while target.exists():
        suffix += 1
        target = Path(root) / "autopsies" / f"{label}_{suffix}"
    target.mkdir(parents=True)
    errors = []
    try:
        status = vm.qmp.execute("query-status")
        if status["running"]:
            vm.qmp.execute("stop")
    except Exception as exc:
        status = None
        errors.append(f"Stop/query-status: {exc}")
    try:
        registers = "\n".join(line.rstrip() for line in vm.qmp.registers().splitlines())
        (target / "registers.txt").write_text(registers + "\n", encoding="utf-8")
    except Exception as exc:
        errors.append(f"QMP registers: {exc}")
    try:
        image = journal.screen(vm.qmp, f"autopsy_{target.name}")
        (target / "screen.png").write_bytes(image.read_bytes())
    except Exception as exc:
        image = None
        errors.append(f"QMP screendump: {exc}")
    (target / "com1.bin").write_bytes(session.recent)
    preview = "\n".join(run.decode("ascii")
                        for run in re.findall(rb"[\x20-\x7e]{2,}", session.recent))
    (target / "com1.txt").write_text(preview + "\n", encoding="utf-8")
    (target / "event.json").write_text(json.dumps({
        "reason": str(reason), "qmp_status": status, "qmp_events": list(vm.qmp.events),
        "capture_errors": errors,
    }, indent=2) + "\n", encoding="utf-8")
    journal.note(f"Otopsi · {target.name}",
                 f"{reason}\n\n[Adli kayıt]({target.relative_to(root).as_posix()}/event.json)",
                 image)
    return target
