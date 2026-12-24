# Background GUI — technique reference & verified evidence

Companion to `SKILL.md`. Everything below was verified on a real Windows 11 machine by
actually launching the app and reading back control data / non-blank screenshots, while
sampling the foreground to prove no steal. "Verified" = ran and observed; "source-only"
= read from a project but not run here; "claimed" = project README only.

## No-steal criterion

`target_pid != GetWindowThreadProcessId(GetForegroundWindow())` sampled over the whole
operation. "Foreground didn't change" is NOT a valid criterion: the user's own foreground
drifts (they switch apps). Also track cursor position to distinguish user movement from
injected movement; this toolkit injects no global input at all.

## Screenshot traps

- **Minimized → blank.** `PrintWindow` on a minimized window yields a ~1KB near-uniform
  PNG. Detect blank as `stddev < 5 or filesize < 2048`. Restore first with
  `ShowWindow(hwnd, SW_SHOWNOACTIVATE=4)` (verified not to steal focus).
- **Electron rebuilds hwnd.** During init RStudio/VSCode destroy+recreate the window; a
  cached hwnd goes stale (`GetWindowRect` returns 0 → PIL "cannot write empty image").
  Re-find the handle before every shot and retry until non-blank.
- **Cross-desktop.** A thread can only `GetWindowRect`/`PrintWindow` windows on its own
  desktop. Call `SetThreadDesktop(hDesk)` in the shooting thread; enumerate with
  `EnumDesktopWindows(hDesk, ...)` — `EnumWindows` only sees the current desktop.
- **ctypes width.** Always set `argtypes`/`restype` (64-bit handles). GDI lives in
  `gdi32`; `CreateProcessW` lives in `kernel32`, NOT `user32`.
- **Chinese paths.** `cv2.imwrite` silently fails on non-ASCII paths; use
  `cv2.imencode(".png", buf)[1].tofile(path)`.
- **GBK output.** `netstat` / PowerShell Chinese output is GBK; decode with
  `.decode("gbk", errors="replace")`, not `text=True`.

## Technique selection (verified)

| App | Input / control | Screenshot | Result |
|---|---|---|---|
| RStudio (Electron) | CDP `Runtime.evaluate`, ace via `el.env.editor`; Enter via `Input.dispatchKeyEvent` vk13 | separate-desktop PrintWindow | verified, `ever_foreground=false`, non-blank |
| Notepad (WinUI) | UIA `DocumentControl Name="文本编辑器"` `ValuePattern.SetValue/Value` | PrintWindow | verified; read-back newlines are `\r`, normalize |
| Calculator (UWP) | UIA `InvokePattern` on **CoreWindow** hwnd (`Windows.UI.Core.CoreWindow`), NOT outer `ApplicationFrameWindow` | **cannot refresh non-foreground** | input verified; screenshot frozen (known-invalid) |
| Excel | COM `DispatchEx` hidden fill → `WindowState=-4140` → `Visible=True` → `ShowWindow(4)` → wait 2s | PrintWindow | verified never foreground |
| Paint (XAML) | `WM_LBUTTON*` background stroke | PrintWindow | **0 pixel change** (known-invalid) |
| Any Win32 | `PostMessage` / UIA | PrintWindow / WGC | WGC needs `on_frame_arrived`/`on_closed` handlers + own thread |

### CDP gotcha

`Runtime.evaluate` response value is nested **`result.result.value`**. Reading one level
(`result.value`) always returns None and looks like "unstable execution". RStudio ace
editor is reachable via `element.env.editor` (global `ace` is undefined). Useful ids:
`rstudio_source_text_editor`, `rstudio_console_input`, `rstudio_console_output`.

### WMI detached launch gotcha

`wmi.Get("Win32_Process").Create(...)` raises `TypeError: 'int' object is not callable`
on some pywin32 builds. Use:
`proc.Methods_("Create").InParameters.SpawnInstance_()` → set `CommandLine` /
`ProcessStartupInformation` → `proc.ExecMethod_("Create", ip)`; pid =
`out.ProcessId if out.ReturnValue == 0`.

## Known-invalid (activation-gated; do NOT retry)

- UWP / WinUI do not repaint when not foreground → Calculator screenshot freezes
  (PrintWindow and WGC hashes unchanged).
- XAML background continuous stroke (`WM_LBUTTON*`) → Paint 0 pixel change.
- Hidden-desktop `SendInput` is unreachable; UWP/AppX refuse a non-default desktop.
- Excel external direct `show` self-activates.
- Same-desktop keep-minimized watchdog **does** steal focus (observed
  `ever_foreground=true` + a modal dialog). Use the separate-desktop route instead.

Root cause for the first two is activation-gated rendering. The only escapes are a
virtual-display driver or true foreground, both excluded by the skill rules. Ask the
user before either; never install drivers or modify system core silently.

## RStudio isolated second instance (template)

To run a second RStudio without touching the user's instance, isolate config/data and
the Electron single-instance lock, and open a debug port:

```bat
@echo off
chcp 65001 >nul
set "RSTUDIO_CONFIG_HOME=%USERPROFILE%\bggui\rs2iso\config"
set "RSTUDIO_DATA_HOME=%USERPROFILE%\bggui\rs2iso\data"
set "RSTUDIO_WHICH_R=<path to R.exe>"
set "RSTUDIO_CHROMIUM_ARGUMENTS=--user-data-dir=%USERPROFILE%\bggui\rs2iso\ud --remote-debugging-port=9222 --remote-allow-origins=* --disable-features=CalculateNativeWinOcclusion --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows --disable-ipc-flooding-protection"
"<path to rstudio.exe>"
```

Notes: RStudio 2025.09 uses `_HOME` (NOT `_DIR`) env suffixes. The single-instance lock
follows Electron `userData`, so `--user-data-dir` must be overridden. Identify YOUR
instance by the pid LISTENING on 9222 (the user's instance opens no debug port) or by a
parent-process chain containing your iso dir — never by image name alone.

Launch it on a separate desktop with:
`python bg_desktop.py --cmd "cmd.exe /c \"%USERPROFILE%\bggui\rs2iso\launch.cmd\"" --out rs.png`

## Cleanup rules

Kill only what you created: `taskkill /PID <created_pid> /T /F`, then `CloseDesktop`.
Match ownership by pid / process tree / debug port, never by image name. Do not elevate
just to clean a leftover; if a leftover needs UAC, leave it and tell the user.
