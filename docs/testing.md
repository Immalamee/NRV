# Проверки

В PowerShell из корня установленного проекта выполните

```powershell
.\.venv-nrv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv-nrv\Scripts\ruff.exe check .
.\.venv-nrv\Scripts\ruff.exe format --check .
.\.venv-nrv\Scripts\python.exe -m pytest -q -rs
```

Для проверки приложенных программ на контрольных примерах перед запуском
pytest задайте `$env:NRV_CALCULATOR_TEST_PACK = "data/calculators.zip"`.
Тест запускает программы напрямую. Используйте только доверенный архив.
Проверка изоляции выполняется отдельно с `NRV_CALCULATOR_IMAGE` и работающим Docker.

## Интерфейс

Нужны Node.js 24, pnpm 11 и Edge. Запускать сервер вручную не требуется.

```powershell
pnpm install --frozen-lockfile
pnpm test:structure
pnpm check:ui
.\.venv-nrv\Scripts\python.exe -m scripts.run_ui
.\.venv-nrv\Scripts\python.exe -m scripts.run_ui nrv1_ui hub_plans_ui
```

Последняя команда запускает реальные расчёты NRV1 в Windows и может занять
несколько минут. Для каждого сценария создаются отдельные хранилище и сервер.
Сценарии импорта сторонних программ требуют дополнительных пакетов и Docker.

[Проверки GitHub Actions](../.github/workflows/checks.yml) разделены между
Windows с Edge и Linux с Docker.
