"use strict";

// The two references; the home page (no hash) chooses between them
const REFS = { plumbs: "/api/", exotics: "/api/exotic/" };
const INDEXES = {};
let mode = null;        // "plumbs", "exotics" or null (home)
let DRUG_INDEX = [];
let currentDrug = null;
let currentLang = "fa";

const $ = id => document.getElementById(id);
const t = (fa, en) => currentLang === "fa" ? fa : en;

// ── Boot ─────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  setupSearch();
  setupLang();
  setupTabs();
  setupCalculator();
  window.addEventListener("hashchange", applyMode);
  setupSpeciesIcons();
  applyMode();
  wakeServer();
  setupLogout();
});

// Sign out: forget every stored page and dose on this device too, then let the server end the session
function setupLogout() {
  const form = $("logoutForm");
  if (!form) return;
  form.addEventListener("submit", async e => {
    e.preventDefault();
    try { for (const key of await caches.keys()) await caches.delete(key); } catch (err) {}
    form.submit();
  });
}

// Species pictures (species-icons.js) on the home cards; the species list itself is species-picker.js
function setupSpeciesIcons() {
  document.querySelectorAll("[data-icons]").forEach(el => {
    el.innerHTML = el.dataset.icons.split(" ").map(speciesIconByName).join("");
  });
}

const isExotic = () => mode === "exotics";

// Google Analytics event (the tag is only on the real site; anywhere else this does nothing)
function track(name, params) {
  try { if (typeof window.gtag === "function") window.gtag("event", name, params); } catch (e) {}
}

// Switching reference starts clean: nothing of one book may stay on screen under the other
async function applyMode() {
  const hash = location.hash.slice(1);
  mode = hash === "plumbs" || hash === "exotics" ? hash : null;
  document.body.dataset.ref = mode || "home";
  currentDrug = null;
  DRUG_INDEX = INDEXES[mode] || [];
  $("drugSearch").value = "";
  $("clearSearch").hidden = true;
  $("suggestions").hidden = true;
  $("speciesSelect").innerHTML = "";
  clearWeight();
  $("drugPanel").hidden = true;
  $("emptyState").hidden = !mode;
  window.scrollTo(0, 0);
  if (!mode || INDEXES[mode]) return;
  const wanted = mode;
  try {
    INDEXES[wanted] = await loadJson(REFS[wanted] + "drugs", fresh => {
      INDEXES[wanted] = fresh;
      if (mode === wanted) DRUG_INDEX = fresh;
    });
    if (mode === wanted) {
      DRUG_INDEX = INDEXES[wanted];
      $("drugSearch").dispatchEvent(new Event("input"));
    }
  } catch(e) { console.error("Index load failed", e); }
}

// ── A sleeping host ──────────────────────────────────────────
// The free host sleeps when idle and takes up to a minute to wake. The service worker shows a
// stored copy after a few seconds; here the vet is told, and the fresh answer replaces it.
let waiting = 0, stale = 0;

function showWake() {
  const box = $("wakeBanner");
  box.hidden = !(waiting || stale);
  box.textContent = stale
    ? t("نسخه‌ی ذخیره‌شده نمایش داده می‌شود؛ منتظر پاسخ سرور هستیم (تا یک دقیقه) و به‌محض رسیدن، اطلاعات تازه جایگزین می‌شود.",
        "Showing the stored copy while the server answers (up to a minute); fresh data replaces it as soon as it arrives.")
    : t("سرور پاسخ نمی‌دهد؛ احتمالاً در حال بیدار شدن است و تا یک دقیقه طول می‌کشد. لطفاً صبر کنید…",
        "The server is not answering yet; it is probably waking up and may take up to a minute. Please wait…");
}

async function loadJson(url, apply) {
  let counted = false;
  const timer = setTimeout(() => { counted = true; waiting++; showWake(); }, 4500);
  try {
    const r = await fetch(url);
    if (r.status === 401) { location.href = "/login"; throw new Error(401); }   // signed out elsewhere
    if (r.status === 403 && (r.headers.get("Content-Type") || "").includes("application/json")) { location.href = "/waiting"; throw new Error(403); } // signed up, not paid yet
    if (!r.ok) throw new Error(r.status);
    const data = await r.json();
    if (r.headers.get("X-From-Cache") === "1") keepFresh(url, data, apply);
    return data;
  } finally {
    clearTimeout(timer);
    if (counted) { waiting--; showWake(); }
  }
}

// Ask again, with no waiting rule, until the server answers
async function keepFresh(url, old, apply) {
  stale++;
  // the notice only if the fresh answer is slow to come; usually it arrives within seconds
  const notice = setTimeout(showWake, 4000);
  try {
    for (let attempt = 0; attempt < 10; attempt++) {
      try {
        const r = await fetch(url, {headers: {"X-Fresh": "1"}});
        if (r.ok) {
          const fresh = await r.json();
          if (JSON.stringify(fresh) !== JSON.stringify(old)) apply(fresh);
          return;
        }
      } catch(e) { /* still asleep */ }
      await new Promise(resolve => setTimeout(resolve, 6000));
    }
  } finally { clearTimeout(notice); stale--; showWake(); }
}

// Wake the host the moment the app opens, and store both drug lists for the next visit
function wakeServer() {
  fetch("/health", {cache: "no-store"})
    .then(r => r.ok && Promise.all(Object.values(REFS).map(base => fetch(base + "drugs").catch(() => {}))))
    .catch(() => {});
}

function clearWeight() {
  $("weightInput").value = "";
  $("weightUnit").value = "kg";
}

// The weight in kg, whatever unit it was typed in (g only in the exotic calculator)
function weightKg() {
  const text = $("weightInput").value;
  if (!isExotic() || $("weightUnit").value !== "g") return text;
  const grams = VetCalc.parseNumber(text);
  return grams === null ? text : String(grams / 1000);
}

