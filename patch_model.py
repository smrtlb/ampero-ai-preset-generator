"""Constrained Stage 4 Patch JSON -> PRST adapter for one FullChain class.

This deliberately does not generalize the legacy encoder.  It accepts only the
reviewed Level 2 exact FullChain structural class and writes known,
profile-defined parameter words.
"""
from __future__ import annotations

from decimal import Decimal
import hashlib
from pathlib import Path
import struct
from typing import Any

import ampero
import model_transition_registry as transition_registry

FORMAT = "ampero-patch-v1"
FORMAT_V2 = "ampero-patch-v2"
FORMAT_V3 = "ampero-patch-v3"
FORMAT_V4 = "ampero-patch-v4"
PROFILE = "ampero-mini"
_AMP_ACCEPTANCE_TRANSITION_ID = "amp-marshell800-to-soloist100lead-v1"
_AMP_ACCEPTANCE_EXPECTED_NAME = "MSAmp"
_EMPEROR_CLEAN_TRANSITION_ID = "amp-marshell800-to-emperorclean-v1"
_EMPEROR_CLEAN_EXPECTED_NAME = "Test"
_VOXY_30HW_TB_TRANSITION_ID = "amp-marshell800-to-voxy30hw-tb-v1"
_VOXY_30HW_TB_EXPECTED_NAME = "Test"
_V3_DONOR_FILENAMES = {
    "rvb-room-to-hall-v1": "hall-target.prst",
    "amp-marshell800-to-soloist100lead-v1": "soloist-target.prst",
    "amp-marshell800-to-emperorclean-v1": "target.prst",
    "amp-marshell800-to-voxy30hw-tb-v1": "target.prst",
}
_ACCEPTANCE_LIFECYCLES = frozenset(("BINARY_CONFIRMED", "SOFTWARE_IMPLEMENTED"))
# Retained as the public identity of the original hardware-tested template, not
# as an input allowlist.
TEMPLATE_SHA256 = "24e80460bbe42d125b5e2c883a8f7d71f2b28156f106b372c16234947e3ad435"
PROFILE_ALGORITHM_SHA256 = "39679566b54a418c1f34ebc054b2d7a60866ff5aae052c5756325cddbaaaa4d0"
PROFILE_DESCRIPTION_SHA256 = "fa57b8c3ae5a7e43751dac6b316925841bbc231115074e40198ea66dcc36ac0e"
FILE_SIZE = 510
PRESET_OFFSET = 40
PRESET_SIZE = 467
CHECKSUM_OFFSETS = frozenset((508, 509))
SLOTS = ("FX1", "FX2", "AMP", "NR", "CAB", "EQ", "FX3", "DLY", "RVB")
# slot: (model id, model name, contiguous active prefix length)
MODELS = {
    "FX1": (0, "Comprosso", 2), "FX2": (81, "Toucher", 5),
    "AMP": (63, "Marshell 800", 6), "NR": (0, "Smart Gate", 1),
    "CAB": (9, "UK G12M 1x12", 7), "EQ": (4, "Para EQ", 15),
    "FX3": (1, "Grand Choruium", 4), "DLY": (2, "Pure Eko", 5),
    "RVB": (0, "Room", 4),
}
_RVB_TRANSITION = transition_registry.TRANSITIONS[0]
# Backward-compatible public constants for the unchanged v2 JSON helper/tests.
# Execution resolves trusted registry entries instead of using these aliases.
MODEL_SWITCH_DONOR_SHA256 = _RVB_TRANSITION.donor_file_sha256
MODEL_SWITCH_DONOR_BLOCK_SHA256 = _RVB_TRANSITION.donor_block_sha256
MODEL_SWITCH_SLOT = _RVB_TRANSITION.slot
MODEL_SWITCH_SOURCE = (_RVB_TRANSITION.source_model_id,
                       _RVB_TRANSITION.source_model_name, 4)
MODEL_SWITCH_TARGET = (_RVB_TRANSITION.target_model_id,
                       _RVB_TRANSITION.target_model_name,
                       _RVB_TRANSITION.target_active_prefix_length)

class PatchValidationError(ValueError):
    """Input is outside the deliberately small Stage 4 boundary."""

SOURCE_VALID_WRITABLE = "SOURCE_VALID_WRITABLE"
SOURCE_VALID_PRESERVE_ONLY = "SOURCE_VALID_PRESERVE_ONLY"
SOURCE_REJECT = "SOURCE_REJECT"

def _identity(slot, ids, confidence="PROFILE_SUPPORTED"):
    return {(slot, pid): ("identity_0_100", "unitless", confidence, 0, 100) for pid in ids}

# (slot, parameter id): conversion id, required displayed unit, confidence, stored bounds
REGISTRY = {}
REGISTRY.update(_identity("FX1", (1, 2), "DIRECT_CONFIRMED"))
REGISTRY.update(_identity("FX2", (1, 2, 3, 4)))
REGISTRY.update(_identity("AMP", range(1, 7)))
REGISTRY.update(_identity("NR", (1,)))
REGISTRY.update(_identity("CAB", range(2, 6)))
REGISTRY.update(_identity("FX3", range(1, 4)))
REGISTRY.update(_identity("DLY", (1, 2)))
REGISTRY.update(_identity("RVB", (1, 2, 3)))
for pid in (2, 5, 8, 11): REGISTRY[("EQ", pid)] = ("para_eq_q", "Q", "DIRECT_CONFIRMED" if pid == 2 else "PROFILE_SUPPORTED", 0, 99)
REGISTRY[("EQ", 15)] = ("identity_0_100", "unitless", "PROFILE_SUPPORTED", 0, 100)
REGISTRY[("CAB", 1)] = ("cab_mic", "enum", "DIRECT_CONFIRMED", 1, 10)
REGISTRY[("CAB", 6)] = ("cab_low_cut", "Hz", "DIRECT_CONFIRMED", 0, 1981)
REGISTRY[("FX2", 5)] = ("toucher_mode", "enum", "DIRECT_CONFIRMED", 0, 1)
REGISTRY[("DLY", 5)] = ("trail", "switch", "DIRECT_CONFIRMED", 0, 1)
REGISTRY[("RVB", 4)] = ("trail", "switch", "DIRECT_CONFIRMED", 0, 1)
# Explicit class B raw stored entries only.
for pid, hi in ((1,35),(4,90),(7,90),(10,110)): REGISTRY[("EQ", pid)] = ("raw_stored", None, "PROFILE_SUPPORTED", 0, hi)
for pid in (3,6,9,12,13,14): REGISTRY[("EQ", pid)] = ("raw_stored", None, "PROFILE_SUPPORTED", 0, 24)
REGISTRY[("CAB", 7)] = ("raw_stored", None, "PROFILE_SUPPORTED", 0, 1800)
REGISTRY[("DLY", 3)] = ("raw_stored", None, "PROFILE_SUPPORTED", 0, 3980)
SYNC_KEYS = frozenset((('FX3', 4), ('DLY', 4)))
IMPLICIT_IDENTITY_KEYS = frozenset(
    key for key, spec in REGISTRY.items() if spec[0] == "identity_0_100"
)

