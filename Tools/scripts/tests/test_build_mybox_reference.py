"""Keep the website's flight pin tables tied to the active HWDEF, not diagnostics."""
# AP_FLAKE8_CLEAN
import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('mybox_reference', Path(__file__).parents[1] / 'build_mybox_reference.py')
reference = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reference)


class FlightReferenceTests(unittest.TestCase):
    """Keep published pin assignments aligned with flight HWDEF."""

    def test_site_tables_match_the_active_board_matrix(self):
        """Verify site tables match the active board matrix."""
        self.assertEqual(reference.update_references(reference.ROOT), [])

    def test_changed_pins_and_line_numbers_replace_old_snapshot(self):
        """Verify changed pins and line numbers replace old snapshot."""
        profile = {'imus': [{'model': 'curated part'}],
                   'outputs': [{'channel': 1, 'pin': 'PB0', 'timer': 'TIM3_CH3', 'connector': 'J10/14'}]}
        hwdef = '# new source\nPA0 TIM2_CH1 TIM2 PWM(1) GPIO(50)\nPA11 OTG_FS_DM OTG1\n'
        updated = reference.reference_from_hwdef(profile, 'MyboxH743_mini_v2', 'current/hwdef.dat', hwdef)
        self.assertEqual(updated['outputs'][0]['pin'], 'PA0')
        self.assertEqual(updated['outputs'][0]['source'], 'current/hwdef.dat:2')
        self.assertEqual(updated['outputs'][0]['connector'], 'J10/14')
        self.assertEqual(updated['imus'], profile['imus'])
        self.assertEqual(profile['outputs'][0]['pin'], 'PB0')

    def test_partial_inherited_or_duplicate_tables_are_not_written(self):
        """Verify partial inherited or duplicate tables are not written."""
        for text in ('include other/hwdef.dat\n', 'undef PA0\n',
                     'PA0 TIM2_CH1 TIM2 PWM(1)\nPA0 USART2_TX USART2\n',
                     'PA0 TIM2_CH1 TIM2 PWM(1)\nPA1 TIM2_CH2 TIM2 PWM(1)\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                reference.reference_from_hwdef({}, 'board', 'hwdef.dat', text)


if __name__ == '__main__':
    unittest.main()