// ── Language ─────────────────────────────────────────────────
function setupLang() {
  $("langToggle").addEventListener("click", () => {
    currentLang = currentLang === "fa" ? "en" : "fa";
    try { localStorage.setItem("vd_lang", currentLang); } catch (e) {}
    applyLang();
  });
  // the language chosen on the login page (or last time) carries over
  try { if (localStorage.getItem("vd_lang") === "en") { currentLang = "en"; applyLang(); } } catch (e) {}
}
function applyLang() {
  document.body.setAttribute("data-lang", currentLang);
  document.documentElement.setAttribute("dir", currentLang === "fa" ? "rtl" : "ltr");
  document.documentElement.setAttribute("lang", currentLang);
  document.querySelectorAll("[data-fa][data-en]").forEach(el => {
    el.textContent = currentLang === "fa" ? el.dataset.fa : el.dataset.en;
  });
  document.querySelectorAll("[data-fa-ph][data-en-ph]").forEach(el => {
    el.placeholder = currentLang === "fa" ? el.dataset.faPh : el.dataset.enPh;
  });
  showWake();
  if (currentDrug) {
    renderSpeciesSelect();
    renderTabs();
    renderDoses();
  }
}

// ── Search ───────────────────────────────────────────────────
function setupSearch() {
  const input = $("drugSearch"), box = $("suggestions"), clrBtn = $("clearSearch");
  let activeIdx = -1, matches = [];

  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    clrBtn.hidden = !q;
    if (!q) { box.hidden = true; return; }
    matches = DRUG_INDEX.filter(d => `${d.name} ${d.aka || ""}`.toLowerCase().includes(q));
    matches.sort((a,b) => {
      const ap = a.name.toLowerCase().startsWith(q) ? 0:1;
      const bp = b.name.toLowerCase().startsWith(q) ? 0:1;
      return ap - bp || a.name.localeCompare(b.name);
    });
    matches = matches.slice(0,20);
    activeIdx = -1;
    renderSuggestions(matches);
  });

  input.addEventListener("keydown", e => {
    if (box.hidden) return;
    const items = box.querySelectorAll(".sugg-item");
    if (e.key==="ArrowDown"){ e.preventDefault(); activeIdx=Math.min(activeIdx+1,items.length-1); }
    else if (e.key==="ArrowUp"){ e.preventDefault(); activeIdx=Math.max(activeIdx-1,0); }
    else if (e.key==="Enter" && activeIdx>=0){ e.preventDefault(); selectDrug(matches[activeIdx].name); return; }
    else if (e.key==="Escape"){ box.hidden=true; return; }
    items.forEach((it,i) => it.classList.toggle("active", i===activeIdx));
    if (items[activeIdx]) items[activeIdx].scrollIntoView({block:"nearest"});
  });

  clrBtn.addEventListener("click", () => {
    input.value=""; clrBtn.hidden=true; box.hidden=true; input.focus();
  });
  document.addEventListener("click", e => {
    if (!e.target.closest(".search-card")) box.hidden=true;
  });
}

function renderSuggestions(matches) {
  const box = $("suggestions");
  if (!matches.length){ box.hidden=true; return; }
  box.innerHTML = matches.map(d =>
    `<div class="sugg-item" data-name="${esc(d.name)}">
      <div>
        <div class="sugg-name">${esc(d.name)}</div>
        ${d.drug_class ? `<div class="sugg-class">${esc(d.drug_class)}</div>`:""}
      </div>
      ${d.has_dose ? `<span class="sugg-badge">${t("دوز کتاب","book dose")}</span>` : ""}
    </div>`
  ).join("");
  box.querySelectorAll(".sugg-item").forEach(it =>
    it.addEventListener("click", () => selectDrug(it.dataset.name))
  );
  box.hidden = false;
}

// ── Load drug ────────────────────────────────────────────────
async function selectDrug(name) {
  $("suggestions").hidden = true;
  $("drugSearch").value = name;
  $("clearSearch").hidden = false;

  let data;
  const wanted = mode;
  try {
    data = await loadJson(REFS[wanted] + "drug/" + encodeURIComponent(name), fresh => {
      // the stored copy was out of date: show the new one, unless the vet has moved on
      if (mode !== wanted || currentDrug?.name !== name) return;
      currentDrug = fresh;
      renderSpeciesSelect();
      renderTabs();
      renderDoses();
    });
  } catch(e) { console.error("Drug load failed", e); return; }
  if (mode !== wanted) return;
  track("select_drug", {drug_reference: wanted, drug_name: name});

  // Same patient, next drug: keep the species (and its weight) if this drug has it
  const patient = currentSpecies()?.key;
  currentDrug = data;

  $("emptyState").hidden = true;
  $("drugPanel").hidden  = false;
  $("drugName").textContent  = currentDrug.name || "";
  $("drugClass").textContent = isExotic()
    ? [currentDrug.drug_class, `BSAVA Exotic Pets, p. ${currentDrug.page}`].filter(Boolean).join(" — ")
    : currentDrug.drug_class || "";

  $("speciesSelect").innerHTML = "";
  renderSpeciesSelect();
  const same = currentDrug.species.findIndex(s => s.key === patient);
  if (same >= 0) $("speciesSelect").value = String(same);
  else clearWeight();
  renderTabs();
  $("safetyBox").open = false;
  // A dose or concentration must never carry over from the previous drug
  resetDoseInputs();

  $("drugPanel").scrollIntoView({behavior:"smooth", block:"start"});
}

