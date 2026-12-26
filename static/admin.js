// VetDose Pro — user management (admin only; the server and the database both check that)
(function () {
  const $ = id => document.getElementById(id);
  const ME = document.body.dataset.me;
  let lang = "fa";
  try { if (localStorage.getItem("vd_lang") === "en") lang = "en"; } catch (e) {}
  const t = (fa, en) => lang === "fa" ? fa : en;
  let users = [], payments = null;

  const EDUCATION = {
    diploma: ["دیپلم", "High school"], associate: ["کاردانی", "Associate"], bachelor: ["کارشناسی", "Bachelor's"],
    master: ["کارشناسی ارشد", "Master's"], dvm_student: ["دانشجوی دامپزشکی", "Vet student"],
    dvm: ["DVM", "DVM"], specialist: ["دکترای تخصصی", "Specialist / PhD"], other: ["سایر", "Other"],
  };

  const ERRORS = {
    bad_username: ["نام کاربری درست نیست: فقط حروف کوچک انگلیسی، عدد، نقطه، خط تیره یا زیرخط، ۳ تا ۴۰ حرف.",
                   "Invalid username: lowercase English letters, digits, dot, dash or underscore, 3–40 characters."],
    short_password: ["رمز باید دست‌کم ۸ حرف باشد.", "The password must be at least 8 characters."],
    not_yourself: ["حساب خودتان را نمی‌توانید غیرفعال یا حذف کنید.", "You cannot disable or delete your own account."],
    no_user: ["این کاربر پیدا نشد.", "User not found."],
    not_admin: ["دسترسی مدیر ندارید. دوباره وارد شوید.", "You are not an admin. Please sign in again."],
    unavailable: ["سرور حساب‌ها در دسترس نیست. کمی بعد دوباره امتحان کنید.", "The account server is not reachable. Try again shortly."],
  };
  const errorText = code => (ERRORS[code] ? t(...ERRORS[code]) : t("خطا: ", "Error: ") + code);

  async function api(path, body) {
    const opts = body === undefined ? {} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    };
    let r;
    try { r = await fetch("/api/admin/" + path, opts); }
    catch (e) { throw new Error("unavailable"); }
    if (r.status === 401) { location.href = "/login"; throw new Error("not_admin"); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || String(r.status));
    return data;
  }

  // ── Passwords: easy to read out on the phone (no 0/O, 1/l/I) ──
  function makePassword() {
    const lower = "abcdefghjkmnpqrstuvwxyz", upper = "ABCDEFGHJKLMNPQRSTUVWXYZ", digits = "23456789";
    const pick = (set, n) => {
      const a = new Uint32Array(n); crypto.getRandomValues(a);
      return [...a].map(x => set[x % set.length]).join("");
    };
    return `${pick(lower, 4)}-${pick(digits, 4)}-${pick(upper, 4)}`;
  }

  // ── Dates: Persian calendar in Persian ──
  // a calendar day: Persian (Solar Hijri) or English
  function day(iso) {
    return new Date(iso).toLocaleDateString(lang === "fa" ? "fa-IR" : "en-GB", {year: "numeric", month: "long", day: "numeric"});
  }
  function when(iso) {
    if (!iso) return t("هرگز", "never");
    const d = new Date(iso), days = Math.floor((Date.now() - d) / 864e5);
    const rel = new Intl.RelativeTimeFormat(lang === "fa" ? "fa-IR" : "en", {numeric: "auto"});
    if (days < 1) {
      const hours = Math.floor((Date.now() - d) / 36e5);
      return hours < 1 ? t("همین الان", "just now") : rel.format(-hours, "hour");
    }
    if (days < 30) return rel.format(-days, "day");
    return d.toLocaleDateString(lang === "fa" ? "fa-IR" : "en-GB", {year: "numeric", month: "short", day: "numeric"});
  }
  const num = n => n.toLocaleString(lang === "fa" ? "fa-IR" : "en");

  function toast(text, bad) {
    const el = $("toast");
    el.textContent = text;
    el.classList.toggle("bad", !!bad);
    el.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { el.hidden = true; }, 3500);
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); toast(t("کپی شد.", "Copied.")); }
    catch (e) { toast(t("کپی نشد؛ متن را دستی انتخاب کنید.", "Could not copy; select the text by hand."), true); }
  }

  // ── Stats and list ──
  function renderStats() {
    const week = Date.now() - 7 * 864e5;
    $("statUsers").textContent = num(users.length);
    $("statActive").textContent = num(users.filter(u => u.is_active).length);
    $("statWeek").textContent = num(users.filter(u => u.last_seen && new Date(u.last_seen) > week).length);
    $("statDevices").textContent = num(users.reduce((s, u) => s + (u.sessions || 0), 0));
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function button(icon, label, cls, onClick) {
    const b = el("button", "admin-btn " + (cls || ""));
    b.type = "button";
    b.innerHTML = `<i class="ti ti-${icon}" aria-hidden="true"></i>`;
    b.append(el("span", "", label));
    b.addEventListener("click", onClick);
    return b;
  }

  function renderList() {
    const q = $("search").value.trim().toLowerCase();
    const list = $("userList");
    list.innerHTML = "";
    const shown = users.filter(u => !q || u.username.includes(q) || (u.display_name || "").toLowerCase().includes(q)
      || (u.email || "").toLowerCase().includes(q));
    $("listStatus").textContent = users.length && !shown.length ? t("کاربری با این جستجو پیدا نشد.", "No user matches.") : "";
    for (const u of shown) list.append(userRow(u));
  }

  function userRow(u) {
    const li = el("li", "admin-user" + (u.is_active ? "" : " off"));
    const top = el("div", "admin-user-top");
    const avatar = el("div", "admin-avatar", (u.display_name || u.username).trim().charAt(0).toUpperCase());
    const who = el("div", "admin-who");
    const name = el("div", "admin-name", u.display_name || u.username);
    const badges = el("span", "admin-badges");
    if (u.is_admin) badges.append(el("span", "badge admin", t("مدیر", "admin")));
    if (u.username === ME) badges.append(el("span", "badge", t("شما", "you")));
    if (!u.is_active) badges.append(el("span", "badge off", t("غیرفعال", "disabled")));
    if (u.locked) badges.append(el("span", "badge warn", t("قفل موقت", "locked")));
    if (u.access_until && new Date(u.access_until) <= new Date()) badges.append(el("span", "badge off", t("دوره تمام شده", "access ended")));
    if (u.awaiting_payment) badges.append(el("span", "badge warn", t("منتظر خرید", "not paid yet")));
    name.append(badges);
    const handle = el("div", "admin-handle", "@" + u.username);
    handle.dir = "ltr";
    who.append(name, handle);
    top.append(avatar, who);

    const meta = el("div", "admin-meta");
    meta.append(
      el("span", "", t("آخرین ورود: ", "Last sign-in: ") + when(u.last_login)),
      el("span", "", t("آخرین فعالیت: ", "Last active: ") + when(u.last_seen)),
      el("span", "", t("دستگاه‌ها: ", "Devices: ") + num(u.sessions || 0)),
      el("span", "", t("ساخته‌شده: ", "Created: ") + when(u.created_at)),
    );
    if (u.access_until) meta.append(el("span", "", t("دسترسی تا: ", "Access until: ") + day(u.access_until)));
    if (u.email) meta.append(el("span", "", t("ایمیل: ", "E-mail: ") + u.email));
    if (u.profile) {   // people who signed up themselves
      const education = EDUCATION[u.profile.education] || [u.profile.education, u.profile.education];
      meta.append(el("span", "", t("شغل: ", "Job: ") + u.profile.job),
                  el("span", "", t("تحصیلات: ", "Education: ") + t(...education)),
                  el("span", "", t("سن: ", "Age: ") + num(u.profile.age)));
    }

    const actions = el("div", "admin-actions");
    const resetBox = el("div", "admin-reset");
    resetBox.hidden = true;

    actions.append(button("key", t("رمز جدید", "New password"), "", () => {
      resetBox.hidden = !resetBox.hidden;
      if (!resetBox.hidden) resetBox.querySelector("input").value = makePassword();
    }));
    if (u.sessions) {
      actions.append(button("devices", t("خروج از همه‌ی دستگاه‌ها", "Sign out everywhere"), "", async () => {
        await act(`users/${encodeURIComponent(u.username)}/end-sessions`, {},
                  t(`${u.username} از همه‌ی دستگاه‌ها خارج شد.`, `${u.username} was signed out everywhere.`));
      }));
    }
    if (u.username !== ME) {
      actions.append(u.is_active
        ? button("ban", t("غیرفعال کردن", "Disable"), "warn", () =>
            act(`users/${encodeURIComponent(u.username)}/disable`, {}, t(`${u.username} غیرفعال شد.`, `${u.username} was disabled.`)))
        : button("user-check", t("فعال کردن", "Enable"), "", () =>
            act(`users/${encodeURIComponent(u.username)}/enable`, {}, t(`${u.username} فعال شد.`, `${u.username} was enabled.`))));
      // deleting asks twice: the first click arms the button for a few seconds
      const del = button("trash", t("حذف", "Delete"), "danger", async () => {
        if (!del.classList.contains("armed")) {
          del.classList.add("armed");
          del.querySelector("span").textContent = t("برای حذف دوباره بزنید", "Click again to delete");
          setTimeout(() => { del.classList.remove("armed"); del.querySelector("span").textContent = t("حذف", "Delete"); }, 4000);
          return;
        }
        await act(`users/${encodeURIComponent(u.username)}/delete`, {}, t(`${u.username} حذف شد.`, `${u.username} was deleted.`));
      });
      actions.append(del);
    }

    // new password form
    const field = el("div", "login-field");
    field.innerHTML = '<i class="ti ti-key" aria-hidden="true"></i>';
    const input = el("input");
    Object.assign(input, {type: "text", dir: "ltr", autocomplete: "new-password", spellcheck: false, maxLength: 200});
    input.setAttribute("aria-label", t("رمز جدید برای ", "New password for ") + u.username);
    field.append(input);
    const save = button("check", t("ذخیره‌ی رمز", "Save password"), "primary", async () => {
      const password = input.value.trim();
      if (password.length < 8) return toast(errorText("short_password"), true);
      try {
        await api("users", {username: u.username, password});
        showCreated(u.username, password, false);
        await load();
      } catch (e) { toast(errorText(e.message), true); }
    });
    resetBox.append(field, button("dice-5", t("ساخت رمز", "Generate"), "ghost", () => { input.value = makePassword(); }), save,
                    el("p", "login-hint", t("با رمز جدید، کاربر از همه‌ی دستگاه‌هایش خارج می‌شود.", "A new password signs the user out on every device.")));

    li.append(top, meta, actions, resetBox);
    return li;
  }

  // ── Payments ──
  function renderPayments() {
    const list = $("payList");
    list.innerHTML = "";
    if (!payments) return;
    const toman = rial => num(rial / 10) + t(" تومان", " toman");
    $("payStatus").textContent = payments.length
      ? t(`${num(payments.length)} پرداخت، جمعاً `, `${num(payments.length)} payments, total `) + toman(payments.reduce((s, p) => s + p.amount_rial, 0))
      : t("هنوز پرداختی انجام نشده است.", "No payments yet.");
    for (const p of payments) {
      const li = el("li");
      const phone = el("bdi", "", p.username);
      phone.dir = "ltr";
      const who = el("span", "", p.display_name ? p.display_name + " · " : "");
      who.append(phone);
      li.append(who, el("b", "", toman(p.amount_rial)),
        el("small", "", [day(p.paid_at), t(`اشتراک ${num(p.months)} ماهه`, `${p.months} months`),
                         t("شماره پیگیری: ", "Reference: ") + (p.ref_id || "–")].join(" · ")));
      list.append(li);
    }
  }

  async function loadPayments() {
    try { payments = await api("payments"); renderPayments(); }
    catch (e) { $("payStatus").textContent = errorText(e.message); }
  }

  async function act(path, body, done) {
    try {
      await api(path, body);
      toast(done);
      await load();
    } catch (e) { toast(errorText(e.message), true); }
  }

  async function load() {
    $("listStatus").textContent = users.length ? "" : t("در حال دریافت…", "Loading…");
    try {
      users = await api("users");
      renderStats();
      renderList();
    } catch (e) {
      $("listStatus").textContent = errorText(e.message);
    }
  }

  // ── Add a user ──
  function showCreated(username, password, isNew) {
    $("createdTitle").textContent = isNew
      ? t(`حساب ${username} ساخته شد. این را برای دامپزشک بفرستید:`, `Account ${username} created. Send this to the vet:`)
      : t(`رمز ${username} عوض شد. این را برای دامپزشک بفرستید:`, `Password for ${username} changed. Send this to the vet:`);
    $("createdText").textContent =
      `VetDose Pro — https://vetdosepro.ir\n${t("نام کاربری", "Username")}: ${username}\n${t("رمز عبور", "Password")}: ${password}`;
    $("created").hidden = false;
    $("created").scrollIntoView({behavior: "smooth", block: "center"});
  }

  $("genPassword").addEventListener("click", () => { $("newPassword").value = makePassword(); });
  $("copyCreated").addEventListener("click", () => copy($("createdText").textContent));
  $("closeCreated").addEventListener("click", () => {
    $("created").hidden = true;
    $("createdText").textContent = "";
  });
  $("search").addEventListener("input", renderList);

  $("addForm").addEventListener("submit", async e => {
    e.preventDefault();
    const username = $("newUsername").value.trim().toLowerCase();
    const password = $("newPassword").value.trim();
    const display_name = $("newDisplay").value.trim();
    const err = $("addError");
    err.hidden = true;
    let code = null;
    if (!/^[a-z0-9][a-z0-9._-]{2,39}$/.test(username)) code = "bad_username";
    else if (password.length < 8) code = "short_password";
    else if (users.some(u => u.username === username)) {
      err.textContent = t("این نام کاربری از قبل هست. برای عوض کردن رمزش، در فهرست پایین «رمز جدید» را بزنید.",
                          "This username already exists. To change its password, use “New password” in the list below.");
      err.hidden = false;
      return;
    }
    if (code) { err.textContent = errorText(code); err.hidden = false; return; }
    const btn = $("addButton");
    btn.disabled = true;
    try {
      await api("users", {username, password, display_name});
      showCreated(username, password, true);
      $("addForm").reset();
      await load();
    } catch (ex) {
      err.textContent = errorText(ex.message);
      err.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });

  // ── Language ──
  function applyLang() {
    document.body.dataset.lang = lang;
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "fa" ? "rtl" : "ltr";
    document.title = t("مدیریت کاربران — VetDose Pro", "User management — VetDose Pro");
    document.querySelectorAll("[data-fa][data-en]").forEach(x => { x.textContent = x.dataset[lang]; });
    document.querySelectorAll("[data-fa-ph][data-en-ph]").forEach(x => { x.placeholder = lang === "fa" ? x.dataset.faPh : x.dataset.enPh; });
    document.querySelector(".admin-back i").className = "ti " + (lang === "fa" ? "ti-arrow-right" : "ti-arrow-left");
    renderStats();
    renderList();
    renderPayments();
  }
  $("langToggle").addEventListener("click", () => {
    lang = lang === "fa" ? "en" : "fa";
    try { localStorage.setItem("vd_lang", lang); } catch (e) {}
    applyLang();
  });

  if (lang !== "fa") applyLang();
  load();
  loadPayments();
})();
