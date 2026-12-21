# Ampero AI Preset Generator

Make a preset for your **Hotone Ampero Mini (MP-50)** from a guitar sound you describe. Try a ready-to-play example or ask a compatible AI coding agent to design your tone.

## Play your first preset

See [what’s in v1.0.0-beta.2](CHANGELOG.md). The public download includes the preset template and leaves out `device-profile.json`. Setup creates it locally or uses a verified copy you already have.

Install Python 3.10+. For first use, you also need Ampero Editor 1.6.0 or a verified `device-profile.json`. Extract the ZIP or clone the repository. Open a terminal in the folder containing `community.py`. Use `python3` if that’s your Python command.

```sh
python community.py setup
python community.py doctor
python community.py generate --spec examples/clean.json --output generated/clean.prst
python community.py validate generated/clean.prst
```

If automatic setup fails, [choose your Editor folder or JSON profile](QUICK_START.md#manual-setup). Generation then runs offline without extra packages, a hosted service or an OpenAI API key.

Back up your presets. Connect the Mini, open Ampero Editor and import **generated/clean.prst** into a spare slot. Check the destination before saving and start at low volume. For more drive, try the `crunch` or `high-gain` example.

## Ask for a song tone

Open the project folder in an agent that can read files and run Python. Copy this prompt and adjust the pickup to match your guitar.

> Follow AGENTS.md and make me an Ampero Mini rhythm preset inspired by The Offspring — Self Esteem. I’m using a bridge humbucker. Keep the palm mutes tight and the power chords clear, with very little ambience. Save the editable tone recipe, generate and validate the .prst file, then give me the file and suggest guitar settings.

Your agent may need its own account or connection. After playing, try a specific change like “Keep the distortion but soften the top end.”

## Community and support

Only the Mini is supported. Software checks cover file structure and checksum. [Device limitations](DEVICE_SUPPORT.md) and [troubleshooting](TROUBLESHOOTING.md) explain what to check on your rig.

The original developer no longer owns a Mini. The community maintains this project and welcomes [hardware feedback](HARDWARE_TESTING.md) and [contributions](CONTRIBUTING.md).

This unofficial project is independent of Hotone. The [MIT license](LICENSE) covers original code and documentation. See [third-party notices](THIRD_PARTY_NOTICES.md) for the owner-supplied template and device data.
