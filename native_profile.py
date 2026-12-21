"""Versioned technical device profiles, built locally and loaded without XML."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

FORMAT = "ampero-device-profile-v2"
ALGORITHM_SHA256 = "39679566b54a418c1f34ebc054b2d7a60866ff5aae052c5756325cddbaaaa4d0"
# Pinned technical projection from the verified algorithm, independent of prose.
TECHNICAL_SHA256 = "9395d0aeef642db9d58713cba6efe196515500a7827a20f46a554748de5a4851"
SOURCE_ANOMALIES = [{"field": "step", "kind": "duplicate_attribute", "values": ["1", "10"],
                     "resolution": "keep_first_ambiguous"}]


def canonical(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def project(schema: dict) -> list[dict]:
    return [{"slot": model["slot"], "name": model["name"],
             "internal_model_id": model["internal_model_id"],
             "parameters": [{"id": p["id"], "name": p["name"], "order": p["source_order"],
                             "control_type": p["type"],
                             "stored": {"min": p["min"], "max": p["max"], "default": p["default"]},
                             "display": {"min": p["display_min"], "max": p["display_max"], "step": p["step"]},
                             "representation": {"value_type": p["value_type"], "frames": p["attributes"].get("Frames")},
                             "menu": [{k: entry[k] for k in ("ID", "Name") if k in entry} for entry in p["menu"]]}
                            for p in model["parameters"]]} for model in schema["models"]]


def build(algorithm: Path) -> dict:
    import ampero
    if hashlib.sha256(algorithm.read_bytes()).hexdigest() != ALGORITHM_SHA256:
        raise ValueError("Incompatible algorithm XML. Supply original Editor 1.6.0 algorithm_50.xml bytes")
    parsed = ampero.load_schema(algorithm)
    models = project(parsed)
    anomalies = [{"field": w["attribute"].lower(), "kind": w["kind"], "values": w["values"],
                  "resolution": "keep_first_ambiguous"} for w in parsed["warnings"] if w["kind"] == "duplicate_attribute"]
    return {"format": FORMAT, "profile_version": 1,
            "device": {"id": "ampero-mini", "name": "Ampero Mini", "hardware_code": "MP-50"},
            "slots": list(ampero.SLOTS), "adapter_policy": "ampero-mini-v3-1",
            "provenance": {"algorithm_sha256": ALGORITHM_SHA256, "editor_version": "1.6.0",
                           "resource": "Resource/Ampero/File/algorithm_50.xml"},
            "source_anomalies": anomalies,
            "models": models, "integrity": {"models_sha256": hashlib.sha256(canonical(models)).hexdigest()}}


def validate(document: dict) -> dict:
    import ampero
    if (not isinstance(document, dict)
            or set(document) != {"format", "profile_version", "device", "slots", "adapter_policy", "provenance", "source_anomalies", "models", "integrity"}
            or document["format"] != FORMAT or type(document["profile_version"]) is not int
            or document["profile_version"] != 1
            or document["device"] != {"id": "ampero-mini", "name": "Ampero Mini", "hardware_code": "MP-50"}
            or document["slots"] != list(ampero.SLOTS) or document["adapter_policy"] != "ampero-mini-v3-1"
            or document["source_anomalies"] != SOURCE_ANOMALIES
            or document["provenance"] != {"algorithm_sha256": ALGORITHM_SHA256, "editor_version": "1.6.0",
                                           "resource": "Resource/Ampero/File/algorithm_50.xml"}):
        raise ValueError("Invalid or unsupported native device profile version/device/policy/provenance")
    digest = hashlib.sha256(canonical(document["models"])).hexdigest()
    if digest != TECHNICAL_SHA256 or document["integrity"] != {"models_sha256": digest}:
        raise ValueError("Native profile technical data are incomplete, changed or incompatible with this adapter")
    return document


def load(path: Path) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON profile key")
            result[key] = value
        return result
    return validate(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                               parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Invalid JSON number"))))


def schema(document: dict) -> dict:
    """Adapt the clean native contract to the existing encoder's in-memory API."""
    validate(document)
    models = []
    warnings = []
    grouped = {}
    for model in document["models"]:
        parameters = []
        for p in model["parameters"]:
            parameters.append({"id": p["id"], "name": p["name"], "source_order": p["order"],
                               "type": p["control_type"], "default": p["stored"]["default"],
                               "min": p["stored"]["min"], "max": p["stored"]["max"],
                               "display_min": p["display"]["min"], "display_max": p["display"]["max"],
                               "step": p["display"]["step"], "value_type": p["representation"]["value_type"],
                               "attributes": {"Frames": p["representation"]["frames"]}, "menu": p["menu"]})
        models.append({"slot": model["slot"], "name": model["name"], "internal_model_id": model["internal_model_id"],
                       "parameters": parameters, "description": None})
        if len({p["id"] for p in parameters}) != len(parameters):
            warnings.append({"kind": "duplicate_parameter_id", "slot": model["slot"], "name": model["name"]})
        grouped.setdefault((model["slot"], model["internal_model_id"]), []).append(model["name"])
    for (slot, mid), names in grouped.items():
        if len(names) > 1:
            warnings.append({"kind": "duplicate_model_id", "slot": slot, "id": mid, "names": names})
    manifest = json.loads((Path(__file__).parent / "profiles/ampero-mini/profile.json").read_text(encoding="utf-8"))
    return {"format": "ampero-schema-v1", "source_sha256": ALGORITHM_SHA256,
            "metadata": {}, "models": models, "warnings": warnings, "device_profile": manifest}
