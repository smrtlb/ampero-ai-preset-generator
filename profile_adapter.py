"""Profile-driven construction of complete Ampero Mini presets.

This is deliberately independent of the historical donor-transition path.  It
uses the hash-checked Mini profile and confirmed core writers. Fresh firmware
construction retains a compatibility source only for unresolved PRST regions.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import struct
from typing import Any

import ampero
import patch_model


DEVICE = "ampero-mini"
SLOTS = patch_model.SLOTS
FILE_SIZE = patch_model.FILE_SIZE
PRESET_OFFSET = patch_model.PRESET_OFFSET
PRESET_SIZE = patch_model.PRESET_SIZE
PRESET_NAME_OFFSET = 12
PRESET_NAME_SIZE = 20
DEFAULT_SIGNAL_CHAIN = list(SLOTS)
PUBLIC_PATCH_VOLUME_MIN = 0
PUBLIC_PATCH_VOLUME_MAX = 99
PUBLIC_PATCH_TEMPO_MIN = 40
PUBLIC_PATCH_TEMPO_MAX = 250
PURE_EKO_DIVISIONS = (
    "1/1", "1/2", "1/2D", "1/2T", "1/4", "1/4D",
    "1/4T", "1/8", "1/8D", "1/8T", "1/16",
)
PURE_EKO_DIVISION_STORED = {
    division: index * 398 for index, division in enumerate(PURE_EKO_DIVISIONS)
}
PURE_EKO_DIVISION_CONFIDENCE = {
    division: ("CONFIRMED" if division in {
        "1/1", "1/2", "1/2D", "1/2T", "1/8", "1/16"
    } else "PROFILE_DERIVED")
    for division in PURE_EKO_DIVISIONS
}
# This is a neutral, committed one-record Mini preset.  It is binary scaffolding
# only; no user input or private evidence directory participates in generation.
STRUCTURAL_TEMPLATE = Path(__file__).parent / "fixtures/stage3/signal-chain-order/05-clean-base.prst"
LOCAL_TEMPLATE_SHA256 = "29223865ea61abfa21642939cd5dcb168e33074c1ea79be17b0daff3d0259365"
LOCAL_TEMPLATE_INHERITED_SHA256 = "bbd1820f9cae5230257c224b600c7dfdb2d248a2946b3812e77d4ae77db14774"


class ProfileAdapterError(ValueError):
    """A full-preset plan is outside the safe profile construction boundary."""


def load_structural_template() -> bytes:
    local_path = os.environ.get("AMPERO_TEMPLATE")
    bundled = ampero.PROFILES / DEVICE / "template.prst"
    template = STRUCTURAL_TEMPLATE if STRUCTURAL_TEMPLATE.exists() else bundled
    source = (Path(local_path) if local_path else template).read_bytes()
    if not local_path and hashlib.sha256(source).hexdigest() != LOCAL_TEMPLATE_SHA256:
        raise ProfileAdapterError("Built-in template identity mismatch")
    if local_path:
        validate_local_template(source)
    if (len(source) != FILE_SIZE or ampero.layout(source) != [(PRESET_OFFSET, PRESET_SIZE)]
            or source[-2:] != ampero.checksum(source)):
        raise ProfileAdapterError("Built-in structural template is invalid")
    return source


def template_overwritten_offsets(schema: dict[str, Any]) -> set[int]:
    """Bytes overwritten for EVERY supported v3 plan, independent of source.

    A conditional parameter write may be omitted only if all profile models in
    that slot write the same word. Unresolved words and tails stay fingerprinted.
    This conservative intersection includes models that a particular plan cannot
    select, so it cannot expand acceptance by guessing model feasibility.
    """
    written = set(range(52, 72)) | {51, 440, 477, 478, 508, 509}
    # Complete normalized controls and routing are always written by construct.
    for start, size in ((74, 9), (115, 28), (444, 12), (457, 18)):
        written.update(range(start, start + size))
    for index, slot in enumerate(SLOTS):
        common = set(range(1, 16))
        count = 0
        for model in schema["models"]:
            if model["slot"] != slot:
                continue
            # Use exactly the adapter's model layout admission rule.
            try:
                _model(schema, slot, model["name"])
            except ProfileAdapterError:
                continue
            common.intersection_update(_parameter_word_id(model, parameter)
                                       for parameter in model["parameters"])
            count += 1
        if not count:
            raise ProfileAdapterError("No supported profile models for " + slot)
        start = PRESET_OFFSET + 103 + 33 * index
        written.update(range(start, start + 3))  # enabled byte and model identity
        for word_id in common:
            offset = start + 3 + 2 * (word_id - 1)
            written.update((offset, offset + 1))
    return written


def validate_local_template(source: bytes, schema: dict[str, Any] | None = None) -> dict[str, Any]:
    """Accept only the neutral inherited-byte class, without bundling its bytes.

    Passing proves output equivalence for successful v3 plans under the current
    verified profile and encoder. It does not prove arbitrary Editor exports or
    hardware compatibility. Source validators remain mandatory even for erased
    fields, because the encoder reads those fields before replacing them.
    """
    schema = ampero.load_device_profile(DEVICE) if schema is None else schema
    if len(source) != FILE_SIZE or ampero.layout(source) != [(PRESET_OFFSET, PRESET_SIZE)]:
        raise ProfileAdapterError("Template must be a checksum-valid 510-byte single-record Mini preset")
    ignored = template_overwritten_offsets(schema)
    inherited = bytes(source[offset] for offset in range(FILE_SIZE) if offset not in ignored)
    if len(inherited) != 338 or hashlib.sha256(inherited).hexdigest() != LOCAL_TEMPLATE_INHERITED_SHA256:
        raise ProfileAdapterError("Unsupported template inherited regions. This export has unverified opaque, "
                                  "reserved or conditionally retained bytes. Try another single-preset Editor export. "
                                  "Do not edit bytes or bypass verification.")
    ampero.read_module_enabled_states(source)
    ampero.read_signal_chain_order(source)
    if ampero.read_patch_metadata(source)["patch_position"] not in {"pre", "post"}:
        raise ProfileAdapterError("Invalid source patch position")
    ampero.read_performance_controls(source, schema)
    for index, slot in enumerate(SLOTS):
        model_id = ampero.u16(source, PRESET_OFFSET + 104 + 33 * index)
        if len(ampero.candidates(schema, slot, model_id)) != 1:
            raise ProfileAdapterError("Unverified source model identity in " + slot)
    return {"compatibility": "neutral-inherited-v1", "inherited_bytes": len(inherited),
            "source_sha256": hashlib.sha256(source).hexdigest(),
            "exact_neutral": hashlib.sha256(source).hexdigest() == LOCAL_TEMPLATE_SHA256}


def _model(schema: dict[str, Any], slot: str, name: str) -> dict[str, Any]:
    matches = [model for model in schema["models"]
               if model["slot"] == slot and name in (model["name"], *model.get("aliases", ()))]
    if len(matches) != 1:
        raise ProfileAdapterError(f"Unknown or ambiguous model for {slot}")
    ids = [parameter["id"] for parameter in matches[0]["parameters"]]
    if not ids or len(ids) > 15 or any(not isinstance(pid, int) or not 1 <= pid <= 15
                                       for pid in ids):
        raise ProfileAdapterError(f"Unsupported profile layout for {slot}")
    return matches[0]


def _default(parameter: dict[str, Any]) -> int:
    value = parameter["default"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
        raise ProfileAdapterError("Profile default is not an integral parameter word")
    return int(value)


def _parameter(model: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [parameter for parameter in model["parameters"]
               if name in (parameter["name"], *parameter.get("aliases", ()))]
    if len(matches) != 1:
        raise ProfileAdapterError(f"Unknown or ambiguous parameter for {model['name']}")
    return matches[0]


def _preset_name_bytes(title: Any) -> bytes:
    """Encode the confirmed fixed-width Mini preset-name field."""
    if not isinstance(title, str):
        raise ProfileAdapterError("Preset title must be a string")
    if not title.strip():
        raise ProfileAdapterError("Preset title must encode to 1..20 UTF-8 bytes")
    if "\0" in title:
        raise ProfileAdapterError("Preset title must not contain NUL")
    try:
        encoded = title.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ProfileAdapterError("Preset title must be valid UTF-8 text") from exc
    if not 1 <= len(encoded) <= PRESET_NAME_SIZE:
        raise ProfileAdapterError("Preset title must encode to 1..20 UTF-8 bytes")
    return encoded.ljust(PRESET_NAME_SIZE, b"\0")


def _parameter_is_unambiguous(model: dict[str, Any], parameter: dict[str, Any]) -> bool:
    """A duplicate profile ID has no unique parameter-word representation."""
    return sum(item["id"] == parameter["id"] for item in model["parameters"]) == 1


def _is_pure_eko(model: dict[str, Any]) -> bool:
    return (model["slot"] == "DLY" and model["internal_model_id"] == 2
            and model["name"] == "Pure Eko")


def _parameter_word_id(model: dict[str, Any], parameter: dict[str, Any]) -> int | None:
    """Resolve a semantic control to one physical word, or fail closed."""
    if _parameter_is_unambiguous(model, parameter):
        return parameter["id"]
    if (model["slot"] == "FX3" and model["internal_model_id"] == 8
            and model["name"] == "Trem Jet" and parameter["name"] == "Trm Rate"
            and parameter["id"] == 5 and parameter["source_order"] == 4):
        return 5
    return None


def _profile_numeric_capability(parameter: dict[str, Any]) -> dict[str, Any] | None:
    """Derive an affine displayed-value mapping from coherent profile bounds."""
    if parameter["type"] not in {"Knob", "Slider", "TextEditor"}:
        return None
    display_min, display_max = parameter["display_min"], parameter["display_max"]
    stored_min, stored_max = parameter["min"], parameter["max"]
    if stored_min is None or stored_max is None:
        if not (display_min == 0 and display_max == 100
                and parameter["attributes"].get("Frames") == "101"):
            return None
        stored_min, stored_max = 0, 100
    values = (display_min, display_max, stored_min, stored_max)
    if (any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in values)
            or display_max <= display_min or stored_max < stored_min):
        return None
    step = parameter["step"]
    if step is not None and (isinstance(step, bool) or not isinstance(step, (int, float)) or step <= 0):
        return None
    inferred_step = step if step is not None else (display_max - display_min) / (stored_max - stored_min)
    if inferred_step <= 0:
        return None
    kind = "integer" if all(float(value).is_integer()
                             for value in (display_min, display_max, inferred_step)) else "decimal"
    return {"kind": kind, "min": display_min, "max": display_max,
            "step": inferred_step, "unit": "unitless",
            "stored_min": stored_min, "stored_max": stored_max,
            "confidence": "PROFILE_DERIVED"}


def _capability(slot: str, model: dict[str, Any], parameter: dict[str, Any]) -> dict[str, Any] | None:
    """Return a public, semantic write capability or ``None``.

    Verified profile definitions are writable unless their representation is ambiguous.
    """
    name = parameter["name"]
    if _parameter_word_id(model, parameter) is None:
        return None
    if "scale" in parameter:
        from firmware_profile import capability
        return capability(model, parameter)
    if _is_pure_eko(model) and parameter["id"] == 3 and name == "Time":
        return {
            "kind": "conditional",
            "depends_on": "Sync",
            "when": {
                "Off": {
                    "kind": "integer", "min": 20, "max": 4000,
                    "unit": "ms", "confidence": "CONFIRMED",
                },
                "On": {
                    "kind": "enum", "choices": list(PURE_EKO_DIVISIONS),
                    "unit": "rhythmic_division",
                    "choice_confidence": dict(PURE_EKO_DIVISION_CONFIDENCE),
                },
            },
            "requires_explicit_when": {"Sync": "On"},
            "confidence": "CONFIRMED_AND_PROFILE_DERIVED",
        }
    if (parameter["value_type"] == "5" and name == "Hi Cut"
            and parameter["min"] == 0 and parameter["max"] == 1801
            and parameter["display_min"] == 0 and parameter["display_max"] == 1801):
        # Controlled CAB/0, CAB/9, and CAB/25 exports all use this exact
        # serialization. CAB/0's duplicate Step="1"/Step="10" attributes are
        # therefore a source annotation defect, not competing write rules.
        return {"kind": "integer_or_off", "min": 2000, "max": 20000,
                "step": 10, "choices": ["Off"], "unit": "Hz",
                "conversion": "cab_hi_cut",
                "confidence": "CONFIRMED" if model["internal_model_id"] in {0, 9, 25}
                else "PROFILE_DERIVED"}
    if parameter["type"] == "Combox":
        choices = [item.get("Name") for item in parameter["menu"]]
        if (choices and len(choices) == len(set(choices))
                and all(isinstance(choice, str) and choice for choice in choices)):
            return {"kind": "enum", "choices": choices, "unit": "enum",
                    "confidence": "PROFILE_DERIVED"}
        return None
    if parameter["type"] == "Switch":
        return {"kind": "enum", "choices": ["Off", "On"], "unit": "switch",
                "confidence": "CONFIRMED" if ((_is_pure_eko(model)
                and parameter["id"] == 4 and name == "Sync") or (model["slot"] == "FX3"
                and model["internal_model_id"] == 8 and name == "Trm Sync"))
                else "PROFILE_DERIVED"}
    if (parameter["value_type"] == "3" and parameter["min"] == 0 and parameter["max"] == 99
            and parameter["display_min"] == 0.1 and parameter["display_max"] == 10):
        return {"kind": "decimal", "min": 0.1, "max": 10.0, "step": 0.1, "unit": "Q",
                "confidence": "CONFIRMED"}
    if (parameter["value_type"] == "4" and name == "Low Cut" and parameter["min"] == 0
            and parameter["max"] == 1981 and parameter["display_min"] == 19
            and parameter["display_max"] == 2000):
        return {"kind": "integer_or_off", "min": 20, "max": 2000,
                "choices": ["Off"], "unit": "Hz", "confidence": "CONFIRMED" if model["name"] == "UK G12M 1x12" else "PROFILE_DERIVED"}
    if (parameter["value_type"] == "2" and name == "Low Pitch" and parameter["min"] == 0
            and parameter["max"] == 24):
        return {"kind": "integer", "min": -24, "max": 0, "unit": "semitones",
                "conversion": "negative_stored", "confidence": "CONFIRMED" if slot == "FX1" else "PROFILE_DERIVED"}
    if (model["name"] == "Harmony" and name == "Hi Pitch" and parameter["id"] == 1
            and parameter["display_min"] == 0 and parameter["display_max"] == 24):
        return {"kind": "integer", "min": 0, "max": 24, "unit": "semitones",
                "conversion": "direct_stored",
                "confidence": "CONFIRMED" if slot == "FX1" else "PROFILE_DERIVED"}
    if (model["slot"] == "FX3" and model["internal_model_id"] == 8
            and model["name"] == "Trem Jet" and name == "Trm Rate"):
        return {"kind": "integer", "min": 0, "max": 100, "unit": "unitless",
                "conversion": "direct_stored", "confidence": "CONFIRMED"}
    return _profile_numeric_capability(parameter)


def writable_parameters(slot: str, model: dict[str, Any]) -> list[dict[str, Any]]:
    result = []
    for parameter in model["parameters"]:
        capability = _capability(slot, model, parameter)
        if capability is not None:
            result.append({"name": parameter["name"], **{
                key: value for key, value in capability.items()
                if key not in {"stored_min", "stored_max"}}})
    return result


def assignable_parameters(model: dict[str, Any]) -> list[str]:
    """Return parameters with one unique persisted assignment identity."""
    return [parameter["name"] for parameter in model["parameters"]
            if _parameter_is_unambiguous(model, parameter)]


def _canonical_quick_access(
        schema: dict[str, Any], selected: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Build model-consistent defaults for the three non-disableable knobs."""
    definitions = ((1, "AMP", 0), (2, "DLY", 0), (3, "AMP", 2))
    result = []
    for knob, slot, parameter_index in definitions:
        model = selected[slot]["model"]
        parameters = assignable_parameters(model)
        if (len(ampero.candidates(schema, slot, model["internal_model_id"])) != 1
                or len(parameters) <= parameter_index):
            raise ProfileAdapterError(
                f"Selected {slot} model cannot support canonical Quick Access K{knob}")
        result.append({"knob": knob, "slot": slot, "model": model["name"],
                       "parameter": parameters[parameter_index]})
    return result


