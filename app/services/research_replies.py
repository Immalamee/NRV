import re

from app.services.research_journal import unit


_REASONS = {
    "detail_unavailable": ("Записанной причины нет", "No reason was recorded"),
    "energy_unconfirmed": ("энергия измерений не подтверждена", "measurement energy was unconfirmed"),
    "energy_tolerance": ("энергия за пределами допуска", "energy was outside tolerance"),
    "channel_mismatch": ("канал реакции отличается", "reaction channel did not match"),
    "reaction_mismatch": ("реакция отличается", "reaction did not match"),
    "reaction_unconfirmed": ("реакция не подтверждена", "reaction identity was unconfirmed"),
    "observable_incompatible": ("несовместимая наблюдаемая", "incompatible observable"),
    "units_incompatible": ("несовместимые единицы", "incompatible units"),
    "frame_incompatible": ("несовместимая система отсчёта", "incompatible reference frame"),
    "no_points": ("пригодные точки отсутствуют", "no usable points"),
    "unusable_points": (
        "не выполнены требования к количеству и различию углов",
        "point count or distinct-angle requirement was not met",
    ),
    "download_unavailable": ("загрузить измерения не удалось", "the data could not be downloaded"),
    "demo_only": ("демонстрационные данные", "demonstration data"),
    "first_compatible_dataset": (
        "первый подходящий набор в порядке поиска",
        "first compatible dataset in the search ranking",
    ),
    "user_dataset_selection": ("выбран пользователем", "selected by the user"),
    "compatible_dataset": ("подходит для подгонки", "compatible with fitting"),
    "fit_grid_unavailable": (
        "не удалось подготовить расчётную сетку для подгонки",
        "no valid integration grid for this fit",
    ),
    "fit_omp_unavailable": (
        "на энергии набора не удалось подобрать ОМП",
        "no OMP could be prepared at the measurement energy",
    ),
    "exfor_timeout": ("истёк лимит времени поиска EXFOR", "EXFOR search timed out"),
    "exfor_unavailable": ("EXFOR был недоступен", "EXFOR was unavailable"),
    "exfor_busy": ("поиск EXFOR был занят", "EXFOR search capacity was busy"),
    "exfor_partial": ("часть запросов к EXFOR завершилась ошибкой", "some EXFOR requests failed"),
    "no_fit_data": (
        "для подгонки не нашлось совместимых измерений среди полученных наборов",
        "no retrieved measurements were compatible with fitting",
    ),
    "solver_failed": ("ошибка расчёта", "solver failed"),
    "verification_failed": ("ошибка финальной проверки", "final verification failed"),
    "verification_budget": (
        "исчерпан бюджет финальной проверки",
        "the final verification budget was exhausted",
    ),
    "not_finalized": (
        "попытка не дошла до финальной проверки",
        "the attempt did not reach final verification",
    ),
    "physical_bounds": (
        "нарушены физические ограничения профиля",
        "a physical constraint of the profile was violated",
    ),
    "common_grid_unstable": (
        "результат нестабилен при уточнении расчётной сетки",
        "the result was unstable on grid refinement",
    ),
    "dominant_fallback_points": (
        "улучшение оказалось чувствительно к точкам без указанной погрешности",
        "the improvement depended on points without a reported uncertainty",
    ),
    "baseline_not_verified": (
        "исходный расчёт не прошёл численную проверку",
        "the baseline did not pass numerical verification",
    ),
    "wins_final_comparison": (
        "улучшение подтверждено в финальном сравнении на общей сетке",
        "the improvement was verified in the final comparison on a common grid",
    ),
    "lower_final_rank": (
        "вариант уступил в финальном сравнении",
        "the attempt ranked lower in the final comparison",
    ),
    "lower_baseline_rank": (
        "вариант уступил по оценке исходной кривой",
        "the baseline scored lower in the ranking",
    ),
    "best_baseline_score": (
        "лучшая оценка исходного расчёта с учётом применимости и проверок",
        "best baseline score after applicability and validation checks",
    ),
    "scope_and_record_order": (
        "из близких кривых выбрали систематику по области применимости и порядку в каталоге",
        "applicability and catalog order selected the baseline among similar curves",
    ),
    "scope_tie_break": (
        "среди близких кривых применили правило области применимости и порядка в каталоге",
        "applicability and catalog order broke the tie between similar curves",
    ),
    "researcher_choice": (
        "при выборе учтено явное указание исследователя",
        "the researcher explicitly requested this potential",
    ),
    "omp_incompatible": (
        "систематика несовместима с условиями",
        "the potential is incompatible with the conditions",
    ),
    "omp_adapter_unavailable": (
        "подходящий адаптер расчёта недоступен",
        "no supported calculation adapter was available",
    ),
    "screening_limit": ("за пределами числа вариантов для расчёта", "outside the screening limit"),
    "source_filter": ("вне выбранного источника систематик", "outside the requested catalog source"),
    "manual_potential": ("расчёт задан с ручным потенциалом", "a manual potential was requested"),
    "outside_declared_scope": (
        "вне заявленной области применимости для предварительного выбора",
        "outside the declared applicability range for initial selection",
    ),
    "omp_missing_parameters": ("адаптер не вернул параметры ОМП", "the adapter returned no OMP parameters"),
    "omp_evaluation_failed": (
        "не удалось вычислить параметры ОМП",
        "the OMP parameters could not be evaluated",
    ),
    "proposed_for_screening": ("предложен для предварительной проверки", "proposed for screening"),
    "no_fit_beats_baseline": (
        "финальное сравнение оставило исходный потенциал",
        "the final comparison retained the baseline",
    ),
    "in_declared_scope": (
        "условия входят в опубликованный диапазон",
        "the conditions are within the published range",
    ),
    "extrapolation": (
        "систематика применяется вне опубликованного диапазона",
        "the systematic is extrapolated outside its published range",
    ),
    "collision_class": (
        "опубликованная модель для этого класса столкновений",
        "a published model for this class of collisions",
    ),
    "projectile_analogue": (
        "пробный ОМП для похожего снаряда",
        "a trial OMP published for a similar projectile",
    ),
    "starting_scope": (
        "стартовый ОМП выбран по области применимости и происхождению",
        "the starting OMP was chosen by applicability and provenance",
    ),
    "omp_automatic_disabled": (
        "формула отключена для автоматического подбора",
        "the formula is disabled for automatic screening",
    ),
    "omp_catalog_changed": (
        "запись стала недоступна к моменту расчёта",
        "the catalog entry became unavailable before calculation",
    ),
    "single_omp_selected": ("запуск ограничен выбранным ОМП", "the run is limited to the selected OMP"),
    "not_in_confirmed_shortlist": (
        "запись отсутствовала в подтверждённом списке",
        "the entry was outside the confirmed shortlist",
    ),
    "no_eligible_local_fit": (
        "ни одна попытка не допущена к финальной проверке",
        "no attempt qualified for final verification",
    ),
    "parameter_drift": (
        "изменение параметров превысило заданный предел",
        "parameter drift exceeded the requested limit",
    ),
    "rank_deficient": (
        "данные не определяют варьируемые параметры независимо",
        "the data do not determine the varied parameters independently",
    ),
    "ill_conditioned": ("оценки параметров неустойчивы", "parameter estimates are ill-conditioned"),
    "validation_failed": (
        "вариант не прошёл валидацию расчёта",
        "the attempt did not pass calculation validation",
    ),
    "quality_rejected": ("не пройдена проверка качества кривой", "the curve failed a quality check"),
    "quality_unavailable": ("метрики качества отсутствуют", "quality metrics are unavailable"),
}
_STATES = {
    "selected": ("выбран", "selected"),
    "available": ("доступен", "available"),
    "excluded": ("исключён", "excluded"),
    "failed": ("ошибка расчёта", "solver failure"),
    "rejected": ("отклонён", "rejected"),
    "not_verified": ("без подтверждения", "not verified"),
    "insufficient_evidence": ("мало данных", "insufficient evidence"),
}


