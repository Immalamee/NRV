import { nuclideUnits } from "./units.js";
import { state } from "../core/state.js";
import { esc } from "../core/controls.js";
import { tr } from "../core/language.js";
import { massInfo, overview } from "../chart-navigation.js";

// Цвета из массива $COLOR в webnrv/map/index.php
const NUCLIDE_COLORS = {
  stable: "#000000",
  alpha: "#ffff00",
  "beta-minus": "#0000ff",
  "beta-plus": "#ff0000",
  sf: "#008000",
  it: "#eeeeee",
  proton: "#c0a000",
  neutron: "#ffa0ff",
  triton: "#00ff00",
  "two-proton": "#c0c000",
  "two-neutron": "#ff80ff",
  unknown: "#808080",
};

function decayClass(item) {
  const c = item.decay_segments?.[0]?.category || "unknown";
  return `${c} ${item.estimated === true ? "mass-estimated" : ""}`.trim();
}

// По доле площади находим t для прямой x + y = t в единичном квадрате
function decayBoundary(p) {
  return p <= 0.5 ? Math.sqrt(2 * p) : 2 - Math.sqrt(2 * (1 - p));
}

function decayClip(points, t, below) {
  const out = [];
  for (let i = 0; i < points.length; i++) {
    const a = points[i],
      b = points[(i + 1) % points.length],
      fa = a[0] + a[1] - t,
      fb = b[0] + b[1] - t;
    const inside = below ? fa <= 1e-10 : fa >= -1e-10,
      next = below ? fb <= 1e-10 : fb >= -1e-10;
    if (inside) out.push(a);
    if (inside !== next) {
      const r = fa / (fa - fb);
      out.push([a[0] + r * (b[0] - a[0]), a[1] + r * (b[1] - a[1])]);
    }
  }
  return out;
}

function decayPolygon(begin, end) {
  return decayClip(
    decayClip(
      [
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ],
      decayBoundary(end),
      true,
    ),
    decayBoundary(begin),
    false,
  );
}

function nuclideBaseColor(x) {
  return NUCLIDE_COLORS[x.decay_segments?.[0]?.category || x.decay_category] || NUCLIDE_COLORS.unknown;
}

function nuclidePaint(x) {
  const segments = x.decay_segments?.length
    ? x.decay_segments
    : [{ category: x.decay_category || "unknown", weight: 100 }];
  if (segments.length === 1) return "";
  let begin = 0;
  const shapes = segments
    .map((s, i) => {
      const end = i === segments.length - 1 ? 1 : Math.min(1, begin + s.weight / 100),
        p = decayPolygon(begin, end);
      begin = end;
      return (
        `<polygon points="${p.map((v) => v.map((n) => (100 * n).toFixed(5)).join(",")).join(" ")}"` +
        ` fill="${NUCLIDE_COLORS[s.category] || NUCLIDE_COLORS.unknown}"/>`
      );
    })
    .join("");
  return `<svg class="nuclide-paint" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${shapes}</svg>`;
}

function nuclideInk(x) {
  const segments = x.decay_segments || [{ category: x.decay_category }];
  const c = segments.reduce((a, b) => ((b.weight || 0) > (a.weight || 0) ? b : a)).category;
  return (
    (["stable", "beta-minus", "beta-plus", "sf"].includes(c) ? "ink-light" : "ink-dark") +
    (segments.length > 1 ? " mixed-decay" : "")
  );
}

