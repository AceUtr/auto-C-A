# -*- coding: utf-8 -*-
"""通用 HTTP 适配器模板：把「截图 + 问题」POST 给你自己的 Agent / 服务。

用法：
  1. 复制本文件为 receiver/adapter_<name>.py（例如 adapter_myagent.py）；
  2. 在 receiver/autosend_config.json 里设置 "adapter": "<name>"，
     并填好 "custom_endpoint"（你的 Agent 接口地址），需要鉴权时填 "custom_token"；
  3. 重启 start-receiver.bat。

约定：
  send(image_path, prompt, cfg, log) -> {"ok": bool, "error"?: str, "detail"?: any}

默认发送的 JSON：
  {
    "prompt": "用户的问题",
    "image_base64": "<PNG 的 base64>",
    "image_mime": "image/png",
    "image_path": "本地截图路径（本机服务可直接读）",
    "source": "auto-C&A"
  }
如果你的 Agent 接口字段不同（比如要 multipart 上传、要 OpenAI messages 格式），
改下面的 build_payload() 即可，扩展和收件服务都不用动。
"""

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path


def build_payload(image_path, prompt):
    png = Path(image_path).read_bytes()
    return {
        "prompt": prompt,
        "image_base64": base64.b64encode(png).decode("ascii"),
        "image_mime": "image/png",
        "image_path": str(image_path),
        "source": "auto-C&A",
    }


def send(image_path, prompt="", cfg=None, log=None):
    cfg = cfg or {}
    log = log or (lambda *a: None)

    endpoint = str(cfg.get("custom_endpoint") or "").strip()
    if not endpoint:
        return {"ok": False, "error": "未配置 custom_endpoint（在 receiver/autosend_config.json 里填写你的 Agent 接口地址）"}

    payload = build_payload(image_path, prompt)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    token = str(cfg.get("custom_token") or "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token

    timeout = float(cfg.get("custom_timeout_s") or 60)
    req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")[:500]
            log(f"adapter: POST {endpoint} -> HTTP {resp.status}")
            return {"ok": 200 <= resp.status < 300, "detail": body}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        return {"ok": False, "error": f"HTTP {exc.code}: {body}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"请求 {endpoint} 失败：{exc}"}
