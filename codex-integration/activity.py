"""Bridge Codex activity labels to the CoreS3. Also usable as a Codex hook."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

STATUS = Path(__file__).resolve().parent / ".cache" / "desktop-status"
PHASES = {"THINK", "RUN", "EDIT", "DONE", "STOP"}


def hook_phase(event):
    name = event.get("hook_event_name")
    if name == "PreToolUse":
        return {"apply_patch": "EDIT", "Edit": "EDIT", "Write": "EDIT",
                "Bash": "RUN"}.get(event.get("tool_name"), "THINK")
    return {"UserPromptSubmit": "THINK", "PostToolUse": "THINK",
            "Stop": "DONE", "Interrupt": "STOP"}.get(name)


def desktop_phase():
    try:
        with STATUS.open() as status:
            age = time.time() - os.fstat(status.fileno()).st_mtime
            phase = status.read(8)
            if phase in PHASES and age < (4 if phase in {"DONE", "STOP"} else 180):
                return phase
    except (OSError, UnicodeError):
        pass
    return "IDLE"


def write_status(phase):
    STATUS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=STATUS.parent, delete=False) as out:
        out.write(phase)
    os.replace(out.name, STATUS)


if __name__ == "__main__":
    # A desktop hook must never block a user's Codex command on a pet error.
    try:
        phase = hook_phase(json.load(sys.stdin))
        if phase:
            write_status(phase)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
