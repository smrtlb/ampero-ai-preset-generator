# Ampero AI Preset Generator v1.0.0-beta.4 Standalone

Download → Extract → Ask AI for a tone → Receive your PRST.

For Hotone Ampero Mini MP-50. Python 3.10+ standard library required.
No mandatory setup, Editor installation, XML resources, API credentials, network,
compilation or external packages are required for local generation.
Python and a language model are obtained separately.

Open the extracted folder in a Python-capable AI workspace or local coding assistant
that can read files, run Python and return files. Ask it to follow AGENTS.md.
A chat without execution can write a Tone Spec; save it and run generation locally.
AI-assisted planning may require the host's account/network. Validated deterministic
generation runs offline. AI never constructs PRST bytes.

Copy this prompt:

> Follow AGENTS.md. Make an Ampero Mini guitar preset inspired by The Offspring — Self Esteem. I use a bridge humbucker. Keep palm mutes tight, power chords clear and ambience minimal. Save the editable Tone Spec, generate and validate the PRST, return the file and suggest guitar settings.

The reference guides tonal character; no music transcription or audio is generated.

Try an example:

```sh
python community.py generate --spec examples/clean.json --output generated/clean.prst
python community.py validate generated/clean.prst
```

Replace clean with crunch or high-gain. Optional diagnostics:
`python community.py doctor` and `python community.py capabilities`.
Use python3 if needed. No setup step is required.
Back up presets; import into a spare slot with your normal hardware transfer workflow
(Editor may be used for transfer). Start at low volume.

Since published beta.2: bundled verified firmware-native V2.2 JSON; offline runtime;
31 reviewed official omitted-control defaults with explicit settings taking precedence;
corrected routing, conditional timing, display domains, aliases and safe device names.
Confirmed fields are initialized through the validated adapter and encoder.
The approved template still supplies opaque bytes 72/479 and inactive tails.
Keep both resources intact. Software validation does not certify hardware sound.

Unofficial, independent and unsupported by Hotone. No endorsement is claimed.
MIT covers independent code/documentation; manufacturer-derived materials are excluded.
Copyright (c) 2026 Hotone Audio Co., Ltd. The technical JSON is a transformed projection
of https://github.com/hotonelabs/AmperoMini revision
`0bed647f6ffe73e432c6f9943b2d6a2b98285483`, subject to non-commercial restrictions.
The owner-approved device-exported template has separate status.
Read [notices](THIRD_PARTY_NOTICES.md), [licensing](LICENSING.md) and the
[complete Hotone license](LICENSES/Hotone-AmperoMini-LICENSE.txt).
