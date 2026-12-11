# Интерфейс NRV

Точка входа [app.js](app.js) подключена в [index.html](index.html) как ES-модуль. Сборка не требуется.

## Где вносить изменения

| Задача | Исходники |
| --- | --- |
| Изменить общие цвета, размеры и шрифты | [styles.css](styles.css) |
| Изменить стартовое состояние, запросы и навигацию | [core/state.js](core/state.js), [core/api.js](core/api.js), [core/navigation.js](core/navigation.js) |
| Изменить подпись с ключом `data-i18n` | [locales/ru.js](locales/ru.js), [locales/en.js](locales/en.js), [core/language.js](core/language.js) |
| Изменить главную страницу или чат | [hub/shell.js](hub/shell.js), [hub/layout.css](hub/layout.css), [hub/chat.js](hub/chat.js), [hub/messages.js](hub/messages.js), [hub-chat.css](hub-chat.css) |
| Изменить построение и выполнение плана | [hub/diagram.js](hub/diagram.js), [hub/plan-editor.js](hub/plan-editor.js), [hub/execution.js](hub/execution.js) |
| Изменить сравнение кривых и вывод вариантов | [hub/research-view.js](hub/research-view.js), [hub-research.js](hub-research.js) |
| Изменить поиск и выбор экспериментов | [experiments/search.js](experiments/search.js), [experiments/series.js](experiments/series.js), [experiments/workspace.js](experiments/workspace.js) |
| Перенести поля на экране рассеяния | [elastic-template.js](elastic-template.js), [elastic-template.css](elastic-template.css) |
| Изменить настройки подбора | [fit-modes.js](fit-modes.js), [optical/parameters.js](optical/parameters.js), [optical/availability.js](optical/availability.js) |
| Проследить запуск расчёта | [optical/request.js](optical/request.js) формирует параметры, [optical/jobs.js](optical/jobs.js) управляет заданиями, [optical/results.js](optical/results.js) отображает результат |
| Изменить график и его экспорт | [charts/cross-section.js](charts/cross-section.js), [charts/series.js](charts/series.js), [charts/axes.js](charts/axes.js), [charts/export.js](charts/export.js) |
| Изменить карту и карточку ядра | [nuclides/map.js](nuclides/map.js), [chart-navigation.js](chart-navigation.js), [nuclide-panel.js](nuclide-panel.js) |
| Изменить экраны распада | [decay/alpha.js](decay/alpha.js), [decay/beta.js](decay/beta.js), [decay/decay.css](decay/decay.css) |
| Изменить историю, модули или базу знаний | [history/workflows.js](history/workflows.js), [modules/catalog.js](modules/catalog.js), [knowledge/library.js](knowledge/library.js) |

## Связи между файлами

Обработчики из разметки связаны с функциями в [core/actions.js](core/actions.js). Например, кнопка с `data-click="runOptical:true"` запускает расчёт с подгонкой. Для подписей используйте `tr` и одинаковые ключи в обоих словарях.

При обновлении списка параметров `renderFitChecks` синхронно отправляет событие `nrv:fit-rendered` на элементе `#fitChecks`. Шаблон группирует поля, сохраняя порядок выбранных параметров для решателя. При переносе элементов сохраняйте их идентификаторы и обработчики.

## Проверка правок

Из корня проекта выполните команды в PowerShell. Нужны Node.js, pnpm и Edge.

```powershell
pnpm install --frozen-lockfile
pnpm test:structure
pnpm check:ui
.\.venv-nrv\Scripts\python.exe -m scripts.run_ui
```

Для проверки одного экрана передайте имя сценария без расширения, например
`python -m scripts.run_ui chart_compact`. Каждый сценарий получает отдельный сервер
и временное хранилище. Снимки карты сохраняются в `test-results/nuclide-map`.