def _object(value: Any, fields: set[str], label: str) -> dict:
    if not isinstance(value, dict) or set(value) != fields:
        raise PatchValidationError(f"Invalid {label} fields")
    return value

def _int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PatchValidationError(f"{label} must be an integer")
    return value

def _trusted_profile(schema):
    """Accept only an exact copy of the locally hash-validated Mini profile."""
    try:
        trusted = ampero.load_device_profile(PROFILE)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise PatchValidationError("Invalid ampero-mini device profile") from exc
    manifest = trusted.get("device_profile", {})
    if manifest.get("id") != PROFILE or trusted.get("source_sha256") != PROFILE_ALGORITHM_SHA256:
        raise PatchValidationError("Invalid ampero-mini device profile")
    if manifest.get("format") == "ampero-device-profile-v2":
        import native_profile
        # Native loading validates the entire envelope and pins the model projection.
        if (manifest.get("provenance", {}).get("algorithm_sha256") != PROFILE_ALGORITHM_SHA256
                or manifest.get("integrity", {}).get("models_sha256") != native_profile.TECHNICAL_SHA256):
            raise PatchValidationError("Invalid ampero-mini device profile")
    elif (manifest.get("algorithm", {}).get("sha256") != PROFILE_ALGORITHM_SHA256
            or manifest.get("description_en", {}).get("sha256") != PROFILE_DESCRIPTION_SHA256):
        raise PatchValidationError("Invalid ampero-mini device profile")
    if schema is not None and schema != trusted:
        raise PatchValidationError("Invalid ampero-mini device profile")
    return trusted

def _profile_model(schema, slot: str, model_id: int, name: str, prefix: int) -> dict:
    matches = ampero.candidates(schema, slot, model_id)
    if len(matches) != 1 or matches[0]["name"] != name:
        raise PatchValidationError("Profile model resolution mismatch")
    ids = [p["id"] for p in matches[0]["parameters"]]
    if len(ids) != len(set(ids)) or ids != list(range(1, prefix + 1)):
        raise PatchValidationError("Active-prefix layout mismatch")
    return matches[0]

def _source_classification(slot: str, parameter: dict, stored: int) -> str:
    """Classify a source word independently from requested write authority."""
    pid = parameter["id"]
    key = (slot, pid)
    if key in SYNC_KEYS:
        return SOURCE_VALID_PRESERVE_ONLY if stored == 0 else SOURCE_REJECT
    if parameter["type"] == "Combox":
        if not 0 <= stored < len(parameter["menu"]):
            return SOURCE_REJECT
        if key == ("CAB", 1) and stored not in (1, 10):
            return SOURCE_VALID_PRESERVE_ONLY
        return SOURCE_VALID_WRITABLE if key in REGISTRY else SOURCE_VALID_PRESERVE_ONLY
    if parameter["type"] == "Switch":
        if stored not in (0, 1):
            return SOURCE_REJECT
        return SOURCE_VALID_WRITABLE if key in REGISTRY else SOURCE_VALID_PRESERVE_ONLY
    lo, hi = parameter["min"], parameter["max"]
    if lo is not None and hi is not None:
        if not lo <= stored <= hi:
            return SOURCE_REJECT
        if key == ("CAB", 7) and stored == 1801:
            return SOURCE_VALID_PRESERVE_ONLY
        return SOURCE_VALID_WRITABLE if key in REGISTRY else SOURCE_VALID_PRESERVE_ONLY
    if key in IMPLICIT_IDENTITY_KEYS:
        return SOURCE_VALID_WRITABLE if 0 <= stored <= 100 else SOURCE_REJECT
    return SOURCE_REJECT

def _region_map(positions: dict[str, tuple[int, int]]) -> tuple[dict, ...]:
    """Partition every byte of the exact 510-byte shape without overlap."""
    regions = [
        {"kind": "framing_geometry", "start": 0, "end": 8},
        {"kind": "metadata", "start": 8, "end": 14},
        {"kind": "framing_geometry", "start": 14, "end": 16},
        {"kind": "metadata", "start": 16, "end": 32},
        {"kind": "framing_geometry", "start": 32, "end": PRESET_OFFSET + 8},
        {"kind": "metadata", "start": PRESET_OFFSET + 8, "end": PRESET_OFFSET + 12},
        {"kind": "preset_name", "start": PRESET_OFFSET + 12, "end": PRESET_OFFSET + 32},
        {"kind": "metadata", "start": PRESET_OFFSET + 32, "end": PRESET_OFFSET + 103},
    ]
    for slot in SLOTS:
        pos, prefix = positions[slot]
        regions.extend((
            {"kind": "enabled", "slot": slot, "start": pos, "end": pos + 1},
            {"kind": "model", "slot": slot, "start": pos + 1, "end": pos + 3},
        ))
        for pid in range(1, prefix + 1):
            start = pos + 3 + 2 * (pid - 1)
            regions.append({"kind": "active_prefix", "slot": slot, "parameter_id": pid,
                            "start": start, "end": start + 2})
        regions.append({"kind": "opaque_tail", "slot": slot,
                        "start": pos + 3 + 2 * prefix, "end": pos + 33})
    regions.extend((
        {"kind": "metadata", "start": PRESET_OFFSET + 103 + 33 * len(SLOTS),
         "end": PRESET_OFFSET + PRESET_SIZE},
        {"kind": "trailer_marker", "start": 507, "end": 508},
        {"kind": "checksum", "start": 508, "end": FILE_SIZE},
    ))
    coverage = [None] * FILE_SIZE
    for index, region in enumerate(regions):
        if not 0 <= region["start"] <= region["end"] <= FILE_SIZE:
            raise PatchValidationError("Invalid byte-region geometry")
        for offset in range(region["start"], region["end"]):
            if coverage[offset] is not None:
                raise PatchValidationError("Overlapping byte-region geometry")
            coverage[offset] = index
    if any(index is None for index in coverage):
        raise PatchValidationError("Incomplete byte-region geometry")
    return tuple(regions)

