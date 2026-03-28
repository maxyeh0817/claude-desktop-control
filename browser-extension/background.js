/**
 * Desktop Control — Service Worker (背景腳本)
 * 負責：連接 WebSocket Bridge、路由指令至 Content Script
 */

const BRIDGE_URL = 'ws://127.0.0.1:19875';
let ws = null;
let reconnectDelay = 1000;

// ── WebSocket 連線管理 ──

function connect() {
  if (ws && ws.readyState === WebSocket.OPEN) return;

  try {
    ws = new WebSocket(BRIDGE_URL);
  } catch {
    scheduleReconnect();
    return;
  }

  ws.onopen = () => {
    console.log('[desktop-control] Connected to bridge');
    reconnectDelay = 1000;
    ws.send(JSON.stringify({ type: 'extension_hello' }));
  };

  ws.onmessage = async (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch {
      return;
    }

    const { id, command } = data;
    let result;

    try {
      if (command === 'tabs') {
        // 列出所有分頁
        const tabs = await chrome.tabs.query({});
        result = tabs.map(t => ({
          tabId: t.id,
          title: t.title || '',
          url: t.url || '',
          active: t.active,
          windowId: t.windowId,
        }));
      } else if (command === 'execute_js') {
        // 在頁面主世界執行 JS
        const tabId = await resolveTabId(data.tabId);
        const injection = await chrome.scripting.executeScript({
          target: { tabId },
          func: code => {
            try {
              return { success: true, result: String(eval(code)) };
            } catch (e) {
              return { success: false, error: e.message };
            }
          },
          args: [data.code],
          world: 'MAIN',
        });
        result = injection[0]?.result || { error: 'No result' };
      } else {
        // 轉發至 content script
        const tabId = await resolveTabId(data.tabId);
        result = await sendToContentScript(tabId, data);
      }
    } catch (e) {
      result = { error: e.message };
    }

    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ id, result }));
    }
  };

  ws.onclose = () => {
    ws = null;
    scheduleReconnect();
  };

  ws.onerror = () => {
    ws?.close();
  };
}

function scheduleReconnect() {
  setTimeout(() => {
    connect();
    reconnectDelay = Math.min(reconnectDelay * 2, 30000);
  }, reconnectDelay);
}

// ── Tab ID 解析 ──

async function resolveTabId(tabId) {
  if (tabId === 'active' || tabId === 0 || tabId === '0') {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab) throw new Error('No active tab found');
    return tab.id;
  }
  return parseInt(tabId);
}

// ── Content Script 通訊 ──

async function sendToContentScript(tabId, data) {
  try {
    return await chrome.tabs.sendMessage(tabId, data);
  } catch {
    // Content script 未載入，手動注入
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ['content.js'],
    });
    await new Promise(r => setTimeout(r, 150));
    return await chrome.tabs.sendMessage(tabId, data);
  }
}

// ── 初始化 ──

connect();

// 定時保活 + 重連
chrome.alarms.create('keepAlive', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(alarm => {
  if (alarm.name === 'keepAlive') {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      connect();
    }
  }
});
