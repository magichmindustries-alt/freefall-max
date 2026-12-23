"""Cups in a gallon, miles in kilometers: worked out here, never guessed."""

import re

_KINDS = (
    # in meters
    {
        "inch|inches": 0.0254, "foot|feet": 0.3048, "yard|yards": 0.9144, "mile|miles": 1609.344, "millimeter|millimeters|millimetre|millimetres|mm": 0.001,
        "centimeter|centimeters|centimetre|centimetres|cm": 0.01, "meter|meters|metre|metres": 1.0, "kilometer|kilometers|kilometre|kilometres|km": 1000.0,
    },
    # in grams
    {
        "ounce|ounces|oz": 28.349523125, "pound|pounds|lb|lbs": 453.59237, "stone|stones": 6350.29318, "gram|grams|gramme|grammes": 1.0, "milligram|milligrams|mg": 0.001,
        "kilogram|kilograms|kilo|kilos|kg": 1000.0, "ton|tons": 907184.74,
    },
    # in milliliters, as they are in the United States
    {
        "teaspoon|teaspoons": 4.92892159375, "tablespoon|tablespoons": 14.78676478125, "fluid ounce|fluid ounces|ounce|ounces|oz": 29.5735295625, "cup|cups": 236.5882365,
        "pint|pints": 473.176473, "quart|quarts": 946.352946, "gallon|gallons": 3785.411784, "milliliter|milliliters|millilitre|millilitres|ml": 1.0, "liter|liters|litre|litres": 1000.0,
    },
    # in seconds
    {"second|seconds": 1.0, "minute|minutes": 60.0, "hour|hours": 3600.0, "day|days": 86400.0, "week|weeks": 604800.0, "year|years": 31536000.0, "decade|decades": 315360000.0, "century|centuries": 3153600000.0},
)  # fmt: skip
_UNIT = "|".join(sorted({n for kind in _KINDS for names in kind for n in names.split("|")}, key=len, reverse=True))
_DEGREES = r"(?:degrees?\s+)?(?P<{}>fahrenheit|celsius|centigrade|f|c)"
_N = r"(?P<{}>an?|half\s+an?|\d[\d,]*(?:\.\d+)?)"
_HOW_MANY = re.compile(
    rf"how\s+many\s+(?P<to>{_UNIT})\s+(?:(?:are|is)\s+)?(?:(?:there|they)\s+)?(?:(?:are|is)\s+)?(?:(?:in|to|make(?:\s+up)?|equals?)\s+)?{_N.format('n')}\s+(?P<of>{_UNIT})(?:\s+(?:is|are|make))?", re.I
)
_CONVERT = re.compile(
    rf"(?:convert|change|turn|what(?:'s|\s+is|\s+are)|how\s+much\s+(?:is|are))\s+{_N.format('n')}\s+(?P<of>{_UNIT})\s+(?:in|into|to|as)\s+(?P<to>{_UNIT})", re.I
)
_HEAT = re.compile(rf"(?:convert|change|turn|what(?:'s|\s+is)|how\s+(?:much|hot|cold|warm)\s+is)\s+(?P<minus>minus\s+|-)?(?P<n>\d+(?:\.\d+)?)\s+{_DEGREES.format('of')}\s+(?:in|into|to|as)\s+{_DEGREES.format('to')}", re.I)


def _shown(value: float) -> str:
    text = f"{value:,.2f}" if abs(value) >= 1 else f"{value:.4g}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _size(kind: dict, unit: str) -> float:
    return next((v for names, v in kind.items() if unit in names.split("|")), 0.0)


def measure(asked: str) -> str:
    """The answer to "how many cups in a gallon", or ""."""
    asked = " ".join(asked.split()).strip(" .!?")
    if m := _HEAT.fullmatch(asked):
        n, of, to = float(m["n"]) * (-1 if m["minus"] else 1), m["of"][0].lower(), m["to"][0].lower()
        if of == to:
            return ""
        names = {"f": "Fahrenheit", "c": "Celsius"}
        return f"{_shown(n)} degrees {names[of]} is {_shown((n - 32) * 5 / 9 if of == 'f' else n * 9 / 5 + 32)} degrees {names[to]}."
    m = _HOW_MANY.fullmatch(asked) or _CONVERT.fullmatch(asked)
    if m is None:
        return ""
    of, to, said = " ".join(m["of"].lower().split()), " ".join(m["to"].lower().split()), m["n"].lower()
    n = 0.5 if said.startswith("half") else 1.0 if said.startswith("a") else float(said.replace(",", ""))
    for kind in _KINDS:
        if (a := _size(kind, of)) and (b := _size(kind, to)) and a != b:
            whole = _shown(n * a / b)
            about = "about " if whole != _shown(round(n * a / b)) else ""
            return f"{said.capitalize()} {of} is {about}{whole} {to}."
    return ""