def normalize_performance_controls(
        plan: dict[str, Any], schema: dict[str, Any],
        selected: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Complete optional v3 control intent using the one canonical policy."""
    supplied = plan.get("performance_controls", {})
    if not isinstance(supplied, dict) or not set(supplied) <= {
            "quick_access", "ctrl", "expression"}:
        raise ProfileAdapterError("Invalid performance_controls fields")

    quick = {item["knob"]: item for item in _canonical_quick_access(schema, selected)}
    requested_quick = supplied.get("quick_access", [])
    if not isinstance(requested_quick, list) or len(requested_quick) > 3:
        raise ProfileAdapterError("Quick Access must contain at most three assignments")
    seen_knobs = set()
    for item in requested_quick:
        if (not isinstance(item, dict)
                or set(item) != {"knob", "slot", "model", "parameter"}):
            raise ProfileAdapterError("Invalid Quick Access assignment")
        knob = item["knob"]
        if (isinstance(knob, bool) or not isinstance(knob, int)
                or not 1 <= knob <= 3 or knob in seen_knobs):
            raise ProfileAdapterError("Invalid or duplicate Quick Access knob")
        seen_knobs.add(knob)
        quick[knob] = dict(item)

    ctrl = {name: [] for name in ("CTRL1", "CTRL2", "CTRL3")}
    requested_ctrl = supplied.get("ctrl", {})
    if not isinstance(requested_ctrl, dict) or not set(requested_ctrl) <= set(ctrl):
        raise ProfileAdapterError("Invalid CTRL fields")
    ctrl.update({name: list(slots) if isinstance(slots, list) else slots
                 for name, slots in requested_ctrl.items()})

    requested_expression = supplied.get("expression", {})
    if (not isinstance(requested_expression, dict)
            or not set(requested_expression) <= {"targets", "volume_enabled"}):
        raise ProfileAdapterError("Invalid expression fields")
    targets = requested_expression.get("targets", [])
    if not isinstance(targets, list):
        raise ProfileAdapterError("Expression targets must be a list")
    normalized = {
        "quick_access": [quick[number] for number in (1, 2, 3)],
        "ctrl": ctrl,
        "expression": {
            "targets": sorted((dict(item) if isinstance(item, dict) else item
                               for item in targets),
                              key=lambda item: item.get("target", 0)
                              if isinstance(item, dict) else 0),
            "volume_enabled": requested_expression.get("volume_enabled", False),
        },
    }
    try:
        quick_rows, _, target_rows, _ = ampero._validate_performance_controls(
            normalized, schema)
    except ampero.PerformanceControlError as exc:
        raise ProfileAdapterError(str(exc)) from exc
    for _, slot, model, _ in quick_rows:
        if selected[slot]["model"]["name"] != model["name"]:
            raise ProfileAdapterError("Quick Access model must match the selected module")
    for _, slot, model, _, _, _, _ in target_rows:
        if selected[slot]["model"]["name"] != model["name"]:
            raise ProfileAdapterError("Expression model must match the selected module")
    return normalized


def capability_context() -> dict[str, Any]:
    """Return the deterministic AI-safe catalog for full-preset planning."""
    schema = ampero.load_device_profile(DEVICE)
    slots: dict[str, list[dict[str, Any]]] = {}
    for slot in SLOTS:
        entries = []
        for model in schema["models"]:
            if model["slot"] != slot or not model["name"]:
                continue
            entries.append({"name": model["name"],
                            "writable_parameters": writable_parameters(slot, model),
                            "assignable_parameters": (assignable_parameters(model)
                                if len(ampero.candidates(schema, slot, model["internal_model_id"])) == 1
                                else []),
                            "omitted_parameters": "use verified profile defaults"})
            if schema.get("firmware"):
                entries[-1].update(aliases=model["aliases"], resource=model["resource"],
                                   omitted_parameters="official firmware defaults")
        slots[slot] = entries
    context = {"device": DEVICE,
            "preset_title": {
                "required": True,
                "utf8_bytes": {"min": 1, "max": PRESET_NAME_SIZE},
                "policy": "Reject invalid or oversized titles; never truncate or replace characters.",
            },
            "slots": slots,
            "required_slots": list(SLOTS),
            "module_enabled": {
                "required": True,
                "type": "boolean",
                "meaning": "true = active; false = bypassed while the physical module record remains present",
                "default": "choose from musical intent",
            },
            "signal_chain": {
                "required_complete_permutation": list(SLOTS),
                "default_order": DEFAULT_SIGNAL_CHAIN,
                "disabled_modules_remain_in_order": True,
            },
            "default_signal_chain": DEFAULT_SIGNAL_CHAIN,
            "patch_metadata": {
                "volume": {"ui_domain": {"kind": "integer", "min": PUBLIC_PATCH_VOLUME_MIN,
                                           "max": PUBLIC_PATCH_VOLUME_MAX},
                           "planning_default": 75,
                           "evidence": "confirmed Editor UI domain",
                           "planning_guidance": "Preserve exact requested supported values; otherwise use the default."},
                "tempo": {"ui_domain": {"kind": "integer", "min": PUBLIC_PATCH_TEMPO_MIN,
                                          "max": PUBLIC_PATCH_TEMPO_MAX,
                                          "unit": "BPM"},
                          "planning_default": 120,
                          "evidence": "confirmed Editor UI domain",
                          "planning_guidance": "Preserve exact requested supported BPM; historical test points are not an allowlist; otherwise use the default."},
                "position": {"choices": ["post", "pre"], "planning_default": "post",
                             "evidence_boundary": "Deterministic UI-label serialization is confirmed; broader routing meaning is not established."},
            },
            "performance_controls": {
                "optional": True,
                "partial_subsections": True,
                "policy": "Specify only requested or musically useful entries; one shared normalization policy fills the effective state.",
                "quick_access": {"knobs": [1, 2, 3], "partial_when_present": True,
                                 "off_supported": False,
                                 "targets": "selected slot/model assignable_parameters",
                                 "canonical_defaults": [
                                     "K1 = selected AMP model's first uniquely assignable parameter",
                                     "K2 = selected DLY model's first uniquely assignable parameter",
                                     "K3 = selected AMP model's third uniquely assignable parameter",
                                 ]},
                "ctrl": {"controls": ["CTRL1", "CTRL2", "CTRL3"],
                         "target_slots": list(SLOTS), "multiple_targets": True,
                         "empty_assignment": True,
                         "omitted_default": {"CTRL1": [], "CTRL2": [], "CTRL3": []}},
                "expression": {"targets": [1, 2, 3, 4],
                               "partial_when_present": True,
                               "omitted_targets": "OFF",
                               "assignment_targets": "selected slot/model assignable_parameters",
                               "range": {"min": 0, "max": 100,
                                         "constraint": "min <= max"},
                               "curves": ["Line", "Exp"],
                               "volume_enabled": {"type": "boolean", "omitted_default": False},
                               "physical_pedal_behavior": "not hardware-tested"},
                "assignment_semantics": "Assignments identify a parameter and do not set its preset value. Pure Eko Time preset values remain conditional on Sync; physical EXP behavior is untested.",
            },
            "known_unsupported": [
                "Quick Access OFF: no controlled serialization evidence",
                "Expression curves other than Line and Exp",
                "Physical expression-pedal response: not hardware-tested",
                *([] if schema.get("firmware") else ["Trem Jet Flg Sync: Editor/profile persistence defect"]),
                "Anonymous CAB profile rows: not public model identities",
            ],
            "planning_policy": [
                "Configure all nine physical module records because the format requires them.",
                "Enable only blocks that contribute to the requested tone; bypass unnecessary blocks.",
                "Prefer a simpler active chain over gratuitous processing.",
                "AMP and CAB are not automatically active; choose their states for the requested use case.",
                "Never enable an effect merely to satisfy structural completeness.",
                "Performance controls and their subsections are optional; do not invent assignments merely to fill schema.",
                "Use Quick Access for useful live parameters and CTRL for coherent bypass groups; empty CTRL lists are valid.",
                "Create expression assignments only when requested or clearly useful, using confirmed ranges and curves.",
                "Omitted CTRL and expression entries normalize to neutral OFF states; omitted Quick Access entries use the documented project defaults because Quick Access OFF is unsupported.",
                "Preserve explicit Tempo and Volume values within the confirmed Editor UI domains; use defaults 120 and 75 when musical intent does not supply them.",
                *(_firmware_guidance() if schema.get("firmware") else [
                    "For DLY Pure Eko, Time is milliseconds when Sync is Off and a rhythmic-division label when Sync is On; never mix or convert the domains.",
                    "When DLY Pure Eko Sync is explicitly On, explicitly provide a rhythmic Time division.",
                    "Use explicit pre/post requests or the default post label without inferring broader routing semantics.",
                    "Verified profile-defined semantics are writable; ambiguous controls use profile defaults.",
                ]),
            ],
            }
    if schema.get("firmware"):
        context["preset_title"] = {"required": True, "device_name": "1..18 printable ASCII",
                                   "policy": "Keep original in review. Replace unsupported characters with spaces, trim, shorten or use Ampero Mini."}
        context["patch_metadata"]["position"]["evidence_boundary"] = "Pre/post places pedal volume before/after the chain."
        context["performance_controls"]["assignment_semantics"] = "Assignments identify controls independently of preset values."
        context["firmware_version"] = schema["device_profile"]["provenance"]["firmware"]
        context['generation_policy'] = 'primary Hotone V2.2; official omitted-control defaults; explicit values win'
        context['construction'] = {'template_independence': 'PARTIAL',
                                   'compatibility': 'opaque bytes 72/479 and inactive PRST tails'}
    return context


def _firmware_guidance():
    return [
        "Use factory models unless a specific installed clone is requested.",
        "Official defaults initialize omitted controls. Choose explicit voicing from musical intent.",
        "Each enabled Sync requires its own explicit division. Use the free domain otherwise.",
        "Trem Jet Flg Sync may be lost when resaved by the Editor.",
    ]


def _validate_patch_metadata(metadata: Any) -> dict[str, Any]:
    if (not isinstance(metadata, dict) or set(metadata) != {"volume", "tempo", "position"}
            or isinstance(metadata["volume"], bool) or not isinstance(metadata["volume"], int)
            or not PUBLIC_PATCH_VOLUME_MIN <= metadata["volume"] <= PUBLIC_PATCH_VOLUME_MAX
            or isinstance(metadata["tempo"], bool) or not isinstance(metadata["tempo"], int)
            or not PUBLIC_PATCH_TEMPO_MIN <= metadata["tempo"] <= PUBLIC_PATCH_TEMPO_MAX
            or metadata["position"] not in ampero.PATCH_POSITION_VALUES):
        raise ProfileAdapterError("Invalid patch metadata")
    return metadata


def _stored_value(slot: str, model: dict[str, Any], parameter: dict[str, Any], value: Any) -> int:
    if "scale" in parameter:
        from firmware_profile import stored
        try:
            return stored(parameter, value)
        except ValueError as exc:
            raise ProfileAdapterError(str(exc)) from exc
    capability = _capability(slot, model, parameter)
    if capability is None:
        raise ProfileAdapterError(f"Parameter is not AI-writable: {parameter['name']}")
    kind = capability["kind"]
    if "stored_min" in capability:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        numeric = float(value)
        minimum, maximum, step = capability["min"], capability["max"], capability["step"]
        if not minimum <= numeric <= maximum:
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        steps = round((numeric - minimum) / step)
        if abs(numeric - (minimum + steps * step)) > 1e-9:
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        stored = capability["stored_min"] + (numeric - minimum) * (
            capability["stored_max"] - capability["stored_min"]) / (maximum - minimum)
        rounded = round(stored)
        if abs(stored - rounded) > 1e-9:
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        return rounded

    if kind == "enum":
        if value not in capability["choices"]:
            raise ProfileAdapterError(f"Invalid enum value for {parameter['name']}")
        if parameter["type"] == "Switch":
            return int(value == "On")
        return capability["choices"].index(value)
    if kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int) or not capability["min"] <= value <= capability["max"]:
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        if capability.get("conversion") == "negative_stored":
            return -value
        return value
    if kind == "integer_or_off":
        conversion = capability.get("conversion")
        if conversion == "cab_hi_cut":
            if value == "Off":
                return 1801
            if (isinstance(value, bool) or not isinstance(value, int)
                    or not 2000 <= value <= 20000 or (value - 2000) % 10):
                raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
            return (value - 2000) // 10
        if value == "Off":
            return 0
        if isinstance(value, bool) or not isinstance(value, int) or not 20 <= value <= 2000:
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        return value - 19
    if kind == "decimal":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        tenths = round(float(value) * 10)
        if abs(float(value) * 10 - tenths) > 1e-9 or not 1 <= tenths <= 100:
            raise ProfileAdapterError(f"Invalid value for {parameter['name']}")
        return tenths - 1
    raise ProfileAdapterError("Unsupported parameter conversion")


def _pure_eko_time_stored(value: Any, sync_on: bool) -> int:
    """Encode Pure Eko Time in the semantic domain selected by effective Sync."""
    if sync_on:
        if not isinstance(value, str) or value not in PURE_EKO_DIVISION_STORED:
            raise ProfileAdapterError(
                "Pure Eko Time must be a rhythmic division when Sync is On")
        return PURE_EKO_DIVISION_STORED[value]
    if isinstance(value, bool) or not isinstance(value, int) or not 20 <= value <= 4000:
        raise ProfileAdapterError(
            "Pure Eko Time must be an integer from 20 through 4000 ms when Sync is Off")
    return value - 20


def _validate_models(plan: dict[str, Any], schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    modules = plan.get("modules")
    if not isinstance(modules, list) or len(modules) != len(SLOTS):
        raise ProfileAdapterError("Full preset must contain exactly nine modules")
    selected: dict[str, dict[str, Any]] = {}
    for module in modules:
        if not isinstance(module, dict) or set(module) != {"slot", "model", "enabled", "parameters"}:
            raise ProfileAdapterError("Invalid full-preset module")
        slot, name, enabled, parameters = (module["slot"], module["model"],
                                           module["enabled"], module["parameters"])
        if not isinstance(slot, str) or slot not in SLOTS or slot in selected:
            raise ProfileAdapterError("Duplicate or unknown full-preset slot")
        if (not isinstance(name, str) or not name or not isinstance(enabled, bool)
                or not isinstance(parameters, list)):
            raise ProfileAdapterError("Invalid full-preset module value")
        model = _model(schema, slot, name)
        seen = set()
        resolved = []
        for item in parameters:
            if not isinstance(item, dict) or set(item) != {"name", "value"} or not isinstance(item["name"], str):
                raise ProfileAdapterError("Invalid semantic parameter setting")
            parameter = _parameter(model, item["name"])
            word_id = _parameter_word_id(model, parameter)
            if word_id in seen:
                raise ProfileAdapterError("Duplicate semantic parameter setting")
            seen.add(word_id)
            resolved.append((parameter, word_id, item["value"]))

        if schema.get("firmware"):
            from firmware_profile import resolve
            try:
                writes = resolve(model, resolved)
            except ValueError as exc:
                raise ProfileAdapterError(str(exc)) from exc
            selected[slot] = {"model": model, "enabled": enabled, "writes": writes}
            continue

        pure_eko = _is_pure_eko(model)
        effective_sync = False
        explicit_time = False
        if pure_eko:
            sync_parameter = _parameter(model, "Sync")
            effective_sync = bool(_default(sync_parameter))
            for parameter, _, value in resolved:
                if parameter["name"] == "Sync":
                    effective_sync = bool(_stored_value(slot, model, parameter, value))
                elif parameter["name"] == "Time":
                    explicit_time = True
            if effective_sync and not explicit_time:
                raise ProfileAdapterError(
                    "Pure Eko Sync On requires an explicit rhythmic Time division")

        writes = []
        for parameter, word_id, displayed in resolved:
            stored = (_pure_eko_time_stored(displayed, effective_sync)
                      if pure_eko and parameter["name"] == "Time"
                      else _stored_value(slot, model, parameter, displayed))
            writes.append((parameter, word_id, stored, displayed))
        selected[slot] = {"model": model, "enabled": enabled, "writes": writes}
    if set(selected) != set(SLOTS):
        raise ProfileAdapterError("Full preset is missing a physical slot")
    return selected


def _validate_performance_controls(plan: dict[str, Any], schema: dict[str, Any],
                                   selected: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compatibility boundary for callers that validate through this helper."""
    return normalize_performance_controls(plan, schema, selected)


def fresh_firmware_record(schema, selected, compatibility):
    """Initialize confirmed fields, copying only unresolved PRST regions.

    Evidence: FORMAT.md and 9-06-023-prst-byte-map.csv. Container constants
    describe observed files, not MIDI or flash. Never use for lossless editing.
    """
    output = bytearray(FILE_SIZE)
    assigned = set()

    def put(offset, data):
        output[offset:offset + len(data)] = data
        assigned.update(range(offset, offset + len(data)))

    put(0, b'TSRP')
    put(4, struct.pack('<I', FILE_SIZE - 11))
    put(8, b'd-PM')  # empirical container tag; product interpretation unknown
    put(12, struct.pack('<H', 352))  # empirical constant; not a firmware version
    put(14, struct.pack('<H', 1))
    put(16, bytes(16))  # confirmed constant in observed single-preset headers
    put(32, struct.pack('<II', PRESET_OFFSET, PRESET_SIZE))
    put(40, b'MRAP')
    put(44, struct.pack('<I', PRESET_SIZE - 8))
    put(48, bytes((1, 0, 0, 75)))  # user bank, first index, undeleted, level
    put(52, b'Ampero Mini'.ljust(20, b'\0'))
    retained = {72, 479}
    put(73, bytes(11))  # EXP state, CTRL masks, CTRL function
    put(84, bytes((0, 100, 0)))  # hidden EXP0 volume range and curve
    for start in range(87, 115, 7):
        # Selector 0 disables EXP0; its model/index are ignored (byte map).
        # Use the established PRST OFF payload rather than MIDI zero payload.
        put(start, bytes((0, 1, 0, 0, 0, 100, 0)))
    for start in range(115, 143, 7):
        put(start, bytes((0, 1, 0, 0, 0, 100, 0)))  # confirmed PRST OFF record
    for index, slot in enumerate(SLOTS):
        model = selected[slot]['model']
        start = 143 + 33 * index
        put(start, bytes((int(selected[slot]['enabled']),)))
        put(start + 1, struct.pack('<H', model['internal_model_id']))
        for p in model['parameters']:
            put(start + 3 + 2 * (p['id'] - 1), struct.pack('<H', _default(p)))
        retained.update(range(start + 3 + 2 * len(model['parameters']), start + 33))
    put(440, struct.pack('<I', 120))  # BPM byte plus observed zero padding
    for item in _canonical_quick_access(schema, selected):
        model = selected[item['slot']]['model']
        p = _parameter(model, item['parameter'])
        put(444 + 4 * (item['knob'] - 1),
            bytes((ampero.QUICK_ACCESS_SLOT_CODES[item['slot']],))
            + struct.pack('<H', model['internal_model_id']) + bytes((p['id'] - 1,)))
    put(456, bytes(1))  # CTRL tap flag off
    put(457, struct.pack('>9H', *range(9)))
    put(475, bytes((0, 1, 1, 0)))  # LED off, EXP0/1 parameters, Post
    put(480, bytes(27))  # observed PRST reserve constant
    put(507, bytes((4,)))  # observed trailer; semantics unknown
    for offset in retained:
        put(offset, compatibility[offset:offset + 1])
    put(508, ampero.checksum(output))
    if assigned != set(range(FILE_SIZE)):
        raise ProfileAdapterError('Fresh constructor has uninitialized fields')
    return bytes(output), sorted(retained)


def construct(plan: dict[str, Any], source: bytes | None = None) -> tuple[bytes, dict[str, Any]]:
    """Construct one full preset from a validated semantic plan.

    Fresh firmware generation initializes confirmed fields independently.
    Explicit sources retain source-based behavior. Lossless editing uses the
    codec and targeted mutation writers, never fresh initialization.
    """
    template = load_structural_template() if source is None else bytes(source)
    source_sha256 = hashlib.sha256(template).hexdigest()
    if (len(template) != FILE_SIZE or ampero.layout(template) != [(PRESET_OFFSET, PRESET_SIZE)]
            or template[-2:] != ampero.checksum(template)):
        raise ProfileAdapterError("Structural source is invalid")
    schema = ampero.load_device_profile(DEVICE)
    selected = _validate_models(plan, schema)
    performance_controls = _validate_performance_controls(plan, schema, selected)
    order = plan.get("signal_chain", DEFAULT_SIGNAL_CHAIN)
    metadata = _validate_patch_metadata(
        plan.get("patch_metadata", {"volume": 75, "tempo": 120, "position": "post"}))
    retained = None
    if schema.get('firmware') and source is None:
        template, retained = fresh_firmware_record(schema, selected, template)
    output = bytearray(template)
    name_start = PRESET_OFFSET + PRESET_NAME_OFFSET
    review_modules, warnings = [], []
    title = plan.get("title")
    details = {}
    if schema.get("firmware"):
        from firmware_profile import device_name, displayed
        title = device_name(title)
        details = {"device_name": title, "default_policy": "Hotone V2.2", "official_defaults": {}}
        if title != plan["title"]:
            warnings.append(f"Device name shortened or substituted for printable ASCII export: {title}")
    output[name_start:name_start + PRESET_NAME_SIZE] = _preset_name_bytes(title)
    for index, slot in enumerate(SLOTS):
        pos = PRESET_OFFSET + 103 + 33 * index
        model = selected[slot]["model"]
        block = bytearray(template[pos:pos + 33])  # preserves physical geometry and opaque tail.
        struct.pack_into("<H", block, 1, model["internal_model_id"])
        values = {_parameter_word_id(model, parameter): _default(parameter)
                  for parameter in model["parameters"]
                  if _parameter_word_id(model, parameter) is not None}
        explicit = {}
        for parameter, word_id, stored, requested in selected[slot]["writes"]:
            values[word_id] = stored
            explicit[parameter["name"]] = requested
        for parameter in model["parameters"]:
            word_id = _parameter_word_id(model, parameter)
            if word_id is not None:
                struct.pack_into("<H", block, 3 + 2 * (word_id - 1), values[word_id])
        if schema.get("firmware"):
            details["official_defaults"][slot] = {
                p["name"]: displayed(p, p["default"]) for p in model["parameters"] if p["name"] not in explicit}
            if model["resource"] == "clone":
                warnings.append(f"{slot} requires the selected clone installed on the device")
            if model["name"] == "Trem Jet" and values[6]:
                warnings.append("Trem Jet Flg Sync may be lost if resaved by the Editor")
        output[pos:pos + 33] = block
        unresolved = [parameter["name"] for parameter in model["parameters"]
                      if _capability(slot, model, parameter) is None]
        if unresolved:
            warnings.append(f"{slot} {model['name']}: ambiguous controls preserve structural template words: " + ", ".join(unresolved))
        review_modules.append({"slot": slot, "model": model["name"],
                               "enabled": selected[slot]["enabled"], "parameters": explicit,
                               "defaulted_unresolved": unresolved})
    output[-2:] = ampero.checksum(output)
    result = ampero.mutate_module_enabled_states(
        bytes(output), {slot: selected[slot]["enabled"] for slot in SLOTS})
    result = ampero.mutate_patch_metadata(result, patch_volume=metadata["volume"],
                                          patch_tempo=metadata["tempo"], patch_position=metadata["position"])
    result = ampero.mutate_signal_chain_order(result, order)
    try:
        result = ampero.mutate_performance_controls(
            result, performance_controls, schema)
    except ampero.PerformanceControlError as exc:
        raise ProfileAdapterError(str(exc)) from exc
    if result[-2:] != ampero.checksum(result) or ampero.layout(result) != [(PRESET_OFFSET, PRESET_SIZE)]:
        raise ProfileAdapterError("Constructed PRST validation failure")
    if retained is not None:
        details['construction'] = {'policy': 'confirmed-fields-with-compatibility-v1',
                                   'compatibility_offsets': retained,
                                   'template_independence': 'PARTIAL'}
    return result, {**details, "signal_chain": list(order), "modules": review_modules,
                    "patch_metadata": metadata, "warnings": warnings,
                    "performance_controls": ampero.read_performance_controls(result, schema),
                    "source_sha256": source_sha256}
