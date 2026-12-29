import { ErpRejectedError, ErpSlotTakenError } from "./erp.mjs"
import {
  bookingReceipt,
  draftInterval,
  erpBookingRequest,
  normalizeMobile,
  normalizeName,
  overlapsBooking,
  startTimeOf,
} from "./booking.mjs"
import { log } from "./log.mjs"
import { weekdayOf } from "./slots.mjs"
import { nowIn } from "./days.mjs"

const ADDITION_TTL_MS = 24 * 60 * 60 * 1000
const words = (text) => new Set(String(text ?? "").toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean))

export function createBookingService({ erp, desk, consents, bookingSource, privacyPolicyUrl, defaultServiceIds, salonTimeZone }) {
  // What was already passed to staff per booking, so a model re-calling the tool on "ok" adds nothing twice.
  const passed = new Map()

  function passedFor(code) {
    const time = Date.now()
    for (const [key, entry] of passed) {
      if (time - entry.at > ADDITION_TTL_MS) passed.delete(key)
    }
    return passed.get(code) ?? { serviceIds: new Set(), words: new Set(), at: time }
  }

  // What in this call staff were not told yet for the visit under key; remembers it as told.
  function newsFor(key, knownServiceIds, knownNote, { service_ids, chosen, note }) {
    const before = passedFor(key)
    const knownIds = new Set([...knownServiceIds, ...before.serviceIds])
    const knownWords = new Set([...words(knownNote), ...before.words])
    const services = service_ids?.length ? chosen.filter((item) => !knownIds.has(item.service_id)) : []
    // A note counts as new only when it says something not said before (two or more new words), not a rewording.
    const newWords = [...words(note)].filter((word) => !knownWords.has(word))
    const addedNote = newWords.length >= 2 ? note.trim() : undefined
    passed.set(key, {
      serviceIds: new Set([...before.serviceIds, ...services.map((item) => item.service_id)]),
      words: new Set([...before.words, ...words(note)]),
      at: Date.now(),
    })
    return { services, note: addedNote }
  }
  async function prepare({ service_ids, branch_id, date, time, guests, full_name, mobile, note, another_visit }) {
    const name = normalizeName(full_name) || "Khách"
    const phone = normalizeMobile(mobile)
    if (!name || !phone) {
      return {
        status: "invalid_contact",
        invalid: [...(name ? [] : ["full_name"]), ...(phone ? [] : ["mobile"])],
        detail: "Ask again only for the invalid field, in one short sentence; everything else they gave is kept for the next call.",
      }
    }
    const [services, branches] = await Promise.all([erp.activeServices(), erp.activeBranches()])
    const ids = service_ids?.length ? service_ids : defaultServiceIds
    if (ids.length === 0) {
      return { status: "invalid", reason: "no service named and no default service set" }
    }
    const chosen = [...new Set(ids)].map((id) => services.find((candidate) => candidate.service_id === id))
    const branch = branches.find((candidate) => candidate.branch_id === branch_id)
    if (chosen.includes(undefined) || !branch) {
      return { status: "invalid", reason: branch ? "a service_id is not in list_services" : "branch_id is not in list_branches" }
    }
    const longest = chosen.reduce((a, b) => (b.duration_min > a.duration_min ? b : a))
    const service = {
      name: chosen.map((item) => item.name).join(", "),
      duration_min: chosen.reduce((sum, item) => sum + item.duration_min, 0),
    }
    let slots
    try {
      slots = await erp.freeSlots({ serviceId: longest.service_id, branchId: branch_id, date, guests })
    } catch (error) {
      if (error instanceof ErpRejectedError) {
        return { status: "invalid", reason: error.message }
      }
      throw error
    }
    const weekday = weekdayOf(date)
    const start_time = startTimeOf(date, time)
    const existing = await erp.bookingsByMobile(phone)
    const wanted = draftInterval({ start_time, duration_min: service.duration_min })
    const booked = existing.find((booking) => overlapsBooking(booking, wanted))
    if (booked && booked.start_time.slice(0, 16) === start_time.slice(0, 16)
      && booked.guest_count === guests && booked.branch?.branch_name === branch.name) {
      // The same visit asked again: either nothing new (a model re-calling the tool on "ok"),
      // or details added to it (a service, a note) that only staff can put on the booking.
      const news = newsFor(booked.booking_code, (booked.booking_items ?? []).map((item) => item.service_id), booked.note, { service_ids, chosen, note })
      const addedServices = news.services
      const addedNote = news.note
      if (addedServices.length === 0 && !addedNote) {
        return { status: "duplicate" }
      }
      const receipt = bookingReceipt(booked)
      return {
        status: "added",
        request: {
          ...receipt,
          full_name: name,
          mobile: phone,
          existing_code: booked.booking_code,
          addition: true,
          added_service: addedServices.map((item) => item.name).join(", ") || undefined,
          note: addedNote,
        },
      }
    }
    if (booked) {
      return {
        status: "already_booked",
        booking: bookingReceipt(booked),
        request: { full_name: name, mobile: phone, service: service.name, branch: branch.name, branch_address: branch.address, date, weekday, time, guests, note, existing_code: booked.booking_code },
      }
    }
    // Another time while a booking is still ahead is a change or a second visit; only the guest knows which.
    const now = nowIn(salonTimeZone).slice(0, 16)
    const upcoming = existing.filter((booking) => booking.status !== "CANCELLED" && booking.start_time?.slice(0, 16) > now)
    if (!booked && upcoming.length > 0 && !another_visit) {
      return {
        status: "has_booking",
        bookings: upcoming.map((booking) => bookingReceipt(booking)),
        detail: "Nothing was booked. They already have the booking(s) above: ask in one short sentence whether they want to move it to the new time or book another visit too. Move = reschedule_booking. Another visit = call create_booking again with another_visit true.",
      }
    }
    if (!slots.some((slot) => slot.slice(11, 16) === time)) {
      // The same request already passed to staff: they contact the guest and read the chat for
      // anything added since, so a repeat call (a model re-calling the tool on "ok") passes nothing again.
      const key = [phone, date, time, branch_id, guests].join("|")
      if (passed.has(key) && Date.now() - passed.get(key).at <= ADDITION_TTL_MS) {
        return { status: "duplicate" }
      }
      passed.set(key, { serviceIds: new Set(), words: new Set(), at: Date.now() })
      return {
        status: "slot_taken",
        date,
        weekday,
        time,
        request: { full_name: name, mobile: phone, service: service.name, branch: branch.name, branch_address: branch.address, date, weekday, time, guests, note },
      }
    }
    const draft = {
      service_ids: chosen.map((item) => item.service_id),
      service_name: service.name,
      duration_min: service.duration_min,
      branch_id,
      branch_name: branch.name,
      branch_address: branch.address,
      date,
      weekday,
      time,
      start_time,
      guests,
      note: note?.trim() || undefined,
      full_name: name,
      mobile: phone,
      consent_at: new Date().toISOString(),
      known_booking_codes: existing.map((booking) => booking.booking_code),
    }
    desk.hold(draft)
    return {
      status: "ready",
      summary: {
        service: service.name,
        duration_min: service.duration_min,
        branch: branch.name,
        address: branch.address,
        date,
        weekday,
        time,
        guests,
        note: draft.note,
        full_name: name,
        mobile: phone,
      },
      privacy_policy_url: privacyPolicyUrl,
    }
  }

  async function write(draft) {
    const request = erpBookingRequest(draft, { source: bookingSource })
    try {
      const booking = await erp.createBooking(request, draft.key)
      if (booking.status === "CANCELLED") {
        log("warn", "booking_returned_cancelled", { booking_code: booking.booking_code })
        return { status: "rejected", reason: "The salon system returned a cancelled booking; nothing new was booked." }
      }
      return { status: "ok", booking: bookingReceipt(booking, draft) }
    } catch (error) {
      if (error instanceof ErpSlotTakenError) {
        return { status: "slot_taken", reason: error.message }
      }
      if (error instanceof ErpRejectedError) {
        return { status: "rejected", reason: error.message }
      }
      const existing = await erp.bookingsByMobile(draft.mobile).catch(() => [])
      const wanted = draftInterval(draft)
      const match = existing.find((booking) => overlapsBooking(booking, wanted) && !draft.known_booking_codes.includes(booking.booking_code))
      if (match) {
        log("info", "booking_reconciled", { booking_code: match.booking_code })
        return { status: "ok", booking: bookingReceipt(match, draft) }
      }
      log("warn", "booking_unconfirmed", { error: error.message })
      return { status: "erp_unavailable" }
    }
  }

  async function recordConsent(draft, booking_code) {
    try {
      await consents.record({
        booking_code,
        full_name: draft.full_name,
        mobile: draft.mobile,
        consent_at: draft.consent_at,
        channel: bookingSource,
        purpose: "make and manage this booking",
        policy_url: privacyPolicyUrl,
      })
    } catch (error) {
      log("error", "consent_record_failed", { booking_code, error: error.message })
    }
  }

  async function book(args) {
    const checked = await prepare(args)
    if (checked.status !== "ready") {
      return checked
    }
    const draft = desk.draftOf(normalizeMobile(args.mobile))
    const written = await desk.once(draft, async () => {
      const result = await write(draft)
      if (result.status === "ok") {
        await recordConsent(draft, result.booking.booking_code)
      }
      return result
    })
    return written.status === "ok" ? { ...written, privacy_policy_url: privacyPolicyUrl } : written
  }

  return { book }
}
