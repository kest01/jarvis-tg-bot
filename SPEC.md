# SPEC — Telegram AI Assistant (routerai.ru)

Version 1.2. This file is the single source of truth for requirements. Code that diverges
from it is wrong.

A requirement is never deviated from silently. If a requirement cannot be met as written, or
implementation shows it should be different, work stops and the requirement itself is *changed*:
the agent names it (ID plus its exact wording), states the conflict, and proposes the minimal
reword. Only after explicit user confirmation is the requirement rewritten in place, followed by
a version bump in this header and one row in §12. Until that confirmation the current wording
stands, and nothing is implemented that contradicts it. There is no separate decisions directory
and no parallel decision file.

## 1. Purpose

Personal Telegram bot: dialogue with a selectable LLM via routerai.ru (OpenAI-compatible API),
voice input, and (stage 2) actions in the outside world.

- **Users:** single owner; access limited by `OWNER_USER_ID`. Everyone else is ignored and costs nothing.
- **Out of scope:** multi-tenancy, billing, web UI, inline mode, RAG/vector memory,
  streaming, custom model routing.

## 2. Stage 1 — dialogue

| ID | Requirement |
|---|---|
| FR-1.1 | Text messages in private and group chats, answered by the selected model with history. |
| FR-1.2 | Default model from `DEFAULT_MODEL`; `/model [flash\|pro\|gpt]` starts a new session exactly like `/reset` (FR-1.6) and stores that alias's model as the chat's `chats.model_code`; it takes effect on the next reply. Aliases are constants: `flash` = `~deepseek/deepseek-v4-flash-latest`, `pro` = `~deepseek/deepseek-v4-pro-latest`, `gpt` = `~openai/gpt-latest`; no argument means `flash`. An unknown alias answers with a short Russian hint and changes nothing. |
| FR-1.6 | `/reset` starts a new session by inserting a new `chats` row with a new `session_id` and an empty `summary`; later messages are stored under that new row, so the previous session's messages are kept in the database but excluded from the new session's context. `model_code` and `max_context_messages` are inherited from the previous session, unless `/model` explicitly supplies the new `model_code`. |
| FR-1.8 | Context always includes an environment block: current date/time with user's UTC offset, user name, chat id, model. |
| FR-1.9 | Replies split at paragraph boundaries to fit the Telegram message limit; HTML formatting. |

**Acceptance:** context holds ≥ 20 turns and survives restart; `/model` takes effect on the next reply;
30 s voice message is transcribed, and STT failure yields a clear error without crashing;
photo to non-vision model is refused without an API call; `/reset` starts a new session, clears context,
keeps DB history and deletes no Telegram messages;
non-allowlisted users receive exactly one refusal on `/start` and nothing afterwards;
`SIGTERM` exits cleanly with `wal_checkpoint(TRUNCATE)`.

## 3. Stage 2 — agent

| ID | Requirement |
|---|---|
| FR-2.1 | Tool registry and tool-calling loop (max 4 iterations). Tools are sent only to models with `tools` capability. |
| FR-2.8 | Every tool call is written to `tool_audit`. |

**Acceptance:** non-tool models answer normally.

## 4. Commands

| Command | Stage | Behavior |
|---|---|---|
| `/start`, `/help` | 1 | Owner (`OWNER_USER_ID = 234436619`): greeting «Добрый день. Меня зовут Джарвис. Чем могу вам помочь?». Any other user: refusal «Этот бот служит только одному человеку, и это не вы», then service denied. Only `/start` gets an answer; all other updates from non-owners are dropped silently. Owner `/help`: greeting, help, current model. |
| `/model [flash\|pro\|gpt]` | 1 | Starts a new session exactly like `/reset` and stores the alias's model as the chat's `model_code`; no argument means `flash`; an unknown alias gets a short Russian hint and changes nothing. Confirms with one short Russian line. |
| `/reset` | 1 | Starts a new logical dialogue session: a new `chats` row with a new `session_id`; context is cleared but DB history is kept. Telegram messages are never deleted — the Bot API cannot delete messages older than 48 hours, so chat cleaning is out of scope. If the new session cannot be written, the user gets a short Russian error message and the old session stays current. |

Unknown commands: one short hint, no spam.

## 5. Data rules

Single SQLite DB at `DB_PATH` (default `/data/app.db`); WAL, `busy_timeout`, `foreign_keys=ON`.
Tables: `chats`, `messages`, `tool_audit`.

- A `chats` row is one dialogue session; `tg_chat_id` is not unique. The current session of a
  chat is the row with the highest `id`, and `/reset` adds a row (FR-1.6).
- No binary data in the DB: only text and Telegram `file_id`. `messages.content_json` holds OpenAI-format content parts.
- Timestamps: ISO-8601 UTC strings; TZ conversion only at the edges.
- Portable SQLAlchemy only: no `rowid`, `json_extract`, `strftime`.
- Indexes `messages(chat_id, id DESC)` and `chats(tg_chat_id, id)`.

## 6. Ports (`Protocol` in `infra/*/base.py`)

