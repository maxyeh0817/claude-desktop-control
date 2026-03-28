"""
Desktop Control Tool — 透過 UI Automation 讀取與操作桌面應用程式。
供 Claude Code Skill 使用的 CLI 工具。

依賴：pip install pywinauto
平台：Windows（使用 UIA backend）
"""

import argparse
import json
import sys
import time
import base64
import io
import os
import winreg

# 修正 Windows 終端機 CP950 編碼問題
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# pywinauto 延遲載入（讓 browser 指令不需要安裝 pywinauto）
_pywinauto_loaded = False


def _ensure_pywinauto():
    global _pywinauto_loaded, Desktop, Application, UIAWrapper, kb
    if _pywinauto_loaded:
        return
    try:
        from pywinauto import Desktop as _D, Application as _A
        from pywinauto.controls.uiawrapper import UIAWrapper as _U
        from pywinauto import keyboard as _kb
        Desktop = _D
        Application = _A
        UIAWrapper = _U
        kb = _kb
        _pywinauto_loaded = True
    except ImportError:
        print(json.dumps({"error": "pywinauto not installed. Run: pip install pywinauto"}), file=sys.stderr)
        sys.exit(1)


# ── 已知應用程式路徑（透過 Registry 查找）──
_APP_REGISTRY_KEYS = {
    "word": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe",
    "winword": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe",
    "excel": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\excel.exe",
    "powerpoint": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\powerpnt.exe",
    "outlook": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\outlook.exe",
    "chrome": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
    "msedge": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe",
    "edge": r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe",
}


def _resolve_app_path(program: str) -> str:
    """解析應用程式路徑：先查已知 registry，再用 shell 直接啟動"""
    key_name = program.lower().replace(".exe", "").strip()

    if key_name in _APP_REGISTRY_KEYS:
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _APP_REGISTRY_KEYS[key_name])
            path, _ = winreg.QueryValueEx(key, "")
            winreg.CloseKey(key)
            if os.path.exists(path):
                return path
        except (OSError, FileNotFoundError):
            pass

    return program


def _short_id(runtime_id) -> str:
    """將 UIA RuntimeId 轉成短字串 ID"""
    if runtime_id:
        return "e_" + "_".join(str(x) for x in runtime_id)
    return ""


def _get_actions(ctrl_type: str) -> list[str]:
    """根據控件類型回傳可用操作"""
    actions = ["click", "keyboard"]

    if ctrl_type in ("Edit", "ComboBox", "Document"):
        actions.extend(["set_value", "type_keys", "type_text"])

    if ctrl_type in ("CheckBox", "RadioButton"):
        actions.append("toggle")

    if ctrl_type in ("ComboBox", "List", "Tab"):
        actions.append("select")

    return actions


# ── 確保視窗在前景（解決全域鍵盤事件被其他視窗攔截的問題）──

def _focus_window(wrapper):
    """
    將元素所屬的頂層視窗帶到前景。
    用 set_focus() 而非 click_input()，因為 click 會清除選取狀態。
    即使出現 COMError 警告，頂層視窗仍會獲得焦點。
    """
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            wrapper.set_focus()
        except Exception:
            try:
                wrapper.top_level_parent().set_focus()
            except Exception:
                pass


# ── 視窗與元素搜尋 ──

def _find_window(search: str):
    """模糊搜尋視窗，回傳第一個匹配的 wrapper"""
    desktop = Desktop(backend="uia")
    search_lower = search.lower()

    for w in desktop.windows():
        try:
            title = (w.element_info.name or "").lower()
            cls = (w.element_info.class_name or "").lower()
            if search_lower in title or search_lower in cls:
                return w
        except Exception:
            continue
    return None


def _find_element_in_window(window, target_id: str, max_depth: int = 8):
    """在視窗中遞迴搜尋指定 ID 的元素，回傳 wrapper"""

    def _walk(wrapper, depth):
        if depth > max_depth:
            return None
        try:
            rid = wrapper.element_info.runtime_id
            if _short_id(rid) == target_id:
                return wrapper
            for child in wrapper.children():
                found = _walk(child, depth + 1)
                if found:
                    return found
        except Exception:
            pass
        return None

    return _walk(window, 0)