// ── Species ──────────────────────────────────────────────────
function renderSpeciesSelect() {
  const sel = $("speciesSelect");
  const chosen = sel.value;   // keep the species across a language switch
  const species = currentDrug.species || [];
  const option = (s, i) => `<option value="${i}" data-icon="${speciesIconFor(s)}">${t(s.label_fa, s.label_en)}</option>`;
  if (isExotic()) {
    // grouped by class, and never preselected when there is more than one: the vet picks the patient
    const groups = new Map();
    species.forEach((s, i) => {
      const label = t(s.group_fa, s.group);
      groups.set(label, (groups.get(label) || "") + option(s, i));
    });
    sel.innerHTML = (species.length > 1 ? `<option value="">${t("گونه را انتخاب کنید…", "Choose the species…")}</option>` : "")
      + [...groups].map(([label, html]) => `<optgroup label="${esc(label)}">${html}</optgroup>`).join("");
  } else {
    sel.innerHTML = species.map(option).join("");
  }
  if (chosen) sel.value = chosen;
  sel.disabled = !species.length;
  // another species is another patient
  sel.onchange = () => {
    clearWeight(); resetDoseInputs();
    const s = currentSpecies();
    if (s) track("select_species", {drug_reference: mode, drug_name: currentDrug.name, species_name: s.label_en || s.key});
  };
}

function currentSpecies() {
  const value = $("speciesSelect").value;
  return value === "" ? undefined : currentDrug?.species?.[+value];
}

// ── Calculator ───────────────────────────────────────────────
const CONC_UNITS = {
  mg: ["mg/ml", "%", "µg/ml"],
  "µg": ["mg/ml", "%", "µg/ml"],
  ng: ["µg/ml", "ng/ml", "mg/ml"],
  g:  ["mg/ml", "%"],
  IU: ["IU/ml"],
  mU: ["IU/ml"],
  mEq: ["mEq/ml"],
  mmol: ["mmol/ml"],
  ml: [],
};

const CALC_ERRORS = {
  weight:     ["وزن را بین ۰ و ۲۰۰۰ کیلوگرم وارد کنید (اعشار با نقطه).", "Enter a weight between 0 and 2000 kg (use a dot for decimals)."],
  conc:       ["غلظت را به صورت یک عدد مثبت وارد کنید (اعشار با نقطه).", "Enter the concentration as a positive number (use a dot for decimals)."],
  conc_unit:  ["واحد غلظت را انتخاب کنید (٪ یا mg/ml).", "Choose the concentration unit (% or mg/ml)."],
  percent:    ["غلظت درصدی نمی‌تواند بیشتر از ۱۰۰ باشد.", "A percentage cannot exceed 100."],
  tumor:      ["حجم تومور را بین ۰ و ۱۰۰۰ سانتی‌متر مکعب وارد کنید (اعشار با نقطه).", "Enter the tumour volume between 0 and 1000 cm³ (use a dot for decimals)."],
  bsa:        ["سطح بدن فقط برای سگ و گربه محاسبه می‌شود.", "Body surface area is only calculated for dogs and cats."],
  quantity:   ["مقدار را به صورت یک عدد مثبت وارد کنید (اعشار با نقطه).", "Enter the amount as a positive number (use a dot for decimals)."],
};

const PERIODS = { h: ["ساعت", "h"], d: ["روز", "days"], wk: ["هفته", "weeks"], mo: ["ماه", "months"] };
const HOURS = { h: 1, d: 24, wk: 168, mo: 720 };
const TAGS = {
  loading:     ["دوز شروع / بارگیری", "initial / loading dose"],
  maintenance: ["دوز ادامه / نگهدارنده", "follow-up / maintenance dose"],
  combo:       ["احتمالاً بخشی از پروتکل ترکیبی", "likely part of a drug combination"],
  effect:      ["تا رسیدن به اثر (titrate)", "titrate to effect"],
  weightband:  ["وابسته به وزن / اندازه / سن؛ جمله را بخوانید", "depends on weight / size / age: read the sentence"],
  ceiling:     ["کتاب سقف دوز یا مدت گذاشته؛ جمله را بخوانید", "the book sets a limit: read the sentence"],
  study:       ["از یک مطالعه یا گزارش موردی", "from a study or case report"],
  warning:     ["کتاب درباره‌ی این دوز هشدار یا تردید دارد", "the book warns about or doubts this dose"],
  protocol:    ["فقط یک مرحله از پروتکل چندمرحله‌ای", "only one step of a staged protocol"],
  component:   ["دوز یک جزء ترکیب است؛ غلظت همان جزء را بزنید", "one component only: enter that component's strength"],
  rabbitonly:  ["فقط خرگوش", "rabbits only"],
  notrabbit:   ["برای جوندگان است، نه خرگوش", "for rodents, NOT rabbits"],
};
// The exotic reference has no book sentence on screen, only the note beside the dose
const EXOTIC_TAGS = {
  ceiling:     ["این عدد سقف دوز است؛ توضیح را بخوانید", "a maximum: read the note"],
  warning:     ["هشدار: توضیح را بخوانید", "warning: read the note"],
};

