from __future__ import annotations

from dataclasses import asdict, dataclass
import re
import unicodedata
from typing import Any

ELEMENTS = [
    "",
    "H",
    "He",
    "Li",
    "Be",
    "B",
    "C",
    "N",
    "O",
    "F",
    "Ne",
    "Na",
    "Mg",
    "Al",
    "Si",
    "P",
    "S",
    "Cl",
    "Ar",
    "K",
    "Ca",
    "Sc",
    "Ti",
    "V",
    "Cr",
    "Mn",
    "Fe",
    "Co",
    "Ni",
    "Cu",
    "Zn",
    "Ga",
    "Ge",
    "As",
    "Se",
    "Br",
    "Kr",
    "Rb",
    "Sr",
    "Y",
    "Zr",
    "Nb",
    "Mo",
    "Tc",
    "Ru",
    "Rh",
    "Pd",
    "Ag",
    "Cd",
    "In",
    "Sn",
    "Sb",
    "Te",
    "I",
    "Xe",
    "Cs",
    "Ba",
    "La",
    "Ce",
    "Pr",
    "Nd",
    "Pm",
    "Sm",
    "Eu",
    "Gd",
    "Tb",
    "Dy",
    "Ho",
    "Er",
    "Tm",
    "Yb",
    "Lu",
    "Hf",
    "Ta",
    "W",
    "Re",
    "Os",
    "Ir",
    "Pt",
    "Au",
    "Hg",
    "Tl",
    "Pb",
    "Bi",
    "Po",
    "At",
    "Rn",
    "Fr",
    "Ra",
    "Ac",
    "Th",
    "Pa",
    "U",
    "Np",
    "Pu",
    "Am",
    "Cm",
    "Bk",
    "Cf",
    "Es",
    "Fm",
    "Md",
    "No",
    "Lr",
    "Rf",
    "Db",
    "Sg",
    "Bh",
    "Hs",
    "Mt",
    "Ds",
    "Rg",
    "Cn",
    "Nh",
    "Fl",
    "Mc",
    "Lv",
    "Ts",
    "Og",
]
Z_BY_SYMBOL = {s.lower(): z for z, s in enumerate(ELEMENTS) if s}
SYMBOL_BY_Z = {z: s for z, s in enumerate(ELEMENTS) if s}

