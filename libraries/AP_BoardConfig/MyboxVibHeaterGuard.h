#pragma once

#include <cmath>
#include <cstdint>

// Output permission only. INS/AHRS/EKF retain all sensor-selection decisions.
class MyboxVibHeaterGuard {
public:
    static constexpr uint32_t max_age_ms = 500;
    enum class Reason : uint8_t { Ready, NoPhysicalSource, NoSample, Unhealthy, BadTemperature, Stale, OnReserve };

    explicit MyboxVibHeaterGuard(uint32_t expected_id) : expected(expected_id) {}

    static bool valid_fifo_temperature(int32_t raw, int32_t invalid, float temperature)
    {
        return raw != invalid && std::isfinite(temperature) && temperature >= -40.0f && temperature < 65.0f;
    }

    // Called with identities assigned by the backend, not persisted slot numbers.
    bool observe(uint32_t now, uint8_t gyro, uint8_t accel, uint32_t gyro_id,
                 uint32_t accel_id, float temperature, uint32_t acquired_ms,
                 bool sample_valid, bool healthy)
    {
        const bool physical = gyro_id == expected && accel_id == expected;
        if (!physical && seen && gyro != source_gyro && accel != source_accel) {
            return false; // Another backend must not refresh the heated source.
        }
        seen = true;
        source_gyro = gyro;
        source_accel = accel;
        source_physical = physical;
        source_healthy = healthy;
        sample_seen = sample_valid;
        value = temperature;
        acquired = acquired_ms;
        callback = now;
        return true;
    }

    Reason reason(uint32_t now, bool selection_known, uint8_t primary_gyro, uint8_t primary_accel) const
    {
        if (!seen || !source_physical) {
            return Reason::NoPhysicalSource;
        }
        if (!sample_seen) {
            return Reason::NoSample;
        }
        if (!source_healthy) {
            return Reason::Unhealthy;
        }
        if (!std::isfinite(value) || value < -40.0f || value >= 65.0f) {
            return Reason::BadTemperature;
        }
        if (uint32_t(now - acquired) > max_age_ms || uint32_t(now - callback) > max_age_ms) {
            return Reason::Stale;
        }
        if (selection_known && (primary_gyro != source_gyro || primary_accel != source_accel)) {
            return Reason::OnReserve;
        }
        return Reason::Ready;
    }

    float temperature() const { return value; }

private:
    const uint32_t expected;
    uint32_t acquired = 0;
    uint32_t callback = 0;
    float value = 0;
    uint8_t source_gyro = 0;
    uint8_t source_accel = 0;
    bool seen = false;
    bool source_physical = false;
    bool source_healthy = false;
    bool sample_seen = false;
};