// Doses that are not per body weight: the amount the vet types instead
const QUANTITIES = {
  cm3:   ["حجم تومور (سانتی‌متر مکعب)", "Tumour volume (cm³)", "ابتدا حجم تومور (سانتی‌متر مکعب) را وارد کنید.", "Enter the tumour volume (cm³) first."],
  litre: ["حجم آب (لیتر)", "Water volume (litres)", "ابتدا حجم آب (لیتر) را وارد کنید.", "Enter the water volume (litres) first."],
  ml:    ["حجم محلولی که می‌سازید (ml)", "Volume of solution to make (ml)", "ابتدا حجم محلول (ml) را وارد کنید.", "Enter the volume of solution (ml) first."],
  food:  ["مقدار غذا (کیلوگرم)", "Amount of food (kg)", "ابتدا مقدار غذا (کیلوگرم) را وارد کنید.", "Enter the amount of food (kg) first."],
  bsa:   ["سطح بدن (m²)", "Body surface area (m²)", "ابتدا سطح بدن (m²) را وارد کنید.", "Enter the body surface area (m²) first."],
};
const BASIS_HINTS = {
  litre: ["این دوز غلظت در آب است (حمام یا آب آشامیدنی)، نه به‌ازای وزن حیوان.", "This is a concentration in water (bath or drinking water), not per body weight."],
  ml:    ["این غلظت محلول نهایی است (مثلاً برای نبولایزر).", "This is the strength of the final solution (e.g. for a nebuliser)."],
  food:  ["این دوز به‌ازای هر کیلوگرم غذا است، نه وزن حیوان.", "This dose is per kg of FOOD, not per kg of the animal."],
  bsa:   ["کتاب برای این گونه‌ها فرمول سطح بدن نمی‌دهد؛ m² را خودتان وارد کنید.", "The book gives no surface-area formula for these species: enter the m² yourself."],
  prep:  ["این عدد مربوط به آماده‌سازی یا دستگاه است و محاسبه ندارد؛ توضیح کنار دوز را بخوانید.", "A preparation or machine setting, nothing to calculate: read the note beside it."],
};

let selectedRoute = null;      // e.g. "iv" (lower case key of one route)
let selectedInterval = null;   // e.g. "q12h"
let selectedDose = null;       // one entry of species.book_doses
let concForRate = false;       // was the concentration typed for a CRI?
let quantityBasis = null;      // what the typed amount means (litres, ml, kg of food...)

const faNum = n => String(n).replace(/\d/g, d => "۰۱۲۳۴۵۶۷۸۹"[d]);

function parseInterval(key) {
  const m = /^q(\d+)(?:-(\d+))?(h|d|wk|mo)$/.exec(key);
  return m && { from: +m[1], to: m[2] ? +m[2] : null, unit: m[3] };
}

function intervalLabel(key) {
  if (key === "once") return t("تک‌دوز", "Single dose");
  if (key === "unstated") return t("بدون فاصله‌ی مشخص", "No interval stated");
  if (key === "cri") return t("CRI (انفوزیون مداوم)", "CRI (constant rate)");
  const p = parseInterval(key);
  if (!p) return key;
  const [fa, en] = PERIODS[p.unit];
  return t(`هر ${faNum(p.from)}${p.to ? " تا " + faNum(p.to) : ""} ${fa}`,
           `Every ${p.from}${p.to ? "–" + p.to : ""} ${en}`);
}

// shortest interval first, single doses last
function intervalOrder(key) {
  const p = parseInterval(key);
  if (key === "cri") return 0;
  return p ? p.from * HOURS[p.unit] + (p.to || p.from) * HOURS[p.unit] / 1000 : 1e9;
}

function setupCalculator() {
  ["weightInput", "tumorInput", "concInput"].forEach(id => $(id).addEventListener("input", calculate));
  $("weightUnit").addEventListener("change", calculate);
  $("concUnit").addEventListener("change", () => {
    try { if ($("concUnit").value) localStorage.setItem("vd_conc_unit", $("concUnit").value); } catch (e) {}
    calculate();
  });
}

// A dose or concentration must never carry over to another drug or species
function resetDoseInputs() {
  selectedRoute = null;
  selectedInterval = null;
  selectedDose = null;
  $("concInput").value = "";
  $("tumorInput").value = "";
  $("concUnit").innerHTML = "";
  renderDoses();
}

function savedConcUnit() {
  try { return localStorage.getItem("vd_conc_unit") || ""; } catch (e) { return ""; }
}

// The unit starts empty on purpose: 10 % and 10 mg/ml differ tenfold.
// Only a unit the vet picked earlier is pre-selected.
function renderConcUnits() {
  const units = (selectedDose && selectedDose.basis !== "prep" && !NO_CONC_ROUTES.includes(selectedDose.route)
    && CONC_UNITS[selectedDose.unit]) || [];
  const sel = $("concUnit");
  const previous = sel.value;
  sel.innerHTML = "";
  if (units.length > 1) sel.add(new Option(t("واحد…", "unit…"), ""));
  units.forEach(u => sel.add(new Option(u, u)));
  const remembered = savedConcUnit();
  if (units.includes(previous)) sel.value = previous;
  // the unit the vet picked last time (they chose it themselves, so it is not a silent default)
  else if (!previous && units.length > 1 && units.includes(remembered)) sel.value = remembered;
  // e.g. switching to IU: a number typed as mg/ml must not be reused as IU/ml
  else if (previous) $("concInput").value = "";
  $("concField").hidden = !units.length;
  // only a dose per kg or per m² (dogs, cats) uses the weight
  const basis = selectedDose?.basis;
  $("weightInput").closest(".calc-field").hidden = !!basis && basis !== "kg" && basis !== "m2";
  // others need an amount instead: tumour volume, water, solution, food or surface area
  const quantity = QUANTITIES[basis];
  $("tumorField").hidden = !quantity;
  if (quantity) {
    $("tumorLabel").textContent = t(quantity[0], quantity[1]);
    // litres typed for a bath must not be read as ml of nebuliser solution
    if (basis !== quantityBasis) $("tumorInput").value = "";
    quantityBasis = basis;
  }
}

// "mg/kg", "mg/animal", "mg/m²", "µg/kg/min"
// Counted units (drops, puffs, tablets...) are fixed doses: no weight, no concentration
const COUNT_UNITS = ["drop", "inch", "puff", "pump", "packet", "tablet", "capsule", "patch", "implant", "teaspoon", "syringe", "%"];
const PER_LABELS = { litre: "/L", ml: "/ml", food: "/kg food", bsa: "/m²" };
// no concentration to type for these routes: the drug is not a solution to measure out in ml
const NO_CONC_ROUTES = ["inhaled", "transdermal", "spray"];

