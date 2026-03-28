---
name: desktop-control
description: 透過 UI Automation 讀取與操作桌面應用程式的 GUI 介面。像真人一樣看螢幕、點按鈕、打字。
---

# Desktop Control — GUI 桌面控制

你現在可以透過 Accessibility Tree（UI Automation）讀取並操作 Windows 桌面上的任何應用程式。

## 絕對禁止

- **禁止自己寫 Python 腳本來操作 GUI**（不要 import pywinauto / uiautomation / ctypes.windll.user32）
- **禁止使用 Application() 或 Desktop() 物件**
- **所有桌面操作必須透過下面的 CLI 工具**，一步一步用 Bash 呼叫

你的角色是「看螢幕 → 決策 → 下指令」，不是「寫一個自動化腳本然後執行」。

## 工具位置

核心 CLI 工具位於：`.claude/skills/desktop-control/scripts/desktop_ctl.py`

簡寫：`python .claude/skills/desktop-control/scripts/desktop_ctl.py`（以下簡稱 `ctl`）

## 可用指令

### 1. `windows` — 列出所有可見視窗
```bash
ctl windows
```

### 2. `inspect <window> [--depth N] [--filter types]` — 讀取控件樹
```bash
ctl inspect "Chrome"                                           # depth 預設 4
ctl inspect "Word" --depth 6                                   # 加深
ctl inspect "Chrome" --filter "Button,Edit,Hyperlink,MenuItem" # 過濾
```
window 支援模糊匹配。回傳 JSON：每個元素有 id、type、name、auto_id、rect、actions。

### 3. `action <element_id> <action> [options]` — 執行操作
```bash
# 透過 name 定位（比 element_id 穩定！）
ctl action _ click --window "App" --name "確定"

# 透過 name 模糊匹配（名稱可能帶動態文字時用這個）
ctl action _ click --window "App" --name-contains "確定"

# 透過 auto_id 定位（最穩定）
ctl action _ click --window "App" --auto-id "btnOK"

# 輸入文字（透過剪貼簿，支援所有語言含中文）
ctl action _ type_text --value "你好世界" --window "App" --name "文件"

# 送快捷鍵（統一用 ctrl+key 格式）
ctl action _ keyboard --value "ctrl+s" --window "App" --name "文件"
ctl action _ keyboard --value "ctrl+a" --window "App" --name "文件"
ctl action _ keyboard --value "ctrl+shift+n" --window "App" --name "文件"
ctl action _ keyboard --value "ctrl+alt+1" --window "App" --name "文件"
ctl action _ keyboard --value "enter" --window "App" --name "文件"
ctl action _ keyboard --value "delete" --window "App" --name "文件"
ctl action _ keyboard --value "tab" --window "App" --name "文件"

# 清除並輸入（適合輸入框）
ctl action _ set_value --value "new content" --window "App" --name "搜尋"

# 等待元素出現後點擊（適合對話框、載入後出現的元素）
ctl action _ click --window "App" --name "完成" --wait 5

# 執行 action 後自動 re-inspect（減少一次 CLI 呼叫）
ctl action _ click --window "App" --name "確定" --and-inspect --inspect-depth 4
```

**元素定位方式（按穩定度排序）：**
1. `--auto-id` + `--window`（最穩定：程式內部 ID，不會因 UI 重繪而變）
2. `--name` + `--window`（穩定：用控件顯示的文字定位）
3. `--name-contains` + `--window`（模糊匹配：名稱帶動態內容時用）
4. `element_id` + `--window`（不穩定：UI 重新渲染後會失效，盡量避免）

> 用 --name / --name-contains / --auto-id 時，element_id 位置填 `_` 佔位即可。

**支援的 action：**
| Action | 說明 | 需要 --value |
|--------|------|:---:|
| `click` | 滑鼠左鍵 | no |
| `double_click` | 雙擊 | no |
| `right_click` | 右鍵 | no |
| `type_text` | **透過剪貼簿輸入文字（支援所有語言）** | yes |
| `type_keys` | 模擬鍵盤按鍵（僅 ASCII / 特殊鍵） | yes |
| `keyboard` / `hotkey` | **送快捷鍵（Win32 直接送鍵，最可靠）** | yes |
| `set_value` | 全選清除後輸入 | yes |
| `toggle` | 切換勾選（CheckBox） | no |
| `select` | 選取項目（ComboBox / List） | yes |
| `scroll_down/up` | 捲動一頁 | no |
| `focus` | 設定焦點 | no |

**快捷鍵格式（keyboard / hotkey 通用）：**
- 格式：`modifier+modifier+key`，用 `+` 分隔
- 修飾鍵：`ctrl`, `alt`, `shift`
- 按鍵：`a-z`, `0-9`, `f1-f12`, `enter`, `esc`, `tab`, `delete`, `backspace`, `home`, `end`, `up`, `down`, `left`, `right`, `space`, `pgup`, `pgdn`
- 範例：`ctrl+a`（全選）、`ctrl+s`（存檔）、`ctrl+shift+n`（Ctrl+Shift+N）、`ctrl+alt+1`（標題1）、`enter`（換行）、`delete`（刪除）

