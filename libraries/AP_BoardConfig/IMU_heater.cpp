/*
   This program is free software: you can redistribute it and/or modify
   it under the terms of the GNU General Public License as published by
   the Free Software Foundation, either version 3 of the License, or
   (at your option) any later version.

   This program is distributed in the hope that it will be useful,
   but WITHOUT ANY WARRANTY; without even the implied warranty of
   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
   GNU General Public License for more details.

   You should have received a copy of the GNU General Public License
   along with this program.  If not, see <http://www.gnu.org/licenses/>.
 */
/*
  control IMU heater
 */

#include <AP_HAL/AP_HAL.h>
#include <AP_Math/AP_Math.h>
#include <AP_IOMCU/AP_IOMCU.h>
#include <AP_Logger/AP_Logger.h>
#include <GCS_MAVLink/GCS.h>
#include "AP_BoardConfig.h"
#if defined(MYBOX_VIB_HEATER_SAFETY)
#include <AP_AHRS/AP_AHRS.h>
#endif

#if HAL_HAVE_IMU_HEATER

extern const AP_HAL::HAL& hal;

#ifndef HAL_HEATER_GPIO_ON
#define HAL_HEATER_GPIO_ON 1
#endif

void AP_BoardConfig::set_imu_temp(float current)
{
#if defined(MYBOX_VIB_HEATER_SAFETY)
    WITH_SEMAPHORE(mybox_heater_sem);
    if (heater.imu_target_temperature < 0 || mybox_vib_heater_reason_locked() != MyboxVibHeaterGuard::Reason::Ready) {
        mybox_vib_heater_off();
        return;
    }
    current = mybox_heater_guard.temperature();
#endif
    int8_t target = heater.imu_target_temperature.get();
    // pass to HAL for Linux
    hal.util->set_imu_target_temp((int8_t *)&heater.imu_target_temperature);
    hal.util->set_imu_temp(current);

    if (target == -1) {
        // nothing to do, make sure heater is left off
#if defined(HAL_HEATER_GPIO_PIN)
        hal.gpio->write(HAL_HEATER_GPIO_PIN, !HAL_HEATER_GPIO_ON);
#endif
#if defined(HAL_HEATER2_GPIO_PIN)
        hal.gpio->write(HAL_HEATER2_GPIO_PIN, !HAL_HEATER_GPIO_ON);
#endif
        return;
    }


    // limit to 65 degrees to prevent damage
    target = constrain_int16(target, -1, 65);
    
    // average over temperatures to remove noise
    heater.count++;
    heater.sum += current;

    // update at 10Hz
    uint32_t now = AP_HAL::millis();
    if (now - heater.last_update_ms < 100) {
#if defined(HAL_HEATER_GPIO_PIN)
        // output as duty cycle to local pin. Use a random sequence to
        // prevent a periodic change to magnetic field
        bool heater_on = (get_random16() < uint32_t(heater.output) * 0xFFFFU / 100U);
        hal.gpio->write(HAL_HEATER_GPIO_PIN, heater_on?HAL_HEATER_GPIO_ON : !HAL_HEATER_GPIO_ON);
#if defined(HAL_HEATER2_GPIO_PIN)
        hal.gpio->write(HAL_HEATER2_GPIO_PIN, heater_on?HAL_HEATER_GPIO_ON : !HAL_HEATER_GPIO_ON);
#endif
#endif
        return;
    }
    float dt = (now - heater.last_update_ms) * 0.001;
    dt = constrain_float(dt, 0, 0.5);

    heater.last_update_ms = now;

    heater.temperature = heater.sum / heater.count;
    heater.sum = 0;
    heater.count = 0;

    if (target < 0) {
        heater.output = 0;
    } else {
        heater.output = heater.pi_controller.update(heater.temperature, target, dt);
        heater.output = constrain_float(heater.output, 0, 100);
    }

#if HAL_LOGGING_ENABLED
    if (now - heater.last_log_ms >= 1000) {
// @LoggerMessage: HEAT
// @Description: IMU Heater data
// @Field: TimeUS: Time since system startup
// @Field: Temp: Current IMU temperature
// @Field: Targ: Target IMU temperature
// @Field: P: Proportional portion of response
// @Field: I: Integral portion of response
// @Field: Out: Controller output to heating element
        AP::logger().WriteStreaming("HEAT", "TimeUS,Temp,Targ,P,I,Out", "Qfbfff",
                           AP_HAL::micros64(),
                           heater.temperature, target,
                           heater.pi_controller.get_P(),
                           heater.pi_controller.get_I(),
                           heater.output);
        heater.last_log_ms = now;
    }
#endif // HAL_LOGGING_ENABLED

#if 0
    GCS_SEND_TEXT(MAV_SEVERITY_INFO, "Heater: Out=%.1f Temp=%.1f",
                    double(heater.output),
                    double(avg));
#endif

#if HAL_WITH_IO_MCU
    if (io_enabled()) {
        AP_IOMCU *iomcu = AP::iomcu();
        if (iomcu) {
            // tell IOMCU to setup heater
            iomcu->set_heater_duty_cycle(heater.output);
        }
    }
#endif
}

