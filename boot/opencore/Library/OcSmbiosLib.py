"""PlatformInfo > Generic as SMBIOS is on a PC: the identity Darwin is given, to look at, generate and change.

Everything comes from Seed (16 hex digits), made once per EFI folder and kept over rebuilds, as the loader derives it
(arch/arm64/boot/src/unit.c; tools/identity.py shows the same). A field filled in takes the place of the derived value.
They reach the loader as boot arguments (identity=, unit_*=). This is what the system inside Darwin is told: nothing of
the phone's own (its IMEI, its Android serial) is read or changed.
"""
from __future__ import annotations

import importlib.util
import re
import secrets
from pathlib import Path

from . import OcConfigurationLib as C

# key, boot argument, the form it must have, what the form is
FIELDS = (
    ('SystemSerialNumber', 'unit_serial', r'[0-9A-Z]{8,17}', '8 to 17 digits and capital letters'),
    ('MLB', 'unit_mlb', r'[0-9A-Z]{8,20}', '8 to 20 digits and capital letters'),
    ('ECID', 'unit_ecid', r'(?!0+$)[0-9a-fA-F]{1,13}', 'up to 13 hex digits, not 0'),
    ('WiFiAddress', 'unit_wifi', r'[0-9a-fA-F][02468aceACE](:?[0-9a-fA-F]{2}){5}', 'a MAC address of one device'),
    ('BluetoothAddress', 'unit_bt', r'[0-9a-fA-F][02468aceACE](:?[0-9a-fA-F]{2}){5}', 'a MAC address of one device'),
    ('ModelNumber', 'unit_model', r'[!-~]{1,31}', 'up to 31 characters, no spaces'),
    ('Region', 'unit_region', r'[!-~]{1,31}', 'up to 31 characters, no spaces'),
    ('DeviceName', 'unit_name', r'[ -~]{1,63}', 'up to 63 Latin characters'),
)
SEED = r'[0-9a-fA-F]{16}'


def derived(seed: str) -> dict:
    """What the loader makes of SEED, by field."""
    spec = importlib.util.spec_from_file_location('darwin_identity', Path(__file__).parents[3] / 'tools/identity.py')
    identity = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(identity)
    unit = identity.unit(int(seed, 16))

    def mac(octets):
        return ':'.join(f'{o:02x}' for o in octets)

    return {'SystemSerialNumber': unit['serial'], 'MLB': unit['mlb'], 'ECID': f'{unit["ecid"]:x}',
            'WiFiAddress': mac(unit['wifi']), 'BluetoothAddress': mac(unit['bluetooth']),
            'ModelNumber': 'MQAC2', 'Region': 'LL/A', 'DeviceName': ''}


def new_seed() -> str:
    return secrets.token_hex(8)


def problems(generic: dict) -> list[str]:
    found = []
    for key, _, form, said in (('Seed', '', SEED, '16 hex digits'), *FIELDS):
        value = generic.get(key, '')
        if value and not re.fullmatch(form, value):
            found.append(f'PlatformInfo > Generic > {key}: {said}')
    return found


def boot_args(generic: dict) -> list[str]:
    """What the loader is told of them. A value of the wrong form is left out (validate says so)."""
    found = []
    seed = generic.get('Seed', '')
    if re.fullmatch(SEED, seed):
        found.append(f'identity={seed.lower()}')
    for key, name, form, _ in FIELDS:
        value = generic.get(key, '')
        if value and re.fullmatch(form, value):
            found.append(f'{name}={value.replace(" ", "_")}')
    return found


def show(efi: Path) -> dict:
    generic = C.load(efi)['PlatformInfo']['Generic']
    seed = generic.get('Seed', '')
    made = derived(seed) if re.fullmatch(SEED, seed) else {}
    return {'Seed': seed, 'SystemProductName': generic.get('SystemProductName', ''),
            'fields': [{'key': key, 'value': generic.get(key, ''), 'derived': made.get(key, ''), 'form': said}
                       for key, _, _, said in FIELDS]}


def change(efi: Path, values: dict[str, str], generate: bool = False):
    """VALUES into PlatformInfo > Generic (an empty one: back to what the seed gives). GENERATE: another seed, and
    every field back to it."""
    C.load(efi)
    config = C.read(efi / C.CONFIG)
    generic = config.setdefault('PlatformInfo', {}).setdefault('Generic', {})
    known = {'Seed', *(key for key, *_ in FIELDS)}
    if set(values) - known:
        raise C.ConfigError(f'no such field: {", ".join(sorted(set(values) - known))}')
    if generate:
        for key, *_ in FIELDS:
            generic.pop(key, None)
        generic['Seed'] = new_seed()
    wrong = problems(values)
    if wrong:
        raise C.ConfigError('; '.join(wrong))
    for key, value in values.items():
        if value:
            generic[key] = value
        else:
            generic.pop(key, None)
    C.save(efi, config)
