# auto-C&amp;A · 浏览器截图直送 Agent

> 在浏览器里 `Alt + A` 框选一块区域 → 截图和问题自动送进你的 AI Agent（**默认适配 WorkBuddy**）并直接提问 → 按 `Alt + Z` 一键回到浏览器。
> 不用切窗口、不用手动粘贴。扩展不启用时不会发送任何内容。

![框选后的快捷提问框](docs/panel.png)

---

## 一、这套东西在解决什么问题

用 AI 问网页上的题、报错、界面问题时，最烦的不是"问"，而是中间那一串手工动作：

```
截图 → 切到 AI 窗口 → Ctrl+V 贴图 → 打字提问 → 回车 → 看完答案 → 切回浏览器
```

**auto-C&amp;A 的方法论：把「截什么 + 问什么」和「交给谁」拆成两段，中间用一个本机 HTTP 服务衔接。**

```
┌──────────────────────────── 浏览器（Chrome / Edge） ────────────────────────────┐
│  扩展「截图传送门」                                                              │
│   Alt+A → 页面内框选（Shadow DOM 遮罩）                                          │
│         → 扩展截屏 + 裁剪（Service Worker 内 OffscreenCanvas）                    │
│         → 页面内弹出提问框（5 秒不输入自动发；回车立即发；可输入自定义问题；Esc 取消）│
│         → POST http://127.0.0.1:17890/upload   （PNG + prompt + 来源页面）        │
└──────────────────────────────────────────────────────────────────────────────┘
                                     │  仅本机回环 127.0.0.1，不上传外网
                                     ▼
┌──────────────────────── 本机收件服务 receiver（Python 标准库） ─────────────────────┐
│  收件箱 inbox/：shot_*.png、latest.json、index.jsonl、extension.log              │
│  路由：/upload 收图  /clipboard 写剪贴板  /latest 最近一张  /log 诊断日志  /ping   │
│  分发：dispatch_to_agent()  按 autosend_config.json 的 "adapter" 选择适配器        │
│         ├─ adapter = "workbuddy"（默认）→ autosend.py：UI 自动化送进 WorkBuddy     │
│         └─ adapter = "<name>"          → adapter_<name>.py 的 send()（你自己写）   │
│  键盘钩子 hotkey_hook.py：                                                       │
│         ├─ 浏览器前台：吞掉 Alt+A，补发扩展备用键 Alt+Shift+K（绕开微信占用 Alt+A） │
│         └─ WorkBuddy 前台：Alt+Z 把浏览器窗口切回前台                              │
└──────────────────────────────────────────────────────────────────────────────┘
                                     │
                                     ▼
                 你的 Agent（默认 WorkBuddy；也可换成任意桌面应用 / HTTP 接口 / CLI）
```

**三个设计原则**（想换 Agent 的人只需要关心第 3 条）：

1. **截图与提问留在浏览器侧**：扩展负责框选、裁剪、输入问题，不关心目标是谁，所以换 Agent 不用改扩展。
2. **本机服务只做"转运"**：收图、落盘、记录元数据、写剪贴板，全部只监听 `127.0.0.1`，不经过任何第三方服务器。
3. **"交给谁"由适配器决定**：`receiver/autosend_config.json` 里的 `"adapter"` 选适配器；默认 `workbuddy`，想接别的 Agent 就新增一个 `receiver/adapter_<name>.py`，实现 `send(image_path, prompt, cfg, log) -> {"ok": bool, ...}` 即可。详见 [docs/ADAPTING.md](docs/ADAPTING.md)。

---

## 二、功能一览

| 功能 | 说明 |
| --- | --- |
| `Alt + A` 框选截图 | 浏览器内任意网页（内置页面、扩展商店、PDF 除外） |
| 页面内快捷提问框 | 620px 宽的大输入框，自动聚焦 |
| 5 秒自动提问 | 不输入：5 秒后按「默认提问」自动发送 |
| 回车立即发送 | 空着直接回车 = 跳过 5 秒等待，立即用默认提问发送 |
| 自定义提问 | 框里输入问题后回车发送（`Shift+Enter` 换行，输入时倒计时暂停） |
| `Esc` 取消 | 不发送任何内容 |
| 默认提问可改 | 扩展弹窗「设置 → 默认提问」里自定义 |
| 两个 WorkBuddy 可切换 | 扩展弹窗「设置 → 发送到哪个应用」一键选择 WorkBuddy AI 或另一个 WorkBuddy（按进程名区分） |
| 自动送进 Agent 并回车 | 默认适配 WorkBuddy：切前台 → 点输入框 → 粘贴截图 → 粘贴问题 → 回车 |
| `Alt + Z` 返回浏览器 | 发送后 WorkBuddy 在前台，按 `Alt+Z` 回到刚才的浏览器窗口 |
| 自动复制到剪贴板 | 截图同时写入系统剪贴板（PNG + CF_DIB），本地服务没开时也能手动粘贴 |
| 备用触发方式 | `Alt + Shift + K`（扩展备用键）、点扩展图标 →「框选截图并发送」 |
| 开关明确 | 扩展停用 / 卸载后，`Alt+A` 不会发送任何内容 |

