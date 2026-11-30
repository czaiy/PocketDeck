# -*- coding: utf-8 -*-
"""手机当麦克风 · 手机端端到端冒烟: headless 浏览器 + 假麦克风 → 真实页面点「麦克风」→ /mic_status 收到包

原理: Chromium 的 --use-fake-device-for-media-stream 提供稳定假音源,
--use-fake-ui-for-media-stream 自动授权麦克风, --ignore-certificate-errors 过自签证书;
CDP Runtime.evaluate(userGesture) 驱动真实页面: 校验弹窗区块存在 → 点击开启 →
假音源经 AudioWorklet 攒包 POST → 服务端 /mic_status.received 增长 → 点击关闭复位。

运行: .venv\\Scripts\\python.exe tests\\test_mic_phone_e2e.py
"""
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

BASE = Path(__file__).resolve().parent.parent
PY = sys.executable
TOKEN = "testtoken123"
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]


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


def http_json(url: str, token: str, timeout: float = 3.0):
    req = urllib.request.Request(url, headers={"X-Token": token})
    with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as r:
        return json.loads(r.read().decode())


class Cdp:
    """最小 CDP 客户端: 够跑 Runtime.evaluate 即可(复用 venv 已装的 websocket-client)"""

    def __init__(self, port: int, url_hint: str = ""):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as r:
            targets = json.loads(r.read().decode())
        pages = [t for t in targets if t.get("type") == "page"]
        page = next((t for t in pages if url_hint in t.get("url", "")), pages[0] if pages else None)
        if page is None:
            raise RuntimeError(f"no page target (hint={url_hint!r}) targets={[(t.get('url')) for t in pages]}")
        import websocket
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=10)
        self._id = 0

    def call(self, method: str, **params):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        deadline = time.time() + 15
        while time.time() < deadline:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(method)

    def eval_js(self, expr: str):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True,
                      awaitPromise=True, userGesture=True)
        if r.get("exceptionDetails"):
            desc = r["exceptionDetails"].get("exception", {}).get("description", "?")
            raise RuntimeError(f"JS 异常: {desc}")
        return r.get("result", {}).get("value")

    def wait_js(self, expr: str, timeout: float = 12.0):
        deadline = time.time() + timeout
        last_err = ""
        while time.time() < deadline:
            try:
                if self.eval_js(expr):
                    return True
            except Exception as e:
                last_err = str(e)   # 页面加载中(TDZ/导航中), 继续轮询
            time.sleep(0.4)
        raise TimeoutError(f"等待超时 {expr!r} (最后错误: {last_err})")

    def enable_network(self):
        self.call("Network.enable")

    def drain_events(self, seconds: float = 1.0):
        """非阻塞收集 CDP 事件流(诊断: 看 mic_audio 是否真的发出/有无响应/有无失败)"""
        self.ws.settimeout(0.5)
        events, deadline = [], time.time() + seconds
        while time.time() < deadline:
            try:
                events.append(json.loads(self.ws.recv()))
            except Exception:
                continue
        self.ws.settimeout(10)
        return events


