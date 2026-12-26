# 适配你自己的 Agent（Adapting auto-C&amp;A to your Agent）

auto-C&amp;A 把整条链路拆成三段，**换 Agent 只需要改第三段**：

| 段 | 位置 | 职责 | 换 Agent 要改吗 |
| --- | --- | --- | --- |
| ① 采集 | `extension/` | 浏览器内 `Alt+A` 框选、裁剪、提问框、上传 | 不用 |
| ② 转运 | `receiver/receiver.py` | 收图落盘、写剪贴板、诊断日志、按 `adapter` 分发 | 不用 |
| ③ 投递 | `receiver/autosend.py`（默认 WorkBuddy）或 `receiver/adapter_<name>.py` | 把「截图 + 问题」送进目标 Agent | **只改这里** |

切换方式：`receiver/autosend_config.json` 里设置

```jsonc
{ "adapter": "workbuddy" }   // 默认：WorkBuddy 桌面端
{ "adapter": "custom" }      // 通用 HTTP 适配器 adapter_custom.py
{ "adapter": "myagent" }     // 你自己的 receiver/adapter_myagent.py
```

改完重启 `start-receiver.bat`。扩展弹窗底部会显示当前适配器（`/ping` 返回 `adapter` 字段）。

---

## 适配器接口约定

`receiver/adapter_<name>.py` 必须提供：

```python
def send(image_path: str, prompt: str, cfg: dict, log) -> dict:
    """
    参数：
      image_path : 收件箱里这张截图的本地绝对路径（PNG）
      prompt     : 用户在提问框里输入的问题；没输入则是默认提问（已非空）
      cfg        : autosend_config.json 的完整内容
      log        : log("...") 打印到收件服务窗口
    返回：
      {"ok": True, "detail": "任意说明"}            # 成功
      {"ok": False, "error": "失败原因"}            # 失败（扩展通知里会显示）
    """
```

- 返回 `ok=True` 时，扩展提示「已发送到 WorkBuddy 并自动提问」并显示成功角标；`ok=False` 时显示 `error`。
- `send()` 抛异常不会导致服务崩溃，会被捕获为 `{"ok": False, "error": "适配器 xxx 执行异常：..."}`。
- 耗时操作请自行控制超时（HTTP 适配器默认 60s，可配 `custom_timeout_s`）。

---

## 方式 A：HTTP 接口（任何能收 JSON 的 Agent 服务）

仓库自带 `receiver/adapter_custom.py`，默认 POST 这样的 JSON：

```json
{
  "prompt": "帮我看看这张截图：……",
  "image_base64": "<PNG 的 base64>",
  "image_mime": "image/png",
  "image_path": "C:\\...\\inbox\\shot_20261226_131104_620.png",
  "source": "auto-C&A"
}
```

配置：

```jsonc
{
  "adapter": "custom",
  "custom_endpoint": "http://127.0.0.1:8000/ask",
  "custom_token": "sk-xxx",       // 可留空；非空时带 Authorization: Bearer sk-xxx
  "custom_timeout_s": 60
}
```

接口格式不同？改 `adapter_custom.py` 的 `build_payload()`（例如改成 multipart 上传、OpenAI `messages` 格式、Gemini `inline_data` 等）。示例（OpenAI 兼容的视觉接口）：

```python
def build_payload(image_path, prompt):
    b64 = base64.b64encode(Path(image_path).read_bytes()).decode()
    return {
        "model": "gpt-4o-mini",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        }],
    }
```

---

## 方式 B：桌面应用（UI 自动化，默认 WorkBuddy 的做法）

`receiver/autosend.py` 就是一份完整参考实现，流程：

```
找窗口（标题关键字 + 类名 Chrome_WidgetWin_1 + 进程名）
  → 强制切前台（ShowWindow + Alt 技巧 + AttachThreadInput 兜底）
  → 按窗口比例点击输入框（click_x_ratio, click_y_ratio）
  → 剪贴板写图片（PNG + CF_DIB 两种格式）→ Ctrl+V
  → 剪贴板写问题文本 → Ctrl+V
  → 回车
```

适配别的桌面 Agent：复制成 `receiver/adapter_myagent.py`，把 `send_to_workbuddy` 改名 `send`，改这几处：

| 要改的地方 | 位置 |
| --- | --- |
| 窗口识别（标题 / 进程 / 类名） | `find_workbuddy_window()` 与配置 `window_title_keyword`、`process_name` |
| 输入框点击位置（窗口宽高比例） | 配置 `click_x_ratio`、`click_y_ratio` |
| 各步等待时间 | 配置 `delay_after_focus_ms`、`delay_after_image_paste_ms`、`delay_after_text_paste_ms` |
| 如果目标不是"粘贴 + 回车"（例如要点发送按钮） | 改 `send()` 末尾，用 `click_at()` 点按钮 |

可复用的工具函数：`set_clipboard_image_bytes(png)`、`set_clipboard_text(text)`、`force_foreground(hwnd)`、`hotkey(*vks)`、`press_key(vk)`、`click_at(x, y)`、`find_workbuddy_window(cfg)`。

排错：先看收件服务窗口里 `autosend: 已发送到 ...（点击坐标 x,y，窗口 WxH）` 的坐标是否符合预期；点不中输入框就微调比例；粘贴后图还没出现就调大 `delay_after_image_paste_ms`。

> 注意：UI 自动化依赖目标窗口在前台，会抢焦点，这是桌面端 Agent 没有本地 API 时的通用兜底方案。如果你的 Agent 提供 API / CLI，优先用方式 A / C。

---

## 方式 C：命令行 Agent（CLI）

```python
# receiver/adapter_mycli.py
import subprocess

def send(image_path, prompt="", cfg=None, log=None):
    cfg = cfg or {}
    exe = cfg.get("cli_path", "my-agent")
    try:
        r = subprocess.run(
            [exe, "ask", "--image", image_path, "--prompt", prompt],
            capture_output=True, text=True, timeout=float(cfg.get("cli_timeout_s", 120)),
            encoding="utf-8", errors="replace",
        )
        return {"ok": r.returncode == 0, "detail": (r.stdout or r.stderr)[:500]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
```

```jsonc
{ "adapter": "mycli", "cli_path": "my-agent", "cli_timeout_s": 120 }
```

---

## 调试建议

1. 先手动调接口验证转运链路（不经过浏览器）：
   ```bash
   curl -X POST --data-binary @inbox/shot_xxx.png "http://127.0.0.1:17890/upload?prompt=hello&autosend=1"
   ```
   返回 JSON 里的 `autosend` 字段就是适配器的返回值。
2. 在 `send()` 里 `log(...)` 关键步骤，日志会同时出现在收件服务窗口。
3. 扩展侧诊断日志：`inbox/extension.log`（`[bg]` 后台、`[off]` 隐藏文档、`content:` 页面脚本）。
4. 临时不想真的发送：把 `"enabled": false`，链路仍会走完收件 + 写剪贴板，只是不投递给 Agent。

---

## 附：为什么不用扩展直接调 Agent

- 浏览器扩展无法可靠地操作本机其它应用窗口，也没有任意本地进程的执行权限；
- 桌面端 Agent（如 WorkBuddy）通常没有公开的"向当前会话发消息"本地 API；
- 本机服务作为中间层，可以自由替换投递方式（UI 自动化 / HTTP / CLI），同时把网络访问限制在 `127.0.0.1`。

如果将来某个 Agent 开放了本地 HTTP 接口，只需要把 `adapter` 切到 `custom` 并填 `custom_endpoint`，浏览器侧完全不用动。
