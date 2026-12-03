# External scientific sources

The project keeps external scientific sources traceable and does not silently present them as NRV-authored data.

## RIPL-4 optical segment

- Repository: `IAEA-NDS/RIPL-4`
- Bundled files:
  - `app/storage/external/ripl4/om-index.txt`
  - `app/storage/external/ripl4/om-parameter-u.dat`
- Provenance and SHA-256: `app/storage/external/ripl4/source.json`
- Refresh endpoint: `POST /api/ripl4/sync`

The parser preserves library IDs, authors, references, declared projectile/target/energy ranges and adapter warnings.

## OPTMAN

- Repository: `IAEA-NDS/OPTMAN`
- Role: optional external coupled-channels solver for records marked `external_solver_only`
- Configuration: environment variable `OPTMAN_EXECUTABLE`

NRV currently reports installation status and keeps CC candidates separate. It does not claim to reproduce an OPTMAN calculation without a validated executable/input adapter.

## IAEA-PD2019 and FENDL-Processed

These repositories are registered in the external-resource catalog for future photonuclear and transport-data modules. They are not used in the current optical-systematics ranking.

## AME2020

В проект включена локальная копия `mass_1.mas20.txt` из Atomic Mass Evaluation 2020. В интерфейсе и API сохраняются источник, контрольная сумма и сведения об оценочных значениях. Команда синхронизации использует официальный адрес AMDC/IAEA.

## OPTMAN

NRV не включает исполняемый файл OPTMAN. Адаптер запускает отдельно установленную программу, передаёт подготовленный входной файл и анализирует созданные выходные таблицы. В архив включён только официальный пример входного файла rigid-rotor для проверки конфигурации.

## NUBASE2020 — карта нуклидов

Локальный файл: `app/storage/external/nubase2020/nubase_3.mas20.txt`.
Источник: https://www-nds.iaea.org/amdc/ame2020/nubase_3.mas20.txt
Контрольная сумма и дата получения: `source.json` рядом с данными.
Ссылка на оценку: F.G. Kondev et al., Chinese Physics C 45, 030001 (2021), https://doi.org/10.1088/1674-1137/abddae.
AMDC просит ссылаться на публикацию оценки; отдельная лицензия набора на странице загрузки не указана.
Используются только основные состояния (i=0), по ключу (Z,A); изомеры исключены.
