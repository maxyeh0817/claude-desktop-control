# Claude Desktop Control — GUI 桌面控制

一個 Claude Code 技能，讓 LLM 代理能夠像真人一樣看螢幕、讀取內容、操作任何 Windows 桌面應用程式與 Chrome 瀏覽器分頁。

> [English README](README.md)

## 概述

Claude Desktop Control 讓 LLM 代理與 GUI 應用程式之間不再有隔閡。代理不需要撰寫自動化腳本，而是遵循 **觀察 → 決策 → 行動** 的循環：

```
inspect UI → 分析元素 → 執行操作 → 確認結果 → 重複
```

支援兩種控制通道：

| 通道 | 目標 | 技術 |
|------|------|------|
| **桌面 (UIA)** | Windows 原生應用（Word、Excel、記事本等） | UI Automation / Accessibility Tree |
| **瀏覽器 (DOM)** | Chrome 中的網頁 | Chrome 擴充功能 + WebSocket 橋接 |

## 架構

```
┌─────────────────────────────────────────────────┐
│  Claude Code (LLM 代理)                         │
│  透過 Bash 工具呼叫 CLI 指令                      │
└──────────┬─────────────────┬────────────────────┘
           │                 │
     UIA (原生)        WebSocket (一次性)
           │                 │
           ▼                 ▼
   desktop_ctl.py     browser_bridge.py (ws://localhost:19875)
   (pywinauto)               │
                        WebSocket (持久連線)
                             │
                             ▼
                     Chrome 擴充功能
                     (background.js + content.js)
                             │
                        DOM API
                             │
                             ▼
                          網頁
```

## 功能

### 桌面控制 (UI Automation)

- **`windows`** — 列出所有可見視窗
- **`inspect`** — 讀取控件樹（JSON 輸出，包含 id、type、name、rect、actions）
- **`action`** — 點擊、雙擊、右鍵、輸入文字、送快捷鍵、切換勾選、選取下拉、捲動等
- **`read_text`** — 讀取控件文字內容（透過 TextPattern、window text 或剪貼簿）
- **`screenshot`** — 視窗截圖（備用）
- **`launch`** — 依名稱啟動應用程式（Word、Excel、Chrome 等）

### 瀏覽器控制 (DOM)

- **`browser_tabs`** — 列出所有 Chrome 分頁
- **`browser_inspect`** — 檢視可見 DOM 元素，每個元素有穩定的 `bid` 識別碼
- **`browser_action`** — 點擊、輸入、設值、送鍵盤事件、選取選項、切換、懸停、捲動
- **`browser_read_text`** — 讀取頁面文字，可指定 CSS 選擇器
- **`browser_js`** — 執行任意 JavaScript

### 核心設計

- **以 name/auto_id 定位元素** — 比 UI 重繪後會變的數字 ID 更穩定
- **剪貼簿文字輸入** — 支援所有語言，包含中日韓等多位元組字元
- **快捷鍵格式：`ctrl+key`** — 避免 Windows shell 的 `^`/`%`/`+` 跳脫問題
- **`--and-inspect` 旗標** — 操作後自動重新檢視，減少來回次數

## 系統需求

- **作業系統**：Windows（UIA 後端）
- **Python**：3.8+
- **Chrome**（瀏覽器控制功能需要）

## 安裝

### 1. 安裝 Python 依賴

```bash
pip install pywinauto            # 桌面控制（必要）
pip install websockets           # 瀏覽器控制（瀏覽器功能必要）
pip install Pillow               # 截圖支援（選用）
```

### 2. 安裝 Chrome 擴充功能（瀏覽器控制用）

1. 開啟 Chrome → 前往 `chrome://extensions/`
2. 開啟 **開發人員模式**
3. 點選 **載入未封裝項目** → 選擇 `browser-extension/` 資料夾

### 3. 啟動 Bridge 伺服器（瀏覽器控制用）

CLI 會自動啟動 bridge，也可手動啟動：

```bash
python scripts/browser_bridge.py
```

## 使用方式

所有指令透過 CLI 入口執行：

```bash
python scripts/desktop_ctl.py <指令> [選項]
```

### 桌面範例

```bash
# 列出視窗
python scripts/desktop_ctl.py windows

# 檢視視窗的 UI 樹
python scripts/desktop_ctl.py inspect "Chrome" --depth 6 --filter "Button,Edit"

# 依名稱點擊按鈕
python scripts/desktop_ctl.py action _ click --window "App" --name "確定"

# 輸入文字（剪貼簿方式，支援所有語言）
python scripts/desktop_ctl.py action _ type_text --value "Hello 你好" --window "App" --name "文件"

# 送快捷鍵
python scripts/desktop_ctl.py action _ keyboard --value "ctrl+s" --window "App" --name "文件"

# 讀取文件文字
python scripts/desktop_ctl.py read_text "Word" --method clipboard
```

### 瀏覽器範例

```bash
# 列出 Chrome 分頁
python scripts/desktop_ctl.py browser_tabs

# 檢視當前分頁的 DOM
python scripts/desktop_ctl.py browser_inspect active

# 點擊元素
python scripts/desktop_ctl.py browser_action active b_3 click

# 在輸入框中輸入
python scripts/desktop_ctl.py browser_action active b_5 set_value --value "搜尋內容"

# 讀取頁面文字
python scripts/desktop_ctl.py browser_read_text active --selector "article"
```

## 桌面 vs 瀏覽器：何時用哪個？

| 情境 | 通道 |
|------|------|
| Windows 原生應用（Word、Excel、記事本） | 桌面（`inspect` / `action`） |
| Chrome 內的網頁內容 | 瀏覽器（`browser_inspect` / `browser_action`） |
| Chrome 本身的 UI（網址列、書籤列） | 桌面（`inspect` — Chrome 的外殼是原生 UI） |

## 專案結構

```
desktop-control/
├── scripts/
│   ├── desktop_ctl.py        # 主要 CLI 工具（UIA + 瀏覽器指令）
│   └── browser_bridge.py     # WebSocket 橋接伺服器
├── browser-extension/
│   ├── manifest.json          # Chrome 擴充功能清單（MV3）
│   ├── background.js          # Service Worker（WebSocket ↔ 分頁）
│   └── content.js             # Content Script（DOM 檢視與操作）
└── SKILL.md                   # Claude Code 技能定義檔
```

## 平台支援

目前僅支援 **Windows**（UIA 後端）。未來可擴展至 macOS（AXUIElement）及 Linux（AT-SPI2）。

## 授權

本專案作為 Claude Code 技能提供，用於桌面自動化研究與生產力提升。
