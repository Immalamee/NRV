from __future__ import annotations

from typing import Any


def janis_capability_audit() -> dict[str, Any]:
    """NRV capability parity audit against the useful JANIS workflow.

    JANIS is treated as a reference workflow, not as a mandatory runtime
    dependency. This keeps NRV usable after the announced web-service shutdown.
    """
    capabilities = [
        {
            "capability": "Поиск экспериментальных наборов",
            "janis_role": "EXFOR search and browsing",
            "nrv_status": "implemented",
            "nrv_component": "IAEA EXFOR x4list/x4get connector",
        },
        {
            "capability": "Табличный просмотр и выгрузка точек",
            "janis_role": "tables/export",
            "nrv_status": "implemented",
            "nrv_component": "DatasetFrame, JSON-FY/CSV import, provenance",
        },
        {
            "capability": "Сопоставление нескольких наборов",
            "janis_role": "multi-dataset comparison",
            "nrv_status": "implemented",
            "nrv_component": "dataset catalogue and segmented multi-series plots",
        },
        {
            "capability": "Сопоставление эксперимента и расчёта",
            "janis_role": "evaluated/experimental overlay",
            "nrv_status": "implemented",
            "nrv_component": "EXFOR DatasetFrame + IAEA ENDF MF4/MF34 + optical-model curve",
        },
        {
            "capability": "Работа с оценёнными библиотеками",
            "janis_role": "JEFF/ENDF/JENDL browsing",
            "nrv_status": "implemented_for_angular_distributions",
            "nrv_component": "IAEA ENDF e4list/e4get connector for MF4/MF34; RIPL-4 optical-model systematics",
        },
        {
            "capability": "Выбор нуклида",
            "janis_role": "nuclide chart navigation",
            "nrv_status": "implemented",
            "nrv_component": "periodic table + AME2020 chart of nuclides",
        },
        {
            "capability": "Сохранение исследовательского состояния",
            "janis_role": "workspace/session",
            "nrv_status": "implemented",
            "nrv_component": "workspace, research runs, clone/repeat/compare",
        },
        {
            "capability": "Произвольный естественно-языковой запрос",
            "janis_role": "not a core JANIS feature",
            "nrv_status": "implemented",
            "nrv_component": "qwen3.5:9b assisted router with deterministic physics guards",
        },
    ]
    completed = sum(1 for item in capabilities if item["nrv_status"] in {"implemented", "implemented_for_optical_model", "implemented_for_angular_distributions"})
    return {
        "reference": "JANIS",
        "runtime_dependency": False,
        "announced_web_service_shutdown": "2026-12-18",
        "summary": {
            "capabilities_checked": len(capabilities),
            "covered": completed,
            "partial": sum(1 for item in capabilities if item["nrv_status"] == "partial"),
        },
        "capabilities": capabilities,
        "decision": (
            "Не привязывать NRV к JANIS API. Сохранять полезный JANIS-процесс локально: "
            "выбор нуклида, поиск EXFOR, табличные данные, сравнение кривых и происхождение результатов."
        ),
        "remaining_gap": "Полный универсальный браузер всех секций и всех библиотек JANIS не копируется. Для текущей задачи NRV встроены экспериментальные EXFOR-данные, оценённые угловые распределения MF4/MF34 через IAEA ENDF API и RIPL-4 для оптической модели.",
    }
