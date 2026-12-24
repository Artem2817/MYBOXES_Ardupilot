"""Keep Pages publication on main while release events trigger it immediately."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import MagicMock

ROOT = Path(__file__).parents[3]
spec = importlib.util.spec_from_file_location('main_refresh', ROOT/'Tools/scripts/request_main_catalog_refresh.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class MainCatalogRefreshTests(unittest.TestCase):
    def test_release_requests_only_the_main_workflow(self):
        opener = MagicMock()
        opener.return_value.__enter__.return_value.status = 204
        module.request_refresh('test-token', module.REPOSITORY, 'release', opener)
        request = opener.call_args.args[0]
        self.assertEqual(request.method, 'POST')
        self.assertTrue(request.full_url.endswith('/actions/workflows/firmware-download-site.yml/dispatches'))
        self.assertEqual(json.loads(request.data), {'ref': 'main'})
        for repository, event in [('other/repo','release'), (module.REPOSITORY,'workflow_dispatch'),
                                  (module.REPOSITORY,'push'), (module.REPOSITORY,'schedule')]:
            with self.assertRaises(ValueError):
                module.request_refresh('test-token', repository, event, opener)
        self.assertEqual(opener.call_count, 1)

    def test_release_does_not_deploy_from_its_protected_tag(self):
        workflow = (ROOT/'.github/workflows/firmware-download-site.yml').read_text()
        relay = workflow.split('  release_refresh:',1)[1].split('  build:',1)[0]
        self.assertIn("if: github.event_name == 'release'", relay)
        self.assertIn('actions: write',relay)
        self.assertIn('ref: main',relay)
        self.assertNotIn('environment:',relay)
        self.assertIn("if: github.event_name != 'release' &&",workflow)
        self.assertIn('group: release-registry-write',workflow)
