"""Keep Vib EKF lanes consistent with the physical IMU and heater order."""
from pathlib import Path
import unittest

ROOT = Path(__file__).parents[3]
HW = ROOT / 'libraries/AP_HAL_ChibiOS/hwdef'


def parameters(board):
    values = {}
    for line in (HW / board / 'defaults.parm').read_text().splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            key, value = line.split()
            if key in values:
                raise ValueError('duplicate factory parameter')
            values[key] = float(value)
    return values


class MiniFactoryDefaultsTests(unittest.TestCase):
    def test_vib_primary_mask_heater_and_separate_baro_order(self):
        board = 'MyboxH743_mini_v2_vib'
        defaults = parameters(board)
        hwdef = (HW / board / 'hwdef.dat').read_text()
        self.assertEqual(defaults['EK3_PRIMARY'], 0)
        self.assertEqual(defaults['BARO_PRIMARY'], 1)
        self.assertIn('define HAL_EKF_IMU_MASK_DEFAULT 3', hwdef)
        self.assertIn('define AP_HEATER_IMU_INSTANCE 0', hwdef)
        self.assertLess(hwdef.index('IMU Invensensev3 SPI:imu_isolated'), hwdef.index('IMU Invensensev3 SPI:imu_main'))
        self.assertLess(hwdef.index('BARO SPL06 I2C:0:0x76'), hwdef.index('BARO SPL06 I2C:0:0x77'))
        self.assertIn('SPIDEV imu_isolated SPI1 DEVID2 IMU2_CS', hwdef)
        self.assertIn('PA4 IMU2_CS CS', hwdef)
        self.assertIn('PB12 IMU1_CS CS', hwdef)

    def test_shared_factory_ports_and_heater_are_preserved(self):
        for board in ('MyboxH743_mini_v2', 'MyboxH743_mini_v2_vib'):
            defaults = parameters(board)
            self.assertEqual(defaults['BRD_HEAT_TARG'], 40)
            for port, protocol in ((1, 2), (2, 2), (3, 5), (4, 5), (5, -1), (6, 2)):
                self.assertEqual(defaults[f'SERIAL{port}_PROTOCOL'], protocol)
        self.assertNotIn('EK3_PRIMARY', parameters('MyboxH743_mini_v2'))
