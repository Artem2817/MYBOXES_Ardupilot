# Реестр статусов прошивок

Канонический файл — site/firmware-download/release-registry.json в main Artem2817/MYBOXES_Ardupilot.
GitHub Pages публикует его как release-registry.json и производный firmware-index.json.
Схема реестра 1, generation 20261224. Каталог сохраняет schema 2 с registry_schema 1.

Один variants[] соответствует одной платформе, плате, типу аппарата и индексу.
Платформы ardupilot, inav9, inav10. Платы mini-v2, mini-v2-vib. Для ArduPilot vehicle copter/plane/rover, для INAV vehicle inav.
Новые INAV имеют build_version (semver, сейчас 1.0.0), ID platform:board:vehicle:dev1.0.0 и тег myboxh743-board-UPSTREAM-dev1.0.0.
Три обычных Mini ArduPilot сохраняют ID platform:board:vehicle:dev1-20261224 и content_sha256. Их версия для отображения — index.0.0. Исправленная тройка Vib получает build_version=1.0.0 и неизменяемые новые ID/тег dev1.0.0.
Общий формат для пользователя: STATUS + пробел + (build_version либо index.0.0): DEV 1.0.0, BETA 1.0.0, STABLE 1.0.0.
upstream_version/version обозначают основу и не являются номером нашей сборки. Для следующих выпусков допустима 1.0.1 и далее.
Новые INAV заменяют активные записи старого DEV 1 явным новым ID, URL и SHA; supersedes хранит прежние id, tag и content_sha256. Старые файлы и теги доступны по старым URL.
source_commit, tag и files[] неизменны при повышении. У ArduPilot HEX, APJ и BIN одного типа аппарата составляют один вариант.
files[] содержит точные URL, size и sha256. content_sha256 — SHA256 канонического JSON всех полей варианта, кроме status, history и content_sha256.
JSON сериализуется с sort_keys=true, separators=(',', ':'), ensure_ascii=false, кодировка UTF-8.

Статусы DEV — новая сборка, идёт проверка; BETA — частично проверена; STABLE — полностью отлётана.
Цвета DEV оранжевый, BETA голубой, STABLE зелёный. Автоматического повышения нет.
Переходы только DEV→BETA→STABLE, по одному точному ID. Тег и SHA файлов остаются прежними при повышении статуса.
history[] хранит from, to, actor, at UTC, reason и content_sha256.

Для изменения используйте ручной workflow Update one firmware status от Artem2817 либо команду:
python3 Tools/scripts/release_status.py --registry site/firmware-download/release-registry.json --id EXACT_ID --from-status DEV --to BETA --expected-sha256 CONTENT_SHA256 --reason "Основание и ссылка на результаты"

Команда скачивает файлы именно выбранного варианта и сверяет размер и SHA256. Проверяет модель, состав комплекта, предыдущий статус, digest и историю. При ошибке исходный файл остаётся прежним. Запись защищена отдельной блокировкой и атомарной заменой.
После локальной команды необходимо проверить diff, закоммитить и отправить реестр в main. Ручной workflow выполняет это и запускает выкладку Pages. Он не запускает сборки и не меняет теги или release assets.
При изменившемся main push отклоняется без force, требуется повторная проверка состояния.

Для REG.RU достаточно читать firmware-index.json. releases[].id стабилен, channel имеет dev/beta/stable, status имеет DEV/BETA/STABLE. generation определяет активный цикл.
Цвет зависит только от channel/status, не от prerelease GitHub или номера тега. Перед скачиванием сверяйте assets[].sha256. Поле target содержит точный source_commit.
Старые выпуски хранятся в GitHub и отдельном архивном реестре Management. Автообновление Pages получает канонический индекс и не возвращает архивные выпуски из общего GitHub releases API.

В ручном workflow выбираются platform, board, vehicle, BETA/STABLE и публичное основание. Для INAV vehicle=inav. ID, SHA и прежний статус берутся из реестра на GITHUB_SHA запроса и сравниваются с актуальным main. Можно дополнительно подтвердить видимую expected_version; длинный SHA вводить не нужно. После смены активной версии устаревший запрос отклоняется. Список ID не зашит в workflow и подходит следующим semver. Основание публично, закрытые сведения в него не включать. prerelease GitHub не является статусом конкретного варианта.

