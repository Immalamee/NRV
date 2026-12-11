from __future__ import annotations

from typing import Any

SUPPORTED_LOCALES = {"en", "ru"}

_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "experiment.selected": "Selected experimental dataset {dataset_id}.",
        "experiment.not_found": "No compatible experimental dataset was selected; fitting is disabled.",
        "omp.prepared": "Prepared {count} optical-potential candidate(s) for baseline screening.",
        "baseline.selected": "Selected {candidate_id} as the best no-fit starting approximation.",
        "baseline.failed": "All optical-potential candidates failed.",
        "fit.disabled": "Automatic fitting was disabled.",
        "fit.no_dataset": "No experimental dataset is available, so fitting was not attempted.",
        "fit.accepted": "Accepted {stage_name} for {candidate_id}.",
        "fit.rejected": "No staged fit improved both global and local agreement; the no-fit baseline remains recommended.",
        "workflow.paused": "Workflow paused after {stage}.",
        "workflow.completed": "Workflow completed.",
        "workflow.resumed": "Workflow resumed from {stage}.",
        "workflow.invalidated": "Downstream stages were invalidated after the researcher changed {fields}.",
        "validation.ok": "No blocking physical or numerical consistency problem was detected.",
        "validation.warning": "The calculation completed with {count} warning(s).",
        "module.uploaded": "External module {module_id} was installed.",
    },
    "ru": {
        "experiment.selected": "Выбран экспериментальный набор {dataset_id}.",
        "experiment.not_found": "Совместимый экспериментальный набор не выбран; фитирование отключено.",
        "omp.prepared": "Подготовлено кандидатов оптического потенциала: {count}.",
        "baseline.selected": "В качестве лучшего стартового приближения без фитинга выбран {candidate_id}.",
        "baseline.failed": "Не удалось рассчитать ни один кандидат оптического потенциала.",
        "fit.disabled": "Автоматическое фитирование отключено.",
        "fit.no_dataset": "Экспериментальные данные отсутствуют, поэтому фитирование не выполнялось.",
        "fit.accepted": "Принят этап {stage_name} для {candidate_id}.",
        "fit.rejected": "Ни один безопасный этап фитирования не улучшил одновременно глобальное и локальное согласие; рекомендуется исходный расчёт без фитинга.",
        "workflow.paused": "Конвейер остановлен после этапа {stage}.",
        "workflow.completed": "Конвейер завершён.",
        "workflow.resumed": "Конвейер продолжен с этапа {stage}.",
        "workflow.invalidated": "Последующие этапы сброшены после изменения полей: {fields}.",
        "validation.ok": "Блокирующих физических или численных несогласованностей не обнаружено.",
        "validation.warning": "Расчёт завершён с предупреждениями: {count}.",
        "module.uploaded": "Внешний модуль {module_id} установлен.",
    },
}


def normalize_locale(value: str | None) -> str:
    locale = str(value or "en").strip().lower().replace("_", "-").split("-", 1)[0]
    return locale if locale in SUPPORTED_LOCALES else "en"


def tr(key: str, locale: str | None = "en", **values: Any) -> str:
    loc = normalize_locale(locale)
    template = _MESSAGES.get(loc, {}).get(key) or _MESSAGES["en"].get(key) or key
    try:
        return template.format(**values)
    except (KeyError, ValueError, IndexError, AttributeError, TypeError):
        return template


def bilingual(key: str, **values: Any) -> dict[str, str]:
    return {locale: tr(key, locale, **values) for locale in sorted(SUPPORTED_LOCALES)}
