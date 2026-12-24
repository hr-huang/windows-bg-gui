# -*- coding: utf-8 -*-
"""Separate-desktop background launch + real screenshot + cleanup (no focus steal).

The app runs on a NEW desktop of the same WinSta0; we never call SwitchDesktop, so it
structurally cannot take the user's foreground. The screenshot thread attaches to that
desktop (SetThreadDesktop) and enumerates with EnumDesktopWindows. Only the created
process tree is killed on exit.

Usage:
  uv run --with pillow,pywin32 python bg_desktop.py --cmd "<app command line>" --out shot.png
  add --keep to leave the app running (clean it up yourself by pid afterwards).
"""
import argparse, ctypes, ctypes.wintypes as wt, json, os, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bggui

U = ctypes.windll.user32
K = ctypes.windll.kernel32

class SI(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE)]
class PI(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]

_W2 = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
U.CreateDesktopW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p]
U.CreateDesktopW.restype = wt.HANDLE
U.EnumDesktopWindows.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPARAM]
U.EnumDesktopWindows.restype = wt.BOOL
U.SetThreadDesktop.argtypes = [wt.HANDLE]; U.SetThreadDesktop.restype = wt.BOOL
U.CloseDesktop.argtypes = [wt.HANDLE]; U.CloseDesktop.restype = wt.BOOL
K.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
                             ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(SI), ctypes.POINTER(PI)]
K.CreateProcessW.restype = wt.BOOL

def _fg():
    h = U.GetForegroundWindow()
    pd = wt.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(pd))
    pt = wt.POINT(); U.GetCursorPos(ctypes.byref(pt))
    return dict(pid=pd.value, hwnd=h, cur=(pt.x, pt.y))

def run_on_desktop(cmd, out, keep=False, wait=30, shots=1, monitor=True):
    res = {"mode": "separate_desktop", "cmd": cmd}
    samples, transitions = [], []
    stop = threading.Event()
    def mon():
        last = None
        while not stop.is_set():
            fi = _fg(); fi["t"] = round(time.time(), 3); samples.append(fi)
            key = (fi["hwnd"], fi["pid"])
            if last != key: transitions.append(fi); last = key
            time.sleep(0.02)
    if monitor:
        threading.Thread(target=mon, daemon=True).start()

    desk = "BgGuiDesk_%d" % os.getpid()
    hd = U.CreateDesktopW(desk, None, None, 0, 0x1F01FF, None)
    res["hdesk"] = bool(hd)
    if not hd:
        res["error"] = "CreateDesktop failed err=%d" % ctypes.GetLastError(); return res
    app_pids = set()
    cmd_pid = None
    try:
        si = SI(); si.cb = ctypes.sizeof(SI); si.lpDesktop = "WinSta0\\" + desk
        si.dwFlags = 0x1; si.wShowWindow = 7
        pi = PI()
        buf = ctypes.create_unicode_buffer(cmd)
        ok = K.CreateProcessW(None, buf, None, None, False, 0x08000000, None, None, ctypes.byref(si), ctypes.byref(pi))
        res["create_ok"] = bool(ok); cmd_pid = pi.dwProcessId; res["cmd_pid"] = cmd_pid
        if not ok:
            res["error"] = "CreateProcess failed err=%d" % ctypes.GetLastError(); return res

        def desk_windows():
            outw = []
            def cb(h, _):
                if U.IsWindowVisible(h):
                    pd = wt.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(pd))
                    app_pids.add(pd.value)
                    r = wt.RECT(); U.GetWindowRect(h, ctypes.byref(r))
                    outw.append(((r.right - r.left) * (r.bottom - r.top), h, pd.value))
                return True
            U.EnumDesktopWindows(hd, _W2(cb), 0)
            return outw

        def shot_worker():
            ok = U.SetThreadDesktop(hd)
            res["set_thread_desktop"] = bool(ok)
            if not ok:
                res["set_thread_desktop_err"] = ctypes.GetLastError(); return
            h = None; t1 = time.time()
            while time.time() - t1 < wait and not h:
                ws = desk_windows()
                if ws: h = max(ws)[1]
                else: time.sleep(0.5)
            res["hwnd"] = h
            def grab(tag):
                last = None
                for _ in range(24):
                    ws = desk_windows()
                    hw = max(ws)[1] if ws else None
                    if hw and U.IsWindow(hw):
                        if U.IsIconic(hw): U.ShowWindow(hw, 4)  # un-minimize on OUR desktop only
                        r = wt.RECT(); U.GetWindowRect(hw, ctypes.byref(r))
                        if r.right - r.left > 0 and r.bottom - r.top > 0:
                            last = bggui.shot(hw, tag); last["hwnd"] = hw
                            if not last["blank"]: return last
                    time.sleep(0.5)
                return last or {"error": "no valid window for " + tag}
            time.sleep(2)
            base, ext = os.path.splitext(out)
            for i in range(shots):
                tag = out if shots == 1 else "%s_%d%s" % (base, i + 1, ext)
                res["shot%d" % (i + 1)] = grab(tag)
                time.sleep(1)
        th = threading.Thread(target=shot_worker, daemon=True); th.start(); th.join(wait + 40)
        res["shot_thread_alive"] = th.is_alive()
        time.sleep(1)
    finally:
        stop.set(); time.sleep(0.1)
        res["app_pids"] = sorted(app_pids)
        res["ever_foreground"] = any(s["pid"] in app_pids for s in samples) if app_pids else None
        res["fg_transitions"] = len(transitions)
        res["samples"] = len(samples)
        res["cursor_max_step"] = max((abs(a["cur"][0]-b["cur"][0])+abs(a["cur"][1]-b["cur"][1]) for a, b in zip(samples, samples[1:])), default=0)
        if not keep:
            # Kill observed app pids too: packaged apps (WinUI Notepad) exit the stub pid
            # and run the window in a child, so killing cmd_pid alone leaks the app.
            rcs = {}
            for pid in sorted(app_pids | ({cmd_pid} if cmd_pid else set())):
                k = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
                rcs[pid] = k.returncode
            res["cleanup_rcs"] = rcs
            time.sleep(1)
        res["close_desktop"] = bool(U.CloseDesktop(hd))
    return res

def main():
    ap = argparse.ArgumentParser(description="Separate-desktop background launch + screenshot")
    ap.add_argument("--cmd", required=True, help="command line to launch on the new desktop")
    ap.add_argument("--out", required=True, help="screenshot output path (.png)")
    ap.add_argument("--keep", action="store_true", help="leave app running (clean up yourself)")
    ap.add_argument("--wait", type=int, default=30, help="seconds to wait for a window")
    ap.add_argument("--shots", type=int, default=1)
    ap.add_argument("--no-monitor", action="store_true")
    a = ap.parse_args()
    res = run_on_desktop(a.cmd, a.out, keep=a.keep, wait=a.wait, shots=a.shots, monitor=not a.no_monitor)
    print(json.dumps(res, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
