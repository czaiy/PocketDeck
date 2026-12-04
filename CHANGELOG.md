# Changelog

## 2026-12-05 — 🐛 修复⑫：手机打英文字母触发电脑中文输入法（注入文本统一 KEYEVENTF_UNICODE 直通）

### 用户反馈与定位
- 手机端输入英文字母(dfdd...)会触发电脑端中文输入法(拼音组合框吃字母);
- 切英文兜底机制(`_ime_ensure_english`, stream_input 每条都调)历史触发 **0 条日志** ——
  `WM_IME_CONTROL` 的 GET/SETCONVERSIONMODE 对现代 TSF 输入法(微软拼音+Chromium)读数
  失效返回假值, 代码误判「已是英文直通」直接跳过, 从未真正切过;
- 而中文注入一直正常: pynput `KeyCode._parameters` 对非 ASCII(VkKeyScan 不命中)走
  KEYEVENTF_UNICODE(VK_PACKET) 产生 WM_CHAR 不经 IME —— 实证该通道绕过输入法;
  ASCII 字母/数字被 VkKeyScan 映射成真实 VK 码才被输入法拦截。

### 修复（server.py）
- 新增 `_kb_send_unicode` + `_kb_type_text`: 注入文本替代 `_KB.type`, **全部字符强制
  KEYEVENTF_UNICODE 直通**(代理对逐 UTF-16 码元发), 控制符退回真实按键(\n=Enter,
  \t=Tab, \b=Backspace, \r 丢弃); 三处注入点(锚定编辑/失明应用/相对模式)全部替换;
- 只影响注入动作本身, 不切换/不恢复输入法状态 —— 天然满足「只在手机输入时生效」;
  `_ime_ensure_english` 保留作回车/方向键防吃的兜底。

### 验证（重启后真机, Win11 记事本前台）
- POST /api/stream `{ins:"kzq ime test 123"}` → 字母+数字+空格全部直落, 无拼音组合 ✓;
- `{ins:"中文回归OK"}`(UTF-8 客户端) → 中文直落同一通道 ✓(首测 `????` 为测试命令
  PowerShell body 编码问题, 非通道问题);
- 修复⑪补充(同步光标): applyReadback preserve 路径改「光标原本在旧文本末尾 → 跟随到
  新文本末尾」(oldCaret >= oldLen), 空框同步并入该分支; 用户实测 sdsdsd(37→48字)光标
  停在 37 卡在新增文字前的场景由此修复; 刻意定位在中段仍保留原位。node 单测 9/9。

## 2026-12-05 — 🐛 修复⑪：文字同步后手机光标落在最前面（对账空框保留 0 + provider 谎报 caret=0）

### 用户反馈与定位
- 文字同步完成后手机端光标应在文字末尾, 实测总在最前面, 接着打字全插在开头;
- 链路: applyReadback 是所有同步的唯一入口, 光标决策两条路径 ——
  1) **对账/显式同步(preserveCaret=true)**: 保留手机光标原位, 但手机框为空时
     oldCaret=0 从来不是刻意定位, 同步进文字后光标钳制在 0 = 最前(确定性 bug,
     1583 行早算了 wasEmpty 但 preserve 路径没用);
  2) **聚焦预填(preserveCaret=false)**: 无条件信电脑端 caret —— TextPattern 若遇
     provider 谎报(自绘框架把整个文档当 selection 返回, off 恒 0), 带草稿的输入框
     预填后光标也在最前(隐患, 未实测到实例)。

### 修复
1. static/index.html `applyReadback`: preserve 路径加 `wasEmpty → cp = lastSynced.length`
   —— 空框对账同步完成后光标=文字末尾; 非空框刻意定位保留原语义不变;
2. server.py `_uia_focus_text_read_impl`: TextPattern 选区首尾端点与 DocumentRange
   全等 → 判「provider 未报真实光标」→ caret=None, 走既有盲区兜底(空框预填放末尾,
   不动电脑光标), 杜绝谎报 0 被当真值。

### 验证
- node 单测提取真实 applyReadback 跑 7 场景: 空框对账→末尾 ✓ / 非空框保留中段 ✓ /
  刻意定位在头保留 0 ✓ / 预填采用 PC caret ✓ / 预填盲区空框→末尾 ✓ / 非空框保持 ✓ /
  空→空 ✓ (7/7, artifacts\test_apply_readback.js);
- 服务端重启加载补丁(实例 6:52:42), focus_read 冒烟正常;
- 遗留: WeChat composer TextPattern 是否谎报 0 未实测(窗口已关), 只读探针
  artifacts\probe_caret.py 备用; 手机端需刷新页面加载新 JS。

## 2026-12-05 — 🐛 修复⑩：进群聊/切会话误弹键盘（兜底2 加距离门槛, 方案A）

### 复现与定位
- 用户反馈: 点群聊进入会话界面手机必弹键盘 —— 点击落在会话列表项上, 不是输入框;
- 链路实锤: 主循环候选(列表容器 Group)被修复②编辑器校验正确跳过, 兜底1 容器内无
  composer 不参与; **兜底2「几何落空读焦点元素」读到的正是微信打开会话后自动聚焦的
  composer Edit** —— 它天然过候选门槛(Edit, ro=False) → 收编 → `input:xxx` → 弹。
  兜底2 无法区分「对话框输入框出现在点击点旁」(想要) 和「导航点击后既有输入框自动
  聚焦」(误弹)。修复⑦验证记录早已预留: 「残余弹键盘来自兜底2+composer, 方案B 范畴
  未实施」, 本次以方案A 落地。

### 修复（server.py `_uia_hit_test_impl` 兜底2）
- 新增 `_rect_dist_px` + 常量 `FOCUS_RESCUE_NEAR_PX = 120`;
- 兜底2 收编前读焦点元素自身 `BoundingRectangle`, **要求矩形包含点击点或距点击点
  ≤ 120px** 才收编; 超距视为页面自动聚焦, 日志: `焦点元素距点击点 Npx > 120,
  判定页面自动聚焦, 兜底2 不收编(方案A)`; 矩形读不到时从宽保留旧兼容;
- 已知边界: 点「新建聊天」等输入框出现在点击点远端的合法场景会漏弹, 需再点输入框
  本体一次（贴合「点了什么弹什么」直觉, 与修复⑦行为变化同方向）。

### 验证（重启后真实链路, 微信 4.x D:\微信\Weixin）
- T1 点群聊「双人成行」列表项 → composer 自动聚焦距点击点 210px → 拦, label='' 不弹 ✓;
- T4 点「文件传输助手」→ 553px → 拦, label='' 不弹 ✓;
- T2 点 composer 本体 → `input:三人成行…` 仍弹 ✓;
- T3 点搜索框本体 → `input:搜索` 仍弹 ✓;
- （测试插曲: T3 首次失败是微信窗口被切到后台所致, 置前后复测通过, 与改动无关。）

## 2026-12-01 — 🐛 修复⑨：遥控导航被虚拟「[页面滚动]」候选无限空转卡死

### 复现与定位
- 微信遥控按方向键到列表边缘时，方向无候选兜底会发物理方向键并返回虚拟
  「[页面滚动]」候选（start_rect 处）——列表已到边界时物理键不再带来新内容，
  每次按键都虚掷一次物理键并重复虚拟候选，箭头永远到不了别的区域
  （实测: 微信会话列表顶部连按 up ×8 全部虚拟，到不了侧栏按钮）。

### 修复（server.py `_spatial_nav_impl` 方向无候选兜底）
- **连续虚拟防卡死**：同方向 6 秒内的重复虚拟不再发送（返回 moved=False → 手机端
  报「已到边缘」，焦点框停在原位）；真实候选聚焦成功时清除标记，换方向/超窗后
  仍会重发一次探测（列表内容可能已被外部改变）；
- **限定非 Chromium 前台**：抖音等 Chromium 应用的虚拟候选是真实滚动切换（每次物理键
  都有新内容），抑制会吃掉滚动步——只对原生应用（Qt/Win32）生效。

### 验证（重启后真实链路）
- 微信会话列表边缘连按 up ×8：第 1 发出虚拟探测，2-8 全部「已到边缘」（不再无限空转）✓；
- 边缘抑制后按 down：真实候选（搜索 Edit）立即恢复聚焦 ✓；
- 抖音 Chromium 路径结构性豁免 ✓。

## 2026-12-01 — 🐛 修复⑧扩展：微信遥控 OK 切「通讯录」视图不生效（Qt 前台全类型直点）

### 复现与定位
- 修复⑧后 OK 能打开会话列表联系人，但遥控选中侧栏「通讯录」按钮按 OK，视图不切换
  （截图实证: 焦点框画在别的图标上/视图停在聊天页）；
- 根因同源: Qt 自绘控件的 UIA Invoke **「调用成功但无效果」**不止列表项——侧栏按钮同样
  中招（修复⑧只覆盖了 ListItem/DataItem/TreeItem）；
- 另实测导航会被虚拟「[页面滚动]」候选穿插卡步（down 一半步数耗在虚拟候选上），
  到不了目标时用 zone_set 直切区域绕过 —— 虚拟候选排序问题另案。

### 修复（server.py `_spatial_activate_impl`）
- 新增 **Qt 前台判定**（前台窗口类名 `Qt*`，ctypes GetClassName）：Qt 前台跳过
  Invoke/Toggle/SelectionItem 模式尝试，**所有类型直接物理点击元素中心**（Qt 控件唯一
  可靠的原生激活方式），日志：`spatial Qt 前台物理点击激活`；非 Qt 前台行为不变。

### 验证（重启后真实链路 + 截图）
- zone_set SIDEBAR → left 进图标栏 → up 到「通讯录」按钮 → OK → **微信真实切换到通讯录
  视图**（截图: 通讯录图标高亮, 联系人分组列表显示, 焦点框 rect=[760,365,820,401] 本体）✓；
- 豆包/DSH（非 Qt 前台）行为不变 ✓。

## 2026-12-01 — 🐛 修复⑧：微信遥控 OK「已激活当前元素」却无反应（列表项直点激活）

### 复现与定位（受控点击 + 截图实证）
- 置前微信遥控, zone_set SIDEBAR → 高亮落在联系人 ListItem → OK 返回「已激活当前元素」
  但微信无任何反应（截图实证: 会话面板空态）；
- 根因: `SelectionItem.Select()` 在 Qt 列表项上**调用成功但无效果**，提前 `return True`
  挡住了物理点击兜底 —— 联系人这种列表项的原生激活方式就是真实点击；
- 连带发现: 智能导航 down 会被虚拟「[页面滚动]」候选卡死（同矩形反复选中, 到不了联系人
  列表深处），需 zone_set SIDEBAR 直切区域绕过 —— 另案待修。

### 修复（server.py `_spatial_activate_impl`）
- ListItem/DataItem/TreeItem 类型跳过 Invoke/Toggle/SelectionItem 模式尝试，直接**物理
  点击元素中心**激活（列表项的原生激活方式），日志：`spatial 列表项物理点击激活`。

### 验证（重启后真实链路 + 截图）
- zone_set SIDEBAR → 高亮联系人 → OK → **微信真实打开该会话**（截图: 聊天区显示历史
  消息+输入框, 列表项高亮）✓；
- 微信搜索框本体点击 → 弹键盘 ✓；豆包/DSH composer 回归 ✓（同日修复①-⑦ 全部保持）。
- 已知边界: 导航被虚拟滚动候选卡死的问题未修（另案）。

## 2026-12-01 — 🐛 修复⑦：微信点联系人激活搜索栏并弹键盘（兜底1 改自然焦点验证，不再主动 SetFocus）

### 复现与定位（受控点击实锤）
- 置前微信(Qt5, Qt51514QWindowIcon) 点会话列表 (950,553) → `label='搜索'` 弹键盘，
  点击后自然焦点 = `mmui::XValidatorTextEdit` 搜索 Edit——**是兜底1 亲手 SetFocus 的**；
- 链路：主循环会话列表容器 Group (mmui::ChatSessionList 等 ×9) 被修复②编辑器校验跳过
  （主循环干净）→ 兜底1「容器内就近命中 Edit」在会话列表容器子树里就近命中**列表顶部
  过滤搜索框**（真 Edit，ro=False）→ SetFocus 真的激活微信搜索栏 → 弹。

### 修复（server.py `_nearest_edit_label`）
- 删除主动 `SetFocus`；改为**自然焦点验收**：找到的 Edit 必须正持有自然焦点（自然焦点
  在候选子树内/相等，8 层祖先链判定）才收编，按距离近→远逐个验收；均不持焦点 → 不收编
  （日志：`容器内就近 Edit 均未持自然焦点, 不收编`）；焦点读不到/读不准 → 从宽放行。

### 验证（重启后真实链路）
- 微信点联系人：兜底1 三次拒绝搜索框（均未持自然焦点）→ 搜索栏不再被激活 ✓；残余弹键盘
  来自兜底2+composer（微信打开会话自动聚焦输入框，属方案 B 范畴，未实施）；
- 微信搜索框本体点击 → `input:搜索` 弹 ✓（真目标不受影响）；
- 豆包/DSH composer → `input:tiptap` / `input:发消息…` ✓（主循环 Chromium 路径无回归）；
- Explorer 面包屑项 → 不弹 ✓（修复⑤ 回归）；地址栏空白 → `input:地址栏` ✓；
- 盘符双击不弹由门槛排除（修复⑥ `属性伪Edit` 拒绝日志实证）结构性保证，兜底1 改造只会更严。
- 已知行为变化：点输入框**边距**（非输入框本体）且应用不自动聚焦时不再弹键盘——更贴合
  「点了什么弹什么」的直觉，如需旧行为再反馈。

## 2026-12-01 — 🐛 修复⑥：双击打开盘/文件必弹键盘（Explorer 属性伪 Edit 全路径排除 + 几何意图接受限定 Chromium）

### 用户反馈与规律实测
- 文件夹里打开文件「有时弹有时不弹」；打开 C:/D: 盘必弹。规律 = 双击第一击点在哪个属性上：
  Explorer 文件项在 UIA 里是一组属性 Edit（cls='UIProperty'），「名称」(System.ItemNameDisplay,
  支持 F2 改名) 上报 **IsReadOnly=False** → 过门槛 → SetFocus 验证失败(单击焦点在 ItemsView)
  → 「读回未确认→按几何意图接受」收编 → 弹；「类型/已用空间」等 ro=True → 拒 → 不弹。
  盘符磁贴的名称 Edit 盖住主体 → 双击必中 → 必弹（22:04-22:11 六次同款日志）。

### 修复（server.py）
1. `_candidate_from` 全路径排除属性伪 Edit：`aid` 以 `System.` 开头或 `cls=='UIProperty'`
   → 拒绝。这些伪 Edit 从不是打字目标（真输入走地址栏 TextBox/搜索框），主循环/兜底1/
   兜底2 一并生效。首版只加「几何意图接受限定 Chromium」被兜底1 复活（同容器内另一块盘
   的名称 Edit ro=False）实证必须全路径排除；
2. 几何意图接受（读回未确认分支）限定 **Chromium 前台**——该兜底的设计对象就是 Chromium
   contenteditable；非 Chromium 的 SetFocus 验证失败 = 元素不接受真键盘焦点 → 不收编并记入
   blocked_rids 防兜底1 复活；
3. 兜底1 `_nearest_edit_label` 加 `skip_rids` 过滤；
4. 光标元素预检（修复⑤）改双向关系判定：光标下控件是候选的祖先容器时也算命中——修复
   「ElementFromPoint 报容器不报叶」误挡真实输入框（搜索框实测）。

### 验证（重启后真实链路四场景）
- T1 双击盘符两连击 → 均 `ok` 不弹 ✓（门槛日志：`属性伪Edit(System.*/UIProperty)` 拒绝）；
- T2 豆包 composer → `input:tiptap` ✓；T3 DSH composer → `input:发消息…` ✓；
- T4 点搜索框(原生 Edit) → `input:在 此电脑 中搜索` 弹 ✓（双向判定无误挡）。

