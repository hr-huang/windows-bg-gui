---
name: windows-bg-gui
description: >-
  Operate Windows GUI apps in the background WITHOUT stealing the user's foreground
  window, mouse, or keyboard: launch no-activate, send-to-bottom, restore-minimized
  without focus, real PrintWindow screenshots (including cross-desktop capture via a
  separate CreateDesktopW desktop), UIA ValuePattern/InvokePattern input, Electron CDP
  control, Excel COM hidden fill. Use whenever the user asks to open / operate / drive /
  screenshot a Windows program (RStudio, Notepad, Calculator, Excel, Paint, any
  Win32 / WinUI / Electron app) while they keep working, or complains that windows keep
  jumping / stealing focus / covering their screen. 中文触发：后台操作、后台截图、不抢前台、
  不抢焦点、置底、窗口乱跳、打开软件别弹窗、别抢我屏幕。 Prefer a programmatic path
  (shell / CLI / HTTP / COM / official API) first; use this skill when a GUI window must
  actually be driven or captured. Never use global input simulation (SendInput /
  pyautogui / keybd_event / mouse_event) as a "background" method.
---

# Windows Background GUI (no focus steal)

Verified, reusable recipes for driving and screenshotting Windows GUI apps while the
user keeps working in the foreground. All code lives in `scripts/`; deep detail and the
known-invalid list live in `references/tech.md`. Read that file before trying a new app
or a route not covered here.

## Hard rules (non-negotiable)

1. **Background first.** Never bring a window to the foreground, never move the user's
   mouse/keyboard, never `SwitchDesktop` to the user's desktop.
2. **No global input simulation as a background trick.** `SendInput`, `pyautogui`,
   `keybd_event`, `mouse_event` deliver events to the *foreground* desktop — they are
   forbidden here. Use UIA patterns / CDP / COM / `PostMessage` instead.
3. **Verify with real data.** A screenshot must be non-blank (`std>=5` and `size>=2048`);
   an input must be read back from the control. Judge "no steal" by
   `target_pid != foreground_pid` sampled over time, NOT by "foreground didn't change"
   (the user's own foreground drifts).
4. **Reuse verified code** in `scripts/` before researching anything new.
5. **If a route truly cannot work in background** (see known-invalid list), stop and ask
   the user before any foreground / physical-input / driver-install fallback.
6. **Cleanup only your own instances.** Kill only processes you created (match by pid /
   process tree / debug port). Never touch the user's running apps; never elevate just
   to clean up.

## Quick start (same-desktop, for apps that tolerate it)

```bat
uv run --with pillow python scripts\bggui.py fg
uv run --with pillow python scripts\bggui.py list --pid <PID>
uv run --with pillow python scripts\bggui.py shot --pid <PID> --out shot.png --restore --bottom
```

Full deps when using UIA / CDP / COM:
`uv run --with pillow,websocket-client,uiautomation,pywin32,openpyxl python scripts\bggui.py ...`

- `shot --restore` first un-minimizes with `ShowWindow(SW_SHOWNOACTIVATE=4)` (verified
  no focus steal); a minimized window otherwise screenshots **blank**.
- `shot --bottom` sends the window to `HWND_BOTTOM` with `SWP_NOACTIVATE`.
- The result JSON includes `no_steal` (target never foreground during the shot).

## Separate-desktop route (default for focus-sensitive / Electron apps)

Structurally cannot steal focus: the app runs on a *different* desktop of the same
`WinSta0`; we never call `SwitchDesktop`. Screenshot thread must `SetThreadDesktop`
first and enumerate with `EnumDesktopWindows` (plain `EnumWindows` only sees the
current desktop).

```bat
uv run --with pillow,pywin32 python scripts\bg_desktop.py --cmd "<app command line>" --out shot.png
```

`bg_desktop.py` creates the desktop, launches the command there, waits for the largest
visible window on that fresh desktop, screenshots it (retrying until non-blank because
Electron rebuilds windows), monitors the user's foreground to prove no steal, then
kills only the created process tree and closes the desktop. Add `--keep` to leave the
app running (you must then clean it up yourself by pid).

## Pick the technique by app type

| App type | Input / control | Screenshot | Notes |
|---|---|---|---|
| Electron (RStudio/VSCode/Chrome) | CDP `Runtime.evaluate` + `Input.dispatchKeyEvent` | PrintWindow / separate-desktop | response is nested `result.result.value` |
| Office (Excel/Word) | COM `DispatchEx`, hidden fill | COM show-minimized then `ShowWindow(4)` + PrintWindow | never `Visible=True` on a normal window directly |
| Win32 / WinUI (Notepad) | UIA `ValuePattern.SetValue/Value` | PrintWindow | read back; normalize `\r` |
| UWP (Calculator) | UIA `InvokePattern` on **CoreWindow** hwnd | **cannot** refresh non-foreground | see known-invalid |
| Any window | `PostMessage` / UIA | PrintWindow / WGC | WGC needs `on_frame_arrived` handler + own thread |

## Known-invalid (do NOT retry)

- UWP / WinUI non-foreground does not repaint → Calculator screenshot freezes.
- XAML background stroke (`WM_LBUTTON*`) → Paint 0 pixel change.
- Hidden-desktop `SendInput` unreachable; UWP/AppX refuse non-default desktop.
- Excel external direct `show` self-activates.
- Same-desktop keep-minimized watchdog **does** steal focus → use separate-desktop.

These are activation-gated; the only escapes are a virtual-display driver or foreground,
both excluded by the rules. Ask the user before either.

## Pitfalls checklist

- Minimized → blank PNG (~1KB, `std<5`): restore with `ShowWindow(4)` first.
- Electron rebuilds hwnd during init: re-find the handle before every shot; retry until
  non-blank; `GetWindowRect` returning 0 means stale handle.
- ctypes: set `argtypes`/`restype` (64-bit pointers). GDI in **gdi32**, `CreateProcessW`
  in **kernel32** (not user32).
- Cross-desktop shot: `SetThreadDesktop(hDesk)` in the shooting thread; enumerate with
  `EnumDesktopWindows`.
- WMI detached launch: use `Methods_("Create").InParameters` + `ExecMethod_`, NOT
  `.Create(...)` (raises TypeError on some pywin32 builds).
- Chinese paths: `cv2.imwrite` silently fails → `cv2.imencode(...)[1].tofile(path)`.
- netstat / PowerShell Chinese output is GBK: `.decode("gbk", errors="replace")`.

## Foreground fallback

Only after a background route is proven impossible AND the user explicitly approves:
ask first, then operate, then restore the user's prior foreground window. Never do this
silently.
