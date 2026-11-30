function initEndnotePreviews() {
  const references = document.querySelectorAll('.markdown-body sup a[href^="#endnote-"]');
  if (!references.length) return;

  const preview = document.createElement("span");
  preview.className = "endnote-preview";
  preview.id = "endnote-preview";
  preview.setAttribute("role", "tooltip");
  preview.hidden = true;
  document.body.append(preview);

  let activeReference;
  function hide() {
    activeReference?.removeAttribute("aria-describedby");
    activeReference = undefined;
    preview.hidden = true;
  }

  references.forEach(reference => {
    const note = document.getElementById(reference.hash.slice(1));
    if (!note) return;

    function show() {
      hide();
      activeReference = reference;
      preview.textContent = note.textContent.trim();
      reference.setAttribute("aria-describedby", preview.id);
      preview.hidden = false;
      const anchor = reference.getBoundingClientRect();
      const box = preview.getBoundingClientRect();
      const viewportWidth = document.documentElement.clientWidth;
      preview.style.left = `${Math.max(8, Math.min(anchor.left, viewportWidth - box.width - 8))}px`;
      preview.style.top = `${anchor.top >= box.height + 8 ? anchor.top - box.height - 6 : anchor.bottom + 6}px`;
    }

    reference.addEventListener("pointerenter", event => {
      if (event.pointerType !== "touch") show();
    });
    reference.addEventListener("pointerleave", () => {
      if (activeReference === reference && !reference.matches(":focus-visible")) hide();
    });
    reference.addEventListener("focus", () => {
      if (reference.matches(":focus-visible")) show();
    });
    reference.addEventListener("blur", () => {
      if (activeReference === reference) hide();
    });
    reference.addEventListener("click", hide);
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape") hide();
  });
  window.addEventListener("scroll", hide, {passive: true});
  window.addEventListener("resize", hide);
}

document.addEventListener("DOMContentLoaded", async () => {
  const root = document.documentElement;
  const toggle = document.querySelector("#theme-toggle");

  function setTheme(theme) {
    root.dataset.theme = theme;
    if (toggle) {
      toggle.textContent = theme === "dark" ? "☀" : "☾";
      toggle.setAttribute("aria-label", theme === "dark" ? "라이트 테마로 변경" : "다크 테마로 변경");
    }
    localStorage.setItem("theme", theme);
  }

  const preferred = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  setTheme(preferred);
  toggle?.addEventListener("click", () => setTheme(root.dataset.theme === "dark" ? "light" : "dark"));
  initEndnotePreviews();

  if (window.Prism) Prism.highlightAll();
  if (window.mermaid) {
    mermaid.initialize({ startOnLoad: false, theme: root.dataset.theme === "dark" ? "dark" : "default" });
    const nodes = document.querySelectorAll(".mermaid");
    if (nodes.length) await mermaid.run({ nodes });
  }
});
