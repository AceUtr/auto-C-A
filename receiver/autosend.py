# -*- coding: utf-8 -*-
"""默认适配器（WorkBuddy）：把截图自动送进 WorkBuddy 当前会话。

流程：找到 WorkBuddy 主窗口 -> 切到前台 -> 点击输入框 -> 粘贴截图 -> 粘贴问题 -> 回车发送。
仅支持 Windows；所有坐标都按窗口比例计算，可在 autosend_config.json 里微调。

想适配别的桌面 Agent：复制本文件为 adapter_<name>.py，把 send_to_workbuddy 改名为
send(image_path, prompt, cfg, log)，再改窗口识别与点击比例即可（见 docs/ADAPTING.md）。
"""

import ctypes
import ctypes.wintypes as wt
import io
import json
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
CONFIG_PATH = BASE / "autosend_config.json"

DEFAULT_CONFIG = {
    "enabled": True,
    "click_x_ratio": 0.5,
    "click_y_ratio": 0.85,
    "default_prompt": "帮我看看这张截图：先说明画面里有什么；如果里面有题目请解答，如果是报错或界面问题请分析原因并给出解决办法。",
    "delay_after_focus_ms": 450,
    "delay_after_image_paste_ms": 1100,
    "delay_after_text_paste_ms": 450,
    "window_title_keyword": "WorkBuddy",
    "process_name": "workbuddyai-app.exe",
    "target_app": "workbuddyai",
}

