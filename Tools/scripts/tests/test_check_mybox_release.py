"""Release preflight must fail before compilation or any GitHub write."""
# AP_FLAKE8_CLEAN
import importlib.util
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location('mybox_preflight', SCRIPTS / 'check_mybox_release.py')
preflight = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preflight)


class ReleasePreflightTests(unittest.TestCase):
    """Exercise pre-build version and immutable-tag checks."""

    def test_semver_builds_have_unique_tags_separate_from_upstream(self):
        with patch.object(preflight, 'source_version'):
            for value in ('1.0.0', '1.0.1'):
                tags, values = preflight.release_values(['MyboxH743_mini_v2'], '4.7.1', '1', 'dev', build_version=value)
                self.assertEqual(tags, ['myboxh743-mini-v2-4.7.1-dev' + value])
                self.assertEqual(values['version_label'], '4.7.1-dev' + value)
            for value, channel in [('01.0.0', 'dev'), ('1.0', 'dev'), ('1.0.1', 'stable')]:
                with self.assertRaises(ValueError):
                    preflight.release_values(['MyboxH743_mini_v2'], '4.7.1', '1', channel, build_version=value)

    def test_current_dev_generation_does_not_reuse_legacy_tags(self):
        with patch.object(preflight, 'source_version'):
            tags, values = preflight.release_values(['MyboxH743_mini_v2'], '4.7.1', '2', 'dev', '20261224')
        self.assertEqual(tags, ['myboxh743-mini-v2-4.7.1-dev2-20261224'])
        self.assertEqual(values['version_label'], '4.7.1-dev2-20261224')
        with patch.object(preflight, 'source_version'), self.assertRaises(ValueError):
            preflight.release_values(['MyboxH743_mini_v2'], '4.7.1', '2', 'stable', '20261224')

    def test_board_matrix_source_version_and_channel(self):
        """Verify board matrix source version and channel."""
        boards = ['MyboxH743_mini_v2', 'MyboxH743_mini_v2_vib']
        with patch.object(preflight, 'source_version') as version:
            tags, values = preflight.release_values(boards, '4.7.1', '4', 'dev')
        version.assert_called_once_with(['copter', 'plane', 'rover'], '4.7.1')
        self.assertEqual(tags, ['myboxh743-mini-v2-4.7.1-r4-dev', 'myboxh743-mini-v2-vib-4.7.1-r4-dev'])
        self.assertEqual(values, {'version_label': '4.7.1-r4-dev', 'prerelease': 'true'})
        with patch.object(preflight, 'source_version'):
            tags, values = preflight.release_values(['MyboxH743_pro'], '4.7.1', '2', 'stable')
        self.assertEqual(tags, ['myboxh743-pro-4.7.1-r2'])
        self.assertEqual(values['prerelease'], 'false')

    def test_invalid_selection_and_version_fail_before_network(self):
        """Verify invalid selection and version fail before network."""
        for boards, version, revision, channel in [
                (['other'], '4.7.1', '1', 'dev'),
                (['MyboxH743_mini'] * 2, '4.7.1', '1', 'dev'),
                (['MyboxH743_mini'], '4.7.1', '0', 'dev'),
                (['MyboxH743_mini'], '4.7.1', '01', 'dev'),
                (['MyboxH743_mini'], '4.7.1\nother', '1', 'dev'),
                (['MyboxH743_mini'], '4.7.1', '1', 'other')]:
            with self.subTest(boards=boards, version=version, revision=revision, channel=channel):
                with self.assertRaises(ValueError):
                    preflight.release_values(boards, version, revision, channel)
        with self.assertRaisesRegex(ValueError, 'source is'):
            preflight.release_values(['MyboxH743_mini'], '99.0.0', '1', 'dev')

    @staticmethod
    def missing():
        """Return an explicit GitHub not-found response."""
        return urllib.error.HTTPError('https://api.github.com/unused', 404, 'not found', {}, None)

    def test_tag_without_release_is_already_used(self):
        """Verify tag without release is already used."""
        with patch.object(preflight.urllib.request, 'urlopen', side_effect=[self.missing(), MagicMock()]):
            with self.assertRaisesRegex(ValueError, 'already exists'):
                preflight.check_available('example/repo', ['myboxh743-mini-4.7.1-r3-dev'])

    def test_only_404_is_available_api_failures_abort(self):
        """Verify only 404 is available api failures abort."""
        with patch.object(preflight.urllib.request, 'urlopen', side_effect=[self.missing(), self.missing()]) as request:
            preflight.check_available('example/repo', ['unused'])
        self.assertEqual(request.call_count, 2)
        for status in (401, 403, 429, 500):
            failure = urllib.error.HTTPError('https://api.github.com/unused', status, 'failure', {}, None)
            with patch.object(preflight.urllib.request, 'urlopen', side_effect=failure):
                with self.assertRaisesRegex(RuntimeError, str(status)):
                    preflight.check_available('example/repo', ['unused'])


if __name__ == '__main__':
    unittest.main()
