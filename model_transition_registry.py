"""Trusted Stage 4 donor-transition data and integrity checks.

This is deliberately project-owned static data, not a user configuration or a
generic profile-driven model-switch mechanism.  It describes only retained
evidence and its lifecycle gate; mutation remains in ``patch_model``.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

import ampero


SLOT_ORDER = ("FX1", "FX2", "AMP", "NR", "CAB", "EQ", "FX3", "DLY", "RVB")
RECORD_OFFSET = 40
MODULES_OFFSET = 103
MODULE_SIZE = 33
PARAMETER_WORDS = 15
LIFECYCLE_STATUSES = frozenset((
    "RESEARCH_ONLY", "BINARY_CONFIRMED", "SOFTWARE_IMPLEMENTED",
    "SOFTWARE_REVIEWED", "HARDWARE_ACCEPTED", "DISABLED",
))
SEMANTIC_WRITE_POLICIES = frozenset((
    "SWITCH_ONLY", "DIRECT_CONFIRMED_WRITES", "PROFILE_SUPPORTED_WRITES",
    "NO_WRITES",
))
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class SourceStructuralClass:
    source_class_id: str
    model_chain: tuple[tuple[str, int, str], ...]
    all_enabled: bool
    sync_off_slots: tuple[str, ...]


@dataclass(frozen=True)
class Transition:
    transition_id: str
    lifecycle_status: str
    runtime_enabled: bool
    slot: str
    source_model_id: int
    source_model_name: str
    target_model_id: int
    target_model_name: str
    source_class_id: str
    donor_file_sha256: str
    donor_block_sha256: str
    target_active_prefix_length: int
    semantic_write_policy: str
    evidence_reference: str
    source_evidence_sha256: str


SOURCE_CLASSES = (
    SourceStructuralClass(
        "fullchain-room-v1",
        (("FX1", 0, "Comprosso"), ("FX2", 81, "Toucher"),
         ("AMP", 63, "Marshell 800"), ("NR", 0, "Smart Gate"),
         ("CAB", 9, "UK G12M 1x12"), ("EQ", 4, "Para EQ"),
         ("FX3", 1, "Grand Choruium"), ("DLY", 2, "Pure Eko"),
         ("RVB", 0, "Room")),
        True, ("FX3", "DLY"),
    ),
    SourceStructuralClass(
        "fullchain-hall-v1",
        (("FX1", 0, "Comprosso"), ("FX2", 81, "Toucher"),
         ("AMP", 63, "Marshell 800"), ("NR", 0, "Smart Gate"),
         ("CAB", 9, "UK G12M 1x12"), ("EQ", 4, "Para EQ"),
         ("FX3", 1, "Grand Choruium"), ("DLY", 2, "Pure Eko"),
         ("RVB", 1, "Hall")),
        True, ("FX3", "DLY"),
    ),
)

TRANSITIONS = (
    Transition(
        "rvb-room-to-hall-v1", "HARDWARE_ACCEPTED", True,
        "RVB", 0, "Room", 1, "Hall", "fullchain-room-v1",
        "fac18eaa2326d93518d78859424116be3e08e90c132b23d826eb0468d8bd3759",
        "392e009320db8d477982833d2a8e16bb34bc3147c293dc9d47c4b71a8da31c94",
        4, "SWITCH_ONLY",
        "fixtures/stage4/model-switch-rvb-room-hall/",
        "9c914c50d5aecc837653b50054151f892dfbbdc3da5cffbb8c8289c52d725068",
    ),
    Transition(
        "amp-marshell800-to-soloist100lead-v1", "HARDWARE_ACCEPTED", True,
        "AMP", 63, "Marshell 800", 104, "Soloist 100 Lead", "fullchain-hall-v1",
        "dbf9e7826d6b6e283bc82c3039823c09f951ba423246686b0a751d95d3fd065f",
        "25f7803bdc3907f763abcaac717880884543b06ff0a4fca951abb07bec5ee38a",
        6, "SWITCH_ONLY",
        "fixtures/stage4/model-switch-amp-marshell-soloist/",
        "cff9e7634902b62f9152a2ab090c15f444f84a82b75fb27ed19fba464df466b3",
    ),
    Transition(
        "amp-marshell800-to-emperorclean-v1", "HARDWARE_ACCEPTED", True,
        "AMP", 63, "Marshell 800", 5, "Emperor Clean", "fullchain-room-v1",
        "6cb7ef8b936a351601fefa667b2776621a247443ccb7b853daa6660625901109",
        "7ded2e03722a5c1809f27aba524554193125f8dd83ed35aa6ee97df66ac85005",
        6, "SWITCH_ONLY",
        "fixtures/stage3/model-switch-amp-marshell800-emperor-clean/",
        "aa552761f76fe628f836dfa5e55038d81d73ec8eeeaef736fd8a99e9ee935561",
    ),
    Transition(
        "amp-marshell800-to-voxy30hw-tb-v1", "HARDWARE_ACCEPTED", True,
        "AMP", 63, "Marshell 800", 49, "Voxy 30HW TB", "fullchain-room-v1",
        "3126ac1a9f85c0b010b5082c7fdb25afe2af48592769b963fb949764161bb416",
        "7dcfc2fdc557065027b0991d48da33257f2954d39494e699821748c4abd937f8",
        6, "SWITCH_ONLY",
        "fixtures/stage3/model-switch-amp-marshell800-voxy30hw-tb/",
        "aa552761f76fe628f836dfa5e55038d81d73ec8eeeaef736fd8a99e9ee935561",
    ),
)


def slot_region(slot: str, record_offset: int = RECORD_OFFSET) -> tuple[int, int, int]:
    """Return enabled offset and half-open model-ID-plus-15-word region."""
    try:
        index = SLOT_ORDER.index(slot)
    except ValueError as exc:
        raise ValueError("Unknown fixed-layout slot") from exc
    enabled = record_offset + MODULES_OFFSET + MODULE_SIZE * index
    return enabled, enabled + 1, enabled + MODULE_SIZE


def source_class_by_id(source_class_id: str,
                       source_classes: Iterable[SourceStructuralClass] = SOURCE_CLASSES) -> SourceStructuralClass:
    matches = [item for item in source_classes if item.source_class_id == source_class_id]
    if len(matches) != 1:
        raise ValueError("Invalid source structural class")
    return matches[0]


def _profile_prefix(schema, slot: str, model_id: int, name: str) -> int:
    matches = ampero.candidates(schema, slot, model_id)
    if len(matches) != 1 or matches[0]["name"] != name:
        raise ValueError("Registry profile model resolution mismatch")
    ids = [parameter["id"] for parameter in matches[0]["parameters"]]
    if ids != list(range(1, len(ids) + 1)):
        raise ValueError("Registry profile active-prefix mismatch")
    return len(ids)


def validate_registry(schema, transitions: Iterable[Transition] = TRANSITIONS,
                      source_classes: Iterable[SourceStructuralClass] = SOURCE_CLASSES) -> None:
    """Fail closed when trusted project registry data is malformed or inconsistent."""
    transitions = tuple(transitions)
    source_classes = tuple(source_classes)
    class_ids = [item.source_class_id for item in source_classes]
    if len(class_ids) != len(set(class_ids)):
        raise ValueError("Duplicate source structural class")
    for source_class in source_classes:
        if (len(source_class.model_chain) != len(SLOT_ORDER)
                or tuple(item[0] for item in source_class.model_chain) != SLOT_ORDER
                or source_class.all_enabled is not True
                or source_class.sync_off_slots != ("FX3", "DLY")):
            raise ValueError("Invalid source structural class")
        for slot, model_id, name in source_class.model_chain:
            if slot not in SLOT_ORDER or isinstance(model_id, bool) or not isinstance(model_id, int):
                raise ValueError("Invalid source structural class")
            _profile_prefix(schema, slot, model_id, name)
    transition_ids = [item.transition_id for item in transitions]
    if len(transition_ids) != len(set(transition_ids)):
        raise ValueError("Duplicate transition ID")
    executable_keys = set()
    for transition in transitions:
        if (transition.lifecycle_status not in LIFECYCLE_STATUSES
                or transition.semantic_write_policy not in SEMANTIC_WRITE_POLICIES
                or transition.slot not in SLOT_ORDER
                or not isinstance(transition.runtime_enabled, bool)
                or (transition.runtime_enabled
                    and transition.lifecycle_status != "HARDWARE_ACCEPTED")
                or isinstance(transition.source_model_id, bool)
                or not isinstance(transition.source_model_id, int)
                or isinstance(transition.target_model_id, bool)
                or not isinstance(transition.target_model_id, int)
                or not isinstance(transition.source_model_name, str)
                or not isinstance(transition.target_model_name, str)
                or not transition.source_model_name or not transition.target_model_name
                or not isinstance(transition.evidence_reference, str)
                or not transition.evidence_reference
                or not _SHA256.fullmatch(transition.donor_file_sha256)
                or not _SHA256.fullmatch(transition.donor_block_sha256)
                or not _SHA256.fullmatch(transition.source_evidence_sha256)
                or transition.target_active_prefix_length < 1):
            raise ValueError("Invalid transition registry entry")
        source_class = source_class_by_id(transition.source_class_id, source_classes)
        source_models = {slot: (model_id, name) for slot, model_id, name in source_class.model_chain}
        if source_models.get(transition.slot) != (transition.source_model_id, transition.source_model_name):
            raise ValueError("Transition source class mismatch")
        if _profile_prefix(schema, transition.slot, transition.target_model_id,
                           transition.target_model_name) != transition.target_active_prefix_length:
            raise ValueError("Transition target active-prefix mismatch")
        key = (transition.slot, transition.source_model_id, transition.target_model_id)
        if key in executable_keys:
            raise ValueError("Duplicate transition identity")
        executable_keys.add(key)


def resolve_transition(slot: str, source_model: dict, target_model: dict,
                       donor_sha256: str, donor_block_sha256: str,
                       transitions: Iterable[Transition] = TRANSITIONS) -> Transition:
    """Resolve exact legacy-v2 assertions to one trusted entry, never by ID alone."""
    if (not isinstance(slot, str)
            or not _valid_model_assertion(source_model)
            or not _valid_model_assertion(target_model)
            or not isinstance(donor_sha256, str)
            or not isinstance(donor_block_sha256, str)):
        raise ValueError("Invalid transition assertion")
    matches = [entry for entry in transitions if (
        entry.slot == slot
        and source_model == {"id": entry.source_model_id, "name": entry.source_model_name}
        and target_model == {"id": entry.target_model_id, "name": entry.target_model_name}
        and donor_sha256 == entry.donor_file_sha256
        and donor_block_sha256 == entry.donor_block_sha256
    )]
    if len(matches) != 1:
        raise ValueError("Unknown or ambiguous transition")
    return matches[0]


def _valid_model_assertion(value: object) -> bool:
    return (isinstance(value, dict)
            and set(value) == {"id", "name"}
            and isinstance(value["id"], int)
            and not isinstance(value["id"], bool)
            and isinstance(value["name"], str))


def runtime_executable(transition: Transition) -> bool:
    return (transition.lifecycle_status == "HARDWARE_ACCEPTED"
            and transition.runtime_enabled is True)