## 2026-12-01 — 🐛 修复⑤：点资源管理器面包屑/标题栏行误弹键盘（主循环加光标元素预检）

### 用户反馈与实测定位
- 点文件夹标题栏（面包屑行 y≈71-95）弹键盘：Win11 面包屑行在 UIA 里与「地址栏 TextBox
  Edit」是**独立元素**但矩形叠在同一行 —— 点面包屑项时面包屑 Group 被 ro 拒，同矩形内的
  地址栏 Edit 在主循环被收编（21:14:16/38、21:15:28 三次 label='地址栏'）。
- 探针验证：点面包屑项后自然焦点=文件列表 ListItem，不在地址栏 TextBox 子树；但自然焦点
  信号在重复交互下不可靠（hit_test 自身 SetFocus 会污染 Explorer 焦点记忆）。

### 修复（server.py hit_test 主循环）
- 改用**光标元素预检**：物理点击刚发生在光标处，ElementFromPoint 读到的就是这次点击的
  真实控件 —— 与候选无祖先/后代关系（20 层内）= 点的是别的控件 → 跳过候选并记入
  `blocked_rids`（兜底1「容器内就近」不再把跳过的候选当容器复活——首版即被此路径复活）；
- 仅非 Chromium 前台启用（Chromium ElementFromPoint 命中窗口框架不可信，见函数头注释），
  Chromium 系（豆包/DSH）行为不变。

### 验证（重启后真实链路）
- T1 Explorer 面包屑项(611,104) → `光标下控件非候选(TextControl/'此电脑'), 跳过` → ok **不弹** ✓；
- 地址栏空白处(1300,104, Explorer 置前) → 光标下即 TextBox → `input:地址栏` **弹** ✓
  （与 Win11 原生一致：点空白进入地址编辑）；
- T2 豆包 composer → `input:tiptap` ✓、T3 DSH composer → `input:发消息…` ✓（无回归）。
- 服务已重启生效。

## 2026-12-01 — 🐛 修复④：打字后点击后面位置，电脑光标被拉回前面（盲区账目被注入片段覆盖）

### 用户反馈
- 打字后手机端点击后面的位置，电脑端光标向前移动，到不了点击的位置。

### 根因（链路实测定位）
- 点击定位链路：tap → selectionchange → requestCursor(P) → 80ms 防抖 → `/api/stream {at:
  gIndexOf(lastSynced, P)}` → 服务端 `_srv_move(at, absolute)`；
- 客户端换算忠实（E1: 100 字镜像点 90 → `锚点at=90` 精确）；
- **根因在服务端盲区编辑路径**：豆包等盲区应用（caret 未知）每次打字走「就近应用」后
  把账目记成 `_SRV_BUF = ins; _SRV_CARET = _g_len(ins)` —— 镜像缩成最后一小段注入文本；
  之后纯定位 `{at}` 被 `clamp(at, _g_len(_SRV_BUF))` 钳制（server.py:961）→ 点击位置
  越靠后，光标越被拉回 buf 末端之前 —— 即「向前移动」。

### 修复（server.py stream_input 盲区编辑路径，仅此一处）
- 盲区就近应用后账目重置为失明态：`_SRV_BUF = ""`、`_SRV_CARET = None`、`_SRV_FULL = False`
  （不再记成 ins）。失明账目下纯定位走「Ctrl+Home 锚定 + 原始 at 在真实文本上精确落位」
  （不经 buf 钳制）；已记账光标下的编辑仍走相对差值，链路不变。

### 验证
- 进程内打桩 5 场景：盲区编辑只注入文本+账目保持失明态 ✓；纯定位 at=60 → 锚定字段头 +
  right×60（修复前为 right×1 被钳）✓；已记账编辑走相对差值 ✓；中段替换锚定重放 ✓；reset ✓；
- 客户端 E1-E3 回归（真实页面 + 服务端日志）：`锚点at=90` / `锚点at=3`(emoji 字形簇) /
  stale 采纳后 `锚点at=30` 全部与预期一致 ✓；
- 服务已重启生效（PID 23572）。

## 2026-12-01 — 🐛 修复③：聚焦同步后光标跳到最前面（空框预填 caret 未知 → 放末尾）

### 用户反馈
- 点击聚焦同步后，手机框光标老是跑到最前面，不符合输入逻辑。

### 根因
- `applyReadback` 的 caret 未知分支（叶子读取/盲区应用 caret=null，豆包必中）兜底
  `min(oldCaret, len)`；点击聚焦时手机框是**空的**（oldCaret=0），读回填入全文后
  光标 = min(0, len) = 0 → 跳到开头；此时打字锚定字段头注入，整段插在最前。

### 修复（static/index.html applyReadback）
- 记录预填前是否空框（`wasEmpty`）：caret 未知时空框预填 → 光标放**末尾**（贴合
  「点开聊天接着打字」逻辑）；非空框对账 → 保持原位（原行为不变）；
- PC caret 已知（TextPattern 读到）→ 仍用 PC caret；preserveCaret 周期对账路径不变。

### 验证（页面内直驱 applyReadback）
- 空框预填 caret=null → 光标=末尾 + caretAtEnd=true ✓；
- 非空框对账 caret=null → 光标保持原位(4/4) ✓；
- caret=2 → 光标=2 ✓；preserveCaret → 光标=7 ✓。
- index.html mtime 已联动，手机 30s 内自动刷新生效。

## 2026-12-01 — 🐛 修复②：TG 点侧边栏误弹键盘（hit_test 增加编辑器性质校验）

### 根因（只读探针 + 受控点击实锤）
- TG(Qt6) 容器 Group 的 IsReadOnly=false（与 Chromium 系相反），能通过 `_candidate_from`
  门槛；且 `Ui::ElasticScroll` 等容器 **SetFocus 成功、HasKeyboardFocus=true** ——
  `_focus_verify` 返回 True，hit_test 按验证成功直接收编 → 点侧边栏群聊被当成
  「点输入框」弹键盘。
- TG composer 根本不在 UIA 树里（1108 节点：880 DataItem + 仅 2 个搜索 Edit，无
  TextPattern 控件），焦点元素兜底在 TG 走不通，肇事的就是主候选循环。
- 对照矩阵：豆包 tiptap Group(TextPattern=True) 应收编 / DSH composer(Edit) 应收编 /
  TG 容器 Group(无 TextPattern 无特征词) 不应收编。

### 修复（server.py hit_test 候选循环）
- 门槛通过后增加**编辑器性质校验**：Edit/ComboBox/Document 天然算；Group/其它需
  **TextPattern 可用**（Chromium contenteditable 有、Qt 容器没有）或命中
  `_LEAF_EDITOR_MARKS`/`FOCUS_EDITOR_HINTS` 特征词；不满足 → 跳过该候选（日志
  「非编辑器候选跳过(容器防误弹)」）。验证成功/读回未确认两个收编分支都受此约束。

### 验证（重启后真实链路双向 E2E）
- TG 侧边栏点击(614,496)：6 个容器 Group 全部「非编辑器候选跳过」，焦点元素 ListItem
  被拒 → `label=''` → 返回 ok **不弹** ✓；
- 豆包 composer 点击(1050,901)：仍返回 `input:tiptap prosemirror prosemirror` ✓（修复①
  无回归）；TG 消息列表点击也正确不弹 ✓。

## 2026-12-01 — 🐛 修复①：豆包点输入框不弹键盘（IsReadOnly 门槛误杀 tiptap Group）

### 根因（UIA 联动链实测）
- 豆包 composer 是 tiptap/ProseMirror 富文本编辑器，CEF 暴露为 **Group** 且
  **IsReadOnly=true**；`_candidate_from` 的 IsReadOnly 一票否决把 20 个几何候选 +
  焦点元素兜底全部拒掉 → hit_test label='' → 键盘联动永远不弹。
- 三方对照：豆包(CEF) Group ro=true 全拒（不弹）；DSH Group ro=true 拒但 composer 是真
  Edit → 焦点兜底命中（正确弹）；TG(Qt) 容器 Group ro=false 全过 → 「读回未确认→按几何
  意图接受」把容器当输入框收编（误弹，另案）。

### 修复（server.py `_candidate_from`）
- IsReadOnly=true 拒绝前按 `_LEAF_EDITOR_MARKS`（prosemirror/tiptap/cm-editor/
  ql-editor/public-drafteditor）放行——与读回路径 `_uia_try_leaf_editor_read` 的门槛前置
  同因同解（2634 注释），与扫描层口径一致（4072 注释「IsReadOnly 滤网只用于 Document」）；
  aid/cls/name 读取前移供特征判定。

### 验证（重启服务后真实链路）
- E2E：鼠标移至豆包 composer(1050,901) → `/api/mouse{click,check}` → 返回
  **`input:tiptap prosemirror prosemirror`** → 手机弹键盘；
- 点击后 focus_read 叶子读取衔接正常（`chromium 文本同步(N字, 转盲区锚定)`）；
- 非编辑器 Group（DSH/TG/消息列表）仍按原口径拒绝，行为不变。

## 2026-12-01 — ✂️ 麦克风失败弹窗文案精简（三条全部缩短）

- ① http 页 confirm：`麦克风需要 https 安全连接。\n\n确定: 自动切换并开麦（浏览器请求权限时点允许）\n取消: 留在本页，麦克风不可用`；
- ② 取消 toast：`未切换，不可用`；
- ③ 采集失败 toast：`权限被拒，请重试`。

## 2026-11-30 — 🐛 修复②：常用键面板 combo 键（全选/复制/粘贴…）全部无反应（数据驱动渲染丢 combo 协议）

### 用户反馈
- 常用键面板里「全选、复制」等键点击没反应（面板能弹出；F5/Tab/Esc 等单键正常）。

### 根因
- 17ad3bf「常用键数据驱动」引入：手机端 `renderKeypages()` 把 **所有非 url 按钮一律渲染成
  `data-key`**，keypages.json 里 `type:"combo"` 的按钮（值 `ctrl+a`）被渲染成
  `data-key="ctrl+a"` → 点击走 `/api/stream {key:"ctrl+a"}` → 服务端 `_SRV_KEYMAP` 无此键 →
  `press_key("ctrl+a")` 按一个不存在的键名 → 静默无效果。
- 静态 HTML 兜底页里协议本来是对的（`data-combo="ctrl,a"`），但手机端只要
  `/api/keypages` 返回真实页面就整体重渲染（本次 keypages.json 非 default）→ 覆盖成错的。
- `type:"key"` 的按钮（f5/tab/esc/home…）渲染成 `data-key` 恰好正确 → 单键正常、组合键全死。

### 修复（static/index.html renderKeypages）
- `b.type === 'combo'` 分支：渲染 `data-combo`，值 `+` → `,` 转换（keypages.json 存加号分隔，
  data-combo 协议逗号分隔，combo handler 按 `,` split）；
- `type:"key"`/url 分支不变；Alt+Tab 仍带 `id="btnAltTab"` 走专属连跳逻辑。

### 验证（CDP 实测）
- 渲染：全选=`data-combo="ctrl,a"` ✓ 粘贴=ctrl,v ✓ Esc=data-key ✓ Alt+Tab=alt,tab+专属 id ✓
  抖音=data-url ✓；
- 协议（fetch 拦截，未真发按键）：点全选 → `/api/key {"combo":["ctrl","a"]}` ✓；
  点截图 → `/api/key {"combo":["win","shift","s"]}` ✓；
- 语法检查通过；index.html mtime 已联动，手机 30s 内自动刷新生效。

## 2026-11-30 — 🐛 修复①：手机端「常用键/更多」按钮点击无反应（#keys 按钮行 click 兜底）

### 用户反馈
- 手机上点「常用键」没反应（面板弹不出来）。

### 根因
- `#keys button`（含 btnKeys/btnMore）在 pointerdown 被 preventDefault（打字不抢焦点）；
  该机型手机浏览器 **pointerdown 被 preventDefault 后不再生成原生 click** → onclick 永远不触发。
- 同类问题此前已修过三处，唯独按钮行漏了：`#keypop` 按钮 pointerup 合成 click（4c8313c）、
  `#remote` 面板同款兜底（28e8988 注释原话「部分手机浏览器 pointerdown 被 preventDefault
  后不生成 click」）、`#btnMicQuick` 直接 pointerup 触发绕开 click。面板内的键有兜底所以
  能用（服务端日志可见 f5/tab/esc 到达），按钮行没有 → 只有按钮死。
- 修复过程中发现的第二个坑：**合成 click 打开全屏浮层后，浏览器迟到的原生 click 会重新
  命中测试**，落到新显示的 `#backdrop`（z-index:10 全屏）上 → 「更多」面板闪开即关（看起来
  就是无反应）。keysSec 局部 capture 拦不住（target 已不在 #keys 内）。

### 修复（static/index.html）
1. `#keys` 按钮行 pointerup 程序化补发合成 click（带 `__ksSynth` 标记），移动 >12px 视为
   滑动手势不补发；与 keypop/remote 兜底同款模式；
2. 原生 click 抑制挂 **document 级**（350ms 窗口，吞迟到的重命中 click），一切带标记的合成
   click（`__ksSynth`/`__kpSynth`/`__rmSynth`）放行——打开面板后 350ms 内快速点面板键不受影响；
3. 临时诊断（验证后移除）：btnKeys/btnMore 的 pointerdown/up/click 事件流 + 遮挡元素 +
   window.onerror 上报 `/api/cmd client_info` → 服务端日志可见（`D1|` 前缀行）。

### 验证（CDP 触摸仿真 + 手机视口 412×915）
- 常用键 开/关 ✓（各恰好一次 toggle，无双触发）；更多 开/点遮罩关 ✓（不再闪关）；
- 常用键开 → 更多：互斥切换 ✓；遥控模式 开/关 ✓；
- 开面板后 120ms 快速点 Esc：恰好 1 个 `/api/stream {key:esc}`，面板保持打开 ✓；
- 桌面鼠标路径不受影响（pointerType!=='touch' 直接跳过合成）✓；语法检查通过。
- 手机端：index.html mtime 已联动，30s 内 ver 轮询自动刷新后生效。

## 2026-11-30 — 🎤 三十二轮：刷新不再自动开麦（mic-auto hash 用后即清，E2E 45/45）

### 用户反馈
- https 页面一刷新就默认开启了麦克风——不要默认开启。

### 根因与修复
- http 确认跳转的 URL 带 `#mic-auto` 标记 → 页面加载自动开麦；**刷新时 hash 残留在 URL** →
  再次触发自动开麦。
- 修复：自动开麦触发后**立即 `history.replaceState` 清掉 hash**（无导航、URL 干净）——刷新/分享
  链接都不会再自动开麦；只有「http 口点 🎤 确认」这一条路径会触发。

### 验收（test_mic_phone_e2e.py **45/45**）
- 新增：mic-auto hash 已清除断言（切换后 hash=''）、刷新后 mic.on=false 断言（不自动开麦）；
- 修正等待条件（原依赖被清理的 hash 必超时）；既有断言全保持。

## 2026-11-30 — 🎤 三十一轮：扫码回归 http 口（扫码直落 http 页，E2E 34+43 全过）

### 用户需求
- 「手机扫码的时候不要 https，二维码里的地址保持 http 口，别让手机扫码后落到 https 页面」。

### 实现
- qr_page 主二维码恢复 **http://IP:9721**（删 https 主链/继续访问提示/兼容口小字）——扫码直落
  http 页，无证书警告；
- 🎤 流程不变：点🎤 → confirm → 自动切换 https#mic-auto → 自动开麦（三十轮的按需 https 承接）；
- main() 日志主推 http 口，https 口仅作为采集内幕后备；
- start.bat / pc-remote 体验：扫码 → 点🎤 → 确定 → 允许权限 = 麦克风可用，全程无证书环节。

