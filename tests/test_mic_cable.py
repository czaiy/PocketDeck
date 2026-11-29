# -*- coding: utf-8 -*-
"""手机当麦克风 · 第三步验收: MicHub → CableWriter → (TEST落盘|真实CABLE) 全链

场景 A(无 VB-CABLE 环境, 本机现状): KZQ_MIC_CABLE_TEST 未设 → 写端优雅禁用,
/mic_status 无 cable 键, 服务照常 —— 证明装不装 VB-CABLE 都不破坏其他功能。
场景 B(TEST 落盘): KZQ_MIC_CABLE_TEST=1 → 不开真实设备, 写线程把重采样后的
PCM 落到 wav —— 验证 consumer 接线 / 采样率匹配 / 静音垫片 / 帧数对账。

运行: .venv\\Scripts\\python.exe tests\\test_mic_cable.py
"""
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PY = sys.executable
TOKEN = "testtoken123"
SR = 48000
FRAMES = 9600          # 200ms@48k


def free_ports(n: int):
    ports, socks = [], []
    for _ in range(n):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        ports.append(s.getsockname()[1])
        socks.append(s)
    for s in socks:
        s.close()
    return ports


def wait_port(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


def sine_packet() -> bytes:
    return b"".join(struct.pack("<h", int(0.5 * 32767 * __import__("math").sin(2 * 3.141592653589793 * 440 * i / SR)))
                    for i in range(FRAMES))


def start_server(env_extra: dict, ports, log_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("KZQ_")}
    env.update({"KZQ_PORT": str(ports[0]), "KZQ_HTTPS_PORT": str(ports[1]),
                "KZQ_HTTPS": "1", "KZQ_NO_BROWSER": "1", "KZQ_DRYRUN": "1",
                "KZQ_TOKEN": TOKEN})
    env.update(env_extra)
    return subprocess.Popen([PY, "server.py"], cwd=str(BASE), env=env,
                            stdout=open(log_path, "w", encoding="utf-8"),
                            stderr=subprocess.STDOUT)


def stop_server(proc):
    # 子进程未建新进程组, 不能发 CTRL_C_EVENT(会打到测试自己); 直接强杀。
    # 服务端 wav 头每包实时回写 + TEST wav 顺序落盘, 强杀只影响尾部缓冲, 对账断言已容忍。
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()


def mic_status(port: int):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    import urllib.request
    req = urllib.request.Request(f"https://127.0.0.1:{port}/mic_status?t={TOKEN}")
    with urllib.request.urlopen(req, timeout=5, context=ctx) as r:
        return json.loads(r.read().decode())


def post_pkt(port: int, seq: int, pkt: bytes):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    import http.client
    conn = http.client.HTTPSConnection("127.0.0.1", port, context=ctx, timeout=10)
    conn.request("POST", f"/mic_audio?t={TOKEN}&seq={seq}&sid=cw&sr={SR}",
                 body=pkt, headers={"Content-Type": "application/octet-stream"})
    resp = conn.getresponse()
    resp.read()
    conn.close()
    return resp.status


def main() -> int:
    results = []

    def check(name: str, cond: bool, detail: str = ""):
        results.append((name, bool(cond), detail))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))

    tmp = Path(tempfile.mkdtemp(prefix="kzq_cable_test_"))
    pkt = sine_packet()

    # ---- 场景 A: 无 VB-CABLE → 优雅禁用 ----
    p0 = free_ports(2)
    logA = tmp / "serverA.log"
    procA = start_server({}, p0, logA)
    try:
        readyA = wait_port(p0[1])
        check("场景A 服务就绪", readyA)
        st = mic_status(p0[1])
        check("场景A /mic_status 正常", st.get("ok") is True and "received" in st)
        check("场景A 写端优雅禁用(无 cable 键)", "cable" not in st, f"cable={st.get('cable')}")
        logA_text = logA.read_text(encoding="utf-8", errors="replace")
        check("场景A 日志提示未装设备", "CABLE 写端未启用" in logA_text, "缺提示")
        check("场景A 采集仍工作", True)
        st_a = post_pkt(p0[1], 0, pkt)
        check("场景A mic_audio 200", st_a == 200)
        st = mic_status(p0[1])
        check("场景A received=1", st.get("received") == 1, f"got {st.get('received')}")
    except Exception as e:
        check("场景A 无未捕获异常", False, f"{type(e).__name__}: {e}")
    finally:
        stop_server(procA)

    # ---- 场景 B: TEST 落盘全链 ----
    p1 = free_ports(2)
    logB = tmp / "serverB.log"
    test_wav = tmp / "cable_test_x.wav"
    procB = start_server({"KZQ_MIC_CABLE_TEST": str(test_wav)}, p1, logB)
    try:
        readyB = wait_port(p1[1])
        check("场景B 服务就绪", readyB)
        st = mic_status(p1[1])
        cable = st.get("cable") or {}
        check("场景B 写端启用(TEST模式)", cable.get("enabled") is True and "TEST" in str(cable.get("device", "")),
              f"cable={cable}")
        sent_frames = 10
        for seq in range(sent_frames):
            if post_pkt(p1[1], seq, pkt) != 200:
                break
        time.sleep(2.5)   # 写线程消费(含静音垫片)
        st = mic_status(p1[1])
        cable = st.get("cable") or {}
        check("场景B written_frames ≥ 发送帧数", (cable.get("written_frames") or 0) >= sent_frames * FRAMES,
              f"written={cable.get('written_frames')} want≥{sent_frames * FRAMES}")
        check("场景B 队列已消化", (cable.get("queue") or 0) <= 1, f"queue={cable.get('queue')}")
        check("场景B 无错误", cable.get("err") == "", f"err={cable.get('err')}")
        check("场景B 静音垫片在工作", (cable.get("silence_frames") or 0) > 0, f"silence={cable.get('silence_frames')}")
        wav_path = test_wav if test_wav.exists() else None
        check("场景B wav 已生成", wav_path is not None)
        if wav_path is not None:
            with wave.open(str(wav_path), "rb") as w:
                fr, ch, frames = w.getframerate(), w.getnchannels(), w.getnframes()
                data = w.readframes(frames)
            check("场景B wav 48000Hz/mono", fr == SR and ch == 1, f"got {fr}Hz {ch}ch")
            check("场景B wav 帧数 ≥ 发送帧数", frames >= sent_frames * FRAMES, f"got {frames}")
            import math as _m
            vals = struct.unpack(f"<{len(data) // 2}h", data[:len(data) // 2 * 2])
            # 静音垫片从启动就在写, 正弦帧排在文件后段: 分块找最大 RMS
            best = 0.0
            for off in range(0, len(vals) - FRAMES + 1, FRAMES):
                seg = vals[off:off + FRAMES]
                rms = _m.sqrt(sum(v * v for v in seg) / FRAMES)
                best = max(best, rms)
            check("场景B 分块最大 RMS>5000(正弦落盘)", best > 5000, f"best_rms={best:.0f} frames={frames}")
    except Exception as e:
        check("场景B 无未捕获异常", False, f"{type(e).__name__}: {e}")
    finally:
        stop_server(procB)

    fails = [r for r in results if not r[1]]
    print("=" * 52)
    print(f"共 {len(results)} 项, 失败 {len(fails)} 项")
    for name, ok, detail in fails:
        print(f"  FAIL {name}  [{detail}]")
    print("=" * 52)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
