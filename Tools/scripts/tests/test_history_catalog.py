"""Keep the developer archive separate from active release identities."""
import json
from pathlib import Path
import unittest

SITE = Path(__file__).parents[3] / "site/firmware-download"


class HistoryCatalogTests(unittest.TestCase):
    def test_exact_public_snapshot_and_downloads(self):
        history = json.loads((SITE / "history-index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(history["releases"]), 75)
        self.assertEqual(sum(len(row["files"]) for row in history["releases"]), 318)
        self.assertEqual(len({(r["platform"], r["tag"]) for r in history["releases"]}), 75)
        for row in history["releases"]:
            self.assertEqual(set(row), {"tag", "platform", "board", "published_at", "source_commit", "upstream_commit", "release_url", "source_url", "files"})
            self.assertRegex(row["source_commit"], r"^[a-f0-9]{40}$")
            for file in row["files"]:
                self.assertEqual(set(file), {"name", "size", "sha256", "url"})
                self.assertRegex(file["sha256"], r"^[a-f0-9]{64}$")
                self.assertTrue(file["url"].startswith("https://github.com/Artem2817/"))
                self.assertIn("/releases/download/" + row["tag"] + "/", file["url"])

    def test_archive_is_not_part_of_current_registry(self):
        current = json.loads((SITE / "release-registry.json").read_text(encoding="utf-8"))
        archive = json.loads((SITE / "history-index.json").read_text(encoding="utf-8"))
        self.assertFalse({r["tag"] for r in archive["releases"]} & {r["tag"] for r in current["variants"]})
        html = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="show-history" type="checkbox"', html)
        self.assertIn('id="history-panel" hidden', html)

    def test_vib_reference_matches_current_hwdef_priority(self):
        root = SITE.parents[1]
        hwdef = (root / "libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_mini_v2_vib/hwdef.dat").read_text()
        self.assertLess(hwdef.index("IMU Invensensev3 SPI:imu_isolated"), hwdef.index("IMU Invensensev3 SPI:imu_main"))
        self.assertIn("define AP_HEATER_IMU_INSTANCE 0", hwdef)
        profile = json.loads((SITE / "reference/mini-v2-vib.json").read_text())
        self.assertEqual([(i["model"], i["spi"], i["cs"]) for i in profile["imus"]], [("ICM-45686", "SPI1", "PA4"), ("ICM-42670", "SPI2", "PB12")])
