#!/usr/bin/env python3
"""Import complete immutable Mini releases into the canonical developer catalog."""
import argparse
import base64
import copy
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.request
from urllib.parse import quote
import zlib

from release_status import content_digest, validate

SEMVER = r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)'
TAG = re.compile(r'^myboxh743-(mini-v2(?:-vib)?)-([0-9]+\.[0-9]+\.[0-9]+)-dev(' + SEMVER + r')$')
AXES_TAG = re.compile(TAG.pattern[:-1] + r'-axes1$')
CORRECTIONS = Path(__file__).with_name('approved-vib-dev1-corrections.json')
REPOS = ('Artem2817/MYBOXES_Ardupilot', 'Artem2817/MYBOXES_INAV')
MAX_ASSET = 16 * 1024 * 1024
TARGETS = {'mini-v2': ('MYBOXH743MINIV2', 'MBM2', 1479),
           'mini-v2-vib': ('MYBOXH743MINIV2VIB_BENCH', 'MBVB', 1480)}


def semver(value):
    if not isinstance(value, str) or len(value) > 40 or not re.fullmatch(SEMVER, value):
        raise ValueError('invalid semantic build version')
    return tuple(map(int, value.split('.')))


def changes_text(value):
    if not isinstance(value, str):
        raise ValueError('missing change description')
    text = re.sub(r'<[^>]*>', '', html.unescape(value))
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text).strip()
    if not 10 <= len(text) <= 4000 or any(ord(c) < 32 and c not in '\n\t' for c in text):
        raise ValueError('change description must contain 10–4000 plain text characters')
    return text


def capabilities(major, board):
    # Features implemented in these maintained lines; this is not hardware acceptance.
    return dict(can=major == 10, dshot=True, escTelemetry=True, imuReserve=board == 'mini-v2-vib')


class GitHub:
    def __init__(self):
        self.cache = {}

    def api(self, path):
        if path not in self.cache:
            headers = {'User-Agent': 'MYBOXES-release-sync', 'Accept': 'application/vnd.github+json'}
            if os.environ.get('GH_TOKEN'):
                headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
            req = urllib.request.Request('https://api.github.com/' + path, headers=headers)
            with urllib.request.urlopen(req, timeout=40) as response:
                data = response.read(4 * 1024 * 1024 + 1)
            if len(data) > 4 * 1024 * 1024:
                raise ValueError('GitHub metadata exceeds limit')
            self.cache[path] = json.loads(data)
        return self.cache[path]

    def releases(self, repo):
        rows = []
        for page in range(1, 11):
            batch = self.api(f'repos/{repo}/releases?per_page=100&page={page}')
            rows.extend(batch)
            if len(batch) < 100:
                return rows
        raise ValueError('release pagination exceeds limit')

    def asset(self, url, size):
        # Public downloads never receive the API credential.
        req = urllib.request.Request(url, headers={'User-Agent': 'MYBOXES-release-sync'})
        with urllib.request.urlopen(req, timeout=60) as response:
            data = response.read(size + 1)
        if len(data) != size:
            raise ValueError('download size mismatch')
        return data

    def source(self, repo, commit, path):
        data = self.api(f'repos/{repo}/contents/{path}?ref={commit}')
        if data.get('encoding') != 'base64' or data.get('size', 0) > 1024 * 1024:
            raise ValueError('invalid source metadata')
        return base64.b64decode(data['content']).decode('utf-8')


def source_commit(client, repo, tag, branch):
    obj = client.api(f'repos/{repo}/git/ref/tags/{quote(tag, safe="")}')['object']
    for _ in range(5):
        if obj['type'] != 'tag':
            break
        obj = client.api(f'repos/{repo}/git/tags/{obj["sha"]}')['object']
    commit = obj['sha']
    if obj['type'] != 'commit' or not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('tag does not resolve to a source commit')
    comparison = client.api(f'repos/{repo}/compare/{commit}...{branch}')
    if comparison.get('status') not in ('ahead', 'identical') or comparison.get('merge_base_commit', {}).get('sha') != commit:
        raise ValueError('release source is outside the maintained branch')
    return commit


