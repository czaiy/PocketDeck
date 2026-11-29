# -*- coding: utf-8 -*-
"""手机当麦克风 · 音频汇聚与自签名 HTTPS 证书（方案A 第一步）

MicHub 接收手机浏览器分块 POST 上来的 PCM（s16le 单声道，采样率以首包 sr 为准）:
- 传输层是 TCP + 顺序 POST，天然有序，不做重排缓冲；迟到包（seq < 期望）直接丢弃
- seq 缺口 <= FILL_MAX 时补静音帧，保持下游（二期虚拟声卡 CABLE）流连续不掉设备
- 跳变超过 FILL_MAX 视为流重置（手机端重开采集/刷新页面），不补，直接对齐新 seq
- 可选落盘 wav（KZQ_MIC_DUMP=1 自动命名 / =具体路径），无 VB-CABLE 环境也能联调验收

ensure_tls 生成/复用自签名证书：SAN 固定含 localhost/127.0.0.1 + 本机所有局域网 IPv4，
本机 IP 变化（换 Wi-Fi）或临近到期时自动重签。手机浏览器首次访问点一次「继续访问」，
之后该源被视为安全上下文，getUserMedia 正常弹权限（iOS Safari 例外同样生效）。
"""
import atexit
import datetime
import ipaddress
import socket
import ssl
import struct
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

FILL_MAX = 50          # 缺口超过 50 包(按 200ms/包 ≈ 10 秒)就判定流重置, 不再补静音
MIN_SR = 8000
MAX_SR = 96000


class WavDump:
    """极简 WAV 写入器: 每写一包就把 RIFF/data 长度回写进头, 进程被强杀也只剩当前包未落盘。
    (标准库 wave 把长度攒到 close 才定稿, TerminateProcess 下会得到坏头, 联调不可靠)"""

    def __init__(self, path: str, sr: int):
        self.f = open(path, "wb")
        self.sr = sr
        self.frames = 0
        self.f.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36, b"WAVE", b"fmt ",
                                 16, 1, 1, sr, sr * 2, 2, 16, b"data", 0))

    def write(self, pcm: bytes) -> None:
        self.f.write(pcm)
        self.frames += len(pcm) // 2
        self._patch()

    def _patch(self) -> None:
        data_size = self.frames * 2
        self.f.seek(4)
        self.f.write(struct.pack("<I", 36 + data_size))
        self.f.seek(40)
        self.f.write(struct.pack("<I", data_size))
        self.f.seek(0, 2)   # 回到末尾继续追加

    def close(self) -> None:
        try:
            self._patch()
            self.f.close()
        except Exception:
            pass