---

## 三、快速开始（默认适配 WorkBuddy）

环境：Windows 10/11 + Python 3.9+（需 `Pillow`：`pip install pillow`）+ Edge / Chrome（版本 ≥ 116）。

1. **启动本地服务**：双击 `start-receiver.bat`，保持黑窗口开着。
   ```
   截图收件服务已启动: http://127.0.0.1:17890
   [hotkey] Alt+A 转发已启用：浏览器内 Alt+A → Alt+Shift+K；WorkBuddy 内 Alt+Z → 返回浏览器
   ```
   > **不想每次手动开？** 在仓库根目录用 PowerShell 运行一次 `install-autostart.ps1`（`powershell -ExecutionPolicy Bypass -File install-autostart.ps1`）：
   > 它会注册计划任务「auto-C-A Receiver」——登录 Windows 后自动以无窗口方式启动服务，之后每 5 分钟看护一次（挂了自动拉起、已在跑不重复启动），日志写到 `receiver.log`。
   > 取消自启：`Unregister-ScheduledTask -TaskName "auto-C-A Receiver" -Confirm:$false`。
2. **加载扩展**：浏览器打开 `edge://extensions`（Chrome 为 `chrome://extensions`）→ 打开「开发人员模式」→「加载解压缩的扩展」→ 选择本仓库的 `extension` 文件夹。
3. **固定扩展图标**（可选）：点扩展图标可看到服务状态、最近一张截图、设置。
4. **使用**：在网页上按 `Alt + A` → 拖拽框选 → 松开 → 提问框弹出：
   - 什么都不输入：5 秒后自动用默认提问发送；
   - 直接回车：立即用默认提问发送（跳过等待）；
   - 输入自定义问题后回车：按你的问题发送；
   - `Esc`：取消。
5. 发送后 WorkBuddy 自动来到前台开始回答；看完按 `Alt + Z` 回到浏览器继续。

> 修改 `extension/background.js` 后需要在扩展卡片上点「重新加载」；只改 `content.js` 时下次按 `Alt+A` 自动生效。

### 快捷键冲突说明

- 微信默认把 `Alt + A` 注册成系统级全局热键，会抢在浏览器前面；Edge 自己占用了 `Alt+Shift+S / Y / P / F / D / O`；Chrome/Edge 扩展命令又不接受 `Ctrl+Alt+*`（AltGr 冲突）。
- 所以本地服务的键盘钩子做了转发：**浏览器前台**按 `Alt+A` → 吞掉并补发扩展备用键 `Alt+Shift+K`；**其它程序前台** `Alt+A` 原样放行，微信截图照常可用。
- 本地服务没开时：`Alt+A` 可能被微信抢走，用 `Alt+Shift+K` 或点扩展图标即可。

---

## 四、换成你自己的 Agent（方法论落地）

**只需要动一处：写一个适配器，或改一行配置。** 扩展、收件服务、快捷键都不用改。

### 方式 A：你的 Agent 有 HTTP 接口（最简单）

仓库自带通用 HTTP 适配器 `receiver/adapter_custom.py`：把 `{prompt, image_base64, image_mime, image_path}` 以 JSON POST 给你配置的地址（可选 `Authorization: Bearer <token>`）。

```jsonc
// receiver/autosend_config.json
{
  "enabled": true,
  "adapter": "custom",
  "custom_endpoint": "http://127.0.0.1:8000/ask",   // 你的 Agent 接口
  "custom_token": "",                                // 需要鉴权时填
  "custom_timeout_s": 60
}
```

重启 `start-receiver.bat` 即生效。接口字段不一样就改 `adapter_custom.py` 里的 `build_payload()`。

### 方式 B：你的 Agent 是桌面应用（UI 自动化，像 WorkBuddy 那样）

1. 复制 `receiver/autosend.py` 为 `receiver/adapter_<name>.py`，把 `send_to_workbuddy` 改名为 `send(image_path, prompt, cfg, log)`；
2. 改窗口识别（`window_title_keyword` / `process_name` / 类名）和输入框点击比例（`click_x_ratio` / `click_y_ratio`，按窗口宽高比例算，换分辨率不用改）；
3. `autosend_config.json` 里设 `"adapter": "<name>"`，重启服务。

