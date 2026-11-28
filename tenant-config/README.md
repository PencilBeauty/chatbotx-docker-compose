# tenant-config — ChatbotX config (Pencil Beauty)

Source of truth for the salon AI config on the self-hosted ChatbotX stack. Not in production yet.

## Files
- `ai-agents/salon.json` — AI Agent spec. Agents are not importable: copy `prompt` into the agent System Message; Tools = `_tools`.

## Current state (2026-11-28)
- Agent model: `openai/gpt-oss-120b` through OpenRouter, set up as an OpenAI Compatible integration (base URL `https://openrouter.ai/api/v1`) because ChatbotX's built-in OpenRouter provider only offers a fixed model list. Groq's free tier (8K tokens per minute, 200K per day) ran out within one booking turn, and its paid tier was closed to new sign-ups. OpenRouter account settings: Zero Data Retention on for "All other models" (ZDR only), every data-training option off, provider Crusoe ignored (it returned the model's reasoning as the reply text).
- Worker image `ghcr.io/pencilbeauty/chatbotx-worker:1.23.0-pencil.3` = upstream 1.23.0 + one patch: openai-compatible requests drop assistant `reasoning_content`, which Groq rejects after a tool call. Patch branch `pencil/v1.23.0-patch` in PencilBeauty/chatbot (local build, see Confluence 39420011).
- ERP data comes from the `erp-mcp` service in this compose (`services/erp-mcp`, MCP Streamable HTTP, stateless): `list_services`, `list_branches`, `check_free_slots(service_id, branch_id, date YYYY-MM-DD, guests)`. Results: `ok` (start-time ranges), `no_slots`, `invalid`, or `erp_unavailable` (isError) so an outage is never read as "no free slots".
- Booking is two tools. `prepare_booking(service_id, branch_id, date, time HH:MM, guests, full_name, mobile, note?, privacy_consent=true)` writes nothing: it re-checks the time is free, holds the booking for 30 min under the guest's mobile and returns a summary (`ready`, `slot_taken`, `already_booked`, `invalid_contact`, `invalid`). `create_booking(mobile, guest_confirmed=true)` books the latest prepared summary for that mobile, because ChatbotX keeps only text in the conversation history (tool results and ids are gone next turn, and the agent stops after 5 steps). It calls `POST /v1/public/bookings` with an `X-Idempotency-Key` unique to that prepared summary, so a repeat call returns the same booking (a fresh prepare after a cancel books anew; the ERP caches keys 24h, so a key built from the details alone replayed the cancelled booking) (`ok`, `slot_taken`, `rejected`, `expired`, or `erp_unavailable` = NOT booked). `already_booked` means the mobile already has an active booking whose time overlaps the new one, at any branch or service (one guest cannot be in two places); the public booking view hides branch ids, so nothing is matched by name. Mobiles are checked with libphonenumber and must be Vietnamese mobile numbers, because the ERP stores them in local `0…` form. After a timeout it looks the booking up by mobile and accepts only an overlapping booking whose code did not exist at prepare time. The tool descriptions make the agent ask for privacy consent (link `PRIVACY_POLICY_URL`) before preparing and for an explicit yes to the summary before creating; the booking note holds only what staff should know, summarised by the agent from what the guest said in the chat (or asked once), and shown in the summary so the guest can correct it. Privacy consent is not put in the note: until the ERP has a consent field, each created booking appends one JSON line (booking_code, name, mobile, consent time, channel, purpose, policy URL) to `/data/consents.jsonl` on the `erp-mcp-data` volume (`CONSENT_LOG_PATH`). Names and phone numbers are redacted in erp-mcp logs. AI Functions are not used: they run their flow asynchronously and return `""` to the agent.
- Workspace timezone must be `Asia/Ho_Chi_Minh` (Settings → General → Advanced); the agent prompt uses `{{current_time}}`.

## MCP server (once)
1. VPS `.env`: `ERP_MCP_TOKEN=<random>`; `docker compose -p chatbotx up -d --build erp-mcp`.
2. ChatbotX → MCP Servers → + Create: Name `pencil_erp`, URL `http://erp-mcp:8080/mcp`, Auth Token = `ERP_MCP_TOKEN` → Get Tools → select all tools → Confirm.
3. Agent → Tools: add the `pencil_erp` server (after a tool change in `erp-mcp`, run Get Tools again).

## Apply a change
1. Agent: copy `ai-agents/salon.json` `prompt` into the System Message; set Tools from `_tools`.
2. Delete Message History on the test conversation, then test.
