// Tiny DOM helpers for building panels (no framework).
export function el(tag, attrs = {}, kids = []) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "html") n.innerHTML = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) n.setAttribute(k, v);
  }
  for (const c of [].concat(kids)) if (c != null) n.append(c.nodeType ? c : document.createTextNode(c));
  return n;
}
export function clear(n) {
  // release WebGL/Plotly contexts before dropping the nodes — otherwise each
  // 3-D (gl3d) plot leaks a GL context and the browser evicts the three.js one.
  if (n && n.querySelectorAll) {
    for (const p of n.querySelectorAll(".js-plotly-plot")) { try { window.Plotly?.purge(p); } catch (e) {} }
  }
  if (n && n.classList?.contains("js-plotly-plot")) { try { window.Plotly?.purge(n); } catch (e) {} }
  while (n.firstChild) n.removeChild(n.firstChild);
  return n;
}

// a labelled slider with a live value + onchange(value)
export function slider(label, { min, max, step, value, fmt, unit }, onInput) {
  fmt = fmt || ((v) => (+v).toFixed(step < 1 ? 2 : 0));
  const val = el("span", { class: "val" }, [fmt(value) + (unit ? " " + unit : "")]);
  const input = el("input", { type: "range", min, max, step, value });
  input.addEventListener("input", () => {
    val.textContent = fmt(input.value) + (unit ? " " + unit : "");
    onInput(parseFloat(input.value));
  });
  return el("div", { class: "field" }, [el("label", {}, [label]), input, val]);
}
export function num(label, { value, step = 1, unit }, onChange) {
  const input = el("input", { type: "number", step, value });
  input.addEventListener("change", () => onChange(parseFloat(input.value)));
  return el("div", { class: "field" }, [el("label", {}, [label]),
    el("div", { class: "row" }, [input, unit ? el("span", { class: "muted small" }, [unit]) : null])]);
}
export function segmented(options, value, onPick) {
  const seg = el("div", { class: "seg" });
  for (const o of options) {
    const b = el("button", { class: o.value === value ? "on" : "", text: o.label });
    b.addEventListener("click", () => { for (const c of seg.children) c.classList.remove("on"); b.classList.add("on"); onPick(o.value); });
    seg.append(b);
  }
  return seg;
}
export function metric(label, value, { sub, cls } = {}) {
  const bar = cls ? " " + cls.replace("m-", "m-i-") : "";
  return el("div", { class: "metric" + bar }, [
    el("div", { class: "m-label", text: label }),
    el("div", { class: "m-val " + (cls || ""), text: value }),
    sub ? el("div", { class: "m-sub", text: sub }) : null]);
}
export function kv(rows) {
  const t = el("table", { class: "kv" });
  for (const [k, v] of rows) t.append(el("tr", {}, [el("td", { class: "k", text: k }), el("td", { class: "v", text: v })]));
  return t;
}
export function h(title, extra) {
  return el("div", { class: "panel-h", html: title + (extra ? ` <span class="muted">${extra}</span>` : "") });
}
export function expl(summary, text) {
  return el("details", { class: "expl" }, [el("summary", { text: summary }), el("p", { text })]);
}
export function note(text, warn) { return el("div", { class: "note" + (warn ? " warn" : ""), text }); }
export function badge(kind) {
  const m = { verified: "verified", simulation: "sim", negative: "negative", partial: "partial" };
  return el("span", { class: "badge " + (m[kind] || "partial"), text: kind });
}
