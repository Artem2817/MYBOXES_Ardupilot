"""Keep the developer archive separate from active release identities."""
import json
import copy
import importlib.util
from pathlib import Path
import unittest

SITE = Path(__file__).parents[3] / "site/firmware-download"
SPEC = importlib.util.spec_from_file_location('notes_builder', Path(__file__).parents[1] / 'build_firmware_site.py')
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class HistoryCatalogTests(unittest.TestCase):
    def test_exact_public_snapshot_and_downloads(self):
        history = json.loads((SITE / "history-index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(history["releases"]), 75)
        self.assertEqual(sum(len(row["files"]) for row in history["releases"]), 318)
        self.assertEqual(len({(r["platform"], r["tag"]) for r in history["releases"]}), 75)
        for row in history["releases"]:
            self.assertEqual(set(row), {"tag", "platform", "board", "published_at", "source_commit", "upstream_commit", "release_url", "source_url", "files", "changes", "previous_tag"})
            self.assertGreater(len(row["changes"].strip()), 100)
            self.assertRegex(row["source_commit"], r"^[a-f0-9]{40}$")
            for file in row["files"]:
                self.assertEqual(set(file), {"name", "size", "sha256", "url"})
                self.assertRegex(file["sha256"], r"^[a-f0-9]{64}$")
                self.assertTrue(file["url"].startswith("https://github.com/Artem2817/"))
                self.assertIn("/releases/download/" + row["tag"] + "/", file["url"])

    def test_same_hex_packaging_and_status_notes(self):
        rows = json.loads((SITE / "history-index.json").read_text(encoding="utf-8"))["releases"]
        by_tag = {row["tag"]: row for row in rows}
        for row in rows:
            if row["previous_tag"]:
                previous = by_tag[row["previous_tag"]]
                self.assertEqual((row["platform"], row["board"]), (previous["platform"], previous["board"]))
            tag = row["tag"]
            if (row["platform"] == "inav9" and "-r18-" in tag or
                    row["platform"] == "inav10" and "-r20-" in tag or
                    row["platform"] == "inav9" and tag.endswith("-r15")):
                previous_tag = (tag.replace("-r18-", "-r17-") if "-r18-" in tag else
                                tag.replace("-r20-", "-r19-") if "-r20-" in tag else tag + "-dev")
                def hex_sha(item):
                    return {f["sha256"] for f in item["files"] if f["name"].endswith(".hex")}
                self.assertTrue(hex_sha(row))
                self.assertEqual(hex_sha(row), hex_sha(by_tag[previous_tag]))
                self.assertIn("HEX", row["changes"])

    def test_current_notes_required_and_bound_to_binary_set(self):
        registry = json.loads((SITE / "release-registry.json").read_text(encoding="utf-8"))
        catalog = {"releases": registry["variants"]}
        notes = json.loads((SITE / "technical-notes.json").read_text(encoding="utf-8"))
        BUILDER.validate_technical_notes(notes, catalog)
        identity = registry["variants"][0]["id"]
        for mutation in ("missing", "empty", "whitespace", "digest", "source", "extra"):
            broken = copy.deepcopy(notes)
            if mutation == "missing":
                del broken["entries"][identity]
            elif mutation == "extra":
                broken["entries"]["unrelated-board"] = broken["entries"][identity]
            else:
                key, value = {"empty": ("text", ""), "whitespace": ("text", " \n "),
                              "digest": ("content_sha256", "0" * 64), "source": ("source_commit", "0" * 40)}[mutation]
                broken["entries"][identity][key] = value
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                BUILDER.validate_technical_notes(broken, catalog)
        promoted = copy.deepcopy(catalog)
        promoted["releases"][0]["status"] = "STABLE"
        BUILDER.validate_technical_notes(notes, promoted)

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
