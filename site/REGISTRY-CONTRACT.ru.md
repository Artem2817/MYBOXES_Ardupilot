# Реестр статусов прошивок

Канонический файл — site/firmware-download/release-registry.json в main Artem2817/MYBOXES_Ardupilot.
GitHub Pages публикует его как release-registry.json и производный firmware-index.json.
Схема реестра 1, generation 20261224. Каталог сохраняет schema 2 с registry_schema 1.

Один variants[] соответствует одной платформе, плате, типу аппарата и индексу.
Платформы ardupilot, inav9, inav10. Платы mini-v2, mini-v2-vib. Для ArduPilot vehicle copter/plane/rover, для INAV vehicle inav.
ID имеет вид platform:board:vehicle:dev1-20261224. Все 10 начинаются с DEV.
source_commit, tag и files[] неизменны при повышении. У ArduPilot HEX, APJ и BIN одного типа аппарата составляют один вариант.
files[] содержит точные URL, size и sha256. content_sha256 — SHA256 канонического JSON всех полей варианта, кроме status, history и content_sha256.
JSON сериализуется с sort_keys=true, separators=(',', ':'), ensure_ascii=false, кодировка UTF-8.

Статусы DEV — новая сборка, идёт проверка; BETA — частично проверена; STABLE — полностью отлётана.
Цвета DEV оранжевый, BETA голубой, STABLE зелёный. Автоматического повышения нет.
Переходы только DEV→BETA→STABLE, по одному точному ID. Тег DEV 1 и SHA файлов остаются прежними.
history[] хранит from, to, actor, at UTC, reason и content_sha256.

Для изменения используйте ручной workflow Update one firmware status от Artem2817 либо команду:
python3 Tools/scripts/release_status.py --registry site/firmware-download/release-registry.json --id EXACT_ID --from-status DEV --to BETA --expected-sha256 CONTENT_SHA256 --reason "Основание и ссылка на результаты"

Команда скачивает файлы именно выбранного варианта и сверяет размер и SHA256. Проверяет модель, состав комплекта, предыдущий статус, digest и историю. При ошибке исходный файл остаётся прежним. Запись защищена отдельной блокировкой и атомарной заменой.
После локальной команды необходимо проверить diff, закоммитить и отправить реестр в main. Ручной workflow выполняет это и запускает выкладку Pages. Он не запускает сборки и не меняет теги или release assets.
При изменившемся main push отклоняется без force, требуется повторная проверка состояния.

Для REG.RU достаточно читать firmware-index.json. releases[].id стабилен, channel имеет dev/beta/stable, status имеет DEV/BETA/STABLE. generation определяет активный цикл.
Цвет зависит только от channel/status, не от prerelease GitHub или номера тега. Перед скачиванием сверяйте assets[].sha256. Поле target содержит точный source_commit.
Старые выпуски хранятся в GitHub и отдельном архивном реестре Management. Автообновление Pages получает канонический индекс и не возвращает архивные выпуски из общего GitHub releases API.

В ручном workflow выбираются один из десяти ID, BETA или STABLE и краткое основание. SHA и прежний статус берутся из реестра на GITHUB_SHA запуска и сравниваются с текущим main перед записью. Основание публично, закрытые сведения в него не включать. prerelease GitHub не является статусом отдельного варианта.
