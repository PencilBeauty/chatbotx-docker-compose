import { readFileSync } from "node:fs"

const MENU = JSON.parse(readFileSync(new URL("./price-menu.json", import.meta.url), "utf8"))

const FULL_SET_NAILS = 10

export const LEVELS = ["simple", "medium", "detailed"]
export const BASES = Object.keys(MENU.base)
export const NAIL_ART = Object.keys(MENU.nailArt)
export const EXTENSIONS = ["none", ...Object.keys(MENU.extension)]
export const STRENGTHEN = ["none", "short", "medium", "long"]
export const REMOVAL = ["none", ...Object.keys(MENU.removal)]

const keyOf = (name) => name.trim().toLowerCase()

function setNails(nails, visible) {
  return Math.min(FULL_SET_NAILS, Math.max(1, Math.round((nails / Math.max(visible, nails)) * FULL_SET_NAILS)))
}

export function createEstimator({ erp }) {
  async function priceBook() {
    const prices = await erp.activePrices()
    return new Map(prices.map((item) => [keyOf(item.name), item]))
  }

  function setLine(book, name) {
    const item = book.get(keyOf(name))
    return item && { item: item.name.trim(), price_vnd: item.price_vnd, min_vnd: item.price_vnd, max_vnd: item.price_vnd }
  }

  function artLine(book, { effect, nails, level }) {
    const art = MENU.nailArt[effect]
    if (nails >= FULL_SET_NAILS && art.fullSet) {
      return setLine(book, art.fullSet)
    }
    const items = art.levels[level].map((name) => book.get(keyOf(name)))
    if (items.some((item) => !item)) {
      return undefined
    }
    const [low, high] = [items[0], items.at(-1)]
    return {
      item: low === high ? low.name.trim() : `${low.name.trim()} – ${high.name.trim()}`,
      per_nail_vnd: low === high ? low.price_vnd : [low.price_vnd, high.price_vnd],
      nails,
      min_vnd: low.price_vnd * nails,
      max_vnd: high.price_vnd * nails,
    }
  }

  function lengthLine(book, { extension, strengthen, feet }) {
    if (extension !== "none") {
      return setLine(book, MENU.extension[extension])
    }
    if (strengthen !== "none") {
      return setLine(book, MENU.strengthen[feet ? "feet" : strengthen])
    }
    return undefined
  }

  function extras(book, { extension, strengthen, remove_old, feet }) {
    const names = [
      MENU.cuticle[feet ? "feet" : "hands"],
      ...(extension === "none" && !feet ? [MENU.extension.tip] : []),
      ...(extension === "none" && strengthen === "none" ? [MENU.strengthen[feet ? "feet" : "short"]] : []),
      ...(remove_old === "none" ? [MENU.removal.gel] : []),
    ]
    return names.map((name) => setLine(book, name)).filter(Boolean).map(({ item, price_vnd }) => ({ item, price_vnd }))
  }

  return async function estimate(input) {
    const book = await priceBook()
    const base = MENU.base[input.base]
    const lines = []
    const unpriced = []
    const ignored = []
    const add = (line, label) => (line ? lines.push(line) : unpriced.push(label))
    add(setLine(book, base.item), input.base)
    for (const art of input.nail_art) {
      if (MENU.nailArt[art.effect].technique === base.technique) {
        ignored.push({ effect: art.effect, reason: "same technique as the color base, counted once" })
        continue
      }
      add(artLine(book, { ...art, nails: setNails(art.nails, input.visible_nails) }), art.effect)
    }
    const length = lengthLine(book, input)
    if (length) {
      lines.push(length)
    }
    if (input.remove_old !== "none") {
      add(setLine(book, MENU.removal[input.remove_old]), `remove_${input.remove_old}`)
    }
    return {
      status: "ok",
      lines,
      total_min_vnd: lines.reduce((sum, line) => sum + line.min_vnd, 0),
      total_max_vnd: lines.reduce((sum, line) => sum + line.max_vnd, 0),
      not_included: extras(book, input),
      unpriced,
      ignored,
    }
  }
}
