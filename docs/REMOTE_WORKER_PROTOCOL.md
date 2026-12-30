# Remote worker protocol — milestone 2

## Implemented foundation
- Per-worker HMAC-SHA256 authentication; keys are independent and at least 256 bits.
- Signed canonical JSON packets, constant-time signature comparison, timestamp skew checks and in-process nonce replay rejection.
- Allow-listed workload kinds only; no shell/command execution.
- Job expiry, idempotency identity, 256 KiB packet limit and bounded JSON payload depth.
- Secret-like payload field names are rejected. Credentials must never be embedded in job payloads.
- Result packets are signed and bound to both job ID and idempotency key.

## Important deployment boundary
This is a protocol/authentication core, **not a networked GPU worker**. The replay cache is process-local and resets on restart; it is suitable for tests/local integration only. Before internet deployment, persist nonces atomically, use HTTPS with certificate validation (or mutually authenticated TLS), rotate keys, enforce worker workload scopes, rate-limit requests, and store result artifacts in a controlled object store. Never expose this protocol over plain HTTP.

The local queue remains the source of truth for retries and idempotency. Remote execution must not bypass approvals, verification or audit. A worker must be isolated from the laptop filesystem and must not receive credentials or unrestricted tools.

## Not yet enabled
No endpoint, cloud account, GPU runtime, automatic dispatcher, unattended recovery loop or telemetry collector is configured. Remote execution remains disabled by default. Actual GPU connection requires an explicitly approved worker host/endpoint and deployment credentials.


Worker identities may be restricted to explicit workload kinds. A worker that is authenticated but not authorised for a particular kind must reject that job.


## Colab target and current readiness

The first remote GPU target is Google Colab. The initial integration uses an outbound-polling design: a temporary Colab runtime will request only explicitly assigned jobs from an authenticated broker; the laptop must not expose an unauthenticated inbound port. Colab disconnects are expected and must leave the local queue authoritative.

### Added in this slice
- `SQLiteNonceStore`: atomic persistent replay protection across broker process restarts, using a local SQLite file and WAL. Configure `WorkerAuthenticator(nonce_store=...)` on the broker. Do not place the database on a network filesystem.
- `resource_monitor.py`: best-effort available/total RAM and CPU sampling using psutil when already available, with a Windows memory API fallback. Unknown telemetry remains unknown; no extra runtime dependency is required.
- `notebooks/Aarohi_Colab_GPU_Preflight.ipynb`: safe Colab GPU/RAM preflight. It does not authenticate, fetch jobs, or execute work.

### Still required before Colab can connect
- HTTPS broker service and outbound worker polling/result endpoints.
- Worker-side packet verification and key provisioning through Colab Secrets (never notebook source or Git).
- Explicit job enqueue/dispatch bridge from the local SQLite queue, worker lease/heartbeat and result reconciliation.
- A selected real workload handler (voice/avatar/video model and dependencies), GPU smoke test, artifact transfer and provenance checks.
- Recovery/idempotency integration and operational monitoring.

Remote execution remains disabled. No Colab account/session was opened, no notebook was run, no credentials were created, and no network tunnel or cloud service was configured. Colab is an ephemeral execution target, not a persistent always-on server.


## HTTPS broker and Colab client ? implementation slice

- src/aarohi/remote_broker.py exposes /health, authenticated /v1/poll and /v1/result endpoints. FastAPI is an optional remote extra; aarohi-broker runs the service on loopback only.
- HTTPS is mandatory for non-local requests. Put the loopback service behind a TLS-terminating reverse proxy with valid certificates; do not expose Uvicorn directly.
- Broker uses the existing SQLite queue as source of truth. It atomically claims only handlers mapped to the authenticated worker's configured workload scope. The worker never receives the internal queue lease token.
- Results are authenticated, bound to job ID/idempotency key, and accepted only while that worker still owns the live lease. Authenticated /v1/heartbeat renews long-running leases only for the current worker owner. Expired leases can be reclaimed; stale results cannot complete a replacement lease.
- Broker nonce replay protection is persistent through SQLiteNonceStore at <AAROHI_HOME>/storage/remote_nonces.db.
- src/aarohi/remote_client.py is an outbound HTTPS polling client. It verifies signed job packets, executes only locally registered handlers, signs results and uses certificate validation by default. Network interruption leaves the lease to expire and be reclaimed.
- enqueue_remote_workload() accepts only the four mapped workload kinds. Callers must complete normal approval/policy checks before enqueueing.
- AAROHI_REMOTE_EXECUTION_ENABLED must be explicitly set to true; broker factory defaults to disabled. Worker keys/scopes are read from AAROHI_REMOTE_WORKERS as JSON with base64 32-byte-or-longer per-worker keys. Never commit this variable or place it in notebook source.
- Install with pip install -e ".[remote]"; run aarohi-broker only behind a TLS reverse proxy. Use Colab Secrets for broker URL, worker ID and base64 key.

## GPU smoke test

notebooks/Aarohi_Colab_GPU_Smoke_Test.ipynb checks CUDA availability, GPU model/VRAM and performs a bounded 2048x2048 CUDA matrix multiplication. It does not connect to the broker or enable remote jobs. Select a GPU runtime in Colab before running it. The notebook has not yet been executed in a live Colab session.

## Deployment status / limitations

The code and local integration tests are implemented, but there is no publicly reachable HTTPS endpoint, TLS certificate/reverse proxy, provisioned worker secret, Colab session, selected GPU media handler or artifact object store. Therefore this is not yet an internet-deployed remote worker. Remote execution remains disabled in the project and no remote job can be processed until the deployment checklist is completed. Colab disconnect recovery relies on queue lease expiry and at-least-once retry; handlers must be idempotent.


## Live Colab GPU smoke-test result (2026-11-21)

The previously pending CUDA smoke test has now been run in the user's authenticated Colab runtime:

- Python 3.13.16; PyTorch 2.14.1+cu130.
- CUDA available: true.
- GPU: NVIDIA Tesla T4; reported VRAM: 14.56 GiB.
- 2048x2048 CUDA matrix multiplication: 0.109 s; smoke test PASS.
- Remote execution enabled: false; broker connected: false.

This validates GPU allocation and CUDA only. It does not validate Veena, avatar rendering, video rendering, broker connectivity or remote job execution. The next model-level test is notebooks/Aarohi_Veena_T4_Benchmark.ipynb; see docs/VEENA_T4_BENCHMARK.md.