def _label(options, ru):
    return options[0 if ru else 1]


def issue(code, ru):
    messages = {
        "ambiguous_run": (
            "Уточните, какое исследование имеется в виду. Можно указать номер исследования в чате, считая с первого завершённого.",
            "Which study do you mean? You can give its number in this chat, counted from the first completed study.",
        ),
        "unavailable_run": (
            "Это исследование недоступно в текущем чате.",
            "That study is unavailable in this chat.",
        ),
        "pending": (
            "Расчёт ещё идёт. Итог появится в карточке исследования.",
            "The calculation is still running. Its result will appear in the study card.",
        ),
        "draft": (
            "Завершённого расчёта для этих условий пока нет. Если план готов, нажмите «Подтвердить и запустить».",
            "There is no completed calculation for these conditions yet. Confirm and run the plan when ready.",
        ),
        "invalid_input": (
            "Уточните номер попытки или диапазон углов от 0° до 180°.",
            "Specify the attempt number or an angular interval between 0° and 180°.",
        ),
    }
    return _label(messages.get(code, messages["draft"]), ru)


def num(value):
    return format(value, ".4g") if isinstance(value, (int, float)) and not isinstance(value, bool) else "-"


def _text(value):
    return re.sub(r"[\[\]<>|\x00-\x1f]", " ", str(value or "")).strip()


