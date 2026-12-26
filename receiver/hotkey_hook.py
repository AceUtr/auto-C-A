# -*- coding: utf-8 -*-
"""全局键盘钩子：
1) 把浏览器里的 Alt+A 翻译成扩展的备用快捷键 Alt+Shift+K；
2) 在 WorkBuddy 等 Agent 窗口前台时，按 Alt+Z 把浏览器窗口切回前台（"返回浏览器"）。

背景：
- 微信默认用 Alt+A 截图（系统级全局热键），会抢在浏览器前面吃掉 Alt+A；
- Edge 自己占用了 Alt+Shift+S / Alt+Shift+Y / Alt+Shift+P/F/D/O 等组合；
- 扩展命令快捷键在 Windows 上不支持 Ctrl+Alt+*（会被判为非法，AltGr 冲突），
  所以转发键改用实测 Edge 未占用、系统级也空闲的 Alt+Shift+K。

这里用低级键盘钩子：只有当前台是浏览器时，才吞掉 Alt+A 并向浏览器补发
Alt+Shift+K（扩展的备用命令），其它程序里 Alt+A 原样放行（微信截图不受影响）。
同时记住最近一次触发截图的浏览器窗口；在 WorkBuddy 窗口前台按 Alt+Z 时，
把这个浏览器窗口切回前台（其它程序里的 Alt+Z 原样放行）。
"""

import ctypes
import ctypes.wintypes as wt
import sys
import threading
import time

BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "360se.exe",
    "360chrome.exe",
    "qqbrowser.exe",
    "arc.exe",
}

# 在这些 Agent 窗口前台时，Alt+Z 用于"返回浏览器"
AGENT_EXES = {
    "workbuddyai-app.exe",
    "workbuddy-app.exe",
}

VK_A = 0x41
VK_Z = 0x5A
VK_S = 0x53
VK_Y = 0x59
VK_K = 0x4B
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_LWIN = 0x5B
VK_RWIN = 0x5C
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
KEYEVENTF_KEYUP = 0x0002

_ULONG_PTR = ctypes.c_size_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


