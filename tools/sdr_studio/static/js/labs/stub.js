import { el, clear, note } from "../ui.js";

// A placeholder lab that still shows the shared scene summary — used for tools
// whose UI is planned but whose engine hooks exist. Honest about status.
export function makeStub(id, name, icon, tag, desc, status = "planned") {
  return {
    id, name, icon, tag, mode: "3d",
    panel(ctx) {
      const p = clear(ctx.els.params);
      p.append(el("div", { class: "lab-title", text: name }));
      p.append(el("div", { class: "lab-desc", text: desc }));
      p.append(note(`Status: ${status}. The shared scene & numerical engine support this; the interactive panel is not in this release. See the feature-status list in the docs.`, true));
      clear(ctx.els.results);
    },
    update() {},
  };
}
