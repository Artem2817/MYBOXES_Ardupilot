#!/usr/bin/env python3
"""Relay a release event to the main-only Pages deployment entry point."""
# AP_FLAKE8_CLEAN
import json
import os
import urllib.request


REPOSITORY = 'Artem2817/MYBOXES_Ardupilot'


def request_refresh(token, repository, event, opener=urllib.request.urlopen):
    if repository != REPOSITORY or event != 'release' or not token:
        raise ValueError('Expected the owner repository release event and workflow token')
    request = urllib.request.Request(
        f'https://api.github.com/repos/{REPOSITORY}/actions/workflows/firmware-download-site.yml/dispatches',
        data=json.dumps({'ref': 'main'}).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                 'User-Agent': 'MYBOXES-catalog-refresh', 'Content-Type': 'application/json'})
    with opener(request, timeout=30) as response:
        if response.status != 204:
            raise RuntimeError('Main catalog refresh request was rejected')


if __name__ == '__main__':
    request_refresh(os.environ.get('GH_TOKEN'), os.environ.get('GITHUB_REPOSITORY'),
                    os.environ.get('GITHUB_EVENT_NAME'))
    print('Requested a catalog refresh from main; release tags and files are unchanged')
