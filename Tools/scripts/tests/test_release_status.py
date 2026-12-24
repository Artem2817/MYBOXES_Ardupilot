import copy
import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location("release_status", Path(__file__).parents[1] / "release_status.py")
STATUS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STATUS)


class ReleaseStatusTests(unittest.TestCase):
    def test_semver_has_distinct_id_and_preserves_binary_set_on_promotion(self):
        for version in ("1.0.0", "1.0.1"):
            self.setUp()
            self.row["build_version"] = version
            self.row["id"] = f"inav9:mini-v2:inav:dev{version}"
            self.row["tag"] = f"myboxh743-mini-v2-9.1.0-dev{version}"
            self.row["files"][0]["url"] = f'https://github.com/Artem2817/MYBOXES_INAV/releases/download/{self.row["tag"]}/firmware.hex'
            self.row["content_sha256"] = STATUS.content_digest(self.row)
            before = copy.deepcopy(self.row)
            self.promote()
            self.promote("STABLE", "BETA")
            self.assertEqual(self.row["build_version"], version)
            for key in ("id", "tag", "source_commit", "files", "content_sha256"):
                self.assertEqual(self.row[key], before[key])
        for value in ("1.0", "01.0.0", "1.0.0-dev", "1.0.0\n"):
            self.row["build_version"] = value
            self.row["content_sha256"] = STATUS.content_digest(self.row)
            with self.assertRaises(ValueError):
                STATUS.validate(self.registry)

    def setUp(self):
        row = dict(id="inav9:mini-v2:inav:dev1-20261224", platform="inav9", board="mini-v2", vehicle="inav", index=1,
                   hardware_revision="Mini 1.2", status="DEV", history=[], source_commit="a" * 40,
                   version="9.1.0", tag="myboxh743-mini-v2-9.1.0-dev1-20261224", files=[])
        row["files"] = [dict(name="firmware.hex", url="https://github.com/Artem2817/MYBOXES_INAV/releases/download/" + row["tag"] + "/firmware.hex",
                             sha256="b" * 64, size=1, component="firmware", format="hex")]
        row["content_sha256"] = STATUS.content_digest(row)
        self.registry = dict(schema=1, generation="20261224", published_at="2026-12-24T00:00:00Z", variants=[row])
        self.row = row

    def promote(self, target="BETA", source="DEV", verify=lambda item: None):
        return STATUS.promote(self.registry, self.row["id"], source, target, self.row["content_sha256"], "Recorded checks", "Artem2817", verify)

    def test_both_transitions_preserve_exact_artifacts_and_identity(self):
        immutable = self.row["content_sha256"]
        files = copy.deepcopy(self.row["files"])
        self.promote()
        self.promote("STABLE", "BETA")
        self.assertEqual(self.row["status"], "STABLE")
        self.assertEqual(self.row["content_sha256"], immutable)
        self.assertEqual(self.row["files"], files)
        self.assertEqual(len(self.row["history"]), 2)

    def test_no_skipping_or_implicit_promotion(self):
        with self.assertRaises(ValueError):
            self.promote("STABLE")
        self.assertEqual(self.row["status"], "DEV")

    def test_changed_model_or_checksum_is_rejected(self):
        for key, value in (("board", "mini-v2-vib"), ("source_commit", "c" * 40), ("hardware_revision", "Mini 1.3")):
            wrong = copy.deepcopy(self.registry)
            wrong["variants"][0][key] = value
            with self.assertRaises(ValueError):
                STATUS.validate(wrong)

    def test_failed_download_preserves_status_and_history(self):
        def fail(item):
            raise ValueError("SHA mismatch")
        with self.assertRaises(ValueError):
            self.promote(verify=fail)
        self.assertEqual(self.row["status"], "DEV")
        self.assertEqual(self.row["history"], [])

    def test_exact_id_and_expected_digest_required(self):
        for variant_id, checksum in (("all", self.row["content_sha256"]), (self.row["id"], "c" * 64)):
            with self.assertRaises(ValueError):
                STATUS.promote(self.registry, variant_id, "DEV", "BETA", checksum, "checks", "Artem2817", lambda item: None)

    def test_duplicate_and_fabricated_history_rejected(self):
        wrong = copy.deepcopy(self.registry)
        wrong["variants"].append(copy.deepcopy(self.row))
        with self.assertRaises(ValueError):
            STATUS.validate(wrong)
        self.row["status"] = "BETA"
        with self.assertRaises(ValueError):
            STATUS.validate(self.registry)

    def test_catalog_uses_explicit_status(self):
        self.assertEqual(STATUS.catalog(self.registry)["releases"][0]["channel"], "dev")
        self.promote()
        self.assertEqual(STATUS.catalog(self.registry)["releases"][0]["channel"], "beta")


if __name__ == "__main__":
    unittest.main()
