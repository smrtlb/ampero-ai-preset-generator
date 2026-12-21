"""Provider-neutral natural-language boundary for Ampero Tone Spec v1."""
from __future__ import annotations

import copy
import json
from typing import Any

import ampero
import patch_model
import tone_spec


SYSTEM_PROMPT = """You generate exactly one ampero-tone-spec-v1 object for device ampero-mini.
Choose exactly one supported semantic parameter adjustment or one supported model selection.
Do not invent capabilities. Do not output source/template assertions, raw stored values,
donor information, registry details, byte offsets, checksums, or PRST bytes.
If the request cannot be represented safely, return {\"status\":\"unsupported\",\"reason\":\"...\"}
instead of guessing. Return JSON only."""

MUSICAL_PLANNING_POLICY = """Treat tone creation and practical output level as separate concerns. Distinguish gain/distortion, level/output/master/volume, tone/EQ/brightness, compression/dynamics, and wet/dry ambience controls. Choose controls by their role in the selected model, using only advertised semantic capabilities; a label alone does not guarantee a transparent level trim.

When musical character is already correct but practical level is low, prefer an appropriate model-local level control such as Master, Output, or Volume. Make a conservative adjustment and preserve AMP/CAB identity and tonal EQ unless there is a separate tonal problem. Avoid adding coloration merely for loudness. Do not enable Bright, add compression, or increase Gain as generic volume fixes when a suitable level control exists. If a level-oriented adjustment compromises tone or dynamics, reconsider that control or use a supported Patch Volume adjustment while preserving the successful character. Never apply a fixed delta from a listening example.

Numeric level values across AMP models are not directly comparable: equal Volume or Master values do not imply equal perceived loudness. Compressor Output does not predict final loudness, and arithmetic combinations of knob values do not predict perceived level. Account for guitar/pickup context and the active chain without claiming calibrated loudness.

For warm, round, natural, acoustic-like, soft-top jazz clean, avoid unnecessary Bright, enhancer, compression, drive, and aggressive upper-EQ boosts unless musically requested. Preserve a clean AMP/CAB concept and restrained ambience, but do not automatically plan very low output: use appropriate AMP/model-local level controls while retaining the intended natural character.

For open, dynamic classic-rock rhythm, articulate Marshall-style crunch, and clear chords/riffs, prefer moderate gain, controlled bass, useful mids, restrained harsh Presence/Treble, and dry or very restrained ambience unless wetness is requested. Do not enable both delay and reverb merely because low Mix values are available. Correct density/voicing problems separately from output level; a loud congested tone needs musical replanning, not a level boost.

For tight aggressive modern high-gain rhythm, plan coherent drive/gate/AMP settings, tightness, sharp attack, controlled lows, and clear chords with no unnecessary wet effects. If the character is successful but practical level is low, prefer a suitable model-local Master/Output/Volume adjustment and preserve drive/gate/EQ structure unless those elements are themselves the reported problem.

Patch Volume is valid and writable, but it is not a normalization system or the only gain-staging mechanism. Equal Patch Volume does not guarantee equal perceived loudness. Retain Volume 75 as the planning default unless specific intent calls for another supported value; do not globally force presets toward one fixed number to correct level. These principles reflect qualitative hardware listening, not universal DSP laws: no objective peak/RMS/LUFS calibration exists, exact loudness equality is not required, and accepted examples are not universal templates or numeric formulas."""