def _reason(code, ru):
    return _label(_REASONS.get(code, _REASONS["detail_unavailable"]), ru)


def _sentence(text):
    return text[:1].upper() + text[1:]


def _states(row, ru):
    return _label(_STATES.get(row.get("state"), _STATES["not_verified"]), ru)


def _bound(check, ru):
    value, expected = check.get("actual"), check.get("expected")
    if check.get("parameter") and isinstance(expected, list) and len(expected) == 2:
        u = " " + check["unit"] if check.get("unit") else ""
        return f"{_text(check['parameter'])} = {num(value)}{u} ({'допуск' if ru else 'allowed'} {num(expected[0])}-{num(expected[1])}{u})"
    if check.get("reason") == "imaginary_radius_greater_than_real" and isinstance(value, dict):
        return (
            f"R_W = {num(value.get('imaginary'))} fm, R_V = {num(value.get('real'))} fm "
            f"({'требуется' if ru else 'required'} R_W > R_V)"
        )
    label = {
        "score_improved": ("устойчивая оценка ошибки", "robust error score"),
        "chi2_not_worse": ("χ²/N", "χ²/N"),
        "local_residual_safe": ("максимальное отклонение точки", "largest point residual"),
        "catastrophic_points_not_increased": (
            "число точек с крайне большим отклонением",
            "count of very large point residuals",
        ),
        "contiguous_bad_region_safe": ("соседние плохо описанные точки", "adjacent poorly fitted points"),
        "aicc_complexity_safe": ("AICc", "AICc"),
        "parameter_drift_within_requested_limit": (
            "относительное изменение параметра",
            "relative parameter change",
        ),
    }.get(check.get("reason"))
    if label:
        unit_label = (
            {"points": "точек", "fraction": "доли"}.get(check.get("unit"), check.get("unit"))
            if ru
            else check.get("unit")
        )
        u = " " + unit_label if unit_label else ""
        phase = (
            (" на финальной сетке" if ru else " on the final grid") if check.get("phase") == "final" else ""
        )
        return (
            f"{_label(label, ru)}{phase} - {num(value)}{u} ({'предел' if ru else 'limit'} {num(expected)}{u})"
        )
    return ""


def _fit_summary(row, ru):
    label = (
        ("Попытка" if ru else "Attempt") + " " + str(row["attempt"])
        if row.get("attempt")
        else ("Подгонка" if ru else "Fit")
    )
    name = _text(row.get("name"))
    state = (
        {"selected": "принята", "available": "прошла проверку", "rejected": "отклонена"}.get(
            row["state"], _states(row, ru)
        )
        if ru
        else _states(row, ru)
    )
    return f"{label}{f' ({name})' if name else ''} - {state}. {_sentence(_reason(row['reason'], ru))}."


