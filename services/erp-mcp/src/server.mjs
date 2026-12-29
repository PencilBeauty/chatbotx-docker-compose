import { createServer } from "node:http"
import { timingSafeEqual } from "node:crypto"
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js"
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js"
import { z } from "zod"
import { createConsentLedger } from "./consent.mjs"
import { createErpClient, ErpRejectedError, ErpUnavailableError } from "./erp.mjs"
import { toRanges, weekdayOf } from "./slots.mjs"
import { DAY_DESCRIPTION, DAY_PATTERN, nowIn, resolveDay } from "./days.mjs"
import { createBookingDesk } from "./booking.mjs"
import { createBookingService } from "./booking-service.mjs"
import { createManageService } from "./manage-service.mjs"
import { BASES, createEstimator, EXTENSIONS, LEVELS, NAIL_ART, REMOVAL, STRENGTHEN } from "./estimate.mjs"
import { log } from "./log.mjs"
import { createSavedReplies } from "./saved-replies.mjs"
import { createStaffAlerts } from "./staff-alert.mjs"

const config = {
  port: Number(process.env.PORT ?? 8080),
  token: requiredEnv("MCP_TOKEN"),
  erpBaseUrl: requiredEnv("ERP_BASE_URL"),
  erpTenantId: requiredEnv("ERP_TENANT_ID"),
  erpChatbotKey: process.env.ERP_CHATBOT_KEY,
  pricesBaseUrl: process.env.ERP_PRICES_BASE_URL,
  pricesTenantId: process.env.ERP_PRICES_TENANT_ID,
  erpTimeoutMs: Number(process.env.ERP_TIMEOUT_MS ?? 10000),
  erpWriteTimeoutMs: Number(process.env.ERP_WRITE_TIMEOUT_MS ?? 20000),
  bookingSource: process.env.ERP_BOOKING_SOURCE ?? "messenger",
  privacyPolicyUrl: requiredEnv("PRIVACY_POLICY_URL"),
  consentLogPath: process.env.CONSENT_LOG_PATH ?? "/data/consents.jsonl",
  pendingTtlMs: Number(process.env.BOOKING_PENDING_TTL_MS ?? 1800000),
  resultTtlMs: Number(process.env.BOOKING_RESULT_TTL_MS ?? 86400000),
  catalogCacheMs: Number(process.env.CATALOG_CACHE_MS ?? 300000),
  salonTimeZone: process.env.SALON_TIME_ZONE ?? "Asia/Ho_Chi_Minh",
  savedRepliesPath: process.env.SAVED_REPLIES_PATH ?? "/config/saved-replies.json",
  maxBodyBytes: 64 * 1024,
  staffAlerts: process.env.STAFF_ALERTS === "on",
  telegramBotToken: process.env.TELEGRAM_BOT_TOKEN,
  telegramChatId: process.env.TELEGRAM_CHAT_ID,
  inboxBaseUrl: process.env.INBOX_BASE_URL,
  defaultServiceIds: (process.env.DEFAULT_SERVICE_IDS ?? "").split(",").map(Number).filter((id) => id > 0),
}

const erp = createErpClient(config)

const priceErp = config.pricesBaseUrl
  ? createErpClient({ ...config, erpBaseUrl: config.pricesBaseUrl, erpTenantId: config.pricesTenantId ?? config.erpTenantId })
  : erp

const booking = createBookingService({
  erp,
  desk: createBookingDesk(config),
  consents: createConsentLedger(config.consentLogPath),
  bookingSource: config.bookingSource,
  privacyPolicyUrl: config.privacyPolicyUrl,
  defaultServiceIds: config.defaultServiceIds,
  salonTimeZone: config.salonTimeZone,
})

const manage = createManageService({ erp, salonTimeZone: config.salonTimeZone })

const estimate = createEstimator({ erp: priceErp })

const savedReplies = createSavedReplies(config.savedRepliesPath)

const staffAlerts = createStaffAlerts({
  enabled: config.staffAlerts && Boolean(config.telegramBotToken && config.telegramChatId),
  botToken: config.telegramBotToken,
  chatId: config.telegramChatId,
  inboxBaseUrl: config.inboxBaseUrl,
  visitCount: erp.visitCount,
})

// A booking request the salon received (booked, passed to staff, or already in place)
// gets the ghinhan template as the bot's whole answer, filled with the action
// (a function of the payload when it depends on the status: an addition is a change).
const RECEIVED = new Set(["ok", "slot_taken", "already_booked", "added", "unchanged", "already_cancelled"])

