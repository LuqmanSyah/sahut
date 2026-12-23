import { createRoot } from "react-dom/client";
import { controller } from "./controller";
import css from "./styles.css?inline";
import { Widget } from "./ui/Widget";

const script = document.currentScript;
if (script instanceof HTMLScriptElement) {
  const origin = new URL(script.dataset.apiUrl || script.src, document.baseURI)
    .origin;
  function mount() {
    if (document.querySelector("[data-sahut-widget]")) return;
    const host = document.createElement("div");
    host.dataset.sahutWidget = "";
    host.lang = "id";
    document.body.append(host);
    const root = host.attachShadow({ mode: "open" });
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    root.adoptedStyleSheets = [sheet];
    createRoot(root).render(<Widget chat={controller(origin)} root={root} />);
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount, { once: true });
}