def _template_modules(template: bytes, schema, model_specs=MODELS) -> dict[str, tuple[int, int]]:
    try:
        records = ampero.layout(template)
    except (ValueError, struct.error) as exc:
        raise PatchValidationError("Invalid source PRST structure or checksum") from exc
    if len(template) != FILE_SIZE or records != [(PRESET_OFFSET, PRESET_SIZE)]:
        raise PatchValidationError("Template must have exact one-preset geometry")
    off, _ = records[0]
    result = {}
    for index, slot in enumerate(SLOTS):
        pos = off + 103 + 33 * index
        mid, name, prefix = model_specs[slot]
        if ampero.u16(template, pos + 1) != mid:
            raise PatchValidationError("Model ID assertion failed")
        if template[pos] != 1:
            raise PatchValidationError("Enabled-state assertion failed")
        model = _profile_model(schema, slot, mid, name, prefix)
        for parameter in model["parameters"]:
            stored = ampero.u16(template, pos + 3 + 2 * (parameter["id"] - 1))
            if _source_classification(slot, parameter, stored) == SOURCE_REJECT:
                raise PatchValidationError("Active source value outside structural domain")
        result[slot] = (pos, prefix)
    _region_map(result)
    return result

def _convert(slot: str, pid: int, supplied: dict) -> tuple[int, str, str, str]:
    spec = REGISTRY.get((slot, pid))
    if not spec:
        raise PatchValidationError("Unsupported parameter")
    if not isinstance(supplied, dict):
        raise PatchValidationError("Value must be an object")
    conversion, unit, confidence, lo, hi = spec
    rep = supplied.get("representation")
    if rep == "stored":
        _object(supplied, {"representation", "value"}, "stored value")
        value = _int(supplied["value"], "Stored value")
        if not lo <= value <= hi:
            raise PatchValidationError("Stored value outside supported bounds")
        if conversion == "cab_mic" and value not in (1, 10):
            raise PatchValidationError("Unsupported CAB Mic stored target")
        return value, rep, confidence, conversion
    if rep != "displayed":
        raise PatchValidationError("Unknown value representation")
    _object(supplied, {"representation", "value", "unit"}, "displayed value")
    if conversion == "raw_stored":
        raise PatchValidationError("Displayed write unsupported")
    if supplied["unit"] != unit:
        raise PatchValidationError("Invalid displayed unit")
    value = supplied["value"]
    if conversion == "identity_0_100":
        value = _int(value, "Displayed value")
        stored = value
    elif conversion == "toucher_mode":
        if value not in ("Guitar", "Bass"): raise PatchValidationError("Invalid Toucher Mode")
        stored = {"Guitar": 0, "Bass": 1}[value]
    elif conversion == "cab_mic":
        if value not in ("Dyn57", "Rib 121"): raise PatchValidationError("Invalid CAB Mic Type")
        stored = {"Dyn57": 1, "Rib 121": 10}[value]
    elif conversion == "cab_low_cut":
        if value == "Off": stored = 0
        else:
            value = _int(value, "Low Cut")
            if not 20 <= value <= 2000:
                raise PatchValidationError("Low Cut must be Off or 20..2000 Hz")
            stored = value - 19
    elif conversion == "para_eq_q":
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise PatchValidationError("Q must be an exact decimal")
        decimal = Decimal(str(value))
        if not decimal.is_finite():
            raise PatchValidationError("Q must be a finite exact decimal")
        if decimal < Decimal("0.1") or decimal > Decimal("10.0") or decimal * 10 != (decimal * 10).to_integral_value():
            raise PatchValidationError("Q must be 0.1..10.0 in exact tenths")
        stored = int(decimal * 10 - 1)
    elif conversion == "trail":
        if value not in ("Off", "On"): raise PatchValidationError("Invalid Trail state")
        stored = {"Off": 0, "On": 1}[value]
    else: raise PatchValidationError("Unsupported conversion")
    if not lo <= stored <= hi: raise PatchValidationError("Displayed value outside supported bounds")
    return stored, rep, confidence, conversion


def displayed_from_stored(slot: str, pid: int, stored: int) -> dict[str, object] | None:
    """Decode one registry-approved stored value for read-only inspection.

    This is deliberately the inverse of the existing displayed write authority.
    Raw-stored controls and values outside their approved semantic domains are
    not public inspection data.
    """
    spec = REGISTRY.get((slot, pid))
    if spec is None:
        return None
    conversion, unit, confidence, lo, hi = spec
    if conversion == "raw_stored" or isinstance(stored, bool) or not isinstance(stored, int):
        return None
    if not lo <= stored <= hi:
        return None
    if conversion == "identity_0_100":
        value = stored
    elif conversion == "toucher_mode":
        if stored not in (0, 1):
            return None
        value = ("Guitar", "Bass")[stored]
    elif conversion == "cab_mic":
        if stored not in (1, 10):
            return None
        value = {1: "Dyn57", 10: "Rib 121"}[stored]
    elif conversion == "cab_low_cut":
        value = "Off" if stored == 0 else stored + 19
    elif conversion == "para_eq_q":
        value = round((stored + 1) / 10, 1)
    elif conversion == "trail":
        if stored not in (0, 1):
            return None
        value = ("Off", "On")[stored]
    else:
        return None
    result = {"value": value, "unit": unit, "confidence": confidence,
              "conversion": conversion}
    return result

