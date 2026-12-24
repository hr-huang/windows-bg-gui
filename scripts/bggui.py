# -*- coding: utf-8 -*-
"""bggui — verified Windows background GUI toolkit (no foreground / mouse / keyboard steal).
Selection table, known-invalid list and pitfalls: see ../references/tech.md and ../SKILL.md.
Deps: pillow (shot); websocket-client (CDP); uiautomation (UIA); pywin32 (COM/WMI); openpyxl (Excel read-back).
Usage: uv run --with pillow,websocket-client,uiautomation,pywin32,openpyxl python bggui.py <cmd> ...
No-steal criterion: target pid never equals foreground pid; minimized windows must be
restored with ShowWindow(4) before PrintWindow or the shot is blank."""
import argparse, ctypes, ctypes.wintypes as wt, hashlib, json, os, subprocess, time

u = ctypes.windll.user32; g = ctypes.windll.gdi32
u.GetWindowDC.argtypes = [wt.HWND]; u.GetWindowDC.restype = wt.HDC
g.CreateCompatibleDC.argtypes = [wt.HDC]; g.CreateCompatibleDC.restype = wt.HDC
g.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]; g.CreateCompatibleBitmap.restype = wt.HBITMAP
g.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]; g.SelectObject.restype = wt.HGDIOBJ
g.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
u.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]; u.PrintWindow.restype = wt.BOOL
u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]; g.DeleteDC.argtypes = [wt.HDC]; g.DeleteObject.argtypes = [wt.HGDIOBJ]
u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u.IsWindowVisible.argtypes = [wt.HWND]; u.IsIconic.argtypes = [wt.HWND]
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
u.GetForegroundWindow.restype = wt.HWND
u.GetWindowTextLengthW.argtypes = [wt.HWND]; u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]; u.ShowWindow.restype = wt.BOOL
u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_W = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

def pid_of(h):
    pd = wt.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pd)); return pd.value
def fg_pid():
    return pid_of(u.GetForegroundWindow())
def title(h):
    n = u.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1); return b.value
def cls(h):
    b = ctypes.create_unicode_buffer(256); u.GetClassNameW(h, b, 256); return b.value
def windows(pid=None, title_sub=None, cls_sub=None, visible_only=True):
    out = []
    def cb(h, _):
        if visible_only and not u.IsWindowVisible(h): return True
        p = pid_of(h)
        if pid is not None and p != pid: return True
        t, c = title(h), cls(h)
        if title_sub and title_sub not in t: return True
        if cls_sub and cls_sub not in c: return True
        r = wt.RECT(); u.GetWindowRect(h, ctypes.byref(r))
        out.append(dict(hwnd=h, pid=p, title=t, cls=c, iconic=bool(u.IsIconic(h)),
                        w=r.right - r.left, h=r.bottom - r.top))
        return True
    u.EnumWindows(_W(cb), 0)
    return out
def main_window(pid):
    """Largest visible window of pid (main-window heuristic, verified for RStudio/Excel)."""
    ws = windows(pid=pid)
    return max(ws, key=lambda d: d["w"] * d["h"])["hwnd"] if ws else None
def bottom(h):
    """Send to bottom without activating: HWND_BOTTOM + NOSIZE|NOMOVE|NOACTIVATE(0x13)."""
    return bool(u.SetWindowPos(h, 1, 0, 0, 0, 0, 0x13))
def restore_noactivate(h):
    """Minimized -> SW_SHOWNOACTIVATE(4), verified no focus steal; no-op if not minimized."""
    if u.IsIconic(h):
        u.ShowWindow(h, 4); return True
    return False