#if defined(MYBOX_VIB_HEATER_SAFETY)
void AP_BoardConfig::mybox_vib_heater_init()
{
    mybox_vib_heater_off();
    // Independent of the INS temperature callback and the main-loop rate.
    hal.scheduler->register_timer_process(FUNCTOR_BIND_MEMBER(&AP_BoardConfig::mybox_vib_heater_check, void));
}

MyboxVibHeaterGuard::Reason AP_BoardConfig::mybox_vib_heater_reason_locked() const
{
    const AP_AHRS *ahrs = AP_AHRS::get_singleton();
    return mybox_heater_guard.reason(AP_HAL::millis(), ahrs != nullptr,
        ahrs ? ahrs->get_primary_gyro_index() : 0,
        ahrs ? ahrs->get_primary_accel_index() : 0);
}

uint8_t AP_BoardConfig::mybox_vib_heater_reason() const
{
    WITH_SEMAPHORE(mybox_heater_sem);
    return uint8_t(mybox_vib_heater_reason_locked());
}

void AP_BoardConfig::mybox_vib_heater_off()
{
    heater.output = 0;
    heater.sum = 0;
    heater.count = 0;
    heater.last_update_ms = 0;
    heater.pi_controller.reset();
    hal.gpio->write(HAL_HEATER_GPIO_PIN, !HAL_HEATER_GPIO_ON);
}

void AP_BoardConfig::mybox_vib_heater_check()
{
    WITH_SEMAPHORE(mybox_heater_sem);
    const uint32_t now = AP_HAL::millis();
    if (uint32_t(now - mybox_heater_last_check_ms) < 10U) {
        return;
    }
    mybox_heater_last_check_ms = now;
    if (heater.imu_target_temperature < 0 || mybox_vib_heater_reason_locked() != MyboxVibHeaterGuard::Reason::Ready) {
        mybox_vib_heater_off();
    }
}

void AP_BoardConfig::mybox_vib_temperature(uint8_t gyro, uint8_t accel, uint32_t gyro_id, uint32_t accel_id,
                                        float temperature, uint32_t acquired_ms, bool sample_valid, bool healthy)
{
    bool updated;
    {
        WITH_SEMAPHORE(mybox_heater_sem);
        updated = mybox_heater_guard.observe(AP_HAL::millis(), gyro, accel, gyro_id, accel_id,
            temperature, acquired_ms, sample_valid, healthy);
    }
    if (updated) {
        set_imu_temp(temperature);
    }
}
#endif

// getter for current temperature, return false if heater disabled
bool AP_BoardConfig::get_board_heater_temperature(float &temperature) const
{
    if (heater.imu_target_temperature == -1) {
        return false; // heater disabled
    }
    temperature = heater.temperature;
    return true;
}

// getter for min arming temperature, return false if heater disabled or min check disabled
bool AP_BoardConfig::get_board_heater_arming_temperature(int8_t &temperature) const
{
    if ((heater.imu_target_temperature == -1) || (heater.imu_arming_temperature_margin_low == 0)) {
        return false; // heater or temperature check disabled
    }
    temperature = heater.imu_target_temperature - heater.imu_arming_temperature_margin_low;
    return true;
}

#endif // HAL_HAVE_IMU_HEATER
