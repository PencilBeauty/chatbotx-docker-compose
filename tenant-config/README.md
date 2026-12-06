# tenant-config — ChatbotX config (Pencil Beauty)

Source of truth for the salon AI config on the self-hosted ChatbotX stack. `erp-mcp` points at the production ERP.

## Files
- `ai-agents/salon.json` — AI Agent spec. Agents are not importable: copy `prompt` into the agent System Message; Tools = `_tools`.
- `pricing.md` — how the salon prices a set (printed menu + ERP price list) and how `estimate_price` prices a guest's photo, with the measured accuracy.
- `follow-up/follow-up.json` — follow-up for guests who showed interest but did not book: tags, the agent's AI Actions rules, 2 message flows, the sequence and its triggers. Built by hand in the UI from this file.
- `knowledge/faq.md` — salon FAQ for the agent's Knowledge (amenities, parking, products, hygiene, policies, payment). The salon owner writes the answers; only answered questions are uploaded.
- `pipeline/journey.json` — customer-journey pipeline "Hành trình khách" for the management demo: stages, one more tag with its AI Actions rule, and the triggers that move each guest's card. Built by hand in the UI from this file.

## Current state (2026-11-28)
- Agent model: `anthropic/claude-haiku-5.5` through OpenRouter, set up as an OpenAI Compatible integration (base URL `https://openrouter.ai/api/v1`) because ChatbotX's built-in OpenRouter provider only offers a fixed model list. Groq's free tier (8K tokens per minute, 200K per day) ran out within one booking turn, and its paid tier was closed to new sign-ups. OpenRouter account settings: Zero Data Retention on for "All other models" (ZDR only), every data-training option off, provider Crusoe ignored (it returned the model's reasoning as the reply text). The model must read images, because the Image Reader system tool runs on the agent's own model. `openai/gpt-oss-120b` is text-only. `qwen/qwen3.7-flash` has no ZDR provider. `openai/gpt-5-nano` spent the whole 2048-token output budget on reasoning and returned nothing, and ChatbotX cannot set reasoning effort for an OpenAI Compatible model.
- Rich Response with Claude Haiku 5.5: the model sometimes answers in plain text instead of the `{"messages":[...]}` JSON. ChatbotX then sends that reply as one bubble without quick replies or buttons. gpt-oss-120b returned the JSON and its quick replies were useful. Rich Response stays on: off, ChatbotX splits every paragraph, link and pre-tool sentence into its own bubble.
- Bot reply delay (AI Agents list → agent row ⋯ menu; stored per workspace): 5 seconds. Messages a guest sends within that window get one reply. With None the window is 2 seconds, and two quick messages got two replies.
- Photos on Messenger: ChatbotX v1.23.0 never queues a photo sent without text for the AI (only a Keyword rule can answer it), and it leaves photo-only messages out of the chat history. Messenger sends a photo and its text as two messages, so the prompt tells the agent to call Image Reader whenever the guest refers to a photo; Image Reader reads the latest photo in the chat. A photo sent alone gets no reply until the guest writes.
- Agent has Rich Response on: the model returns one JSON `{"messages":[...]}`, so it decides the Messenger bubbles itself and can send quick replies and link buttons. With it off, ChatbotX splits every blank-line paragraph, every URL and every pre-tool-call sentence into its own bubble.
- Worker image `ghcr.io/pencilbeauty/chatbotx-worker:1.23.0-pencil.4` = upstream 1.23.0 + two patches: (1) openai-compatible requests drop assistant `reasoning_content`, which Groq rejects after a tool call; (2) `{{current_time}}` renders with the weekday first (`Sunday 2026-11-29 02:29:35`), because without it the agent worked out weekdays itself and booked "next Wednesday" on the wrong date. Patch branch `pencil/v1.23.0-patch` in PencilBeauty/chatbot (local build, see Confluence 39420011).
- ERP data comes from the `erp-mcp` service in this compose (`services/erp-mcp`, MCP Streamable HTTP, stateless): `list_services`, `list_prices`, `list_branches`, `check_free_slots(service_id, branch_id, day, guests)`. `list_prices` reads `/v1/public/offering-variants` (ACTIVE items with a price, sorted by category) and returns `{name, price_vnd, category}` per price item. Price items are not linked to bookable services in the ERP yet, so the agent quotes prices per item; the ERP ignores `branchId` on this endpoint, so there is one list for all branches. Results: `ok` (start-time ranges), `no_slots`, `invalid`, or `erp_unavailable` (isError) so an outage is never read as "no free slots".
- Booking is two tools. `prepare_booking(service_id, branch_id, day, time HH:MM, guests, full_name, mobile, note?, privacy_consent=true)` writes nothing: it re-checks the time is free, holds the booking for 30 min under the guest's mobile and returns a summary (`ready`, `slot_taken`, `already_booked`, `invalid_contact`, `invalid`). `create_booking(mobile, guest_confirmed=true)` books the latest prepared summary for that mobile, because ChatbotX keeps only text in the conversation history (tool results and ids are gone next turn, and the agent stops after 5 steps). It calls `POST /v1/public/bookings` with an `X-Idempotency-Key` unique to that prepared summary, so a repeat call returns the same booking (a fresh prepare after a cancel books anew; the ERP caches keys 24h, so a key built from the details alone replayed the cancelled booking) (`ok`, `slot_taken`, `rejected`, `expired`, or `erp_unavailable` = NOT booked). `already_booked` means the mobile already has an active booking whose time overlaps the new one, at any branch or service (one guest cannot be in two places); the public booking view hides branch ids, so nothing is matched by name. Mobiles are checked with libphonenumber and must be Vietnamese mobile numbers, because the ERP stores them in local `0…` form. After a timeout it looks the booking up by mobile and accepts only an overlapping booking whose code did not exist at prepare time. The tool descriptions make the agent ask for privacy consent (link `PRIVACY_POLICY_URL`) before preparing and for an explicit yes to the summary before creating; the booking note holds only what staff should know, summarised by the agent from what the guest said in the chat (or asked once), and shown in the summary so the guest can correct it. Privacy consent is not put in the note: until the ERP has a consent field, each created booking appends one JSON line (booking_code, name, mobile, consent time, channel, purpose, policy URL) to `/data/consents.jsonl` on the `erp-mcp-data` volume (`CONSENT_LOG_PATH`). Names and phone numbers are redacted in erp-mcp logs. AI Functions are not used: they run their flow asynchronously and return `""` to the agent.
- A guest's own bookings: `find_my_bookings(mobile)` lists that mobile's upcoming PENDING/CONFIRMED bookings (soonest first) with `service_id` and the `branch_id` matched by branch name, so the agent can call `check_free_slots` before a move. `cancel_booking(booking_code, mobile, guest_confirmed=true)` and `reschedule_booking(booking_code, mobile, day, time, guest_confirmed=true)` first look the code up in that mobile's own list; a code that is not there returns `not_found` without a write, and the agent gives no details and offers staff. ERP checks ownership again (404). The ERP's public reschedule checks staff only, not opening hours or past times, so `reschedule_booking` re-checks the time against the free slots first and returns `slot_taken` with `free_ranges` (422/409 from the ERP also map to it). The free slots count the booking's own current time as busy, so a small move that overlaps it shows as taken. After a timeout both tools re-read the booking and report `ok` only if ERP shows the change; otherwise `erp_unavailable` = not confirmed. Ownership by mobile is temporary until the ERP has customer login/OTP.
- Dates: the agent never computes a date. `day` is what the guest said (`today`, `tomorrow`, `day_after`, a weekday, `next_week <weekday>` with weeks starting Monday, or `YYYY-MM-DD`); erp-mcp resolves it on the salon clock (`SALON_TIME_ZONE`, default `Asia/Ho_Chi_Minh`) and returns the date with its weekday. Before this the model worked out "Friday" as a Saturday date.
- Price questions: a general ask for the price list or menu gets the single menu image (`https://d3nit4z6nkl6sc.cloudfront.net/public/pencil-nails/booking-page/menu.jpg`, the same file the booking page uses) as a Rich Response image attachment, with quick replies to book or ask one price. A question that names a service or item gets the ERP prices from `list_prices` as text, and a nail photo gets the photo estimate. The salon owner replaces the image file at the same URL when prices change; the ERP stays the source for specific prices, so the image can lag behind it.
- Workspace timezone must be `Asia/Ho_Chi_Minh` (Settings → General → Advanced); the agent prompt uses `{{current_time}}` (weekday included since pencil.4).

## Server security
- Only Caddy (80, 443) and SSH (22) face the internet. Postgres and Redis publish no port; builder (3123), RustFS (9000) and realtime (1999) listen on `127.0.0.1` for Caddy only. Turn on `ufw` for the host (allow 22/tcp, 80/tcp, 443/tcp, 443/udp, deny the rest): Docker bypasses `ufw` for published ports, which is why the compose file must not publish them.
- Every secret comes from `.env` (see `.env.example`); the compose file refuses to start when one is missing, so it never falls back to the public upstream defaults. This repo is public.
- `RUN_DB_SEED` is off and `AUTH_DISABLE_SIGNUP` is on: the seed creates a super admin with a password written in the upstream source, and an open sign-up lets anyone run JavaScript flow steps.
- Changing `POSTGRES_PASSWORD` in `.env` does not change an existing database: run `ALTER USER chatbotx PASSWORD '...'` first. Changing `ENCRYPTION_KEY` makes stored credentials unreadable: enter them again in ChatbotX.
- `erp-mcp` logs redact `full_name`, `mobile` and `note`. `/data/consents.jsonl` keeps name and phone with each consent; delete lines older than the retention period the salon sets.

## MCP server (once)
1. VPS `.env`: `ERP_MCP_TOKEN=<random>` and `ERP_CHATBOT_KEY=<same value as CHATBOT_API_KEY on core-backend>` (compose refuses to start without it); `docker compose -p chatbotx up -d --build erp-mcp`.
2. ChatbotX → MCP Servers → + Create: Name `pencil_erp`, URL `http://erp-mcp:8080/mcp`, Auth Token = `ERP_MCP_TOKEN` → Get Tools → select all tools → Confirm.
3. Agent → Tools: add the `pencil_erp` server (after a tool change in `erp-mcp`, run Get Tools again).

## Follow-up (once)
Order matters: each step points at something made in the step before.
1. Contacts → Tags: create `interested`, `booked`, `declined`.
2. Flows: create `follow-up-1` and `follow-up-2`, each a Condition step (both rules, "all") whose true branch sends the message text from the file; the false branch ends.
3. Sequences: create `follow-up-24h` with the two steps (delay, Send time window, flow).
4. Triggers: create the five triggers, each named after the tag or event that fires it.
5. AI Agent → AI Actions: add the three rules.

Why it is built this way:
- AI Actions, not AI Functions: AI Functions run their flow asynchronously and return `""`; AI Actions are native rules on the agent that tag the contact during the reply, and a newly applied tag fires the `Tag Applied` trigger.
- Send time is in UTC because the worker runs in UTC and a sequence has no time zone (02:00-14:00 UTC = 09:00-21:00 Vietnam). A step that falls outside the window waits for the next window.
- Each message flow first checks "Last interaction (minutes ago)", which is the time since the guest's last message. At least 110 minutes means the guest is not mid-chat, so a guest who replied does not get a nudge on top of the agent's answer. At most 1380 minutes (23 hours) keeps the message inside Messenger's 24-hour window; a step pushed later by the send window sends nothing.
- A tag fires its trigger only when it is newly applied, so the journey tags are removed when the guest's card closes (see Journey pipeline); otherwise a returning guest would never get a follow-up or a card again.
- `booked` is applied when the guest says yes to the summary, before `create_booking` returns; if that booking then fails, the follow-up has already stopped.
- Funnel numbers: the pipeline's Analytics (created, won, lost). Tags are working state, not statistics.

## Image Reader and reasoning models
The worker is `1.23.0-pencil.5`: Image Reader's output limit is 4096 tokens instead of 800, because Claude Haiku 5.5 spends 800 tokens thinking and then returns no text ("analysis too_small", the bot says it can't read the photo). The agent's Max output tokens is 4096 for the same reason.

