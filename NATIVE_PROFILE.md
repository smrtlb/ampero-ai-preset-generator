# Native device profile specification

The format identifier is `ampero-device-profile-v2`. `profile_version` identifies
the device data revision independently of the format. This implementation accepts
Ampero Mini revision 1 and adapter policy `ampero-mini-v3-1` only. Other device
adapters may adopt the envelope later. Merely changing the device name does not
implement another device.

The envelope contains device identification, ordered physical slots, adapter policy,
source provenance, ordered models and integrity. Each model records its slot,
technical name, internal model ID and ordered parameter list. Empty catalog names
are retained for coverage and remain unavailable to Tone Spec generation.

Parameters record ID, name, original control order and control type. Stored ranges
contain min, max and default. Display ranges contain min, max and step. Null means
the source supplies no value. Representation contains value_type and nullable
frames. Menus are ordered arrays of technical names and optional source IDs.
Parameter arrays retain the parser's stable ID ordering. Duplicate IDs remain
separate entries with distinct source order. No map keyed solely by parameter ID
is used.

Conversion and physical word interpretation remain bound to the existing versioned
adapter policy. The profile preserves its required inputs instead of inventing new
conversion formulas. This includes duplicate IDs, Trem Jet's approved word mapping,
unresolved Flg Sync, Pure Eko Sync-dependent Time, enums, switch types and the Frames
flag used for inferred ranges. Unsupported controls stay unsupported. Encoding and
Tone Specification v3 are unchanged.

The native schema is generation-oriented. It excludes XML element trees, layout
coordinates, images, vendor descriptive prose and copyright text. Provenance records
the verified algorithm SHA-256, Editor version and original resource identifier.
The old provenance manifest is retained separately for legacy compatibility.
Description XML is not required for profile creation or runtime generation.
Source anomalies retain the known duplicate Step values and the parser's
keep-first ambiguity policy, without the original XML tag or image reference.

Canonical output is UTF-8, sorted object keys, two-space indentation and one final
LF. Array ordering is significant. Integrity is SHA-256 of canonical model data.
This adapter pins that technical projection independently, so changing data and
recomputing its self-declared checksum cannot authorize an incompatible profile.
Envelope values, slots, policy, source provenance and projection are validated.
Duplicate JSON object keys and non-finite numbers are rejected. This is local
compatibility validation, not a publisher signature or authorization grant.

New community-maintained data revisions require explicit adapter review and an
updated technical identity plus tests. The format has room for further devices,
but currently unrecognized versions, fields and devices fail closed.

Public Edition setup saves the profile under resources/ampero-mini and uses the
included template. Developers can also run `python community.py build-profile --algorithm PATH`.
Only the verified algorithm_50.xml is needed. No XML is read during generation.
Keep locally derived profiles out of Git.