def shot(h, path):
    """Real PrintWindow(PW_RENDERFULLCONTENT=2) capture; returns std/md5/blank."""
    r = wt.RECT(); u.GetWindowRect(h, ctypes.byref(r)); w, hh = r.right - r.left, r.bottom - r.top
    hdc = u.GetWindowDC(h); mdc = g.CreateCompatibleDC(hdc); bmp = g.CreateCompatibleBitmap(hdc, w, hh); old = g.SelectObject(mdc, bmp)
    ok = u.PrintWindow(h, mdc, 2)
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]
    bi = BIH(); bi.biSize = ctypes.sizeof(BIH); bi.biWidth = w; bi.biHeight = -hh; bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * hh * 4); g.GetDIBits(mdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
    from PIL import Image, ImageStat
    img = Image.frombytes("RGB", (w, hh), buf.raw, "raw", "BGRX"); img.save(path)
    std = ImageStat.Stat(img.convert("L")).stddev[0]
    g.SelectObject(mdc, old); g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(h, hdc)
    size = os.path.getsize(path)
    return dict(ok=bool(ok), std=round(std, 2), md5=hashlib.md5(open(path, "rb").read()).hexdigest(),
                size=size, blank=(std < 5 or size < 2048))
def launch_noactivate(argv):
    """Launch with STARTUPINFO.wShowWindow=4 (SW_SHOWNOACTIVATE), no focus steal."""
    si = subprocess.STARTUPINFO(); si.dwFlags |= subprocess.STARTF_USESHOWWINDOW; si.wShowWindow = 4
    p = subprocess.Popen(argv, startupinfo=si)
    return p.pid
def wmi_detached(cmd, show=7):
    """WMI Win32_Process.Create detached launch (single-instance-lock apps / escaping a job).
    show=7 = minimized-no-activate. Uses ExecMethod_ (direct .Create raises on some builds)."""
    import win32com.client
    wmi = win32com.client.GetObject("winmgmts:{impersonationLevel=impersonate}!\\\\.\\root\\cimv2")
    si = wmi.Get("Win32_ProcessStartup").SpawnInstance_(); si.ShowWindow = show
    proc = wmi.Get("Win32_Process")
    ip = proc.Methods_("Create").InParameters.SpawnInstance_()
    ip.CommandLine = cmd
    ip.ProcessStartupInformation = si
    out = proc.ExecMethod_("Create", ip)
    return out.ProcessId if out.ReturnValue == 0 else None

# ---- UIA (Win32/WinUI/UWP input; only ValuePattern/InvokePattern, never mouse/keyboard) ----
def _walk(c, depth=0, acc=None):
    if acc is None: acc = []
    acc.append(c)
    if depth < 12:
        for ch in c.GetChildren():
            _walk(ch, depth + 1, acc)
    return acc
def uia_find(hwnd, name=None, aid=None, cls_name=None):
    import uiautomation as ua
    root = ua.ControlFromHandle(hwnd)
    for c in _walk(root):
        if name is not None and c.Name != name: continue
        if aid is not None and c.AutomationId != aid: continue
        if cls_name is not None and c.ClassName != cls_name: continue
        return c
    return None
def uia_set_value(hwnd, text, name=None, aid=None):
    """Notepad WinUI verified: DocumentControl Name='文本编辑器' ValuePattern.SetValue."""
    c = uia_find(hwnd, name=name, aid=aid)
    if c is None: return False
    c.GetValuePattern().SetValue(text); return True
def uia_value(hwnd, name=None, aid=None):
    c = uia_find(hwnd, name=name, aid=aid)
    return c.GetValuePattern().Value if c else None
def uia_invoke(hwnd, aid=None, name=None):
    """Calculator verified: CoreWindow hwnd + AutomationId button InvokePattern (no mouse)."""
    c = uia_find(hwnd, aid=aid, name=name)
    if c is None: return False
    c.GetInvokePattern().Invoke(); return True

# ---- CDP (Electron: RStudio/VSCode/Chrome; response nested result.result.value) ----
class CDP:
    def __init__(self, port=9222):
        import urllib.request, websocket
        ts = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json/list" % port, timeout=3))
        page = [t for t in ts if t["type"] == "page" and t["url"].startswith("http://127.0.0.1:")][0]
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=20)
        self._id = 0
        self.send("Runtime.enable"); self.send("Page.enable")
    def send(self, method, params=None):
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params or {}}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == self._id: return m
    def ev(self, expr):
        r = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        res = r.get("result", {})
        if "exceptionDetails" in res: return {"EXC": str(res["exceptionDetails"])[:300]}
        return res.get("result", {}).get("value")  # two levels deep
    def close(self): self.ws.close()
