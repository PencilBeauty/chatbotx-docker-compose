import { ErpNotFoundError, ErpRejectedError, ErpSlotTakenError } from "./erp.mjs"
import { bookingReceipt, normalizeMobile, startTimeOf } from "./booking.mjs"
import { nowIn } from "./days.mjs"
import { log } from "./log.mjs"
import { toRanges, weekdayOf } from "./slots.mjs"

const CHANGEABLE_STATUS = new Set(["PENDING", "CONFIRMED"])

const NOT_FOUND = {
  status: "not_found",
  reason: "this mobile has no booking with that code",
}

export function createManageService({ erp, salonTimeZone }) {
  function isChangeable(booking) {
    return CHANGEABLE_STATUS.has(booking.status) && booking.start_time > nowIn(salonTimeZone)
  }

  async function withIds(booking) {
    const branches = await erp.activeBranches()
    const branch = branches.find((candidate) => candidate.name === booking.branch?.branch_name)
    return {
      ...bookingReceipt(booking),
      service_id: booking.booking_items?.[0]?.service_id,
      branch_id: branch?.branch_id,
    }
  }

  async function ownBooking(phone, bookingCode) {
    const bookings = await erp.bookingsByMobile(phone)
    return bookings.find((booking) => booking.booking_code === bookingCode)
  }

  async function freeSlotsFor(booking, date) {
    const target = await withIds(booking)
    if (!target.service_id || !target.branch_id) {
      return undefined
    }
    return erp.freeSlots({ serviceId: target.service_id, branchId: target.branch_id, date, guests: booking.guest_count })
  }

  async function find({ mobile }) {
    const phone = normalizeMobile(mobile)
    if (!phone) {
      return { status: "invalid_contact", invalid: ["mobile"] }
    }
    const bookings = (await erp.bookingsByMobile(phone))
      .filter(isChangeable)
      .sort((a, b) => a.start_time.localeCompare(b.start_time))
    if (bookings.length === 0) {
      return { status: "none" }
    }
    return { status: "ok", bookings: await Promise.all(bookings.map(withIds)) }
  }

  async function cancel({ booking_code, mobile }) {
    const phone = normalizeMobile(mobile)
    if (!phone) {
      return { status: "invalid_contact", invalid: ["mobile"] }
    }
    const booking = await ownBooking(phone, booking_code)
    if (!booking) {
      return NOT_FOUND
    }
    if (booking.status === "CANCELLED") {
      return { status: "already_cancelled", booking: bookingReceipt(booking) }
    }
    if (!isChangeable(booking)) {
      return { status: "not_changeable", booking_status: booking.status }
    }
    try {
      const cancelled = await erp.cancelBooking(booking_code, phone)
      return { status: "ok", booking: bookingReceipt(cancelled) }
    } catch (error) {
      if (error instanceof ErpNotFoundError) {
        return NOT_FOUND
      }
      if (error instanceof ErpRejectedError) {
        return { status: "rejected", reason: error.message }
      }
      const current = await ownBooking(phone, booking_code).catch(() => undefined)
      if (current?.status === "CANCELLED") {
        log("info", "cancel_reconciled", { booking_code })
        return { status: "ok", booking: bookingReceipt(current) }
      }
      log("warn", "cancel_unconfirmed", { booking_code, error: error.message })
      return { status: "erp_unavailable" }
    }
  }

  function slotTaken(slots, date, time, booking) {
    const weekday = weekdayOf(date)
    const current = bookingReceipt(booking)
    return {
      status: "slot_taken",
      date,
      weekday,
      time,
      free_ranges: toRanges(slots ?? []),
      request: { ...current, date, weekday, time, previous: { date: current.date, weekday: current.weekday, time: current.time } },
    }
  }

  function moved(booking, previous) {
    return {
      status: "ok",
      booking: bookingReceipt(booking),
      previous: { date: previous.date, weekday: previous.weekday, time: previous.time },
    }
  }

  async function reschedule({ booking_code, mobile, date, time }) {
    const phone = normalizeMobile(mobile)
    if (!phone) {
      return { status: "invalid_contact", invalid: ["mobile"] }
    }
    const booking = await ownBooking(phone, booking_code)
    if (!booking) {
      return NOT_FOUND
    }
    if (!isChangeable(booking)) {
      return { status: "not_changeable", booking_status: booking.status }
    }
    const start_time = startTimeOf(date, time)
    if (booking.start_time.slice(0, 16) === start_time.slice(0, 16)) {
      return { status: "unchanged", booking: bookingReceipt(booking) }
    }
    let slots
    try {
      slots = await freeSlotsFor(booking, date)
    } catch (error) {
      if (error instanceof ErpRejectedError) {
        return { status: "invalid", reason: error.message }
      }
      throw error
    }
    if (!slots) {
      return { status: "rejected", reason: "this booking's service or branch is no longer bookable in chat" }
    }
    if (!slots.some((slot) => slot.slice(11, 16) === time)) {
      return slotTaken(slots, date, time, booking)
    }
    const previous = bookingReceipt(booking)
    try {
      return moved(await erp.rescheduleBooking(booking_code, phone, start_time), previous)
    } catch (error) {
      if (error instanceof ErpNotFoundError) {
        return NOT_FOUND
      }
      if (error instanceof ErpSlotTakenError || error.status === 409) {
        return slotTaken(await freeSlotsFor(booking, date).catch(() => []), date, time, booking)
      }
      if (error instanceof ErpRejectedError) {
        return { status: "rejected", reason: error.message }
      }
      const current = await ownBooking(phone, booking_code).catch(() => undefined)
      if (current?.start_time?.slice(0, 16) === start_time.slice(0, 16)) {
        log("info", "reschedule_reconciled", { booking_code })
        return moved(current, previous)
      }
      log("warn", "reschedule_unconfirmed", { booking_code, error: error.message })
      return { status: "erp_unavailable" }
    }
  }

  return { find, cancel, reschedule }
}
