function initCodeNoteLinks() {
  document.querySelectorAll('.markdown-body pre code').forEach(code => {
    const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
    const targets = [];
    let node;
    while ((node = walker.nextNode())) {
      if (/\[([a-z0-9-]+)\](?:\(#note-([a-z0-9-]+)\))?/.test(node.nodeValue)) {
        targets.push(node);
      }
    }
    targets.forEach(textNode => {
      const fragment = document.createDocumentFragment();
      const text = textNode.nodeValue;
      const pattern = /\[([a-z0-9-]+)\](?:\(#note-([a-z0-9-]+)\))?/g;
      let lastIndex = 0;
      let match;
      while ((match = pattern.exec(text))) {
        if (match.index > lastIndex) {
          fragment.append(text.slice(lastIndex, match.index));
        }
        const noteId = match[2] || match[1];
        if (!document.getElementById(`note-${noteId}`)) {
          fragment.append(match[0]);
          lastIndex = pattern.lastIndex;
          continue;
        }
        const sup = document.createElement('sup');
        sup.id = `note-ref-${noteId}`;
        const link = document.createElement('a');
        link.href = `#note-${noteId}`;
        link.className = 'inline-note-ref code-note-ref';
        link.setAttribute('aria-label', `해설 ${match[1]}`);
        link.textContent = `[${match[1]}]`;
        sup.append(link);
        fragment.append(sup);
        lastIndex = pattern.lastIndex;
      }
      if (lastIndex < text.length) {
        fragment.append(text.slice(lastIndex));
      }
      textNode.replaceWith(fragment);
    });
  });
}

function initCodeNoteBackLinks() {
  document.querySelectorAll('.markdown-body a.inline-note-back[href^="#note-ref-"]').forEach(backLink => {
    backLink.addEventListener('click', event => {
      const target = document.getElementById(backLink.hash.slice(1));
      const pre = target?.closest('pre');
      if (!target || !pre) return;

      event.preventDefault();
      const headerHeight = document.querySelector('.site-header')?.offsetHeight || 68;
      const availableHeight = window.innerHeight - headerHeight - 28;
      const scrollDestination = pre.offsetHeight <= availableHeight ? pre : target;
      const top = scrollDestination.getBoundingClientRect().top + window.scrollY - headerHeight - 24;

      window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
      history.pushState(null, '', backLink.hash);
    });
  });
}

function initEndnotePreviews() {
  const references = document.querySelectorAll('.markdown-body sup a[href^="#endnote-"], .markdown-body sup a[href^="#note-"]');
  if (!references.length) return;

  document.getElementById("endnote-preview")?.remove();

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
  if (window.Prism) {
    Prism.hooks.add("complete", () => {
      initCodeNoteLinks();
      initEndnotePreviews();
    });
    Prism.highlightAll();
  }
  initCodeNoteLinks();
  initCodeNoteBackLinks();
  initEndnotePreviews();

  document.querySelectorAll('[data-budget-gauge]').forEach(gauge => {
    const buttons = gauge.querySelectorAll('[data-budget-index]');
    function select(button) {
      buttons.forEach(control => {
        const selected = control.dataset.budgetIndex === button.dataset.budgetIndex;
        control.classList.toggle('is-selected', selected);
        control.setAttribute('aria-pressed', String(selected));
      });
      gauge.querySelector('[data-budget-label]').textContent = button.dataset.label;
      gauge.querySelector('[data-budget-hours]').textContent = button.dataset.hours;
      gauge.querySelector('[data-budget-share]').textContent = `주간 예산의 ${button.dataset.share}%`;
      gauge.style.setProperty('--selected-color', getComputedStyle(button).getPropertyValue('--liquid-color'));
    }
    buttons.forEach(button => {
      button.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') select(button); });
      button.addEventListener('focus', () => select(button));
      button.addEventListener('click', () => select(button));
    });
    gauge.querySelector('.budget-controls').addEventListener('keydown', event => {
      const controls = [...gauge.querySelectorAll('.budget-swatch')];
      const index = controls.indexOf(document.activeElement);
      if (index >= 0 && ['ArrowLeft', 'ArrowRight'].includes(event.key)) {
        event.preventDefault();
        controls[(index + (event.key === 'ArrowLeft' ? -1 : 1) + controls.length) % controls.length].focus();
      }
    });
  });

  const archives = document.querySelectorAll('[data-project-archive]');
  if (archives.length) {
    try {
      const response = await fetch('/posts.json', {cache:'no-cache'});
      if (!response.ok) throw new Error('Could not load public records');
      const posts = await response.json();
      archives.forEach(container => window.BlogCalendar.mountProject(container, posts));
    } catch (error) {
      archives.forEach(container => { container.textContent = '공개 기록을 불러오지 못했습니다. 잠시 후 새로고침해 주세요.'; });
      console.error(error);
    }
  }

  if (window.renderMathInElement) {
    document.querySelectorAll(".markdown-body .math-block, .markdown-body .math-inline").forEach(el => {
      renderMathInElement(el, {
        delimiters: [
          { left: "$$", right: "$$", display: true },
          { left: "$", right: "$", display: false },
        ],
        throwOnError: false,
      });
    });
  }
  if (window.mermaid) {
    mermaid.initialize({ startOnLoad: false, theme: root.dataset.theme === "dark" ? "dark" : "default" });
    const nodes = document.querySelectorAll(".mermaid");
    if (nodes.length) await mermaid.run({ nodes });
  }
});
