# NotifyHub — Personal Developer Webhook Router & Toast Alert System

A self-hosted, single-container webhook ingestion engine, alert history reader, and native Windows Toast notification dispatcher designed for solo developers. Built with **Python (FastAPI)** + **TypeScript** for rapid MVP development, with a strict API and database contract ready for a future **Rust (`Axum`)** port.

---

## 1. Architecture Overview

* **Scope:** Focused strictly on developer webhooks, build/infra alerts, and native Windows Toasts (leaving notes and tasks to Obsidian, Notion, or dedicated TODO apps).
* **Backend & Web Reader (`notify-hub` Container):** Packaged inside a **single multi-stage container** and wired into your existing `shared-infra-net` Docker bridge network alongside Postgres and Redis.
* **Windows Host Client:** A lightweight (~15MB RAM) headless Python background script running on Windows startup. It maintains a persistent WebSocket connection (`ws://127.0.0.1:8080/ws`) to the container and dispatches native Windows 10/11 Toast notifications.
* **Desktop Reader Shortcut:** The TypeScript web reader is served directly by FastAPI at `http://127.0.0.1:8080` and installed via Edge or Chrome (`Apps -> Install this site as an app`) as a standalone desktop window.

```text
[Docker Containers / Scripts / CI]
               │
               ▼  POST /webhook/{source}
┌──────────────────────────────────────────────┐
│  notify-hub (Single Multi-Stage Container)   │
│  ├── FastAPI Backend + WebSocket Broker      │
│  └── Static TypeScript Reader UI (dist/)     │
└──────┬───────────────────────────────┬───────┘
       │ Persistence (JSONB)           │ Pub/Sub & Dedup
       ▼                               ▼
┌─────────────┐                 ┌─────────────┐
│  Postgres   │                 │    Redis    │
│ (notify_hub)│                 │   (DB /1)   │
└─────────────┘                 └──────┬──────┘
                                       │ WS /ws
                                       ▼
                        ┌─────────────────────────────┐
                        │ Windows Host Toast Listener │
                        │  ├── Normal Windows Toast   │
                        │  └── Urgent Pinned Toast    │
                        └─────────────────────────────┘
```

---

## 2. Tech Stack & Migration Path

| Layer | Current MVP Stack | Future Rust Port | Purpose |
| :--- | :--- | :--- | :--- |
| **Backend API & WS** | Python 3.13 (`FastAPI`, `uvicorn`) | Rust (`Axum`, `tokio`) | Webhook ingestion, routing, and WebSocket streaming |
| **Database Driver** | `asyncpg` | `sqlx` | Connects to isolated `notify_hub` database on `postgres` |
| **Cache & Pub/Sub** | `redis.asyncio` | `redis-rs` | Deduplication, recent feed cache, and live event broadcast |
| **Web Reader UI** | TypeScript (`React` / `Vite`) | TypeScript (`React` / `Vite`) | Compiled into static assets and served by the backend |
| **Windows Client** | Python (`websockets`, `winotify`) | Rust (`winrt-notification`) | Headless native Windows 10/11 Toast notifications |

---

## 3. Infrastructure & Container Design

* **Database Isolation:** Uses a dedicated `notify_hub` database inside your existing Postgres 19 instance on `shared-infra-net` so tables never collide with other projects.
* **Redis Isolation:** Uses Redis database index `/1` on your existing Redis 8 instance for all keys and Pub/Sub channels.
* **Multi-Stage Build:**
  1. **Frontend Stage:** Compiles the TypeScript reader application into static HTML/JS/CSS assets.
  2. **Backend Stage:** Bundles the compiled static assets into a slim Python runtime running FastAPI, serving both the API and the web UI from port `8080` bound to `127.0.0.1`.
* **Compose Integration:** Runs via a lightweight Compose definition attached to the external `shared-infra-net` bridge network with `restart: unless-stopped`.

---

## 4. Data & Redis Design

### Postgres Data Model (`alerts` Table)
* `id` (UUID) — Unique alert identifier.
* `source` (String) — Origin category (e.g., `terminal`, `docker`, `k8s`, `github`).
* `priority` (String) — Routing tier (`low`, `normal`, or `urgent`).
* `title` (Text) — Headline shown on the Windows Toast and feed list.
* `summary` (Text) — Short human-readable context message.
* `payload` (JSONB) — Full raw webhook body for inspection in the web reader.
* `dedup_key` (String) — Optional key used to group repeated alerts.
* `occurrence_count` (Integer) — Tracks how many times a deduplicated alert fired.
* `is_read` (Boolean) — Tracks unread state in the web reader.
* `created_at` (Timestamp) — Time the alert was first received.

