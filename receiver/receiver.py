#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy 截图收件服务（仅监听本机 127.0.0.1:17890）。

接口：
  GET  /ping    健康检查，返回收件箱目录、已收张数、自动发送开关、当前目标应用
  GET  /config  返回目标应用设置（可选列表 + 当前选中）
  POST /config  修改目标应用设置，body JSON：{"target_app": "workbuddyai" | "workbuddy"}
  POST /upload  接收 PNG 图片（?url=&title=&prompt=&autosend=1&target_app=可选单次覆盖）
                保存到 inbox/，当 autosend=1 时自动把截图送进所选应用并发送问题
  GET  /latest  返回最近一张截图（PNG）

每张截图保存为 inbox/shot_YYYYMMDD_HHMMSS_mmm.png，
同时更新 inbox/latest.json 和 inbox/index.jsonl。

另外会在后台安装一个键盘钩子（hotkey_hook.py）：浏览器里按 Alt+A 时转发为
扩展的备用快捷键 Alt+Shift+K，避免被微信等占用 Alt+A 的程序抢走。
"""

import importlib
import json
import sys
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import autosend  # noqa: E402
import hotkey_hook  # noqa: E402

HOST = "127.0.0.1"
PORT = 17890

BASE_DIR = HERE.parent
INBOX = BASE_DIR / "inbox"
INBOX.mkdir(parents=True, exist_ok=True)

# 无窗口方式启动（pythonw.exe / 计划任务）时没有控制台，把日志落到 receiver.log，
# 这样后台常驻也能排查问题；有控制台时保持原样直接打印。
if sys.stdout is None or sys.stderr is None:
    try:
        _logf = open(BASE_DIR / "receiver.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _logf
        if sys.stderr is None:
            sys.stderr = _logf
    except Exception:
        pass

PNG_SIG = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 60 * 1024 * 1024


def list_shots():
    return sorted(INBOX.glob("shot_*.png"))


def dispatch_to_agent(image_path, prompt, cfg, log=None):
    """把「截图 + 问题」交给目标 Agent（适配器可插拔）。

    autosend_config.json 里的 "adapter" 决定用哪个适配器：
      - "workbuddy"（默认）：内置 UI 自动化，把截图和问题送进 WorkBuddy 当前会话；
      - 其它名字 <name>：加载 receiver/adapter_<name>.py，
        该文件需实现 send(image_path, prompt, cfg, log) -> {"ok": bool, "error": str}。
        仓库自带 adapter_custom.py（通用 HTTP webhook）作为模板。
    """
    name = str(cfg.get("adapter", "workbuddy") or "workbuddy").strip().lower()
    if name == "workbuddy":
        return autosend.send_to_workbuddy(str(image_path), prompt, cfg, log=log)
    try:
        mod = importlib.import_module(f"adapter_{name}")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"加载适配器 adapter_{name}.py 失败：{exc}"}
    fn = getattr(mod, "send", None)
    if not callable(fn):
        return {"ok": False, "error": f"adapter_{name}.py 里需要定义 send(image_path, prompt, cfg, log) 函数"}
    try:
        return fn(str(image_path), prompt, cfg, log or (lambda *a: None))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"适配器 {name} 执行异常：{exc}"}


class Handler(BaseHTTPRequestHandler):
    server_version = "ShotInbox/2.2"

    # ---------- helpers ----------

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass

    # ---------- routes ----------

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/ping":
            shots = list_shots()
            cfg = autosend.load_config()
            target = autosend.resolve_target(cfg)
            self._json(
                200,
                {
                    "ok": True,
                    "inbox": str(INBOX),
                    "count": len(shots),
                    "latest": shots[-1].name if shots else None,
                    "autosend": bool(cfg.get("enabled", True)),
                    "adapter": str(cfg.get("adapter", "workbuddy") or "workbuddy"),
                    "target_app": target["id"],
                    "target_label": target["label"],
                    "version": "2.2",
                },
            )
            return

        if parsed.path == "/config":
            cfg = autosend.load_config()
            target = autosend.resolve_target(cfg)
            self._json(
                200,
                {
                    "ok": True,
                    "target_app": str(cfg.get("target_app") or "workbuddyai"),
                    "target_label": target["label"],
                    "targets": [
                        {"id": k, "label": v["label"], "process_name": v["process_name"]}
                        for k, v in autosend.TARGET_PRESETS.items()
                    ],
                },
            )
            return

        if parsed.path == "/latest":
            shots = list_shots()
            if not shots:
                self._json(404, {"ok": False, "error": "no screenshot yet"})
                return
            data = shots[-1].read_bytes()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)

        # 扩展诊断日志：POST /log  {"src": "...", "msg": "..."}
        if parsed.path == "/log":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw = self.rfile.read(min(max(length, 0), 65536)) if length > 0 else b""
            try:
                payload = json.loads(raw.decode("utf-8", "replace") or "{}")
                src = str(payload.get("src", "ext"))[:20]
                msg = str(payload.get("msg", ""))[:2000]
            except Exception:
                src, msg = "raw", raw.decode("utf-8", "replace")[:2000]
            line = f"[{datetime.now().strftime('%H:%M:%S')}] [{src}] {msg}"
            print(line, flush=True)
            try:
                with (INBOX / "extension.log").open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except Exception:
                pass
            self._json(200, {"ok": True})
            return

        # 把截图写入系统剪贴板：POST /clipboard （body 为 PNG）
        if parsed.path == "/clipboard":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BYTES:
                self._json(400, {"ok": False, "error": "invalid body size"})
                return
            data = self.rfile.read(length)
            if not data.startswith(PNG_SIG):
                self._json(400, {"ok": False, "error": "only png accepted"})
                return
            try:
                autosend.set_clipboard_image_bytes(data)
                self._json(200, {"ok": True})
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"ok": False, "error": str(exc)})
            return

        # 修改目标应用：POST /config  {"target_app": "workbuddyai" | "workbuddy"}
        if parsed.path == "/config":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw = self.rfile.read(min(max(length, 0), 65536)) if 0 < length <= 65536 else b""
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                self._json(400, {"ok": False, "error": "body 必须是 JSON"})
                return
            target_app = str(payload.get("target_app", "")).strip()
            if target_app not in autosend.TARGET_PRESETS:
                valid = ", ".join(autosend.TARGET_PRESETS.keys())
                self._json(400, {"ok": False, "error": f"未知的 target_app：{target_app!r}，可选：{valid}"})
                return
            cfg = autosend.save_config({"target_app": target_app})
            target = autosend.resolve_target(cfg)
            print(f"[config] 目标应用已切换为 {target['label']}（{target['process_name']}）", flush=True)
            self._json(200, {"ok": True, "target_app": target_app, "target_label": target["label"]})
            return

        if parsed.path != "/upload":
            self._json(404, {"ok": False, "error": "not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BYTES:
            self._json(400, {"ok": False, "error": "invalid body size"})
            return

        data = self.rfile.read(length)
        if not data.startswith(PNG_SIG):
            self._json(400, {"ok": False, "error": "only png accepted"})
            return

        now = datetime.now()
        stamp = now.strftime("%Y%m%d_%H%M%S_") + f"{now.microsecond // 1000:03d}"
        name = f"shot_{stamp}.png"
        path = INBOX / name
        n = 1
        while path.exists():
            name = f"shot_{stamp}_{n}.png"
            path = INBOX / name
            n += 1

        path.write_bytes(data)

        qs = urllib.parse.parse_qs(parsed.query)
        url = (qs.get("url") or [""])[0]
        title = (qs.get("title") or [""])[0]
        prompt = (qs.get("prompt") or [""])[0].strip()
        want_autosend = (qs.get("autosend") or ["0"])[0] == "1"

        cfg = autosend.load_config()
        req_target = (qs.get("target_app") or [""])[0].strip()
        if req_target in autosend.TARGET_PRESETS:
            cfg = {**cfg, "target_app": req_target}  # 单次请求覆盖，不改持久化配置
        autosend_result = None

        if want_autosend:
            if not cfg.get("enabled", True):
                autosend_result = {"ok": False, "error": "自动发送已在 receiver/autosend_config.json 中关闭"}
            else:
                try:
                    autosend_result = dispatch_to_agent(
                        path, prompt, cfg, log=lambda *a: print(*a, flush=True)
                    )
                except Exception as exc:  # noqa: BLE001
                    autosend_result = {"ok": False, "error": f"自动发送异常：{exc}"}
                if not autosend_result.get("ok"):
                    print(f"[autosend] 失败: {autosend_result.get('error')}", flush=True)

        meta = {
            "file": name,
            "path": str(path),
            "size": len(data),
            "time": now.isoformat(timespec="seconds"),
            "url": url,
            "title": title,
            "prompt": prompt,
            "autosent": bool(autosend_result and autosend_result.get("ok")),
        }

        (INBOX / "latest.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (INBOX / "index.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(meta, ensure_ascii=False) + "\n")

        shot_title = title[:40] or "(无标题)"
        sent_note = ""
        if autosend_result is not None:
            sent_note = "  -> WorkBuddy 已发送" if autosend_result.get("ok") else "  -> 自动发送失败"
        print(f"[{now.strftime('%H:%M:%S')}] saved {name}  {len(data) // 1024} KB  {shot_title}{sent_note}", flush=True)

        payload = {"ok": True, **meta}
        if autosend_result is not None:
            payload["autosend"] = autosend_result
        self._json(200, payload)


def main():
    port = PORT
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass

    try:
        server = ThreadingHTTPServer((HOST, port), Handler)
    except OSError as exc:
        print(f"启动失败：端口 {port} 可能已被占用（{exc}）")
        print("如果服务已经在运行，无需重复启动。")
        sys.exit(1)

    print(f"截图收件服务已启动: http://{HOST}:{port}")
    print(f"收件箱目录: {INBOX}")
    print(f"自动发送到 WorkBuddy: {'已启用' if autosend.load_config().get('enabled', True) else '已关闭'}")
    print("保持本窗口开启；按 Ctrl+C 停止。", flush=True)

    # 安装 Alt+A 转发钩子（仅 Windows 生效）
    hotkey_hook.start(log=lambda *a: print(*a, flush=True))

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