## Messages that are not bookings
No tag or trigger per kind (broken nails, job seekers, sales pitches, ...): there are too many kinds to list.
- The `interested` rule is written as what a customer does ("wants a nail service done"), not as a list of exceptions, so these messages never start the follow-up or move a pipeline card.
- Complaints about the salon's work or service (broken nails, ...): the prompt hands over with `Connect user to Human` (ChatbotX's own handoff policy only hands over when the guest asks or the bot is stuck). The "Conversation transferred to human" trigger then stops the follow-up.
- Answers to other questions (job form, policies) come from the Knowledge FAQ.
- After changing the `interested` rule text, update it in AI Agent → AI Actions.

## Knowledge (once, and after each FAQ change)
1. Edit `knowledge/faq.md` and update its "Cập nhật" line. The file holds only answered questions, because the agent reads it word for word: no notes, no empty answers, no prices, free times, services or branch addresses (those come from the ERP).
2. AI Agents → Knowledge: delete the old FAQ file, upload the new one, wait until it is processed.
3. Agent → Tools: select the FAQ file.

Waiting for the owner (add to the FAQ once answered): which gel brand the salon uses; whether pregnant guests and children can have their nails done; whether motorbike parking costs anything at each branch.

Why: prices, free times, services and branches come live from the ERP, so the FAQ never repeats them (a copy would go stale and contradict the ERP). Knowledge search needs an embedding provider: ChatbotX v1.23.0 embeds only with an OpenAI or Gemini integration (`packages/ai/src/server/embedding-model.ts`), so it uses the Gemini integration that is connected to unlock AI Agents. The search query the agent writes (from the guest's question) is sent to Gemini for embedding.

## Apply a change
1. Agent: copy `ai-agents/salon.json` `prompt` into the System Message; set Tools from `_tools`.
2. Delete Message History on the test conversation, then test.

## Journey pipeline (once)
Order matters: triggers point at the pipeline, its stages and the tags.
1. Pipelines: create `Hành trình khách` with the five stages in order.
2. Contacts → Tags: create `cancelled`.
3. AI Agent → AI Actions: add the `cancelled` rule.
4. Triggers: create `cancelled` and `Pipeline Item Status Changed`; add the actions in `pipeline/journey.json` to the existing `interested`, `booked`, `declined` triggers after their sequence action. Remove Tag is always the last action.

Why it is built this way:
- Triggers run pipeline actions directly, so no flows are needed. The agent itself cannot touch a pipeline (AI Actions only add or remove tags and assign), so each stage follows a tag.
- The card is created when `interested` is first applied, not for every new contact, so people who are not customers (job seekers, broken-nail complaints, sales pitches) never reach the board. A tag fires its trigger only when newly applied, so a contact gets one card per journey.
- Move to stage and Change status act on the contact's latest open card; a contact with no open card is skipped. Contacts tagged `interested` before the setup have no card, so test with a new Messenger contact.
- Closing a card removes `interested`, `booked`, `declined` and `cancelled`, so the next enquiry starts a new journey with a new card and follow-up. `declined` and `cancelled` remove the tags themselves, because ChatbotX does not fire triggers from changes another trigger made (loop guard). `Pipeline Item Status Changed` covers cards staff close by hand, and stops the follow-up too. It cannot filter by status, so reopening a card removes the tags too.
- Không chốt and Huỷ close the card (status lost); staff move a guest who showed up to Đã đến and set it to won.
- The `interested` rule has no "has not booked" condition: a Messenger chat never ends, so a returning guest's old booking kept them from getting a card. It is not needed either, because `interested` stays on the contact until the card closes, and a tag that is already there fires nothing. `booked` only moves a card, so a booking without `interested` first has no card.