class MicHub:
    """手机麦克风 PCM 汇聚。单锁串行化; consumer 必须快进快出（二期 CABLE 写端内部自行缓冲）。"""

    def __init__(self, log_fn: Callable[[str], None] = print):
        self._log = log_fn
        self._lock = threading.Lock()
        self._consumers: List[Tuple[str, Callable[[bytes], None]]] = []
        self._dump: Optional[WavDump] = None
        self._dump_path = ""
        self._dump_pending = False
        # 会话统计/状态
        self._sid = ""                         # 当前采集会话 id(手机端每次开启生成新 sid)
        self._sessions = 0
        self._expected: Optional[int] = None   # 下一个期望 seq（连续流的水位线）
        self._frames_per_pkt: Optional[int] = None
        self._sr = 0
        self._received = 0
        self._bytes = 0
        self._late = 0
        self._silence_pkts = 0
        self._silence_frames = 0
        self._jumps = 0
        self._last_ts = 0.0
        self._last_jump_log = 0.0

    # ---------------- 对外接口 ----------------
    def add_consumer(self, name: str, fn: Callable[[bytes], None]) -> None:
        with self._lock:
            self._consumers.append((name, fn))

    def start_dump(self, path: str) -> None:
        with self._lock:
            self._dump_pending = True
            self._dump_path = path
        atexit.register(self.stop_dump)   # wav 头要在 close 时定稿

    def stop_dump(self) -> None:
        with self._lock:
            if self._dump is not None:
                try:
                    self._dump.close()
                except Exception:
                    pass
                self._dump = None

    def push(self, seq: int, sr: int, payload: bytes, sid: str = "") -> None:
        if not payload:
            return
        if len(payload) % 2:              # s16 必须整帧
            payload = payload[:-1]
        with self._lock:
            self._received += 1
            self._bytes += len(payload)
            self._last_ts = time.time()
            if self._sr == 0:
                self._sr = sr
            if sid and sid != self._sid:                    # 新采集会话: 直接锚定水位线
                self._sid = sid                             # (手机端重开采集 seq 归零, 不补静音不判迟到)
                self._sessions += 1
                self._expected = seq
            elif self._expected is None:                    # 首包锚定水位线(无 sid 的旧客户端)
                self._expected = seq
            elif seq < self._expected:                      # 迟到包（缺口已补过/已跳变）
                self._late += 1
                return
            elif seq > self._expected:
                missing = seq - self._expected
                if self._frames_per_pkt and missing <= FILL_MAX:
                    silence = b"\x00" * (self._frames_per_pkt * 2)
                    for _ in range(missing):
                        self._emit(silence)
                    self._silence_pkts += missing
                    self._silence_frames += missing * self._frames_per_pkt
                else:                                       # 流重置: 手机端重开/页面刷新
                    self._jumps += 1
                    now = time.time()
                    if now - self._last_jump_log > 5:
                        self._last_jump_log = now
                        self._log(f"mic_audio: seq 跳变 {self._expected}->{seq}, 视为流重置(丢 {missing} 包不补)")
                    self._expected = seq
            self._frames_per_pkt = len(payload) // 2
            self._emit(payload)
            self._expected = seq + 1

    def status(self) -> dict:
        with self._lock:
            now = time.time()
            return {
                "ok": True,
                "started": self._expected is not None,
                "sr": self._sr or 48000,
                "received": self._received,
                "bytes": self._bytes,
                "late_dropped": self._late,
                "silence_pkts": self._silence_pkts,
                "silence_frames": self._silence_frames,
                "jumps": self._jumps,
                "sessions": self._sessions,
                "last_seq": (self._expected - 1) if self._expected is not None else -1,
                "last_age_ms": int((now - self._last_ts) * 1000) if self._last_ts else None,
                "dump": self._dump_path or "",
                "dump_open": self._dump is not None,
                "consumers": len(self._consumers),
            }

    # ---------------- 内部 ----------------
    def _emit(self, payload: bytes) -> None:
        # 持锁调用: consumer 快进快出, 落盘与 CABLE 写端内部自行缓冲
        if self._dump_pending and self._dump is None:
            try:
                self._dump = WavDump(self._dump_path, self._sr or 48000)
            except Exception as e:
                self._log(f"mic_audio: 落盘打开失败 {e}, 已停用")
                self._dump_pending = False
        if self._dump is not None:
            try:
                self._dump.write(payload)
            except Exception as e:
                self._log(f"mic_audio: 落盘写入失败, 已停用: {e}")
                try:
                    self._dump.close()
                except Exception:
                    pass
                self._dump = None
        for _, fn in self._consumers:
            try:
                fn(payload, self._sr or 48000)
            except Exception as e:
                self._log(f"mic_audio: consumer 异常(已跳过): {e}")


# ---------------------------------------------------------------- HTTPS 证书
def all_lan_ips(primary_ip: str = "") -> Set[str]:
    """本机全部局域网 IPv4（回环必含, 排除链路本地 169.254.*）, 用于证书 SAN。"""
    ips: Set[str] = {"127.0.0.1"}
    if primary_ip:
        ips.add(str(primary_ip))
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith("169.254.") or ip.startswith("127."):
                continue
            ips.add(ip)
    except Exception:
        pass
    return ips


