# Generating a Mini preset

Use these instructions when you can read the project and run local Python. Work from the directory containing community.py. Use Python 3.10+ and the standard library. Keep profiles and templates local.

When capabilities identify Hotone V2.2, use that primary policy. All 31 official
default changes are approved for omitted controls; explicit musical values win.
Keep the generation review, including device name and compatibility offsets.
Fresh construction is partially independent: the bundled template still supplies
unresolved inactive tails and two opaque bytes. Never
remove it or synthesize those fields. Lossless editing uses separate codec writers.

1. Run `python community.py doctor` immediately. Both resources are bundled. On failure check Python and re-extract the original archive. Never bypass integrity checks. Editor is only needed for importing to hardware.
2. Run `python community.py capabilities`. Read `schemas/ampero-tone-spec-v3.json` and an example in `examples/`. Use supported names, displayed units, ranges, choices and conditional controls. Treat the song as a guide to gain, attack, dynamics, tonal balance and space.
3. Infer reasonable missing details. Ask only when the answer materially changes the sound. Save a complete v3 plan as `generated/tone.json`. Include guitar context, a short title, metadata, a complete routing permutation and all nine physical modules with boolean enabled states. Bypass unwanted effects. Keep explicit tempo, use volume 75 by default and separate tone shaping from level. Model numbers do not predict equal loudness.
4. Run `python community.py generate --spec generated/tone.json --output generated/tone.prst` and `python community.py validate generated/tone.prst`. Use fresh names for revisions. Fix invalid intent in the specification. AI must never construct PRST bytes directly, guess conversions, edit opaque fields or change the encoder to accommodate a request.
5. Attach the validated PRST if your interface supports files, otherwise give its exact local path. Summarize chain, models, key settings, metadata, warnings, unresolved defaults and software validation. Recommend a pickup and relevant guitar settings. Leave hardware and listening confirmation to the player.

For refinement, preserve the original recipe and successful character. Make the smallest change that addresses feedback. Favor natural jazz dynamics, open dry classic-rock crunch and controlled low end for tight high gain. Adjust level conservatively within the chosen model. Repeat generation and validation for every revision.