### 验收
- test_mic_endpoint.py **34/34**（qr 主链=http + 无 https 残留 + LAN IP 同构断言）；
- test_mic_phone_e2e.py **43/43**（http 页点🎤 → confirm → 自动切换 https 开麦全链）。

## 2026-11-30 — 🎤 三十轮：「只在使用时才用 https」落地（confirm 自动切换+自动开麦，E2E 43/43）

### 用户需求
- 「可以只在使用的时候才用这个 https 吗」——不想一直挂着 https（划杠），只在点 🎤 时才用。

### 实现（全自动切换）
```
http 页面点 🎤 → confirm「自动切换到安全模式并开启麦克风？」
  ├─ 确定 → location.href = https://IP:9722/...#mic-auto
  │         新页面加载即自动 micStart（无需再点🎤）→ 权限弹窗允许 → 开麦 ✓
  └─ 取消 → 留在本页（麦克风不可用）
```
- **loopback 例外**（E2E 修正）：`http://127.0.0.1` 在 Chromium 天生安全上下文——E2E 改用
  LAN IP 访问复现真机路径（confirm 触发）。
- confirm 同步阻塞页面 → 测试用 `setTimeout(micToggle)` 异步触发；导航后 CDP 上下文销毁 →
  重连按 url_hint 过滤 https target。

### 验收（test_mic_phone_e2e.py **43/43**）
- 新增：http 页非安全上下文确认、confirm 弹窗文案、**accept 后自动切换 https 并开麦
  （mic.on+isSecureContext）**、切换后音频链路新会话收包。

## 2026-11-30 — 🎤 二十七轮：🎤 透明磨砂定型（用户确认，E2E 36/36）

### 用户反馈调整
- 「透明一点，磨砂渐变，保留描边和投影，凸起感靠描边就够了」。

### 实现
- 背景：chip-grad 实渐变 → **低透白渐变** `linear-gradient(180deg, rgba(255,255,255,.16), rgba(255,255,255,.05))`
  + `backdrop-filter:blur(8px)`（真磨砂，透出 textarea 底色）；
- **去 inset 高光**（凸起感只靠描边+投影）；描边 chip-edge、投影 chip-drop 保留。

### 验收（test_mic_phone_e2e.py **36/36**）
- 断言更新：渐变 ✓ / 描边 1px ✓ / **boxShadow 无 inset** ✓ / backdropFilter blur ✓；
  浅色电平条淡蓝、暗槽、电平弹窗常驻等全部既有断言保持。

## 2026-11-30 — 🎤 二十六轮：浅色 🎤 凹陷感修复（磨砂凸起同语言，E2E 36/36）

### 用户反馈
- 浅色模式 🎤 键像凹陷进去的。

### 根因与修复
- 🎤 背景用 `var(--card2)` 与其叠放的 textarea **完全同色**（浅色 = 白 60%）→ 融为一体无凸起语言
  → 视觉凹陷。深色下 card2 微亮于深底不明显。
- 修复：换与页面按钮一致的磨砂凸起——`background-image:var(--chip-grad)`（主题渐变）+
  `border:1px var(--chip-edge)` + `inset 高光` + `chip-drop 投影`。

### 验收（test_mic_phone_e2e.py **36/36**）
- 新增：浅色下 🎤 background-image 含 gradient + border 1px 断言；既有断言全保持。

## 2026-11-30 — 🎤 二十五轮：恢复暗槽变量（浅色电平槽可见性，E2E 35/35）

### 用户确认
- 电平条颜色不用改（淡蓝 #3b82f6/#4f8cff 主题化）✓；**暗槽变量需要**——浅色白玻璃上白槽不可见。

### 实现
- 恢复 `--mic-slot` 主题化变量：深色 `rgba(255,255,255,.22)` 白槽 / **浅色 `rgba(15,23,42,.14)` 暗槽**；
  mic-level 槽引用 `var(--mic-slot)`。电平条保持 `var(--acc)`（上轮深蓝已回滚）。

### 验收（test_mic_phone_e2e.py **35/35**）
- 新增：浅色 --mic-slot 变量值断言（正则容忍 .14/0.14 写法）、浅色电平条 #3b82f6 断言；
- 触控板 n=0 为偶发假回归（重跑 PASS）。

## 2026-11-30 — 🎤 二十四轮：浅色电平条颜色定稿（主题化淡蓝，E2E 34/34）

### 过程
- 用户反馈浅色电平条与背景接近 → 尝试深蓝 #1d4ed8 → 用户确认「不用改里面的颜色，淡蓝色就可以」
  → 回滚深蓝，保持主题化淡蓝：**浅色 --acc = #3b82f6（本来就更深一档）/ 深色 = #4f8cff**。
- 深蓝/暗槽的临时变量已回滚删除。

### 验收（test_mic_phone_e2e.py **34/34**）
- 浅色主题 reload 后 micMeter computed = rgb(59,130,246)（#3b82f6）精确校验；
- 浅色段放流程末尾（reload 关麦会改变 meter 位置，避免后续 toast 内断言撞 null）。

## 2026-11-30 — 🎤 二十四轮：浅色模式电平条深蓝化（对比度区分，E2E 34/34）

### 用户反馈
- 浅色模式下电平条颜色和弹窗背景太接近（--acc #4f8cff 中蓝在白玻璃上对比度不足）。

### 修复
- 新增主题化变量 `--mic-meter`（电平条色）/ `--mic-slot`（电平槽色）：
  - 深色：`#4f8cff` + 白槽（不变）；
  - **浅色：`#1d4ed8` 深蓝（白底对比度 5.9:1）+ 暗槽 rgba(15,23,42,.14)**；
- `#micMeter` 引用 `--mic-meter`，mic-level 槽引用 `--mic-slot`。

### 验收（test_mic_phone_e2e.py **34/34**）
- 新增：浅色主题 reload 后 micMeter computed = rgb(29,78,216)；
- 浅色段移至流程末尾（reload 关麦会改变 meter 位置，避免后续 toast 内断言撞 null）。

## 2026-11-30 — 🎤 二十三轮：输入框「随文字变大」真根治（fitText 从未删净，E2E 33/33）

### 用户再问「输入框老是跟着文字变多而扩大」→ 全文 grep 揪出真相
- **`fitText` 函数 + input 监听 + 4 处调用从未删净**——UI 二轮（turn 26）的「撤掉自适应高度」
  实际只删了 CSS（max-height）和部分调用点，**函数定义/监听/4 处调用全部存活**；
  此前多轮「页面版本旧」的归因是**误诊**——用户页面是新版，是代码里 fitText 一直活着。
- 修复：删 `fitText` 函数 + `input` 监听 + 读回预填/回车清空/resetMirror/退格 4 处调用；
  textarea 高度回归纯 CSS 固定 52px。
- 全文 grep 确认零残留（仅注释提及）。

### 教训留档
- 「删某功能」类改动必须**功能名全文 grep 验证零残留**，不能只删肉眼可见的调用点；
  本例 fitText 逃过 7 轮检查（每轮 E2E 只断言了别的），直到用户三次反馈才全文抓到。

### 验收（test_mic_phone_e2e.py **33/33**）
- 「输入框固定高度」断言（塞 400 字符 offsetHeight=52）保持 ✓；全套回归通过。

## 2026-11-30 — 🎤 二十二轮：电平弹窗宽度跟随通知文案修复（占位文字重置，E2E 33/33）

### 用户反馈「为什么他跟随前面的弹窗一样，只用和麦克风已开启的弹窗一样就可以」→ 根因
- 通知显示时 `toastT` 被写成通知文案（如「方向：焦点导航」）；通知结束恢复 mic-level 时**只补了类、
  没重置占位文字** —— mic-level 态 toastT `visibility:hidden` 只贡献宽度 → **电平弹窗宽度跟随前一个
  通知的文案长度变化**。
- 修复：恢复时占位文字固定重置为「麦克风已开启」→ 电平弹窗恒为该文案弹窗宽度。

### 验收（test_mic_phone_e2e.py **33/33**）
- 新增：恢复后占位文字重置断言（toastT==='麦克风已开启'）；既有断言全保持。

## 2026-11-30 — 🎤 二十一轮：圆环岛整体移除（最终定稿：电平弹窗常驻+通知覆盖+关麦全收，E2E 32/32）

### 用户最终决定
- 「算了圆环岛去除吧岛全部移除，只保留电平反馈弹窗常驻 + 关麦消失，通知期间弹窗不动」——灵动岛
  （SVG 环/radio/让位）整体移除，回归极简。

### 移除
- HTML：`#micIsland`（SVG 环/图标/meter 宿主）整块；JS：`micMeterPlace('island')` 分支、
  `micMeterShow` 岛态分支、`placeIslandByToast`、`ensureRadioAnim`/`_radioAnim`、`micIslandShrink`；
  CSS：`#micIsland*` 全部规则；E2E：全部岛断言（让位/岛径/岛内条/radio/dash/贴缘/静默/重现/原子驱动）。
- `static/anims/radio.json` 保留（无引用，可后续复用）。

### 最终行为
- 点 🎤 → toast「麦克风已开启」（1.6s，右侧干净）→ **电平反馈弹窗常驻**（mic-level 骨架+蓝条随说话动）；
- **通知出现**：直接覆盖弹窗位置显示（条隐藏），结束恢复电平弹窗（`mic-level` 直接补类, micMeterPlace
  对 mode 未变会短路——直接 add 类修复恢复缺口）；
- 关麦 → meter 回宿主 + mic-level 移除 + toast「麦克风已关闭」提示（正常反馈）→ 全收。

### 排障留档
- micStart 曾漏 `place('toast')`（只加了 `_opening` 标记）→ meter 不入弹窗+`_opening` 不复位；
  结束回调缺 `show` 恢复；「关麦后 show=True」= 「麦克风已关闭」提示存活期（正常反馈，断言修正）。

### 验收（test_mic_phone_e2e.py **32/32**，连跑两次稳定）
- 开麦提示期右侧干净、mic-level 常驻、通知覆盖恢复、条驱动 40%、结构同构、关麦全收、
  触控板联动 check:true、音频全链 31 包 0 失败。

## 2026-11-30 — 🎤 二十轮：开麦 toast 与岛解耦（图1 圆圈消失+电平弹窗常驻回归，E2E 41/41）

### 用户重申原始设计（turn 15 三度）→ 根因
- **开麦提示 toast 也会触发岛让位**（`toast()` 的让位逻辑无差别作用于所有 toast）——「麦克风已开启」
  旁边出现图 1 的静默圆球；toast 结束又被十八轮改成岛常驻+弹窗废弃 → 电平弹窗消失。
- 最终状态机（用户逐条确认）：**开麦 toast 单独显示（右侧无岛）→ 结束后电平反馈集弹窗常驻 →
  通知出现岛让位（右侧，出现即圆环态）→ 通知结束恢复弹窗 → 关麦全收**。

### 实现
- `mic._opening` 标记：开麦 toast 存活期**岛不让位**（toast() 让位逻辑加 `!mic._opening`）；
- 结束回调三态：开麦提示结束 → 复位标记 + `place('toast')` 电平弹窗常驻；通知结束 → `place('toast')`
  岛归还；非说话态不受影响；
- micStart 移除 `place('island')`（岛只在通知期出现）。

### 验收（test_mic_phone_e2e.py **41/41**）
- 新增：开麦提示期无岛（_opening=true + 岛 display none + 非 mic-level）、
  开麦提示结束后电平弹窗常驻（_opening=false + mic-level + meter 在位）、
  通知结束恢复电平弹窗（岛归还）、通知期岛让位全链（岛径=弹窗高/条 84%/radio/dash）、既有断言保持。

## 2026-11-30 — 🎤 十九轮：消灭空心圆球中间态——岛出现即圆环（真机截图钉死形态，E2E 44/44）

### 用户真机截图（v7976）钉死形态要求
- **图 1（不要）**：开麦 toast 期岛以「空心圆球」出现（玻璃圆无弧）——静默圆球态；
- **图 2（要）**：toast 结束后的圆环岛（SVG 环+radio+深芯）。
- 「重新分析」结论：岛的出现瞬间不应有空心圆球中间态——**出现即圆环**。

### 修复
- `micMeterPlace('island')`：岛出现即 `.on` + 初始弧长（max(上次电平×800, 15%)）——跳过圆球态；
- **保持带同步圆环化**：轻声（0.003~0.006）维持圆环形态（弧缩到最小 5% 不消失），不再退化为
  无弧圆球；展开阈值 0.008→0.006；静默 <0.003 1200ms 收回（整岛消失）；
- **状态只剩两形态：圆环态 或 消失**——任何时刻不会出现空心圆球。

### 验收（test_mic_phone_e2e.py **44/44**）
- 全部既有断言保持（岛径=弹窗高/条 84%/radio/dash 动态/静默收回/触摸防键盘/联动/音频全链）；
- 测试原子化升级（toast 态驱动防假音源包覆盖）。

## 2026-11-30 — 🎤 十八轮：最终形态定稿——有声圆环岛常驻，删电平弹窗（E2E 44/44）

### 用户需求最终厘清
- 「为什么一直有那个圆圈（电平弹窗），我要的是有声音显示那个圆环岛一直显示呀」——十五轮的
  **岛常驻方向是对的**，当时体验差是「收回后永不重现」bug（十六轮已修）+ 电平弹窗被废让用户
  误判方向。本轮正式定稿：**删电平弹窗常驻，说话期间圆环岛持续显示**。

### 最终状态机（定稿）
```
点 🎤 → toast「麦克风已开启」+ 岛出现（有声即蓝弧+radio+岛内条）
说话中：岛持续（弧随音量、radio 循环）
静默 1200ms → 整岛收起（不挂圆圈）
再说话 → 岛自动重现
通知出现 → 岛贴通知右侧让位；通知结束 → 岛保留继续
关麦 → 全收
```
- micStart: `place('island')`；toast() 结束回调: `if (mic.on) place('island')`（岛保留）；
  mic-level 电平弹窗路径保留代码但流程不再使用。

### 验收（test_mic_phone_e2e.py **44/44**）
- 断言定稿：开麦即进岛态、通知出现岛让位贴右侧（岛径=弹窗高/条 84%/radio 播放/dash>0）、
  **通知结束后岛保留**、**静默 1200ms 整岛收起（弧归零）**、**静默后有声岛重现**、
  原子驱动环展开、全部既有断言（框宽/手势层/触摸防键盘/联动 check:true/音频全链）保持。

## 2026-11-30 — 🎤 十七轮：回归用户原始设计——电平弹窗常驻为主，岛只在通知期让位（E2E 42/42）

### 用户实测厘清需求（十五轮方向修正）
- 十五轮把岛升级为「说话期常驻指示器」并**废掉电平弹窗**——用户实测后明确：**电平弹窗没有了**
  不是期望行为。回归 turn 15 原始设计：**电平弹窗常驻为主（mic-level 骨架+条），通知出现时岛让位
  （圆球/环+radio+岛内条），通知结束恢复弹窗，关麦全收**。
- 「闪一下就没了」的原始问题在十四轮已由阈值/保持带修复解决，岛常驻是过度设计。

### 状态机（最终形态）
```
开麦 → toast「麦克风已开启」(岛圆球贴右侧让位) → 电平弹窗常驻(条随说话动)
  ↓ 通知出现 → 岛让位贴通知右侧(环弧+radio+岛内条, 静默包保持带兜住不提前收)
  ↓ 通知结束 → 恢复电平弹窗
关麦 → 全收
```

### 验收（test_mic_phone_e2e.py **42/42**）
- 断言回归：开麦后电平弹窗常驻、通知出现岛让位（岛径=弹窗高、岛内条 84%、radio 播放、
  SVG 环 dash>0）、通知结束恢复弹窗、原子驱动环展开、toast 态条驱动、全部既有断言保持。