`autosend.py` 里的 `set_clipboard_image_bytes()`（PNG + CF_DIB 双格式）、`force_foreground()`、`hotkey()`、`press_key()`、`click_at()` 都是通用工具函数，可直接复用。

### 方式 C：你的 Agent 是命令行工具（CLI）

写一个 `receiver/adapter_mycli.py`：

```python
import subprocess

def send(image_path, prompt="", cfg=None, log=None):
    cfg = cfg or {}
    cmd = [cfg.get("cli_path", "my-agent"), "ask", "--image", image_path, "--prompt", prompt]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace")
        return {"ok": r.returncode == 0, "detail": (r.stdout or r.stderr)[:500]}
    except Exception as e:
        return {"ok": False, "error": str(e)}
```

```jsonc
{ "adapter": "mycli", "cli_path": "my-agent" }
```

### 适配器约定

```python
# receiver/adapter_<name>.py
def send(image_path: str, prompt: str, cfg: dict, log) -> dict:
    """把截图 + 问题交给目标 Agent。
    返回 {"ok": True, ...} 或 {"ok": False, "error": "原因"}；
    log("...") 会打印到收件服务窗口。"""
```

- `adapter = "workbuddy"` 是内置默认值，不配置 `adapter` 时也用它；
- 适配器抛异常不会让服务崩溃，会以 `{"ok": False, "error": ...}` 记录并通知扩展；
- 扩展侧看到的成功/失败，就是 `send()` 返回的 `ok`；
- 更多细节与排错见 [docs/ADAPTING.md](docs/ADAPTING.md)。

---

## 五、配置项（`receiver/autosend_config.json`）

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `enabled` | `true` | 是否自动发送到 Agent；`false` 时只存收件箱 + 写剪贴板 |
| `adapter` | `"workbuddy"` | 适配器名：`workbuddy` 或 `adapter_<name>.py` 的 `<name>` |
| `click_x_ratio` / `click_y_ratio` | `0.5` / `0.85` | WorkBuddy 适配器：输入框在窗口中的相对位置 |
| `default_prompt` | 见文件 | 兜底默认提问（扩展弹窗里设置过的优先） |
| `delay_after_focus_ms` | `450` | 切前台后等待 |
| `delay_after_image_paste_ms` | `1100` | 粘贴截图后等待（图大/机器慢可调大） |
| `delay_after_text_paste_ms` | `450` | 粘贴问题后、回车前等待 |
| `window_title_keyword` / `process_name` | `WorkBuddy` / `workbuddyai-app.exe` | 自定义窗口识别（未指定 `target_app` 预设时才用） |
| `target_app` | `"workbuddyai"` | 内置目标：`workbuddyai`（WorkBuddy AI，`workbuddyai-app.exe`）或 `workbuddy`（另一个 WorkBuddy，`workbuddy-app.exe`）。**按进程名严格区分，两个同时开着也不会发错** |
| `custom_endpoint` / `custom_token` / `custom_timeout_s` | 空 / 空 / `60` | 通用 HTTP 适配器配置 |

扩展弹窗「设置」里还有：本地接收地址、**发送到哪个应用**（下拉选择后立即生效并写入 `target_app`，也可点「保存设置」）、自动发送开关、自动复制开关、**默认提问提示词**。切换目标前请先打开对应那个应用的窗口；两个 WorkBuddy 窗口前台时都支持 `Alt+Z` 返回浏览器。

---

## 六、本地服务接口（仅监听 127.0.0.1:17890）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/ping` | 健康检查：收件箱路径、已收张数、`autosend` 开关、`adapter`、当前 `target_app` / `target_label`、版本 |
| GET | `/config` | 返回可选目标应用列表 `targets` 与当前 `target_app` |
| POST | `/config` | 切换目标应用：body `{"target_app": "workbuddyai"}` 或 `{"target_app": "workbuddy"}`，立即写入配置文件生效 |
| POST | `/upload?url=&title=&prompt=&autosend=1&target_app=` | 请求体为 PNG；保存后若 `autosend=1` 则交给适配器（`target_app` 可选，单次覆盖目标而不改持久配置） |
| POST | `/clipboard` | 请求体为 PNG；由本地服务写入系统剪贴板（PNG + CF_DIB） |
| GET | `/latest` | 返回最近一张截图 PNG |
| POST | `/log` | `{"src": "...", "msg": "..."}`，追加写入 `inbox/extension.log` |

