"""Loopback dashboard for the agent and WealthCodeX services."""
from __future__ import annotations

import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from aarohi.agent.runtime import AgentRuntime
from aarohi.config import Settings
from aarohi.database import connect, initialise
from aarohi.identity import load_identity_profile
from aarohi.logging_config import redact_text
from aarohi.security.approvals import ApprovalManager
from aarohi.skills.wealthcodex import (
    GoogleNewsRSSResearchProvider,
    MockScriptGenerationProvider,
    MockTopicResearchProvider,
    OllamaScriptGenerationProvider,
    ScriptStatus,
    TopicCategory,
    WealthCodeXService,
)
from aarohi.skills.wealthcodex.production import render_video

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / "assets/identity/aarohi/profile.json"
PAGE = Path(__file__).with_name("index.html")
MAX_BODY = 16_384


def create_server(settings: Settings, port: int = 8765) -> ThreadingHTTPServer:
    """Create a local server. Actions require a per-session request token."""
    initialise(settings.database_path)
    service = WealthCodeXService(settings.database_path)
    runtime = AgentRuntime(settings.database_path)
    approvals = ApprovalManager(settings.database_path)
    token = secrets.token_urlsafe(32)
    action_lock = threading.Lock()
    preview_root = settings.home / "storage/ui_previews"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def reply(self, status: int, data: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def json_reply(self, status: int, data: object) -> None:
            self.reply(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def valid_host(self) -> bool:
            port_number = self.server.server_address[1]
            return self.headers.get("Host") in {f"127.0.0.1:{port_number}", f"localhost:{port_number}"}

        def do_GET(self):
            if not self.valid_host():
                self.json_reply(403, {"error": "Invalid host"})
                return
            path = urlsplit(self.path).path
            try:
                if path == "/":
                    self.reply(200, PAGE.read_text(encoding="utf-8").replace("__TOKEN__", token).encode(),
                               "text/html; charset=utf-8")
                elif path == "/api/state":
                    self.json_reply(200, {
                        "topics": [t.to_dict() for t in service.list_topics(limit=50)],
                        "tasks": runtime.list_tasks()[:50],
                        "approvals": [approvals.get(a["id"]) if a["status"] == "pending" else a
                                      for a in approvals.list()],
                        "voice": "pending",
                    })
                elif path.startswith("/api/content/"):
                    self.json_reply(200, service.inspect_content(path.removeprefix("/api/content/")))
                elif path == "/portrait":
                    portrait = load_identity_profile(PROFILE).validate_avatar_asset(root=ROOT, require_checksum=True)
                    self.reply(200, portrait.read_bytes(), "image/png")
                elif path.startswith("/preview/"):
                    identifier = str(UUID(path.removeprefix("/preview/")))
                    video = preview_root / identifier / "preview.mp4"
                    if not video.is_file():
                        raise FileNotFoundError("Preview not found")
                    self.reply(200, video.read_bytes(), "video/mp4")
                else:
                    self.json_reply(404, {"error": "Not found"})
            except (ValueError, OSError, RuntimeError) as exc:
                self.json_reply(400, {"error": redact_text(str(exc))})

        def do_POST(self):
            if not self.valid_host() or not secrets.compare_digest(self.headers.get("X-Aarohi-Token", ""), token):
                self.json_reply(403, {"error": "Invalid request token"})
                return
            if self.headers.get_content_type() != "application/json":
                self.json_reply(415, {"error": "JSON required"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_BODY:
                    raise ValueError("Invalid request size")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise TypeError("JSON object required")
                if not action_lock.acquire(blocking=False):
                    self.json_reply(409, {"error": "Another action is running"})
                    return
                try:
                    result = self.action(urlsplit(self.path).path, data)
                finally:
                    action_lock.release()
                self.json_reply(200, result)
            except (ValueError, TypeError, OSError, RuntimeError, KeyError) as exc:
                self.json_reply(400, {"error": redact_text(str(exc))})

        def action(self, path: str, data: dict) -> dict:
            if path == "/api/editorial":
                category = TopicCategory.from_str(data.get("category", "gaming"))
                live = data.get("live") is True
                provider = GoogleNewsRSSResearchProvider() if live else MockTopicResearchProvider()
                generator = (OllamaScriptGenerationProvider(model=settings.ollama_model,
                             base_url=settings.ollama_url) if live else MockScriptGenerationProvider())
                return service.run_daily_pipeline(category=category, provider=provider,
                                                  script_provider=generator, dry_run=True)
            if path == "/api/preview":
                topic_id = data.get("topic_id")
                if not isinstance(topic_id, str) or len(topic_id) > 128:
                    raise ValueError("Invalid topic ID")
                script = service.get_script_by_topic(topic_id)
                if not script or script.status not in (ScriptStatus.APPROVED, ScriptStatus.DEMO_APPROVED):
                    raise ValueError("A script approved for preview is required")
                checks = service.get_quality_checks_for_script(script.id)
                if not checks or any(not c.passed for c in checks if c.severity.value == "critical"):
                    raise ValueError("Script quality checks failed")
                topic = service.get_topic(topic_id)
                if not topic:
                    raise ValueError("Topic not found")
                demo = script.is_mock or topic.is_mock or script.status == ScriptStatus.DEMO_APPROVED
                portrait = load_identity_profile(PROFILE).validate_avatar_asset(root=ROOT, require_checksum=True)
                identifier = str(uuid4())
                folder = preview_root / identifier
                folder.mkdir(parents=True, exist_ok=False)
                duration = render_video(script, None, portrait, folder / "preview.mp4",
                                        preview_label="DEMO • SILENT • AI presenter" if demo else "SILENT PREVIEW • AI presenter")
                return {"url": f"/preview/{identifier}", "duration": duration, "demo": demo,
                        "published": False, "voice": "pending"}
            if path == "/api/agent/plan":
                goal = data.get("goal")
                if not isinstance(goal, str) or not goal.strip() or len(goal) > 2000:
                    raise ValueError("Enter a goal of up to 2000 characters")
                from aarohi.cli import _do_goal
                return _do_goal(settings, goal.strip(), execute=False)
            if path == "/api/agent/run":
                from aarohi.cli import _dispatch_task
                task_id = data.get("task_id")
                task = runtime.get_task(task_id) if isinstance(task_id, str) else None
                if not task or task["status"] != "planned":
                    raise ValueError("A planned task is required")
                return _dispatch_task(settings, task_id)
            if path == "/api/agent/resume":
                from aarohi.cli import _dispatch_task
                task_id = data.get("task_id")
                if not isinstance(task_id, str):
                    raise ValueError("Task ID required")
                with connect(settings.database_path) as db:
                    approved = db.execute(
                        "SELECT 1 FROM approvals a JOIN task_steps s ON s.id=a.step_id "
                        "WHERE a.task_id=? AND a.status='approved' "
                        "AND s.plan_version=(SELECT MAX(plan_version) FROM task_steps WHERE task_id=?) LIMIT 1",
                        (task_id, task_id),
                    ).fetchone()
                if not approved:
                    raise ValueError("An approved action is required to resume")
                return _dispatch_task(settings, task_id)
            if path in ("/api/approval/approve", "/api/approval/reject"):
                approval_id = data.get("approval_id")
                if not isinstance(approval_id, str):
                    raise ValueError("Approval ID required")
                if path.endswith("approve"):
                    approvals.approve(approval_id)
                else:
                    approvals.reject(approval_id)
                return {"status": "updated"}
            raise ValueError("Unknown action")

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(settings: Settings, port: int, open_browser: bool = False) -> None:
    with create_server(settings, port) as server:
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        print(f"Aarohi dashboard: {url}", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