def hex_image(data):
    image = bytearray(b'\xff') * 0x200000
    occupied = bytearray(0x200000)
    high = 0
    eof = False
    for line in data.splitlines():
        if eof or not line.startswith(b':'):
            raise ValueError('invalid HEX framing')
        record = bytes.fromhex(line[1:].decode('ascii'))
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) % 256:
            raise ValueError('invalid HEX checksum')
        kind, payload = record[3], record[4:-1]
        offset = int.from_bytes(record[1:3], 'big')
        if kind == 4 and len(payload) == 2 and offset == 0:
            high = int.from_bytes(payload, 'big') << 16
        elif kind == 0 and payload:
            start = high + offset - 0x08000000
            end = start + len(payload)
            if start < 0 or end > len(image) or any(occupied[start:end]):
                raise ValueError('HEX outside flash or overlapping')
            image[start:end] = payload
            occupied[start:end] = b'\1' * len(payload)
        elif kind == 1 and not payload and offset == 0:
            eof = True
        elif kind != 5 or len(payload) != 4 or offset != 0:
            raise ValueError('unsupported HEX record')
    if not eof or not all(occupied[:8]):
        raise ValueError('missing HEX vectors or EOF')
    return image, occupied


def reset_vector(image, occupied, offset=0):
    if not all(occupied[offset:offset + 8]):
        raise ValueError('missing application vectors')
    reset = int.from_bytes(image[offset + 4:offset + 8], 'little')
    address = (reset & ~1) - 0x08000000
    if not reset & 1 or not 0 <= address < len(image) or not occupied[address]:
        raise ValueError('invalid reset vector')


def verify_inav_binary(data, manifest, board, version, commit):
    image, occupied = hex_image(data)
    reset_vector(image, occupied)
    if any(occupied[0x20000:0x40000]):
        raise ValueError('INAV overwrites configuration sector')
    for value in (TARGETS[board][1], 'DEV ' + version, commit, manifest['upstream_commit']):
        if value.encode() + b'\0' not in image:
            raise ValueError('INAV embedded identity mismatch')


def verify_ap_binaries(data, hwdef, tag, board, commit):
    boot = data[f'{hwdef}-bootloader-{tag}.bin']
    boot_image, boot_map = hex_image(data[f'{hwdef}-bootloader-{tag}.hex'])
    if not 8 <= len(boot) <= 0x20000 or boot_image[:len(boot)] != boot or any(boot_map[0x20000:]):
        raise ValueError('bootloader mismatch')
    reset_vector(boot_image, boot_map)
    for vehicle in ('copter', 'plane', 'rover'):
        prefix = f'{hwdef}-{vehicle}-{tag}'
        binary = data[prefix + '.bin']
        apj = json.loads(data[prefix + '.apj'])
        if (apj.get('board_id') != TARGETS[board][2] or apj.get('magic') != 'APJFWv1'
                or apj.get('summary') != hwdef or len(apj.get('git_identity', '')) < 8
                or not commit.startswith(apj['git_identity'])):
            raise ValueError('APJ model/source mismatch')
        decoder = zlib.decompressobj()
        unpacked = decoder.decompress(base64.b64decode(apj['image']), 0x200001)
        if len(unpacked) > 0x200000 or not decoder.eof or decoder.unused_data or unpacked != binary or apj.get('image_size') != len(binary):
            raise ValueError('APJ image mismatch')
        image, occupied = hex_image(data[prefix + '-with-bootloader.hex'])
        if image[:len(boot)] != boot or image[0x20000:0x20000 + len(binary)] != binary:
            raise ValueError('full HEX bootloader/application mismatch')
        if not all(occupied[:len(boot)]) or not all(occupied[0x20000:0x20000 + len(binary)]):
            raise ValueError('incomplete full HEX')
        reset_vector(image, occupied)
        reset_vector(image, occupied, 0x20000)