function decayDescription(x) {
  const ru = state.lang === "ru",
    names = {
      stable: ru ? "Стабильный" : "Stable",
      alpha: "α",
      "beta-minus": "β−",
      "beta-plus": "β+/EC",
      sf: ru ? "Спонтанное деление" : "Spontaneous fission",
      it: "IT",
      proton: "p",
      neutron: "n",
      triton: "t",
      "two-proton": "2p",
      "two-neutron": "2n",
      other: ru ? "Другой распад" : "Other decay",
    };
  const parts = [`${x.label} · Z=${x.z}, N=${x.n}`];
  if (x.decay_diagnostic === "conflicting_stability") {
    parts.push(
      ru
        ? "Стабилен по NUBASE2020, но в источнике также указан канал распада"
        : "Stable in NUBASE2020, with a decay mode also listed by the source",
    );
  } else if (names[x.decay_category]) {
    parts.push(names[x.decay_category]);
  } else if (x.decay_diagnostic === "unrecognized_decay") {
    parts.push(
      ru
        ? "Не удалось распознать основной канал распада"
        : "Unknown: primary decay mode could not be recognized",
    );
  } else if (x.decay_modes?.length) {
    parts.push(ru ? "Основной канал не определён" : "Primary decay mode undetermined");
  } else {
    parts.push(ru ? "Нет данных о каналах распада" : "Unknown: no decay mode data");
  }
  if (x.decay_segments?.[0]?.category === "unknown" && x.decay_modes?.length) {
    parts.push(
      x.decay_display_source
        ? ru
          ? "Unknown по эталону карты NRV"
          : "Unknown in the NRV chart reference"
        : x.decay_modes.every((m) => m.possible)
          ? ru
            ? "Каналы распада не подтверждены"
            : "No decay mode observed"
          : ru
            ? "Нет канала для заливки по правилам NRV1"
            : "No decay mode eligible for NRV1 coloring",
    );
  }
  const modeNames = {
    "2B-": "двойной β⁻",
    "2B+": "двойной β⁺",
    "2EC": "двойной электронный захват",
    "B-": "β⁻",
    "B+": "β⁺/EC",
  };
  const modeNamesEn = {
    "2B-": "double β⁻",
    "2B+": "double β⁺",
    "2EC": "double electron capture",
    "B-": "β⁻",
    "B+": "β⁺/EC",
  };
  for (const m of x.decay_modes || []) {
    const raw = m.raw || `${m.mode} ${m.branch_pct ?? "?"}%`;
    const name = (ru ? modeNames : modeNamesEn)[m.mode.toUpperCase()];
    const detail = m.possible
      ? ru
        ? "возможен, не наблюдался"
        : "possible, not observed"
      : m.intensity_unknown
        ? ru
          ? "наблюдался, доля неизвестна"
          : "observed, branching fraction unknown"
        : "";
    const channel = name ? `${name} (${raw})` : raw;
    parts.push(detail ? `${channel}: ${detail}` : channel);
  }
  if (x.abundance) {
    const amount = quantityText({ ...x.abundance, symmetric: x.abundance.uncertainty, unit: "%" });
    parts.push((ru ? "Изотопная распространённость: " : "Isotopic abundance: ") + amount);
  }
  if (x.decay_segments?.length > 1 && x.decay_segments[0].category === "stable") {
    parts.push(
      ru
        ? "Чёрная половина - условное обозначение распространённости по правилам NRV1"
        : "Black half marks the presence of abundance data by NRV1 convention",
    );
  }
  if (x.half_life) parts.push(`T½: ${halfLifeText(x.half_life)}`);
  if (x.decay_schematic)
    parts.push(
      x.decay_display_source
        ? ru
          ? "Пропорции заливки взяты из карты NRV"
          : "Segment proportions follow the NRV chart"
        : ru
          ? "Соотношение ветвей показано схематически"
          : "Branch proportions shown schematically",
    );
  if (x.primary_decay) parts.push((ru ? "Основной: " : "Primary: ") + x.primary_decay);
  if (x.estimated === true) parts.push(ru ? "Оценочная масса" : "Estimated mass");
  if (x.decay_modes?.some((m) => m.raw?.includes("#")))
    parts.push(ru ? "Есть оценочные сведения о распаде" : "Includes estimated decay data");
  parts.push(
    x.decay_source?.available
      ? `${x.decay_source.name} · ${x.decay_source.version.slice(0, 12)}`
      : ru
        ? "Источник распадов недоступен"
        : "Decay source unavailable",
  );
  return parts.join(" · ");
}

const { quantityText, halfLifeText } = nuclideUnits(() => state.lang);

function massText(item) {
  return Number.isFinite(item.mass_excess_kev)
    ? quantityText({ value: item.mass_excess_kev, unit: "keV" })
    : "";
}

function nuclideDescription(x) {
  if (overview.dataMode !== "mass") return decayDescription(x);
  const m = massInfo(x);
  const mass = massText(x) || "?";
  return `${x.label} · Z=${x.z}, A=${x.a}, N=${x.n} · ${tr("decay_colors_mass_excess")}: ${mass} · AME2020${
    m.outside ? " · " + tr("decay_colors_outside_range") : ""
  }${x.estimated ? " · " + tr("decay_colors_estimated_mass") : ""}`;
}

function nuclideLegend() {
  const ru = state.lang === "ru";
  return (
    `<b>${esc(tr("hub_legend"))}</b>` +
    [
      ["stable", ru ? "Стабильный" : "Stable"],
      ["alpha", "α"],
      ["beta-minus", "β−"],
      ["beta-plus", "β+/EC"],
      ["sf", ru ? "Спонтанное деление" : "Spontaneous fission"],
      ["it", ru ? "Изомерный переход" : "Isomeric transition"],
      ["proton", "p"],
      ["neutron", "n"],
      ["triton", "t"],
      ["two-proton", "2p"],
      ["two-neutron", "2n"],
      ["unknown", ru ? "Нет данных" : "Unknown"],
    ]
      .map(([c, label]) => `<div class="hub-leg"><i class="nuclide-swatch ${c}"></i>${esc(label)}</div>`)
      .join("")
  );
}

export {
  massText,
  NUCLIDE_COLORS,
  decayClass,
  decayPolygon,
  nuclideBaseColor,
  nuclideDescription,
  nuclideInk,
  nuclideLegend,
  nuclidePaint,
};