SYSTEM_PROMPT_V3 = """You generate one complete ampero-tone-spec-v3 object for device ampero-mini.
Configure one model record for every physical slot and set each required boolean enabled state deliberately. Enable only blocks that contribute to the requested tone; bypass unnecessary processing. A bypassed block remains present in the complete signal-chain permutation with its configured model and parameters.
Only write useful semantic parameters explicitly available in the supplied capability context. Omitted parameters use verified profile defaults. AMP and CAB are not automatically active; choose their states for the requested use case.
Use the documented patch metadata planning defaults unless explicit intent supplies another value inside the confirmed Editor UI domains; preserve exact requested Tempo and Volume values and do not clamp or snap them. Supply a complete signal-chain permutation. Use pre/post only as confirmed UI labels and do not invent broader routing semantics.
For DLY Pure Eko only, Time depends on the effective Sync value. With Sync Off, use an integer millisecond Time from the advertised domain. With Sync On, explicitly provide Time as one advertised rhythmic-division label. Never mix the domains, automatically convert milliseconds to a division or a division to milliseconds, or leave Time omitted when explicitly choosing Sync On. Preserve the user's explicit timing intent.
Performance controls and each subsection are optional. Include only the knobs, CTRL entries, or expression fields that were requested or are clearly musically useful; never invent unrelated assignments to fill schema. Omitted entries use the documented canonical defaults. Quick Access OFF is unsupported, expression curves are limited to Line and Exp, and physical expression-pedal behavior is untested. Never start research or emit unsupported alternatives such as Trem Jet Flg Sync. Use only the listed semantic capabilities. Never emit IDs, masks, raw/stored values, binary data, source/template assertions, offsets, checksums, donor details, or PRST bytes. If the request cannot be represented safely, return {"status":"unsupported","reason":"..."}. Return JSON only.""" + "\n\nMusical planning policy:\n" + MUSICAL_PLANNING_POLICY

SYSTEM_PROMPT_V2 = """You generate one complete coherent ampero-tone-spec-v2 object for device ampero-mini.
Use musical_intent, guitar_context, and signal_chain_intent to describe the request.
Emit multiple safe operations when useful to make the complete tone, preferring
safe parameter adjustments across the approved chain. Use model selections only
when the supplied capability context explicitly supports them. Use only values,
models, and parameters in the supplied capability context. Never emit raw or
stored values, source or template assertions, donor or binary data, or PRST
content. If the request cannot be represented safely, return
{\"status\":\"unsupported\",\"reason\":\"...\"} instead of inventing capability.
Return JSON only."""


class ToneGenerationError(ValueError):
    """The provider response cannot be accepted as a Tone Specification."""


class UnsupportedToneRequest(ToneGenerationError):
    """The provider explicitly declined an unrepresentable request."""


class LegacyToneSpecificationResponse(ToneGenerationError):
    """A provider returned a valid-format v1 candidate to the v2 endpoint."""


_UNSAFE_REASON_TERMS = frozenset((
    "source", "sha", "donor", "registry", "offset", "checksum", "byte",
    "fingerprint", "opaque", "tail", "transition", "lifecycle", "binary",
    "prst", "template", "stored",
))


def _safe_unsupported_reason(reason: Any) -> str:
    if not isinstance(reason, str):
        raise ToneGenerationError("Malformed unsupported provider result")
    reason = reason.strip()
    lowered = reason.lower()
    if not reason or len(reason) > 240 or any(term in lowered for term in _UNSAFE_REASON_TERMS):
        raise ToneGenerationError("Malformed unsupported provider result")
    return reason


def _parameter_capability(slot: str, parameter: dict[str, Any]) -> dict[str, Any] | None:
    capability = patch_model.REGISTRY.get((slot, parameter["id"]))
    if capability is None or capability[0] == "raw_stored":
        return None
    conversion, unit, _, lo, hi = capability
    domains = {
        "identity_0_100": {"kind": "integer", "min": 0, "max": 100},
        "para_eq_q": {"kind": "decimal", "min": 0.1, "max": 10.0, "step": 0.1},
        "cab_mic": {"kind": "enum", "values": ["Dyn57", "Rib 121"]},
        "toucher_mode": {"kind": "enum", "values": ["Guitar", "Bass"]},
        "cab_low_cut": {"kind": "integer_or_off", "values": ["Off"], "min": 20, "max": 2000, "unit": "Hz"},
        "trail": {"kind": "enum", "values": ["Off", "On"]},
    }
    result = {"id": parameter["id"], "name": parameter["name"], "unit": unit,
              "domain": domains[conversion]}
    # Keep the bounds only as displayed semantic bounds; never expose stored bounds.
    if conversion not in domains:
        result["domain"] = {"kind": "scalar", "min": lo, "max": hi}
    return result


