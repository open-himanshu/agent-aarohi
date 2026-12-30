"""Command-line interface for Agent Aarohi."""
import argparse
import json
import logging
import sqlite3
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from aarohi.agent.executor import TaskExecutor
from aarohi.agent.providers import build_planner_provider
from aarohi.agent.runtime import AgentRuntime
from aarohi.agent.understanding import HybridGoalUnderstander
from aarohi.audio_playback import play_wav
from aarohi.config import load_settings
from aarohi.database import (
    backup_database,
    check_database,
    connect,
    initialise,
    restore_database,
)
from aarohi.identity import load_identity_profile
from aarohi.logging_config import configure_logging, get_logger
from aarohi.memory import MemoryStore
from aarohi.providers.media import create_speech_synthesis_provider
from aarohi.queue import JobQueue, Worker
from aarohi.scheduler import Scheduler
from aarohi.security.approvals import ApprovalManager
from aarohi.security.policy import Risk
from aarohi.tools.filesystem import build_filesystem_registry
from aarohi.tools.registry import ToolSpec


def _memory_command(args: argparse.Namespace, store: MemoryStore) -> None:
    if args.memory_action == "list":
        records = store.list_memories(
            scope=args.scope, category=args.category,
            include_archived=args.include_archived, limit=args.limit,
        )
        print(json.dumps(records, indent=2))
        return

    if args.memory_action == "search":
        records = store.search(
            args.query, scope=args.scope, category=args.category, limit=args.limit,
        )
        print(json.dumps(records, indent=2))
        return

    if args.memory_action == "update":
        changes = {
            key: value for key, value in {
                "content": args.content, "category": args.category,
                "scope": args.scope, "source": args.source,
                "confidence": args.confidence, "confirmed": args.confirmed,
            }.items() if value is not None
        }
        if not changes:
            raise ValueError("Provide at least one field to update")
        if not store.update(args.memory_id, **changes):
            print("Active memory not found")
        else:
            print(f"Memory updated: {args.memory_id}")
        return

    if args.memory_action == "archive":
        if store.archive(args.memory_id):
            print(f"Memory archived: {args.memory_id}")
        else:
            print("Active memory not found")
        return

    if args.memory_action == "forget":
        record = store.get(args.memory_id)
        if record is None:
            print("Memory not found")
            return
        print("PERMANENT DELETION â€” this cannot be undone.")
        print(f"ID: {record['id']}")
        print(f"Content: {record['content']}")
        if not args.yes:
            try:
                confirmation = input("Type the full memory ID to permanently delete it: ").strip()
            except EOFError:
                confirmation = ""
            if confirmation != args.memory_id:
                print("Deletion cancelled")
                return
        if store.forget(args.memory_id):
            print(f"Memory permanently deleted: {args.memory_id}")
        else:
            print("Memory not found; nothing deleted")


def _goal_understander(settings) -> HybridGoalUnderstander:
    registry, _ = build_filesystem_registry(settings.workspace)
    registry.register(ToolSpec(
        "planning.capture_goal", "Capture a goal for later planning", Risk.READ,
        lambda goal: {"captured": True, "goal": goal},
        {"goal": str}, frozenset({"goal"}),
        capabilities=frozenset({"capture goal", "record request"}),
    ))
    return HybridGoalUnderstander(build_planner_provider(settings, registry))


def _task_executor(settings) -> TaskExecutor:
    registry, filesystem = build_filesystem_registry(settings.workspace)
    registry.register(ToolSpec(
        "planning.capture_goal", "Capture a goal for later planning", Risk.READ,
        lambda goal: {"captured": True, "goal": goal},
        {"goal": str}, frozenset({"goal"}),
        capabilities=frozenset({"capture goal", "record request"}),
    ))
    provider = build_planner_provider(settings, registry)
    return TaskExecutor(settings.database_path, settings.workspace, registry, filesystem, provider)


