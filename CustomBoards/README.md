# Платы MYBOXES

Состав сборок задаёт [targets.json](targets.json). Актуальная распиновка и заводские параметры —
в [libraries/AP_HAL_ChibiOS/hwdef/](../libraries/AP_HAL_ChibiOS/hwdef/):

| Плата | Определение | Назначение |
|---|---|---|
| Mini v1 | [MyboxH743_mini](../libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_mini/) | Copter, Plane, Rover |
| Mini v2 | [MyboxH743_mini_v2](../libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_mini_v2/) | Copter, Plane, Rover |
| Mini v2 Vib | [MyboxH743_mini_v2_vib](../libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_mini_v2_vib/) | Copter, Plane, Rover, две IMU |
| Pro | [MyboxH743_pro](../libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_pro/) | Copter, Plane, Rover + STM32F103 IOMCU |

Загрузчик описывает `hwdef-bl.dat`, приложение — `hwdef.dat`, заводские параметры — `defaults.parm`, если он есть.
Символические board ID находятся в `Tools/AP_Bootloader/board_types.txt`.

Локальная `mini-v2/` содержит исторические материалы. Она не входит в актуальную матрицу сборок.
HWDEF стенда MyBox Diag и его примеры — отдельные материалы соседнего проекта;
их нельзя включать в полётную матрицу или переносить поверх полётного HWDEF.

[Сборка и выпуск](../MYBOXES.md) · [USB, LED и подогрев Mini](MINI-USB-HEATER-LED.ru.md)
