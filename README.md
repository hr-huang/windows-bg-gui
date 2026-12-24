# windows-bg-gui

Drive and screenshot **Windows GUI apps in the background** — without stealing the
user's foreground window, mouse, or keyboard. Packaged as an agent **skill** (auto-triggers
when you ask an agent to open / operate / screenshot a Windows program) plus a standalone
Python toolkit you can call directly.

Verified on real Windows 11: RStudio (Electron), Notepad (WinUI), Calculator (UWP),
Excel (COM), Paint. Every recipe was actually run and checked against control data or a
non-blank screenshot while sampling the foreground to prove no focus steal.

## What it does

- Launch apps **no-activate** (`SW_SHOWNOACTIVATE`) or on a **separate desktop**
  (`CreateDesktopW`, never `SwitchDesktop`) so they structurally cannot take your screen.
- Send a window to the **bottom** (`HWND_BOTTOM | SWP_NOACTIVATE`), restore a minimized
  window **without focus**.
- **Real screenshots** via `PrintWindow(PW_RENDERFULLCONTENT)`, including cross-desktop
  capture, with blank detection and Electron stale-handle retry.
- **Background input** via UIA `ValuePattern` / `InvokePattern`, Electron **CDP**, and
  Office **COM** — never global `SendInput` / `pyautogui`.
- Foreground monitoring to *prove* no steal (`target_pid != foreground_pid` over time).
- Cleanup that kills **only** the processes it created.

## Install (as an agent skill)

Clone into your agent's skills directory. Replace `<USERNAME>` with the repo owner.

```bat
:: pi / any agent that discovers ~/.agents/skills
git clone https://github.com/<USERNAME>/windows-bg-gui "%USERPROFILE%\.agents\skills\windows-bg-gui"

:: Claude Code
git clone https://github.com/<USERNAME>/windows-bg-gui "%USERPROFILE%\.claude\skills\windows-bg-gui"
```

No git? Download the ZIP from the repo page and extract it to the same folder. The skill
is picked up automatically on the next session (its `description` carries the trigger
words, including Chinese: 后台操作 / 后台截图 / 不抢前台 / 不抢焦点 / 置底 / 窗口乱跳).

## Install (standalone toolkit)

```bat
git clone https://github.com/<USERNAME>/windows-bg-gui
cd windows-bg-gui
```

Dependencies are pulled on demand with [uv](https://docs.astral.sh/uv/) — no system pip
install needed:

```bat
:: screenshots / window control only
uv run --with pillow python scripts\bggui.py fg
uv run --with pillow python scripts\bggui.py shot --pid <PID> --out shot.png --restore --bottom

:: full toolkit (UIA + CDP + COM)
uv run --with pillow,websocket-client,uiautomation,pywin32,openpyxl python scripts\bggui.py list

:: separate-desktop launch + screenshot + auto-cleanup
uv run --with pillow,pywin32 python scripts\bg_desktop.py --cmd "notepad.exe" --out shot.png
```

`bg_desktop.py --keep` leaves the app running (clean it up yourself by pid afterwards).

## Layout

```
SKILL.md              agent skill entry (trigger words + rules + quick recipes)
scripts/bggui.py      verified library + CLI (fg/list/shot/bottom/restore, UIA, CDP, COM)
scripts/bg_desktop.py separate-desktop launch + screenshot + cleanup
references/tech.md    selection table, verified evidence, known-invalid list, pitfalls
```

## Hard rules

1. Background first; never `SwitchDesktop` to the user's desktop, never move their
   mouse/keyboard.
2. No global input simulation (`SendInput`/`pyautogui`/`keybd_event`/`mouse_event`) as a
   "background" method — those hit the foreground.
3. Verify with real data: non-blank screenshot (`std>=5`, `size>=2048`) or control
   read-back; judge no-steal by pid sampling, not "foreground unchanged".
4. If a route truly cannot work in background, **ask** before any foreground / driver
   fallback. Never install drivers or modify system core silently.
5. Cleanup only your own instances; never elevate just to clean up.

## Known limitations (activation-gated, do not retry)

- UWP / WinUI (e.g. Calculator) do not repaint when not foreground → screenshot freezes.
- XAML background stroke (Paint) produces 0 pixel change.
- These need a virtual-display driver or true foreground, both out of scope by default.

See `references/tech.md` for the full evidence table and pitfalls.

## License

MIT — see [LICENSE](LICENSE).
