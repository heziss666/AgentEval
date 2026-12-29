// One accessible tooltip per reader. Keep evidence, missing values and units inline.
function helpText(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}
function hint(text, label = "查看说明") {
  return (
    '<button type="button" class="reader-hint" data-help="' +
    helpText(text) +
    '" aria-label="' +
    helpText(label) +
    '">?</button>'
  );
}
function term(label, text) {
  return (
    '<span class="reader-term" tabindex="0" data-help="' +
    helpText(text) +
    '">' +
    helpText(label) +
    "</span>"
  );
}
function attachHelp(root) {
  const tip = document.createElement("div");
  tip.id = "reader-tip";
  tip.className = "reader-tooltip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  root.parentNode.appendChild(tip);
  let active,
    pinned = false;
  function close() {
    active?.removeAttribute("aria-describedby");
    active = null;
    pinned = false;
    tip.hidden = true;
  }
  function open(node) {
    if (!node || (pinned && active !== node)) return;
    if (active !== node) close();
    active = node;
    tip.textContent = node.dataset.help;
    tip.hidden = false;
    node.setAttribute("aria-describedby", tip.id);
    const rect = node.getBoundingClientRect();
    const box = tip.getBoundingClientRect();
    const x = Math.min(
      innerWidth - box.width - 14,
      Math.max(12, rect.left + rect.width / 2 - box.width / 2),
    );
    const y =
      rect.bottom + box.height + 14 <= innerHeight
        ? rect.bottom + 8
        : Math.max(8, rect.top - box.height - 8);
    tip.style.left = x + "px";
    tip.style.top = y + "px";
  }
  const target = (e) => e.target.closest?.("[data-help]");
  root.addEventListener("pointerover", (e) => {
    if (e.pointerType !== "touch") open(target(e));
  });
  root.addEventListener("pointerout", (e) => {
    if (
      !pinned &&
      active &&
      target(e) === active &&
      !active.contains(e.relatedTarget)
    )
      close();
  });
  root.addEventListener("focusin", (e) => {
    close();
    open(target(e));
  });
  root.addEventListener("focusout", close);
  root.addEventListener(
    "click",
    (e) => {
      const n = target(e);
      if (!n) {
        close();
        return;
      }
      if (n.closest("a,summary") && !n.matches("button")) return;
      e.preventDefault();
      e.stopPropagation();
      if (pinned && n === active) close();
      else {
        close();
        open(n);
        pinned = true;
      }
    },
    true,
  );
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
    if (
      (e.key === "Enter" || e.key === " ") &&
      target(e)?.matches(".reader-term")
    ) {
      e.preventDefault();
      target(e).click();
    }
  });
  window.addEventListener("scroll", close, true);
  window.addEventListener("resize", close);
  const outside = (e) => {
    if (!e.composedPath().includes(root)) close();
  };
  document.addEventListener("pointerdown", outside, true);
  return () => {
    close();
    tip.remove();
    window.removeEventListener("scroll", close, true);
    window.removeEventListener("resize", close);
    document.removeEventListener("pointerdown", outside, true);
  };
}
