#!/usr/bin/env python3
"""Check source versions and unused GitHub tags before building MYBOX firmware."""
# AP_FLAKE8_CLEAN
import argparse
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from build_myboxes_release import TARGETS_FILE, source_version


def release_values(boards, version, revision, channel, generation=None, build_version=None):
    """Validate boards and source versions and form release labels."""
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Version must look like 4.7.1')
    if not re.fullmatch(r'[1-9][0-9]{0,5}', str(revision)):
        raise ValueError('Revision must be an integer from 1 to 999999')
    if channel not in ('dev', 'beta', 'stable'):
        raise ValueError('Unknown release channel')
    config = json.loads(TARGETS_FILE.read_text(encoding='utf-8'))['boards']
    if not boards or len(set(boards)) != len(boards) or any(board not in config for board in boards):
        raise ValueError('Select distinct boards from CustomBoards/targets.json')
    vehicles = sorted({vehicle for board in boards for vehicle in config[board]['vehicles']})
    source_version(vehicles, version)
    suffix = '' if channel == 'stable' else '-' + channel
    label = f'{version}-r{revision}{suffix}'
    if generation:
        if not re.fullmatch(r'[0-9]{8}', generation) or channel != 'dev':
            raise ValueError('The current generation creates DEV releases only')
        label = f'{version}-dev{revision}-{generation}'
    if build_version is not None:
        if not re.fullmatch(r'(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)', build_version) or channel != 'dev':
            raise ValueError('A new semantic build version creates an immutable DEV release only')
        label = f'{version}-dev{build_version}'
    tags = ['myboxh743-' + board.removeprefix('MyboxH743_').replace('_', '-') + '-' + label
            for board in boards]
    values = {'version_label': label, 'prerelease': str(channel != 'stable').lower()}
    if len(boards) == 1:
        values.update(tag=tags[0], title=f'{boards[0]} {version}-r{revision} ({channel})')
        if build_version:
            values['title'] = f'{boards[0]} DEV {build_version} · ArduPilot {version}'
    return tags, values


def check_available(repository, tags, token=''):
    """Reject used tags and abort when GitHub metadata cannot be checked."""
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('Expected a GitHub owner/repository')
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'MYBOXES-release-preflight',
               'X-GitHub-Api-Version': '2022-11-28'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    for tag in tags:
        encoded = quote(tag, safe='')
        for endpoint in ('releases/tags/' + encoded, 'git/ref/tags/' + encoded):
            request = urllib.request.Request(f'https://api.github.com/repos/{repository}/{endpoint}', headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=30):
                    pass
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    continue
                raise RuntimeError(f'Cannot check {tag}: GitHub HTTP {error.code}') from error
            raise ValueError(f'Release or tag {tag} already exists; choose a new revision')


def main():
    """Run the command-line checks before changing or publishing files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--boards', nargs='+', required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--revision', default='1', help='Legacy release index; new releases use --build-version')
    parser.add_argument('--build-version', help='Build semver, independent of upstream version, for example 1.0.1')
    parser.add_argument('--generation', help='Independent DEV generation, eight digits')
    parser.add_argument('--channel', choices=('dev', 'beta', 'stable'), default='dev')
    parser.add_argument('--repository', default=os.environ.get('GITHUB_REPOSITORY', ''))
    args = parser.parse_args()
    tags, values = release_values(args.boards, args.version, args.revision, args.channel, args.generation, args.build_version)
    check_available(args.repository, tags, os.environ.get('GH_TOKEN', ''))
    if os.environ.get('GITHUB_OUTPUT'):
        with Path(os.environ['GITHUB_OUTPUT']).open('a', encoding='utf-8') as output:
            output.writelines(f'{key}={value}\n' for key, value in values.items())
    print('Source version verified; unused tags: ' + ', '.join(tags))


if __name__ == '__main__':
    main()