if sys.platform == "win32":
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32

    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
    u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wt.DWORD]
    u.SetWindowsHookExW.restype = ctypes.c_void_p
    u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
    u.CallNextHookEx.restype = ctypes.c_ssize_t
    u.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    u.GetMessageW.restype = ctypes.c_int
    u.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    u.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    u.GetForegroundWindow.restype = wt.HWND
    u.SetForegroundWindow.argtypes = [wt.HWND]
    u.SetForegroundWindow.restype = wt.BOOL
    u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    u.IsWindow.argtypes = [wt.HWND]
    u.IsWindow.restype = wt.BOOL
    u.IsWindowVisible.argtypes = [wt.HWND]
    u.IsIconic.argtypes = [wt.HWND]
    u.BringWindowToTop.argtypes = [wt.HWND]
    u.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u.GetWindowThreadProcessId.restype = wt.DWORD
    u.GetAsyncKeyState.argtypes = [ctypes.c_int]
    u.GetAsyncKeyState.restype = ctypes.c_short
    u.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
    u.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]
    u.GetWindowTextLengthW.argtypes = [wt.HWND]
    u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    k.GetCurrentThreadId.restype = wt.DWORD
    k.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k.OpenProcess.restype = ctypes.c_void_p
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    k.QueryFullProcessImageNameW.restype = wt.BOOL
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.CloseHandle.restype = wt.BOOL

    _proc_ref = None
    _exe_cache = {}
    _state = {"swallow_a": False, "swallow_z": False, "last_browser": None}
    _log = print

    def _foreground_exe():
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return ""
        pid = wt.DWORD(0)
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in _exe_cache:
            return _exe_cache[pid.value]
        exe = ""
        h = k.OpenProcess(0x1000, False, pid.value)
        if h:
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wt.DWORD(1024)
                if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    exe = buf.value.rsplit("\\", 1)[-1].lower()
            finally:
                k.CloseHandle(h)
        if exe:
            _exe_cache[pid.value] = exe
        return exe

    def _pid_exe(pid):
        if pid in _exe_cache:
            return _exe_cache[pid]
        exe = ""
        h = k.OpenProcess(0x1000, False, pid)
        if h:
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wt.DWORD(1024)
                if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    exe = buf.value.rsplit("\\", 1)[-1].lower()
            finally:
                k.CloseHandle(h)
        if exe:
            _exe_cache[pid] = exe
        return exe

    def _pick_browser_window():
        """优先用最近一次截图的浏览器窗口；没有记录时枚举一个可见的浏览器窗口。"""
        hwnd = _state.get("last_browser")
        if hwnd and u.IsWindow(hwnd) and u.IsWindowVisible(hwnd):
            return hwnd
        found = []

        def cb(h, lparam):
            try:
                if not u.IsWindowVisible(h) or u.GetWindowTextLengthW(h) <= 0:
                    return True
                cls = ctypes.create_unicode_buffer(128)
                u.GetClassNameW(h, cls, 128)
                if cls.value != "Chrome_WidgetWin_1":
                    return True
                pid = wt.DWORD(0)
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                if _pid_exe(pid.value) in BROWSER_EXES:
                    found.append(h)
            except Exception:
                pass
            return True

        try:
            u.EnumWindows(ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)(cb), 0)
        except Exception:
            pass
        return found[0] if found else None

    def _focus_window(hwnd):
        time.sleep(0.02)
        try:
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)  # SW_RESTORE
            else:
                u.ShowWindow(hwnd, 5)  # SW_SHOW
            u.keybd_event(VK_MENU, 0, 0, 0)
            u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
            u.SetForegroundWindow(hwnd)
            time.sleep(0.12)
            if u.GetForegroundWindow() != hwnd:
                fg = u.GetForegroundWindow()
                fg_tid = u.GetWindowThreadProcessId(fg, None)
                cur_tid = k.GetCurrentThreadId()
                u.AttachThreadInput(cur_tid, fg_tid, True)
                u.BringWindowToTop(hwnd)
                u.SetForegroundWindow(hwnd)
                u.AttachThreadInput(cur_tid, fg_tid, False)
        except Exception:
            pass

    def _inject_backup_shortcut():
        # 给浏览器补发 Alt+Shift+K（扩展的备用命令）
        time.sleep(0.02)
        u.keybd_event(VK_MENU, 0, 0, 0)
        time.sleep(0.01)
        u.keybd_event(VK_SHIFT, 0, 0, 0)
        time.sleep(0.01)
        u.keybd_event(VK_K, 0, 0, 0)
        time.sleep(0.03)
        u.keybd_event(VK_K, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.01)
        u.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.01)
        u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)

    def _hook_proc(nCode, wParam, lParam):
        try:
            if nCode == 0:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if kb.vkCode == VK_A:
                    is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if is_down:
                        if _state["swallow_a"]:
                            return 1  # 长按产生的重复按键也吞掉
                        alt = u.GetAsyncKeyState(VK_MENU) & 0x8000
                        ctrl = u.GetAsyncKeyState(VK_CONTROL) & 0x8000
                        win = (u.GetAsyncKeyState(VK_LWIN) | u.GetAsyncKeyState(VK_RWIN)) & 0x8000
                        if alt and not ctrl and not win:
                            fexe = _foreground_exe()
                            if fexe in BROWSER_EXES:
                                _state["swallow_a"] = True
                                _state["last_browser"] = u.GetForegroundWindow()
                                threading.Thread(target=_inject_backup_shortcut, daemon=True).start()
                                try:
                                    _log(f"[hotkey] Alt+A -> Alt+Shift+K（前台 {fexe}）")
                                except Exception:
                                    pass
                                return 1
                    else:
                        if _state["swallow_a"]:
                            _state["swallow_a"] = False
                            return 1
                elif kb.vkCode == VK_Z:
                    is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if is_down:
                        if _state["swallow_z"]:
                            return 1
                        alt = u.GetAsyncKeyState(VK_MENU) & 0x8000
                        ctrl = u.GetAsyncKeyState(VK_CONTROL) & 0x8000
                        win = (u.GetAsyncKeyState(VK_LWIN) | u.GetAsyncKeyState(VK_RWIN)) & 0x8000
                        if alt and not ctrl and not win:
                            fexe = _foreground_exe()
                            if fexe in AGENT_EXES:
                                hwnd = _pick_browser_window()
                                if hwnd:
                                    _state["swallow_z"] = True
                                    threading.Thread(target=_focus_window, args=(hwnd,), daemon=True).start()
                                    try:
                                        _log(f"[hotkey] Alt+Z -> 返回浏览器（前台 {fexe}）")
                                    except Exception:
                                        pass
                                    return 1
                    else:
                        if _state["swallow_z"]:
                            _state["swallow_z"] = False
                            return 1
        except Exception:
            pass
        return u.CallNextHookEx(None, nCode, wParam, lParam)

    def _run(log=None):
        global _proc_ref, _log
        if log:
            _log = log
        _proc_ref = HOOKPROC(_hook_proc)
        hook = u.SetWindowsHookExW(WH_KEYBOARD_LL, _proc_ref, None, 0)
        if not hook:
            _log("[hotkey] 安装键盘钩子失败，Alt+A 将无法自动转发（可用 Alt+Shift+K 或点扩展图标）")
            return
        _log("[hotkey] Alt+A 转发已启用：浏览器内 Alt+A → Alt+Shift+K；WorkBuddy 内 Alt+Z → 返回浏览器；其他程序不受影响")
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def start(log=None):
        t = threading.Thread(target=_run, args=(log,), daemon=True, name="alt-a-hook")
        t.start()
        return t

else:

    def start(log=None):
        return None