def _dispatch_task(settings, task_id: str) -> dict:
    """Queue and execute only Aarohi's own handler; never claim unrelated queue jobs."""
    queue = JobQueue(settings.database_path)
    with connect(settings.database_path) as db:
        active = db.execute(
            "SELECT id FROM jobs WHERE task_id=? AND handler='agent.execute_task' "
            "AND status IN ('queued','running') ORDER BY created_at LIMIT 1",
            (task_id,),
        ).fetchone()
    if active is None:
        try:
            queue.enqueue(
                "agent.execute_task", {"task_id": task_id}, task_id=task_id,
                idempotency_key=f"agent-execution:{task_id}:{uuid4()}",
            )
        except sqlite3.IntegrityError:
            # Another CLI process won the unique active-task enqueue race.
            pass
    executor = _task_executor(settings)
    worker = Worker(
        queue, "aarohi-cli", {"agent.execute_task": lambda payload: executor.run_task(payload["task_id"])},
        restrict_handlers=True, allowed_task_ids={task_id},
    )
    outcome = worker.run_once()
    if outcome is None:
        return {"task_id": task_id, "status": "queued_or_already_claimed"}
    job = queue.get(outcome["job_id"])
    return {"worker": outcome, "job": job}


def _synthesize_speech(*, text: str, delivery_mode: str, output_path: str) -> dict:
    """Run one explicitly requested TTS synthesis using the shared identity profile."""
    project_root = Path(__file__).resolve().parents[2]
    profile_path = project_root / "assets" / "identity" / "aarohi" / "profile.json"
    profile = load_identity_profile(profile_path)
    delivery_by_mode = {
        "agent": profile.agent_delivery,
        "presenter": profile.presenter_delivery,
    }
    delivery = delivery_by_mode[delivery_mode]
    provider = create_speech_synthesis_provider(
        provider=profile.voice_provider,
        model=profile.voice_model,
        voice_id=profile.voice_id,
    )
    destination = provider.synthesize(
        text=text,
        voice_profile_id=profile.voice_profile_id,
        delivery=delivery,
        language=profile.language,
        output_path=Path(output_path),
    )
    return {
        "status": "synthesized",
        "output": str(destination),
        "provider": profile.voice_provider,
        "model": profile.voice_model,
        "voice_id": profile.voice_id,
        "delivery_mode": delivery_mode,
    }