def _fit(query, reading, ru):
    records = reading["records"]
    if re.search(r"таблиц|\btable\b|страниц|next page", query, re.I):
        columns = (
            ("Попытка", "ОМП", "χ²/N до", "χ²/N после", "Решение")
            if ru
            else ("Attempt", "OMP", "χ²/N before", "χ²/N after", "Decision")
        )
        rows = []
        for row in records:
            if row["stage"] != "fit":
                continue
            bounds = [text for check in row.get("failed_checks", []) if (text := _bound(check, ru))]
            reason = ". ".join([_sentence(_states(row, ru)), _sentence(_reason(row["reason"], ru)), *bounds])
            rows.append(
                [
                    str(row.get("attempt") or "-"),
                    _text(row.get("name")) or "-",
                    num(row.get("chi2_before")),
                    num(row.get("chi2_after")),
                    reason,
                ]
            )
        return (["Сохранённые попытки подгонки." if ru else "Saved fit attempts."] if rows else []), {
            "columns": columns,
            "rows": rows,
        }
    fit = next((row for row in records if row["stage"] == "fit"), None)
    if not fit:
        return [], None
    before, after = fit.get("chi2_before"), fit.get("chi2_after")
    lines = [_fit_summary(fit, ru)]
    if fit.get("energy_mev") is not None:
        lines.append(
            ("Энергия подгонки" if ru else "Fit energy")
            + f" - {num(fit['energy_mev'])} {'МэВ' if ru else 'MeV'} {_text(fit.get('frame')).upper()}."
        )
    if before is not None or after is not None:
        lines.append(
            f"χ²/N {'до' if ru else 'before'} - {num(before)}, {'после' if ru else 'after'} - {num(after)}."
        )
    if fit.get("chi2_final") is not None and fit["chi2_final"] != after:
        lines.append(
            f"χ²/N {'на финальной сетке' if ru else 'on the final grid'} - {num(fit['chi2_final'])}."
        )
    bounds = [
        line
        for check in records
        if check["stage"] == "fit_check" and check.get("severity") == "error" and (line := _bound(check, ru))
    ]
    if bounds:
        lines.append(
            ("Нарушенные ограничения. " if ru else "Violated constraints. ") + ". ".join(bounds) + "."
        )
        if before is not None and after is not None and after < before:
            lines.append(
                "Кривая стала ближе к точкам, но нарушение обязательной границы исключило её из выбора."
                if ru
                else "The curve matched the points better, but the hard constraint disqualified it."
            )
    names = fit.get("varied") or []
    initial, final = fit.get("before") or {}, fit.get("after") or {}
    if names:
        changes = [
            f"{_text(p)} {num(initial[p])} / {num(final[p])} {unit(p)}".strip()
            for p in names
            if p in initial and p in final
        ]
        lines.append(
            ("Варьировали" if ru else "Varied")
            + " "
            + (", ".join(changes) or ", ".join(map(_text, names)))
            + "."
        )
    if fit.get("inherited") and re.search(
        r"параметр|parameter|унаслед|inherit|фиксирован|held fixed", query, re.I
    ):
        lines.append(
            ("Сохранили исходные значения" if ru else "Kept the starting values of")
            + " "
            + ", ".join(map(_text, fit["inherited"]))
            + "."
        )
    recommendation = next(
        (row for row in reading.get("selected", []) if row["stage"] == "fit" and row["ref"] != fit["ref"]),
        None,
    )
    if recommendation:
        recommendation_line = ("Система рекомендует попытку" if ru else "The system recommends attempt") + (
            f" {recommendation['attempt']} ({_text(recommendation.get('name'))})."
        )
        if re.search(r"брать|which.*(?:use|take)", query, re.I):
            lines.insert(0, recommendation_line)
        else:
            lines.append(recommendation_line)
    return lines, None


