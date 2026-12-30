/* No browser packages. Verify DOM API effects, not the implementation's text. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Element {
  constructor(tag, doc) {
    this.tagName = tag; this.ownerDocument = doc; this.nodeType = 1;
    this.children = []; this.attributes = {}; this.listeners = new Map(); this.value = "";
  }
  set innerHTML(_) { throw new Error("HTML parsing is forbidden in this test"); }
  append(...nodes) { for (const node of nodes) { this.children.push(node); node.parent = this; } }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(n => n !== this); }
  setAttribute(key, value) { this.attributes[key] = value; }
  getAttribute(key) { return this.attributes[key] ?? null; }
  removeAttribute(key) { delete this.attributes[key]; }
  addEventListener(key, fn) { this.listeners.set(key, fn); }
  removeEventListener(key, fn) { if (this.listeners.get(key) === fn) this.listeners.delete(key); }
  focus() { this.ownerDocument.focused = this; }
}
const doc = {
  readyState: "loading", callbacks: {}, containers: [], toggles: [],
  createElement(tag) { return new Element(tag, this); },
  addEventListener(name, callback) { this.callbacks[name] = callback; },
  querySelectorAll(selector) { return selector === "[data-synapse-demo]" ? this.containers : this.toggles; }
};
doc.documentElement = doc.createElement("html");
const window = {document: doc};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../js/composer.js"), "utf8"), {window});
const api = window.SynapseInput;
function submit(handle) {
  let prevented = false;
  const event = {preventDefault() { prevented = true; }};
  const result = handle.form.listeners.get("submit")(event);
  assert.equal(prevented, true);
  return result;
}
function child(handle, tag) { return handle.form.children.find(n => n.tagName === tag); }

(async function () {
  assert.equal(api.guardTextOnly("  hello  "), "hello");
  assert.throws(() => api.guardTextOnly({}), /Expected text/);
  assert.throws(() => api.createInput(null), /container/);
  const container = doc.createElement("section");
  let seen = [];
  const handle = api.createInput(container, {onSubmit(value) { seen.push(value); }});
  assert.equal(api.createInput(container), handle);
  assert.equal(child(handle, "label").htmlFor, handle.input.id);
  handle.input.value = "  "; await submit(handle);
  assert.equal(seen.length, 0);
  assert.equal(handle.input.getAttribute("aria-invalid"), "true");
  assert.equal(doc.focused, handle.input);
  handle.input.value = "  <img src=x onerror=alert(1)>  "; await submit(handle);
  assert.deepEqual(seen, ["<img src=x onerror=alert(1)>"]);
  assert.equal(child(handle, "output").textContent, seen[0]);
  assert.equal(handle.input.getAttribute("aria-invalid"), "false");
  handle.destroy(); handle.destroy();
  assert.equal(container.children.length, 0);
  assert.equal(handle.form.listeners.size, 0);
  assert.notEqual(api.createInput(container), handle);

  let resolve, count = 0;
  const asyncHost = doc.createElement("section");
  const asyncHandle = api.createInput(asyncHost, {onSubmit() { count++; return new Promise(done => { resolve = done; }); }});
  asyncHandle.input.value = "one";
  const waiting = submit(asyncHandle);
  await submit(asyncHandle);
  assert.equal(count, 1);
  assert.equal(asyncHandle.form.getAttribute("aria-busy"), "true");
  asyncHandle.destroy(); resolve(); await waiting;
  assert.equal(asyncHost.children.length, 0);

  const rejected = api.createInput(doc.createElement("section"), {onSubmit() { throw new Error("private details"); }});
  rejected.input.value = "valid"; await submit(rejected);
  assert.equal(rejected.input.getAttribute("aria-invalid"), "true");
  assert.equal(child(rejected, "output").textContent, undefined);
  assert.equal(rejected.form.getAttribute("aria-busy"), null);
  assert.equal(rejected.form.children.some(n => String(n.textContent).includes("private details")), false);

  doc.containers.push(doc.createElement("section"));
  doc.toggles.push(doc.createElement("button"));
  doc.callbacks.DOMContentLoaded();
  assert.equal(doc.containers[0].children.length, 1);
  doc.toggles[0].listeners.get("click")();
  assert.equal(doc.documentElement.getAttribute("data-bs-theme"), "dark");
  assert.equal(doc.toggles[0].getAttribute("aria-pressed"), "true");
  doc.toggles[0].listeners.get("click")();
  assert.equal(doc.documentElement.getAttribute("data-bs-theme"), "light");
  console.log("PASS: SynapseInput text, invalid/success/error/async lifecycle, automatic mount and theme contracts");
})().catch(error => { console.error(error); process.exitCode = 1; });