def validate_patch(patch: dict, template: bytes, schema=None) -> list[dict]:
    """Validate completely and return normalized immutable write instructions."""
    source = bytes(template)
    schema = _trusted_profile(schema)
    _object(patch, {"format", "device_profile", "template", "modules"}, "patch")
    if patch["format"] != FORMAT: raise PatchValidationError("Unsupported patch format")
    if patch["device_profile"] != PROFILE: raise PatchValidationError("Unsupported device profile")
    assertion = _object(patch["template"], {"sha256", "preset_index", "expected_name"}, "template assertion")
    if assertion["preset_index"] != 0:
        raise PatchValidationError("Template preset-index assertion mismatch")
    if assertion["sha256"] != hashlib.sha256(source).hexdigest():
        raise PatchValidationError("Template SHA-256 mismatch")
    positions = _template_modules(source, schema)
    current_name = source[PRESET_OFFSET + 12:PRESET_OFFSET + 32].split(b"\0")[0].decode(
        "utf-8", errors="replace")
    if assertion["expected_name"] != current_name:
        raise PatchValidationError("Preset name assertion failed")
    if not isinstance(patch["modules"], list) or not patch["modules"]:
        raise PatchValidationError("Modules must be a non-empty list")
    seen_slots, seen_parameters, writes = set(), set(), []
    for module in patch["modules"]:
        _object(module, {"slot", "model", "expected_enabled", "parameters"}, "module")
        slot = module["slot"]
        if slot not in MODELS: raise PatchValidationError("Unknown slot")
        if slot in seen_slots: raise PatchValidationError("Duplicate slot")
        seen_slots.add(slot)
        mid, name, prefix = MODELS[slot]
        if _object(module["model"], {"id", "name"}, "model") != {"id": mid, "name": name}:
            raise PatchValidationError("Model assertion mismatch")
        if module["expected_enabled"] is not True: raise PatchValidationError("Enabled-state assertion mismatch")
        if not isinstance(module["parameters"], list): raise PatchValidationError("Parameters must be a list")
        pos, _ = positions[slot]
        for parameter in module["parameters"]:
            _object(parameter, {"id", "name", "value"}, "parameter")
            pid = _int(parameter["id"], "Parameter ID")
            key = (slot, pid)
            if key in seen_parameters: raise PatchValidationError("Duplicate parameter edit")
            seen_parameters.add(key)
            if not 1 <= pid <= prefix: raise PatchValidationError("Edit targets opaque tail")
            model = ampero.candidates(schema, slot, mid)[0]
            controls = [p for p in model["parameters"] if p["id"] == pid]
            if len(controls) != 1 or parameter["name"] != controls[0]["name"]:
                raise PatchValidationError("Incorrect or unknown parameter name")
            stored, representation, confidence, conversion = _convert(slot, pid, parameter["value"])
            writes.append({"slot": slot, "model_id": mid, "parameter_id": pid,
                           "offset": pos + 3 + 2 * (pid - 1), "stored": stored,
                           "source_representation": representation, "confidence": confidence,
                           "conversion": conversion})
    return writes


def _runtime_transition(slot: str, current_model: dict, target_model: dict,
                        schema) -> transition_registry.Transition:
    """Resolve one public v4 model selection without exposing donor metadata."""
    try:
        transition_registry.validate_registry(schema)
        matches = [entry for entry in transition_registry.TRANSITIONS
                   if entry.slot == slot
                   and current_model == {"id": entry.source_model_id,
                                         "name": entry.source_model_name}
                   and target_model == {"id": entry.target_model_id,
                                        "name": entry.target_model_name}
                   and transition_registry.runtime_executable(entry)]
    except (TypeError, ValueError) as exc:
        raise PatchValidationError("Unknown or invalid model transition") from exc
    if len(matches) != 1:
        raise PatchValidationError("Unsupported model switch")
    return matches[0]


def _source_class_for_template(source: bytes, schema):
    matches = []
    for source_class in transition_registry.SOURCE_CLASSES:
        try:
            positions = _validate_source_class(source, schema, source_class.source_class_id)
        except PatchValidationError:
            continue
        matches.append((source_class, positions))
    if len(matches) != 1:
        raise PatchValidationError("Source does not match one exact supported class")
    return matches[0]


def _v4_template_assertion(patch: dict, source: bytes) -> None:
    assertion = _object(patch["template"],
                        {"sha256", "preset_index", "expected_name"},
                        "template assertion")
    if (not isinstance(assertion["sha256"], str)
            or assertion["preset_index"] != 0
            or not isinstance(assertion["expected_name"], str)):
        raise PatchValidationError("Malformed template assertion")
    if assertion["sha256"] != hashlib.sha256(source).hexdigest():
        raise PatchValidationError("Template SHA-256 mismatch")
    current_name = source[PRESET_OFFSET + 12:PRESET_OFFSET + 32].split(b"\0")[0].decode(
        "utf-8", errors="replace")
    if assertion["expected_name"] != current_name:
        raise PatchValidationError("Preset name assertion failed")


def _v4_model(value: Any, label: str) -> dict:
    model = _object(value, {"id", "name"}, label)
    if isinstance(model["id"], bool) or not isinstance(model["id"], int):
        raise PatchValidationError(f"{label} id must be an integer")
    if not isinstance(model["name"], str) or not model["name"]:
        raise PatchValidationError(f"{label} name must be a non-empty string")
    return model


def _validate_patch_v4_intent(patch: dict, schema) -> tuple[list[dict], dict[str, dict], dict[str, dict]]:
    """Validate v4 shape and semantic conflicts without needing source bytes."""
    _trusted_profile(schema)
    if not isinstance(patch, dict) or set(patch) != {
            "format", "device_profile", "template", "operations"}:
        raise PatchValidationError("Invalid v4 patch fields")
    if patch["format"] != FORMAT_V4:
        raise PatchValidationError("Unsupported patch format")
    if patch["device_profile"] != PROFILE:
        raise PatchValidationError("Unsupported device profile")
    operations = patch["operations"]
    if not isinstance(operations, list) or not 1 <= len(operations) <= 32:
        raise PatchValidationError("Operations must contain 1..32 operations")

    normalized = []
    switches: dict[str, dict] = {}
    parameter_models: dict[str, dict] = {}
    parameter_keys = set()
    seen = set()
    for operation in operations:
        if not isinstance(operation, dict):
            raise PatchValidationError("Operation must be an object")
        kind = operation.get("operation")
        if kind == "parameter_adjustment":
            _object(operation, {"operation", "slot", "model", "expected_enabled",
                                "parameter", "value"}, "v4 parameter operation")
            slot = operation["slot"]
            if slot not in SLOTS:
                raise PatchValidationError("Unknown slot")
            model = _v4_model(operation["model"], "model")
            if operation["expected_enabled"] is not True:
                raise PatchValidationError("Enabled-state assertion mismatch")
            parameter = _object(operation["parameter"], {"id", "name"}, "parameter")
            pid = _int(parameter["id"], "Parameter ID")
            if not isinstance(parameter["name"], str) or not parameter["name"]:
                raise PatchValidationError("Parameter name must be a non-empty string")
            value = _object(operation["value"],
                            {"representation", "value", "unit"},
                            "displayed value")
            if value["representation"] != "displayed":
                raise PatchValidationError("v4 values must use displayed representation")
            key = (slot, pid)
            identity = ("parameter", slot, model["id"], model["name"], pid,
                        parameter["name"], value["representation"],
                        repr(value["value"]), value["unit"])
            if identity in seen:
                raise PatchValidationError("Duplicate v4 operation")
            seen.add(identity)
            if key in parameter_keys:
                raise PatchValidationError("Duplicate parameter write")
            parameter_keys.add(key)
            if slot in switches:
                raise PatchValidationError("Switched slots are switch-only")
            prior = parameter_models.get(slot)
            if prior is not None and prior != model:
                raise PatchValidationError("Parameter edits reference unrelated models")
            parameter_models[slot] = model
            normalized.append(operation)
        elif kind == "model_selection":
            _object(operation, {"operation", "slot", "current_model", "target_model"},
                    "v4 model operation")
            slot = operation["slot"]
            if slot not in SLOTS:
                raise PatchValidationError("Unknown slot")
            current = _v4_model(operation["current_model"], "current model")
            target = _v4_model(operation["target_model"], "target model")
            identity = ("model", slot, current["id"], current["name"],
                        target["id"], target["name"])
            if identity in seen:
                raise PatchValidationError("Duplicate v4 operation")
            seen.add(identity)
            if slot in switches:
                raise PatchValidationError("Duplicate model selection for slot")
            if slot in parameter_models:
                raise PatchValidationError("Model selection conflicts with parameter edits")
            _runtime_transition(slot, current, target, schema)
            switches[slot] = operation
            normalized.append(operation)
        else:
            raise PatchValidationError("Unsupported v4 operation")
    return normalized, switches, parameter_models


