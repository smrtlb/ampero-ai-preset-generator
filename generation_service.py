"""Deterministic application workflow for AI-assisted preset generation."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct
from typing import Any

import ampero
import ai_generator
import model_transition_registry
import patch_model
import tone_spec
import profile_adapter


class GenerationServiceError(ValueError):
    """The source PRST cannot enter the generation workflow."""


@dataclass(frozen=True)
class GenerationResult:
    """Reviewable result of one deterministic generation request."""

    tone_spec: dict[str, Any]
    patch: dict[str, Any]
    source_sha256: str
    output_sha256: str
    prst_bytes: bytes
    source_preset_name: str


def _source_bytes(value: Any) -> bytes:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        raise GenerationServiceError("source_prst must be bytes-like")
    try:
        return bytes(value)
    except (TypeError, ValueError) as exc:
        raise GenerationServiceError("source_prst must be bytes-like") from exc


def _validate_source(source: bytes, schema: dict[str, Any]) -> str:
    if len(source) != patch_model.FILE_SIZE:
        raise GenerationServiceError("Source PRST has unsupported length")
    try:
        records = ampero.layout(source)
        if records != [(patch_model.PRESET_OFFSET, patch_model.PRESET_SIZE)]:
            raise GenerationServiceError("Source PRST has unsupported geometry")
        classes = model_transition_registry.SOURCE_CLASSES
        matches = []
        for source_class in classes:
            try:
                patch_model._validate_source_class(
                    source, schema, source_class.source_class_id)
            except patch_model.PatchValidationError:
                continue
            matches.append(source_class)
        if len(matches) != 1:
            raise GenerationServiceError("Source PRST has unsupported structural class")
        decoded = ampero.decode(source, schema)
        name = decoded["presets"][0]["name"]
        if not isinstance(name, str):
            raise GenerationServiceError("Source PRST preset name is invalid")
        return name
    except GenerationServiceError:
        raise
    except (ValueError, KeyError, IndexError, UnicodeError, struct.error) as exc:
        raise GenerationServiceError("Source PRST is invalid") from exc


def generate_preset(source_prst: bytes, user_request: str, provider: Any) -> GenerationResult:
    """Generate one validated, deterministic PRST from an injected provider."""
    source = _source_bytes(source_prst)
    schema = ampero.load_device_profile(tone_spec.DEVICE)
    preset_name = _validate_source(source, schema)
    source_sha256 = hashlib.sha256(source).hexdigest()
    source_context = {
        "source_sha256": source_sha256,
        "preset_index": 0,
        "expected_name": preset_name,
    }

    # This call receives only the natural-language request and the provider's
    # existing AI-safe capability context. Trusted source context is joined
    # only after the provider-neutral generator validates the result.
    try:
        generated_tone_spec = ai_generator.generate_tone_spec_v2(user_request, provider)
        compiled_patch = tone_spec.compile_tone_spec_v2(generated_tone_spec, source_context)
        output, _ = patch_model.generate_prst(compiled_patch, source, schema)
    except ai_generator.LegacyToneSpecificationResponse:
        # Preserve the established upload/edit endpoint for legacy v1 providers.
        # The no-upload product path is exclusively v3 and never enters here.
        generated_tone_spec = ai_generator.generate_tone_spec(user_request, provider)
        compiled_patch = tone_spec.compile_tone_spec(generated_tone_spec, source_context)
        output, _ = patch_model.generate_prst(compiled_patch, source, schema)
    try:
        if len(output) != patch_model.FILE_SIZE or output[-2:] != ampero.checksum(output):
            raise patch_model.PatchValidationError("Generated PRST checksum failure")
        if ampero.layout(output) != [(patch_model.PRESET_OFFSET, patch_model.PRESET_SIZE)]:
            raise patch_model.PatchValidationError("Generated PRST geometry failure")
    except (ValueError, IndexError, struct.error) as exc:
        raise patch_model.PatchValidationError("Generated PRST validation failed") from exc

    return GenerationResult(
        tone_spec=generated_tone_spec,
        patch=compiled_patch,
        source_sha256=source_sha256,
        output_sha256=hashlib.sha256(output).hexdigest(),
        prst_bytes=bytes(output),
        source_preset_name=preset_name,
    )


@dataclass(frozen=True)
class NewGenerationResult:
    """Reviewable no-upload profile-driven generation result.

    ``tone_spec`` preserves validated caller intent, including partial optional
    controls. ``review`` reports the complete effective state serialized by the
    shared profile-adapter normalization policy.
    """

    tone_spec: dict[str, Any]
    source_sha256: str
    output_sha256: str
    prst_bytes: bytes
    review: dict[str, Any]


def generate_preset_from_tone_spec(tone_spec_document: dict[str, Any]) -> NewGenerationResult:
    """Encode one local Tone Spec v3 without contacting an AI/provider."""
    try:
        validated = tone_spec.validate_tone_spec_v3(tone_spec_document)
        template = profile_adapter.load_structural_template()
        output, review = profile_adapter.construct(validated, template)
        if (len(output) != patch_model.FILE_SIZE or output[-2:] != ampero.checksum(output)
                or ampero.layout(output) != [(patch_model.PRESET_OFFSET, patch_model.PRESET_SIZE)]):
            raise GenerationServiceError("Generated PRST validation failure")
    except (tone_spec.ToneSpecificationError, profile_adapter.ProfileAdapterError,
            ValueError, TypeError) as exc:
        if isinstance(exc, GenerationServiceError):
            raise
        raise GenerationServiceError("Tone Spec v3 is invalid") from exc
    return NewGenerationResult(
        tone_spec=validated,
        source_sha256=hashlib.sha256(template).hexdigest(),
        output_sha256=hashlib.sha256(output).hexdigest(),
        prst_bytes=output,
        review={"title": validated["title"], **review},
    )


def generate_new_preset(user_request: str, guitar_context: dict[str, Any] | None, provider: Any) -> NewGenerationResult:
    """Generate a complete preset from an injected provider, then use v3 encoding."""
    if not isinstance(user_request, str) or not user_request.strip():
        raise GenerationServiceError("user_request must be a non-empty string")
    if guitar_context is not None and not isinstance(guitar_context, dict):
        raise GenerationServiceError("guitar_context must be an object")
    generated_tone_spec = ai_generator.generate_tone_spec_v3(user_request, guitar_context or {}, provider)
    return generate_preset_from_tone_spec(generated_tone_spec)