def _experiment(query, reading, ru):
    records = reading["records"]
    rows = [row for row in records if row["stage"] == "experiment"]
    reasons = [row for row in records if row["stage"] == "search" and row["state"] == "limited"]
    reject = re.search(r"отброс|отклон|исключ|reject|discard|exclud", query, re.I)
    named = [
        row
        for row in rows
        if (row.get("dataset") or {}).get("source_id")
        and row["dataset"]["source_id"].lower() in query.lower()
    ]
    selected = [row for row in rows if row["state"] == "selected"]
    lines = []
    for row in (named or (rows[:3] if reject else selected or rows[:2]))[:3]:
        dataset = row.get("dataset") or {}
        energy = (
            f", {num(dataset.get('energy_mev'))} {'МэВ' if ru else 'MeV'} {_text(dataset.get('energy_frame')).upper()}"
            if dataset.get("energy_mev") is not None
            else ""
        )
        name = _text(dataset.get("source_id") or dataset.get("id") or dataset.get("source")) or (
            "Набор" if ru else "Dataset"
        )
        reason = _reason(row["reason"], ru)
        if row["reason"] == "energy_tolerance":
            reason += f" ({num(row.get('actual'))} {'МэВ при допуске' if ru else 'MeV at a tolerance of'} {num(row.get('expected'))} {'МэВ' if ru else 'MeV'} LAB)"
        lines.append(f"{name}{energy} - {reason}.")
    if not lines:
        lines.append(
            "В доступной записи подходящий набор не найден."
            if ru
            else "No compatible dataset was found in the available record."
        )
    if reasons:
        first = next((row for row in reasons if row["reason"] != "search_scope"), reasons[0])
        if first["reason"] != "search_scope":
            lines.append(
                ("Поиск неполный. " if ru else "The search was incomplete. ")
                + _sentence(_reason(first["reason"], ru))
                + "."
            )
        else:
            lines.append(
                "Поиск охватил только часть каталога."
                if ru
                else "The search covered a limited part of the catalog."
            )
        count = next((row.get("returned") for row in records if row["reason"] == "search_scope"), None)
        if count is not None:
            lines.append(
                ("Наборов для рассмотрения - " if ru else "Datasets returned for consideration - ")
                + str(count)
                + "."
            )
    return lines


def _omp(query, reading, ru):
    records = reading["records"]
    compared = reading.get("comparison")
    if compared and compared["state"] == "available":
        names = {row["ref"]: _text(row.get("name")) for row in records}
        a, b = [names.get(ref) or "ОМП" for ref in compared["refs"]]
        band = compared["most_distinct"]
        low, high = map(num, band["angles_deg"])
        lines = [
            f"{a} {'и' if ru else 'and'} {b} - {'среднеквадратичное относительное расхождение' if ru else 'RMS relative difference'} "
            f"{num(compared['rms_relative_pct'])}%. {'Сильнее всего кривые расходятся на участке' if ru else 'The largest difference is in'} {low}-{high}° CM.",
            f"{'Максимальная разность' if ru else 'Maximum difference'} {num(compared['max_absolute'])} {compared['unit']} "
            f"{'при' if ru else 'at'} {num(compared['max_angle_deg'])}° CM.",
            (
                (
                    "Различие расчётных кривых само по себе не устанавливает физическое "
                    "преимущество. Учитываются согласие с измерениями и применимость систематики."
                )
                if ru
                else (
                    "A difference between predicted curves alone does not establish physical "
                    "superiority. Agreement with measurements and the applicability of each "
                    "potential still matter."
                )
            ),
        ]
        measured = compared.get("measurements")
        if measured:
            count, above = measured["points_with_uncertainty"], measured["above_uncertainty"]
            lines.insert(
                2,
                (
                    f"Разность кривых больше указанной погрешности в {above} из {count} общих точек."
                    if ru
                    else f"The curve difference exceeds the reported uncertainty at {above} of {count} shared points."
                ),
            )
        else:
            lines.insert(
                2,
                "На этом участке нет общих измерений с указанными погрешностями для проверки различимости."
                if ru
                else "This interval has no shared measurements with reported uncertainties to assess distinguishability.",
            )
        return lines + [
            f"{_text(row.get('name'))} - {_reason(row['reason'], ru)}."
            for row in reading.get("selected", [])[:1]
        ]
    if compared:
        reasons = {
            "needs_two_curves": (
                "Для сравнения нужны два сохранённых ОМП с кривыми.",
                "Two saved OMP curves are needed for comparison.",
            ),
            "incompatible_context": (
                "У кривых разные условия или наблюдаемые. Сравнение не выполнено.",
                "The curves have different conditions or observables, so no difference was calculated.",
            ),
            "no_common_angles": (
                "На этом участке нет общей угловой области.",
                "These curves have no shared coverage in that angular interval.",
            ),
        }
        return [
            _label(
                reasons.get(
                    compared["state"], ("Одна из кривых недоступна.", "One of the curves is unavailable.")
                ),
                ru,
            )
        ]
    if not records:
        return []
    selection = next((row for row in records if row["state"] == "selected"), records[0])
    out = [
        f"{_text(selection.get('name')) or ('ОМП' if ru else 'OMP')} - {_reason(selection['reason'], ru)}."
    ]
    if selection.get("chi2_per_point") is not None:
        out.append(f"χ²/N = {num(selection['chi2_per_point'])}.")
    if re.search(r"параметр|parameter", query, re.I) and selection.get("parameters"):
        values = [
            f"{_text(key)} = {num(value)} {unit(key)}".strip()
            for key, value in selection["parameters"].items()
            if unit(key) and isinstance(value, (float, int))
        ]
        if values:
            out.append(", ".join(values[:12]) + ".")
    return out


