"""Compile the actual AP heater/controller fragments with virtual GPIO and AP state."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).parents[3]


def function(text, signature):
    start = text.index(signature)
    brace = text.index('{', start)
    end, depth = brace + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


PREFIX = r'''
#include <cassert>
#include <cmath>
#include <cstdint>
#include <climits>
#include <mutex>
#include <cstdio>
#include <initializer_list>
#include "MyboxVibHeaterGuard.h"
#define HAL_HAVE_IMU_HEATER 1
#define HAL_WITH_IO_MCU 0
#define HAL_LOGGING_ENABLED 0
#define HAL_HEATER_GPIO_PIN 80
#define HAL_HEATER_GPIO_ON 1
#define JOIN_(a,b) a##b
#define JOIN(a,b) JOIN_(a,b)
#define WITH_SEMAPHORE(m) std::lock_guard<std::mutex> JOIN(lock_,__LINE__)(m)
#define FUNCTOR_BIND_MEMBER(...) 0
static uint32_t clock_ms;
namespace AP_HAL { static uint32_t millis(){return clock_ms;} }
static float constrain_float(float v,float a,float b){return v<a?a:v>b?b:v;}
static int16_t constrain_int16(int16_t v,int16_t a,int16_t b){return v<a?a:v>b?b:v;}
static uint16_t get_random16(){return 0;}
struct Parameter { int8_t v=40; int8_t get() const{return v;} operator int8_t() const{return v;} };
struct AC_PI {
 float kP=200,kI=.3f,imax=70,integrator=0,output_P=0;
 float update(float,float,float); void reset();
};
struct GPIO {bool on=false;unsigned writes=0;void write(int pin,bool v){assert(pin==80);on=v;writes++;}} gpio;
struct Util {void set_imu_target_temp(int8_t*){} void set_imu_temp(float){}} util;
struct Scheduler {unsigned registered=0;void register_timer_process(int){registered++;}} scheduler;
static struct {GPIO*gpio=&::gpio;Util*util=&::util;Scheduler*scheduler=&::scheduler;}hal;
struct AP_AHRS {
 static AP_AHRS *current;uint8_t gyro=0,accel=0;
 static AP_AHRS*get_singleton(){return current;}
 uint8_t get_primary_gyro_index()const{return gyro;}
 uint8_t get_primary_accel_index()const{return accel;}
};
AP_AHRS*AP_AHRS::current=nullptr;
struct AP_BoardConfig {
 struct {AC_PI pi_controller;Parameter imu_target_temperature;uint32_t last_update_ms=0;uint16_t count=0;
  float sum=0,output=0;uint32_t last_log_ms=0;float temperature=0;}heater;
 mutable std::mutex mybox_heater_sem;
 MyboxVibHeaterGuard mybox_heater_guard{0x003b020aU};uint32_t mybox_heater_last_check_ms=0;
 void set_imu_temp(float);
 void mybox_vib_heater_init();void mybox_vib_heater_off();void mybox_vib_heater_check();
 void mybox_vib_temperature(uint8_t,uint8_t,uint32_t,uint32_t,float,uint32_t,bool,bool);
 uint8_t mybox_vib_heater_reason()const;
 MyboxVibHeaterGuard::Reason mybox_vib_heater_reason_locked()const;
};
'''

TESTS = r'''
static constexpr uint32_t upper=0x003b020aU,lower=0x003b0112U;
static void off(AP_BoardConfig&b){assert(!gpio.on&&b.heater.output==0&&b.heater.sum==0&&b.heater.count==0);assert(b.heater.pi_controller.integrator==0&&b.heater.pi_controller.output_P==0);}
static void sample(AP_BoardConfig&b,uint32_t acquired,bool valid=true,bool healthy=true,float t=25){b.mybox_vib_temperature(0,0,upper,upper,t,acquired,valid,healthy);}
static void warm(AP_BoardConfig&b){clock_ms+=1000;sample(b,clock_ms);clock_ms+=5;sample(b,clock_ms);assert(gpio.on&&b.heater.output==100);}
int main(){
#ifdef MYBOX_VIB_HEATER_SAFETY
 { AP_BoardConfig b;clock_ms=1000;b.mybox_vib_heater_init();assert(scheduler.registered);off(b);
   b.mybox_vib_temperature(0,0,lower,lower,25,clock_ms,true,true);off(b); // Backup renumbered to slot 0.
   clock_ms+=10;gpio.on=true;b.mybox_vib_heater_check();off(b); }
 { AP_BoardConfig b;clock_ms=1000;b.mybox_vib_heater_init();gpio.on=true;clock_ms+=10;b.mybox_vib_heater_check();off(b); } // Neither sensor.
 { AP_BoardConfig b;clock_ms=1000;AP_AHRS::current=nullptr;b.mybox_vib_heater_init();warm(b); } // No EKF warmup dependency.
 AP_AHRS ahrs;AP_AHRS::current=&ahrs;
 { AP_BoardConfig b;clock_ms=1000;b.mybox_vib_heater_init();warm(b);b.heater.pi_controller.integrator=55;
   ahrs.gyro=ahrs.accel=1;clock_ms+=1;sample(b,clock_ms);off(b); // Selection changed despite live temperature.
   for(unsigned i=0;i<1000;i++){clock_ms+=10;sample(b,clock_ms);off(b);}
   ahrs.gyro=ahrs.accel=0;warm(b); // Only a confirmed stock selection return permits recovery.
   sample(b,clock_ms,true,false);off(b);warm(b);
   ahrs.gyro=ahrs.accel=1;clock_ms+=10;b.mybox_vib_heater_check();off(b); // No temperature callback needed.
   ahrs.gyro=ahrs.accel=0;warm(b);
   const auto acquired=clock_ms;
   for(unsigned i=0;i<510;i++){clock_ms++;sample(b,acquired);}
   off(b); // Re-published cached temperature is not a new sample.
   warm(b);clock_ms+=510;b.mybox_vib_heater_check();off(b); // Complete callback loss.
   gpio.on=true;clock_ms+=10;b.mybox_vib_heater_check();off(b); // Periodic LOW enforcement.
   for(float t : {NAN,INFINITY,-41.0f,65.0f}){sample(b,clock_ms,true,true,t);off(b);}
   warm(b);b.heater.imu_target_temperature.v=-1;clock_ms+=10;b.mybox_vib_heater_check();off(b);
   b.heater.imu_target_temperature.v=40;warm(b);
   sample(b,clock_ms,false);off(b);
   assert(b.heater.pi_controller.kP==200&&b.heater.pi_controller.kI==.3f&&b.heater.pi_controller.imax==70);
 }
 { MyboxVibHeaterGuard g(upper);uint32_t now=0xfffffff0U;g.observe(now,0,0,upper,upper,25,now,true,true);
   assert(g.reason(20,true,0,0)==MyboxVibHeaterGuard::Reason::Ready);
   assert(g.reason(600,true,0,0)==MyboxVibHeaterGuard::Reason::Stale); }
 puts("Vib: physical identity, cold backup/no sensors, first sample before EKF, live/cached/missing temperatures, hot selection, health, periodic LOW, PI reset, stock recovery, wrap passed");
#else
 AP_BoardConfig b;clock_ms=1000;b.set_imu_temp(25);clock_ms+=5;b.set_imu_temp(25);
 assert(gpio.on&&b.heater.output==100); // Other profiles retain the unguarded stock controller.
 puts("Non-Vib: stock heater path unchanged");
#endif
}
'''


class VibHeaterHostTests(unittest.TestCase):
    def test_real_controller_gpio_guard_and_non_vib_path(self):
        source = (ROOT / 'libraries/AP_BoardConfig/IMU_heater.cpp').read_text()
        names = ['void AP_BoardConfig::set_imu_temp(', 'void AP_BoardConfig::mybox_vib_heater_init(',
                 'MyboxVibHeaterGuard::Reason AP_BoardConfig::mybox_vib_heater_reason_locked(',
                 'uint8_t AP_BoardConfig::mybox_vib_heater_reason(', 'void AP_BoardConfig::mybox_vib_heater_off(',
                 'void AP_BoardConfig::mybox_vib_heater_check(', 'void AP_BoardConfig::mybox_vib_temperature(']
        pi = function((ROOT / 'libraries/AC_PID/AC_PI.cpp').read_text(), 'float AC_PI::update(')
        reset = function((ROOT / 'libraries/AC_PID/AC_PI.h').read_text(), 'void reset(').replace('void reset(', 'void AC_PI::reset(', 1)
        code = PREFIX + pi + reset + '\n'.join(function(source, name) for name in names) + TESTS
        with tempfile.TemporaryDirectory() as name:
            path = Path(name); (path / 'check.cpp').write_text(code)
            for enabled in (False, True):
                binary = path / ('vib' if enabled else 'stock')
                subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-fsanitize=address,undefined',
                    *(['-DMYBOX_VIB_HEATER_SAFETY=1'] if enabled else []), '-I', str(ROOT / 'libraries/AP_BoardConfig'),
                    str(path / 'check.cpp'), '-o', str(binary)], check=True)
                subprocess.run([str(binary)], check=True)

    def test_acquisition_branches_and_invalid_fifo_temperature(self):
        source = (ROOT / 'libraries/AP_InertialSensor/AP_InertialSensor_Invensensev3.cpp').read_text()
        bodies = []
        for signature in ('bool AP_InertialSensor_Invensensev3::accumulate_samples(', 'bool AP_InertialSensor_Invensensev3::accumulate_highres_samples('):
            body = function(source, signature)
            start = body.index('#if defined(MYBOX_VIB_HEATER_SAFETY)')
            end = body.index('#endif', start) + len('#endif')
            bodies.append(body[start:end])
        code = PREFIX + r'''
struct Acquisition {std::mutex _sem;float temp_filtered=0;uint32_t temperature_acquired_ms=0;bool temperature_sample_valid=false;
 struct Filter {float apply(float t){return t;}}temp_filter;
 void normal(int8_t raw){struct{int8_t temperature;}d{raw};const float temp=raw*.5f+25;
''' + bodies[0] + r'''
 }void highres(int16_t raw){struct{int16_t temperature;}d{raw};const float temp=raw/128.0f+25;
''' + bodies[1] + r'''
 }};
int main(){Acquisition a;clock_ms=1000;a.normal(0);assert(a.temperature_sample_valid&&a.temperature_acquired_ms==1000);
clock_ms=1100;a.normal(INT8_MIN);assert(!a.temperature_sample_valid&&a.temperature_acquired_ms==1000&&a.temp_filtered==-39);
a.highres(0);assert(a.temperature_sample_valid&&a.temperature_acquired_ms==1100);
clock_ms=1200;a.highres(INT16_MIN);assert(!a.temperature_sample_valid&&a.temperature_acquired_ms==1100);
a.normal(0);assert(a.temperature_sample_valid&&a.temperature_acquired_ms==1200);
puts("Both real FIFO paths: sample timestamps advance for equal valid temperatures, never for invalid sentinels; stock filtering retained");}
'''
        with tempfile.TemporaryDirectory() as name:
            path=Path(name);(path/'check.cpp').write_text(code)
            subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-Wno-unused-function','-DMYBOX_VIB_HEATER_SAFETY=1',
                '-I',str(ROOT/'libraries/AP_BoardConfig'),str(path/'check.cpp'),'-o',str(path/'check')],check=True)
            subprocess.run([str(path/'check')],check=True)

    def test_guard_enabled_only_for_vib_and_matches_chibios_identity(self):
        hw=ROOT/'libraries/AP_HAL_ChibiOS/hwdef'
        self.assertIn('define MYBOX_VIB_HEATED_IMU_ID 0x003B020AU',(hw/'MyboxH743_mini_v2_vib/hwdef.dat').read_text())
        self.assertNotIn('MYBOX_VIB_HEATER_SAFETY',(hw/'MyboxH743_mini_v2/hwdef.dat').read_text())
        self.assertIn('DEVTYPE_INS_ICM45686 = 0x3B',(ROOT/'libraries/AP_InertialSensor/AP_InertialSensor_Backend.h').read_text())
        self.assertEqual((0x3b<<16)|(2<<8)|(1<<3)|2,0x003b020a)
