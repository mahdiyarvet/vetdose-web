// Run with:  node --test
const test = require("node:test");
const assert = require("node:assert");
const { calculate, parseNumber } = require("./static/calc.js");

const base = { weight: "20", low: 5, high: 5, doseUnit: "mg", conc: "10", concUnit: "%" };
const calc = extra => calculate({ ...base, ...extra });

test("enrofloxacin 10 % is 100 mg/ml", () => {
  const r = calc({});
  assert.strictEqual(r.total, "100 mg");
  assert.strictEqual(r.volume, "1 ml");
});

test("the same number as mg/ml gives ten times the volume", () => {
  assert.strictEqual(calc({ concUnit: "mg/ml" }).volume, "10 ml");
});

test("microgram and gram doses are converted to mg", () => {
  assert.strictEqual(calc({ low: 10, high: 10, doseUnit: "µg", conc: "1", concUnit: "mg/ml" }).volume, "0.2 ml");
  assert.strictEqual(calc({ low: 0.5, high: 0.5, doseUnit: "g", conc: "50", concUnit: "%" }).volume, "20 ml");
});

test("IU only with IU/ml", () => {
  assert.strictEqual(calc({ low: 20000, high: 20000, doseUnit: "IU", conc: "200000", concUnit: "IU/ml" }).volume, "2 ml");
  assert.strictEqual(calc({ doseUnit: "IU", concUnit: "mg/ml" }).error, "conc_unit");
  assert.strictEqual(calc({ concUnit: "IU/ml" }).error, "conc_unit");
});

test("no volume without a concentration or unit", () => {
  assert.strictEqual(calc({ conc: "" }).volume, null);
  assert.strictEqual(calc({ concUnit: "" }).error, "conc_unit");
});

test("Persian digits and decimal marks", () => {
  assert.strictEqual(parseNumber("۲٫۵"), 2.5);
  assert.strictEqual(parseNumber("۰/۵"), 0.5);
  assert.strictEqual(calc({ weight: "۲۰", conc: "۱۰" }).volume, "1 ml");
});

test("ambiguous or invalid input is rejected", () => {
  for (const bad of ["1,5", "1,000", "-5", "0", "abc", "1.2.3", "1e3"]) {
    assert.strictEqual(parseNumber(bad), null, bad);
  }
  assert.strictEqual(calc({ weight: "5000" }).error, "weight");
  assert.strictEqual(calc({ conc: "150" }).error, "percent");
  assert.deepStrictEqual(calc({ low: undefined, high: undefined }), {});
});

test("small volumes are not rounded to zero", () => {
  assert.strictEqual(calc({ weight: "0.03", low: 1, high: 1, doseUnit: "µg", conc: "10", concUnit: "mg/ml" }).volume, "0.000003 ml");
});

test("a per-animal dose ignores the weight", () => {
  const r = calc({ basis: "animal", low: 50, high: 50, weight: "" });
  assert.strictEqual(r.total, "50 mg");
  assert.strictEqual(r.volume, "0.5 ml");
  assert.strictEqual(calc({ basis: "animal", low: 50, high: 50, weight: "999999" }).total, "50 mg");
});

test("a per-m2 dose uses body surface area, dogs and cats only", () => {
  // 20 kg dog: 10.1 x 20000^(2/3) / 10000 = 0.7442 m2
  const dog = calc({ basis: "m2", low: 30, high: 30, species: "DOGS", conc: "1", concUnit: "mg/ml" });
  assert.strictEqual(dog.total, "22.33 mg");
  assert.strictEqual(dog.volume, "22.33 ml");
  // 4 kg cat: 10 x 4000^(2/3) / 10000 = 0.252 m2
  assert.strictEqual(calc({ basis: "m2", low: 100, high: 100, weight: "4", species: "CATS" }).total, "25.2 mg");
  assert.strictEqual(calc({ basis: "m2", species: "HORSES" }).error, "bsa");
  assert.deepStrictEqual(calc({ basis: "m2", species: "DOGS", weight: "" }), {});
});

test("a CRI is given per hour", () => {
  // 5 µg/kg/min x 20 kg x 60 = 6000 µg/h = 6 mg/h; at 1 mg/ml that is 6 ml/h
  const r = calc({ low: 5, high: 10, doseUnit: "µg", rate: "min", conc: "1", concUnit: "mg/ml" });
  assert.strictEqual(r.total, "6000 – 12000 µg/h");
  assert.strictEqual(r.volume, "6 – 12 ml/h");
  assert.strictEqual(calc({ low: 0.1, high: 0.1, rate: "hour", conc: "1", concUnit: "mg/ml" }).volume, "2 ml/h");
});

test("milliunits are converted to IU", () => {
  // 1 mU/kg/min x 20 kg x 60 = 1200 mU/h = 1.2 IU/h
  const r = calc({ low: 1, high: 1, doseUnit: "mU", rate: "min", conc: "20", concUnit: "IU/ml" });
  assert.strictEqual(r.volume, "0.06 ml/h");
  assert.strictEqual(calc({ doseUnit: "mU", concUnit: "mg/ml" }).error, "conc_unit");
});

test("a book range gives a volume range", () => {
  const r = calc({ low: 10, high: 20 });
  assert.strictEqual(r.total, "200 – 400 mg");
  assert.strictEqual(r.volume, "2 – 4 ml");
});