def _run_command(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aarohi", description="Agent Aarohi")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("about")
    ui = sub.add_parser("ui", help="Start the local Aarohi dashboard")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--open", action="store_true", help="Open the dashboard in your browser")
    sub.add_parser("init-db")
    sub.add_parser("health", help="Show application and persistence health")
    database = sub.add_parser("db", help="Check, back up or restore the SQLite database")
    database_sub = database.add_subparsers(dest="database_action", required=True)
    database_sub.add_parser("check", help="Run SQLite integrity and foreign-key checks")
    backup = database_sub.add_parser("backup", help="Create a consistent database backup")
    backup.add_argument("destination")
    backup.add_argument("--overwrite", action="store_true")
    restore = database_sub.add_parser("restore", help="Restore a database backup")
    restore.add_argument("source")
    restore.add_argument(
        "--yes", action="store_true",
        help="Confirm replacing the configured database if it already exists",
    )
    understand = sub.add_parser("understand", help="Interpret a goal and check whether clarification is needed")
    understand.add_argument("goal", nargs="+")
    discover = sub.add_parser("discover", help="Find registered tools that match a goal")
    discover.add_argument("goal", nargs="+")
    do_command = sub.add_parser("do", help="Understand, preview and optionally execute a natural-language goal")
    do_command.add_argument("goal", nargs="+")
    do_command.add_argument("--run", action="store_true", help="Execute after showing the validated plan")
    submit = sub.add_parser("submit")
    submit.add_argument("goal", nargs="+")
    sub.add_parser("tasks")
    show = sub.add_parser("show")
    show.add_argument("task_id")
    plan = sub.add_parser("plan", help="Create and persist a validated task plan")
    plan.add_argument("task_id")
    for action in ("run", "resume", "cancel"):
        command_parser = sub.add_parser(action, help=f"{action.title()} a task")
        command_parser.add_argument("task_id")
    approvals = sub.add_parser("approvals", help="Inspect pending and historical approvals")
    approvals_sub = approvals.add_subparsers(dest="approval_action", required=True)
    approvals_sub.add_parser("list")
    approval_show = approvals_sub.add_parser("show")
    approval_show.add_argument("approval_id")
    approve = approvals_sub.add_parser("approve")
    approve.add_argument("approval_id")
    reject = approvals_sub.add_parser("reject")
    reject.add_argument("approval_id")
    audit = sub.add_parser("audit", help="Inspect task audit events")
    audit.add_argument("task_id", nargs="?")
    audit.add_argument("--limit", type=int, default=100)
    sub.add_parser("tools", help="List registered built-in tools and their risk")

    tts = sub.add_parser("tts", help="Synthesize or play a speech sample")
    tts_sub = tts.add_subparsers(dest="tts_action", required=True)
    tts_synthesize = tts_sub.add_parser(
        "synthesize", help="Synthesize speech using the voice in the identity profile",
    )
    tts_synthesize.add_argument("text", help="Exact text to speak")
    tts_synthesize.add_argument(
        "--delivery", choices=("agent", "presenter"), default="agent",
        help="Use the shared profile's conversational or presenter delivery guidance",
    )
    tts_synthesize.add_argument("--output", required=True, help="New WAV path; existing files are protected")
    tts_synthesize.add_argument("--play", action="store_true", help="Play the saved WAV on Windows")
    tts_synthesize.add_argument(
        "--i-verified-free-tier", action="store_true",
        help="Confirm this API project is configured for free-tier use before making a request",
    )
    tts_play = tts_sub.add_parser("play", help="Play an existing PCM WAV locally on Windows")
    tts_play.add_argument("path", help="Path to the WAV file")

    memory = sub.add_parser("memory", help="Inspect and manage local memories")
    memory_sub = memory.add_subparsers(dest="memory_action", required=True)
    memory_list = memory_sub.add_parser("list", help="List active memories")
    memory_list.add_argument("--scope")
    memory_list.add_argument("--category")
    memory_list.add_argument("--include-archived", action="store_true")
    memory_list.add_argument("--limit", type=int, default=100)
    memory_search = memory_sub.add_parser("search", help="Search active memories")
    memory_search.add_argument("query")
    memory_search.add_argument("--scope")
    memory_search.add_argument("--category")
    memory_search.add_argument("--limit", type=int, default=10)
    update = memory_sub.add_parser("update", help="Correct an active memory")
    update.add_argument("memory_id")
    update.add_argument("--content")
    update.add_argument("--category")
    update.add_argument("--scope")
    update.add_argument("--source")
    update.add_argument("--confidence", type=float)
    update.add_argument("--confirmed", action=argparse.BooleanOptionalAction, default=None)
    archive = memory_sub.add_parser("archive", help="Archive an active memory")
    archive.add_argument("memory_id")
    forget = memory_sub.add_parser("forget", help="Permanently delete a memory")
    forget.add_argument("memory_id")
    forget.add_argument("--yes", action="store_true", help="Confirm permanent deletion")

    queue_parser = sub.add_parser("queue", help="Inspect and enqueue registered-handler jobs")
    queue_sub = queue_parser.add_subparsers(dest="queue_action", required=True)
    queue_sub.add_parser("list", help="List persistent jobs")
    enqueue = queue_sub.add_parser("enqueue", help="Enqueue a job for an application-registered handler")
    enqueue.add_argument("handler")
    enqueue.add_argument("--payload", default="{}", help="JSON object passed to the registered handler")
    enqueue.add_argument("--task-id")
    enqueue.add_argument("--idempotency-key")
    enqueue.add_argument("--max-attempts", type=int, default=3)

    schedule_parser = sub.add_parser("schedule", help="Manage persistent scheduled jobs")
    schedule_sub = schedule_parser.add_subparsers(dest="schedule_action", required=True)
    schedule_sub.add_parser("list")
    schedule_add = schedule_sub.add_parser("add")
    schedule_add.add_argument("handler")
    schedule_add.add_argument("--run-at", required=True, help="Timezone-aware ISO-8601 timestamp")
    schedule_add.add_argument("--every-seconds", type=int)
    schedule_add.add_argument("--payload", default="{}")
    schedule_cancel = schedule_sub.add_parser("cancel")
    schedule_cancel.add_argument("schedule_id")
    schedule_sub.add_parser("run-due", help="Enqueue due occurrences; does not execute handlers")

    wcx_parser = sub.add_parser("wealthcodex", aliases=["wcx"], help="WealthCodeX automated media editorial workflow")
    wcx_sub = wcx_parser.add_subparsers(dest="wcx_action", required=True)

    wcx_discover = wcx_sub.add_parser("discover", help="Discover topic candidates from research providers")
    wcx_discover.add_argument("--category", choices=["gaming", "ai_tech", "business"], help="Filter by topic category")
    wcx_discover.add_argument("--live", action="store_true", help="Use live Google News RSS provider instead of default mock")
    wcx_discover.add_argument("--limit", type=int, default=10, help="Maximum topics to discover")

    wcx_research = wcx_sub.add_parser("research", help="Fetch sources and extract/verify factual claims for a topic")
    wcx_research.add_argument("topic_id", help="Topic ID to research")
    wcx_research.add_argument("--live", action="store_true", help="Use live Google News RSS provider")
    wcx_research.add_argument("--limit", type=int, default=5, help="Maximum sources to fetch")

    wcx_script = wcx_sub.add_parser("script", help="Generate and quality-check a 5-part Roman-script Hinglish script")
    wcx_script.add_argument("topic_id", help="Topic ID to generate script for")
    wcx_script.add_argument("--ollama", action="store_true", help="Use local Ollama model for script generation")

    wcx_inspect = wcx_sub.add_parser("inspect", help="Inspect complete diagnostic content package by topic or script ID")
    wcx_inspect.add_argument("content_id", help="Topic ID or Script ID to inspect")

    wcx_daily = wcx_sub.add_parser("daily", help="Run end-to-end daily production workflow (dry-run by default)")
    wcx_daily.add_argument("--category", choices=["gaming", "ai_tech", "business"], help="Target topic category")
    wcx_daily.add_argument("--live", action="store_true", help="Use live Google News RSS research")
    wcx_daily.add_argument("--ollama", action="store_true", help="Use local Ollama model for script generation")
    wcx_daily.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Persist editorial SQLite records without media rendering or publishing (default)",
    )
    wcx_produce = wcx_sub.add_parser("produce", help="Research and render a local video draft")
    wcx_produce.add_argument("--category", choices=["gaming", "ai_tech", "business"])
    wcx_produce.add_argument("--output", required=True, help="New output directory")

    args = parser.parse_args(argv)
    if args.command in (None, "about"):
        print("Aarohi - modular, permissioned personal AI agent")
        return 0

    if args.command == "ui":
        if not 1 <= args.port <= 65535:
            raise ValueError("Port must be between 1 and 65535")
        from aarohi.web.server import serve
        serve(load_settings(), args.port, args.open)
        return 0

    if args.command in ("wealthcodex", "wcx") and args.wcx_action == "produce":
        settings = load_settings()
        from aarohi.skills.wealthcodex import TopicCategory, WealthCodeXService
        from aarohi.skills.wealthcodex.production import produce_daily_video

        root = Path(__file__).resolve().parents[2]
        initialise(settings.database_path)
        result = produce_daily_video(
            service=WealthCodeXService(settings.database_path),
            category=TopicCategory.from_str(args.category) if args.category else None,
            output=Path(args.output), project_root=root,
            profile_path=root / "assets/identity/aarohi/profile.json",
            ollama_model=settings.ollama_model, ollama_url=settings.ollama_url,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result["status"] == "rendered" else 2

    if args.command == "tts":
        if args.tts_action == "play":
            play_wav(Path(args.path))
            print(json.dumps({"status": "played", "path": args.path}, ensure_ascii=False))
            return 0
        if not args.i_verified_free_tier:
            raise ValueError(
                "Gemini billing status cannot be checked by Aarohi. Verify the API project is "
                "using free-tier access, then rerun with --i-verified-free-tier."
            )
        settings = load_settings()
        result = _synthesize_speech(
            text=args.text,
            delivery_mode=args.delivery,
            output_path=args.output,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
        if args.play:
            play_wav(Path(result["output"]))
        return 0

    settings = load_settings()
    logger = configure_logging(log_dir=settings.log_dir, level=settings.log_level)
    logger.info("CLI command started", extra={"command": args.command, "environment": settings.environment})

    if args.command == "health":
        initialise(settings.database_path)
        db_health = check_database(settings.database_path)
        with connect(settings.database_path) as db:
            queue_counts = {
                row["status"]: row["count"]
                for row in db.execute("SELECT status, COUNT(*) AS count FROM jobs GROUP BY status")
            }
            schedule_count = db.execute(
                "SELECT COUNT(*) FROM schedules WHERE enabled=1"
            ).fetchone()[0]
        report = {
            "status": "healthy" if db_health["healthy"] else "degraded",
            "environment": settings.environment,
            "database": db_health,
            "queue": queue_counts,
            "enabled_schedules": schedule_count,
            "execution_enabled": False,
            "manual_task_execution_enabled": True,
            "autonomous_execution_enabled": False,
        }
        print(json.dumps(report, indent=2))
        return 0 if db_health["healthy"] else 1
    if args.command == "init-db":
        initialise(settings.database_path)
        logger.info("Database initialised", extra={"database_path": str(settings.database_path)})
        print(f"Database ready: {settings.database_path}")
    elif args.command == "db":
        if args.database_action == "check":
            result = check_database(settings.database_path)
            print(json.dumps(result, indent=2))
            if not result["healthy"]:
                raise RuntimeError("Database health check failed")
        elif args.database_action == "backup":
            destination = backup_database(
                settings.database_path, args.destination, overwrite=args.overwrite,
            )
            print(f"Database backup created: {destination}")
        elif args.database_action == "restore":
            if settings.database_path.exists() and not args.yes:
                raise ValueError(
                    "Configured database already exists. Stop Aarohi and rerun with --yes "
                    "only after confirming replacement."
                )
            destination = restore_database(
                args.source, settings.database_path, overwrite=args.yes,
            )
            print(f"Database restored: {destination}")
    elif args.command == "do":
        _do_goal(settings, " ".join(args.goal), execute=args.run)
    elif args.command == "discover":
        goal = " ".join(args.goal)
        registry, _ = build_filesystem_registry(settings.workspace)
        registry.register(ToolSpec(
            "planning.capture_goal", "Capture a goal for later planning", Risk.READ,
            lambda goal: {"captured": True}, {"goal": str}, frozenset({"goal"}),
            capabilities=frozenset({"capture goal", "record request"}),
        ))
        matches = registry.discover(goal)
        print(json.dumps({
            "goal": goal,
            "supported": bool(matches),
            "tools": matches,
            "message": None if matches else "No registered non-destructive tool capability matches this goal.",
        }, indent=2, ensure_ascii=False))
    elif args.command == "understand":
        goal = " ".join(args.goal)
        runtime = AgentRuntime(settings.database_path)
        context = runtime.build_context(goal)
        result = _goal_understander(settings).understand(goal, context)
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    elif args.command == "submit":
        task_id = AgentRuntime(settings.database_path).submit(" ".join(args.goal))
        logger.info("Task submitted", extra={"task_id": task_id})
        print(f"Task created: {task_id}")
    elif args.command == "tasks":
        print(json.dumps(AgentRuntime(settings.database_path).list_tasks(), indent=2))
    elif args.command == "show":
        task = AgentRuntime(settings.database_path).get_task(args.task_id)
        if task is None:
            get_logger(__name__).warning("Task not found", extra={"task_id": args.task_id})
            print("Task not found")
        else:
            print(json.dumps(task, indent=2))
    elif args.command == "plan":
        print(json.dumps(_task_executor(settings).plan_task(args.task_id), indent=2))
    elif args.command == "run":
        result = _dispatch_task(settings, args.task_id)
        print(json.dumps(result, indent=2))
    elif args.command == "resume":
        with connect(settings.database_path) as db:
            approved = db.execute(
                """SELECT 1 FROM approvals a JOIN task_steps s ON s.id=a.step_id
                   WHERE a.task_id=? AND a.status='approved'
                   AND s.plan_version=(SELECT MAX(plan_version) FROM task_steps WHERE task_id=?)
                   LIMIT 1""",
                (args.task_id, args.task_id),
            ).fetchone()
        if approved is None:
            raise ValueError("No approved action is waiting for this task")
        print(json.dumps(_dispatch_task(settings, args.task_id), indent=2))
    elif args.command == "cancel":
        print("Task cancelled" if _task_executor(settings).cancel_task(args.task_id)
              else "Task not found or already terminal")
    elif args.command == "approvals":
        manager = ApprovalManager(settings.database_path)
        if args.approval_action == "list":
            print(json.dumps(manager.list(), indent=2))
        elif args.approval_action == "show":
            request = manager.get(args.approval_id)
            if request is None:
                raise ValueError("Approval request not found")
            print(json.dumps(request, indent=2))
        elif args.approval_action == "approve":
            manager.approve(args.approval_id)
            print("Approval granted for this exact action. Run aarohi resume TASK_ID to continue.")
        elif args.approval_action == "reject":
            manager.reject(args.approval_id)
            print("Approval rejected; task marked failed.")
    elif args.command == "audit":
        if not 1 <= args.limit <= 1000:
            raise ValueError("--limit must be between 1 and 1000")
        query = "SELECT id,task_id,event,details,created_at FROM audit_events"
        parameters = ()
        if args.task_id:
            query += " WHERE task_id=?"
            parameters = (args.task_id,)
        query += " ORDER BY id DESC LIMIT ?"
        parameters += (args.limit,)
        with connect(settings.database_path) as db:
            events = [dict(row) for row in db.execute(query, parameters).fetchall()]
        print(json.dumps(events, indent=2))
    elif args.command == "tools":
        registry, _ = build_filesystem_registry(settings.workspace)
        registry.register(ToolSpec(
            "planning.capture_goal", "Capture a goal for later planning",
            Risk.READ, lambda goal: {"captured": True}, {"goal": str}, frozenset({"goal"}),
            capabilities=frozenset({"capture goal", "record request"}),
        ))
        print(json.dumps([
            {"name": tool.name, "description": tool.description, "risk": tool.risk.value,
             "arguments": {key: value.__name__ for key, value in tool.argument_types.items()},
             "argument_descriptions": dict(tool.argument_descriptions),
             "defaults": dict(tool.argument_defaults),
             "required": sorted(tool.required_arguments),
             "capabilities": sorted(tool.capabilities)}
            for tool in registry.list_tools()
        ], indent=2))
    elif args.command == "memory":
        _memory_command(args, MemoryStore(settings.database_path))
    elif args.command == "schedule":
        scheduler = Scheduler(settings.database_path)
        if args.schedule_action == "list":
            print(json.dumps(scheduler.list(include_disabled=True), indent=2))
        elif args.schedule_action == "add":
            run_at = datetime.fromisoformat(args.run_at)
            if run_at.tzinfo is None:
                raise ValueError("--run-at must include a timezone offset")
            payload = json.loads(args.payload)
            if not isinstance(payload, dict):
                raise ValueError("Schedule payload must be a JSON object")
            schedule_id = scheduler.add(
                args.handler, payload, run_at=run_at,
                interval_seconds=args.every_seconds,
            )
            print(f"Schedule created: {schedule_id}")
        elif args.schedule_action == "cancel":
            print("Schedule cancelled" if scheduler.cancel(args.schedule_id) else "Active schedule not found")
        elif args.schedule_action == "run-due":
            print(json.dumps({"enqueued_job_ids": scheduler.run_due()}, indent=2))
    elif args.command == "queue":
        queue = JobQueue(settings.database_path)
        if args.queue_action == "list":
            print(json.dumps(queue.list_jobs(), indent=2))
        elif args.queue_action == "enqueue":
            payload = json.loads(args.payload)
            if not isinstance(payload, dict):
                raise ValueError("Job payload must be a JSON object")
            job_id = queue.enqueue(
                args.handler, payload, task_id=args.task_id,
                idempotency_key=args.idempotency_key,
                max_attempts=args.max_attempts,
            )
            print(f"Job queued: {job_id}")
    elif args.command in ("wealthcodex", "wcx"):
        initialise(settings.database_path)
        from aarohi.skills.wealthcodex import (
            GoogleNewsRSSResearchProvider,
            MockScriptGenerationProvider,
            MockTopicResearchProvider,
            OllamaScriptGenerationProvider,
            TopicCategory,
            WealthCodeXService,
        )
        service = WealthCodeXService(settings.database_path)
        is_live = getattr(args, "live", False)
        provider = GoogleNewsRSSResearchProvider() if is_live else MockTopicResearchProvider()
        category = TopicCategory.from_str(args.category) if getattr(args, "category", None) else None

        if args.wcx_action == "discover":
            topics = service.discover_topics(provider=provider, category=category, limit=args.limit)
            result = {
                "data_mode": "live_research" if is_live else "mock_demo",
                "is_mock": not is_live,
                "provider": provider.name,
                "count": len(topics),
                "topics": [t.to_dict() for t in topics],
            }
            if not is_live:
                result["notice"] = "NOTICE: Non-live demo data. Blocked from production publishing."
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.wcx_action == "research":
            sources, claims = service.research_topic(args.topic_id, provider=provider, limit=args.limit)
            result = {
                "topic_id": args.topic_id,
                "data_mode": "live_research" if is_live else "mock_demo",
                "is_mock": not is_live,
                "sources": [s.to_dict() for s in sources],
                "claims": [c.to_dict() for c in claims],
            }
            if not is_live:
                result["notice"] = "NOTICE: Non-live demo data. Cannot independently establish real-world facts."
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.wcx_action == "script":
            script_gen = OllamaScriptGenerationProvider() if getattr(args, "ollama", False) else MockScriptGenerationProvider()
            script, checks = service.generate_script(args.topic_id, generator=script_gen)
            result = {
                "script": script.to_dict(),
                "quality_checks": [k.to_dict() for k in checks],
                "data_mode": "mock_demo" if script.is_mock else "live_research",
                "is_mock": script.is_mock,
                "production_eligible": (script.status.value == "approved" and not script.is_mock),
            }
            if script.is_mock:
                result["notice"] = "NOTICE: Demo script derived from mock fixture. Blocked from production rendering."
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.wcx_action == "inspect":
            package = service.inspect_content(args.content_id)
            print(json.dumps(package, indent=2, ensure_ascii=False))
        elif args.wcx_action == "daily":
            script_gen = OllamaScriptGenerationProvider() if getattr(args, "ollama", False) else MockScriptGenerationProvider()
            result = service.run_daily_pipeline(
                category=category,
                provider=provider,
                script_provider=script_gen,
                dry_run=args.dry_run,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run a CLI command with consistent, secret-aware error reporting."""
    try:
        return _run_command(argv)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except (ValueError, OSError, RuntimeError, json.JSONDecodeError) as exc:
        if logging.getLogger("aarohi").handlers:
            get_logger(__name__).exception(
                "CLI command failed", extra={"error_type": type(exc).__name__}
            )
        from aarohi.logging_config import redact_text
        print(f"Error: {redact_text(str(exc))}", file=sys.stderr)
        return 2


def _do_goal(settings, goal: str, *, execute: bool) -> dict:
    """Natural-language entry point: understand, discover, plan, preview and optionally run."""
    runtime = AgentRuntime(settings.database_path)
    context = runtime.build_context(goal)
    understanding = _goal_understander(settings).understand(goal, context)
    if understanding.requires_clarification:
        result = {
            "status": "needs_clarification",
            "understanding": understanding.to_dict(),
            "message": understanding.clarification_question,
        }
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return result

    executor = _task_executor(settings)
    matches = executor.registry.discover(goal)
    if not matches:
        result = {
            "status": "unsupported",
            "understanding": understanding.to_dict(),
            "tools": [],
            "message": "No registered non-destructive tool capability matches this goal.",
        }
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return result

    task_id = runtime.submit(goal)
    planned = executor.plan_task(task_id)
    if planned.get("unsupported"):
        result = {"task_id": task_id, **planned}
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return result
    plan = planned["plan"]
    if planned.get("used_fallback") and all(
        step["tool_name"] == "planning.capture_goal" for step in plan["steps"]
    ):
        executor.cancel_task(task_id)
        result = {
            "task_id": task_id,
            "status": "planner_unavailable",
            "message": "Aarohi could not produce a validated action plan. The task was cancelled safely.",
        }
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return result

    result = {
        "task_id": task_id,
        "status": "previewed",
        "understanding": understanding.to_dict(),
        "discovered_tools": planned.get("discovered_tools", []),
        "plan": plan,
        "execution_started": False,
    }
    if execute:
        execution = executor.run_task(task_id)
        while execution.get("status") == "waiting_approval":
            approval = execution["approval"]
            print("Sensitive action requires your approval:")
            print(json.dumps(approval, indent=2, ensure_ascii=False))
            try:
                confirmation = input("Type APPROVE to authorise this exact action: ").strip()
            except EOFError:
                confirmation = ""
            if confirmation != "APPROVE":
                break
            executor.approvals.approve(approval["approval_id"])
            execution = executor.run_task(task_id)
        result["execution"] = execution
        result["execution_started"] = True
        result["status"] = execution.get("status", "unknown")
    else:
        result["message"] = "Preview only. No tool was executed. Add --run to execute this plan."
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return result