# 可选的 WorkBuddy 目标应用预设：两台客户端进程名不同，靠进程名精确区分。
# 想加其它同名窗口的应用，在这里加一项即可。
TARGET_PRESETS = {
    "workbuddyai": {
        "label": "WorkBuddy AI",
        "process_name": "workbuddyai-app.exe",
        "window_title_keyword": "WorkBuddy AI",
    },
    "workbuddy": {
        "label": "WorkBuddy",
        "process_name": "workbuddy-app.exe",
        "window_title_keyword": "WorkBuddy",
    },
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        if CONFIG_PATH.exists():
            cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except Exception:
        pass
    return cfg


def save_config(updates):
    """把 updates 合并写回 autosend_config.json（保留其它已有配置项）。"""
    data = {}
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    data.update(updates)
    CONFIG_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return load_config()


def resolve_target(cfg):
    """根据 cfg['target_app'] 解析出实际用于找窗口的进程名、标题关键字和显示名。"""
    tid = str(cfg.get("target_app") or "").strip()
    preset = TARGET_PRESETS.get(tid)
    if preset:
        return {
            "id": tid,
            "label": preset["label"],
            "process_name": preset["process_name"].lower(),
            "window_title_keyword": preset["window_title_keyword"],
        }
    # target_app 为空或未知时，退回配置文件里手写的窗口参数
    return {
        "id": "custom",
        "label": str(cfg.get("process_name") or "WorkBuddy"),
        "process_name": str(cfg.get("process_name") or "").lower(),
        "window_title_keyword": str(cfg.get("window_title_keyword") or "WorkBuddy"),
    }


if sys.platform != "win32":

    def send_to_workbuddy(image_path, prompt="", cfg=None, log=None):
        return {"ok": False, "error": "自动发送仅支持 Windows"}

else:
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32

    # ---- 原型声明（64 位下必须显式声明句柄类型） ----
    u.OpenClipboard.argtypes = [wt.HWND]
    u.OpenClipboard.restype = wt.BOOL
    u.CloseClipboard.restype = wt.BOOL
    u.EmptyClipboard.restype = wt.BOOL
    u.SetClipboardData.argtypes = [wt.UINT, ctypes.c_void_p]
    u.SetClipboardData.restype = ctypes.c_void_p
    u.RegisterClipboardFormatW.argtypes = [wt.LPCWSTR]
    u.RegisterClipboardFormatW.restype = wt.UINT

    k.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    k.GlobalAlloc.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k.GlobalUnlock.restype = wt.BOOL
    k.GlobalFree.argtypes = [ctypes.c_void_p]
    k.GlobalFree.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k.OpenProcess.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.CloseHandle.restype = wt.BOOL
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    k.QueryFullProcessImageNameW.restype = wt.BOOL

    u.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]
    u.IsWindowVisible.argtypes = [wt.HWND]
    u.GetWindowTextLengthW.argtypes = [wt.HWND]
    u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u.GetWindowThreadProcessId.restype = wt.DWORD
    u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    u.IsIconic.argtypes = [wt.HWND]
    u.SetForegroundWindow.argtypes = [wt.HWND]
    u.GetForegroundWindow.restype = wt.HWND
    u.BringWindowToTop.argtypes = [wt.HWND]
    u.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    u.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
    u.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]

    VK_MENU = 0x12
    VK_SHIFT = 0x10
    VK_CONTROL = 0x11
    VK_RETURN = 0x0D
    VK_V = 0x56
    KEYEVENTF_KEYUP = 0x0002
    CF_DIB = 8
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    _dpi_done = False

    def _ensure_dpi_aware():
        global _dpi_done
        if _dpi_done:
            return
        _dpi_done = True
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                u.SetProcessDPIAware()
            except Exception:
                pass

    # ---- 剪贴板 ----

    def _open_clipboard():
        for _ in range(30):
            if u.OpenClipboard(None):
                return True
            time.sleep(0.03)
        return False

    def _clip_set(fmt, data):
        h = k.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h:
            raise OSError("GlobalAlloc failed")
        p = k.GlobalLock(h)
        if not p:
            k.GlobalFree(h)
            raise OSError("GlobalLock failed")
        ctypes.memmove(p, data, len(data))
        k.GlobalUnlock(h)
        if not u.SetClipboardData(fmt, h):
            k.GlobalFree(h)
            raise OSError("SetClipboardData failed")

    def set_clipboard_image_bytes(png):
        """把 PNG 字节写入系统剪贴板（同时提供 PNG 与 CF_DIB 两种格式）。"""
        from PIL import Image

        img = Image.open(io.BytesIO(png)).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "BMP")
        dib = buf.getvalue()[14:]  # 去掉 14 字节 BITMAPFILEHEADER，即 CF_DIB
        if not _open_clipboard():
            raise OSError("无法打开剪贴板")
        try:
            u.EmptyClipboard()
            _clip_set(u.RegisterClipboardFormatW("PNG"), png)
            _clip_set(CF_DIB, dib)
        finally:
            u.CloseClipboard()

    def set_clipboard_image(image_path):
        set_clipboard_image_bytes(Path(image_path).read_bytes())

    def set_clipboard_text(text):
        data = text.encode("utf-16-le") + b"\x00\x00"
        if not _open_clipboard():
            raise OSError("无法打开剪贴板")
        try:
            u.EmptyClipboard()
            _clip_set(CF_UNICODETEXT, data)
        finally:
            u.CloseClipboard()

    # ---- 窗口 ----

    def _window_pid(hwnd):
        pid = wt.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def _process_exe(pid):
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(1024)
            if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return buf.value.rsplit("\\", 1)[-1].lower()
            return ""
        finally:
            k.CloseHandle(h)

    def find_workbuddy_window(cfg):
        target = resolve_target(cfg)
        strict_title = target["id"] == "custom"  # 预设目标靠进程名精确区分，不再硬卡窗口标题
        found = []
        CB = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        def cb(hwnd, lparam):
            try:
                if not u.IsWindowVisible(hwnd):
                    return True
                n = u.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                cls = ctypes.create_unicode_buffer(128)
                u.GetClassNameW(hwnd, cls, 128)
                if cls.value != "Chrome_WidgetWin_1":
                    return True
                # 进程名是区分两个 WorkBuddy 的关键判据，必须严格匹配
                exe = _process_exe(_window_pid(hwnd))
                if target["process_name"] and exe != target["process_name"]:
                    return True
                if strict_title:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(hwnd, buf, n + 1)
                    if target["window_title_keyword"].lower() not in buf.value.lower():
                        return True
                # 最小化窗口的 rect 是系统占位值（尺寸很小），不能按面积过滤，先收下，恢复后再取真实尺寸
                iconic = bool(u.IsIconic(hwnd))
                r = wt.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
                if not iconic and area <= 10000:
                    return True
                # 排序优先级：正常显示 > 最小化；同状态面积大的优先
                score = (0 if iconic else 10**15) + area
                found.append((score, hwnd, iconic, left_top(r), r.right, r.bottom))
            except Exception:
                pass
            return True

        def left_top(r):
            return r.left, r.top

        u.EnumWindows(CB(cb), 0)
        if not found:
            return None
        found.sort(key=lambda x: -x[0])
        _, hwnd, iconic, lt, right, bottom = found[0]
        return {"hwnd": hwnd, "left": lt[0], "top": lt[1], "right": right, "bottom": bottom, "iconic": iconic}

    def force_foreground(hwnd):
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
        else:
            u.ShowWindow(hwnd, 5)  # SW_SHOW
        time.sleep(0.18)
        if u.GetForegroundWindow() == hwnd:
            return True
        # 模拟一次 Alt 键，绕过前台锁定
        u.keybd_event(VK_MENU, 0, 0, 0)
        u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        u.SetForegroundWindow(hwnd)
        time.sleep(0.18)
        if u.GetForegroundWindow() == hwnd:
            return True
        # AttachThreadInput 兜底
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None)
        cur_tid = k.GetCurrentThreadId()
        u.AttachThreadInput(cur_tid, fg_tid, True)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        u.AttachThreadInput(cur_tid, fg_tid, False)
        time.sleep(0.18)
        return u.GetForegroundWindow() == hwnd

    # ---- 键鼠 ----

    def _key(vk, up=False):
        u.keybd_event(vk, 0, KEYEVENTF_KEYUP if up else 0, 0)

    def press_key(vk, hold=0.03):
        _key(vk)
        time.sleep(hold)
        _key(vk, True)
        time.sleep(0.04)

    def hotkey(*vks):
        for vk in vks:
            _key(vk)
            time.sleep(0.02)
        for vk in reversed(vks):
            _key(vk, True)
            time.sleep(0.02)

    def click_at(x, y):
        u.SetCursorPos(int(x), int(y))
        time.sleep(0.06)
        u.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
        time.sleep(0.04)
        u.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
        time.sleep(0.05)

    # ---- 主流程 ----

    def send_to_workbuddy(image_path, prompt="", cfg=None, log=None):
        _ensure_dpi_aware()
        cfg = cfg or load_config()
        prompt = (prompt or "").strip() or cfg.get("default_prompt", "")
        log = log or (lambda *a: None)

        target = resolve_target(cfg)
        label = target["label"]
        win = find_workbuddy_window(cfg)
        if not win:
            return {"ok": False, "error": f"没找到 {label} 窗口（进程 {target['process_name']}），请先打开 {label}"}

        hwnd = win["hwnd"]
        # 最小化的窗口先恢复，再切到前台
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)  # SW_RESTORE
            time.sleep(0.35)
        if not force_foreground(hwnd) or u.GetForegroundWindow() != hwnd:
            return {"ok": False, "error": f"无法把 {label} 窗口切到前台（可能被系统前台锁定）"}

        time.sleep(cfg.get("delay_after_focus_ms", 450) / 1000.0)
        # 恢复/切换后重新读取真实窗口位置尺寸（最小化时的 rect 是无效坐标，不能用）
        r_now = wt.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r_now))
        w = r_now.right - r_now.left
        h = r_now.bottom - r_now.top
        if w < 200 or h < 200 or u.GetForegroundWindow() != hwnd:
            return {"ok": False, "error": f"{label} 窗口尺寸或前台状态异常（{w}x{h}），已中止发送以免发错窗口"}

        cx = r_now.left + w * float(cfg.get("click_x_ratio", 0.5))
        cy = r_now.top + h * float(cfg.get("click_y_ratio", 0.85))

        # 1) 点击输入框
        click_at(cx, cy)
        time.sleep(0.15)

        # 2) 粘贴截图
        set_clipboard_image(image_path)
        time.sleep(0.08)
        hotkey(VK_CONTROL, VK_V)
        time.sleep(cfg.get("delay_after_image_paste_ms", 1100) / 1000.0)

        # 3) 粘贴问题文本
        set_clipboard_text(prompt)
        time.sleep(0.08)
        hotkey(VK_CONTROL, VK_V)
        time.sleep(cfg.get("delay_after_text_paste_ms", 450) / 1000.0)

        # 4) 回车发送
        press_key(VK_RETURN)
        time.sleep(0.12)

        log(f"autosend: 已发送到 {label}（点击坐标 {int(cx)},{int(cy)}，窗口 {w}x{h}）")
        return {"ok": True, "detail": "sent", "click": [int(cx), int(cy)], "prompt": prompt, "target": label}
