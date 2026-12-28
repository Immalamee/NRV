// Normalize only the display copy. Cached API records retain their original units.
function inMeV(data) {
  const shift = data.unit === "keV" ? 3 : data.unit === "eV" ? 6 : 0;
  if (!shift) return data;
  const scale = 10 ** shift;
  const result = { ...data, unit: "MeV" };
  for (const key of ["value", "symmetric", "plus", "minus"]) {
    if (Number.isFinite(data[key])) result[key] = data[key] / scale;
  }
  if (Number.isInteger(data.precision)) result.precision += shift;
  if (data.interval) {
    const { lower, upper } = data.interval;
    if (Number.isFinite(lower) && Number.isFinite(upper))
      result.interval = { ...data.interval, lower: lower / scale, upper: upper / scale };
  }
  return result;
}

const units = {
  y: ["лет", "y"],
  s: ["с", "s"],
  ms: ["мс", "ms"],
  us: ["мкс", "µs"],
  µs: ["мкс", "µs"],
  μs: ["мкс", "µs"],
  ns: ["нс", "ns"],
  ps: ["пс", "ps"],
  fs: ["фс", "fs"],
  as: ["ас", "as"],
  m: ["мин", "min"],
  min: ["мин", "min"],
  h: ["ч", "h"],
  d: ["сут", "d"],
  MeV: ["МэВ", "MeV"],
  fm: ["фм", "fm"],
  u: ["а.е.м.", "u"],
  "%": ["%", "%"],
  1: ["", ""],
};
const numberFormats = new Map();
const sup = "⁰¹²³⁴⁵⁶⁷⁸⁹";

function nuclideUnits(language) {
  const unit = (code) => units[code]?.[language() === "ru" ? 0 : 1] ?? code ?? "";

  function exponentText(exponent) {
    return " × 10" + String(exponent).replace(/[-0-9]/g, (c) => (c === "-" ? "⁻" : sup[c]));
  }

  function number(value, digits = 6, scientificAllowed = true, precision = 0) {
    const magnitude = Math.abs(value);
    const scientific =
      scientificAllowed && magnitude !== 0 && (magnitude < 10 ** (2 - digits) || magnitude >= 1e6);
    const exponent = scientific ? Math.max(-323, Math.floor(Math.log10(magnitude))) : 0;
    const minimumFractionDigits = scientific ? 0 : Math.min(precision, digits);
    const key = [language(), digits, minimumFractionDigits].join(":");
    if (!numberFormats.has(key)) {
      numberFormats.set(
        key,
        new Intl.NumberFormat(language(), {
          minimumFractionDigits,
          maximumFractionDigits: digits,
          useGrouping: false,
        }),
      );
    }
    const text = numberFormats
      .get(key)
      .format(value / 10 ** exponent)
      .replace(/^-/, "−");
    return scientific ? text + exponentText(exponent) : text;
  }

  function quantityText(raw, { showUnit = true, digits = 6 } = {}) {
    const data = inMeV(raw);
    if (data.unit === "MeV" || data.unit === "u") digits = 9;
    if (data.unit === "%") digits = 10;
    const limits = { lt: "<", le: "≤", gt: ">", ge: "≥", ap: "≈", "<=": "≤", ">=": "≥", "~": "≈" };
    const limit = data.limit ? (limits[String(data.limit).toLowerCase()] ?? data.limit) : "";
    const precision = Number.isInteger(data.precision) && data.precision >= 0 ? data.precision : 0;
    let text = limit + number(data.value, digits, true, precision);
    if (Number.isFinite(data.interval?.lower) && Number.isFinite(data.interval?.upper)) {
      const { lower, upper, left_closed, right_closed } = data.interval;
      text =
        (left_closed ? "[" : "(") +
        number(lower, digits) +
        " … " +
        number(upper, digits) +
        (right_closed ? "]" : ")");
    }
    if (Number.isFinite(data.symmetric)) {
      const exponent = data.value ? Math.floor(Math.log10(Math.abs(data.value))) : 0;
      const relative = data.symmetric / 10 ** exponent;
      if (!limit && exponent >= 6 && relative >= 1e-6 && relative < 10) {
        text =
          "(" +
          number(data.value / 10 ** exponent, digits, false) +
          " ± " +
          number(relative, digits, false) +
          ")" +
          exponentText(exponent);
      } else text += " ± " + number(data.symmetric, digits, true, precision);
    }
    if (Number.isFinite(data.plus)) text += " +" + number(data.plus, digits);
    if (Number.isFinite(data.minus)) text += " −" + number(data.minus, digits);
    const suffix = showUnit && unit(data.unit);
    return text + (suffix ? " " + suffix : "");
  }

  function halfLifeText(raw) {
    if (!raw) return "";
    const match = /^([<>~]?)(\d+(?:\.\d+)?)\s+(\S+)(?:\s+(\d+(?:\.\d+)?))?$/.exec(raw);
    if (!match) return String(raw);
    const [, limit, value, code, error] = match;
    const prefix = /^([kMGTPEZY])y$/.exec(code);
    const factor = prefix ? 1000 ** ("kMGTPEZY".indexOf(prefix[1]) + 1) : 1;
    return quantityText({
      value: Number(value) * factor,
      unit: prefix ? "y" : code,
      symmetric: error ? Number(error) * factor : null,
      limit,
    });
  }

  return { unit, quantityText, halfLifeText };
}

export { inMeV, nuclideUnits };