def candidate(client, repo, release, current, expected_files=None, expected_commit=None):
    tag = release['tag_name']
    match = TAG.fullmatch(tag) or AXES_TAG.fullmatch(tag)
    artifact_revision = "axes1" if tag.endswith("-axes1") else None
    if not match or release.get('draft'):
        raise ValueError('not a supported published semantic release')
    board, upstream, version = match.groups()
    semver(version)
    platform = 'ardupilot' if repo == REPOS[0] else 'inav' + upstream.split('.')[0]
    if platform not in ('ardupilot', 'inav9', 'inav10'):
        raise ValueError('unsupported platform')
    if artifact_revision and (platform not in ('inav9', 'inav10') or board != 'mini-v2-vib' or version != '1.0.0'):
        raise ValueError('unsupported immutable correction')
    branch = 'main' if platform == 'ardupilot' else 'inav-' + platform[4:]
    commit = source_commit(client, repo, tag, branch)
    if expected_commit is not None and commit != expected_commit:
        raise ValueError('approved correction source differs from the tag')
    hwdef = 'MyboxH743_' + board.replace('-', '_')
    manifest_name = f'{hwdef}-{tag}-manifest.json' if platform == 'ardupilot' else 'manifest.json'
    checksum_name = f'{hwdef}-{tag}-SHA256SUMS.txt' if platform == 'ardupilot' else 'SHA256SUMS.txt'
    base = f'https://github.com/{repo}/releases/download/{tag}/'
    assets = {}
    for item in release.get('assets', []):
        name, size = item['name'], item['size']
        if (not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or name in assets or item.get('state') != 'uploaded'
                or type(size) is not int or not 0 < size <= MAX_ASSET or item['browser_download_url'] != base + name):
            raise ValueError('unsafe, duplicate or incomplete release asset')
        assets[name] = item
    if manifest_name not in assets or checksum_name not in assets:
        raise ValueError('missing manifest/checksum asset')
    data = {}
    def download(name):
        if name not in data:
            item = assets[name]
            data[name] = client.asset(item['browser_download_url'], item['size'])
            digest = item.get('digest')
            if digest and digest != 'sha256:' + hashlib.sha256(data[name]).hexdigest():
                raise ValueError('GitHub asset digest mismatch')
        return data[name]
    if assets[manifest_name]['size'] > 1024 * 1024:
        raise ValueError('manifest exceeds limit')
    if assets[checksum_name]['size'] > 128 * 1024:
        raise ValueError('checksum list exceeds limit')
    manifest = json.loads(download(manifest_name))
    if manifest.get('release') != tag or manifest.get('build_version') != version or manifest.get('git_commit') != commit:
        raise ValueError('manifest release/source mismatch')
    if manifest.get('artifact_revision') != artifact_revision:
        raise ValueError('artifact revision differs from the immutable tag')
    changes = changes_text(manifest.get('changes'))
    if platform == 'ardupilot':
        if manifest.get('board') != hwdef or set(manifest.get('vehicles', [])) != {'copter', 'plane', 'rover'} or manifest.get('source_version') != upstream or manifest.get('git_dirty') is not False:
            raise ValueError('ArduPilot board, vehicle, base or source-state mismatch')
        for path in ('ArduCopter', 'ArduPlane', 'Rover'):
            header = client.source(repo, commit, path + '/version.h')
            value = re.search(r'FIRMWARE_VERSION\s+(\d+),(\d+),(\d+),', header)
            if not value or '.'.join(value.groups()) != upstream:
                raise ValueError('ArduPilot source version mismatch')
        firmware_names = {f'{hwdef}-{v}-{tag}{suffix}' for v in ('copter', 'plane', 'rover') for suffix in ('.apj', '.bin', '-with-bootloader.hex')}
        firmware_names |= {f'{hwdef}-bootloader-{tag}{suffix}' for suffix in ('.bin', '.hex')}
    else:
        line = json.loads(client.source(repo, commit, 'release-line.json'))
        major = int(platform[4:])
        build = manifest.get('build', {})
        target_source = client.source(repo, commit, 'target/MYBOXH743MINI/target.h')
        if not re.search(r'^\s*#define\s+USE_ESC_SENSOR\b', target_source, re.M):
            raise ValueError('ESC telemetry absent from the source target')
        if board.endswith('vib') and 'managedGyroRead' not in client.source(repo, commit, 'target/MYBOXH743MINI/mybox_imu_failover.c'):
            raise ValueError('Vib failover absent from source')
        if (manifest.get('board') != board or manifest.get('target') != TARGETS[board][0]
                or manifest.get('board_identifier') != TARGETS[board][1] or manifest.get('inav_major') != major
                or manifest.get('source_branch') != branch or manifest.get('version') != upstream
                or manifest.get('channel') != 'dev'
                or line.get('branch') != branch or line.get('inav_major') != major
                or manifest.get('upstream_release') != line.get('upstream_tag')
                or line.get('upstream_tag', '').split('-', 1)[0] != upstream
                or not re.fullmatch(r'[a-f0-9]{40}', line.get('upstream_commit', ''))
                or manifest.get('upstream_commit') != line.get('upstream_commit')
                or build.get('source_state') != 'clean' or build.get('commit') != commit
                or build.get('line') != branch or build.get('branch') != branch
                or build.get('upstream_release') != line.get('upstream_tag')
                or build.get('release') != 'DEV ' + version or build.get('build_version') != version
                or build.get('upstream_commit') != line.get('upstream_commit')
                or manifest.get('capabilities') != capabilities(major, board)):
            raise ValueError('INAV target, source pin, identity or capability mismatch')
        firmware_names = {f'inav_{upstream}_{TARGETS[board][0]}.hex'}
    if set(assets) != firmware_names | {manifest_name, checksum_name}:
        raise ValueError('incomplete or unexpected asset set')
    declared = {item['name']: item for item in manifest['files']}
    if len(declared) != len(manifest['files']) or set(declared) != firmware_names:
        raise ValueError('manifest does not cover the full firmware set')
    for name in firmware_names:
        item = declared[name]
        if item['size'] != assets[name]['size'] or hashlib.sha256(download(name)).hexdigest() != item['sha256']:
            raise ValueError('manifest SHA256/size mismatch')
    sums = {}
    for sum_line in download(checksum_name).decode('utf-8').splitlines():
        digest, name = sum_line.split('  ', 1)
        if name in sums or not re.fullmatch(r'[a-f0-9]{64}', digest):
            raise ValueError('duplicate/invalid checksum')
        sums[name] = digest
    if set(sums) != firmware_names | {manifest_name} or any(hashlib.sha256(download(name)).hexdigest() != digest for name, digest in sums.items()):
        raise ValueError('checksum list must verify firmware and manifest')
    if expected_files is not None:
        actual = {name: dict(size=len(value), sha256=hashlib.sha256(value).hexdigest()) for name, value in data.items()}
        if actual != expected_files:
            raise ValueError('approved correction asset set/checksums differ')
    if platform == 'ardupilot':
        verify_ap_binaries(data, hwdef, tag, board, commit)
    else:
        verify_inav_binary(data[next(iter(firmware_names))], manifest, board, version, commit)
    rows = []
    for vehicle in (('copter', 'plane', 'rover') if platform == 'ardupilot' else ('inav',)):
        previous = next(r for r in current if (r['platform'], r['board'], r['vehicle']) == (platform, board, vehicle))
        prefix = f'{hwdef}-{vehicle}-{tag}'
        files = []
        for name in sorted(assets):
            if platform == 'ardupilot' and not (name.startswith(prefix) or '-bootloader-' in name or name in (manifest_name, checksum_name)):
                continue
            component = ('vehicle' if name.startswith(prefix) else 'bootloader' if '-bootloader-' in name else 'metadata') if platform == 'ardupilot' else ('firmware' if name in firmware_names else 'metadata')
            files.append(dict(name=name, size=len(data[name]), sha256=hashlib.sha256(data[name]).hexdigest(), url=base + name,
                format=name.rsplit('.', 1)[1], component=component, vehicle=vehicle if component == 'vehicle' else None,
                with_bootloader=platform == 'ardupilot' and component == 'vehicle' and name.endswith('.hex')))
        suffix = 'dev' + version + ('-' + artifact_revision if artifact_revision else '')
        row = dict(id=f'{platform}:{board}:{vehicle}:{suffix}', platform=platform, board=board, vehicle=vehicle,
            index=max(1, semver(version)[0]), hardware_revision='Mini 1.2 Vib' if board.endswith('vib') else 'Mini 1.2',
            status='DEV', history=[], source_commit=commit, version=upstream, build_version=version, tag=tag, files=files,
            notes='Полный HEX содержит загрузчик выбранной платы; APJ обновляет соответствующий аппарат. Приложение с 0x08020000.', hardware_tested=False,
            supersedes={k: previous[k] for k in ('id', 'tag', 'content_sha256')})
        if platform != 'ardupilot':
            row.update(upstream_version=manifest['upstream_release'], capabilities=capabilities(int(platform[4:]), board))
            row['notes'] = f'Configurator {line["configurator"]}. Самозапускаемый INAV с 0x08000000 заменяет отдельный загрузчик ArduPilot; сектор конфигурации исключён из HEX.'
        if artifact_revision:
            row['artifact_revision'] = artifact_revision
        row['content_sha256'] = content_digest(row)
        rows.append(row)
    return rows, changes


