const WEEKDAY_NAMES = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
const RELATIVE_OFFSETS = { today: 0, tomorrow: 1, day_after: 2 }
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

export const DAY_PATTERN = new RegExp(
  `^(today|tomorrow|day_after|((next_week|week_after_next) )?(${WEEKDAY_NAMES.join("|")})|\\d{4}-\\d{2}-\\d{2})$`,
)

export const DAY_DESCRIPTION =
  "The day the guest means, as they said it: today | tomorrow | day_after | a weekday (e.g. friday = the nearest one from today) | next_week <weekday> (that weekday in the week after this one, weeks start Monday) | week_after_next <weekday> (one week later than next_week) | YYYY-MM-DD for an explicit date. Some languages name weekdays by number with their own counting; convert by that language's convention. The salon clock resolves it; use the returned date and weekday."

function todayIn(timeZone) {
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date())
}

export function nowIn(timeZone) {
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(new Date())
  return parts.replace(" ", "T")
}

function toUtc(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number)
  return new Date(Date.UTC(year, month - 1, day))
}

function plusDays(isoDate, days) {
  const date = toUtc(isoDate)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function resolveDay(day, timeZone) {
  if (ISO_DATE.test(day)) {
    return day
  }
  const today = todayIn(timeZone)
  if (day in RELATIVE_OFFSETS) {
    return plusDays(today, RELATIVE_OFFSETS[day])
  }
  const [prefix, name] = day.includes(" ") ? day.split(" ") : [null, day]
  const target = WEEKDAY_NAMES.indexOf(name)
  const current = toUtc(today).getUTCDay()
  if (prefix === "next_week" || prefix === "week_after_next") {
    const daysToNextMonday = ((8 - current) % 7) || 7
    const extraWeek = prefix === "week_after_next" ? 7 : 0
    return plusDays(today, daysToNextMonday + extraWeek + ((target + 6) % 7))
  }
  return plusDays(today, (target - current + 7) % 7)
}