def _find_element_by_name_or_autoid(window, name: str = "", name_contains: str = "",
                                      auto_id: str = "", ctrl_type: str = "", max_depth: int = 8):
    """透過 name 或 auto_id 搜尋元素（比 runtime_id 更穩定）"""
    similar_names = []  # 收集相似名稱用於錯誤提示

    def _walk(wrapper, depth):
        if depth > max_depth:
            return None
        try:
            info = wrapper.element_info
            el_name = info.name or ""
            el_auto_id = info.automation_id or ""
            el_ctrl_type = info.control_type or ""

            match = True
            if name and el_name != name:
                match = False
                # 收集相似名稱
                if name.lower() in el_name.lower() or el_name.lower() in name.lower():
                    similar_names.append(el_name)
            if name_contains and name_contains.lower() not in el_name.lower():
                match = False
            if auto_id and el_auto_id != auto_id:
                match = False
            if ctrl_type and el_ctrl_type != ctrl_type:
                match = False
            if match and (name or name_contains or auto_id):
                return wrapper
            for child in wrapper.children():
                found = _walk(child, depth + 1)
                if found:
                    return found
        except Exception:
            pass
        return None

    result = _walk(window, 0)
    if result is None and similar_names:
        # 附加相似名稱到 stderr 供偵錯
        print(json.dumps({"hint": "similar_names_found", "names": list(set(similar_names))[:10]}, ensure_ascii=False), file=sys.stderr)
    return result


def _serialize_element(wrapper: UIAWrapper, depth: int, max_depth: int,
                        filter_types: set | None = None) -> list[dict]:
    """遞迴序列化控件樹為精簡 JSON"""
    results = []

    try:
        info = wrapper.element_info
        ctrl_type = info.control_type or "Unknown"
        name = info.name or ""
        auto_id = info.automation_id or ""
        rect = wrapper.rectangle()
        runtime_id = info.runtime_id
        eid = _short_id(runtime_id)

        # 檢查 filter
        if filter_types and ctrl_type not in filter_types:
            if depth < max_depth:
                for child in wrapper.children():
                    results.extend(_serialize_element(child, depth + 1, max_depth, filter_types))
            return results

        node = {
            "id": eid,
            "type": ctrl_type,
            "depth": depth,
        }

        if name:
            node["name"] = name
        if auto_id:
            node["auto_id"] = auto_id
        if rect:
            node["rect"] = {
                "x": rect.left, "y": rect.top,
                "w": rect.right - rect.left,
                "h": rect.bottom - rect.top,
            }

        node["actions"] = _get_actions(ctrl_type)
        results.append(node)

    except Exception:
        pass

    if depth < max_depth:
        try:
            for child in wrapper.children():
                results.extend(_serialize_element(child, depth + 1, max_depth, filter_types))
        except Exception:
            pass

    return results


# ── 中文文字輸入（透過剪貼簿）──

def _type_text_via_clipboard(wrapper, text: str):
    """
    透過剪貼簿輸入文字（解決 CJK 字元無法用 SendKeys 輸入的問題）。
    流程：文字寫入剪貼簿 → 在目標控件上 Ctrl+V 貼上
    """
    import subprocess

    # 用 PowerShell 寫入剪貼簿（最可靠的方式，避免 ctypes 問題）
    # 將文字 base64 編碼以避免 shell 跳脫問題
    b64 = base64.b64encode(text.encode("utf-16-le")).decode("ascii")
    ps_script = (
        f'$bytes = [Convert]::FromBase64String("{b64}"); '
        f'$text = [System.Text.Encoding]::Unicode.GetString($bytes); '
        f'Set-Clipboard -Value $text'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True, timeout=5
    )

    # 在控件上貼上
    wrapper.click_input()
    time.sleep(0.2)
    kb.send_keys("^v")
    time.sleep(0.15)


# ── Win32 鍵盤事件（最可靠的送鍵方式）──

# VK 碼對照表
_VK_MAP = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10,
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09, "space": 0x20,
    "delete": 0x2E, "del": 0x2E, "backspace": 0x08, "bs": 0x08,
    "home": 0x24, "end": 0x23,
    "pgup": 0x21, "pgdn": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "insert": 0x2D,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
    "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
    "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}
# 數字和字母
for _c in "0123456789":
    _VK_MAP[_c] = ord(_c)
for _c in "abcdefghijklmnopqrstuvwxyz":
    _VK_MAP[_c] = ord(_c.upper())


