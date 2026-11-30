# -*- coding: utf-8 -*-
"""手机当麦克风 · 第一步验收: HTTPS 自签名 + /mic_audio + MicHub 连续流

起一个真实 server.py 子进程(独立端口), 依次验证:
  1. https 口/qr 可访问(自签证书, 测试端关闭校验), 页面含 https 主链与「继续访问」提示
  2. http 兼容口照常工作
  3. /mic_audio: 正弦波 PCM 分块上传 → seq 连续直通 / 缺口<=50 补静音 / 跳变>50 流重置 / 迟到包丢弃
  4. token 校验: /mic_status 与 /mic_audio 无效 token 一律 403
  5. 异常包: seq<0 / sr 越界 → 400; 超限 body → 413
  6. keep-alive: 同一 HTTPS 连接复用(麦克风 200ms/包的关键前提)
  7. 优雅停服(Ctrl+C)后 wav 落盘完整: 48000Hz/单声道/帧数=实发帧数/首包正弦非零

运行: .venv\\Scripts\\python.exe tests\\test_mic_endpoint.py
"""
import http.client
import json
import math
import os
import signal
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
PKT_MS = 200
FRAMES = SR * PKT_MS // 1000          # 9600 帧/包
PKT_BYTES = FRAMES * 2                # 19200B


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


def local_ip_hint() -> str:
    """与服务端 local_ip() 同逻辑: qr 主链用的 LAN IP"""
    import socket as _sk
    _s = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
    try:
        _s.connect(("8.8.8.8", 80))
        return _s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        _s.close()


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
    return b"".join(struct.pack("<h", int(0.5 * 32767 * math.sin(2 * math.pi * 440 * i / SR)))
                    for i in range(FRAMES))


def make_conn(port: int, tls: bool):
    if not tls:
        return http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return http.client.HTTPSConnection("127.0.0.1", port, context=ctx, timeout=10)


def req(conn, method: str, path: str, body: bytes = None):
    headers = {"Content-Type": "application/octet-stream"} if body is not None else {}
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    data = resp.read()
    return resp.status, data


