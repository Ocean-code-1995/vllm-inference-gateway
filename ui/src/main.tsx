import { createRoot } from "react-dom/client";
import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "./style.css";
import { App } from "./App";
import { Console } from "./Console";
import { CollectionPage } from "./Handover";
const root = createRoot(document.getElementById("root")!);
if (document.querySelector("meta[name=collection-page]")) {
  let version = 0;
  function openLink() {
    const fragment = { current: location.hash.slice(1) };
    history.replaceState(null, "", location.pathname);
    root.render(<CollectionPage key={++version} fragment={fragment} />);
  }
  window.addEventListener("hashchange", openLink);
  openLink();
} else
  root.render(
    document.querySelector("meta[name=operator-console]") ? (
      <Console />
    ) : (
      <App />
    ),
  );
