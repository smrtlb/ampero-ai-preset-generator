"""Mini V2.2 display domains and position-based controls. No build-time dependencies."""
from fractions import Fraction


def schema(document):
    models = []
    for model in document["models"]:
        parameters = []
        for p in model["parameters"]:
            item = dict(p, source_order=p["index"])
            if "sync" in p:
                item["sync"] = dict(p["sync"], divisions=document["divisions"])
            parameters.append(item)
        models.append(dict(model, internal_model_id=model["prst_id"], parameters=parameters))
    identity = {key: document[key] for key in ("format", "profile_version", "provenance", "adapter_policy")}
    return {"format": "ampero-schema-v1", "firmware": True, "models": models,
            "source_sha256": document["provenance"]["extraction_sha256"],
            "device_profile": {**document["device"], **identity}, "warnings": [], "metadata": {}}


def displayed(parameter, word, sync=False):
    if sync:
        link = parameter["sync"]
        index, remainder = divmod(word, link["stride"])
        if remainder or not 0 <= index < len(link["divisions"]):
            raise ValueError("Invalid synchronization word")
        return link["divisions"][index]
    if not parameter["min"] <= word <= parameter["max"]:
        raise ValueError("Invalid free control word")
    scale = parameter["scale"]
    if "values" in scale:
        return scale["values"][word]
    if word == scale.get("off"):
        return "Off"
    numerator = scale["origin"] + scale["increment"] * word
    return numerator if scale["divisor"] == 1 else numerator / scale["divisor"]


def stored(parameter, value, sync=False):
    """Strict inverse. A numeric value cannot stand in for a label or division."""
    scale = parameter["scale"]
    if sync:
        link = parameter["sync"]
        if isinstance(value, str) and value in link["divisions"]:
            return link["divisions"].index(value) * link["stride"]
        raise ValueError(f"{parameter['name']} requires a rhythmic division")
    if scale["kind"] == "enum" and isinstance(value, str):
        label = scale["aliases"].get(value, value)
        if label in scale["values"]:
            return scale["values"].index(label)
    elif value == "Off" and "off" in scale:
        return scale["off"]
    elif type(value) in (float, int):
        if scale["kind"] == "points" and value in scale["values"]:
            return scale["values"].index(value)
        if scale["kind"] == "linear":
            index = (Fraction(str(value)) * scale["divisor"] - scale["origin"]) / scale["increment"]
            if (index.denominator == 1 and parameter["min"] <= index <= parameter["max"]
                    and index != scale.get("off")):
                return int(index)
    raise ValueError(f"Invalid free value for {parameter['name']}")


def capability(model, parameter):
    scale = parameter["scale"]
    if "values" in scale:
        free = {"kind": "enum", "choices": scale["values"], "unit": scale["unit"]}
        if scale.get("aliases"):
            free["aliases"] = scale["aliases"]
    else:
        first = parameter["min"] + int(scale.get("off") == parameter["min"])
        last = parameter["max"] - int(scale.get("off") == parameter["max"])
        lo, hi = sorted((displayed(parameter, first), displayed(parameter, last)))
        free = {"kind": "integer" if scale["divisor"] == 1 else "number",
                "min": lo, "max": hi, "step": abs(scale["increment"]) / scale["divisor"],
                "unit": scale["unit"]}
        if "off" in scale:
            free.update(kind="integer_or_off", choices=["Off"])
    domain = free
    if "sync" in parameter:
        link = parameter["sync"]
        name = model["parameters"][link["switch_id"] - 1]["name"]
        domain = {"kind": "conditional", "depends_on": name, "requires_explicit_when": {name: "On"},
                  "when": {"Off": free, "On": {"kind": "enum", "unit": "rhythmic_division",
                                               "choices": link["divisions"]}}}
    return {**domain, "official_default": displayed(parameter, parameter["default"]),
            "parameter_aliases": parameter["aliases"]}


def resolve(model, resolved):
    supplied = {word: value for _, word, value in resolved}
    synchronized = set()
    for p in model["parameters"]:
        link = p.get("sync")
        if link and supplied.get(link["switch_id"], "Off") == "On":
            if p["id"] not in supplied:
                raise ValueError(f"Sync On requires an explicit division for {p['name']}")
            synchronized.add(p["id"])
    return [(p, word, stored(p, value, word in synchronized), value)
            for p, word, value in resolved]


def device_name(title):
    """Leave room for the firmware terminator in the 19-byte transfer window."""
    if not isinstance(title, str):
        raise ValueError("Expected a text title")
    title.encode("utf-8")
    safe = "".join(c if " " <= c <= "~" else " " for c in title).strip()
    return safe[:18].rstrip() or "Ampero Mini"