def _parse_hotkey_value(value: str):
    """
    解析快捷鍵字串。

    格式：用 + 分隔修飾鍵和按鍵。
    範例：
      - "ctrl+z", "ctrl+a", "ctrl+shift+n"
      - "ctrl+alt+1", "alt+f4"
      - "enter", "delete", "tab", "esc"
      - "f1", "f12", "home", "end"

    注意：不支援 pywinauto 的 ^%+ 語法，因為 ^ 在 Windows CLI 會被吞掉。

    回傳 list of (modifiers_vk_list, key_vk) tuples
    """
    parts = value.lower().split("+")
    modifiers = []
    key = None
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if p in ("ctrl", "alt", "shift"):
            modifiers.append(_VK_MAP[p])
        elif p in _VK_MAP:
            key = _VK_MAP[p]
        else:
            raise ValueError(f"Unknown key: '{p}'. Valid keys: {', '.join(sorted(_VK_MAP.keys()))}")
    if key is None:
        raise ValueError(f"No main key found in: {value}")
    return [(modifiers, key)]


def _send_hotkey(wrapper, value: str, click_first: bool = False):
    """
    用 Win32 keybd_event 送快捷鍵（最可靠的方式）。
    支援 pywinauto 語法（^a, ^+n, {ENTER}）和 hotkey 語法（ctrl+a, ctrl+shift+n）。

    click_first: 是否在送鍵前先點擊元素（用於需要定位游標的場景）。
                 預設 False，避免清除選取狀態。
    """
    import ctypes
    user32 = ctypes.windll.user32

    sequences = _parse_hotkey_value(value)

    # 確保目標視窗在前景（用 set_focus 而非 click，避免清除選取）
    _focus_window(wrapper)
    if click_first:
        wrapper.click_input()
    time.sleep(0.15)

    for modifiers, key in sequences:
        # Press modifiers
        for m in modifiers:
            user32.keybd_event(m, 0, 0, 0)
            time.sleep(0.02)
        # Press and release key
        user32.keybd_event(key, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(key, 0, 2, 0)  # KEYEVENTF_KEYUP
        # Release modifiers (reverse order)
        for m in reversed(modifiers):
            user32.keybd_event(m, 0, 2, 0)
            time.sleep(0.02)
        time.sleep(0.05)

    time.sleep(0.1)


# ── CLI Commands ──

def cmd_windows(args):
    """列出所有可見視窗"""
    _ensure_pywinauto()
    desktop = Desktop(backend="uia")
    result = []
    for w in desktop.windows():
        try:
            info = w.element_info
            rect = w.rectangle()
            entry = {
                "id": _short_id(info.runtime_id),
                "title": info.name or "(unnamed)",
                "class": info.class_name or "",
                "rect": {
                    "x": rect.left, "y": rect.top,
                    "w": rect.right - rect.left,
                    "h": rect.bottom - rect.top,
                },
            }
            if entry["rect"]["w"] > 1 and entry["rect"]["h"] > 1:
                result.append(entry)
        except Exception:
            continue

    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_inspect(args):
    """讀取指定視窗的 UI 控件樹"""
    _ensure_pywinauto()
    target = _find_window(args.window)

    if not target:
        print(json.dumps({"error": f"Window not found: {args.window}"}, ensure_ascii=False))
        sys.exit(1)

    filter_types = None
    if args.filter:
        filter_types = set(args.filter.split(","))

    elements = _serialize_element(target, depth=0, max_depth=args.depth, filter_types=filter_types)

    output = {
        "window": target.element_info.name,
        "element_count": len(elements),
        "elements": elements,
    }

    print(json.dumps(output, ensure_ascii=False, indent=2))


def _resolve_element(args):
    """
    從 args 解析出目標元素 wrapper。
    支援四種定位方式：
    1. --auto-id + --type（最穩定）
    2. --name + --type（穩定）
    3. --name-contains + --type（模糊匹配）
    4. element_id（runtime_id，可能會變）

    支援 --wait N 秒等待元素出現（用於等待對話框、載入等場景）
    """
    window_hint = getattr(args, "window", None) or ""
    wait_timeout = getattr(args, "wait", None) or 0

    def _try_find():
        # 找視窗
        if window_hint:
            window = _find_window(window_hint)
        else:
            desktop = Desktop(backend="uia")
            wins = desktop.windows()
            for w in wins:
                try:
                    found = _find_element_in_window(w, args.element_id, max_depth=8)
                    if found:
                        return found
                except:
                    continue
            return None

        if not window:
            return None

        # 方式 1：用 name 或 auto_id 搜尋（穩定）
        find_name = getattr(args, "name", None) or ""
        find_name_contains = getattr(args, "name_contains", None) or ""
        find_auto_id = getattr(args, "auto_id", None) or ""
        find_ctrl_type = getattr(args, "type_filter", None) or ""

        if find_name or find_name_contains or find_auto_id:
            wrapper = _find_element_by_name_or_autoid(
                window, name=find_name, name_contains=find_name_contains,
                auto_id=find_auto_id, ctrl_type=find_ctrl_type
            )
            if wrapper:
                return wrapper

        # 方式 2：用 element_id 搜尋
        if args.element_id and args.element_id != "_":
            wrapper = _find_element_in_window(window, args.element_id)
            if wrapper:
                return wrapper

        return None

    # 嘗試查找（支援等待）
    result = _try_find()
    if result:
        return result

    if wait_timeout > 0:
        start = time.time()
        while time.time() - start < wait_timeout:
            time.sleep(0.5)
            result = _try_find()
            if result:
                return result

    # 構建詳細的錯誤訊息
    find_name = getattr(args, "name", None) or ""
    find_name_contains = getattr(args, "name_contains", None) or ""
    find_auto_id = getattr(args, "auto_id", None) or ""
    error = {
        "error": "Element not found",
        "searched_for": {},
        "suggestion": "Try: 1) inspect the window to verify element exists, 2) use --name-contains for partial match, 3) increase --depth in inspect"
    }
    if args.element_id and args.element_id != "_":
        error["searched_for"]["element_id"] = args.element_id
        error["suggestion"] = "Element ID may be stale after UI redraw. Use --name or --auto-id instead."
    if find_name:
        error["searched_for"]["name"] = find_name
    if find_name_contains:
        error["searched_for"]["name_contains"] = find_name_contains
    if find_auto_id:
        error["searched_for"]["auto_id"] = find_auto_id
    if not window_hint:
        error["suggestion"] += " Also add --window to narrow search scope."

    print(json.dumps(error, ensure_ascii=False, indent=2))
    sys.exit(1)


def cmd_action(args):
    """對指定控件執行操作"""
    _ensure_pywinauto()
    wrapper = _resolve_element(args)

    action = args.action
    result = {"element_id": args.element_id, "action": action, "success": True}

    try:
        if action == "click":
            wrapper.click_input()

        elif action == "double_click":
            wrapper.double_click_input()

        elif action == "right_click":
            wrapper.click_input(button="right")

        elif action == "set_value":
            if not args.value:
                raise ValueError("set_value requires --value")
            wrapper.click_input()
            time.sleep(0.2)
            kb.send_keys("^a")
            time.sleep(0.1)
            _type_text_via_clipboard(wrapper, args.value)

        elif action == "type_text":
            # 透過剪貼簿輸入文字（支援中文）
            if not args.value:
                raise ValueError("type_text requires --value")
            _type_text_via_clipboard(wrapper, args.value)

        elif action == "type_keys":
            # 模擬鍵盤按鍵（僅限 ASCII / 快捷鍵）
            if not args.value:
                raise ValueError("type_keys requires --value")
            wrapper.click_input()
            time.sleep(0.1)
            wrapper.type_keys(args.value, with_spaces=True, pause=0.02)

        elif action in ("keyboard", "hotkey"):
            if not args.value:
                raise ValueError(f"{action} requires --value")
            _send_hotkey(wrapper, args.value)

        elif action == "toggle":
            wrapper.toggle()

        elif action == "select":
            if not args.value:
                raise ValueError("select requires --value")
            wrapper.select(args.value)

        elif action == "expand":
            wrapper.expand()

        elif action == "collapse":
            wrapper.collapse()

        elif action == "scroll_down":
            wrapper.scroll("down", "page", 1)

        elif action == "scroll_up":
            wrapper.scroll("up", "page", 1)

        elif action == "focus":
            wrapper.set_focus()

        else:
            result["success"] = False
            result["error"] = f"Unknown action: {action}"

    except Exception as e:
        result["success"] = False
        result["error"] = str(e)

    # 回傳操作後的控件狀態
    if result["success"]:
        try:
            info = wrapper.element_info
            result["current_name"] = info.name or ""
            r = wrapper.rectangle()
            result["current_rect"] = {"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top}
        except:
            pass

    # --and-inspect: action 後自動 re-inspect 視窗（減少一次 CLI 呼叫）
    if getattr(args, "and_inspect", False) and args.window:
        time.sleep(0.3)
        window = _find_window(args.window)
        if window:
            depth = getattr(args, "inspect_depth", 3)
            elements = _serialize_element(window, depth=0, max_depth=depth, filter_types=None)
            result["inspect"] = {
                "window": window.element_info.name,
                "element_count": len(elements),
                "elements": elements,
            }

    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_read_text(args):
    """讀取指定控件的文字內容（Document、Edit 等含有文字的控件）"""
    _ensure_pywinauto()
    window = _find_window(args.window)
    if not window:
        print(json.dumps({"error": f"Window not found: {args.window}"}, ensure_ascii=False))
        sys.exit(1)

    # 找目標控件
    target = None
    if args.name or args.auto_id:
        target = _find_element_by_name_or_autoid(
            window, name=args.name or "", auto_id=args.auto_id or "",
            ctrl_type=args.type_filter or ""
        )
    elif args.control_type:
        # 按 control_type 搜尋第一個匹配的
        descendants = window.descendants(control_type=args.control_type)
        if descendants:
            target = descendants[0]

    if not target:
        # 預設找 Document 類型
        try:
            descendants = window.descendants(control_type="Document")
            if descendants:
                target = descendants[0]
        except:
            pass

    if not target:
        print(json.dumps({"error": "No text-containing element found. Try --control-type Edit or --name"}, ensure_ascii=False))
        sys.exit(1)

    result = {
        "element_name": target.element_info.name or "",
        "element_type": target.element_info.control_type or "",
    }

    method = args.method or "auto"
    text = ""

    # 方法 1: TextPattern（最快，純文字）
    if method in ("auto", "text_pattern"):
        try:
            tp = target.iface_text
            if tp:
                rng = tp.DocumentRange
                text = rng.GetText(args.max_length or 100000)
                result["method"] = "TextPattern"
        except Exception:
            pass

    # 方法 2: window_text()
    if not text and method in ("auto", "window_text"):
        try:
            text = target.window_text() or ""
            result["method"] = "window_text"
        except Exception:
            pass

    # 方法 3: 剪貼簿（最可靠，會保留換行）
    if not text and method in ("auto", "clipboard"):
        try:
            import subprocess
            target.set_focus()
            time.sleep(0.2)
            kb.send_keys("^a")
            time.sleep(0.3)
            kb.send_keys("^c")
            time.sleep(0.3)
            cp = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                capture_output=True, text=True, timeout=5, encoding='utf-8'
            )
            text = cp.stdout.rstrip('\n')
            result["method"] = "clipboard"
            # 取消選取
            kb.send_keys("{HOME}")
        except Exception:
            pass

    if method == "clipboard" and not text:
        # 強制用剪貼簿
        try:
            import subprocess
            target.set_focus()
            time.sleep(0.2)
            kb.send_keys("^a")
            time.sleep(0.3)
            kb.send_keys("^c")
            time.sleep(0.3)
            cp = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                capture_output=True, text=True, timeout=5, encoding='utf-8'
            )
            text = cp.stdout.rstrip('\n')
            result["method"] = "clipboard"
            kb.send_keys("{HOME}")
        except Exception as e:
            result["error"] = f"clipboard read failed: {e}"

    result["text"] = text
    result["length"] = len(text)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_screenshot(args):
    """截取視窗截圖"""
    _ensure_pywinauto()
    try:
        from PIL import ImageGrab
    except ImportError:
        print(json.dumps({"error": "Pillow not installed. pip install Pillow"}, ensure_ascii=False))
        sys.exit(1)

    if args.window:
        w = _find_window(args.window)
        if not w:
            print(json.dumps({"error": f"Window not found: {args.window}"}, ensure_ascii=False))
            sys.exit(1)
        rect = w.rectangle()
        img = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom))
    else:
        img = ImageGrab.grab()

    max_w = args.max_width or 800
    if img.width > max_w:
        ratio = max_w / img.width
        img = img.resize((max_w, int(img.height * ratio)))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()

    result = {
        "size": f"{img.width}x{img.height}",
        "format": "png",
        "base64_length": len(b64),
    }

    if args.output:
        img.save(args.output)
        result["saved_to"] = args.output
    else:
        result["base64"] = b64

    print(json.dumps(result, ensure_ascii=False))