def validate_patch_v4(patch: dict, template: bytes | None = None, schema=None) -> dict:
    """Strictly validate and normalize a public multi-operation v4 patch.

    With no template this validates the public intent shape and semantics. A
    supplied template additionally validates its exact source class and all
    source/template assertions before any generation.
    """
    schema = _trusted_profile(schema)
    normalized, switches, parameter_models = _validate_patch_v4_intent(patch, schema)
    by_slot = {slot: index for index, slot in enumerate(SLOTS)}
    normalized.sort(key=lambda op: (0 if op["operation"] == "model_selection" else 1,
                                    by_slot[op["slot"]],
                                    op.get("parameter", {}).get("id", -1)))
    if template is None:
        return {"format": FORMAT_V4, "device_profile": PROFILE,
                "template": patch["template"], "operations": normalized}

    source = _snapshot(template, "source")
    _v4_template_assertion(patch, source)
    source_class, positions = _source_class_for_template(source, schema)
    transitions = {}
    for slot, operation in switches.items():
        transition = _runtime_transition(slot, operation["current_model"],
                                         operation["target_model"], schema)
        transitions[slot] = transition
        if transition.source_class_id != source_class.source_class_id:
            raise PatchValidationError("Model transition source class mismatch")
        if operation["current_model"] != {
                "id": source_class.model_chain[SLOTS.index(slot)][1],
                "name": source_class.model_chain[SLOTS.index(slot)][2]}:
            raise PatchValidationError("Model selection source model mismatch")
    for slot, model in parameter_models.items():
        expected = source_class.model_chain[SLOTS.index(slot)]
        if model != {"id": expected[1], "name": expected[2]}:
            raise PatchValidationError("Parameter model does not match source")
        if slot in switches:
            raise PatchValidationError("Switched slots are switch-only")

    writes = []
    for operation in normalized:
        if operation["operation"] != "parameter_adjustment":
            continue
        slot = operation["slot"]
        pid = operation["parameter"]["id"]
        expected_model = source_class.model_chain[SLOTS.index(slot)]
        prefix = len(ampero.candidates(schema, slot, expected_model[1])[0]["parameters"])
        if not 1 <= pid <= prefix:
            raise PatchValidationError("Edit targets opaque tail")
        model = ampero.candidates(schema, slot, expected_model[1])[0]
        controls = [p for p in model["parameters"] if p["id"] == pid]
        if len(controls) != 1 or controls[0]["name"] != operation["parameter"]["name"]:
            raise PatchValidationError("Incorrect or unknown parameter name")
        try:
            stored, representation, confidence, conversion = _convert(
                slot, pid, operation["value"])
        except PatchValidationError:
            raise
        pos, _ = positions[slot]
        writes.append({"slot": slot, "model_id": expected_model[1],
                       "parameter_id": pid, "offset": pos + 3 + 2 * (pid - 1),
                       "stored": stored, "source_representation": representation,
                       "confidence": confidence, "conversion": conversion})
    return {"source": source, "source_class": source_class, "positions": positions,
            "operations": normalized, "switches": transitions, "writes": writes}

def _verify_output(source: bytes, output: bytes, writes: list[dict], regions: tuple[dict, ...]) -> None:
    """Enforce the Level 2 target/checksum-only mutation postcondition."""
    if len(source) != FILE_SIZE or len(output) != FILE_SIZE:
        raise PatchValidationError("Internal generation length failure")
    active = {(r.get("slot"), r.get("parameter_id"), r["start"]): r
              for r in regions if r["kind"] == "active_prefix"}
    target_offsets = set()
    for write in writes:
        key = (write["slot"], write["parameter_id"], write["offset"])
        if key not in active or write["offset"] in target_offsets or write["offset"] + 1 in target_offsets:
            raise PatchValidationError("Internal generation target-region failure")
        target_offsets.update((write["offset"], write["offset"] + 1))
        if ampero.u16(output, write["offset"]) != write["stored"]:
            raise PatchValidationError("Internal generation target-value failure")
    allowed = target_offsets | CHECKSUM_OFFSETS
    if any(a != b for index, (a, b) in enumerate(zip(source, output)) if index not in allowed):
        raise PatchValidationError("Internal generation changed an unauthorized byte")
    if output[-2:] != ampero.checksum(output):
        raise PatchValidationError("Internal generation checksum failure")
    try:
        if ampero.layout(output) != [(PRESET_OFFSET, PRESET_SIZE)]:
            raise PatchValidationError("Internal generation geometry failure")
    except (ValueError, struct.error) as exc:
        raise PatchValidationError("Internal generation produced invalid PRST") from exc

def generate_prst(patch: dict, template: bytes, schema=None, donor=None) -> tuple[bytes, list[dict]]:
    """Validate before mutation, then deterministically write only approved uint16s."""
    if isinstance(patch, dict) and patch.get("format") == FORMAT_V4:
        if donor is not None:
            raise PatchValidationError("ampero-patch-v4 does not accept donor bytes")
        return generate_prst_v4(patch, template, schema)
    if isinstance(patch, dict) and patch.get("format") == FORMAT_V2:
        # Permit the explicit donor as either the named argument or the third
        # positional argument, while retaining the v1 call signature behavior.
        if donor is None and isinstance(schema, (bytes, bytearray, memoryview)):
            donor, schema = schema, None
        if donor is None:
            raise PatchValidationError("Donor bytes required for ampero-patch-v2")
        return generate_prst_v2(patch, template, donor, schema)
    if isinstance(patch, dict) and patch.get("format") == FORMAT_V3:
        if donor is not None:
            raise PatchValidationError("ampero-patch-v3 does not accept donor bytes")
        return generate_prst_v3(patch, template, schema)
    source = bytes(template)
    writes = validate_patch(patch, source, schema)
    positions = {slot: (PRESET_OFFSET + 103 + 33 * index, MODELS[slot][2])
                 for index, slot in enumerate(SLOTS)}
    regions = _region_map(positions)
    output = bytearray(source)
    for write in writes: struct.pack_into("<H", output, write["offset"], write["stored"])
    output[-2:] = ampero.checksum(output)
    result = bytes(output)
    _verify_output(source, result, writes, regions)
    return result, writes


