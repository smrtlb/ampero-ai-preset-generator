# Devices and limitations

The implementation targets Hotone Ampero Mini MP-50 with native profile revision 1 built from a compatible Ampero Editor 1.6.0 installation. Runtime loads JSON directly. Other devices, firmware combinations and resource versions are unverified.

Tone Spec v3 generation uses a 510-byte single-record layout and nine slots. The 317-model catalog does not establish hardware testing of every control. Capabilities report the implemented subset. Unsupported explicit controls are rejected. Review warnings for unresolved controls.

Opaque, sentinel and tail bytes remain preserved. Local templates use the neutral-inherited-v1 fingerprint over every potentially retained byte. Only fields proven overwritten for all successful plans are omitted. Passing templates produce byte-identical PRST output for identical semantic plans, independent of their whole-file hashes. This is a software equivalence result under the verified profile and encoder. It does not establish hardware acceptance of every output.

The Public Edition includes the approved template. Optional replacement exports must match this class and all source validators. Run template-check with the native profile available.

Legacy patch helpers and static transition metadata remain as import dependencies. Historical donor assets are absent. Advanced donor workflows are unsupported here. Use community.py as the supported entry point.

Windows software tests are used during preparation. Native Linux/macOS runtime and installation discovery need verification. No new hardware validation was performed.