## 2026-11-30 — 🎤 十六轮：收回后永不重现闭环修复（岛常驻状态机完备化，E2E 45/45）

### 用户反馈「全都没有了」→ 闭环 bug
- 十五轮状态机的**保持带（0.008~0.015）只维持不重现**：真机 AGC 下轻声说话 rms 大多落在
  0.008~0.015，岛收回（静默 1200ms）后轻声说话**永远触发不了重现**（展开阈值 0.015 够不着）
  → 岛没了 = 电平条/弹窗/蓝弧全没了（岛已是唯一说话期指示）。

### 修复
- **展开阈值 0.015 → 0.008**（真机轻声 rms 即可重现岛）；
- **保持带下限 0.008 → 0.004** 且**补 display='block'**（收回后轻声也重现岛，圆球态无弧）；
- **状态三元组完备化**：每个分支完整定义 display/on/dash——静默收回**补 remove('on')**（残留 on
  会让重现态闪蓝弧）；E2E 保持带断言（0.006 → block 无 on）。

### E2E（45/45）
- 新增：保持带重现断言；测试稳健性：原子 eval（驱动+读取同帧，消灭假音源包插队竞态）、
  island 检查前确定性驱动（假音源 beep+静默交替，检查点可能落静默段）、
  触控板 n=0 假回归确认为偶发（重跑 PASS）。

## 2026-11-30 — 🎤 十五轮：灵动岛升级为「说话期间常驻指示器」（闪一下就没了根治，E2E 44/44）

### 用户反馈「蓝弧闪一下就没了」→ 状态机根因
- 岛此前只在**通知存活期（1.6s）**显示——通知结束 `micMeterPlace('toast')` 即切回电平弹窗、岛消失；
  说话时（无通知）岛根本不存在，电平反馈在顶部弹窗条。用户要的是：**有声时蓝弧圆环持续显示，
  静默不要一直挂圆圈**。

### 状态机重构（岛从「通知附属」升级为「说话期常驻指示器」）
- **开麦即进岛态**：`micStart` toast 提示后 `micMeterPlace('island')`（岛贴提示 toast 右侧出现）；
- **有声（rms>0.015）**：岛 display block + 蓝弧 + radio 播放（收回后有声自动重现）；
- **保持带（0.008~0.015）**：轻声不掉弧（不启动收回计时）；
- **静默（<0.008）1200ms**：**整岛 display:none**（不只去 .on——「不要一直显示的圆圈」），
  弧长归零 + radio 归位；
- **通知出现**：岛贴通知右侧让位（radio/条照常）；**通知结束**：岛**保留**（不再切回电平弹窗）；
- **关麦**：`place('panel')` 岛消失 + meter 回宿主（原有）。

### 验收（test_mic_phone_e2e.py **44/44**）
- 新增/改写：开麦即进岛态、通知结束后岛保留（不再切回电平弹窗）、
  **静默 1200ms 整岛收起（先停采集流再喂静默包——假音源持续有声会 clearTimeout 干扰验证）**、
  **静默后有声岛重现**、岛径=弹窗高、岛内条 84%、radio 挂载+播放、全部既有断言保持。

## 2026-11-30 — 🎤 十四轮：环加粗 non-scaling 4px + 白色溢出线根治（岛内 meter 静默隐藏，E2E 41/41）

### 用户真机反馈（v5064 截图）→ 双真凶
1. **「白色线条」真凶**：静默态岛内电平条（`#micMeterWrap` 基础 width:120px 灰槽）**从 33px 岛内
   溢出横穿**（岛无 overflow 裁剪）——117px 白线 = 120px 槽 ✓ 位置 ✓ 颜色 ✓。
   修复：岛内 meter **常驻 absolute 定位**（left/right 8%）+ **静默态 display:none**（有声 .on 才显示）。
2. **环太细**：SVG `stroke-width:4` 是 **viewBox 单位**（岛 33px / viewBox 100 → 实际 1.32px）。
   修复：两 circle 加 **`vector-effect="non-scaling-stroke"`** —— stroke 固定真实 4px
   （=电平条高度），蓝弧同步加粗；dasharray 周长单位不变（289）。

### 验收（test_mic_phone_e2e.py **41/41**）
- 新增：环粗细 computed strokeWidth===4px（non-scaling 实证）、静默态岛内条隐藏
  （确定性：摘 .on 查 display 再恢复）、既有 39 项全保持。

## 2026-11-30 — 🎤 十三轮：conic → SVG 描边环（真机伪影线根治）+ 直径=弹窗高（E2E 39/39）

### 用户真机反馈三点 → 根因与修复
1. **直径再缩**：×1.3 → **×1.0（直径=弹窗高 33px，真机）**——与电平弹窗完全同高。
2. **「线条卡在那里」真凶**：conic-gradient 扇形弧在 **Edge Android 的渲染伪影**（弧长过渡时扇形
   接缝扫描线，且「实心饼」形态本就不是用户要的环）。
3. **外框改真圆环**：conic 填充整体废弃 → **SVG 描边环**（`<circle>` stroke-dasharray 驱动弧长，
   `r=46 viewBox100`、`rotate(-90)` 12 点起笔、粗细 4px = 电平条高度）：灰白轨道环（其余弧）
   + 蓝色进度弧（音量），灵敏度（×800/0.015/滞回）不动；**顺带删除 @property --lv 注册**
   （SVG dasharray 直接 setAttribute，无渐变过渡兼容问题）。

### E2E（39/39）
- 断言更新：岛径=弹窗高（×1.0）、SVG 环存在+有声 dasharray>0（70.9↔100 动态）、
  假音源自然采样弧长跳动实证、radio 挂载+播放、全部既有断言保持。
- 截图实证：弹窗右侧小圆 = 蓝弧 + 灰轨道 + radio 图标，真圆环形态。

## 2026-11-30 — 🎤 十二轮：灵动岛直径修正（方案A：弹窗高×1.3，真机巨球压屏修复，E2E 38/38）

### 用户真机反馈「变这么大」→ 检查结论
- v4051 截图实证：直径=弹窗宽（127px）的字面执行在真机上 = 巨球压 header、遮挡主题按钮、
  **溢出屏幕右缘被裁切**（left 265 + 127 = 392 > 屏宽 360）、垂直溢出 header——尺寸约束本身不合理。

### 修复（方案 A，用户确认）
- 岛直径 = **弹窗高 × 1.3**（同构取值，真机 ≈43px / headless 35px）——与电平弹窗比例协调的大圆球，
  贴弹窗右侧不遮挡不溢出；radio 图标、岛内电平条、弧长环、灵敏度全部保持。
- E2E 新增断言：岛直径=弹窗高×1.3（±2px）、**岛不溢出视口**（right ≤ innerWidth）；38/38 全过。
- 截图实证：弹窗右侧 35px 蓝弧圆球 + radio 图标 + 版本徽标 v4379，布局协调。

## 2026-11-30 — 🎤 十一轮：灵动岛四约束落地（直径同构=弹窗宽/岛内条贴合内缘/radio 动画/灵敏度不动，E2E 37/37）

### useanimations 引入分析
- **不用 CDN/运行时库**（其底层就是 lottie-web，项目已 vendor `lottie.min.js`）；官网 JSON 直链
  `useanimations.com/icons/<id>.json`，`radio` 3.6KB（30fps/40帧/3层/32×32）→ 下载为
  `static/anims/radio.json`，现有 `recolorLottie` 染色 + `loadAnimation` 驱动，**零新依赖**。

### 四约束实现
1. **岛直径 = 文案弹窗宽（同构取值）**：`placeIslandByToast()` 读 toast rect 宽赋岛宽高
   （双 rAF 等通知 icon 异步挂载后的稳定布局，防抓到 74px 中间态）；
2. **岛内电平条宽 = 直径−16%（贴合内缘）**：横贯圆心下方 62% 处；**修复**：岛态 meter 曾被
   `display:'none'`（旧设计岛内只用弧长）→ 改显示；
3. **灵敏度不动**：`micMeterShow` ×800/阈值 0.015/滞回 800ms 零改动；
4. **radio 动画**：岛内 `#micIslandIcon`（42% 直径，top 28%），懒挂载（首次让位时 fetch+染色+load），
   **有声 `play()` 循环 / 静默 800ms `goToAndStop(0)`**，关麦归位；lottie 缺失/404 静默降级（纯 ring）。

### E2E（37/37）
- 新增：岛直径同构=通知弹窗宽（94=94）、岛内条宽=直径×0.84±3、radio 挂载（typeof=object）
  与播放（isPaused=false）、岛贴弹窗右侧容差修正（岛 94 半径 vs toast 半高 → top 差容差 40）。
- 测试顺序重构：岛态检查全部前置到通知 1.6s 存活窗口内（过期岛已收起，此前岛径=0 即此因）。
- 截图实证：大圆 + 蓝色扇形弧长 + 横贯电平条 + radio 图标。

## 2026-11-30 — 🎤 十轮：电平弹窗结构化等宽（跨字体根治）——E2E 33/33

### 用户反馈「还是太宽」→ 第一性诊断
- 同会话实测：文案弹窗(headless)=94px、电平弹窗=129px（meter 硬编码 103 是按真机文案 127−24 推的，
  **headless 与真机中文字体宽度不同，任何硬编码常量都无法同时对齐两边**）。
- **根治方案：结构对齐**——电平态 `.mic-level` 复用文案弹窗布局骨架：
  - 图标 `visibility:hidden` 占 14px、文字 `#toastT` 填「麦克风已开启」`visibility:hidden` 占 72px
    （占位贡献宽度但不可见）；
  - 电平条**绝对定位** `left:18px; right:18px` 填满胶囊内部（不参与 flex 流）。
- 结果：电平弹窗与文案弹窗**共用同一套流内容**（图标+gap+文字+padding）→ **任意设备/字体下像素级同宽**
  （真机 ≈127、headless ≈118，各自与本地文案弹窗一致）。
- 解剖实证：children=[icon14 static, toastT72 static-hidden, meter80 absolute]，宽度=14+6+72+24=116~118 ✓。
- 截图实证：完整胶囊 + 蓝条填充（85% 驱动值），形态与文案弹窗一致。

### E2E 断言修正（测量基准教训）
- 此前「文案版 94」基准量的是**无图标变体**（icon display:none）——真实开麦 toast 带 icon(14px)=116~118；
  94 与 118 的「差 24」是基准错位，非布局 bug。改用**结构同构断言**：
  弹窗宽 = icon宽 + gap + 占位文字宽 + padding（±3px），完全确定性、不依赖 icon class 把戏。

## 2026-11-30 — 🎤 九轮：真机截图量尺寸修正（弹窗 127 精确等宽/岛恒 33px/触摸防键盘/版本徽标/自更新兜底，E2E 34/34）

### 方法论修正（用户连续四轮反馈的老问题）
- **事实源切换**：以用户真机截图（DPR 3，Edge Android）量出精确 CSS 尺寸替代 headless 校准
  ——文案弹窗真机 **127×33**（headless 仅 94，中文渲染差异），此前每轮尺寸都错位。
- **版本同步**：用户页面卡旧版导致「修了没效果」——**header 复用空置的 #verTag 显示版本尾号**
  （`vXXXX`），用户截图即自证页面新旧。

### 修复逐条（对应真机截图量出的数据）
1. **电平条 62 → 103px**：填满 127px 弹窗**零空旷**（上轮缩到 62 是方向错误——140 版超长 37px
   应缩到 103 而非 62；电平弹窗渲染 129px≈文案 127 精确对齐）。
2. **灵动岛恒定 33px**（=电平弹窗高）：圆球/圆环只变弧长不缩放（删 `.on` 两态尺寸）。
3. **点 🎤 弹手机键盘**：真机特有机制——按钮叠在输入框内、**手指触摸面大于按钮，偏移 1-2mm
   落到 textarea → focus → 键盘弹**（headless 鼠标精准点中心复现不了）。修复：
   `::before` 热区外扩 8px + `pointerdown` 捕获段 preventDefault（阻止触摸焦点转移）+
   `pointerup` 直接触发开关。E2E 真实点击断言 activeElement=BODY ✓。
4. **自更新兜底**：连续 3 个周期被「打字中延迟」卡住 → 强制版本检查+刷新。
5. **电平弹窗 flex 清理**：隐藏图标/文案 span（不占 flex 位），弹窗宽=meter+padding 精确 127。

### 验收（test_mic_phone_e2e.py **34/34**）
- 更新：电平弹窗宽=meter+24±4（129≈127）、meter=103、岛恒 33px、verTag 徽标、
  点麦克风不聚焦输入框（真实鼠标点击）、联动 check:true、音频全链 32 包 0 失败。

## 2026-11-30 — 🎤 八轮：E2E 截图测试揪出「电平条不可见」真凶（#micMeter CSS 丢失）+ 圆环 inherits 修复（E2E 33/33）

### 测试方法升级（按用户要求「先测试找出问题再修改」）
- E2E 新增 **CDP 截图取证**：电平弹窗态 / 灵动岛态 / 手动满电平各截一张（支持 clip+scale 放大），
  渲染问题从「脑推」变「看图」。

### 截图揪出的两个真凶
1. **`#micMeter` 的 CSS 规则整条丢失**（历次编辑残骸）——进度元素无 height/无 background →
   **透明不可见**：这就是「电平条有声音没反应/看不到进度」的最终真凶（增益/阈值都是次要因素）。
   补回 `#micMeter { height:100%; background:var(--acc); transition:width .12s }` + 槽对比度提升；
   截图实证蓝色条渲染（85% 假音源实时驱动值）。
2. **`@property --lv { inherits:false }`** —— --lv 设在 #micIsland 父元素上，子元素 Ring **不继承** →
   Ring 的 conic 永远 initial 0% → **圆环全灰无蓝弧**。改 `inherits:true`；截图实证 32px 蓝环
   （满弧 + 深色内芯）贴通知胶囊右侧，灵动岛形态完整。

### 同时
- 灵动岛展开态截图定位确认贴弹窗右缘 ✓；电平弹窗 62px 条 = 94px 弹窗与文案版等宽（数值+截图双证）。

### 验收（33/33）
- 全部既有断言保持 + 截图取证流程并入 e2e（回归时可直接看图）。

## 2026-11-30 — 🎤 七轮：电平弹窗实测校准（94px 等宽）+ 增益映射 ×800 + 圆环 32px/过渡（E2E 33/33）

### 用户实测三点 → 实测数据驱动修复
1. **电平弹窗太大**：E2E 实测「文案弹窗=94px / 电平弹窗=132px」（headless 字体下「麦克风已开启」
   渲染仅 42px 文本宽，此前按 72px 估算的 meter 100px 偏大）。**meter 100 → 62px**，
   电平弹窗渲染 **94px = 文案弹窗精确等宽**（高度对齐 margin 9px 保留，28~36px 校验过）。
2. **电平条有声不动（toast 态）**：映射系数 `rms×320` 太小——AGC 下轻声说话 rms 0.01~0.03
   → 条宽仅 3~10%，肉眼不可见。**增益 ×320 → ×800**（toast 条与灵动岛弧长同源统一）：
   轻声 0.02→16%、语音 0.05→40%、0.1→80%，底噪 0.005→4% 微动。
3. **圆环匹配弹窗大小 + 过渡动画**：直径 40 → **32px（=电平弹窗高）**；弧长平滑过渡用
   **`@property --lv { syntax:'<percentage>' }` 注册**（注册后 conic 色标位置可参与 transition，
   Chromium/Safari 现代版支持）——`#micIslandRing` 加 `transition: --lv .15s`，弧长变化不再跳变。

