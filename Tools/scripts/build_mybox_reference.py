#!/usr/bin/env python3
"""Refresh the site's H743 pin tables from the authoritative flight HWDEF files."""
# AP_FLAKE8_CLEAN
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def reference_from_hwdef(profile, board, source, text):
    """Preserve curated board descriptions and replace generated pin assignments."""
    pins, outputs = [], []
    previous = {item['channel']: item for item in profile.get('outputs', [])}
    seen = set()
    for number, line in enumerate(text.splitlines(), 1):
        fields = line.split('#', 1)[0].split()
        if not fields:
            continue
        if fields[0] in ('include', 'undef'):
            raise ValueError(f'Resolve inherited HWDEF before generating reference: {source}:{number}')
        if not re.fullmatch(r'P[A-K][0-9]+', fields[0]):
            continue
        if len(fields) < 3 or fields[0] in seen:
            raise ValueError(f'Invalid or duplicate pin: {source}:{number}')
        seen.add(fields[0])
        origin = f'{source}:{number}'
        pins.append({'pin': fields[0], 'signal': fields[1], 'config': ' '.join(fields[2:]), 'source': origin})
        pwm = re.search(r'\bPWM\(([0-9]+)\)', ' '.join(fields[2:]))
        if pwm:
            channel = int(pwm.group(1))
            outputs.append({**previous.get(channel, {}), 'channel': channel, 'pin': fields[0],
                            'timer': fields[1], 'source': origin})
    if not pins or not outputs or len({item['channel'] for item in outputs}) != len(outputs):
        raise ValueError(f'Missing pins or duplicate PWM outputs: {source}')
    result = dict(profile)
    result.update(id=board, source=source, hwdef_sha256=hashlib.sha256(text.encode('utf-8')).hexdigest(),
                  pins=pins, outputs=outputs)
    return result


def update_references(root, write=False):
    """Report stale tables without modifying files unless --write was requested."""
    config = json.loads((root / 'CustomBoards/targets.json').read_text(encoding='utf-8'))
    stale = []
    for board in config['boards']:
        variant = board.removeprefix('MyboxH743_').replace('_', '-')
        path = root / 'site/firmware-download/reference' / f'{variant}.json'
        profile = json.loads(path.read_text(encoding='utf-8'))
        source = f'libraries/AP_HAL_ChibiOS/hwdef/{board}/hwdef.dat'
        text = (root / source).read_text(encoding='utf-8')
        updated = reference_from_hwdef(profile, board, source, text)
        if updated != profile:
            stale.append(variant)
            if write:
                path.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return stale


def main():
    """Run the command-line checks before changing or publishing files."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    args = parser.parse_args()
    stale = update_references(ROOT, args.write)
    if stale and args.check:
        parser.error('Stale flight pin tables: ' + ', '.join(stale) + '; run this script with --write')
    print('Flight HWDEF pin references verified' if not stale else 'Updated: ' + ', '.join(stale))


if __name__ == '__main__':
    main()
