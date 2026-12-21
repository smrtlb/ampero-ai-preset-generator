"""Local Community Edition commands. Python 3.10+, standard library only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
RESOURCE_DIR = ROOT / "resources" / "ampero-mini"
BUNDLE = ROOT / "profiles" / "ampero-mini"


def resource(name: str) -> Path:
    local = RESOURCE_DIR / name
    return local if local.exists() else BUNDLE / name


def activate() -> None:
    # Explicitly isolate Community Edition from private runtime defaults.
    os.environ["AMPERO_RESOURCE_DIR"] = str(RESOURCE_DIR)
    os.environ["AMPERO_TEMPLATE"] = str(resource("template.prst"))
    os.environ["AMPERO_NATIVE_PROFILE"] = str(resource("device-profile.json"))


def verify_xml(algorithm: Path, description: Path) -> None:
    manifest = json.loads((ROOT / "profiles/ampero-mini/profile.json").read_text(encoding="utf-8"))
    for key, path in (("algorithm", algorithm), ("description_en", description)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest[key]["sha256"]:
            raise ValueError(f"Incompatible {key}. Supply the original MP-50 Ampero Editor 1.6.0 file. "
                             "Keep original bytes and line endings; hashes cannot be overridden.")


def verify_template(path: Path) -> dict:
    import profile_adapter
    return profile_adapter.validate_local_template(path.read_bytes())


def discover_editor() -> list[Path]:
    """Probe bounded resource paths. Never recursively search user files."""
    bases = []
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(key):
            bases.append(Path(os.environ[key]) / "Hotone" / "Ampero Editor")
            bases.append(Path(os.environ[key]) / "Ampero Editor")
    bases.append(Path("/Applications/Ampero Editor.app/Contents/Resources"))
    return [base / "Resource/Ampero/File" for base in bases
            if (base / "Resource/Ampero/File/algorithm_50.xml").is_file()
            ]


def doctor(*, quiet=False) -> None:
    import ampero
    schema = ampero.load_device_profile("ampero-mini")
    template = verify_template(resource("template.prst"))
    if quiet:
        return
    print(json.dumps({"status": "ready", "models": len(schema["models"]),
                      "template": template,
                      "hardware_validation": "not performed", "python": sys.version.split()[0]}))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prerequisites")
    setup = sub.add_parser("setup")
    setup.add_argument("--editor-dir", type=Path, help="Installation root or Resource/Ampero/File directory")
    setup.add_argument("--algorithm", type=Path)
    setup.add_argument("--description", type=Path)
    setup.add_argument("--profile", type=Path, help="Ready-made native JSON profile")
    setup.add_argument("--template", type=Path, help="Optional compatible replacement for the bundled template")
    sub.add_parser("doctor")
    sub.add_parser("capabilities")
    generate = sub.add_parser("generate")
    generate.add_argument("--spec", type=Path, required=True)
    generate.add_argument("--output", type=Path, required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("preset", type=Path)
    template_check = sub.add_parser("template-check")
    template_check.add_argument("preset", type=Path)
    build = sub.add_parser("build-profile")
    build.add_argument("--editor-dir", type=Path)
    build.add_argument("--algorithm", type=Path)
    build.add_argument("--output", type=Path, default=RESOURCE_DIR / "device-profile.json")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        parser.error("Python 3.10 or later is required")
    activate()
    try:
        if args.command == "prerequisites":
            print("Python " + sys.version.split()[0] + "; standard library only; no API key required")
        elif args.command in {"setup", "build-profile"}:
            import native_profile
            ready = getattr(args, "profile", None)
            if ready and (args.editor_dir or args.algorithm or args.description):
                raise ValueError("Choose --profile or local Editor resource arguments")
            if args.command == "setup" and not any((ready, args.editor_dir, args.algorithm, args.description)):
                installed = resource("device-profile.json")
                if installed.exists():
                    ready = installed
            if ready:
                document = native_profile.load(ready)
            else:
                if args.editor_dir and args.algorithm:
                    raise ValueError("Choose --editor-dir or --algorithm")
                directory = args.editor_dir
                if not args.algorithm:
                    if directory is None:
                        candidates = discover_editor()
                        if len(candidates) != 1:
                            raise ValueError("Editor discovery found zero or multiple candidates. Use --editor-dir or --algorithm.")
                        directory = candidates[0]
                    if not (directory / "algorithm_50.xml").is_file():
                        directory = directory / "Resource/Ampero/File"
                    args.algorithm = directory / "algorithm_50.xml"
                if getattr(args, "description", None):
                    verify_xml(args.algorithm, args.description)
                document = native_profile.validate(native_profile.build(args.algorithm))
            if args.command == "build-profile":
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_bytes(native_profile.canonical(document))
                print("Native profile built at " + str(args.output) + ". XML is no longer needed for runtime.")
                return 0
            import profile_adapter
            selected = args.template or resource("template.prst")
            profile_adapter.validate_local_template(selected.read_bytes(), native_profile.schema(document))
            # Validate the complete source set before changing local configuration.
            RESOURCE_DIR.mkdir(parents=True, exist_ok=True)
            (RESOURCE_DIR / "device-profile.json").write_bytes(native_profile.canonical(document))
            sources = []
            if args.template:
                sources.append((args.template, "template.prst"))
            for source, name in sources:
                destination = RESOURCE_DIR / name
                if source.resolve() != destination.resolve():
                    shutil.copyfile(source, destination)
            activate()
            doctor(quiet=True)
            print("Ready to generate Ampero Mini presets.")
        elif args.command == "doctor":
            doctor()
        elif args.command == "template-check":
            print(json.dumps(verify_template(args.preset), sort_keys=True))
        elif args.command == "capabilities":
            import work_generate
            return work_generate.main(["--capabilities"])
        elif args.command == "generate":
            import work_generate
            doctor(quiet=True)
            return work_generate.main(["--spec", str(args.spec), "--output", str(args.output)])
        elif args.command == "validate":
            import ampero
            data = args.preset.read_bytes()
            if len(data) != 510 or ampero.layout(data) != [(40, 467)]:
                raise ValueError("Expected a checksum-valid 510-byte single-record Mini structure")
            print("Software structure/checksum validation passed. Device import and sound remain unverified.")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"community: {exc}. Run setup with verified local files, then doctor.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
