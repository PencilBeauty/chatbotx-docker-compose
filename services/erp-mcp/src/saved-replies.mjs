import { readFileSync } from "node:fs"

export function createSavedReplies(path) {
  const forBot = () => JSON.parse(readFileSync(path, "utf8")).replies.filter((reply) => !reply.staffOnly)

  return {
    get({ shortcut, answered, language, address }) {
      const replies = forBot()
      const reply = replies.find((candidate) => candidate.shortcut === shortcut)
      const text = language === "en" && reply?.text_en ? reply.text_en : reply?.text
      return reply
        ? { status: "ok", text: addressed(withoutAnswered(reply.text, text, answered), address) }
        : { status: "not_found", available: replies.map(({ shortcut: name, use }) => ({ shortcut: name, use })) }
    },
  }
}

// Templates write the guest as "anh/chị"; it becomes the form of address the bot uses for them,
// keeping a capital at the start of a sentence.
function addressed(text, address) {
  if (!address || address === "anh/chị") return text
  return text.replace(/(A|a)nh\/chị/g, (_, first) => (first === "A" ? address[0].toUpperCase() + address.slice(1) : address))
}

// A form line reads "• Label:" (with an optional hint after the colon). Lines whose label
// the guest already answered, or that is on file, are dropped so the form asks only what is missing.
// A translation keeps the Vietnamese lines in the same order, so a line is dropped by its place
// when either its Vietnamese or its translated label was named.
const FORM_LINE = /^\s*•\s*([^:]+):/
const label = (text) => text.normalize("NFC").trim().toLowerCase()
const labelOf = (line) => {
  const match = line?.match(FORM_LINE)
  return match ? label(match[1]) : undefined
}

function withoutAnswered(source, text, answered) {
  if (!answered?.length) return text
  const known = new Set(answered.map(label))
  const sourceLines = source.split("\n")
  const lines = text.split("\n")
  const parallel = sourceLines.length === lines.length
  return lines
    .filter((line, index) => {
      const own = labelOf(line)
      const original = parallel ? labelOf(sourceLines[index]) : undefined
      return !(own && known.has(own)) && !(original && known.has(original))
    })
    .join("\n")
}