def _load_v3_donor(transition: transition_registry.Transition) -> bytes:
    """Load only the fixture pinned by the trusted transition registry."""
    filename = _V3_DONOR_FILENAMES.get(transition.transition_id)
    if filename is None:
        raise PatchValidationError("No trusted donor is configured for model transition")
    path = Path(__file__).resolve().parent / transition.evidence_reference / filename
    try:
        return path.read_bytes()
    except OSError as exc:
        raise PatchValidationError("Trusted model-switch donor is unavailable") from exc


def _verify_v4_output(validated: dict, output: bytes) -> None:
    """Enforce v4 byte preservation for writes and atomic donor regions."""
    source = validated["source"]
    if len(source) != FILE_SIZE or len(output) != FILE_SIZE:
        raise PatchValidationError("Internal v4 generation length failure")
    allowed = set(CHECKSUM_OFFSETS)
    for transition in validated["switches"].values():
        _, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
        allowed.update(range(start, end))
    for write in validated["writes"]:
        allowed.update((write["offset"], write["offset"] + 1))
        if ampero.u16(output, write["offset"]) != write["stored"]:
            raise PatchValidationError("Internal v4 target-value failure")
    if any(a != b for index, (a, b) in enumerate(zip(source, output))
           if index not in allowed):
        raise PatchValidationError("Internal v4 changed an unauthorized byte")
    for transition in validated["switches"].values():
        _, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
        donor = _load_v3_donor(transition)
        if output[start:end] != donor[start:end]:
            raise PatchValidationError("Internal v4 donor block failure")
    if output[-2:] != ampero.checksum(output):
        raise PatchValidationError("Internal v4 checksum failure")
    try:
        if ampero.layout(output) != [(PRESET_OFFSET, PRESET_SIZE)]:
            raise PatchValidationError("Internal v4 geometry failure")
    except (ValueError, struct.error) as exc:
        raise PatchValidationError("Internal v4 produced invalid PRST") from exc


def generate_prst_v4(patch: dict, template: bytes, schema=None) -> tuple[bytes, list[dict]]:
    """Validate and deterministically execute one normalized multi-operation patch."""
    validated = validate_patch_v4(patch, template, schema)
    output = bytearray(validated["source"])
    instructions = []
    for operation in validated["operations"]:
        if operation["operation"] == "model_selection":
            transition = validated["switches"][operation["slot"]]
            donor = _load_v3_donor(transition)
            _, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
            _validate_model_switch_donor(donor, _trusted_profile(schema), transition)
            output[start:end] = donor[start:end]
            instructions.append({"operation": "model_selection", "slot": transition.slot,
                                 "current_model": operation["current_model"],
                                 "target_model": operation["target_model"],
                                 "start": start, "end": end})
        else:
            write = next(item for item in validated["writes"]
                         if item["slot"] == operation["slot"]
                         and item["parameter_id"] == operation["parameter"]["id"])
            struct.pack_into("<H", output, write["offset"], write["stored"])
            instructions.append({"operation": "parameter_adjustment", "slot": write["slot"],
                                 "parameter_id": write["parameter_id"],
                                 "offset": write["offset"], "stored": write["stored"]})
    output[-2:] = ampero.checksum(output)
    result = bytes(output)
    _verify_v4_output(validated, result)
    return result, instructions


def _validate_patch_v3(patch: dict, template: bytes, schema=None) -> dict:
    """Validate public intent and return an internal v1/v2 dispatch request."""
    source = _snapshot(template, "source")
    _trusted_profile(schema)
    if not isinstance(patch, dict) or set(patch) not in (
            {"format", "device_profile", "template", "modules"},
            {"format", "device_profile", "template", "model_switch"}):
        raise PatchValidationError("Invalid v3 patch fields")
    if patch["format"] != FORMAT_V3:
        raise PatchValidationError("Unsupported patch format")
    if patch["device_profile"] != PROFILE:
        raise PatchValidationError("Unsupported device profile")
    assertion = _object(patch["template"], {"sha256", "preset_index", "expected_name"},
                        "template assertion")
    if (not isinstance(assertion["sha256"], str)
            or assertion["preset_index"] != 0
            or not isinstance(assertion["expected_name"], str)):
        raise PatchValidationError("Malformed template assertion")
    if "modules" in patch:
        if not isinstance(patch["modules"], list) or not patch["modules"]:
            raise PatchValidationError("Modules must be a non-empty list")
        internal = {"format": FORMAT, "device_profile": PROFILE,
                    "template": patch["template"], "modules": patch["modules"]}
        return {"kind": "parameters", "patch": internal}

    switch = _object(patch["model_switch"], {"slot", "current_model", "target_model"},
                     "v3 model switch")
    current_model = _object(switch["current_model"], {"id", "name"}, "current model")
    target_model = _object(switch["target_model"], {"id", "name"}, "target model")
    try:
        trusted_schema = _trusted_profile(schema)
        transition_registry.validate_registry(trusted_schema)
        matches = [entry for entry in transition_registry.TRANSITIONS
                   if entry.slot == switch["slot"]
                   and current_model == {"id": entry.source_model_id,
                                         "name": entry.source_model_name}
                   and target_model == {"id": entry.target_model_id,
                                        "name": entry.target_model_name}]
    except (TypeError, ValueError) as exc:
        raise PatchValidationError("Unknown or invalid model transition") from exc
    if len(matches) != 1:
        raise PatchValidationError("Unsupported model switch")
    transition = matches[0]
    if not transition_registry.runtime_executable(transition):
        raise PatchValidationError("Model transition is not runtime-enabled")
    donor = _load_v3_donor(transition)
    internal = {
        "format": FORMAT_V2, "device_profile": PROFILE,
        "template": patch["template"],
        "model_switch": {
            "slot": transition.slot,
            "source_model": current_model,
            "target_model": target_model,
            "donor": {"sha256": transition.donor_file_sha256,
                       "target_model": target_model,
                       "block_sha256": transition.donor_block_sha256},
        },
    }
    return {"kind": "model_switch", "patch": internal, "donor": donor}