### 验收（test_mic_phone_e2e.py **33/33**）
- 新增/更新断言：弹窗宽度对齐（文案版=电平版=94，±16px 容差）、toast 态电平条驱动
  （micMeterShow(0.05) → width 40%）、island 展开态 lv 值（假音源 100%）、既有 30 项全保持
  （框宽/手势层/联动 check:true/音频全链 32 包 0 失败/高度防回归）。

## 2026-11-30 — 🎤 六轮：电平弹窗等尺寸 + 岛贴弹窗右缘 + 弧长归零 + 点麦克风不弹键盘实锤 + 自更新兜底（E2E 31/31）

### 用户反馈逐条
1. **电平弹窗太长**：条 140px → **100px + 上下 margin 9px**——弹窗长宽高与「麦克风已开启」文案弹窗一致
   （文案版高=图标22+padding10=32px；电平版=4+18=22px 内容 → 同高；宽 100+24=124 ≈ 文案版 124 ✓）。
2. **圆环 bug**：`.on` 时 background 玻璃↔conic 硬切不可过渡（闪烁源）+ 收回时 --lv 残留旧弧长
   （再展开先跳旧值）。**重构**：圆环独立成 `#micIslandRing` 内层元素（opacity 0/1 过渡），
   `.on` 只切 opacity+尺寸；**收回时 --lv 归零**。
3. **有声音不显示进度**：上轮真根因是 micMeterShow 重复定义覆盖（已修）——本轮自然采样再证：
   假音源 beep 段 `.on=true lv=47%`、静默段 `false/0%` 状态机闭环；展开阈值维持 0.015。
4. **点麦克风弹手机键盘 → 实锤排查**：E2E 用 CDP 真实鼠标点击 🎤（非 programmatic click），
   点前点后 `activeElement` 均为 BODY——**输入框从未持焦点，键盘弹出路径不存在**；
   防御性加 `tabindex="-1"`（按钮永不持焦点）。
5. **输入框还会变长 → 页面版本机制问题**：自更新轮询有「打字中延迟刷新」规则，连续打字会一直推迟；
   **加兜底：连续 3 个周期被延迟后强制做一次版本检查并刷新**。

### 排障留档
- E2E「pad 点按 n=0」假回归：诊断 print 里的 eval_js（call→recv）在 drain 前消费掉了 Network 事件流
  —— 证据被自己的诊断工具吃掉；改「先抓事件后诊断」顺序，pad 点按 body `{"click":"left","check":true}` 实证。
- 任务日志 edit 连续覆盖旧段落 4 次（old_string 选段落标题的惯性错误）——已逐次补回。

### 验收（test_mic_phone_e2e.py **31/31**）
- 新增：点麦克风焦点断言（after=BODY）、电平弹窗尺寸断言（meter=100px + toast 高 28~36）。
- 保留：框宽原样、手势层不遮盖、电平弹窗形态、灵动岛让位/贴右缘/展开/恢复/收起、
  输入框高度防回归、联动 check:true、音频全链 31 包 0 失败。

## 2026-11-30 — 🎤 五轮：灵动岛贴弹窗右缘 + 有声无反应根因修复（重复定义覆盖，E2E 29/29）

### 用户反馈逐条
1. **圆圈位置错**：上轮误放屏幕左缘中部；改为 **JS 贴通知弹窗右缘**（`placeIslandByToast()` 读
   toast rect，`left = toast.right+10px`，垂直居中）——通知出现时电平「右缩」为圆球贴弹窗右侧，
   圆球（静默）↔ 圆环（有声 conic 弧长=电平）↔ 通知结束恢复电平弹窗。toast() 文案变化后重新贴位。
2. **有声音没反应 → 真根因：`micMeterShow` 被定义了两次**（toast 区三宿主新版 + mic 区旧版单行实现），
   **后定义覆盖前定义**——island 分支永不执行，手动喂 rms 都不展开（E2E mode='island' 下 on=False lv='' 实证）。
   删除 mic 区旧定义即修复。
3. **展开阈值** 0.03 → **0.02**（真机轻声说话 RMS 可能 0.01~0.03 区间；收回仍为静默 800ms 延迟）。
4. **电平弹窗等宽**：条宽 72px → **140px**，与「麦克风已开启」文案弹窗视觉等宽。

### 排障留档
- 三宿主改造时 micMeterShow 旧版残留在 mic 对象区未被删除 → JS 后定义覆盖 → 静默回归；
  E2E「手动 micMeterShow(0.3) 强制驱动 + mode 打印」一击定位（mode='island' 却不走岛分支 = 函数被覆盖）。
  此后同类改造完成后应 grep 函数名确认唯一定义。

### 验收（test_mic_phone_e2e.py **29/29**）
- 新增断言：通知出现时让位（display/meter 位置/文案）、**手动电平驱动展开（.on + --lv>0，确定性）**、
  **岛贴通知弹窗右侧（island.left ≥ toast.right 且垂直对齐）**、通知结束恢复、既有断言全保持。
- 自然采样实证：假音源 beep 段展开（on=true lv=8.9%）→ 静默段收回（800ms）→ 状态机真实数据下闭环。

## 2026-11-30 — 🎤 四轮：电平三宿主状态机（顶部弹窗 ↔ 左侧灵动岛）+ mic-on 蓝色（E2E 27/27）

### 用户反馈逐条
1. **开麦提示与电平反馈分离**：点 🎤 → 普通 toast「麦克风已开启」（1.6s 自动消失，纯文案）；
   结束后**顶部电平弹窗**出现（常驻、纯 72×4px 电平条、无文案无图标）——toastPin/toastUnpin/toastPinned
   常驻机制整体废弃。
2. **有别的弹窗才需要灵动岛式电平指示**：状态机三宿主 `micMeterPlace(mode)`：
   `toast`（默认：顶部电平弹窗）⇄ `island`（**其他通知 toast 出现时**，电平让位到屏幕左侧
   灵动岛——圆球 16px 玻璃态，有声（RMS>0.03）展开 40px 圆环 conic-gradient 弧长=电平，
   静默 800ms 收回圆球）⇄ `panel`（关麦回隐藏宿主）。通知 toast() 自动触发让位，
   通知 1.6s 结束自动恢复电平弹窗；toast() 加 mic.on 守卫。
3. **mic-on 红→蓝**：`--acc`（#4f8cff）emoji + 2px 描边。
4. **输入框不随文字变大**：确认三轮已撤 fitText、52px 固定——E2E 加防回归断言
   （塞 400 字符后 offsetHeight 仍=52）。

### 验收（test_mic_phone_e2e.py **27/27**）
- 新增断言：mic-on 蓝色（computedStyle=rgb(79,140,255)）、电平弹窗形态（show+纯条+空文案）、
  灵动岛隐藏、**通知出现让位（island display block + meter 移入 + toast 文案=通知）**、
  **通知结束恢复（电平弹窗回来 + island 收起）**、关麦全收、输入框高度防回归。

## 2026-11-30 — 联动修复二轮：旧键坏档切割（kzq_kb_link_v2，E2E 24/24）

### 用户实测反馈：刷新后触控板点按仍不弹键盘
- server.log 复查：用户 02:04-02:07 的点按依旧全 `check=False`（而 E2E 触发的判定
  `click_check label='发消息或创建任务...'` 正常 —— 服务端判定在用户机器上无问题）。
- **二重根因**：修复前旧版页面每次加载都无条件执行
  `localStorage.setItem('kzq_kb_link', kbLink?'1':'0')` —— 用户手机上已被写成 **'0'（false 态坏档）**；
  一轮修复的「显式关才关」读到坏档 '0'，**"尊重"了 bug 写入的值 → 修复无效**。

### 修复
- **键名升级 `kzq_kb_link_v2`**，与旧坏档彻底切割：新键空白 = 默认开；显式关才存 '0'。
- 读/写两处同步（初始化 + applyKbLink），开关 UI 不变。

### 验收（24/24）
- 新增断言：`kbLink===true`（无档默认开）+ `localStorage kzq_kb_link_v2 === '1'`（开关档正确写入）；
  触控板点按 `check:true` 链路断言保持通过。

### 用户操作
- 手机刷新页面即可（服务端无改动）；触控板点按电脑输入框 → 手机键盘恢复弹出。

## 2026-11-30 — 回归修复：触控板点按不再弹键盘（kbLink origin 迁移丢档，E2E 23/23）

### 根因（server.log 实证）
- 用户实测：触控板点按输入框手机端不弹键盘。日志中最近全部点按均为 **`check=False`** ——
  `need_check = kbLink && !gesture.two && !dragMode` 在**第一道条件**就被挡住，联动判定根本没发出。
- **kbLink 存 localStorage（kzq_kb_link），按 origin 隔离**：语音功能要求 https 后，
  手机页面 origin 从 `http://IP:9721` 变为 `https://IP:9722`，**旧 origin 存的「联动开」设置不会跟过来**，
  新 origin 空白 → `=== '1'` 判 false → 链路首条件挂。手势判定（gesture.quick/two/dragMode）、
  服务端判定、本轮 UI 改动均无回归（grep/日志逐项排除）。

### 修复
- **联动开关语义改为「显式关才关」**：`localStorage.getItem('kzq_kb_link') !== '0'` ——
  origin 迁移/换机/清缓存后默认恢复开启，只有用户显式关过（存 '0'）才保持关闭。
  开关 UI（更多面板第 2 页 ⌨ 点按联动）行为不变。

### 验收（test_mic_phone_e2e.py 新增 3 项，共 **23/23**）
- 新 profile（无 localStorage 档 = 用户回归场景）：`kbLink===true` ✓；
  **CDP `Input.dispatchMouseEvent` 模拟真实触控板快速点按 #pad 中心**（位移 0/间隔 50ms → quick 手势）→
  Network 层抓到 `/api/mouse` 请求 body 含 `"check":true` —— 联动链路从手势到请求全段恢复。
  （DRYRUN 下电脑端只打日志，不真点击。）

## 2026-11-30 — 🎤 三轮微调：框宽恢复原样 + 电平条集成顶部弹窗 + 文案精简（E2E 20/20）

### 用户反馈逐条
1. **「输入框变宽了」**：上轮 textarea 从 `width:100%`（border-box，占位=屏宽-24px）改为 `flex:1`
   与 36px 圆钮共享一行（占位=屏宽-68px），框宽机制与右缘位置全变。**恢复**：textarea 回
   `width:100%; height:52px` 原样（框宽与最初版本像素级一致），**🎤 改绝对定位叠放在框内右缘**
   （right:18px top:18px，聊天应用通用样式，不占布局宽），textarea `padding-right:54px` 供文字避让。
2. **电平反馈集成顶部通知弹窗 + 不要太大**：开麦时 `toastPin()` 让顶部玻璃弹窗**常驻**，
   电平条（72×4px 迷你尺寸）`appendChild` 移入弹窗与文案并排；关麦 `toastUnpin()` 把电平条搬回
   隐藏宿主 #micPanel、弹窗恢复普通 1.6s 行为；toast() 加 `toastPinned` 守卫（常驻期间不自动隐藏，
   期间其他 toast 仍可临时顶替显示）。输入框下方的电平面板不再出现。
3. **文案精简**：「麦克风已开启，电脑端在收音」→ **「麦克风已开启」**（常驻弹窗标题）。
4. 手势层 padOv 挂回 #keys（left:12 right:66 top:10），继续避开圆钮（钮左缘距容器右 66px）——
   elementFromPoint 断言实证 🎤 不被吞。

### 验收
- `test_mic_phone_e2e.py` **20/20**：框宽恢复断言（textarea 宽 > 屏宽-60 且按钮叠于框内右缘）、
  初始电平条不在弹窗、手势层不遮盖、常驻弹窗文案/电平条、全链 29 包 0 失败、关闭后撤回。

## 2026-11-30 — 🎤 圆钮定型 + 手势层遮盖修复 + 输入框恢复原样（E2E 19/19）

### 用户反馈四项逐条
1. **「点击会识别成点击输入框」→ 真根因修复**：空框手势层 padOv（absolute 全宽 52px z-index:2）
   在 textarea 包进 #inputRow 后正好盖住右侧 🎤 —— 点麦克风 = 点手势层 =
   touchend「没滑动=点按」→ textEl.focus() → 弹手机键盘 + 电脑端聚焦输入框。
   **修复**：padOv 父级从 #keys 改挂 #inputRow，`right:44px` 避开圆钮（gap8+钮36），
   手势层对 textarea 的空框滑动/点按弹键盘功能不变。E2E 加 `elementFromPoint` 断言实证按钮可命中。
2. **输入框恢复原样**：撤掉上轮自适应高度（max-height/fitText 及 5 个挂点/overflow-y 显式设置），
   恢复固定 52px；**保留 `::-webkit-scrollbar{display:none}`**（长文溢出无滚动条视觉，
   内部滚动能力保留——光标定位需要）。
3. **麦克风按钮小圆钮**：52px 方钮 → **36px 圆形**（border-radius:50%，emoji 16px），
   inputRow `align-items:center` 垂直居中；mic-on 红描边保留。
4. **删文字说明**：micStat 状态行整行删除，micPanel 只剩电平条（采集时显示/关闭隐藏，
   平时不可见）；`micStatUpdate`/2 秒 `/mic_status` 轮询/mic=1 URL 参数全部移除（错误提示走 toast）。
   server qr 链接同步清理 &mic=1。

### 排障留档
- 删 micStatUpdate 时漏删 micFlush then/catch 内 2 处调用 → then 回调 ReferenceError →
  catch 里再抛 → 发送链永久 rejected（sent=1 后全部丢弃）。E2E lastErr 诊断一击定位，清残留修复。

### 验收
- `test_mic_phone_e2e.py` **19/19**：🎤 在 #inputRow 内、初始电平条隐藏、**手势层不遮盖**
  （elementFromPoint）、mic-on 点亮/熄灭、电平条采集显隐、全链 26 包 0 失败、关闭后不再增长。

## 2026-11-30 — 🎤 移到输入框右侧 + 输入框自适应高度（滚动条根因修复）· CABLE 真机闭环确认

### 真机闭环数据（用户确认「可以了」后实测）
- `/mic_status.cable`: enabled=true、device="CABLE Input (VB-Audio Virtual Cable)"、
  **written_frames=717 万帧（≈149 秒音频）、dropped=0、err=""**；
  **重采样自动工作**（手机流 48000Hz → CABLE 默认 44100Hz 线性转换）；sessions=4、链路 0 丢包。

### UI 调整（用户反馈：麦克风入口不要在按钮行中间/更多面板里）
- **🎤 移到输入框右侧**：输入区改为 `#inputRow` flex 行（textarea flex:1 + 🎤 52px 方钮同圆角），
  「更多」面板里的麦克风区块整段删除（按钮/电平条/状态行全部迁出）；
- **电平条 + 状态行挪进输入区**：采集时显示（🎤 开关联动显隐）——顺带修一个隐藏 bug：
  原 micPanel 从未被任何代码设为可见，电平表用户根本看不到；
- `mic=1` 新语义：打开页面即显示输入区的电平/状态面板（提示 🎤 位置），不再展开更多面板。

### 滚动条根因分析与修复（用户问：输入框右侧为什么有滚动条）
- **原因**：`#textInput` 固定 `height:52px`（约 2 行）+ textarea 默认 `overflow:auto`——
  实时上屏协议把电脑输入框**全文预填**进手机框，长文本一溢出就出竖滚动条。
- **修复**：**自适应高度** `fitText()`（height=scrollHeight，52~160px 封顶，input 事件 + 读回预填/
  回车清空/resetMirror/退格四处程序赋值点全部挂钩）+ `::-webkit-scrollbar` 隐藏（封顶后仍可手势滚动，
  无滚动条视觉）。触控板区 `flex:1` 自动让位，`min-height:180px` 保底。