const ACTION_EN = { "đặt": "booking", "đổi": "change", "hủy": "cancellation" }

function replying(action, handler) {
  return async ({ language, address, ...args }) => {
    const payload = await handler(args)
    if (RECEIVED.has(payload?.status)) {
      const template = savedReplies.get({ shortcut: "ghinhan", language, address })
      if (template.status === "ok") {
        const verb = typeof action === "function" ? action(payload) : action
        payload.reply = template.text.replace(/\[[^\]]+\]/, language === "en" ? ACTION_EN[verb] : verb)
      }
    }
    return payload
  }
}

// The guest's language, named on every call so templates and replies come back in it.
const LANGUAGE = z
  .enum(["vi", "en"])
  .describe("The guest's language: en when the sentences of their latest message are written in another language than Vietnamese (names of streets, places, people or services do not count); vi otherwise (a greeting or borrowed word like hi, ok, shop, sorry alone is vi). Templates and reply come back in it.")

// How the bot addresses the guest, named on every call so templates come back with it.
const ADDRESS = z
  .enum(["anh", "chị", "anh/chị"])
  .describe("How you address the guest (Voice): anh when their gender on profile is Male, chị when Female, anh/chị when Male/Female; the guest's own words in this chat win. Templates and reply come back with it.")

function alerting(kind, chat, handler) {
  return async (args) => {
    const payload = await handler(args)
    staffAlerts.notify(kind, { ...payload }, chat).catch((error) => log("warn", "staff_alert_failed", { kind, error: error.message }))
    delete payload?.request
    return payload
  }
}

const ERP_UNAVAILABLE = {
  status: "erp_unavailable",
  detail: "The salon system did not answer, so no salon data was read.",
}

const BOOKING_UNAVAILABLE = {
  status: "erp_unavailable",
  detail: "The salon system did not answer, so the booking is not confirmed. Calling create_booking again never creates a second booking.",
}

const CHANGE_UNAVAILABLE = {
  status: "erp_unavailable",
  detail: "The salon system did not answer, so the change is not confirmed. find_my_bookings shows the booking's current state.",
}

const TEMPLATES_UNAVAILABLE = {
  status: "unavailable",
  detail: "The salon templates could not be read; write the reply yourself.",
}

const BOOKING_CODE = z.string().min(1).max(40).describe("booking_code from find_my_bookings or given earlier in this chat")

const PERSONAL_FIELDS = new Set(["full_name", "mobile", "note"])

function requiredEnv(name) {
  const value = process.env[name]
  if (!value) {
    throw new Error(`Missing required env ${name}`)
  }
  return value
}

function result(payload) {
  return { content: [{ type: "text", text: JSON.stringify(payload) }], isError: payload.status === "erp_unavailable" }
}

function redacted(args) {
  return Object.fromEntries(
    Object.entries(args ?? {}).map(([key, value]) => [key, PERSONAL_FIELDS.has(key) ? "[redacted]" : value]),
  )
}

async function runTool(name, args, handler, unavailable = ERP_UNAVAILABLE) {
  const startedAt = Date.now()
  const logged = redacted(args)
  try {
    const payload = await handler(args)
    log("info", "tool_call", { tool: name, args: logged, status: payload.status, ms: Date.now() - startedAt })
    return result(payload.status === "erp_unavailable" ? unavailable : payload)
  } catch (error) {
    const status = error instanceof ErpUnavailableError ? "erp_unavailable" : "failed"
    log("warn", "tool_call", { tool: name, args: logged, status, ms: Date.now() - startedAt, error: error.message })
    return result(unavailable)
  }
}

