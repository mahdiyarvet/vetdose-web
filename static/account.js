// VetDose Pro — sign-up, password and profile pages
(function () {
  const all = sel => [...document.querySelectorAll(sel)];
  const $ = id => document.getElementById(id);
  let lang = "fa";
  try { if (localStorage.getItem("vd_lang") === "en") lang = "en"; } catch (e) {}

  // Persian and Arabic digits typed on a phone keyboard -> 0-9
  const latin = text => text.replace(/[۰-۹٠-٩]/g, d => String(d.charCodeAt(0) & 0xF));

  function applyLang() {
    document.body.dataset.lang = lang;
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "fa" ? "rtl" : "ltr";
    document.title = (lang === "fa" ? document.body.dataset.titleFa : document.body.dataset.titleEn) + " — VetDose Pro";
    all("[data-fa][data-en]").forEach(el => { el.textContent = el.dataset[lang]; });
    all("[data-eye]").forEach(eye => {
      const shown = eye.getAttribute("aria-pressed") === "true";
      eye.setAttribute("aria-label", lang === "fa" ? (shown ? "پنهان کردن رمز عبور" : "نمایش رمز عبور")
                                                   : (shown ? "Hide password" : "Show password"));
    });
    all("[data-date]").forEach(el => {
      el.textContent = new Date(el.dataset.date).toLocaleDateString(lang === "fa" ? "fa-IR" : "en-GB",
        {year: "numeric", month: "long", day: "numeric"});
    });
  }

  $("langToggle").addEventListener("click", () => {
    lang = lang === "fa" ? "en" : "fa";
    try { localStorage.setItem("vd_lang", lang); } catch (e) {}
    applyLang();
  });

  all("[data-eye]").forEach(eye => eye.addEventListener("click", () => {
    const input = $(eye.dataset.eye);
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    eye.setAttribute("aria-pressed", String(show));
    eye.querySelector("i").className = "ti " + (show ? "ti-eye-off" : "ti-eye");
    applyLang();
    input.focus();
  }));

  // the free server may take a moment: show that something is happening, and send only once
  all("form[data-busy]").forEach(form => form.addEventListener("submit", () => {
    const btn = form.querySelector(".login-submit");
    const icon = btn.querySelector("i");
    btn.dataset.icon = icon.className;
    btn.disabled = true;
    btn.classList.add("busy");
    icon.className = "ti ti-loader-2";
  }));
  // coming back with the browser's back button must not leave the button stuck
  window.addEventListener("pageshow", () => {
    all(".login-submit.busy").forEach(btn => {
      btn.disabled = false;
      btn.classList.remove("busy");
      btn.querySelector("i").className = btn.dataset.icon;
    });
  });

  // the SMS code: send as soon as the five digits are in
  const code = $("code");
  if (code) {
    code.addEventListener("input", () => {
      code.value = latin(code.value).replace(/[^0-9]/g, "").slice(0, 5);
      if (code.value.length === 5 && !code.form.querySelector(".login-submit").disabled) code.form.requestSubmit();
    });
  }

  // "send again" waits out the 90 seconds the server insists on
  const resend = $("resend");
  if (resend) {
    let left = Number(resend.dataset.wait) || 0;
    const tick = () => {
      resend.disabled = left > 0;
      $("countdown").textContent = left > 0 ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : "";
      if (left-- > 0) setTimeout(tick, 1000);
    };
    tick();
  }

  // no access yet: the copy of the app an earlier user left on this device must not open either
  if ($("noAccess") && window.caches) {
    caches.keys().then(keys => Promise.all(keys.map(key => caches.delete(key)))).catch(() => {});
  }

  applyLang();
})();
