import assert from "node:assert/strict"
import test from "node:test"
import { setImmediate as settle } from "node:timers/promises"

// The browser keeps one focused textarea while the page around it is patched, and the patch leaves its
// value alone. This stand-in does the same: only desktop.js itself can change what the composer shows.
test("the focused composer empties once a message or a steer is accepted, and keeps newer typing", async () => {
  const handlers = {}, calls = []
  const addEventListener = (name, fn) => { handlers[name] = fn }
  globalThis.HTMLElement = class { closest() { return null } matches() { return false } }
  globalThis.HTMLInputElement = class extends HTMLElement {}
  globalThis.HTMLTextAreaElement = class extends HTMLElement {}
  let writes = 0, shown = ""
  const field = Object.assign(new HTMLTextAreaElement(), {
    id: "draft", style: {}, scrollHeight: 20, selectionStart: 0, selectionEnd: 0, focus() {},
    setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end },
  })
  Object.defineProperty(field, "value", { get: () => shown, set(value) { writes++; shown = value } })
  const app = { addEventListener, innerHTML: "" }
  const held = []
  const replies = {
    environment: { profile: "default", profiles: [{ name: "default", configured: true, omh: true }], hermes: true },
    connect: { model: "local", provider: "local" },
    "session.list": { sessions: [{ id: "A", title: "Alpha", resumable: true }] },
    "session.resume": { session_id: "live", stored_id: "A", history: [{ role: "user", text: "Earlier" }] },
  }
  const reply = ({ id, method }) => handlers["omh-message"]({ payload: { id, result: replies[method] || {} } })
  const core = {
    async invoke(name, { request } = {}) {
      if (name !== "send") return {}
      calls.push(request)
      if (["prompt.submit", "session.steer"].includes(request.method)) held.push(request)
      else reply(request)
    },
  }
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { platform: "MacIntel" } })
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: { getItem: key => key.startsWith("omh.desktop.displayName") ? "" : null, setItem() {}, removeItem() {} },
  })
  globalThis.window = { addEventListener, __TAURI__: { event: { listen: addEventListener }, core } }
  globalThis.innerHeight = 900
  globalThis.document = {
    addEventListener, documentElement: { addEventListener }, activeElement: field, hasFocus: () => true,
    getElementById: id => id === "draft" ? field : null,
    querySelectorAll: () => [],
    querySelector: key => key === "#app" ? app : key === "#draft" && app.innerHTML.includes('id="draft"') ? field : undefined,
  }
  globalThis.matchMedia = () => ({ matches: true, addEventListener })
  globalThis.cancelAnimationFrame = () => {}

  await import("../ui/desktop.js")
  await settle()
  const click = async action => {
    handlers.click({ target: { closest: () => ({ dataset: { action } }) } })
    await settle()
  }
  const type = value => {
    shown = value
    field.selectionStart = field.selectionEnd = value.length
    handlers.input({ target: field })
  }
  const press = async (key, more = {}) => {
    handlers.keydown({ key, target: field, preventDefault() {}, ...more })
    await settle()
  }
  const emit = (event, params = {}) =>
    handlers["omh-message"]({ payload: { event, params: { session_id: "live", ...params } } })
  const accept = async () => { reply(held.shift()); await settle() }
  await click("session:0")

  type("Hello there")
  await press("Enter")
  assert.equal(held[0]?.params.text, "Hello there")
  assert.equal(shown, "Hello there", "Keep the text until Hermes has taken it")
  await accept()
  assert.equal(shown, "")

  type("First")
  await press("Enter")
  type("First and more")
  await accept()
  assert.equal(shown, "First and more", "Typing during the send stays")

  // A draft that already matches is not written again, so the caret and the undo history stay.
  emit("message.start", { turn_id: "t" })
  writes = 0
  await press("Enter")
  assert.equal(writes, 0)
  await accept()
  assert.equal(calls.filter(call => call.method === "session.steer").length, 1)
  assert.equal(shown, "")
  // Carriage returns never survive in a textarea. They must not look like a change.
  type("One\r\ntwo")
  shown = "One\ntwo"
  writes = 0
  await click("collapse")
  assert.equal(writes, 0)
})
