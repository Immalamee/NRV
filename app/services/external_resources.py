from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from app.services.ripl4 import RIPL4Library
from app.services.optman import status as optman_status


def _file_status(value: str | None) -> dict[str, Any]:
    path = Path(value).expanduser() if value else None
    return {
        "configured": bool(value),
        "path": str(path) if path else None,
        "exists": bool(path and path.exists()),
        "executable": bool(path and path.exists() and os.access(path, os.X_OK)),
    }


def resource_registry() -> dict[str, Any]:
    return {
        "ripl4": {
            "role": "Глобальные и локальные систематики оптических потенциалов",
            "integration": "native_parser_and_adapter",
            "status": RIPL4Library().summary(),
            "repository": "IAEA-NDS/RIPL-4",
        },
        "optman": {
            "role": "Независимый coupled-channels backend для деформированных ядер и систематик external_solver_only",
            "integration": "optional_external_backend",
            "status": optman_status(),
            "repository": "IAEA-NDS/OPTMAN",
            "note": "NRV не подменяет OPTMAN внутренним упрощением. Для реального запуска укажи OPTMAN_EXECUTABLE и добавь проверенный шаблон входного файла.",
        },
        "iaea_pd2019": {
            "role": "Будущий источник оценённых фотоядерных данных",
            "integration": "catalogued_not_used_in_omp_ranking",
            "repository": "IAEA-NDS/IAEA-PD2019",
        },
        "fendl_processed": {
            "role": "Будущий источник обработанных транспортных библиотек для fusion technology",
            "integration": "catalogued_not_used_in_omp_ranking",
            "repository": "IAEA-NDS/FENDL-Processed",
        },
        "janis": {
            "role": "Референс исследовательского процесса: выбор нуклида, таблицы, графики и сопоставление эксперимента с моделями",
            "integration": "capability_parity_without_runtime_dependency",
            "announced_web_service_shutdown": "2026-12-18",
            "note": (
                "NRV не зависит от JANIS API: полезные функции реализуются через EXFOR, IAEA "
                "ENDF MF4/MF34, AME2020, RIPL-4, DatasetFrame и исследовательские запуски."
            ),
        },
    }
