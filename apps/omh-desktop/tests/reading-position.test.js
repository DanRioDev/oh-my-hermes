import assert from "node:assert/strict"
import test from "node:test"
import { setImmediate as settle } from "node:timers/promises"

// A change in the sidebar rebuilds the page, and every rebuilt block starts closed at its first line.
test("an open block of thinking stays open at the line being read when the page is rebuilt", async () => {
  const handlers = {}
  const addEventListener = (name, fn) => { handlers[name] = fn }
  globalThis.HTMLElement = class { closest() { return null } matches() { return false } }
  globalThis.HTMLInputElement = globalThis.HTMLTextAreaElement = class extends HTMLElement {}
  let html = "", blocks = []
  const app = {
    addEventListener,
    get innerHTML() { return html },
    set innerHTML(value) {
      html = value
      blocks = [...value.matchAll(/<details[^>]*data-row="(thought-[^"]+)"/g)].map(([, row]) => {
        const text = { scrollTop: 0 }
        return { dataset: { row }, open: false, text, matches: () => false, closest: () => null, querySelector: () => text }
      })
    },
  }
  const replies = {
    environment: { profile: "default", profiles: [{ name: "default", configured: true, omh: true }], hermes: true },
    connect: { model: "local", provider: "local" },
    "session.list": { sessions: [{ id: "A", title: "Alpha", resumable: true }] },
    "session.resume": { session_id: "live", stored_id: "A", history: [{ role: "user", text: "Earlier" }] },
  }
  const core = {
    async invoke(name, { request } = {}) {
      if (name === "send") handlers["omh-message"]({ payload: { id: request.id, result: replies[request.method] || {} } })
      return {}
    },
  }
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { platform: "MacIntel" } })
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: {
      getItem: key => key.startsWith("omh.desktop.displayName") ? "" : key.startsWith("omh.desktop.reasoning") ? "on" : null,
      setItem() {}, removeItem() {},
    },
  })
  globalThis.window = { addEventListener, __TAURI__: { event: { listen: addEventListener }, core } }
  globalThis.document = {
    addEventListener, documentElement: { addEventListener }, hasFocus: () => true,
    querySelectorAll: key => key === "details[open][data-row]" ? blocks.filter(block => block.open) : [],
    querySelector: key => key === "#app" ? app :
      blocks.find(block => key === 'details[data-row="' + block.dataset.row + '"]'),
  }
  globalThis.matchMedia = () => ({ matches: true, addEventListener })
  globalThis.cancelAnimationFrame = () => {}

  await import("../ui/desktop.js")
  await settle()
  const click = async action => {
    handlers.click({ target: { closest: () => ({ dataset: { action } }) } })
    await settle()
  }
  const emit = (event, params = {}) =>
    handlers["omh-message"]({ payload: { event, params: { session_id: "live", ...params } } })
  await click("session:0")
  emit("message.start", { turn_id: "t" })
  emit("reasoning.delta", { text: "A long line of thought" })
  await click("collapse")
  assert.equal(blocks.length, 1)
  const before = blocks[0]
  before.open = true
  before.text.scrollTop = 240
  emit("tool.start", { tool_id: "1", name: "read_file" })
  await click("collapse")
  assert.notEqual(blocks[0], before, "The page was rebuilt")
  assert.equal(blocks[0].open, true)
  assert.equal(blocks[0].text.scrollTop, 240)
})
