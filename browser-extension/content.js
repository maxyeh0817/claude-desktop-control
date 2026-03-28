/**
 * Desktop Control — 瀏覽器內容腳本
 * 負責 DOM 檢視與操作，供 LLM 桌面控制代理使用。
 */
(() => {
  'use strict';

  // 元素註冊表：bid → DOM element
  const registry = new Map();
  let counter = 0;

  // ── 元素判定 ──

  function isVisible(el) {
    try {
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') return false;
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    } catch {
      return false;
    }
  }

  function shouldInclude(el) {
    const tag = el.tagName.toLowerCase();
    // 互動元素
    if (['a', 'button', 'input', 'select', 'textarea', 'summary', 'details'].includes(tag)) return true;
    // 標題與標籤（提供上下文）
    if (['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'label'].includes(tag)) return true;
    // 圖片
    if (tag === 'img' && el.alt) return true;
    // ARIA 角色
    if (el.getAttribute('role')) return true;
    // 事件處理器
    if (el.hasAttribute('onclick') || el.hasAttribute('data-action')) return true;
    // 可聚焦
    const tabindex = el.getAttribute('tabindex');
    if (tabindex !== null && tabindex !== '-1') return true;
    // 可編輯
    if (el.isContentEditable && !el.parentElement?.isContentEditable) return true;
    // 指標游標（常見於自訂按鈕）
    try {
      if (window.getComputedStyle(el).cursor === 'pointer') return true;
    } catch {}
    return false;
  }

  // ── 序列化 ──

  function getDisplayText(el, maxLen = 80) {
    const tag = el.tagName.toLowerCase();
    if (['input', 'textarea'].includes(tag)) return '';
    if (tag === 'select') {
      const selected = el.options[el.selectedIndex];
      return selected ? selected.text.substring(0, maxLen) : '';
    }
    if (tag === 'img') return el.alt || '';
    const text = (el.innerText || el.textContent || '').trim();
    return text.length > maxLen ? text.substring(0, maxLen) + '…' : text;
  }

  function getActions(el) {
    const tag = el.tagName.toLowerCase();
    const actions = ['click', 'focus'];
    if (['input', 'textarea'].includes(tag) || el.isContentEditable) {
      actions.push('type_text', 'set_value', 'keyboard');
    }
    if (tag === 'select') actions.push('select');
    if (tag === 'input' && ['checkbox', 'radio'].includes(el.type)) actions.push('toggle');
    return actions;
  }

  function serializeElement(el, bid) {
    const rect = el.getBoundingClientRect();
    const tag = el.tagName.toLowerCase();
    const node = {
      bid,
      tag,
      rect: {
        x: Math.round(rect.x),
        y: Math.round(rect.y),
        w: Math.round(rect.width),
        h: Math.round(rect.height),
      },
    };

    const text = getDisplayText(el);
    if (text) node.text = text;
    if (el.id) node.el_id = el.id;

    const cls = typeof el.className === 'string' ? el.className.trim() : '';
    if (cls) node.class = cls.substring(0, 80);

    if (tag === 'a' && el.href) node.href = el.href;
    if (tag === 'img' && el.src) node.src = el.src.substring(0, 200);
    if (el.value !== undefined && el.value !== '') node.value = String(el.value).substring(0, 100);
    if (el.placeholder) node.placeholder = el.placeholder;

    const ariaLabel = el.getAttribute('aria-label');
    if (ariaLabel) node.aria_label = ariaLabel;
    const role = el.getAttribute('role');
    if (role) node.role = role;
    const name = el.getAttribute('name');
    if (name) node.name = name;

    if (tag === 'input') node.input_type = el.type || 'text';
    if (el.disabled) node.disabled = true;
    if (tag === 'input' && (el.type === 'checkbox' || el.type === 'radio')) {
      node.checked = el.checked;
    }

    // select 的選項
    if (tag === 'select') {
      node.options = Array.from(el.options).slice(0, 20).map(o => ({
        value: o.value,
        text: o.text.substring(0, 60),
        selected: o.selected,
      }));
    }

    node.actions = getActions(el);
    return node;
  }

  // ── 核心功能 ──

  function inspectDOM(options = {}) {
    registry.clear();
    counter = 0;

    const maxElements = options.max_elements || 500;
    const viewportOnly = options.viewport_only !== false;

    const results = [];
    const allElements = document.querySelectorAll('*');

    for (const el of allElements) {
      if (results.length >= maxElements) break;
      if (!isVisible(el)) continue;
      if (!shouldInclude(el)) continue;

      if (viewportOnly) {
        const rect = el.getBoundingClientRect();
        if (rect.bottom < -10 || rect.top > window.innerHeight + 10) continue;
      }

      const bid = `b_${counter++}`;
      registry.set(bid, el);
      results.push(serializeElement(el, bid));
    }

    return {
      url: window.location.href,
      title: document.title,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      scroll: {
        x: Math.round(window.scrollX),
        y: Math.round(window.scrollY),
        maxY: Math.round(document.documentElement.scrollHeight - window.innerHeight),
      },
      element_count: results.length,
      elements: results,
    };
  }

  function performAction(bid, action, value) {
    // 全域動作（不需要特定元素）
    if (!bid || bid === '_') {
      switch (action) {
        case 'scroll_down':
          window.scrollBy(0, window.innerHeight * 0.8);
          return { success: true, scrollY: Math.round(window.scrollY) };
        case 'scroll_up':
          window.scrollBy(0, -window.innerHeight * 0.8);
          return { success: true, scrollY: Math.round(window.scrollY) };
        case 'scroll_to_top':
          window.scrollTo(0, 0);
          return { success: true, scrollY: 0 };
        case 'scroll_to_bottom':
          window.scrollTo(0, document.documentElement.scrollHeight);
          return { success: true, scrollY: Math.round(window.scrollY) };
        default:
          return { success: false, error: 'bid required for this action. Use inspect to get element bids.' };
      }
    }

    const el = registry.get(bid);
    if (!el) {
      return { success: false, error: `Element ${bid} not found. Run browser_inspect again.` };
    }
    if (!document.contains(el)) {
      return { success: false, error: `Element ${bid} no longer in DOM. Run browser_inspect again.` };
    }

    try {
      switch (action) {
        case 'click':
          el.scrollIntoView({ block: 'center', behavior: 'instant' });
          el.click();
          return { success: true };

        case 'type_text': {
          if (value === undefined || value === null) return { success: false, error: 'type_text requires value' };
          el.focus();
          if (el.isContentEditable) {
            document.execCommand('insertText', false, value);
          } else {
            const typeProto = el instanceof HTMLTextAreaElement
              ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
            const nativeSetter = Object.getOwnPropertyDescriptor(typeProto, 'value')?.set;
            if (nativeSetter) {
              nativeSetter.call(el, el.value + value);
            } else {
              el.value += value;
            }
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
          }
          return { success: true };
        }

        case 'set_value': {
          if (value === undefined) return { success: false, error: 'set_value requires value' };
          el.focus();
          if (el.isContentEditable) {
            el.innerText = value;
            el.dispatchEvent(new Event('input', { bubbles: true }));
          } else {
            const proto = el instanceof HTMLTextAreaElement
              ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) {
              setter.call(el, value);
            } else {
              el.value = value;
            }
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
          }
          return { success: true };
        }

        case 'focus':
          el.focus();
          return { success: true };

        case 'select': {
          if (!value) return { success: false, error: 'select requires value' };
          if (el.tagName.toLowerCase() !== 'select') {
            return { success: false, error: 'select action only works on <select> elements' };
          }
          for (const opt of el.options) {
            if (opt.value === value || opt.text === value) {
              el.value = opt.value;
              el.dispatchEvent(new Event('change', { bubbles: true }));
              return { success: true, selected: opt.text };
            }
          }
          return { success: false, error: `Option "${value}" not found` };
        }

        case 'toggle':
          if (el.tagName.toLowerCase() === 'input' && ['checkbox', 'radio'].includes(el.type)) {
            el.click();
            return { success: true, checked: el.checked };
          }
          return { success: false, error: 'toggle only works on checkbox/radio' };

        case 'keyboard': {
          if (!value) return { success: false, error: 'keyboard requires value (e.g. "Enter", "ctrl+a")' };
          el.focus();
          const parts = value.split('+');
          const key = parts.pop();
          const mods = {
            ctrlKey: parts.some(p => p.toLowerCase() === 'ctrl'),
            altKey: parts.some(p => p.toLowerCase() === 'alt'),
            shiftKey: parts.some(p => p.toLowerCase() === 'shift'),
            metaKey: parts.some(p => p.toLowerCase() === 'meta'),
          };
          const keyMap = {
            enter: 'Enter', tab: 'Tab', escape: 'Escape', esc: 'Escape',
            backspace: 'Backspace', delete: 'Delete', space: ' ',
            up: 'ArrowUp', down: 'ArrowDown', left: 'ArrowLeft', right: 'ArrowRight',
            home: 'Home', end: 'End', pgup: 'PageUp', pgdn: 'PageDown',
          };
          const keyValue = keyMap[key.toLowerCase()] || key;
          el.dispatchEvent(new KeyboardEvent('keydown', { key: keyValue, ...mods, bubbles: true }));
          el.dispatchEvent(new KeyboardEvent('keypress', { key: keyValue, ...mods, bubbles: true }));
          el.dispatchEvent(new KeyboardEvent('keyup', { key: keyValue, ...mods, bubbles: true }));
          return { success: true };
        }

        case 'scroll_down':
          el.scrollBy(0, el.clientHeight * 0.8);
          return { success: true };

        case 'scroll_up':
          el.scrollBy(0, -el.clientHeight * 0.8);
          return { success: true };

        case 'scroll_to':
          el.scrollIntoView({ block: 'center', behavior: 'instant' });
          return { success: true };

        case 'hover':
          el.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true }));
          el.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
          return { success: true };

        default:
          return { success: false, error: `Unknown action: ${action}` };
      }
    } catch (e) {
      return { success: false, error: e.message };
    }
  }

  function readPageText(options = {}) {
    const selector = options.selector || 'body';
    const el = document.querySelector(selector);
    if (!el) return { error: `Element not found: ${selector}` };

    const text = (el.innerText || el.textContent || '').trim();
    const maxLen = options.max_length || 50000;
    return {
      url: window.location.href,
      title: document.title,
      text: text.substring(0, maxLen),
      length: text.length,
      truncated: text.length > maxLen,
    };
  }

  // ── 訊息監聽 ──

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    try {
      switch (message.command) {
        case 'inspect':
          sendResponse(inspectDOM(message.options || {}));
          break;
        case 'action':
          sendResponse(performAction(message.bid, message.action, message.value));
          break;
        case 'read_text':
          sendResponse(readPageText(message.options || {}));
          break;
        default:
          sendResponse({ error: `Unknown command: ${message.command}` });
      }
    } catch (e) {
      sendResponse({ error: e.message });
    }
    return false; // 同步回應
  });
})();
