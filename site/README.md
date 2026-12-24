# Сайт прошивок MYBOXES

Единственные исходники сайта — [firmware-download/](firmware-download/).
Публичный адрес: https://artem2817.github.io/MYBOXES_Ardupilot/.

## Состав

| Файлы | Назначение |
|---|---|
| index.html, styles.css, app.js | Каталог и пользовательские инструкции |
| catalog-model.js | Выбор платы, линии INAV, версии и канала |
| live-catalog.js | Обновление опубликованных выпусков через GitHub |
| release-policy.json | Исключения для исторических дублирующих выпусков |
| release-notes.js | Описание изменений выбранного выпуска |
| hardware-reference.js, reference/ | Справочник выводов; таблицы и хеши получаются из полётных HWDEF |
| diagnostics.html, diagnostic-page.js, diagnostic-index.json | Интеграция отдельного проекта MyBox Diag |
| diagnostics/ | Исторические публичные файлы; ссылки сохраняются |

`firmware-index.json` генерируется при сборке, в исходники его не копируют.
Образы полётных прошивок публикуются через Releases, новые бинарники в сайт не добавляют.
Исторические `site-source` и диагностические копии сайта не являются исходниками.
Разработка MyBox Diag ведётся отдельно; его версии и контрольные суммы здесь не меняют попутно.

## Проверка и сборка

Из корня ArduPilot:

```bash
python3 -m unittest discover -s Tools/scripts/tests -p 'test_*.py'
node Tools/scripts/tests/test_firmware_frontend.cjs
node Tools/scripts/tests/test_hardware_frontend.cjs
python3 Tools/scripts/build_mybox_reference.py --check
node Tools/scripts/tests/test_diagnostic_frontend.cjs
python3 Tools/scripts/build_firmware_site.py \
  --repository Artem2817/MYBOXES_Ardupilot \
  --inav-repository Artem2817/MYBOXES_INAV \
  --source site/firmware-download --output _site
python3 -m http.server 8080 --directory _site
```

Нужны Python 3.10+ и Node.js 22+. `GH_TOKEN` необязателен для публичных репозиториев.
Для обновления индекса диагностики сборщик поддерживает `--diag-repository Artem2817/MYBOXES_Diag`;
при недоступности этого репозитория сохраняет поставляемый индекс.
`_site/` — отдельный генерируемый каталог; его можно пересобирать.
Источник и результат не должны содержать друг друга.

GitHub Pages публикует только `main` через `.github/workflows/firmware-download-site.yml`.
Проверка PR не публикует сайт. Правки сайта не требуют новой полётной прошивки.

## Обновление справочника выводов

`Tools/scripts/build_mybox_reference.py --write` обновляет таблицы выводов/PWM, ссылки на строки и SHA-256 из
`libraries/AP_HAL_ChibiOS/hwdef/MyboxH743_*/hwdef.dat` для матрицы `CustomBoards/targets.json`.
После изменения HWDEF выполните генерацию и проверьте diff JSON. Ручные описания моделей датчиков,
разъёмов и IOMCU сохраняются; этот инструмент не заменяет их проверку по схеме.
`--check` обнаруживает отставшую копию и выполняется в CI перед публикацией сайта.
Профили и HWDEF MyBox Diag этим инструментом не читаются и не обновляются.

## Описания изменений на техническом сайте

В штатном workflow выпуска заполните обязательные отдельные описания Mini 1.2 и Mini 1.2 Vib.
Укажите изменение, практическую пользу и применимость к этой плате и типу аппарата. Упаковка
включает чистый текст `changes` в манифест и контрольные суммы. Сверка GitHub Releases сама
создаёт запись `firmware-download/technical-notes.json` по точному `id`, `content_sha256`
и `source_commit`; ручная правка JSON для нового выпуска не требуется.
Опишите изменения относительно предыдущего выпуска этой платы и линии; для первого — исходные
возможности. Отделяйте пересборку и упаковку от изменения прошивки, программные проверки от стенда.
Все тексты публичны: закрытые данные и внутренние пути не добавлять. Сборка Pages и CI отклоняют
пропуски, пустые тексты и несовпадение ID/хешей. Повышение статуса не меняет текст или бинарники.
Это отдельные заметки только GitHub Pages; их не добавляют в канонический реестр, `firmware-index.json`
или официальный сайт. В `history-index.json` аналогичные проверенные заметки находятся в `changes`,
а `previous_tag` указывает предыдущий архивный выпуск той же платы и линии.

## Автоматическое обновление

`Tools/scripts/sync_release_registry.py` импортирует только опубликованные полные комплекты
Mini 1.2 и Vib: ArduPilot Copter/Plane/Rover, INAV 9 и 10. Источники проверяются по тегу,
коммиту поддерживаемой ветки, основе, идентификаторам платы, манифесту, SHA256SUMS и файлам.
Новые версии сравниваются как semver: 1.0.10 новее 1.0.9. Новый комплект всегда DEV;
повторная сверка не сбрасывает статус или историю. Неполный выпуск оставляет прежние записи.
После AP release/workflow и каждые 15 минут запускается сверка обеих репозиториев без новых
секретов. Неизменившаяся сверка по расписанию не публикует Pages; push, смена статуса
и ручной запуск публикуют. Возможны задержки очереди GitHub Actions. Локальные сборки не импортируются.
