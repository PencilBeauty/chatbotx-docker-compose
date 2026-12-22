import { readFileSync } from "node:fs"

export function createSavedReplies(path) {
  const forBot = () => JSON.parse(readFileSync(path, "utf8")).replies.filter((reply) => !reply.staffOnly)

  return {
    get({ shortcut }) {
      const replies = forBot()
      const reply = replies.find((candidate) => candidate.shortcut === shortcut)
      return reply
        ? { status: "ok", text: reply.text }
        : { status: "not_found", available: replies.map(({ shortcut: name, use }) => ({ shortcut: name, use })) }
    },
  }
}
