# NRV

Номер выпуска хранится в файле `VERSION`. Его используют интерфейс, API и оба
файла запуска. Проверка версии без запуска сервера: `START_NRV.bat --version`.

Запуск на этом компьютере: START_NRV.bat. Launcher использует .venv-nrv,
запускает backend и при необходимости portable Ollama. Браузер открывается
после готовности приложения. Для остановки сервера — Ctrl+C.

## Версионирование

Рабочая ветка Git — `DEV`. В существующей раскладке репозиторий находится в
`NRVVVV/DEV`. Соседние `CURRENT`, `OLD_VERSIONS`, `REPORTS`, папка `NRV 1`
и архивы хранятся отдельно.

В Git входят исходный код, интерфейс, тесты, инструкции, файлы зависимостей,
небольшие примеры, схемы базы знаний и три исполняемых файла NRV1. Рабочие результаты, история расчётов,
логи, кэш, окружение Python и модели Ollama хранятся локально. Полные снимки
внешних баз, статьи и архив исходной версии NRV1 также хранятся локально.
Происхождение внешних данных описано в [THIRD_PARTY_SOURCES.md](THIRD_PARTY_SOURCES.md).

Данные и история: app/storage. Научные ресурсы: data и app/reference_data.
Эксплуатационные журналы: app/storage/logs. Численные справочные данные:
AME2020/ENSDF/EXFOR; TUNL имеет явно обозначенное ограниченное покрытие.
Модель qwen3.5:9b не дообучалась и не заменяет физические калькуляторы.

Для новой задачи из чата используйте `POST /api/hub/ask`. Для расчётного
плана передайте его ID и версию в `POST /api/hub/plans/{plan_id}/confirm`
в той же сессии. Исторические результаты агента доступны через
`GET /api/research-runs/{run_id}` и экспорт. Для нового расчёта по старой
записи подготовьте и подтвердите новый план в чате.

На другом компьютере установите Python 3.12 x64 и создайте новое окружение.
Готовую .venv-nrv между компьютерами не переносить:

```powershell
python -m venv .venv-nrv
.\.venv-nrv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\START_NRV.bat
```

Для LLM сохраните tools/ollama-runtime вместе с models либо установите
Ollama и qwen3.5:9b отдельно. Настройки: OLLAMA_BASE_URL, OLLAMA_MODEL.
NRV_PYTHON задаёт другой Python. NRV_OPEN_BROWSER=0 отключает открытие браузера.

Calculate и Fit выполняются только по команде пользователя. Изменение полей
помечает предыдущий результат устаревшим. Дополнительные параметры доступны
в раскрывающихся группах; сворачивание группы не меняет расчёт.

Для новых расчётов elastic scattering по умолчанию используется **NRV1 (OpticMod)**.
В Windows встроенный адаптер находит `OpticMod.exe`, `opticmod2.exe` для
фолдинга и `3dwf.exe` для пространственной волновой функции в
`nrv_opticmod/bin/`. Они входят в репозиторий. Контрольные суммы находятся в
[`BINARY_PROFILE.json`](nrv_opticmod/bin/BINARY_PROFILE.json) и
[`EXTENSION_PROFILES.json`](nrv_opticmod/bin/EXTENSION_PROFILES.json).
Снимки научных баз
для работы с локальными справочниками размещаются в `app/storage/external/`.
В селекторе также можно выбрать Numerov или Fast screening. Fit в режиме NRV1
использует наш оптимизатор и оригинальный EXE для прямых расчётов.

Рабочие файлы NRV1 находятся в `app/storage/original_nrv/calls`. Для отдельной
проверки используйте временное хранилище, чтобы сохранить рабочие данные:

```powershell
$env:NRV_STORAGE_ROOT = Join-Path $env:TEMP 'nrv1-verification'
New-Item -ItemType Directory -Force -Path $env:NRV_STORAGE_ROOT | Out-Null
$env:NRV_OPTICMOD_HOME = $env:NRV_STORAGE_ROOT
.\.venv-nrv\Scripts\python.exe -m nrv_opticmod check --full
```

Ограничения и проверенные сценарии описаны в [отчёте интеграции](docs/before%2027_11/NRV1_ELASTIC_IMPLEMENTATION_RU.md).
