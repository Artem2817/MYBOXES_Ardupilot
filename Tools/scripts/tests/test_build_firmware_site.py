#!/usr/bin/env python3
"""Check release routing for current and legacy firmware download models."""
# AP_FLAKE8_CLEAN
import importlib.util
import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