- `LLMClient.complete(model, messages, tools, max_tokens, temperature) -> LLMReply(content, tool_calls, raw)`; `list_models()`.
- `Transcriber.transcribe(audio, filename) -> Transcript(text, language, duration_sec)`.
- `Tool`: `name`, `description`, `parameters` (JSON Schema), `requires_capability`,
  `execute(ctx, **kwargs) -> ToolResult(ok, summary, data)`.

Adapters: `infra/llm/routerai.py` (`AsyncOpenAI`), `infra/stt/yandex.py`, `infra/stt/whisper_api.py`.
Fakes: `tests/fakes.py`.

## 7. Tools (stage 2)

- `get_current_time()` — service tool

Errors return to the model as `tool` messages.

## 8. Context assembly

1. System part = `## Environment` block + optional `## Summary` from `chats.summary`.
2. Take current-session messages newest-first until `max_context_messages` (30) or
   `CONTEXT_TOKEN_BUDGET` (24000) is reached. Token estimate: `ceil(len/3) + 200` per non-text part.
3. Restore chronological order; `tool` role messages are excluded from later requests.
4. If the session exceeds `SUMMARY_TRIGGER_MESSAGES` (40), fold out-of-window messages into
   `chats.summary` (overwrite), best-effort; failures are logged, never block the reply.
5. After `/reset`, the current session row has no messages and no `## Summary`; the first
   request of the new session is the system part plus the new user message only. Earlier
   sessions of the same chat are never read into the new context.

## 9. Configuration (env)

| Variable | Required | Default |
|---|---|---|
| `TELEGRAM_BOT_TOKEN`, `ROUTERAI_API_KEY`, `DEFAULT_MODEL` | yes | — |
| `ROUTERAI_BASE_URL` | no | `https://routerai.ru/api/v1` |
| `DB_PATH` / `MAX_DB_SIZE_MB` | no | `/data/app.db` / `4096` |
| `MAX_TOKENS_DEFAULT` | no | `1500` |
| `RATE_LIMIT_SECONDS` | no | `3` |
| `CONTEXT_TOKEN_BUDGET` / `SUMMARY_TRIGGER_MESSAGES` | no | `24000` / `40` |
| `RETENTION_DAYS_HISTORY` / `RETENTION_DAYS_AUDIT` | no | `180` / `90` |
| `LOG_LEVEL` | no | `INFO` |

Secrets only in env; `.env` is gitignored; `.env.example` has empty values.

`OWNER_USER_ID` is a constant `234436619` in `constants.py`, intentionally not configurable.

## 10. Non-functional

- **Restart-safe:** no meaningful in-memory state. On SIGTERM: stop polling, cancel tasks,
  `wal_checkpoint(TRUNCATE)`, dispose engine.
- **Errors:** short Russian message to the user, structured JSON log (`structlog`) with
  `chat_id`, `tool`, `model`, duration. A handler failure never stops polling.
- **Logs:** stdout only; secrets masked.
- **Latency:** typing indicator before the LLM call; timeouts: LLM 120 s, STT 60 s.
- **Telegram limits:** file ≤ 20 MB, audio ≤ 300 s, replies ≤ 4096 chars per message.
- **Retention (daily):** delete `messages` older than `RETENTION_DAYS_HISTORY`, `tool_audit`
  older than `RETENTION_DAYS_AUDIT`; weekly `VACUUM` if `freelist_count / page_count` > 0.2.
- **Backup (daily):** `VACUUM INTO '/data/backups/app-YYYYMMDD.db'`, keep 3.
- **Deploy:** Docker on Amvera, long polling, persistent disk at `/data`.

## 11. Glossary

- **Port:** `Protocol` describing an external dependency.
- **Adapter:** implementation of a port.
- **Service:** orchestration code in `services/`.
- **Capability:** model flag (`vision`, `tools`, `audio_in`) in `models.capabilities`.
- **Session:** dialogue epoch identified by `chats.session_id`; a new one is created by `/reset`
  as a new `chats` row with the highest `id` for its `tg_chat_id`.
- **History:** all `messages` rows of one chat, across sessions; kept after `/reset`.

## 12. Change log

Every confirmed requirement change leaves exactly one row here. The requirement text above is
rewritten in place, so this table — not the diff history — is the record of how the SPEC evolved.
Changes to architecture clauses in `.roo/rules/01-arch.md` are logged the same way, cited as
`01-arch §N`.

Columns: `Version` — the SPEC version containing the change; `Date` — ISO-8601 UTC date;
`Requirements` — requirement IDs and § numbers touched; `Reason` — one line.

| Version | Date | Requirements | Reason |
|---|---|---|---|
| 1.1 | 2026-12-11 | header, §12 (new); `01-arch` preamble and §10 | ADRs dropped: deviations are confirmed with the user and the requirements are rewritten in place, with this log as the record. |
| 1.2 | 2026-12-11 | FR-1.2, FR-1.6, §4 `/model` | `/model` is a text command with alias arguments that also resets the session, replacing the inline keyboard. |