ELEMENT_ALIASES: dict[str, str] = {
    "водород": "H",
    "водорода": "H",
    "hydrogen": "H",
    "гелий": "He",
    "гелия": "He",
    "гелием": "He",
    "гелию": "He",
    "helium": "He",
    "литий": "Li",
    "лития": "Li",
    "литием": "Li",
    "литию": "Li",
    "литие": "Li",
    "lithium": "Li",
    "бериллий": "Be",
    "бериллия": "Be",
    "beryllium": "Be",
    "бор": "B",
    "бора": "B",
    "boron": "B",
    "углерод": "C",
    "углерода": "C",
    "углеродом": "C",
    "углероду": "C",
    "carbon": "C",
    "азот": "N",
    "азота": "N",
    "nitrogen": "N",
    "кислород": "O",
    "кислорода": "O",
    "oxygen": "O",
    "фтор": "F",
    "фтора": "F",
    "fluorine": "F",
    "неон": "Ne",
    "неона": "Ne",
    "neon": "Ne",
    "натрий": "Na",
    "натрия": "Na",
    "sodium": "Na",
    "магний": "Mg",
    "магния": "Mg",
    "magnesium": "Mg",
    "алюминий": "Al",
    "алюминия": "Al",
    "aluminum": "Al",
    "aluminium": "Al",
    "кремний": "Si",
    "кремния": "Si",
    "silicon": "Si",
    "фосфор": "P",
    "фосфора": "P",
    "phosphorus": "P",
    "сера": "S",
    "серы": "S",
    "sulfur": "S",
    "sulphur": "S",
    "хлор": "Cl",
    "хлора": "Cl",
    "chlorine": "Cl",
    "аргон": "Ar",
    "аргона": "Ar",
    "argon": "Ar",
    "калий": "K",
    "калия": "K",
    "potassium": "K",
    "кальций": "Ca",
    "кальция": "Ca",
    "calcium": "Ca",
    "титан": "Ti",
    "титана": "Ti",
    "titanium": "Ti",
    "хром": "Cr",
    "хрома": "Cr",
    "chromium": "Cr",
    "марганец": "Mn",
    "марганца": "Mn",
    "manganese": "Mn",
    "железо": "Fe",
    "железа": "Fe",
    "железом": "Fe",
    "железу": "Fe",
    "железе": "Fe",
    "iron": "Fe",
    "кобальт": "Co",
    "кобальта": "Co",
    "cobalt": "Co",
    "никель": "Ni",
    "никеля": "Ni",
    "nickel": "Ni",
    "медь": "Cu",
    "меди": "Cu",
    "copper": "Cu",
    "цинк": "Zn",
    "цинка": "Zn",
    "zinc": "Zn",
    "серебро": "Ag",
    "серебра": "Ag",
    "silver": "Ag",
    "кадмий": "Cd",
    "кадмия": "Cd",
    "cadmium": "Cd",
    "олово": "Sn",
    "олова": "Sn",
    "tin": "Sn",
    "йод": "I",
    "йода": "I",
    "iodine": "I",
    "ксенон": "Xe",
    "ксенона": "Xe",
    "xenon": "Xe",
    "цезий": "Cs",
    "цезия": "Cs",
    "cesium": "Cs",
    "caesium": "Cs",
    "барий": "Ba",
    "бария": "Ba",
    "barium": "Ba",
    "вольфрам": "W",
    "вольфрама": "W",
    "tungsten": "W",
    "платина": "Pt",
    "платины": "Pt",
    "platinum": "Pt",
    "золото": "Au",
    "золота": "Au",
    "gold": "Au",
    "ртуть": "Hg",
    "ртути": "Hg",
    "mercury": "Hg",
    "свинец": "Pb",
    "свинца": "Pb",
    "lead": "Pb",
    "висмут": "Bi",
    "висмута": "Bi",
    "bismuth": "Bi",
    "торий": "Th",
    "тория": "Th",
    "thorium": "Th",
    "уран": "U",
    "урана": "U",
    "uranium": "U",
    "плутоний": "Pu",
    "плутония": "Pu",
    "plutonium": "Pu",
    "кюрий": "Cm",
    "кюрия": "Cm",
    "curium": "Cm",
}

LIGHT_PARTICLES: dict[str, tuple[int, int, str, str]] = {
    "n": (0, 1, "n", "neutron"),
    "n-1": (0, 1, "n", "neutron"),
    "n1": (0, 1, "n", "neutron"),
    "1n": (0, 1, "n", "neutron"),
    "neutron": (0, 1, "n", "neutron"),
    "нейтрон": (0, 1, "n", "neutron"),
    "p": (1, 1, "p", "proton"),
    "p-1": (1, 1, "p", "proton"),
    "p1": (1, 1, "p", "proton"),
    "1p": (1, 1, "p", "proton"),
    "h-1": (1, 1, "p", "proton"),
    "h1": (1, 1, "p", "proton"),
    "1h": (1, 1, "p", "proton"),
    "proton-1": (1, 1, "p", "proton"),
    "proton": (1, 1, "p", "proton"),
    "протон": (1, 1, "p", "proton"),
    "d": (1, 2, "d", "deuteron"),
    "d-2": (1, 2, "d", "deuteron"),
    "d2": (1, 2, "d", "deuteron"),
    "2d": (1, 2, "d", "deuteron"),
    "h-2": (1, 2, "d", "deuteron"),
    "h2": (1, 2, "d", "deuteron"),
    "2h": (1, 2, "d", "deuteron"),
    "deuteron-2": (1, 2, "d", "deuteron"),
    "deuteron": (1, 2, "d", "deuteron"),
    "дейтрон": (1, 2, "d", "deuteron"),
    "t": (1, 3, "t", "triton"),
    "t-3": (1, 3, "t", "triton"),
    "t3": (1, 3, "t", "triton"),
    "3t": (1, 3, "t", "triton"),
    "h-3": (1, 3, "t", "triton"),
    "h3": (1, 3, "t", "triton"),
    "3h": (1, 3, "t", "triton"),
    "triton-3": (1, 3, "t", "triton"),
    "triton": (1, 3, "t", "triton"),
    "тритон": (1, 3, "t", "triton"),
    "тритий": (1, 3, "t", "triton"),
    "a": (2, 4, "alpha", "alpha"),
    "a-4": (2, 4, "alpha", "alpha"),
    "a4": (2, 4, "alpha", "alpha"),
    "4a": (2, 4, "alpha", "alpha"),
    "he-4": (2, 4, "alpha", "alpha"),
    "alpha": (2, 4, "alpha", "alpha"),
    "альфа": (2, 4, "alpha", "alpha"),
    "he4": (2, 4, "alpha", "alpha"),
    "4he": (2, 4, "alpha", "alpha"),
    "g": (0, 0, "gamma", "photon"),
    "gamma": (0, 0, "gamma", "photon"),
    "photon": (0, 0, "gamma", "photon"),
    "гамма": (0, 0, "gamma", "photon"),
    "фотон": (0, 0, "gamma", "photon"),
    "γ": (0, 0, "gamma", "photon"),
}