def cmd_launch(args):
    """啟動應用程式"""
    _ensure_pywinauto()
    import subprocess
    resolved = _resolve_app_path(args.program)
    proc = subprocess.Popen(resolved, shell=True)
    print(json.dumps({
        "launched": args.program,
        "resolved_path": resolved,
        "pid": proc.pid,
        "note": "Use 'windows' command after a few seconds to find the window."
    }, ensure_ascii=False, indent=2))


# ── Browser Control (透過 Chrome Extension + WebSocket Bridge) ──

_BRIDGE_PORT = 19875


def _browser_command(cmd):
    """送指令至 browser bridge，回傳結果 dict"""
    try:
        from websockets.sync.client import connect
    except ImportError:
        print(json.dumps({"error": "websockets not installed. Run: pip install websockets"}), ensure_ascii=False)
        sys.exit(1)

    cmd['type'] = 'command'

    for attempt in range(2):
        try:
            with connect(f'ws://127.0.0.1:{_BRIDGE_PORT}', open_timeout=2, close_timeout=2) as ws:
                ws.send(json.dumps(cmd))
                result = ws.recv()
                return json.loads(result)
        except Exception as e:
            if attempt == 0:
                # 嘗試自動啟動 bridge
                _start_bridge()
                time.sleep(1.5)
            else:
                return {"error": f"Cannot connect to bridge: {e}. Run: python scripts/browser_bridge.py"}


