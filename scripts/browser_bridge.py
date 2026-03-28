"""
Browser Bridge — WebSocket 橋接伺服器
連接 Chrome 擴充功能與 CLI 工具。

擴充功能透過持久 WebSocket 連線接收指令。
CLI 透過一次性 WebSocket 連線發送指令、等待回應。

啟動：python browser_bridge.py
"""

import asyncio
import json
import os
import signal
import sys
import uuid

try:
    import websockets
except ImportError:
    print("websockets not installed. Run: pip install websockets", file=sys.stderr)
    sys.exit(1)

PORT = 19875
PID_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.bridge.pid')

extension_ws = None
pending_requests = {}


async def handle_connection(websocket):
    global extension_ws

    try:
        raw = await asyncio.wait_for(websocket.recv(), timeout=10)
        data = json.loads(raw)
    except Exception:
        return

    msg_type = data.get('type')

    if msg_type == 'extension_hello':
        # Chrome 擴充功能的持久連線
        if extension_ws and not extension_ws.state.name != 'OPEN':
            try:
                await extension_ws.close()
            except Exception:
                pass
        extension_ws = websocket
        print(f"[bridge] Extension connected", flush=True)
        try:
            async for raw_msg in websocket:
                try:
                    resp = json.loads(raw_msg)
                except json.JSONDecodeError:
                    continue
                req_id = resp.get('id')
                if req_id and req_id in pending_requests:
                    if not pending_requests[req_id].done():
                        pending_requests[req_id].set_result(resp.get('result'))
        except websockets.ConnectionClosed:
            pass
        finally:
            if extension_ws is websocket:
                extension_ws = None
            print(f"[bridge] Extension disconnected", flush=True)

    elif msg_type == 'command':
        # CLI 的一次性指令
        if not extension_ws or extension_ws.state.name != 'OPEN':
            await websocket.send(json.dumps({
                'error': 'Extension not connected. Check: 1) bridge is running, '
                         '2) extension is installed in Chrome, 3) Chrome is open.'
            }))
            return

        req_id = str(uuid.uuid4())[:8]
        data['id'] = req_id

        loop = asyncio.get_running_loop()
        future = loop.create_future()
        pending_requests[req_id] = future

        try:
            await extension_ws.send(json.dumps(data))
            result = await asyncio.wait_for(future, timeout=30)
            await websocket.send(json.dumps(result))
        except asyncio.TimeoutError:
            await websocket.send(json.dumps({
                'error': 'Timeout: extension did not respond within 30s'
            }))
        except websockets.ConnectionClosed:
            await websocket.send(json.dumps({
                'error': 'Extension connection lost during request'
            }))
        except Exception as e:
            try:
                await websocket.send(json.dumps({'error': str(e)}))
            except Exception:
                pass
        finally:
            pending_requests.pop(req_id, None)

    elif msg_type == 'ping':
        await websocket.send(json.dumps({'type': 'pong'}))


def _kill_old_bridge():
    """如果有舊的 bridge 在跑，先殺掉"""
    if not os.path.exists(PID_FILE):
        return
    try:
        with open(PID_FILE) as f:
            old_pid = int(f.read().strip())
        # Windows: 用 os.kill 送 SIGTERM
        os.kill(old_pid, signal.SIGTERM)
        import time
        time.sleep(0.5)
    except (ProcessLookupError, ValueError, PermissionError, OSError):
        pass
    try:
        os.remove(PID_FILE)
    except OSError:
        pass


def _write_pid():
    """寫入 PID 檔"""
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))


def _cleanup_pid():
    """清理 PID 檔"""
    try:
        os.remove(PID_FILE)
    except OSError:
        pass


async def main():
    _kill_old_bridge()
    _write_pid()

    print(f"[bridge] Browser bridge running on ws://127.0.0.1:{PORT} (PID {os.getpid()})", flush=True)
    try:
        async with websockets.serve(handle_connection, '127.0.0.1', PORT):
            await asyncio.Future()  # run forever
    finally:
        _cleanup_pid()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        _cleanup_pid()
        print("\n[bridge] Stopped.", flush=True)
    except OSError as e:
        if e.errno == 10048:  # Windows: address already in use
            print(f"[bridge] Port {PORT} already in use. Killing old process...", flush=True)
            _kill_old_bridge()
            import time
            time.sleep(1)
            try:
                asyncio.run(main())
            except OSError:
                print(f"[bridge] Port {PORT} still in use. Kill manually: netstat -ano | findstr {PORT}", file=sys.stderr)
                sys.exit(1)
        else:
            raise