def approved_corrections(registry, notes, client, approvals):
    """One-time exact old -> new proofs; never a general equal-version override."""
    updated, annotations, warnings = copy.deepcopy(registry), copy.deepcopy(notes), []
    for approval in approvals:
        platform, board = approval['platform'], approval['board']
        repo = REPOS[0] if platform == 'ardupilot' else REPOS[1]
        previous = [r for r in updated['variants'] if r['platform'] == platform and r['board'] == board]
        if previous and all(r['tag'] == approval['new_tag'] and r['source_commit'] == approval['new_source_commit'] for r in previous):
            continue  # Do not change later status/history on an already applied correction.
        if board != 'mini-v2-vib' or platform not in ('ardupilot', 'inav9', 'inav10'):
            raise ValueError('correction approval is outside its board/platform scope')
        old = [{k: r[k] for k in ('id', 'tag', 'content_sha256')} for r in previous]
        if sorted(old, key=lambda r:r['id']) != sorted(approval['supersedes'], key=lambda r:r['id']):
            continue  # Current content/status or a newer release wins; never force it back.
        try:
            release = next((r for r in client.releases(repo) if r.get('tag_name') == approval['new_tag'] and not r.get('draft')), None)
            if release is None:
                continue
            rows, description = candidate(client, repo, release, updated['variants'],
                expected_files=approval['expected_files'], expected_commit=approval['new_source_commit'])
            if ({(r['platform'], r['board'], r['vehicle']) for r in rows} !=
                    {(r['platform'], r['board'], r['vehicle']) for r in previous}
                    or any(r.get('build_version') != '1.0.0' for r in rows)
                    or any(r['status'] != 'DEV' or r['history'] for r in previous)):
                raise ValueError('correction scope or predecessor status changed')
            trial = copy.deepcopy(updated)
            trial['variants'] = [next((n for n in rows if n['vehicle'] == r['vehicle']), r)
                if r['platform'] == platform and r['board'] == board else r for r in trial['variants']]
            validate(trial)
            for row in previous:
                annotations['entries'].pop(row['id'], None)
            for row in rows:
                text = (row['vehicle'].capitalize() + '. ' if platform == 'ardupilot' else '') + description
                annotations['entries'][row['id']] = dict(content_sha256=row['content_sha256'], source_commit=row['source_commit'], text=text)
            updated = trial
        except (ValueError, OSError, KeyError, TypeError, UnicodeError, zlib.error) as error:
            warnings.append(f'{approval["new_tag"]}: approved correction rejected ({type(error).__name__}: {str(error)[:160]})')
    return updated, annotations, warnings