> **注意：不要用 pywinauto 的 `^` `%` `+` 語法**（如 `^a`, `^+n`），因為 `^` 在 Windows 命令列會被吞掉！統一用 `ctrl+a`、`ctrl+shift+n` 格式。

### 4. `read_text <window>` — 讀取控件的文字內容
```bash
# 自動讀取 Word 文件內容（預設找 Document 控件）
ctl read_text "Word"

# 指定讀取特定控件
ctl read_text "Notepad" --control-type Edit

# 用剪貼簿方式讀取（最可靠，保留換行）
ctl read_text "Word" --method clipboard

# 指定元素名稱
ctl read_text "App" --name "文件1"
```
回傳 JSON 包含 `text`（純文字內容）和 `length`（字元數）。
支援三種讀取方式（auto 會自動選擇最快的）：
- `text_pattern` — UIA TextPattern（最快）
- `window_text` — 控件 window_text()
- `clipboard` — Ctrl+A → Ctrl+C → 讀剪貼簿（最可靠）

> **讀取文件內容請用 read_text，不要用 screenshot！** 文字比截圖小 1000 倍且可直接分析。

### 5. `screenshot [--window W] [--output file]` — 備用截圖
```bash
ctl screenshot --window "App" --output /tmp/screenshot.png
```

### 6. `launch <program>` — 啟動應用程式
```bash
ctl launch word       # 自動從 Registry 查找路徑
ctl launch excel
ctl launch chrome
ctl launch notepad
```
支援名稱自動解析：word, excel, powerpoint, outlook, chrome, edge。也可傳完整路徑。

## 操作策略

### 核心原則
1. **先 inspect，再行動** — 永遠先讀取 UI tree 了解畫面結構
2. **讀文字用 read_text，不要截圖** — 文字比截圖小 1000 倍且可直接分析
3. **用 name/auto_id 定位** — 不要依賴 element_id，它在 UI 重繪後會變
4. **非 ASCII 文字用 type_text** — type_keys 不支援 CJK 等多位元組字元
5. **快捷鍵統一用 `ctrl+key` 格式** — 不要用 `^` `%` `+` 語法（會被 Windows CLI 吞掉）
6. **操作後用 --and-inspect 確認** — 或手動 re-inspect 確認結果
7. **觀察 auto_id 和 name** — inspect 時注意這些欄位，action 時用它們定位

### 操作循環
```
inspect → 分析 tree → 決定操作 → action (--and-inspect) → 分析結果 → ... → 完成
```

### 重要注意事項

**文字輸入區分：**
- `type_text` = 透過剪貼簿貼上，支援所有語言 ← **任何非純英文都用這個**
- `type_keys` = 模擬鍵盤逐鍵輸入，僅 ASCII + 特殊鍵

**Element ID 不穩定：**
- 任何導致 UI 重繪的操作（切換樣式、開啟選單、切換分頁）都可能讓 ID 失效
- 解法：優先用 `--name` 或 `--auto-id` 定位，它們在重繪後仍然有效

**起始畫面/對話框處理：**
- 很多應用開啟後不會直接進入編輯模式（有起始頁、歡迎畫面等）
- 用 inspect 觀察起始畫面結構，找到「新建」或「空白」按鈕的 auto_id 來點擊
- 或者用 keyboard 送 `esc` 跳過起始畫面

**多步操作最佳實踐：**
- 格式化文字 → 先用 keyboard 設樣式（如 `ctrl+alt+1`）→ type_text 輸入文字 → keyboard `enter` 換行
- 填表單 → 用 `tab` 在欄位間移動，或用 --name 直接定位每個欄位
- 選單操作 → click 開啟選單 → inspect 讀取選單項目 → click 選擇

### inspect 技巧
- 概覽用 `--depth 3`，細看用 `--depth 6`
- `--filter "Button,Edit,MenuItem,Hyperlink,ListItem,Document"` 過濾雜訊
- `name` = 畫面上的可見文字，`auto_id` = 程式內部 ID
- 找不到預期的控件時，加大 depth 或移除 filter 再試

---

## 瀏覽器控制 — Browser Control

透過 Chrome Extension + WebSocket Bridge，直接讀取與操作網頁 DOM。
**不需要截圖、不會被偵測為機器人、與原生 Chrome 共用登入資料。**

### 架構

```
CLI (desktop_ctl.py)
    ↓ WebSocket (一次性)
Bridge Server (browser_bridge.py) on ws://localhost:19875
    ↓ WebSocket (持久連線)
Chrome Extension (background.js)
    ↓ chrome.tabs.sendMessage
Content Script (content.js)
    ↓ DOM API
Web Page
```

### 設定步驟

