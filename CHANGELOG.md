# Changelog

## v1.0.0-beta.4 Standalone

Since published beta.2: bundles firmware-native V2.2 JSON and the approved template.
Removes Editor discovery/setup and private/XML dependencies from normal generation.
Python 3.10+ standard library supports offline deterministic generation.
Adopts all 31 reviewed official defaults; explicit settings win.
Corrects routing, conditional sync, display domains, aliases and safe names.
Initializes confirmed fresh fields; opaque bytes and inactive tails remain inherited.
Adds full Hotone license and explicit MIT/non-commercial attribution boundaries.
No USB, MIDI, GUI or audio preview.

Beta.3 was a local standalone regression baseline.

## Earlier published history

# Changelog

## v1.0.0-beta.2

- Setup checks for a verified `device-profile.json` before looking for Ampero Editor.
- If discovery fails, select the Editor installation folder or an existing JSON profile. Setup guidance is now the same for players and AI agents.

## v1.0.0-beta.1

This first Community Edition beta targets the Hotone Ampero Mini (MP-50).

- Describe a sound in natural language to a compatible AI coding agent, or start with the clean, crunch and high-gain examples.
- Choose from 307 named models across nine slots. The generator uses a bundled preset template and a local native JSON profile.
- Run one-time setup with Ampero Editor 1.6.0 or supply a compatible native profile. The public download excludes manufacturer resources and derived profile data.
- Generate deterministic PRST files and validate their structure and checksum locally with Python 3.10+ and the standard library.

Only the Mini is supported. Some controls remain unavailable or use defaults.
Software validation cannot confirm device import or sound quality. We welcome
[community testing](HARDWARE_TESTING.md) with firmware versions and listening notes.