def generate_prst_v3(patch: dict, template: bytes, schema=None) -> tuple[bytes, list[dict]]:
    """Generate the intent-only v3 facade through the accepted v1/v2 paths."""
    validated = _validate_patch_v3(patch, template, schema)
    if validated["kind"] == "parameters":
        output, _ = generate_prst(validated["patch"], template, schema)
        return output, [{"operation": "parameter_edits"}]
    output, _ = generate_prst_v2(validated["patch"], template, validated["donor"], schema)
    public_switch = patch["model_switch"]
    return output, [{"operation": "model_switch", "slot": public_switch["slot"],
                     "current_model": public_switch["current_model"],
                     "target_model": public_switch["target_model"]}]


def _snapshot(value: Any, label: str) -> bytes:
    try:
        return bytes(value)
    except (TypeError, ValueError) as exc:
        raise PatchValidationError(f"Invalid {label} bytes") from exc


def _source_class_model_specs(source_class, schema) -> dict[str, tuple[int, str, int]]:
    """Derive profile prefixes for one trusted exact source class."""
    specs = {}
    for slot, model_id, name in source_class.model_chain:
        matches = ampero.candidates(schema, slot, model_id)
        if len(matches) != 1 or matches[0]["name"] != name:
            raise PatchValidationError("Source class profile resolution mismatch")
        prefix = len(matches[0]["parameters"])
        specs[slot] = (model_id, name, prefix)
    return specs


def _validate_source_class(source: bytes, schema, source_class_id: str) -> dict[str, tuple[int, int]]:
    try:
        source_class = transition_registry.source_class_by_id(source_class_id)
    except ValueError as exc:
        raise PatchValidationError("Invalid source structural class") from exc
    return _template_modules(source, schema, _source_class_model_specs(source_class, schema))


def _validate_model_switch_donor(donor: bytes, schema,
                                 transition: transition_registry.Transition = _RVB_TRANSITION) -> None:
    """Validate the donor prescribed by one already resolved trusted entry."""
    try:
        records = ampero.layout(donor)
    except (ValueError, struct.error) as exc:
        raise PatchValidationError("Invalid donor PRST structure or checksum") from exc
    if len(donor) != FILE_SIZE or records != [(PRESET_OFFSET, PRESET_SIZE)]:
        raise PatchValidationError("Donor must have exact one-preset geometry")
    enabled, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
    if donor[enabled] != 1:
        raise PatchValidationError("Donor enabled-state mismatch")
    if ampero.u16(donor, start) != transition.target_model_id:
        raise PatchValidationError("Donor target model ID mismatch")
    model = _profile_model(schema, transition.slot, transition.target_model_id,
                           transition.target_model_name,
                           transition.target_active_prefix_length)
    for parameter in model["parameters"]:
        stored = ampero.u16(donor, start + 2 + 2 * (parameter["id"] - 1))
        if _source_classification(transition.slot, parameter, stored) == SOURCE_REJECT:
            raise PatchValidationError("Donor active value outside structural domain")
    if hashlib.sha256(donor[start:end]).hexdigest() != transition.donor_block_sha256:
        raise PatchValidationError("Donor model-region fingerprint mismatch")


def validate_patch_v2(patch: dict, template: bytes, donor: bytes, schema=None) -> dict:
    """Resolve legacy v2 assertions to one trusted lifecycle-gated entry."""
    source = _snapshot(template, "source")
    donor_bytes = _snapshot(donor, "donor")
    schema = _trusted_profile(schema)
    _object(patch, {"format", "device_profile", "template", "model_switch"}, "v2 patch")
    if patch["format"] != FORMAT_V2:
        raise PatchValidationError("Unsupported patch format")
    if patch["device_profile"] != PROFILE:
        raise PatchValidationError("Unsupported device profile")
    assertion = _object(patch["template"], {"sha256", "preset_index", "expected_name"},
                        "template assertion")
    if assertion["preset_index"] != 0:
        raise PatchValidationError("Template preset-index assertion mismatch")
    if assertion["sha256"] != hashlib.sha256(source).hexdigest():
        raise PatchValidationError("Template SHA-256 mismatch")
    switch = _object(patch["model_switch"],
                     {"slot", "source_model", "target_model", "donor"}, "model switch")
    source_model = _object(switch["source_model"], {"id", "name"}, "source model")
    target_model = _object(switch["target_model"], {"id", "name"}, "target model")
    donor_assertion = _object(switch["donor"],
                              {"sha256", "target_model", "block_sha256"}, "donor assertion")
    if donor_assertion["target_model"] != target_model:
        raise PatchValidationError("Donor target-model assertion mismatch")
    try:
        transition_registry.validate_registry(schema)
        transition = transition_registry.resolve_transition(
            switch["slot"], source_model, target_model, donor_assertion["sha256"],
            donor_assertion["block_sha256"])
    except (TypeError, ValueError) as exc:
        raise PatchValidationError("Unknown or invalid model transition") from exc
    if not transition_registry.runtime_executable(transition):
        raise PatchValidationError("Model transition is not runtime-enabled")
    positions = _validate_source_class(source, schema, transition.source_class_id)
    source_pos, _ = positions[transition.slot]
    if ampero.u16(source, source_pos + 1) != transition.source_model_id:
        raise PatchValidationError("Source model ID mismatch")
    current_name = source[PRESET_OFFSET + 12:PRESET_OFFSET + 32].split(b"\0")[0].decode(
        "utf-8", errors="replace")
    if assertion["expected_name"] != current_name:
        raise PatchValidationError("Preset name assertion failed")
    if hashlib.sha256(donor_bytes).hexdigest() != transition.donor_file_sha256:
        raise PatchValidationError("Donor SHA-256 mismatch")
    _validate_model_switch_donor(donor_bytes, schema, transition)
    enabled, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
    if source_pos + 1 != start:
        raise PatchValidationError("Source model-region geometry mismatch")
    return {"source": source, "donor": donor_bytes, "source_pos": source_pos,
            "enabled": enabled, "start": start, "end": end,
            "transition": transition, "model_switch": switch}