### Redis Key & Channel Conventions (DB `/1`)
* **`notify:events` (Pub/Sub Channel):** Streams newly created or updated alerts to connected WebSocket clients in real time.
* **`dedup:{source}:{hash}` (String + 60s TTL):** Collapses identical noisy alerts (such as crash-looping containers) within a 60-second window by incrementing `occurrence_count` instead of spamming Windows Toasts.
* **`alerts:recent` (List, Capped at 50):** Caches the 50 most recent serialized alerts for instant dashboard loading.

---

## 5. API & JSON Payload Examples

### Endpoints
* `POST /webhook/{source}` — Ingests an incoming alert, applies deduplication, persists to Postgres, and publishes to Redis.
* `GET /api/alerts` — Retrieves paginated alert history with filters for `source`, `priority`, `unread_only`, and search queries.
* `PATCH /api/alerts/{id}/read` — Marks a specific alert (or all alerts) as read.
* `WS /ws` — Real-time WebSocket stream consumed by the Windows Toast listener and active web reader tabs.

### Example Incoming Webhook Request (`POST /webhook/terminal`)
```json
{
  "title": "Docker Build Succeeded",
  "summary": "notify-hub image built in 18.4s",
  "priority": "normal",
  "dedup_key": "build-notify-hub",
  "payload": {
    "command": "docker compose up -d --build",
    "exit_code": 0,
    "duration_sec": 18.4,
    "host": "workstation-win11"
  }
}
```

### Example Notification Response / WebSocket Event Payload
```json
{
  "id": "8f14e45f-ea9c-4b2a-91d3-7c4e8a2b109f",
  "source": "terminal",
  "priority": "normal",
  "title": "Docker Build Succeeded",
  "summary": "notify-hub image built in 18.4s",
  "occurrence_count": 1,
  "is_read": false,
  "created_at": "2026-12-12T15:44:10Z",
  "deep_link": "http://127.0.0.1:8080/alerts/8f14e45f-ea9c-4b2a-91d3-7c4e8a2b109f",
  "payload": {
    "command": "docker compose up -d --build",
    "exit_code": 0,
    "duration_sec": 18.4,
    "host": "workstation-win11"
  }
}
```

---

## 6. Priority Routing & Windows Toast Behavior

| Priority | Windows Toast Behavior | Best Use Cases |
| :--- | :--- | :--- |
| **`urgent`** | Pinned `alarm`/`reminder` scenario toast with sound; stays on screen until dismissed. | Build/test failures, container crashes, `500` app errors, `kind` pod `CrashLoopBackOff`, disk space warnings. |
| **`normal`** | Standard Windows 10/11 Toast; fades into Action Center automatically. | Long terminal builds/scripts completed (`exit 0`), ML/scrape jobs finished, CI/CD deploy success. |
| **`low`** | Silent log only (no Windows Toast popup); saved to Postgres for searching. | Routine cron heartbeats, successful daily backups, noisy debug webhooks. |

---

## 7. Planned Developer Alert Sources

1. **Terminal Long-Command Wrapper (PowerShell / Bash):**
   Measures command duration and posts exit status (`0` -> `normal`, `!= 0` -> `urgent`) upon completion.
2. **Docker & `kind` Infrastructure Watchers:**
   Monitors Docker container lifecycle events on `shared-infra-net` for unexpected stops or unhealthy states, plus `kind` pod crash loops or completed batch jobs.
3. **GitHub Actions & App Error Catcher:**
   Captures CI/CD workflow results (via tunnel) and unhandled `500` exceptions from local/staging apps so clicking the Windows Toast opens the full JSON traceback in the web reader.

---

## 8. Implementation Roadmap

### Phase 1: MVP Backend & Windows Toast Client
- [ ] Create isolated `notify_hub` database in existing Postgres container.
- [ ] Build FastAPI backend (`POST /webhook/{source}`, `GET /api/alerts`, `WS /ws`) backed by `asyncpg` and `redis.asyncio`.
- [ ] Build headless Windows Toast WebSocket listener (`websockets` + `winotify`) with click-to-open deep links and a system tray Do-Not-Disturb toggle.

### Phase 2: TypeScript Web Reader & Desktop Shortcut
- [ ] Build dark-mode TypeScript alert reader with source/priority filters, unread badges, search, and expandable JSON payload viewer.
- [ ] Package backend and frontend into the single multi-stage container and attach to `shared-infra-net`.
- [ ] Install `http://127.0.0.1:8080` as a standalone Edge/Chrome PWA desktop shortcut.

### Phase 3: Dev Integrations & Future Rust Port
- [ ] Wire up terminal command wrapper and Docker container health watcher.
- [ ] *(Optional Upgrade)* Replace the Python runtime stage with a compiled Rust (`Axum` + `sqlx`) binary using shared pointer references (`Arc`) for zero-copy payload handling while keeping the exact same database schema, Redis keys, and TypeScript frontend.