def ensure_tls(base_dir: Path, primary_ip: str = "", log_fn: Callable[[str], None] = print) -> Optional[ssl.SSLContext]:
    """返回可直接 wrap_socket 的 SSLContext; cryptography 缺失时返回 None（服务回退 http-only）。

    两级证书链（Android 用户 CA 信任锚要求 CA=TRUE 的证书, 单张 CA=false 自签叶子证书装进手机
    仍报 ERR_CERT_AUTHORITY_INVALID）:
      https_ca.pem       本地根 CA(CA=TRUE, 10 年) —— 手机安装的就是它
      https_ca_key.pem   CA 私钥(签发/重签服务器证书用)
      https_cert.pem     服务器证书(leaf, SAN 含局域网 IP) + CA 证书链
      https_key.pem      服务器私钥
    """
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    except ImportError:
        log_fn("HTTPS 未启用: 缺少 cryptography（.venv\\Scripts\\pip install cryptography）, 或 set KZQ_HTTPS=0 静默本提示")
        return None

    ca_path = base_dir / "https_ca.pem"
    ca_key_path = base_dir / "https_ca_key.pem"
    cert_path = base_dir / "https_cert.pem"
    key_path = base_dir / "https_key.pem"
    want_ips = all_lan_ips(primary_ip)
    now = datetime.datetime.now(datetime.timezone.utc)

    def _pem_cert(data: bytes) -> Optional[x509.Certificate]:
        try:
            return x509.load_pem_x509_certificate(data)
        except Exception:
            return None

    # ---- 根 CA: 存在且 CA=TRUE 且未临近过期 → 复用; 否则生成 ----
    ca_cert = ca_key = None
    if ca_path.exists() and ca_key_path.exists():
        try:
            ca_cert = _pem_cert(ca_path.read_bytes())
            ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
            bc = ca_cert.extensions.get_extension_for_class(x509.BasicConstraints).value
            expiring = ca_cert.not_valid_after_utc - datetime.timedelta(days=30) < now
            if not (bc.ca and not expiring):
                ca_cert = ca_key = None
        except Exception:
            ca_cert = ca_key = None
    if ca_cert is None:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "KZQ PC Remote Root CA")])
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(ca_name).issuer_name(ca_name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False,
                                         key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, key_cert_sign=True, crl_sign=True,
                                         encipher_only=None, decipher_only=None), critical=True)
            .sign(ca_key, hashes.SHA256())
        )
        ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
        ca_key_path.write_bytes(ca_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        log_fn("HTTPS 本地根 CA 已生成(10 年): 手机安装 https_ca.pem 后地址栏划杠消失")

    # ---- 服务器证书(leaf): 存在且 SAN 覆盖当前 IP 且未过期 → 复用; 否则用 CA 重签 ----
    need_leaf = True
    if cert_path.exists() and key_path.exists():
        try:
            cert = _pem_cert(cert_path.read_bytes())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have_ips = {str(v) for v in san.get_values_for_type(x509.IPAddress)}
            expiring = cert.not_valid_after_utc - datetime.timedelta(days=30) < now
            issuer_ok = cert.issuer == ca_cert.subject
            if not expiring and want_ips <= have_ips and issuer_ok:
                need_leaf = False
        except Exception:
            pass
    if need_leaf:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "KZQ PC Remote"),
            x509.NameAttribute(NameOID.COMMON_NAME, "KZQ PC Remote"),
        ])
        san = x509.SubjectAlternativeName(
            [x509.DNSName("localhost")]
            + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in sorted(want_ips)]
        )
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(ca_cert.subject)                 # 由本地 CA 签发(不再自签)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=825))
            .add_extension(san, critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256())
        )
        key_path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        # 服务器出示完整链: leaf + CA(Android 验证链用)
        cert_path.write_bytes(
            cert.public_bytes(serialization.Encoding.PEM)
            + ca_cert.public_bytes(serialization.Encoding.PEM))
        log_fn(f"HTTPS 服务器证书已由本地 CA 签发: SAN 含 {', '.join(sorted(want_ips))}; 本机 IP 变化会自动重签")
        log_fn("手机端若已安装旧证书, 请重新安装新 CA 证书(更多面板 → 🔒 装证书)")

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert_path), str(key_path))
    return ctx