function buildServer(chat = {}) {
  const server = new McpServer({ name: "pencil-erp", version: "1.10.0" })

  server.registerTool(
    "list_services",
    {
      description:
        "Bookable salon services with service_id and duration_min. No prices.",
      inputSchema: {},
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) =>
      runTool("list_services", args, async () => {
        const services = await erp.activeServices()
        return { status: "ok", services }
      }),
  )

  server.registerTool(
    "list_prices",
    {
      description:
        "Salon price list: items with VND prices, per item (not per bookable service), same at every branch.",
      inputSchema: {},
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) =>
      runTool("list_prices", args, async () => {
        const prices = await priceErp.activePrices()
        return { status: "ok", prices }
      }),
  )

  server.registerTool(
    "list_branches",
    {
      description:
        "Bookable branches: branch_id, name, address, hours, phone, map_url (Google Maps). Guests shorten names (street only, no accents).",
      inputSchema: {},
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) =>
      runTool("list_branches", args, async () => {
        const branches = await erp.activeBranches()
        return { status: "ok", branches }
      }),
  )

  server.registerTool(
    "check_free_slots",
    {
      description:
        "Free start-time ranges for one service, branch and day. Returns the resolved date and its weekday (English name; say it in the guest's language). status: ok = ranges; no_slots = none that day; invalid = id or date rejected (reason).",
      inputSchema: {
        service_id: z.number().int().positive().optional().describe("Leave out when no service was named: the salon's default is used"),
        branch_id: z.number().int().positive(),
        day: z.string().regex(DAY_PATTERN).describe(DAY_DESCRIPTION),
        guests: z.number().int().min(1).max(10).default(1),
      },
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) =>
      runTool("check_free_slots", args, async ({ service_id = config.defaultServiceIds[0], branch_id, day, guests }) => {
        const date = resolveDay(day, config.salonTimeZone)
        try {
          const slots = await erp.freeSlots({ serviceId: service_id, branchId: branch_id, date, guests })
          const ranges = toRanges(slots)
          return {
            status: ranges.length > 0 ? "ok" : "no_slots",
            service_id,
            branch_id,
            date,
            weekday: weekdayOf(date),
            guests,
            ranges,
          }
        } catch (error) {
          if (error instanceof ErpRejectedError) {
            return { status: "invalid", reason: error.message }
          }
          throw error
        }
      }),
  )

  server.registerTool(
    "create_booking",
    {
      description:
        "Books a visit: re-checks the time is free, then creates the booking. Call it once. status: ok = booked (booking, privacy_policy_url); duplicate = this exact visit was already passed on with nothing new, nothing to do: send no template, just answer their latest message briefly (to an ok or thanks, a warm thanks only: it is still not confirmed, so no see-you); added = this visit is already booked and what they added (services, note) is passed to staff; already_booked = this mobile already has a booking at that time (booking), nothing new booked, the request is passed to staff; has_booking = they already have an upcoming booking at another time, nothing booked: ask whether to move it (reschedule_booking) or book another visit (call again with another_visit); slot_taken = the request is passed to staff, nothing booked; invalid_contact = fields in invalid rejected (Vietnamese mobiles only), ask again only for those; invalid = id or date rejected (reason); rejected = salon system refused, nothing booked (reason). Dates come back with their weekday (English name; say it in the guest's language). When the result has reply, that reply is the whole answer to the guest.",
      inputSchema: {
        service_ids: z
          .array(z.number().int().positive())
          .min(1)
          .max(4)
          .optional()
          .describe("Only the services the guest named (service_id from list_services); each guest gets all of them. Leave out when no service was named: the salon's default is used."),
        branch_id: z.number().int().positive(),
        day: z.string().regex(DAY_PATTERN).optional().describe(`${DAY_DESCRIPTION} Leave out when they gave only a time: today is used while that time is still ahead.`),
        time: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/).describe("HH:MM start time"),
        guests: z.number().int().min(1).max(10).default(1).describe("How many people are coming in total, everyone the guest books for (\"10 người\" = 10), whatever services each gets"),
        full_name: z.string().max(100).default("").describe("The guest's name; leave out if unknown"),
        mobile: z.string().min(1).max(20),
        another_visit: z
          .boolean()
          .default(false)
          .describe("true only after a has_booking result, when the guest said they want another visit besides the booking they have"),
        language: LANGUAGE,
        address: ADDRESS,
        note: z
          .string()
          .max(300)
          .optional()
          .describe(
            "For staff: what the guest said in this chat relevant to the visit (how a group splits the services, names of who is coming or of staff they want, nail condition, allergies, design, past issues), brief, in their language. Their words only.",
          ),
      },
      annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: true, openWorldHint: false },
    },
    (args) =>
      runTool("create_booking", args, replying(({ status }) => (status === "added" ? "đổi" : "đặt"), alerting("booked", chat, ({ day, ...rest }) => {
        // Only a time given: today, unless that time has already passed today.
        if (!day && rest.time <= nowIn(config.salonTimeZone).slice(11, 16)) {
          return { status: "invalid", reason: "That time has already passed today and no day was given: ask which day." }
        }
        return booking.book({ ...rest, date: resolveDay(day ?? "today", config.salonTimeZone) })
      })),
        BOOKING_UNAVAILABLE,
      ),
  )

  server.registerTool(
    "estimate_price",
    {
      description:
        "Estimated price (tạm tính) of a nail set from the guest's photo. First call Image Reader asking for each option below (base, every nail_art effect with its nails and level, visible nails), then call this with its answer. Photo unclear, not nails, or several different sets: don't call, ask first. Pick each option from what the photo shows; the server prices it from the salon price list and adds it up. Color base and extensions are per set; nail art is per nail. Returns lines (item, per-nail price or range, nails, min_vnd and max_vnd), total_min_vnd and total_max_vnd, not_included (extras priced as from-prices, not in the total), unpriced (options with no price item: can't be priced in chat) and ignored (options counted once already).",
      inputSchema: {
        base: z.enum(BASES).describe("gel = plain opaque color; jelly = sheer, see-through (thạch); flash = flash glitter (nhũ flash); cat_eye = a soft band of light inside the color that looks velvety and moves with the angle, on the whole set. A mirror, pearl or chrome sheen is never the base: it is nail_art chrome on top of one of these"),
        nail_art: z
          .array(
            z.object({
              effect: z.enum(NAIL_ART).describe("every effect on top of the base, even in the base's color. french (a tip line in another color; an ombre, chrome or glitter tip is french plus that effect); ombre (fade within a nail); two_colors (different colors on different nails); chrome (mirror or pearl sheen); cat_eye_layer = cat eye over another base; glitter; drawing; clear_gel_drawing; chrome_drawing; marble; raised_drawing (raised gel lines); sticker (flat on top); embedded (sealed inside the gel, ẩn); stones (small rhinestones); large_charm (one big jewel or charm); 3d (raised flowers, bows, animals); brocade (in gấm)"),
              nails: z.number().int().min(1).max(10).describe("how many of the visible nails have it"),
              level: z.enum(LEVELS).describe("how much work per nail: simple = a few lines, dots or one small piece; medium = a motif on the nail; detailed = the nail is covered or the work is fine and dense"),
            }),
          )
          .max(10)
          .default([]),
        visible_nails: z.number().int().min(1).max(10).describe("how many nails the photo shows; the server scales counts to a full set of 10"),
        extension: z.enum(EXTENSIONS).default("none").describe("only what the guest said: tip = úp móng; sculpted = nối đắp gel; dual_form; gel_overlay = đắp gel on natural nails; nailbox_glue / nailbox_gel = fitting a press-on set the guest brings; none = natural nails"),
        strengthen: z.enum(STRENGTHEN).default("none").describe("cứng móng for natural nails the guest keeps long, by length"),
        remove_old: z.enum(REMOVAL).default("none").describe("old gel or extensions the guest says they have"),
        feet: z.boolean().default(false),
      },
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) => runTool("estimate_price", args, estimate),
  )

  server.registerTool(
    "find_my_bookings",
    {
      description:
        "The guest's upcoming bookings that can still be cancelled or moved, for the guest's own mobile (given in this chat or on file), soonest first, with service_id and branch_id for check_free_slots. status: ok = bookings; none = nothing found for this mobile: say nothing about it, pass it to staff; invalid_contact = not a Vietnamese mobile.",
      inputSchema: { mobile: z.string().min(1).max(20) },
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) => runTool("find_my_bookings", args, manage.find),
  )

  server.registerTool(
    "cancel_booking",
    {
      description:
        "Cancels one of the guest's bookings. status: ok = cancelled (booking); already_cancelled; not_found = this mobile has no booking with that code, say nothing about it; not_changeable = already started or done (booking_status); rejected = salon system refused, nothing changed (reason); invalid_contact. When the result has reply, that reply is the whole answer to the guest.",
      inputSchema: {
        booking_code: BOOKING_CODE,
        mobile: z.string().min(1).max(20),
        guest_confirmed: z.literal(true).describe("true only if the guest's latest message clearly agrees to cancel this booking"),
        language: LANGUAGE,
        address: ADDRESS,
      },
      annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: true, openWorldHint: false },
    },
    (args) => runTool("cancel_booking", args, replying("hủy", alerting("cancelled", chat, manage.cancel)), CHANGE_UNAVAILABLE),
  )

  server.registerTool(
    "reschedule_booking",
    {
      description:
        "Moves one of the guest's bookings to a new day and time, same service, branch and guests. Re-checks the time is free first. status: ok = moved (booking, previous); slot_taken = the request is passed to staff, nothing changed; unchanged = already at that time; not_found = this mobile has no booking with that code, say nothing about it; not_changeable = already started or done (booking_status); rejected or invalid = nothing changed (reason); invalid_contact. Dates come back with their weekday (English name; say it in the guest's language). When the result has reply, that reply is the whole answer to the guest.",
      inputSchema: {
        booking_code: BOOKING_CODE,
        mobile: z.string().min(1).max(20),
        day: z.string().regex(DAY_PATTERN).describe(DAY_DESCRIPTION),
        time: z.string().regex(/^([01]\d|2[0-3]):[0-5]\d$/).describe("HH:MM new start time"),
        guest_confirmed: z
          .literal(true)
          .describe("true only if the guest's latest message clearly agrees to move this booking to this day and time"),
        language: LANGUAGE,
        address: ADDRESS,
      },
      annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: true, openWorldHint: false },
    },
    (args) =>
      runTool(
        "reschedule_booking",
        args,
        replying("đổi", alerting("moved", chat, ({ day, ...rest }) => manage.reschedule({ ...rest, date: resolveDay(day, config.salonTimeZone) }))),
        CHANGE_UNAVAILABLE,
      ),
  )

  server.registerTool(
    "saved_reply",
    {
      description: "The salon's own message templates. Call with the shortcut whose use fits, then send the text word for word, filling each [..] from the chat. Lines named in answered are already removed from the text. status: ok = text; not_found = the templates that exist (shortcut, use).",
      inputSchema: {
        shortcut: z.string().min(1).max(40),
        language: LANGUAGE,
        address: ADDRESS,
        answered: z.array(z.string().min(1).max(40)).max(20)
          .describe("The form lines (\"• Label:\", e.g. Giờ, Chi nhánh, Số điện thoại) the guest already answered in this chat or that are on file, by label as written in the form: a time they gave answers Giờ, a day Ngày (a time with no day means today), a branch Chi nhánh, a name they gave or the profile name on file Tên, a service Dịch vụ, a number of people or slots Số khách, a mobile on file Số điện thoại. Those lines are left out of the text. [] when none or the template has no form."),
      },
      annotations: { readOnlyHint: true, openWorldHint: false },
    },
    (args) => runTool("saved_reply", args, savedReplies.get, TEMPLATES_UNAVAILABLE),
  )

  return server
}

