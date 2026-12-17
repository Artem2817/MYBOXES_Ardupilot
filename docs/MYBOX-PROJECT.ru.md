# Навигация по проекту MYBOXES

## Где вносить изменения

| Часть | Исходники и точка входа |
|---|---|
| ArduPilot | [MYBOXES.md](../MYBOXES.md), [CustomBoards](../CustomBoards/README.md) |
| Сайт | [site/README.md](../site/README.md), исходники только `site/firmware-download/` |
| INAV 9 | [MYBOXES_INAV / inav-9](https://github.com/Artem2817/MYBOXES_INAV/tree/inav-9) |
| INAV 10 | [MYBOXES_INAV / inav-10](https://github.com/Artem2817/MYBOXES_INAV/tree/inav-10) |
| MyBox Diag | [Отдельный репозиторий](https://github.com/Artem2817/MYBOXES_Diag), отдельный рабочий чат |
| Местные каталоги | [Карта WSL и архивов](MYBOX-WORKSPACE.ru.md) |

Структура upstream ArduPilot сохранена: полётный код в `ArduPlane/`, `ArduCopter/`, `Rover/` и `libraries/`.
Пользовательские сборочные сценарии — `Tools/scripts/`, их тесты — `Tools/scripts/tests/`.
INAV хранит overlay отдельно от полных исходников; версия основы задаётся `release-line.json` каждой линии.

## Исходники, результаты и история

`dist/`, `release/`, `validation/`, `_site/` и `build/` содержат результаты работы инструментов.
Они не заменяют исходники. Существующие локальные сборки, журналы и диагностические каталоги сохраняются.
Исторические пути и опубликованные ссылки не переименовывают ради косметики.

Актуальные доступные версии определяются [каталогом](https://artem2817.github.io/MYBOXES_Ardupilot/)
и Releases, а точный состав прошивки — тегом, манифестом и SHA-256.
Таблицы в документации являются датированными снимками, не автоматическим источником версий.

## Проверка изменений

Из корня ArduPilot:

```bash
python3 -m unittest discover -s Tools/scripts/tests -p 'test_*.py'
node Tools/scripts/tests/test_firmware_frontend.cjs
node Tools/scripts/tests/test_hardware_frontend.cjs
node Tools/scripts/tests/test_diagnostic_frontend.cjs
```

Из корня нужной линии MYBOXES_INAV:

```bash
python3 -m unittest discover -s tools -p 'test_*.py'
bash -n build.sh
python3 tools/release_line.py
```

Изменение полётного кода, HWDEF или упаковщика ArduPilot дополнительно проверяется матрицей четырёх плат.
В INAV изменения сборочных входов и профильных проверок запускают сборку трёх Mini выбранной линии.
Прохождение программных проверок и компиляции записывается отдельно от испытаний реальных плат.

## Выпуск

Сценарии публикации требуют явно выбранной свободной ревизии; значения из старого примера не считаются свободными.
ArduPilot проверяет версию исходников и существование тегов до компиляции, затем повторно сверяет скачанный пакет перед публикацией.
Опубликованные файлы, теги и SHA-256 сохраняются. Исправление имеет новую ревизию и по умолчанию канал Dev.
Изменения документации или сайта не являются основанием выпускать новую полётную прошивку.