def _start_bridge():
    """在背景啟動 browser bridge"""
    import subprocess
    bridge_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'browser_bridge.py')
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    DETACHED_PROCESS = 0x00000008
    try:
        subprocess.Popen(
            [sys.executable, bridge_path],
            creationflags=CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except Exception:
        pass


def cmd_browser_tabs(args):
    """列出 Chrome 所有分頁"""
    result = _browser_command({"command": "tabs"})
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_browser_inspect(args):
    """檢視分頁的 DOM 元素樹"""
    options = {}
    if args.max_elements:
        options['max_elements'] = args.max_elements
    if args.all:
        options['viewport_only'] = False

    result = _browser_command({
        "command": "inspect",
        "tabId": args.tab_id,
        "options": options,
    })
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_browser_action(args):
    """對瀏覽器 DOM 元素執行操作"""
    cmd = {
        "command": "action",
        "tabId": args.tab_id,
        "bid": args.bid,
        "action": args.action,
    }
    if args.value is not None:
        cmd["value"] = args.value

    result = _browser_command(cmd)

    # --and-inspect: 操作後自動 re-inspect
    if args.and_inspect:
        time.sleep(0.3)
        inspect_opts = {}
        if args.all:
            inspect_opts['viewport_only'] = False
        inspect_result = _browser_command({
            "command": "inspect",
            "tabId": args.tab_id,
            "options": inspect_opts,
        })
        result["inspect"] = inspect_result

    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_browser_read_text(args):
    """讀取網頁文字內容"""
    options = {}
    if args.selector:
        options['selector'] = args.selector
    if args.max_length:
        options['max_length'] = args.max_length

    result = _browser_command({
        "command": "read_text",
        "tabId": args.tab_id,
        "options": options,
    })
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_browser_js(args):
    """在網頁主世界執行 JavaScript"""
    result = _browser_command({
        "command": "execute_js",
        "tabId": args.tab_id,
        "code": args.code,
    })
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_mouse_click(args):
    """在指定螢幕座標點擊"""
    import ctypes
    user32 = ctypes.windll.user32
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)
    x, y = args.x, args.y
    ax = int(x * 65535 / screen_w)
    ay = int(y * 65535 / screen_h)
    user32.mouse_event(0x0001 | 0x8000, ax, ay, 0, 0)  # move
    time.sleep(0.05)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # left up
    print(json.dumps({"success": True, "clicked": [x, y]}))