def _physical(reading, ru):
    records = reading["records"]
    main = next((row for row in records if row["stage"] == "physical"), {})
    probes = [row for row in records if row["stage"] == "physical_probe" and row["state"] == "available"]
    next_check = (
        (
            "Возможное объяснение можно проверить, вернув радиус к исходному значению при "
            "фиксированных остальных параметрах и сравнив положение минимума."
        )
        if ru
        else "One way to test this hypothesis is to restore the starting radius, hold the other parameters fixed, and compare the position of the minimum."
    )
    if not probes:
        return [
            (
                "Для этого варианта нет сохранённой расчётной пробы, подтверждающей вклад радиуса в сдвиг минимума."
                if ru
                else "This variant has no saved probe confirming a radius contribution to the shift of the minimum."
            ),
            next_check,
        ]
    lines = []
    features = main.get("features") or []
    for probe in sorted(
        probes,
        key=lambda row: (row["change"].get("kind") != "revert", row["change"].get("parameter") != "r0"),
    )[:2]:
        change = probe["change"]
        metrics = change.get("metrics") or {}
        actual = change.get("effective")
        value = (
            f"{num(actual)} {_text(change.get('unit'))}"
            if actual is not None
            else ("не записано" if ru else "unrecorded")
        )
        name = _text(change.get("parameter"))
        if metrics.get("minimum_offset_deg") is not None:
            lines.append(
                (
                    f"В пробе изменили {name} до {value}, остальные параметры оставили фиксированными. "
                    f"Расчётный минимум сместился относительно наблюдаемого на {num(metrics['minimum_offset_deg'])}°."
                    if ru
                    else f"The probe set {name} to {value}, holding other parameters fixed. "
                    f"The calculated minimum was offset from the observed minimum by {num(metrics['minimum_offset_deg'])}°."
                )
            )
    if main.get("reason") == "not_separable":
        lines.insert(
            0,
            "Проведённые пробы не разделяют вклады параметров."
            if ru
            else "The probes did not distinguish the parameter contributions.",
        )
    elif main.get("confirmed"):
        for item in main["confirmed"][:2]:
            feature = (
                ("положение минимума" if ru else "the position of the minimum")
                if item.get("feature") == "minimum_offset_deg"
                else ("контраст" if ru else "the contrast")
            )
            lines.insert(
                0,
                (
                    f"Проба показала вклад {_text(item.get('parameter'))} в {feature} при фиксированных остальных параметрах."
                    if ru
                    else f"The probe showed a contribution from {_text(item.get('parameter'))} to {feature} with other parameters held fixed."
                ),
            )
        lines.append(
            "Раздельность вкладов при повторной подгонке не проверялась."
            if ru
            else "Separability under a new fit was not tested."
        )
    elif features:
        lines.insert(
            0,
            "Проба выполнена, но подтверждения вклада в положение минимума не получено."
            if ru
            else "The probe was run, but it does not confirm a contribution to the position of the minimum.",
        )
    return lines or [next_check]