Автоматический импорт выполняет Tools/scripts/sync_release_registry.py перед сборкой Pages. Триггеры: публикация AP Release, успешный штатный AP workflow, сверка обеих публичных репозиториев раз в 15 минут. Из INAV не требуется отдельный секрет или команда. События Actions могут задерживаться в очереди; точный срок не гарантируется. Если по расписанию ничего не изменилось, commit и deploy пропускаются. Для push, повышения статуса и workflow_dispatch публикация сохраняется.

Принимаются только новые semver-теги myboxh743-BOARD-UPSTREAM-devBUILD_VERSION с полным набором опубликованных файлов. build_version, changes, git_commit, плата, основа и состав манифеста сверяются с тегом, исходниками поддерживаемой ветки, SHA256SUMS и фактическими скачанными файлами. Проверяются APJ/BIN/полный HEX и загрузчик AP; у INAV — векторы, идентификаторы, встроенная версия и исходные SHA, непересечение конфигурации. Данные и текст изменения никогда не исполняются. Локальные сборки, draft, старые r-теги и неполные наборы не импортируются.

Импорт заменяет только более старую запись той же platform/board/vehicle; у AP все три аппарата одной платы обновляются вместе. Новый комплект получает DEV и пустую history, supersedes указывает предыдущий. Ошибка сохраняет прежний полный набор и его заметки. Повтор той же версии оставляет status/history/content_sha256 без изменений. changes остаётся только в отдельном technical-notes.json, в реестр и индекс описания изменений не копируются. Схемы и generation 20261224 сохранены.

Импорт и повышение используют общую concurrency-группу release-registry-write, локальный файловый lock и обычный Git push без force. Если main изменён параллельно, push отклоняется; следующий запуск повторно читает актуальные данные. Запрос повышения фиксирует ID, статус и SHA на момент запуска и не может повысить случайно поступившую новую версию. Checkout глубиной 1; для запроса статуса загружается отдельно только его снимок.

capabilities отражают реализацию, а не аппаратную приёмку. Для обеих поддерживаемых INAV escTelemetry=true; imuReserve=true только на Mini 1.2 Vib, can=true только в INAV 10. Исправление метаданных 24.12.2026 изменило content_sha256 трёх записей, но не ID, SHA HEX/APJ, статусы или файлы.

Номер новой INAV вводится только в build_version workflow. MYBOX_BUILD_VERSION применяется в памяти при сборке и упаковке; release-line.json и его upstream pin остаются неизменными. Импорт сверяет версию с тегом, манифестом и встроенной идентификацией HEX, а основу — с закреплёнными исходниками.

## Точное исправление Vib в DEV 1.0.0

Два INAV Vib имеют дополнительное поле artifact_revision="axes1". Их ID заканчивается на :dev1.0.0-axes1, тег на -dev1.0.0-axes1; build_version остаётся 1.0.0, отображение только DEV 1.0.0. Основа INAV 10 отдельно 10.0.0-rc2. Повышение статуса не меняет этот суффикс или SHA.

Tools/scripts/approved-vib-dev1-corrections.json разрешает только один точный переход для трёх AP Vib и двух INAV Vib: предыдущие id/tag/content_sha256, новый tag/source SHA и полный набор хешей/размеров файлов закреплены в исходниках. Применяется только к прежним DEV с пустой history. Совпадающая версия без такого разрешения не импортируется. Все три аппарата AP меняются атомарно; ошибки и неполные наборы сохраняют предыдущие записи. Обычная Mini и опубликованная история не меняются. Supersedes в новых пяти записях передаёт потребителю точные прежние ID и отпечатки.

Событие release не развёртывает Pages от тега: отдельный job штатным GITHUB_TOKEN запрашивает workflow_dispatch на main. Только этому job выдано actions:write. Публикация остаётся на разрешённой ветке main; правила защиты github-pages, теги и файлы не меняются. Запуски workflow_dispatch не вызывают повторный dispatch.
