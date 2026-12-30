# Hybrid execution architecture

## First implementation slice

Aarohi uses a local control plane and an optional remote compute plane. The
initial workload router is deterministic and provider-neutral.

- Local-only: agent control, filesystem operations, memory, approvals, audit,
  task state and security policy.
- Remote candidates: voice synthesis, avatar rendering, video rendering and
  bulk research. These defer until remote execution is explicitly enabled and
  a worker is reachable.
- Complex reasoning can use a remote provider only after a separate explicit
  opt-in. There is no automatic cloud fallback.
- Resource pressure can defer optional local reasoning instead of exhausting
  the 16 GB laptop.
- The 60:40 target is a planning preference, not a fixed CPU/RAM quota.

## Safety boundary

The router only returns a location decision. It does not grant permissions,
send secrets, invoke tools or dispatch work. All execution must continue
through Aarohi's existing queue, registered handlers, approval manager and
verification path.

## Current limitations

This slice does not yet implement remote transport, worker authentication,
resource telemetry collection, cloud LLM adapters or automatic dispatch.
Those are separate milestones. Until then, remote decisions are descriptive
and heavy jobs remain deferred rather than falsely reported as completed.


## Remote broker implementation status

An optional FastAPI broker now connects the existing local SQLite queue to outbound workers. Per-worker HMAC keys and workload scopes are enforced; signed results are fenced by the current queue lease. Colab polls over HTTPS and runs only explicitly registered handlers. The broker binds to loopback and expects an independently managed TLS reverse proxy. Remote execution is disabled by default.

The transport/client code is implemented and locally integration-tested. Internet deployment, HTTPS endpoint/certificate, secret provisioning, real GPU worker session and media-specific handlers remain pending. See REMOTE_WORKER_PROTOCOL.md.
