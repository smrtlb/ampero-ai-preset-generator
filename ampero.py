"""Lossless, template-based Ampero Mini PRST reader/writer. Python 3.10+, stdlib only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

SLOTS = ('FX1', 'FX2', 'AMP', 'NR', 'CAB', 'EQ', 'FX3', 'DLY', 'RVB')
UNUSED = (0x4800, 0x7000)
ROOT = Path(__file__).parent
PROFILES = ROOT / 'profiles'
# Record-relative offsets proven by Task 3-06-001 controlled exports.
PATCH_VOLUME_OFFSET = 11
PATCH_TEMPO_OFFSET = 400
PATCH_POSITION_OFFSET = 438
# Volume and tempo have confirmed direct one-byte storage. The profile does
# not declare their UI endpoints, so evidence samples are not a runtime allowlist.
PATCH_VOLUME_VALUES = frozenset(range(256))
PATCH_TEMPO_VALUES = frozenset(range(256))
PATCH_POSITION_VALUES = {'post': 0, 'pre': 1}
# Record-relative start of the nine hardware-confirmed little-endian position
# words, indexed by the fixed physical module order in SLOTS.
SIGNAL_CHAIN_ORDER_OFFSET = 418
SIGNAL_CHAIN_ORDER_ENTRY_WIDTH = 2
SIGNAL_CHAIN_ORDER_SIZE = len(SLOTS) * SIGNAL_CHAIN_ORDER_ENTRY_WIDTH
# Record-relative enabled-state bytes confirmed by the Task 3-10-001
# controlled all-on / FX3-off / all-off / all-on sequence. Physical module
# records and logical signal-chain entries remain present regardless of state.
MODULE_ENABLED_OFFSETS = {
    'FX1': 103,
    'FX2': 136,
    'AMP': 169,
    'NR': 202,
    'CAB': 235,
    'EQ': 268,
    'FX3': 301,
    'DLY': 334,
    'RVB': 367,
}
MODULE_ENABLED_VALUES = {False: 0, True: 1}
# Performance-control records confirmed by the Task 3-11-001 controlled
# exports.  All offsets are relative to the MRAP record at file offset 40.
CTRL_TARGET_OFFSET = 34
CTRL_TARGET_BITS = {'CTRL1': 1, 'CTRL2': 2, 'CTRL3': 4}
QUICK_ACCESS_OFFSET = 404
QUICK_ACCESS_COUNT = 3
QUICK_ACCESS_STRIDE = 4
QUICK_ACCESS_SLOT_CODES = {slot: index + 3 for index, slot in enumerate(SLOTS)}
EXPRESSION_TARGET_OFFSET = 75
EXPRESSION_TARGET_COUNT = 4
EXPRESSION_TARGET_STRIDE = 7
EXPRESSION_SLOT_CODES = {slot: index + 1 for index, slot in enumerate(SLOTS)}
EXPRESSION_CURVE_VALUES = {'Line': 0, 'Exp': 1}
EXPRESSION_VOLUME_OFFSET = 437
EXPRESSION_VOLUME_VALUES = {False: 1, True: 0}


class PatchMetadataError(ValueError):
    """Patch-level metadata input is outside the representable Mini boundary."""


class SignalChainOrderError(ValueError):
    """Signal-chain order input or stored metadata is invalid."""


class ModuleEnabledStateError(ValueError):
    """Module enabled-state input or stored metadata is invalid."""


class PerformanceControlError(ValueError):
    """Performance-control input or stored metadata is invalid."""

def u16(b, offset):
    return struct.unpack_from('<H', b, offset)[0]

def u32(b, offset):
    return struct.unpack_from('<I', b, offset)[0]

def checksum(b):
    """Sum all bytes before the two trailer nibbles, modulo 256."""
    value = sum(b[:-2]) & 255
    return bytes((value >> 4, value & 15))

def number(value):
    if value is None:
        return None
    x = float(value)
    return int(x) if x.is_integer() else x

def load_schema(path, description=None):
    text = Path(path).read_text(encoding='utf-8-sig')
    warnings = []
    # Only tolerate the known duplicate Step; never silently recover arbitrary XML.
    def clean_tag(match):
        seen = {}
        def clean_attr(a):
            key, value = a.group(1), a.group(2)
            if key in seen:
                if key != 'Step' or (seen[key], value) != ('1', '10'):
                    raise ValueError('Unsupported duplicate XML attribute: ' + key)
                warnings.append({'kind': 'duplicate_attribute', 'attribute': key,
                                 'values': [seen[key], value], 'policy': 'keep_first; ambiguous',
                                 'tag': match.group()})
                return ''
            seen[key] = value
            return a.group()
        return re.sub(r'(\w+)\s*=\s*"([^"]*)"', clean_attr, match.group())
    root = ET.fromstring(re.sub(r'<[^!?/][^>]*>', clean_tag, text))
    descriptions = {}
    if description:
        for cat in ET.parse(description).findall('.//Catalog'):
            for alg in cat.findall('Algorithm'):
                descriptions[(cat.get('Name'), alg.get('Name'))] = dict(alg.attrib)
    plugin = root.find('./Base/Plugin')
    version = root.find('./Base/Version')
    metadata = {
        'plugin_description': plugin.get('Description') if plugin is not None else None,
        'plugin_version': version.get('Plugin') if version is not None else None,
        'configuration_version': version.get('Configuration') if version is not None else None,
    }
    models = []
    for cat in root.findall('.//Catalog'):
        for alg in cat.findall('Algorithm'):
            attrs = dict(alg.attrib)
            model = {'slot': cat.get('Name'), 'name': alg.get('Name'),
                     'internal_model_id': int(alg.get('BaseIndex')) + int(alg.get('ChildIndex')),
                     'base_index': int(alg.get('BaseIndex')), 'child_index': int(alg.get('ChildIndex')),
                     'index': int(alg.get('Index')), 'attributes': attrs, 'parameters': []}
            model['description'] = descriptions.get((model['slot'], model['name']))
            for source_order, control in enumerate(alg):
                if control.get('ID') is None:
                    continue
                a = dict(control.attrib)
                param = {'id': int(a['ID']), 'name': a.get('Name'), 'type': control.tag,
                         'source_order': source_order,
                         'default': number(a.get('DefaultValue')),
                         'min': number(a.get('Min')), 'max': number(a.get('Max')),
                         'display_min': number(a.get('DisplayMin')),
                         'display_max': number(a.get('DisplayMax')),
                         'value_type': a.get('valueType'), 'step': number(a.get('Step')),
                         'menu': [dict(m.attrib) for m in control.findall('Menu')],
                         'attributes': a}
                model['parameters'].append(param)
            model['parameters'].sort(key=lambda p: p['id'])
            models.append(model)
    grouped = {}
    for m in models:
        key = (m['slot'], m['internal_model_id'])
        grouped.setdefault(key, []).append(m['name'])
        ids = [p['id'] for p in m['parameters']]
        if len(ids) != len(set(ids)):
            warnings.append({'kind': 'duplicate_parameter_id', 'slot': m['slot'], 'name': m['name']})
    for (slot, mid), names in grouped.items():
        if len(names) > 1:
            warnings.append({'kind': 'duplicate_model_id', 'slot': slot, 'id': mid, 'names': names})
    return {'format': 'ampero-schema-v1', 'source_sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            'metadata': metadata,
            'warnings': warnings, 'models': models}

def load_device_profile(name):
    if not name or Path(name).name != name:
        raise ValueError('Invalid device profile name')
    native_path = os.environ.get('AMPERO_NATIVE_PROFILE')
    if native_path:
        if name != 'ampero-mini':
            raise ValueError('Native adapter currently supports ampero-mini only')
        import native_profile
        return native_profile.schema(native_profile.load(Path(native_path)))
    manifest_path = PROFILES / name / 'profile.json'
    resource_root = os.environ.get('AMPERO_RESOURCE_DIR')
    profile_dir = Path(resource_root) if resource_root and name == 'ampero-mini' else PROFILES / name
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('format') != 'ampero-device-profile-v1' or manifest.get('id') != name:
        raise ValueError('Invalid device profile manifest')
    paths = {}
    for key in ('algorithm', 'description_en'):
        entry = manifest.get(key, {})
        path = profile_dir / entry.get('path', '')
        if path.resolve().parent != profile_dir.resolve():
            raise ValueError('Device profile resource must be inside its profile directory')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry.get('sha256'):
            raise ValueError(f'Device profile {key} hash mismatch')
        paths[key] = path
    schema = load_schema(paths['algorithm'], paths['description_en'])
    schema['device_profile'] = manifest
    return schema

def candidates(schema, slot, mid):
    return [m for m in schema['models'] if m['slot'] == slot and m['internal_model_id'] == mid]

def conversion(model, p, stored):
    """Never present endpoint interpolation as device-confirmed display data."""
    confirmed = (model['slot'] == 'FX1' and model['internal_model_id'] == 0
                 and model['name'] == 'Comprosso' and p['id'] in (1, 2))
    if stored in UNUSED:
        return {'status': 'unused', 'displayed': None}
    if confirmed:
        return {'status': 'confirmed_controlled_exports', 'displayed': stored, 'formula': 'displayed = stored'}
    if (model['name'] == 'Harmony' and p['name'] == 'Hi Pitch' and p['id'] == 1
            and 0 <= stored <= 24):
        return {'status': ('confirmed_controlled_exports' if model['slot'] == 'FX1'
                           else 'profile_derived'),
                'displayed': stored, 'unit': 'semitones',
                'formula': 'displayed = stored', 'inverse_formula': 'stored = displayed',
                'note': ('Directly confirmed for FX1 Harmony Hi Pitch'
                         if model['slot'] == 'FX1'
                         else 'Applied from the identical controlled FX1 profile family')}
    if p['type'] == 'Combox':
        label = p['menu'][stored].get('Name') if 0 <= stored < len(p['menu']) else None
        return {'status': 'xml_inferred', 'displayed': label, 'formula': 'menu[stored] (zero-based)'}
    if p['type'] == 'Switch':
        return {'status': 'xml_inferred', 'displayed': bool(stored) if stored in (0, 1) else None,
                'formula': '0=off, 1=on'}
    vt = p['value_type']
    if (vt == '2' and model['slot'] == 'FX1' and model['internal_model_id'] == 39
            and model['name'] == 'Harmony' and p['id'] == 2
            and 0 <= stored <= 24):
        return {'status': 'confirmed_controlled_exports_read_only',
                'displayed': -stored,
                'formula': 'displayed = -stored',
                'inverse_formula': 'stored = -displayed',
                'note': 'Directly confirmed for FX1 Harmony Low Pitch only; displayed editing remains intentionally disabled'}
    if (vt == '3' and model['slot'] == 'EQ' and model['internal_model_id'] == 4
            and model['name'] == 'Para EQ' and p['id'] in (2, 5, 8, 11)
            and 0 <= stored <= 99):
        return {'status': 'confirmed_controlled_exports_read_only',
                'displayed': round((stored + 1) / 10, 1),
                'formula': 'displayed = (stored + 1) / 10',
                'inverse_formula': 'stored = displayed * 10 - 1',
                'note': 'Confirmed for stored 0..99; displayed editing remains intentionally disabled'}
    if (vt == '4' and model['slot'] == 'CAB' and model['internal_model_id'] == 9
            and model['name'] == 'UK G12M 1x12' and p['id'] == 6
            and 0 <= stored <= 1981):
        if stored == 0:
            return {'status': 'confirmed_controlled_exports_read_only',
                    'displayed': 'Off',
                    'formula': 'stored 0 = Off',
                    'note': 'Directly confirmed for CAB/9 UK G12M 1x12 Low Cut only; displayed editing remains intentionally disabled'}
        return {'status': 'confirmed_controlled_exports_read_only',
                'displayed': stored + 19,
                'unit': 'Hz',
                'formula': 'displayed_hz = stored + 19',
                'inverse_formula': 'stored = displayed_hz - 19',
                'note': 'Directly confirmed for CAB/9 UK G12M 1x12 Low Cut only; displayed editing remains intentionally disabled'}
    if (vt == '5' and model['slot'] == 'CAB'
            and p['name'] == 'Hi Cut' and p['id'] == 7 and 0 <= stored <= 1801):
        status = ('confirmed_controlled_exports' if model['internal_model_id'] in (0, 9, 25)
                  else 'profile_derived')
        if stored == 1801:
            return {'status': status, 'displayed': 'Off', 'formula': 'stored 1801 = Off',
                    'note': 'Directly confirmed on CAB/0 and CAB/25'}
        return {'status': status, 'displayed': 2000 + 10 * stored, 'unit': 'Hz',
                'formula': 'displayed_hz = 2000 + 10 * stored',
                'inverse_formula': 'stored = (displayed_hz - 2000) / 10',
                'note': 'Directly confirmed on CAB/0, CAB/9, and CAB/25; matching rows are profile-derived'}
    if vt == '4' and stored == 0:
        return {'status': 'unknown', 'displayed': None,
                'hypothesis': 'Likely off; nonzero values likely display as stored + 19 Hz'}
    if vt in ('2', '5'):
        return {'status': 'unknown', 'displayed': None,
                'hypothesis': ('Likely displayed = -stored semitones (0..-24); bank samples previously attributed to this control are layout-conflicted and are not valid conversion evidence' if vt == '2'
                               else 'Likely 2000 + 10*stored Hz for 0..1800 and 1801=off; inferred from the 1802-state range and anomalous Step=1/10, not device-confirmed')}
    lo, hi = p['min'], p['max']
    dl, dh = p['display_min'], p['display_max']
    if None not in (lo, hi, dl, dh) and hi != lo:
        value = dl + (stored - lo) * (dh - dl) / (hi - lo)
        return {'status': 'xml_inferred', 'displayed': round(value, 8),
                'formula': f'{dl} + (stored - {lo}) * ({dh} - {dl}) / ({hi} - {lo})',
                'note': 'Endpoint interpolation only; special endpoint labels unverified' if vt == '4' else 'Needs controlled display/export pair'}
    if vt is None and dl == 0 and dh == 100:
        return {'status': 'xml_inferred', 'displayed': stored, 'formula': 'displayed = stored'}
    return {'status': 'unknown', 'displayed': None}

def layout(b, verify=True):
    if len(b) < 43 or b[:4] != b'TSRP':
        raise ValueError('Not a supported TSRP file')
    if u32(b, 4) != len(b) - 11:
        raise ValueError('Unexpected TSRP length')
    if b[-3] != 4 or any(x > 15 for x in b[-2:]):
        raise ValueError('Invalid trailer marker/nibbles')
    if verify and b[-2:] != checksum(b):
        raise ValueError('Checksum mismatch')
    count = u16(b, 14)
    if count < 1 or 32 + count * 8 > len(b) - 3:
        raise ValueError('Invalid record count/table')
    records, expected = [], 32 + count * 8
    for i in range(count):
        offset, size = struct.unpack_from('<II', b, 32 + i * 8)
        if offset != expected or size != 467 or offset + size > len(b) - 3:
            raise ValueError('Unsupported record offset/size')
        if b[offset:offset+4] != b'MRAP' or u32(b, offset+4) != size-8:
            raise ValueError('Invalid MRAP header')
        records.append((offset, size))
        expected += size
    if expected != len(b) - 3:
        raise ValueError('Unexpected bytes after records')
    return records


def _patch_metadata_at(b, offset):
    position = {value: name for name, value in PATCH_POSITION_VALUES.items()}.get(
        b[offset + PATCH_POSITION_OFFSET])
    return {'patch_volume': b[offset + PATCH_VOLUME_OFFSET],
            'patch_tempo': b[offset + PATCH_TEMPO_OFFSET],
            'patch_position': position}


def read_patch_metadata(b, preset_index=0):
    """Read named patch-level metadata from one structurally valid PRST record.

    Volume and tempo are direct one-byte values. ``patch_position`` is ``post``
    or ``pre`` when the stored byte is within the hardware-confirmed enum;
    otherwise it is ``None`` rather than an inferred label.
    """
    records = layout(b)
    if not isinstance(preset_index, int) or not 0 <= preset_index < len(records):
        raise PatchMetadataError('Preset index out of bounds')
    return _patch_metadata_at(b, records[preset_index][0])


def _signal_chain_positions_at(b, offset):
    start = offset + SIGNAL_CHAIN_ORDER_OFFSET
    return tuple(u16(b, start + index * SIGNAL_CHAIN_ORDER_ENTRY_WIDTH)
                 for index in range(len(SLOTS)))


def _signal_chain_order_at(b, offset):
    positions = _signal_chain_positions_at(b, offset)
    expected = set(range(len(SLOTS)))
    actual = set(positions)
    if len(actual) != len(positions) or actual != expected:
        duplicates = sorted({value for value in positions if positions.count(value) > 1})
        missing = sorted(expected - actual)
        outside = sorted(actual - expected)
        details = []
        if duplicates:
            details.append('duplicate positions ' + ', '.join(map(str, duplicates)))
        if missing:
            details.append('missing positions ' + ', '.join(map(str, missing)))
        if outside:
            details.append('out-of-range positions ' + ', '.join(map(str, outside)))
        raise SignalChainOrderError(
            'Invalid signal-chain order table: ' + '; '.join(details))
    return [slot for _, slot in sorted(zip(positions, SLOTS))]


def read_signal_chain_order(b, preset_index=0):
    """Read semantic signal order from one structurally valid PRST record."""
    try:
        records = layout(b)
    except (ValueError, struct.error) as exc:
        raise SignalChainOrderError('Source PRST is invalid') from exc
    if not isinstance(preset_index, int) or not 0 <= preset_index < len(records):
        raise SignalChainOrderError('Preset index out of bounds')
    return _signal_chain_order_at(b, records[preset_index][0])


def _module_enabled_states_at(b, offset):
    states = {}
    for slot in SLOTS:
        raw = b[offset + MODULE_ENABLED_OFFSETS[slot]]
        if raw not in (0, 1):
            raise ModuleEnabledStateError(
                f'Invalid stored enabled state for {slot}: {raw}')
        states[slot] = bool(raw)
    return states


def read_module_enabled_states(b, preset_index=0):
    """Read semantic boolean enabled states for all nine physical slots."""
    try:
        records = layout(b)
    except (ValueError, struct.error) as exc:
        raise ModuleEnabledStateError('Source PRST is invalid') from exc
    if not isinstance(preset_index, int) or not 0 <= preset_index < len(records):
        raise ModuleEnabledStateError('Preset index out of bounds')
    return _module_enabled_states_at(b, records[preset_index][0])


def mutate_module_enabled_states(b, enabled_states, preset_index=0):
    """Write requested boolean module states without changing module records.

    The mapping may contain any subset of the nine canonical slots. Only the
    requested enabled bytes and checksum trailer are authorized to change.
    """
    if not isinstance(b, (bytes, bytearray, memoryview)):
        raise ModuleEnabledStateError('Source must be bytes-like')
    source = bytes(b)
    try:
        records = layout(source)
    except (ValueError, struct.error) as exc:
        raise ModuleEnabledStateError('Source PRST is invalid') from exc
    if len(source) != 510 or records != [(40, 467)] or preset_index != 0:
        raise ModuleEnabledStateError(
            'Only one-record 510-byte PRST input is supported')
    if not isinstance(enabled_states, dict):
        raise ModuleEnabledStateError('Enabled states must be a slot mapping')
    unknown = [slot for slot in enabled_states if slot not in SLOTS]
    if unknown:
        raise ModuleEnabledStateError(
            'Unknown module slot(s): ' + ', '.join(map(str, unknown)))
    invalid = [slot for slot, state in enabled_states.items()
               if not isinstance(state, bool)]
    if invalid:
        raise ModuleEnabledStateError(
            'Module enabled states must be booleans: ' + ', '.join(invalid))

    record_offset, _ = records[0]
    # Reject malformed stored state rather than implicitly normalizing it.
    _module_enabled_states_at(source, record_offset)
    output = bytearray(source)
    intended = set()
    for slot, state in enabled_states.items():
        absolute = record_offset + MODULE_ENABLED_OFFSETS[slot]
        output[absolute] = MODULE_ENABLED_VALUES[state]
        intended.add(absolute)
    output[-2:] = checksum(output)
    result = bytes(output)
    changed = {index for index, (before, after) in enumerate(zip(source, result))
               if before != after}
    if not changed <= intended | {len(source) - 2, len(source) - 1}:
        raise ModuleEnabledStateError(
            'Module enabled-state mutation changed an unauthorized byte')
    if result[-2:] != checksum(result):
        raise ModuleEnabledStateError('Module enabled-state checksum failure')
    return result


def _validate_requested_signal_chain_order(value):
    if not isinstance(value, (list, tuple)):
        raise SignalChainOrderError('Signal-chain order must be a slot sequence')
    order = tuple(value)
    if len(order) != len(SLOTS):
        raise SignalChainOrderError('Signal-chain order must contain exactly nine slots')
    unknown = [slot for slot in order if not isinstance(slot, str) or slot not in SLOTS]
    if unknown:
        raise SignalChainOrderError(
            'Unknown signal-chain slot(s): ' + ', '.join(map(str, unknown)))
    duplicates = sorted({slot for slot in order if order.count(slot) > 1})
    if duplicates:
        raise SignalChainOrderError(
            'Duplicate signal-chain slot(s): ' + ', '.join(duplicates))
    missing = [slot for slot in SLOTS if slot not in order]
    if missing:
        raise SignalChainOrderError(
            'Missing signal-chain slot(s): ' + ', '.join(missing))
    return order


def mutate_signal_chain_order(b, signal_chain_order, preset_index=0):
    """Deterministically write a complete logical order for one Mini preset.

    The physical module blocks remain fixed. Only the nine confirmed position
    words and checksum trailer may change. Hardware acceptance covers one
    generalized synthetic permutation, not every possible permutation.
    """
    if not isinstance(b, (bytes, bytearray, memoryview)):
        raise SignalChainOrderError('Source must be bytes-like')
    source = bytes(b)
    try:
        records = layout(source)
    except (ValueError, struct.error) as exc:
        raise SignalChainOrderError('Source PRST is invalid') from exc
    if len(source) != 510 or records != [(40, 467)] or preset_index != 0:
        raise SignalChainOrderError('Only one-record 510-byte PRST input is supported')
    record_offset, _ = records[0]
    # Never repair or normalize malformed source metadata implicitly.
    _signal_chain_order_at(source, record_offset)
    requested = _validate_requested_signal_chain_order(signal_chain_order)
    position_by_slot = {slot: position for position, slot in enumerate(requested)}

    output = bytearray(source)
    table_start = record_offset + SIGNAL_CHAIN_ORDER_OFFSET
    for physical_index, slot in enumerate(SLOTS):
        struct.pack_into('<H', output,
                         table_start + physical_index * SIGNAL_CHAIN_ORDER_ENTRY_WIDTH,
                         position_by_slot[slot])
    output[-2:] = checksum(output)
    result = bytes(output)
    allowed = (set(range(table_start, table_start + SIGNAL_CHAIN_ORDER_SIZE)) |
               {len(source) - 2, len(source) - 1})
    changed = {index for index, (before, after) in enumerate(zip(source, result))
               if before != after}
    if not changed <= allowed:
        raise SignalChainOrderError('Signal-chain mutation changed an unauthorized byte')
    if result[-2:] != checksum(result):
        raise SignalChainOrderError('Signal-chain mutation checksum failure')
    return result


def mutate_patch_metadata(b, *, patch_volume=None, patch_tempo=None,
                          patch_position=None, preset_index=0):
    """Deterministically mutate direct one-byte metadata for one Mini PRST.

    Controlled exports confirm the byte locations and direct representation.
    The profile supplies no narrower Volume/Tempo UI domain, so all unsigned
    byte values are accepted.
    """
    if not isinstance(b, (bytes, bytearray, memoryview)):
        raise PatchMetadataError('Source must be bytes-like')
    source = bytes(b)
    try:
        records = layout(source)
    except (ValueError, struct.error) as exc:
        raise PatchMetadataError('Source PRST is invalid') from exc
    if (len(source) != 510 or records != [(40, 467)] or preset_index != 0):
        raise PatchMetadataError('Only one-record 510-byte PRST input is supported')
    record_offset, _ = records[0]
    if (patch_volume is not None and (isinstance(patch_volume, bool)
            or not isinstance(patch_volume, int) or patch_volume not in PATCH_VOLUME_VALUES)):
        raise PatchMetadataError('Patch Volume is outside the one-byte domain')
    if (patch_tempo is not None and (isinstance(patch_tempo, bool)
            or not isinstance(patch_tempo, int) or patch_tempo not in PATCH_TEMPO_VALUES)):
        raise PatchMetadataError('Patch Tempo is outside the one-byte domain')
    if patch_position is not None and patch_position not in PATCH_POSITION_VALUES:
        raise PatchMetadataError('Patch Position must be pre or post')

    output = bytearray(source)
    intended = set()
    if patch_volume is not None:
        output[record_offset + PATCH_VOLUME_OFFSET] = patch_volume
        intended.add(record_offset + PATCH_VOLUME_OFFSET)
    if patch_tempo is not None:
        output[record_offset + PATCH_TEMPO_OFFSET] = patch_tempo
        intended.add(record_offset + PATCH_TEMPO_OFFSET)
    if patch_position is not None:
        output[record_offset + PATCH_POSITION_OFFSET] = PATCH_POSITION_VALUES[patch_position]
        intended.add(record_offset + PATCH_POSITION_OFFSET)
    output[-2:] = checksum(output)
    result = bytes(output)
    changed = {index for index, (before, after) in enumerate(zip(source, result))
               if before != after}
    if not changed <= intended | {len(source) - 2, len(source) - 1}:
        raise PatchMetadataError('Metadata mutation changed an unauthorized byte')
    if result[-2:] != checksum(result):
        raise PatchMetadataError('Metadata mutation checksum failure')
    return result


def _assignment_identity(schema, slot, model_name, parameter_name):
    if not isinstance(slot, str) or slot not in SLOTS:
        raise PerformanceControlError('Unknown performance-control slot')
    models = [model for model in schema.get('models', ())
              if model.get('slot') == slot and model.get('name') == model_name]
    if len(models) != 1:
        raise PerformanceControlError(f'Unknown or ambiguous model for {slot}')
    model = models[0]
    if len(candidates(schema, slot, model['internal_model_id'])) != 1:
        raise PerformanceControlError(
            f'Model has no unique assignment identity: {model_name}')
    parameters = [parameter for parameter in model['parameters']
                  if parameter.get('name') == parameter_name]
    if len(parameters) != 1:
        raise PerformanceControlError(
            f'Unknown or ambiguous parameter for {slot} / {model_name}')
    parameter = parameters[0]
    if sum(item['id'] == parameter['id'] for item in model['parameters']) != 1:
        raise PerformanceControlError(
            f'Parameter has no unique assignment identity: {parameter_name}')
    if not 1 <= parameter['id'] <= 256:
        raise PerformanceControlError('Parameter assignment identity is out of range')
    return model, parameter


def _decode_assignment(schema, slot_code, model_id, parameter_index,
                       slot_codes, label):
    slot = {value: name for name, value in slot_codes.items()}.get(slot_code)
    if slot is None:
        raise PerformanceControlError(f'Invalid stored {label} slot selector')
    models = candidates(schema, slot, model_id)
    if len(models) != 1:
        raise PerformanceControlError(f'Invalid stored {label} model identity')
    parameter_id = parameter_index + 1
    parameters = [parameter for parameter in models[0]['parameters']
                  if parameter['id'] == parameter_id]
    if len(parameters) != 1:
        raise PerformanceControlError(f'Invalid stored {label} parameter identity')
    return {'slot': slot, 'model': models[0]['name'],
            'parameter': parameters[0]['name']}


def _performance_controls_at(b, offset, schema):
    quick_access = []
    for index in range(QUICK_ACCESS_COUNT):
        start = offset + QUICK_ACCESS_OFFSET + index * QUICK_ACCESS_STRIDE
        assignment = _decode_assignment(
            schema, b[start], u16(b, start + 1), b[start + 3],
            QUICK_ACCESS_SLOT_CODES, 'Quick Access')
        quick_access.append({'knob': index + 1, **assignment})

    ctrl = {name: [] for name in CTRL_TARGET_BITS}
    for slot_index, slot in enumerate(SLOTS):
        mask = b[offset + CTRL_TARGET_OFFSET + slot_index]
        if mask & ~sum(CTRL_TARGET_BITS.values()):
            raise PerformanceControlError(f'Invalid stored CTRL mask for {slot}')
        for name, bit in CTRL_TARGET_BITS.items():
            if mask & bit:
                ctrl[name].append(slot)

    expression_targets = []
    for index in range(EXPRESSION_TARGET_COUNT):
        start = offset + EXPRESSION_TARGET_OFFSET + index * EXPRESSION_TARGET_STRIDE
        slot_code, model_id, parameter_index = b[start], u16(b, start + 1), b[start + 3]
        minimum, maximum, curve_raw = b[start + 4], b[start + 5], b[start + 6]
        if not 0 <= minimum <= maximum <= 100:
            raise PerformanceControlError('Invalid stored expression range')
        curve = {value: name for name, value in EXPRESSION_CURVE_VALUES.items()}.get(curve_raw)
        if curve is None:
            raise PerformanceControlError('Invalid stored expression curve')
        if slot_code == 0:
            if (model_id, parameter_index, minimum, maximum, curve_raw) != (1, 0, 0, 100, 0):
                raise PerformanceControlError('Invalid stored expression OFF record')
            continue
        assignment = _decode_assignment(
            schema, slot_code, model_id, parameter_index,
            EXPRESSION_SLOT_CODES, 'expression')
        expression_targets.append({'target': index + 1, **assignment,
                                   'min': minimum, 'max': maximum, 'curve': curve})
    volume_raw = b[offset + EXPRESSION_VOLUME_OFFSET]
    volume = {value: state for state, value in EXPRESSION_VOLUME_VALUES.items()}.get(volume_raw)
    if volume is None:
        raise PerformanceControlError('Invalid stored expression Volume state')
    return {'quick_access': quick_access, 'ctrl': ctrl,
            'expression': {'targets': expression_targets,
                           'volume_enabled': volume}}


def read_performance_controls(b, schema, preset_index=0):
    """Read confirmed Quick Access, CTRL, and EXP assignments semantically."""
    try:
        records = layout(b)
    except (ValueError, struct.error) as exc:
        raise PerformanceControlError('Source PRST is invalid') from exc
    if not isinstance(preset_index, int) or not 0 <= preset_index < len(records):
        raise PerformanceControlError('Preset index out of bounds')
    return _performance_controls_at(b, records[preset_index][0], schema)


def _validate_performance_controls(value, schema):
    if not isinstance(value, dict) or set(value) != {'quick_access', 'ctrl', 'expression'}:
        raise PerformanceControlError('Invalid performance_controls fields')
    quick = value['quick_access']
    if not isinstance(quick, list) or len(quick) != QUICK_ACCESS_COUNT:
        raise PerformanceControlError('Quick Access must configure all three knobs')
    quick_result = []
    seen_knobs = set()
    for item in quick:
        if (not isinstance(item, dict)
                or set(item) != {'knob', 'slot', 'model', 'parameter'}):
            raise PerformanceControlError('Invalid Quick Access assignment')
        knob = item['knob']
        if isinstance(knob, bool) or not isinstance(knob, int) or not 1 <= knob <= 3 or knob in seen_knobs:
            raise PerformanceControlError('Invalid or duplicate Quick Access knob')
        model, parameter = _assignment_identity(
            schema, item['slot'], item['model'], item['parameter'])
        seen_knobs.add(knob)
        quick_result.append((knob, item['slot'], model, parameter))

    ctrl = value['ctrl']
    if not isinstance(ctrl, dict) or set(ctrl) != set(CTRL_TARGET_BITS):
        raise PerformanceControlError('CTRL must contain CTRL1, CTRL2, and CTRL3')
    ctrl_result = {}
    for name in CTRL_TARGET_BITS:
        slots = ctrl[name]
        if (not isinstance(slots, list) or any(not isinstance(slot, str) or slot not in SLOTS
                                                for slot in slots)
                or len(slots) != len(set(slots))):
            raise PerformanceControlError(f'Invalid target list for {name}')
        ctrl_result[name] = list(slots)

    expression = value['expression']
    if (not isinstance(expression, dict)
            or set(expression) != {'targets', 'volume_enabled'}
            or not isinstance(expression['volume_enabled'], bool)
            or not isinstance(expression['targets'], list)
            or len(expression['targets']) > EXPRESSION_TARGET_COUNT):
        raise PerformanceControlError('Invalid expression controls')
    targets = []
    seen_targets = set()
    for item in expression['targets']:
        if (not isinstance(item, dict)
                or set(item) != {'target', 'slot', 'model', 'parameter', 'min', 'max', 'curve'}):
            raise PerformanceControlError('Invalid expression target')
        target, minimum, maximum = item['target'], item['min'], item['max']
        if (isinstance(target, bool) or not isinstance(target, int)
                or not 1 <= target <= 4 or target in seen_targets):
            raise PerformanceControlError('Invalid or duplicate expression target number')
        if (isinstance(minimum, bool) or not isinstance(minimum, int)
                or isinstance(maximum, bool) or not isinstance(maximum, int)
                or not 0 <= minimum <= maximum <= 100):
            raise PerformanceControlError('Expression range must satisfy 0 <= min <= max <= 100')
        if item['curve'] not in EXPRESSION_CURVE_VALUES:
            raise PerformanceControlError('Unsupported expression curve')
        model, parameter = _assignment_identity(
            schema, item['slot'], item['model'], item['parameter'])
        seen_targets.add(target)
        targets.append((target, item['slot'], model, parameter,
                        minimum, maximum, item['curve']))
    return quick_result, ctrl_result, targets, expression['volume_enabled']


def mutate_performance_controls(b, controls, schema, preset_index=0):
    """Write the confirmed semantic performance-control structure only.

    Quick Access has no evidence-backed OFF value, so an explicit structure
    configures all three knobs. Expression targets omitted from its target list
    are written as the confirmed OFF record. Only control bytes and checksum
    trailer bytes are authorized to change.
    """
    if not isinstance(b, (bytes, bytearray, memoryview)):
        raise PerformanceControlError('Source must be bytes-like')
    source = bytes(b)
    try:
        records = layout(source)
    except (ValueError, struct.error) as exc:
        raise PerformanceControlError('Source PRST is invalid') from exc
    if len(source) != 510 or records != [(40, 467)] or preset_index != 0:
        raise PerformanceControlError('Only one-record 510-byte PRST input is supported')
    quick, ctrl, targets, volume_enabled = _validate_performance_controls(controls, schema)
    record_offset = records[0][0]
    _performance_controls_at(source, record_offset, schema)
    output = bytearray(source)
    intended = set()

    for _, slot, model, _ in quick:
        module_start = record_offset + 103 + 33 * SLOTS.index(slot)
        if u16(source, module_start + 1) != model['internal_model_id']:
            raise PerformanceControlError('Quick Access model does not match selected module')
    for _, slot, model, _, _, _, _ in targets:
        module_start = record_offset + 103 + 33 * SLOTS.index(slot)
        if u16(source, module_start + 1) != model['internal_model_id']:
            raise PerformanceControlError('Expression model does not match selected module')

    for knob, slot, model, parameter in quick:
        start = record_offset + QUICK_ACCESS_OFFSET + (knob - 1) * QUICK_ACCESS_STRIDE
        output[start] = QUICK_ACCESS_SLOT_CODES[slot]
        struct.pack_into('<H', output, start + 1, model['internal_model_id'])
        output[start + 3] = parameter['id'] - 1
        intended.update(range(start, start + QUICK_ACCESS_STRIDE))
    for slot_index, slot in enumerate(SLOTS):
        absolute = record_offset + CTRL_TARGET_OFFSET + slot_index
        output[absolute] = sum(bit for name, bit in CTRL_TARGET_BITS.items()
                               if slot in ctrl[name])
        intended.add(absolute)
    by_target = {item[0]: item for item in targets}
    for target in range(1, EXPRESSION_TARGET_COUNT + 1):
        start = record_offset + EXPRESSION_TARGET_OFFSET + (target - 1) * EXPRESSION_TARGET_STRIDE
        if target not in by_target:
            output[start:start + EXPRESSION_TARGET_STRIDE] = bytes((0, 1, 0, 0, 0, 100, 0))
        else:
            _, slot, model, parameter, minimum, maximum, curve = by_target[target]
            output[start] = EXPRESSION_SLOT_CODES[slot]
            struct.pack_into('<H', output, start + 1, model['internal_model_id'])
            output[start + 3:start + 7] = bytes((parameter['id'] - 1, minimum, maximum,
                                                EXPRESSION_CURVE_VALUES[curve]))
        intended.update(range(start, start + EXPRESSION_TARGET_STRIDE))
    volume_offset = record_offset + EXPRESSION_VOLUME_OFFSET
    output[volume_offset] = EXPRESSION_VOLUME_VALUES[volume_enabled]
    intended.add(volume_offset)
    output[-2:] = checksum(output)
    result = bytes(output)
    changed = {index for index, (before, after) in enumerate(zip(source, result))
               if before != after}
    if not changed <= intended | {len(source) - 2, len(source) - 1}:
        raise PerformanceControlError('Performance-control mutation changed an unauthorized byte')
    if result[-2:] != checksum(result):
        raise PerformanceControlError('Performance-control checksum failure')
    _performance_controls_at(result, record_offset, schema)
    return result

def decode(b, schema):
    records = layout(b)
    result = {'format': 'ampero-prst-v1', 'source_sha256': hashlib.sha256(b).hexdigest(),
              'raw_hex': b.hex(), 'checksum': {'valid': True, 'bytes': b[-2:].hex(),
              'algorithm': 'sum(data[:-2]) & 255, high/low nibble bytes'}, 'presets': []}
    for index, (off, size) in enumerate(records):
        preset = {'index': index, 'offset': off, 'name': b[off+12:off+32].split(b'\0')[0].decode('utf-8', errors='replace'),
                  'patch_metadata': _patch_metadata_at(b, off),
                  'modules': []}
        try:
            preset['signal_chain_order'] = _signal_chain_order_at(b, off)
            preset['signal_chain_order_status'] = 'valid'
        except SignalChainOrderError as exc:
            preset['signal_chain_order'] = None
            preset['signal_chain_order_status'] = 'invalid'
            preset['signal_chain_order_error'] = str(exc)
        for j, slot in enumerate(SLOTS):
            pos = off + 103 + 33*j
            mid = u16(b, pos+1)
            matches = candidates(schema, slot, mid)
            enabled_raw = b[pos]
            module = {'slot': slot, 'offset': pos, 'enabled_raw': enabled_raw,
                      'enabled': bool(enabled_raw) if enabled_raw in (0, 1) else None,
                      'enabled_status': 'valid' if enabled_raw in (0, 1) else 'invalid',
                      'internal_model_id': mid,
                      'model_candidates': [m['name'] for m in matches],
                      'mapping_status': 'xml_unique' if len(matches) == 1 else 'ambiguous' if matches else 'unknown',
                      'parameters': []}
            model = matches[0] if len(matches) == 1 else None
            actual_ids = {pid for pid in range(1,16) if u16(b,pos+3+2*(pid-1)) not in UNUSED}
            schema_ids = {p['id'] for p in model['parameters']} if model else None
            module['parameter_layout_status'] = ('matches_xml' if actual_ids == schema_ids else 'conflicts_xml') if model else 'unknown'
            for pid in range(1, 16):
                po = pos + 3 + 2*(pid-1)
                raw = u16(b, po)
                ps = [p for p in model['parameters'] if p['id'] == pid] if model else []
                par = {'id': pid, 'offset': po, 'stored': raw, 'unused': raw in UNUSED}
                if len(ps) == 1:
                    par['name'] = ps[0]['name']
                    par['conversion'] = conversion(model, ps[0], raw)
                    if module['parameter_layout_status'] == 'conflicts_xml':
                        par['conversion'] = {'status': 'unknown_model_layout', 'displayed': None,
                                             'note': 'XML parameter IDs differ from active stored IDs; names are candidates only'}
                module['parameters'].append(par)
            preset['modules'].append(module)
        try:
            preset['performance_controls'] = _performance_controls_at(b, off, schema)
            preset['performance_controls_status'] = 'valid'
        except PerformanceControlError as exc:
            preset['performance_controls'] = None
            preset['performance_controls_status'] = 'invalid'
            preset['performance_controls_error'] = str(exc)
        result['presets'].append(preset)
    return result

def validate_value(model, param, value):
    if param['value_type'] == '2':
        raise ValueError('valueType 2 conflicts with observed data; editing unsupported')
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 65535:
        raise ValueError('Stored values must be uint16 integers')
    if value in UNUSED:
        raise ValueError('Cannot write an unused sentinel as a parameter')
    lo, hi = param['min'], param['max']
    if param['type'] == 'Combox':
        lo, hi = 0, len(param['menu'])-1
    elif param['type'] == 'Switch':
        lo, hi = 0, 1
    elif lo is None and hi is None and param['display_min'] == 0 and param['display_max'] == 100:
        lo, hi = 0, 100
    if lo is None or hi is None:
        raise ValueError('Unknown stored bounds; editing this control is unsupported')
    if not lo <= value <= hi:
        raise ValueError(f'Value {value} outside stored bounds {lo}..{hi}')

def encode(doc, schema):
    if doc.get('format') != 'ampero-prst-v1':
        raise ValueError('Unsupported JSON format')
    original = bytes.fromhex(doc['raw_hex'])
    if hashlib.sha256(original).hexdigest() != doc.get('source_sha256'):
        raise ValueError('Template hash mismatch')
    baseline = decode(original, schema)
    # Only stored fields are editable. This prevents silent loss of metadata edits.
    normalized = json.loads(json.dumps(doc))
    edits = []
    if len(doc['presets']) != len(baseline['presets']):
        raise ValueError('Preset count edits unsupported')
    for i, preset in enumerate(doc['presets']):
        if len(preset['modules']) != 9:
            raise ValueError('Module count edits unsupported')
        for j, module in enumerate(preset['modules']):
            bm = baseline['presets'][i]['modules'][j]
            if len(module['parameters']) != 15:
                raise ValueError('Parameter count edits unsupported')
            for k, p in enumerate(module['parameters']):
                bp = bm['parameters'][k]
                normalized['presets'][i]['modules'][j]['parameters'][k]['stored'] = bp['stored']
                if p['stored'] == bp['stored'] and type(p['stored']) is int:
                    continue
                matches = candidates(schema, bm['slot'], bm['internal_model_id'])
                if len(matches) != 1 or bp['unused']:
                    raise ValueError('Cannot edit an unknown/ambiguous model or unused parameter')
                if bm['parameter_layout_status'] != 'matches_xml':
                    raise ValueError('Module parameter layout conflicts with XML; editing unsupported')
                ps = [x for x in matches[0]['parameters'] if x['id'] == bp['id']]
                if len(ps) != 1:
                    raise ValueError('Unknown/ambiguous parameter ID')
                validate_value(matches[0], ps[0], p['stored'])
                edits.append((bp['offset'], p['stored']))
    if normalized != baseline:
        raise ValueError('Only parameter stored fields may be edited; keep other JSON fields unchanged')
    out = bytearray(original)
    for offset, value in edits:
        struct.pack_into('<H', out, offset, value)
    out[-2:] = checksum(out)
    layout(out)
    return bytes(out)

def patch(b, schema, assignments, preset_index=0, displayed=False):
    doc = decode(b, schema)
    if not 0 <= preset_index < len(doc['presets']):
        raise ValueError('Preset index out of bounds')
    for assignment in assignments:
        lhs, value_text = assignment.rsplit('=', 1)
        slot, name = lhs.split('.', 1)
        ms = [m for m in doc['presets'][preset_index]['modules'] if m['slot'] == slot]
        if len(ms) != 1:
            raise ValueError('Unknown slot: ' + slot)
        ps = [p for p in ms[0]['parameters'] if p.get('name') == name or str(p['id']) == name]
        if len(ps) != 1:
            raise ValueError('Unknown/ambiguous parameter: ' + lhs)
        if displayed and ps[0].get('conversion', {}).get('status') != 'confirmed_controlled_exports':
            raise ValueError('Displayed editing is limited to experimentally confirmed controls; use --stored')
        ps[0]['stored'] = int(value_text)
    return encode(doc, schema)

def write_new(path, data):
    with Path(path).open('xb') as f:
        f.write(data)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', help='Named device profile from profiles/')
    parser.add_argument('--schema')
    parser.add_argument('--description', default=None)
    sub = parser.add_subparsers(dest='command', required=True)
    s = sub.add_parser('schema'); s.add_argument('output')
    for name in ('decode', 'encode'):
        s = sub.add_parser(name); s.add_argument('input'); s.add_argument('output')
    s = sub.add_parser('patch'); s.add_argument('input'); s.add_argument('output')
    s.add_argument('--set', action='append', required=True, dest='assignments')
    s.add_argument('--preset', type=int, default=0)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument('--stored', action='store_true'); g.add_argument('--displayed', action='store_true')
    s = sub.add_parser('verify'); s.add_argument('input')
    args = parser.parse_args()
    try:
        if args.command == 'verify':
            b = Path(args.input).read_bytes()
            print(json.dumps({'valid': True, 'presets': len(layout(b)), 'checksum': b[-2:].hex()})); return
        if args.profile and (args.schema or args.description):
            raise ValueError('--profile cannot be combined with --schema or --description')
        schema = (load_device_profile(args.profile) if args.profile
                  else load_schema(args.schema or ROOT/'algorithm.xml', args.description))
        if args.command == 'schema':
            out = json.dumps(schema, ensure_ascii=False, indent=2).encode('utf-8')
        elif args.command == 'decode':
            out = json.dumps(decode(Path(args.input).read_bytes(), schema), ensure_ascii=False, indent=2).encode('utf-8')
        elif args.command == 'encode':
            out = encode(json.loads(Path(args.input).read_text(encoding='utf-8')), schema)
        else:
            out = patch(Path(args.input).read_bytes(), schema, args.assignments, args.preset, args.displayed)
        write_new(args.output, out)
    except (ValueError, OSError, KeyError, TypeError, ET.ParseError) as e:
        parser.exit(2, f'Error: {e}\n')

if __name__ == '__main__':
    main()
