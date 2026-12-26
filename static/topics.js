(() => {
  const colors = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#008080", "#9a6324", "#f032e6"];
  const svgEl = (tag, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
    return node;
  };

  const dialog = document.createElement("dialog");
  dialog.style.cssText = "width:min(640px,94vw);max-height:90vh;border:1px solid var(--border);border-radius:14px;background:var(--panel);color:var(--text);padding:20px";
  const title = document.createElement("h3");
  const body = document.createElement("div");
  const close = document.createElement("button");
  close.textContent = "Close";
  close.className = "link-btn";
  close.onclick = () => dialog.close();
  dialog.append(title, body, close);
  document.body.appendChild(dialog);

  const openBtn = document.createElement("button");
  openBtn.textContent = "Topic map";
  openBtn.className = "docs-toggle-btn";
  document.querySelector(".topbar-right").prepend(openBtn);

  openBtn.onclick = async () => {
    const doc = state.activeDoc;
    title.textContent = doc || "Select a document first.";
    body.textContent = doc ? "Building topic map..." : "";
    dialog.showModal();
    if (!doc) return;

    try {
      const res = await fetch(`/topics/${encodeURIComponent(doc)}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail);

      const svg = svgEl("svg", { viewBox: "0 0 600 400", width: "100%" });
      data.points.forEach((p) => {
        const dot = svgEl("circle", {
          cx: 15 + p.x * 570, cy: 15 + p.y * 370, r: 6,
          fill: colors[p.topic], opacity: 0.75,
        });
        dot.style.cursor = "pointer";
        const tip = svgEl("title", {});
        tip.textContent = `${data.topics[p.topic]}, page ${p.page}`;
        dot.appendChild(tip);
        dot.onclick = () => { dialog.close(); openDocument(doc, p.page, true); };
        svg.appendChild(dot);
      });

      const legend = data.topics.map((name, i) => {
        const item = document.createElement("div");
        item.textContent = `● ${name}`;
        item.style.color = colors[i];
        return item;
      });
      body.replaceChildren(svg, ...legend);
    } catch (e) {
      body.textContent = e.message || "Could not build the topic map.";
    }
  };
})();