function doseUnitLabel(dose) {
  if (dose.basis === "prep") return dose.unit;
  if (PER_LABELS[dose.basis]) return dose.unit + PER_LABELS[dose.basis];
  if (COUNT_UNITS.includes(dose.unit) && dose.basis === "animal") return dose.unit;
  if (dose.basis === "animal" && dose.rate) return `${dose.unit}/${dose.rate === "min" ? "min" : "h"}`;
  if (dose.basis === "animal") return `${dose.unit}/animal`;
  if (dose.basis === "cm3") return `${dose.unit}/cm³`;
  if (dose.basis === "m2") return `${dose.unit}/m²`;
  const per = dose.rate === "min" ? "/min" : dose.rate === "hour" ? "/h" : "";
  return `${dose.unit}/kg${per}`;
}

// What the vet has to know about the chosen dose before trusting the number
function renderHints() {
  const hints = [];
  const dose = selectedDose;
  if (dose && COUNT_UNITS.includes(dose.unit) && dose.basis === "animal") hints.push(t(
    "این یک دوز ثابت است (تعداد قطره، پاف، قرص و…)؛ وزن و غلظت لازم نیست.",
    "This is a fixed dose (a count of drops, puffs, tablets...): no weight or concentration needed."));
  else if (dose?.basis === "cm3") hints.push(t(
    "دوز به‌ازای هر سانتی‌متر مکعب تومور است؛ حجم تومور را وارد کنید و سقف حجم/دوز را در جمله‌ی کتاب بخوانید.",
    "Dose per cm³ of tumour: enter the tumour volume, and read the book's sentence for the maximum volume/dose."));
  else if (dose?.basis === "animal") hints.push(t(
    "این دوز به‌ازای هر حیوان است؛ وزن در محاسبه استفاده نمی‌شود.",
    "This dose is per animal: weight is not used."));
  if (BASIS_HINTS[dose?.basis]) hints.push(t(...BASIS_HINTS[dose.basis]));
  if (dose?.basis === "m2") hints.push(t(
    "دوز بر پایه‌ی سطح بدن است؛ سطح بدن با فرمول استاندارد از وزن تخمین زده می‌شود (فرمول در پایین).",
    "Dose per body surface area, estimated from weight with the standard formula (shown below)."));
  if (dose?.rate) hints.push(t(
    "غلظت محلولی را وارد کنید که واقعاً انفوزیون می‌شود (بعد از رقیق‌سازی).",
    "Enter the concentration of the solution actually infused (after dilution)."));
  if (dose && currentDrug.name.includes("/")) hints.push(t(
    "داروی ترکیبی: ببینید دوز بر پایه‌ی کدام جزء است و غلظت همان جزء را وارد کنید.",
    "Combination product: check which component the dose refers to and enter that component's concentration."));
  $("doseHints").replaceChildren(...hints.map(text => el("p", "dose-hint", text)));
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

// Routes: icon, colour class, Persian and English names. "IV/IM" doses belong to both IV and IM.
const ROUTES = {
  iv:  ["IV", "وریدی", "Intravenous", "droplet", "r-iv"],
  im:  ["IM", "عضلانی", "Intramuscular", "needle", "r-im"],
  sc:  ["SC", "زیرجلدی", "Subcutaneous", "vaccine", "r-sc"],
  po:  ["PO", "خوراکی", "Oral", "pill", "r-po"],
  io:  ["IO", "داخل استخوانی", "Intraosseous", "bone", "r-iv"],
  ip:  ["IP", "داخل صفاقی", "Intraperitoneal", "vaccine-bottle", "r-sc"],
  in:  ["IN", "داخل بینی", "Intranasal", "wind", "r-other"],
  otm: ["OTM", "مخاط دهان", "Oral transmucosal", "pill", "r-po"],
  sl:  ["SL", "زیر زبان", "Sublingual", "pill", "r-po"],
  it:  ["IT", "داخل نای", "Intratracheal", "wind", "r-iv"],
  intrathecal: ["Intrathecal", "داخل نخاع", "Intrathecal", "needle", "r-im"],
  ophthalmic:   ["Ophthalmic", "چشمی", "Eye", "eye", "r-other"],
  inhaled:      ["Inhaled", "استنشاقی", "Inhaled", "wind", "r-other"],
  topical:      ["Topical", "موضعی", "Topical", "bandage", "r-other"],
  transdermal:  ["Transdermal", "پوستی (patch)", "Transdermal", "bandage", "r-other"],
  spray:        ["Spray", "اسپری", "Spray", "spray", "r-other"],
  epidural:     ["Epidural", "اپیدورال", "Epidural", "needle", "r-im"],
  rectal:       ["Rectal", "رکتال", "Rectal", "point", "r-po"],
  ia:           ["IA", "داخل مفصلی", "Intra-articular", "needle", "r-im"],
  infiltration: ["Infiltration", "نفوذ موضعی (infiltration)", "Local infiltration", "needle", "r-sc"],
  "nerve block": ["Nerve block", "بلوک عصبی", "Nerve block", "needle", "r-im"],
  perineural:   ["Perineural", "اطراف عصب", "Perineural", "needle", "r-im"],
  retrobulbar:  ["Retrobulbar", "پشت کره‌ی چشم", "Retrobulbar", "eye", "r-other"],
  intratracheal: ["Intratracheal", "داخل نای", "Intratracheal", "wind", "r-iv"],
  intravaginal: ["Intravaginal", "داخل واژن", "Intravaginal", "point", "r-other"],
  intrauterine: ["Intrauterine", "داخل رحم", "Intrauterine", "point", "r-other"],
  intramammary: ["Intramammary", "داخل پستان", "Intramammary", "point", "r-other"],
  intralesional: ["Intralesional", "داخل ضایعه", "Intralesional", "needle", "r-other"],
  intratumoral: ["Intratumoral", "داخل تومور", "Intratumoral", "needle", "r-other"],
  intravitreal: ["Intravitreal", "داخل زجاجیه", "Intravitreal", "eye", "r-other"],
  suprachoroidal: ["Suprachoroidal", "فوق مشیمیه", "Suprachoroidal", "eye", "r-other"],
  intracavitary: ["Intracavitary", "داخل حفره", "Intracavitary", "needle", "r-other"],
  intraruminal: ["Intraruminal", "داخل شکمبه", "Intraruminal", "pill", "r-po"],
  intratesticular: ["Intratesticular", "داخل بیضه", "Intratesticular", "needle", "r-other"],
  ic:           ["IC", "داخل قلب", "Intracardiac", "needle", "r-iv"],
  "regional limb perfusion": ["Regional limb perfusion", "پرفیوژن موضعی اندام", "Regional limb perfusion", "droplet", "r-iv"],
  "wound catheter": ["Wound catheter", "کاتتر زخم", "Wound catheter", "needle", "r-other"],
  ice:          ["ICe", "داخل سلوم", "Intracoelomic", "vaccine-bottle", "r-sc"],
  immersion:    ["Immersion", "حمام دارویی", "Bath", "droplet", "r-iv"],
  "in water":   ["In water", "در آب آشامیدنی", "In drinking water", "droplet", "r-po"],
  "in food":    ["In food", "در غذا", "In food", "pill", "r-po"],
  nebulised:    ["Nebulised", "نبولایزر", "Nebulised", "wind", "r-other"],
  otic:         ["Otic", "گوشی", "Ear", "point", "r-other"],
  interpleural: ["Interpleural", "داخل پلور", "Interpleural", "needle", "r-im"],
  implant:      ["Implant", "ایمپلنت", "Implant", "needle", "r-other"],
};
const ROUTE_ORDER = ["iv", "im", "sc", "po"];

const routeTokens = dose => (dose.route || "").split("/").map(r => r.trim().toLowerCase()).filter(Boolean);

function routeInfo(key) {
  const known = ROUTES[key];
  if (known) return { label: known[0], name: t(known[1], known[2]), icon: known[3], cls: known[4] };
  return { label: key || t("نامشخص", "Not stated"), name: "", icon: "point", cls: "r-other" };
}

function routeOrder(key) {
  const i = ROUTE_ORDER.indexOf(key);
  return i >= 0 ? i : (key ? 10 : 99);
}

function renderDoses() {
  const species = currentSpecies();
  const doses = species?.book_doses || [];
  // drug-wide safety notes show even before a species is picked
  const warnings = (species || currentDrug.species?.[0])?.warnings || [];

  $("bookWarnings").replaceChildren(...warnings.map(w => {
    const p = el("p", "dose-warning book-warning");
    const own = typeof w !== "string";   // the exotic reference: our words, in both languages
    p.append(el("strong", "", own ? t("هشدار: ", "Warning: ") : t("هشدار کتاب: ", "Book warning: ")),
             el("bdi", own ? "own" : "", own ? t(w.fa, w.en) : w));
    return p;
  }), ...(species?.info || []).map(text => {
    const p = el("p", "dose-hint");
    p.append(el("strong", "", t("نکته: ", "Note: ")), el("bdi", "", text));
    return p;
  }));

  $("noDose").hidden = !!doses.length;
  // never send the vet to a text that is known to be wrong
  $("noDose").textContent = isExotic()
    ? (species ? t("برای این گونه دوز عددی ثبت نشده است؛ نکته‌ها را بخوانید.", "No numeric dose for this species: read the notes.")
               : t("ابتدا گونه را انتخاب کنید.", "Choose the species first."))
    : currentDrug.data_notice
    ? t("برای این دارو دوزی در ماشین‌حساب نیست. هشدار بالای صفحه را ببینید.",
        "The calculator has no dose for this drug. See the warning at the top.")
    : t("برای این دارو و گونه هنوز دوزِ تأییدشده با فاصله‌ی تجویز ثبت نشده است. متن کامل کتاب را در پایین بخوانید.",
        "No approved interval-based dose for this drug and species yet. Read the full book text below.");

  // Step 2: the route (an "IV/IM" dose is offered under both)
  const routes = [...new Set(doses.flatMap(d => routeTokens(d).length ? routeTokens(d) : [""]))]
    .sort((a, b) => routeOrder(a) - routeOrder(b));
  if (!routes.includes(selectedRoute)) selectedRoute = routes.length === 1 ? routes[0] : null;
  $("routeField").hidden = !doses.length;
  $("routeButtons").replaceChildren(...routes.map(key => {
    const info = routeInfo(key);
    const button = el("button", "interval-btn route-btn " + info.cls);
    button.type = "button";
    button.setAttribute("aria-pressed", String(key === selectedRoute));
    const icon = el("i", "ti ti-" + info.icon);
    icon.setAttribute("aria-hidden", "true");
    button.append(icon, el("bdi", "route-abbr", info.label));
    if (info.name) button.append(el("span", "route-name", info.name));
    button.addEventListener("click", () => {
      selectedRoute = key;
      selectedInterval = null;
      selectedDose = null;
      renderDoses();
    });
    return button;
  }));

  // Step 3: how often, as the book gives it for this route
  const routeDoses = selectedRoute === null ? [] : doses.filter(d =>
    routeTokens(d).length ? routeTokens(d).includes(selectedRoute) : selectedRoute === "");
  const keys = [...new Set(routeDoses.map(d => d.frequency))]
    .sort((a, b) => intervalOrder(a) - intervalOrder(b));
  if (!keys.includes(selectedInterval)) { selectedInterval = keys.length === 1 ? keys[0] : null; selectedDose = null; }
  $("intervalField").hidden = !keys.length;

  $("intervalButtons").replaceChildren(...keys.map(key => {
    const button = el("button", "interval-btn", intervalLabel(key));
    button.type = "button";
    button.setAttribute("aria-pressed", String(key === selectedInterval));
    button.addEventListener("click", () => {
      selectedInterval = key;
      selectedDose = null;
      renderDoses();
    });
    return button;
  }));

  // Step 4: the dose
  const options = routeDoses.filter(d => d.frequency === selectedInterval)
    .sort((a, b) => b.label - a.label);       // labelled (FDA) doses first
  $("doseField").hidden = !options.length;
  if (selectedDose && !options.includes(selectedDose)) selectedDose = null;
  if (options.length === 1) selectedDose = options[0];
  $("doseOptions").replaceChildren(...options.map(doseOption));

  // A diluted infusion concentration must not be reused for a bolus, or the reverse
  if (selectedDose && concForRate !== !!selectedDose.rate) {
    $("concInput").value = "";
    concForRate = !!selectedDose.rate;
  }
  renderHints();

  renderConcUnits();
  calculate();
}

function doseOption(dose) {
  const chosen = dose === selectedDose;
  const box = el("div", "dose-option" + (chosen ? " selected" : ""));

  const button = el("button", "dose-pick");
  button.type = "button";
  button.setAttribute("aria-pressed", String(chosen));
  const range = dose.low === dose.high ? `${dose.low}` : `${dose.low} – ${dose.high}`;
  button.append(el("strong", "dose-amount", `${range} ${doseUnitLabel(dose)} ${dose.route}`.trim()));
  if (dose.note) button.append(el("bdi", "dose-note", dose.note));
  const badges = el("span", "dose-badges");
  if (dose.label) badges.append(el("span", "badge", t("دوز برچسب (FDA)", "Label (FDA)")));
  dose.tag.split(" ").filter(tag => TAGS[tag])
    .forEach(tag => badges.append(el("span", "badge amber", t(...((isExotic() && EXOTIC_TAGS[tag]) || TAGS[tag])))));
  if (!dose.approved) badges.append(el("span", "badge red", t("پیش‌نویس تأییدنشده", "Unapproved draft")));
  button.append(badges);
  button.addEventListener("click", () => { selectedDose = dose; renderDoses(); });
  box.append(button);

  // The book's own sentence, with the extracted part highlighted
  if (chosen && dose.source) {
    const quote = el("p", "dose-source");
    const [before, rest = ""] = dose.source.split("⟦");
    const [marked, after = ""] = rest.split("⟧");
    quote.append(before, el("mark", "", marked), after);
    box.append(quote);
  }
  return box;
}

function calculate() {
  const result = VetCalc.calculate({
    weight:   weightKg(),
    tumor:    $("tumorInput").value,
    quantity: $("tumorInput").value,
    low:      selectedDose?.low,
    high:     selectedDose?.high,
    doseUnit: selectedDose?.unit,
    conc:     $("concInput").value,
    concUnit: $("concUnit").value,
    basis:    selectedDose?.basis,
    rate:     selectedDose?.rate,
    species:  currentSpecies()?.key,
  });
  const infusion = !!selectedDose?.rate;
  $("totalLabel").textContent = infusion ? t("مقدار دارو در ساعت", "Amount per hour") : t("دوز کل", "Total dose");
  $("volumeLabel").textContent = infusion ? t("سرعت (میلی‌لیتر در ساعت)", "Rate (ml per hour)") : t("حجم دارو", "Volume");

  const mgml = VetCalc.concentrationPerMl($("concInput").value, $("concUnit").value);
  const showHint = $("concUnit").value === "%" && mgml !== null;
  // No concentration yet: say what is needed to get the volume in ml
  const askConc = !!result.total && !result.volume && !result.error && !$("concField").hidden && !$("concInput").value.trim();
  $("concHint").hidden = !(showHint || askConc);
  $("concHint").classList.toggle("ask", askConc && !showHint);
  if (showHint) $("concHint").textContent = `${VetCalc.parseNumber($("concInput").value)}% = ${VetCalc.format(mgml)} mg/ml`;
  else if (askConc) $("concHint").textContent = t("برای محاسبه حجم (ml)، غلظت دارو را وارد کنید و واحد آن را انتخاب کنید.", "Enter the drug concentration and pick its unit to get the volume (ml).");

  // A dose is picked but the weight (or amount) is missing: say so instead of staying blank
  const quantity = QUANTITIES[selectedDose?.basis];
  const needInput = !!selectedDose && !["animal", "prep"].includes(selectedDose.basis) && !result.total && !result.error
    && !(quantity ? $("tumorInput") : $("weightInput")).value.trim();
  $("calcPrompt").hidden = !needInput;
  if (needInput) $("calcPrompt").textContent = quantity
    ? t(quantity[2], quantity[3])
    : t("ابتدا وزن حیوان را وارد کنید.", "Enter the animal's weight first.");

  // below one unit of a 100-unit insulin syringe the dose cannot be measured
  $("smallVolume").hidden = !(isExotic() && result.smallest < 0.01);

  $("calcError").hidden = !result.error;
  if (result.error) $("calcError").textContent = t(...CALC_ERRORS[result.error]);

  $("resultBox").hidden = !result.total;
  $("formula").hidden = !result.total || (COUNT_UNITS.includes(selectedDose?.unit) && selectedDose?.basis === "animal");
  if (!result.total) return;
  $("totalDose").textContent = result.total;
  $("volumeResult").hidden = !result.volume;
  $("totalVolume").textContent = result.volume || "";
  $("formula").textContent = result.formula;
}

// ── Tabs ─────────────────────────────────────────────────────
function setupTabs() {
  document.querySelectorAll(".tab").forEach(t => {
    t.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach(x => x.classList.remove("active"));
      t.classList.add("active");
      ["dosage","precautions","adverse"].forEach(n => {
        const el = $("tab-"+n);
        if (el) el.hidden = (n !== t.dataset.tab);
      });
    });
  });
}

