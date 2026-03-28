# Claude Desktop Control

![Python](https://img.shields.io/badge/Python-3.8%2B-blue?logo=python&logoColor=white)
![Windows](https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white)
![Chrome](https://img.shields.io/badge/Chrome-Extension-4285F4?logo=googlechrome&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![Works on my device](https://img.shields.io/badge/Works%20on-my%20device-ff69b4)

A Claude Code skill that enables LLM agents to see, read, and operate any Windows desktop application and Chrome browser tab — like a real user — through UI Automation and DOM APIs.

> [中文版 README](readme_zh.md)

## Overview

Claude Desktop Control bridges the gap between LLM agents and GUI applications. Instead of writing automation scripts, the agent follows a **see → decide → act** loop:

```
inspect UI → analyze elements → perform action → verify result → repeat
```

It supports two control channels:

| Channel | Target | Technology |
|---------|--------|------------|
| **Desktop (UIA)** | Native Windows apps (Word, Excel, Notepad, etc.) | UI Automation / Accessibility Tree |
| **Browser (DOM)** | Web pages in Chrome | Chrome Extension + WebSocket Bridge |

## Architecture

```
┌─────────────────────────────────────────────────┐
│  Claude Code (LLM Agent)                        │
│  Calls CLI commands via Bash tool                │
└──────────┬─────────────────┬────────────────────┘
           │                 │
     UIA (native)     WebSocket (one-shot)
           │                 │
           ▼                 ▼
   desktop_ctl.py     browser_bridge.py (ws://localhost:19875)
   (pywinauto)               │
                        WebSocket (persistent)
                             │
                             ▼
                     Chrome Extension
                     (background.js + content.js)
                             │
                        DOM APIs
                             │
                             ▼
                        Web Page
```

## Features

### Desktop Control (UI Automation)

- **`windows`** — List all visible windows
- **`inspect`** — Read the accessibility/control tree (JSON output with id, type, name, rect, actions)
- **`action`** — Click, double-click, right-click, type text, send hotkeys, toggle checkboxes, select dropdowns, scroll, and more
- **`read_text`** — Extract text content from controls (via TextPattern, window text, or clipboard)
- **`screenshot`** — Capture window screenshots (fallback)
- **`launch`** — Start applications by name (Word, Excel, Chrome, etc.)

### Browser Control (DOM)

- **`browser_tabs`** — List all Chrome tabs
- **`browser_inspect`** — Inspect visible DOM elements with stable `bid` identifiers
- **`browser_action`** — Click, type, set values, send keys, select options, toggle, hover, scroll
- **`browser_read_text`** — Read page text with optional CSS selector
- **`browser_js`** — Execute arbitrary JavaScript

### Key Design Choices

- **Element targeting by name/auto_id** — more stable than numeric IDs that break on UI redraws
- **Clipboard-based text input** — supports all languages including CJK characters
- **Hotkey format: `ctrl+key`** — avoids Windows shell escaping issues with `^`/`%`/`+` syntax
- **`--and-inspect` flag** — re-inspects after action to reduce round trips

## Prerequisites

- **OS**: Windows (UIA backend)
- **Python**: 3.8+
- **Chrome** (for browser control)

## Installation

### 1. Clone to Claude Code skills directory

```bash
git clone https://github.com/maxyeh0817/claude-desktop-control.git ~/.claude/skills/claude-desktop-control
```

### 2. Install Python dependencies

```bash
pip install pywinauto            # Desktop control (required)
pip install websockets           # Browser control (required for browser features)
pip install Pillow               # Screenshot support (optional)
```

### 3. Install Chrome Extension (for browser control)

1. Open Chrome → navigate to `chrome://extensions/`
2. Enable **Developer mode**
3. Click **Load unpacked** → select the `~/.claude/skills/claude-desktop-control/browser-extension/` folder

## Usage

Once installed, simply open Claude Code in any directory that contains (or is under) the `~/.claude` folder — Claude will automatically discover and use the skill.

```bash
# Just launch Claude Code as usual
claude
```

Claude will be able to control your desktop applications and Chrome browser tabs through natural language. For example:

- "List all open windows"
- "Click the OK button in the dialog"
- "Type 'Hello' into the search box in Chrome"
- "Read the text content of the current web page"

## When to Use Desktop vs Browser

| Scenario | Channel |
|----------|---------|
| Native Windows apps (Word, Excel, Notepad) | Desktop (`inspect` / `action`) |
| Web page content inside Chrome | Browser (`browser_inspect` / `browser_action`) |
| Chrome's own UI (address bar, bookmarks bar) | Desktop (`inspect` — Chrome's shell is native UI) |

## Project Structure

```
desktop-control/
├── scripts/
│   ├── desktop_ctl.py        # Main CLI tool (UIA + browser commands)
│   └── browser_bridge.py     # WebSocket bridge server
├── browser-extension/
│   ├── manifest.json          # Chrome Extension manifest (MV3)
│   ├── background.js          # Service worker (WebSocket ↔ tabs)
│   └── content.js             # Content script (DOM inspection & actions)
└── SKILL.md                   # Claude Code skill definition
```

## Platform Support

Currently **Windows only** (UIA backend). Future expansion possible for macOS (AXUIElement) and Linux (AT-SPI2).

## License

This project is provided as a Claude Code skill for desktop automation research and productivity.
