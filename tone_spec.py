"""Stage 5 Tone Specification v1 -> ampero-patch-v3 compiler.

Tone specifications contain musical intent only.  Source assertions are
provided separately by trusted application code and v3 remains the single
validation/dispatch boundary for PRST generation.
"""
from __future__ import annotations

import json
import re
from typing import Any

import ampero
import patch_model


FORMAT = "ampero-tone-spec-v1"
FORMAT_V2 = "ampero-tone-spec-v2"
FORMAT_V3 = "ampero-tone-spec-v3"
DEVICE = "ampero-mini"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_CONTEXT_FIELDS = {"source_sha256", "preset_index", "expected_name"}
_INTENT_FIELDS = {"operation", "slot", "model", "parameter", "value"}
_V2_MAX_OPERATIONS = 32
_V2_MUSICAL_FIELDS = {"family", "warmth", "brightness", "gain", "dynamics",
                      "ambience", "use_context"}
_V2_GUITAR_FIELDS = {"instrument", "guitar", "pickup", "output", "playing_style"}
_V2_CHAIN_FIELDS = {"compressor", "amp", "cabinet", "eq", "modulation",
                    "delay", "reverb", "noise_gate"}
_V2_OPERATION_TYPES = frozenset(("parameter_adjustment", "model_selection"))
_V2_ENUMS = {
    "family": frozenset(("clean", "warm_clean_jazz", "crunch", "lead")),
    "warmth": frozenset(("neutral", "cool", "warm")),
    "brightness": frozenset(("neutral", "dark", "bright")),
    "gain": frozenset(("neutral", "clean", "low", "crunch", "high", "lead")),
    "dynamics": frozenset(("neutral", "compressed", "open", "tight")),
    "ambience": frozenset(("neutral", "dry", "short", "medium", "long")),
    "use_context": frozenset(("unspecified", "practice", "studio", "live", "recording")),
    "instrument": frozenset(("electric_guitar",)),
    "guitar": frozenset(("unspecified", "stratocaster", "telecaster", "les_paul", "other")),
    "pickup": frozenset(("unspecified", "neck", "middle", "bridge")),
    "output": frozenset(("unspecified", "low", "medium", "high")),
    "playing_style": frozenset(("unspecified", "rhythm", "lead", "fingerstyle", "strumming")),
    "compressor": frozenset(("unspecified", "none", "soft", "medium", "heavy")),
    "amp": frozenset(("unspecified", "clean", "crunch", "lead")),
    "cabinet": frozenset(("unspecified", "none", "natural", "bright", "dark")),
    "eq": frozenset(("unspecified", "none", "flat", "warm", "bright")),
    "modulation": frozenset(("unspecified", "none", "subtle", "medium", "strong")),
    "delay": frozenset(("unspecified", "none", "short", "medium", "long")),
    "reverb": frozenset(("unspecified", "none", "short", "medium", "long")),
    "noise_gate": frozenset(("unspecified", "none", "light", "medium", "strong")),
}


def v2_vocabulary() -> dict[str, dict[str, tuple[str, ...]]]:
    """Return the public v2 enum vocabulary grouped by intent object."""
    groups = {
        "musical_intent": _V2_MUSICAL_FIELDS,
        "guitar_context": _V2_GUITAR_FIELDS,
        "signal_chain_intent": _V2_CHAIN_FIELDS,
    }
    return {group: {name: tuple(sorted(_V2_ENUMS[name])) for name in sorted(names)}
            for group, names in groups.items()}


class ToneSpecificationError(ValueError):
    """Tone Specification or trusted source context is invalid."""


