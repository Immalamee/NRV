# OpticMod — отдельный модуль интеграции

Версия адаптера 1.0.0, выделена из NRV 3.2, 07.11.2026.

В комплекте оригинальные неизменённые Windows x86 бинарники OpticMod.exe, opticmod2.exe и 3dwf.exe, Python-адаптер и документация. Бинарники не являются новой сборкой ядра: новым является слой интеграции. Исходников численного ядра в полученном NRVJINR.7z не было.

Это самостоятельный модуль для встраивания в чужую систему, не патч всей NRV. Здесь нет её интерфейса, баз, моделей LLM, пользовательских конфигураций, агента и установщика обновления.

## Начало работы

Нужны Windows и Python 3.10+. В существующем Python-окружении из папки этого архива:

```bat
python -m pip install .
python -m nrv_opticmod status
python -m nrv_opticmod preview examples\woods_saxon\request.json
python -m nrv_opticmod run examples\woods_saxon\request.json
python -m nrv_opticmod check
```

Можно работать из исходной папки без установки пакета после `python -m pip install "pydantic>=2.10,<3"`.
Для редактирования исходников при интеграции удобно `python -m pip install -e .`.
CHECK_OPTICMOD.bat запускает тот же набор проверок через текущий `python` из PATH.
Linux может формировать входы и выполнять unit-тесты; Windows EXE без совместимого runtime не запускаются. Совместимый runtime выбирается явно через command_prefix; автоматической установки Wine нет.

## Использование из Python

```python
from nrv_opticmod import OriginalRequest, run, preview, status

request = OriginalRequest.model_validate_json(
    open("examples/woods_saxon/request.json", encoding="utf-8").read()
)
print(status())
inputs = preview(request)       # без запуска EXE
result = run(request)         # блокирующий вызов процесса
angles = result["angular_distribution"]["angles_deg"]
cross_section = result["angular_distribution"]["total_mb_sr"]
```

Поддержаны обычный Woods–Saxon, proximity, double folding/OpticMod2, встроенная старая подгонка, радиальные функции и пространственная плотность в сечении y=0. Примеры каждого режима — examples. Для модификации используйте request.model_dump(), измените словарь и повторно OriginalRequest.model_validate(...): это проверяет сочетания режимов.

## Пути и настройки

По умолчанию комплектные EXE находятся внутри пакета nrv_opticmod/bin и проверяются по хешу. Рабочая папка интеграции — текущий cwd, либо NRV_OPTICMOD_HOME. Результаты: opticmod_runs/original_nrv/calls/NRV-... в этой папке. Можно задать независимый NRV_ORIGINAL_WORK_ROOT, тогда каталоги calls/locks находятся прямо под ним.
В production задайте рабочую папку явно, с правом записи. Короткий ASCII-путь предпочтителен для старых EXE; пользовательские Windows-прогоны с исходным путём уже были успешными, универсальная поддержка Unicode не гарантируется.

Опциональный nrv_original.local.json в рабочей папке имеет приоритет. NRV_ORIGINAL_CONFIG может указывать его явный путь. Пример структуры (пути замените своими):

```json
{
  "executable": "C:/engines/OpticMod.exe",
  "executable_opticmod2": "C:/engines/opticmod2.exe",
  "executable_3dwf": "C:/engines/3dwf.exe",
  "timeout_seconds": 120,
  "max_parallel": 1,
  "command_prefix": []
}
```

Относительные пути EXE разрешаются от NRV_OPTICMOD_HOME/cwd, а не от местонахождения JSON. Без собственной настройки дополнительных EXE используются комплектные копии с проверкой хеша. Существующие пользовательские JSON и переменные среды чужой системы не изменяются.

На один вызов создаётся отдельный каталог: request/effective input, хеши, входные файлы, stdout/stderr, сырые выходы, result.json или failure.json. run() выбрасывает OriginalBackendError при ошибке. Расчёт не подменяется другим решателем. Ограничение времени 1..600 секунд; слот параллельности общий через файловые блокировки. Для отмены worker может использовать NRV_ORIGINAL_CANCEL_FILE — путь к отдельному файлу-флагу; создание файла отменяет вызов. Переменные окружения задавайте на отдельный worker, не меняйте их глобально между одновременно работающими потоками.

## HTTP по желанию

Основной пакет требует только Pydantic. Дополнительный пример FastAPI-router доступен после `python -m pip install ".[api]"`:

```python
from fastapi import FastAPI
from nrv_opticmod.api import router
app = FastAPI()
app.include_router(router, prefix="/api")
```

GET /api/original/status, /schema; POST /api/original/preview, /calculate; GET /api/original/calls/{call_id}/artifacts/{name}.
Это синхронный HTTP-пример, не готовая очередь/авторизация. В существующей системе лучше вызывать run() через её собственную очередь и оставлять аутентификацию на стороне хозяина приложения. Ссылки raw_artifacts используют этот стандартный /api/original префикс; для другого префикса переназначьте URL при выдаче результата.

## Проверено и ограничения

Подтверждено пользовательским Windows-отчётом: обычный OpticMod без/с экспериментом, proximity, встроенная подгонка и partial/3D завершились успешно. Folding тогда упал на чтении S-матрицы. В текущем адаптере исправлен подтверждённый разбором EXE формат OpticMod2: заголовок — число строк; у обычного OpticMod — последний L. Повторного Windows-прогона folding после этого исправления пока нет. Формат не ослаблен до принятия обрывков: проверяются точное количество строк, столбцы, индексы и конечность.

Успешный запуск и совпадение файловых контрактов не доказывают физическую точность. Конвенции spin-orbit, нормировка волновых функций и native CHI/CHIN/SIG требуют независимых эталонов. near/far не являются nuclear/Rutherford и так не переименовываются. Глубины в каноническом запросе — signed MeV, модуль ничего автоматически не меняет в их знаке. r0 в WS и физический R в плотностях folding не смешиваются.

Legacy-fit: WS, 1–5 параметров из исходных кодов 1–17, эксперимент обязателен. Не совмещается с folding/proximity и волновыми функциями. Волновой режим здесь поддержан для spin2=0. Пространственный результат — сечение y=0, не произвольный трёхмерный объём. Folding требует собственных обоснованных плотностей: стандартные числа — примеры. JSON Schema: `python -m nrv_opticmod schema`.

Для ChatGPT-интеграции сначала передайте README и INTEGRATION_FOR_CHATGPT.md вместе с этим ZIP. Для разработки: `python -m pip install ".[test]"`, затем `python -m pytest tests -q`. Синтетические fixtures используются только тестами, никогда не выбираются автоматически как расчётчик.