def _verify_model_switch_output(source: bytes, output: bytes, donor: bytes,
                                transition: transition_registry.Transition = _RVB_TRANSITION) -> None:
    if len(source) != FILE_SIZE or len(output) != FILE_SIZE:
        raise PatchValidationError("Internal model-switch length failure")
    enabled, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
    allowed = set(range(start, end)) | CHECKSUM_OFFSETS
    if any(a != b for index, (a, b) in enumerate(zip(source, output)) if index not in allowed):
        raise PatchValidationError("Internal model-switch changed an unauthorized byte")
    if (output[enabled] != source[enabled] or output[enabled] != 1):
        raise PatchValidationError("Internal model-switch enabled-state failure")
    if output[start:end] != donor[start:end]:
        raise PatchValidationError("Internal model-switch donor block failure")
    if ampero.u16(output, start) != transition.target_model_id:
        raise PatchValidationError("Internal model-switch target model failure")
    if output[-2:] != ampero.checksum(output):
        raise PatchValidationError("Internal model-switch checksum failure")
    try:
        if ampero.layout(output) != [(PRESET_OFFSET, PRESET_SIZE)]:
            raise PatchValidationError("Internal model-switch geometry failure")
    except (ValueError, struct.error) as exc:
        raise PatchValidationError("Internal model-switch produced invalid PRST") from exc


def _execute_validated_model_transition(validated: dict) -> tuple[bytes, list[dict]]:
    """Atomically execute inputs already validated against one trusted transition."""
    source = validated["source"]
    donor_bytes = validated["donor"]
    transition = validated["transition"]
    start, end = validated["start"], validated["end"]
    output = bytearray(source)
    output[start:end] = donor_bytes[start:end]
    output[-2:] = ampero.checksum(output)
    result = bytes(output)
    _verify_model_switch_output(source, result, donor_bytes, transition)
    instruction = {"slot": transition.slot, "source_model_id": transition.source_model_id,
                   "target_model_id": transition.target_model_id, "start": start, "end": end,
                   "donor_sha256": transition.donor_file_sha256}
    return result, [instruction]


def _resolve_acceptance_transition(transition_id: str, schema,
                                   transitions=transition_registry.TRANSITIONS) -> transition_registry.Transition:
    """Select one project-owned pre-hardware transition for acceptance tooling only."""
    try:
        transition_registry.validate_registry(schema, transitions)
    except (TypeError, ValueError) as exc:
        raise PatchValidationError("Invalid model transition registry") from exc
    matches = [entry for entry in transitions if entry.transition_id == transition_id]
    if len(matches) != 1:
        raise PatchValidationError("Unknown or ambiguous acceptance transition")
    transition = matches[0]
    if (transition.lifecycle_status not in _ACCEPTANCE_LIFECYCLES
            or transition.runtime_enabled is not False):
        raise PatchValidationError("Transition is not eligible for acceptance generation")
    return transition


def _validate_amp_acceptance_candidate(template: bytes, donor: bytes, schema=None,
                                       transitions=transition_registry.TRANSITIONS,
                                       transition_id=_AMP_ACCEPTANCE_TRANSITION_ID,
                                       expected_name=_AMP_ACCEPTANCE_EXPECTED_NAME) -> dict:
    """Validate one fixed pre-hardware AMP evidence pair, never a Patch JSON path."""
    source = _snapshot(template, "source")
    donor_bytes = _snapshot(donor, "donor")
    schema = _trusted_profile(schema)
    transition = _resolve_acceptance_transition(transition_id, schema, transitions)
    if (transition.slot != "AMP" or transition.source_model_id != 63
            or transition.source_class_id not in ("fullchain-hall-v1", "fullchain-room-v1")):
        raise PatchValidationError("Unexpected AMP acceptance transition")
    positions = _validate_source_class(source, schema, transition.source_class_id)
    source_pos, _ = positions[transition.slot]
    enabled, start, end = transition_registry.slot_region(transition.slot, PRESET_OFFSET)
    if source_pos + 1 != start or source[enabled] != 1:
        raise PatchValidationError("Source model-region geometry mismatch")
    if ampero.u16(source, start) != transition.source_model_id:
        raise PatchValidationError("Source model ID mismatch")
    current_name = source[PRESET_OFFSET + 12:PRESET_OFFSET + 32].split(b"\0")[0].decode(
        "utf-8", errors="replace")
    if current_name != expected_name:
        raise PatchValidationError("AMP acceptance preset name mismatch")
    if hashlib.sha256(source).hexdigest() != transition.source_evidence_sha256:
        raise PatchValidationError("AMP acceptance source SHA-256 mismatch")
    if hashlib.sha256(donor_bytes).hexdigest() != transition.donor_file_sha256:
        raise PatchValidationError("Donor SHA-256 mismatch")
    _validate_model_switch_donor(donor_bytes, schema, transition)
    return {"source": source, "donor": donor_bytes, "source_pos": source_pos,
            "enabled": enabled, "start": start, "end": end,
            "transition": transition}


def generate_amp_acceptance_candidate(template: bytes, donor: bytes, schema=None) -> tuple[bytes, list[dict]]:
    """Produce the fixed AMP acceptance candidate; never callable through Patch JSON.

    This project-internal tooling boundary exists only to advance retained binary
    evidence toward hardware acceptance.  It deliberately accepts no transition
    ID, caller bypass, parameter edits, or runtime-policy override.
    """
    return _execute_validated_model_transition(
        _validate_amp_acceptance_candidate(template, donor, schema))


def generate_emperor_clean_candidate(template: bytes, donor: bytes,
                                     schema=None) -> tuple[bytes, list[dict]]:
    """Produce the fixed Emperor Clean candidate for later hardware acceptance.

    This project-internal evidence helper is not reachable through Patch JSON,
    AI generation, or runtime capability boundaries.
    """
    return _execute_validated_model_transition(
        _validate_amp_acceptance_candidate(
            template, donor, schema,
            transition_id=_EMPEROR_CLEAN_TRANSITION_ID,
            expected_name=_EMPEROR_CLEAN_EXPECTED_NAME))


def generate_voxy30hw_tb_candidate(template: bytes, donor: bytes,
                                    schema=None) -> tuple[bytes, list[dict]]:
    """Produce the fixed Voxy 30HW TB candidate for hardware acceptance."""
    return _execute_validated_model_transition(
        _validate_amp_acceptance_candidate(
            template, donor, schema,
            transition_id=_VOXY_30HW_TB_TRANSITION_ID,
            expected_name=_VOXY_30HW_TB_EXPECTED_NAME))


def generate_prst_v2(patch: dict, template: bytes, donor: bytes, schema=None) -> tuple[bytes, list[dict]]:
    """Generate one already hardware-enabled donor-backed transition."""
    return _execute_validated_model_transition(validate_patch_v2(patch, template, donor, schema))