def render(query, summary, readings, ru, *, lead, partial, old_record):
    from app.services.hub_assistant import _research_fallback

    sections = []
    table = None
    for op, reading in readings:
        if reading["state"] != "available":
            continue
        if op.skill == "fit":
            lines, fit_table = _fit(query, reading, ru)
            table = fit_table if fit_table and fit_table["rows"] else table
        elif op.skill == "experiment":
            lines = _experiment(query, reading, ru)
        elif op.skill == "omp":
            lines = _omp(query, reading, ru)
        else:
            lines = _physical(reading, ru)
        if (table or op.offset) and (reading.get("next_offset") is not None or op.offset):
            page = f"{op.offset + 1}-{op.offset + reading['returned']} / {reading['total']}"
            lines.append(("Показаны строки " if ru else "Showing rows ") + page + ".")
        if reading.get("incomplete"):
            lines.append("Журнал сохранён частично." if ru else "The saved journal is incomplete.")
        if not lines:
            lines.append(
                "Для указанного варианта сведений в журнале нет."
                if ru
                else "The journal has no facts for the requested variant."
            )
        sections.append("\n\n".join(lines))
    summary_text = _research_fallback(summary, ru) if summary.get("reaction") else ""
    status_query = re.search(r"итог|результат|result|outcome", query, re.I) and not re.search(
        r"почему|why", query, re.I
    )
    working = summary.get("working_variant")
    if (
        working
        and not working.get("recommended")
        and re.search(r"брать|выбран|which|selected|use|working", query, re.I)
    ):
        manual = (
            ("Ваш рабочий вариант - " if ru else "Your working variant is ") + _text(working["name"]) + "."
        )
        if sections and re.search(r"брать|which.*(?:use|take)", query, re.I):
            first, _, tail = sections[0].partition("\n\n")
            sections[0] = "\n\n".join(filter(None, (first, manual, tail)))
        else:
            sections.insert(0, manual)
    unavailable_attempt = not sections and any(op.attempt for op, _ in readings)
    if not unavailable_attempt and (
        not sections or (status_query and not (working and not working.get("recommended")))
    ):
        if summary_text:
            sections.insert(0, summary_text)
    elif 1 < lead <= len(sections) and not table:
        sections.insert(0, sections.pop(lead - 1))
    if old_record or any(reading["state"] != "available" for _, reading in readings):
        sections.append(
            "Для этого запуска подробный журнал решений отсутствует."
            if ru
            else "This run has no detailed decision journal."
        )
    reaction, dataset = summary.get("reaction") or {}, summary.get("dataset") or {}
    if (
        summary_text not in sections
        and len(readings) > 1
        and reaction.get("energy_mev") is not None
        and dataset.get("energy_mev") is not None
    ):
        requested = reaction["energy_mev"], reaction.get("energy_frame")
        measured = dataset["energy_mev"], dataset.get("energy_frame")
        if requested != measured:
            energy = f"{num(requested[0])} {'МэВ' if ru else 'MeV'} {_text(requested[1]).upper()}"
            sections.append(("Энергия, заданная в плане - " if ru else "The plan requested ") + energy + ".")
    if summary.get("failed"):
        sections.insert(0, "Расчёт завершился ошибкой." if ru else "The calculation failed.")
    if partial:
        sections.append(
            "Показана часть ответа. Истекло время чтения остальных записей."
            if ru
            else "This is a partial answer. The remaining reads timed out."
        )
    if re.search(r"проще|попроще|simpler|simply", query, re.I) and any("χ²/N" in line for line in sections):
        sections.append(
            "χ²/N показывает, насколько расчётные значения расходятся с измерениями в среднем на точку с учётом погрешностей."
            if ru
            else "χ²/N measures the mismatch between predictions and measurements per data point, accounting for uncertainties."
        )
    result = {
        "answer": "\n\n".join(sections)
        or (
            "Для этого вопроса сохранённых сведений нет."
            if ru
            else "No saved evidence is available for that question."
        )
    }
    if table:
        result["research_table"] = table
    return result
