# Troubleshooting

Follow [Quick Start](QUICK_START.md#manual-setup) to configure your local profile. Run `python community.py doctor` after setup. If verification fails, check the device and Editor version and select a compatible Editor folder or verified `device-profile.json`.

The Public Edition includes the approved template. If a custom template fails the inherited-region check, move the override out of resources/ampero-mini and run doctor again. Keep the bundled template intact.

For invalid tone specifications, compare the recipe with examples/clean.json and check the supported names and values with `python community.py capabilities`. Avoid editing binary files or expected hashes.
