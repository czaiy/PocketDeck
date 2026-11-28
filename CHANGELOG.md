# Changelog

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
