"""Manage this user's StackChan login agent on macOS."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

from bridge import ROOT, port_candidates, select_port
from providers import Settings

LABEL = "local.stackchan.bridge"
DOMAIN = f"gui/{os.getuid()}"
TARGET = f"{DOMAIN}/{LABEL}"
PLIST = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")
LOG = ROOT / ".cache" / "service.log"


def definition(identity, config, project, wake):
    args = [str(ROOT / ".venv/bin/python"), "-u", str(ROOT / "bridge.py"),
            "--device-id", identity, "--background"]
    path = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    if config:
        args += ["--config", str(config.resolve(strict=True))]
    if Settings(config).names["agent"] == "codex":
        cli = shutil.which("codex")
        if not cli:
            raise RuntimeError("未找到 codex 命令")
        path = str(Path(cli).absolute().parent) + ":" + path
        args += ["--project", str(project.resolve(strict=True))]
    if wake:
        args.append("--wake")
    return dict(Label=LABEL, ProgramArguments=args, WorkingDirectory=str(ROOT),
                EnvironmentVariables={"PATH": path}, RunAtLoad=True, KeepAlive=True,
                ThrottleInterval=10, StandardOutPath=str(LOG), StandardErrorPath="/dev/null")


def loaded():
    return subprocess.run(["launchctl", "print", TARGET], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def bootstrap():
    # bootout can return while the old process is still releasing the label.
    for attempt in range(5):
        result = subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST)],
                                stderr=subprocess.PIPE, text=True)
        if result.returncode == 0:
            return
        if "Bootstrap failed: 5:" not in result.stderr or attempt == 4:
            raise RuntimeError(result.stderr.strip() or "无法启动登录项")
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "start", "stop", "status", "uninstall"])
    parser.add_argument("--config", type=Path)
    parser.add_argument("--project", type=Path, default=ROOT.parent)
    parser.add_argument("--port")
    parser.add_argument("--wake", action="store_true")
    parser.add_argument("--no-follow-up", action="store_true")
    parser.add_argument("--alerts", action="store_true")
    parser.add_argument("--wifi", action="store_true")
    opts = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0:
        parser.error("请在 Mac 登录账户中运行，不要使用 sudo")
    active = loaded()
    if opts.action == "status":
        print("已安装" if PLIST.exists() else "未安装", "已加载" if active else "未加载")
        if LOG.is_file():
            with LOG.open("rb") as log:
                log.seek(max(0, LOG.stat().st_size - 1024))
                print("\n".join(log.read().decode(errors="ignore").splitlines()[-8:]))
        return
    if PLIST.exists():
        old = plistlib.loads(PLIST.read_bytes())
        if old.get("Label") != LABEL or str(ROOT / "bridge.py") not in old.get("ProgramArguments", []):
            parser.error(f"已有其他服务占用 {PLIST}")
    elif active or opts.action != "install":
        parser.error("请检查服务和安装文件 " + str(PLIST))
    if opts.action == "install":
        device = select_port(port_candidates(), opts.port, None)
        if not device or not device.serial_number:
            parser.error("请接入有 USB 序列号的 CoreS3，多台设备请用 --port 指定")
        job = definition(device.serial_number, opts.config, opts.project, opts.wake)
        if opts.no_follow_up:
            job["ProgramArguments"].append("--no-follow-up")
        if opts.alerts:
            job["ProgramArguments"].append("--alerts")
        if opts.wifi:
            job["ProgramArguments"].append("--wifi")
        subprocess.run(job["ProgramArguments"] + ["--check-config"], check=True)
        PLIST.parent.mkdir(exist_ok=True, parents=True)
        LOG.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=PLIST.parent, delete=False) as f:
            plistlib.dump(job, f)
        os.replace(f.name, PLIST)
    if active and opts.action != "start":
        subprocess.run(["launchctl", "bootout", TARGET], check=True)
        active = False
    if opts.action == "uninstall":
        PLIST.unlink()
    elif opts.action in ("install", "start") and not active:
        bootstrap()
    print(opts.action, LABEL)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