def synchronize(registry, notes, client, corrections=None):
    validate(registry)
    if corrections is None:
        corrections = json.loads(CORRECTIONS.read_text())['corrections'] if CORRECTIONS.exists() else []
    updated, annotations, warnings = approved_corrections(registry, notes, client, corrections)
    candidates = []
    for repo in REPOS:
        try:
            releases = client.releases(repo)
        except (ValueError, OSError, KeyError) as error:
            warnings.append(f'{repo}: metadata unavailable ({type(error).__name__})')
            continue
        for release in releases:
            match = TAG.fullmatch(release.get('tag_name', ''))
            if match and not release.get('draft'):
                try:
                    version = semver(match[3])
                except ValueError:
                    warnings.append('Ignored unsupported semantic version')
                    continue
                candidates.append((version, repo, release, match))
    identities = {}
    for version, repo, release, match in candidates:
        platform = 'ardupilot' if repo == REPOS[0] else 'inav' + match[2].split('.')[0]
        identities.setdefault((platform, match[1], version), set()).add(release['tag_name'])
    # Ascending order permits fallback to the newest valid complete version.
    for version, repo, release, match in sorted(candidates, key=lambda x: x[0]):
        board, upstream, _ = match.groups()
        platform = 'ardupilot' if repo == REPOS[0] else 'inav' + upstream.split('.')[0]
        if len(identities[(platform, board, version)]) != 1:
            warnings.append(f'{release["tag_name"]}: ambiguous version for this platform/board; preserved previous set')
            continue
        previous = [r for r in updated['variants'] if r['platform'] == platform and r['board'] == board]
        if not previous or version <= max(semver(r.get('build_version', f'{r["index"]}.0.0')) for r in previous):
            continue
        try:
            rows, description = candidate(client, repo, release, updated['variants'])
            trial = copy.deepcopy(updated)
            trial['variants'] = [next((n for n in rows if (n['platform'], n['board'], n['vehicle']) == (r['platform'], r['board'], r['vehicle'])), r) for r in trial['variants']]
            validate(trial)
            for old in previous:
                annotations['entries'].pop(old['id'], None)
            for row in rows:
                annotations['entries'][row['id']] = dict(content_sha256=row['content_sha256'], source_commit=row['source_commit'], text=description)
            updated = trial
        except (ValueError, OSError, KeyError, TypeError, UnicodeError, zlib.error) as error:
            warnings.append(f'{release["tag_name"]}: rejected ({type(error).__name__}: {str(error)[:160]})')
    if updated != registry:
        updated['published_at'] = datetime.now(timezone.utc).isoformat()
    return updated, annotations, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry', type=Path, required=True)
    parser.add_argument('--notes', type=Path, required=True)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    lock = args.registry.with_suffix('.json.lock')
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    temporary = []
    try:
        original = args.registry.read_bytes()
        original_notes = args.notes.read_bytes()
        result, notes, warnings = synchronize(json.loads(original), json.loads(original_notes), GitHub())
        from build_firmware_site import validate_technical_notes
        validate_technical_notes(notes, {'releases': result['variants']})
        for warning in warnings:
            print('Preserved current data:', warning)
        changed = result != json.loads(original) or notes != json.loads(original_notes)
        if changed and not args.check_only:
            if args.registry.read_bytes() != original or args.notes.read_bytes() != original_notes:
                raise ValueError('registry changed during synchronization')
            for path, data in ((args.notes, notes), (args.registry, result)):
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
                    json.dump(data, stream, ensure_ascii=False, indent=2)
                    stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
                    temporary.append((Path(stream.name), path))
            for source, target in temporary:
                os.replace(source, target)
        print('Registry synchronization:', 'new complete releases available' if changed else 'already current (no changes)')
    finally:
        for source, _ in temporary:
            source.unlink(missing_ok=True)
        lock.unlink()


if __name__ == '__main__':
    main()
