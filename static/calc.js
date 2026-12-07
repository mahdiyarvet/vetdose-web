"use strict";
// Dose arithmetic only (no DOM), so it also works offline and can be tested
// with:  node --test
const VetCalc = (() => {
  const MG_PER_UNIT = { mg: 1, g: 1000, "µg": 0.001, ng: 0.000001 };
  const IU_PER_UNIT = { IU: 1, mU: 0.001 };
  const MEQ_PER_UNIT = { mEq: 1 };
  // Body surface area: m² = K × (weight in grams)^(2/3) ÷ 10 000
  const BSA_K = { DOGS: 10.1, CATS: 10.0 };
  const bsa = (kg, species) => BSA_K[species] * Math.pow(kg * 1000, 2 / 3) / 10000;

  // Accepts Persian / Arabic digits and the Persian decimal marks "٫" and "/".
  // A comma is rejected: "1,000" and "1,5" mean different things.
  function parseNumber(text) {
    const s = String(text).trim()
      .replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))
      .replace(/[٠-٩]/g, d => "٠١٢٣٤٥٦٧٨٩".indexOf(d))
      .replace(/[٫/]/g, ".");
    if (!/^(\d+(\.\d*)?|\.\d+)$/.test(s)) return null;
    const n = Number(s);
    return Number.isFinite(n) && n > 0 ? n : null;
  }

  const format = n => String(Number(n.toPrecision(4)));

  // mg/ml for mass units, IU/ml for IU, mEq/ml for mEq; null if not usable.
  function concentrationPerMl(text, unit) {
    const n = parseNumber(text);
    if (n === null) return null;
    if (unit === "mg/ml" || unit === "IU/ml" || unit === "mEq/ml") return n;
    if (unit === "%") return n <= 100 ? n * 10 : null;   // 1 % w/v = 10 mg/ml
    if (unit === "µg/ml") return n / 1000;
    if (unit === "ng/ml") return n / 1000000;
    return null;
  }

  // low/high: the book dose (equal when the book gives one number).
  // basis: per "kg", per "animal", per "m2" or per "cm3" of tumour (tumor = its volume in cm³);
  // rate "min" / "hour" for a CRI, whose results are always per hour.
  // Returns {} while incomplete, {error} for bad input, or {total, volume, formula}.
  function calculate({ weight, low, high, doseUnit, conc, concUnit, basis = "kg", rate = "", species, tumor = "" }) {
    const filled = v => String(v).trim() !== "";
    if (basis === "cm3") {
      const v = parseNumber(tumor);
      if (filled(tumor) && (v === null || v > 1000)) return { error: "tumor" };
      if (v === null || !(low > 0 && high >= low)) return {};
    }
    const needsWeight = basis !== "animal" && basis !== "cm3";
    const w = parseNumber(weight);
    if (needsWeight && filled(weight) && (w === null || w > 2000)) return { error: "weight" };
    if ((needsWeight && w === null) || !(low > 0 && high >= low)) return {};
    if (basis === "m2" && !BSA_K[species]) return { error: "bsa" };

    const ends = low === high ? [low] : [low, high];
    const range = values => values.map(format).join(" – ");
    const perHour = rate ? "/h" : "";
    let amounts, total, formula;
    if (basis === "cm3") {
      const v = parseNumber(tumor);
      amounts = ends.map(d => d * v);
      total = `${range(amounts)} ${doseUnit}`;
      formula = `${range(ends)} ${doseUnit}/cm³ × ${format(v)} cm³ = ${total}`;
    } else if (basis === "animal") {
      // a CRI per animal (e.g. units/min) is not scaled by weight
      const minutes = rate === "min" ? 60 : 1;
      amounts = ends.map(d => d * minutes);
      total = `${range(amounts)} ${doseUnit}${perHour}`;
      const per = rate === "min" ? "/min" : rate ? "/h" : "";
      formula = `${range(ends)} ${doseUnit}${per}${rate ? "" : "/animal"}${rate === "min" ? " × 60 min" : ""} = ${total}`;
    } else if (basis === "m2") {
      const area = bsa(w, species);
      amounts = ends.map(d => d * area);
      total = `${range(amounts)} ${doseUnit}`;
      formula = `BSA = ${BSA_K[species]} × (${format(w * 1000)} g)^(2/3) ÷ 10000 = ${format(area)} m²; `
        + `${range(ends)} ${doseUnit}/m² × ${format(area)} m² = ${total}`;
    } else {
      const minutes = rate === "min" ? 60 : 1;
      amounts = ends.map(d => d * w * minutes);
      total = `${range(amounts)} ${doseUnit}${perHour}`;
      const per = rate === "min" ? "/min" : rate ? "/h" : "";
      formula = `${range(ends)} ${doseUnit}/kg${per} × ${format(w)} kg${rate === "min" ? " × 60 min" : ""} = ${total}`;
    }

    if (doseUnit === "ml") return { total, volume: total, formula };
    // drops, strips, puffs, tablets...: a count, not a mass: no concentration, no volume
    if (!(doseUnit in MG_PER_UNIT) && !(doseUnit in IU_PER_UNIT) && !(doseUnit in MEQ_PER_UNIT)) return { total, volume: null, formula };
    if (!filled(conc)) return { total, volume: null, formula };

    if (parseNumber(conc) === null) return { error: "conc" };
    if (!concUnit) return { error: "conc_unit" };
    const perMl = concentrationPerMl(conc, concUnit);
    if (perMl === null) return { error: concUnit === "%" ? "percent" : "conc_unit" };
    // IU, mEq and mass concentrations cannot be converted into each other
    const isIU = doseUnit in IU_PER_UNIT;
    const isMEq = doseUnit in MEQ_PER_UNIT;
    if (isIU !== (concUnit === "IU/ml") || isMEq !== (concUnit === "mEq/ml")) return { error: "conc_unit" };

    // ng doses are shown in µg: a result such as 0.000003 mg would be unreadable
    const baseUnit = isIU ? "IU" : isMEq ? "mEq" : doseUnit === "ng" ? "µg" : "mg";
    const toMg = isIU || isMEq ? 1 : doseUnit === "ng" ? 1000 : 1;       // base units per mg/IU/mEq
    const factor = (isIU ? IU_PER_UNIT[doseUnit] : isMEq ? MEQ_PER_UNIT[doseUnit] : MG_PER_UNIT[doseUnit]) * toMg;
    const inBase = amounts.map(a => a * factor);
    const perMlBase = perMl * toMg;
    const volume = `${range(inBase.map(a => a / perMlBase))} ml${perHour}`;
    if (baseUnit !== doseUnit) formula += ` = ${range(inBase)} ${baseUnit}${perHour}`;
    formula += ` ÷ ${format(perMlBase)} ${baseUnit}/ml = ${volume}`;
    return { total, volume, formula };
  }

  return { parseNumber, concentrationPerMl, calculate, format };
})();

if (typeof module !== "undefined") module.exports = VetCalc;
