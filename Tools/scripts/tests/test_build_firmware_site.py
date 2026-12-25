#!/usr/bin/env python3
"""Check release routing for current and legacy firmware download models."""
# AP_FLAKE8_CLEAN
import importlib.util
import copy
import hashlib
import unittest
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import release_status

SPEC = importlib.util.spec_from_file_location('firmware_site', Path(__file__).parents[1] / 'build_firmware_site.py')
SITE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SITE)


class FirmwareCatalogTests(unittest.TestCase):
    """Keep variants separated without dropping existing public releases."""

    @staticmethod
    def release(variant, channel='dev'):
        """Create one representative release payload."""
        suffix = '' if channel == 'stable' else '-' + channel
        tag = f'myboxh743-{variant}-4.7.1-r1{suffix}'
        return {'tag_name': tag, 'html_url': f'https://github.com/example/repo/releases/tag/{tag}',
                'prerelease': channel != 'stable', 'assets': []}

    def test_diagnostic_index_requires_all_boards_and_own_release_urls(self):
        source = Path(__file__).resolve().parents[3] / "site/firmware-download/diagnostic-index.json"
        index = json.loads(source.read_text(encoding="utf-8"))
        self.assertEqual(SITE.validate_diagnostics(index, "Artem2817/MYBOXES_Diag")["version"], "0.3.20")
        index["profiles"][0]["file"] = "https://example.com/wrong.hex"
        with self.assertRaisesRegex(ValueError, "download"):
            SITE.validate_diagnostics(index, "Artem2817/MYBOXES_Diag")
        index["profiles"].pop()
        with self.assertRaisesRegex(ValueError, "matrix"):
            SITE.validate_diagnostics(index, "Artem2817/MYBOXES_Diag")

    def test_diagnostic_roles_cannot_be_swapped_or_tester_omitted(self):
        source = Path(__file__).resolve().parents[3] / "site/firmware-download/diagnostic-index.json"
        index = json.loads(source.read_text(encoding="utf-8"))
        for change, error in [(lambda x: x.pop("tester"), "tester"),
                              (lambda x: x["profiles"][0].update(file=x["tester"]["file"]), "role/profile"),
                              (lambda x: x["profiles"][0].update(file=x["profiles"][0]["file"].replace("-DUT-", "-Tester-")), "role/profile"),
                              (lambda x: x["tester"].update(sha256=""), "checksum")]:
            modified = json.loads(json.dumps(index))
            change(modified)
            with self.assertRaisesRegex(ValueError, error):
                SITE.validate_diagnostics(modified, "Artem2817/MYBOXES_Diag")

    def test_output_cannot_erase_or_nest_the_source_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp)
            source = parent / "source"
            source.mkdir()
            sentinel = source / "index.html"
            sentinel.write_text("preserve source")
            for output in (parent, source, source / "nested"):
                argv = ["build_firmware_site.py", "--repository", "example/repo",
                        "--source", str(source), "--output", str(output)]
                with self.subTest(output=output), patch("sys.argv", argv), patch.object(SITE, "build_catalog") as catalog:
                    with self.assertRaisesRegex(ValueError, "must not contain"):
                        SITE.main()
                    catalog.assert_not_called()
                self.assertEqual(sentinel.read_text(), "preserve source")

    def test_sibling_output_builds_without_changing_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            source.mkdir()
            (source / "index.html").write_text("source")
            output = Path(temp) / "output"
            argv = ["build_firmware_site.py", "--repository", "example/repo",
                    "--source", str(source), "--output", str(output)]
            with patch("sys.argv", argv), patch.object(SITE, "build_catalog", return_value={"releases": []}):
                SITE.main()
                SITE.main()
            self.assertEqual((source / "index.html").read_text(), "source")
            self.assertTrue((output / ".nojekyll").exists())
            self.assertEqual(json.loads((output / "firmware-index.json").read_text()), {"releases": []})

    def test_all_models_and_channels(self):
        """New variant tags must not match the legacy Mini/Pro names."""
        for variant, name in SITE.BOARD_NAMES.items():
            for channel in ('dev', 'beta', 'stable'):
                with self.subTest(variant=variant, channel=channel):
                    result = SITE.normalize_release(self.release(variant, channel))
                    self.assertEqual(result['board'], variant)
                    self.assertEqual(result['board_name'], name)
                    self.assertEqual(result['channel'], channel)

    def test_release_notes_preserved_and_bounded(self):
        """Both cached and live catalogs retain the author's description."""
        release = self.release('mini')
        release['body'] = 'Изменения: обновлён драйвер.' * 1000
        result = SITE.normalize_release(release)
        self.assertEqual(result['notes'], release['body'][:12000])

    def test_hidden_and_unrelated_releases(self):
        """Drafts and unrelated tags must not enter the download catalog."""
        release = self.release('mini-v2')
        release['draft'] = True
        self.assertIsNone(SITE.normalize_release(release))
        self.assertIsNone(SITE.normalize_release(self.release('mini-v3')))

    def test_asset_roles(self):
        """Both new models retain every vehicle, bootloader and metadata link."""
        for board in ('MyboxH743_mini_v2', 'MyboxH743_mini_v2_vib'):
            for vehicle in ('copter', 'plane', 'rover'):
                for extension in ('apj', 'bin', 'hex'):
                    name = f'{board}-{vehicle}-myboxh743-mini-v2-4.7.1-r1-dev.{extension}'
                    result = SITE.classify_asset({'name': name, 'browser_download_url': 'https://example.com/file'})
                    self.assertEqual((result['component'], result['vehicle'], result['format']),
                                     ('vehicle', vehicle, extension))
            result = SITE.classify_asset({'name': f'{board}-bootloader-version.bin',
                                          'browser_download_url': 'https://example.com/bl'})
            self.assertEqual(result['component'], 'bootloader')


    def inav_release(self, variant):
        """Create an INAV release with the published layout."""
        release = self.release(variant)
        release['tag_name'] = f'myboxh743-{variant}-9.1.0-r1-dev'
        names = [f'inav_9.1.0_{SITE.INAV_TARGETS[variant]}.hex', 'manifest.json', 'SHA256SUMS.txt']
        release['assets'] = [{'name': name, 'browser_download_url': f'https://example.com/{name}'}
                             for name in names]
        return release

    def test_inav_keeps_only_board_hex_and_metadata(self):
        """Every Mini revision links its own HEX and has no vehicle split."""
        for variant in SITE.INAV_TARGETS:
            with self.subTest(variant=variant):
                release = self.inav_release(variant)
                release['assets'].append({'name': 'other.hex', 'browser_download_url': 'https://example.com/other'})
                result = SITE.normalize_release(release, 'inav')
                self.assertEqual((result['firmware'], result['board'], result['bench_only']), ('inav', variant, True))
                self.assertEqual([asset['component'] for asset in result['assets']], ['firmware', 'metadata', 'metadata'])
                self.assertIsNone(result['assets'][0]['vehicle'])

    def test_stable_inav_is_not_marked_bench_only(self):
        """Promoted HEX retains board routing and receives a stable badge."""
        for variant in SITE.INAV_TARGETS:
            release = self.inav_release(variant)
            release['tag_name'] = f'myboxh743-{variant}-9.1.0-r15'
            release['prerelease'] = False
            result = SITE.normalize_release(release, 'inav')
            self.assertEqual(result['channel'], 'stable')
            self.assertFalse(result['bench_only'])
            self.assertEqual(result['revision'], 15)

    def test_inav_omits_incomplete_or_mismatched_downloads(self):
        """Never offer a HEX for the wrong revision or an incomplete release."""
        release = self.inav_release('mini-v2')
        release['assets'][0]['state'] = 'new'
        self.assertIsNone(SITE.normalize_release(release, 'inav'))
        release = self.inav_release('mini-v2')
        release['assets'][0]['name'] = 'inav_9.1.0_MYBOXH743MINI.hex'
        self.assertIsNone(SITE.normalize_release(release, 'inav'))
        release = self.inav_release('mini-v2')
        release['assets'].pop()
        self.assertIsNone(SITE.normalize_release(release, 'inav'))
        self.assertIsNone(SITE.normalize_release(self.release('pro'), 'inav'))


    def test_release_listing_recovers_missing_published_tags(self):
        listed = self.inav_release('mini')
        recovered = self.inav_release('mini-v2')
        missing = self.inav_release('mini-v2-vib')
        refs = [{'ref': 'refs/tags/' + r['tag_name']} for r in (listed, recovered, missing)]
        refs.append({'ref': 'refs/tags/unrelated'})
        with patch.object(SITE, 'github_get', side_effect=[
                ([listed], {}), (refs, {}), (recovered, {}), (None, {})]) as get:
            releases = SITE.load_releases('example/inav', '')
        self.assertEqual(releases, [listed, recovered])
        self.assertEqual(get.call_count, 4)
        self.assertTrue(get.call_args.kwargs['allow_missing'])


    def test_v1_duplicate_releases_are_archived_without_hiding_v2(self):
        releases = []
        for board, revision in (("mini", 15), ("mini", 17), ("mini-v2", 18), ("mini-v2-vib", 18)):
            release = self.inav_release(board)
            release["tag_name"] = f"myboxh743-{board}-9.1.0-r{revision}-dev"
            releases.append(release)
        with patch.object(SITE, "load_releases", side_effect=[[], releases]):
            catalog = SITE.build_catalog("example/ardupilot", "", "example/inav")
        self.assertEqual({(r["board"], r["revision"]) for r in catalog["releases"]},
                         {("mini", 15), ("mini-v2", 18), ("mini-v2-vib", 18)})
        self.assertEqual(len(catalog["archived_releases"]), 2)

    def test_catalog_preserves_both_repositories(self):
        """The same board appears separately for ArduPilot and INAV."""
        with patch.object(SITE, 'load_releases', side_effect=[[self.release('mini-v2')], [self.inav_release('mini-v2')]]):
            catalog = SITE.build_catalog('example/ardupilot', '', 'example/inav')
        self.assertEqual(catalog['repositories'], {
            'ardupilot': 'https://github.com/example/ardupilot',
            'inav': 'https://github.com/example/inav',
        })
        self.assertEqual({(row['board'], row['firmware']) for row in catalog['releases']},
                         {('mini-v2', 'ardupilot'), ('mini-v2', 'inav')})


class ManifestBuildTimeTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).parents[3] / 'site/firmware-download/release-registry.json'
        self.registry = json.loads(path.read_text(encoding='utf-8'))
        self.data, self.calls = {}, []
        for row in self.registry['variants']:
            name = ('MyboxH743_' + row['board'].replace('-', '_') + '-' + row['tag'] + '-manifest.json'
                    if row['platform'] == 'ardupilot' else 'manifest.json')
            item = next(f for f in row['files'] if f['name'] == name)
            if item['url'] not in self.data:
                manifest = dict(release=row['tag'], git_commit=row['source_commit'], version=row['version'])
                if row['platform'] == 'ardupilot':
                    manifest.update(board='MyboxH743_' + row['board'].replace('-', '_'),
                                    source_version=row['version'], vehicles=['copter', 'plane', 'rover'],
                                    built_at_utc='2026-01-02T03:04:05.123456+03:00')
                else:
                    manifest.update(board=row['board'], inav_major=int(row['platform'][4:]),
                                    built_at_utc='2099-01-01T00:00:00Z',  # Wrong INAV path must be ignored.
                                    build=dict(commit=row['source_commit'], built_at_utc='2026-02-03T04:05:06Z'))
                self.data[item['url']] = json.dumps(manifest).encode()
            item.update(size=len(self.data[item['url']]), sha256=self.sha(self.data[item['url']]))
            row.update(status='DEV', history=[])
            row['content_sha256'] = release_status.content_digest(row)
        self.catalog = release_status.catalog(self.registry)

    @staticmethod
    def sha(content):
        return hashlib.sha256(content).hexdigest()

    def download(self, url, size):
        self.calls.append((url, size))
        return self.data[url]

    def row(self, platform='ardupilot'):
        return next(r for r in self.catalog['releases'] if r['platform'] == platform)

    def manifest_item(self, row):
        return next(f for f in row['files'] if f['name'].endswith('manifest.json'))

    def change_manifest(self, row, change):
        item = self.manifest_item(row)
        manifest = json.loads(self.data[item['url']])
        change(manifest)
        content = json.dumps(manifest).encode()
        self.data[item['url']] = content
        for candidate in self.catalog['releases']:
            for file in candidate['files']:
                if file['url'] == item['url']:
                    file.update(size=len(content), sha256=self.sha(content))

    def test_ten_variants_use_six_verified_manifests_without_mutating_registry(self):
        before = copy.deepcopy(self.catalog)
        result = SITE.add_build_times(self.catalog, self.download)
        self.assertEqual(len(result['releases']), 10)
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(len({url for url, _ in self.calls}), 6)
        self.assertEqual(self.catalog, before)
        self.assertTrue(all('built_at_utc' not in r for r in self.registry['variants']))
        for row in result['releases']:
            expected = '2026-01-02T00:04:05.123456Z' if row['platform'] == 'ardupilot' else '2026-02-03T04:05:06Z'
            self.assertEqual(row['built_at_utc'], expected)
            self.assertNotEqual(row['built_at_utc'], row['published_at'])

    def test_timezone_is_mandatory_and_normalized_to_utc(self):
        self.assertEqual(SITE.utc_build_time('2026-01-02T01:00:00+05:30'), '2026-01-01T19:30:00Z')
        self.assertEqual(SITE.utc_build_time('2026-01-02T01:00:00-04:00'), '2026-01-02T05:00:00Z')
        for value in (None, '', '2026-01-01', '2026-01-01T00:00:00', '2026-02-30T00:00:00Z',
                      '2026-01-01T00:00:00+00:60', '2026-01-01T00:00:00+24:00', '2026-01-01 00:00:00Z'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                SITE.utc_build_time(value)

    def test_release_source_model_and_nested_inav_identity_are_checked(self):
        for platform, field, value in [('ardupilot', 'release', 'other-tag'), ('ardupilot', 'git_commit', 'f' * 40),
                                       ('ardupilot', 'board', 'MyboxH743_mini'), ('ardupilot', 'source_version', '4.8.0'),
                                       ('inav9', 'board', 'mini'), ('inav10', 'inav_major', 9),
                                       ('inav10', 'build', {'commit': 'f' * 40, 'built_at_utc': '2026-01-01T00:00:00Z'})]:
            with self.subTest(platform=platform, field=field):
                self.setUp()
                self.change_manifest(self.row(platform), lambda m: m.update({field: value}))
                with self.assertRaises(ValueError):
                    SITE.add_build_times(self.catalog, self.download)

    def test_missing_build_date_never_falls_back_to_publication_or_inav_root(self):
        for platform in ('ardupilot', 'inav9', 'inav10'):
            self.setUp()
            self.change_manifest(self.row(platform), lambda m: (m if platform == 'ardupilot' else m['build']).pop('built_at_utc'))
            with self.subTest(platform=platform), self.assertRaises(ValueError):
                SITE.add_build_times(self.catalog, self.download)

    def test_untrusted_paths_descriptors_and_duplicate_manifests_are_rejected(self):
        mutations = [lambda r, f: f.update(url=f['url'].replace('github.com', 'example.com')),
                     lambda r, f: f.update(url=f['url'].replace('Artem2817/', 'other/')),
                     lambda r, f: f.update(url=f['url'].replace(r['tag'], 'other-tag')),
                     lambda r, f: f.update(size=0), lambda r, f: f.update(size=True),
                     lambda r, f: f.update(size=SITE.MANIFEST_LIMIT + 1), lambda r, f: f.update(sha256='x' * 64),
                     lambda r, f: r['files'].append(copy.deepcopy(f)), lambda r, f: r['files'].remove(f)]
        for index, mutation in enumerate(mutations):
            self.setUp(); row = self.row(); mutation(row, self.manifest_item(row))
            with self.subTest(index=index), self.assertRaises(ValueError):
                SITE.add_build_times(self.catalog, self.download)
            self.assertEqual(self.calls, [])

    def test_size_hash_json_and_conflicting_shared_manifest_are_checked(self):
        for change in (lambda b: b[:-1], lambda b: b + b'x', lambda b: bytes([b[0] ^ 1]) + b[1:]):
            self.setUp(); item = self.manifest_item(self.row())
            self.data[item['url']] = change(self.data[item['url']])
            with self.assertRaisesRegex(ValueError, 'size or SHA'):
                SITE.add_build_times(self.catalog, self.download)
        self.setUp(); item = self.manifest_item(self.row())
        self.data[item['url']] = b'not-json'
        for row in self.catalog['releases']:
            for file in row['files']:
                if file['url'] == item['url']:
                    file.update(size=8, sha256=self.sha(b'not-json'))
        with self.assertRaises(ValueError):
            SITE.add_build_times(self.catalog, self.download)
        self.setUp()
        shared = [r for r in self.catalog['releases'] if r['platform'] == 'ardupilot' and r['board'] == 'mini-v2']
        self.manifest_item(shared[1])['sha256'] = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            SITE.add_build_times(self.catalog, self.download)

    def test_public_download_and_redirects_have_no_token_or_cookie(self):
        response = MagicMock(); response.read.return_value = b'content'
        opener = MagicMock(); opener.open.return_value.__enter__.return_value = response
        url = self.manifest_item(self.row())['url']
        with patch.dict(os.environ, {'GH_TOKEN': 'private-test-token'}), \
                patch.object(SITE.urllib.request, 'build_opener', return_value=opener):
            self.assertEqual(SITE.download_manifest(url, 7), b'content')
        request = opener.open.call_args.args[0]
        self.assertFalse(request.has_header('Authorization')); self.assertFalse(request.has_header('Cookie'))
        response.read.assert_called_once_with(8)
        original = urllib.request.Request(url, headers={'Authorization': 'private-test-token', 'Cookie': 'private-cookie'})
        redirect = SITE.ManifestRedirect().redirect_request(original, None, 302, 'Found', {},
                                                           'https://release-assets.githubusercontent.com/asset?signature=public')
        self.assertFalse(redirect.has_header('Authorization')); self.assertFalse(redirect.has_header('Cookie'))
        for target in ('http://github.com/file', 'https://example.com/file', 'https://github.com.example.com/file',
                       'https://user@github.com/file', 'https://github.com:444/file'):
            with self.subTest(target=target), self.assertRaises(ValueError):
                SITE.ManifestRedirect().redirect_request(original, None, 302, 'Found', {}, target)

    def test_status_changes_preserve_build_time_and_next_version_is_fetched_fresh(self):
        first = SITE.add_build_times(self.catalog, self.download)
        row = self.registry['variants'][0]
        release_status.promote(self.registry, row['id'], 'DEV', 'BETA', row['content_sha256'],
                               'Host fixture', 'Artem2817', verify=lambda _: None)
        promoted = SITE.add_build_times(release_status.catalog(self.registry), self.download)
        self.assertEqual(promoted['releases'][0]['built_at_utc'], first['releases'][0]['built_at_utc'])
        self.assertEqual(promoted['releases'][0]['status'], 'BETA')
        future = copy.deepcopy(self.row('inav9'))
        old_base = f'https://github.com/Artem2817/MYBOXES_INAV/releases/download/{future["tag"]}/'
        future.update(tag=f'myboxh743-{future["board"]}-{future["version"]}-dev9.8.7', source_commit='e' * 40)
        new_base = f'https://github.com/Artem2817/MYBOXES_INAV/releases/download/{future["tag"]}/'
        for file in future['files']:
            file['url'] = file['url'].replace(old_base, new_base)
        manifest = dict(release=future['tag'], git_commit=future['source_commit'], board=future['board'],
                        version=future['version'], inav_major=9,
                        build=dict(commit=future['source_commit'], built_at_utc='2026-12-25T01:02:03+00:00'))
        item = self.manifest_item(future); content = json.dumps(manifest).encode()
        item.update(size=len(content), sha256=self.sha(content)); self.data[item['url']] = content
        result = SITE.add_build_times({'releases': [future]}, self.download)
        self.assertEqual(result['releases'][0]['built_at_utc'], '2026-12-25T01:02:03Z')
        self.assertEqual(self.calls[-1][0], item['url'])

    def test_registry_cli_enriches_only_output_and_failure_preserves_previous_output(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name); source = root / 'source'; source.mkdir()
            (source / 'index.html').write_text('source')
            notes = {'schema': 1, 'entries': {r['id']: dict(content_sha256=r['content_sha256'],
                      source_commit=r['source_commit'], text='Fixture annotation') for r in self.registry['variants']}}
            (source / 'technical-notes.json').write_text(json.dumps(notes))
            registry = root / 'registry.json'; registry.write_text(json.dumps(self.registry))
            original = registry.read_bytes(); output = root / 'output'
            argv = ['build_firmware_site.py', '--repository', 'Artem2817/MYBOXES_Ardupilot',
                    '--source', str(source), '--output', str(output), '--registry', str(registry)]
            with patch('sys.argv', argv), patch.object(SITE, 'download_manifest', side_effect=self.download):
                SITE.main()
            built = (output / 'firmware-index.json').read_bytes()
            self.assertTrue(all('built_at_utc' in r for r in json.loads(built)['releases']))
            self.assertEqual(registry.read_bytes(), original)
            with patch('sys.argv', argv), patch.object(SITE, 'download_manifest', side_effect=OSError('offline')):
                with self.assertRaises(OSError):
                    SITE.main()
            self.assertEqual((output / 'firmware-index.json').read_bytes(), built)
            self.assertEqual(registry.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
