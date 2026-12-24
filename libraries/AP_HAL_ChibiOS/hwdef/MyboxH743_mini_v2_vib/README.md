# MyboxH743_mini_v2_vib

Mini 1.2 Vib production main PCB: MYBOX_H743 MINI at cbc62c2a53b8e8c3570b72843d051dba957c19fe.
Isolated module: KRESTOVAYA_PECHAT_PCB main at 95410672541e15a79947c4002855f85851204b5a.

IMU0 is the upper isolated ICM-45686 on SPI1, CS PA4. IMU1 is the lower main-board backup ICM-42670 on SPI2, CS PB12.
Upper IMU uses ROTATION_PITCH_180 (-X,+Y,-Z); lower IMU keeps ROTATION_NONE.
The opposite PCB sides and aligned FPC account for the relative rotation.
TDK DS-000577 p.51 and DS-000451 p.36 define the same package-axis convention.
The normal Invensensev3 driver and AP_Math rotation apply to gyro and accelerometer.
SPA06-003 uses the SPL06 driver, main I2C1/0x76 and module I2C1/0x77.
EK3_IMU_MASK=3 enables both IMU lanes; EK3_PRIMARY=0 selects the first enabled lane, isolated IMU0, at startup.
BARO_PRIMARY=1 is unchanged: barometer 0 is main-board I2C1/0x76; barometer 1 is module I2C1/0x77.
The owner-confirmed module SDO is unconnected (0x77); lower main-board SDO is grounded (0x76).
Both are on I2C1: a shared bus failure is not independent redundancy.
Stock AP_Baro polls both, selects the healthy BARO_PRIMARY=1 and falls back to another healthy barometer.
EK3_AFFINITY=0 is the factory default: barometer selection is not tied to EKF lane/IMU numbering.
This update does not change AP barometer algorithms or any released ArduPilot files.
IMU order does not determine barometer order. Physical checks of this build remain outstanding.
Both IMUs remain enabled in EKF3 so normal lane switching is available.
After changing the upper orientation, recalibrate with the actual board mounting and verify all six directions on both IMUs before flight.
AT7456E uses the MAX7456-compatible OSD driver on SPI4.

Main-board heater resistors are not populated. Only the module is heated.
Heater permission follows the physical SPI1/DEVID2 ICM-45686 ID (0x003B020A),
not a slot number which could be reassigned when the upper sensor is absent.
The stock AP PI controller, INS, AHRS/EKF selection, arming and saved parameters remain in charge.
Only this Vib profile adds a PA15 output limiter: unhealthy/disabled physical upper source,
invalid temperature, stock selection of another gyro/accelerometer, or stale data forces LOW and resets PI.
Both normal and high-resolution FIFO acquisition paths timestamp accepted valid temperatures;
repeated publication of cached temperature does not extend the 500 ms freshness limit.
An independent 10 ms periodic check works even when temperature callbacks stop.
Before EKF initialisation the first healthy physical upper sample can warm normally;
a cold start with only the lower IMU cannot heat. Heating can recover after stock AP confirms
selection of the healthy physical upper source with fresh data; no sensor selection is overridden.
The limiter rejects non-finite/out-of-range temperatures and raw invalid FIFO sentinels.
The existing target and 65 degree upper limit are retained.
Both versions use PA15, active HIGH. BRD_HEAT_TARG=40 enables the populated IMU heater by default.
Saved user settings are preserved; an existing -1 must be changed to 40 explicitly.
Firmware defaults do not overwrite saved EK3_PRIMARY or EK3_IMU_MASK. For an existing board,
read the actual parameters and IMU identities first; selecting the new factory primary requires
EK3_PRIMARY=0 and EK3_IMU_MASK=3, a restart, and verification of the active lane/identities.
Do not reset all parameters or change BARO_PRIMARY by analogy. Orientations and failover require bench acceptance.
Set BRD_HEAT_TARG=-1 to disable heating. Bootloader heater state is LOW.

## Ports

| Parameter | Hardware | Connector | Default |
|---|---|---|---|
| SERIAL0 | USB CDC 1 | J6 | MAVLink2 |
| SERIAL1 | USART2, RTS/CTS | J13 | MAVLink2 |
| SERIAL2 | UART7, RTS/CTS | J7 | MAVLink2 |
| SERIAL3 | USART1 | J4 GPS1 | GPS |
| SERIAL4 | UART8 | J11 GPS2 | GPS |
| SERIAL5 | USART3 | J14 | disabled |
| SERIAL6 | USB CDC 2 | J6 | MAVLink2 |

USART3 PD8=TX, PD9=RX. SwapTXRX is not required. SERIAL5 RX uses interrupts;
the other UART RX paths use DMA. Serial protocol selection remains configurable.
I2C_ORDER: I2C1 (internal), I2C2 (GPS1/J5), I2C4 (GPS2).
CAN1: PD0/PD1, silent PA8; CAN2: PB5/PB6, silent PD7.
No onboard compass; external compass probing remains available.

## Outputs

| PWM | Pin | Timer channel |
|---|---|---|
| 1 | PB14 | TIM1_CH2N |
| 2 | PB15 | TIM1_CH3N |
| 3 | PD13 | TIM4_CH2 |
| 4 | PD14 | TIM4_CH3 |
| 5 | PD15 | TIM4_CH4 |
| 6 | PC6 | TIM8_CH1 |
| 7 | PC7 | TIM8_CH2 |
| 8 | PA3 | TIM5_CH4 |
| 9 | PA2 | TIM5_CH3 |
| 10 | PA1 | TIM5_CH2 |
| 11 | PA0 | TIM5_CH1 |
| 12 | PE6 | TIM15_CH2 |
| 13 | PE5 | TIM15_CH1 |

Ordinary PWM and DShot use timer groups [1,2], [3,4,5], [6,7], [8,9,10,11], [12,13].
Frequency and protocol are shared inside each group. Bidirectional DShot is not enabled.
J10/1 is RCIN; J10/2 is PWM13 through J10/14 PWM1.
RCIN is PB3/TIM2_CH2; buzzer is PB4/TIM3_CH1; system tick is TIM13.
PWM timer DMA and IMU SPI DMA are dedicated.

Analog power-module pins and v2 defaults are retained: PC0 ADC10 voltage scale 21,
PC1 ADC11 current scale 83.333; pressure PC4 ADC4 SCALE(2); RSSI PC5 ADC8.
SDMMC1 uses PC8-PC12 and PD2. Green LED PE4 is active LOW.

Private board ID: 1480; bootloader/application offset 128 KiB.
Use the matching v2 bootloader, not the original Mini ID 1478.
The current revision has 13 outputs and I2C4 on PD12; recheck saved SERVO assignments.
Build validation does not replace physical signal and sensor-orientation checks.

## USB identity and status LED

USB manufacturer MYBOX; product MYBOX-V2VIB. Bootloader product MYBOX-V2VIB-BL.
Both application USB CDC ports default to MAVLink2. Physical UART numbering is unchanged.
PE4 uses the stock GPIO_LED_1 notifier, active LOW: initialising, not ready, ready, armed and failsafe patterns.
Windows may retain the ArduPilot label from its installed driver. No PC helper or driver installation is required or supplied.