def capability_context() -> dict[str, Any]:
    """Return deterministic, AI-safe capabilities derived from the Mini profile."""
    schema = ampero.load_device_profile(tone_spec.DEVICE)
    models: dict[str, list[dict[str, Any]]] = {}
    for slot in patch_model.SLOTS:
        entries = []
        seen = set()
        for model in schema["models"]:
            identity = (model["internal_model_id"], model["name"])
            if model["slot"] != slot or identity in seen:
                continue
            parameters = [cap for p in model["parameters"]
                          if (cap := _parameter_capability(slot, p)) is not None]
            if parameters:
                entries.append({"id": model["internal_model_id"], "name": model["name"],
                                "parameters": parameters})
                seen.add(identity)
        models[slot] = entries
    return {
        "device": tone_spec.DEVICE,
        "parameter_adjustment": {"models": models},
        "model_selection": {"supported": [
            {"slot": "RVB", "current_model": {"id": 0, "name": "Room"},
             "target_model": {"id": 1, "name": "Hall"}},
            {"slot": "AMP", "current_model": {"id": 63, "name": "Marshell 800"},
             "target_model": {"id": 104, "name": "Soloist 100 Lead"}},
        ]},
    }


def capability_context_v2() -> dict[str, Any]:
    """Return only the exact Full Tone Generator v1-safe public capabilities.

    This intentionally does not scan the complete device catalog. The v1
    context above remains unchanged for the existing provider contract.
    """
    schema = ampero.load_device_profile(tone_spec.DEVICE)
    models: dict[str, list[dict[str, Any]]] = {}
    for slot in patch_model.SLOTS:
        model_id, model_name, _ = patch_model.MODELS[slot]
        matches = [model for model in schema["models"]
                   if model["slot"] == slot
                   and model["internal_model_id"] == model_id
                   and model["name"] == model_name]
        if len(matches) != 1:
            raise ValueError("Approved v2 capability model is not uniquely resolved")
        model = matches[0]
        parameters = []
        for parameter in model["parameters"]:
            capability = _parameter_capability(slot, parameter)
            if capability is None:
                continue
            parameters.append({"id": parameter["id"], "name": parameter["name"],
                               "unit": capability["unit"],
                               "domain": copy.deepcopy(capability["domain"])})
        models[slot] = [{"slot": slot, "id": model_id, "name": model_name,
                         "scope": "editable_source", "parameters": parameters}]

    transitions = [
        {"slot": "RVB", "current_model": {"id": 0, "name": "Room"},
         "target_model": {"id": 1, "name": "Hall"},
         "target_scope": "switch_only"},
        {"slot": "AMP", "current_model": {"id": 63, "name": "Marshell 800"},
         "target_model": {"id": 104, "name": "Soloist 100 Lead"},
         "target_scope": "switch_only"},
        {"slot": "AMP", "current_model": {"id": 63, "name": "Marshell 800"},
         "target_model": {"id": 5, "name": "Emperor Clean"},
         "target_scope": "switch_only"},
        {"slot": "AMP", "current_model": {"id": 63, "name": "Marshell 800"},
         "target_model": {"id": 49, "name": "Voxy 30HW TB"},
         "target_scope": "switch_only"},
    ]
    return {
        "device": tone_spec.DEVICE,
        "tone_families": {
            "supported": ["clean", "warm_clean_jazz", "crunch", "lead"],
            "notes": {
                "clean": "Use existing-chain parameter adjustments.",
                "warm_clean_jazz": "Use existing-chain parameter adjustments.",
                "crunch": "Use existing-chain parameter adjustments.",
                "lead": "May use the accepted amplifier model selection.",
            },
        },
        "vocabulary": tone_spec.v2_vocabulary(),
        "parameter_adjustment": {"models": models},
        "model_selection": {"supported": transitions},
    }


def _provider_generate(provider: Any, system_prompt: str, user_prompt: str,
                       response_schema: str = "ampero-tone-spec-v1") -> Any:
    generate = getattr(provider, "generate", None)
    if not callable(generate) and callable(provider):
        generate = provider
    if not callable(generate):
        raise ToneGenerationError("Provider must expose callable generate()")
    try:
        return generate(system_prompt=system_prompt, user_prompt=user_prompt,
                        response_schema=response_schema)
    except TypeError as exc:
        raise ToneGenerationError("Provider does not support the provider contract") from exc