### 验收
- `test_mic_phone_e2e.py` **16/16**（🎤 在 #inputRow 内、mic=1 显示面板、mic-on 点亮/熄灭、全链 28 包 0 失败）。

## 2026-11-30 — start.bat 中文化 + 修复两个致命 bug（服务没起来/安装器找不到）

### 用户实机反馈 → 修复
1. **`'""' 不是内部或外部命令`，服务根本没启动**：UTF-8 编码 bat 里的中文 rem 注释 + 括号嵌套块被
   cmd(GBK 代码页) 解析污染，`%PY%` 展开为空。**重写**：全 goto 结构（零括号嵌套）、`set` 全部顶层单行、
   **文件以 GBK(cp936) 编码生成**（python 生成器写 bytes），cmd 原生兼容零乱码。
2. **`vb-cable\VBCABLE_Setup_x64.exe not found`**：Pack46 当时下载在 `D:\AI-agent\KZQ\vb-cable\`（KZQ 根），
   而 start.bat 找 `pc-remote\vb-cable\` —— **路径错位**。已把 `vb-cable\`（含 zip + 解压产物）移入
   `pc-remote\vb-cable\`，检测分支现能找到安装器。
3. **全中文提示**：`[KZQ] 未检测到 VB-CABLE 虚拟声卡…点「是」…Install Driver…重启电脑`、
   `是否现在安装 VB-CABLE? [Y/N]`、`服务启动中 —— 手机扫二维码，点一下麦克风按钮即可说话` 等。

### 验证
- cmd 原生跑 GBK 验证副本：`PY=.venv\Scripts\python.exe` ✓、未装设备 → 走安装分支 ✓、
  中文经 GBK 输出到 cmd 控制台正常（pwsh 宿主捕获显示乱码属宿主解码差异，用户双击无感）。

### 流程（最终）
双击 start.bat → 中文提示选 Y → UAC「是」→ Install Driver → 重启 → 再双击 start.bat → 扫码 → 🎤 → 出声。

## 2026-11-30 — 手机当麦克风 · 便捷化二期：start.bat 一体化（检测/安装集成，砍掉多余入口）

### 变更
- **start.bat 集成 VB-CABLE 检测**：启动前置 PowerShell 检测（`Win32_SoundDevice` 是否有激活的
  VB-Audio 设备，驱动装完且重启后才出现）→ 未装则就地询问「Install now? [Y/N]」→ Y 弹 UAC 安装器
  （Install Driver → 重启）→ N 直接跑服务（仅手机麦克风功能不可用，其余不受影响）。
  检测命令用 `Where-Object Name -like` 简化语法避开 `$_`，cmd/pwsh 宿主行为一致；
  已在 cmd 原生环境验证分支走向（本机无设备 → INSTALL_NEEDED ✓）。
- **删除 `install-vbcable.bat` / `install-autostart.bat` / `remove-autostart.bat`**（用户反馈：
  不要多入口、不要后台自启——VB-CABLE 安装跟随 start.bat，麦克风写端本就跟随服务启动）。
- CABLE 写端跟随 start.bat 启动即启动（server 启动即常开），无需任何额外操作。

### 用户流程（最终形态）
1. 双击 start.bat →（首次）询问装 VB-CABLE → UAC 是 → Install Driver → 重启一次（驱动硬约束）
2. 之后每次：双击 start.bat → 扫码 → 点 🎤 → 出声。PC 侧零额外操作。

## 2026-11-30 — 手机当麦克风 · 便捷化：主界面 🎤 一键直达 + mic=1 扫码直达 + 自启/一键装 CABLE

### 动机
「打开 start.bat 就直接用」：压缩手机端操作（进菜单→翻页→找按钮 3 步 → **扫码后点 1 下 🎤**）。

### 变更（static/index.html / server.py）
- **主界面按钮行新增常驻 🎤 快捷按钮**（`#btnMicQuick`，与更多面板按钮共用 `micToggle` 开关，
  开启时红色描边标识）；**二维码 URL 默认带 `&mic=1`**：手机打开页面自动展开「更多」面板并翻到
  麦克风页，点一下「开启麦克风」即出声（授权手势仍需一次点击——移动浏览器硬约束）。
- 开启/关闭状态双按钮联动（mic-on class 同步）。

### 新增一键脚本（pc-remote 根目录）
- **`install-autostart.bat`**：开机自启（登录时最小化窗口运行 start.bat，快捷方式写入 shell:startup）；
  **`remove-autostart.bat`** 移除。
- **`install-vbcable.bat`**：一键自提权运行 `vb-cable\VBCABLE_Setup_x64.exe`（Pack46 已就位），
  装 Driver → 重启 → 应用选「CABLE Output」当麦克风。

### 排障留档
- mic=1 首版插在脚本早期 demo 段，`setInputLock(true)` 引用 1095 行才定义的 `const textEl` →
  **TDZ ReferenceError 整个主脚本死亡**（demo=sheet 只加 class 不调 setInputLock 所以从未触发）。
  移到脚本末尾执行修复；新增 `tests/_extract_inline.py` 提取内联 script 供 `node --check` 语法门禁。

### 验收
- `test_mic_phone_e2e.py` **16/16**：mic=1 自动展开面板断言 + 主界面 🎤 按钮开启全链（29 包/0 失败）+
  面板内按钮关闭互通；端点 36/36 与 CABLE TEST 17/17 此前已过。

## 2026-11-30 — 手机当麦克风 · 第三步：CABLE 写端（VB-CABLE 接线，TEST 全链验收 17/17）

### 新增
- **`cable_writer.py`（新模块）**：MicHub → 虚拟声卡「CABLE Input」写端，应用选「CABLE Output」即把手机当系统麦克风。
  - consumer 只入队（快进快出，MicHub 持锁约束），**独立写线程**做阻塞 write + 线性重采样 + mono→stereo；
  - **断流静音垫片**：无包时持续写 200ms 静音帧，CABLE 保持活动，应用不掉麦；
  - 采样率匹配：按 CABLE Input 默认采样率开流，手机流 sr 不同自动线性重采样（48k 真机实测一致，零转换）；
  - 设备自动发现（名字含 "CABLE Input"，`KZQ_MIC_CABLE_DEV` 可覆盖）；`KZQ_MIC_CABLE=0` 关闭；
  - **`KZQ_MIC_CABLE_TEST=1/<路径>`**：不开真实设备，重采样后落盘 wav（复用 `WavDump`）——无 VB-CABLE 也能全链验收；
  - 未装 VB-CABLE 时 `start()` 返回 False 优雅禁用（日志提示），其余功能零影响。
- `mic_hub.py`：consumer 回调改为 `fn(payload, sr)`；`_WavDump` 转正为公开 `WavDump` 供复用。
- `server.py`：`CABLE_WRITER` 接线（启动即常开）；`/mic_status` 增加 `cable` 字段
  （enabled/device/dev_sr/src_sr/queue/written_frames/silence_frames/dropped/err）。
- `requirements.txt` 加 `sounddevice>=0.5`、`numpy>=1.26`（venv 已装 0.5.6 / 2.5.5）。
- 真机状态：手机持续采集 48kHz/200ms 包，链路 0 丢包 0 补静音 0 跳变（`/mic_status` 10 秒观察 5 包/s 精准稳定）。

### 验收（tests/test_mic_cable.py，17 项全过）
- 场景 A（无 VB-CABLE，本机现状）：写端优雅禁用、`/mic_status` 无 cable 键、日志有安装提示、采集/端点照常（7 项）。
- 场景 B（TEST 落盘）：写端启用 → 10 包正弦全链 → written_frames ≥ 发送帧数、队列消化、静音垫片工作、
  wav 48000Hz/mono/帧数对账、**分块最大 RMS>5000（正弦真实落盘）**（10 项）。
- 回归：`test_mic_endpoint.py` 36/36、`test_mic_phone_e2e.py` 14/14。

### 用户待办（真机闭环最后一步）
- 安装 VB-CABLE：`D:\AI-agent\KZQ\vb-cable\VBCABLE_Setup_x64.exe`（Pack46 已下载解压）→
  右键**以管理员身份运行** → Install Driver → **重启电脑**。
- 重启后：启动服务 → 手机点麦克风 → `/mic_status.cable.written_frames` 增长即写入成功；
  应用（微信/腾讯会议/OBS/豆包输入法等）选 **「CABLE Output (VB-Audio Virtual Cable)」** 为麦克风即可。

## 2026-11-29 — 手机当麦克风 · 第二步：手机端「麦克风」入口 + 采集上行（浏览器 E2E 全过）

### 新增（static/index.html）
- **「更多功能」弹窗第 2 页新增「麦克风」区块**：`🎤 开启/关闭麦克风` 按钮（同款图标弹窗模式，
  自制 lottie 图标 `anims/mic.json`，feather 风格描边麦克风，随主题染色）+ 面板（电平条/状态行）。
- **采集上行链路**：`getUserMedia`(关AEC/开NS+AGC/单声道) → AudioContext → **AudioWorklet(内联 Blob, MicTap)**
  每 128 帧 postMessage → 主线程攒 ~200ms 转 Int16LE → **串行 fetch 链** POST `/mic_audio?seq&sid&sr`（同源 https 免跨域）。
  - **保序**：链式 then 串行 POST（HTTP/1.1 并发多连接会乱序）；积压 >4 包丢弃保实时（服务端静音垫片兜底）。
  - **会话锚定**：每次开启生成 `sid`，服务端见新 sid 重锚水位线（重开采集/刷新页面不死锁）。
  - **兜底**：无 AudioWorklet（旧 iOS）退 ScriptProcessor；0 增益落水节点保拉流不外放；亮屏锁 Wake Lock；
    非 https 页面提示用 https 二维码；权限被拒 toast 引导；每 2s 轮询 `/mic_status` 显示电脑端收包/补静音/重置。
  - 关闭即停轨/关上下文/释放亮屏锁，`/mic_status` 验证停止后不再增长。

### 服务端配套（mic_hub.py / server.py）
- `MicHub.push` 增加 `sid` 会话锚定：新 sid 直接重锚 `expected`（不补静音不判迟到），`sessions` 计数入 status。
- `/mic_audio` 透传 `sid`（截 64 字符）。

### 验收
- **`tests/test_mic_phone_e2e.py`（新，14 项全过）**：headless Edge/Chrome + `--use-fake-device-for-media-stream`
  + `--ignore-certificate-errors` 走真实页面：按钮存在 → 点击开启 → 假音源经 AudioWorklet 攒包上行 →
  **CDP Network 域实证 mic_audio 请求发出（1s 窗口 29 包/0 失败）** → `/mic_status` 收包/会话/无迟到跳变 →
  点击关闭 → mic.on=false → 关闭后不再增长。手机端真实链路端到端闭环。
- `tests/test_mic_endpoint.py` 回归 36/36（含 sid 锚定 4 项）。

### 排障记录（留档）
- 首轮 E2E「sent=0/挂起」定位链：SSL 证书(测试端 urllib 未关校验) → 裸 fetch 200/并发 5 连接 200
  （排除服务端并发）→ CDP Network 域发现 requestWillBeSent=0（请求根本没出 JS 层）→ 最小复现探针
  `typeof mic.chain.then` 抛 TypeError → **根因：mic 对象字面量漏写 `chain: Promise.resolve()` 字段，
  `undefined.then` 同步抛异常**（发生在 pending++ 之后、catch 注册之前，故 lastErr 永远为空、pending 卡死）。
  补上字段即修复。另 `_WavDump`（上一步）使强杀进程也能对账 wav。

### 后续（第三步）
- PC 端 sounddevice 写 VB-CABLE Input（设备自动发现 + 断流静音垫片）→ 全系统可选「CABLE Output」当麦克风。

## 2026-11-29 — 手机当麦克风 · 第一步：HTTPS 自签名 + /mic_audio 端点

### 新增
- **`mic_hub.py`（新模块）**：
  - `MicHub`：手机麦克风 PCM（s16le 单声道）汇聚。TCP 顺序 POST 天然有序不做重排缓冲；
    seq 缺口 ≤50 包（≈10s@200ms）**补静音帧**保持下游连续，跳变 >50 判定**流重置**（手机端重开采集），
    迟到包丢弃；带 received/bytes/late_dropped/silence_pkts/jumps/last_seq 统计与 consumer 注册口（二期接 CABLE 写端）。
  - `_WavDump`：极简 WAV 落盘，**每包实时回写 RIFF/data 长度**——进程被强杀文件也完整
    （标准库 wave 攒到 close 才定稿，TerminateProcess 下是坏头）。`KZQ_MIC_DUMP=1` 自动命名 / `=路径` 指定。
  - `ensure_tls`：**两级证书链**——本地根 CA（`CA=TRUE`，10 年，`https_ca.pem`+`https_ca_key.pem`）
    签发服务器证书（leaf，SAN 固含 localhost/127.0.0.1 + 本机全部局域网 IPv4）；
    **IP 变化自动重签 leaf（CA 永久复用）**；cryptography 缺失时返回 None 回退 http-only。
- **HTTPS 端口（默认 PORT+1=9722，`KZQ_HTTPS_PORT` 可调）**：与 http 口并存；
  **主二维码 = http 口**（扫码直落 http 页），点🎤确认后前端自动切换 https 采集。`KZQ_HTTPS=0` 关闭。
- **`POST /mic_audio?t=<token>&seq=<n>&sr=<hz>`**：二进制 body = s16le PCM 分块；token 复用既有校验；
  单包上限 1MB；seq<0/sr 越界→400，超限→413，无效 token→403（拒收路径先**排空 body 再关连接**，防 TLS RST 客户端收不到响应）。
- **`GET /mic_status?t=<token>`**：采集状态 JSON（联调观测；二期手机页显示电平/丢包）。

### 变更
- **Handler 升级 HTTP/1.1 + keep-alive**：麦克风 200ms/包必须复用 TLS 连接；`_send` 均带 Content-Length 可安全升级；
  token 失败/超限 body 等未读 body 的路径一律 `close_connection=True` 防连接污染。
- `requirements.txt` 加 `cryptography>=42`；`.gitignore` 加 https_key.pem/https_cert.pem/mic_dump_*.wav。
- `qr_page`：http 主链（扫码直落 http 页）。

### 验收
- `tests/test_mic_endpoint.py`（新，**31 项全过**）：起真实 server.py 子进程（独立端口+DRYRUN+落盘），
  覆盖 https/http 双口、qr 页、TLS keep-alive 复用、token 校验、31 包正弦流（连续/缺口补静音/跳变重置/迟到丢弃/
  异常包 400/413）、/mic_status 对账（received=39/silence=14/jumps=2/last_seq=400）、
  现有 /api/ver 与 /api/text 回归、退出后 wav 帧数对账（52 包×9600 帧）与首包正弦 RMS。

### 后续（第二步起）
- PC 端 sounddevice 写 VB-CABLE Input（设备自动发现 + 断流静音垫片）→ 全系统可选「CABLE Output」当麦克风；
- 手机端 🎤 麦克风模式页（getUserMedia + AudioWorklet、电平表、亮屏锁、断线重连）。

## 2026-11-29 — 提交记录（已推送 GitHub czaiy/PocketDeck main）

| 提交 | 说明 |
|---|---|
| `e191f2c` | docs(readme): README 同步新功能与现状（磨砂玻璃主题化/出入场动画/分页点/滑动防误触/方向模式切换/Alt+Tab 连跳/截图与主屏互换/滚轮条/四级图标弹窗） |
| `d3501e2` | chore: gitignore 补 AI 会话产物（日志/备份/bak）规则 |
| `28e8987` | feat: 磨砂玻璃 UI 统一 + Alt+Tab 连跳 + 主屏互换 + 滑动防误触 + 提示弹窗重构（20 文件 +840/-120，含 17 个新 lottie 素材） |

> 以下为这三条提交覆盖的功能明细（同一工作日的分项记录，时间倒序）。

