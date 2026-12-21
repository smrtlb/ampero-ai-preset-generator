# Public Edition quick start

Open a terminal beside `community.py`. Use Python 3.10 or later. No pip packages are needed.

## First use

Run `python community.py setup`. It checks for a verified `device-profile.json` locally, then in the package if available. The Public Edition includes a template but no profile. Without a verified profile, setup searches common Windows Program Files and macOS application locations for Ampero Editor 1.6.0 and creates the profile in `resources/ampero-mini/`.

## Manual setup

If discovery finds no installation or several, choose **one** command below. Replace the quoted example with the full path to your Editor installation folder or verified JSON file.

```sh
python community.py setup --editor-dir "PATH/Ampero Editor"
python community.py setup --profile "PATH/device-profile.json"
```

## Generate a preset

```sh
python community.py doctor
python community.py generate --spec examples/clean.json --output generated/clean.prst
python community.py validate generated/clean.prst
```

You can now generate offline without the Editor. Import the result with Ampero Editor as described in the [README](README.md). For crunch or high gain, replace both occurrences of `clean` with `crunch` or `high-gain`.

## Optional controls

Run `python community.py capabilities` for the supported model and parameter list. For a custom template, first run `python community.py template-check "PATH/custom.prst"`, then `python community.py setup --template "PATH/custom.prst"`. Local overrides take priority. Move a custom template out of `resources/ampero-mini/` to restore the bundled default.