def _object(value: Any, fields: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != fields:
        raise ToneSpecificationError(f"Invalid {label} fields")
    return value


def _model(value: Any, label: str) -> dict[str, Any]:
    model = _object(value, {"id", "name"}, label)
    if isinstance(model["id"], bool) or not isinstance(model["id"], int):
        raise ToneSpecificationError(f"{label} id must be an integer")
    if not isinstance(model["name"], str) or not model["name"]:
        raise ToneSpecificationError(f"{label} name must be a non-empty string")
    return model


def _source_context(value: Any) -> dict[str, Any]:
    context = _object(value, _SOURCE_CONTEXT_FIELDS, "source_context")
    if (not isinstance(context["source_sha256"], str)
            or not _SHA256.fullmatch(context["source_sha256"])):
        raise ToneSpecificationError("source_sha256 must be a lowercase SHA-256")
    if context["preset_index"] != 0:
        raise ToneSpecificationError("Only preset index 0 is supported")
    if not isinstance(context["expected_name"], str):
        raise ToneSpecificationError("expected_name must be a string")
    return context


def _template(context: dict[str, Any]) -> dict[str, Any]:
    return {"sha256": context["source_sha256"],
            "preset_index": context["preset_index"],
            "expected_name": context["expected_name"]}


def _compile_parameter(intent: dict[str, Any], context: dict[str, Any], schema: dict) -> dict:
    _validate_parameter_intent(intent, schema)
    slot = intent["slot"]
    model = _model(intent["model"], "model")
    parameter = intent["parameter"]
    value = _object(intent["value"], {"value", "unit"}, "displayed value")
    try:
        patch_model._convert(slot, parameter["id"],
                             {"representation": "displayed", **value})
    except patch_model.PatchValidationError as exc:
        raise ToneSpecificationError(str(exc)) from exc
    module = {"slot": slot, "model": model, "expected_enabled": True,
              "parameters": [{"id": parameter["id"], "name": parameter["name"],
                              "value": {"representation": "displayed", **value}}]}
    result = {"format": patch_model.FORMAT_V3, "device_profile": DEVICE,
              "template": _template(context), "modules": [module]}
    try:
        patch_model._validate_patch_v3(result, b"", schema)
    except patch_model.PatchValidationError as exc:
        raise ToneSpecificationError(str(exc)) from exc
    return result


def _compile_model_selection(intent: dict[str, Any], context: dict[str, Any], schema: dict) -> dict:
    _validate_model_selection_intent(intent, schema)
    result = {"format": patch_model.FORMAT_V3, "device_profile": DEVICE,
              "template": _template(context),
              "model_switch": {"slot": intent["slot"],
                                "current_model": _model(intent["current_model"], "current_model"),
                                "target_model": _model(intent["target_model"], "target_model")}}
    try:
        patch_model._validate_patch_v3(result, b"", schema)
    except patch_model.PatchValidationError as exc:
        raise ToneSpecificationError(str(exc)) from exc
    return result


def _validate_parameter_intent(intent: dict[str, Any], schema: dict) -> None:
    _object(intent, _INTENT_FIELDS, "parameter intent")
    if intent["operation"] != "parameter_adjustment":
        raise ToneSpecificationError("Unsupported Tone Specification operation")
    slot = intent["slot"]
    if not isinstance(slot, str) or slot not in patch_model.SLOTS:
        raise ToneSpecificationError("Unsupported parameter slot")
    model = _model(intent["model"], "model")
    parameter = _object(intent["parameter"], {"id", "name"}, "parameter")
    if isinstance(parameter["id"], bool) or not isinstance(parameter["id"], int):
        raise ToneSpecificationError("Parameter id must be an integer")
    if not isinstance(parameter["name"], str) or not parameter["name"]:
        raise ToneSpecificationError("Parameter name must be a non-empty string")
    value = _object(intent["value"], {"value", "unit"}, "displayed value")
    if not isinstance(value["unit"], str):
        raise ToneSpecificationError("Displayed value unit must be a string")
    capability = patch_model.REGISTRY.get((slot, parameter["id"]))
    if capability is None or capability[0] == "raw_stored":
        raise ToneSpecificationError("Unsupported semantic parameter")
    models = ampero.candidates(schema, slot, model["id"])
    if len(models) != 1 or models[0]["name"] != model["name"]:
        raise ToneSpecificationError("Unsupported or mismatched model")
    approved_model = patch_model.MODELS.get(slot)
    if approved_model is None or (approved_model[0], approved_model[1]) != (model["id"], model["name"]):
        raise ToneSpecificationError("Parameter editing is limited to approved source models")
    controls = [item for item in models[0]["parameters"] if item["id"] == parameter["id"]]
    if len(controls) != 1 or controls[0]["name"] != parameter["name"]:
        raise ToneSpecificationError("Unsupported or mismatched parameter")
    if not isinstance(value["value"], (int, float, str)) or isinstance(value["value"], bool):
        raise ToneSpecificationError("Displayed value must be a scalar")
    try:
        patch_model._convert(slot, parameter["id"], {"representation": "displayed", **value})
    except patch_model.PatchValidationError as exc:
        raise ToneSpecificationError(str(exc)) from exc


def _validate_model_selection_intent(intent: dict[str, Any], schema: dict) -> None:
    _object(intent, {"operation", "slot", "current_model", "target_model"},
            "model-selection intent")
    if intent["operation"] != "model_selection":
        raise ToneSpecificationError("Unsupported Tone Specification operation")
    candidate = {"format": patch_model.FORMAT_V3, "device_profile": DEVICE,
                 "template": {"sha256": "0" * 64, "preset_index": 0, "expected_name": ""},
                 "model_switch": {"slot": intent["slot"],
                                   "current_model": _model(intent["current_model"], "current_model"),
                                   "target_model": _model(intent["target_model"], "target_model")}}
    try:
        patch_model._validate_patch_v3(candidate, b"", schema)
    except patch_model.PatchValidationError as exc:
        raise ToneSpecificationError(str(exc)) from exc


def validate_tone_spec(tone_spec: dict) -> dict:
    """Strictly validate a provider-produced v1 or v2 candidate."""
    if isinstance(tone_spec, dict) and tone_spec.get("format") == FORMAT_V2:
        return validate_tone_spec_v2(tone_spec)
    if isinstance(tone_spec, dict) and tone_spec.get("format") == FORMAT_V3:
        return validate_tone_spec_v3(tone_spec)
    spec = _object(tone_spec, {"format", "device", "intent"}, "Tone Specification")
    if spec["format"] != FORMAT or spec["device"] != DEVICE:
        raise ToneSpecificationError("Unsupported Tone Specification format or device")
    schema = ampero.load_device_profile(DEVICE)
    intent = spec["intent"]
    if not isinstance(intent, dict):
        raise ToneSpecificationError("Tone Specification must contain one supported operation")
    operation = intent.get("operation")
    if operation == "parameter_adjustment":
        _validate_parameter_intent(intent, schema)
    elif operation == "model_selection":
        _validate_model_selection_intent(intent, schema)
    else:
        raise ToneSpecificationError("Tone Specification must contain one supported operation")
    return spec


def _v2_enum_object(value: Any, fields: set[str], enum_names: tuple[str, ...],
                    label: str) -> dict[str, Any]:
    result = _object(value, fields, label)
    for name in enum_names:
        item = result[name]
        if not isinstance(item, str) or item not in _V2_ENUMS[name]:
            raise ToneSpecificationError(f"Invalid {label} {name}")
    return result


def _validate_v2_operation(operation: Any, schema: dict) -> None:
    if not isinstance(operation, dict):
        raise ToneSpecificationError("v2 operations must be objects")
    kind = operation.get("operation")
    if kind == "parameter_adjustment":
        _validate_parameter_intent(operation, schema)
    elif kind == "model_selection":
        _validate_model_selection_intent(operation, schema)
    else:
        raise ToneSpecificationError("Unsupported Tone Specification v2 operation")


def validate_tone_spec_v2(tone_spec: dict) -> dict:
    """Strictly validate a multi-operation v2 Tone Specification.

    This is a domain validator only. It does not compile v2 to patch JSON or
    PRST and does not alter the existing v1 validation contract.
    """
    spec = _object(tone_spec,
                   {"format", "device", "musical_intent", "guitar_context",
                    "signal_chain_intent", "operations"},
                   "Tone Specification v2")
    if spec["format"] != FORMAT_V2 or spec["device"] != DEVICE:
        raise ToneSpecificationError("Unsupported Tone Specification v2 format or device")
    _v2_enum_object(spec["musical_intent"], _V2_MUSICAL_FIELDS,
                    tuple(_V2_MUSICAL_FIELDS), "musical_intent")
    _v2_enum_object(spec["guitar_context"], _V2_GUITAR_FIELDS,
                    tuple(_V2_GUITAR_FIELDS), "guitar_context")
    _v2_enum_object(spec["signal_chain_intent"], _V2_CHAIN_FIELDS,
                    tuple(_V2_CHAIN_FIELDS), "signal_chain_intent")
    operations = spec["operations"]
    if not isinstance(operations, list) or not 1 <= len(operations) <= _V2_MAX_OPERATIONS:
        raise ToneSpecificationError("v2 operations must contain 1..32 operations")

    schema = ampero.load_device_profile(DEVICE)
    seen_operations: set[tuple] = set()
    parameter_models: dict[str, dict[str, Any]] = {}
    parameter_keys: set[tuple[str, int]] = set()
    selections: dict[str, dict[str, Any]] = {}
    for operation in operations:
        _validate_v2_operation(operation, schema)
        frozen = json.dumps(operation, sort_keys=True, separators=(",", ":"))
        if frozen in seen_operations:
            raise ToneSpecificationError("Duplicate v2 operation")
        seen_operations.add(frozen)
        slot = operation["slot"]
        if operation["operation"] == "model_selection":
            if slot in selections:
                raise ToneSpecificationError("Duplicate model selection for slot")
            if slot in parameter_models:
                raise ToneSpecificationError("Model selection conflicts with parameter edits")
            selections[slot] = operation
            continue

        parameter = operation["parameter"]
        parameter_key = (slot, parameter["id"])
        if parameter_key in parameter_keys:
            raise ToneSpecificationError("Duplicate parameter write")
        parameter_keys.add(parameter_key)
        model = operation["model"]
        prior_model = parameter_models.get(slot)
        if prior_model is not None and prior_model != model:
            raise ToneSpecificationError("Parameter edits reference unrelated models")
        if slot in selections:
            raise ToneSpecificationError("Switched slots are switch-only in v2")
        parameter_models[slot] = model
    return spec


def compile_tone_spec(tone_spec: dict, source_context: dict) -> dict:
    """Compile one Tone Specification to a validated v3 intent patch.

    ``source_context`` is deliberately separate from the AI-facing JSON.  It
    contains only trusted assertions needed by the downstream v3 facade.
    """
    if isinstance(tone_spec, dict) and tone_spec.get("format") == FORMAT_V2:
        raise ToneSpecificationError("Tone Specification v2 compilation is not implemented")
    spec = _object(tone_spec, {"format", "device", "intent"}, "Tone Specification")
    if spec["format"] != FORMAT or spec["device"] != DEVICE:
        raise ToneSpecificationError("Unsupported Tone Specification format or device")
    context = _source_context(source_context)
    schema = ampero.load_device_profile(DEVICE)
    intent = spec["intent"]
    if not isinstance(intent, dict) or intent.get("operation") not in {
            "parameter_adjustment", "model_selection"}:
        raise ToneSpecificationError("Tone Specification must contain one supported operation")
    if intent["operation"] == "parameter_adjustment":
        return _compile_parameter(intent, context, schema)
    return _compile_model_selection(intent, context, schema)


def compile_tone_spec_v2(tone_spec: dict, source_context: dict) -> dict:
    """Compile validated v2 intent to normalized patch-v4, without PRST I/O."""
    validate_tone_spec_v2(tone_spec)
    context = _source_context(source_context)
    operations = []
    for operation in tone_spec["operations"]:
        if operation["operation"] == "parameter_adjustment":
            operations.append({
                "operation": "parameter_adjustment",
                "slot": operation["slot"],
                "model": operation["model"],
                "expected_enabled": True,
                "parameter": operation["parameter"],
                "value": {"representation": "displayed", **operation["value"]},
            })
        else:
            operations.append({
                "operation": "model_selection",
                "slot": operation["slot"],
                "current_model": operation["current_model"],
                "target_model": operation["target_model"],
            })
    patch = {"format": patch_model.FORMAT_V4, "device_profile": DEVICE,
             "template": _template(context), "operations": operations}
    try:
        normalized = patch_model.validate_patch_v4(patch)
    except patch_model.PatchValidationError as exc:
        raise ToneSpecificationError(str(exc)) from exc
    patch["operations"] = normalized["operations"]
    return patch


def validate_tone_spec_v3(tone_spec: dict) -> dict:
    """Validate one complete profile-driven preset plan without binary details."""
    fields = {"format", "device", "title", "guitar_context", "patch_metadata", "signal_chain", "modules"}
    if not isinstance(tone_spec, dict) or set(tone_spec) not in (fields, fields | {"performance_controls"}):
        raise ToneSpecificationError("Invalid Tone Specification v3 fields")
    spec = tone_spec
    if spec["format"] != FORMAT_V3 or spec["device"] != DEVICE:
        raise ToneSpecificationError("Unsupported Tone Specification v3 format or device")
    title = spec["title"]
    if not isinstance(title, str):
        raise ToneSpecificationError("Tone Specification v3 title must be a string")
    schema = ampero.load_device_profile(DEVICE)
    firmware = schema.get("firmware")
    if not firmware and not title.strip():
        raise ToneSpecificationError("Tone Specification v3 title must encode to 1..20 UTF-8 bytes")
    if not firmware and "\0" in title:
        raise ToneSpecificationError("Tone Specification v3 title must not contain NUL")
    try:
        title_bytes = title.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ToneSpecificationError("Tone Specification v3 title must be valid UTF-8 text") from exc
    if not firmware and not 1 <= len(title_bytes) <= 20:
        raise ToneSpecificationError("Tone Specification v3 title must encode to 1..20 UTF-8 bytes")
    if not isinstance(spec["guitar_context"], dict):
        raise ToneSpecificationError("Tone Specification v3 guitar context is invalid")
    allowed_guitar = {"description", "guitar_type", "pickup_type", "pickup_position"}
    if set(spec["guitar_context"]) - allowed_guitar or any(not isinstance(value, str) or len(value) > 160 for value in spec["guitar_context"].values()):
        raise ToneSpecificationError("Tone Specification v3 guitar context is invalid")
    try:
        import profile_adapter
        selected = profile_adapter._validate_models(spec, schema)
        profile_adapter._validate_performance_controls(spec, schema, selected)
        profile_adapter._validate_patch_metadata(spec["patch_metadata"])
        ampero._validate_requested_signal_chain_order(spec["signal_chain"])
    except ToneSpecificationError:
        raise
    except (ValueError, TypeError) as exc:
        raise ToneSpecificationError(str(exc)) from exc
    return spec