@dataclass(frozen=True)
class Nucleus:
    raw: str
    symbol: str
    z: int
    a: int
    normalized: str
    compact: str
    latex: str
    kind: str = "nucleus"
    name: str | None = None

    @property
    def n(self) -> int:
        return self.a - self.z

    @property
    def solver_normalized(self) -> str:
        return solver_nuclide_name_from_za(self.z, self.a, fallback=self.normalized)

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "n": self.n, "solver_normalized": self.solver_normalized}


def _normalize_symbol(symbol: str) -> str:
    symbol = symbol.strip()
    return symbol[:1].upper() + symbol[1:].lower() if symbol else symbol


def _plain(value: str) -> str:
    return unicodedata.normalize("NFKC", value).lower().replace("ё", "е").strip()


def solver_nuclide_name_from_za(z: int, a: int, *, fallback: str = "") -> str:
    aliases = {
        (0, 1): "n",
        (1, 1): "H-1",
        (1, 2): "H-2",
        (1, 3): "H-3",
        (2, 3): "He-3",
        (2, 4): "He-4",
    }
    return aliases.get((int(z), int(a)), fallback)


def solver_nuclide_name(value: str | Nucleus | None) -> str:
    nucleus = value if isinstance(value, Nucleus) else parse_nucleus(value)
    if nucleus is None:
        return str(value or "").strip()
    return solver_nuclide_name_from_za(nucleus.z, nucleus.a, fallback=nucleus.normalized)


def _canonical_nucleus(raw: str, symbol: str, z: int, a: int) -> Nucleus:
    light = {
        (0, 1): ("n", "neutron"),
        (1, 1): ("p", "proton"),
        (1, 2): ("d", "deuteron"),
        (1, 3): ("t", "triton"),
        (2, 4): ("alpha", "alpha"),
    }
    if (z, a) in light:
        canonical, name = light[(z, a)]
        return Nucleus(
            raw=raw,
            symbol=canonical,
            z=z,
            a=a,
            normalized=canonical,
            compact=canonical,
            latex=r"\alpha" if canonical == "alpha" else canonical,
            kind="light_particle",
            name=name,
        )
    return Nucleus(
        raw=raw,
        symbol=symbol,
        z=z,
        a=a,
        normalized=f"{symbol}-{a}",
        compact=f"{a}{symbol}",
        latex=rf"^{{{a}}}\mathrm{{{symbol}}}",
    )


def parse_element_reference(value: str | None) -> dict[str, Any] | None:
    """Символ элемента без массового числа оставляем без привязки к изотопу"""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    cleaned = re.sub(r"[^A-Za-zА-Яа-яЁё]", "", raw)
    symbol = _normalize_symbol(cleaned)
    z = Z_BY_SYMBOL.get(symbol.lower())
    if z is None:
        symbol = ELEMENT_ALIASES.get(_plain(cleaned))
        z = Z_BY_SYMBOL.get(symbol.lower()) if symbol else None
    if z is None or not symbol:
        return None
    return {"raw": raw, "symbol": symbol, "z": z}