def rs_console_exec(cdp, code):
    r = cdp.ev("(function(){var e=document.getElementById('rstudio_console_input');if(!(e&&e.env&&e.env.editor))return 'NOENV';var a=e.env.editor;a.setValue(%s,-1);a.focus();return 'SET:'+a.getValue().length;})()" % json.dumps(code))
    time.sleep(0.15)
    for t in ("keyDown", "keyUp"):
        cdp.send("Input.dispatchKeyEvent", {"type": t, "modifiers": 0, "windowsVirtualKeyCode": 13, "key": "Enter", "code": "Enter", "nativeVirtualKeyCode": 13})
    return r
def rs_set_source(cdp, code):
    return cdp.ev("(function(){var e=document.getElementById('rstudio_source_text_editor');if(!(e&&e.env&&e.env.editor))return 'NOENV';var a=e.env.editor;a.setValue(%s,-1);a.focus();return a.getValue().length;})()" % json.dumps(code))
def rs_console_tail(cdp):
    return cdp.ev("(function(){var c=document.getElementById('rstudio_console_output');return c?c.innerText:'';})()") or ""
def rs_wait_marker(cdp, marker, timeout=12):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if marker in rs_console_tail(cdp): return True
        time.sleep(0.3)
    return False

# ---- Excel COM (strategy C, verified never steals focus) ----
def excel_start():
    import win32com.client as wc
    xl = wc.DispatchEx("Excel.Application"); xl.DisplayAlerts = False
    hwnd = xl.Hwnd
    return xl, hwnd, pid_of(hwnd)
def excel_show_noactivate(xl, hwnd):
    """Hidden fill -> WindowState=-4140(xlMinimized) -> Visible=True -> ShowWindow(4) -> wait 2s."""
    xl.WindowState = -4140; time.sleep(0.3)
    xl.Visible = True; time.sleep(0.5)
    u.ShowWindow(hwnd, 4); time.sleep(2.0)

def main():
    ap = argparse.ArgumentParser(description="Background GUI toolkit (no focus steal)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fg")
    p = sub.add_parser("list"); p.add_argument("--pid", type=int)
    p = sub.add_parser("shot"); p.add_argument("--pid", type=int, required=True); p.add_argument("--out", required=True); p.add_argument("--restore", action="store_true"); p.add_argument("--bottom", action="store_true")
    p = sub.add_parser("bottom"); p.add_argument("--pid", type=int, required=True)
    p = sub.add_parser("restore"); p.add_argument("--pid", type=int, required=True)
    a = ap.parse_args()
    if a.cmd == "fg":
        h = u.GetForegroundWindow(); print(json.dumps(dict(pid=fg_pid(), title=title(h)), ensure_ascii=False))
    elif a.cmd == "list":
        print(json.dumps(windows(pid=a.pid), ensure_ascii=False, indent=1))
    elif a.cmd == "shot":
        h = main_window(a.pid)
        if not h: print("NO_WINDOW"); return
        if a.restore: restore_noactivate(h)
        if a.bottom: bottom(h)
        fg0 = fg_pid()
        r = shot(h, a.out); r["no_steal"] = fg_pid() != a.pid and fg_pid() == fg0
        print(json.dumps(r, ensure_ascii=False))
    elif a.cmd == "bottom":
        h = main_window(a.pid); print("BOTTOM", bool(h) and bottom(h))
    elif a.cmd == "restore":
        h = main_window(a.pid); print("RESTORED", bool(h) and restore_noactivate(h))

if __name__ == "__main__":
    main()