def cmd_mouse_draw(args):
    """用真實滑鼠拖曳繪製路徑（適合 Canvas 繪圖應用）"""
    import ctypes
    import json as _json
    user32 = ctypes.windll.user32

    # Parse points from JSON: [[x1,y1],[x2,y2],...]
    points = _json.loads(args.points)
    delay = args.delay / 1000.0  # ms -> seconds

    if not points or len(points) < 2:
        print(json.dumps({"error": "Need at least 2 points"}))
        return

    # Get screen dimensions for absolute positioning
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)

    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_ABSOLUTE = 0x8000

    def move_to(x, y):
        ax = int(x * 65535 / screen_w)
        ay = int(y * 65535 / screen_h)
        user32.mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax, ay, 0, 0)

    # Move to first point
    move_to(points[0][0], points[0][1])
    time.sleep(0.05)

    # Press left button down
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.02)

    # Move through all points
    for i in range(1, len(points)):
        move_to(points[i][0], points[i][1])
        if delay > 0:
            time.sleep(delay)

    # Release left button
    time.sleep(0.02)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

    print(json.dumps({"success": True, "points_drawn": len(points)}))


def cmd_mouse_draw_multi(args):
    """繪製多條路徑（每條路徑是一次拖曳）"""
    import ctypes
    import json as _json
    user32 = ctypes.windll.user32

    strokes = _json.loads(args.strokes)
    delay = args.delay / 1000.0
    stroke_delay = args.stroke_delay / 1000.0

    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)

    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_ABSOLUTE = 0x8000

    def move_to(x, y):
        ax = int(x * 65535 / screen_w)
        ay = int(y * 65535 / screen_h)
        user32.mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax, ay, 0, 0)

    total_points = 0
    for stroke in strokes:
        if len(stroke) < 2:
            continue
        move_to(stroke[0][0], stroke[0][1])
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.02)
        for i in range(1, len(stroke)):
            move_to(stroke[i][0], stroke[i][1])
            if delay > 0:
                time.sleep(delay)
        time.sleep(0.02)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        total_points += len(stroke)
        time.sleep(stroke_delay)

    print(json.dumps({"success": True, "strokes": len(strokes), "total_points": total_points}))


