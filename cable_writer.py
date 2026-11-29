# -*- coding: utf-8 -*-
"""手机麦克风 → VB-CABLE 写端（方案A 第三步）

把 MicHub 收到的手机 PCM 写进虚拟声卡「CABLE Input」(WASAPI 共享模式)，
电脑上任何应用选「CABLE Output」当麦克风即可用手机收音。

设计要点:
- consumer 回调只入队(快进快出, MicHub 持锁调用); 独立写线程做阻塞 write + 重采样
- 断流静音垫片: 没有新包时持续写静音帧, CABLE 保持活动, 应用不掉麦
- 采样率匹配: 按 CABLE Input 默认采样率开流; 手机流 sr 不同则线性重采样(语音质量足够)
- mono → stereo 复制 (VB-CABLE 标准版 2 通道)
- KZQ_MIC_CABLE_TEST=1: 不开真实设备, 输出落到 wav(测试钩子, 无 VB-CABLE 也能全链验收)

启动: CableWriter.start() 自动发现设备(名字子串 KZQ_MIC_CABLE_DEV 可覆盖);
未安装 VB-CABLE 时 start() 返回 False, 服务照常(仅提示), 其他功能不受影响。
"""
import atexit
import queue
import threading
import time
from typing import Callable, Optional

try:
    import numpy as np
    import sounddevice as sd
    HAS_SD = True
except ImportError:
    HAS_SD = False

import mic_hub   # 同目录: 复用每包回写 RIFF 头的 WavDump(测试落盘强杀也可读)

DEFAULT_DEVICE_HINT = "CABLE Input"
CHUNK_FRAMES_TARGET = 0.2          # 写线程一次处理的帧长(秒)