function isAuthorized(header) {
  const expected = Buffer.from(`Bearer ${config.token}`)
  const actual = Buffer.from(header ?? "")
  return actual.length === expected.length && timingSafeEqual(actual, expected)
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    let size = 0
    const chunks = []
    req.on("data", (chunk) => {
      size += chunk.length
      if (size > config.maxBodyBytes) {
        reject(new Error("body_too_large"))
        req.destroy()
        return
      }
      chunks.push(chunk)
    })
    req.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8")))
      } catch {
        reject(new Error("invalid_json"))
      }
    })
    req.on("error", reject)
  })
}

function sendJson(res, status, body) {
  res.writeHead(status, { "Content-Type": "application/json" })
  res.end(JSON.stringify(body))
}

async function handleMcp(req, res) {
  if (req.method !== "POST") {
    sendJson(res, 405, { jsonrpc: "2.0", error: { code: -32000, message: "Method not allowed" }, id: null })
    return
  }
  if (!isAuthorized(req.headers.authorization)) {
    sendJson(res, 401, { jsonrpc: "2.0", error: { code: -32001, message: "Unauthorized" }, id: null })
    return
  }
  let body
  try {
    body = await readJson(req)
  } catch (error) {
    sendJson(res, 400, { jsonrpc: "2.0", error: { code: -32700, message: error.message }, id: null })
    return
  }
  const header = (name) => {
    const value = req.headers[name]
    return typeof value === "string" && /^[0-9]{1,20}$/.test(value) ? value : undefined
  }
  const server = buildServer({
    conversationId: header("x-chatbotx-conversation-id"),
    workspaceId: header("x-chatbotx-workspace-id"),
  })
  const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true })
  res.on("close", () => {
    transport.close()
    server.close()
  })
  await server.connect(transport)
  await transport.handleRequest(req, res, body)
}

createServer((req, res) => {
  const path = new URL(req.url ?? "/", "http://localhost").pathname
  if (path === "/healthz") {
    sendJson(res, 200, { status: "ok" })
    return
  }
  if (path !== "/mcp") {
    sendJson(res, 404, { error: "not_found" })
    return
  }
  handleMcp(req, res).catch((error) => {
    log("error", "mcp_request_failed", { error: error.message })
    if (!res.headersSent) {
      sendJson(res, 500, { jsonrpc: "2.0", error: { code: -32603, message: "Internal error" }, id: null })
    }
  })
}).listen(config.port, () => log("info", "listening", { port: config.port }))