## 2026-11-29 — 提示弹窗移至 header 栏居中 + 文案瘦身

### 触控板 (padWheel)
- **滚轮三角隐形修复**（用户反馈暗色看不见）：chevron 染色原走 iconColor()（按挂载时主题，
  深蓝灰/近白），**页面加载后切主题不会重挂 → 颜色失配隐形**；改为固定中间色
  **#8a94a8（灰蓝）**——暗色凸起（近黑玻璃）与浅色白卡上都可见，不再随主题失配。
- 深浅主题玻璃配方（--chip-grad/edge/drop/shadow 四变量）浅色=亮白卡片+暗描边+实投影，
  深色=轻白提亮+白描边+深投影，维持用户调好的透明度。

### 提示弹窗 (toast)
- 位置：底部浮层 → **「KZQ 远程控制」header 栏中间垂直居中**（fixed, safe-area+16px, 水平居中；
  实测 header 61px/toast 27px, 上下偏差 <4px）；限宽 `min(64vw, 300px)` 防长文案压两侧。
- **服务端透传文案瘦身**（更多面板按钮弹窗过大的主因）：关机/重启去全角括号提示（5秒后关机，可取消）、
  显示器系列去「切换： 」前缀（仅电脑屏幕/复制屏幕/扩展屏幕/仅第二屏幕）、
  打开显示设置(标识屏幕) → 已打开显示设置、主屏已切到 去空格；服务已重启生效。
- **材质改透明玻璃**：`--glass-bg` 暗染色 → `rgba(255,255,255,.20)` + backdrop **blur(10px) saturate(180%)**
  （「更多」蒙层会压暗 toast 的采样背景致内外观感不一——提高白染占比稀释蒙层影响；
  纯色底上磨砂感靠更强模糊+白染色读出）+ `--chip-edge` 描边 + 顶光 + 轻投影。
- **浅色 saturate 试验**：`--toast-sat` 主题变量（暗 180% 不变 / 浅 **200% 定档**——240 边缘太艳）——
  提饱和让浅色底色的色彩差异透过磨砂显出来，玻璃感增强。
- **白圈修复后玻璃感回归**：blur/白染其实一直在（纯色底上模糊不可见），之前承担"玻璃感"的是流光环——
  环已摘，改为**静态斜向反光高光带**（115deg 白 .30→.02）叠在轻染 rgba(255,255,255,.14) + blur(12px) 上：
  玻璃反射高光保留、无旋转环、无白框。描边 = `--chip-edge`（暗白.16/浅暗.09），顶光 gloss inset 保留。
- **图标四级化**（原二值"绿勾/红叉"全部绿勾的问题）：
  - success=绿勾 checkmark（默认）
  - error=红叉 error（失败|错误|无效|未连|异常 自动）
  - warn=琥珀三角 alert-triangle（重试|重置|无需|关机 自动；新素材 warn.json 3.3KB）
  - info=蓝圈 alert-circle（模式开关/提示类，调用点显式标注；新素材 info.json 2.5KB）
  - `toast(t, type?)` 第二参显式指定，未指定走关键词自动分级；颜色 warnColor/infoColor 随深浅主题。
- **尺寸收缩**：padding 8px 18px → 5px 12px、字号 13 → 12px、图标 15 → 14px、gap 7 → 6px。
- 文案再瘦身 5 处：↑↓←→=键盘方向键 → 方向=键盘 / 焦点导航 → 方向=焦点 / 学习开文案 16→11 字 /
  联动开 11→9 字 / 连跳开 11→8 字。
- **去符号统一话术**（用户反馈）：连跳开：点=Tab → **连跳开：点击Tab**、方向=键盘/焦点 →
  **方向：键盘方向键 / 方向：焦点导航**、学习开…按📍 → **学习开：点输入框，再按记录**；
  全部提示文案不再含 =/箭头/emoji 符号。
- **学习开/已记录再瘦身**（用户反馈）：学习开弹窗 → **开始记录**（info 蓝圈）；
  服务端 focus_learn 成功串「已记录输入框（语义+位置 · exe · 站点）」→ **已记录位置**
  （kind/exe/站点详情已进服务端日志）；失败串 → **学习失败：没采到输入框**。
- 服务端透传文案保持原样，自动分级同样生效（如「只有一个显示器，无需切换」自动琥珀警告）。

### 已验证
- 四级图标逐一实测：error/warn/info/checkmark 全部 live 挂载、_nm 正确；
  自动分级实测：「只有一个显示器，无需切换」→warn、「记录失败」→error；
  尺寸实测：padding 5px 12px / 字号 12px / 图标 14px；node --check 通过。
- **输入聚焦弹窗瘦身**：applyReadback 透传的服务端长消息改短文案映射——
  已聚焦: 元素名 → 已聚焦：{名截 8 字}（success 绿勾）、已按记忆位置点击输入框 → 已按记忆位置聚焦、
  未定位/暂不可用 → 未定位，已点鼠标处 / 定位暂不可用（warn 琥珀）、另一页面尾巴丢弃；
  联动点按弹键盘 toast 同步修复：slice(7) → slice(6,14)（原多切 1 字吃掉标签首字）+ 标签截 8 字，
  键盘已弹出 → 已聚焦：{名}。applyReadback 三种消息实测文案/图标正确。

## 2026-11-29 — 二级菜单出入场动画（遥控/常用键）

### 面板出入场 (remote/keypop)
- 原 `display:none` 硬切无任何过渡；改为 **visibility + opacity + transform 纯 CSS 双向过渡**：
  入场=顶部落定式（淡入 + 下移 8px + 微缩放 .97 → 归位），收起=反向淡出，时长 .2s ease。
- visibility 在 transition 里延迟 .2s 切换（淡出结束才隐藏），show 态零延迟——双向正确；
  pointer-events 不在过渡列表里瞬时切换——隐藏面板绝不拦截触控板点击。
- 「更多」底栏已有上滑动画保持不变；`prefers-reduced-motion: reduce` 时过渡禁用（无障碍）。
- JS 零改动（仍是 classList toggle），互斥切换（开常用键自动收遥控）成为交叉过渡。

### 已验证
- 功能实测（CDP）：classList show/hide 正确、互斥开合正确（remote_off cmd 随互斥发出）、
  隐藏态 pointer-events:none 不拦截触控板、reduced-motion 回退就位。
- 计算样式 opacity/visibility 在被遮挡测试窗口会冻结在过渡起点（既有环境现象），真机正常播动画。

## 2026-11-29 — 面板磨砂质感 v3：透光彩斑 + 胶片颗粒

### 根因
手机 App 里面板背后是**纯色背景**——backdrop 模糊在纯色上永远不可见，磨砂质感必须自己"造"：
v1 暗染色玻璃=只是深色片；v2 白渐变=只是亮片；噪点 40% 灰=雪花屏。v3 按正规磨砂配方补齐：

### 面板磨砂配方 (remote/keypop/sheet + 滚轮, 主题变量定稿)
1. `--glass-grain`：feTurbulence 灰度噪点 **5% 透明度**（胶片级颗粒，破纯色但近不可察——v2 的 40% 是它显脏的原因）
2. `--chip-grad`：主题磨砂渐变（**深浅方向相反才可感知**，见下）
3. backdrop blur(10px) saturate(160%) + 顶光/内侧微光 inset + 投影（沿用）
- `--glass-blobs` 透光彩斑**已下线**（用户实测"读成另一块背景"）；变量保留标注停用，想要透彩再挂回 background-image 第二层。

### v4 主题变量（用户反馈浅色奇怪 → 根因=配方是暗色专用加法）
- 白染色/白描边/白高光在 #0f1115 深底是"加法"看得见；在 #e9edf4 浅底全是白上加白=隐形，
  浅色磨砂必须靠**加深**（暗色调渐变/暗细描边/更实阴影）塑轮廓，即 iOS 浅色磨砂片的实际做法。
- 四变量（深浅各自定义, 深色取值=用户已调好的透明度不变）：
  - 暗色：`--chip-grad` 白.09→.03 / `--chip-edge` 白.16 / `--chip-drop` 黑.18 2px / `--chip-shadow` 黑.4 10px 30px
  - 浅色：`--chip-grad` 白.66→灰白.42（亮白卡片）/ `--chip-edge` 深蓝灰.14 / `--chip-drop` 深蓝灰.14 2px / `--chip-shadow` 深蓝灰.14 6px 18px
- 消费点：remote/keypop/sheet 三面板 + 滚轮 bump/展开列/arm 全部挂 `--chip-grad/--chip-edge/--chip-drop/--chip-shadow`；
  旧 chip-top/chip-bottom 已删除。深色零变化，浅色=亮白卡片+暗描边+实投影的浮起磨砂片。

### 已验证
- 计算样式实测：三面板均含 feTurbulence 颗粒层 + radial 光斑层 + chip 渐变，radius 14px 体系不变。
- 调节旋钮：光斑颜色/强度在 `--glass-blobs`（两团 radial 的 rgba），颗粒浓度在 grain data-URI 的
  `opacity='0.05'`（想更砂调 0.08，想更净调 0.03）。

## 2026-11-29 — 遥控/常用键/更多三面板换装磨砂玻璃片 + r 角统一 14px

### 面板材质 (remote/keypop/sheet)
- 三面板框体从 `--glass-bg` 暗染色真玻璃换为**同滚轮款磨砂玻璃片**：白色渐变轻提亮
  （`--chip-top/--chip-bottom` 主题变量：暗 .12/.04、浅 .44/.20——浅色下保持可读不跟白渐变硬套）
  + backdrop blur(10px) saturate(160%) + 主题提亮 + `--glass-edge` 描边 + 顶光/内侧微光 inset。
- **r 角统一**：keypop/remote 6px → **14px**、sheet 18px → **14px 14px 0 0**（底边贴屏幕边），与触控板 r 角一致。
- 「更多」页二的记录收纳框此前已是同款白渐变磨砂，本次三面板换装后全 UI 玻璃语言统一。

### 已验证
- 计算样式实测：keypop/remote radius 14px、sheet 14px 14px 0 0；三面板白渐变 + blur(10px) 链生效；
  node --check 通过。

## 2026-11-29 — 触控板侧边滚轮磨砂玻璃材质

- **滚轮三角隐形修复**（用户反馈暗色看不见）：chevron 染色原走 iconColor()（按挂载时主题，
  深蓝灰/近白），**页面加载后切主题不会重挂 → 颜色失配隐形**；改为固定中间色
  **#8a94a8（灰蓝）**——暗色凸起（近黑玻璃）与浅色白卡上都可见，不再随主题失配。
- 深浅主题玻璃配方（--chip-grad/edge/drop/shadow 四变量）浅色=亮白卡片+暗描边+实投影，
  深色=轻白提亮+白描边+深投影，维持用户调好的透明度。
- 触控板侧边滚轮磨砂玻璃材质终版：**浮起玻璃片方案**——白色渐变提亮（上 .22→下 .08）+
  backdrop blur(6-8px) saturate(150%) + 顶光/内侧微光 inset + 2-10px 投影 + `--glass-edge` 描边。
  展开列同款（.18→.06 + 内侧 -2px 暗晕）；arm 蓝色提示渐变双层叠加。
  （噪点方案已撤：feTurbulence 颗粒在纯色底上读作"脏/雪花"，与磨砂预期不符——磨砂感在纯色底上
  只能靠提亮+光影塑形，即 iOS/Windows 磨砂片的实际呈现。）

### 已验证
- 计算样式实测：bump 染色 rgba(22,26,38,.36)+blur(8px) 链生效；展开列关过渡终态
  bg=.36+blur(10px)+顶光 inset+2px 内侧线；arm 渐变为 background-image 叠加。
  （被遮挡测试窗口过渡动画冻结在起点属已知环境现象，真机正常过渡）

## 2026-11-29 — 常用键滑动误触三层防护

### 常用键 (keypop)
- 问题：滑页起手落在按钮上会误触——click 类靠 kpMoved 拦截有洞（60ms 窗口/无 move 事件的快扫漏拦），
  **Alt+Tab 等 pointer 类动作完全不被拦截**（慢拖 >600ms 误发 Alt+Tab/进连跳模式）。
- 三层防护（仅 pointerType==='touch'，鼠标零影响）+ **动作级保险**：
  ① pointerdown/move 捕获：起手位移 >14px 标记滑动；
  ② 滑动中释放 → 捕获层 preventDefault+stopPropagation，按钮 pointerup 动作彻底不触发；
  ③ click 拦截窗口改为手势收尾起算 150ms（现代浏览器 click 都在 touchend 后 ~10ms 内），
    touchend 改位移>40 单条件翻页（不依赖 move 事件）；
  ④ **kpLocked() 动作级保险**：data-key/data-combo/分页点/Alt+Tab pointerup 四类入口复核锁状态
    （滑动中/手势收尾 150ms 内一律不发）——事件层被绕过也发不出请求。滑后即点可用性实测恢复。
- Alt+Tab 键配套：滑动一经判定即撤销其待决计时器（pointermove 守卫），慢拖不再误入连跳模式。
- 翻页本身增强：快扫无 move 事件也能翻页。
- **图标假误触根治（用户实测反馈"误触只发生在图标键"）**：图标键的 playPulse 反馈原绑 pointerdown，
  滑动起手一碰就播动画=视觉假误触；改绑 click 且加 kpLocked 复核——滑动零动画零请求，
  正常点击反馈照播；遥控 D-Pad（动作在 pointerdown）保持按下即播的即时感。
- **v2 自愈修复**（用户实测复制粘贴全失灵）：触摸被浏览器接管时 touchend 丢失，
  kpSwipe/kpMoved 卡在 true → kpLocked() 永真 → 四类入口被保险拦死
  （Alt+Tab/OK 等计时器型动作不受影响——与用户"只有复制粘贴不行"现象完全吻合）。
  修复：锁状态全部时间戳化、600ms 自动过期 + touchcancel 立即解锁；
  泄漏模拟（5 秒前的滑动标记）不再拦截，正常 tap 通路回归通过。
- **v3 click 丢失兜底**（用户实测"只有 Alt+Tab 有反应"）：该键动作绑 pointerup，
  其余全绑 click——用户手机浏览器（Android 17）pointerdown 被 preventDefault 后不生成 click，
  click 型按钮全灭。修复：keypop/remote 两面板 pointerup 捕获里**程序化补发带标记的合成 click**
  （滑动中/锁定时不补发；350ms 窗口吞掉浏览器原生 click 防双触发）。
  合成事件实测：无 click 环境下复制/粘贴/Alt+Tab 全部正常且零双发。

### 已验证
- node --check 通过；CDP 真触摸实测：快扫/带 move 滑动均正确翻页；
  合成 pointer 事件（确定性）实测：滑动起手 Alt+Tab=零请求、正常 tap=combo 切上一窗、
  连跳模式中点其他键=release 先行+该键照发+模式自动退；
  泄漏兜底实测：kpMoved/宽限期强制置位后直接派发 click=零请求，锁清除后正常放行（不误伤）。
  （测试曾出现 tap 判成长按，为被遮挡窗口事件派发 >600ms 的环境延迟，防护逻辑本身正确）

## 2026-11-29 — 显示器「切换」键改为真实主屏互换

### 服务端 (server.py)
- `display_switch` 从弹 Win+P 菜单改为**真实主屏互换**：ctypes `EnumDisplayDevicesW/EnumDisplaySettingsW/
  ChangeDisplaySettingsExW` 交换坐标（新主屏接管原主屏 0,0，原主屏挪到其旧位置，两台一次性应用）；
  无状态设计——每次按下读取当前拓扑、把主屏切到另一台；单屏返回「只有一个显示器」；
  DRY 模式只记日志。