class CableWriter:
    """手机 PCM → CABLE Input。on_pcm 作为 MicHub consumer; status() 进 /mic_status。"""

    def __init__(self, log_fn: Callable[[str], None] = print,
                 device_hint: str = "", test_wav: str = ""):
        self._log = log_fn
        self._hint = device_hint or DEFAULT_DEVICE_HINT
        self._test_wav = test_wav                      # 非空 = 测试模式, 写 wav 不开真实设备
        self._lock = threading.Lock()
        self._q: "queue.Queue[bytes]" = queue.Queue(maxsize=100)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._stream = None
        self.dev_name = ""
        self.dev_sr = 48000
        self.src_sr = 48000
        self.enabled = False
        self.err = ""
        self.written_frames = 0
        self.silence_frames = 0
        self.dropped = 0
        self.started_at = 0.0

    # ---------------- 对外 ----------------
    def start(self) -> bool:
        if not HAS_SD:
            self.err = "缺 sounddevice/numpy（.venv\\Scripts\\pip install sounddevice numpy）"
            self._log(f"CABLE 写端未启用: {self.err}")
            return False
        try:
            if self._test_wav:
                self.dev_name = f"TEST模式(写 {self._test_wav})"
                self.dev_sr = 48000
                self.enabled = True
            else:
                dev_idx = self._find_device()
                if dev_idx is None:
                    self.err = f"未找到音频设备(名字含 {self._hint!r})——未安装 VB-CABLE? 见 vb-audio.com/Cable"
                    self._log(f"CABLE 写端未启用: {self.err}")
                    return False
                info = sd.query_devices(dev_idx)
                self.dev_name = info["name"]
                self.dev_sr = int(info["default_samplerate"]) or 48000
                self._stream = sd.OutputStream(
                    device=dev_idx, samplerate=self.dev_sr, channels=2,
                    dtype="int16", blocksize=max(1, int(self.dev_sr * CHUNK_FRAMES_TARGET)),
                )
                self._stream.start()
                self.enabled = True
        except Exception as e:
            self.err = f"{type(e).__name__}: {e}"
            self._log(f"CABLE 写端启动失败: {self.err}")
            return False
        self.src_sr = self.dev_sr
        self.started_at = time.time()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="kzq-cable-writer")
        self._thread.start()
        self._log(f"CABLE 写端已启动: {self.dev_name} @{self.dev_sr}Hz"
                  + ("(测试落盘)" if self._test_wav else " — 应用选「CABLE Output」即可用手机当麦克风"))
        atexit.register(self.stop)
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        except Exception:
            pass
        self._stream = None

    def on_pcm(self, payload: bytes, sr: int) -> None:
        """MicHub consumer: 快进快出, 只入队。队列满丢最旧(保实时)。"""
        if not self.enabled or not payload:
            return
        self.src_sr = sr or self.src_sr
        try:
            self._q.put_nowait(payload)
        except queue.Full:
            try:
                self._q.get_nowait()      # 丢最旧
                self._q.put_nowait(payload)
                self.dropped += 1
            except Exception:
                pass

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "device": self.dev_name,
            "dev_sr": self.dev_sr,
            "src_sr": self.src_sr,
            "queue": self._q.qsize(),
            "written_frames": self.written_frames,
            "silence_frames": self.silence_frames,
            "dropped": self.dropped,
            "err": self.err,
        }

    # ---------------- 内部 ----------------
    def _find_device(self):
        for i, d in enumerate(sd.query_devices()):
            if self._hint.lower() in str(d["name"]).lower() and d["max_output_channels"] > 0:
                return i
        return None

    def _run(self) -> None:
        """写线程: 队列有包写包(重采样+stereo), 无包写静音垫片保持设备活动。"""
        wav = None
        if self._test_wav:
            try:
                wav = mic_hub.WavDump(self._test_wav, self.dev_sr)
            except Exception as e:
                self._log(f"CABLE TEST落盘打开失败: {e}")
                wav = None
        chunk_frames = int(self.dev_sr * CHUNK_FRAMES_TARGET)
        silence = self._stereo(np.zeros(chunk_frames, dtype=np.int16)) if HAS_SD else None
        silence_mono = np.zeros(chunk_frames, dtype=np.int16)
        try:
            while not self._stop.is_set():
                frames_pcm = None
                try:
                    first = self._q.get(timeout=0.05)
                    chunks = [first]
                    # 把队列里积压的一起取走(追赶), 但不无限追——剩余留给下一轮或被丢弃
                    while True:
                        try:
                            chunks.append(self._q.get_nowait())
                        except queue.Empty:
                            break
                    frames_pcm = b"".join(chunks)
                except queue.Empty:
                    pass
                if frames_pcm is not None:
                    buf = np.frombuffer(frames_pcm, dtype=np.int16).astype(np.float32)
                    out = self._resample(buf, self.src_sr, self.dev_sr)
                    out_i16 = np.clip(out, -32768, 32767).astype(np.int16)
                    if wav is not None:
                        wav.write(out_i16.tobytes())
                    else:
                        self._stream.write(self._stereo(out_i16))
                    self.written_frames += len(out_i16)
                else:
                    if wav is not None:
                        wav.write(silence_mono.tobytes())
                    else:
                        self._stream.write(silence)
                    self.silence_frames += chunk_frames
        except Exception as e:
            self.err = f"{type(e).__name__}: {e}"
            self._log(f"CABLE 写线程异常退出: {self.err}")
            self.enabled = False
        finally:
            if wav is not None:
                try:
                    wav.close()
                except Exception:
                    pass

    def _resample(self, buf: "np.ndarray", src: int, dst: int) -> "np.ndarray":
        if src == dst or src <= 0:
            return buf
        n = int(len(buf) * dst / src)
        if n <= 0:
            return buf
        x = np.linspace(0, len(buf) - 1, num=n)
        return np.interp(x, np.arange(len(buf)), buf)

    @staticmethod
    def _stereo(mono: "np.ndarray") -> "np.ndarray":
        return np.repeat(mono.reshape(-1, 1), 2, axis=1)
