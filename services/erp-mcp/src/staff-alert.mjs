import { log } from "./log.mjs"

const WEEKDAYS = { Monday: "T2", Tuesday: "T3", Wednesday: "T4", Thursday: "T5", Friday: "T6", Saturday: "T7", Sunday: "CN" }
const SENT_TTL_MS = 24 * 60 * 60 * 1000

const escape = (text) => String(text ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")

const when = ({ date, weekday, time }) => {
  const [year, month, day] = date.split("-")
  return `${WEEKDAYS[weekday] ?? weekday} ${day}/${month}/${year} ${time}`
}

export function createStaffAlerts({ enabled, botToken, chatId, inboxBaseUrl, visitCount, fetchImpl = fetch, now = Date.now }) {
  const sent = new Map()

  function inboxLink({ workspaceId, conversationId }) {
    if (!inboxBaseUrl || !workspaceId || !conversationId) {
      return undefined
    }
    const url = new URL(`/space/${workspaceId}/inbox`, inboxBaseUrl)
    url.searchParams.set("conversationId", conversationId)
    return url.toString()
  }

  // Khách cũ / khách mới from completed bookings under this mobile; no line when the lookup fails.
  async function history(mobile) {
    if (!visitCount || !mobile) {
      return undefined
    }
    try {
      const visits = await visitCount(mobile)
      return visits > 0 ? `⭐ Khách cũ: đã đến ${visits} lần` : "🆕 Khách mới: chưa có lịch hoàn thành"
    } catch (error) {
      log("warn", "staff_alert_history_failed", { error: error.message })
      return undefined
    }
  }

  function compose(kind, booking, previous, chat, taken, visits) {
    const title = {
      booked: booking.addition
        ? `✏️ <b>Khách bổ sung cho lịch ${escape(booking.existing_code)}</b> (chưa sửa lịch)`
        : booking.existing_code
        ? `➕ <b>Khách đã có lịch ${escape(booking.existing_code)} giờ này, xin đặt thêm</b> (chưa tạo lịch mới)`
        : taken ? "📅 <b>Lịch hẹn mới</b> (phần mềm báo giờ này đã kín)" : "📅 <b>Lịch hẹn mới</b>",
      moved: taken ? "🔁 <b>Khách xin đổi lịch</b> (phần mềm báo giờ mới đã kín)" : "🔁 <b>Khách xin đổi lịch</b>",
      cancelled: "🔁 <b>Khách xin hủy lịch</b>",
    }[kind]
    const lines = [title, `👤 ${escape(booking.full_name || "Khách")}`]
    if (visits) lines.push(visits)
    lines.push(`📍 ${escape(booking.branch_address || booking.branch)}`)
    lines.push(kind === "moved" && previous ? `🗓️ ${when(previous)} → ${when(booking)}` : `🗓️ ${when(booking)}`)
    if (booking.service) lines.push(`💅 ${escape(booking.service)}`)
    if (booking.added_service) lines.push(`➕ Thêm: ${escape(booking.added_service)}`)
    if (booking.guests > 1) lines.push(`👥 ${booking.guests} khách`)
    if (booking.mobile) lines.push(`📞 ${escape(booking.mobile)}`)
    if (booking.note) lines.push(`📝 ${escape(booking.note)}`)
    const link = inboxLink(chat)
    if (link) lines.push(`🔗 <a href="${escape(link)}">Mở cuộc trò chuyện</a>`)
    return lines.join("\n")
  }

  async function post(text) {
    const response = await fetchImpl(`https://api.telegram.org/bot${botToken}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, text, parse_mode: "HTML", disable_web_page_preview: true }),
      signal: AbortSignal.timeout(10000),
    })
    if (!response.ok) {
      throw new Error(`telegram ${response.status}`)
    }
  }

  function firstTime(key) {
    const time = now()
    for (const [old, at] of sent) {
      if (time - at > SENT_TTL_MS) sent.delete(old)
    }
    if (sent.has(key)) return false
    sent.set(key, time)
    return true
  }

  async function notify(kind, payload, chat) {
    const taken = kind !== "cancelled" && ["slot_taken", "already_booked", "added"].includes(payload?.status)
    const booking = payload?.status === "ok" ? payload.booking : taken ? payload.request : undefined
    if (!enabled || !booking) {
      return
    }
    const previous = payload.previous ?? booking.previous
    const key = [kind, booking.booking_code ?? booking.mobile, booking.date, booking.time, booking.added_service, booking.note].join("|")
    if (!firstTime(key)) {
      return
    }
    const text = compose(kind, booking, previous, chat, taken, await history(booking.mobile))
    for (const attempt of [1, 2]) {
      try {
        await post(text)
        log("info", "staff_alert_sent", { kind, booking_code: booking.booking_code, linked: Boolean(chat?.conversationId) })
        return
      } catch (error) {
        log("warn", "staff_alert_failed", { kind, booking_code: booking.booking_code, attempt, error: error.message })
      }
    }
    sent.delete(key)
  }

  return { notify }
}
