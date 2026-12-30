"""Standalone Ampero Mini commands for Python 3.10+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

import ampero
import profile_adapter
import work_generate

TEMPLATE = Path(__file__).resolve().parent / "profiles/ampero-mini/template.prst"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "setup", "prerequisites", "capabilities"):
        commands.add_parser(name)
    for name in ("validate", "template-check"):
        commands.add_parser(name).add_argument("preset", type=Path)
    generate = commands.add_parser("generate")
    generate.add_argument("--spec", required=True)
    generate.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        parser.error("Use Python 3.10 or later")
    if args.command == "prerequisites":
        print("Python", sys.version.split()[0], "standard library only")
        return 0
    try:
        os.environ["AMPERO_TEMPLATE"] = str(TEMPLATE)
        schema = ampero.load_device_profile("ampero-mini")
        data = TEMPLATE.read_bytes()
        if hashlib.sha256(data).hexdigest() != profile_adapter.LOCAL_TEMPLATE_SHA256:
            raise ValueError("Bundled template identity mismatch")
        template = profile_adapter.validate_local_template(data, schema)
        if args.command in ("doctor", "setup"):
            print(json.dumps({"status": "ready", "models": len(schema["models"]), "template": template,
                              "hardware_validation": "not performed", "python": sys.version.split()[0]}))
        elif args.command == "capabilities":
            return work_generate.main(["--capabilities"])
        elif args.command == "generate":
            return work_generate.main(["--spec", args.spec, "--output", args.output])
        elif args.command == "template-check":
            print(json.dumps(profile_adapter.validate_local_template(args.preset.read_bytes(), schema)))
        elif args.command == "validate":
            preset = args.preset.read_bytes()
            if len(preset) != 510 or ampero.layout(preset) != [(40, 467)]:
                raise ValueError("Expected a checksum-valid 510-byte Mini preset")
            print("Software structure and checksum passed. Hardware unverified.")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(2, f"community: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