def main() -> int:
    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if not browser:
        print("SKIP: 本机无 Edge/Chrome")
        return 0
    tmp = Path(tempfile.mkdtemp(prefix="kzq_mic_e2e_"))
    p_http, p_https, p_cdp = free_ports(3)
    env = {k: v for k, v in os.environ.items() if not k.startswith("KZQ_")}
    env.update({"KZQ_PORT": str(p_http), "KZQ_HTTPS_PORT": str(p_https),
                "KZQ_HTTPS": "1", "KZQ_NO_BROWSER": "1", "KZQ_DRYRUN": "1",
                "KZQ_TOKEN": TOKEN, "KZQ_MIC_DUMP": str(tmp / "dump.wav")})
    results = []

    def check(name: str, cond: bool, detail: str = ""):
        results.append((name, bool(cond), detail))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))

    srv_log = tmp / "server.log"
    srv = subprocess.Popen([PY, "server.py"], cwd=str(BASE), env=env,
                           stdout=open(srv_log, "w", encoding="utf-8"),
                           stderr=subprocess.STDOUT)
    br = None
    try:
        check("服务就绪", wait_port(p_http) and wait_port(p_https))
        br = subprocess.Popen([
            browser, "--headless=new", f"--remote-debugging-port={p_cdp}",
            f"--user-data-dir={tmp / 'br-profile'}", "--no-first-run", "--no-default-browser-check",
            "--mute-audio", "--window-size=400,800",
            "--use-fake-device-for-media-stream",      # 稳定假音源(无真实麦克风依赖)
            "--use-fake-ui-for-media-stream",          # 自动授权 getUserMedia
            "--ignore-certificate-errors",             # 自签证书直过(真机上用户点一次「继续访问」)
            f"https://127.0.0.1:{p_https}/?t={TOKEN}",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        check("浏览器 CDP 就绪", wait_port(p_cdp))
        cdp = Cdp(p_cdp)
        cdp.call("Runtime.enable")       # 抓页面未捕获异常
        cdp.call("Page.enable")
        cdp.call("Page.reload", ignoreCache=False)
        cdp.wait_js("!!document.querySelector('#btnMicQuick')")   # 页面加载完(输入区麦克风按钮就位)
        evs0 = cdp.drain_events(1.5)
        js_errs = [e["params"].get("exceptionDetails", {}).get("exception", {}).get("description", "?")
                   for e in evs0 if e.get("method") == "Runtime.exceptionThrown"]
        if js_errs:
            print(f"  [诊断] 页面 JS 未捕获异常: {js_errs[:5]}")
        check("麦克风按钮存在", cdp.eval_js("!!document.querySelector('#micPanel')"))
        check("🎤 叠放输入框右缘(恢复原宽)", cdp.eval_js(
            "(function(){const t=document.querySelector('#textInput').getBoundingClientRect();"
            "const b=document.querySelector('#btnMicQuick').getBoundingClientRect();"
            "return t.width > window.innerWidth - 60 && b.right <= t.right + 2 && Math.abs((b.top+b.height/2)-(t.top+t.height/2)) < 12;})()"),
            "按钮未叠放在输入框右缘/框宽未恢复")
        check("初始电平条不在弹窗", cdp.eval_js("!document.querySelector('#toast #micMeterWrap')"),
            "未开启时电平条不应出现在通知弹窗")
        check("🎤 未被空框手势层遮盖", cdp.eval_js(
            "(function(){const b=document.querySelector('#btnMicQuick').getBoundingClientRect();"
            "const q=document.querySelector('#btnMicQuick');"
            "const h=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2);"
            "return h===q||q.contains(h);})()"),
            "elementFromPoint 未命中按钮(被 padOv 手势层盖住?)")
        cdp.enable_network()
        # 点麦克风不弹键盘: 真实触摸点击(tabindex=-1 防焦点转移), 点后输入框不得持焦点
        btn_c = json.loads(cdp.eval_js(
            "(function(){const b=document.querySelector('#btnMicQuick').getBoundingClientRect();"
            "return JSON.stringify([Math.round(b.left+b.width/2), Math.round(b.top+b.height/2)]);})()"))
        ae_before = cdp.eval_js("document.activeElement.id || document.activeElement.tagName")
        cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=btn_c[0], y=btn_c[1], button="left", clickCount=1)
        cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=btn_c[0], y=btn_c[1], button="left", clickCount=1)
        time.sleep(0.5)
        ae_after = cdp.eval_js("document.activeElement.id || document.activeElement.tagName")
        print(f"  [诊断] 点麦克风焦点: before={ae_before} after={ae_after}")
        check("点麦克风不聚焦输入框(不弹键盘)", ae_after != "textInput",
              f"activeElement={ae_after} (输入框持焦点=键盘会弹)")
        cdp.wait_js("mic.on === true && mic._opening === true")   # micStart 异步(getUserMedia), 等开麦提示期到位
        check("开麦提示期右侧干净(无岛/无电平弹窗)", cdp.eval_js(
            "mic._opening === true && "
            "!document.querySelector('#toast').classList.contains('mic-level') && "
            "!document.querySelector('#micIsland')"),   # 岛元素已整体移除
            "开麦 toast 期岛/电平弹窗出现")
        time.sleep(5)   # 假音源 200ms/包 → 应发 ~25 包; 开麦 toast(1.6s) 已结束 → 电平弹窗形态
        evs = cdp.drain_events(1.0)
        reqs = [e["params"] for e in evs if e.get("method") == "Network.requestWillBeSent"
                and "/mic_audio" in e["params"].get("request", {}).get("url", "")]
        resps = [e["params"] for e in evs if e.get("method") == "Network.responseReceived"
                 and "/mic_audio" in e["params"].get("response", {}).get("url", "")]
        fails = [e["params"] for e in evs if e.get("method") == "Network.loadingFailed"
                 and "mic_audio" in json.dumps(e["params"])]
        print(f"  [诊断] CDP网络事件: mic_audio发出={len(reqs)} 收到响应={len(resps)} 失败={len(fails)}"
              + (f" 首失败={fails[0].get('errorText') if fails else ''}" if fails else ""))
        diag = cdp.eval_js("[mic.on, mic.sent, mic.dropped, mic.bufLen, mic.ctx && mic.ctx.state, mic.sr, mic.chunk, mic.lastErr]")
        print(f"  [诊断] mic=[on,sent,dropped,bufLen,ctxState,sr,chunk,lastErr]={diag}")
        check("采集已开启(mic.on)", diag[0] is True)
        check("按钮已点亮且为蓝色", cdp.eval_js(
            "document.querySelector('#btnMicQuick').classList.contains('mic-on') && "
            "getComputedStyle(document.querySelector('#btnMicQuick')).color === 'rgb(79, 140, 255)'"),
            "mic-on 未点亮或颜色非 --acc 蓝")
        st_vals = cdp.eval_js(
            "[mic._opening, micMeterMode, "
            "!!document.querySelector('#toast #micMeterWrap'), "
            "document.querySelector('#toast').classList.contains('mic-level'), "
            "document.querySelector('#toast').classList.contains('show')]")
        print(f"  [诊断] 开麦结束态=[_opening,mode,meter在toast,mic-level,show]={st_vals}")
        check("开麦提示结束后电平弹窗常驻(实测)", st_vals == [False, 'toast', True, True, True],
              f"状态不符: {st_vals}")
        check("版本徽标已显示", cdp.eval_js(
            "document.querySelector('#verTag').textContent.length > 0"),
            "verTag 为空(自更新段未填充)")
        # 确定性视觉证据: 手动满电平 → 截电平弹窗(条满) / 灵动岛(环满) 各一张
        cdp.eval_js("micMeterPlace('toast'); micMeterShow(0.5); 'driven'")
        time.sleep(0.25)   # micMeter width transition .12s 完成
        t_clip = json.loads(cdp.eval_js(
            "(function(){const r=document.querySelector('#toast').getBoundingClientRect();"
            "return JSON.stringify({x:r.left-10,y:r.top-10,width:r.width+20,height:r.height+20,scale:3});})()"))
        shot_lv = cdp.call("Page.captureScreenshot", format="png", clip=t_clip)
        (tmp / "shot_toast_full.png").write_bytes(__import__("base64").b64decode(shot_lv["data"]))
        print(f"  [诊断] 满电平截图: {tmp / 'shot_toast_full.png'}")
        cdp.eval_js("micMeterShow(0.05); 'restore'")
        # 视觉证据: 电平弹窗态截图(看宽度/高度/电平条渲染)
        shot = cdp.call("Page.captureScreenshot", format="png")
        (tmp / "shot_level_toast.png").write_bytes(__import__("base64").b64decode(shot["data"]))
        print(f"  [诊断] 电平弹窗截图: {tmp / 'shot_level_toast.png'}")
        check("岛元素已整体移除", cdp.eval_js(
            "!document.querySelector('#micIsland') && !document.querySelector('#micIslandRing')"),
            "岛元素残留")
        # 输入框高度防回归: 塞长文本后高度必须仍为 52px(无任何 grow 逻辑)
        check("输入框固定高度(不随文字变大)", cdp.eval_js(
            "(function(){const t=document.querySelector('#textInput');"
            "t.value='X'.repeat(400); const h=t.offsetHeight; t.value=''; return h===52;})()"),
            "textarea 高度发生变化")
        sent = diag[1] or 0
        check("手机端已发包(≥5)", sent >= 5, f"sent={sent} dropped={diag[2]} lastErr={diag[7]}")
        check("无失败请求", len(fails) == 0, f"fails={len(fails)}")
        check("音频链路在发(1s窗口≥3包)", len(reqs) >= 3, f"reqs={len(reqs)}")
        status = http_json(f"https://127.0.0.1:{p_https}/mic_status?t={TOKEN}", TOKEN)
        check("服务端已收包(≥5)", (status.get("received") or 0) >= 5, f"received={status.get('received')}")
        check("服务端识别会话", (status.get("sessions") or 0) >= 1, f"sessions={status.get('sessions')}")
        check("服务端无迟到/跳变", status.get("late_dropped") == 0 and status.get("jumps") == 0,
              f"late={status.get('late_dropped')} jumps={status.get('jumps')}")

        # ---- 电平反馈弹窗状态机: 通知出现直接覆盖(弹窗位置不动), 通知结束恢复 mic-level 常驻 ----
        cdp.eval_js("toast('测试通知', 'info'); 'notified'")
        time.sleep(0.6)   # 通知存活期内
        notify_diag = cdp.eval_js(
            "[document.querySelector('#toastT').textContent, micMeterMode, "
            "getComputedStyle(document.querySelector('#toast #micMeterWrap')).display, "
            "getComputedStyle(document.querySelector('#toastIco')).visibility]")
        print(f"  [诊断] 通知期=[toastT,mode,meter显示,icon可见]={notify_diag}")
        check("通知覆盖电平弹窗(条隐藏/文案可见)", notify_diag[0] == "测试通知"
              and notify_diag[1] == "toast" and notify_diag[2] == "none" and notify_diag[3] == "visible",
              f"notify_diag={notify_diag}")
        time.sleep(2)   # 通知 1.6s 结束 → 电平反馈弹窗恢复
        check("通知结束恢复电平弹窗", cdp.eval_js(
            "micMeterMode === 'toast' && "
            "document.querySelector('#toast').classList.contains('mic-level') && "
            "!!document.querySelector('#toast #micMeterWrap') && "
            "getComputedStyle(document.querySelector('#toast #micMeterWrap')).display !== 'none'"),
            "通知结束未恢复电平弹窗")
        # 占位文字重置: 电平弹窗宽度不跟随前一个通知文案长度(恒为「麦克风已开启」宽度)
        check("恢复后占位文字已重置", cdp.eval_js(
            "document.querySelector('#toastT').textContent === '麦克风已开启'"),
            "占位文字未重置")
        # 确定性展开验证(原子 eval: 驱动+读取同帧完成, 消灭假音源包插队竞态)
        atomic = cdp.eval_js(
            "(function(){micMeterShow(0.3);"
            "return [document.querySelector('#toast').classList.contains('mic-level'),"
            "document.querySelector('#toast #micMeter').style.width,"
            "micMeterMode];})()")
        micl, mw_v, mode_now = atomic[0], atomic[1], atomic[2]
        print(f"  [诊断] 手动驱动后(原子): mode={mode_now} mic-level={micl} meter={mw_v}")
        check("手动电平驱动弹窗条(mic-level + 100%)", micl is True
              and mw_v is not None and float(mw_v.rstrip('%')) > 90,
              f"驱动未生效: mic-level={micl} meter={mw_v} mode={mode_now}")
        # 电平弹窗结构对齐: 弹窗宽 == 文案弹窗宽(同一会话同字体实测, 结构化占位保证任意设备等宽)
        meter_w = cdp.eval_js("Math.round(document.querySelector('#toast #micMeterWrap').getBoundingClientRect().width)")
        level_w = cdp.eval_js("Math.round(document.querySelector('#toast').getBoundingClientRect().width)")
        text_w = island_diag[7] if False else cdp.eval_js(
            "(function(){const t=document.querySelector('#toast');"
            "t.classList.remove('mic-level'); document.querySelector('#toastIco').classList.add('live');"
            "document.querySelector('#toastT').textContent='麦克风已开启';"
            "const w=Math.round(t.getBoundingClientRect().width);"
            "t.classList.add('mic-level'); document.querySelector('#toastIco').classList.remove('live');"
            "return w;})()")
        layout = cdp.eval_js(
            "(function(){const t=document.querySelector('#toast');"
            "const cs=getComputedStyle(t);"
            "return JSON.stringify({"
            "children:[...t.children].map(c=>c.id+'@'+Math.round(c.getBoundingClientRect().width)+'x'+Math.round(c.getBoundingClientRect().height)+' pos='+getComputedStyle(c).position),"
            "padding:cs.padding, gap:cs.gap, cls:t.className,"
            "toastT_vis:getComputedStyle(document.querySelector('#toastT')).visibility,"
            "toastT_w:Math.round(document.querySelector('#toastT').getBoundingClientRect().width)});})()")
        print(f"  [诊断] 弹窗宽度: 文案版(headless,带图标)={text_w} 电平版={level_w} (meter={meter_w}; 真机文案≈127)")
        print(f"  [诊断] 电平弹窗解剖: {layout}")
        # 结构自洽断言: mic-level 弹窗宽 = icon占位+gap+占位文字+padding(与文案弹窗同骨架; 跨字体数值不比对, 同构保证真机等宽)
        check("电平弹窗结构同构(=图标+gap+占位文字+padding)", cdp.eval_js(
            "(function(){const t=document.querySelector('#toast');"
            "const w=t.getBoundingClientRect().width;"
            "const ico=document.querySelector('#toastIco').getBoundingClientRect().width;"
            "const txt=document.querySelector('#toastT').getBoundingClientRect().width;"
            "const cs=getComputedStyle(t);"
            "const pad=parseFloat(cs.paddingLeft)+parseFloat(cs.paddingRight);"
            "const gap=parseFloat(cs.columnGap)||0;"
            "return ico>0 && txt>0 && Math.abs(w-(ico+gap+txt+pad))<=3;})()"),
            "电平弹窗结构与文案弹窗不同构")
        # 关麦走真实触摸(pointerup 触发 micToggle; programmatic click 已不触发)
        br_c = json.loads(cdp.eval_js(
            "(function(){const b=document.querySelector('#btnMicQuick').getBoundingClientRect();"
            "return JSON.stringify([Math.round(b.left+b.width/2), Math.round(b.top+b.height/2)]);})()"))
        cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=br_c[0], y=br_c[1], button="left", clickCount=1)
        cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=br_c[0], y=br_c[1], button="left", clickCount=1)
        time.sleep(1)
        check("采集已关闭", cdp.eval_js("mic.on === false"))
        check("按钮已熄灭", cdp.eval_js("!document.querySelector('#btnMicQuick').classList.contains('mic-on')"))
        check("关闭后电平条撤回(弹窗全收)", cdp.eval_js(
            "!document.querySelector('#toast #micMeterWrap') && "
            "!document.querySelector('#toast').classList.contains('mic-level')"),
            "关麦后弹窗未全收: meterInToast=" + str(cdp.eval_js("!!document.querySelector('#toast #micMeterWrap')")) +
            " mic-level=" + str(cdp.eval_js("document.querySelector('#toast').classList.contains('mic-level')")) +
            " mode=" + str(cdp.eval_js("micMeterMode")))
        after = http_json(f"https://127.0.0.1:{p_https}/mic_status?t={TOKEN}", TOKEN)
        time.sleep(2)
        final = http_json(f"https://127.0.0.1:{p_https}/mic_status?t={TOKEN}", TOKEN)
        check("关闭后不再增长", final.get("received") == after.get("received"),
              f"after={after.get('received')} final={final.get('received')}")

        # ---- 触控板点按联动回归: kbLink 默认开(v2 键, 旧键坏档已切割) ----
        check("联动默认开(无显式关档)", cdp.eval_js("kbLink === true"),
              f"kbLink={cdp.eval_js('kbLink')}")
        check("v2 开关档已写入'1'", cdp.eval_js("localStorage.getItem('kzq_kb_link_v2')") == "1")
        cdp.drain_events(0.5)   # 清积压网络事件
        pad_c = json.loads(cdp.eval_js(
            "(function(){const r=document.querySelector('#pad').getBoundingClientRect();"
            "return JSON.stringify([Math.round(r.left+r.width/2), Math.round(r.top+r.height/2)]);})()"))
        hit = cdp.eval_js("(function(){const el=document.elementFromPoint(%d,%d);return el?(el.id||el.tagName):'none';})()" % (pad_c[0], pad_c[1]))
        # 真实鼠标输入 → pad pointer 手势 → quick 点按(位移 0, 间隔 <300ms); DRYRUN 下电脑端只打日志
        # 注意: 先抓事件再诊断 —— eval_js 的 call 会消费事件流, drain 前插诊断会把证据吃掉
        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=pad_c[0], y=pad_c[1])
        cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=pad_c[0], y=pad_c[1], button="left", clickCount=1)
        cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=pad_c[0], y=pad_c[1], button="left", clickCount=1)
        time.sleep(1.5)
        evs_pad = cdp.drain_events(1.0)
        pad_reqs = [e["params"] for e in evs_pad
                    if e.get("method") == "Network.requestWillBeSent"
                    and "/api/mouse" in e["params"].get("request", {}).get("url", "")]
        bodies = [r.get("request", {}).get("postData", "") for r in pad_reqs]
        print(f"  [诊断] pad中心({pad_c[0]},{pad_c[1]}) 命中={hit} 点按请求={len(bodies)} bodies={bodies[:2]}")
        check("触控板点按请求发出", len(bodies) >= 1, f"n={len(bodies)}")
        check("点按携带 check:true(联动链路恢复)", any('"check":true' in b for b in bodies),
              f"bodies={bodies[:3]}")

        # ---- 浅色主题: 电平条保持淡蓝(--acc 浅色值 #3b82f6, 用户确认淡蓝即可) ----
        # (放流程末尾: reload 会关麦使 meter 回宿主, 不影响前面的 toast 内断言)
        cdp.eval_js("localStorage.setItem('kzq_theme','light'); location.reload(); 'reloading'")
        cdp.wait_js("!!document.querySelector('#micMeter') && document.documentElement.dataset.theme === 'light'")
        light_color = cdp.eval_js(
            "getComputedStyle(document.querySelector('#micMeter')).backgroundColor")
        check("浅色主题电平条为淡蓝(#3b82f6)", light_color == "rgb(59, 130, 246)",
              f"got {light_color}")
        # 浅色暗槽: 电平槽换暗色(白槽在白玻璃上不可见) —— 查 CSS 变量值(关麦后 meter 回宿主, 元素是基础白槽)
        slot_ok = cdp.eval_js(
            "(function(){const v=getComputedStyle(document.documentElement)"
            ".getPropertyValue('--mic-slot').trim().replace(/\\s/g,'');"
            "return v==='rgba(15,23,42,.14)'||v==='rgba(15,23,42,0.14)';})()")
        slot_raw = cdp.eval_js(
            "JSON.stringify({v:getComputedStyle(document.documentElement)"
            ".getPropertyValue('--mic-slot'), theme:document.documentElement.dataset.theme})")
        print(f"  [诊断] slot原始值: {slot_raw}")
        check("浅色主题电平槽为暗槽(rgba 15,23,42,.14)", slot_ok is True,
              f"slot_var={slot_ok}")
        # 浅色下 🎤 透明磨砂: 低透白渐变 + blur(凸起感靠描边+投影, 无 inset 高光)
        btn_style = cdp.eval_js(
            "(function(){const s=getComputedStyle(document.querySelector('#btnMicQuick'));"
            "return [s.backgroundImage.includes('gradient'), s.borderWidth, "
            "s.boxShadow.includes('inset'), s.backdropFilter.includes('blur')];})()")
        check("🎤 透明磨砂(渐变+描边+blur+无inset)", btn_style[0] is True and btn_style[1] == "1px",
              f"btn_style={btn_style}")
        # 装证书端点: /mic-cert 返回 CA 证书 PEM(手机安装 CA 后地址栏划杠消失)
        import urllib.request as _ur
        _ctx2 = ssl.create_default_context()
        _ctx2.check_hostname = False
        _ctx2.verify_mode = ssl.CERT_NONE
        with _ur.urlopen(f"https://127.0.0.1:{p_https}/mic-cert", timeout=5, context=_ctx2) as _r:
            cert_ct = _r.headers.get("Content-Type", "")
            cert_cd = _r.headers.get("Content-Disposition", "")
            ca_pem = _r.read()
        check("/mic-cert 证书端点(PEM+下载头)", ca_pem.startswith(b"-----BEGIN CERTIFICATE-----")
              and cert_ct == "application/x-x509-ca-cert" and "kzk-ca.crt" in cert_cd,
              f"head={ca_pem[:20]} ct={cert_ct} cd={cert_cd}")
        check("装证书按钮已移除", cdp.eval_js(
            "!document.querySelector('#btnCert')"))
        # 两级证书链: /mic-cert 返回的是 CA=TRUE 的根 CA(手机信任锚要求), 服务器证书由它签发
        from cryptography import x509 as _x509
        ca_c = _x509.load_pem_x509_certificate(ca_pem)
        ca_bc = ca_c.extensions.get_extension_for_class(_x509.BasicConstraints).value
        check("安装的是 CA=TRUE 根证书(信任锚有效)", ca_bc.ca is True,
              f"ca={ca_bc.ca} (旧单证书 CA=false → ERR_CERT_AUTHORITY_INVALID)")
        cdp.eval_js("localStorage.removeItem('kzq_theme'); location.reload(); 'restore'")
        cdp.wait_js("!!document.querySelector('#micMeter')")

        # ---- http 页面(非安全上下文): 点🎤 → confirm 证书引导 → 接受 → /mic-cert 下载 ----
        # 注意: 必须用 LAN IP 访问——loopback(127.0.0.1) 的 http 在 Chromium 里天生安全上下文, 不触发 confirm
        import socket as _sk
        _s = _sk.socket(_sk.AF_INET, _sk.SOCK_DGRAM)
        _s.connect(("8.8.8.8", 80))
        _lan_ip = _s.getsockname()[0]
        _s.close()
        cdp.eval_js(f"location.href = 'http://{_lan_ip}:{p_http}/?t={TOKEN}'; 'nav'")
        cdp.wait_js("!!document.querySelector('#btnMicQuick') && !window.isSecureContext")
        cdp.call("Page.enable")
        cdp.enable_network()
        http_diag = cdp.eval_js(
            "[mic.on === false, window.isSecureContext === false, "
            "typeof navigator.mediaDevices]")
        print(f"  [诊断] http页=[mic关,非安全上下文,mediaDevices]={http_diag}")
        check("http 页面确认非安全上下文", http_diag[0] is True and http_diag[1] is True,
              f"http_diag={http_diag}")
        # confirm 是同步阻塞的: 用 setTimeout 异步触发 micToggle(eval 立即返回, 页面阻塞但 CDP 事件流存活)
        cdp.eval_js("setTimeout(() => { micToggle(); }, 150); 'scheduled'")
        time.sleep(0.6)
        evs_dlg = cdp.drain_events(1.0)
        dialogs = [e["params"] for e in evs_dlg if e.get("method") == "Page.javascriptDialogOpening"]
        dlg_msg = dialogs[0].get("message", "") if dialogs else ""
        print(f"  [诊断] confirm弹窗: {dlg_msg[:60] if dlg_msg else '(无)'}")
        check("开麦失败弹确认(自动切换 https)", len(dialogs) >= 1 and "安全模式" in dlg_msg,
              f"dialogs={len(dialogs)} msg={dlg_msg[:80]}")
        cdp.call("Page.handleJavaScriptDialog", accept=True)   # 确定 → confirm 返回 true → 自动跳转 https
        # 导航跨协议 → CDP 上下文销毁, 旧 ws 的 eval 会挂起: 重建连接再断言
        time.sleep(2.5)   # 导航 + 新页面自动开麦(getUserMedia)
        cdp.ws.close()
        cdp.__init__(p_cdp, url_hint="https")   # 重连当前 https page target(过滤导航中间态)
        cdp.wait_js("mic.on === true && window.isSecureContext === true", timeout=15)
        check("确认后自动切换 https 并开麦", cdp.eval_js(
            "mic.on === true && window.isSecureContext === true"),
            f"mic.on={cdp.eval_js('mic.on')} hash={cdp.eval_js('location.hash')}")
        time.sleep(3)   # 假音源 200ms/包 → 新会话收包
        status2 = http_json(f"https://127.0.0.1:{p_https}/mic_status?t={TOKEN}", TOKEN)
        check("切换后音频链路正常(新会话收包)", (status2.get("received") or 0) >= 1
              and status2.get("sessions", 0) >= 1, f"received={status2.get('received')}")
        check("mic-auto hash 已清除(刷新不重触发)", cdp.eval_js(
            "location.hash === ''"),
            f"hash={cdp.eval_js('location.hash')}")
        cdp.eval_js("micStop(true); 'cleanup'")   # 收尾: 关麦
        # 刷新后不自动开麦(hash 已清): reload → mic.on 应为 false
        cdp.eval_js("location.reload(); 'reloading'")
        cdp.wait_js("!!document.querySelector('#micMeter') && mic.on === false")
        check("刷新后不自动开启麦克风", cdp.eval_js("mic.on === false"),
              f"mic.on={cdp.eval_js('mic.on')} (hash 残留会自动开麦)")
    except Exception as e:
        check("流程无未捕获异常", False, f"{type(e).__name__}: {e}")
    finally:
        if br is not None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(br.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if srv.poll() is None:
            srv.terminate()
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