// Exotic reference only: what the book lists against this drug, in our own words
function renderSafety() {
  const part = (title, note) => {
    if (note === undefined) return [];   // an older stored copy that never had this field
    const head = el("h4", "", title);
    if (!note) return [head, el("p", "", t("کتاب موردی ذکر نکرده است؛ این به معنی بی‌خطر بودن نیست.",
                                            "The book records nothing here; that does not mean it is safe."))];
    const list = el("ul");
    // one line per sentence, keeping "e.g." together
    t(note.fa, note.en).replace(/e\.g\. /g, "e.g.§").split(". ").forEach(line =>
      list.append(el("li", "", line.replace(/e\.g\.§/g, "e.g. ").replace(/\.$/, ""))));
    return [head, list];
  };
  $("safetyBody").replaceChildren(
    ...part(t("منع مصرف و احتیاط", "Contraindications"), currentDrug.contraindications),
    ...part(t("تداخل دارویی", "Drug interactions"), currentDrug.interactions));
}

function renderTabs() {
  if (isExotic()) renderSafety();
  // Known error in this entry: said at the top and again above the text itself
  const notice = currentDrug.data_notice ? "⚠️ " + t(currentDrug.data_notice.fa, currentDrug.data_notice.en) : "";
  $("drugNotice").hidden = !notice;
  $("drugNotice").textContent = notice;

  // The exotic reference holds dose facts only: one list, no book text tabs
  const dosageTab = document.querySelector('.tab[data-tab="dosage"]');
  dosageTab.textContent = isExotic() ? t("همه‌ی دوزها", "All doses") : t(dosageTab.dataset.fa, dosageTab.dataset.en);
  document.querySelectorAll('.tab:not([data-tab="dosage"])').forEach(x => x.hidden = isExotic());

  // ── Dosage ──
  const dosageEl = $("tab-dosage");
  if (dosageEl) {
    let html = "";
    if (currentDrug.general_note && currentDrug.general_note.trim()) {
      html += highlight(currentDrug.general_note) + "\n\n";
    }
    (currentDrug.species||[]).forEach(s => {
      const raw = (s.text||"").replace(new RegExp("^"+escRegex(s.key)+":?\\s*","i"),"").trim();
      if (raw) html += `<span class="sp-head">${speciesIcon(s)}${s.label_en}</span>\n${highlight(raw)}\n\n`;
    });
    if (isExotic()) html = currentDrug.species.map(exoticList).join("\n\n");
    dosageEl.innerHTML = (notice ? `<span class="dose-warning data-notice">${esc(notice)}</span>\n` : "") +
      (html.trim() || (currentLang==="fa"?"اطلاعاتی ثبت نشده است.":"No dosage information recorded."));
  }

  // ── Precautions ──
  const precEl = $("tab-precautions");
  if (precEl) {
    const txt = (currentDrug.precautions || "").trim();
    if (txt) {
      precEl.innerHTML = highlight(txt);
    } else {
      precEl.innerHTML = currentLang==="fa"
        ? "اطلاعاتی ثبت نشده است."
        : "No information recorded.";
    }
  }

  // ── Adverse ──
  const advEl = $("tab-adverse");
  if (advEl) {
    const txt = (currentDrug.adverse || "").trim();
    if (txt) {
      advEl.innerHTML = highlight(txt);
    } else {
      advEl.innerHTML = currentLang==="fa"
        ? "اطلاعاتی ثبت نشده است."
        : "No information recorded.";
    }
  }

  // Reset to dosage tab
  document.querySelectorAll(".tab").forEach((x,i) => x.classList.toggle("active", i===0));
  ["dosage","precautions","adverse"].forEach((n,i) => {
    const el = $("tab-"+n);
    if (el) el.hidden = (i!==0);
  });
}

