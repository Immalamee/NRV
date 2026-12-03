# NRV FRESCO elastic-scattering adapter

Это внешний модуль для меню **Modules** в NRV.

Он умеет:

1. Принять JSON с системой, энергией, сеткой и параметрами Woods–Saxon.
2. Создать корректный namelist-файл `fresco.in` для упругого рассеяния.
3. Работать сразу без бинарника в режиме `"run_fresco": false` — это проверяет контракт подключаемого модуля и позволяет скачать входной файл.
4. При `"run_fresco": true` найти `fresco.exe`, `frescox.exe`, `fresco` или `frescox`, запустить программу без shell и сохранить все `fort.*` файлы.
5. Попытаться извлечь угловое распределение из `fort.16`, `fort.200` или `fort.201` в `angular_distribution.csv`.

## Установка

В NRV откройте **Modules → Install ZIP module** и загрузите `NRV_FRESCO_ELASTIC_ADAPTER.zip`.

## Быстрая проверка без FRESCO

Выберите модуль и вставьте содержимое `sample_payload.json` в поле payload. Оставьте:

```json
"run_fresco": false
```

После запуска появится `fresco.in`.

## Реальный запуск

Получите FRESCO/FRESCOX из официального проекта и добавьте исполняемый файл в поле **Input files** при запуске модуля. Поддерживаются имена:

- `fresco.exe`
- `frescox.exe`
- `fresco`
- `frescox`

Затем установите:

```json
"run_fresco": true
```

Можно также указать имя вложения явно:

```json
"fresco_executable": "frescox.exe"
```

Бинарник FRESCO в архив не включён. Модуль является адаптером к официальному внешнему коду, а не его заменой.
