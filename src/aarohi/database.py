"""SQLite connection management, versioned migrations and safe backup/restore."""
from __future__ import annotations

import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 12

_MIGRATION_1 = (
    """CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY, goal TEXT NOT NULL, status TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS task_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
        position INTEGER NOT NULL, description TEXT NOT NULL, status TEXT NOT NULL,
        FOREIGN KEY(task_id) REFERENCES tasks(id)
    )""",
    """CREATE TABLE IF NOT EXISTS task_context (
        task_id TEXT PRIMARY KEY, context_json TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, event TEXT NOT NULL,
        details TEXT NOT NULL, created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS memories (
        id TEXT PRIMARY KEY, content TEXT NOT NULL, category TEXT NOT NULL,
        scope TEXT NOT NULL, source TEXT NOT NULL,
        confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
        confirmed INTEGER NOT NULL CHECK(confirmed IN (0, 1)),
        status TEXT NOT NULL CHECK(status IN ('active', 'archived')),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_accessed_at TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_audit_task ON audit_events(task_id)",
    "CREATE INDEX IF NOT EXISTS idx_memories_scope_status ON memories(scope, status)",
    "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)",
)

_MIGRATION_2 = (
    "CREATE INDEX IF NOT EXISTS idx_task_steps_task_position ON task_steps(task_id, position)",
    "CREATE INDEX IF NOT EXISTS idx_task_context_created ON task_context(created_at)",
)

_MIGRATION_3 = (
    """CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, task_id TEXT, handler TEXT NOT NULL,
        payload_json TEXT NOT NULL, status TEXT NOT NULL
            CHECK(status IN ('queued', 'running', 'succeeded', 'failed')),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts >= 0),
        max_attempts INTEGER NOT NULL CHECK(max_attempts >= 1),
        available_at TEXT NOT NULL, lease_owner TEXT, lease_token TEXT,
        lease_expires_at TEXT, idempotency_key TEXT NOT NULL UNIQUE,
        last_error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        FOREIGN KEY(task_id) REFERENCES tasks(id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_jobs_ready ON jobs(status, available_at, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_lease ON jobs(status, lease_expires_at)",
)


_MIGRATION_4 = (
    """CREATE TABLE IF NOT EXISTS schedules (
        id TEXT PRIMARY KEY, handler TEXT NOT NULL, payload_json TEXT NOT NULL,
        run_at TEXT NOT NULL, interval_seconds INTEGER,
        enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        CHECK(interval_seconds IS NULL OR interval_seconds >= 1)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_schedules_due ON schedules(enabled, run_at)",
)


_MIGRATION_5 = (
    """CREATE TRIGGER IF NOT EXISTS trg_tasks_status_insert
    BEFORE INSERT ON tasks
    WHEN NEW.status NOT IN ('planned', 'planning', 'ready', 'running',
        'waiting_approval', 'completed', 'failed', 'cancelled')
    BEGIN SELECT RAISE(ABORT, 'invalid task status'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_tasks_status_update
    BEFORE UPDATE OF status ON tasks
    WHEN NEW.status <> OLD.status AND NOT (
        (OLD.status = 'planned' AND NEW.status IN ('planning', 'cancelled')) OR
        (OLD.status = 'planning' AND NEW.status IN ('ready', 'failed', 'cancelled')) OR
        (OLD.status = 'ready' AND NEW.status IN ('running', 'cancelled')) OR
        (OLD.status = 'running' AND NEW.status IN
            ('waiting_approval', 'completed', 'failed', 'cancelled')) OR
        (OLD.status = 'waiting_approval' AND NEW.status IN
            ('running', 'failed', 'cancelled')) OR
        (OLD.status = 'failed' AND NEW.status = 'planning')
    )
    BEGIN SELECT RAISE(ABORT, 'invalid task status transition'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_task_steps_status_insert
    BEFORE INSERT ON task_steps
    WHEN NEW.status NOT IN ('pending', 'ready', 'running', 'waiting_approval',
        'completed', 'failed', 'cancelled')
    BEGIN SELECT RAISE(ABORT, 'invalid task step status'); END""",
    """CREATE TRIGGER IF NOT EXISTS trg_task_steps_status_update
    BEFORE UPDATE OF status ON task_steps
    WHEN NEW.status <> OLD.status AND NOT (
        (OLD.status = 'pending' AND NEW.status IN ('ready', 'cancelled')) OR
        (OLD.status = 'ready' AND NEW.status IN ('running', 'cancelled')) OR
        (OLD.status = 'running' AND NEW.status IN
            ('waiting_approval', 'completed', 'failed', 'cancelled')) OR
        (OLD.status = 'waiting_approval' AND NEW.status IN
            ('running', 'failed', 'cancelled')) OR
        (OLD.status = 'failed' AND NEW.status = 'ready')
    )
    BEGIN SELECT RAISE(ABORT, 'invalid task step status transition'); END""",
)

_MIGRATION_6 = (
    "ALTER TABLE task_steps ADD COLUMN plan_version INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE task_steps ADD COLUMN step_key TEXT",
    "ALTER TABLE task_steps ADD COLUMN tool_name TEXT",
    "ALTER TABLE task_steps ADD COLUMN arguments_json TEXT NOT NULL DEFAULT '{}'",
    "ALTER TABLE task_steps ADD COLUMN expected_result TEXT",
    "ALTER TABLE task_steps ADD COLUMN risk TEXT",
    "ALTER TABLE task_steps ADD COLUMN result_json TEXT",
    "ALTER TABLE task_steps ADD COLUMN checkpoint_json TEXT",
    "ALTER TABLE task_steps ADD COLUMN verification_json TEXT",
    "ALTER TABLE task_steps ADD COLUMN started_at TEXT",
    "ALTER TABLE task_steps ADD COLUMN completed_at TEXT",
    "ALTER TABLE task_steps ADD COLUMN error_text TEXT",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_task_steps_task_key ON task_steps(task_id, plan_version, step_key)",
    """CREATE TABLE IF NOT EXISTS approvals (
        id TEXT PRIMARY KEY, task_id TEXT NOT NULL, step_id INTEGER NOT NULL,
        tool_name TEXT NOT NULL, arguments_json TEXT NOT NULL, risk TEXT NOT NULL,
        action_digest TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN
            ('pending','approved','rejected','consumed','expired','invalidated')),
        created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        decided_at TEXT, consumed_at TEXT,
        FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
        FOREIGN KEY(step_id) REFERENCES task_steps(id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS idx_approvals_pending ON approvals(status, expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_approvals_task ON approvals(task_id, created_at)",
    """CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_one_active_agent_task
       ON jobs(task_id) WHERE handler='agent.execute_task'
       AND status IN ('queued','running')""",
)

_MIGRATION_7 = (
    """CREATE TABLE IF NOT EXISTS wcx_topics (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        category TEXT NOT NULL CHECK(category IN ('gaming', 'ai_tech', 'business')),
        source_url TEXT,
        published_at TEXT,
        discovered_at TEXT NOT NULL,
        relevance_score REAL NOT NULL DEFAULT 1.0,
        freshness_score REAL NOT NULL DEFAULT 1.0,
        dedup_hash TEXT NOT NULL UNIQUE,
        is_mock INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'discovered'
            CHECK(status IN ('discovered', 'selected', 'researched', 'scripted', 'archived', 'rejected')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_wcx_topics_cat_status ON wcx_topics(category, status)",
    "CREATE INDEX IF NOT EXISTS idx_wcx_topics_created ON wcx_topics(created_at)",
    """CREATE TABLE IF NOT EXISTS wcx_sources (
        id TEXT PRIMARY KEY,
        topic_id TEXT NOT NULL,
        title TEXT NOT NULL,
        url TEXT NOT NULL,
        publisher TEXT NOT NULL,
        published_at TEXT,
        retrieved_at TEXT NOT NULL,
        content_snippet TEXT,
        credibility_score REAL NOT NULL DEFAULT 1.0,
        is_mock INTEGER NOT NULL DEFAULT 0,
        evidence_level TEXT NOT NULL DEFAULT 'snippet',
        created_at TEXT NOT NULL,
        FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
        UNIQUE(topic_id, url)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_wcx_sources_topic ON wcx_sources(topic_id)",
    """CREATE TABLE IF NOT EXISTS wcx_claims (
        id TEXT PRIMARY KEY,
        topic_id TEXT NOT NULL,
        source_id TEXT,
        origin_source_id TEXT,
        claim_text TEXT NOT NULL,
        claim_type TEXT NOT NULL DEFAULT 'fact'
            CHECK(claim_type IN ('fact', 'statistic', 'estimate', 'opinion', 'uncertain')),
        verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED'
            CHECK(verification_status IN ('VERIFIED', 'PARTIALLY_VERIFIED', 'UNVERIFIED', 'CONFLICTING')),
        confidence REAL NOT NULL DEFAULT 0.0 CHECK(confidence >= 0.0 AND confidence <= 1.0),
        evidence_text TEXT,
        conflict_notes TEXT,
        is_mock INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
        FOREIGN KEY(source_id) REFERENCES wcx_sources(id) ON DELETE SET NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_wcx_claims_topic_status ON wcx_claims(topic_id, verification_status)",
    """CREATE TABLE IF NOT EXISTS wcx_scripts (
        id TEXT PRIMARY KEY,
        topic_id TEXT NOT NULL,
        version INTEGER NOT NULL DEFAULT 1,
        hook TEXT NOT NULL,
        setup TEXT NOT NULL,
        core_insight TEXT NOT NULL,
        takeaway TEXT NOT NULL,
        call_to_action TEXT NOT NULL,
        full_text TEXT NOT NULL,
        word_count INTEGER NOT NULL,
        estimated_duration_sec REAL NOT NULL,
        language TEXT NOT NULL DEFAULT 'hinglish_roman',
        is_mock INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'draft'
            CHECK(status IN ('draft', 'approved', 'demo_approved', 'quarantined')),
        quarantine_reasons_json TEXT NOT NULL DEFAULT '[]',
        claim_mappings_json TEXT NOT NULL DEFAULT '[]',
        assertions_json TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
        UNIQUE(topic_id, version)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_wcx_scripts_topic_status ON wcx_scripts(topic_id, status)",
    """CREATE TABLE IF NOT EXISTS wcx_quality_checks (
        id TEXT PRIMARY KEY,
        script_id TEXT NOT NULL,
        check_name TEXT NOT NULL,
        passed INTEGER NOT NULL CHECK(passed IN (0, 1)),
        severity TEXT NOT NULL CHECK(severity IN ('critical', 'warning', 'info')),
        details_json TEXT NOT NULL DEFAULT '{}',
        checked_at TEXT NOT NULL,
        FOREIGN KEY(script_id) REFERENCES wcx_scripts(id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS idx_wcx_quality_checks_script ON wcx_quality_checks(script_id)",
)

_MIGRATION_8 = (
    "ALTER TABLE wcx_topics ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE wcx_sources ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE wcx_sources ADD COLUMN evidence_level TEXT NOT NULL DEFAULT 'snippet'",
    "ALTER TABLE wcx_claims ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE wcx_scripts ADD COLUMN is_mock INTEGER NOT NULL DEFAULT 0",
)

_MIGRATION_9 = (
    "ALTER TABLE wcx_claims ADD COLUMN origin_source_id TEXT",
)

_MIGRATION_10 = (
    "ALTER TABLE wcx_scripts ADD COLUMN claim_mappings_json TEXT NOT NULL DEFAULT '[]'",
)

_MIGRATION_11 = (
    "ALTER TABLE wcx_scripts ADD COLUMN assertions_json TEXT NOT NULL DEFAULT '[]'",
    """CREATE TABLE IF NOT EXISTS wcx_script_assertions (
        id TEXT PRIMARY KEY,
        script_id TEXT NOT NULL,
        section TEXT NOT NULL,
        assertion_text TEXT NOT NULL,
        assertion_type TEXT NOT NULL DEFAULT 'factual'
            CHECK(assertion_type IN ('factual', 'opinion', 'analysis', 'speculation', 'presentation')),
        claim_ids_json TEXT NOT NULL DEFAULT '[]',
        source_ids_json TEXT NOT NULL DEFAULT '[]',
        evidence_passages_json TEXT NOT NULL DEFAULT '[]',
        verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED'
            CHECK(verification_status IN ('VERIFIED', 'PARTIALLY_VERIFIED', 'UNVERIFIED', 'CONFLICTING', 'HUMAN_REVIEW_REQUIRED')),
        review_status TEXT NOT NULL DEFAULT 'needs_review'
            CHECK(review_status IN ('approved', 'needs_review', 'quarantined')),
        unsupported_reasons_json TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        FOREIGN KEY(script_id) REFERENCES wcx_scripts(id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS idx_wcx_assertions_script ON wcx_script_assertions(script_id)",
    "CREATE INDEX IF NOT EXISTS idx_wcx_assertions_status ON wcx_script_assertions(verification_status, review_status)",
)


class _ClosingConnection(sqlite3.Connection):
    """SQLite connection that commits/rolls back AND closes its handle on context exit."""

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        try:
            return bool(super().__exit__(exc_type, exc_val, exc_tb))
        finally:
            self.close()


def connect(path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and bounded lock waiting."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(target), timeout=10.0, factory=_ClosingConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 10000")
    return db


@contextmanager
def transaction(path: str | Path) -> Iterator[sqlite3.Connection]:
    """Run a group of statements atomically, rolling back on every failure."""
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _apply_migration(db: sqlite3.Connection, statements: tuple[str, ...], version: int) -> None:
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in statements:
            db.execute(statement)
        db.execute(f"PRAGMA user_version = {version}")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _apply_migration_6(db: sqlite3.Connection) -> None:
    """Apply v6 additively; tolerate columns already present in a manually repaired DB."""
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in _MIGRATION_6:
            if statement.startswith("ALTER TABLE "):
                _, _, table, _, _, column, *_ = statement.split()
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if column in existing:
                    continue
            db.execute(statement)
        db.execute("PRAGMA user_version = 6")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _upgrade_wcx_scripts_check_constraint(db: sqlite3.Connection) -> None:
    """Ensure wcx_scripts table constraint includes 'demo_approved' without losing data."""
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='wcx_scripts'").fetchone()
    if row and "demo_approved" not in row[0]:
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("""CREATE TABLE wcx_scripts_v8 (
            id TEXT PRIMARY KEY,
            topic_id TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            hook TEXT NOT NULL,
            setup TEXT NOT NULL,
            core_insight TEXT NOT NULL,
            takeaway TEXT NOT NULL,
            call_to_action TEXT NOT NULL,
            full_text TEXT NOT NULL,
            word_count INTEGER NOT NULL,
            estimated_duration_sec REAL NOT NULL,
            language TEXT NOT NULL DEFAULT 'hinglish_roman',
            is_mock INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK(status IN ('draft', 'approved', 'demo_approved', 'quarantined')),
            quarantine_reasons_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
            UNIQUE(topic_id, version)
        )""")
        table_cols = {r["name"] for r in db.execute("PRAGMA table_info(wcx_scripts)")}
        mock_expr = "is_mock" if "is_mock" in table_cols else "0"
        db.execute(f"""INSERT INTO wcx_scripts_v8 (
            id, topic_id, version, hook, setup, core_insight, takeaway,
            call_to_action, full_text, word_count, estimated_duration_sec,
            language, is_mock, status, quarantine_reasons_json, created_at, updated_at
        ) SELECT
            id, topic_id, version, hook, setup, core_insight, takeaway,
            call_to_action, full_text, word_count, estimated_duration_sec,
            language, {mock_expr}, status, quarantine_reasons_json, created_at, updated_at
        FROM wcx_scripts""")
        db.execute("DROP TABLE wcx_scripts")
        db.execute("ALTER TABLE wcx_scripts_v8 RENAME TO wcx_scripts")
        db.execute("CREATE INDEX IF NOT EXISTS idx_wcx_scripts_topic_status ON wcx_scripts(topic_id, status)")
        db.execute("PRAGMA foreign_keys = ON")


def _backfill_historical_mock_tags(db: sqlite3.Connection) -> None:
    """Safely backfill is_mock=1 without weakening quarantined or non-approved script statuses."""
    db.execute(
        "UPDATE wcx_topics SET is_mock = 1 "
        "WHERE (id LIKE 'mock-%' OR source_url LIKE '%example.com%') AND is_mock != 1"
    )
    db.execute(
        "UPDATE wcx_sources SET is_mock = 1, evidence_level = 'mock_fixture' "
        "WHERE (id LIKE 'src-mock-%' OR url LIKE '%example.com%') "
        "AND (is_mock != 1 OR evidence_level != 'mock_fixture')"
    )
    db.execute(
        "UPDATE wcx_claims SET is_mock = 1 "
        "WHERE (topic_id LIKE 'mock-%' OR evidence_text LIKE '%[DEMO%') AND is_mock != 1"
    )
    db.execute(
        "UPDATE wcx_scripts SET is_mock = 1 "
        "WHERE topic_id LIKE 'mock-%' AND is_mock != 1"
    )
    # Only historical v7 mock scripts still marked production 'approved' are downgraded to 'demo_approved'.
    # Never overwrite 'quarantined', 'draft', or existing 'demo_approved'.
    db.execute(
        "UPDATE wcx_scripts SET status = 'demo_approved' "
        "WHERE topic_id LIKE 'mock-%' AND status = 'approved'"
    )


def _apply_migration_8(db: sqlite3.Connection) -> None:
    """Apply v8 additively; tolerate columns already present."""
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in _MIGRATION_8:
            if statement.startswith("ALTER TABLE "):
                _, _, table, _, _, column, *_ = statement.split()
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if column in existing:
                    continue
            db.execute(statement)
        _upgrade_wcx_scripts_check_constraint(db)
        _backfill_historical_mock_tags(db)
        db.execute("PRAGMA user_version = 8")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _apply_migration_9(db: sqlite3.Connection) -> None:
    """Apply v9: add origin_source_id to wcx_claims to prevent circular self-verification."""
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in _MIGRATION_9:
            if statement.startswith("ALTER TABLE "):
                _, _, table, _, _, column, *_ = statement.split()
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if column in existing:
                    continue
            db.execute(statement)
        db.execute("PRAGMA user_version = 9")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _apply_migration_10(db: sqlite3.Connection) -> None:
    """Apply v10: add claim_mappings_json to wcx_scripts for script-wide factual grounding."""
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in _MIGRATION_10:
            if statement.startswith("ALTER TABLE "):
                _, _, table, _, _, column, *_ = statement.split()
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if column in existing:
                    continue
            db.execute(statement)
        db.execute("PRAGMA user_version = 10")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _apply_migration_11(db: sqlite3.Connection) -> None:
    """Apply v11: add assertions_json and wcx_script_assertions table for assertion-level grounding."""
    db.execute("BEGIN IMMEDIATE")
    try:
        for statement in _MIGRATION_11:
            if statement.startswith("ALTER TABLE "):
                _, _, table, _, _, column, *_ = statement.split()
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if column in existing:
                    continue
            db.execute(statement)
        db.execute("PRAGMA user_version = 11")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _apply_migration_12(db: sqlite3.Connection) -> None:
    """Apply v12 additively: add wcx_sources.final_url and tighten valid status/level CHECK constraints."""
    src_row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='wcx_sources'"
    ).fetchone()
    src_cols = {row["name"] for row in db.execute("PRAGMA table_info(wcx_sources)")}
    need_sources_upgrade = (
        src_row is not None
        and (
            "final_url" not in src_cols
            or "CHECK(evidence_level" not in (src_row["sql"] or "")
            or "CHECK(is_mock" not in (src_row["sql"] or "")
        )
    )

    clm_row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='wcx_claims'"
    ).fetchone()
    need_claims_upgrade = (
        clm_row is not None
        and "HUMAN_REVIEW_REQUIRED" not in (clm_row["sql"] or "")
    )

    # SQLite only honors PRAGMA foreign_keys changes outside an active transaction.
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            if need_sources_upgrade:
                final_url_expr = "final_url" if "final_url" in src_cols else "NULL"
                mock_expr = "CASE WHEN is_mock != 0 THEN 1 ELSE 0 END" if "is_mock" in src_cols else "0"
                ev_expr = (
                    """CASE LOWER(TRIM(COALESCE(evidence_level, '')))
                        WHEN 'mock_fixture' THEN 'mock_fixture'
                        WHEN 'rss_snippet' THEN 'rss_snippet'
                        WHEN 'article' THEN 'article'
                        WHEN 'primary_source' THEN 'primary_source'
                        ELSE 'rss_snippet'
                    END"""
                    if "evidence_level" in src_cols
                    else "'rss_snippet'"
                )
                db.execute("""CREATE TABLE wcx_sources_v12 (
                    id TEXT PRIMARY KEY,
                    topic_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    final_url TEXT,
                    publisher TEXT NOT NULL,
                    published_at TEXT,
                    retrieved_at TEXT NOT NULL,
                    content_snippet TEXT,
                    credibility_score REAL NOT NULL DEFAULT 1.0,
                    is_mock INTEGER NOT NULL DEFAULT 0 CHECK(is_mock IN (0, 1)),
                    evidence_level TEXT NOT NULL DEFAULT 'rss_snippet'
                        CHECK(evidence_level IN ('mock_fixture', 'rss_snippet', 'article', 'primary_source')),
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
                    UNIQUE(topic_id, url)
                )""")
                db.execute(f"""INSERT INTO wcx_sources_v12 (
                    id, topic_id, title, url, final_url, publisher, published_at,
                    retrieved_at, content_snippet, credibility_score, is_mock, evidence_level, created_at
                ) SELECT
                    id, topic_id, title, url, {final_url_expr}, publisher, published_at,
                    retrieved_at, content_snippet, credibility_score, {mock_expr}, {ev_expr}, created_at
                FROM wcx_sources""")
                db.execute("DROP TABLE wcx_sources")
                db.execute("ALTER TABLE wcx_sources_v12 RENAME TO wcx_sources")
                db.execute("CREATE INDEX IF NOT EXISTS idx_wcx_sources_topic ON wcx_sources(topic_id)")

            if need_claims_upgrade:
                clm_cols = {row["name"] for row in db.execute("PRAGMA table_info(wcx_claims)")}
                origin_expr = "origin_source_id" if "origin_source_id" in clm_cols else "NULL"
                mock_expr = "CASE WHEN is_mock != 0 THEN 1 ELSE 0 END" if "is_mock" in clm_cols else "0"
                db.execute("""CREATE TABLE wcx_claims_v12 (
                    id TEXT PRIMARY KEY,
                    topic_id TEXT NOT NULL,
                    source_id TEXT,
                    origin_source_id TEXT,
                    claim_text TEXT NOT NULL,
                    claim_type TEXT NOT NULL DEFAULT 'fact'
                        CHECK(claim_type IN ('fact', 'statistic', 'estimate', 'opinion', 'uncertain')),
                    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED'
                        CHECK(verification_status IN ('VERIFIED', 'PARTIALLY_VERIFIED', 'UNVERIFIED', 'CONFLICTING', 'HUMAN_REVIEW_REQUIRED')),
                    confidence REAL NOT NULL DEFAULT 0.0 CHECK(confidence >= 0.0 AND confidence <= 1.0),
                    evidence_text TEXT,
                    conflict_notes TEXT,
                    is_mock INTEGER NOT NULL DEFAULT 0 CHECK(is_mock IN (0, 1)),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(topic_id) REFERENCES wcx_topics(id) ON DELETE CASCADE,
                    FOREIGN KEY(source_id) REFERENCES wcx_sources(id) ON DELETE SET NULL
                )""")
                db.execute(f"""INSERT INTO wcx_claims_v12 (
                    id, topic_id, source_id, origin_source_id, claim_text, claim_type,
                    verification_status, confidence, evidence_text, conflict_notes, is_mock,
                    created_at, updated_at
                ) SELECT
                    id, topic_id, source_id, {origin_expr}, claim_text,
                    CASE LOWER(TRIM(COALESCE(claim_type, 'fact')))
                        WHEN 'fact' THEN 'fact'
                        WHEN 'statistic' THEN 'statistic'
                        WHEN 'estimate' THEN 'estimate'
                        WHEN 'opinion' THEN 'opinion'
                        ELSE 'uncertain'
                    END,
                    CASE UPPER(TRIM(COALESCE(verification_status, 'UNVERIFIED')))
                        WHEN 'VERIFIED' THEN 'VERIFIED'
                        WHEN 'PARTIALLY_VERIFIED' THEN 'PARTIALLY_VERIFIED'
                        WHEN 'CONFLICTING' THEN 'CONFLICTING'
                        WHEN 'HUMAN_REVIEW_REQUIRED' THEN 'HUMAN_REVIEW_REQUIRED'
                        ELSE 'UNVERIFIED'
                    END,
                    confidence, evidence_text, conflict_notes, {mock_expr},
                    created_at, updated_at
                FROM wcx_claims""")
                db.execute("DROP TABLE wcx_claims")
                db.execute("ALTER TABLE wcx_claims_v12 RENAME TO wcx_claims")
                db.execute("CREATE INDEX IF NOT EXISTS idx_wcx_claims_topic_status ON wcx_claims(topic_id, verification_status)")

            db.execute("PRAGMA user_version = 12")
            db.commit()
        except BaseException:
            db.rollback()
            raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")

    fk_errors = db.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        raise sqlite3.IntegrityError(f"Foreign key integrity failed after v12 migration: {fk_errors}")


def initialise(path: str | Path) -> None:
    """Create or upgrade the database without discarding existing records."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with connect(target) as db:
        version = int(db.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {version} is newer than supported version {SCHEMA_VERSION}"
            )
        if version < 1:
            _apply_migration(db, _MIGRATION_1, 1)
            version = 1
        if version < 2:
            _apply_migration(db, _MIGRATION_2, 2)
            version = 2
        if version < 3:
            _apply_migration(db, _MIGRATION_3, 3)
            version = 3
        if version < 4:
            _apply_migration(db, _MIGRATION_4, 4)
            version = 4
        if version < 5:
            _apply_migration(db, _MIGRATION_5, 5)
            version = 5
        if version < 6:
            _apply_migration_6(db)
            version = 6
        if version < 7:
            _apply_migration(db, _MIGRATION_7, 7)
            version = 7
        if version < 8:
            _apply_migration_8(db)
            version = 8
        else:
            _upgrade_wcx_scripts_check_constraint(db)
            _backfill_historical_mock_tags(db)
            db.commit()
        if version < 9:
            _apply_migration_9(db)
            version = 9
        if version < 10:
            _apply_migration_10(db)
            version = 10
        if version < 11:
            _apply_migration_11(db)
            version = 11
        if version < 12:
            _apply_migration_12(db)
            version = 12


def check_database(path: str | Path) -> dict[str, object]:
    """Return SQLite integrity, foreign-key and schema-version diagnostics."""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(target)
    with connect(target) as db:
        integrity_rows = [row[0] for row in db.execute("PRAGMA quick_check")]
        foreign_key_errors = [
            tuple(row) for row in db.execute("PRAGMA foreign_key_check")
        ]
        version = int(db.execute("PRAGMA user_version").fetchone()[0])
    return {
        "path": str(target.resolve()),
        "schema_version": version,
        "supported_schema_version": SCHEMA_VERSION,
        "integrity": "ok" if integrity_rows == ["ok"] else integrity_rows,
        "foreign_key_errors": foreign_key_errors,
        "healthy": integrity_rows == ["ok"] and not foreign_key_errors
        and version <= SCHEMA_VERSION,
    }


def _validated_source(path: str | Path) -> Path:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    result = check_database(source)
    if not result["healthy"]:
        raise sqlite3.DatabaseError(f"Database failed integrity checks: {result}")
    return source


def _copy_database(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    source_db = sqlite3.connect(str(source), timeout=10.0)
    destination_db = sqlite3.connect(str(temporary), timeout=10.0)
    try:
        source_db.backup(destination_db, pages=256)
        result = destination_db.execute("PRAGMA quick_check").fetchone()[0]
        if result != "ok":
            raise sqlite3.DatabaseError(f"Backup integrity check failed: {result}")
        destination_db.commit()
        destination_db.close()
        destination_db = None
        os.replace(temporary, destination)
    finally:
        if destination_db is not None:
            destination_db.close()
        source_db.close()
        if temporary.exists():
            temporary.unlink()


def backup_database(source_path: str | Path, backup_path: str | Path, *, overwrite: bool = False) -> Path:
    """Create a consistent SQLite backup through SQLite's online backup API."""
    source = _validated_source(source_path)
    destination = Path(backup_path).expanduser().resolve()
    if source == destination:
        raise ValueError("Backup destination must differ from the source database")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    _copy_database(source, destination)
    return destination


def restore_database(
    backup_path: str | Path, database_path: str | Path, *, overwrite: bool = False,
) -> Path:
    """Restore a validated backup; replacing an existing DB requires explicit consent."""
    source = _validated_source(backup_path)
    destination = Path(database_path).expanduser().resolve()
    if source == destination:
        raise ValueError("Restore source and destination must differ")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    if not destination.exists():
        _copy_database(source, destination)
        return destination

    # SQLite's backup API replaces the destination transactionally. This also
    # avoids Windows rename failures when SQLite has recently held the file open.
    source_db: sqlite3.Connection | None = None
    destination_db: sqlite3.Connection | None = None
    try:
        source_db = sqlite3.connect(str(source), timeout=10.0)
        destination_db = sqlite3.connect(str(destination), timeout=10.0)
        source_db.backup(destination_db, pages=256)
        result = destination_db.execute("PRAGMA quick_check").fetchone()[0]
        if result != "ok":
            raise sqlite3.DatabaseError(f"Restored database integrity check failed: {result}")
        destination_db.commit()
    finally:
        if destination_db is not None:
            destination_db.close()
        if source_db is not None:
            source_db.close()
    return destination
