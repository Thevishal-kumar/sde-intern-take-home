"""Live Headless Chrome behavioral regression tests for FE-06 & Vite proxy removal."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

import httpx
import uvicorn
import websockets

from agent.config import Settings
from agent.main import app, get_settings
from alcovia_tools.data_store import DataStore
from alcovia_tools.server import create_server

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = REPO_ROOT / "data"
FRONTEND_DIR = REPO_ROOT / "frontend"
CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def _cdp_eval(ws, msg_id: int, expr: str):
    await ws.send(
        json.dumps(
            {
                "id": msg_id,
                "method": "Runtime.evaluate",
                "params": {
                    "expression": expr,
                    "awaitPromise": True,
                    "returnByValue": True,
                },
            }
        )
    )
    deadline = time.time() + 8.0
    while time.time() < deadline:
        raw = await asyncio.wait_for(ws.recv(), timeout=8.0)
        msg = json.loads(raw)
        if msg.get("id") == msg_id:
            return msg.get("result", {}).get("result", {}).get("value")
    raise TimeoutError(f"Timed out waiting for CDP response id={msg_id}")


def _kill_tree(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=3)
    except Exception:
        proc.kill()


class FrontendRouteSecurityTestCase(unittest.TestCase):
    """Test real browser routing, role guards, proxy removal, and existing flows."""

    def test_fe06_real_browser_route_guards_and_gateway_integration(self) -> None:
        self.assertTrue(CHROME_EXE.exists(), f"Chrome binary missing at {CHROME_EXE}")

        internal_token = "fe-test-internal-service-secret-7712"
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_str:
            tmp = Path(tmp_str)
            actions_log = tmp / "actions_log.jsonl"
            store = DataStore(data_dir=DATA_DIR, actions_log_path=actions_log)
            tool_srv = create_server(
                host="127.0.0.1",
                port=0,
                store=store,
                quiet=True,
                internal_service_token=internal_token,
                env="test",
                allow_reset=False,
            )
            tool_port = tool_srv.server_address[1]
            tool_thread = threading.Thread(target=tool_srv.serve_forever, daemon=True)
            tool_thread.start()

            test_settings = Settings(
                env="test",
                tool_server_url=f"http://127.0.0.1:{tool_port}",
                internal_service_token=internal_token,
                allow_dev_headers=True,
            )
            app.dependency_overrides.clear()
            app.dependency_overrides[get_settings] = lambda: test_settings

            agent_port = _pick_free_port()
            uv_config = uvicorn.Config(
                app, host="127.0.0.1", port=agent_port, log_level="warning"
            )
            uv_server = uvicorn.Server(uv_config)
            agent_thread = threading.Thread(target=uv_server.run, daemon=True)
            agent_thread.start()

            vite_port = _pick_free_port()
            vite_bin = FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js"
            vite_env = {
                **os.environ,
                "VITE_AGENT_TARGET": f"http://127.0.0.1:{agent_port}",
            }
            p_vite = subprocess.Popen(
                [
                    "node",
                    str(vite_bin),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(vite_port),
                    "--strictPort",
                ],
                cwd=str(FRONTEND_DIR),
                env=vite_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            chrome_port = _pick_free_port()
            chrome_dir = tmp / "chrome_profile"
            chrome_dir.mkdir()
            p_chrome: subprocess.Popen | None = None

            try:
                # Wait for in-process Agent Server and isolated Vite server
                ready = False
                for _ in range(60):
                    try:
                        r1 = httpx.get(f"http://127.0.0.1:{vite_port}/", timeout=1)
                        r2 = httpx.get(
                            f"http://127.0.0.1:{agent_port}/agent/health", timeout=1
                        )
                        if (
                            r1.status_code == 200
                            and r2.status_code == 200
                            and r2.json().get("ok")
                        ):
                            ready = True
                            break
                    except Exception:
                        time.sleep(0.2)
                self.assertTrue(
                    ready, "Timed out waiting for Vite/Agent/Tool Server startup"
                )

                # Verify built bundle does not expose secret or removed direct proxies
                dist_assets = list((FRONTEND_DIR / "dist" / "assets").glob("*.js"))
                self.assertTrue(dist_assets, "Frontend dist JS bundle missing")
                bundle_text = "\n".join(
                    p.read_text(encoding="utf-8") for p in dist_assets
                )
                self.assertNotIn(internal_token, bundle_text)
                self.assertNotIn("/api/tools/", bundle_text)
                self.assertNotIn("/api/reset", bundle_text)

                p_chrome = subprocess.Popen(
                    [
                        str(CHROME_EXE),
                        "--headless=new",
                        "--no-sandbox",
                        f"--remote-debugging-port={chrome_port}",
                        f"--user-data-dir={chrome_dir}",
                        "--no-first-run",
                        "--disable-gpu",
                        "--window-size=1280,900",
                        f"http://127.0.0.1:{vite_port}/admin",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

                ws_url = None
                for _ in range(40):
                    try:
                        tabs = [
                            t
                            for t in httpx.get(
                                f"http://127.0.0.1:{chrome_port}/json/list", timeout=1
                            ).json()
                            if t.get("type") == "page"
                        ]
                        if tabs:
                            ws_url = tabs[0]["webSocketDebuggerUrl"]
                            break
                    except Exception:
                        time.sleep(0.2)
                self.assertIsNotNone(ws_url, "Chrome CDP page WebSocket unavailable")

                async def run_browser_checks():
                    async with websockets.connect(ws_url, max_size=5_000_000) as ws:
                        mid = 0

                        async def ev(js: str):
                            nonlocal mid
                            mid += 1
                            return await _cdp_eval(ws, mid, js)

                        async def wait_text(substr: str, timeout_s: float = 10.0) -> str:
                            end = time.time() + timeout_s
                            txt = ""
                            while time.time() < end:
                                txt = await ev("document.body.innerText") or ""
                                if substr.lower() in txt.lower():
                                    return txt
                                await asyncio.sleep(0.15)
                            return txt

                        async def nav(path: str):
                            await ev(
                                f"window.history.pushState({{}}, '', '{path}'); "
                                "window.dispatchEvent(new PopStateEvent('popstate'));"
                            )
                            await asyncio.sleep(0.35)

                        async def ui_login(role_label: str, preset_id: str):
                            await nav("/login")
                            await wait_text("I am a")
                            await ev(
                                f"(() => {{ const b = [...document.querySelectorAll('button')]"
                                f".find(x => x.innerText.trim() === '{role_label}'); if (b) b.click(); }})()"
                            )
                            await asyncio.sleep(0.1)
                            await ev(
                                f"(() => {{ const s = document.querySelector('select'); "
                                f"const st = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set; "
                                f"st.call(s, '{preset_id}'); s.dispatchEvent(new Event('change', {{bubbles:true}})); }})()"
                            )
                            await asyncio.sleep(0.1)
                            await ev("document.querySelector('button[type=submit]').click()")

                        async def sign_out():
                            await ev(
                                "(() => { const b = [...document.querySelectorAll('button')]"
                                ".find(x => x.innerText.includes('Sign out')); if (b) b.click(); })()"
                            )
                            await wait_text("Sign in")

                        # Test 1: Unauthenticated user navigating to /admin redirects to /login
                        await wait_text("Sign in")
                        cur_path = await ev("window.location.pathname")
                        self.assertEqual(cur_path, "/login")

                        # Verify LoginPage does not offer an Admin role option
                        login_buttons = await ev(
                            "[...document.querySelectorAll('button')].map(b => b.innerText.trim())"
                        )
                        self.assertNotIn("Admin", login_buttons)

                        # Direct browser calls to removed Vite proxies must NOT reach Tool Server
                        proxy_probe = await ev(
                            """(async () => {
                                const r1 = await fetch('/api/tools/list_students', {
                                    method: 'POST',
                                    headers: {'Content-Type': 'application/json'},
                                    body: JSON.stringify({caller_id: 'P002', role: 'parent', args: {}})
                                });
                                const t1 = await r1.text();
                                const r2 = await fetch('/api/reset', {method: 'POST'});
                                const t2 = await r2.text();
                                return {s1: r1.status, t1, s2: r2.status, t2};
                            })()"""
                        )
                        self.assertNotIn('"students"', proxy_probe["t1"])
                        self.assertNotIn('"reset"', proxy_probe["t2"])

                        # Test 2 & 6 & 7: Teen ST001 cannot access /admin, /coach, or Developer Diagnostics
                        await ui_login("Teen", "ST001")
                        await wait_text("Welcome, Ishaan Verma")
                        await nav("/admin")
                        teen_admin = await wait_text("Administrator Access Denied")
                        self.assertIn("Administrator Access Denied", teen_admin)
                        self.assertNotIn("System Overview", teen_admin)
                        self.assertNotIn("Developer Diagnostics", teen_admin)

                        await nav("/coach")
                        teen_coach = await wait_text("Coach Access Only")
                        self.assertIn("Coach Access Only", teen_coach)
                        self.assertNotIn("Assigned Students", teen_coach)
                        await sign_out()

                        # Test 3 & 6 & 8: Parent P004 works on legitimate routes & cannot access /admin
                        await ui_login("Parent", "P004")
                        dash_txt = await wait_text("Kabir Sethi")
                        self.assertIn("Kabir Sethi", dash_txt)
                        await nav("/sessions")
                        sess_txt = await wait_text("Upcoming")
                        self.assertIn("Upcoming", sess_txt)
                        await nav("/admin")
                        parent_admin = await wait_text("Administrator Access Denied")
                        self.assertIn("Administrator Access Denied", parent_admin)
                        self.assertNotIn("Developer Diagnostics", parent_admin)
                        await sign_out()

                        # Test 4 & 6 & 8: Coach C01 works on /coach & cannot access /admin
                        await ui_login("Coach", "C01")
                        coach_txt = await wait_text("Assigned Students")
                        self.assertIn("Assigned Students", coach_txt)
                        await nav("/admin")
                        coach_admin = await wait_text("Administrator Access Denied")
                        self.assertIn("Administrator Access Denied", coach_admin)
                        self.assertNotIn("Developer Diagnostics", coach_admin)
                        await sign_out()

                        # Test 5: Tampered sessionStorage with role='admin' is denied
                        await ev(
                            "sessionStorage.setItem('alcovia_auth_session_v1', JSON.stringify({callerId:'ADMIN', role:'admin', students:[]}));"
                            "setTimeout(() => { window.location.assign('/admin'); }, 20);"
                        )
                        await asyncio.sleep(1.0)
                        tampered_path = await ev("window.location.pathname")
                        tampered_txt = await ev("document.body.innerText") or ""
                        self.assertEqual(tampered_path, "/login")
                        self.assertNotIn("System Overview", tampered_txt)
                        self.assertNotIn("Developer Diagnostics", tampered_txt)

                asyncio.run(asyncio.wait_for(run_browser_checks(), timeout=40.0))
            finally:
                app.dependency_overrides.clear()
                _kill_tree(p_chrome)
                _kill_tree(p_vite)
                uv_server.should_exit = True
                agent_thread.join(timeout=3)
                tool_srv.shutdown()
                tool_srv.server_close()
                tool_thread.join(timeout=2)
