import { readFileSync } from "node:fs"

export function createSavedReplies(path) {
  const forBot = () => JSON.parse(readFileSync(path, "utf8")).replies.filter((reply) => !reply.staffOnly)

  return {
    get({ shortcut, answered }) {
      const replies = forBot()
      const reply = replies.find((candidate) => candidate.shortcut === shortcut)
      return reply
        ? { status: "ok", text: withoutAnswered(reply.text, answered) }
        : { status: "not_found", available: replies.map(({ shortcut: name, use }) => ({ shortcut: name, use })) }
    },
  }
}

// A form line reads "• Label:" (with an optional hint after the colon). Lines whose label
// the guest already answered, or that is on file, are dropped so the form asks only what is missing.
const FORM_LINE = /^\s*•\s*([^:]+):/
const label = (text) => text.normalize("NFC").trim().toLowerCase()

function withoutAnswered(text, answered) {
  if (!answered?.length) return text
  const known = new Set(answered.map(label))
  return text
    .split("\n")
    .filter((line) => {
      const match = line.match(FORM_LINE)
      return !match || !known.has(label(match[1]))
    })
    .join("\n")
}
