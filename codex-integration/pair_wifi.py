"""One-time provisioning over the selected physical CoreS3 USB connection."""
import argparse
from getpass import getpass
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import zlib

import serial
from serial.tools import list_ports

from wireless import PAIR, server_context

SIZES = (33, 65, 64, 16, 1024, 1024, 384)


def pack_profile(*fields):
    if len(fields) != len(SIZES) or any(b"\0" in v or not 0 < len(v) < n
                                        for v, n in zip(fields, SIZES)):
        raise ValueError("配网字段为空、超长或包含空字符")
    return struct.pack("".join(f"{n}s" for n in SIZES), *fields)


def certificates(folder):
    """New private CA per pairing. Only the public CA and Mac identity persist."""
    def run(*args):
        subprocess.run(["openssl", *args], cwd=folder, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)

    def key(name):
        run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", f"{name}.key")

    key("ca")
    (folder / "ca.cnf").write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=ca\n[dn]\n[ca]\n"
        "basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign\n"
        "subjectKeyIdentifier=hash\n")
    run("req", "-new", "-x509", "-sha256", "-days", "3650", "-config", "ca.cnf",
        "-subj", "/CN=StackChan Pair", "-key", "ca.key", "-out", "ca.pem")
    for i, (name, host, usage) in enumerate([("mac", "stackchan.local", "serverAuth"),
                                             ("board", "cores3.local", "clientAuth")], 1):
        key(name)
        run("req", "-new", "-key", name+".key", "-subj", "/CN="+host, "-out", "cert.csr")
        (folder / "leaf.cnf").write_text(
            "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
            f"extendedKeyUsage={usage}\nsubjectAltName=DNS:{host}\n")
        run("x509", "-req", "-sha256", "-in", "cert.csr", "-CA", "ca.pem",
            "-CAkey", "ca.key", "-set_serial", str(i), "-days", "3650",
            "-extfile", "leaf.cnf", "-out", name+".pem")
    server_context(folder)


def network(interface, keychain):
    def output(*cmd):
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL).removesuffix(b"\n")
    host = output("/usr/sbin/scutil", "--get", "LocalHostName")
    address = output("/usr/sbin/ipconfig", "getifaddr", interface)
    ssid = output("/usr/sbin/networksetup", "-getairportnetwork", interface).partition(b": ")[2]
    if keychain:
        if not ssid or ssid.startswith(b"<"):
            raise ValueError("无法确定当前 Wi-Fi，改用交互配网")
        password = output("/usr/bin/security", "find-generic-password", "-D",
                          "AirPort network password", "-a", ssid, "-w")
    else:
        ssid = input("2.4 GHz Wi-Fi 名称（回车使用当前网络）：").encode() or ssid
        password = getpass("Wi-Fi 密码：").encode()
    return ssid, password, host, address


def expect(dev, target, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        line = dev.readline(120).strip()
        if line == target:
            return
        if line == b"NET ERROR":
            break
    raise RuntimeError("设备未确认配网步骤，请检查固件及串口")


def provision(dev, data):
    dev.reset_input_buffer()
    expect(dev, b"STACKCHAN 1")
    dev.write(b"READY 1\n")
    if data is None:
        dev.write(b"NETFORGET\n")
    else:
        dev.write(f"NETSET {len(data)} {zlib.crc32(data)}\n".encode())
        expect(dev, b"NET READY")
        dev.write(data)
    expect(dev, b"NET OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--interface", default="en0")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--keychain", action="store_true", help="使用当前 Wi-Fi 的钥匙串密码")
    group.add_argument("--forget", action="store_true", help="清除这台设备的网络和配对信息")
    args = parser.parse_args()
    boards = [s for s in list_ports.comports() if s.device == args.port and s.vid == 0x303a]
    if len(boards) != 1 or not boards[0].serial_number:
        raise RuntimeError("请核对已连接的 CoreS3 设备")
    identity = boards[0].serial_number
    if (PAIR / "device").exists() and (PAIR / "device").read_text() != identity:
        raise RuntimeError("设备序列号与已有配对不符")
    with serial.Serial(args.port, 115200, timeout=1, write_timeout=4, exclusive=True) as dev:
        if args.forget:
            provision(dev, None)
            for file in ("mac.key", "mac.pem", "ca.pem", "interface", "device"):
                (PAIR / file).unlink(missing_ok=True)
            print("设备已清除网络配对并重启")
            return
        info = network(args.interface, args.keychain)
        PAIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=PAIR) as tmp:
            folder = Path(tmp)
            certificates(folder)
            files = ("ca.pem", "board.pem", "board.key")
            data = pack_profile(*info, *((folder / name).read_bytes() for name in files))
            (folder / "interface").write_text(args.interface)
            (folder / "device").write_text(identity)
            provision(dev, data)
            for name in ("ca.pem", "mac.pem", "mac.key", "interface", "device"):
                os.replace(folder / name, PAIR / name)
    print("USB 配对成功，设备将重新启动。")


if __name__ == "__main__":
    try:
        main()
    except subprocess.SubprocessError:
        sys.exit("无法读取当前网络、钥匙串或生成证书，请检查本机授权和 openssl。")
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