def generate_tone_spec(user_request: str, provider: Any) -> dict[str, Any]:
    """Ask an injected provider for one candidate, then strictly validate it."""
    if not isinstance(user_request, str) or not user_request.strip():
        raise ToneGenerationError("user_request must be a non-empty string")
    context = capability_context()
    prompt = "Capability context:\n" + json.dumps(context, sort_keys=True, separators=(",", ":"))
    prompt += "\n\nUser request:\n" + user_request.strip()
    response = _provider_generate(provider, SYSTEM_PROMPT, prompt,
                                  "ampero-tone-spec-v1")
    if not isinstance(response, dict):
        raise ToneGenerationError("Provider must return a JSON object")
    if response.get("status") == "unsupported":
        if set(response) != {"status", "reason"}:
            raise ToneGenerationError("Malformed unsupported provider result")
        raise UnsupportedToneRequest(_safe_unsupported_reason(response["reason"]))
    try:
        return copy.deepcopy(tone_spec.validate_tone_spec(response))
    except tone_spec.ToneSpecificationError as exc:
        raise ToneGenerationError("Provider returned an invalid Tone Specification: " + str(exc)) from exc


def generate_tone_spec_v2(user_request: str, provider: Any) -> dict[str, Any]:
    """Ask an injected provider for one complete v2 tone candidate."""
    if not isinstance(user_request, str) or not user_request.strip():
        raise ToneGenerationError("user_request must be a non-empty string")
    context = capability_context_v2()
    prompt = "Capability context:\n" + json.dumps(context, sort_keys=True, separators=(",", ":"))
    prompt += "\n\nUser request:\n" + user_request.strip()
    response = _provider_generate(provider, SYSTEM_PROMPT_V2, prompt,
                                  "ampero-tone-spec-v2")
    if not isinstance(response, dict):
        raise ToneGenerationError("Provider must return a JSON object")
    if response.get("status") == "unsupported":
        if set(response) != {"status", "reason"}:
            raise ToneGenerationError("Malformed unsupported provider result")
        raise UnsupportedToneRequest(_safe_unsupported_reason(response["reason"]))
    try:
        return copy.deepcopy(tone_spec.validate_tone_spec_v2(response))
    except tone_spec.ToneSpecificationError as exc:
        if response.get("format") == tone_spec.FORMAT:
            raise LegacyToneSpecificationResponse(
                "Provider returned a legacy Tone Specification") from exc
        raise ToneGenerationError("Provider returned an invalid Tone Specification: " + str(exc)) from exc


def generate_tone_spec_v3(user_request: str, guitar_context: dict[str, Any] | None, provider: Any) -> dict[str, Any]:
    """Ask an injected provider for one complete safe profile-driven preset."""
    if not isinstance(user_request, str) or not user_request.strip():
        raise ToneGenerationError("user_request must be a non-empty string")
    if guitar_context is not None and not isinstance(guitar_context, dict):
        raise ToneGenerationError("guitar_context must be an object")
    context = capability_context_v3()
    prompt = "Capability context:\n" + json.dumps(context, sort_keys=True, separators=(",", ":"))
    prompt += "\n\nUser request:\n" + user_request.strip()
    if guitar_context:
        prompt += "\n\nGuitar context:\n" + json.dumps(guitar_context, sort_keys=True, separators=(",", ":"))
    response = _provider_generate(provider, SYSTEM_PROMPT_V3, prompt, "ampero-tone-spec-v3")
    if not isinstance(response, dict):
        raise ToneGenerationError("Provider must return a JSON object")
    if response.get("status") == "unsupported":
        if set(response) != {"status", "reason"}:
            raise ToneGenerationError("Malformed unsupported provider result")
        raise UnsupportedToneRequest(_safe_unsupported_reason(response["reason"]))
    try:
        return copy.deepcopy(tone_spec.validate_tone_spec_v3(response))
    except tone_spec.ToneSpecificationError as exc:
        raise ToneGenerationError("Provider returned an invalid Tone Specification: " + str(exc)) from exc


def capability_context_v3() -> dict[str, Any]:
    """Return the complete AI-safe Mini profile context for Tone Spec v3."""
    import profile_adapter
    return profile_adapter.capability_context()
