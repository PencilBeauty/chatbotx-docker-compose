export class ErpUnavailableError extends Error {}

export class ErpRejectedError extends Error {}

export class ErpNotFoundError extends ErpRejectedError {}

export class ErpSlotTakenError extends Error {}

const RETRYABLE_STATUS = new Set([502, 503, 504])

const REJECTED_STATUS = new Set([400, 409])

async function errorDetail(response) {
  const body = await response.json().catch(() => ({}))
  return body.message ?? body.error ?? `status ${response.status}`
}

// The salon's own map link when set, else one built from the branch coordinates.
function mapUrl(branch) {
  if (branch.google_map_link) return branch.google_map_link
  if (branch.latitude == null || branch.longitude == null) return undefined
  return `https://www.google.com/maps/search/?api=1&query=${branch.latitude},${branch.longitude}`
}

export function createErpClient({ erpBaseUrl, erpTenantId, erpChatbotKey, erpTimeoutMs, erpWriteTimeoutMs, catalogCacheMs }) {
  const baseUrl = erpBaseUrl.replace(/\/+$/, "")
  const chatbotKey = erpChatbotKey ? { "X-Chatbot-Key": erpChatbotKey } : {}
  const cache = new Map()

  async function send(path, { method = "GET", body, headers = {}, timeoutMs = erpTimeoutMs } = {}) {
    const response = await fetch(`${baseUrl}${path}`, {
      method,
      headers: {
        "X-Tenant-ID": erpTenantId,
        Accept: "application/json",
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(timeoutMs),
    })
    if (response.ok) {
      return await response.json()
    }
    if (response.status === 404) {
      throw new ErpNotFoundError(`ERP found no such record (404): ${await errorDetail(response)}`)
    }
    if (REJECTED_STATUS.has(response.status)) {
      const error = new ErpRejectedError(`ERP rejected the request (${response.status}): ${await errorDetail(response)}`)
      error.status = response.status
      throw error
    }
    if (response.status === 422) {
      throw new ErpSlotTakenError(`ERP refused the time (${response.status}): ${await errorDetail(response)}`)
    }
    const error = new ErpUnavailableError(`ERP status ${response.status}`)
    error.retryable = RETRYABLE_STATUS.has(response.status)
    throw error
  }

  async function request(path, options) {
    let lastError
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        return await send(path, options)
      } catch (error) {
        if (error instanceof ErpRejectedError || error instanceof ErpSlotTakenError) {
          throw error
        }
        lastError = error instanceof ErpUnavailableError ? error : new ErpUnavailableError(error.message)
        if (lastError.retryable === false) {
          break
        }
      }
    }
    throw lastError
  }

  async function write(path, options) {
    try {
      return await send(path, { ...options, timeoutMs: erpWriteTimeoutMs })
    } catch (error) {
      if (error instanceof ErpRejectedError || error instanceof ErpSlotTakenError || error instanceof ErpUnavailableError) {
        throw error
      }
      throw new ErpUnavailableError(error.message)
    }
  }

  async function cached(key, load) {
    const hit = cache.get(key)
    if (hit && hit.expiresAt > Date.now()) {
      return hit.value
    }
    const value = await load()
    cache.set(key, { value, expiresAt: Date.now() + catalogCacheMs })
    return value
  }

  return {
    activeServices: () =>
      cached("services", async () => {
        const page = await request("/v1/public/services?size=100")
        return page.content
          .filter((service) => service.status === "ACTIVE")
          .map((service) => ({
            service_id: service.service_id,
            name: service.name,
            duration_min: service.duration_minutes,
            category: service.category ?? undefined,
          }))
      }),

    activePrices: () =>
      cached("prices", async () => {
        const items = []
        for (let page = 0, last = false; !last; page += 1) {
          const query = new URLSearchParams({ size: "100", page: String(page) })
          const body = await request(`/v1/public/offering-variants?${query}`)
          items.push(...body.content)
          last = body.last ?? true
        }
        return items
          .filter((item) => item.status === "ACTIVE" && item.price != null)
          .map((item) => ({ name: item.name, price_vnd: Number(item.price), category: item.category?.name }))
          .sort((a, b) => (a.category ?? "").localeCompare(b.category ?? "") || a.price_vnd - b.price_vnd)
      }),

    activeBranches: () =>
      cached("branches", async () => {
        const page = await request("/v1/public/branches")
        return page.content
          .filter((branch) => branch.status === "ACTIVE")
          .map((branch) => ({
            branch_id: branch.branch_id,
            name: branch.branch_name,
            address: branch.branch_address,
            open: branch.open_time?.slice(0, 5),
            close: branch.close_time?.slice(0, 5),
            phone: branch.phone ?? undefined,
            map_url: mapUrl(branch),
          }))
      }),

    freeSlots: async ({ serviceId, branchId, date, guests }) => {
      const query = new URLSearchParams({
        branchId: String(branchId),
        serviceId: String(serviceId),
        date,
        guestCount: String(guests),
      })
      const body = await request(`/v1/public/bookings/availability/slots?${query}`)
      return body.slots ?? []
    },

    createBooking: (booking, idempotencyKey) =>
      write("/v1/public/bookings", { method: "POST", body: booking, headers: { "X-Idempotency-Key": idempotencyKey } }),

    cancelBooking: (bookingCode, mobile) =>
      write(`/v1/public/bookings/${encodeURIComponent(bookingCode)}/cancel`, { method: "PATCH", body: { mobile }, headers: chatbotKey }),

    rescheduleBooking: (bookingCode, mobile, startTime) =>
      write(`/v1/public/bookings/${encodeURIComponent(bookingCode)}/reschedule`, {
        method: "PUT",
        body: { mobile, start_time: startTime },
        headers: chatbotKey,
      }),

    // Newest start first: read pages until bookings reach yesterday, so cancelled
    // future bookings never hide an active one.
    bookingsByMobile: async (mobile) => {
      const since = new Date(Date.now() - 86_400_000).toISOString().slice(0, 10)
      const bookings = []
      for (let page = 0, last = false; !last && page < 10; page += 1) {
        const query = new URLSearchParams({ mobile, size: "50", page: String(page) })
        const body = await request(`/v1/public/bookings?${query}`, { headers: chatbotKey })
        const content = body.content ?? []
        bookings.push(...content)
        last = (body.last ?? true) || content.length === 0 || content.at(-1).start_time < since
      }
      return bookings
    },

    // Completed visits, newest first; reads at most 500 bookings, enough to tell a regular apart.
    visitCount: async (mobile) => {
      let visits = 0
      for (let page = 0, last = false; !last && page < 5; page += 1) {
        const query = new URLSearchParams({ mobile, size: "100", page: String(page) })
        const body = await request(`/v1/public/bookings?${query}`, { headers: chatbotKey })
        const content = body.content ?? []
        visits += content.filter((booking) => booking.status === "COMPLETED").length
        last = (body.last ?? true) || content.length === 0
      }
      return visits
    },
  }
}