`inbox/latest.json` 记录最近一张的来源网页标题、URL、问题、保存路径与是否已自动发送；`inbox/index.jsonl` 为历史追加。

---

## 七、目录结构

```
auto-C&A/
├─ extension/                  # 浏览器扩展（Manifest V3，Chrome / Edge 通用）
│  ├─ manifest.json           # 权限、命令（Alt+A 主键 / Alt+Shift+K 备用键）
│  ├─ background.js           # 后台：截屏、SW 内 OffscreenCanvas 裁剪、暂存、上传、通知
│  ├─ content.js              # 页面内框选遮罩 + 快捷提问框（Shadow DOM 隔离）
│  ├─ offscreen.html/.js      # 隐藏文档：裁剪 / 写剪贴板兜底
│  ├─ popup.html/.css/.js     # 弹窗：状态、最近一张、设置（含默认提问）
│  └─ icons/
├─ receiver/
│  ├─ receiver.py             # 本地服务：收图、保存、/clipboard、/log、适配器分发
│  ├─ autosend.py             # 默认适配器（WorkBuddy）：UI 自动化 + 剪贴板/键鼠工具
│  ├─ adapter_custom.py       # 通用 HTTP 适配器模板（接你自己的 Agent 接口）
│  ├─ hotkey_hook.py          # 键盘钩子：Alt+A 转发为 Alt+Shift+K；Alt+Z 返回浏览器
│  └─ autosend_config.json    # 适配器与自动发送配置
├─ docs/
│  ├─ ADAPTING.md             # 适配其他 Agent 的详细指南
│  └─ panel.png               # 提问框界面截图
├─ inbox/                     # 收件箱（运行时生成，已 gitignore）
├─ start-receiver.bat         # 双击启动本地服务（前台黑窗口）
├─ install-autostart.ps1      # 一键注册开机自启 + 看门狗计划任务（后台无窗口常驻）
├─ tools/gen_icons.py         # 重新生成扩展图标
├─ LICENSE                    # MIT
└─ README.md
```

---

## 八、常见问题

- **按 `Alt+A` 没反应**：先确认本地服务在运行（`curl http://127.0.0.1:17890/ping` 或 `start-receiver.bat` 开着；钩子负责转发）；再确认扩展已启用；`edge://extensions/shortcuts` 里应显示 `Alt+A` 与 `Alt+Shift+K`。
- **重启电脑后不想每次手动开服务**：跑一次 `install-autostart.ps1`（见第三节），之后登录 Windows 自动常驻；排查问题看仓库根目录的 `receiver.log`。
- **弹窗圆点变红**：本地服务没启动。此时截图仍会存收件箱并写剪贴板，但不会自动发送。
- **提示"当前页面是浏览器内置页面，无法截图"**：`edge://`、`chrome://`、扩展商店、PDF 阅读器等不允许注入脚本。
- **自动发送失败**：看收件服务窗口的 `[autosend]` 日志；WorkBuddy 窗口布局变化时微调 `click_x_ratio` / `click_y_ratio`，或调大粘贴延时。
- **发送后想回浏览器**：按 `Alt+Z`（WorkBuddy 前台时生效；其它程序里 `Alt+Z` 不受影响）。
- **剪贴板没写上**：弹窗里点「复制图片」；或确认本地服务在运行（`POST /clipboard` 由它完成）。
- **页面弹窗（modal dialog）里框选不了 / 框到的是弹窗文字**：遮罩会自动挂进页面自己的 top layer 弹窗内，正常情况无需处理。若某个站点的弹窗用了特殊结构导致仍不可用，用 [docs/modal-dialog-test.html](docs/modal-dialog-test.html) 复现并反馈。
- **想换 Agent**：见第四节与 [docs/ADAPTING.md](docs/ADAPTING.md)，只改 `adapter` 与对应适配器文件。

---

## 九、隐私与安全

- 收件服务只绑定 `127.0.0.1:17890`，不对外网开放；扩展只申请访问 `127.0.0.1` / `localhost` 的主机权限。
- 截图只保存在本机 `inbox/`，是否发送、发给谁完全由你本机的 `autosend_config.json` 决定。
- 键盘钩子只处理两件事：浏览器前台的 `Alt+A`（转发给扩展）、WorkBuddy 前台的 `Alt+Z`（切回浏览器）；不记录、不转发其它按键。
- 适配器（`adapter_<name>.py`）是你自己的代码，拥有本机同等权限，请只使用你信任的适配器。

## 十、License

[MIT](LICENSE) © 2026 AceUtr