- **DEVMODEW 结构修复**：Windows 在 dmCollate 后有 8 字节保留区（bits@168/width@172/height@176），
  平铺结构缺位导致整体错位（曾读出 32x1920 垃圾值），补 `_pad8` 后正确读出 1920x1080（sizeof=220）。
- 需重启服务端生效（已重启）。

### 客户端 (index.html)
- 「更多」显示器区「切换」按钮改名 **「主屏互换」**（cmd/动画不变），toast 显示服务端结果
  （如「主屏已切到 显示器2」）。

### 已验证
- py_compile / node --check 通过；只读拓扑探针正确读出主屏与坐标（1920x1080 @0,0）；
  服务重启后 `display_switch` 单屏场景正确返回「只有一个显示器，无需切换」。
- **当前拓扑：仅 DISPLAY1 一台在挂接**（DISPLAY2-18 为 Todesk/MuMu/Lebo 虚拟 USB 屏，均未挂接）——
  双屏实切待第二台显示器挂接后自然生效。

## 2026-11-29 — 「更多」第二页区块互换 + 记录位置收纳框

### 「更多」面板第二页
- 区块互换：**键盘联动**（按钮+说明）挪到页首，**输入框聚焦**（📍 记录位置+记录框）放下面。
- `#focusList` 升级为收纳框：1px 边框 + 12px 圆角 + 内边距，**高度定死 200px 不随内容伸缩**
  （超出框内滚动，touch 顺滑 + overscroll-behavior:contain 防滚动穿透）；
  外圈加 1.5px `--sub` 深色描边 ring（box-shadow），与页面玻璃背景明确区分；空态提示文字在框内。
- JS 零改动：renderFocusList 选择器/重录/删除/trash 动画挂载全部照旧；键盘联动为纯本地开关
  （.on 翻转 + localStorage 持久化），换位后功能不受影响。

### 已验证
- ego-browser 实测：DOM 顺序 键盘联动在上、h4 序正确；框 border 1px/radius 12px/max-height 200px/
  overflow-y auto；空态文字在框内；联动开关点击翻转 + kzq_kb_link 持久化正常（测试后已复原原状态）。

## 2026-11-29 — 常用键全面板图标化（27 键统一视觉）

### 素材
- 新增 7 个 useAnimations（kebab 直链下载, MIT, lottie 结构校验通过）：checkBox/clipboard/crop/
  zoomIn/searchToX/home/cornerUpRight。目录结论：站点 ~300 图标, JSON 直链为 kebab-case；
  无 search/checkbox 词形, 以 zoom-in(查找)/check-box(全选)/crop(截图)替代更贴切。

### 常用键 27 键视觉
- 页 1：全选=checkBox、复制=copy、粘贴=clipboard、剪切=scissors、撤销=rotateCcw、查找=zoomIn、
  保存=save（7/9）；Ctrl+Enter/Esc 保持文字键帽。短标签化（combo 进 aria-label）防溢出。
- 页 2：截图=crop（剪刀让位给剪切）、刷新=refreshCcw、搜索栏=searchToX、资源管理器=folder、
  新标签=plusCircle、关标签=xSquare（6/9）；Tab/Win+D 桌面/Alt+Tab 保持文字键帽（模式开关文字更明确）。
- 页 3（6/9 图标）：Home=home、End=cornerUpRight、↑←→↓=arrowLeft 旋转矩阵（keypop 作用域新增
  .dir-up/right/down 旋转 CSS, 同遥控 D-Pad 方案）；**Del/PgUp/PgDn 应用户要求回归文字键帽**。
- 面板内图标零重复；跨面板复用（refreshCcw/folder 等与「更多」面板）。

### 已验证
- 7 个下载文件 lottie 结构校验通过（layers 非空）；ego-browser 拦截实测全 27 键点击回归：
  请求体 27/27 零不匹配（图标化未碰坏任何通路）、has-ico 挂载 22/22、
  方向键旋转矩阵 up=90°/down=-90°/right=180° 正确；node --check 通过。

## 2026-11-29 — 常用键去重：页 2 Ctrl+S 槽位换截图，页 1 复原 9 键

### 常用键 (keypop)
- 页 2 首位 **Ctrl+S 保存 → 截图**（Win+Shift+S，scissors 动画；截图键从页 1 第 4 行挪来）。
- 页 1 撤掉第 4 行截图键，**复原 9 键 3 行原布局**（面板高度回到 174px）；保留 Ctrl+Enter / Ctrl+S 保存。
- Ctrl+S 全面板只剩页 1 一个入口，截图唯一入口在页 2——零重复。

### 已验证
- ego-browser 拦截实测：页 1=9 键无截图有保存、页 2=截图就位 Ctrl+S 已除、
  页 2 截图点击=「combo:[win,shift,s]」、面板高度 174px 复原。

## 2026-11-29 — 常用键第 1 页三键改造（Ctrl+Enter / Ctrl+S / 系统截图）

### 常用键第 1 页 (keypop page 1)
- Enter → **Ctrl+Enter**（文字键帽）；⌫ 退格 → **Ctrl+S 保存**（save.json，现成未占用）；
  新增第 4 行 **截图** 键 = `Win+Shift+S` 调系统截图工具条（scissors.json，现成未占用）。
- 3×3 → 10 键溢出第 4 行（截图独占一行），面板高度 +52px（44+8），服务端白名单
  **零改动**——enter/s/win/shift 均已在 COMBO_WHITELIST，combo n=1 走 hotkey 天然支持三键。
- 第一页退格移除：输入框自带退格直删 + 页 3 Del 键兜底；页 2 原 Ctrl+S 保留（双入口）。

### 已验证
- ego-browser 拦截实测：三键 DOM/请求体逐一正确（ctrl,enter / ctrl,s / win,shift,s）、
  退格已移除、10 键布局；真机 Win+Shift+S 一发即中——SnippingTool 进程拉起，工具条上屏。

## 2026-11-29 — Alt+Tab 连跳模式 v2（挂住 Alt, 点按=Tab, 原生可视切换器）

### 交互（用户定义的操控逻辑）
- **常用键第 2 页 Alt+Tab 键**：长按 0.6s 开/关连跳模式——开=电脑端 Alt 挂住（按钮点亮+toast），
  模式中**每次点按=Tab 单击**（Windows 切换器在电脑屏幕上逐格可视，点准再关），再长按=Alt↑ 提交关闭；
  非模式短按=切上一窗（保留）。OK 键与其他键保持原样。
- **点其他任何键/按钮/触控板自动退出**（document capture 先发 release 再执行该操作，chainFetch 串行保序）。
- 手机切后台 pagehide keepalive 发 release；服务端 10s watchdog 兜底，三层防 Alt 卡键。

### 服务端 (server.py)
- 上一轮已加 `combo(keys, n)`（n>1 修饰键按住+末位连击，`finally` 兜底 keyUp）。
- 本轮新增 `/api/key {hold|release}` 修饰键挂起原语（win/ctrl/alt/shift，pynput press/release；
  **win→Key.cmd**——pynput 在 Windows 无 Key.win，首启即崩已修复）；`threading.Timer` 10s watchdog
  自动抬起防卡键；combo n 与原有端点行为不变。需重启服务端生效（已重启）。

### 已验证
- py_compile / node --check 通过；重启后 hold/release 真机实测（shift 挂 0.8s 抬起，200 ok）；
- ego-browser 拦截实测完整闭环：长按开={hold:alt}+.on+toast、模式中点按×2=两个 {key:tab}、
  长按关={release:alt}+熄灭、点 Enter 等其他键=release 先行+自动退、非模式短按=combo 切上一窗。
  （测试窗口间歇性定时器节流会把临界 0.6-0.7s 长按退化为点按，1.3s 长按复测关闭路径通过；真机不受影响）

## 2026-11-29 — 常用键面板加分页点（当前页长条指示）

### 常用键 (keypop)
- 顶部新增 `#keyDots` 三个分页点，绝对定位悬浮在顶部原有 12px 留白带内（top:4px）：
  **不占文档流，面板高度/三行按钮位置与加分页点前分毫不差**（实测面板高 174=172+2 边框，按钮行起点 13px）。
- 形状：非当前页=4×4px 正圆（--line），当前页拉成 20px 胶囊长条（--acc）；
  圆角统一 `border-radius:2px`（=高的一半：窄时正圆、宽时标准胶囊，端点半圆不变形）。
  （不用 50%：宽高不等的 50% 水平/垂直半径不等，长条会呈椭圆）width/background .2s morph。
- 同款样式应用到「更多」面板分页点（sheetDots 原为 14/22px 线条式→圆点/胶囊，点态/翻页 JS 不变）；
  全页两组分页点视觉统一。
- 点态与翻页统一走 `setKeyPage`：滑动手势、点按分页点直达该页，三处入口同一状态源。
- 分页点 pointerdown preventDefault：翻页不抢输入框焦点，手机键盘保持弹出。
- 滑动后误触拦截（keypop 捕获段 stopPropagation）对分页点同样生效；点条 4px 带不遮挡按钮行。

### 已验证
- node --check 语法通过；ego-browser 实测：面板高复原（174px）、按钮行 top=13px 未动、
  点条 5–9px 悬浮带与按钮零重叠、圆点 4px/长条 20px 形状正确、点第 2 点翻页+点态联动、
  点分页点后输入框焦点保持、更多面板分页点同款样式翻页联动正常。
  （后台测试标签页渲染冻结会让过渡停在起点，关过渡复测确认；真机正常走过渡）

## 2026-11-29 — 遥控面板退格键改为方向键模式切换

### 遥控模式 (3×3 九宫格)
- 原「⌫ 退格」位改为「⌨ 方向」切换键（id=btnArrow，文字键帽无动画，.on 点亮同 模式/拖拽）。
- 默认 D-Pad=焦点空间导航（原行为不变）；点「⌨ 方向」后 D-Pad 四向直发键盘 ↑↓←→ 物理键：
  `/api/stream {key,n}` → `_srv_tap`(pynput)，常用键第三页同款通路，零 UIA 开销。服务端零改动。
- 长按连发沿用原 timer（500ms 起跳/200ms 步进），键盘模式每 tick 发 n=2。
- 镜像记账与常用键 handler 一致：↑↓ 盲键 `resetMirror()` 作废镜像，←→ 相对移动 `caretAtEnd=false`。
- 切换状态同步：navName=键盘方向键/未就绪 + toast 提示；收面板（closeRemote）静默复位回导航模式。
- 点按钮不抢焦点白名单加入 btnArrow（同 btnRemote/btnDrag：点完收键盘用触控板）。
- 退格功能无损：手机输入框退格直删 + 常用键第一页 ⌫ 退格均保留。

### 已验证
- node --check 语法通过；ego-browser 实测：面板内退格已移除（btnArrow 存在、remoteDirs=4）、
  切换 on/off 状态与 toast/navName 正确、键盘模式短按↑=1 条 /api/stream、长按 700ms=3 条（连发生效）、
  导航模式↑=/api/remote、收面板后 arrowKeys 复位 false。（截图因 ego 窗口不产帧未留档，功能断言全部通过）

## 2026-11-28 — 操控模式图标统一 + 面板页控件优化

### 操控模式 (3×3 九宫格, nav-extra 隐藏行未动)
- 返回=cornerUpLeft(本地复用)、拖拽=mousePointer(替换内联 hand SVG, .hand-ico CSS 一并移除)、↑←→↓ 四向统一 arrowLeft + CSS 旋转（up=90°/right=180°/down=-90°）。
- 四向用同一文件的坑：v3 的 arrow-up/down 是淡出型循环动画（180帧@60fps，仅末尾淡出），当点按反馈观感差；rotate 加在 .ico 容器上（lottie 在 svg 根写内联 transform，样式表盖不过内联）。
- OK / Tab / 模式 保持文字键帽（无语义匹配图标）；⌫ 退格 已是 delete 动画不变。
- 素材新增：anims/arrowLeft.json、anims/mousePointer.json（useAnimations v3, MIT）。

### 「更多」面板
- 移除头部关闭钮（HTML + onclick；关闭路径保留：点遮罩/切页互斥）。
- 分页指示改线条式：非当前 14×3px(--line)、当前 22×3px(--acc)，width/background .2s 过渡；#sheetHead 加 position:relative，#sheetDots 绝对居中（原 space-between 三元素因标题/关闭钮宽度差导致两点偏左，实测修复后偏移 0.0px）。

### 已验证
- ego-browser 实测：七键图标全部挂载（含旋转矩阵逐一核对）、关闭钮移除、分页线居中 0.0px、切页线条切换正常；node --check 语法通过。

## 2026-11-28 — useAnimations 状态图标集成（加载/成功/删除）

### 新增
- 连接状态三态动画（header `#conn`）：连接中=loadingV2 循环圈、已连接=checkmark 绿勾播一次停末帧、未连接=error 红叉；图标色随深浅主题与 `--ok/--danger` 联动（`stateAnimData/playStateIcon/mountConnState`，缓存键含主题+颜色变体）。
- toast 提示带状态图标：含 失败/错误/无效/重试/未连/异常 字样=error 红叉，其余=checkmark 绿勾；每次弹出重播（`mountToastIco`，`#toast` 结构加 `#toastIco/#toastT`）。
- 删除类按钮动画：焦点档案「删」=trash（renderFocusList 动态挂载）、Del 键与两处「⌫ 退格」=delete。
- 「更多」面板关闭钮 ✕=xSquare（复用已有 anims/xSquare.json，此前未接线）；「📍 记录位置」=mapPin（emoji 移出 .emo，图标+文字并存）。

### 素材
- 新增 6 个 Lottie：loadingV2/checkmark/error/delete/trash/mapPin（useAnimations v3，MIT，https://useanimations.com/icons/<id>.json）。
- 已有 30 个按钮动画与 chevron 滚轮均保持不变；lottie 加载失败一律退回纯文字/emoji 兜底（.live 才显示图标）。

### 已验证
- node --check 语法通过；浏览器实测：已连接绿勾、成功/失败 toast、面板图标、浅色主题整体换色、删除钮动态挂载全部正常；页面自带 30s 版本自检自动刷新。

## 2026-11-26 — 清理本地启动器

- 移除 `start_debug_browser.bat` 与 `start_dsh_cdp.bat`。
- 保留浏览器 DOM 语义层能力；文档改为手动启动带调试端口的浏览器。
- 清理 README、测试提示与代码注释中的启动器引用。

## 2026-11-26 — 清理测试产物

- 移除已入库的一次性测试截图、滚轮开发截图、实机探测脚本和根目录输入测试文件。
- 保留可复用的自动化测试与 fixture。
- `.gitignore` 增加测试截图、滚轮开发目录、一次性实机探测脚本的忽略规则。

## 2026-11-26 — 遥控导航修复与手机面板简化

### 修复

- UIA 导航结果新增 `actual_zone`，并真实回写 `moved / name / rect / zone / editing`，避免提示已移动但状态仍停留在旧焦点。
- UIA 初始落点在目标区域为空时，回退到整窗口落点，并按实际落点区域恢复导航状态。
- `zone-empty` 与 `zone-end` 一样触发跨区自由回退；跨区横向导航放宽为约 72° 方向锥，避免侧栏到主区/搜索区被硬拦在边缘。
- 保持弹层/菜单围栏逻辑，不把跨区回退引入弹窗内部。

### 界面

- 手机端「遥控模式」面板收敛为 3 行核心九键，并与「常用键」面板保持同尺寸。
- 状态条与「区域 / 模式 / 焦点」高级入口保留在 DOM 和 JS 中，但默认隐藏；后续如需恢复可以单独重新暴露。

### 已验证

- ChatGPT 页面：从侧栏“新聊天”按右键可跨区到“搜索”，区域由 `SIDEBAR` 更新为 `SEARCH`。
- 后续 `↓ / ↑ / ←` 均继续同步更新 `label / rect / zone`，不再出现“该方向没有更多元素”的状态滞留。
