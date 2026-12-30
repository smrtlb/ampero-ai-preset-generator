# Third-party notices

Unofficial, independent project, not endorsed, certified, supported or maintained by Hotone.

Copyright (c) 2026 Hotone Audio Co., Ltd. The technical JSON profile derives from
https://github.com/hotonelabs/AmperoMini revision
0bed647f6ffe73e432c6f9943b2d6a2b98285483 (V2.2).
It is excluded from MIT and governed by the complete unchanged
[Hotone license](LICENSES/Hotone-AmperoMini-LICENSE.txt).
This custom Source Available Non-Commercial License is not OSI-approved.
Covered materials must be distributed without a fee; use and modifications must
be non-commercial. Commercial exploitation, paid products/services and third-party
hardware require separate prior written authorization. Recipients receive rights
directly from Hotone; no sublicensing or broader rights are granted here.
No trademark or patent license is granted.

Identified transformation: independent extraction converts model IDs, names, menus,
parameter definitions, ranges, defaults, display conversions and sync tables into
readable technical JSON (317 positions, 1,619 controls, 64 sync relationships).
Inputs: MainMCU/Config/config.h, MainMCU/Audio/algorithm_id_map.{c,h},
MainMCU/Audio/*_parameters.c, effect_parameter_defaults.c, SyncTab.c,
algorithmParaNameConstData.c and technical string metadata from Tools/Bin/SysWavIR.bin.
No manufacturer source code, firmware binaries, XML, factory banks or audio/IR samples
are included. The JSON modification is supplied in readable source form; no compiled
binary of a Hotone modification is distributed. Original source is accessible at the
pinned upstream. Read its DISCLAIMER_EN.md at the same revision; LICENSE controls rights.

profiles/ampero-mini/template.prst is a separately approved owner-supplied device
export, not independently authored MIT code. It is not relicensed under MIT.
Approval to include this compatibility file does not establish general rights for
factory presets, other exports or commercial redistribution. Fresh construction
retains only its two opaque bytes and inactive tails.

Independent runtime and documentation remain MIT, Copyright (c) 2026 smrtlb.
The combined download is not offered with unrestricted commercial rights.
No additional bundled third-party software components were identified in the allowlist.
Python and AI hosts are obtained separately under their own terms.
Private correspondence is not included and conveys no public endorsement.