test("ng doses are shown in µg and divided by the concentration", () => {
  // 2 ng/kg x 20 kg = 40 ng = 0.04 µg; at 1 µg/ml that is 0.04 ml
  const r = calc({ low: 2, high: 2, doseUnit: "ng", conc: "1", concUnit: "µg/ml" });
  assert.strictEqual(r.total, "40 ng");
  assert.strictEqual(r.volume, "0.04 ml");
  assert.strictEqual(calc({ low: 2, high: 2, doseUnit: "ng", conc: "0.001", concUnit: "mg/ml" }).volume, "0.04 ml");
  assert.strictEqual(calc({ low: 2, high: 2, doseUnit: "ng", conc: "1000", concUnit: "ng/ml" }).volume, "0.04 ml");
  assert.strictEqual(calc({ low: 2, high: 2, doseUnit: "ng", conc: "1", concUnit: "IU/ml" }).error, "conc_unit");
});

test("mEq doses use mEq/ml and never mix with mg or IU", () => {
  // sodium bicarbonate 1 - 2 mEq/kg x 20 kg = 20 - 40 mEq; 8.4 % solution = 1 mEq/ml
  const r = calc({ low: 1, high: 2, doseUnit: "mEq", conc: "1", concUnit: "mEq/ml" });
  assert.strictEqual(r.total, "20 – 40 mEq");
  assert.strictEqual(r.volume, "20 – 40 ml");
  assert.strictEqual(calc({ low: 1, high: 2, doseUnit: "mEq", conc: "1", concUnit: "mg/ml" }).error, "conc_unit");
  assert.strictEqual(calc({ low: 1, high: 2, doseUnit: "mEq", conc: "1", concUnit: "IU/ml" }).error, "conc_unit");
  assert.strictEqual(calc({ low: 1, high: 2, doseUnit: "mg", conc: "1", concUnit: "mEq/ml" }).error, "conc_unit");
  assert.strictEqual(calc({ low: 1, high: 2, doseUnit: "mEq", conc: "" }).volume, null);
});

test("a dose per animal as a CRI (units/min) ignores the weight and is shown per hour", () => {
  // vasopressin 0.01 - 0.04 units/min = 0.6 - 2.4 units/h; 20 units/ml = 0.03 - 0.12 ml/h
  const r = calculate({ weight: "", low: 0.01, high: 0.04, doseUnit: "IU", basis: "animal", rate: "min", conc: "20", concUnit: "IU/ml" });
  assert.strictEqual(r.total, "0.6 – 2.4 IU/h");
  assert.strictEqual(r.volume, "0.03 – 0.12 ml/h");
});

test("a dose per cm3 of tumour uses the tumour volume, not the weight", () => {
  const r = calculate({ weight: "", tumor: "3", low: 0.5, high: 0.5, doseUnit: "ml", basis: "cm3" });
  assert.strictEqual(r.total, "1.5 ml");
  assert.strictEqual(r.volume, "1.5 ml");
  const mg = calculate({ weight: "", tumor: "4", low: 1, high: 1, doseUnit: "mg", basis: "cm3", conc: "3.3", concUnit: "mg/ml" });
  assert.strictEqual(mg.total, "4 mg");
  assert.strictEqual(mg.volume, "1.212 ml");
  assert.deepStrictEqual(calculate({ weight: "20", tumor: "", low: 1, high: 1, doseUnit: "mg", basis: "cm3" }), {});
  assert.strictEqual(calculate({ tumor: "abc", low: 1, high: 1, doseUnit: "mg", basis: "cm3" }).error, "tumor");
  assert.strictEqual(calculate({ tumor: "5000", low: 1, high: 1, doseUnit: "mg", basis: "cm3" }).error, "tumor");
});

test("exotic bases: water, solution, food, surface area", () => {
  const per = (basis, quantity, extra = {}) => calc({ basis, quantity, low: 20, high: 20, ...extra });
  assert.strictEqual(per("litre", "4", { conc: "10", concUnit: "mg/ml" }).total, "80 mg");
  assert.strictEqual(per("litre", "4", { conc: "10", concUnit: "mg/ml" }).volume, "8 ml");
  assert.strictEqual(per("ml", "10").total, "200 mg");
  assert.strictEqual(per("food", "0.5").total, "10 mg");
  assert.strictEqual(per("bsa", "0.1", { species: "Ferrets" }).total, "2 mg");
  assert.deepStrictEqual(per("litre", ""), {});
  assert.strictEqual(per("litre", "abc").error, "quantity");
  assert.deepStrictEqual(calc({ basis: "prep" }), {});
});

test("mmol only with mmol/ml", () => {
  assert.strictEqual(calc({ low: 1, high: 1, doseUnit: "mmol", conc: "2", concUnit: "mmol/ml" }).volume, "10 ml");
  assert.strictEqual(calc({ doseUnit: "mmol", concUnit: "mg/ml" }).error, "conc_unit");
  assert.strictEqual(calc({ concUnit: "mmol/ml" }).error, "conc_unit");
});

test("a very small volume is reported for the warning", () => {
  assert.ok(calc({ weight: "0.03", low: 0.5, high: 0.5, conc: "5", concUnit: "mg/ml" }).smallest < 0.01);
});