def main():
    parser = argparse.ArgumentParser(description="Desktop Control Tool via UI Automation")
    sub = parser.add_subparsers(dest="command", required=True)

    # windows
    sub.add_parser("windows", help="List all visible windows")

    # inspect
    p_inspect = sub.add_parser("inspect", help="Inspect a window's UI tree")
    p_inspect.add_argument("window", help="Window title (partial match)")
    p_inspect.add_argument("--depth", type=int, default=4, help="Max tree depth (default: 4)")
    p_inspect.add_argument("--filter", type=str, default=None,
                           help="Comma-separated control types to include (e.g. Button,Edit,Hyperlink)")

    # action
    p_action = sub.add_parser("action", help="Perform an action on an element")
    p_action.add_argument("element_id", help="Element ID from inspect output (use '_' if using --name/--auto-id)")
    p_action.add_argument("action",
                          help="Action: click|double_click|right_click|set_value|type_text|type_keys|keyboard|toggle|select|expand|collapse|scroll_down|scroll_up|focus")
    p_action.add_argument("--value", type=str, default=None, help="Value for set_value/type_text/type_keys/keyboard/select")
    p_action.add_argument("--window", type=str, default=None, help="Window title hint (speeds up element search)")
    p_action.add_argument("--name", type=str, default=None, help="Find element by exact name (more stable than element_id)")
    p_action.add_argument("--name-contains", type=str, default=None, dest="name_contains", help="Find element by partial name match (fuzzy)")
    p_action.add_argument("--auto-id", type=str, default=None, dest="auto_id", help="Find element by automation ID (most stable)")
    p_action.add_argument("--type-filter", type=str, default=None, dest="type_filter", help="Control type filter when using --name/--auto-id")
    p_action.add_argument("--wait", type=float, default=0, help="Wait up to N seconds for element to appear (for dialogs, loading, etc.)")
    p_action.add_argument("--and-inspect", action="store_true", dest="and_inspect", help="Re-inspect window after action (saves a CLI call)")
    p_action.add_argument("--inspect-depth", type=int, default=3, dest="inspect_depth", help="Depth for --and-inspect (default: 3)")

    # read_text
    p_text = sub.add_parser("read_text", help="Read text content from a control (Document, Edit, etc.)")
    p_text.add_argument("window", help="Window title (partial match)")
    p_text.add_argument("--name", type=str, default=None, help="Element name to read from")
    p_text.add_argument("--auto-id", type=str, default=None, dest="auto_id", help="Element automation ID")
    p_text.add_argument("--control-type", type=str, default=None, dest="control_type", help="Control type (e.g. Document, Edit)")
    p_text.add_argument("--type-filter", type=str, default=None, dest="type_filter", help="Control type filter for --name/--auto-id search")
    p_text.add_argument("--method", type=str, default=None, choices=["auto", "text_pattern", "window_text", "clipboard"],
                         help="Text extraction method (default: auto)")
    p_text.add_argument("--max-length", type=int, default=100000, dest="max_length", help="Max characters to read (default: 100000)")

    # screenshot
    p_ss = sub.add_parser("screenshot", help="Take a screenshot (fallback)")
    p_ss.add_argument("--window", type=str, default=None, help="Window title (partial match)")
    p_ss.add_argument("--output", type=str, default=None, help="Save to file instead of base64")
    p_ss.add_argument("--max-width", type=int, default=800, help="Max width in pixels")

    # launch
    p_launch = sub.add_parser("launch", help="Launch an application")
    p_launch.add_argument("program", help="Program name (word/excel/chrome/notepad) or full path")

    # ── Browser commands ──

    # browser_tabs
    sub.add_parser("browser_tabs", help="List all Chrome tabs")

    # browser_inspect
    p_bi = sub.add_parser("browser_inspect", help="Inspect DOM elements of a browser tab")
    p_bi.add_argument("tab_id", help="Tab ID from browser_tabs (or 'active' for current tab)")
    p_bi.add_argument("--max-elements", type=int, default=None, dest="max_elements",
                       help="Max elements to return (default: 500)")
    p_bi.add_argument("--all", action="store_true", help="Include off-screen elements (default: viewport only)")

    # browser_action
    p_ba = sub.add_parser("browser_action", help="Perform action on a browser DOM element")
    p_ba.add_argument("tab_id", help="Tab ID")
    p_ba.add_argument("bid", help="Element bid from browser_inspect (use '_' for page-level actions like scroll)")
    p_ba.add_argument("action",
                       help="Action: click|type_text|set_value|keyboard|select|toggle|focus|hover|scroll_down|scroll_up|scroll_to|scroll_to_top|scroll_to_bottom")
    p_ba.add_argument("--value", type=str, default=None, help="Value for type_text/set_value/keyboard/select")
    p_ba.add_argument("--and-inspect", action="store_true", dest="and_inspect",
                       help="Re-inspect after action")
    p_ba.add_argument("--all", action="store_true", help="Include off-screen elements in --and-inspect")

    # browser_read_text
    p_br = sub.add_parser("browser_read_text", help="Read text content from a web page")
    p_br.add_argument("tab_id", help="Tab ID")
    p_br.add_argument("--selector", type=str, default=None, help="CSS selector (default: body)")
    p_br.add_argument("--max-length", type=int, default=None, dest="max_length",
                       help="Max characters (default: 50000)")

    # browser_js
    p_bj = sub.add_parser("browser_js", help="Execute JavaScript in a browser tab")
    p_bj.add_argument("tab_id", help="Tab ID")
    p_bj.add_argument("code", help="JavaScript code to execute")

    # mouse_click
    p_mc = sub.add_parser("mouse_click", help="Click at screen coordinates")
    p_mc.add_argument("x", type=int, help="Screen X coordinate")
    p_mc.add_argument("y", type=int, help="Screen Y coordinate")

    # mouse_draw
    p_md = sub.add_parser("mouse_draw", help="Draw a path by mouse drag (for Canvas apps)")
    p_md.add_argument("points", help='JSON array of [x,y] screen coordinates: [[x1,y1],[x2,y2],...]')
    p_md.add_argument("--delay", type=float, default=5, help="Delay between points in ms (default: 5)")

    # mouse_draw_multi
    p_mdm = sub.add_parser("mouse_draw_multi", help="Draw multiple strokes by mouse drag")
    p_mdm.add_argument("strokes", help='JSON array of strokes, each stroke is array of [x,y]: [[[x,y],...],...]')
    p_mdm.add_argument("--delay", type=float, default=5, help="Delay between points in ms (default: 5)")
    p_mdm.add_argument("--stroke-delay", type=float, default=100, dest="stroke_delay",
                        help="Delay between strokes in ms (default: 100)")

    args = parser.parse_args()

    if args.command == "windows":
        cmd_windows(args)
    elif args.command == "inspect":
        cmd_inspect(args)
    elif args.command == "action":
        cmd_action(args)
    elif args.command == "read_text":
        cmd_read_text(args)
    elif args.command == "screenshot":
        cmd_screenshot(args)
    elif args.command == "launch":
        cmd_launch(args)
    elif args.command == "browser_tabs":
        cmd_browser_tabs(args)
    elif args.command == "browser_inspect":
        cmd_browser_inspect(args)
    elif args.command == "browser_action":
        cmd_browser_action(args)
    elif args.command == "browser_read_text":
        cmd_browser_read_text(args)
    elif args.command == "browser_js":
        cmd_browser_js(args)
    elif args.command == "mouse_click":
        cmd_mouse_click(args)
    elif args.command == "mouse_draw":
        cmd_mouse_draw(args)
    elif args.command == "mouse_draw_multi":
        cmd_mouse_draw_multi(args)


if __name__ == "__main__":
    main()
