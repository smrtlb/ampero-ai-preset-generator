"""Providerless local Ampero Mini Tone Spec v3 generator for ChatGPT Work."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import profile_adapter
from generation_service import GenerationServiceError, generate_preset_from_tone_spec


def _load_spec(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise GenerationServiceError("Tone Spec file is not valid JSON") from exc
    if not isinstance(value, dict):
        raise GenerationServiceError("Tone Spec JSON must be an object")
    return value


def _summary(result: Any, output: Path) -> dict[str, Any]:
    review = result.review
    return {"output": str(output), "output_sha256": result.output_sha256,
            "validation": "valid 510-byte Ampero Mini PRST with checksum",
            "title": review["title"], "signal_chain": review["signal_chain"],
            **({key: review[key] for key in ("device_name", "default_policy", "official_defaults", "construction") if key in review}
               if "device_name" in review else {}),
            "models": [{"slot": module["slot"], "model": module["model"],
                        "enabled": module["enabled"],
                        "state": "ON" if module["enabled"] else "OFF"}
                       for module in review["modules"]],
            "selected_parameters": [{"slot": module["slot"], "parameters": module["parameters"]}
                                    for module in review["modules"] if module["parameters"]],
            "patch_metadata": review["patch_metadata"],
            "performance_controls": review["performance_controls"],
            "warnings": review["warnings"]}


def main(argv: list[str] | None = None) -> int:
    # Windows may expose a legacy console encoding even though Tone Spec titles
    # are UTF-8. Keep semantic review printable without replacing characters.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure):
        reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Generate an Ampero Mini PRST from Tone Spec v3 without an AI provider")
    parser.add_argument("--spec", type=Path, help="Path to ampero-tone-spec-v3 JSON")
    parser.add_argument("--output", type=Path, help="Destination .prst path")
    parser.add_argument("--capabilities", action="store_true", help="Print AI-safe Tone Spec v3 capabilities and exit")
    args = parser.parse_args(argv)
    if args.capabilities:
        if args.spec or args.output:
            parser.error("--capabilities cannot be combined with --spec or --output")
        print(json.dumps(profile_adapter.capability_context(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.spec is None or args.output is None:
        parser.error("--spec and --output are required unless --capabilities is used")
    if args.output.suffix.lower() != ".prst":
        parser.error("--output must end in .prst")
    try:
        result = generate_preset_from_tone_spec(_load_spec(args.spec))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(result.prst_bytes)
    except GenerationServiceError as exc:
        print(f"work_generate: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(_summary(result, args.output), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