def normalize_isotope_digits(value: str) -> str:
    return value.translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789"))


def parse_nucleus(value: str | None) -> Nucleus | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    cleaned = (
        normalize_isotope_digits(raw)
        .replace("^{", "")
        .replace("}", "")
        .replace("^", "")
        .replace("−", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("_", "")
        .strip()
    )
    low = _plain(cleaned).replace(" ", "")
    if low in LIGHT_PARTICLES:
        z, a, canonical, name = LIGHT_PARTICLES[low]
        return Nucleus(
            raw=raw,
            symbol=canonical,
            z=z,
            a=a,
            normalized=canonical,
            compact=canonical,
            latex=r"\alpha" if canonical == "alpha" else (r"\gamma" if canonical == "gamma" else canonical),
            kind="photon" if canonical == "gamma" else "light_particle",
            name=name,
        )

    # Вводят и «литий-6», и «6 лития», и «iron 56»
    word_match = re.fullmatch(
        r"(?:(?P<a1>\d{1,3})\s*[- ]?\s*(?P<name1>[A-Za-zА-Яа-яЁё]+)|"
        r"(?P<name2>[A-Za-zА-Яа-яЁё]+)\s*[- ]?\s*(?P<a2>\d{1,3}))",
        cleaned,
        re.I,
    )
    if word_match:
        name = word_match.group("name1") or word_match.group("name2")
        element = parse_element_reference(name)
        if element:
            a = int(word_match.group("a1") or word_match.group("a2"))
            z = int(element["z"])
            if a >= z and a > 0:
                symbol = str(element["symbol"])
                return _canonical_nucleus(raw, symbol, z, a)

    patterns = [
        r"(?P<a>\d{1,3})\s*(?P<sym>[A-Za-z]{1,3})",
        r"(?P<sym>[A-Za-z]{1,3})[-\s]?(?P<a>\d{1,3})",
    ]
    match = None
    for pattern in patterns:
        match = re.fullmatch(pattern, cleaned)
        if match:
            break
    if not match:
        return None

    symbol = _normalize_symbol(match.group("sym"))
    z = Z_BY_SYMBOL.get(symbol.lower())
    if z is None:
        return None
    a = int(match.group("a"))
    if a < z or a <= 0:
        return None
    return _canonical_nucleus(raw, symbol, z, a)


def compound_nucleus(projectile: Nucleus, target: Nucleus) -> Nucleus | None:
    z = projectile.z + target.z
    a = projectile.a + target.a
    symbol = SYMBOL_BY_Z.get(z)
    if not symbol:
        return None
    return Nucleus(
        raw=f"{projectile.compact}+{target.compact}",
        symbol=symbol,
        z=z,
        a=a,
        normalized=f"{symbol}-{a}",
        compact=f"{a}{symbol}",
        latex=rf"^{{{a}}}\mathrm{{{symbol}}}^*",
        kind="compound_nucleus",
    )


def exfor_target(nucleus: Nucleus) -> str:
    if nucleus.kind == "light_particle":
        return nucleus.normalized
    return f"{nucleus.symbol.upper()}-{nucleus.a}"


def exfor_projectile(nucleus: Nucleus) -> str:
    if nucleus.kind == "light_particle":
        return "a" if nucleus.normalized == "alpha" else nucleus.normalized
    # Лёгкие ядра в EXFOR часто обозначены как p, d, t и α
    aliases = {(1, 1): "p", (1, 2): "d", (1, 3): "t", (2, 3): "3He", (2, 4): "a"}
    return aliases.get((nucleus.z, nucleus.a), nucleus.compact)


def parse_energy(text: str) -> list[dict[str, Any]]:
    pattern = re.compile(r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>MeV|МэВ|мэв|keV|кэВ|GeV|ГэВ|eV|эВ)\b", re.I)
    out = []
    for m in pattern.finditer(text):
        value = float(m.group("value").replace(",", "."))
        unit = m.group("unit")
        low = unit.lower()
        if low in {"kev", "кэв"}:
            mev = value / 1_000.0
        elif low in {"gev", "гэв"}:
            mev = value * 1_000.0
        elif low in {"ev", "эв"}:
            mev = value / 1_000_000.0
        else:
            mev = value
        out.append({"raw": m.group(0), "value": value, "unit": unit, "mev": mev})
    return out


def _nucleus_token_pattern() -> str:
    names = "|".join(sorted((re.escape(k) for k in ELEMENT_ALIASES), key=len, reverse=True))
    return (
        rf"(?:\^?\d{{1,3}}\s*[A-Za-z]{{1,3}}|[A-Za-z]{{1,3}}[-\s]?\d{{1,3}}"
        rf"|\d{{1,3}}\s*(?:{names})|(?:{names})[-\s]?\d{{1,3}}"
        "|alpha|альфа|neutron|нейтрон|proton|протон"
        "|deuteron|дейтрон|triton|тритон|тритий|gamma|гамма|фотон|γ|[npdtag])"
    )


def extract_nuclei(text: str) -> list[Nucleus]:
    found: list[Nucleus] = []
    seen: set[tuple[int, int, str]] = set()
    for m in re.finditer(_nucleus_token_pattern(), text, re.I):
        nucleus = parse_nucleus(m.group(0))
        if not nucleus:
            continue
        key = (nucleus.z, nucleus.a, nucleus.kind)
        if key not in seen:
            found.append(nucleus)
            seen.add(key)
    return found


def parse_reaction(text: str) -> list[dict[str, Any]]:
    reactions: list[dict[str, Any]] = []
    seen: set[str] = set()
    token = _nucleus_token_pattern()

    for m in re.finditer(rf"(?P<p>{token})\s*\+\s*(?P<t>{token})", text, re.I):
        p = parse_nucleus(m.group("p"))
        t = parse_nucleus(m.group("t"))
        if not p or not t:
            continue
        key = f"{p.normalized}+{t.normalized}"
        if key in seen:
            continue
        comp = compound_nucleus(p, t)
        reactions.append(
            {
                "notation": "sum",
                "raw": m.group(0),
                "projectile": p.as_dict(),
                "target": t.as_dict(),
                "channel": None,
                "ejectile": None,
                "residual": None,
                "normalized": f"{p.normalized} + {t.normalized}",
                "compact": f"{p.compact} + {t.compact}",
                "compound_nucleus": comp.as_dict() if comp else None,
            }
        )
        seen.add(key)

    compact_re = re.compile(
        rf"(?P<t>{token})\s*\(\s*(?P<p>{token})\s*,\s*(?P<out>[A-Za-z0-9+\-αа-яА-Я]+)\s*\)\s*(?P<r>{token})?",
        re.I,
    )
    for m in compact_re.finditer(text):
        t = parse_nucleus(m.group("t"))
        p = parse_nucleus(m.group("p"))
        residual = parse_nucleus(m.group("r")) if m.group("r") else None
        out_raw = m.group("out")
        ejectile = parse_nucleus(out_raw)
        channel_low = out_raw.lower()
        channel = {
            "el": "elastic",
            "elastic": "elastic",
            "inl": "inelastic",
            "inelastic": "inelastic",
            "g": "capture",
            "gamma": "capture",
            "f": "fission",
        }.get(channel_low, channel_low)
        if not p or not t:
            continue
        key = f"{p.normalized}+{t.normalized}:{channel}:{residual.normalized if residual else ''}"
        if key in seen:
            continue
        comp = compound_nucleus(p, t)
        reactions.append(
            {
                "notation": "compact",
                "raw": m.group(0),
                "projectile": p.as_dict(),
                "target": t.as_dict(),
                "channel": channel,
                "ejectile": ejectile.as_dict() if ejectile else {"raw": out_raw},
                "residual": residual.as_dict() if residual else None,
                "normalized": f"{t.compact}({p.compact},{out_raw}){residual.compact if residual else ''}",
                "compact": m.group(0).replace(" ", ""),
                "compound_nucleus": comp.as_dict() if comp else None,
            }
        )
        seen.add(key)
    return reactions


def extract_entities(text: str) -> dict[str, Any]:
    return {
        "nuclei": [n.as_dict() for n in extract_nuclei(text)],
        "energies": parse_energy(text),
        "reactions": parse_reaction(text),
    }
