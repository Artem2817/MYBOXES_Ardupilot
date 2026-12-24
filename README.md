# MYBOXES ArduPilot и технический каталог

Текущая основа ArduPilot 4.7.1. Активные платы Mini 1.2 и Mini 1.2 Vib, Copter / Plane / Rover. main содержит актуальные HWDEF и технический GitHub Pages.

- [Технический сайт разработчиков](https://artem2817.github.io/MYBOXES_Ardupilot/)
- [Текущий реестр](https://artem2817.github.io/MYBOXES_Ardupilot/release-registry.json)
- [Смена статуса](https://github.com/Artem2817/MYBOXES_Ardupilot/actions/workflows/release-status.yml)
- [Контракт реестра](site/REGISTRY-CONTRACT.ru.md)
- [Диагностика 0.3.20](https://artem2817.github.io/MYBOXES_Ardupilot/diagnostics.html)
- [INAV 9 и 10](https://github.com/Artem2817/MYBOXES_INAV)

DEV — новая сборка, идёт проверка. BETA — частично проверена. STABLE — полностью отлётана. Повышение выполняется для одного варианта с проверкой SHA без пересборки. Основание публично.
Единая версия сборки — DEV 1.0.0, затем 1.0.1 и далее. При повышении меняется только статус: BETA 1.0.0 / STABLE 1.0.0, файлы и SHA сохраняются. Версия основы ArduPilot/INAV указана отдельно. Старые ArduPilot-комплекты index=1 отображаются как 1.0.0 без изменения реестровых отпечатков; новые INAV содержат build_version. Старые теги и выпуски остаются неизменными.
Полный ArduPilot HEX содержит проверенный загрузчик выбранной платы. Штатный INAV HEX начинается с 0x08000000 и заменяет отдельный загрузчик ArduPilot.
Основные места работы — CustomBoards/targets.json, libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_mini_v2 и MyboxH743_mini_v2_vib, Tools/scripts, site/firmware-download.
У Vib первичная ICM-45686 и нагрев находятся на малой плате SPI1/PA4. Резервная ICM-42670 снизу основной платы SPI2/PB12, нижние нагревательные резисторы отсутствуют. Оси и аппаратное резервирование проверяются для конкретного файла отдельно.

Технический архив 75 прежних выпусков открывается галочкой «Показать архив». История, исходные теги и файлы остаются в GitHub. Архив не входит в текущие release-registry.json и firmware-index.json.
myboxeslabs.ru — отдельный публичный сайт, использует только текущий реестр. MyboxDiag развивается отдельно и не заменяет полётные прошивки.
Исходные материалы ArduPilot, лицензия и история сохранены в репозитории и тегах. Активные рабочие копии с незавершёнными изменениями сохраняются отдельно.

Следующие номера: 1.0.1 — исправление, 1.1.0 — новая функция, 2.0.0 — несовместимое изменение. В ручной сборке Mini 1.2 ArduPilot вводится только build_version; основа 4.7.1 отдельно, DEV добавляется автоматически. В INAV build_version задаётся в release-line.json и подтверждается единственным одноимённым полем ручного workflow, без второго номера.
