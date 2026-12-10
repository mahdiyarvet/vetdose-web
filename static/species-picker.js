/* Species picker with a photo beside every species.
 * A native <select> cannot show pictures, so the real #speciesSelect stays in the page (app.js reads and
 * writes it exactly as before) but is hidden; this builds a button and a list from its options and
 * writes the choice back with a "change" event. Keyboard: arrows, Home/End, Enter/Space, Escape. */
(function () {
  const t = (fa, en) => (document.body.dataset.lang === "en" ? en : fa);
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  function init() {
    const sel = document.getElementById("speciesSelect");
    const btn = document.getElementById("speciesPickerBtn");
    const list = document.getElementById("speciesPickerList");
    if (!sel || !btn || !list) return;
    let open = false;

    const photo = (name) => (name ? speciesIconByName(name) : "");
    const options = () => [...list.querySelectorAll('[role="option"]')];

    function render() {
      const parts = [];
      for (const node of sel.children) {
        if (node.tagName === "OPTGROUP") {
          parts.push(`<li class="sp-group" role="presentation">${esc(node.label)}</li>`);
          for (const o of node.children) parts.push(item(o));
        } else if (node.value !== "") parts.push(item(node));
      }
      list.innerHTML = parts.join("");
      sync();
    }
    function item(o) {
      return `<li role="option" id="sp-opt-${o.value}" data-value="${o.value}" aria-selected="${o.value === sel.value}">` +
             `${photo(o.dataset.icon)}<span class="sp-label">${esc(o.textContent)}</span></li>`;
    }
    function sync() {
      const o = sel.selectedOptions[0];
      const chosen = o && o.value !== "";
      btn.innerHTML = chosen
        ? `${photo(o.dataset.icon)}<span class="sp-label">${esc(o.textContent)}</span>`
        : `<span class="sp-label sp-placeholder">${esc(o ? o.textContent : t("گونه را انتخاب کنید…", "Choose the species…"))}</span>`;
      btn.disabled = sel.disabled || !sel.options.length;
      options().forEach((li) => li.setAttribute("aria-selected", String(li.dataset.value === sel.value)));
    }
    function show(focusValue) {
      if (btn.disabled) return;
      open = true; list.hidden = false; btn.setAttribute("aria-expanded", "true");
      const all = options();
      const target = all.find((li) => li.dataset.value === focusValue) || all.find((li) => li.dataset.value === sel.value) || all[0];
      focus(target);
    }
    function hide(returnFocus) {
      if (!open) return;
      open = false; list.hidden = true; btn.setAttribute("aria-expanded", "false");
      list.removeAttribute("aria-activedescendant");
      if (returnFocus) btn.focus();
    }
    function focus(li) {
      options().forEach((x) => x.classList.toggle("active", x === li));
      if (!li) return;
      list.setAttribute("aria-activedescendant", li.id);
      list.focus({ preventScroll: true });
      li.scrollIntoView({ block: "nearest" });
    }
    function choose(li) {
      if (!li) return;
      if (sel.value !== li.dataset.value) {
        sel.value = li.dataset.value;
        sel.dispatchEvent(new Event("change", { bubbles: true }));
      }
      sync();
      hide(true);
    }

    btn.addEventListener("click", () => (open ? hide(true) : show()));
    btn.addEventListener("keydown", (e) => {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) { e.preventDefault(); show(); }
    });
    list.addEventListener("click", (e) => choose(e.target.closest('[role="option"]')));
    list.addEventListener("mousemove", (e) => {
      const li = e.target.closest('[role="option"]');
      if (li && !li.classList.contains("active")) options().forEach((x) => x.classList.toggle("active", x === li));
    });
    list.addEventListener("keydown", (e) => {
      const all = options(); const i = all.findIndex((x) => x.classList.contains("active"));
      const go = (j) => { e.preventDefault(); focus(all[Math.max(0, Math.min(all.length - 1, j))]); };
      if (e.key === "ArrowDown") go(i + 1);
      else if (e.key === "ArrowUp") go(i - 1);
      else if (e.key === "Home") go(0);
      else if (e.key === "End") go(all.length - 1);
      else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(all[i]); }
      else if (e.key === "Escape") { e.preventDefault(); hide(true); }
      else if (e.key === "Tab") hide(false);
    });
    document.addEventListener("pointerdown", (e) => {
      if (open && !list.contains(e.target) && !btn.contains(e.target)) hide(false);
    });

    sel.addEventListener("change", sync);
    // app.js rebuilds the options for every drug and language; follow it
    new MutationObserver(render).observe(sel, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