def _checks(check, p_http: int, p_https: int, dump: Path, proc) -> None:
    pkt = sine_packet()

    # ---- 1. 页面 ----
    c = make_conn(p_https, tls=True)
    st, qr = req(c, "GET", "/qr")
    qrtxt = qr.decode("utf-8", "replace")
    check("https /qr 200", st == 200, f"status={st}")
    check("qr 主链为 http(扫码直落 http 页)", f"http://{local_ip_hint()}:{p_http}/?t={TOKEN}" in qrtxt
          and "https://" not in qrtxt, "主链不是 http 或残留 https 引用")

    # ---- 6. keep-alive(同一连接两次请求) ----
    sock1 = id(c.sock)
    st1, _ = req(c, "GET", "/qr")
    sock2 = id(c.sock)
    check("TLS keep-alive 连接复用", st1 == 200 and sock1 == sock2, "连接被重建, keep-alive 失效")

    # ---- 3. mic_status 初始 ----
    st, body = req(c, "GET", f"/mic_status?t={TOKEN}")
    stat0 = json.loads(body)
    check("/mic_status 200", st == 200 and stat0.get("ok"), f"status={st} {body[:120]}")
    check("初始未开始", stat0.get("started") is False, f"got {stat0}")

    # ---- 4. token 校验 ----
    st, _ = req(c, "GET", "/mic_status?t=wrongtoken")
    check("/mic_status 错 token 403", st == 403, f"status={st}")
    c2 = make_conn(p_https, tls=True)
    st, _ = req(c2, "POST", "/mic_audio?t=wrongtoken&seq=1&sr=48000", body=pkt)
    check("/mic_audio 错 token 403", st == 403, f"status={st}")

    # ---- 8. 现有 API 回归(HTTP/1.1 + keep-alive 下不受影响) ----
    st, body = req(c, "GET", f"/api/ver?t={TOKEN}")
    check("/api/ver 200 (HTTP/1.1 回归)", st == 200 and json.loads(body).get("ok"), f"status={st} {body[:80]}")
    st, body = req(c, "POST", f"/api/text?t={TOKEN}", body=json.dumps({"text": "hi"}).encode("utf-8"))
    check("/api/text 200 (DRYRUN)", st == 200 and json.loads(body).get("ok"), f"status={st} {body[:80]}")

    # ---- 3. 连续流: seq 0..29 直通 ----
    st = 0
    for seq in range(30):
        st, body = req(c, "POST", f"/mic_audio?t={TOKEN}&seq={seq}&sr=48000", body=pkt)
        if st != 200:
            break
    check("连续 30 包全 200", st == 200 and json.loads(body).get("ok"), f"seq29 status={st}")

    # ---- 3. 缺口 10 包(seq 40..44): 补静音 ----
    for seq in range(40, 45):
        st, _ = req(c, "POST", f"/mic_audio?t={TOKEN}&seq={seq}&sr=48000", body=pkt)
    check("缺口后包 200", st == 200)

    # ---- 3. 跳变(seq 300, 缺 255 > 50): 流重置不补 ----
    st, _ = req(c, "POST", f"/mic_audio?t={TOKEN}&seq=300&sr=48000", body=pkt)
    check("跳变包 200", st == 200)
    # ---- 3. 小缺口 4 包(seq 305) + 迟到包(seq 200) ----
    st, _ = req(c, "POST", f"/mic_audio?t={TOKEN}&seq=305&sr=48000", body=pkt)
    st, _ = req(c, "POST", f"/mic_audio?t={TOKEN}&seq=200&sr=48000", body=pkt)
    check("迟到包 200(服务端丢弃)", st == 200)

    # ---- http 口也收包: seq=400(缺 94 > 50 → 第 2 次跳变) ----
    ch = make_conn(p_http, tls=False)
    st, _ = req(ch, "POST", f"/mic_audio?t={TOKEN}&seq=400&sr=48000", body=pkt)
    check("http 口 /mic_audio 可用", st == 200, f"status={st}")

    # ---- 5. 异常包(拒收路径会排空 body 后关连接, 各用独立连接) ----
    c3 = make_conn(p_https, tls=True)
    st, _ = req(c3, "POST", "/mic_audio?t=" + TOKEN + "&seq=-1&sr=48000", body=pkt)
    check("seq<0 → 400", st == 400, f"status={st}")
    c4 = make_conn(p_https, tls=True)
    st, _ = req(c4, "POST", "/mic_audio?t=" + TOKEN + "&seq=500&sr=100000", body=pkt)
    check("sr 越界 → 400", st == 400, f"status={st}")
    c5 = make_conn(p_https, tls=True)
    st, _ = req(c5, "POST", "/mic_audio?t=" + TOKEN + "&seq=500&sr=48000", body=b"\x00" * ((1 << 20) + 1))
    check("超限 body → 413", st == 413, f"status={st}")

    # ---- 9. sid 会话锚定(手机端重开采集 seq 归零): 新 sid 重锚, 无 sid 保持旧行为 ----
    st, _ = req(c, "POST", "/mic_audio?t=" + TOKEN + "&seq=0&sid=s1&sr=48000", body=pkt)
    check("新 sid seq0 200", st == 200, f"status={st}")
    st, _ = req(c, "POST", "/mic_audio?t=" + TOKEN + "&seq=1&sid=s1&sr=48000", body=pkt)
    check("同 sid seq1 200", st == 200, f"status={st}")
    st, _ = req(c, "POST", "/mic_audio?t=" + TOKEN + "&seq=0&sid=s2&sr=48000", body=pkt)
    check("再换 sid seq0 200", st == 200, f"status={st}")
    st, _ = req(c, "POST", "/mic_audio?t=" + TOKEN + "&seq=0&sr=48000", body=pkt)   # 无 sid, seq0<期望1 → 迟到丢弃
    check("无 sid 迟到包 200", st == 200, f"status={st}")

    # ---- 3. 最终状态对账 ----
    st, body = req(make_conn(p_https, tls=True), "GET", f"/mic_status?t={TOKEN}")
    stat = json.loads(body)
    # received = 39(主流程) + 4(sid 阶段) = 43; 迟到 = 1(seq200) + 1(无sid seq0) = 2
    # 静音补包 = 10+4 = 14 不变; 跳变 = 2 不变; 会话 = 2; 末包 = s2/seq0
    check("received=43", stat.get("received") == 43, f"got {stat.get('received')}")
    check("late_dropped=2", stat.get("late_dropped") == 2, f"got {stat.get('late_dropped')}")
    check("silence_pkts=14 (10+4)", stat.get("silence_pkts") == 14, f"got {stat.get('silence_pkts')}")
    check("jumps=2", stat.get("jumps") == 2, f"got {stat.get('jumps')}")
    check("sessions=2", stat.get("sessions") == 2, f"got {stat.get('sessions')}")
    check("last_seq=0", stat.get("last_seq") == 0, f"got {stat.get('last_seq')}")
    check("dump 已打开", stat.get("dump_open") is True and stat.get("dump") == str(dump), f"got {stat.get('dump')}")

    # ---- 7. 停服 → wav 完整 ----
    proc.send_signal(signal.CTRL_C_EVENT)   # CREATE_NEW_PROCESS_GROUP 下 Ctrl+C 默认被忽略, 多半走兜底
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.terminate()
        proc.wait(timeout=5)
    check("服务进程已退出", proc.poll() is not None, "进程仍在运行")
    # wav 头每包实时回写, 无论优雅/强杀退出都应完整可读
    with wave.open(str(dump), "rb") as w:
        fr, ch_n, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        frames = w.getnframes()
        first = w.readframes(FRAMES)
    # 实发帧数 = 55 包 × 9600 = 52(主流程: 30连续+10补静音+5缺口包+1跳变+4补静音+1小缺口包+1http)
    #           + 3(sid 会话: s1/0 + s1/1 + s2/0; 无sid迟到包不计)
    want_frames = 55 * FRAMES
    check("wav 48000Hz/单声道/s16", fr == SR and ch_n == 1 and sw == 2, f"got {fr}Hz {ch_n}ch {sw}B")
    check("wav 帧数对账", frames == want_frames, f"got {frames}, want {want_frames}")
    rms = math.sqrt(sum(x * x for x in struct.unpack(f"<{FRAMES}h", first)) / FRAMES)
    check("首包正弦非零(RMS>5000)", rms > 5000, f"rms={rms:.0f}")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="kzq_mic_test_"))
    dump = tmp / "mic_dump.wav"
    p_http, p_https = free_ports(2)
    env = {k: v for k, v in os.environ.items() if not k.startswith("KZQ_")}
    env.update({"KZQ_PORT": str(p_http), "KZQ_HTTPS_PORT": str(p_https),
                "KZQ_HTTPS": "1", "KZQ_NO_BROWSER": "1", "KZQ_DRYRUN": "1",
                "KZQ_TOKEN": TOKEN, "KZQ_MIC_DUMP": str(dump)})
    proc = subprocess.Popen([PY, "server.py"], cwd=str(BASE), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    results = []

    def check(name: str, cond: bool, detail: str = ""):
        results.append((name, bool(cond), detail))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))

    try:
        ready = wait_port(p_http) and wait_port(p_https)
        check("http 口就绪", wait_port(p_http), "http 服务未起来")
        check("https 口就绪", wait_port(p_https), "https 服务未起来")
        if not ready:
            try:
                out = proc.stdout.read(4096).decode("utf-8", "replace")
                print("---- server 输出 ----\n" + out)
            except Exception:
                pass
            return _summary(results)
        try:
            _checks(check, p_http, p_https, dump, proc)
        except Exception as e:
            check("测试体无未捕获异常", False, f"{type(e).__name__}: {e}")
    finally:
        if proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
    return _summary(results)


def _summary(results) -> int:
    fails = [r for r in results if not r[1]]
    print("=" * 52)
    print(f"共 {len(results)} 项, 失败 {len(fails)} 项")
    for name, ok, detail in fails:
        print(f"  FAIL {name}  [{detail}]")
    print("=" * 52)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
