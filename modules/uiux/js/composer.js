/* Local form enhancement. No dependencies, requests, persistence or HTML parsing. */
(function (global) {
  "use strict";
  let serial = 0;
  const mounted = new WeakMap();

  function guardTextOnly(value) {
    if (typeof value !== "string") throw new TypeError("Expected text");
    return value.trim();
  }

  function createInput(container, options = {}) {
    if (!container || container.nodeType !== 1 || !container.ownerDocument) {
      throw new TypeError("Expected an element container");
    }
    if (!options || typeof options !== "object" || Array.isArray(options) ||
        (options.onSubmit !== undefined && typeof options.onSubmit !== "function")) {
      throw new TypeError("Expected optional onSubmit function");
    }
    if (mounted.has(container)) return mounted.get(container);
    const doc = container.ownerDocument;
    const form = doc.createElement("form");
    form.className = "synapse-composer";
    form.noValidate = true;
    form.setAttribute("data-local-note", "");
    const label = doc.createElement("label");
    const input = doc.createElement("input");
    const help = doc.createElement("p");
    const row = doc.createElement("div");
    const button = doc.createElement("button");
    const status = doc.createElement("p");
    const preview = doc.createElement("output");
    const id = "synapse-message-" + (++serial);
    label.className = "form-label fw-semibold";
    label.htmlFor = id;
    label.textContent = "预览内容 / Preview text";
    input.id = id;
    input.name = "message";
    input.type = "text";
    input.required = true;
    input.maxLength = 2000;
    input.className = "form-control";
    input.setAttribute("aria-describedby", id + "-help " + id + "-status");
    help.id = id + "-help";
    help.className = "small synapse-muted mt-2";
    help.textContent = "最多 2000 字符。仅在此页面预览，不上传或保存。";
    row.className = "d-flex gap-2 align-items-stretch";
    button.type = "submit";
    button.className = "btn btn-primary flex-shrink-0";
    button.textContent = "本地预览";
    status.id = id + "-status";
    status.className = "small mt-3 mb-2";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.textContent = "尚无预览。输入内容后选择“本地预览”。";
    preview.className = "synapse-preview d-block border rounded p-3";
    preview.setAttribute("aria-label", "本地预览结果");
    row.append(input, button);
    form.append(label, row, help, status, preview);
    container.append(form);
    let destroyed = false;
    let busy = false;

    function announce(message, invalid) {
      status.textContent = message;
      input.setAttribute("aria-invalid", invalid ? "true" : "false");
    }

    async function submit(event) {
      event.preventDefault();
      if (destroyed || busy) return;
      const text = guardTextOnly(input.value);
      if (!text || text.length > 2000) {
        announce("请输入 1–2000 字符的内容。", true);
        input.focus();
        return;
      }
      busy = true;
      button.disabled = true;
      form.setAttribute("aria-busy", "true");
      announce("正在准备本地预览…", false);
      try {
        if (options.onSubmit) await options.onSubmit(text);
        if (!destroyed) {
          preview.textContent = text;
          announce("预览已更新。内容仍只在此页面。", false);
        }
      } catch (_) {
        if (!destroyed) announce("未能完成预览，请检查输入后重试。", true);
      } finally {
        busy = false;
        if (!destroyed) {
          button.disabled = false;
          form.removeAttribute("aria-busy");
        }
      }
    }

    form.addEventListener("submit", submit);
    const handle = Object.freeze({input, form, destroy() {
      if (destroyed) return;
      destroyed = true;
      form.removeEventListener("submit", submit);
      form.remove();
      mounted.delete(container);
    }});
    mounted.set(container, handle);
    return handle;
  }

  function start() {
    const doc = global.document;
    for (const container of doc.querySelectorAll("[data-synapse-demo]")) createInput(container);
    for (const button of doc.querySelectorAll("[data-theme-toggle]")) {
      button.addEventListener("click", function () {
        const dark = doc.documentElement.getAttribute("data-bs-theme") !== "dark";
        doc.documentElement.setAttribute("data-bs-theme", dark ? "dark" : "light");
        button.setAttribute("aria-pressed", dark ? "true" : "false");
        button.textContent = dark ? "切换浅色 / Light" : "切换深色 / Dark";
      });
    }
  }
  global.SynapseInput = Object.freeze({createInput, guardTextOnly});
  if (global.document.readyState === "loading") {
    global.document.addEventListener("DOMContentLoaded", start, {once: true});
  } else start();
})(window);
