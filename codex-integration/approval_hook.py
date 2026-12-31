"""Install or remove only StackChan's notification-only Codex permission hook."""
import argparse
import json
import os
from pathlib import Path
import shlex
import tempfile

MARKER = Path(__file__).resolve().parent / ".cache" / "approval-request"


def configure(path, action, marker=MARKER):
    if path.is_symlink():
        raise ValueError("请手工合并符号链接中的 hooks.json")
    old = path.read_bytes() if path.exists() else None
    config = json.loads(old) if old is not None else {}
    hooks = config.setdefault("hooks", {})
    entries = hooks.setdefault("PermissionRequest", [])
    # No stdin consumption, stdout, decision or command interpolation.
    entry = {"hooks": [{"type": "command", "timeout": 2,
                        "command": "/usr/bin/touch " + shlex.quote(str(marker))}]}
    if action == "install":
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if entry in entries:
            return
        entries.append(entry)
    else:
        if entry not in entries:
            return
        entries.remove(entry)
        if not entries:
            del hooks["PermissionRequest"]
    if (path.read_bytes() if path.exists() else None) != old:
        raise RuntimeError("hooks.json 已改变，请重试")
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(f.name, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall"])
    args = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    configure(home / "hooks.json", args.action)
    print(args.action, "PermissionRequest", home / "hooks.json")
    if args.action == "install":
        print("在 Codex /hooks 中审阅并信任这条 touch 命令后生效。")
