"""Keep Vib EKF lanes consistent with the physical IMU and heater order."""
from pathlib import Path
import unittest
import subprocess
import tempfile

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

    def test_six_axis_physical_alignment_uses_actual_ap_math(self):
        hwdef = (HW / 'MyboxH743_mini_v2_vib/hwdef.dat').read_text()
        self.assertIn('IMU Invensensev3 SPI:imu_isolated ROTATION_PITCH_180', hwdef)
        self.assertIn('IMU Invensensev3 SPI:imu_main ROTATION_NONE', hwdef)
        # Extract the real AP rotation body; package mounting maps upper -> lower (-X,+Y,-Z).
        path = ROOT / 'libraries/AP_Math/vector3.cpp'
        source = path.read_text() if path.exists() else subprocess.check_output(
            ['git', '-C', str(ROOT), 'show', 'HEAD:libraries/AP_Math/vector3.cpp'], text=True)
        start = source.index('case ROTATION_PITCH_180: {')
        body = source[start:source.index('}', start)+1]
        code = """#include <cassert>
enum {ROTATION_PITCH_180};
void rotate(float &x,float &y,float &z) { (void)y; switch(0) { """ + body + """ } }
int main() {
 for(int axis=0;axis<3;axis++) for(int sign=-1;sign<=1;sign+=2) {
  float lower[3]={0,0,0};lower[axis]=sign;
  float upper[3]={-lower[0],lower[1],-lower[2]};
  rotate(upper[0],upper[1],upper[2]);
  for(int i=0;i<3;i++) assert(upper[i]==lower[i]);
 }
}
"""
        with tempfile.TemporaryDirectory() as name:
            path=Path(name); (path/'axes.cpp').write_text(code)
            subprocess.run(['g++','-Wall','-Wextra','-Werror',str(path/'axes.cpp'),'-o',str(path/'axes')],check=True)
            subprocess.run([str(path/'axes')],check=True)

    def test_vib_barometer_priority_uses_stock_ap_selection(self):
        defaults=parameters('MyboxH743_mini_v2_vib')
        self.assertEqual(defaults['BARO_PRIMARY'],1)
        self.assertEqual(defaults.get('EK3_AFFINITY',0),0)
        text=subprocess.check_output(['git','-C',str(ROOT),'show','HEAD:libraries/AP_Baro/AP_Baro.cpp'],text=True)
        a=text.index('    // choose primary sensor')
        b=text.index('#if AP_FIELD_ELEVATION_ENABLED',a)
        body=text[a:b]
        code="""#include <cassert>
#include <cstdint>
static bool health[2];
static int _primary_baro=1,_num_sensors=2,_primary=0;
static bool healthy(unsigned i){return i<2&&health[i];}
static void select(){""" + body + """}
int main(){
 health[0]=health[1]=true;select();assert(_primary==1);
 health[1]=false;select();assert(_primary==0&&healthy(_primary));
 health[0]=false;select();assert(!healthy(_primary));
 health[1]=true;select();assert(_primary==1&&healthy(_primary));
 _primary_baro=0;health[0]=true;select();assert(_primary==0);
}
"""
        with tempfile.TemporaryDirectory() as name:
            path=Path(name);(path/'baro.cpp').write_text(code)
            subprocess.run(['g++','-Wall','-Wextra','-Werror',str(path/'baro.cpp'),'-o',str(path/'baro')],check=True)
            subprocess.run([str(path/'baro')],check=True)