1. **安裝依賴**：`pip install websockets`
2. **安裝 Chrome 擴充功能**：
   - 開啟 Chrome → `chrome://extensions/`
   - 開啟「開發人員模式」
   - 點「載入未封裝項目」→ 選擇 `.claude/skills/desktop-control/browser-extension/` 資料夾
3. **啟動 Bridge**（CLI 會自動啟動，也可手動）：
   ```bash
   python .claude/skills/desktop-control/scripts/browser_bridge.py
   ```

### 可用指令

#### 1. `browser_tabs` — 列出所有 Chrome 分頁
```bash
ctl browser_tabs
```
回傳每個分頁的 `tabId`、`title`、`url`、`active` 狀態。

#### 2. `browser_inspect <tab_id>` — 檢視網頁 DOM 元素
```bash
ctl browser_inspect active                   # 檢視當前分頁
ctl browser_inspect 12345                    # 指定分頁 ID
ctl browser_inspect active --all             # 包含視窗外的元素
ctl browser_inspect active --max-elements 200  # 限制數量
```
回傳 JSON：每個元素有 `bid`（瀏覽器元素 ID）、`tag`、`text`、`rect`（像素座標）、`actions`。

**tab_id 支援 `active` 關鍵字**，自動使用當前啟用的分頁。

#### 3. `browser_action <tab_id> <bid> <action>` — 操作網頁元素
```bash
# 點擊按鈕
ctl browser_action active b_3 click

# 輸入文字（append，支援中文）
ctl browser_action active b_5 type_text --value "Hello 你好"

# 清除並輸入
ctl browser_action active b_5 set_value --value "new content"

# 送鍵盤快捷鍵
ctl browser_action active b_5 keyboard --value "enter"
ctl browser_action active b_5 keyboard --value "ctrl+a"

# 選取下拉選項
ctl browser_action active b_7 select --value "Option 2"

# 切換 checkbox
ctl browser_action active b_9 toggle

# 捲動頁面（不需要指定元素）
ctl browser_action active _ scroll_down
ctl browser_action active _ scroll_up
ctl browser_action active _ scroll_to_top
ctl browser_action active _ scroll_to_bottom

# 操作後自動 re-inspect
ctl browser_action active b_3 click --and-inspect
```

**支援的 action：**
| Action | 說明 | 需要 --value |
|--------|------|:---:|
| `click` | 點擊元素 | no |
| `type_text` | 追加輸入文字 | yes |
| `set_value` | 清除後設定值 | yes |
| `keyboard` | 送鍵盤事件 | yes |
| `select` | 選取下拉選項 | yes |
| `toggle` | 切換 checkbox/radio | no |
| `focus` | 設定焦點 | no |
| `hover` | 滑鼠懸停 | no |
| `scroll_down/up` | 捲動頁面或元素 | no |
| `scroll_to` | 捲動至元素可見 | no |
| `scroll_to_top/bottom` | 捲到頂/底（bid 用 `_`） | no |

#### 4. `browser_read_text <tab_id>` — 讀取網頁文字
```bash
ctl browser_read_text active                         # 整頁文字
ctl browser_read_text active --selector "article"    # 指定 CSS 選擇器
ctl browser_read_text active --max-length 10000      # 限制長度
```

#### 5. `browser_js <tab_id> <code>` — 執行 JavaScript
```bash
ctl browser_js active "document.title"
ctl browser_js active "document.querySelectorAll('a').length"
```

### 瀏覽器操作策略

#### 核心原則
1. **先 browser_tabs 找到目標分頁** — 或用 `active` 直接操作當前分頁
2. **用 browser_inspect 了解頁面結構** — 每個元素都有 `bid` 供操作使用
3. **用 bid 定位元素** — `bid` 在頁面不重載的情況下穩定，重載後需重新 inspect
4. **頁面捲動後要重新 inspect** — 捲動會改變可見元素
5. **用 browser_read_text 讀大量文字** — 比 inspect 更適合讀取文章內容
6. **用 browser_js 處理特殊操作** — inspect/action 不足時的後備手段

#### 操作循環
```
browser_tabs → 找到 tabId → browser_inspect → 分析 DOM → browser_action (--and-inspect) → ... → 完成
```

#### 桌面 vs 瀏覽器：什麼時候用哪個？
- **桌面原生 App**（Word、Excel、記事本等）→ 用 `inspect`/`action`（UIA）
- **瀏覽器網頁內容** → 用 `browser_inspect`/`browser_action`（DOM）
- **Chrome 視窗本身**（書籤列、網址列、設定）→ 用 `inspect`（UIA，Chrome 的外殼是原生 UI）

---

## 依賴

```
pip install pywinauto
pip install websockets  # 瀏覽器控制需要
pip install Pillow      # 僅 screenshot 需要，可選
```

## 平台

目前僅支援 Windows（UIA backend）。未來可擴展至 macOS（AXUIElement）和 Linux（AT-SPI2）。