// One species of the exotic reference as plain lines
function exoticList(species) {
  const doses = species.book_doses.map(d => {
    const range = d.low === d.high ? `${d.low}` : `${d.low}–${d.high}`;
    const every = d.frequency === "unstated" ? "" : d.frequency === "once" ? "once" : d.frequency === "cri" ? "CRI" : d.frequency;
    const head = [`<strong>${esc(range)} ${esc(doseUnitLabel(d))}</strong>`, esc(d.route), esc(every)].filter(Boolean).join(" ");
    return `• ${head}${d.note ? " — " + esc(d.note) : ""}`;
  });
  const notes = species.info.map(text => `• ${esc(text)}`);
  return `<span class="sp-head">${speciesIcon(species)}${esc(species.label_en)}</span>\n${[...doses, ...notes].join("\n")}`;
}

// ── Helpers ──────────────────────────────────────────────────
function highlight(text) {
  if (!text) return "";
  let t = esc(text);
  t = t.replace(/(\d+(?:\.\d+)?(?:\s*[–\-]\s*\d+(?:\.\d+)?)?\s*(?:mg|g|mcg|µg|ng|units?|IU|mL)\s*\/\s*(?:kg|m[²2]|dog|cat|horse))/gi, "<strong>$1</strong>");
  t = t.replace(/\b(PO|IM|IV|SC|SQ|IO|IP)\b/g, "<strong>$1</strong>");
  return t;
}
function fmt(n){ return Number.isInteger(n)?String(n):parseFloat(n.toFixed(3)).toString(); }
function truncate(s,n){ return s.length>n?s.slice(0,n)+"…":s; }
function esc(s){ return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
function escRegex(s){ return s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&"); }
