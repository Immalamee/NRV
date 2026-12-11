const API = "/api";
const palette = {deep:"#0D3A35", green:"#276152", laurel:"#B1B7AB", cream:"#FBF6F0", gray:"#71817b",
  imaginary:"#2563b6", imaginaryStart:"#5687bf"};
const state = {
  lang:"en", datasets:[], currentDataset:null, currentExperiment:null,
  opticalResult:null, workflow:null, workflowId:null, trace:[], selectedTrace:null, traceView:"decision",
  ompCandidates:[], selectedOmp:null, modules:[], selectedModule:null,
  knowledgeRules:[], visibleKnowledgeRules:[], selectedKnowledgeRule:null, articleExtractions:[], resultDetailHtml:"",
  autofitTrials:[], selectedAutofitTrial:null, activeOpticalJob:null,
  potentialPreviewSequence:0, potentialPreviewController:null, potentialChartMode:"preview", activeChartExportId:null,
  autofitSort:"chi2_asc", nuclideMode:"periodic", nuclideDestination:"wsProjectile",
  nuclideChartItems:[], nuclideMap:{scale:1, x:18, y:18, dragging:false, startX:0, startY:0}
};
const chartRenderers = new Map();
const chartExports = new Map();
const AUTO_ANGLE_PADDING_DEG = 7.5;
let potentialPreviewTimer = null;
const I18N = {
  "en": {
    "nav_beta_decay": "Beta decay",
    "nav_experiments": "Experiments",
    "nav_optical": "Elastic Scattering",
    "nav_trace": "Agent trace",
    "nav_modules": "Modules",
    "nav_knowledge": "Knowledge",
    "sample": "Sample",
    "workspace_open": "Open",
    "workspace_save": "Save",
    "validate_sample": "Validate Sample",
    "sample_validation_running": "Running the legacy-reference regression…",
    "sample_validation_passed": "Sample parameter and kinematic regression passed",
    "sample_validation_failed": "Sample regression found mismatches",
    "curve_not_equivalent": "The no-fit curve is not accepted as an equivalent historical result; inspect the quality metrics and continue with OMP selection/fitting.",
    "projectile": "Projectile",
    "target": "Target",
    "energy": "Energy, MeV",
    "energy_frame": "Frame",
    "dataset": "Dataset",
    "apply": "Apply",
    "pause_after": "Pause after",
    "source_mode": "Potential source",
    "fit_enabled": "Fitting",
    "fast_screen": "Fast screening",
    "current_result": "Current result",
    "final_choice": "Final selected result",
    "calculation_parameters": "Calculation parameters",
    "normalization": "Optional fit scale",
    "experiment_theory": "Experiment and theory",
    "potential": "Optical potential",
    "elastic_graph": "Graph",
    "elastic_potential_graph": "Potential graph",
    "experimental_search": "Experimental-data search",
    "search": "Search",
    "local_data": "Local data",
    "matches": "Matches",
    "data_points": "Data points",
    "use_dataset": "Use dataset",
    "optical_parameters": "Optical-model parameters",
    "global_omp": "Global OMP",
    "view_global_omp": "View Global OMP",
    "compare_omp": "Compare OMP",
    "fit_engine": "Fitting module",
    "external_calculators": "External calculators",
    "calculator_add": "Add calculator",
    "calculator_template": "ZIP template",
    "calculator_choose": "Choose another ZIP",
    "calculator_uploading": "Uploading ZIP…",
    "calculator_checking": "Checking the package…",
    "calculator_details": "Details",
    "calculator_diagnostics": "Technical details",
    "calculator_existing": "A different package with this ID is already installed",
    "calculator_added": "Added",
    "calculator_updated": "Updated",
    "calculator_already_added": "Already added",
    "calculator_attention": "Need attention",
    "calculator_conflict": "Update available",
    "calculator_rejected": "Could not add",
    "calculator_update": "Update calculator",
    "calculator_issue": "Could not add the calculator",
    "calculator_local_only": "Only the local server operator can import calculators",
    "calculator_runner": "Isolated calculator runner is unavailable",
    "calculator_docker_missing": "Install Docker Desktop to run ZIP calculators",
    "calculator_docker_stopped": "Open Docker Desktop, wait for it to start, and select the ZIP again",
    "calculator_docker_image": "Docker could not prepare the runner. Check that Docker Desktop is running and try again",
    "calculator_output": "Output descriptor is missing",
    "calculator_input": "Input descriptor is missing",
    "calculator_linux": "This worker needs a compatible Linux build",
    "calculator_dependencies": "Missing worker dependencies",
    "calculator_resource": "Missing package resource",
    "calculator_archive": "Invalid or unsupported ZIP",
    "calculator_network": "Could not upload the ZIP",
    "calculator_result": "Calculated",
    "legacy_fit_steps": "Max steps",
    "legacy_fit_accuracy": "Accuracy",
    "legacy_fit_incompatible": "NRV Legacy requires NRV1 (OpticMod). Choose NRV1 or select NRV-AI.",
    "fitted_parameters": "Fitted parameters",
    "defaults": "Use defaults",
    "real_form": "Real form",
    "imag_form": "Absorptive form",
    "solver": "Solver",
    "solver_strategy": "Solver strategy",
    "solver_agent_compare": "Agent choice: compare both",
    "solver_fast_only": "Fast solver only",
    "solver_numerov_only": "Numerov only",
    "solver_compare_title": "Fast solver and Numerov",
    "solver_fast_title": "Fast solver",
    "solver_numerov_title": "Numerov",
    "solver_selected": "Selected",
    "solver_scale_error": "Median scale/shape error, decades",
    "solver_same_units": "Same comparison unit",
    "hidden_normalization": "Hidden normalization",
    "potential_mode": "Real-potential mode",
    "geometry": "Projectile, target and Coulomb geometry",
    "integration": "Integration parameters",
    "fitting": "Fitting",
    "calculate_no_fit": "Calculate",
    "fit_selected": "Fit parameters",
    "auto_workflow": "Compare OMP and fit",
    "agent_decisions": "Agent decisions",
    "stage_inspector": "Stage inspector",
    "external_modules": "External executable modules",
    "module_run": "Module run",
    "global_omp_browser": "Global OMP browser",
    "choose_isotope": "Choose isotope",
    "periodic_table": "Periodic table",
    "nuclide_map": "Nuclide map",
    "nuclide_map_hint": "Wheel to zoom, drag to move, click a nuclide",
    "reset_view": "Reset view",
    "available_isotopes": "Available isotopes",
    "sort_by": "Sort by",
    "chi2_best_first": "χ²/N: best first",
    "calculation_order": "Calculation order",
    "load_starting_parameters": "Load original OMP parameters",
    "starting_parameters_loaded": "Original, non-fitted parameters loaded into the calculator",
    "numerical_protocol": "Numerical convergence protocol",
    "download_data": "Download data",
    "checking": "checking…",
    "none": "None",
    "complete_pipeline": "Full pipeline",
    "experiment_selection": "Experiment selection",
    "global_omp_search": "Global OMP search",
    "no_fit_baseline": "No-fit baseline",
    "fit_stage": "Fitting",
    "auto": "Auto",
    "ripl_only": "RIPL-4 only",
    "calculated_systematics": "Calculated systematics",
    "manual": "Manual",
    "open_trace": "Open trace",
    "no_run": "No run yet",
    "idle": "idle",
    "select_dataset": "Select a dataset",
    "theta_deg": "θ, deg",
    "value": "Value",
    "uncertainty": "±σ",
    "no_fit": "no fit",
    "ws_volume": "W.S. Volume",
    "ws_surface": "W.S. Surface",
    "superposition": "Superposition",
    "numerov": "Numerov",
    "fast_screening": "Fast screening",
    "workspace_fast_solver_replaced": "Fast screening was replaced with NRV1 for new manual calculations.",
    "woods_saxon": "Woods–Saxon",
    "component": "Component",
    "depth_mev": "Depth, MeV",
    "radius_fm": "r₀, fm",
    "diffuseness_fm": "a, fm",
    "state": "State",
    "real_volume": "Real volume",
    "real_surface": "Real surface",
    "imag_volume": "Imag. volume",
    "imag_surface": "Imag. surface",
    "real_spin_orbit": "Spin–orbit",
    "auto_spin": "Auto spin",
    "spin_zero": "Spin 0",
    "spin_half": "Spin 1/2",
    "projectile_radius": "Projectile r₀",
    "target_radius": "Target r₀",
    "projectile_coulomb_radius": "Projectile Coulomb r₀",
    "target_coulomb_radius": "Target Coulomb r₀",
    "initial_angle": "Initial angle",
    "maximum_angle": "Maximum angle",
    "angle_step": "Angle step",
    "rmax_fm": "Rmax, fm",
    "dr_fm": "Integration step, fm",
    "fit_steps": "Fit steps ≤",
    "fit_stop": "Stop Δχ²/χ²",
    "parameter_drift": "Parameter drift ≤",
    "no_trace": "No trace yet",
    "select_stage": "Select a stage.",
    "create_example": "Select example",
    "refresh": "Refresh",
    "module_policy": "Local trusted modules only. To import a calculator, use Add calculator in Elastic scattering.",
    "none_lower": "none",
    "timeout_s": "Timeout, s",
    "run_executable": "Run executable",
    "knowledge_base": "Knowledge base",
    "recent_runs": "Recent runs",
    "article_ingestion": "Article ingestion",
    "knowledge_rules": "Rules",
    "resync_saved": "Resync saved results",
    "rule_search_placeholder": "Search condition, action, source…",
    "all_rule_types": "All rule types",
    "select_rule": "Select a rule to inspect its condition, action, applicability, evidence and source.",
    "condition": "Condition",
    "action": "Action",
    "applicability": "Applicability",
    "evidence": "Evidence",
    "source": "Source",
    "reference": "Reference / publication",
    "limitations": "Limitations",
    "confidence": "Confidence",
    "active_rules": "active rules",
    "rules_added_automatically": "Rules are added automatically",
    "saved_article_results": "saved article results",
    "no_rules": "No rules match the current filter.",
    "no_article_results": "No saved article-agent results.",
    "sync_complete": "Saved article results synchronized with the knowledge base.",
    "all_sources": "All sources",
    "ripl4": "RIPL-4",
    "calculated_formulas": "Calculated formulas",
    "reload": "Reload",
    "select_potential": "Select a potential.",
    "use_starting_potential": "Use as starting potential",
    "find": "Find",
    "element_placeholder": "lithium / Li / iron",
    "online": "online",
    "offline": "offline",
    "workspace_updated": "Workspace updated",
    "sample_loaded": "Legacy NRV Sample loaded",
    "running": "Running…",
    "no_choices": "No isotope choices",
    "no_data": "No data",
    "before_fit": "before fit",
    "after_fit": "after fit",
    "experimental_points": "experimental points",
    "no_potential": "No potential",
    "no_preview": "No preview",
    "real": "Real",
    "imaginary": "Imaginary",
    "available": "available",
    "unavailable": "unavailable",
    "no_modules": "No modules. Create the example or add a module.json folder.",
    "select_module": "Select a module",
    "example_created": "Example module created",
    "comparing_omp": "Comparing Global OMP candidates and staged fits…",
    "fitting_trials": "fitting trials",
    "autofit_details": "Autofit details",
    "autofit_intermediate": "OMP and fitting trials",
    "auto_dataset_selection": "No dataset is selected; the workflow will choose the best compatible experimental dataset automatically.",
    "angle_range_used": "Calculated angle range",
    "points_used": "points",
    "baseline_trials": "OMP baselines",
    "fit_trials": "Fitting attempts",
    "no_trials": "No intermediate trials are available.",
    "parameters_used": "Parameters",
    "trial_result": "Trial result",
    "workflow_running": "OMP comparison is running",
    "cancel_run": "Stop",
    "workflow_stopped": "Workflow stopped",
    "accepted": "accepted",
    "editable": "editable",
    "select_potential_short": "Select a potential",
    "active": "active",
    "disabled": "disabled",
    "curve_warnings": "Curve warnings",
    "dataset_selected": "Dataset selected",
    "candidate_applied": "Starting potential applied",
    "searching_exfor": "Searching EXFOR…",
    "no_angular_distributions": "No numerical angular distributions found.",
    "no_datasets": "No datasets",
    "authors": "Authors",
    "comment": "Comment",
    "source": "Source",
    "entry": "Entry",
    "frame": "Frame",
    "units": "Units",
    "points": "points",
    "choose_mass": "choose mass number A",
    "formula_source": "Formula / source",
    "parameter": "Parameter",
    "initial": "Initial",
    "fitted": "Fitted",
    "calculating": "Calculating…",
    "manual_fit": "Manual fit",
    "manual_baseline": "Manual no-fit calculation",
    "calculated_current": "Calculated with current parameters",
    "potential_parameters": "potential parameters",
    "fit_parameters_label": "fit parameters",
    "max_five": "A maximum of five parameters may be fitted.",
    "off": "OFF",
    "defaults_applied": "Defaults",
    "rejected": "rejected",
    "parameters_short": "parameters",
    "no_quality": "No experimental quality metrics.",
    "chi2_point": "χ² / point",
    "reduced_chi2": "Reduced χ²",
    "p90_residual": "P90 residual",
    "worst_residual": "Worst residual",
    "backward_chi2": "Backward χ²",
    "robust_score": "Robust score",
    "acceptable": "Acceptable",
    "yes": "yes",
    "no": "no",
    "fit_v0": "Real volume depth",
    "fit_r0": "Real volume radius",
    "fit_a": "Real volume diffuseness",
    "fit_surface_v0": "Real surface depth",
    "fit_surface_real_r0": "Real surface radius",
    "fit_surface_real_a": "Real surface diffuseness",
    "fit_w0": "Imaginary volume depth",
    "fit_imag_r0": "Imaginary volume radius",
    "fit_imag_a": "Imaginary volume diffuseness",
    "fit_surface_w0": "Imaginary surface depth",
    "fit_surface_imag_r0": "Imaginary surface radius",
    "fit_surface_imag_a": "Imaginary surface diffuseness",
    "fit_so_v0": "Spin-orbit depth",
    "fit_so_r0": "Spin-orbit radius",
    "fit_so_a": "Spin-orbit diffuseness",
    "fit_projectile_coulomb": "Projectile Coulomb radius",
    "fit_target_coulomb": "Target Coulomb radius",
    "open_workspace": "Open",
    "save_workspace": "Save",
    "workspace_saved": "Workspace file saved",
    "workspace_opened": "Workspace file opened",
    "invalid_workspace": "The selected file is not a valid NRV workspace.",
    "resume_workflow": "Resume workflow",
    "intervene_and_resume": "Intervene and resume",
    "intervention_help": "Edit only fields exposed by the selected stage. Earlier completed stages are reused; this stage and downstream stages are recalculated.",
    "resume_from_stage": "Resume from this stage",
    "clear_intervention": "Clear",
    "replace_module": "Replace existing",
    "install_module": "Install ZIP module",
    "module_installed": "Module installed",
    "workflow_paused": "Workflow paused",
    "workflow_complete": "Workflow complete",
    "workflow_failed": "Workflow failed",
    "no_workflow": "No resumable workflow",
    "decision_view": "Decision",
    "tools_view": "Tools",
    "raw_view": "Raw JSON",
    "physics_summary": "Physics summary",
    "validation": "Validation",
    "volume_integrals": "Volume integrals",
    "fit_statistics": "Fit statistics",
    "energy_lab": "E lab",
    "energy_cm": "E c.m.",
    "wave_number": "k",
    "sommerfeld": "η",
    "sigma_reaction": "σ reaction",
    "sigma_elastic": "σ elastic",
    "partial_waves": "Partial waves",
    "elastic_polarization": "Polarization",
    "optical_diagnostic_close": "Close",
    "optical_diagnostic_download": "Download",
    "optical_diagnostic_stage": "Potential",
    "optical_diagnostic_before": "Before fit",
    "optical_diagnostic_after": "After fit",
    "optical_diagnostic_show": "Show wave",
    "optical_diagnostic_add": "Add curve",
    "matrix_rank": "Jacobian rank",
    "condition_number": "Condition number",
    "aicc": "AICc",
    "bic": "BIC",
    "longest_bad_run": "Longest bad-angle run",
    "automatic_disabled": "Automatic use disabled",
    "workflow_resumed": "Workflow resumed",
    "invalid_intervention": "Intervention must be a JSON object.",
    "module_zip_required": "Select a ZIP module bundle first.",
    "module_input_files": "Input files",
    "module_outputs": "Collected files",
    "source_audit": "Source audit",
    "tool_calls": "Tool calls",
    "no_tool_calls": "No tool calls were recorded for this stage.",
    "coulomb": "Coulomb",
    "fit_coulomb": "Coulomb radius",
    "open_result_details": "Detailed results",
    "detailed_results": "Detailed results",
    "kinematics": "Kinematics",
    "cross_sections": "Cross sections",
    "geometry_short": "Geometry",
    "fit_quality": "Fit quality",
    "stage_artifact": "Stage artifact"
  },
  "ru": {
    "nav_beta_decay": "Бета-распад",
    "nav_experiments": "Эксперименты",
    "nav_optical": "Упругое рассеяние",
    "nav_trace": "Решения агента",
    "nav_modules": "Модули",
    "nav_knowledge": "База знаний",
    "sample": "Пример",
    "workspace_open": "Открыть",
    "workspace_save": "Сохранить",
    "validate_sample": "Проверить Sample",
    "sample_validation_running": "Выполняется сверка с эталоном старого NRV…",
    "sample_validation_passed": "Параметры и кинематика Sample прошли сверку",
    "sample_validation_failed": "При сверке Sample найдены расхождения",
    "curve_not_equivalent": "Кривая без фитинга не признана эквивалентной историческому результату; изучите метрики и продолжите выбор OMP/фитирование.",
    "projectile": "Налетающая частица",
    "target": "Мишень",
    "energy": "Энергия, МэВ",
    "energy_frame": "Система",
    "dataset": "Набор данных",
    "apply": "Применить",
    "pause_after": "Остановиться после",
    "source_mode": "Источник потенциала",
    "fit_enabled": "Подгонка",
    "fast_screen": "Быстрый просмотр",
    "current_result": "Текущий результат",
    "final_choice": "Итоговый выбранный результат",
    "calculation_parameters": "Параметры расчёта",
    "normalization": "Опциональный масштаб фитинга",
    "experiment_theory": "Эксперимент и теория",
    "potential": "Оптический потенциал",
    "elastic_graph": "График",
    "elastic_potential_graph": "График потенциала",
    "experimental_search": "Поиск экспериментальных данных",
    "search": "Искать",
    "local_data": "Локальные данные",
    "matches": "Найдено",
    "data_points": "Точки данных",
    "use_dataset": "Использовать набор",
    "optical_parameters": "Параметры оптической модели",
    "global_omp": "Global OMP",
    "view_global_omp": "Просмотр Global OMP",
    "compare_omp": "Сравнить OMP",
    "fitted_parameters": "Подбираемые параметры",
    "defaults": "По умолчанию",
    "real_form": "Форма действительной части",
    "imag_form": "Форма поглощающей части",
    "solver": "Решатель",
    "solver_strategy": "Стратегия решателя",
    "solver_agent_compare": "Выбор агента: сравнить оба",
    "solver_fast_only": "Только быстрый решатель",
    "solver_numerov_only": "Только Нумеров",
    "solver_compare_title": "Быстрый решатель и Нумеров",
    "solver_fast_title": "Быстрый решатель",
    "solver_numerov_title": "Нумеров",
    "solver_selected": "Выбран",
    "solver_scale_error": "Медианная ошибка масштаба/формы, порядков",
    "solver_same_units": "Единая единица сравнения",
    "hidden_normalization": "Скрытая нормировка",
    "potential_mode": "Режим действительного потенциала",
    "geometry": "Геометрия частицы, мишени и кулоновского поля",
    "integration": "Параметры интегрирования",
    "fitting": "Подгонка",
    "calculate_no_fit": "Рассчитать",
    "fit_selected": "Подогнать по параметрам",
    "auto_workflow": "Сравнить потенциалы и подогнать",
    "agent_decisions": "Решения агента",
    "stage_inspector": "Просмотр этапа",
    "external_modules": "Внешние исполняемые модули",
    "module_run": "Запуск модуля",
    "global_omp_browser": "Выбор Global OMP",
    "choose_isotope": "Выбор изотопа",
    "periodic_table": "Таблица элементов",
    "nuclide_map": "Карта нуклидов",
    "nuclide_map_hint": "Колесо — масштаб, перетаскивание — движение, щелчок — выбор нуклида",
    "reset_view": "Сбросить вид",
    "available_isotopes": "Доступные изотопы",
    "sort_by": "Сортировка",
    "chi2_best_first": "χ²/N: лучшие сверху",
    "calculation_order": "Порядок расчёта",
    "load_starting_parameters": "Загрузить исходные параметры OMP",
    "starting_parameters_loaded": "Исходные, не фитированные параметры загружены в калькулятор",
    "numerical_protocol": "Протокол численной сходимости",
    "download_data": "Скачать данные",
    "checking": "проверка…",
    "none": "Нет",
    "complete_pipeline": "Полный цикл",
    "experiment_selection": "Выбор эксперимента",
    "global_omp_search": "Поиск Global OMP",
    "no_fit_baseline": "Расчёт без фитинга",
    "fit_stage": "Фитинг",
    "auto": "Автоматически",
    "ripl_only": "Только RIPL-4",
    "calculated_systematics": "Расчётные систематики",
    "manual": "Вручную",
    "open_trace": "Открыть трассу",
    "no_run": "Запусков пока нет",
    "idle": "ожидание",
    "select_dataset": "Выберите набор данных",
    "theta_deg": "θ, град",
    "value": "Значение",
    "uncertainty": "±σ",
    "no_fit": "без фитинга",
    "ws_volume": "Вудс–Саксон: объём",
    "ws_surface": "Вудс–Саксон: поверхность",
    "superposition": "Суперпозиция",
    "numerov": "Нумеров",
    "fast_screening": "Быстрый просмотр",
    "workspace_fast_solver_replaced": "Для новых ручных расчётов вместо быстрого просмотра выбран NRV1.",
    "woods_saxon": "Вудс–Саксон",
    "component": "Компонента",
    "depth_mev": "Глубина, МэВ",
    "radius_fm": "r₀, фм",
    "diffuseness_fm": "a, фм",
    "state": "Состояние",
    "real_volume": "Действительная объёмная",
    "real_surface": "Действительная поверхностная",
    "imag_volume": "Мнимая объёмная",
    "imag_surface": "Мнимая поверхностная",
    "real_spin_orbit": "Спин-орбитальная",
    "auto_spin": "Спин автоматически",
    "spin_zero": "Спин 0",
    "spin_half": "Спин 1/2",
    "projectile_radius": "r₀ налетающей частицы",
    "target_radius": "r₀ мишени",
    "projectile_coulomb_radius": "Кулоновский r₀ частицы",
    "target_coulomb_radius": "Кулоновский r₀ мишени",
    "initial_angle": "Начальный угол",
    "maximum_angle": "Максимальный угол",
    "angle_step": "Шаг по углу",
    "rmax_fm": "Rmax, фм",
    "dr_fm": "Шаг интегрирования, фм",
    "fit_steps": "Шагов фитинга ≤",
    "fit_stop": "Остановка Δχ²/χ²",
    "fit_engine": "Модуль фитирования",
    "external_calculators": "Внешние калькуляторы",
    "calculator_add": "Добавить калькулятор",
    "calculator_template": "Шаблон ZIP",
    "calculator_choose": "Выбрать другой архив",
    "calculator_uploading": "Загружаем архив…",
    "calculator_checking": "Проверяем калькулятор…",
    "calculator_details": "Подробнее",
    "calculator_diagnostics": "Технические детали",
    "calculator_existing": "Установлен другой пакет с таким идентификатором",
    "calculator_added": "Добавлено",
    "calculator_updated": "Обновлено",
    "calculator_already_added": "Уже добавлено",
    "calculator_attention": "Требуют внимания",
    "calculator_conflict": "Доступно обновление",
    "calculator_rejected": "Пакет отклонён",
    "calculator_update": "Обновить калькулятор",
    "calculator_issue": "Не удалось добавить калькулятор",
    "calculator_local_only": "Установка доступна локальному оператору сервера",
    "calculator_runner": "Изолированный исполнитель недоступен",
    "calculator_docker_missing": "Для запуска калькуляторов нужен Docker Desktop",
    "calculator_docker_stopped": "Откройте Docker Desktop, дождитесь запуска и выберите ZIP снова",
    "calculator_docker_image": "Docker не подготовил исполнитель. Проверьте запуск Docker Desktop и попробуйте снова",
    "calculator_output": "В архиве отсутствует описание выхода",
    "calculator_input": "В архиве отсутствует описание входа",
    "calculator_linux": "Для исполнителя нужна совместимая Linux-версия",
    "calculator_dependencies": "На исполнителе отсутствуют зависимости",
    "calculator_resource": "В архиве отсутствует необходимый ресурс",
    "calculator_archive": "Повреждённый или неподдерживаемый ZIP",
    "calculator_network": "Не удалось загрузить ZIP",
    "calculator_result": "Расчёт",
    "legacy_fit_steps": "Макс. шагов",
    "legacy_fit_accuracy": "Точность",
    "legacy_fit_incompatible": "Для NRV Legacy выберите решатель NRV1 (OpticMod) или переключите модуль на NRV-AI.",
    "parameter_drift": "Изменение параметра ≤",
    "no_trace": "Трассы пока нет",
    "select_stage": "Выберите этап.",
    "create_example": "Выбрать пример",
    "refresh": "Обновить",
    "module_policy": "Здесь запускаются доверенные модули. Для импорта используйте «Добавить калькулятор» в упругом рассеянии.",
    "none_lower": "нет",
    "timeout_s": "Тайм-аут, с",
    "run_executable": "Запустить модуль",
    "knowledge_base": "База знаний",
    "recent_runs": "Последние запуски",
    "article_ingestion": "Загрузка статей",
    "knowledge_rules": "Правила",
    "resync_saved": "Синхронизировать старые результаты",
    "rule_search_placeholder": "Поиск по условию, действию, источнику…",
    "all_rule_types": "Все типы правил",
    "select_rule": "Выберите правило, чтобы увидеть условие, действие, применимость, доказательство и источник.",
    "condition": "Условие",
    "action": "Действие",
    "applicability": "Применимость",
    "evidence": "Основание",
    "source": "Источник",
    "reference": "Ссылка / публикация",
    "limitations": "Ограничения",
    "confidence": "Уверенность",
    "active_rules": "активных правил",
    "rules_added_automatically": "Правила добавляются автоматически",
    "saved_article_results": "сохранённых результатов Article Agent",
    "no_rules": "По текущему фильтру правил нет.",
    "no_article_results": "Сохранённых результатов Article Agent нет.",
    "sync_complete": "Сохранённые результаты статей синхронизированы с базой знаний.",
    "all_sources": "Все источники",
    "ripl4": "RIPL-4",
    "calculated_formulas": "Расчётные формулы",
    "reload": "Обновить",
    "select_potential": "Выберите потенциал.",
    "use_starting_potential": "Использовать как начальный потенциал",
    "find": "Найти",
    "element_placeholder": "литий / Li / железо",
    "online": "в сети",
    "offline": "нет связи",
    "workspace_updated": "Рабочая область обновлена",
    "sample_loaded": "Пример старого NRV загружен",
    "running": "Выполняется…",
    "no_choices": "Варианты изотопов не найдены",
    "no_data": "Нет данных",
    "before_fit": "до фитинга",
    "after_fit": "после фитинга",
    "experimental_points": "экспериментальные точки",
    "no_potential": "Нет потенциала",
    "no_preview": "Нет предварительного графика",
    "real": "Действительная",
    "imaginary": "Мнимая",
    "available": "доступен",
    "unavailable": "недоступен",
    "no_modules": "Модулей нет. Создайте пример или добавьте каталог с module.json.",
    "select_module": "Выберите модуль",
    "example_created": "Пример модуля создан",
    "comparing_omp": "Сравнение кандидатов Global OMP и поэтапных фитингов…",
    "fitting_trials": "попыток фитинга",
    "accepted": "принят",
    "editable": "можно изменить",
    "select_potential_short": "Выберите потенциал",
    "active": "активна",
    "disabled": "отключена",
    "curve_warnings": "Предупреждения по кривой",
    "dataset_selected": "Набор данных выбран",
    "candidate_applied": "Начальный потенциал применён",
    "searching_exfor": "Поиск в EXFOR…",
    "no_angular_distributions": "Численные угловые распределения не найдены.",
    "no_datasets": "Наборы данных не найдены",
    "authors": "Авторы",
    "comment": "Комментарий",
    "source": "Источник",
    "entry": "Запись",
    "frame": "Система",
    "units": "Единицы",
    "points": "точек",
    "choose_mass": "выберите массовое число A",
    "formula_source": "Формула / источник",
    "parameter": "Параметр",
    "initial": "Исходный",
    "fitted": "После фитинга",
    "calculating": "Расчёт…",
    "manual_fit": "Ручная подгонка",
    "manual_baseline": "Ручной расчёт без фитинга",
    "calculated_current": "Рассчитано с текущими параметрами",
    "potential_parameters": "параметры потенциала",
    "fit_parameters_label": "параметры фитинга",
    "max_five": "Можно фитировать не более пяти параметров.",
    "off": "ВЫКЛ.",
    "defaults_applied": "Параметры",
    "rejected": "отклонён",
    "parameters_short": "параметров",
    "no_quality": "Нет экспериментальных метрик качества.",
    "chi2_point": "χ² / точку",
    "reduced_chi2": "Приведённый χ²",
    "p90_residual": "90-й перцентиль отклонения",
    "worst_residual": "Максимальное отклонение",
    "backward_chi2": "χ² на задних углах",
    "robust_score": "Устойчивая оценка",
    "acceptable": "Приемлемо",
    "yes": "да",
    "no": "нет",
    "fit_v0": "Глубина действительной объёмной части",
    "fit_r0": "Радиус действительной объёмной части",
    "fit_a": "Диффузность действительной объёмной части",
    "fit_surface_v0": "Глубина действительной поверхностной части",
    "fit_surface_real_r0": "Радиус действительной поверхностной части",
    "fit_surface_real_a": "Диффузность действительной поверхностной части",
    "fit_w0": "Глубина мнимой объёмной части",
    "fit_imag_r0": "Радиус мнимой объёмной части",
    "fit_imag_a": "Диффузность мнимой объёмной части",
    "fit_surface_w0": "Глубина мнимой поверхностной части",
    "fit_surface_imag_r0": "Радиус мнимой поверхностной части",
    "fit_surface_imag_a": "Диффузность мнимой поверхностной части",
    "fit_so_v0": "Глубина спин-орбитальной части",
    "fit_so_r0": "Радиус спин-орбитальной части",
    "fit_so_a": "Диффузность спин-орбитальной части",
    "fit_projectile_coulomb": "Кулоновский радиус частицы",
    "fit_target_coulomb": "Кулоновский радиус мишени",
    "open_workspace": "Открыть",
    "save_workspace": "Сохранить",
    "workspace_saved": "Файл рабочей области сохранён",
    "workspace_opened": "Файл рабочей области открыт",
    "invalid_workspace": "Выбранный файл не является корректной рабочей областью NRV.",
    "resume_workflow": "Продолжить конвейер",
    "intervene_and_resume": "Изменить решение и продолжить",
    "intervention_help": "Изменяйте только поля, открытые выбранным этапом. Завершённые ранние этапы переиспользуются, выбранный и последующие пересчитываются.",
    "resume_from_stage": "Продолжить с этого этапа",
    "clear_intervention": "Очистить",
    "replace_module": "Заменить существующий",
    "install_module": "Установить ZIP-модуль",
    "module_installed": "Модуль установлен",
    "workflow_paused": "Конвейер приостановлен",
    "workflow_complete": "Конвейер завершён",
    "workflow_failed": "Конвейер завершился ошибкой",
    "no_workflow": "Нет конвейера для продолжения",
    "decision_view": "Решение",
    "tools_view": "Инструменты",
    "raw_view": "Полный JSON",
    "physics_summary": "Физическая сводка",
    "validation": "Проверка нормальности",
    "volume_integrals": "Интегралы потенциала",
    "fit_statistics": "Статистика фитинга",
    "energy_lab": "E лаб.",
    "energy_cm": "E ц.м.",
    "wave_number": "k",
    "sommerfeld": "η",
    "sigma_reaction": "σ реакции",
    "sigma_elastic": "σ упругого рассеяния",
    "partial_waves": "Парциальные волны",
    "elastic_polarization": "Поляризация",
    "optical_diagnostic_close": "Закрыть",
    "optical_diagnostic_download": "Скачать",
    "optical_diagnostic_stage": "Потенциал",
    "optical_diagnostic_before": "До подгонки",
    "optical_diagnostic_after": "После подгонки",
    "optical_diagnostic_show": "Показать волну",
    "optical_diagnostic_add": "Добавить кривую",
    "matrix_rank": "Ранг якобиана",
    "condition_number": "Число обусловленности",
    "aicc": "AICc",
    "bic": "BIC",
    "longest_bad_run": "Максимальная серия плохих углов",
    "automatic_disabled": "Автовыбор запрещён",
    "workflow_resumed": "Конвейер продолжен",
    "invalid_intervention": "Изменение должно быть JSON-объектом.",
    "module_zip_required": "Сначала выберите ZIP-архив модуля.",
    "module_input_files": "Входные файлы",
    "module_outputs": "Собранные файлы",
    "source_audit": "Аудит источника",
    "tool_calls": "Вызовы инструментов",
    "no_tool_calls": "Для этого этапа вызовы инструментов не записаны.",
    "coulomb": "Кулоновский",
    "fit_coulomb": "Кулоновский радиус",
    "open_result_details": "Подробные результаты",
    "detailed_results": "Подробные результаты",
    "kinematics": "Кинематика",
    "cross_sections": "Сечения",
    "geometry_short": "Геометрия",
    "fit_quality": "Качество подгонки",
    "stage_artifact": "Артефакт этапа"
  }
};

Object.assign(I18N.en, {
  current_calculation:"Current calculation", no_dataset_selected:"No dataset selected",
  use_system:"Use this system", use_for_calculation:"Use for calculation",
  use_and_open_calculator:"Use and open optical model", current_dataset:"Current dataset",
  dataset_quality:"Dataset quality", uncertainty_coverage:"Uncertainty coverage",
  selected_for_calculation:"Selected for calculation", incompatible_dataset_cleared:"The selected dataset was cleared because it does not match the edited collision system.",
  spin_orbit:"Spin–orbit", fit_so_w0:"Spin–orbit imaginary depth Wso",
  dataset_source_reason:"Selection reason", authors_unavailable:"Authors are not present in the EXFOR metadata",
  chart_click_hint:"Click a chart to enlarge it", use_dataset:"Use dataset",
  quality_high:"high", quality_medium:"medium", quality_low:"low",
  quality_points:"points", quality_uncertainties:"experimental uncertainties", quality_experimental:"experimental provenance", quality_source:"traceable source",
  dataset_not_compatible:"The current dataset does not match the current projectile, target or energy.",
  calculation_dataset:"Calculation dataset", clear_calculation_dataset:"Clear", no_fit_data:"Select a compatible dataset for fitting.",
  auto_integration_grid:"Auto integration grid", integration_manual:"Manual integration grid",
  limit_parameter_drift:"Limit parameter drift",
  enforce_physical_bounds:"Enforce physical bounds", agent_parameter_control:"Agent may change potential forms and parameters",
  drift_normal:"Parameter changes are within the conventional range", drift_moderate:"Parameter changes exceed 10%", drift_large:"Large parameter changes require review", drift_extreme:"Extreme parameter changes: starting OMP may be unsuitable",
  physical_protocol:"Physical protocol", agent_actions:"Agent changes", no_agent_actions:"No pre-fit agent changes",
  drift_limit_enabled:"Drift limit enabled", drift_limit_disabled:"Drift is diagnostic only", maximum_change:"Maximum parameter change",
  physical_checks_ok:"Physical checks passed", physical_checks_failed:"Physical checks failed", physical_review:"Review items",
  protocol_enforced:"enforced", protocol_advisory:"advisory", bound_parameters:"Parameters fixed at bounds", agent_variant:"Agent variant",
  preview_failed:"Potential preview could not be updated",
  save_chart_png:"Save chart as PNG", save_chart_csv:"Save data table as CSV", save_chart_tsv:"Save data table as TSV",
  chart_right_click_hint:"Right-click to save the chart or its data table", auto_angle_padding:"Automatic angular margin",
  component_group:"Component", quantity:"Quantity", unit:"Unit",
  output_angle_range:"Output angle range", fit_angle_range:"Fit angle range",
  download_data:"Download data", no_chart_data:"There are no experimental or calculated data to download",
  import_csv:"Import CSV/TSV", importing_csv:"Importing and analysing the table…", csv_imported:"The user experiment was imported and selected for calculation", csv_import_failed:"The experiment table could not be imported"
});
Object.assign(I18N.ru, {
  current_calculation:"Текущий расчёт", no_dataset_selected:"Набор данных не выбран",
  use_system:"Использовать эту систему", use_for_calculation:"Взять для расчёта",
  use_and_open_calculator:"Взять и открыть калькулятор", current_dataset:"Текущий набор",
  dataset_quality:"Качество набора", uncertainty_coverage:"Покрытие погрешностями",
  selected_for_calculation:"Выбран для расчёта", incompatible_dataset_cleared:"Выбранный набор очищен: он не соответствует изменённой системе столкновения.",
  spin_orbit:"Спин-орбитальная часть", fit_so_w0:"Мнимая глубина спин-орбитального потенциала Wso",
  dataset_source_reason:"Причина выбора", authors_unavailable:"Авторы отсутствуют в метаданных EXFOR",
  chart_click_hint:"Нажмите на график, чтобы увеличить", use_dataset:"Использовать набор",
  quality_high:"высокое", quality_medium:"среднее", quality_low:"низкое",
  quality_points:"точек", quality_uncertainties:"экспериментальные погрешности", quality_experimental:"экспериментальное происхождение", quality_source:"трассируемый источник",
  dataset_not_compatible:"Текущий набор не соответствует выбранным частице, мишени или энергии.",
  calculation_dataset:"Набор для расчёта", clear_calculation_dataset:"Сброс", no_fit_data:"Выберите набор данных для подгонки.",
  auto_integration_grid:"Автонастройка сетки", integration_manual:"Ручная сетка интегрирования",
  limit_parameter_drift:"Лимит дрейфа",
  enforce_physical_bounds:"Соблюдать физические ограничения", agent_parameter_control:"Агент может менять формы и параметры потенциала",
  drift_normal:"Параметры менялись в обычных пределах", drift_moderate:"Изменения параметров превышают 10%", drift_large:"Большие изменения параметров требуют проверки", drift_extreme:"Очень большие изменения: стартовый OMP может быть неподходящим",
  physical_protocol:"Физический протокол", agent_actions:"Изменения агента", no_agent_actions:"Предварительных изменений агента не было",
  drift_limit_enabled:"Ограничение дрейфа включено", drift_limit_disabled:"Дрейф только диагностируется", maximum_change:"Максимальное изменение параметра",
  physical_checks_ok:"Физические проверки пройдены", physical_checks_failed:"Физические проверки не пройдены", physical_review:"Пунктов для проверки",
  protocol_enforced:"обязательный", protocol_advisory:"рекомендательный", bound_parameters:"Параметры зафиксированы на границах", agent_variant:"Вариант агента",
  auto_dataset_selection:"Набор данных не выбран; workflow автоматически подберёт лучший совместимый экспериментальный набор.",
  angle_range_used:"Использованный диапазон углов", points_used:"точек",
  preview_failed:"Не удалось обновить график потенциала",
  save_chart_png:"Сохранить график как PNG", save_chart_csv:"Сохранить таблицу как CSV", save_chart_tsv:"Сохранить таблицу как TSV",
  chart_right_click_hint:"Нажмите правой кнопкой, чтобы сохранить график или таблицу", auto_angle_padding:"Автоматический запас по углам",
  component_group:"Компонент", quantity:"Параметр", unit:"Единица",
  output_angle_range:"Диапазон расчёта по углам", fit_angle_range:"Диапазон подгонки по углам",
  download_data:"Скачать данные", no_chart_data:"Нет экспериментальных или расчётных данных для скачивания",
  import_csv:"Загрузить CSV/TSV", importing_csv:"Таблица загружается и разбирается агентом…", csv_imported:"Пользовательский эксперимент загружен и выбран для расчёта", csv_import_failed:"Не удалось загрузить таблицу эксперимента"
});

Object.assign(I18N.en, {
  presentation_case:"Presentation case", choose_case:"Choose case", load_case:"Load instantly",
  csv_angle_frame:"CSV angle frame", csv_value_frame:"CSV cross-section frame", theta_cm_deg:"θ c.m., deg", theta_source_deg:"θ source", uncertainty_percent:"±, %", open_exfor:"Open dataset on EXFOR", coordinate_audit:"Coordinate-system audit", demo_warning:"Built-in demonstration data, not EXFOR",
  elastic_channel:"Elastic scattering channel", elastic_title:"Elastic scattering", elastic_subtitle:"Set the reaction, inspect the potential and compare measured and calculated angular distributions.",
  progress_experiment:"Experiment", progress_omp:"Global OMP", progress_baseline:"No-fit calculation", progress_fit:"Fitting", progress_complete:"Ready", progress_idle:"Ready to calculate", progress_running:"Agent is working", progress_complete_state:"Calculation complete", progress_failed:"Calculation needs attention"
});
Object.assign(I18N.ru, {
  presentation_case:"Демонстрационная реакция", choose_case:"Выберите реакцию", load_case:"Загрузить сразу",
  csv_angle_frame:"Система углов CSV", csv_value_frame:"Система сечения CSV", theta_cm_deg:"θ c.m., град", theta_source_deg:"θ исходный", uncertainty_percent:"±, %", open_exfor:"Открыть набор на EXFOR", coordinate_audit:"Проверка систем координат", demo_warning:"Встроенные демонстрационные данные, не EXFOR",
  elastic_channel:"Канал упругого рассеяния", elastic_title:"Упругое рассеяние", elastic_subtitle:"Задайте реакцию, проверьте потенциал и сравните экспериментальное и расчётное угловые распределения.",
  progress_experiment:"Эксперимент", progress_omp:"Global OMP", progress_baseline:"Расчёт без фитинга", progress_fit:"Фитинг", progress_complete:"Готово", progress_idle:"Готов к расчёту", progress_running:"Агент выполняет расчёт", progress_complete_state:"Расчёт завершён", progress_failed:"Требуется проверка"
});

const $ = id => document.getElementById(id);
const num = id => {
  const el=$(id),raw=String(el?.value??'').trim().replace(',','.');
  if(!raw||!Number.isFinite(Number(raw)))return NaN;
  return Number(raw);
};
const val = id => $(id)?.value ?? "";
function nrvNumberValue(value){
  if(value==null||value==="")return "";
  const number=Number(value);
  if(!Number.isFinite(number))return "";
  const rounded=opticalFormats.en[1].format(number);
  return rounded==="-0"?"0":rounded;
}
function setOpticalField(id,value){
  const field=$(id);
  if(!field)return;
  let next=value??"";
  if(field.type==="number"){
    next=nrvNumberValue(next);
    if(field.min==="0.001"&&next!==""&&Number(next)>=0&&Number(next)<0.001)next="0.001";
  }
  if(field.value!==String(next))field.value=next;
}
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function localizedText(value){
  if(value&&typeof value==="object")return state.lang==="ru"?(value.message_ru||value.description_ru||value.message||value.description||JSON.stringify(value)):(value.message||value.description||value.message_ru||value.description_ru||JSON.stringify(value));
  const text=String(value??"");
  const parts=text.split(/\s+\/\s+/);if(parts.length>1&&/[А-Яа-яЁё]/.test(parts[parts.length-1]))return state.lang==="ru"?parts.slice(1).join(" / "):parts[0];
  return text;
}
function toast(message){const el=$("toast");el.textContent=message;el.classList.remove("hidden");setTimeout(()=>el.classList.add("hidden"),3500)}
function reportOpticalFailure(error){
  const raw=String(error?.message||error);
  if(!/\b0002\b.*\bEcm\b.*\bRmax\b/is.test(raw)){
    $("opticalSummary").textContent=raw;
    toast(raw);
    return;
  }
  const title=alphaText("Расчёт не выполнен","Calculation failed");
  $("opticalSummary").textContent=title;
  if(!$("optical").classList.contains("active")){toast(title);return;}
  $("opticalErrorTitle").textContent=title;
  $("opticalErrorReason").textContent=alphaText(
    "Энергия столкновения в системе центра масс ниже потенциала на внешней границе Rₘₐₓ.",
    "The center-of-mass collision energy is below the potential at the outer boundary Rₘₐₓ.");
  $("opticalErrorAction").textContent=alphaText(
    "Проверьте энергию реакции и её систему отсчёта, параметры потенциала и радиус интегрирования.",
    "Check the reaction energy and its reference frame, the potential parameters and the integration radius.");
  $("opticalErrorClose").setAttribute("aria-label",alphaText("Закрыть","Close"));
  $("opticalErrorDetails").textContent=alphaText("Код и сообщение решателя","Solver code and message");
  $("opticalErrorCode").textContent=raw;
  const dialog=$("opticalError");
  if(!dialog.open)dialog.showModal();
}
const activeRequests = new Set();
window.addEventListener('pagehide', () => {for(const c of activeRequests)c.abort();if(state.activeOpticalJob)navigator.sendBeacon(API+'/jobs/'+encodeURIComponent(state.activeOpticalJob)+'/cancel',new Blob(['{}'],{type:'application/json'}));saveHubMessages();});
async function api(path, options={}){
  const isForm=options.body instanceof FormData;
  const headers=isForm?{...(options.headers||{})}:{"Content-Type":"application/json",...(options.headers||{})};
  const controller=new AbortController();activeRequests.add(controller);
  const abort=()=>controller.abort();options.signal?.addEventListener('abort',abort,{once:true});
  if(options.signal?.aborted)controller.abort();
  const timer=setTimeout(abort,options.timeoutMs??180000);
  const opts={...options,headers,signal:controller.signal};
  try{
  const response=await fetch(API+path,opts);
  const text=await response.text(); let data={}; try{data=text?JSON.parse(text):{}}catch{data={raw:text}}
  if(!response.ok) throw new Error(localizedText(data.detail || data.error || text || `HTTP ${response.status}`));
  return data;
  }finally{clearTimeout(timer);activeRequests.delete(controller);options.signal?.removeEventListener('abort',abort);}
}
function showPage(id){if(!$(id)?.classList.contains("page"))id="hub";if(id!=="hub"){closeHubNuclide(false);state.alphaDecay.controller?.abort();state.alphaDecay.sequence=(state.alphaDecay.sequence||0)+1;state.betaDecay.controller?.abort();state.betaDecay.sequence++;}document.querySelectorAll(".page").forEach(x=>x.classList.toggle("active",x.id===id));document.querySelectorAll("#tabs button").forEach(x=>x.classList.toggle("active",x.dataset.page===id));if(id==="modules")loadModules();if(id==="knowledge")loadKnowledge();if(id==="experiments")void loadPresentationCases();if(id==="trace")void loadSavedWorkflows();}
document.querySelectorAll("#tabs button").forEach(btn=>btn.addEventListener("click",()=>showPage(btn.dataset.page)));
const tr = key => I18N[state.lang]?.[key] || I18N.en?.[key] || key;
function applyTranslations(){
  document.documentElement.lang=state.lang;
  if($("externalCalculatorGroup"))$("externalCalculatorGroup").label=tr("external_calculators");
  $("langBtn").textContent=state.lang==="en"?"RU":"EN";
  document.querySelectorAll("[data-i18n]").forEach(el=>{const text=tr(el.dataset.i18n);if(text!==undefined)el.textContent=text});
  document.querySelectorAll("[data-i18n-placeholder]").forEach(el=>{el.placeholder=tr(el.dataset.i18nPlaceholder)});
  document.querySelectorAll("[data-i18n-value]").forEach(el=>{const key=el.dataset.i18nValue,current=el.value;const defaults=[I18N.en[key],I18N.ru[key]];if(!current||defaults.includes(current))el.value=tr(key)});
  document.querySelector('[data-trace-view="decision"]')?.replaceChildren(document.createTextNode(tr("decision_view")));
  document.querySelector('[data-trace-view="tools"]')?.replaceChildren(document.createTextNode(tr("tools_view")));
  document.querySelector('[data-trace-view="raw"]')?.replaceChildren(document.createTextNode(tr("raw_view")));
  renderCurrentDatasetState();
  renderInitialPotential();
  updateGeometryReadout();
  updateElasticContext();
  updateAgentProgress(state.workflow);
}
function toggleLanguage(){
  state.lang=state.lang==="en"?"ru":"en";applyTranslations();
  localizeCalculatorFields();
  if(state.healthVersion){const shortVersion=String(state.healthVersion).match(/\d+\.\d+\.\d+(?:\.\d+)?/)?.[0]||String(state.healthVersion);$("health").textContent=`v${shortVersion}`;$("health").title=`${state.healthVersion} · ${tr("online")}`;}
  if(state.currentExperiment)renderExperiment(state.currentExperiment);
  renderTrace();
  if(state.opticalResult)renderOpticalResult(state.opticalResult);
  renderFitChecks(selectedFitParams());
  if(state.modules.length)loadModules();
  if(state.knowledgeRules.length||state.articleExtractions.length)renderKnowledgeView();
  if(state.hub?.sections)renderHubDrawer();
  renderHubMessages();
  document.querySelectorAll("[data-hub-label]").forEach(node=>node.setAttribute("aria-label",tr(node.dataset.hubLabel)));
  renderHubStatus();
  state.hub?.cardPanel?.updateLanguage();
  if(state.hub?.activeSection==="nuclide_map" && typeof chartRelabel==="function")chartRelabel();
  if($('pickerNuclideLegend')){ $('pickerNuclideLegend').innerHTML=nuclideLegend();if(state.nuclideChartItems.length)renderNuclideMap(); }
}

function updateWorkflowStatus(workflow){
  state.workflow=workflow||state.workflow;
  state.workflowId=workflow?.workflow_id||state.workflowId||null;
  if($("workflowId")) $("workflowId").textContent=state.workflowId?`workflow ${state.workflowId}`:"workflow —";
  const status=workflow?.status||"";const current=workflow?.current_stage||workflow?.paused_after||"";
  if($("workflowState")) $("workflowState").textContent=[status,current].filter(Boolean).join(" · ");
  if($("resumeWorkflowBtn")) $("resumeWorkflowBtn").disabled=!state.workflowId||status==="complete"||status==="completed"||status==="failed";
  updateAgentProgress(workflow);
}
function updateElasticContext(){
  const projectile=val("wsProjectile")||"—",target=val("wsTarget")||"—",energy=val("wsEnergy"),frame=val("wsEnergyFrame")||"lab";
  if($("elasticReactionLabel"))$("elasticReactionLabel").textContent=`${projectile} + ${target}`;
  if($("elasticEnergyLabel"))$("elasticEnergyLabel").textContent=`${Number.isFinite(Number(energy))?energy:"—"} MeV · ${frame}`;
}
function updateAgentProgress(workflow){
  const order=["experiment","global_omp","baseline","fit","complete"],trace=Array.isArray(workflow?.execution_trace)?workflow.execution_trace:state.trace||[];
  const status=String(workflow?.status||"").toLowerCase(),current=String(workflow?.current_stage||workflow?.paused_after||"").toLowerCase();
  const canonical=s=>{const x=String(s||"").toLowerCase();if(x.includes("experiment")||x.includes("dataset"))return "experiment";if(x.includes("omp")||x.includes("global"))return "global_omp";if(x.includes("baseline")||x.includes("no_fit")||x.includes("no-fit"))return "baseline";if(x.includes("fit"))return "fit";if(x.includes("complete")||x.includes("final"))return "complete";return "";};
  const completed=new Set(trace.filter(t=>["done","completed","complete","success"].includes(String(t.status||"").toLowerCase())).map(t=>canonical(t.id||t.stage||t.title)));
  if(status==="complete"||status==="completed")order.forEach(x=>completed.add(x));
  let active=canonical(current);if(!active&&status&&status!=="idle"&&status!=="complete"&&status!=="completed")active=canonical(trace[trace.length-1]?.id||trace[trace.length-1]?.stage||trace[trace.length-1]?.title);
  const activeIndex=Math.max(0,order.indexOf(active));
  const reported=workflow?.progress===null||workflow?.progress===undefined?NaN:Number(workflow.progress),percent=status==="complete"||status==="completed"?100:Number.isFinite(reported)?Math.round(reported):0;
  $("agentProgress")?.classList.toggle("indeterminate",status==="running"&&!Number.isFinite(reported));
  if($("agentProgressFill"))$("agentProgressFill").style.width=`${Math.min(100,Math.max(0,percent))}%`;
  if($("agentProgressPercent"))$("agentProgressPercent").textContent=(status==="running"&&!Number.isFinite(reported))?"…":`${Math.min(100,Math.max(0,percent))}%`;
  const stageKey=active==="global_omp"?"progress_omp":"progress_"+active;
  const stageLabel=status==="paused"?tr("workflow_paused"):status==="cancelled"?tr("workflow_stopped"):status==="failed"?tr("progress_failed"):status==="complete"||status==="completed"?tr("progress_complete_state"):active?tr("progress_running")+" · "+tr(stageKey):status==="running"?tr("progress_running"):tr("progress_idle");
  if($("agentProgressStage"))$("agentProgressStage").textContent=stageLabel;
}
function workflowCalc(workflow){return workflow?.final_calculation||workflow?.provisional_calculation||workflow?.selected?.calculation||workflow?.selected_baseline?.calculation||workflow?.artifacts?.fit?.final_calculation||workflow?.artifacts?.baseline?.selected?.calculation||null;}
function consumeWorkflow(workflow){
  if(!workflow)return;updateWorkflowStatus(workflow);state.trace=workflow.execution_trace||[];state.selectedTrace=null;renderTrace();
  const dataset=workflow.dataset||workflow.artifacts?.experiment?.dataset;
  const calc=workflowCalc(workflow);
  if(calc){
    const input=calc.input;
    if(calc.external_result&&dataset&&!input.dataset_frame_id){
      input.dataset_frame_id=dataset.id;
      if(!calc.series.experimental?.length&&!calc.experimental_reference){
        calc.experimental_reference=dataset;
        calc.experimental_warning=workflow.artifacts?.baseline?.comparison_reason||tr("no_quality");
      }
    }
    $("wsProjectile").value=input.projectile;
    $("wsTarget").value=input.target;
    setOpticalField("wsEnergy",input.energy_mev);
    $("wsEnergyFrame").value=input.energy_frame;
    if(!val("wsDataset")&&dataset&&!workflow.artifacts?.experiment?.exfor)setCurrentDatasetLocal(dataset,{renderCharts:false,preview:false});
    else renderCurrentDatasetState();
    if(!calc.external_result||selectedCalculator()?.id!==input.external_calculator?.calculator_id){
      applyOpticalPayloadToCalculator({...input,...workflow.final_parameters},{preview:false});
    }
    updateElasticContext();
  }else if(dataset&&!workflow.artifacts?.experiment?.exfor)setCurrentDatasetLocal(dataset,{syncSystem:true,renderCharts:false});
  const baselineTrials=workflow.screening||workflow.result?.intermediate_results?.baseline_trials||workflow.artifacts?.baseline?.screening||[];
  const fitTrials=workflow.fit_trials||workflow.result?.intermediate_results?.fit_trials||workflow.artifacts?.fit?.trials||[];
  const trials=[...baselineTrials.map(x=>({...x,trial_kind:"baseline"})),...fitTrials.map(x=>({...x,trial_kind:"fit"}))];
  state.ompComparisonRun={result:calc,trials,baseline:state.trace.find(node=>node.id==="baseline")};
  if(calc){state.opticalResult=calc;renderOpticalResult(calc);}
  else state.autofitTrials=trials;
  if(calc?.external_analysis){
    renderExternalTrials(workflow);
    renderCalculatorExperiment(workflow);
  }
}

function renderCalculatorExperiment(workflow){
  const artifact=workflow.artifacts?.experiment, audit=artifact?.exfor;
  if(!audit&&!String(artifact?.dataset?.source||"").startsWith("exfor"))return;
  const row=document.createElement("div");
  row.className="calculator-experiment";
  if(artifact.dataset){
    const dataset=artifact.dataset;
    const link=document.createElement("a");
    link.href=datasetSourceUrl(dataset)||"https://www-nds.iaea.org/exfor/";
    link.target="_blank";
    link.rel="noopener noreferrer";
    link.textContent="EXFOR "+(audit?.selected?.subentry||dataset.source_id||"");
    const text=document.createElement("span");
    text.textContent=`${fmt(dataset.energy_mev)} MeV ${dataset.energy_frame?.toUpperCase()||""}, ${dataset.points.length} ${tr("points")}`;
    row.append(link,text);
    if(val("wsDataset")!==dataset.id&&audit){
      const pin=document.createElement("button");
      pin.type="button";
      pin.className="small";
      pin.textContent=alphaText("Закрепить серию","Pin dataset");
      pin.onclick=()=>{
        setCurrentDatasetLocal(dataset,{renderCharts:false,preview:false});
        pin.remove();
        link.focus();
        applyWorkspace({quiet:true});
      };
      row.append(pin);
    }
  }else{
    const label={unavailable:["EXFOR недоступен","EXFOR unavailable"],
      partial:["EXFOR вернул неполные данные","EXFOR returned partial data"],
      no_match:["В EXFOR нет подходящей серии","No compatible EXFOR series"]}[audit.status];
    row.textContent=label?alphaText(...label):audit.reason;
  }
  $("opticalSummary").prepend(row);
}
function solverRunCalculation(run){return run?.optical_model||workflowCalc(run?.optical_workflow)||workflowCalc(run);}
function solverDiagnostic(comparison,mode){return comparison?.decision?.diagnostics?.[mode]||comparison?.diagnostics?.[mode]||{};}
function solverAuditHtml(comparison,mode){
  const diag=solverDiagnostic(comparison,mode),selected=comparison?.selected_solver===mode;
  if(!diag?.available)return `<div class="notice">${esc(diag?.reason||tr("no_data"))}</div>`;
  const error=(diag.median_abs_log10_ratio===null||diag.median_abs_log10_ratio===undefined||diag.median_abs_log10_ratio==="")?Number.NaN:Number(diag.median_abs_log10_ratio);
  const chi2=(diag.chi2_per_point===null||diag.chi2_per_point===undefined||diag.chi2_per_point==="")?Number.NaN:Number(diag.chi2_per_point);
  const unit=diag.comparison_unit||comparison?.decision?.comparison_unit||"—";
  const rows=[[tr("solver_selected"),selected?tr("yes"):tr("no")],[tr("solver_scale_error"),Number.isFinite(error)?fmt(error):"—"],[tr("chi2_point"),Number.isFinite(chi2)?fmt(chi2):"—"],[tr("solver_same_units"),unit],[tr("hidden_normalization"),diag.hidden_normalization_used?tr("yes"):tr("no")]];
  return summaryTableHtml(rows.map(([label,value])=>[label,value,""]))+(diag.scale_mismatch_suspected?`<div class="notice"><b>${esc(state.lang==="ru"?"Проверить масштаб":"Check scale")}</b>: ${esc(state.lang==="ru"?"расхождение не менее двух порядков":"mismatch of at least two decades")}</div>`:"");
}
function drawSolverComparisonChart(id,run){
  const calc=solverRunCalculation(run);
  if(!calc){drawCrossSection(id,[],[],[],[],[],{experimentOnly:true});return;}
  const series=opticalSeriesForDisplay(calc),yLabel=String(series.observable||"").includes("ratio")?"dσ/dσR":"dσ/dΩ, mb/sr";
  drawCrossSection(id,series.angles_deg||[],series.experimental||[],series.experimental_uncertainty||[],series.calculated_before||[],series.calculated_after||[],{yLabel,experimentalAngles:series.experimental_angles_deg||series.angles_deg});
}
function renderSolverComparison(comparison){
  const panel=$("solverComparisonPanel");
  if(!comparison?.compared){panel.classList.add("hidden");return;}
  panel.classList.remove("hidden");
  drawSolverComparisonChart("solverFastChart",comparison.runs?.fast);drawSolverComparisonChart("solverNumerovChart",comparison.runs?.numerov);
  if($("solverFastAudit"))$("solverFastAudit").innerHTML=solverAuditHtml(comparison,"fast");
  if($("solverNumerovAudit"))$("solverNumerovAudit").innerHTML=solverAuditHtml(comparison,"numerov");
  const selected=comparison.selected_solver==="fast"?tr("solver_fast_title"):tr("solver_numerov_title");
  if($("solverSelectedBadge"))$("solverSelectedBadge").textContent=`${tr("solver_selected")}: ${selected}`;
  if($("solverDecisionText"))$("solverDecisionText").innerHTML=`<b>${esc(selected)}</b><br>${esc(localizedText(comparison.decision?.summary||""))}`;
}
const calculatorProfiles=new Map();

function selectedCalculator(){
  return calculatorProfiles.get(val("solverMode"));
}

async function loadCalculatorProfiles(){
  const solver=$("solverMode"), value=solver.value;
  const {items}=await api("/optical/calculators");
  let group=$("externalCalculatorGroup");
  if(!group){
    group=document.createElement("optgroup");
    group.id="externalCalculatorGroup";
  }
  group.label=tr("external_calculators");
  group.replaceChildren();
  calculatorProfiles.clear();
  for(const profile of items){
    const key="external:"+profile.id;
    calculatorProfiles.set(key,profile);
    group.append(new Option(profile.label,key));
  }
  if(items.length)solver.append(group);
  else group.remove();
  solver.value=manualSolverMode(value);
}

function sendCalculatorZip(file,replace,onChecking){
  return new Promise((resolve,reject)=>{
    const query=new URLSearchParams({filename:file.name});
    if(replace)query.append("replace",replace);
    const xhr=new XMLHttpRequest();
    xhr.open("POST",API+"/optical/calculators/import?"+query);
    xhr.responseType="json";
    xhr.timeout=300000;
    xhr.setRequestHeader("Content-Type","application/zip");
    xhr.upload.addEventListener("load",onChecking);
    xhr.addEventListener("load",()=>{
      if(xhr.status>=200&&xhr.status<300)resolve(xhr.response);
      else reject(new Error(typeof xhr.response?.detail==="string"?xhr.response.detail:tr("calculator_issue")));
    });
    for(const event of ["error","timeout","abort"]){
      xhr.addEventListener(event,()=>reject(new Error(tr("calculator_network"))));
    }
    xhr.send(file);
  });
}

function calculatorImportReason(reason){
  const database=reason.match(/^(.+?) (\S+) database absent$/i);
  if(database)return alphaText(`Для ${database[1]} нужна база ${database[2]}`,reason);
  const dependency=reason.match(/^Missing worker Python packages: (.+)/);
  if(dependency)return `${tr("calculator_dependencies")}: ${dependency[1]}`;
  const messages=[
    [/local server operator/i,"local_only"],[/Docker Desktop is missing/i,"docker_missing"],
    [/Docker Desktop must be running/i,"docker_stopped"],[/Docker Desktop could not prepare/i,"docker_image"],
    [/isolated calculator runner|isolated runner/i,"runner"],
    [/missing output descriptor/i,"output"],[/missing input descriptor/i,"input"],
    [/needs a Linux version|requires a Linux/i,"linux"],[/missing worker Python packages/i,"dependencies"],
    [/missing package resource|database absent/i,"resource"],[/invalid or unsupported ZIP/i,"archive"],[/different package with this ID/i,"existing"]
  ];
  const matched=messages.find(([pattern])=>pattern.test(reason));
  return matched?tr("calculator_"+matched[1]):reason;
}

function reportCalculatorImport(items,file){
  const details=$("calculatorImportDetails"), list=$("calculatorImportReport");
  list.replaceChildren();
  for(const item of items){
    const line=document.createElement("li"), name=item.label||item.file;
    line.textContent=`${name}: ${tr("calculator_"+item.status)}`;
    if(item.reason){
      const reason=document.createElement("div");
      reason.textContent=calculatorImportReason(item.reason);
      line.append(reason);
      if(reason.textContent!==item.reason){
        const diagnostic=document.createElement("details"), summary=document.createElement("summary");
        summary.textContent=tr("calculator_diagnostics");
        diagnostic.append(summary,item.reason);
        line.append(diagnostic);
      }
    }
    if(item.readiness?.manual_fields?.length){
      const manual=document.createElement("div");
      manual.textContent=alphaText("Ручной режим. Источники не заданы для ","Manual mode. No sources for ")+
        item.readiness.manual_fields.join(", ")+". options.<name>.default, agent.sources, agent.fixed, agent.starts";
      line.append(manual);
    }
    if(item.approval){
      const update=document.createElement("button");
      update.className="small";
      update.type="button";
      update.textContent=tr("calculator_update");
      update.setAttribute("aria-label",`${update.textContent} ${name}`);
      update.addEventListener("click",()=>importCalculatorZip(file,item.approval));
      line.append(update);
    }
    list.append(line);
  }
  details.hidden=!items.length;
}

async function importCalculatorZip(file,replace){
  const button=$("addCalculator"), status=$("calculatorImportStatus"), solver=$("solverMode");
  if(button.disabled)return;
  button.disabled=true;
  const setStatus=(text,showName=false)=>{status.textContent=showName?`${file.name}: ${text}`:text;};
  $("calculatorImportDetails").open=false;
  $("calculatorImportDetails").hidden=true;
  setStatus(tr("calculator_uploading"),true);
  let retry=false;
  try{
    const report=await sendCalculatorZip(file,replace,()=>setStatus(tr("calculator_checking"),true));
    const installed=report.items.filter(item=>["added","updated","already_added"].includes(item.status));
    const affected=report.items.length-installed.length;
    const previous=selectedCalculator(), selection=previous?.id;
    const saved=previous?calculatorPayload(previous,false).external_calculator:null;
    if(installed.length)await loadCalculatorProfiles();
    if(installed.length===1&&report.items.length===1){
      const item=installed[0],value="external:"+item.id;
      if(solver.value!==value&&calculatorProfiles.has(value)){
        solver.value=value;
        solver.dispatchEvent(new Event("change",{bubbles:true}));
      }
    }
    if(previous&&selectedCalculator()?.id===selection&&installed.some(item=>item.id===selection&&item.status==="updated")){
      if(state.opticalSubmitting)state.pendingCalculatorFields={selection,saved};
      else renderCalculatorFields(saved);
    }
    if(!report.bundle){
      const item=report.items[0];
      const label=`${tr("calculator_"+item.status)} «${item.label}»`;
      setStatus(item.reason?calculatorImportReason(item.reason):item.readiness?.manual_fields?.length
        ?label+". "+alphaText("Ручной режим","Manual mode"):label,Boolean(item.reason));
    }else{
      const changed=installed.filter(item=>item.status!=="already_added").length;
      const counts=[`${tr("calculator_added")}: ${changed}`,`${tr("calculator_attention")}: ${affected}`];
      if(installed.length>changed)counts.push(`${tr("calculator_already_added")}: ${installed.length-changed}`);
      setStatus(counts.join(". "));
    }
    reportCalculatorImport(report.items,file);
    retry=affected>0;
    if(retry&&!report.bundle)$("calculatorImportDetails").open=true;
  }catch(error){
    setStatus(calculatorImportReason(error.message),true);
    reportCalculatorImport([{file:file.name,status:"rejected",reason:error.message}],file);
    retry=true;
  }finally{
    button.disabled=false;
    button.dataset.i18n=retry?"calculator_choose":"calculator_add";
    button.textContent=tr(button.dataset.i18n);
  }
}

function bindCalculatorImport(){
  const input=$("calculatorZip");
  $("addCalculator").addEventListener("click",()=>input.click());
  input.addEventListener("change",()=>{
    const file=input.files[0];
    input.value="";
    if(file)importCalculatorZip(file);
  });
}

const calculatorGroups={
  real_volume:["Действительная объёмная часть","Real volume"],
  real_surface:["Действительная поверхностная часть","Real surface"],
  imag_volume:["Мнимая объёмная часть","Imaginary volume"],
  imag_surface:["Мнимая поверхностная часть","Imaginary surface"],
  spin_orbit:["Спин-орбитальная часть","Spin–orbit"],
  coulomb:["Кулоновская часть","Coulomb"],
  numerical:["Настройки расчёта","Numerical settings"],
  other:["Параметры модели","Model parameters"]
};

const calculatorWords={
  absorption:"поглощение", anisotropy:"анизотропия", angle:"угол", coefficient:"коэффициент",
  coulomb:"кулоновский", depth:"глубина", diffuseness:"диффузность", factor:"множитель",
  fixed:"фиксированный", forward:"вперёд", gain:"усиление", gaussian:"гауссов", grid:"сетка",
  imag:"мнимая", imaginary:"мнимая", initial:"начальный", limit:"предел", maximum:"максимум",
  minimum:"минимум", offset:"смещение", potential:"потенциал", radius:"радиус",
  real:"действительная", scale:"масштаб", seed:"старт", spin:"спин", step:"шаг",
  strength:"интенсивность", surface:"поверхностная", volume:"объёмная"
};
const capitalizeCalculatorLabel=text=>text.charAt(0).toUpperCase()+text.slice(1);

function calculatorOptionPresentation(name,spec,mapping){
  const physical=typeof mapping==="string"?mapping:mapping?.field||"";
  const key=physical||name;
  const group=spec.group||(
    /coulomb|^uniform_charge/.test(key)?"coulomb":/spin|orbit/.test(key)?"spin_orbit":
    /surface/.test(key)?(/real/.test(key)?"real_surface":"imag_surface"):
    /imag|absorption.*volume|volume.*absorption/.test(key)?"imag_volume":
    /volume|^real_/.test(key)?"real_volume":"other"
  );
  const meaning=physical.match(/depth|radius|diffuseness/)?.[0]||
    ({v:"depth",r:"radius",a:"diffuseness"})[name.split("_").at(-1)];
  const title=meaning&&group!=="other"&&group!=="numerical"?meaning:null;
  const legacy=spec.label||name;
  const russian=/[А-Яа-яЁё]/.test(legacy);
  const humanName=name.replaceAll("_"," ");
  const ru=title?calculatorWords[title]:humanName.split(" ").map(word=>calculatorWords[word]||word).join(" ");
  return {...spec,group,
    label_en:spec.label_en||(!russian?legacy:capitalizeCalculatorLabel(title||humanName)),
    label_ru:spec.label_ru||(russian?legacy:capitalizeCalculatorLabel(ru))};
}

function localizeCalculatorFields(){
  const panel=$("calculatorFields");
  panel?.querySelectorAll("[data-calculator-ru]").forEach(node=>{
    node.textContent=alphaText(node.dataset.calculatorRu,node.dataset.calculatorEn);
    if(node.hasAttribute("title"))node.title=node.textContent;
  });
  panel?.querySelectorAll('option[data-calculator-boolean]').forEach(option=>{
    option.textContent=tr(option.dataset.calculatorBoolean==="true"?"yes":"no");
  });
  if(selectedCalculator())scheduleCalculatorReadiness();
}

function calculatorField(id,spec,current){
  const label=document.createElement("label");
  label.className="es-field";
  const caption=document.createElement("span");
  caption.dataset.calculatorEn=[spec.label_en,spec.unit].filter(Boolean).join(", ");
  caption.dataset.calculatorRu=[spec.label_ru,spec.unit].filter(Boolean).join(", ");
  caption.textContent=alphaText(caption.dataset.calculatorRu,caption.dataset.calculatorEn);
  caption.title=caption.textContent;
  const choices=spec.choices||(spec.type==="boolean"?[true,false]:null);
  const control=document.createElement(choices?"select":"input");
  control.id=id;
  control.required=spec.required;
  if(spec.description)label.title=spec.description;
  if(choices){
    control.append(new Option("",""));
    for(const value of choices){
      const text=typeof value==="boolean"?tr(value?"yes":"no"):String(value);
      const option=new Option(text,JSON.stringify(value));
      if(typeof value==="boolean")option.dataset.calculatorBoolean=String(value);
      control.append(option);
    }
    control.value=current===undefined?"":JSON.stringify(current);
  }else{
    control.type=spec.type==="string"?"text":"number";
    if(control.type==="number"){
      control.step=spec.type==="integer"?"1":"any";
      if(spec.min!==undefined)control.min=spec.min;
      if(spec.max!==undefined)control.max=spec.max;
    }
    control.value=current??"";
  }
  label.append(caption,control);
  return label;
}

function renderCalculatorFields(saved){
  const panel=$("calculatorFields");
  if(!panel)return;
  const profile=selectedCalculator();
  $("optical").classList.toggle("external-calculator",Boolean(profile));
  panel.replaceChildren();
  if(profile){
    const heading=document.createElement("h2");
    heading.dataset.calculatorRu="Параметры решателя";
    heading.dataset.calculatorEn="Solver parameters";
    heading.textContent=alphaText(heading.dataset.calculatorRu,heading.dataset.calculatorEn);
    const fields=document.createElement("div");
    fields.className="calculator-option-groups";
    const groups=new Map();
    const addField=(group,field)=>{
      if(!groups.has(group)){
        const section=document.createElement("fieldset");
        const legend=document.createElement("legend");
        [legend.dataset.calculatorRu,legend.dataset.calculatorEn]=calculatorGroups[group];
        legend.textContent=alphaText(legend.dataset.calculatorRu,legend.dataset.calculatorEn);
        const grid=document.createElement("div");
        grid.className="calculator-option-grid";
        section.append(legend,grid);
        groups.set(group,{section,grid});
      }
      groups.get(group).grid.append(field);
    };
    const status=document.createElement("div");
    status.className="calculator-readiness";
    status.id="calculatorReadiness";
    status.setAttribute("role","status");
    panel.append(status);
    const locked=new Set(profile.readiness?.locked_options||[]);
    const mapped=profile.agent?.physical||{};
    for(const [name,spec] of Object.entries(profile.options)){
      if(locked.has(name)&&!Object.hasOwn(mapped,name))continue;
      const presentation=calculatorOptionPresentation(name,spec,mapped[name]);
      const field=calculatorField("calculator-option-"+name,presentation,saved?.options?.[name]??spec.default);
      const control=field.querySelector("input,select");
      control.disabled=locked.has(name);
      if(!control.disabled&&Object.hasOwn(saved?.options||{},name))control.dataset.explicit="true";
      const markExplicit=()=>{
        if(control.value===""&&(control.tagName==="SELECT"||spec.type!=="string"))delete control.dataset.explicit;
        else control.dataset.explicit="true";
      };
      control.addEventListener("input",markExplicit);
      control.addEventListener("change",markExplicit);
      addField(presentation.group,field);
    }
    if(profile.grid?.editable){
      for(const [name,key] of [["start","initial_angle"],["stop","maximum_angle"],["step","angle_step"]]){
        addField("numerical",calculatorField("calculator-angle-"+name,{
          label_en:I18N.en[key],label_ru:I18N.ru[key],unit:"° (CM)",type:"number",required:true,min:0,max:180
        },saved?.angles_cm_deg?.[name]??profile.grid.default[name]));
      }
    }
    for(const group of Object.keys(calculatorGroups))if(groups.has(group))fields.append(groups.get(group).section);
    if(fields.childElementCount)panel.append(heading,fields);
  }
  panel.hidden=!panel.childElementCount;
  scheduleCalculatorReadiness();
}

function calculatorPayload(profile,fit){
  const options={};
  for(const [name,spec] of Object.entries(profile.options)){
    const field=$("calculator-option-"+name);
    if(!field||field.disabled||!field.dataset.explicit||field.value===""&&(field.tagName==="SELECT"||spec.type!=="string"))continue;
    options[name]=field.tagName==="SELECT"?JSON.parse(field.value)
      :spec.type==="string"?field.value:field.valueAsNumber;
  }
  const external_calculator={calculator_id:profile.id,options};
  if(profile.grid?.editable){
    const grid=["start","stop","step"].map(name=>[name,$("calculator-angle-"+name).valueAsNumber]);
    external_calculator.angles_cm_deg=Object.fromEntries(grid);
  }
  return {projectile:val("wsProjectile"),target:val("wsTarget"),energy_mev:num("wsEnergy"),
    energy_frame:val("wsEnergyFrame"),dataset_frame_id:val("wsDataset")||null,external_calculator,fit,fit_engine:"nrv_ai"};
}

function calculatorTask(profile){
  const {projectile,target,energy_mev,energy_frame,dataset_frame_id,external_calculator}=calculatorPayload(profile,false);
  return {projectile,target,energy_mev,energy_frame,dataset_id:dataset_frame_id,external_calculator,candidate_limit:8};
}

function scheduleCalculatorReadiness(){
  clearTimeout(state.calculatorReadinessTimer);
  const ticket=(state.calculatorReadinessTicket||0)+1;
  state.calculatorReadinessTicket=ticket;
  state.calculatorReadiness=null;
  const profile=selectedCalculator(), status=$("calculatorReadiness");
  if(!profile||!status)return;
  status.textContent=tr("checking");
  state.calculatorReadinessTimer=setTimeout(async()=>{
    const task=calculatorTask(profile);
    let readiness;
    try{
      readiness=await api("/optical/calculators/readiness",{method:"POST",body:JSON.stringify(task)});
    }catch(error){
      readiness={compare:false,fit:false,compare_reason:error.message};
    }
    if(ticket!==state.calculatorReadinessTicket)return;
    state.calculatorReadiness=readiness;
    for(const [name,spec] of Object.entries(profile.options)){
      const field=$("calculator-option-"+name);
      if(!field||field.dataset.explicit)continue;
      const value=readiness.option_values?.[name]??spec.default;
      field.value=value===undefined?"":field.tagName==="SELECT"?JSON.stringify(value):value;
      field.title=readiness.option_sources?.[name]||"";
      if(field.labels?.[0])field.labels[0].title=field.title||spec.description||"";
    }
    status.replaceChildren();
    const row=(name,detail)=>{
      const line=document.createElement("p");
      line.textContent=[name,detail].filter(Boolean).join(". ");
      status.append(line);
    };
    if(!readiness.compare){
      row(alphaText("Подготовка расчёта недоступна","Cannot prepare a calculation"),readiness.compare_reason);
    }else{
      row(readiness.candidate_count===1?alphaText("Доступна одна кривая","One curve available"):
        alphaText(`Кандидатов для сравнения: ${readiness.candidate_count}`,`${readiness.candidate_count} candidates for comparison`));
      if(!readiness.single)row(alphaText("Одиночный расчёт из формы","Single calculation from the form"),readiness.single_reason);
      if(readiness.fit_reason==="The profile declares no numerical fitting parameters."){
        row(alphaText("В профиле нет подгоняемых параметров",readiness.fit_reason));
      }else{
        row(readiness.fit&&readiness.experiment_status==="search_pending"
          ?alphaText("Поиск EXFOR при запуске","EXFOR search at launch")
          :readiness.fit?alphaText("Числовой фит доступен","Numerical fit available"):
          alphaText("Числовой фит недоступен","Numerical fit unavailable"),readiness.fit_reason);
      }
      if(!readiness.fit&&readiness.experiment_status==="search_pending"){
        row(alphaText("Поиск EXFOR при сравнении","EXFOR search when comparing"));
      }
      if(readiness.experiment_reason&&readiness.experiment_reason!==readiness.fit_reason)row("",readiness.experiment_reason);
      if(readiness.experiment_status==="incompatible"){
        const search=document.createElement("button");
        search.type="button";
        search.className="small";
        search.textContent=alphaText("Найти в EXFOR","Find in EXFOR");
        search.onclick=()=>{
          clearWorkspaceDataset();
          runOMPWorkflow(false);
        };
        status.append(search);
      }
    }
    updateScientificFitAvailability();
  },150);
}

function manualSolverMode(value){
  const options=$("solverMode")?.options;
  return options && [...options].some(option=>option.value===value) ? value : "nrv_original";
}
function opticalSolverLabel(result){
  const mode=result.input?.solver_mode;
  if(result.external_result)return result.external_result.label;
  if(result.solver_meta?.backend_id==="nrv_original"||mode==="nrv_original")return "NRV1 (OpticMod)";
  if(result.solver_meta?.solver==="fast_surrogate"||mode==="fast")return tr("fast_screening");
  if(mode==="numerov")return tr("numerov");
  return "";
}
async function init(){
  initMainHub();
  applyTranslations();renderFitChecks();bindFormState();bindChartExpansion();initNuclideBrowser();bindCalculatorImport();
  let savedExternalSolver;
  for(const id of ["solverMode","fitEngine"]){
    const control=$(id);
    if(!control)continue;
    try{
      const saved=localStorage.getItem("nrv.solver."+id);
      if(id==="solverMode"){
        control.value=manualSolverMode(saved);
        if(saved?.startsWith("external:"))savedExternalSolver=saved;
        else if(saved&&saved!==control.value)localStorage.setItem("nrv.solver."+id,control.value);
      }else if([...control.options].some(option=>option.value===saved))control.value=saved;
      control.addEventListener("change",()=>localStorage.setItem("nrv.solver."+id,control.value));
    }catch(_){}
  }
  $("solverMode")?.addEventListener("change",()=>{
    const wasExternal=$("optical").classList.contains("external-calculator");
    renderCalculatorFields();
    if(wasExternal||selectedCalculator()){
      state.opticalResult=null;
      $("opticalSummary").replaceChildren();
      $("legacyResultTable")?.replaceChildren();
      $("opticalStale")?.remove();
      renderSelectedDatasetCharts(datasetById(val("wsDataset")));
    }
    scheduleInitialPotential();
    schedulePotentialPreview();
  });
  $("sourceMode")?.addEventListener("change",scheduleInitialPotential);
  ["wsProjectile","wsTarget","wsEnergy","wsEnergyFrame"].forEach(id=>$(id)?.addEventListener("change",handleWorkspaceIdentityChange));
  $("wsDataset")?.addEventListener("change",handleDatasetSelectorChange);
  for(const name of ["input","change"])$("optical")?.addEventListener(name,event=>{
    if(event.target.matches("#wsProjectile,#wsTarget,#wsEnergy,#wsEnergyFrame,#wsDataset,#calculatorFields input,#calculatorFields select")){
      scheduleCalculatorReadiness();
    }
  });
  ["rmax","radialStep","lmax"].forEach(id=>$(id)?.addEventListener("input",()=>{if($("autoIntegrationGrid"))$("autoIntegrationGrid").checked=false;}));
  ["angleMin","angleMax","angleStep"].forEach(id=>$(id)?.addEventListener("input",()=>{if($("autoIntegrationGrid"))$("autoIntegrationGrid").checked=false;}));
  $("autoIntegrationGrid")?.addEventListener("change",()=>{if($("autoIntegrationGrid").checked)applyAutoAngularWindow({quiet:false});});
  const syncDriftControl=()=>{if($("fitDrift"))$("fitDrift").disabled=!Boolean($("fitLimitDrift")?.checked);};
  $("fitLimitDrift")?.addEventListener("change",syncDriftControl);syncDriftControl();
  try{const h=await api("/health");state.healthVersion=h.release_version||h.version;const shortVersion=String(state.healthVersion||"").match(/\d+\.\d+\.\d+(?:\.\d+)?/)?.[0]||String(state.healthVersion||"");$("health").textContent=`v${shortVersion}`;$("health").title=`${state.healthVersion} · ${tr("online")}`;$("health").style.background="rgba(177,183,171,.35)";}catch(e){$("health").textContent=tr("offline");}
  await refreshDatasetSelector();
  try{const sample=await api("/sample");applySampleProfile(sample.profile,false);}catch{}
  try{
    await loadCalculatorProfiles();
    if(calculatorProfiles.has(savedExternalSolver)){
      $("solverMode").value=savedExternalSolver;
      renderCalculatorFields();
    }
  }catch(error){toast(error.message);}
  await restoreOpticalWorkspace();
  scheduleInitialPotential();
  scheduleCalculatorReadiness();
  renderCurrentDatasetState();updateGeometryReadout();loadModules();updateWorkflowStatus(null);$("interventionJson")?.addEventListener("input",()=>$("interventionJson").dataset.touched="1");schedulePotentialPreview(0);
}

function solverParticleAlias(value){
  const raw=String(value??"").trim(),key=raw.toLowerCase().replace(/[\s_]+/g,"").replace(/[–—]/g,"-");
  const compact=key.replace(/[^a-zа-я0-9]+/g,"");
  const aliases={p:"H-1",p1:"H-1",h1:"H-1",proton:"H-1",d:"H-2",d2:"H-2",h2:"H-2",deuteron:"H-2",t:"H-3",t3:"H-3",h3:"H-3",triton:"H-3",a:"He-4",alpha:"He-4",he4:"He-4",n:"n",n1:"n",neutron:"n"};
  return aliases[compact]||raw;
}
function particleText(value){
  if(value&&typeof value==="object")return solverParticleAlias(value.solver_normalized||value.normalized||value.compact||value.raw||"");
  return solverParticleAlias(value);
}
function normalizedParticle(value){
  const canonical=solverParticleAlias(particleText(value)).toLowerCase().replace(/[^a-zа-я0-9]+/g,"");
  const aliases={p:"h1",p1:"h1",proton:"h1",d:"h2",d2:"h2",deuteron:"h2",t:"h3",t3:"h3",triton:"h3",a:"he4",alpha:"he4"};
  return aliases[canonical]||canonical;
}
function observableDisplay(d){
  const observable=String(d?.observable||d?.metadata?.observable||"").toLowerCase(),unit=String(d?.y_unit||d?.metadata?.y_unit||"").toLowerCase();
  if(observable.includes("rutherford"))return "σ/σR · ratio";
  if(observable.includes("mott"))return "σ/σM · ratio";
  if(observable.includes("dimensionless")||unit.includes("ratio")||unit.includes("no-dim"))return "dimensionless ratio · review";
  return "dσ/dΩ · mb/sr";
}
function datasetAuthors(d){const meta=d?.metadata||{}, raw=d?.authors??meta.authors??meta.author??meta.exfor_record?.A1??meta.exfor_record?.authors;return Array.isArray(raw)?raw.filter(Boolean).map(String):String(raw||"").split(/\s*;\s*|\s*\|\s*|\s+AND\s+/i).filter(Boolean);}
function datasetComment(d){const meta=d?.metadata||{};return d?.comment||meta.comment||meta.comments||meta.exfor_record?.CMT||meta.exfor_record?.comment||"";}
function datasetReference(d){const meta=d?.metadata||{},prov=d?.provenance||{};return d?.reference||meta.reference||meta.doi||prov.reference||meta.exfor_record?.ref||"";}
function datasetQuality(d){
  if(!d)return {score:0,label:"low",reasons:[]};
  const ready=d.quality_summary;if(ready?.score!==undefined){const reasons=state.lang==="ru"?(ready.reasons_ru||ready.reasons||[]):(ready.reasons||[]);return {...ready,reasons,labelKey:Number(ready.score)>=75?"high":Number(ready.score)>=45?"medium":"low"};}
  const pts=d.points||[],q=d.quality||{};let score=Math.min(45,pts.length*1.5);const reasons=[];
  const uncertaintyCount=pts.filter(p=>Number.isFinite(pointUncertainty(p))).length;
  if(uncertaintyCount){score+=20;reasons.push(`${uncertaintyCount}/${pts.length} ${tr("quality_uncertainties")}`)}
  if(q.experimental||String(d.source||"").toLowerCase().includes("exfor")){score+=20;reasons.push(tr("quality_experimental"))}
  if(datasetReference(d)||d.source_id){score+=10;reasons.push(tr("quality_source"))}
  if(d.energy_mev!==undefined&&d.energy_mev!==null)score+=5;
  if(q.demo_only)score=Math.min(score,20);
  score=Math.max(0,Math.min(100,Math.round(score)));
  return {score,labelKey:score>=75?"high":score>=45?"medium":"low",reasons};
}
function datasetSystem(d){return `${particleText(d?.projectile)||"?"} + ${particleText(d?.target)||"?"}`;}
function datasetById(id){return state.datasets.find(d=>String(d.id)===String(id))||((state.currentDataset&&String(state.currentDataset.id)===String(id))?state.currentDataset:null);}
function datasetCompatibleWithWorkspace(d){
  if(!d)return false;
  const p=normalizedParticle(d.projectile),t=normalizedParticle(d.target),wp=normalizedParticle(val("wsProjectile")),wt=normalizedParticle(val("wsTarget"));
  if(!p||!t||p!==wp||t!==wt)return false;
  const de=Number(d.energy_mev),we=num("wsEnergy");if(Number.isFinite(de)&&Number.isFinite(we)){const tol=Math.max(2,.25*Math.max(Math.abs(we),1));if(Math.abs(de-we)>tol)return false;}
  return true;
}
function workspace(){return {projectile:val("wsProjectile").trim(),target:val("wsTarget").trim(),energy_mev:num("wsEnergy"),energy_frame:val("wsEnergyFrame"),dataset_frame_id:val("wsDataset")||null,channel:"elastic"};}
function syncWorkspaceFields(){["expProjectile"].forEach(id=>$(id).value=val("wsProjectile"));["expTarget"].forEach(id=>$(id).value=val("wsTarget"));["expEnergy"].forEach(id=>$(id).value=val("wsEnergy"));}
function ensureDatasetOption(d){const sel=$("wsDataset");if(!d?.id||[...sel.options].some(o=>String(o.value)===String(d.id)))return;const option=document.createElement("option");option.value=d.id;option.textContent=d.title||d.id;sel.appendChild(option);}
function renderCurrentDatasetState(){
  const d=state.currentDataset&&String(state.currentDataset.id)===String(val("wsDataset"))?state.currentDataset:datasetById(val("wsDataset"));
  const chip=$("currentDatasetChip"),system=`${val("wsProjectile")} + ${val("wsTarget")}`;
  $("sidebarSystem").textContent=`${system} @ ${fmt(num("wsEnergy"))} MeV`;
  if(!d){if(chip){chip.className="current-dataset-chip empty";chip.textContent=tr("no_dataset_selected");}$("sidebarDataset").textContent=tr("no_dataset_selected");return;}
  const q=datasetQuality(d),points=(d.points||[]).length;
  if(chip){chip.className="current-dataset-chip";chip.title=`${d.id} · ${datasetSystem(d)} · ${d.energy_mev??"?"} MeV`;chip.textContent=`${tr("calculation_dataset")}: ${d.title||d.id} · ${points} ${tr("points")} · Q ${q.score}/100`;}
  $("sidebarDataset").textContent=`${d.id} · Q ${q.score}/100`;
}
function renderSelectedDatasetCharts(d){
  $("opticalResultView")?.remove();
  $("externalPlotToggle")?.remove();
  state.ompComparisonResult=null;
  $("ompCurvesButton").hidden=true;
  $("chiBadge").textContent="χ² —";
  $("fitBadge").textContent=tr("no_fit");
  $("opticalSummary").innerHTML=d?`<p class="es-dataset-status">${esc(tr("dataset_selected"))}: ${esc(d.title||d.id)}</p>`:"";
  $("parameterComparison").innerHTML="";
  $("legacyResultTable").innerHTML="";
  drawExperimentOnly("opticalCrossChart",d);
}

function drawExperimentOnly(chartId,dataset){
  const points=dataset?.points||[], angles=points.map(point=>Number(point.angle_deg??point.angle));
  const values=points.map(point=>Number(point.value??point.data)), errors=points.map(pointUncertainty);
  const observable=dataset?.observable||"";
  const yLabel=observable.includes("rutherford")?"σ/σR":observable.includes("mott")?"σ/σM":
    observable.includes("ratio")?"ratio":`dσ/dΩ, ${dataset?.y_unit||"?"}`;
  drawCrossSection(chartId,angles,values,errors,[],[],{experimentOnly:true,yLabel,experimentalAngles:angles,
    xLabel:`θ (${String(dataset?.angle_frame||"?").toUpperCase()}), ${dataset?.x_unit||"deg"}`,
    angleUnit:dataset?.x_unit});
}

function setCurrentDatasetLocal(d,{syncSystem=false,renderCharts=true,preview=true,initialPotential=true}={}){
  state.currentDataset=d||null;
  if(d){ensureDatasetOption(d);$("wsDataset").value=d.id||"";if(syncSystem){$("wsProjectile").value=particleText(d.projectile)||val("wsProjectile");$("wsTarget").value=particleText(d.target)||val("wsTarget");if(Number.isFinite(Number(d.energy_mev)))setOpticalField("wsEnergy",d.energy_mev);if(d.energy_frame)$("wsEnergyFrame").value=d.energy_frame;}state.currentExperiment=d;}
  else{$("wsDataset").value="";}
  syncWorkspaceFields();renderCurrentDatasetState();applyAutoAngularWindow();
  if(renderCharts){state.opticalResult=null;renderSolverComparison(null);renderSelectedDatasetCharts(d);}
  if(syncSystem&&initialPotential)scheduleInitialPotential();
  if(preview){state.potentialChartMode="preview";schedulePotentialPreview();}
  if(selectedCalculator())scheduleCalculatorReadiness();
}
function clearWorkspaceDataset(){
  setCurrentDatasetLocal(null);
  applyWorkspace({quiet:true});
}
async function applyWorkspace({quiet=false}={}){
  try{
    const selected=datasetById(val("wsDataset"));
    if(selected)state.currentDataset=selected;
    const ws=workspace();
    try{localStorage.setItem("nrv.optical.workspace",JSON.stringify(ws));}catch{}
    await api("/workspace",{method:"PUT",body:JSON.stringify(ws)});syncWorkspaceFields();renderCurrentDatasetState();updateElasticContext();if($("workspaceHint"))$("workspaceHint").textContent=`${ws.projectile} + ${ws.target} @ ${ws.energy_mev} MeV (${ws.energy_frame})`;if(!quiet)toast(tr("workspace_updated"));
  }catch(e){toast(e.message)}
}
async function restoreOpticalWorkspace(){
  try{
    const local=JSON.parse(localStorage.getItem("nrv.optical.workspace")||"null");
    const saved=local||await api("/workspace");
    if(!local&&!saved?.dataset_frame_id)return;
    for(const [field,key] of [["wsProjectile","projectile"],["wsTarget","target"],["wsEnergy","energy_mev"],["wsEnergyFrame","energy_frame"]]){
      if(saved[key]!=null)setOpticalField(field,saved[key]);
    }
    const selected=datasetById(saved.dataset_frame_id);
    setCurrentDatasetLocal(selected,{preview:false});
    if(!selected&&saved.dataset_frame_id){
      const option=new Option(saved.dataset_frame_id,saved.dataset_frame_id);
      $("wsDataset").append(option);
      $("wsDataset").value=saved.dataset_frame_id;
      $("opticalSummary").textContent=alphaText("Сохранённая серия недоступна","The saved experiment is unavailable");
    }
  }catch(error){toast(error.message);}
}
async function refreshDatasetSelector(){
  try{
    const data=await api("/datasets/catalog?status=active&limit=1000");state.datasets=data.items||[];const sel=$("wsDataset"),current=sel.value||state.currentDataset?.id||"";
    sel.innerHTML=`<option value="">${esc(tr("none"))}</option>`+state.datasets.map(d=>`<option value="${esc(d.id)}">${esc(d.title||d.id)} · ${esc(datasetSystem(d))} · ${esc(d.energy_mev??"?")} MeV</option>`).join("");
    if(state.currentDataset&&!state.datasets.some(d=>String(d.id)===String(state.currentDataset.id)))ensureDatasetOption(state.currentDataset);
    if([...sel.options].some(o=>String(o.value)===String(current)))sel.value=current;
    const selected=datasetById(sel.value);if(selected)state.currentDataset=selected;renderCurrentDatasetState();
  }catch{}
}
async function handleDatasetSelectorChange(){
  const d=datasetById(val("wsDataset"));
  if(!d){setCurrentDatasetLocal(null);await applyWorkspace({quiet:true});return;}
  setCurrentDatasetLocal(d,{syncSystem:true});await applyWorkspace({quiet:true});toast(tr("selected_for_calculation"));
}
async function handleWorkspaceIdentityChange(event){
  const d=datasetById(val("wsDataset"));
  state.opticalResult=null;
  renderSelectedDatasetCharts(d);
  scheduleInitialPotential();
  await applyWorkspace({quiet:true});
  syncWorkspaceFields();renderCurrentDatasetState();updateElasticContext();
  if(["wsProjectile","wsTarget"].includes(event?.target?.id))await refreshParticipantGeometry();
  else updateGeometryReadout();schedulePotentialPreview();
}
async function refreshParticipantGeometry(){
  const pairs=[["wsProjectile","projectileRadiusR0"],["wsTarget","targetRadiusR0"]];
  await Promise.all(pairs.map(async([source,input])=>{
    const notation=val(source);
    try{
      const card=await api(`/nuclides/${encodeURIComponent(notation)}`);
      const a=Number(card?.nucleus?.a),radius=Number(card?.derived?.radius_fm_estimate);
      if(val(source)===notation&&Number.isFinite(a)&&a>0&&Number.isFinite(radius))setOpticalField(input,radius/Math.cbrt(a));
    }catch{}
  }));
  updateGeometryReadout();schedulePotentialPreview();
}
async function useExperimentSearchSystem(){
  $("wsProjectile").value=val("expProjectile").trim();$("wsTarget").value=val("expTarget").trim();const energy=Number(val("expEnergy"));if(Number.isFinite(energy)&&energy>0)setOpticalField("wsEnergy",energy);setCurrentDatasetLocal(null);scheduleInitialPotential();await refreshParticipantGeometry();await applyWorkspace();
}
function applySampleProfile(profile, select=true){
  clearInitialPotential();
  const ws=profile.workspace||{}, p=profile.optical_parameters||{};
  const calculator=p.external_calculator?"external:"+p.external_calculator.calculator_id:null;
  if(calculator&&!calculatorProfiles.has(calculator)){
    throw new Error(alphaText("Калькулятор не зарегистрирован","Calculator is not registered"));
  }
  $("wsProjectile").value=ws.projectile||"He-3";$("wsTarget").value=ws.target||"C-14";setOpticalField("wsEnergy",ws.energy_mev||72);if($("wsEnergyFrame"))$("wsEnergyFrame").value=ws.energy_frame||p.energy_frame||"lab";
  const map={realForm:"real_form",imagForm:"imaginary_form",solverMode:"solver_mode",fitEngine:"fit_engine",legacyFitSteps:"legacy_fit_steps",legacyFitAccuracy:"legacy_fit_accuracy",v0:"v0",r0:"r0",a0:"a",surfaceV0:"surface_v0",surfaceW0:"surface_w0",surfaceRealR0:"surface_real_r0",surfaceRealA:"surface_real_a",surfaceImagR0:"surface_imag_r0",surfaceImagA:"surface_imag_a",w0:"w0",imagR0:"imag_r0",imagA:"imag_a",projectileRadiusR0:"projectile_radius_r0",targetRadiusR0:"target_radius_r0",coulombR0:"coulomb_r0",projectileSpin:"projectile_spin",soV0:"spin_orbit_v0",soW0:"spin_orbit_w0",soR0:"spin_orbit_real_r0",soA:"spin_orbit_real_a",rmax:"rmax",radialStep:"radial_step",lcut:"lcut",lmax:"lmax",angleMin:"output_angle_min_deg",angleMax:"output_angle_max_deg",angleStep:"output_angle_step_deg",fitSteps:"fit_max_nfev",fitStop:"fit_relative_tolerance",fitDrift:"fit_max_relative_change"};
  Object.entries(map).forEach(([id,key])=>{if(p[key]!==undefined&&$(id))setOpticalField(id,id==="solverMode"?manualSolverMode(p[key]):p[key])});
  if(p.coulomb_r0===undefined&&(p.projectile_coulomb_r0!==undefined||p.target_coulomb_r0!==undefined)){
    const ap=massNumber(ws.projectile||val("wsProjectile")),at=massNumber(ws.target||val("wsTarget"));const cp=Number(p.projectile_coulomb_r0??p.target_coulomb_r0),ct=Number(p.target_coulomb_r0??p.projectile_coulomb_r0);if(Number.isFinite(ap)&&Number.isFinite(at)&&Number.isFinite(cp)&&Number.isFinite(ct))setOpticalField("coulombR0",(cp*Math.cbrt(ap)+ct*Math.cbrt(at))/(Math.cbrt(ap)+Math.cbrt(at)));
  }
  if(calculator)$("solverMode").value=calculator;
  renderCalculatorFields(p.external_calculator);
  syncWorkspaceFields();updateComponentStates();updateGeometryReadout();if(select&&ws.dataset_frame_id)$("wsDataset").value=ws.dataset_frame_id;renderCurrentDatasetState();applyAutoAngularWindow();schedulePotentialPreview();
}
async function loadSample(){try{const data=await api("/sample/load",{method:"POST",body:"{}"});await refreshDatasetSelector();applySampleProfile(data.profile,true);setCurrentDatasetLocal(data.dataset,{syncSystem:true,initialPotential:false});renderExperiment(data.dataset);await applyWorkspace({quiet:true});toast(tr("sample_loaded"));}catch(e){toast(e.message)}}


function saveWorkspaceFile(){
  const snapshot={
    format:"nrv-workspace-v2.5.11",saved_at:new Date().toISOString(),workspace:workspace(),
    optical_parameters:opticalPayload(false),selected_dataset_id:val("wsDataset")||null,
    execution_trace:state.trace||[],workflow_id:state.workflowId||null,workflow_state:state.workflow||null,workflow_summary:state.workflow?.final_choice||null
  };
  const blob=new Blob([JSON.stringify(snapshot,null,2)],{type:"application/json"});
  const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=`nrv-workspace-${Date.now()}.json`;a.click();URL.revokeObjectURL(a.href);toast(tr("workspace_saved"));
}
function openWorkspaceFile(){$("workspaceFile").value="";$("workspaceFile").click();}
async function loadWorkspaceFile(event){
  try{
    const file=event.target.files?.[0];if(!file)return;const snapshot=JSON.parse(await file.text());
    if(!snapshot||typeof snapshot!=="object"||!snapshot.workspace||!snapshot.optical_parameters)throw new Error(tr("invalid_workspace"));
    applySampleProfile({workspace:snapshot.workspace,optical_parameters:snapshot.optical_parameters},false);
    await refreshDatasetSelector();
    if(snapshot.selected_dataset_id){const selected=datasetById(snapshot.selected_dataset_id);if(selected)setCurrentDatasetLocal(selected,{syncSystem:true,initialPotential:false});else setCurrentDatasetLocal(null);}
    state.trace=Array.isArray(snapshot.execution_trace)?snapshot.execution_trace:[];state.workflow=snapshot.workflow_state||null;state.workflowId=snapshot.workflow_id||snapshot.workflow_state?.workflow_id||null;updateWorkflowStatus(state.workflow||{workflow_id:state.workflowId,status:state.workflowId?"paused":""});renderTrace();await applyWorkspace();
    updateScientificFitAvailability();
    toast(tr("workspace_opened")+(snapshot.optical_parameters.solver_mode==="fast"?" · "+tr("workspace_fast_solver_replaced"):""));
  }catch(e){toast(e.message||tr("invalid_workspace"));}
}

async function loadPresentationCases(){
  const select=$("presentationCase");
  if(select.options.length>1)return;
  try{
    const {items}=await api("/presentation/cases");
    select.replaceChildren(new Option(tr("choose_case"),""),...(items||[]).map(item=>new Option(item.label||item.id,item.id)));
  }catch(error){$("presentationCaseStatus").textContent=error.message;}
}
async function loadPresentationCase(){
  const id=val("presentationCase");if(!id)return toast(tr("choose_case"));
  try{
    const data=await api(`/presentation/cases/${encodeURIComponent(id)}?save=true`,{method:"POST",body:"{}"}),d=data.frame,audit=data.resolution||{};
    if(!d)throw new Error("Presentation case is empty");
    state.datasets=[d,...state.datasets.filter(x=>String(x.id)!==String(d.id))];
    setCurrentDatasetLocal(d,{syncSystem:true,renderCharts:true});
    await refreshDatasetSelector();
    setCurrentDatasetLocal(d,{syncSystem:true,renderCharts:true});
    await applyWorkspace({quiet:true});
    renderExperimentList([d]);selectExperiment(0);
    const points=Number(audit.points_count??(d.points||[]).length),actual=Number(audit.actual_energy_mev??d.energy_mev),requested=Number(audit.requested_energy_mev),source=audit.source_id||d.source_id||d.source||"reference";
    $("presentationCaseStatus").textContent=audit.used_fallback
      ?alphaText(`Встроенный демонстрационный набор · ${points}`,`Built-in demonstration dataset · ${points}`)
      :`${source} · ${fmt(actual)} MeV · ${points} ${tr("points")}`;
    if(audit.used_fallback){
      toast(state.lang==="ru"?`Реальный набор не найден: оставлен встроенный fallback (${points} точек).`:`No real dataset was found; the built-in fallback remains (${points} points).`);
    }else{
      const shift=Number.isFinite(requested)&&Number.isFinite(actual)&&Math.abs(requested-actual)>1e-6?(state.lang==="ru"?` вместо заявленных ${fmt(requested)} МэВ`:` instead of the requested ${fmt(requested)} MeV`):"";
      toast(state.lang==="ru"?`Загружен реальный набор ${source}: ${points} точек при ${fmt(actual)} МэВ${shift}.`:`Loaded real dataset ${source}: ${points} points at ${fmt(actual)} MeV${shift}.`);
    }
  }catch(e){toast(e.message)}
}


function renderObjectSummary(o){return `<pre>${esc(JSON.stringify(o,null,2))}</pre>`;}

async function searchExperiments(){
  $("experimentList").textContent=tr("searching_exfor");
  const energyText=val("expEnergy").trim();
  const q=new URLSearchParams({projectile:val("expProjectile"),target:val("expTarget"),channel:"elastic",max_datasets:energyText?"18":"30"});
  if(energyText&&Number(energyText)>0)q.set("energy_mev",energyText);
  try{const data=await api(`/exfor/search?${q}`);const items=(data.dataset_frames||[]).sort(compareDatasetQuality);renderExperimentList(items);if(items.length)selectExperiment(0);else $("experimentList").innerHTML=`<div class="empty">${esc(tr("no_angular_distributions"))}</div>`;}catch(e){$("experimentList").innerHTML=`<div class="notice">${esc(e.message)}</div>`;toast(e.message)}
}
async function loadLocalExperiments(){try{const q=new URLSearchParams({projectile:val("expProjectile"),target:val("expTarget"),reaction_type:"elastic",status:"active",limit:"500"});const data=await api(`/datasets/catalog?${q}`);renderExperimentList(data.items||[]);if((data.items||[]).length)selectExperiment(0);}catch(e){toast(e.message)}}
async function uploadExperimentCsv(event){
  const input=event?.target||$("experimentCsvFile"),file=input?.files?.[0];if(!file)return;
  const form=new FormData();form.append("file",file);form.append("projectile",val("expProjectile")||val("wsProjectile")||"");form.append("target",val("expTarget")||val("wsTarget")||"");
  const energy=Number(val("expEnergy")||val("wsEnergy"));if(Number.isFinite(energy)&&energy>0)form.append("energy_mev",String(energy));
  form.append("energy_frame",val("wsEnergyFrame")||"lab");form.append("angle_frame",val("expAngleFrame")||"cm");form.append("value_frame",val("expValueFrame")||val("expAngleFrame")||"cm");form.append("use_llm","true");form.append("save","true");toast(tr("importing_csv"));
  try{
    const data=await api("/datasets/import-table",{method:"POST",body:form}),d=data.record||data.dataset_frame;if(!d)throw new Error(tr("csv_import_failed"));
    const projectile=particleText(d.projectile),target=particleText(d.target),beam=Number(d.energy_mev);
    if(projectile){$("expProjectile").value=projectile;$("wsProjectile").value=projectile;}if(target){$("expTarget").value=target;$("wsTarget").value=target;}if(Number.isFinite(beam)&&beam>0){$("expEnergy").value=beam;setOpticalField("wsEnergy",beam);}if(d.energy_frame)$("wsEnergyFrame").value=d.energy_frame;
    const existing=(state.experimentMatches||[]).filter(item=>String(item.id)!==String(d.id));renderExperimentList([d,...existing]);selectExperiment(0);
    await refreshDatasetSelector();setCurrentDatasetLocal(d,{syncSystem:true});await applyWorkspace({quiet:true});toast(tr("csv_imported"));
  }catch(e){toast(e.message||tr("csv_import_failed"));}finally{if(input)input.value="";}
}
function reportedUncertainty(raw){
  if(typeof raw!=="number"&&(typeof raw!=="string"||!raw.trim()))return NaN;
  const value=Math.abs(Number(raw));
  return Number.isFinite(value)&&value>0?value:NaN;
}
function pointUncertainty(point){
  const value=Math.abs(Number(point?.value??point?.data));
  const canonicalKind=String(point?.uncertainty_kind||"").toLowerCase(),sourceMode=String(point?.uncertainty_source_mode||point?.uncertainty_unit||point?.error_unit||"").toLowerCase();
  const directKeys=["uncertainty","error","sigma","data_error","data_err","err_total","err_tot","err_t","total_error","total_uncertainty","ddata","dy","stddev"];
  for(const key of directKeys){const direct=reportedUncertainty(point?.[key]);if(!Number.isFinite(direct))continue;if(canonicalKind==="absolute")return Math.abs(direct);if(sourceMode.includes("percent")||sourceMode.includes("per-cent")||sourceMode.includes("pct")||sourceMode.includes("%"))return Number.isFinite(value)?value*Math.abs(direct)/100:NaN;if(sourceMode.includes("relative")||sourceMode.includes("fraction")||sourceMode.includes("no-dim"))return Number.isFinite(value)?value*Math.abs(direct):NaN;return Math.abs(direct);}
  const components=["uncertainty_stat","uncertainty_sys","error_stat","error_sys","err_stat","err_sys"].map(key=>reportedUncertainty(point?.[key])).filter(Number.isFinite);
  const plusMinus=[reportedUncertainty(point?.err_plus),reportedUncertainty(point?.err_minus)].filter(Number.isFinite);if(plusMinus.length)components.push(Math.max(...plusMinus));
  for(const key of ["uncertainty_percent","error_percent","err_percent","err_pct","data_err_percent"]){const percent=reportedUncertainty(point?.[key]);if(Number.isFinite(percent)&&Number.isFinite(value))components.push(value*Math.abs(percent)/100);}
  for(const key of ["uncertainty_relative","error_relative","relative_error"]){const relative=reportedUncertainty(point?.[key]);if(Number.isFinite(relative)&&Number.isFinite(value))components.push(value*Math.abs(relative));}
  if(!components.length)return NaN;if(components.length===1)return components[0];return Math.sqrt(components.reduce((sum,x)=>sum+x*x,0));
}
function pointUncertaintyPercent(point){
  const direct=reportedUncertainty(point?.uncertainty_percent??point?.error_percent);if(Number.isFinite(direct))return direct;
  const value=Math.abs(Number(point?.value??point?.data)),absolute=pointUncertainty(point);return Number.isFinite(value)&&value>0&&Number.isFinite(absolute)?100*Math.abs(absolute)/value:NaN;
}
function datasetSourceUrl(d){const meta=d?.metadata||{},prov=d?.provenance||{};const url=d?.source_url||meta.source_url||prov.source_url||"";return /^https:\/\/nds\.iaea\.org\/exfor(?:\/|$)/i.test(String(url))?String(url):"";}

function compareDatasetQuality(a,b){
  const qa=datasetQuality(a),qb=datasetQuality(b);if(qb.score!==qa.score)return qb.score-qa.score;
  const ua=(a.points||[]).filter(p=>Number.isFinite(pointUncertainty(p))).length/Math.max(1,(a.points||[]).length);
  const ub=(b.points||[]).filter(p=>Number.isFinite(pointUncertainty(p))).length/Math.max(1,(b.points||[]).length);
  if(ub!==ua)return ub-ua;return (b.points||[]).length-(a.points||[]).length;
}
function formatExforSubentry(value){const compact=String(value??"").toUpperCase().replace(/[^A-Z0-9]/g,"");const match=compact.match(/^([A-Z0-9]*?)(\d{3})([A-Z]+)?$/);return match&&match[1]?[match[1],match[2],match[3]].filter(Boolean).join("."):String(value??"");}
function experimentDisplayId(d){const meta=d?.metadata||{};return meta.dataset_id_display||meta.exfor_entry_display||formatExforSubentry(meta.exfor_entry||meta.entry||d?.source_id||d?.id);}

function renderExperimentList(items){
  state.experimentMatches=[...(items||[])].sort(compareDatasetQuality);items=state.experimentMatches;$("experimentCount").textContent=items.length;
  $("experimentList").innerHTML=items.map((d,i)=>{const q=datasetQuality(d),authors=datasetAuthors(d),displayId=experimentDisplayId(d),sourceUrl=datasetSourceUrl(d),points=d.points||[],reported=points.filter(p=>Number.isFinite(pointUncertainty(p))).length,coverage=reported?`${Math.round(reported/Math.max(1,points.length)*100)}%`:"—";return `<div class="selection-item" data-index="${i}" onclick="selectExperiment(${i})"><div class="selection-title-row"><b>${esc(d.title||displayId||d.id)}</b>${sourceUrl?`<a class="source-link compact" href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">EXFOR ↗</a>`:""}</div><small>${displayId?`${esc(displayId)} · `:""}${esc(datasetSystem(d))} · ${esc(d.energy_mev??"?")} MeV · ${points.length} ${esc(tr("points"))}</small><small>${esc(observableDisplay(d))} · ${esc(authors.join(", ")||d.source||d.provenance?.source||"")}</small><small><span class="pill">Q ${q.score}/100</span> · σ ${coverage}</small></div>`}).join("")||`<div class="empty">${esc(tr("no_datasets"))}</div>`;
}
function selectExperiment(index){const d=state.experimentMatches[index];if(!d)return;state.currentExperiment=d;document.querySelectorAll("#experimentList .selection-item").forEach((el,i)=>el.classList.toggle("active",i===index));renderExperiment(d);}
async function selectCurrentExperiment(openCalculator=false){
  const d=state.currentExperiment;if(!d)return toast(tr("select_dataset"));
  const buttons=[$("useExperimentBtn"),$("useExperimentOpenBtn")].filter(Boolean);buttons.forEach(button=>button.disabled=true);
  try{
    // Activate immediately so the graph and fields never depend on a later
    // catalog refresh or an additional manual click.
    setCurrentDatasetLocal(d,{syncSystem:true,renderCharts:true});
    let saved=d;
    const alreadySaved=state.datasets.some(item=>String(item.id)===String(d.id));
    if(!alreadySaved){
      try{const response=await api("/kb/datasets",{method:"POST",body:JSON.stringify({frame:d,source:d.provenance?.source||d.source||"selected_experiment"})});saved=response.record||d;}
      catch(error){console.warn("Dataset persistence failed after local activation",error);}
    }
    state.datasets=[saved,...state.datasets.filter(item=>String(item.id)!==String(saved.id))];
    setCurrentDatasetLocal(saved,{syncSystem:true,renderCharts:true});
    try{await applyWorkspace({quiet:true});}catch(error){console.warn("Workspace synchronization failed",error);}
    // Refresh only after the active item exists locally; preserve selection.
    try{await refreshDatasetSelector();setCurrentDatasetLocal(saved,{syncSystem:true,renderCharts:true});}catch(error){console.warn("Dataset catalog refresh failed",error);}
    toast(tr("dataset_selected"));
    if(openCalculator){showPage("optical");requestAnimationFrame(()=>renderSelectedDatasetCharts(saved));}
  }catch(e){toast(e.message||String(e));}
  finally{buttons.forEach(button=>button.disabled=false);}
}


const FIT_PARAMS=[
  ["v0","fit_v0"],["r0","fit_r0"],["a","fit_a"],
  ["surface_v0","fit_surface_v0"],["surface_real_r0","fit_surface_real_r0"],["surface_real_a","fit_surface_real_a"],
  ["w0","fit_w0"],["imag_r0","fit_imag_r0"],["imag_a","fit_imag_a"],
  ["surface_w0","fit_surface_w0"],["surface_imag_r0","fit_surface_imag_r0"],["surface_imag_a","fit_surface_imag_a"],
  ["spin_orbit_v0","fit_so_v0"],["spin_orbit_w0","fit_so_w0"],["spin_orbit_real_r0","fit_so_r0"],["spin_orbit_real_a","fit_so_a"],
  ["coulomb_r0","fit_coulomb"]
];
function renderFitChecks(selected=["v0","r0"]){const keep=new Set(selected);$("fitChecks").innerHTML=FIT_PARAMS.map(([k,n])=>`<label><input type="checkbox" value="${k}" onchange="fitCheckChanged(this)" ${keep.has(k)?"checked":""}><span>${esc(tr(n))}</span></label>`).join("");updateFitCount();}
function selectedFitParams(){return [...document.querySelectorAll("#fitChecks input:checked")].map(x=>x.value)}
function fitCheckChanged(el){const selected=selectedFitParams();if(selected.length>5){el.checked=false;toast(tr("max_five"));}updateFitCount();}
function updateFitCount(){$("fitCount").textContent=`${selectedFitParams().length} / 5`;}
const POTENTIAL_FORM_IDS=[
  "realForm","imagForm","v0","r0","a0","surfaceV0","surfaceRealR0","surfaceRealA",
  "w0","imagR0","imagA","surfaceW0","surfaceImagR0","surfaceImagA",
  "projectileRadiusR0","targetRadiusR0","coulombR0","projectileSpin","soV0","soW0","soR0","soA",
  "rmax","radialStep"
];
const STARTING_POTENTIAL_FIELDS=POTENTIAL_FORM_IDS.filter(id=>!["rmax","radialStep","projectileRadiusR0","targetRadiusR0"].includes(id));

function renderInitialPotential(){
  const target=$("opticalStartingPotential");
  if(!target)return;
  const current=state.initialPotential?.key===initialPotentialQuery().toString()?state.initialPotential:null;
  const name=current?.name;
  target.textContent=name ? alphaText("Начальный потенциал","Starting potential")+" · "+name
    : current?.unmatched ? alphaText("Для этой реакции нет подходящего глобального потенциала.","No global potential matches this reaction.") : "";
}
function clearInitialPotential(){
  state.initialPotentialRequest?.controller.abort();
  state.initialPotentialRequest=null;
  state.initialPotential=null;
  renderInitialPotential();
}
function initialPotentialQuery(){
  return new URLSearchParams({projectile:val("wsProjectile").trim(),target:val("wsTarget").trim(),
    energy_mev:String(num("wsEnergy")),energy_frame:val("wsEnergyFrame"),source_mode:val("sourceMode")});
}
function scheduleInitialPotential(){
  const query=initialPotentialQuery(),key=query.toString(),previous=state.initialPotential;
  if(selectedCalculator()||val("sourceMode")==="manual"){
    clearInitialPotential();
    return;
  }
  if(previous?.key===key||state.initialPotentialRequest?.key===key||state.manualPotentialKey===key)return;
  state.manualPotentialKey=null;
  state.initialPotentialRequest?.controller.abort();
  state.initialPotentialRequest=null;
  renderInitialPotential();
  if(!query.get("projectile")||!query.get("target")||!(num("wsEnergy")>0))return;
  const controller=new AbortController();
  const readFields=()=>STARTING_POTENTIAL_FIELDS.map(id=>[id,val(id)]);
  const snapshot=JSON.stringify(readFields()),prior=previous?.fallback||readFields();
  const request={key,controller};
  state.initialPotentialRequest=request;
  request.promise=api(`/global-omp/initial?${query}`,{signal:controller.signal,timeoutMs:8000}).then(result=>{
    if(controller.signal.aborted||initialPotentialQuery().toString()!==key||
      selectedCalculator()||snapshot!==JSON.stringify(readFields()))return;
    if(result.payload){
      applyOpticalPayloadToCalculator(result.payload,{initial:true});
      state.initialPotential={key,name:result.candidate.name,fallback:prior};
    }else{
      if(previous?.fallback){
        for(const [id,value] of prior)setOpticalField(id,value);
        updateComponentStates();updateGeometryReadout();schedulePotentialPreview(0);
      }
      state.initialPotential={key,unmatched:true};
    }
    renderInitialPotential();
  }).catch(()=>{}).finally(()=>{
    if(state.initialPotentialRequest===request)state.initialPotentialRequest=null;
  });
}
function bindFormState(){
  POTENTIAL_FORM_IDS.forEach(id=>{
    const element=$(id);if(!element)return;
    const handler=()=>{
      if(STARTING_POTENTIAL_FIELDS.includes(id)){
        clearInitialPotential();
        state.manualPotentialKey=initialPotentialQuery().toString();
      }
      state.potentialChartMode="preview";
      updateComponentStates();
      updateGeometryReadout();
      schedulePotentialPreview();
    };
    element.addEventListener("input",handler);element.addEventListener("change",handler);
  });
}
function potentialPreviewPayload(){
  const payload=opticalPayload(false);
  payload.experimental_points=null;payload.dataset_frame_id=null;payload.experimental_observable=null;payload.fit=false;payload.fit_parameters=[];
  return payload;
}
function schedulePotentialPreview(delay=220){
  $("optical")?.dispatchEvent(new Event("optical-parameters-updated"));
  clearTimeout(potentialPreviewTimer);
  if(selectedCalculator()){
    state.potentialPreviewSequence++;
    state.potentialPreviewController?.abort();
    return;
  }
  potentialPreviewTimer=setTimeout(()=>refreshPotentialPreview(),delay);
}
async function refreshPotentialPreview(){
  const sequence=++state.potentialPreviewSequence;
  if(state.potentialPreviewController)state.potentialPreviewController.abort();
  const controller=new AbortController();state.potentialPreviewController=controller;
  try{
    const data=await api("/optical/potential-preview",{method:"POST",body:JSON.stringify(potentialPreviewPayload()),signal:controller.signal});
    if(sequence!==state.potentialPreviewSequence||state.potentialChartMode!=="preview")return;
    drawPotentialPreview("opticalPotentialChart",data.potential);
    $("fitBadge").classList.add("hidden");
  }catch(error){
    if(error?.name==="AbortError")return;
    if($("opticalPotentialChart"))$("opticalPotentialChart").title=`${tr("preview_failed")}: ${error.message}`;
  }finally{if(state.potentialPreviewController===controller)state.potentialPreviewController=null;}
}
function updateComponentStates(){const rf=val("realForm"),imf=val("imagForm");const states={stateRealVolume:rf!=="surface"&&Math.abs(num("v0"))>1e-12,stateRealSurface:rf!=="volume"&&Math.abs(num("surfaceV0"))>1e-12,stateImagVolume:imf!=="surface"&&Math.abs(num("w0"))>1e-12,stateImagSurface:imf!=="volume"&&Math.abs(num("surfaceW0"))>1e-12,stateSpinOrbit:Math.max(Math.abs(num("soV0")),Math.abs(num("soW0")))>1e-12};Object.entries(states).forEach(([id,on])=>{if(!$(id))return;$(id).textContent=on?tr("active"):tr("off");$(id).className=on?"component-on":"component-off";});}
function massNumber(value){const text=particleText(value);const m=text.match(/(?:^|[^0-9])(\d{1,3})(?:[^0-9]|$)/);return m?Number(m[1]):null;}
function updateGeometryReadout(){
  const ap=massNumber(val("wsProjectile")),at=massNumber(val("wsTarget"));
  const pr=Number.isFinite(ap)?num("projectileRadiusR0")*Math.cbrt(ap):NaN;
  const tradius=Number.isFinite(at)?num("targetRadiusR0")*Math.cbrt(at):NaN;
  if($("projectileRadiusR"))$("projectileRadiusR").value=nrvNumberValue(pr).replace(".",",")||"—";
  if($("targetRadiusR"))$("targetRadiusR").value=nrvNumberValue(tradius).replace(".",",")||"—";
}
function safeFilename(value){return String(value||"nrv-chart").trim().replace(/[^a-zA-Z0-9а-яА-ЯёЁ._-]+/g,"-").replace(/^-+|-+$/g,"")||"nrv-chart";}
function chartTitle(id){
  if(id==="chartModalContent")return $("chartModalTitle")?.textContent||"NRV chart";
  const chart=$(id),panel=chart?.closest("article,.panel,.omp-detail-column,.modal-card");
  return panel?.querySelector("h2,h3")?.textContent||chart?.dataset?.exportTitle||id||"NRV chart";
}
function registerChartExport(id,{columns=[],rows=[],title=null}={}){
  if(!id)return;chartExports.set(id,{columns,rows,title:title||chartTitle(id)});
}
function hideChartContextMenu(){const menu=$("chartContextMenu");if(menu)menu.classList.add("hidden");}
function showChartContextMenu(event,id){
  const menu=$("chartContextMenu");if(!menu)return;state.activeChartExportId=id;menu.classList.remove("hidden");
  const width=menu.offsetWidth||230,height=menu.offsetHeight||120;
  menu.style.left=`${Math.max(6,Math.min(event.clientX,window.innerWidth-width-6))}px`;
  menu.style.top=`${Math.max(6,Math.min(event.clientY,window.innerHeight-height-6))}px`;
}
function downloadBlob(blob,filename){
  const url=URL.createObjectURL(blob),link=document.createElement("a");link.href=url;link.download=filename;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function exportActiveChartSvg(id=state.activeChartExportId){
 const svg=$(id)?.querySelector('svg');hideChartContextMenu();if(!svg)return;
 const copy=svg.cloneNode(true);copy.setAttribute('xmlns','http://www.w3.org/2000/svg');
 downloadBlob(new Blob([new XMLSerializer().serializeToString(copy)],{type:'image/svg+xml;charset=utf-8'}),safeFilename(chartTitle(id))+'.svg');
}
function exportActiveChartPng(id=state.activeChartExportId){
  const root=$(id),svg=root?.querySelector("svg");hideChartContextMenu();if(!svg)return;
  const clone=svg.cloneNode(true);clone.setAttribute("xmlns","http://www.w3.org/2000/svg");
  const box=svg.viewBox?.baseVal;const width=Math.max(640,Math.round(box?.width||root.clientWidth||640)),height=Math.max(400,Math.round(box?.height||root.clientHeight||400));
  const source=new XMLSerializer().serializeToString(clone);const image=new Image();
  const filename=safeFilename(chartExports.get(id)?.title||chartTitle(id))+".png";
  image.onload=()=>{const scale=2,canvas=document.createElement("canvas");canvas.width=width*scale;canvas.height=height*scale;const ctx=canvas.getContext("2d");ctx.scale(scale,scale);ctx.fillStyle="#ffffff";ctx.fillRect(0,0,width,height);ctx.drawImage(image,0,0,width,height);canvas.toBlob(blob=>{if(blob)downloadBlob(blob,filename);},"image/png");URL.revokeObjectURL(image.src);};
  image.onerror=()=>{URL.revokeObjectURL(image.src);toast(tr("no_chart_data"));};
  image.src=URL.createObjectURL(new Blob([source],{type:"image/svg+xml;charset=utf-8"}));
}
function encodeTableCell(value,delimiter){const text=value===null||value===undefined?"":String(value);return delimiter===","?`"${text.replace(/"/g,'""')}"`:text.replace(/[\t\r\n]+/g," ");}
function exportChartTable(id,format="csv",filename=null){
  const data=chartExports.get(id);if(!data?.columns?.length)return false;
  const delimiter=format==="tsv"?"\t":",";const lines=[data.columns.map(x=>encodeTableCell(x,delimiter)).join(delimiter),...(data.rows||[]).map(row=>row.map(x=>encodeTableCell(x,delimiter)).join(delimiter))];
  const mime=format==="tsv"?"text/tab-separated-values;charset=utf-8":"text/csv;charset=utf-8";downloadBlob(new Blob(["\ufeff"+lines.join("\r\n")],{type:mime}),`${safeFilename(filename||data.title||chartTitle(id))}.${format}`);return true;
}
function exportActiveChartTable(format="csv"){
  const id=state.activeChartExportId;hideChartContextMenu();exportChartTable(id,format);
}
function downloadCrossSectionData(id){
  const reaction=[val("wsProjectile"),val("wsTarget"),Number.isFinite(num("wsEnergy"))?`${fmt(num("wsEnergy"))}MeV`:""].filter(Boolean).join("_");
  if(!exportChartTable(id,"csv",`NRV_${reaction||"reaction"}_experimental_and_calculated`))toast(tr("no_chart_data"));
}
function bindChartExpansion(){
  document.querySelectorAll(".chart").forEach(chart=>{
    if(chart.id==="chartModalContent"||chart.id==="opticalDiagnosticChart"||chart.dataset.zoomBound)return;chart.dataset.zoomBound="1";chart.title=`${tr("chart_click_hint")}. ${tr("chart_right_click_hint")}`;
    chart.addEventListener("click",()=>{if(!chart.innerHTML.trim())return;const panel=chart.closest("article,.panel,.omp-detail-column");const heading=chartTitle(chart.id);const modalChart=$("chartModalContent");$("chartModalTitle").textContent=heading;modalChart.dataset.exportTitle=heading;modalChart.className=`chart enlarged${chart.classList.contains("potential-chart")?" potential-chart":""}`;modalChart.innerHTML="";$("chartModal").classList.remove("hidden");requestAnimationFrame(()=>{const renderer=chartRenderers.get(chart.id);if(renderer)renderer("chartModalContent");else{modalChart.innerHTML=chart.innerHTML;const original=chartExports.get(chart.id);if(original)registerChartExport("chartModalContent",{...original,title:heading});}});});
    chart.addEventListener("contextmenu",event=>{event.preventDefault();event.stopPropagation();showChartContextMenu(event,chart.id);});
  });
  const modalChart=$("chartModalContent");if(modalChart&&!modalChart.dataset.contextBound){modalChart.dataset.contextBound="1";modalChart.addEventListener("contextmenu",event=>{event.preventDefault();event.stopPropagation();showChartContextMenu(event,"chartModalContent");});}
  if(!document.body.dataset.chartMenuBound){document.body.dataset.chartMenuBound="1";document.addEventListener("click",event=>{if(!event.target.closest("#chartContextMenu"))hideChartContextMenu();});window.addEventListener("resize",hideChartContextMenu);window.addEventListener("wheel",hideChartContextMenu,{passive:true});window.addEventListener("touchmove",hideChartContextMenu,{passive:true});}
  if(!document.body.dataset.escapeBound){document.body.dataset.escapeBound="1";document.addEventListener("keydown",event=>{if(event.key==="Escape"){hideChartContextMenu();document.querySelectorAll(".modal:not(.hidden)").forEach(modal=>modal.classList.add("hidden"));}});}
}

function selectedDatasetForCalculation(){
  const id=val("wsDataset");if(!id)return null;const d=datasetById(id);if(!d||!datasetCompatibleWithWorkspace(d))return null;return d;
}

function datasetAngleExtent(dataset){
  const values=(dataset?.points||[]).map(point=>Number(point.angle_deg??point.angle)).filter(Number.isFinite);
  return values.length?[Math.min(...values),Math.max(...values)]:null;
}
function applyAutoAngularWindow({quiet=true}={}){
  if(!$("autoIntegrationGrid")?.checked)return null;const dataset=selectedDatasetForCalculation(),extent=datasetAngleExtent(dataset);if(!extent)return null;
  const lo=Math.max(0,extent[0]-AUTO_ANGLE_PADDING_DEG),hi=Math.min(180,extent[1]+AUTO_ANGLE_PADDING_DEG);
  setOpticalField("angleMin",lo);setOpticalField("angleMax",hi);
  if(!quiet)toast(`${tr("auto_angle_padding")}: ${fmt(lo)}–${fmt(hi)}°`);return {lo,hi};
}
function selectedAngleWindow(){
  let lo=Number($("angleMin")?.value),hi=Number($("angleMax")?.value),step=Number($("angleStep")?.value);
  if(!Number.isFinite(lo))lo=0;if(!Number.isFinite(hi))hi=180;if(!Number.isFinite(step)||step<=0)step=1;
  lo=Math.max(0,Math.min(180,lo));hi=Math.max(0,Math.min(180,hi));if(lo>hi)[lo,hi]=[hi,lo];
  if(num("angleMin")!==lo)setOpticalField("angleMin",lo);if(num("angleMax")!==hi)setOpticalField("angleMax",hi);if(num("angleStep")!==step)setOpticalField("angleStep",step);
  return {lo,hi,step};
}
function comparisonPointErrors(points,angles){
  if(points?.length!==angles.length||!points.every((p,i)=>Math.abs(p.angle_deg-angles[i])<=1e-8))return [];
  return points.map(point=>point.reported_uncertainty);
}
function opticalSeriesForDisplay(result){
  const series=result?.series||{},xs=(series.angles_deg||[]).map(Number),experimentalXs=(series.experimental_angles_deg||series.angles_deg||[]).map(Number),card=result?.data_card||{},input=result?.input||{};
  let range=card.output_angle_range_deg||[input.output_angle_min_deg,input.output_angle_max_deg];
  let lo=Number(range?.[0]??-Infinity),hi=Number(range?.[1]??Infinity);if(!Number.isFinite(lo))lo=-Infinity;if(!Number.isFinite(hi))hi=Infinity;if(lo>hi)[lo,hi]=[hi,lo];
  const theoryKeep=xs.map((x,index)=>({x,index})).filter(item=>Number.isFinite(item.x)&&item.x>=lo-1e-9&&item.x<=hi+1e-9);
  const experimentKeep=experimentalXs.map((x,index)=>({x,index})).filter(item=>Number.isFinite(item.x)&&item.x>=lo-1e-9&&item.x<=hi+1e-9);
  const pickTheory=values=>{if(!Array.isArray(values))return values;return theoryKeep.map(item=>values[item.index]);};
  const pickExperiment=values=>{if(!Array.isArray(values))return values;return experimentKeep.map(item=>values[item.index]);};
  const exactErrors=comparisonPointErrors(card.comparison_points,experimentalXs);
  const errors=exactErrors.length?exactErrors:series.experimental_uncertainty;
  return {...series,angles_deg:theoryKeep.map(item=>item.x),experimental_angles_deg:experimentKeep.map(item=>item.x),experimental:pickExperiment(series.experimental),experimental_uncertainty:pickExperiment(errors),calculated_before:pickTheory(series.calculated_before),calculated_after:pickTheory(series.calculated_after)};
}

function fittingPreferences(){
  return {fit_engine:val("fitEngine"),legacy_fit_steps:num("legacyFitSteps"),legacy_fit_accuracy:num("legacyFitAccuracy")};
}
function fittingEngineName(engine){return engine==="nrv_legacy"?"NRV Legacy":"NRV-AI";}
function opticalPayload(fit=false){
  const calculator=selectedCalculator();
  if(calculator)return calculatorPayload(calculator,fit);
  if($("autoIntegrationGrid")?.checked)applyAutoAngularWindow();
  const ds=selectedDatasetForCalculation(),angleWindow=selectedAngleWindow();
  return {
    projectile:val("wsProjectile"),target:val("wsTarget"),energy_mev:num("wsEnergy"),energy_frame:val("wsEnergyFrame"),
    potential_mode:"woods_saxon",real_form:val("realForm"),imaginary_form:val("imagForm"),
    v0:num("v0"),r0:num("r0"),a:num("a0"),surface_v0:num("surfaceV0"),surface_real_r0:num("surfaceRealR0"),surface_real_a:num("surfaceRealA"),
    w0:num("w0"),imag_r0:num("imagR0"),imag_a:num("imagA"),surface_w0:num("surfaceW0"),surface_imag_r0:num("surfaceImagR0"),surface_imag_a:num("surfaceImagA"),
    projectile_radius_r0:num("projectileRadiusR0"),target_radius_r0:num("targetRadiusR0"),coulomb_r0:num("coulombR0"),
    projectile_spin:val("projectileSpin")===""?null:Number(val("projectileSpin")),spin_orbit_v0:num("soV0"),spin_orbit_w0:num("soW0"),spin_orbit_real_r0:num("soR0"),spin_orbit_real_a:num("soA"),spin_orbit_mode:"j_split",
    solver_mode:manualSolverMode(val("solverMode")),lcut:num("lcut"),lmax:num("lmax"),rmax:num("rmax"),radial_step:num("radialStep"),auto_integration_grid:Boolean($("autoIntegrationGrid")?.checked),auto_angle_padding_deg:AUTO_ANGLE_PADDING_DEG,
    output_angle_min_deg:angleWindow.lo,output_angle_max_deg:angleWindow.hi,output_angle_step_deg:angleWindow.step,
    fit_angle_min_deg:angleWindow.lo,fit_angle_max_deg:angleWindow.hi,
    experimental_points:ds?.points||null,experimental_angle_frame:ds?.angle_frame||"cm",experimental_value_frame:ds?.value_frame||null,dataset_frame_id:ds?.id||null,experimental_observable:ds?.observable||null,fit,
    ...fittingPreferences(),
    experimental_energy_mev:ds?.energy_mev??null,experimental_energy_frame:ds?.energy_frame||null,
    fit_parameters:selectedFitParams(),fit_max_nfev:Math.min(50,num("fitSteps")),fit_relative_tolerance:num("fitStop"),fit_max_relative_change:Math.max(0,num("fitDrift")),fit_parameter_limit:5,
    fit_limit_parameter_drift:Boolean($("fitLimitDrift")?.checked),
    fit_enforce_physical_bounds:Boolean($("fitPhysicalBounds")?.checked),fit_protocol:"auto"
  };
}

async function applyIntegrationDefaults(){try{const q=new URLSearchParams({projectile:val("wsProjectile"),target:val("wsTarget"),energy_mev:String(num("wsEnergy")),energy_frame:val("wsEnergyFrame")});const d=await api(`/optical/integration-defaults?${q}`);setOpticalField("angleMin",d.initial_angle_deg);setOpticalField("angleMax",d.maximum_angle_deg);setOpticalField("angleStep",d.angle_step_deg);setOpticalField("lcut",d.lcut);setOpticalField("lmax",d.lmax);setOpticalField("rmax",d.rmax_fm);setOpticalField("radialStep",d.radial_step_fm);if($("autoIntegrationGrid"))$("autoIntegrationGrid").checked=true;applyAutoAngularWindow();setOpticalField("fitSteps",d.fit_max_steps);setOpticalField("fitStop",d.fit_stop_relative);schedulePotentialPreview();toast(`${tr("defaults_applied")}: Ecm=${fmt(d.energy_cm_mev)} MeV, k=${fmt(d.k_fm_minus_1)} fm⁻¹`);}catch(e){toast(e.message)}}
async function runManualCalculationJob(payload){
  if(state.activeOpticalJob)throw new Error(tr('workflow_running'));
  const submitted=await api('/jobs',{method:'POST',body:JSON.stringify({kind:'optical_calculation',payload})});
  state.activeOpticalJob=submitted.id;
  const deadline=Date.now()+15*60*1000;
  try{
    while(Date.now()<deadline){
      await new Promise(resolve=>setTimeout(resolve,400));
      const job=await api(`/jobs/${encodeURIComponent(submitted.id)}?summary=true`);
      if(job.status==='completed')return (await api(`/jobs/${encodeURIComponent(submitted.id)}`)).result;
      if(job.status==='failed'||job.status==='cancelled')throw new Error(job.error||job.message||job.status);
    }
    await cancelOpticalJob();throw new Error('Calculation timed out.');
  }finally{if(state.activeOpticalJob===submitted.id)state.activeOpticalJob=null;}
}
async function runOptical(fit){
  if(state.opticalSubmitting||state.managedAgentSubmitting||state.activeOpticalJob)return;
  state.opticalSubmitting=true;
  updateScientificFitAvailability();
  const summary=$("opticalSummary"),stage=fit?"fit":"baseline";
  let snapshot,revision;
  try{
    while(state.initialPotentialRequest)await state.initialPotentialRequest.promise;
    const payload=opticalPayload(fit), external=Boolean(payload.external_calculator);
    const previous=state.opticalResult?.input;
    if(external&&!payload.dataset_frame_id&&previous?.external_calculator?.calculator_id===payload.external_calculator.calculator_id
      &&["projectile","target","energy_mev","energy_frame"].every(key=>previous[key]===payload[key])){
      payload.dataset_frame_id=previous.dataset_frame_id;
    }
    revision=state.opticalInputRevision||0;
    snapshot=opticalInputSnapshot();
    if(fit&&!external&&!payload.dataset_frame_id){
      summary.textContent=tr("no_fit_data");
      toast(tr("no_fit_data"));
      updateAgentProgress({status:"idle"});
      return;
    }
    updateAgentProgress({status:"running",current_stage:stage});
    summary.textContent=tr("calculating");
    const result=await runManualCalculationJob(payload);
    if(revision!==(state.opticalInputRevision||0)||snapshot!==opticalInputSnapshot()){
      updateAgentProgress({status:"idle"});
      return;
    }
    state.opticalResult=result;
    renderOpticalResult(result);
    state.trace=[...(state.trace||[]),{
      id:fit?"manual_fit":"manual_baseline",title:tr(fit?"manual_fit":"manual_baseline"),status:"done",
      decision:fit?result.fit?.quality_decision?.reason||result.fit?.message:tr("calculated_current"),
      inputs:result.input,output_summary:{quality_before:result.quality_before,quality_after:result.quality_after,fit:result.fit},
      alternatives:[],editable_fields:external?[]:[tr("potential_parameters"),tr("fit_parameters_label")]
    }];
    renderTrace();
    updateAgentProgress({status:"complete"});
  }catch(error){
    if(snapshot&&(revision!==(state.opticalInputRevision||0)||snapshot!==opticalInputSnapshot())){
      updateAgentProgress({status:"idle"});
      return;
    }
    const cancelled=/cancel/i.test(error.message);
    updateAgentProgress({status:cancelled?"cancelled":"failed",current_stage:stage});
    if(cancelled)summary.textContent=tr("workflow_stopped");
    else reportOpticalFailure(error);
  }finally{
    state.opticalSubmitting=false;
    updateScientificFitAvailability();
  }
}
function autofitTrialKey(trial){return `${trial.trial_kind||"trial"}:${trial.candidate_id||"?"}:${trial.stage?.id||trial.stage?.name||"baseline"}`;}
function upsertAutofitTrial(trial){
  if(!trial)return;
  const key=autofitTrialKey(trial),index=state.autofitTrials.findIndex(x=>autofitTrialKey(x)===key);
  if(index>=0)state.autofitTrials[index]=trial;else state.autofitTrials.push(trial);
}
function consumeOpticalJobPreview(preview,job){
  if(!preview)return;const trial=preview.trial?{...preview.trial,trial_kind:preview.trial_kind}:null;if(trial){upsertAutofitTrial(trial);if(!$("autofitModal").classList.contains("hidden")){renderAutofitTrialList();selectAutofitTrial(state.autofitTrials.length-1)}}
  updateAgentProgress({status:job?.status==='failed'?'failed':'running',current_stage:preview.stage||preview.current_stage||job?.stage,progress:Number(job?.progress??preview.progress??0),execution_trace:preview.execution_trace||job?.result_preview?.execution_trace||[]});
  const progress=Number(job?.progress??preview.progress??0);$("opticalSummary").innerHTML=`<b>${esc(tr("workflow_running"))} · ${fmt(progress)}%</b><p>${esc(localizedText(preview.message||job?.message||""))}</p><div class="toolbar tight"><button class="small" onclick="cancelOpticalJob()">${esc(tr("cancel_run"))}</button></div>`;
}
async function cancelOpticalJob(id=state.activeOpticalJob){if(!id)return;state.cancelledOpticalJob=id;try{await api(`/jobs/${encodeURIComponent(id)}/cancel`,{method:"POST",body:"{}"});toast(tr("workflow_stopped"));}catch(e){toast(e.message)}}
function opticalInputSnapshot(){
  return JSON.stringify([...document.querySelectorAll('#optical input:not([type="file"]),#optical select')]
    .filter(el=>!el.id.startsWith("calculator-option-")||el.dataset.explicit==="true")
    .map(el=>[el.id,el.type==="checkbox"?el.checked:el.value]));
}
async function runOMPWorkflow(autoFit=true){
  if(state.opticalSubmitting||state.managedAgentSubmitting||state.activeOpticalJob)return toast(tr("workflow_running"));
  state.opticalSubmitting=true;
  updateScientificFitAvailability();
  const revision=state.opticalInputRevision||0;
  let snapshot=opticalInputSnapshot();
  const stale=()=>revision!==(state.opticalInputRevision||0)||snapshot!==opticalInputSnapshot();
  let jobId=null;
  const discardStale=async()=>{
    const changed=stale(),cancelled=jobId&&state.cancelledOpticalJob===jobId;
    if(!changed&&!cancelled)return false;
    if(changed&&state.activeOpticalJob===jobId)await cancelOpticalJob();
    updateAgentProgress({status:'cancelled'});
    $('opticalSummary').textContent=changed?(state.lang==='ru'?'Входные данные изменены. Результат подбора не применён.':'Inputs changed. OMP selection result was not applied.'):tr('workflow_stopped');
    return true;
  };
  try{
    updateAgentProgress({status:"running",current_stage:"experiment",progress:1});
    while(state.initialPotentialRequest)await state.initialPotentialRequest.promise;
    const p=opticalPayload(false),selected=selectedFitParams();
    snapshot=opticalInputSnapshot();
    const payload={projectile:p.projectile,target:p.target,energy_mev:p.energy_mev,energy_frame:p.energy_frame,dataset_id:val("wsDataset")||null,source_mode:p.external_calculator?"auto":val("sourceMode"),solver_mode:p.solver_mode,...fittingPreferences(),external_calculator:p.external_calculator,candidate_limit:8,auto_fit:Boolean(autoFit),fit_parameter_sets:selected.length?[selected]:null,fit_max_steps:Math.min(50,num("fitSteps")),fit_stop_relative:num("fitStop"),max_parameter_change:Math.max(0,num("fitDrift")),limit_parameter_drift:Boolean($("fitLimitDrift")?.checked),enforce_physical_bounds:Boolean($("fitPhysicalBounds")?.checked),agent_parameter_control:Boolean($("agentParameterControl")?.checked),manual_parameters:p,locale:state.lang,save_state:true,trace_level:"full"};
    state.autofitTrials=[];state.selectedAutofitTrial=null;
    if(p.external_calculator){
      const ready=state.calculatorReadiness||await api("/optical/calculators/readiness",{
        method:"POST",body:JSON.stringify(calculatorTask(selectedCalculator()))});
      if(await discardStale())return;
      if(!ready.compare||autoFit&&!ready.fit)throw new Error((autoFit?ready.fit_reason:ready.compare_reason)||ready.compare_reason);
      payload.external_calculator.profile_revision=ready.revision;
      state.opticalResult=null;
      renderSelectedDatasetCharts(datasetById(val("wsDataset")));
    }
    $("opticalSummary").innerHTML=`<b>${esc(tr("comparing_omp"))}</b>${p.dataset_frame_id||p.external_calculator?"":`<div class="notice">${esc(tr("auto_dataset_selection"))}</div>`}`;
    const submitted=await api("/jobs",{method:"POST",body:JSON.stringify({kind:"optical_workflow",title:`OMP ${p.projectile} + ${p.target}`,payload})});
    jobId=submitted.id;state.activeOpticalJob=jobId;let lastPreview="";
    const deadline=Date.now()+15*60*1000;
    while(state.activeOpticalJob===jobId){
      if(await discardStale())return;
      if(Date.now()>=deadline){await cancelOpticalJob();throw new Error(state.lang==='ru'?'Время расчёта истекло.':'Calculation timed out.');}
      await new Promise(resolve=>setTimeout(resolve,650));const job=await api(`/jobs/${encodeURIComponent(submitted.id)}?summary=true`);const encoded=JSON.stringify(job.result_preview||{});
      if(await discardStale())return;
      if(encoded!==lastPreview){lastPreview=encoded;consumeOpticalJobPreview(job.result_preview,job)}
      if(job.status==="completed"){
        const workflow=(await api(`/jobs/${encodeURIComponent(jobId)}`)).result;
        if(await discardStale())return;
        if(!['complete','completed'].includes(workflow?.status)||!workflow.final_calculation||!workflow.final_parameters)throw new Error(workflow?.error||workflow?.message||(state.lang==='ru'?'Подбор не вернул итоговый расчёт.':'OMP selection did not return a final calculation.'));
        consumeWorkflow(workflow);
        const dataset=workflow.dataset||workflow.artifacts?.experiment?.dataset;
        const fitStage=workflow.execution_trace?.find(stage=>stage.id==='fit');
        if(!p.external_calculator&&!dataset)$('opticalSummary').insertAdjacentHTML('beforeend',`<p class="notice">${esc(state.lang==='ru'?'Совместимые экспериментальные данные не найдены. Выбор OMP выполнен без оценки по χ²; фитирование не выполнялось.':'No compatible experimental data found. OMP selection has no χ² assessment; no fitting was performed.')}</p>`);
        else if(!p.external_calculator&&autoFit&&!workflow.accepted_fit)$('opticalSummary').insertAdjacentHTML('beforeend',`<p class="notice">${esc(localizedText(fitStage?.decision||(state.lang==='ru'?'Принятая подгонка отсутствует; сохранён исходный OMP.':'No fit was accepted; the baseline OMP was retained.')))}</p>`);
        await applyWorkspace({quiet:true});break;
      }
      if(job.status==="failed")throw new Error(job.error||job.message);
      if(job.status==="cancelled"){updateAgentProgress({status:'cancelled'});$("opticalSummary").innerHTML=`<div class="notice">${esc(tr("workflow_stopped"))}</div>`;break}
    }
  }catch(e){updateAgentProgress({status:'failed'});reportOpticalFailure(e);}
  finally{
    if(state.activeOpticalJob===jobId)state.activeOpticalJob=null;
    state.opticalSubmitting=false;
    const pending=state.pendingCalculatorFields;
    state.pendingCalculatorFields=null;
    if(pending&&selectedCalculator()?.id===pending.selection)renderCalculatorFields(pending.saved);
    updateScientificFitAvailability();
  }
}
function opticalObservableLabel(observable){
  if(observable==="ratio_to_mott")return "dσ/dσM";
  if(observable==="ratio_to_rutherford")return "dσ/dσR";
  if(observable==="unknown_dimensionless")return "dσ (ratio)";
  return "dσ/dΩ, mb/sr";
}
function physicalDecisionHtml(decision,omp,{full=false}={}){
  if(!decision)return "";
  const reasons={
    wins_final_comparison:["Улучшение согласия с данными подтверждено на общей расчётной сетке.","Improved agreement with the measurements was confirmed on a common computational grid."],
    baseline_not_verified:["Исходный расчёт требует численной или физической проверки","Baseline requires numerical or physical review"],
    no_fit_beats_baseline:["Ни один прошедший проверку фит не улучшил исходную кривую","No verified fit improved on the baseline"],
    no_eligible_local_fit:["Нет попыток, прошедших локальные проверки","No attempt passed the local checks"],
    no_compatible_dataset:["Нет совместимого набора","No compatible dataset"],
    fit_not_requested:["Подгонка отключена","Fitting is disabled"],
    all_fit_attempts_failed:["Попытки завершились ошибкой","Fit attempts failed"],
    verification_incomplete_or_unstable:["Контроль не завершён или результат чувствителен к сетке либо весам","Verification is incomplete or sensitive to grids or weights"],
    common_refinement_unavailable:["Уточнение общей сетки недоступно","Common-grid refinement is unavailable"],
  };
  const explanations={
    insufficient_data:["Данных для физической интерпретации недостаточно","Insufficient data for physical attribution"],
    possible:["Физическая интерпретация остаётся гипотезой","Physical attribution remains tentative"],
    not_separable:["Не удалось разделить вклады","Contributions could not be separated"],
    confirmed_probe:["Подтверждено пробным расчётом при фиксированных остальных параметрах","Confirmed by a probe with other parameters fixed"],
  };
  const label=(dict,key)=>dict[key]?alphaText(...dict[key]):"";
  const row=(ru,en,value)=>value?"<div><dt>"+esc(alphaText(ru,en))+"</dt><dd>"+esc(value)+"</dd></div>":"";
  const status=fitOutcomeStatus({decision});
  const explanation=decision.explanation;
  const physicalReason=(explanation?.status==="confirmed_probe"?fitProbeEvidenceText(explanation.confirmed?.map(({parameter})=>parameter)):"")
    ||label(explanations,explanation?.status)
    ||(decision.status==="fit_skipped"?"":alphaText("Физическая интерпретация изменения параметров не установлена",
      "The physical basis for the parameter changes was not established"));
  const ompText=[omp?.source?.name||decision.baseline_id,ompSelectionReason(omp?.reason,omp?.usable,decision.baseline_quality?.available)].filter(Boolean).join(". ");
  const decisionText=[status,label(reasons,decision.reason)].filter(Boolean).join(". ");
  const context=decision.context||decision.measurement;
  const energy=context?.energy_mev==null?"":context.energy_mev+" "+(context.energy_frame==="per_nucleon"?alphaText("МэВ/нуклон","MeV/nucleon"):alphaText("МэВ","MeV"))
    +(context.energy_frame&&context.energy_frame!=="per_nucleon"?" "+context.energy_frame.toUpperCase():"");
  const size=decision.comparison_points?.length;
  const sections=full?'<dl class="fit-decision-details">'
    +row("Обоснование выбора ОМП","Basis for OMP selection",ompText)
    +row("Обоснование варьирования параметров","Basis for parameter variation",physicalReason)
    +row("Решение по результатам подгонки","Fit decision",decisionText)+"</dl>":"";
  const counts=[energy,size==null?"":size+" "+alphaText("точек","points"),
    decision.fallback_points>0?decision.fallback_points+" "+alphaText("с весом 8%","with 8% fallback"):"",
    decision.native_calls==null?"":decision.native_calls+" "+alphaText("вызовов OpticMod","OpticMod calls"),
    decision.elapsed_seconds==null?"":opticalNumber(decision.elapsed_seconds)+" "+alphaText("с","s")].filter(Boolean);
  const requested=decision.requested;
  const requestEnergy=requested?.energy_mev==null?"":requested.energy_mev+" "+(requested.energy_frame==="per_nucleon"
    ?alphaText("МэВ/нуклон","MeV/nucleon"):alphaText("МэВ","MeV")+" "+String(requested.energy_frame||"").toUpperCase());
  const prediction=decision.requested_baseline&&full
    ?`<details><summary>${esc(decision.prediction?alphaText("Прогноз на запрошенной энергии","Prediction at the requested energy")
        :alphaText("Исходный расчёт на запрошенной энергии","Baseline at the requested energy"))}, ${esc(requestEnergy)}</summary>
      <div class="chart" id="physicalFitPredictionChart"></div></details>`:"";
  const evidence=full?`<details><summary>${esc(alphaText("Протокол, альтернативы и пробы","Protocol, alternatives and probes"))}</summary>
      ${physicalOmpAlternativesHtml(omp)}${physicalProbeDetailsHtml(decision)}
      <details><summary>${esc(alphaText("Полные данные протокола","Full protocol data"))}</summary><pre>${esc(JSON.stringify({omp,decision},null,2))}</pre></details></details>`
    :"";
  const metrics=counts.length?"<small>"+esc(counts.join(", "))+"</small>":"";
  const content=full?sections+metrics+prediction+evidence:
    '<button type="button" onclick="openPhysicalFitProtocol()">'+esc(alphaText("Открыть протокол","Open protocol"))+'</button>'+metrics;
  return '<section class="physical-fit-decision'+(full?'':' fit-protocol-link')+'">'+content+"</section>";
}
function physicalOmpAlternativesHtml(omp){
  if(!omp?.alternatives?.length)return "";
  const comparison={
    close:["Близкие кривые","Close curves"],limited_close:["Близки при ограниченных данных","Close with limited data"],
    distinct:["Различимые кривые","Distinct curves"],limited_distinct:["Различаются при ограниченных данных","Distinct with limited data"],
    incomparable:["Сравнение недоступно","Comparison unavailable"],
  };
  const rows=omp.alternatives.map(item=>{
    const status=item.same_effective_input?alphaText("Тот же расчётный вход","Same calculation input")
      :comparison[item.comparison?.classification]?alphaText(...comparison[item.comparison.classification]):"—";
    const scope=item.scope?.applicability_match==="declared_range"?alphaText("В заявленной области","In declared scope")
      :item.scope?.applicability_match?alphaText("Требуется проверка области","Scope needs review"):"—";
    return `<tr><td>${esc(item.source?.name||item.candidate_id)}</td><td>${esc(status)}</td><td>${esc(scope)}</td>
      <td>${esc(opticalNumber(item.angle_bands?.forward?.chi2_per_point))}</td><td>${esc(opticalNumber(item.angle_bands?.backward?.chi2_per_point))}</td></tr>`;
  }).join("");
  return `<div class="physical-fit-table"><table><thead><tr>
    <th>${esc(alphaText("Альтернативный ОМП","Alternative OMP"))}</th><th>${esc(alphaText("Сравнение","Comparison"))}</th>
    <th>${esc(alphaText("Применимость","Applicability"))}</th><th>χ²/N, ${esc(alphaText("передние","forward"))}</th><th>χ²/N, ${esc(alphaText("задние","backward"))}</th>
    </tr></thead><tbody>${rows}</tbody></table></div>`;
}
function openPhysicalFitProtocol(){
  const result=state.opticalResult;
  if(!result?.physical_fit_decision)return;
  let dialog=$("physicalFitDialog");
  if(!dialog){
    dialog=document.createElement("dialog");
    dialog.id="physicalFitDialog";
    dialog.className="physical-fit-dialog";
    dialog.setAttribute("aria-labelledby","physicalFitTitle");
    document.body.append(dialog);
  }
  const close=alphaText("Закрыть","Close");
  dialog.innerHTML=`<div class="panel-head"><h2 id="physicalFitTitle">${esc(alphaText("Протокол подгонки","Fit protocol"))}</h2>
    <form method="dialog"><button autofocus>${esc(close)}</button></form></div>`
    +physicalDecisionHtml(result.physical_fit_decision,result.physical_omp_decision,{full:true});
  dialog.showModal();
  bindPhysicalFitProbeChart(result.physical_fit_decision);
}
function physicalProbeDetailsHtml(decision){
  const feature=decision.explanation?.features?.[0];
  if(!feature)return "";
  const probes=(decision.explanation.probes||[]).filter(probe=>probe.status==="calculated");
  const rows=probes.map(probe=>"<tr><td>"+esc(probe.parameter)+"</td><td>"+esc(probe.kind==="revert"?alphaText("Возврат","Revert"):probe.kind==="positive"?"+":"−")
    +"</td><td>"+esc(opticalNumber(probe.effective)+" "+probe.unit)+"</td><td>"+esc(opticalNumber(probe.metrics.minimum_offset_deg))
    +"</td><td>"+esc(opticalNumber(probe.metrics.log_contrast))+"</td></tr>").join("");
  return '<div class="chart" id="physicalFitProbeChart"></div><p>'+esc(alphaText("Интервал измеренной структуры","Measured structure interval"))+", "+esc(feature.angle_interval_deg.join("–"))+"°</p>"
    +(rows?"<table><thead><tr><th>"+esc(alphaText("Параметр","Parameter"))+"</th><th>"+esc(alphaText("Проба","Probe"))
      +"</th><th>"+esc(alphaText("Значение","Value"))+"</th><th>"+esc(alphaText("Сдвиг, °","Shift, °"))
      +"</th><th>"+esc(alphaText("Лог. контраст","Log contrast"))+"</th></tr></thead><tbody>"+rows+"</tbody></table>":"");
}
function bindPhysicalFitProbeChart(decision){
  const predictionChart=$("physicalFitPredictionChart");
  if(predictionChart){
    const card=predictionChart.closest("details");
    const before=decision.requested_baseline,after=decision.prediction?.series;
    card.addEventListener("toggle",()=>{
      if(!card.open||predictionChart.querySelector("svg"))return;
      drawCrossSection(predictionChart.id,before.angles_deg,[],[],before.calculated_before,after?.calculated_before||[],{
        yLabel:opticalObservableLabel(before.observable),beforeLabel:alphaText("Исходный ОМП","Baseline"),
        afterLabel:alphaText("Прогноз","Prediction"),
      });
    });
  }
  const chart=$("physicalFitProbeChart");
  const curves=decision?.explanation?.curves;
  if(!chart||!curves)return;
  const details=chart.closest("details");
  const probe=decision.explanation.probes?.find(item=>item.kind==="revert"&&item.status==="calculated");
  const draw=()=>{
    if(!details.open||chart.querySelector("svg"))return;
    const values=probe?.curve_at_experiment||curves.baseline;
    const errors=curves.experimental_uncertainty||comparisonPointErrors(decision.comparison_points,curves.angles_deg);
    drawCrossSection(chart.id,curves.angles_deg,curves.experiment,errors,values,curves.fit,{
      yLabel:decision.context?.units,
      beforeLabel:probe?alphaText("Возврат ","Revert ")+probe.parameter:alphaText("Исходный ОМП","Baseline"),
    });
  };
  details.addEventListener("toggle",draw);
  draw();
}
function renderExternalTrials(workflow){
  $("externalTrialDetails")?.remove();
  const baseline=workflow.artifacts?.baseline?.selected?.calculation?.external_result?.input?.options||{};
  const final=workflow.final_calculation?.external_result?.input?.options||{};
  const changed=Object.entries(final).filter(([name,value])=>Object.hasOwn(baseline,name)&&baseline[name]!==value);
  if(changed.length){
    const list=document.createElement("dl");
    list.className="external-parameter-changes";
    for(const [name,value] of changed){
      const label=document.createElement("dt"),data=document.createElement("dd");
      label.textContent=name;
      data.textContent=`${typeof baseline[name]==="number"?fmt(baseline[name]):baseline[name]} → ${typeof value==="number"?fmt(value):value}`;
      list.append(label,data);
    }
    $("opticalSummary").append(list);
  }
  const details=document.createElement("details");
  details.id="externalTrialDetails";
  const title=document.createElement("summary");
  title.textContent=alphaText("Стартовые расчёты и пробы","Starting curves and trials");
  details.append(title);
  const showCurve=series=>{
    const modal=$("chartModal");
    $("chartModalTitle").textContent=alphaText("Кривая кандидата","Candidate curve");
    const canvas=$("chartModalContent");
    canvas.className="chart enlarged";
    modal.classList.remove("hidden");
    requestAnimationFrame(()=>drawCrossSection("chartModalContent",series.angles,[],[],[],series.calculated,
      {externalCurve:true,xLabel:series.angle_label,yLabel:series.value_label,afterLabel:tr("calculator_result")}));
  };
  const make=(key,value)=>{
    const row=document.createElement("li");
    row.append(key+", "+value);
    return row;
  };
  const candidates=document.createElement("ul");
  for(const item of workflow.screening||[]){
    const row=make(item.candidate?.name||item.candidate_id,item.error||item.comparison_error||
      (item.quality?.available?`χ² ${opticalNumber(item.quality.chi2)}`:alphaText("кривая рассчитана","curve evaluated")));
    if(item.calculation){
      const button=document.createElement("button");
      button.type="button";
      button.className="small";
      button.textContent=alphaText("Кривая","Curve");
      button.onclick=()=>showCurve(item.calculation.series);
      row.append(" ",button);
    }
    candidates.append(row);
  }
  for(const item of workflow.artifacts?.global_omp?.exclusions||[]){
    candidates.append(make(item.id||item.source,item.reason));
  }
  for(const trial of workflow.fit_trials||[]){
    const row=make(trial.candidate_id,trial.error||trial.comparison?.reason||"");
    if(trial.calculation){
      const button=document.createElement("button");
      button.type="button";
      button.className="small";
      button.textContent=alphaText("Кривая фита","Fit curve");
      button.onclick=()=>showCurve(trial.calculation.series);
      row.append(" ",button);
    }
    candidates.append(row);
  }
  details.append(candidates);
  const journal=document.createElement("details");
  const journalTitle=document.createElement("summary");
  journalTitle.textContent=alphaText("Журнал внешних вызовов","External call journal");
  journal.append(journalTitle);
  const rows=document.createElement("ol");
  for(const probe of workflow.external_probes||[]){
    const row=document.createElement("li"), entry=document.createElement("details");
    const heading=document.createElement("summary");
    heading.textContent=[probe.stage,probe.candidate_id,probe.status,
      Number.isFinite(probe.chi2)?`χ² ${opticalNumber(probe.chi2)}`:null].filter(Boolean).join(" / ");
    entry.append(heading);
    if(probe.reason){
      const reason=document.createElement("p");
      reason.textContent=probe.reason;
      entry.append(reason);
    }
    const values=Object.entries(probe.options||{});
    if(values.length){
      const table=document.createElement("table"), body=document.createElement("tbody");
      for(const [name,value] of values){
        const tr=document.createElement("tr"), key=document.createElement("th");
        key.scope="row";
        key.textContent=name;
        tr.append(key);
        for(const text of [value,probe.sources?.[name]||"—"]){
          const cell=document.createElement("td");
          cell.textContent=text;
          tr.append(cell);
        }
        body.append(tr);
      }
      table.append(body);
      entry.append(table);
    }
    if(probe.artifacts?.input){
      const link=document.createElement("a");
      link.href=probe.artifacts.input;
      link.textContent=alphaText("Вход программы","Native input");
      entry.append(link);
    }
    if(probe.artifacts?.stderr){
      const link=document.createElement("a");
      link.href=probe.artifacts.stderr;
      link.textContent=alphaText("Диагностика программы","Program diagnostics");
      entry.append(" ",link);
    }
    row.append(entry);
    rows.append(row);
  }
  journal.append(rows);
  details.append(journal);
  const audit=workflow.artifacts?.baseline?.comparison_audit;
  if(audit){
    const points=document.createElement("details"), title=document.createElement("summary");
    title.textContent=alphaText(`Точки сравнения (${audit.point_ids.length})`,`Comparison points (${audit.point_ids.length})`);
    const entries=document.createElement("ul");
    for(const id of audit.point_ids)entries.append(make(id,audit.uncertainty[id]));
    for(const {id,reason} of audit.excluded)entries.append(make(id,reason));
    points.append(title,entries);
    details.append(points);
  }
  $("opticalSummary").append(details);
}

function renderCalculatorResult(result){
  const {external_result:curve,series,external_analysis:analysis}=result;
  const labels=[series.angle_label,series.value_label];
  const before=analysis?.fit_applied?series.calculated_before||[]:[];
  const drawTheory=()=>drawCrossSection("opticalCrossChart",series.angles,series.experimental||[],series.experimental_uncertainty||[],
    before,series.calculated,{
      xLabel:labels[0],yLabel:labels[1],afterLabel:tr(analysis?.fit_applied?"after_fit":"calculator_result"),
      externalCurve:true,angleUnit:series.angle_unit||curve.angle.unit,
      beforeAngles:before.length?series.before_angles:undefined,experimentalAngles:series.experimental_angles
    });
  drawTheory();
  const quality=result.quality_after||result.quality_before;
  $("opticalSummary").textContent=curve.label;
  if(result.experimental_warning){
    const reference=result.experimental_reference||datasetById(result.input.dataset_frame_id);
    const status=document.createElement("div");
    status.className="calculator-experiment";
    const label=document.createElement("span");
    label.textContent=reference?alphaText(`Серия ${datasetSystem(reference)} несовместима с расчётом ${datasetSystem(result.input)}.`,
      `The ${datasetSystem(reference)} dataset is incompatible with the ${datasetSystem(result.input)} calculation.`):
      alphaText("Выбранная серия несовместима с расчётом.","The selected dataset is incompatible with the calculation.");
    label.title=result.experimental_warning;
    status.append(label);
    if(reference?.points?.length){
      const toggle=document.createElement("button");
      toggle.type="button";
      toggle.className="small";
      toggle.id="externalPlotToggle";
      toggle.title=result.experimental_warning;
      let showingDataset=true;
      const draw=()=>{
        toggle.textContent=showingDataset?alphaText("Показать расчёт","Show calculation"):
          alphaText("Показать эксперимент","Show experiment");
        if(showingDataset)drawExperimentOnly("opticalCrossChart",reference);
        else drawTheory();
      };
      toggle.onclick=()=>{showingDataset=!showingDataset;draw();};
      draw();
      ($("opticalCrossChart").closest(".es-chart-card")?.querySelector(".panel-head .toolbar")||status).append(toggle);
    }
    $("opticalSummary").append(status);
  }
  if(analysis){
    if(analysis.reason!==result.experimental_warning){
      const note=document.createElement("p");
      note.textContent=localizedText(analysis.reason);
      $("opticalSummary").append(note);
    }
    if(quality?.available){
      const metric=document.createElement("span");
      const final=opticalNumber(quality.chi2);
      metric.textContent=`χ² ${analysis.fit_applied?`${opticalNumber(result.quality_before?.chi2)} → `:""}${final}`;
      $("opticalSummary").append(metric);
      if(quality.normalization){
        const normalization=document.createElement("p");
        normalization.textContent=`${alphaText("Нормировка EXFOR","EXFOR normalization")} ×${fmt(quality.normalization.scale)}`;
        $("opticalSummary").append(normalization);
      }
    }
  }
  $("chiBadge").textContent=quality?.available?"χ²/N "+opticalNumber(quality.chi2_per_point):"χ² —";
  $("fitBadge").classList.add("hidden");
  window.syncOpticalDiagnostics?.();
  renderSolverComparison(null);
  $("parameterComparison")?.replaceChildren();
  $("legacyResultTable")?.replaceChildren();
  const header=labels.map(label=>`<th scope="col">${esc(label)}</th>`).join("");
  const rows=series.angles.map((angle,index)=>`<tr><td>${esc(angle)}</td><td>${esc(series.calculated[index])}</td></tr>`).join("");
  const options=Object.entries(curve.input.options).map(([name,value])=>`<tr><th scope="row">${esc(name)}</th><td>${esc(value)}</td></tr>`).join("");
  const extra=(curve.additional_tables||[]).map(table=>{
    const heading=table.columns.map(col=>`<th scope="col">${esc(col.label)} (${esc(col.unit)})</th>`).join("");
    const body=table.rows.map(row=>`<tr>${row.map(value=>`<td>${esc(value)}</td>`).join("")}</tr>`).join("");
    return `<details><summary>${esc(table.label)}</summary><div class="table-scroll">
      <table><thead><tr>${heading}</tr></thead><tbody>${body}</tbody></table></div></details>`;
  }).join("");
  state.resultDetailHtml=(analysis&&options?`<table><tbody>${options}</tbody></table>`:"")+
    `<div class="table-scroll"><table><thead><tr>${header}</tr></thead><tbody>${rows}</tbody></table></div>`+extra;
}

function renderOpticalResult(r){
  $("externalPlotToggle")?.remove();
  state.potentialChartMode="result";clearTimeout(potentialPreviewTimer);state.potentialPreviewSequence++;if(state.potentialPreviewController){state.potentialPreviewController.abort();state.potentialPreviewController=null;}
  if(r.external_result){renderCalculatorResult(r);return;}
  const s=opticalSeriesForDisplay(r);const yLabel=opticalObservableLabel(s.observable);drawCrossSection("opticalCrossChart",s.angles_deg||[],s.experimental||[],s.experimental_uncertainty||[],s.calculated_before||[],s.calculated_after||[],{yLabel,experimentalAngles:s.experimental_angles_deg||s.angles_deg});
  drawPotential("opticalPotentialChart",r.potential,r.potential_after);
  window.syncOpticalDiagnostics?.();
  const q=r.quality_after||r.quality_before||{};
  $("chiBadge").textContent=Number.isFinite(q.chi2_per_point)?"χ²/N "+opticalNumber(q.chi2_per_point):"χ² —";
  $("fitBadge").classList.add("hidden");
  if($("autoIntegrationGrid")?.checked&&r.input){if(Number.isFinite(Number(r.input.rmax)))setOpticalField("rmax",r.input.rmax);if(Number.isFinite(Number(r.input.radial_step)))setOpticalField("radialStep",r.input.radial_step);if(Number.isFinite(Number(r.input.lmax)))setOpticalField("lmax",r.input.lmax);}
  const dataset=describeOpticalExperiment(r,selectedDatasetForCalculation()||state.hub.opticalRun?.dataset);
  const experiment=experimentDescriptionHtml(dataset);
  const outcome=opticalOutcome(r);
  const resultText=opticalOutcomeHtml(outcome);
  const protocol=physicalDecisionHtml(r.physical_fit_decision,r.physical_omp_decision);
  const overview=(experiment||resultText||protocol)?`<div class="es-result-overview">
    ${resultText||protocol?`<section class="es-fit-description"><h3>${esc(alphaText("Итог расчёта","Calculation outcome"))}</h3>
      ${resultText}${protocol}</section>`:""}
    ${experiment?`<section class="es-experiment-description"><h3>${esc(alphaText("Экспериментальные данные","Experimental data"))}</h3>${experiment}</section>`:""}</div>`:"";
  const reason=r.fit?.quality_decision?.reason||r.fit?.message;
  const warnings=[...(r.curve_diagnostics?.warnings||[]),...(r.curve_diagnostics_after?.warnings||[])];
  const solver=opticalSolverLabel(r);
  const adjustments=(r.integration_adjustments||[]).map(({field,requested,used})=>{
    const digits=field==="rmax"?3:2;
    return `${field}: ${opticalNumber(requested,digits)} → ${opticalNumber(used,digits)}`;
  });
  const outputAngles=r.data_card?.effective_series_angle_range_deg||r.data_card?.output_angle_range_deg;
  const angularRange=outputAngles?.length===2
    ?`θ (CM) ${opticalNumber(outputAngles[0])}–${opticalNumber(outputAngles[1])}°`:"";
  const diagnostics=(solver||q.available||reason||warnings.length)?`<details class="es-result-diagnostics"><summary>${esc(solver||alphaText("Параметры расчёта и проверки","Calculation and checks"))}</summary>
    ${angularRange?`<p>${esc(angularRange)}</p>`:""}${adjustments.length?`<p>${esc(adjustments.join(", "))}</p>`:""}${qualityMetrics(q)}
    ${reason?`<p>${esc(localizedText(reason))}</p>`:""}${driftNoticeHtml(r)}${physicalNoticeHtml(r)}${normalizationNoticeHtml(r)}
    ${warnings.map(w=>`<p>${esc(localizedText(w))}</p>`).join("")}</details>`:"";
  $("opticalSummary").innerHTML=overview+diagnostics;
  renderParameterComparison(r);renderLegacyResultTable(r);updateComponentStates();updateGeometryReadout();renderSolverComparison(r.solver_comparison);
}
function qualityMetrics(q){if(!q?.available)return `<div class="notice">${esc(tr("no_quality"))}</div>`;return [[tr("chi2_point"),q.chi2_per_point],[tr("reduced_chi2"),q.reduced_chi2],[tr("p90_residual"),q.p90_abs_sigma],[tr("worst_residual"),q.max_abs_sigma],[tr("backward_chi2"),q.angle_bands?.backward?.chi2_per_point],[tr("robust_score"),q.robust_score],[tr("acceptable"),q.acceptable?tr("yes"):tr("no")]].map(([k,v])=>`<div class="metric"><b>${typeof v==="number"?opticalNumber(v):esc(v)}</b><span>${esc(k)}</span></div>`).join("");}
function resolvedParameterValue(values,key,fallback=null){
  if(values?.[key]!==undefined&&values?.[key]!==null)return values[key];
  if(fallback&&values?.[fallback]!==undefined&&values?.[fallback]!==null)return values[fallback];
  return null;
}
function opticalParameterMatrixHtml(initial={},fitted={}){
  const merged={...initial,...fitted},realForm=merged.real_form||"superposition",imagForm=merged.imaginary_form||"superposition";
  const rows=[
    {label:tr("real_volume"),v:"v0",r:"r0",a:"a",active:realForm!=="surface"&&Math.abs(Number(merged.v0||0))>1e-12},
    {label:tr("real_surface"),v:"surface_v0",r:"surface_real_r0",rf:"surface_r0",a:"surface_real_a",af:"surface_a",active:realForm!=="volume"&&Math.abs(Number(merged.surface_v0||0))>1e-12},
    {label:tr("imag_volume"),w:"w0",r:"imag_r0",rf:"r0",a:"imag_a",af:"a",active:imagForm!=="surface"&&Math.abs(Number(merged.w0||0))>1e-12},
    {label:tr("imag_surface"),w:"surface_w0",r:"surface_imag_r0",rf:"surface_r0",a:"surface_imag_a",af:"surface_a",active:imagForm!=="volume"&&Math.abs(Number(merged.surface_w0||0))>1e-12},
    {label:tr("spin_orbit"),v:"spin_orbit_v0",w:"spin_orbit_w0",r:"spin_orbit_real_r0",rf:"spin_orbit_r0",a:"spin_orbit_real_a",af:"spin_orbit_a",active:Math.max(Math.abs(Number(merged.spin_orbit_v0||0)),Math.abs(Number(merged.spin_orbit_w0||0)))>1e-12},
    {label:tr("coulomb"),r:"coulomb_r0",active:true},
  ];
  const cell=(key,fallback)=>{if(!key)return '<span class="muted">—</span>';const before=resolvedParameterValue(initial,key,fallback),after=resolvedParameterValue(merged,key,fallback),changed=Object.prototype.hasOwnProperty.call(fitted,key)||(fallback&&Object.prototype.hasOwnProperty.call(fitted,fallback));if(after===null)return '<span class="muted">—</span>';return changed&&String(before)!==String(after)?`<span class="muted">${opticalNumber(before,key.includes("r0")?3:2)}</span> → <b>${opticalNumber(after,key.includes("r0")?3:2)}</b>`:opticalNumber(after,key.includes("r0")?3:2);};
  return `<div class="table-scroll"><table class="parameter-table omp-matrix-table"><thead><tr><th>${esc(tr("component"))}</th><th>V₀, MeV</th><th>W₀, MeV</th><th>${esc(tr("radius_fm"))}</th><th>${esc(tr("diffuseness_fm"))}</th><th>${esc(tr("state"))}</th></tr></thead><tbody>${rows.map(row=>`<tr><th>${esc(row.label)}</th><td>${cell(row.v)}</td><td>${cell(row.w)}</td><td>${cell(row.r,row.rf)}</td><td>${cell(row.a,row.af)}</td><td><span class="${row.active?'component-on':'component-off'}">${esc(row.active?tr("active"):tr("off"))}</span></td></tr>`).join("")}</tbody></table></div>`;
}
function fitNormalizationEnabled(fit={}){
  return Boolean(fit?.normalization_diagnostics?.enabled||(fit?.nuisance_parameters||[]).includes("normalization"));
}
function normalizationNoticeHtml(r){
  const fit=r?.fit||{},norm=fit.normalization_diagnostics||{};
  if(!fitNormalizationEnabled(fit))return "";
  const before=norm.input_scale??r?.metrics?.normalization_before??1,after=norm.fitted_scale??r?.metrics?.normalization_after??before;
  return `<div class="notice fit-scale-notice"><b>${esc(tr("normalization"))}:</b> ${opticalNumber(before)} → ${opticalNumber(after)}${norm.large_scale_correction?`, ${esc(localizedText(norm.interpretation||""))}`:""}</div>`;
}
function resolvedDriftAssessment(value={}){
  return value?.parameter_drift_assessment||value?.fit?.parameter_drift_assessment||value?.autofit_metadata?.parameter_drift_assessment||{};
}
function driftNoticeHtml(value={}){
  const drift=resolvedDriftAssessment(value);if(!drift||!Object.keys(drift).length)return "";
  const severity=String(drift.severity||"normal"),title=tr(`drift_${severity}`),pct=Number(drift.maximum_percent);
  const pctText=Number.isFinite(pct)?`${opticalNumber(pct)}%`:"∞";
  const limitText=drift.limit_enabled?`${tr("drift_limit_enabled")} ≤ ${opticalNumber(Number(drift.limit||0)*100)}%`:tr("drift_limit_disabled");
  return `<div class="notice fit-drift fit-drift-${esc(severity)}"><b>${esc(title)}.</b> ${esc(tr("maximum_change"))}: ${esc(pctText)}. ${esc(limitText)}.${drift.message_ru||drift.message?` ${esc(localizedText({message:drift.message,message_ru:drift.message_ru}))}`:""}</div>`;
}
function resolvedPhysicalAssessment(value={}){
  return value?.physical_assessment||value?.fit?.physical_assessment||value?.autofit_metadata?.physical_assessment||{};
}
function physicalNoticeHtml(value={}){
  const assessment=resolvedPhysicalAssessment(value);if(!assessment||!Object.keys(assessment).length)return "";
  const policy=assessment.policy||value?.physical_policy||value?.fit?.physical_policy||value?.autofit_metadata?.physical_policy||{};
  const errors=(assessment.errors||[]).length,reviews=(assessment.review_items||[]).length,enforced=assessment.enforced!==false;
  const title=assessment.ok!==false?tr("physical_checks_ok"):tr("physical_checks_failed");
  return `<div class="notice physical-check ${assessment.ok===false?"physical-check-failed":"physical-check-ok"}"><b>${esc(title)}.</b> ${esc(tr("physical_protocol"))}: ${esc(policy.id||policy.title||"—")} (${esc(enforced?tr("protocol_enforced"):tr("protocol_advisory"))}). ${esc(tr("physical_review"))}: ${reviews}${errors?`, errors: ${errors}`:""}.</div>`;
}
function agentActionsHtml(actions=[]){
  if(!Array.isArray(actions)||!actions.length)return `<div class="notice">${esc(tr("no_agent_actions"))}</div>`;
  return `<h4>${esc(tr("agent_actions"))}</h4><table class="agent-actions-table"><thead><tr><th>${esc(tr("quantity"))}</th><th>${esc(tr("before_fit"))}</th><th>${esc(tr("after_fit"))}</th><th>${esc(tr("action"))}</th></tr></thead><tbody>${actions.map(action=>`<tr><td><b>${esc(action.parameter||"—")}</b></td><td>${tableDisplayValue(action.before)}</td><td>${tableDisplayValue(action.after??action.requested)}</td><td>${esc(localizedText(action.reason||"—"))}</td></tr>`).join("")}</tbody></table>`;
}
function renderParameterComparison(r){
  const original=r.input||{},fitted=r.fit?.parameters||{};if(!Object.keys(original).length){$("parameterComparison").innerHTML="";return}
  $("parameterComparison").innerHTML=`<h3>${esc(tr("optical_parameters"))}</h3>${opticalParameterMatrixHtml(original,fitted)}${driftNoticeHtml(r)}${physicalNoticeHtml(r)}${normalizationNoticeHtml(r)}`;
}
function renderOmpParameterTable(payload={}){return opticalParameterMatrixHtml(payload,{})}
function tableDisplayValue(value,digits=2){
  if(value===undefined||value===null||value==="")return "—";
  if(typeof value==="boolean")return value?tr("yes"):tr("no");
  if(Array.isArray(value))return value.map(item=>tableDisplayValue(item,digits)).join(", ");
  if(typeof value==="number")return opticalNumber(value,digits);
  return esc(value);
}
function opticalDigitsForLabel(label){return /^(?:r₀|R(?:max| )|rso)|радиус|radius/i.test(label)?3:2;}
function summaryTableHtml(rows){
  return `<div class="table-scroll"><table><tbody>${rows.filter(([,value])=>value!==undefined&&value!==null&&value!=="").map(([label,value,unit])=>`<tr><td>${esc(label)}</td><td>${tableDisplayValue(value,opticalDigitsForLabel(label))}</td><td>${esc(unit||"")}</td></tr>`).join("")}</tbody></table></div>`;
}
function selectionSummaryHtml(r){
  const selection=r.omp_selection||r.selection?.systematic||{},fit=r.fit||{},meta=r.autofit_metadata||{},input={...(r.input||{}),...(fit.parameters||{})};
  const selectedName=selection.name||selection.candidate_id||selection.id||tr("manual");
  const selectedSource=selection.source||tr("manual");
  const status=fit.success?(fit.accepted?tr("accepted"):tr("rejected")):tr("no_fit");
  const drift=resolvedDriftAssessment(r),physical=resolvedPhysicalAssessment(r),policy=physical.policy||fit.physical_policy||meta.physical_policy||{};
  const rows=[
    [tr("global_omp"),selectedName,""],
    [tr("source"),selectedSource,""],
    [tr("real_form"),selection.real_form||input.real_form||"—",""],
    [tr("imag_form"),selection.imaginary_form||input.imaginary_form||"—",""],
    [tr("reference"),selection.reference||"—",""],
    [tr("fit_enabled"),status,""],
    [tr("physical_protocol"),policy.id||policy.title||"—",""]
  ];
  if(Object.keys(drift).length)rows.push([tr("maximum_change"),Number.isFinite(Number(drift.maximum_percent))?`${opticalNumber(drift.maximum_percent)}%`:"∞",""]);
  if(fitNormalizationEnabled(fit))rows.push([tr("normalization"),fit.normalization_diagnostics?.fitted_scale??r.metrics?.normalization_after,""]);
  return `<h3>${esc(tr("final_choice"))}</h3>${summaryTableHtml(rows)}${driftNoticeHtml(r)}${physicalNoticeHtml(r)}`;
}
function calculationSummaryHtml(r){
  const input={...(r.input||{}),...(r.fit?.parameters||{})},meta=r.solver_meta_after||r.solver_meta||{},frames=meta.energy_frames||{},sm=meta.s_matrix_diagnostics||{};
  const outputRange=r.data_card?.effective_series_angle_range_deg||r.data_card?.output_angle_range_deg||[input.output_angle_min_deg,input.output_angle_max_deg];
  const fitRange=[input.fit_angle_min_deg,input.fit_angle_max_deg];
  const selectedPhysical=r.fit?.selected_physical_parameters||r.fit?.selected_parameters||[];
  const setup=[
    [tr("projectile"),input.projectile,""],[tr("target"),input.target,""],
    [tr("energy_lab"),frames.energy_lab_mev??input.energy_mev,"MeV"],[tr("energy_cm"),frames.energy_cm_mev,"MeV"],
    [tr("energy_frame"),input.energy_frame||"lab",""],[tr("solver"),input.solver_mode||"numerov",""],
    [tr("real_form"),input.real_form,""],[tr("imag_form"),input.imaginary_form,""]
  ];
  const integration=[
    [tr("output_angle_range"),Array.isArray(outputRange)?`${opticalNumber(outputRange[0])}–${opticalNumber(outputRange[1])}`:outputRange,"deg"],
    [tr("angle_step"),input.output_angle_step_deg,"deg"],
    [tr("fit_angle_range"),fitRange.every(Number.isFinite)?`${opticalNumber(fitRange[0])}–${opticalNumber(fitRange[1])}`:"—","deg"],
    [tr("auto_integration_grid"),Boolean(input.auto_integration_grid),""],
    [tr("auto_angle_padding"),input.auto_angle_padding_deg,"deg"],
    ["Rmax",input.rmax,"fm"],[tr("dr_fm").replace(/,.*$/,""),input.radial_step,"fm"],
    ["Lcut",input.lcut,""],["Lmax",input.lmax??sm.partial_waves,""]
  ];
  const drift=resolvedDriftAssessment(r),physical=resolvedPhysicalAssessment(r),metaFit=r.autofit_metadata||{};
  const fitRows=[
    [tr("fit_enabled"),r.fit?.success?(r.fit.accepted?tr("accepted"):tr("rejected")):tr("no_fit"),""],
    [tr("fit_parameters_label"),selectedPhysical.join(", ")||"—",""],
    [tr("limit_parameter_drift"),drift.limit_enabled?tr("yes"):tr("no"),""],
    [tr("maximum_change"),Object.keys(drift).length?(Number.isFinite(Number(drift.maximum_percent))?opticalNumber(drift.maximum_percent):"∞"):null,"%"],
    [tr("enforce_physical_bounds"),physical.enforced===false?tr("no"):tr("yes"),""],
    [tr("agent_variant"),metaFit.agent_variant||null,""],
    [tr("bound_parameters"),(metaFit.parameters_fixed_at_bounds||[]).join(", ")||null,""]
  ];
  if(fitNormalizationEnabled(r.fit||{}))fitRows.push([tr("normalization"),r.fit?.normalization_diagnostics?.fitted_scale??r.metrics?.normalization_after,""]);
  return `<h3>${esc(tr("calculation_parameters"))}</h3><div class="result-detail-grid"><section class="result-detail-section"><h4>${esc(tr("current_calculation"))}</h4>${summaryTableHtml(setup)}</section><section class="result-detail-section"><h4>${esc(tr("integration"))}</h4>${summaryTableHtml(integration)}</section><section class="result-detail-section"><h4>${esc(tr("fitting"))}</h4>${summaryTableHtml(fitRows)}</section></div>`;
}
function resultSections(r){
  const meta=r.solver_meta||{},frames=meta.energy_frames||{},intsBefore=r.integral_cross_sections||{},intsAfter=r.integral_cross_sections_after||{},validation=r.validation_after||r.validation_before||{},quality=r.quality_after||r.quality_before||{},stats=r.fit?.statistical_diagnostics||{},sm=(r.solver_meta_after||meta).s_matrix_diagnostics||{};
  const potential=r.potential_after||r.potential||{},geometry=potential.geometry||{},vols=validation.volume_integrals||{},input=r.fit?.parameters?{...(r.input||{}),...(r.fit.parameters||{})}:(r.input||{});
  return [
    {title:tr("kinematics"),rows:[[tr("energy_lab"),frames.energy_lab_mev,"MeV"],[tr("energy_cm"),frames.energy_cm_mev,"MeV"],[tr("wave_number"),meta.k_fm_minus_1,"fm⁻¹"],[tr("sommerfeld"),meta.eta,""]] },
    {title:tr("cross_sections"),rows:[[tr("sigma_reaction"),intsAfter.sigma_reaction_mb??intsBefore.sigma_reaction_mb,"mb"],[tr("sigma_elastic"),intsAfter.sigma_elastic_mb??intsBefore.sigma_elastic_mb,"mb"],[tr("partial_waves"),sm.partial_waves,""]] },
    {title:tr("fit_quality"),rows:[[tr("chi2_point"),quality.chi2_per_point,""],[tr("aicc"),quality.aicc,""],[tr("bic"),quality.bic,""],[tr("validation"),validation.score,validation.ok?"OK":"CHECK"]] },
    {title:tr("geometry_short"),rows:[["Rmax",r.input?.rmax,"fm"],[tr("dr_fm").replace(/,.*$/,""),r.input?.radial_step,"fm"],["Lmax",r.input?.lmax||sm.partial_waves,""],["r₀ projectile",geometry.projectile_radius_r0,"fm"],["R projectile",geometry.projectile_radius_fm,"fm"],["r₀ target",geometry.target_radius_r0,"fm"],["R target",geometry.target_radius_fm,"fm"],["r₀ Coulomb",geometry.coulomb_r0??input.coulomb_r0,"fm"]] },
    {title:tr("real_spin_orbit"),rows:[["Vso",input.spin_orbit_v0,"MeV"],["Wso",input.spin_orbit_w0,"MeV"],["rso",input.spin_orbit_real_r0??input.spin_orbit_r0,"fm"],["aso",input.spin_orbit_real_a??input.spin_orbit_a,"fm"]] },
    {title:tr("volume_integrals"),rows:Object.entries(vols).map(([key,value])=>[key,value,"MeV·fm³"])},
    {title:tr("fit_statistics"),rows:[[tr("matrix_rank"),stats.jacobian_rank??stats.rank,""],[tr("condition_number"),stats.normal_matrix_condition??stats.condition_number,""]]},
  ].map(section=>({...section,rows:section.rows.filter(([,value])=>value!==undefined&&value!==null)}));
}
function renderLegacyResultTable(r){
  const sections=resultSections(r),priority=sections.slice(0,4);
  $("legacyResultTable").innerHTML=`<h3>${esc(tr("physics_summary"))}</h3><div class="result-summary-grid">${priority.flatMap(section=>section.rows.slice(0,3).map(([label,value,unit])=>`<div class="result-summary-card"><b>${opticalNumber(value)}${unit?` ${esc(unit)}`:""}</b><span>${esc(label)}</span></div>`)).join("")}</div>`;
  const warnings=[...((r.validation_after||r.validation_before||{}).errors||[]),...((r.validation_after||r.validation_before||{}).warnings||[])];
  state.resultDetailHtml=selectionSummaryHtml(r)+calculationSummaryHtml(r)+sections.map(section=>`<section class="result-detail-section"><h3>${esc(section.title)}</h3><div class="table-scroll"><table><tbody>${section.rows.map(([label,value,unit])=>`<tr><td>${esc(label)}</td><td>${opticalNumber(value,opticalDigitsForLabel(label))}</td><td>${esc(unit||"")}</td></tr>`).join("")}</tbody></table></div></section>`).join("")+warnings.map(w=>`<div class="notice">${esc(localizedText(w.message||w.code||w))}</div>`).join("");
}
function openResultDetails(){if(!state.opticalResult)return;$("resultModalContent").innerHTML=state.resultDetailHtml||"";$("resultModal").classList.remove("hidden");}


async function openGlobalOMP(){$("applyOmpBtn").disabled=true;$("ompModal").classList.remove("hidden");await loadGlobalOMPCandidates();}
async function loadGlobalOMPCandidates(){try{const q=new URLSearchParams({projectile:val("wsProjectile"),target:val("wsTarget"),energy_mev:String(num("wsEnergy")),limit:"60"});const data=await api(`/global-omp/candidates?${q}`);const filter=val("ompFilter");state.ompCandidates=(data.items||[]).filter(x=>filter==="auto"||x.source===filter);$("ompList").innerHTML=state.ompCandidates.length?state.ompCandidates.map((x,i)=>`<div class="selection-item ${x.automatic_use_disabled?'manual-only':''} ${x.hard_incompatible?'incompatible':''}" onclick="selectOMP(${i})"><b>${esc(x.name)}</b><small>${esc(x.source)} · score ${fmt(x.score)} · ${esc(x.calculation_kind||'')}</small><small>${esc(x.reason)}</small><small>E: ${esc((x.energy_range_mev||[]).join("–"))} MeV · A: ${esc((x.mass_range||[]).join("–"))}</small>${x.reference_article_url?`<small><a class="source-link compact" href="${esc(x.reference_article_url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">PDF ↗</a></small>`:""}${x.hard_incompatible?`<small class="warning">Not applicable to the selected projectile</small>`:x.automatic_use_disabled?`<small class="warning">${esc(tr("automatic_disabled"))}</small>`:''}</div>`).join(""):`<div class="empty">${esc(tr("no_data"))}</div>`;if(state.ompCandidates.length)selectOMP(0);else{$("ompDetail").innerHTML=`<div class="empty">${esc(tr("no_data"))}</div>`;$("applyOmpBtn").disabled=true;drawPotentialPreview("ompPreview",null);}}catch(e){toast(e.message)}}
async function selectOMP(index){
  const c=state.ompCandidates[index];if(!c)return;document.querySelectorAll("#ompList .selection-item").forEach((el,i)=>el.classList.toggle("active",i===index));
  if(c.hard_incompatible){state.selectedOmp=null;$("applyOmpBtn").disabled=true;$("ompDetail").innerHTML=`<h3>${esc(c.name)}</h3><div class="notice">${esc(c.reason||"This systematic is not defined for the selected projectile.")}</div><p>${esc(c.reference||"")}</p>`;drawPotentialPreview("ompPreview",null);return;}
  if(c.evaluation_error){state.selectedOmp=null;$("applyOmpBtn").disabled=true;$("ompDetail").innerHTML=`<h3>${esc(c.name)}</h3><div class="notice">${esc(localizedText(c.evaluation_error))}</div><p>${esc(localizedText(c.reason||""))}</p>`;drawPotentialPreview("ompPreview",null);return;}
  try{const q=new URLSearchParams({projectile:val("wsProjectile"),target:val("wsTarget"),energy_mev:String(num("wsEnergy"))});const d=await api(`/global-omp/evaluate/${encodeURIComponent(c.id)}?${q}`);state.selectedOmp=d;
    const payload=d.payload||{};
    const articleUrl=d.candidate?.reference_article_url||c.reference_article_url;$("ompDetail").innerHTML=`<h3>${esc(c.name)}</h3><p>${esc(localizedText(c.reason||""))}</p>${articleUrl?`<p><a class="source-link" href="${esc(articleUrl)}" target="_blank" rel="noopener">Source PDF ↗</a></p>`:""}${renderOmpParameterTable(payload)}${(d.warnings||[]).map(w=>`<div class="notice">${esc(localizedText(w))}</div>`).join("")}<details><summary>${esc(tr("formula_source"))}</summary><pre>${esc(JSON.stringify(d.formula||d.candidate,null,2))}</pre></details>`;
    drawPotentialPreview("ompPreview",d.preview);$("applyOmpBtn").disabled=Boolean(selectedCalculator());$("applyOmpBtn").title=c.automatic_use_disabled?tr("automatic_disabled"):"";
  }catch(e){toast(e.message)}
}
function applySelectedOMP(){const p=state.selectedOmp?.payload;if(!p)return;clearInitialPotential();const map={real_form:"realForm",imaginary_form:"imagForm",v0:"v0",r0:"r0",a:"a0",surface_v0:"surfaceV0",surface_w0:"surfaceW0",surface_real_r0:"surfaceRealR0",surface_real_a:"surfaceRealA",surface_imag_r0:"surfaceImagR0",surface_imag_a:"surfaceImagA",w0:"w0",imag_r0:"imagR0",imag_a:"imagA",projectile_radius_r0:"projectileRadiusR0",target_radius_r0:"targetRadiusR0",coulomb_r0:"coulombR0",projectile_spin:"projectileSpin",spin_orbit_v0:"soV0",spin_orbit_w0:"soW0",spin_orbit_real_r0:"soR0",spin_orbit_real_a:"soA"};Object.entries(map).forEach(([key,id])=>{if(p[key]!==undefined&&$(id))setOpticalField(id,p[key])});closeModal("ompModal");updateComponentStates();updateGeometryReadout();schedulePotentialPreview(0);toast(tr("candidate_applied"));}
function closeModal(id){$(id).classList.add("hidden")}

let isotopeRole="projectile";

function renderTrace(){const root=$("traceList");if(!state.trace.length){root.className="trace-list empty";root.textContent=tr("no_trace");$("traceInspector").textContent=tr("select_stage");return}root.className="trace-list";root.innerHTML=state.trace.map((t,i)=>`<div class="trace-card" onclick="inspectTrace(${i})"><header><h3>${i+1}. ${esc(t.title||t.id||t.step)}</h3><span class="status-${esc(t.status)}">${esc(t.status)}</span></header><p>${esc(localizedText(t.decision||t.detail||""))}</p><div class="muted">${esc(tr("editable"))}: ${esc((t.editable_fields||[]).join(", ")||"—")}</div></div>`).join("");if(state.selectedTrace===null||state.selectedTrace>=state.trace.length)inspectTrace(0);else inspectTrace(state.selectedTrace);}
function traceDecisionHtml(t){const artifact=state.workflow?.artifacts?.[t.id];return `<h3>${esc(t.title||t.id||"")}</h3><p>${esc(localizedText(t.decision||t.detail||""))}</p><div class="trace-section"><b>${esc(tr("source_audit"))}</b><pre>${esc(JSON.stringify({decision_code:t.decision_code,evidence:t.evidence,inputs:t.inputs,output_summary:t.output_summary,alternatives:t.alternatives,editable_fields:t.editable_fields},null,2))}</pre></div>${artifact?`<details><summary>${esc(tr("stage_artifact"))}</summary><pre>${esc(JSON.stringify(artifact,null,2))}</pre></details>`:""}`;}
function traceToolsHtml(t){const events=t.tool_events||[];if(!events.length)return `<div class="notice">${esc(tr("no_tool_calls"))}</div>`;return `<h3>${esc(tr("tool_calls"))}</h3>`+events.map((e,i)=>`<details open><summary>${i+1}. ${esc(e.service||e.name||"tool")} · ${fmt(e.duration_seconds)} s</summary><pre>${esc(JSON.stringify(e,null,2))}</pre></details>`).join("");}
function suggestedIntervention(stage){
  const inputs=state.workflow?.inputs||{};
  const checkpointFields=["source_mode","candidate_id","solver_mode","candidate_limit","fit_engine","legacy_fit_steps","legacy_fit_accuracy","fit_max_steps",
    "fit_stop_relative","max_parameter_change","fit_parameter_sets","limit_parameter_drift","agent_parameter_control"];
  return Object.fromEntries((stage.editable_fields||[]).filter(field=>inputs[field]!==undefined&&
    (!state.workflow?.hub_checkpoint||checkpointFields.includes(field)))
    .map(field=>[field,inputs[field]]));
}
function inspectTrace(index){state.selectedTrace=index;document.querySelectorAll("#traceList .trace-card").forEach((el,i)=>el.classList.toggle("active",i===index));const t=state.trace[index];if(!t)return;$("selectedStageId").textContent=t.id||t.step||"—";if(state.traceView==="decision")$("traceInspector").innerHTML=traceDecisionHtml(t);else if(state.traceView==="tools")$("traceInspector").innerHTML=traceToolsHtml(t);else $("traceInspector").innerHTML=`<pre>${esc(JSON.stringify({...t,artifact:state.workflow?.artifacts?.[t.id]},null,2))}</pre>`;if($("interventionJson")&&!$("interventionJson").dataset.touched)$("interventionJson").value=JSON.stringify(suggestedIntervention(t),null,2);}
function setTraceView(view){state.traceView=view;document.querySelectorAll("[data-trace-view]").forEach(x=>x.classList.toggle("active",x.dataset.traceView===view));if(state.selectedTrace!==null)inspectTrace(state.selectedTrace);}
function clearIntervention(){$("interventionJson").value="{}";$("interventionJson").dataset.touched="";}
function chatCheckpoints(){
  return state.hub.messages.flatMap(message=>(message.checkpoints||[])
    .filter(checkpoint=>!checkpoint.resumedJob).map(checkpoint=>({message,checkpoint})));
}
function checkpointLabel(checkpoint){
  return [checkpoint.projectile,checkpoint.target].join(" + ")+
    ` · ${checkpoint.energy} MeV ${checkpoint.frame?.toUpperCase()||""} · ${tr("checkpoint_"+checkpoint.stage)}`;
}
async function loadSavedWorkflows(){
  const select=$("savedWorkflow");
  const selected=state.workflowId||select.value;
  try{
    const {items}=await api("/optical/workflows?limit=50");
    const checkpoints=chatCheckpoints();
    const ids=new Set(checkpoints.map(({checkpoint})=>checkpoint.id));
    const entries=checkpoints.map(({checkpoint})=>[checkpoint.id,checkpointLabel(checkpoint)]);
    for(const workflow of items||[]){
      if(ids.has(workflow.workflow_id)||workflow.hub_checkpoint)continue;
      const {projectile,target,energy_mev}=workflow.inputs||{};
      entries.push([workflow.workflow_id,`${projectile||"?"} + ${target||"?"} · ${energy_mev??"?"} MeV · ${workflow.workflow_id}`]);
    }
    select.replaceChildren(new Option(tr("select_workflow"),""),...entries.map(([id,label])=>new Option(label,id)));
    if(entries.some(([id])=>id===selected))select.value=selected;
  }catch(error){$("traceRunStatus").textContent=error.message;}
}
async function openSavedWorkflow(id){
  state.workflow=null;state.workflowId=null;state.trace=[];state.selectedTrace=null;
  updateWorkflowStatus(null);renderTrace();clearIntervention();
  if(!id)return;
  $("traceRunStatus").textContent="";
  try{
    const workflow=await api(`/optical/workflows/${encodeURIComponent(id)}`);
    if($("savedWorkflow").value!==id)return;
    state.workflow=workflow;state.workflowId=id;
    state.trace=workflow.execution_trace||[];state.selectedTrace=null;
    updateWorkflowStatus(workflow);renderTrace();clearIntervention();
  }catch(error){$("traceRunStatus").textContent=error.message;}
}
async function resumeCurrentWorkflow(){
  const pending=chatCheckpoints().find(({checkpoint})=>checkpoint.id===state.workflowId);
  if(pending)return resumeHubCheckpoint(pending.message,pending.checkpoint);
  return runSavedWorkflow();
}
async function resumeFromSelectedStage(){
  const stage=state.trace[state.selectedTrace];
  if(!stage||!["experiment","global_omp","baseline","fit"].includes(stage.id))return toast(tr("select_stage"));
  let changes;
  try{
    changes=JSON.parse(val("interventionJson")||"{}");
    if(!changes||Array.isArray(changes)||typeof changes!=="object")throw new Error(tr("invalid_intervention"));
    if(Object.keys(changes).some(field=>!(stage.editable_fields||[]).includes(field)))throw new Error(tr("invalid_intervention"));
  }catch(error){return toast(error.message);}
  if(state.workflow?.hub_checkpoint){
    const pending=chatCheckpoints().find(({checkpoint})=>checkpoint.id===state.workflowId);
    if(!pending)return toast(tr("resume_confirmed_chat"));
    return resumeHubCheckpoint(pending.message,pending.checkpoint,{stage:stage.id,interventions:changes});
  }
  if(!window.confirm(tr("confirm_resume")))return;
  return runSavedWorkflow(stage.id,changes);
}
async function runSavedWorkflow(stage,interventions={}){
  const workflow=state.workflow;
  if(!workflow?.workflow_id)return toast(tr("no_workflow"));
  if(workflow.hub_checkpoint)return toast(tr("resume_confirmed_chat"));
  if(state.opticalSubmitting||state.managedAgentSubmitting||state.activeOpticalJob)return toast(tr("workflow_running"));
  state.managedAgentSubmitting=true;
  updateScientificFitAvailability();
  const status=$("traceRunStatus");
  const external=Boolean(workflow.inputs?.external_calculator);
  const snapshot=external?opticalInputSnapshot():null;
  let jobId=null;
  try{
    status.textContent=tr("workflow_running");
    const request={...workflow.inputs,locale:state.lang,stop_after_stage:null,save_state:true,
      resume_from_stage:stage||null,interventions};
    const job=await api("/jobs",{method:"POST",body:JSON.stringify({
      kind:"workflow_resume",payload:{workflow_id:workflow.workflow_id,request},
    })});
    jobId=state.activeOpticalJob=job.id;
    const cancel=document.createElement("button");
    cancel.type="button";cancel.textContent=tr("cancel_run");cancel.onclick=()=>cancelOpticalJob(jobId);
    const label=document.createElement("span");
    status.replaceChildren(label,cancel);
    const deadline=Date.now()+15*60*1000;
    while(Date.now()<deadline){
      const summary=await api(`/jobs/${encodeURIComponent(jobId)}?summary=true`);
      label.textContent=`${tr("workflow_running")} · ${summary.progress||0}% `;
      if(summary.status==="completed"){
        const result=(await api(`/jobs/${encodeURIComponent(jobId)}`)).result;
        if(state.workflowId===workflow.workflow_id&&state.cancelledOpticalJob!==jobId&&
           (!external||snapshot===opticalInputSnapshot())){
          consumeWorkflow(result);clearIntervention();
        }
        status.textContent=tr("workflow_resumed");return;
      }
      if(["cancelled","failed"].includes(summary.status)){
        if(summary.status==="cancelled"){status.textContent=tr("workflow_stopped");return;}
        throw new Error(summary.error||summary.message);
      }
      await new Promise(resolve=>setTimeout(resolve,600));
    }
    await cancelOpticalJob(jobId);
    throw new Error(tr("workflow_timeout"));
  }catch(error){status.textContent=error.message;}
  finally{
    if(state.activeOpticalJob===jobId)state.activeOpticalJob=null;
    state.managedAgentSubmitting=false;updateScientificFitAvailability();
  }
}

function downloadTrace(){const blob=new Blob([JSON.stringify(state.trace,null,2)],{type:"application/json"});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="nrv-agent-trace.json";a.click();URL.revokeObjectURL(a.href);}

async function loadModules(){try{const d=await api("/modules");state.modules=d.items||[];$("moduleList").innerHTML=state.modules.map((m,i)=>`<div class="selection-item" onclick="selectModule(${i})"><b>${esc(m.name)}</b><small>${esc(m.description||"")}</small><small>${m.available?tr("available"):tr("unavailable")} · ${esc(m.executable||"")}</small></div>`).join("")||`<div class="empty">${esc(tr("no_modules"))}</div>`;}catch(e){$("moduleList").textContent=e.message}}
async function createExampleModule(){try{await api("/modules/example",{method:"POST",body:"{}"});await loadModules();const i=state.modules.findIndex(m=>m.id==="echo-json-example");if(i>=0)selectModule(i);}catch(e){toast(e.message)}}
function selectModule(i){state.selectedModule=state.modules[i];$("selectedModule").textContent=state.selectedModule?.id||tr("none_lower");document.querySelectorAll("#moduleList .selection-item").forEach((el,j)=>el.classList.toggle("active",i===j));}
function renderModuleResult(d){
  const output=d.output||{},summary=output.input_summary||{},artifacts=(d.artifacts||[]).filter(item=>item.role!=="input"),mode=output.mode||"—";
  const cards=[["Status",d.ok?"OK":"ERROR"],["Module",d.module?.name||d.module?.id||"—"],["Mode",mode],["Time",`${fmt(d.duration_seconds)} s`],["System",summary.projectile&&summary.target?`${summary.projectile.name||"?"} + ${summary.target.name||"?"}`:"—"],["Energy",summary.energy_mev!==undefined?`${fmt(summary.energy_mev)} MeV`:"—"]];
  const links=artifacts.map(item=>`<li><a href="${esc(item.download_url||'#')}" target="_blank" rel="noopener" download>${esc(item.path)}</a><small>${fmt(item.bytes)} B</small></li>`).join("");
  const distribution=output.angular_distribution||{};
  const message=output.message||output.warning||(mode==="input_only"?"FRESCO input was generated. Download fresco.in or configure a trusted FRESCO executable on the server.":distribution.rows?`Angular distribution parsed: ${distribution.rows} points.`:"Inspect the generated output artifacts.");
  return `<div class="module-result-summary">${cards.map(([label,value])=>`<div class="module-result-card"><b>${esc(value)}</b><span>${esc(label)}</span></div>`).join("")}</div><div class="notice module-output-notice">${esc(message)}</div>${links?`<h3>${esc(tr("module_outputs"))}</h3><ul class="module-artifacts">${links}</ul>`:""}<details><summary>Technical JSON</summary>${renderObjectSummary(d)}</details>`;
}
async function runSelectedModule(){if(!state.selectedModule)return toast(tr("select_module"));try{const payload=JSON.parse(val("modulePayload"));const files=[...($("moduleInputFiles")?.files||[])];let d;if(files.length){const form=new FormData();form.append("payload_json",JSON.stringify(payload));form.append("timeout_seconds",String(num("moduleTimeout")));form.append("keep_workdir","true");files.forEach(file=>form.append("files",file));d=await api(`/modules/${encodeURIComponent(state.selectedModule.id)}/run-upload`,{method:"POST",body:form});}else{d=await api(`/modules/${encodeURIComponent(state.selectedModule.id)}/run`,{method:"POST",body:JSON.stringify({payload,timeout_seconds:num("moduleTimeout"),keep_workdir:true})});}$("moduleResult").innerHTML=renderModuleResult(d);}catch(e){toast(e.message);$("moduleResult").textContent=e.message}}
const KB_COUNT_LABELS={article_inbox:"Article results",rules:"Rules",datasets:"Datasets",generated_frames:"Knowledge frames",validations:"Validations",agent_runs:"Agent runs",publications:"Publications",systematics_reports:"Systematics reports",article_reviews:"Legacy audit records"};
function renderKnowledgeRuleTypes(){const select=$("knowledgeRuleType");if(!select)return;const current=select.value;const types=[...new Set(state.knowledgeRules.map(r=>String(r.rule_type||"rule")).filter(Boolean))].sort();select.innerHTML=`<option value="">${esc(tr("all_rule_types"))}</option>`+types.map(t=>`<option value="${esc(t)}">${esc(t)}</option>`).join("");if(types.includes(current))select.value=current;}
function ruleEvidence(rule){const evidence=rule.evidence||{};return typeof evidence==="object"?(evidence.fragment||evidence.text||rule.evidence_text||""):(rule.evidence_text||evidence||"");}
function filterKnowledgeRules(){const query=(val("knowledgeRuleSearch")||"").trim().toLowerCase();const type=val("knowledgeRuleType");state.visibleKnowledgeRules=state.knowledgeRules.filter(rule=>{if(type&&String(rule.rule_type||"rule")!==type)return false;const blob=[rule.id,rule.rule_type,rule.if,rule.then,rule.human_readable,rule.task_type,rule.source,rule.source_article_id,ruleEvidence(rule),JSON.stringify(rule.applicability||{})].join(" ").toLowerCase();return !query||blob.includes(query)});$("knowledgeRuleCount").textContent=state.visibleKnowledgeRules.length;$("knowledgeRuleList").innerHTML=state.visibleKnowledgeRules.map((rule,index)=>`<div class="selection-item rule-card ${state.selectedKnowledgeRule?.id===rule.id?"active":""}" onclick="selectKnowledgeRule(${index})"><div class="rule-card-head"><b>${esc(rule.rule_type||"rule")}</b><span class="pill">${fmt(Number(rule.confidence||0)*100)}%</span></div><small>${esc(rule.if||"")}</small><div class="rule-arrow">→ ${esc(rule.then||"")}</div><small>${esc(rule.source||rule.source_article_id||"")}</small></div>`).join("")||`<div class="empty">${esc(tr("no_rules"))}</div>`;if(state.selectedKnowledgeRule&&!state.visibleKnowledgeRules.some(r=>r.id===state.selectedKnowledgeRule.id)){state.selectedKnowledgeRule=null;$("knowledgeRuleDetail").className="rule-detail empty";$("knowledgeRuleDetail").textContent=tr("select_rule");}}
function selectKnowledgeRule(index){state.selectedKnowledgeRule=state.visibleKnowledgeRules[index]||null;filterKnowledgeRules();renderKnowledgeRuleDetail();}
function renderKnowledgeRuleDetail(){const rule=state.selectedKnowledgeRule;const root=$("knowledgeRuleDetail");if(!rule){root.className="rule-detail empty";root.textContent=tr("select_rule");return}const evidence=rule.evidence||{};const sourceUrl=(typeof evidence==="object"&&(evidence.url||evidence.doi&&`https://doi.org/${evidence.doi}`))||rule.url||"";const limitations=(rule.limitations||[]).map(x=>`<li>${esc(x)}</li>`).join("");root.className="rule-detail";root.innerHTML=`<div class="rule-detail-title"><div><span class="pill">${esc(rule.rule_type||"rule")}</span> <b>${esc(rule.id||"")}</b></div><span>${esc(tr("confidence"))}: <b>${fmt(Number(rule.confidence||0)*100)}%</b></span></div><section><h3>${esc(tr("condition"))}</h3><p>${esc(rule.if||"")}</p></section><section><h3>${esc(tr("action"))}</h3><p>${esc(rule.then||"")}</p></section><section><h3>${esc(tr("applicability"))}</h3><pre>${esc(JSON.stringify(rule.applicability||{},null,2))}</pre></section><section><h3>${esc(tr("evidence"))}</h3><p>${esc(ruleEvidence(rule)||"—")}</p></section><section><h3>${esc(tr("source"))}</h3><p>${sourceUrl?`<a href="${esc(sourceUrl)}" target="_blank" rel="noopener">${esc(sourceUrl)}</a>`:"—"}</p><small>${esc(rule.source_article_id||rule.source||"")}</small></section>${limitations?`<section><h3>${esc(tr("limitations"))}</h3><ul>${limitations}</ul></section>`:""}`;}
function renderArticleExtractions(){const root=$("articleExtractionList");if(!root)return;root.innerHTML=state.articleExtractions.slice(0,12).map(item=>`<div class="selection-item"><b>${esc(item.title||item.source_name||item.id)}</b><small>${(item.rules||[]).length} ${esc(tr("active_rules"))} · ${esc(item.kb_status||"visible")}</small><small>${esc(item.publication?.doi||item.source_path||"")}</small></div>`).join("")||`<div class="empty">${esc(tr("no_article_results"))}</div>`;}
function renderKnowledgeView(){renderKnowledgeRuleTypes();filterKnowledgeRules();renderKnowledgeRuleDetail();renderArticleExtractions();}
async function loadKnowledgeRules(){try{const data=await api("/kb/rules?limit=5000");state.knowledgeRules=data.items||[];renderKnowledgeView();}catch(e){toast(e.message)}}
async function syncSavedArticleResults(){try{const result=await api("/kb/sync-articles",{method:"POST",body:"{}"});toast(tr("sync_complete"));$("knowledgeSyncState").textContent=`${result.articles_checked||0} ${tr("saved_article_results")}; +${result.rules||0} rules`;await loadKnowledge();}catch(e){toast(e.message)}}
async function loadKnowledge(){try{const [kb,runs,rules,articles]=await Promise.all([api("/kb/overview"),api("/research-runs?limit=20"),api("/kb/rules?limit=5000"),api("/articles/extractions?limit=200")]);state.knowledgeRules=rules.items||[];state.articleExtractions=articles.items||[];$("kbOverview").innerHTML=Object.entries(kb.counts||{}).filter(([k])=>k!=="article_reviews").map(([k,v])=>`<div class="metric"><b>${v}</b><span>${esc(KB_COUNT_LABELS[k]||k)}</span></div>`).join("");const sync=kb.automatic_ingestion||{};$("knowledgeSyncState").textContent=`${tr("rules_added_automatically")} · ${sync.articles_checked||0} ${tr("saved_article_results")}`;$("recentRuns").innerHTML=(runs.items||[]).map(r=>`<div class="selection-item"><b>${esc(r.name||r.id)}</b><small>${esc(r.kind)} · ${new Date((r.created_at||r.saved_at||0)*1000).toLocaleString()}</small></div>`).join("")||`<div class="empty">—</div>`;renderKnowledgeView();}catch(e){toast(e.message)}}

const opticalFormats=Object.fromEntries(["ru","en"].map(locale=>[locale,[2,3].map(digits=>
  new Intl.NumberFormat(locale,{maximumFractionDigits:digits,useGrouping:false}))]));
function opticalNumber(value,digits=2){
  if(value===null||value===undefined||value==="")return "—";
  const n=Number(value);
  if(!Number.isFinite(n))return "—";
  if(n!==0&&Math.abs(n)<.5*10**(-digits))return n.toExponential(digits);
  return (opticalFormats[state.lang]||opticalFormats.en)[digits===3?1:0].format(n);
}
function fmt(v){if(v===null||v===undefined||v==='')return '—';const n=Number(v);if(!Number.isFinite(n))return "—";if(Math.abs(n)>=1000||Math.abs(n)<.001&&n!==0)return n.toExponential(3);return Number(n.toPrecision(5)).toString();}
function svgBase(id){
  const root=$(id),compact=root.matches("[data-omp-chart],[data-dataset-chart]")&&root.clientWidth<320;
  const w=Math.max(root.clientWidth,compact?160:320),h=Math.max(root.clientHeight,220);
  if(compact)return {root,w,h,m:{l:42,r:12,t:15,b:40},font:{tick:10,exponent:8,axis:11,legend:10}};
  const large=root.classList.contains("enlarged")||w>=900;
  return {root,w,h,m:{l:large?88:70,r:large?24:18,t:large?24:18,b:large?58:48},font:{tick:large?16:12,exponent:large?12:9,axis:large?17:13,legend:large?14:11}};
}
function niceTickStep(range,target=6,base=1){
  const safe=Math.max(Math.abs(Number(range))||0.000001,0.000001),rough=safe/Math.max(2,target),power=Math.floor(Math.log10(rough/base)),unit=base*Math.pow(10,power),ratio=rough/unit;
  const choices=base===15?[1,2,3,5,10]:[1,2,2.5,5,10];return unit*choices.find(x=>ratio<=x)||unit*10;
}
function axisTicks(min,max,{angle=false,target=6}={}){
  if(angle&&Number.isFinite(Number(min))&&Number.isFinite(Number(max))&&Number(min)<=15&&Number(max)>=165&&Number(min)>=0&&Number(max)<=180)return Array.from({length:13},(_,i)=>i*15);
  let lo=Number(min),hi=Number(max);if(!Number.isFinite(lo)||!Number.isFinite(hi)||hi<=lo)return [Number.isFinite(lo)?lo:0];
  if(angle){
    // Angular plots use the conventional 15° family. Increase the interval
    // only when the displayed range would otherwise create too many labels.
    lo=Math.max(0,lo);
    const span=hi-lo;
    const angleSteps=[1,2,5,10,15,30,45,60,90,180,360];
    const step=angleSteps.find(candidate=>span/candidate<=target)||360;
    const start=Math.floor(lo/step)*step,end=Math.ceil(hi/step)*step,ticks=[];
    for(let x=start;x<=end+step*.001&&ticks.length<80;x+=step)ticks.push(Number(x.toPrecision(12)));
    return ticks;
  }
  const step=niceTickStep(hi-lo,target,1),start=Math.floor(lo/step)*step,end=Math.ceil(hi/step)*step,ticks=[];
  for(let x=start;x<=end+step*.001&&ticks.length<80;x+=step)ticks.push(Number(x.toPrecision(12)));if(!ticks.length||ticks[ticks.length-1]<hi)ticks.push(Number(end.toPrecision(12)));return ticks;
}
function tickLabel(value){const n=Number(value);if(!Number.isFinite(n))return "";if(n===0)return "0";if(Math.abs(n)>=1000||Math.abs(n)<.01)return n.toExponential(1).replace("e+","e");return Number(n.toFixed(Math.abs(n)>=100?0:Math.abs(n)>=10?1:2)).toString();}
function uncertaintyCaption(error){
  return Number.isFinite(error)?` ± ${fmt(error)}`:alphaText(" · погрешность не указана"," · uncertainty not reported");
}
function uncertaintyBarSvg(x,value,error,Y,lowerLimit,color,cap=5){
  if(!Number.isFinite(error)||!Number.isFinite(value+error))return "";
  const high=Y(value+error),low=Y(Math.max(value-error,lowerLimit));
  const base=value-error<lowerLimit
    ?`M ${x-3} ${low-4} l 3 4 l 3 -4`
    :`M ${x-cap} ${low} h ${2*cap}`;
  return `<path class="chart-error-bar" d="M ${x} ${high} V ${low} M ${x-cap} ${high} h ${2*cap} ${base}" stroke="${color}" stroke-width="1.4" fill="none" pointer-events="none"/>`;
}
function drawCrossSection(id,angles,exp,errors,before,after,opts={}){
  const theoryXs=(angles||[]).map(Number),experimentalXs=((opts.experimentalAngles?.length?opts.experimentalAngles:angles)||[]).map(Number);
  if(id!=="chartModalContent"){
    const snapshot={angles:[...theoryXs],exp:[...(exp||[])],errors:[...(errors||[])],before:[...(before||[])],after:[...(after||[])],opts:{...opts,experimentalAngles:[...experimentalXs]}};
    chartRenderers.set(id,target=>drawCrossSection(target,snapshot.angles,snapshot.exp,snapshot.errors,snapshot.before,snapshot.after,snapshot.opts));
  }
  const beforeXs=opts.beforeAngles||theoryXs;
  const uniqueAngles=[...new Set([...theoryXs,...beforeXs,...experimentalXs].filter(Number.isFinite))].sort((a,b)=>a-b);
  const mapSeries=(xs,values)=>{const out=new Map();xs.forEach((x,i)=>out.set(x,values?.[i]));return out;};
  const errorValues=(errors||[]).map(value=>reportedUncertainty(value)||null);
  const expMap=mapSeries(experimentalXs,exp),errMap=mapSeries(experimentalXs,errorValues),beforeMap=mapSeries(beforeXs,before),afterMap=mapSeries(theoryXs,after);
  registerChartExport(id,opts.externalCurve&&(exp?.length||before?.length)
    ?{title:chartTitle(id),columns:[opts.xLabel,opts.yLabel,"experiment","uncertainty","before_fit","calculated"],
      rows:uniqueAngles.map(x=>[x,opts.yLabel,expMap.get(x)??"",errMap.get(x)??"",beforeMap.get(x)??"",afterMap.get(x)??""])}
    :opts.externalCurve
    ?{title:chartTitle(id),columns:[opts.xLabel,opts.yLabel],rows:theoryXs.map((x,i)=>[x,after[i]])}
    :{title:chartTitle(id),columns:["theta_deg","experimental","uncertainty","calculated_before","calculated_after"],rows:uniqueAngles.map(x=>[x,expMap.get(x)??"",errMap.get(x)??"",beforeMap.get(x)??"",afterMap.get(x)??""])});
  const chart=$(id);
  // Dataset selection can replace the drawing while the calculator is hidden.
  // Redraw at its visible size, even if the last visible layout was identical.
  if(!chart.clientWidth||!chart.clientHeight){chart.dataset.redrawOnShow="1";delete chart.dataset.renderSize;return;}
  delete chart.dataset.redrawOnShow;
  const {root,w,h,m,font}=svgBase(id);const allX=uniqueAngles;
  const linear=opts.externalCurve&&[...before,...after,...exp].some(value=>value===0);
  const allY=[...(exp||[]),...(before||[]),...(after||[]),...(exp||[]).flatMap((y,i)=>errorValues[i]!=null?[Number(y)+errorValues[i],Number(y)-errorValues[i]]:[])].map(Number).filter(x=>(linear?x>=0:x>0)&&Number.isFinite(x));
  if(!allX.length||!allY.length){root.innerHTML=`<div class="empty">${esc(tr("no_data"))}</div>`;return}
  const angleMin=allX[0],angleMax=allX.at(-1),padding=angleMin===angleMax?(opts.angleUnit==="rad"?.01:.5):0;
  const angleTicks=axisTicks(Math.max(0,angleMin-padding),angleMax+padding,{angle:opts.angleUnit!=="rad",target:w>700?8:6});
  const xmin=angleTicks[0],xmax=angleTicks.at(-1);
  let min=Infinity,max=0;
  for(const value of allY){min=Math.min(min,value);max=Math.max(max,value);}
  const logMin=linear?0:Math.floor(Math.log10(min)-Math.log10(1.5));
  const logMax=linear?1:Math.ceil(Math.log10(max)+Math.log10(1.5));
  const logStep=Math.max(1,Math.round(niceTickStep(logMax-logMin,5,1)));
  const yTicks=linear?axisTicks(0,max||1):[];
  if(!linear)for(let e=Math.ceil(logMin/logStep)*logStep;e<=logMax;e+=logStep)yTicks.push(e);
  const legendItems=[];if(exp?.length)legendItems.push({label:tr('experimental_points'),color:palette.deep,points:true});if(before?.length)legendItems.push({label:opts.beforeLabel||tr('before_fit'),color:palette.deep,dash:'5 3'});if(after?.length)legendItems.push({label:opts.afterLabel||tr('after_fit'),color:palette.green});
  const legendReserve=opts.experimentOnly?0:legendItems.length*(font.legend+6)+12,plotTop=m.t+legendReserve,plotBottom=h-m.b;
  const X=x=>m.l+(x-xmin)/(xmax-xmin||1)*(w-m.l-m.r);const yPosition=fraction=>plotBottom-fraction*(plotBottom-plotTop);const Y=y=>yPosition(linear?y/yTicks.at(-1):(Math.log10(y)-logMin)/(logMax-logMin||1));let svg=`<svg viewBox="0 0 ${w} ${h}" role="img"><rect width="100%" height="100%" fill="white"/>`;
  const angleTickFont=Math.min(font.tick,Math.max(8,(w-m.l-m.r)/angleTicks.length/2));
  angleTicks.forEach(x=>{svg+=`<line x1="${X(x)}" y1="${plotTop}" x2="${X(x)}" y2="${h-m.b}" stroke="#e3e8e5"/><text x="${X(x)}" y="${h-17}" text-anchor="middle" font-size="${angleTickFont}" fill="${palette.gray}">${tickLabel(x)}</text>`});
  yTicks.forEach(tick=>{
    const y=linear?Y(tick):yPosition((tick-logMin)/(logMax-logMin||1));
    const label=linear?tickLabel(tick):`10<tspan baseline-shift="super" font-size="${font.exponent}">${tick}</tspan>`;
    svg+=`<line x1="${m.l}" y1="${y}" x2="${w-m.r}" y2="${y}" stroke="#e3e8e5"/><text x="${m.l-8}" y="${y+4}" text-anchor="end" font-size="${font.tick}" fill="${palette.gray}">${label}</text>`;
  });
  let gapLimit=Infinity;
  if(!opts.externalCurve){
    const gaps=[];
    for(let i=1;i<theoryXs.length;i++){
      const gap=theoryXs[i]-theoryXs[i-1];
      if(gap>0&&Number.isFinite(gap))gaps.push(gap);
    }
    gaps.sort((a,b)=>a-b);
    gapLimit=Math.max(15,(gaps[Math.floor(gaps.length/2)]||0)*5);
  }
  function path(xs,values,color,dash=""){
    const numeric=(values||[]).map(Number);
    const chunks=[],tooltips=[];
    let cur=[];
    for(let i=0;i<xs.length;i++){
      const y=numeric[i],previous=numeric[i-1];const invalid=!(Number.isFinite(y)&&(linear?y>=0:y>0));const angularGap=i>0&&(xs[i]-xs[i-1]>gapLimit);const jump=!opts.externalCurve&&i>0&&Number.isFinite(previous)&&previous>0&&Number.isFinite(y)&&y>0&&Math.max(y/previous,previous/y)>1e4;
      if(invalid||angularGap||jump){if(cur.length){chunks.push(cur);cur=[]}if(invalid)continue}
      cur.push(`${X(xs[i])},${Y(y)}`);tooltips.push(`<circle cx="${X(xs[i])}" cy="${Y(y)}" r="3" fill="${opts.externalCurve&&xs.length===1?color:"transparent"}"><title>${esc(dash?(opts.beforeLabel||tr("before_fit")):(opts.afterLabel||tr("after_fit")))}: ${esc(opts.xLabel||"θ_cm, deg")} = ${xs[i]}; ${esc(opts.yLabel||"dσ/dΩ")} = ${y}</title></circle>`);
    }
    if(cur.length)chunks.push(cur);chunks.forEach(c=>{if(c.length>1)svg+=`<polyline fill="none" stroke="${color}" stroke-width="2" ${dash?`stroke-dasharray="${dash}"`:""} points="${c.join(" ")}"/>`});svg+=tooltips.join("");
  }
  if(before?.length)path(beforeXs,before,palette.deep,"5 3");if(after?.length)path(theoryXs,after,palette.green,"");
  if(exp?.length){
    const positions=[...expMap.keys()].filter(x=>Number.isFinite(x)&&Number(expMap.get(x))>0).sort((a,b)=>a-b).map(X);
    const radii=new Map(positions.map((x,i)=>{
      const spacing=Math.min(x-(positions[i-1]??-Infinity),(positions[i+1]??Infinity)-x);
      return [x,Math.min(3,Math.max(1.25,spacing*.36))];
    }));
    experimentalXs.forEach((x,i)=>{
      const y=Number(exp[i]),error=errorValues[i];
      if(!Number.isFinite(x)||!Number.isFinite(y)||y<=0)return;
      const px=X(x),radius=radii.get(px)??3;
      svg+=uncertaintyBarSvg(px,y,error,Y,linear?0:Math.max(Number.MIN_VALUE,10**logMin),palette.deep,radius+1);
      svg+=`<circle class="chart-experimental-point" cx="${px}" cy="${Y(y)}" r="${radius}" fill="${palette.laurel}" stroke="${palette.deep}"><title>${esc(tr("experimental_points"))}: ${x} deg; ${esc(opts.yLabel||"dσ/dΩ")} = ${fmt(y)}${esc(uncertaintyCaption(error))}</title></circle>`;
    });
  }
  svg+=`<line x1="${m.l}" y1="${plotBottom}" x2="${w-m.r}" y2="${plotBottom}" stroke="${palette.deep}"/><line x1="${m.l}" y1="${plotTop}" x2="${m.l}" y2="${plotBottom}" stroke="${palette.deep}"/><text x="${(m.l+w-m.r)/2}" y="${h-5}" text-anchor="middle" font-size="${font.axis}" fill="${palette.deep}">${esc(opts.xLabel||"θ_cm, deg")}</text><g transform="translate(16 ${(plotTop+plotBottom)/2}) rotate(-90)"><text text-anchor="middle" font-size="${font.axis}" fill="${palette.deep}">${esc(opts.yLabel||"dσ/dΩ")}</text></g>`;
  if(!opts.experimentOnly){svg+=`<g transform="translate(${m.l+8} ${m.t+8})">${legendItems.map((item,i)=>`<g transform="translate(0 ${i*(font.legend+6)})">${item.points?`<circle cx="12" cy="0" r="3" fill="${palette.laurel}" stroke="${item.color}"/>`:`<line x1="0" y1="0" x2="25" y2="0" stroke="${item.color}" ${item.dash?`stroke-dasharray="${item.dash}"`:''}/>`}<text x="31" y="4" font-size="${font.legend}">${esc(item.label)}</text></g>`).join('')}</g>`;}
  root.innerHTML=svg+"</svg>";
}
function drawPotential(id,before,after){
  if(id!=="chartModalContent")chartRenderers.set(id,target=>drawPotential(target,before,after));
  if(!before?.r_fm){$(id).innerHTML=`<div class="empty">${esc(tr("no_potential"))}</div>`;registerChartExport(id,{title:chartTitle(id)});return}
  const series=[{r:before.r_fm,y:before.central_real_total||before.real_total,label:"V start",color:palette.deep,dash:"5 3"},{r:before.r_fm,y:before.imag_total,label:"W start",color:after?.r_fm?palette.imaginaryStart:palette.imaginary,dash:"5 3"}];if(after?.r_fm){series.push({r:after.r_fm,y:after.central_real_total||after.real_total,label:"V fit",color:palette.green});series.push({r:after.r_fm,y:after.imag_total,label:"W fit",color:palette.imaginary})}drawLinearSeries(id,series,"r, fm","V, W, MeV",{optical:true,radiusX:true});
}
function drawPotentialPreview(id,p){
  if(id!=="chartModalContent")chartRenderers.set(id,target=>drawPotentialPreview(target,p));
  if(!p){$(id).innerHTML=`<div class="empty">${esc(tr("no_preview"))}</div>`;registerChartExport(id,{title:chartTitle(id)});return}
  const series=[{r:p.r_fm,y:p.central_real_total||p.real_total,label:tr("real"),color:palette.deep},{r:p.r_fm,y:p.imag_total,label:tr("imaginary"),color:palette.imaginary}];drawLinearSeries(id,series,"r, fm","V, W, MeV",{optical:true,radiusX:true});
}
function drawLinearSeries(id,series,xLabel,yLabel){
  const {root,w,h,m,font}=svgBase(id);const xs=series.flatMap(s=>s.r||[]).map(Number),ys=series.flatMap(s=>s.y||[]).map(Number).filter(Number.isFinite);
  const xValues=[...new Set(xs.filter(Number.isFinite).map(x=>Number(x.toFixed(10))))].sort((a,b)=>a-b);const maps=series.map(s=>{const map=new Map();(s.r||[]).forEach((x,i)=>map.set(Number(Number(x).toFixed(10)),s.y?.[i]));return map;});
  registerChartExport(id,{title:chartTitle(id),columns:[xLabel,...series.map(s=>s.label)],rows:xValues.map(x=>[x,...maps.map(map=>map.get(x)??"")])});
  if(!xs.length||!ys.length){root.innerHTML=`<div class="empty">${esc(tr("no_data"))}</div>`;return}const xminRaw=Math.min(...xs),xmaxRaw=Math.max(...xs),xTicks=axisTicks(xminRaw,xmaxRaw,{target:w>700?7:5}),xmin=xTicks[0],xmax=xTicks[xTicks.length-1],yminRaw=Math.min(...ys),ymaxRaw=Math.max(...ys),yStep=niceTickStep(ymaxRaw-yminRaw,5,1),ymin=Math.floor(yminRaw/yStep)*yStep,ymax=Math.ceil(ymaxRaw/yStep)*yStep||yminRaw+1,legendReserve=font.legend>11?30:24,plotTop=m.t+legendReserve,plotBottom=h-m.b;const X=x=>m.l+(x-xmin)/(xmax-xmin||1)*(w-m.l-m.r);const Y=y=>plotTop+(ymax-y)/(ymax-ymin||1)*(plotBottom-plotTop);let svg=`<svg viewBox="0 0 ${w} ${h}"><rect width="100%" height="100%" fill="white"/>`;
  xTicks.forEach(x=>{svg+=`<line x1="${X(x)}" y1="${plotTop}" x2="${X(x)}" y2="${plotBottom}" stroke="#e3e8e5"/><text x="${X(x)}" y="${h-17}" text-anchor="middle" font-size="${font.tick}" fill="${palette.gray}">${tickLabel(x)}</text>`});
  for(let y=ymin;y<=ymax+yStep*.001;y+=yStep){svg+=`<line x1="${m.l}" y1="${Y(y)}" x2="${w-m.r}" y2="${Y(y)}" stroke="#e3e8e5"/><text x="${m.l-8}" y="${Y(y)+4}" text-anchor="end" font-size="${font.tick}" fill="${palette.gray}">${tickLabel(y)}</text>`}
  const legendW=font.legend>11?170:145,legendX=Math.max(m.l+8,w-m.r-legendW),legendY=m.t+7;series.forEach((s,i)=>{const pts=(s.r||[]).map((x,j)=>`${X(Number(x))},${Y(Number(s.y[j]))}`).join(" ");svg+=`<polyline fill="none" stroke="${s.color}" stroke-width="2" ${s.dash?`stroke-dasharray="${s.dash}`:""} points="${pts}"/>`});svg+=`<g transform="translate(${legendX} ${legendY})"><rect x="-7" y="-13" width="${legendW}" height="${Math.max(22,series.length*(font.legend+6)+2)}" rx="5" fill="white" fill-opacity=".98" stroke="#d8dfda"/>`;series.forEach((s,i)=>{svg+=`<g transform="translate(0 ${i*(font.legend+6)})"><line x1="0" x2="24" stroke="${s.color}" ${s.dash?`stroke-dasharray="${s.dash}"`:""}/><text x="30" y="4" font-size="${font.legend}">${esc(s.label)}</text></g>`});svg+=`</g><line x1="${m.l}" y1="${plotBottom}" x2="${w-m.r}" y2="${plotBottom}" stroke="${palette.deep}"/><line x1="${m.l}" y1="${plotTop}" x2="${m.l}" y2="${plotBottom}" stroke="${palette.deep}"/><text x="${(m.l+w-m.r)/2}" y="${h-5}" text-anchor="middle" font-size="${font.axis}">${xLabel}</text><g transform="translate(16 ${(plotTop+plotBottom)/2}) rotate(-90)"><text text-anchor="middle" font-size="${font.axis}">${yLabel}</text></g></svg>`;root.innerHTML=svg;
}


/* NRV 2.5.13: experiment export, isotope browser and ranked Autofit inspection. */
const PERIODIC_ELEMENTS = (()=>{
  const rows=[
    [["H",1],["He",18]],
    [["Li",1],["Be",2],["B",13],["C",14],["N",15],["O",16],["F",17],["Ne",18]],
    [["Na",1],["Mg",2],["Al",13],["Si",14],["P",15],["S",16],["Cl",17],["Ar",18]],
    [["K",1],["Ca",2],["Sc",3],["Ti",4],["V",5],["Cr",6],["Mn",7],["Fe",8],["Co",9],["Ni",10],["Cu",11],["Zn",12],["Ga",13],["Ge",14],["As",15],["Se",16],["Br",17],["Kr",18]],
    [["Rb",1],["Sr",2],["Y",3],["Zr",4],["Nb",5],["Mo",6],["Tc",7],["Ru",8],["Rh",9],["Pd",10],["Ag",11],["Cd",12],["In",13],["Sn",14],["Sb",15],["Te",16],["I",17],["Xe",18]],
    [["Cs",1],["Ba",2],["La",3],["Hf",4],["Ta",5],["W",6],["Re",7],["Os",8],["Ir",9],["Pt",10],["Au",11],["Hg",12],["Tl",13],["Pb",14],["Bi",15],["Po",16],["At",17],["Rn",18]],
    [["Fr",1],["Ra",2],["Ac",3],["Rf",4],["Db",5],["Sg",6],["Bh",7],["Hs",8],["Mt",9],["Ds",10],["Rg",11],["Cn",12],["Nh",13],["Fl",14],["Mc",15],["Lv",16],["Ts",17],["Og",18]]
  ];
  const symbols="H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split(" ");
  const result=[];rows.forEach((row,period)=>row.forEach(([symbol,group])=>result.push({symbol,group,period:period+1,z:symbols.indexOf(symbol)+1})));
  const lan="Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu".split(" ");lan.forEach((symbol,index)=>result.push({symbol,group:index+4,period:8,z:symbols.indexOf(symbol)+1,series:"lanthanide"}));
  const act="Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr".split(" ");act.forEach((symbol,index)=>result.push({symbol,group:index+4,period:9,z:symbols.indexOf(symbol)+1,series:"actinide"}));
  return result.sort((a,b)=>a.z-b.z);
})();

function downloadExperimentData(){
  const d=state.currentExperiment;if(!d)return toast(tr("no_data"));
  const rows=(d.points||[]).map(point=>[point.angle_deg??point.angle,point.source_angle_deg??"",point.source_angle_frame??d.metadata?.source_angle_frame??d.angle_frame??"",point.value??point.data,Number.isFinite(pointUncertaintyPercent(point))?pointUncertaintyPercent(point):"",Number.isFinite(pointUncertainty(point))?pointUncertainty(point):""]);
  const quote=value=>`"${String(value??"").replaceAll('"','""')}"`;
  const metadata=[
    ["dataset_id",d.id||d.source_id||""],["projectile",particleText(d.projectile)],["target",particleText(d.target)],
    ["energy_mev",d.energy_mev??""],["energy_frame",d.energy_frame||""],["angle_frame","cm"],["source_angle_frame",d.metadata?.source_angle_frame||""],["observable",d.observable||""],["unit",d.y_unit||""],["reaction",d.reaction||d.metadata?.reaction||""],["source_url",datasetSourceUrl(d)]
  ];
  const lines=[...metadata.map(row=>`# ${row[0]}: ${row[1]}`),["theta_cm_deg","theta_source_deg","source_angle_frame","value","uncertainty_percent","uncertainty_absolute"].map(quote).join(","),...rows.map(row=>row.map(quote).join(","))];
  downloadBlob(new Blob(["\ufeff"+lines.join("\r\n")],{type:"text/csv;charset=utf-8"}),`${safeFilename(d.title||d.id||"nrv_experiment")}.csv`);
}

function renderExperiment(d){
  const meta=d.metadata||{},prov=d.provenance||{},authors=datasetAuthors(d),comment=datasetComment(d),reference=datasetReference(d),q=datasetQuality(d);
  state.currentExperiment=d;
  $("experimentDownloadBtn").disabled=!(d.points||[]).length;
  const sourceUrl=datasetSourceUrl(d);$("experimentHeader").innerHTML=`<h2>${esc(d.title||d.id)}</h2><div class="muted">${esc(datasetSystem(d))} · ${esc(d.energy_mev??"?")} MeV (${esc(d.energy_frame||"lab")}) · ${esc(observableDisplay(d))}</div>${sourceUrl?`<a class="source-link" href="${esc(sourceUrl)}" target="_blank" rel="noopener noreferrer">${esc(tr("open_exfor"))} ↗</a>`:""}`;
  const pts=d.points||[],uncertaintyCount=pts.filter(p=>Number.isFinite(pointUncertainty(p))).length,coverage=Math.round(uncertaintyCount/Math.max(1,pts.length)*100);
  const errors=pts.map(pointUncertainty);
  drawCrossSection("experimentChart",pts.map(p=>Number(p.angle_deg??p.angle)),pts.map(p=>Number(p.value??p.data)),errors,[],[],{experimentOnly:true,yLabel:String(d.observable||"").includes("rutherford")?"σ/σR":String(d.observable||"").includes("mott")?"σ/σM":String(d.observable||"").includes("ratio")?"ratio":"dσ/dΩ, mb/sr"});
  $("experimentQuality").innerHTML=`<div class="quality-badge ${q.labelKey||""}"><b>${esc(tr("dataset_quality"))}: ${q.score}/100</b><div>${esc(tr(`quality_${q.labelKey||"low"}`))}</div></div><div class="quality-reasons">${esc((q.reasons||[]).join(" · ")||`${pts.length} ${tr("points")}`)}</div>`;
  $("uncertaintyCoverage").textContent=uncertaintyCount?`σ ${coverage}%`:"σ —";
  const entry=meta.exfor_entry_display||meta.dataset_id_display||formatExforSubentry(meta.exfor_entry||meta.entry||meta.dataset_id||meta.exfor_record?.Entry||d.source_id||d.id);
  const identity=meta.reaction_identity||{},audit=meta.point_count_audit||{},literature=meta.literature_point_count_audit;
  const identityText=identity.parsed?`${identity.projectile} + ${identity.target}`:(d.reaction||meta.reaction||"—");
  const pointAudit=[audit.raw_points_count??audit.downloaded_points,audit.retained_points_count??pts.length,audit.unique_angles_count].filter(x=>x!==undefined).join(" → ")||String(pts.length);
  const conversion=meta.unit_conversion||{},conversionText=[conversion.raw_unit,conversion.canonical_unit,conversion.scale_to_mb_sr!==undefined?`×${conversion.scale_to_mb_sr}`:null].filter(Boolean).join(" → ")||"—",coord=meta.coordinate_conversion||meta.reference_frame_audit||{};
  const coordinateText=`θ: ${coord.source_angle_frame||meta.source_angle_frame||"?"} → ${coord.canonical_angle_frame||d.angle_frame||"cm"}; dσ/dΩ: ${coord.source_value_frame||meta.source_value_frame||"?"} → ${coord.canonical_value_frame||d.value_frame||"cm"}${coord.cross_section_jacobian_applied?" (Jacobian)":""}`;
  const values=[[tr("authors"),authors.join(", ")||tr("authors_unavailable")],[tr("comment"),comment||"—"],[tr("source"),prov.source||d.source||"—"],[tr("entry"),entry],["Actual beam energy",`${meta.actual_energy_mev??d.energy_mev??"—"} MeV (${meta.energy_frame||d.energy_frame||"lab"})`],[tr("coordinate_audit"),coordinateText],[tr("units"),`${d.x_unit||"deg"} / ${d.y_unit||"—"}`],["Observable",`${observableDisplay(d)} · ${meta.observable_inference||""}`],["Unit conversion",conversionText],["Reaction identity",identityText],["Point audit",pointAudit],[tr("uncertainty_coverage"),uncertaintyCount?`${uncertaintyCount}/${pts.length} (${coverage}%)`:`0/${pts.length} (not reported)`],["Uncertainty semantics",`${meta.uncertainty_schema?.primary_mode||"missing"}; ${(meta.uncertainty_schema?.columns||[]).map(x=>`${x.name}${x.unit?` [${x.unit}]`:""}`).join(", ")||"no reported error column"}`],[tr("reference"),reference||"—"]];
  $("experimentMeta").innerHTML=values.map(([k,v])=>`<div><b>${esc(k)}</b>${esc(v)}</div>`).join("")+(meta.identity_warning?`<div class="notice full-width">${esc(meta.identity_warning)}</div>`:"")+(literature?`<div class="notice full-width"><b>${esc(literature.benchmark)}</b>: EXFOR ${esc(literature.exfor_retained_rows)}, article ${esc(literature.article_points)}; Δ=${esc(literature.difference)}. ${esc(literature.note||"")}</div>`:"");
  $("pointTable").innerHTML=pts.map(p=>`<tr><td>${fmt(p.angle_deg??p.angle)}</td><td>${p.source_angle_deg!==undefined?`${fmt(p.source_angle_deg)}`:"—"}</td><td>${fmt(p.value??p.data)}</td><td>${fmt(pointUncertaintyPercent(p))}</td></tr>`).join("");
}

function renderPeriodicTable(){
  const root=$("periodicTable");if(!root)return;
  root.innerHTML=PERIODIC_ELEMENTS.map(element=>`<button class="element-cell ${element.series||""}" style="grid-column:${element.group};grid-row:${element.period}" onclick="selectPeriodicElement('${element.symbol}',${element.z})"><small>${element.z}</small><b>${element.symbol}</b></button>`).join("");
}
function selectPeriodicElement(symbol,z){$("elementQuery").value=symbol;$("isotopeChoicePane").classList.remove("hidden");resolveElement();}
function openNuclideChooser(role,inputId=null){
  isotopeRole=role;state.nuclideDestination=inputId||(role==="projectile"?"wsProjectile":"wsTarget");
  $("nuclideModal").classList.remove("hidden");$("elementQuery").value=val(state.nuclideDestination)||"";$("isotopeChoicePane").classList.add("hidden");
  switchNuclideMode(state.nuclideMode||"periodic");requestAnimationFrame(()=>$("elementQuery")?.focus());
}
function switchNuclideMode(mode){
  state.nuclideMode=mode==="map"?"map":"periodic";
  $("periodicTableView").classList.toggle("hidden",state.nuclideMode!=="periodic");
  $("nuclideMapView").classList.toggle("hidden",state.nuclideMode!=="map");
  $("periodicTabBtn").classList.toggle("active",state.nuclideMode==="periodic");$("periodicTabBtn").setAttribute("aria-selected",String(state.nuclideMode==="periodic"));
  $("nuclideMapTabBtn").classList.toggle("active",state.nuclideMode==="map");$("nuclideMapTabBtn").setAttribute("aria-selected",String(state.nuclideMode==="map"));
  if(state.nuclideMode==="map")loadNuclideMap();
}
function nuclideItemsFromResponse(data){
  if(Array.isArray(data))return data;
  for(const key of ["items","nuclides","chart","data","records"])if(Array.isArray(data?.[key]))return data[key];
  return [];
}
function normalizedNuclide(item){
  const z=Number(item.z??item.Z??item.proton_number),a=Number(item.a??item.A??item.mass_number),n=Number(item.n??item.N??(Number.isFinite(a)&&Number.isFinite(z)?a-z:NaN));
  const symbol=item.symbol||item.element||item.nuclide?.symbol||"";
  const label=item.normalized||item.notation||(symbol&&Number.isFinite(a)?`${symbol}-${a}`:item.name||"");
  const mode=String(item.decay_mode||item.decay||item.stability||"").toLowerCase();
  const stable=item.stable===true?true:item.stable===false?false:null;
  return {...item,z,a,n,label,stable,mode};
}
async function loadNuclideMap(){
  if(state.nuclideChartItems.length){renderNuclideMap();return;}
  $("nuclideMapSurface").innerHTML=`<div class="map-loading">${esc(tr("checking"))}</div>`;
  try{const data=await api("/nuclides/chart?z_min=0&z_max=118&include_estimated=true");state.nuclideChartItems=nuclideItemsFromResponse(data).map(normalizedNuclide).filter(x=>Number.isFinite(x.z)&&Number.isFinite(x.n)&&x.label);renderNuclideMap();}catch(e){$("nuclideMapSurface").innerHTML=`<div class="notice">${esc(e.message)}</div>`;}
}
// Palette from legacy webnrv/map/index.php ($COLOR), fixed for every render.
const NUCLIDE_COLORS={stable:'#000000',alpha:'#ffff00','beta-minus':'#0000ff','beta-plus':'#ff0000',sf:'#008000',it:'#eeeeee',proton:'#c0a000',neutron:'#ffa0ff',triton:'#00ff00','two-proton':'#c0c000','two-neutron':'#ff80ff',unknown:'#808080'};
function decayClass(item){
 const c=item.decay_segments?.[0]?.category||'unknown';
 return `${c} ${item.estimated===true?'mass-estimated':''}`.trim();
}
// Inverse area of x+y <= t in a unit square: identical geometry to drawBand().
function decayBoundary(p){return p<=.5?Math.sqrt(2*p):2-Math.sqrt(2*(1-p));}
function decayClip(points,t,below){
 const out=[];
 for(let i=0;i<points.length;i++){
  const a=points[i],b=points[(i+1)%points.length],fa=a[0]+a[1]-t,fb=b[0]+b[1]-t;
  const inside=below?fa<=1e-10:fa>=-1e-10,next=below?fb<=1e-10:fb>=-1e-10;
  if(inside)out.push(a);
  if(inside!==next){const r=fa/(fa-fb);out.push([a[0]+r*(b[0]-a[0]),a[1]+r*(b[1]-a[1])]);}
 }
 return out;
}
function decayPolygon(begin,end){return decayClip(decayClip([[0,0],[1,0],[1,1],[0,1]],decayBoundary(end),true),decayBoundary(begin),false);}
function nuclideBaseColor(x){return NUCLIDE_COLORS[x.decay_segments?.[0]?.category||x.decay_category]||NUCLIDE_COLORS.unknown;}
function nuclidePaint(x){
 const segments=x.decay_segments?.length?x.decay_segments:[{category:x.decay_category||'unknown',weight:100}];
 if(segments.length===1)return '';
 let begin=0;
 const shapes=segments.map((s,i)=>{const end=i===segments.length-1?1:Math.min(1,begin+s.weight/100),p=decayPolygon(begin,end);begin=end;return `<polygon points="${p.map(v=>v.map(n=>(100*n).toFixed(5)).join(',')).join(' ')}" fill="${NUCLIDE_COLORS[s.category]||NUCLIDE_COLORS.unknown}"/>`}).join('');
 return `<svg class="nuclide-paint" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${shapes}</svg>`;
}
function nuclideInk(x){
 const segments=x.decay_segments||[{category:x.decay_category}];
 const c=segments.reduce((a,b)=>(b.weight||0)>(a.weight||0)?b:a).category;
 return (['stable','beta-minus','beta-plus','sf'].includes(c)?'ink-light':'ink-dark')+(segments.length>1?' mixed-decay':'');
}
function nuclideDescription(x){
 const ru=state.lang==='ru',names={stable:ru?'Стабильный':'Stable',alpha:'α','beta-minus':'β−','beta-plus':'β+/EC',sf:ru?'Спонтанное деление':'Spontaneous fission',it:'IT',proton:'p',neutron:'n',triton:'t','two-proton':'2p','two-neutron':'2n',other:ru?'Другой распад':'Other decay'};
 const parts=[`${x.label} · Z=${x.z}, N=${x.n}`];
 if(x.decay_diagnostic==='conflicting_stability'){
  parts.push(ru?'Стабилен по NUBASE2020, но в источнике также указан канал распада':'Stable in NUBASE2020, with a decay mode also listed by the source');
 }else if(names[x.decay_category]){
  parts.push(names[x.decay_category]);
 }else if(x.decay_diagnostic==='unrecognized_decay'){
  parts.push(ru?'Не удалось распознать основной канал распада':'Unknown: primary decay mode could not be recognized');
 }else if(x.decay_modes?.length){
  parts.push(ru?'Основной канал не определён':'Primary decay mode undetermined');
 }else{
  parts.push(ru?'Нет данных о каналах распада':'Unknown: no decay mode data');
 }
 if(x.decay_segments?.[0]?.category==='unknown'&&x.decay_modes?.length){
  parts.push(x.decay_display_source
   ?(ru?'Unknown по эталону карты NRV':'Unknown in the NRV chart reference')
   :x.decay_modes.every(m=>m.possible)
   ?(ru?'Каналы распада не подтверждены':'No decay mode observed')
   :(ru?'Нет канала для заливки по правилам NRV1':'No decay mode eligible for NRV1 coloring'));
 }
 const modeNames={'2B-':'двойной β⁻','2B+':'двойной β⁺','2EC':'двойной электронный захват','B-':'β⁻','B+':'β⁺/EC'};
 const modeNamesEn={'2B-':'double β⁻','2B+':'double β⁺','2EC':'double electron capture','B-':'β⁻','B+':'β⁺/EC'};
 for(const m of x.decay_modes||[]){
  const raw=m.raw||`${m.mode} ${m.branch_pct??'?'}%`;
  const name=(ru?modeNames:modeNamesEn)[m.mode.toUpperCase()];
  const detail=m.possible?(ru?'возможен, не наблюдался':'possible, not observed')
   :m.intensity_unknown?(ru?'наблюдался, доля неизвестна':'observed, branching fraction unknown'):'';
  const channel=name?`${name} (${raw})`:raw;
  parts.push(detail?`${channel}: ${detail}`:channel);
 }
 if(x.abundance){
  const {value,uncertainty,precision}=x.abundance;
  const amount=value.toFixed(precision)+(uncertainty==null?'':` ± ${uncertainty.toFixed(precision)}`);
  parts.push((ru?'Изотопная распространённость: ':'Isotopic abundance: ')+amount+' %');
 }
 if(x.decay_segments?.length>1&&x.decay_segments[0].category==='stable'){
  parts.push(ru?'Чёрная половина — условное обозначение распространённости по правилам NRV1':'Black half marks the presence of abundance data by NRV1 convention');
 }
 if(x.half_life)parts.push(`T½: ${x.half_life}`);
 if(x.decay_schematic)parts.push(x.decay_display_source
  ?(ru?'Пропорции заливки взяты из карты NRV':'Segment proportions follow the NRV chart')
  :(ru?'Соотношение ветвей показано схематически':'Branch proportions shown schematically'));
 if(x.primary_decay)parts.push((ru?'Основной: ':'Primary: ')+x.primary_decay);
 if(x.estimated===true)parts.push(ru?'Оценочная масса':'Estimated mass');
 if(x.decay_modes?.some(m=>m.raw?.includes('#')))parts.push(ru?'Есть оценочные сведения о распаде':'Includes estimated decay data');
 parts.push(x.decay_source?.available?`${x.decay_source.name} · ${x.decay_source.version.slice(0,12)}`:(ru?'Источник распадов недоступен':'Decay source unavailable'));
 return parts.join(' · ');
}
function nuclideLegend(){
 const ru=state.lang==='ru';
 return `<b>${esc(tr('hub_legend'))}</b>`+[['stable',ru?'Стабильный':'Stable'],['alpha','α'],['beta-minus','β−'],['beta-plus','β+/EC'],['sf',ru?'Спонтанное деление':'Spontaneous fission'],['it',ru?'Изомерный переход':'Isomeric transition'],['proton','p'],['neutron','n'],['triton','t'],['two-proton','2p'],['two-neutron','2n'],['unknown',ru?'Нет данных':'Unknown']].map(([c,label])=>`<div class="hub-leg"><i class="nuclide-swatch ${c}"></i>${esc(label)}</div>`).join('');
}

function renderNuclideMap(){
  const root=$("nuclideMapSurface"),items=state.nuclideChartItems;if(!root)return;
  const cell=22,maxN=Math.max(1,...items.map(x=>x.n)),maxZ=Math.max(1,...items.map(x=>x.z));root.style.width=`${(maxN+3)*cell}px`;root.style.height=`${(maxZ+3)*cell}px`;
  const legend=document.getElementById('pickerNuclideLegend');if(legend)legend.innerHTML=nuclideLegend();
  root.innerHTML=items.map(item=>`<button class="nuclide-cell ${decayClass(item)} ${nuclideInk(item)}" style="left:${item.n*cell}px;bottom:${item.z*cell}px;background:${nuclideBaseColor(item)}" title="${esc(nuclideDescription(item))}" aria-label="${esc(nuclideDescription(item))}" onclick="chooseIsotope('${esc(item.label)}')">${nuclidePaint(item)}<span>${esc(String(item.a||""))}</span><b>${esc(String(item.symbol||item.label).replace(/[-\d]/g,""))}</b></button>`).join("");applyNuclideMapTransform();
}
function applyNuclideMapTransform(){const m=state.nuclideMap;$("nuclideMapSurface").style.transform=`translate(${m.x}px,${m.y}px) scale(${m.scale})`;}
function resetNuclideMapView(){state.nuclideMap={...state.nuclideMap,scale:1,x:18,y:18,dragging:false};applyNuclideMapTransform();}
function zoomNuclideMap(factor){const m=state.nuclideMap;m.scale=Math.min(4,Math.max(.35,m.scale*Number(factor||1)));applyNuclideMapTransform();}
function initNuclideBrowser(){
  renderPeriodicTable();const viewport=$("nuclideMapViewport");if(!viewport||viewport.dataset.bound)return;viewport.dataset.bound="1";
  viewport.addEventListener("wheel",event=>{event.preventDefault();const m=state.nuclideMap,rect=viewport.getBoundingClientRect(),old=m.scale,next=Math.min(4,Math.max(.35,old*(event.deltaY<0?1.12:.89))),px=event.clientX-rect.left,py=event.clientY-rect.top;m.x=px-(px-m.x)*next/old;m.y=py-(py-m.y)*next/old;m.scale=next;applyNuclideMapTransform();},{passive:false});
  viewport.addEventListener("pointerdown",event=>{const m=state.nuclideMap;m.dragging=true;m.startX=event.clientX-m.x;m.startY=event.clientY-m.y;viewport.setPointerCapture(event.pointerId)});
  viewport.addEventListener("pointermove",event=>{const m=state.nuclideMap;if(!m.dragging)return;m.x=event.clientX-m.startX;m.y=event.clientY-m.startY;applyNuclideMapTransform()});
  viewport.addEventListener("pointerup",()=>state.nuclideMap.dragging=false);viewport.addEventListener("pointercancel",()=>state.nuclideMap.dragging=false);
  viewport.addEventListener("keydown",event=>{const step=30;if(event.key==="+"){zoomNuclideMap(1.2);event.preventDefault();}else if(event.key==="-"){zoomNuclideMap(.83);event.preventDefault();}else if(event.key==="ArrowLeft"){state.nuclideMap.x+=step;event.preventDefault();}else if(event.key==="ArrowRight"){state.nuclideMap.x-=step;event.preventDefault();}else if(event.key==="ArrowUp"){state.nuclideMap.y+=step;event.preventDefault();}else if(event.key==="ArrowDown"){state.nuclideMap.y-=step;event.preventDefault();}applyNuclideMapTransform();});
  $("elementQuery")?.addEventListener("keydown",event=>{if(event.key==="Enter"){event.preventDefault();resolveElement();}});
  document.addEventListener("keydown",event=>{if(event.key==="Escape"&&!$("nuclideModal").classList.contains("hidden"))closeModal("nuclideModal");});
}
async function resolveElement(){
  const query=val("elementQuery").trim();if(!query)return;$("isotopeChoicePane").classList.remove("hidden");$("isotopeChoices").innerHTML=`<div class="map-loading">${esc(tr("checking"))}</div>`;
  try{const d=await api("/input/resolve",{method:"POST",body:JSON.stringify({value:query,role:isotopeRole,use_llm:true,locale:state.lang})});const choices=d.candidates||(d.nucleus?[d.nucleus]:[]);$("isotopeChoiceTitle").textContent=`${tr("available_isotopes")}: ${query}`;$("isotopeChoices").innerHTML=choices.map(x=>`<button type="button" onclick="chooseIsotope('${esc(x.normalized)}')"><b>${esc(x.compact||x.normalized)}</b><small>${esc(x.stability||x.half_life||"")}</small></button>`).join("")||`<div class="notice">${esc(d.message||tr("no_choices"))}</div>`;requestAnimationFrame(()=>$("isotopeChoices")?.querySelector("button")?.focus());}catch(e){$("isotopeChoices").innerHTML=`<div class="notice">${esc(e.message)}</div>`;toast(e.message)}
}
async function chooseIsotope(value){
  const destination=state.nuclideDestination||(isotopeRole==="projectile"?"wsProjectile":"wsTarget");if($(destination))$(destination).value=value;closeModal("nuclideModal");
  if(destination.startsWith("exp")){if(isotopeRole==="projectile")$("expProjectile").value=value;else $("expTarget").value=value;return;}
  syncWorkspaceFields();scheduleInitialPotential();await refreshParticipantGeometry();
}

function autofitQualityValue(trial){const q=trial.after_quality||trial.quality||trial.before_quality||{};for(const key of ["chi2_per_point","chi2","weighted_rmse","rmse","robust_score"]){const value=Number(q[key]);if(Number.isFinite(value))return value;}return Number.POSITIVE_INFINITY;}
function setAutofitSort(value){state.autofitSort=value||"chi2_asc";renderAutofitTrialList();}
function orderedAutofitIndices(){const indices=state.autofitTrials.map((_,index)=>index);if(state.autofitSort==="chi2_asc")indices.sort((a,b)=>autofitQualityValue(state.autofitTrials[a])-autofitQualityValue(state.autofitTrials[b])||a-b);return indices;}
function renderAutofitTrialList(){
  const ordered=orderedAutofitIndices();$("autofitTrialList").innerHTML=ordered.map((index,rank)=>{const trial=state.autofitTrials[index],q=trial.after_quality||trial.quality||trial.before_quality||{},stage=trial.stage?.name||trial.stage?.id||trial.trial_kind,accepted=trial.comparison?.accepted,drift=resolvedDriftAssessment(trial);return `<button class="selection-item ${state.selectedAutofitTrial===index?"active":""}" onclick="selectAutofitTrial(${index})"><span class="trial-rank">${rank+1}</span><b>${esc(trial.omp_selection?.name||trial.candidate?.name||trial.candidate_id||"OMP")}</b><small>${esc(stage||"")} · χ²/N ${fmt(q.chi2_per_point??q.chi2??q.rmse)}${accepted===undefined?"":` · ${accepted?esc(tr("accepted")):esc(tr("rejected"))}`}${drift.severity?` · ${esc(tr(`drift_${drift.severity}`))}`:""}</small></button>`}).join("")||`<div class="empty">${esc(state.activeOpticalJob?tr("workflow_running"):tr("no_trials"))}</div>`;
}
function numericalProtocolHtml(trial){
  const protocol=trial.numerical_protocol||trial.calculation?.numerical_protocol||trial.calculation?.fit?.numerical_protocol;if(!protocol)return "";
  const attempts=protocol.attempts||protocol.fit_attempt?.attempts||[];const convergence=protocol.baseline_convergence||protocol;
  const rows=attempts.map(item=>`<tr><td>${esc(item.attempt)}</td><td>${esc(item.action||"—")}</td><td>${fmt(item.radial_step_fm)}</td><td>${fmt(item.rmax_fm)}</td><td>${esc(item.status||"—")}</td></tr>`).join("");
  const fitted=protocol.fitted_solution_convergence||{};
  const fittedLine=Object.keys(fitted).length?`<div class="notice"><b>Fitted solution h/2:</b> ${fitted.convergence_checked?(fitted.converged?"converged":"not converged"):"not checked"} · max Δ=${fmt(fitted.maximum_relative_curve_change)} · ${esc(fitted.decision||fitted.convergence_error||"")}</div>`:"";
  return `<details class="numerical-protocol"><summary>${esc(tr("numerical_protocol"))}</summary>${rows?`<table><thead><tr><th>#</th><th>Action</th><th>h, fm</th><th>Rmax, fm</th><th>Status</th></tr></thead><tbody>${rows}</tbody></table>`:""}<div class="notice"><b>Starting OMP h/2:</b> ${convergence.convergence_checked?(convergence.converged?"converged":"not converged"):"not checked"} · max Δ=${fmt(convergence.maximum_relative_curve_change)} · ${esc(convergence.decision||"")}</div>${fittedLine}</details>`;
}
function opticalInputMap(){return {real_form:"realForm",imaginary_form:"imagForm",solver_mode:"solverMode",v0:"v0",r0:"r0",a:"a0",surface_v0:"surfaceV0",surface_w0:"surfaceW0",surface_real_r0:"surfaceRealR0",surface_real_a:"surfaceRealA",surface_imag_r0:"surfaceImagR0",surface_imag_a:"surfaceImagA",w0:"w0",imag_r0:"imagR0",imag_a:"imagA",projectile_radius_r0:"projectileRadiusR0",target_radius_r0:"targetRadiusR0",coulomb_r0:"coulombR0",projectile_spin:"projectileSpin",spin_orbit_v0:"soV0",spin_orbit_w0:"soW0",spin_orbit_real_r0:"soR0",spin_orbit_real_a:"soA",rmax:"rmax",radial_step:"radialStep",lcut:"lcut",lmax:"lmax",output_angle_min_deg:"angleMin",output_angle_max_deg:"angleMax",output_angle_step_deg:"angleStep"};}
function applyOpticalPayloadToCalculator(payload,{preview=true,initial=false}={}){
  if(!initial)clearInitialPotential();
  if(payload?.external_calculator){
    const solver="external:"+payload.external_calculator.calculator_id;
    if(calculatorProfiles.has(solver)){
      $("solverMode").value=solver;
      renderCalculatorFields(payload.external_calculator);
    }
    return;
  }
  // Optional radii/diffuseness use the same fallback values as the solver.
  const fallback={imag_r0:'r0',imag_a:'a',surface_real_r0:'surface_r0',surface_real_a:'surface_a',surface_imag_r0:'surface_r0',surface_imag_a:'surface_a',spin_orbit_real_r0:'spin_orbit_r0',spin_orbit_real_a:'spin_orbit_a'};
  Object.entries(opticalInputMap()).forEach(([key,id])=>{const value=payload?.[key]??(fallback[key]?payload?.[fallback[key]]:payload?.[key]);if(value!==undefined&&$(id))setOpticalField(id,id==="solverMode"?manualSolverMode(value):value)});
  if(initial&&payload.projectile_spin==null)setOpticalField("projectileSpin","");
  updateComponentStates();updateGeometryReadout();if(preview){state.potentialChartMode='preview';schedulePotentialPreview(0);}
}
function applyAutofitStartingParameters(index){const trial=state.autofitTrials[index]||{},starting=trial.starting_parameters||trial.stage_input_parameters||trial.parameters||trial.calculation?.requested_input||trial.calculation?.input;if(!starting)return toast(tr("no_data"));applyOpticalPayloadToCalculator(starting);closeModal("autofitModal");showPage("optical");toast(tr("starting_parameters_loaded"));}
function openAutofitDetails(){
  if(!state.autofitTrials.length&&!state.activeOpticalJob)return toast(tr("no_trials"));$("autofitModalTitle").textContent=tr("autofit_intermediate");$("autofitSort").value=state.autofitSort||"chi2_asc";$("autofitModal").classList.remove("hidden");renderAutofitTrialList();if(state.autofitTrials.length)selectAutofitTrial(orderedAutofitIndices()[0]);else{$("autofitTrialDetail").innerHTML=`<div class="notice">${esc(tr("workflow_running"))}</div>`;$("autofitCrossChart").innerHTML="";$("autofitPotentialChart").innerHTML="";}
}
function selectAutofitTrial(index){
  state.selectedAutofitTrial=index;renderAutofitTrialList();const trial=state.autofitTrials[index]||{},calc=trial.calculation||{},q=trial.after_quality||trial.quality||trial.before_quality||{},params=trial.selected_parameters||trial.stage?.parameters||[],reason=trial.comparison?.reason||trial.error||"",selection=trial.omp_selection||calc.omp_selection||{},norm=calc.fit?.normalization_diagnostics||{};
  const rows=[[tr("global_omp"),selection.name||trial.candidate?.name||trial.candidate_id||"OMP"],[tr("source"),selection.source||trial.candidate?.source||"—"],[tr("real_form"),selection.real_form||calc.input?.real_form||"—"],[tr("imag_form"),selection.imaginary_form||calc.input?.imaginary_form||"—"],[tr("reference"),selection.reference||trial.candidate?.reference||"—"],[tr("agent_variant"),trial.agent_variant||"—"]];if(fitNormalizationEnabled(calc.fit||{}))rows.push([tr("normalization"),norm.fitted_scale??calc.metrics?.normalization_after]);
  const fixed=trial.parameters_fixed_at_bounds||[],starting=trial.starting_parameters||trial.stage_input_parameters||trial.parameters||calc.input||{};const applicability=trial.applicability||trial.candidate?.applicability||{};const applicabilityNotice=applicability.hard_incompatible?`<div class="notice">This OMP is incompatible with the selected projectile and was not calculated.</div>`:"";$("autofitTrialDetail").innerHTML=`<div class="autofit-detail-actions"><button class="accent" ${Object.keys(starting).length?"":"disabled"} onclick="applyAutofitStartingParameters(${index})">${esc(tr("load_starting_parameters"))}</button><span class="pill">χ²/N ${fmt(q.chi2_per_point??q.chi2??q.rmse)}</span></div><h3>${esc(selection.name||trial.candidate_id||"OMP")}</h3>${summaryTableHtml(rows)}<p><b>${esc(tr("parameters_used"))}:</b> ${esc(params.join(", ")||"—")}</p>${fixed.length?`<p><b>${esc(tr("bound_parameters"))}:</b> ${esc(fixed.join(", "))}</p>`:""}${applicabilityNotice}${trial.agent_variant_reason?`<div class="notice">${esc(localizedText(trial.agent_variant_reason))}</div>`:""}${agentActionsHtml(trial.agent_actions||[])}${reason?`<div class="notice">${esc(localizedText(reason))}</div>`:""}${numericalProtocolHtml(trial)}${driftNoticeHtml(trial)}${physicalNoticeHtml(trial)}${normalizationNoticeHtml(calc)}${Object.keys(starting).length?opticalParameterMatrixHtml(starting,calc.fit?.parameters||{}):`<div class="notice">No parameter table is available because this candidate was not evaluated.</div>`}${qualityMetrics(q)}`;
  const series=opticalSeriesForDisplay(calc);drawCrossSection("autofitCrossChart",series.angles_deg||[],series.experimental||[],series.experimental_uncertainty||[],series.calculated_before||[],series.calculated_after||[],{yLabel:opticalObservableLabel(series.observable),experimentalAngles:series.experimental_angles_deg||series.angles_deg});drawPotential("autofitPotentialChart",calc.potential,calc.potential_after);
}

/* NRV 2.6.0 — Main Hub --------------------------------------------------- */
Object.assign(I18N.en, {
  hub_new:"New chat", hub_chat_label:"NRV chat", hub_quick:"Quick access", hub_attach:"Attach data", hub_units:"Attachment units", hub_units_file:"Units from file", hub_reset_confirm:"Start a new chat? The conversation and draft will be cleared.", hub_file_limit:"Maximum attachment size: 10 MB", nav_beta_decay:"Beta decay / electron capture",
  nav_hub:"Main hub", nav_alpha_decay:"Alpha decay", hub_beta_heading:"Beta decay and electron capture", hub_subtitle:"Describe the task in your own words — the router will choose the right NRV section.",
  hub_menu:"Sections", hub_close:"Close", hub_home:"Hub", hub_send:"Send", hub_placeholder:"For example: find elastic-scattering data for p + Sn-120 at 30 MeV, or explain where to look at Na-22 properties.",
  hub_greeting:"Describe what you want to investigate. Technical notation is optional — I can route colloquial requests too.",
  hub_open_section:"Open section", hub_use_reaction:"Use recognized reaction", hub_router:"Agent router", hub_confidence:"route confidence",
  hub_recent_context:"Current context", hub_quick_map:"Open nuclide map", hub_quick_elastic:"Elastic scattering", hub_quick_data:"Experimental data", hub_quick_kb:"Knowledge base",
  hub_placeholder_title:"Section prepared", hub_placeholder_body:"This section is intentionally a placeholder in the first hub release. The router already recognizes it, so the working implementation can be connected without changing the navigation contract.",
  hub_map:"Nuclide map", hub_map_hint:"Wheel to zoom · drag empty space to pan · click a nuclide for full information · hover for a quick card",
  hub_map_reset:"Reset", hub_map_search:"Find nuclide", hub_map_search_ph:"e.g. Pb-214", hub_legend:"Legend", hub_stable:"stable", hub_radioactive:"radioactive", hub_estimated:"estimated",
  hub_card_identity:"Nucleus", hub_card_binding:"Binding energy", hub_card_geometry:"Radius & deformation", hub_card_levels:"Excited states", hub_card_decays:"Known and possible decays", hub_card_q:"Q-values", hub_card_sources:"Sources / provenance", hub_raw:"Raw NRV card",
  hub_loading:"Loading…", hub_no_data:"No data in the current local source", hub_back:"Back to hub", hub_open_current:"Open working tool", hub_route_reason:"Why this route",
  hub_groups_nuclear_properties:"Nuclear properties", hub_groups_nuclear_models:"Nuclear models", hub_groups_nuclear_decays:"Nuclear decays", hub_groups_nuclear_reactions:"Nuclear reactions", hub_groups_research_tools:"Research tools"
});
Object.assign(I18N.ru, {
  hub_new:"Новый чат", hub_chat_label:"Чат НРВ", hub_quick:"Быстрый доступ", hub_attach:"Прикрепить данные", hub_units:"Единицы вложения", hub_units_file:"Единицы из файла", hub_reset_confirm:"Начать новый чат? Переписка и черновик будут очищены.", hub_file_limit:"Максимальный размер файла — 10 МБ", nav_beta_decay:"Бета-распад / электронный захват",
  nav_hub:"Главный хаб", nav_alpha_decay:"Альфа-распад", hub_beta_heading:"Бета-распад и электронный захват", hub_subtitle:"Опишите задачу своими словами — агент-маршрутизатор выберет подходящий раздел НРВ.",
  hub_menu:"Разделы", hub_close:"Закрыть", hub_home:"Хаб", hub_send:"Отправить", hub_placeholder:"Например: найди данные по упругому рассеянию p + Sn-120 при 30 МэВ или покажи свойства Na-22.",
  hub_greeting:"Опишите, что хотите исследовать. Строгая техническая формулировка не обязательна — разговорный запрос тоже можно использовать.",
  hub_open_section:"Открыть раздел", hub_use_reaction:"Использовать распознанную реакцию", hub_router:"Агент-маршрутизатор", hub_confidence:"уверенность маршрута",
  hub_recent_context:"Текущий контекст", hub_quick_map:"Открыть карту ядер", hub_quick_elastic:"Упругое рассеяние", hub_quick_data:"Экспериментальные данные", hub_quick_kb:"База знаний",
  hub_placeholder_title:"Раздел подготовлен", hub_placeholder_body:"В первой версии хаба этот раздел оставлен заглушкой по ТЗ. Маршрутизатор уже его распознаёт, поэтому рабочий модуль позже подключается без переделки навигации.",
  hub_map:"Карта ядер", hub_map_hint:"Колесо — масштаб · тянуть пустое место — перемещение · щелчок по изотопу — полная карточка · наведение — краткая подсказка",
  hub_map_reset:"Сбросить", hub_map_search:"Найти нуклид", hub_map_search_ph:"например Pb-214", hub_legend:"Расшифровка", hub_stable:"стабильный", hub_radioactive:"радиоактивный", hub_estimated:"оценочный",
  hub_card_identity:"Ядро", hub_card_binding:"Энергия связи", hub_card_geometry:"Радиус и деформация", hub_card_levels:"Возбуждённые состояния", hub_card_decays:"Известные и возможные распады", hub_card_q:"Q-values", hub_card_sources:"Источники / происхождение", hub_raw:"Полная карточка NRV",
  hub_loading:"Загрузка…", hub_no_data:"В текущем локальном источнике данных нет", hub_back:"Назад в хаб", hub_open_current:"Открыть рабочий инструмент", hub_route_reason:"Почему выбран этот раздел",
  hub_groups_nuclear_properties:"Ядерные свойства", hub_groups_nuclear_models:"Ядерные модели", hub_groups_nuclear_decays:"Ядерные распады", hub_groups_nuclear_reactions:"Ядерные реакции", hub_groups_research_tools:"Инструменты исследования"
});

state.hub = state.hub || {
  sections:null, messages:[], lastRoute:null, generation:0, nuclides:[], cardPanel:null,
  map:{scale:1,x:24,y:24,dragging:false,startX:0,startY:0}, hoverTimer:null
};

function hubCss(){return `
#hub.page{padding:0;min-height:calc(100vh - 24px);background:${palette.cream};}
.hub-shell{min-height:calc(100vh - 24px);display:flex;flex-direction:column;gap:18px;padding:24px 26px 30px;position:relative;overflow:hidden}
.hub-soft-btn,.hub-primary-btn{border:1px solid rgba(13,58,53,.18);border-radius:12px;padding:10px 14px;font:inherit;cursor:pointer}.hub-soft-btn{background:#fff;color:${palette.deep}}.hub-primary-btn{background:${palette.deep};color:white;border-color:${palette.deep}}.hub-soft-btn:hover,.hub-primary-btn:hover{transform:translateY(-1px)}
 .hub-card{background:rgba(255,255,255,.9);border:1px solid rgba(13,58,53,.12);border-radius:18px;box-shadow:0 12px 35px rgba(13,58,53,.06)}
.hub-msg{max-width:84%;padding:12px 14px;border-radius:15px;line-height:1.5;white-space:pre-wrap}.hub-msg.user{align-self:flex-end;background:${palette.deep};color:white;border-bottom-right-radius:5px}.hub-msg.assistant{align-self:flex-start;background:#f2f4ef;color:#263a35;border-bottom-left-radius:5px}.hub-msg small{display:block;opacity:.68;margin-top:7px}.hub-msg-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.hub-msg-actions button{border:1px solid rgba(13,58,53,.18);background:white;color:${palette.deep};border-radius:9px;padding:7px 9px;cursor:pointer}
.hub-stage{display:none;min-height:640px}.hub-stage.active{display:block}.hub-home.hidden{display:none}.hub-stage-head{display:flex;justify-content:space-between;gap:14px;align-items:center;margin-bottom:12px}.hub-stage-head h2{margin:0;color:${palette.deep}}.hub-stage-body{min-height:580px}.hub-placeholder-card{padding:28px;display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:24px}.hub-placeholder-card h2{margin:0 0 10px;color:${palette.deep};font-size:30px}.hub-placeholder-card p{color:#536560;line-height:1.6}.hub-placeholder-mark{border-radius:18px;background:linear-gradient(145deg,${palette.deep},${palette.green});color:white;padding:22px;display:flex;align-items:flex-end;min-height:180px;font-size:18px;font-weight:700}
.hub-drawer-backdrop{position:fixed;inset:0;background:rgba(10,30,27,.18);z-index:9996;opacity:0;pointer-events:none;transition:.18s}.hub-drawer-backdrop.open{opacity:1;pointer-events:auto}.hub-drawer{position:fixed;left:0;top:0;bottom:0;width:min(410px,90vw);z-index:9997;background:${palette.cream};box-shadow:18px 0 44px rgba(13,58,53,.18);transform:translateX(-105%);transition:.22s;display:flex;flex-direction:column}.hub-drawer.open{transform:translateX(0)}.hub-drawer-head{padding:19px 20px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid rgba(13,58,53,.1)}.hub-drawer-head b{color:${palette.deep};font-size:18px}.hub-drawer-scroll{overflow:auto;padding:12px 14px 24px}.hub-group{border-bottom:1px solid rgba(13,58,53,.08);padding:8px 0}.hub-group summary{cursor:pointer;font-weight:750;color:${palette.deep};padding:9px 8px}.hub-group-items{display:grid;gap:5px;padding:3px 0 9px}.hub-group-items button{border:0;background:transparent;text-align:left;padding:9px 10px;border-radius:9px;color:#364a45;cursor:pointer}.hub-group-items button:hover{background:rgba(39,97,82,.08);color:${palette.deep}}.hub-group-items button small{display:block;color:#7a8984;margin-top:3px}
.hub-map-card{position:relative;overflow:hidden;height:650px;border-radius:18px;border:1px solid rgba(13,58,53,.12);background:linear-gradient(#fff,#fbfcfa)}.hub-map-toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 12px;border-bottom:1px solid rgba(13,58,53,.09);background:rgba(255,255,255,.96);position:relative;z-index:5}.hub-map-toolbar input{width:180px;border:1px solid rgba(13,58,53,.18);border-radius:9px;padding:8px 10px}.hub-map-viewport{height:594px;position:relative;overflow:hidden;cursor:grab;touch-action:none;background-image:linear-gradient(rgba(13,58,53,.035) 1px,transparent 1px),linear-gradient(90deg,rgba(13,58,53,.035) 1px,transparent 1px);background-size:24px 24px}.hub-map-viewport.dragging{cursor:grabbing}.hub-map-surface{position:absolute;transform-origin:0 0;inset:0 auto auto 0;will-change:transform}.hub-nuclide{position:absolute;width:23px;height:23px;padding:0;border:1px solid rgba(13,58,53,.2);border-radius:4px;font-size:8px;line-height:8px;color:#19362f;cursor:pointer;display:flex;flex-direction:column;align-items:center;justify-content:center;box-shadow:0 1px 2px rgba(13,58,53,.08)}.hub-nuclide b{font-size:8px}.hub-nuclide.stable{background:#cfe1b9}.hub-nuclide.alpha{background:#f3d5a4}.hub-nuclide.beta-minus{background:#b9d7ea}.hub-nuclide.beta-plus{background:#efc1c8}.hub-nuclide.proton{background:#dfc9ee}.hub-nuclide.radioactive{background:#eadfbd}.hub-nuclide.estimated{background:#eceee9;border-style:dashed}.hub-map-legend{position:absolute;right:14px;top:64px;z-index:6;background:rgba(255,255,255,.94);border:1px solid rgba(13,58,53,.14);border-radius:12px;padding:10px 12px;box-shadow:0 8px 24px rgba(13,58,53,.08);font-size:12px}.hub-map-legend b{display:block;margin-bottom:7px;color:${palette.deep}}.hub-leg{display:flex;align-items:center;gap:7px;margin:5px 0}.hub-leg i{width:12px;height:12px;border-radius:3px;border:1px solid rgba(13,58,53,.18)}
.hub-tooltip{position:fixed;z-index:10020;width:260px;background:#fff;border:1px solid rgba(13,58,53,.16);border-radius:12px;padding:12px;box-shadow:0 14px 40px rgba(13,58,53,.16);pointer-events:none}.hub-tooltip.hidden{display:none}.hub-tooltip h4{margin:0 0 8px;color:${palette.deep}}.hub-tooltip dl{display:grid;grid-template-columns:1fr auto;gap:5px 10px;margin:0;font-size:12px}.hub-tooltip dt{color:#65756f}.hub-tooltip dd{margin:0;font-weight:650;color:#2a403a;text-align:right}
@media(max-width:980px){.hub-placeholder-card{grid-template-columns:1fr}.hub-nuclide-content{grid-template-columns:1fr}.hub-data-card.wide{grid-column:auto}.hub-shell{padding:18px 14px 24px}}

/* NRV 2.6.7 map ergonomics */
.hub-map-card{height:min(90vh,1040px)}.hub-map-viewport{height:calc(100% - 56px);user-select:none;-webkit-user-select:none;touch-action:none}
.hub-map-surface{transform-origin:0 0;user-select:none;-webkit-user-select:none}.hub-nuclide{user-select:none;-webkit-user-select:none}
.hub-map-card:fullscreen{height:100vh;border:0;border-radius:0;background:#FBF6F0}.hub-map-card:fullscreen .hub-map-viewport{height:calc(100vh - 58px)}
.hub-map-toolbar button{white-space:nowrap}.hub-map-placeholder{display:grid;place-items:center;min-height:100%;text-align:center;color:#526660}
.hub-map-preview{width:min(88%,980px);height:auto;max-height:72vh;opacity:.85}.hub-map-hint{font-size:12px;padding:12px}
`;}

function initMainHub(){
  if($("hub"))return;
  const style=document.createElement("style");style.id="nrvHubStyles";style.textContent=hubCss();document.head.appendChild(style);
  const tabs=$("tabs");if(tabs){
    const navButton=(id,label,activate)=>{
      const button=document.createElement("button");
      button.id=id;button.type="button";button.dataset.i18n=label;button.textContent=tr(label);
      button.addEventListener("click",activate);
      return button;
    };
    const home=navButton("nrvHomeNavButton","nav_hub",()=>{showPage("hub");hubBackHome();});
    home.dataset.page="hub";
    const map=navButton("nrvMapNavButton","hub_map",()=>openHubSection("nuclide_map"));
    const alpha=navButton("nrvAlphaNavButton","nav_alpha_decay",()=>openHubSection("alpha_decay"));
    const beta=navButton("nrvBetaNavButton","nav_beta_decay",()=>openHubSection("beta_decay"));
    tabs.prepend(home,map,alpha,beta);
    const sections=navButton("nrvSectionsNavButton","hub_menu",openHubDrawer);
    sections.setAttribute("aria-controls","hubDrawer");sections.setAttribute("aria-expanded","false");
    tabs.append(sections);
  }
  const firstPage=document.querySelector(".page"),host=firstPage?.parentElement;if(!host)return;
  const page=document.createElement("section");page.id="hub";page.className="page";page.dataset.view="home";page.innerHTML=hubShellHtml();host.insertBefore(page,firstPage);
  const backdrop=document.createElement("div");backdrop.id="hubDrawerBackdrop";backdrop.className="hub-drawer-backdrop";backdrop.addEventListener("click",closeHubDrawer);document.body.appendChild(backdrop);
  const drawer=document.createElement("aside");drawer.id="hubDrawer";drawer.className="hub-drawer";drawer.inert=true;drawer.setAttribute("aria-labelledby","hubDrawerTitle");drawer.innerHTML=`<div class="hub-drawer-head"><b id="hubDrawerTitle" data-i18n="hub_menu">${esc(tr("hub_menu"))}</b><button class="hub-soft-btn" type="button" data-hub-label="hub_close" aria-label="${esc(tr("hub_close"))}" onclick="closeHubDrawer()">×</button></div><div id="hubDrawerScroll" class="hub-drawer-scroll"><div class="muted">${esc(tr("hub_loading"))}</div></div>`;document.body.appendChild(drawer);
  document.addEventListener("keydown",event=>{if(event.key==="Escape"&&drawer.classList.contains("open"))closeHubDrawer();});
  const tip=document.createElement("div");tip.id="hubTooltip";tip.className="hub-tooltip hidden";document.body.appendChild(tip);
  state.hub.cardPanel=window.nrvNuclidePanel({
    request:api,language:()=>state.lang,changeLanguage:toggleLanguage,
    selectAction:(action,label)=>action==="alpha"?openAlphaFromNuclide(label):openBetaFromNuclide(label),
  });
  bindHubEvents();restoreHubMessages();renderHubMessages();loadHubSections();showPage("hub");restoreHubResearch();
}

function hubShellHtml(){
  const backButton=`<button class="hub-soft-btn" type="button" onclick="hubBackHome()"><span aria-hidden="true">←</span> <span data-i18n="hub_back">${esc(tr("hub_back"))}</span></button>`;
  return `
<div class="hub-shell">
  <header class="hub-toolbar">
    <h1 class="hub-toolbar-title" data-view="home" data-i18n="hub_home">${esc(tr("hub_home"))}</h1>
    <h1 class="hub-toolbar-title" data-view="alpha_decay" data-i18n="nav_alpha_decay">${esc(tr("nav_alpha_decay"))}</h1>
    <h1 class="hub-toolbar-title" data-view="beta_decay" data-i18n="hub_beta_heading">${esc(tr("hub_beta_heading"))}</h1>
    <div class="hub-toolbar-actions">
      <div class="hub-toolbar-back">${backButton}</div>
      <button id="hubNewChat" class="hub-soft-btn" type="button"><span aria-hidden="true">＋</span> <span data-i18n="hub_new">${esc(tr("hub_new"))}</span></button>
    </div>
  </header>
  <div id="hubHomeView" class="hub-home"><div class="hub-grid">
    <article class="hub-card hub-chat" aria-label="${esc(tr("hub_chat_label"))}" data-hub-label="hub_chat_label">
      <div id="hubMessages" class="hub-messages" tabindex="0" aria-label="${esc(tr("hub_chat_label"))}" data-hub-label="hub_chat_label"></div>
      <div id="hubRouterStatus" class="hub-chat-status" role="status"></div>
      <div class="hub-composer">
        <textarea id="hubInput" data-hub-label="hub_router" aria-label="${esc(tr("hub_router"))}" data-i18n-placeholder="hub_placeholder" placeholder="${esc(tr("hub_placeholder"))}"></textarea>
        <div class="hub-attachment-tools">
          <select id="hubFileUnit" data-hub-label="hub_units" aria-label="${esc(tr("hub_units"))}"><option value="" data-i18n="hub_units_file">${esc(tr("hub_units_file"))}</option><option>mb/sr</option><option>b/sr</option><option>ub/sr</option><option value="1">σ/σR</option></select>
          <button id="hubAttach" class="hub-soft-btn" type="button" data-hub-label="hub_attach" aria-label="${esc(tr("hub_attach"))}">
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M9 15.5l7-7a2.1 2.1 0 0 0-3-3l-8 8a4.2 4.2 0 0 0 6 6l8-8a6.2 6.2 0 0 0-8.8-8.8l-7 7"/></svg><span data-i18n="hub_attach">${esc(tr("hub_attach"))}</span>
          </button>
          <input id="hubAttachment" type="file" accept=".csv,.txt,.json,.xlsx" hidden>
        </div>
        <button id="hubSend" class="hub-primary-btn" type="button" data-i18n="hub_send">${esc(tr("hub_send"))}</button>
      </div>
    </article>
  </div></div>
  <div id="hubStage" class="hub-stage"><div class="hub-stage-head hub-stage-navigation"><div class="hub-stage-back">${backButton}</div><div id="hubStageActions"></div></div><div id="hubStageBody" class="hub-stage-body"></div></div>
</div>`;}

function bindHubEvents(){
  $("hubSend").addEventListener("click",sendHubMessage);
  $("hubNewChat").addEventListener("click",resetHubChat);
  $("hubAttach").addEventListener("click",()=> $("hubAttachment").click());
  $("hubAttachment").addEventListener("change",uploadHubAttachment);
  const feed=$("hubMessages");
  let follow=true;
  feed.addEventListener("scroll",()=>{follow=feed.scrollHeight-feed.clientHeight-feed.scrollTop<24;},{passive:true});
  new ResizeObserver(()=>{if(follow&&feed.clientHeight)feed.scrollTop=feed.scrollHeight;}).observe(feed);
  window.visualViewport?.addEventListener("resize",()=>{
    const view=window.visualViewport;
    const height=view.scale===1&&view.height<window.innerHeight-80?Math.round(view.height)+"px":"";
    $("hub").style.setProperty("--hub-visible-height",height);
  });
  feed.addEventListener("change",event=>{
    const message=state.hub.messages[Number(event.target.closest("[data-hub-index]")?.dataset.hubIndex)];
    if(message?.plan?.standard)changeHubResearchControl(message,event.target);
  });
  $("hubMessages")?.addEventListener("click", event => {
    const button=event.target.closest("button[data-hub-action]");
    if(!button)return;
    const index=Number(button.closest("[data-hub-index]")?.dataset.hubIndex);
    const message=state.hub.messages[index];
    if(!message)return;
    switch(button.dataset.hubAction){
      case "section":
        if(/^[a-z0-9_-]+$/i.test(message.route?.id||""))openHubSection(message.route.id);
        break;
      case "reaction": if(message.reaction)applyHubReaction(index); break;
      case "nuclide": if(typeof message.notation==="string")openHubNuclide(message.notation,{preview:message.data?.card_preview,origin:button}); break;
      case "dataset": useHubDataset(index,Number(button.dataset.hubDataset)); break;
      case "confirm-plan": void (message.plan?.standard?confirmHubResearch(message):confirmHubPlan(message)); break;
      case "research-mode": void updateHubResearchChoice(message,"mode",{mode:button.dataset.mode}); break;
      case "research-omp-choice": void updateHubResearchChoice(message,"omp-choice",{candidate_id:button.dataset.candidateId}); break;
      case "research-omp-preview": showHubPlanOmpPreview(message,button.closest(".hub-omp-view"),button.dataset.candidateId); break;
      case "research-dataset-preview": void paintHubPlanDataset(message,button.closest(".hub-dataset-view"),button.dataset.datasetKey); break;
      case "research-dataset-choice": void chooseHubResearchDataset(message,button); break;
      case "research-continue": void continueHubResearch(message); break;
      case "research-channel": void sendHubMessage(button.textContent.trim()); break;
      case "research-calculator": void openHubResearchCalculator(message,button); break;
      case "research-cancel": {
        const plan=message.plan;
        button.disabled=true;
        void api(`/hub/plans/${encodeURIComponent(plan.id)}/jobs/${encodeURIComponent(plan.job_id)}/cancel`,{
          method:"POST",body:JSON.stringify({conversation_id:state.hub.conversationId,revision:plan.revision}),
        }).catch(error=>toast(error.message)).finally(()=>{button.disabled=false;});
        break;
      }
      case "resume-plan": {
        const checkpoint=(message.checkpoints||[]).find(item=>item.id===button.dataset.workflowId);
        if(checkpoint)void resumeHubCheckpoint(message,checkpoint);
        break;
      }
      case "plan-dataset":
        void openHubPlanDataset(message,button);
        break;
      case "plan-step":
        message.planOpenStep=button.getAttribute("aria-expanded")==="true"?"":button.dataset.planStep;
        saveHubMessages();
        renderHubMessages();
        break;
      case "edit-plan": {
        const editor=button.closest(".hub-plan").querySelector(".hub-plan-editor");
        if(!editor){$("hubInput").focus();break;}
        editor.hidden=!editor.hidden;
        button.setAttribute("aria-expanded",String(!editor.hidden));
        if(!editor.hidden)editor.elements.projectile.focus();
        break;
      }
      case "cancel-reaction-edit": {
        const editor=button.form;
        const toggle=editor.closest(".hub-plan").querySelector('[data-hub-action="edit-plan"]');
        editor.reset();
        editor.querySelector("[role=alert]").textContent="";
        toggle.click();
        toggle.focus();
        break;
      }
      case "cancel-plan": void discardHubPlan(message); break;
    }
  });
  $("hubMessages")?.addEventListener("change",event=>{
    const choice=event.target.closest('input[data-hub-action="research-dataset-choice"]');
    if(!choice?.checked)return;
    const message=state.hub.messages[Number(choice.closest("[data-hub-index]")?.dataset.hubIndex)];
    if(message)void chooseHubResearchDataset(message,choice);
  });
  $("hubMessages")?.addEventListener("submit",event=>{
    const editor=event.target.closest(".hub-plan-editor");
    if(!editor)return;
    event.preventDefault();
    const message=state.hub.messages[Number(editor.closest("[data-hub-index]")?.dataset.hubIndex)];
    if(message)void editHubReaction(message,editor);
  });
  $("hubInput")?.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendHubMessage();}});
}
function openHubDrawer(){
  const drawer=$("hubDrawer");
  if(!drawer)return;
  drawer.inert=false;
  drawer.classList.add("open");$("hubDrawerBackdrop").classList.add("open");
  $("nrvSectionsNavButton").setAttribute("aria-expanded","true");
  drawer.querySelector("button").focus();
}
function closeHubDrawer(){
  const drawer=$("hubDrawer");
  if(!drawer?.classList.contains("open"))return;
  drawer.classList.remove("open");$("hubDrawerBackdrop").classList.remove("open");
  drawer.inert=true;
  const opener=$("nrvSectionsNavButton");
  opener.setAttribute("aria-expanded","false");opener.focus();
}
function hubBackHome(){state.alphaDecay.controller?.abort();state.alphaDecay.sequence=(state.alphaDecay.sequence||0)+1;state.betaDecay.controller?.abort();state.betaDecay.sequence++;closeHubDrawer();closeHubNuclide();$("hub").dataset.view="home";$("hubStage")?.classList.remove("active");$("hubHomeView")?.classList.remove("hidden");state.hub.activeSection=null;state.hub.lastRoute=null;document.querySelectorAll("#tabs button").forEach(button=>button.classList.toggle("active",button.dataset.page==="hub"))}

function hubRetainedMessages(messages){
  const visible=messages.filter(message=>message&&!message.pending&&message.kind!=="greeting");
  const recent=visible.slice(-20);
  return visible.filter(message=>recent.includes(message)||message.checkpoints?.some(checkpoint=>!checkpoint.resumedJob));
}
function restoreHubMessages(){
  try{
    state.hub.conversationId=sessionStorage.getItem("nrv_hub_conversation")||crypto.randomUUID();
    sessionStorage.setItem("nrv_hub_conversation",state.hub.conversationId);
    const parsed=JSON.parse(sessionStorage.getItem("nrv_hub_messages")||"[]");
    if(Array.isArray(parsed))state.hub.messages=hubRetainedMessages(parsed);
  }catch{}

}
function saveHubMessages(){
  try{
    if(state.hub.messages.length)sessionStorage.setItem("nrv_hub_messages",JSON.stringify(hubRetainedMessages(state.hub.messages)));
    else sessionStorage.removeItem("nrv_hub_messages");
  }catch{}
  state.hub.conversationId||=crypto.randomUUID();
}
function hubDatasets(message){
  if(message.plan?.standard)return [];
  return message.data?.datasets||message.data?.exfor?.dataset_frames||[];
}
const hubMessageNodes=new WeakMap();
window.addEventListener("nrv-hub-renderer-fallback",()=>renderHubMessages());
function renderHubMessages({scrollToEnd=false}={}){
  const root=$("hubMessages");if(!root)return;
  root.querySelector(".hub-chat-empty")?.remove();
  const top=root.scrollTop;
  const follow=scrollToEnd||root.scrollHeight-root.clientHeight-top<24;
  const richAvailable=window.nrvHubRenderingAvailable?.();
  state.hub.messages.forEach((m,i)=>{
    let entry=hubMessageNodes.get(m);
    if(!entry){
      entry={node:document.createElement("div"),signature:null};
      hubMessageNodes.set(m,entry);
    }
    const node=entry.node;
    node.className="hub-msg "+(m.role==="user"?"user":"assistant");
    node.dataset.hubIndex=i;
    if(root.children[i]!==node)root.insertBefore(node,root.children[i]||null);
    const signature=JSON.stringify([state.lang,i,m,richAvailable]);
    if(entry.signature===signature)return;
    const focused=document.activeElement;
    const focusedStep=node.contains(focused)?focused.closest("[data-plan-step]")?.dataset.planStep:undefined;
    const focusInsideDetails=node.contains(focused)&&focused.closest(".hub-plan-step-body");
    const planDetails=[...node.querySelectorAll("details:not([data-hub-frame])")].map(card=>card.open);
    const frameDetails=new Map([...node.querySelectorAll("details[data-hub-frame]")].map(card=>[card.dataset.hubFrame,card.open]));
    clearHubOmpPreview(node.querySelector(".hub-omp-inline"));
    clearHubPlanDatasetCharts(node);
    node.innerHTML=hubMessageHtml(m,i);
    if(focusedStep!==undefined||focusInsideDetails){
      const key=focusedStep??m.planOpenStep;
      node.querySelector(`[data-plan-step="${CSS.escape(key||"")}"]`)?.focus({preventScroll:true});
    }
    entry.signature=signature;
    node.querySelectorAll("details:not([data-hub-frame])").forEach((card,j)=>{if(planDetails[j]!==undefined)card.open=planDetails[j];});
    node.querySelectorAll("details[data-hub-frame]").forEach(card=>{if(frameDetails.has(card.dataset.hubFrame))card.open=frameDetails.get(card.dataset.hubFrame);});
    if(m.plan?.standard)void paintHubResearch(m,node,i);
    bindHubPlanDatasetViews(m,node);
    const ompView=node.querySelector(".hub-omp-view");
    if(ompView)showHubPlanOmpPreview(m,ompView);
    hubDatasets(m).forEach((frame,j)=>{
      const id="hubDataset"+i+"_"+j;
      const chart=$(id);
      chart.dataset.renderSize=chart.clientWidth+":"+chart.clientHeight;
      const points=frame.points||[];
      drawCrossSection(id,points.map(p=>p.angle_deg),points.map(p=>p.value),points.map(pointUncertainty),[],[],
        {yLabel:frame.y_unit,xLabel:"θ_"+(frame.angle_frame||"unknown")+", deg"});
    });
  });
  while(root.children.length>state.hub.messages.length){
    clearHubOmpPreview(root.lastElementChild.querySelector(".hub-omp-inline"));
    clearHubPlanDatasetCharts(root.lastElementChild);
    root.lastElementChild.remove();
  }
  if(!state.hub.messages.length)root.innerHTML=`<p class="hub-chat-empty">${esc(tr("hub_greeting"))}</p>`;
  root.scrollTop=follow?root.scrollHeight:top;
  bindChartExpansion();
}
function hubElapsedLabel(ms){
  const ru=state.lang==="ru",number=new Intl.NumberFormat(ru?"ru-RU":"en",{maximumFractionDigits:1});
  const minutes=Math.floor(ms/60000);
  return (ru?"Время ответа модели: ":"Model response time: ")+(minutes
    ? minutes+(ru?" мин ":" min ")+String(Math.floor(ms/1000)%60).padStart(2,"0")+(ru?" с":" s")
    : number.format(ms/1000)+(ru?" с":" s"));
}
function hubMessageHtml(m,index){
  const ru=state.lang==="ru";
  if(m.pending){
    const tasks={experiment:alphaText("Сверяю измерения","Checking measurements"),
      omp:alphaText("Сравниваю ОМП","Comparing potentials"),fit:alphaText("Проверяю попытки подгонки","Checking fit attempts"),
      physical:alphaText("Сверяю физические пробы","Checking physical probes")};
    const progress=m.researchProgress?.map(key=>tasks[key]).filter(Boolean).join(". ");
    return '<span class="hub-thinking" role="status">'+esc(progress||(ru?"Думаю…":"Thinking…"))+'</span>';
  }
  const text=m.plan?.standard?"":m.kind==="greeting"?tr("hub_greeting"):(m.content||"");
  const rich=m.role==="assistant"&&!m.error&&m.kind!=="greeting"&&typeof window.nrvRenderHubAnswer==="function";
  const duration=m.modelElapsedMs;
  const timing=m.role==="assistant"&&Number.isFinite(duration)&&duration>=0
    ? '<div class="hub-response-time">'+esc(hubElapsedLabel(duration))+'</div><hr class="hub-response-divider">' : "";
  let actions="";
  if(m.route?.id){
    actions='<div class="hub-msg-actions"><button type="button" data-hub-action="section">'+
      esc(tr("hub_open_section"))+': '+esc(m.route.title||m.route.id)+'</button>'+
      (m.reaction?'<button type="button" data-hub-action="reaction">'+esc(tr("hub_use_reaction"))+'</button>':"")+'</div>';
  }
  if(m.notation)actions+='<div class="hub-msg-actions"><button type="button" data-hub-action="nuclide">'+
    (ru?"Открыть карточку":"Open nuclide card")+'</button></div>';
  const tables=hubDatasets(m).map((f,j)=>`<details open data-hub-frame="${esc(f.id||j)}">
    <summary>${esc([f.source_id||f.id,hubResultEnergy(f.energy_mev,f.energy_frame)].filter(Boolean).join(", "))}</summary>
    <div class="hub-data-view">
      <div class="chart" id="hubDataset${index}_${j}"></div>
      <div class="hub-data-table" tabindex="0" aria-label="${esc(alphaText("Точки и погрешности","Points and uncertainties"))}">
        <table><thead><tr><th scope="col">θ, °</th><th scope="col">${esc(f.y_unit)}</th><th scope="col">±</th></tr></thead>
          <tbody>${(f.points||[]).map(p=>`<tr><td>${esc(fmt(p.angle_deg))}</td><td>${esc(fmt(p.value))}</td><td>${esc(fmt(pointUncertainty(p)))}</td></tr>`).join("")}</tbody></table>
      </div>
    </div>
    ${m.plan?.standard?'':`<button type="button" class="hub-soft-btn" data-hub-action="dataset" data-hub-dataset="${j}">${ru?'Использовать в расчёте':'Use in calculation'}</button>`}
  </details>`).join("");
  const error=m.jobError?'<div class="notice">'+esc(m.jobError)+'</div>':"";
  const table=m.researchTable;
  const researchTable=table?.rows?.length?'<div class="hub-research-table"><table><thead><tr>'+
    table.columns.map(cell=>'<th scope="col">'+esc(cell)+'</th>').join("")+'</tr></thead><tbody>'+
    table.rows.map(row=>'<tr>'+row.map(cell=>'<td>'+esc(cell)+'</td>').join("")+'</tr>').join("")+
    '</tbody></table></div>':"";
  return timing+'<div class="hub-answer'+(rich?' hub-answer--rich':'')+'">'+
    (rich?window.nrvRenderHubAnswer(text):esc(text))+'</div>'+researchTable+error+
    (m.plan?.standard?actions+hubPlanHtml(m,index)+tables:tables+actions+hubPlanHtml(m,index));
}
const hubPlanNames={
  data:["Поиск эксперимента","Find experiment"],potential:["Подбор потенциала","Select potential"],
  calculate:["Расчёт упругого рассеяния","Elastic calculation"],fit:["Подгонка","Fit"],
  properties:["Свойства ядра","Nuclide properties"],q_value:["Q-значение","Q value"],
  kinematics:["Кинематика","Kinematics"],channels:["Поиск каналов","Find channels"],
  fusion:["Оценка слияния","Fusion estimate"],alpha:["α-распад","α decay"],
  omp_screen:["Сравнение потенциалов","Compare potentials"],
  beta:["β-распад","β decay"],ec:["Электронный захват","Electron capture"],
};
const hubPlanMessages={
  "Choose a reaction channel.":"Выберите канал реакции.",
  "This reaction channel has no registered calculation adapter.":"Расчёт для этого канала пока недоступен.",
  "EXFOR search incomplete; available records retained.":"Поиск в EXFOR не завершён. Показаны доступные записи.",
  "Automatic OMP selection is proposed as a prerequisite for the requested calculation.":"Для запрошенного расчёта предложен автоматический подбор ОМП.",
  "Specify the stage to pause after.":"Укажите этап, после которого нужно поставить расчёт на паузу.",
  "Specify a solver and integration settings for the requested accuracy.":"Уточните решатель и параметры интегрирования для нужной точности.",
  "Choose one solver for a workflow that must pause and resume.":"Для паузы и продолжения выберите один решатель.",
  "The requested pause conflicts with the excluded calculation step.":"Запрошенный этап паузы исключён из расчёта.",
  "The requested pause stage is unavailable for this plan.":"Запрошенный этап паузы недоступен для этого плана.",
  "Request OMP selection to apply the requested potential source.":"Чтобы применить указанный источник, включите подбор ОМП.",
  "LAB is proposed for the entered energy.":"Для введённой энергии предложена лабораторная система отсчёта.",
  "Elastic scattering is proposed for this plan.":"Для этого плана предложено упругое рассеяние.",
  "Specify projectile, target and energy with units.":"Укажите снаряд, мишень и энергию с единицами.",
  "Specify the reaction channel.":"Укажите канал реакции.",
  "Specify the decaying nuclide.":"Укажите распадающееся ядро.",
  "Specify real or imaginary r0 and the radius change in fm.":"Уточните, меняется ли r₀ действительной или мнимой части, и задайте приращение в фм.",
  "This reaction channel has no registered calculation adapter. Specify the final state and exit channel for the draft.":"Расчётный адаптер для этого канала пока недоступен. Для черновика уточните конечное состояние и выходной канал.",
  "Choose the current potential explicitly or request OMP selection.":"Укажите, использовать ли текущий потенциал или выполнить подбор ОМП.",
  "Search scope: first 2000 local records and up to 12 EXFOR downloads.":"Область поиска ограничена 2000 локальными записями и 12 выгрузками EXFOR.",
  "EXFOR unavailable; searched local records.":"EXFOR недоступен. Выполнен поиск по локальным записям.",
  "EXFOR search capacity is busy; searched local records.":"Очередь поиска EXFOR занята. Выполнен поиск по локальным записям.",
};
function hubExforLink(value){
  try{
    const url=new URL(value);
    if(url.protocol==="https:"&&["www-nds.iaea.org","nds.iaea.org","www.nndc.bnl.gov","github.com"].includes(url.hostname))return url.href;
  }catch{}
  return "";
}
function hubPlanDataHtml(out,view=null){
  if(view)return hubPlanDatasetPicker(out,view);
  const external="https://www-nds.iaea.org/exfor/";
  const renderRow=item=>{
    const selected=item.dataset_key===out.selected?.dataset_key;
    const source=item.source==="exfor_api"?"EXFOR":alphaText("Набор измерений","Measurement dataset");
    const title=[source,hubResultEnergy(item.energy_mev,item.energy_frame)].filter(Boolean).join(", ");
    const description=(selected?`<b>${esc(alphaText("Выбран","Selected"))}</b>, `:"")+esc(title);
    return `<li>${description}
      <div class="hub-msg-actions"><button type="button" data-hub-action="plan-dataset" data-dataset-key="${esc(item.dataset_key)}">
      ${esc(alphaText("Открыть набор данных","Open dataset"))}</button>
      ${hubExforLink(item.source_url)?`<a href="${esc(hubExforLink(item.source_url))}" target="_blank" rel="noopener noreferrer">EXFOR</a>`:""}</div></li>`;
  };
  const candidates=out.candidates||[];
  const openExfor=`<a href="${external}" target="_blank" rel="noopener noreferrer">${esc(alphaText("Открыть базу EXFOR","Open EXFOR database"))}</a>`;
  return `${candidates.length?`<ol>${candidates.map(renderRow).join("")}</ol>`:""}${openExfor}`;
}
function hubScientificOutput(action,out){
  if(!out)return "";
  if(out.ok===false||out.error)return `<p class="notice">${esc(localizedText(out.error||out.message||alphaText("Расчёт недоступен","Calculation unavailable")))}</p>`;
  const unit=alphaText("МэВ","MeV");
  const rows=[
    ["Q",out.q_value_mev,unit],
    ["E LAB",out.beam_energy_mev??out.energy_lab_mev,unit],
    ["E CM",out.energy_cm_mev,unit],
    [alphaText("Доступная энергия","Available energy"),out.available_energy_mev,unit],
    [alphaText("Порог LAB","LAB threshold"),out.threshold_lab_mev,unit],
    [alphaText("Кулоновский барьер","Coulomb barrier"),out.coulomb_barrier_mev,unit],
    [alphaText("Радиус контакта","Contact radius"),out.contact_radius_fm,alphaText("фм","fm")],
  ].filter(([,value])=>Number.isFinite(value));
  const channels=Array.isArray(out.channels)?out.channels.slice(0,12):[];
  return `${rows.length?`<dl class="hub-plan-values">${rows.map(([label,value,suffix])=>`<div><dt>${esc(label)}</dt><dd>${esc(fmt(value))} ${esc(suffix)}</dd></div>`).join("")}</dl>`:""}
    ${action==="channels"?`<p>${esc(alphaText("Найдено каналов","Channels found"))}, ${out.channels?.length||0}</p>`:""}
    ${channels.length?`<ul>${channels.map(row=>`<li>${esc(row.label||row.channel||row.reaction||row.id||"")} ${Number.isFinite(row.q_value_mev)?`· Q = ${esc(fmt(row.q_value_mev))} ${esc(unit)}`:""}</li>`).join("")}</ul>`:""}`;
}
function hubPlanStatusLabel(status){
  const labels={
    queued:["Ожидает","Queued"],pending:["Ожидает","Pending"],running:["Выполняется","Running"],
    completed:["Готово","Done"],paused:["На паузе","Paused"],skipped:["Пропущено","Skipped"],
    failed:["Ошибка","Failed"],cancelled:["Отменено","Cancelled"],partial:["Частично выполнен","Partially completed"],
    review_baseline:["Расчёт готов к проверке","Baseline ready for review"],
  };
  return labels[status]?alphaText(...labels[status]):status||"";
}
function hubPlanEnergy(energies,frame){
  const unit=frame==="per_nucleon"?alphaText("МэВ/нуклон","MeV/nucleon"):alphaText("МэВ","MeV");
  return energies.length?energies.join(", ")+" "+unit:"";
}
function hubPlanStepIdentity(step){return JSON.stringify([step.branch??1,step.energy??null,step.action]);}
function hubResultEnergy(energy,frame){
  if(!Number.isFinite(energy))return "";
  const value=new Intl.NumberFormat(state.lang==="ru"?"ru-RU":"en",{maximumFractionDigits:2}).format(energy);
  const conditions=frame==="lab"?alphaText(" в лабораторной системе"," in the lab frame")
    :frame==="cm"?alphaText(" в системе центра масс"," in the center-of-mass frame"):"";
  return hubPlanEnergy([value],frame)+conditions;
}
function describeOpticalExperiment(result,frame){
  const input=result?.input, card=result?.data_card;
  if(!input||!card?.experimental_points_used)return null;
  const source=result.physical_fit_decision?.experiment_source;
  const id=card.dataset_frame_id||input.dataset_frame_id||source?.id;
  const dataset=(frame&&id===frame.id?frame:datasetById(id))||source;
  return {id:dataset?.source_id||id,title:dataset?.title,
    energy:dataset?.energy_mev??input.energy_mev, frame:dataset?.energy_frame||input.energy_frame,
    points:card.comparison_points?.length||result.series?.experimental?.length,
    angles:card.experimental_angle_range_deg,url:hubExforLink(dataset?.source_url||datasetSourceUrl(dataset))};
}
function experimentDescriptionHtml(experiment){
  if(!experiment)return "";
  const {id,title,energy,frame,points,angles,url}=experiment;
  const dataset=title||id;
  const conditions=[hubResultEnergy(energy,frame),
    Number.isInteger(points)?alphaText(`Число измеренных точек: ${points}`,`Measured points: ${points}`):"",
    angles?.length===2?`θ (CM) ${opticalNumber(angles[0])}–${opticalNumber(angles[1])}°`:""].filter(Boolean);
  return `${dataset?`<p>${url?`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(dataset)}</a>`:esc(dataset)}</p>`:""}
    ${conditions.length?`<p>${esc(conditions.join(", "))}</p>`:""}`;
}
function fitParameterRows(result){
  const fit=result?.fit;
  return Object.entries(fit?.parameters||{}).flatMap(([key,after])=>{
    const parameter=FIT_PARAMS.find(row=>row[0]===key);
    return parameter&&Number.isFinite(after)?[{key,before:fit.starting_parameters?.[key]??result.input?.[key],after}]:[];
  });
}
function fitParameterDescription(rows=[]){
  if(!rows.length)return "";
  return `<dl class="fit-parameter-description">${rows.map(({key,before,after})=>{
    const parameter=FIT_PARAMS.find(row=>row[0]===key);
    if(!parameter)return "";
    const [,symbol]=parameter;
    const digits=key.includes("r0")?3:2;
    const unit=key.includes("r0")||["a","imag_a","surface_real_a","surface_imag_a","spin_orbit_real_a"].includes(key)
      ?alphaText("фм","fm"):alphaText("МэВ","MeV");
    return `<div><dt>${esc(tr(symbol))}</dt><dd>${Number.isFinite(before)?esc(opticalNumber(before,digits))+" → ":""}${esc(opticalNumber(after,digits))} ${esc(unit)}</dd></div>`;
  }).join("")}</dl>`;
}
function hubPlanFitSentence(fit){
  const energy=fit.experiment?"":hubResultEnergy(fit.energy,fit.frame);
  const fitted=energy?alphaText(`Подгонка к данным при ${energy}`,`The fit to measurements at ${energy}`)
    :alphaText("Подгонка к эксперименту","The fit to measurements");
  if(fit.decision?.status==="review")return alphaText(
    "Результат подгонки требует проверки исследователем. Исходная кривая доступна для сравнения.",
    "The fit needs researcher review. The original curve is available for comparison.");
  if(fit.status==="failed"||fit.error)return alphaText("Завершить подгонку не удалось.","The fit could not be completed.");
  if(fit.status==="skipped"||fit.decision?.status==="fit_skipped")return alphaText("Подгонка пропущена.","The fit was skipped.");
  if(fit.accepted===true){
    if(fit.decision?.status==="fit_accepted"&&!fit.decision.reason)return alphaText(
      `${fitted} принята. Подогнанная кривая лучше согласуется с измерениями, чем исходная.`,
      `${fitted} was accepted. The fitted curve agrees better with the measurements than the original curve.`);
    return alphaText(`${fitted} принята.`,`${fitted} was accepted.`);
  }
  if(fit.decision?.status==="baseline_retained")return alphaText(
    "Сохранена исходная кривая.", "The original curve was kept.");
  return fit.accepted===false?alphaText(`${fitted} не принята.`,`${fitted} was not accepted.`):"";
}
const hubFitReasonText={
  wins_final_comparison:["Подогнанная кривая лучше согласуется с измерениями. Улучшение подтвердилось при повторном расчёте.","The fitted curve agrees better with the measurements. A repeat calculation confirmed the improvement."],
  no_fit_beats_baseline:["Ни одна из проверенных подгонок не улучшила согласие с измерениями настолько, чтобы заменить исходную кривую.","None of the verified fits improved agreement enough to replace the original curve."],
  no_eligible_local_fit:["Ни один из найденных вариантов подгонки не прошёл все проверки.","None of the fitted variants passed all the checks."],
  baseline_not_verified:["Сначала нужно проверить исходный расчёт. Пока сравнение с ним не даёт надёжного вывода.","The original calculation needs review before it can serve as a reliable basis for comparison."],
  all_fit_attempts_failed:["Ни одну из попыток подгонки не удалось завершить.","None of the fit attempts completed successfully."],
  verification_incomplete_or_unstable:["Проверка не подтвердила, что улучшение воспроизводится при повторном расчёте.","Verification did not establish that the improvement holds up in a repeat calculation."],
  common_refinement_unavailable:["Не удалось перепроверить исходную и подогнанную кривые в одинаковых условиях.","The original and fitted curves could not be rechecked under the same conditions."],
  no_compatible_dataset:["Подходящих измерений для подгонки не было.","No suitable measurements were available for fitting."],
  legacy_accepted:["По критериям сравнения подгонка улучшила согласие с измерениями и прошла проверки качества.","The fit improved agreement with the measurements and passed the quality checks."],
  legacy_rejected:["Ни один из проверенных вариантов не дал улучшения, достаточного для принятия подгонки.","None of the checked variants met the criteria for accepting the fit."],
};
const hubFitParameterNames={
  r0:["радиус действительной части потенциала","the radius of the real potential"],
  v0:["глубина действительной части потенциала","the depth of the real potential"],
  w0:["глубина объёмного поглощения","the strength of volume absorption"],
  surface_w0:["сила поверхностного поглощения","the strength of surface absorption"],
};
const ompSelectionReasons={
  best_baseline_score:["ОМП занял первое место в сравнении исходных расчётов с учётом применимости и численной валидации.","This OMP ranked first among the baseline calculations after accounting for applicability and numerical validation."],
  scope_and_record_order:["При близких кривых учтены область применимости ОМП и порядок записей в каталоге.","For similar curves, the OMP scope and catalogue order were taken into account."],
  researcher_choice:["ОМП задан исследователем.","The OMP was specified by the researcher."],
  starting_scope:["Стартовый ОМП выбран по области применимости и происхождению.","The starting OMP was selected by applicability and provenance."],
};
function ompSelectionReason(reason,usable,measured){
  if(!Object.hasOwn(ompSelectionReasons,reason))return "";
  const text=reason==="best_baseline_score"&&measured?alphaText(
    "ОМП занял первое место по робастной оценке согласия с данными с учётом применимости и численной валидации.",
    "This OMP ranked first on robust agreement with the data, accounting for applicability and numerical validation."):
    alphaText(...ompSelectionReasons[reason]);
  return usable===false?text+" "+alphaText("Валидация исходного расчёта требует проверки.","The baseline calculation requires validation."):text;
}
const fitOutcomeStatuses={
  fit_accepted:["Подгонка принята","Fit accepted"],
  baseline_retained:["Подгонка отклонена","Fit rejected"],
  review:["Подгонка требует проверки","Fit requires review"],
  fit_skipped:["Подгонка пропущена","Fit skipped"],
  failed:["Подгонка завершилась ошибкой","Fit failed"],
};
function fitOutcomeStatus({decision}){
  const label=fitOutcomeStatuses[decision?.status];
  return label?alphaText(...label):"";
}
function opticalOutcome(result,stepStatus){
  const fit=result?.fit;
  const physical=hubFitDecisionSummary(result);
  const status=physical?.status||(stepStatus==="skipped"?"fit_skipped":stepStatus==="failed"?"failed":
    fit?.accepted===true?"fit_accepted":fit?.success?"baseline_retained":fit?"failed":null);
  const omp=result?.physical_omp_decision;
  const potential=result?.omp_selection;
  const workflow=state.ompComparisonRun?.result===result?state.ompComparisonRun:null;
  const legacyBaseline=result?.adaptive_trace?.find(node=>node.id==="baseline")||workflow?.baseline;
  const selectedId=legacyBaseline?.output_summary?.selected_candidate_id;
  const initial=(result?.omp_trials||workflow?.trials||[]).find(trial=>trial.candidate_id===selectedId)?.omp_selection;
  const initialPotential=omp?.source?.name||omp?.candidate_id||initial?.name||selectedId;
  return {
    decision:status?{...physical,status}:null,
    accepted:status==="fit_accepted",
    initialPotential,
    potential:potential?.name||potential?.candidate_id,
    ompReason:omp?.reason||(selectedId==="manual"?"researcher_choice":selectedId?"best_baseline_score":null),
    ompUsable:omp?.usable,
    ompMeasured:result?.physical_fit_decision?.baseline_quality?.available??legacyBaseline?.output_summary?.quality?.available,
    ompDetail:potential?.reason,
    fitDetail:fit?.quality_decision?.reason||fit?.message,
    parameters:fitParameterRows(result),
    hasCurve:Boolean(result?.series?.calculated_before?.length),
  };
}
function opticalOutcomeHtml(outcome){
  const status=fitOutcomeStatus(outcome);
  const initial=hubPotentialDisplayName(outcome.initialPotential);
  const potential=hubPotentialDisplayName(outcome.potential);
  const selection=ompSelectionReason(outcome.ompReason,outcome.ompUsable,outcome.ompMeasured)||localizedText(outcome.ompDetail||"");
  const reason=hubPlanFitComment(outcome)||localizedText(outcome.fitDetail||"");
  const baseline=initial||potential;
  const chosen=baseline?alphaText(`Исходный ОМП — ${baseline}.`,`Baseline OMP — ${baseline}.`):"";
  const retained=outcome.hasCurve&&status?(outcome.accepted
    ?(potential&&potential!==baseline?alphaText(`Сохранена подогнанная кривая на основе ${potential}.`,`The fitted curve based on ${potential} was retained.`)
      :alphaText("Сохранена подогнанная кривая.","The fitted curve was retained."))
    :alphaText("Сохранена исходная кривая.","The baseline curve was retained.")):"";
  const trialPotential=!outcome.accepted&&initial&&potential&&initial!==potential
    ?alphaText(`Пробная подгонка выполнена с ОМП ${potential}.`,`The trial fit used ${potential}.`):"";
  const parameters=outcome.parameters?.length?`<div class="fit-outcome-parameters"><p class="fit-parameter-label">${esc(outcome.accepted
    ?alphaText("Параметры принятой подгонки","Accepted fit parameters")
    :alphaText("Параметры пробной подгонки","Trial fit parameters"))}</p>${fitParameterDescription(outcome.parameters)}</div>`:"";
  if(!status&&!chosen&&!selection&&!reason&&!parameters)return "";
  return `<div class="fit-outcome"><div class="fit-outcome-report">${status?`<p><strong>${esc(status)}</strong></p>`:""}
    ${[chosen,selection,reason,retained,trialPotential].filter(Boolean).map(line=>`<p>${esc(line)}</p>`).join("")}</div>${parameters}</div>`;
}
function hubFitDecisionSummary(result){
  const decision=result?.physical_fit_decision;
  if(!decision){
    if(!result?.adaptive_fit_trials?.length)return null;
    if(result.fit?.accepted===true)return {reason:"legacy_accepted"};
    if(result.fit?.accepted===false)return {reason:"legacy_rejected"};
    return null;
  }
  const {status,reason,explanation}=decision;
  return {status,reason:Object.hasOwn(hubFitReasonText,reason)?reason:null,explanation:explanation?{
    status:explanation.status,
    confirmedParameters:explanation.confirmed?.map(({parameter})=>parameter)
      .filter(key=>Object.hasOwn(hubFitParameterNames,key)),
  }:null};
}
function fitProbeEvidenceText(keys){
  const parameters=[...new Set(keys||[])].filter(key=>Object.hasOwn(hubFitParameterNames,key));
  if(!parameters.length)return "";
  const named=new Intl.ListFormat(state.lang==="ru"?"ru":"en").format(parameters.map(key=>alphaText(...hubFitParameterNames[key])));
  return alphaText(
    `Расчёты с фиксированными остальными параметрами подтвердили вклад в описание дифракционного минимума. Вклад установлен для следующих параметров — ${named}.`,
    `Tests with the other parameters held fixed confirmed that changes in ${named} helped reproduce the measured minimum.`);
}
function hubPlanFitComment(fit){
  const decision=fit.decision;
  if(!decision)return "";
  const reason=Object.hasOwn(hubFitReasonText,decision.reason)?alphaText(...hubFitReasonText[decision.reason]):"";
  if(fit.accepted!==true)return reason;
  const evidence=decision.explanation;
  let physics="";
  if(evidence?.status==="confirmed_probe"){
    physics=fitProbeEvidenceText(evidence.confirmedParameters);
  }else if(evidence?.status==="not_separable"){
    physics=alphaText("Влияние варьируемых параметров на угловое распределение коррелирует. Эти данные не позволяют разделить их вклады.",
      "Several parameter changes affect the curve in similar ways, so their contributions are difficult to separate with these measurements.");
  }else if(evidence?.status==="possible"||evidence?.status==="insufficient_data"){
    physics=alphaText("Вклад отдельных параметров в улучшение согласия с данными не установлен.",
      "The checks did not establish which parameters were responsible for the improvement.");
  }
  return [reason,physics].filter(Boolean).join(" ");
}
function hubPotentialDisplayName(name){
  return name?.replace(/\s+(?:proton|neutron)\s+OMP$/i,"");
}
function hubPlanResultHtml(message){
  const results=message.planOutcomes||[];
  // Older chats kept the fit status and candidate checks in separate fields.
  const fitRows=results.length?results.filter(row=>row.action==="fit"):message.planFits||[];
  const recorded=fitRows.filter(fit=>fit.outcome);
  const fits=fitRows.filter(fit=>!fit.outcome).map(fit=>({sentence:hubPlanFitSentence(fit),comment:hubPlanFitComment(fit),parameters:fit.parameters,experiment:fit.experiment}))
    .filter(fit=>fit.sentence||fit.comment);
  const selected=results.filter(row=>row.status==="completed"&&row.potential&&
    (row.action!=="fit"||row.accepted===true));
  const separate=selected.filter(row=>!recorded.some(fit=>fit.branch===row.branch&&fit.energy===row.energy&&fit.frame===row.frame&&
    fit.outcome.hasCurve&&[fit.outcome.initialPotential,fit.outcome.potential].includes(row.potential)));
  const names=[...new Set(separate.map(row=>hubPotentialDisplayName(row.potential)))];
  const summary=[];
  const singleCalculation=separate.length===1&&separate[0].action==="calculate"?separate[0]:null;
  if(singleCalculation){
    const energy=hubResultEnergy(singleCalculation.energy,singleCalculation.frame);
    summary.push(alphaText(`Исходный расчёт при ${energy} выполнен с ОМП ${names[0]}.`,
      `The baseline calculation at ${energy} used the ${names[0]} OMP.`));
  }else if(names.length===1)summary.push(alphaText(`В расчёте использован потенциал ${names[0]}.`,
    `The result uses the ${names[0]} potential.`));
  else if(names.length>1)for(const row of separate){
    const lane=message.plan.branches?.[(row.branch??1)-1]||message.plan;
    const reaction=typeof scientificLabel==="function"?scientificLabel([lane.projectile,lane.target].filter(Boolean).join(" + "))
      :[lane.projectile,lane.target].filter(Boolean).join(" + ");
    const conditions=[reaction,hubResultEnergy(row.energy,row.frame)].filter(Boolean).join(", ");
    const potential=hubPotentialDisplayName(row.potential);
    summary.push(alphaText(`${conditions}. Использован потенциал ${potential}.`,
      `${conditions}. The ${potential} potential was used.`));
  }
  const baseline=results.filter(row=>row.action==="calculate"&&row.status==="completed");
  if(baseline.length===1&&!singleCalculation){
    const energy=hubResultEnergy(baseline[0].energy,baseline[0].frame);
    if(energy)summary.push(alphaText(`Расчёт выполнен при ${energy}.`,`The calculation was completed at ${energy}.`));
  }
  const standaloneExperiment=!fits.length&&!recorded.some(row=>row.experiment)?experimentDescriptionHtml(baseline.find(row=>row.experiment)?.experiment):"";
  const heading=message.planStatus==="review_baseline"?alphaText("Базовый расчёт","Baseline calculation"):alphaText("Итог исследования","Research result");
  return summary.length||fits.length||recorded.length?`<section class="hub-plan-result"><h4>${esc(heading)}</h4>
    ${[...new Set(summary)].map(line=>`<p>${esc(line)}</p>`).join("")}
    ${standaloneExperiment}
    ${recorded.map(row=>{
      const lane=message.plan.branches?.[(row.branch??1)-1]||message.plan;
      const reaction=recorded.length>1?scientificLabel([lane.projectile,lane.target].filter(Boolean).join(" + ")):"";
      const conditions=[reaction,row.experiment?"":hubResultEnergy(row.energy,row.frame)].filter(Boolean).join(", ");
      return `<div class="hub-plan-fit-comment">
        ${conditions?`<p>${esc(conditions)}</p>`:""}${experimentDescriptionHtml(row.experiment)}
        ${opticalOutcomeHtml(row.outcome)}</div>`;
    }).join("")}
    ${fits.map(({sentence,comment,parameters,experiment})=>`<div class="hub-plan-fit-comment">
      ${sentence?`<p><strong>${esc(sentence)}</strong></p>`:""}
      ${experimentDescriptionHtml(experiment)}${fitParameterDescription(parameters)}
      ${comment?`<p>${esc(comment)}</p>`:""}</div>`).join("")}</section>`:"";
}
function hubPlanMissingData(energy){
  const label=hubResultEnergy(energy,"lab");
  return alphaText(`Для подгонки при ${label} подходящих измерений не найдено.`,
    `No suitable measurements were found for a fit at ${label}.`);
}
function hubPlanDiagram(message,index,describeOptions){
  const plan=message.plan;
  const stage=plan.review_stage;
  const shown=stage==="data"?["data"]:stage==="potential"?["data","potential"]:stage==="baseline"?["data","potential","calculate"]:null;
  const entries=(plan.steps||[]).map((step,i)=>({step,key:String(i)})).filter(({step})=>!shown||shown.includes(step.action));
  const available=entries.filter(({step})=>step.input||step.output);
  const datasetEntry=available.find(({step})=>step.action==="data"&&
    (step.output?.candidates?.some(row=>Object.hasOwn(row,"can_select"))||step.output?.selected?.can_select));
  const canChooseDataset=entry=>!message.planSuperseded&&!message.planDismissed&&!plan.branches&&entry===datasetEntry;
  const datasetView=entry=>plan.standard?{index,stepKey:entry.key,editable:canChooseDataset(entry)}:null;
  const scientificActions=["q_value","kinematics","channels","fusion"];
  const defaultAction=(stage==="potential"?"potential":stage==="baseline"?"calculate":plan.standard&&!plan.job_id?"data":null);
  const initial=available.find(({step})=>step.action==="potential"&&step.output?.failure_reason)
    ||available.find(({step})=>step.action===defaultAction||scientificActions.includes(step.action))
    ||(!plan.job_id&&!plan.branches?available.find(({step})=>step.action==="data"&&step.output?.candidates?.some(row=>row.can_select)):null);
  const active=available.find(({key})=>key===(message.planOpenStep??initial?.key));
  const panelId="hubPlanDetails"+index;
  const results=new Map((message.planStepResults||[]).map(row=>[hubPlanStepIdentity(row),row]));
  const name=action=>hubPlanNames[action]?alphaText(...hubPlanNames[action]):action;
  const energyText=(energies,frame)=>[hubPlanEnergy(energies,frame),["lab","cm"].includes(frame)?frame.toUpperCase():""].filter(Boolean).join(", ");
  const arrow=conditional=>'<span class="hub-plan-arrow'+(conditional?' conditional':'')+'" aria-hidden="true"></span>';
  const span=(text,className="hub-plan-meta")=>text?'<span class="'+className+'">'+esc(text)+'</span>':"";
  const card=({step,key})=>{
    const input=step.input||{},out=step.output||{},dataset=out.selected;
    const result=results.get(hubPlanStepIdentity(step));
    const status=step.reason==="no_fit_data"?"skipped":result?.status
      ||(out.error?"failed":step.output&&!step.input?"completed":"");
    const solver=step.compare_solvers?tr("solver_agent_compare"):opticalSolverLabel({input});
    const energy=input.energy_mev==null?"":energyText([input.energy_mev],input.energy_frame);
    const detail=step.reason==="no_fit_data"?alphaText("Нет подходящих данных","No compatible data")
      :dataset?[dataset.source==="exfor_api"?"EXFOR":alphaText("Экспериментальные данные","Experimental data"),
        dataset.energy_mev==null?"":energyText([dataset.energy_mev],dataset.energy_frame)].filter(Boolean).join(", ")
      :step.action==="data"?alphaText("Набор не найден","No dataset selected")
      :step.action==="fit"?[input.fit_engine?fittingEngineName(input.fit_engine):"",energy].filter(Boolean).join(", ")
      :[hubPotentialDisplayName(out.name)||(out.library_id?"RIPL‑4 #"+out.library_id:"")||solver,energy].filter(Boolean).join(", ");
    const label='<strong>'+esc(name(step.action))+'</strong>'+span(detail)
      +span(step.conditional?alphaText("Если есть данные","If data is available"):"","hub-plan-condition")
      +(status?'<span class="hub-plan-state" data-status="'+esc(status)+'">'+esc(hubPlanStatusLabel(status))+'</span>':"");
    if(key===undefined||!step.input&&!step.output)return '<div class="hub-plan-card">'+label+'</div>';
    return '<button type="button" class="hub-plan-card" data-hub-action="plan-step" data-plan-step="'+esc(key)
      +'" aria-controls="'+panelId+'" aria-expanded="'+(active?.key===key)+'">'+label+'</button>';
  };
  const lane=(items,origin="")=>{
    const parts=[...(origin?[{html:origin}]:[]),...items.map(entry=>({html:card(entry),conditional:entry.step.conditional}))];
    if(!parts.length)return "";
    return '<div class="hub-plan-lane'+(parts.length>5?' long':'')+'">'
      +parts.map(({html,conditional},i)=>(i||!origin?arrow(conditional):"")+html).join("")+'</div>';
  };
  const branches=plan.branches?.length?plan.branches:[plan];
  const diagrams=branches.map((branch,i)=>{
    const own=entries.filter(({step})=>(step.branch??1)===i+1);
    const skipped=(plan.skipped_steps||[]).filter(step=>(step.branch??1)===i+1&&(!shown||shown.includes(step.action))).map(step=>({step}));
    const energies=branch.energies||[];
    const showEnergy=energies.length||["elastic","inelastic","transfer"].includes(branch.channel)
      ||own.some(({step})=>step.action==="kinematics");
    const reaction=[branch.projectile,branch.target].filter(Boolean).join(" + ");
    const products=branch.products?.join(" + ");
    const notation=products?(reaction?reaction+" → ":"")+products:reaction;
    const reactionLabel=typeof scientificLabel==="function"?scientificLabel(notation):notation;
    const channelLabels={elastic:["Упругое рассеяние","Elastic scattering"],inelastic:["Неупругое рассеяние","Inelastic scattering"],transfer:["Передача","Transfer"]};
    const channel=stage==="mode"?"":channelLabels[branch.channel]?alphaText(...channelLabels[branch.channel]):name(branch.channel);
    const frame=energies.length?branch.frame:null;
    const frameLabel=frame==="lab"?alphaText("Лабораторная система (LAB)","Laboratory frame (LAB)")
      :frame==="cm"?alphaText("Система центра масс (CM)","Center-of-mass frame (CM)")
      :frame==="per_nucleon"?alphaText("Энергия на нуклон","Energy per nucleon"):alphaText("Уточнить систему отсчёта","Specify reference frame");
    const proposed=branch.frame_proposed??(plan.warnings||[]).includes("LAB is proposed for the entered energy.");
    const condition='<div class="hub-plan-card hub-plan-origin"><strong>'+esc(alphaText("Реакция и условия","Reaction and conditions"))+'</strong>'
      +span(reactionLabel||alphaText("Уточните объект запроса","Specify the subject"),"hub-plan-reaction")
      +span(products?"":channel)
      +(showEnergy?span((branch.approximate_energy?"≈ ":"")+(hubPlanEnergy(energies,branch.frame)||alphaText("Уточнить энергию","Specify energy")),"hub-plan-energy")
        +span(frameLabel+(frame==="lab"&&proposed?", "+alphaText("предложено","proposed"):"")):"")+'</div>';
    const options=describeOptions(branch.options);
    const list=[...own,...skipped];
    const draft=!list.length&&branch.options?.interpret_only?(branch.actions||[]).map(action=>({step:{action}})):[];
    const lanes=energies.length>1&&list.some(({step})=>step.energy!=null)
      ?lane(list.filter(({step})=>step.energy==null),condition)+energies.map(energy=>{
        const items=list.filter(({step})=>step.energy===energy);
        return items.length?'<div class="hub-plan-branch">'+span(energyText([energy],branch.frame))+lane(items)+'</div>':"";
      }).join("")
      :lane(list.length?list:draft,condition);
    return '<div class="hub-plan-flow">'+lanes+(options?'<p class="hub-plan-meta">'+esc(options)+'</p>':'')+'</div>';
  }).join("");
  let panel='<div id="'+panelId+'" hidden></div>';
  if(active){
    const {step}=active;
    const outcome=results.get(hubPlanStepIdentity(step));
    const editable=!message.planSuperseded&&!message.planDismissed&&
      (plan.execution_mode!=="semi_automatic"||!plan.job_id||message.planStatus==="review_baseline");
    const data=step.action==="data"?hubPlanDataHtml(step.output||{},datasetView(active))
      :scientificActions.includes(step.action)&&!step.output?.error&&step.output?.ok!==false?hubScientificOutput(step.action,step.output):"";
    const ompOptions=step.action==="potential"?hubPlanOmpOptions(plan,step,active.key,index,editable&&(stage==="potential"||stage==="baseline")):"";
    const exclusions=step.action==="potential"&&step.output?.exclusions?.length?
      '<details><summary>'+esc(alphaText("Исключённые ОМП","Excluded OMPs"))+'</summary><ul>'+step.output.exclusions.map(row=>
        '<li>'+esc([row.name||row.candidate_id,hubOmpReason(row.reason)].filter(Boolean).join(". "))+'</li>').join("")+'</ul></details>':'';
    const ompParameters=step.action==="potential"&&step.output?.parameters?
      '<dl class="hub-plan-values">'+Object.entries(step.output.parameters).map(([key,value])=>
        '<div><dt>'+esc(key)+'</dt><dd>'+esc(opticalNumber(value))+' '+(key==="r0"||key==="a"?"fm":"MeV")+'</dd></div>').join("")+'</dl>':'';
    const energy=hubResultEnergy(step.input?.energy_mev,step.input?.energy_frame);
    const potential=hubPotentialDisplayName(step.output?.name||step.output?.preferred_omp);
    const detail=[step.action!=="potential"&&energy&&alphaText(`Энергия этого шага — ${energy}.`,`This step uses ${energy}.`),
      step.action!=="potential"&&potential&&alphaText(`Стартовый ОМП — ${potential}.`,`Starting OMP — ${potential}.`),
      step.action==="potential"&&hubOmpReason(step.output?.failure_reason)]
      .filter(Boolean).map(text=>'<p>'+esc(text)+'</p>').join("");
    const failed=outcome?.status==="failed"||step.output?.error||step.output?.ok===false;
    const stateText=failed?alphaText("Этот шаг не удалось завершить.","This step could not be completed.")
      :outcome?.status?hubPlanStatusLabel(outcome.status):"";
    panel='<div class="hub-plan-step-body" id="'+panelId+'"><strong>'+esc(name(step.action))+'</strong>'
      +detail+data+ompOptions+ompParameters+exclusions+(stateText?'<p>'+esc(stateText)+'</p>':'')+'</div>';
  }
  const datasets=datasetEntry&&canChooseDataset(datasetEntry)&&active?.step.action!=="data"?
    `<details class="hub-plan-step-body hub-dataset-review"><summary>${esc(alphaText("Выбрать датасет","Select dataset"))}</summary>
    ${hubPlanDataHtml(datasetEntry.step.output,datasetView(datasetEntry))}</details>`:"";
  return '<div class="hub-plan-diagram">'+diagrams+panel+datasets+'</div>';
}
function hubPlanEditor(plan,index){
  const label=(ru,en)=>esc(alphaText(ru,en));
  const field=(name,title,value)=>{
    const choices=plan.participant_suggestions?.[name]?.choices||[];
    const list="researchIsotopes"+index+name;
    return `<label>${title}<input name="${name}" maxlength="32" ${plan.standard?'':'required'}
      ${choices.length?`list="${list}"`:''} value="${esc(value||"")}"></label>
      ${choices.length?`<datalist id="${list}">${choices.map(choice=>`<option value="${esc(choice)}"></option>`).join("")}</datalist>`:''}`;
  };
  const choice=(name,title,value,options)=>`<label>${title}<select name="${name}">${options.map(([key,text])=>
    `<option value="${key}"${key===value?" selected":""}>${text}</option>`).join("")}</select></label>`;
  return `<form class="hub-plan-editor" id="hubReactionEdit${index}" hidden>
    <fieldset>
      ${field("projectile",label("Снаряд","Projectile"),plan.projectile||plan.participant_suggestions?.projectile?.raw)}
      ${field("target",label("Мишень","Target"),plan.target||plan.participant_suggestions?.target?.raw)}
      ${plan.review_stage==="mode"?"":choice("channel",label("Тип реакции","Reaction type"),plan.channel||"",[
        ...(plan.standard&&!plan.channel?[["",label("Выберите канал","Choose channel")]]:[]),
        ["elastic",label("Упругое рассеяние","Elastic scattering")],
        ["inelastic",label("Неупругое рассеяние","Inelastic scattering")],
        ["transfer",label("Передача","Transfer")],
      ])}
      <label>${label("Энергия, МэВ","Energy, MeV")}<input name="energies" ${plan.standard?"":"required"} maxlength="100"
        value="${esc((plan.energies||[]).join("; "))}" placeholder="30.3"></label>
      ${choice("frame",label("Система отсчёта","Energy frame"),plan.frame,[
        ["lab","LAB"],["cm","CM"],["per_nucleon",label("На нуклон","Per nucleon")],
      ])}
      <div class="hub-msg-actions">
        <button type="submit">${label("Обновить план","Update plan")}</button>
        <button type="button" data-hub-action="cancel-reaction-edit">${label("Закрыть","Close")}</button>
      </div>
    </fieldset>
    <p role="alert"></p>
  </form>`;
}
function hubPlanHtml(message,index){
  const p=message.plan;
  if(!p)return "";
  const activeDraft=!p.job_id&&!message.planDismissed&&!message.planSuperseded;
  const canEdit=(activeDraft||(p.standard&&p.job_id&&!message.planSuperseded))&&(p.can_edit_reaction??(!p.branches&&["elastic","inelastic","transfer"].includes(p.channel)));
  const canRun=p.ready&&activeDraft;
  const lines=[];
  for(const line of [...(p.issues||[]),...(p.warnings||[])]){
    if(line==="Choose an execution mode."||line==="LAB is proposed for the entered energy."||line.startsWith("Search scope:")||(p.standard&&!p.channel&&line==="Choose a reaction channel."))continue;
    if(p.review_stage==="data"&&line.startsWith("Fit uses experiment energy"))continue;
    const unavailable=line.match(/^No compatible fit dataset within 2% of ([\d.]+) MeV LAB/);
    if(unavailable){lines.push(hubPlanMissingData(Number(unavailable[1])));continue;}
    if(Object.hasOwn(hubPlanMessages,line)){lines.push(alphaText(hubPlanMessages[line],line));continue;}
    if(line.startsWith("Fit uses experiment energy")){
      lines.push(alphaText("Подгонка использует измерения при другой энергии. Энергии расчёта и подгонки указаны в схеме.",
        "The fit uses measurements at a different energy. Both energies are shown in the plan."));
    }else if(line.startsWith("No compatible in-scope OMP")){
      lines.push(alphaText("Для этих условий не удалось подготовить ОМП.","No OMP could be prepared for these conditions."));
    }else if(line.startsWith("No confirmed experiment")){
      lines.push(alphaText("Подтверждённые измерения для этой реакции не найдены.","No confirmed measurements were found for this reaction."));
    }else if(p.issues?.includes(line)){
      lines.push(alphaText("Уточните условия плана перед запуском.","Refine the plan before running it."));
    }
  }
  const runLabel=p.review_stage==="data"?(hubPlanDataset(p)?alphaText("Подтвердить данные","Confirm dataset"):
    alphaText("Продолжить без данных","Continue without data")):
    p.review_stage==="potential"?alphaText("Запустить расчёт","Run baseline"):alphaText("Подтвердить и запустить","Confirm and run");
  const controls=canRun?`<button type="button" data-hub-action="confirm-plan">${esc(runLabel)}</button>`:"";
  const describeOptions=(options={})=>[
    options.interpret_only&&tr("interpret_only"),
    options.data_source&&options.data_source!=="auto"&&tr("plan_data_"+options.data_source),
    options.omp_source&&options.omp_source!=="auto"&&tr("plan_omp_"+options.omp_source),
    options.observable&&tr("plan_observable_"+options.observable),
    options.solver==="compare"?tr("solver_agent_compare"):options.solver,
    options.pause_after&&tr("checkpoint_"+options.pause_after),
    options.radius&&`${options.radius}, Δ ${options.radius_delta} fm`,
  ].filter(Boolean).join(", ");
  const draftOptions=p.standard?`${Object.entries(p.participant_suggestions||{}).map(([role,item])=>{
    const name=role==="projectile"?alphaText("Снаряд","Projectile"):alphaText("Мишень","Target");
    if(item.proposed)return `<p>${esc(name)}, ${esc(alphaText("предложен","suggested"))} ${esc(item.proposed)} (${esc(opticalNumber(item.abundance))}%, <a href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.source)}</a>)</p>`;
    return `<p>${esc(name)}, ${esc(item.raw)} ${esc(item.choices?.join(", ")||alphaText("требует уточнения","needs clarification"))}</p>`;
  }).join("")}
  ${activeDraft&&p.review_stage==="mode"?`<div class="hub-msg-actions" role="group" aria-label="${esc(alphaText("Режим выполнения","Execution mode"))}">
    <button type="button" data-hub-action="research-mode" data-mode="automatic">${esc(alphaText("Автоматический","Automatic"))}</button>
    <button type="button" data-hub-action="research-mode" data-mode="semi_automatic">${esc(alphaText("Полуавтоматический","Semi-automatic"))}</button></div>`:
    activeDraft&&!p.channel?`<div class="hub-msg-actions">${[alphaText("Упругое рассеяние","Elastic scattering"),alphaText("Неупругое рассеяние","Inelastic scattering"),alphaText("Реакция передачи","Transfer reaction")].map(label=>`<button type="button" data-hub-action="research-channel">${esc(label)}</button>`).join("")}</div>`:""}`:"";
  const planStatus=message.planStatus||(canRun?"pending":"");
  return `<section class="hub-plan">
    <div class="hub-plan-header"><span>${esc(alphaText("План","Plan"))} v${esc(p.revision)}</span>
      ${p.execution_mode?`<span>${esc(p.execution_mode==="semi_automatic"?alphaText("Полуавтоматический","Semi-automatic"):alphaText("Автоматический","Automatic"))}</span>`:""}
      <span class="hub-plan-state" role="status" data-status="${esc(planStatus)}">${esc(hubPlanStatusLabel(planStatus))}</span></div>
    ${message.planReactionChange?`<p class="hub-plan-reaction-change">${esc(message.planReactionChange)}</p>`:""}
    ${message.planEnergyChange?`<p class="hub-plan-revision">${esc(alphaText("Энергия","Energy"))}, ${esc(message.planEnergyChange)}</p>`:""}
    ${hubPlanDiagram(message,index,describeOptions)}
    ${draftOptions}
    ${hubPlanResultHtml(message)}
    ${hubResearchHtml(message,index)}
    ${lines.length?`<div class="hub-plan-notes">${[...new Set(lines)].map(line=>`<p>${esc(line)}</p>`).join("")}</div>`:""}
    ${(message.checkpoints||[]).map(checkpoint=>`<p class="hub-msg-actions"><span>${esc(checkpointLabel(checkpoint))}</span>
      ${checkpoint.resumedJob?"":`<button type="button" data-hub-action="resume-plan" data-workflow-id="${esc(checkpoint.id)}">${esc(tr("resume_workflow"))}</button>`}</p>`).join("")}
    ${message.planError?`<p class="notice">${esc(planStatus==="cancelled"?alphaText("Расчёт отменён.","The calculation was cancelled.")
      :p.job_id?alphaText("Не удалось завершить расчёт.","The calculation could not be completed.")
      :alphaText("Действие не выполнено. Можно уточнить план и попробовать снова.","The action could not be completed. Refine the plan and try again."))}</p>`:""}
    ${activeDraft?`<div class="hub-msg-actions">${controls}<button type="button" data-hub-action="edit-plan"${canEdit?` aria-expanded="false" aria-controls="hubReactionEdit${index}"`:""}>${esc(canEdit?alphaText("Изменить реакцию","Edit reaction"):alphaText("Уточнить","Revise"))}</button>
      <button type="button" data-hub-action="cancel-plan">${esc(alphaText("Отмена","Discard"))}</button></div>`:""}
    ${p.standard&&p.job_id?`<div class="hub-msg-actions">
      ${message.planStatus==="review_baseline"&&!message.planSuperseded?`<button type="button" data-hub-action="research-continue">${esc(alphaText("Перейти к подгонке","Continue to fit"))}</button>`:""}
      ${canEdit?`<button type="button" data-hub-action="edit-plan" aria-expanded="false" aria-controls="hubReactionEdit${index}">${esc(alphaText("Изменить условия","Edit conditions"))}</button>`:""}
      ${hubResearchSelected(message)?`<button type="button" data-hub-action="research-calculator">${esc(alphaText("Открыть в калькуляторе","Open in calculator"))}</button>`:""}
    </div>`:""}
    ${canEdit?hubPlanEditor(p,index):""}</section>`;
}
const hubPlanFrames=new WeakMap();
function getHubPlanFrame(message,key){
  let frames=hubPlanFrames.get(message);
  if(!frames){frames=new Map();hubPlanFrames.set(message,frames);}
  const cacheKey=JSON.stringify([message.plan.id,message.plan.revision,message.plan.job_id,key]);
  if(!frames.has(cacheKey)){
    const query=new URLSearchParams({conversation_id:state.hub.conversationId,key});
    if(message.plan.job_id){query.set("job_id",message.plan.job_id);query.set("revision",message.plan.revision);}
    frames.set(cacheKey,api(`/hub/plans/${encodeURIComponent(message.plan.id)}/dataset?${query}`)
      .catch(error=>{frames.delete(cacheKey);throw error;}));
  }
  return frames.get(cacheKey);
}
function hubPlanDataset(plan){
  const first=plan.steps.find(step=>step.input);
  const steps=first?plan.steps.filter(step=>step.branch===first.branch&&step.energy===first.energy):plan.steps;
  const data=steps.find(step=>step.action==="data")?.output;
  const candidates=data?.candidates||[];
  const fit=steps.find(step=>step.action==="fit");
  if(fit?.dataset_key)return {dataset_key:fit.dataset_key};
  const id=fit?.input.dataset_frame_id||first?.input.dataset_frame_id;
  return candidates.find(item=>item.id===id)||(id?null:data?.selected||null);
}
function renderHubOpticalTabs(result){
  $("opticalResultView")?.remove();
  const run=state.hub.opticalRun;
  if(!run?.results.includes(result))return;
  const controls=document.createElement("div");
  controls.className="es-result-switch";
  controls.id="opticalResultView";
  if(run.results.length>1){
    const select=document.createElement("select");
    select.setAttribute("aria-label",alphaText("Кривая","Curve"));
    run.results.forEach((calculation,index)=>{
      const label=calculation.fit?alphaText("Подгонка","Fitted calculation"):alphaText("Исходный расчёт","Initial calculation");
      const energy=hubResultEnergy(calculation.input.energy_mev,calculation.input.energy_frame);
      select.add(new Option(label+(energy?", "+energy:""),String(index),false,calculation===result));
    });
    select.addEventListener("change",()=>presentHubOpticalResult(run.results[Number(select.value)]));
    controls.append(select);
  }
  if(result.solver_comparison?.compared){
    const solvers=document.createElement("button");
    solvers.type="button";solvers.textContent=tr("solver_agent_compare");
    solvers.addEventListener("click",()=>{
      const panel=$("solverComparisonPanel");
      panel.open=true;
      panel.scrollIntoView({block:"nearest",behavior:"smooth"});
    });
    controls.append(solvers);
  }
  if(controls.childElementCount)$("opticalCrossChart").before(controls);
  if(run.fitIssue){
    const notice=document.createElement("p");
    notice.className="notice";
    notice.textContent=localizedText(run.fitIssue);
    $("opticalSummary").append(notice);
  }
}
function presentHubOpticalResult(result){
  const values=result.input;
  $("wsProjectile").value=values.projectile;
  $("wsTarget").value=values.target;
  setOpticalField("wsEnergy",values.energy_mev);
  $("wsEnergyFrame").value=values.energy_frame;
  const parameters=result.adaptive_final_parameters||(result.fit?.accepted?result.fit.parameters:{});
  applyOpticalPayloadToCalculator({...values,...parameters},{preview:false});
  syncWorkspaceFields();updateElasticContext();renderCurrentDatasetState();
  state.opticalResult=result;renderOpticalResult(result);
}
async function openHubPlanDataset(message,button){
  const hub=state.hub,generation=hub.generation;
  const cache=hubResearchState(message), planId=message.plan.id, preview=Symbol();
  cache.preview=preview;
  const label=button.textContent;
  button.disabled=true;
  button.textContent=alphaText("Открываем…","Opening…");
  try{
    const frame=await getHubPlanFrame(message,button.dataset.datasetKey);
    if(generation!==hub.generation||message.plan.id!==planId||cache.preview!==preview)return;
    const previous=hubMessageNodes.get(message)?.node.querySelector("details[data-hub-frame]");
    if(previous)previous.open=true;
    message.data={...message.data,datasets:[frame]};
    renderHubMessages();
    hubMessageNodes.get(message)?.node.querySelector("details[data-hub-frame]")?.querySelector("summary")?.scrollIntoView({block:"nearest",behavior:"instant"});
    saveHubMessages();
  }catch(error){if(generation===hub.generation)toast(error.message);}
  finally{button.disabled=false;button.textContent=label;}
}
function hubPotentialSnapshot(){
  const excluded=/^(solver_mode|lcut|lmax|rmax|radial_step|output_angle)/;
  return Object.fromEntries(Object.entries(opticalInputMap()).filter(([key,id])=>!excluded.test(key)&&val(id)!=="")
    .map(([key,id])=>[key,key.endsWith("_form")?val(id):num(id)]));
}
function describeHubPlanRevision(message,previous,next){
  if(!previous||next.revises!==previous.id||previous.branches||next.branches)return;
  const reaction=plan=>{
    const notation=[plan.projectile,plan.target].filter(Boolean).join(" + ");
    return typeof scientificLabel==="function"?scientificLabel(notation):notation;
  };
  const before=reaction(previous),after=reaction(next);
  if(before&&after&&before!==after)message.planReactionChange=before+" → "+after;
  if(previous.frame===next.frame&&previous.energies?.length===1&&next.energies?.length===1&&
    previous.energies[0]!==next.energies[0]){
    message.planEnergyChange=previous.energies[0]+" → "+hubPlanEnergy(next.energies,next.frame);
  }
}
async function editHubReaction(message,editor){
  const hub=state.hub;
  const alert=editor.querySelector("[role=alert]");
  if(hub.activeRequest||confirmingHubPlans.has(message)){
    alert.textContent=alphaText("Дождитесь завершения текущего действия.","Wait for the current action to finish.");
    return;
  }
  const values=Object.fromEntries(new FormData(editor));
  const energies=values.energies.trim()?values.energies.trim().split(/[;\s]+/).map(value=>Number(value.replace(",","."))):[];
  if((!message.plan.standard&&!energies.length)||energies.length>5||energies.some(value=>!Number.isFinite(value)||value<=0)){
    alert.textContent=alphaText("Введите от одной до пяти положительных энергий через точку с запятой.",
      "Enter one to five positive energies separated by semicolons.");
    return;
  }
  const plan=message.plan;
  const request={controller:new AbortController(),generation:hub.generation};
  hub.activeRequest=request;
  $("hubSend").disabled=true;
  editor.querySelector("fieldset").disabled=true;
  alert.textContent=alphaText("Обновляем план…","Updating the plan…");
  try{
    const {plan:next}=await hubPlanRequest(plan,"reaction",{
      projectile:values.projectile.trim(),target:values.target.trim(),channel:values.channel||plan.channel||null,energies,frame:values.frame,
    },request.controller.signal);
    if(hub.activeRequest!==request)return;
    let updated=message;
    if(plan.standard&&plan.job_id){
      message.planSuperseded=true;
      updated={role:"assistant",content:message.content};
      hub.messages.push(updated);
    }
    delete updated.planReactionChange;
    delete updated.planEnergyChange;
    describeHubPlanRevision(updated,plan,next);
    Object.assign(updated,{plan:next,planOpenStep:next.standard?undefined:"",planError:null,planSnapshot:next.uses_workspace?message.planSnapshot:undefined});
    delete updated.standardDatasetKey;
    saveHubMessages();
    renderHubMessages({scrollToEnd:updated!==message});
    const card=$("hubMessages").querySelector(`[data-hub-index="${hub.messages.indexOf(updated)}"]`);
    card?.querySelector('[data-hub-action="confirm-plan"],[data-hub-action="edit-plan"]')?.focus({preventScroll:true});
  }catch(error){
    if(hub.activeRequest===request){
      alert.textContent=error.message.startsWith("Enter a valid")
        ?alphaText("Проверьте обозначения ядер. Например, p и Fe-56.","Check the nuclide notation. For example, p and Fe-56.")
        :alphaText("Не удалось обновить план. Проверьте условия или отправьте уточнение в чат.",
          "Could not update the plan. Check the fields or send the correction in chat.");
    }
  }finally{
    if(hub.activeRequest===request){
      hub.activeRequest=null;
      $("hubSend").disabled=false;
      editor.querySelector("fieldset").disabled=false;
    }
  }
}
function hubPlanRequest(plan, action, changes={}, signal){
  return api(`/hub/plans/${encodeURIComponent(plan.id)}/${action}`,{method:"POST",signal,body:JSON.stringify({
    ...changes,conversation_id:state.hub.conversationId,revision:plan.revision,
  })});
}
async function discardHubPlan(message){
  const generation=state.hub.generation;
  try{await hubPlanRequest(message.plan,"discard");message.planDismissed=true;}
  catch(error){message.planError=error.message;}
  if(generation===state.hub.generation){saveHubMessages();renderHubMessages();}
}
const confirmingHubPlans=new WeakSet();
const resumingHubCheckpoints=new WeakSet();
async function resumeHubCheckpoint(source,checkpoint,changes={}){
  if(checkpoint.resumedJob||resumingHubCheckpoints.has(checkpoint))return;
  if(state.activeOpticalJob||state.opticalSubmitting||state.managedAgentSubmitting)return toast(tr("workflow_running"));
  if(!window.confirm(tr("confirm_resume")))return;
  const {plan}=source;
  const steps=plan.steps.filter(step=>step.branch===checkpoint.branch&&step.energy===checkpoint.requestedEnergy);
  const resumeIndex=steps.findIndex(step=>step.input&&step.action===checkpoint.action);
  if(resumeIndex<0)return toast(tr("no_workflow"));
  const message={role:"assistant",content:tr("resume_workflow"),plan:{...plan,job_id:null,ready:true,
    steps:steps.slice(resumeIndex),branches:null,projectile:checkpoint.projectile,target:checkpoint.target,
    energies:[checkpoint.requestedEnergy],uses_workspace:false,options:{...plan.options,pause_after:null}}};
  state.hub.messages.push(message);
  resumingHubCheckpoints.add(checkpoint);
  try{await confirmHubPlan(message,{source,checkpoint,changes});}
  finally{resumingHubCheckpoints.delete(checkpoint);}
}
async function confirmHubPlan(message,continuation=null){
  const hub=state.hub,plan=message.plan;
  if(!plan?.ready||plan.job_id||message.planDismissed||message.planSuperseded||confirmingHubPlans.has(message)||hub.activeRequest)return;
  const opticalPlan=Boolean(plan.steps.find(step=>step.input)?.input?.solver_mode);
  if(opticalPlan&&(state.activeOpticalJob||state.opticalSubmitting||state.managedAgentSubmitting))return toast(tr("workflow_running"));
  const generation=hub.generation;
  if(plan.uses_workspace&&message.planSnapshot!==JSON.stringify(hubPotentialSnapshot())){
    message.planError=alphaText("Поля калькулятора изменились. Уточните план и подтвердите заново.","Calculator inputs changed. Revise the plan and confirm again.");
    renderHubMessages();return;
  }
  confirmingHubPlans.add(message);
  let ownedJob=null;
  let lastStatus="";
  try{
    let confirmed,frame;
    if(continuation){
      const {source,checkpoint,changes}=continuation;
      const started=await api(`/hub/jobs/${encodeURIComponent(source.plan.job_id)}/resume/${encodeURIComponent(checkpoint.id)}`,{
        method:"POST",body:JSON.stringify({conversation_id:hub.conversationId,...changes}),
      });
      if(generation!==hub.generation)return;
      confirmed={...plan,job_id:started.job_id};
      frame=started.dataset;
    }else{
      const candidate=hubPlanDataset(plan);
      [confirmed,frame]=await Promise.all([hubPlanRequest(plan,"confirm"),
        candidate?getHubPlanFrame(message,candidate.dataset_key).catch(error=>{message.planError=error.message;return null;}):null]);
    }
    if(generation!==hub.generation)return;
    message.plan=confirmed;
    hub.presentedPlanJob=confirmed.job_id;
    if(!state.activeOpticalJob){
      state.activeOpticalJob=ownedJob=confirmed.job_id;
      updateScientificFitAvailability();
    }
    const first=confirmed.steps.find(step=>step.input);
    const optical=first?.input?.solver_mode;
    const decay=["alpha","beta","ec"].includes(first?.action);
    if(optical){
      openHubSection("elastic");
      $("wsProjectile").value=first.input.projectile;
      $("wsTarget").value=first.input.target;
      setOpticalField("wsEnergy",first.input.energy_mev);
      $("wsEnergyFrame").value=first.input.energy_frame;
      const dataset=frame||datasetById(first.input.dataset_frame_id);
      state.hub.opticalRun=null;
      renderSolverComparison(null);
      state.autofitTrials=[];state.selectedAutofitTrial=null;
      state.trace=[];state.selectedTrace=null;
      state.workflow=null;state.workflowId=null;
      updateWorkflowStatus(null);
      setCurrentDatasetLocal(dataset,{preview:false});
      applyOpticalPayloadToCalculator(first.input,{preview:false});
      syncWorkspaceFields();
      updateElasticContext();
      consumeOpticalJobPreview({stage:"experiment"},{status:"running",progress:1});
    }else if(decay){
      openHubSection(first.action==="alpha"?"alpha_decay":"beta_decay",{notation:first.input.notation});
      $(first.action==="alpha"?"alphaResult":"betaResult").textContent=confirmed.job_id;
    }
    const snapshot=optical?opticalInputSnapshot():null;
    const id=encodeURIComponent(confirmed.job_id);
    const deadline=Date.now()+15*60*1000;
    while(generation===hub.generation&&Date.now()<deadline){
      const job=await api(`/jobs/${id}?summary=true`);
      if(generation!==hub.generation)return;
      message.planStatus=job.status;
      lastStatus=job.status;
      if(hub.presentedPlanJob===confirmed.job_id&&optical&&["queued","running"].includes(job.status)){
        consumeOpticalJobPreview(job.result_preview||{stage:job.stage},job);
      }
      saveHubMessages();renderHubMessages();
      if(job.status==="completed"){
        const result=(await api(`/jobs/${id}`)).result;
        if(generation!==hub.generation)return;
        if(continuation)continuation.checkpoint.resumedJob=confirmed.job_id;
        const steps=result.steps||[];
        message.planStepResults=steps.map(({action,branch,energy,status})=>({action,branch,energy,status}));
        message.checkpoints=steps.filter(step=>step.status==="paused").map(step=>{
          const input=confirmed.steps.find(row=>row.action===step.action&&row.branch===step.branch&&row.energy===step.energy)?.input;
          return {id:step.workflow_id,stage:step.paused_after,action:step.action,branch:step.branch,requestedEnergy:step.energy,
            projectile:input?.projectile,target:input?.target,energy:input?.energy_mev,frame:input?.energy_frame};
        });
        message.planOutcomes=steps.filter(step=>["calculate","fit","omp_screen"].includes(step.action)).map(({action,branch,result,status,energy})=>({
          action,branch,status,energy:result?.input?.energy_mev??energy,frame:result?.input?.energy_frame||"",
          potential:result?.omp_selection?.name,
          outcome:action==="fit"&&["completed","failed","skipped"].includes(status)?opticalOutcome(result,status):undefined,
          experiment:describeOpticalExperiment(result,frame),
          candidates:result?.omp_screen?.map(({status})=>({status})),
        }));
        if(result.partial)message.planStatus="partial";
        else if(message.checkpoints.length)message.planStatus="paused";
        const completed=steps.find(step=>step.action===first.action)?.result;
        if(hub.presentedPlanJob!==confirmed.job_id)return;
        if(optical)updateAgentProgress({status:result.partial?"failed":message.checkpoints.length?"paused":"completed",progress:100});
        if(optical&&snapshot===opticalInputSnapshot()){
          const matching=steps.filter(step=>step.branch===first.branch&&step.energy===first.energy);
          const opticalResults=matching.flatMap(step=>step.result?[step.result]:[]);
          state.trace=steps.flatMap(step=>(step.trace||step.result?.adaptive_trace||[]).map(node=>({
            ...node,title:`${node.title||node.id} · ${step.result?.input?.energy_mev??step.energy} MeV`,
          })));
          renderTrace();
          if(opticalResults.length){
            const trials=matching.flatMap(({result:calc,action})=>[
              ...(calc?.omp_trials||[]).map(trial=>({...trial,trial_kind:"baseline",
                stage:{name:`${calc.input.energy_mev} MeV ${calc.input.energy_frame.toUpperCase()}`}})),
              ...(calc?.adaptive_fit_trials||[]).map(trial=>({...trial,trial_kind:"fit"})),
              ...(action==="fit"&&calc?.fit&&!calc.adaptive_fit_trials?[{calculation:calc,trial_kind:"fit",omp_selection:calc.omp_selection,
                before_quality:calc.quality_before,after_quality:calc.quality_after,comparison:calc.fit.quality_decision}]:[]),
            ]);
            const fitIssue=matching.find(step=>step.action==="fit"&&step.status!=="completed")?.error||
              confirmed.warnings.find(line=>line.startsWith("No compatible fit dataset"));
            hub.opticalRun={dataset:state.currentDataset,results:opticalResults,trials,fitIssue};
            presentHubOpticalResult(opticalResults.at(-1));
          }
          if(message.checkpoints.length){
            const link=document.createElement("button");
            link.type="button";link.textContent=tr("open_trace");link.onclick=()=>showPage("trace");
            $("opticalSummary").prepend(link);
            if(!opticalResults.length)$("opticalSummary").replaceChildren(tr("workflow_paused")+" ",link);
          }
        }
        else if(first?.action==="alpha"&&$("alphaNotation")?.value===first.input.notation&&completed){
          state.alphaDecay.last=completed;renderAlphaDecayResult(completed);
        }else if(decay&&$("betaNotation")?.value===first.input.notation&&completed){
          state.betaDecay.last=completed;renderBetaResult(completed);
        }
        return;
      }
      if(["failed","cancelled"].includes(job.status))throw new Error(job.error||job.message||job.status);
      await new Promise(resolve=>setTimeout(resolve,600));
    }
    if(generation===hub.generation)throw new Error(alphaText("Истекло время ожидания. Задание доступно по номеру.","Wait expired. The job remains available by ID."));
  }catch(error){
    if(generation===hub.generation){
      message.planError=error.message;
      if(continuation&&!message.plan.job_id)message.planDismissed=true;
      if(opticalPlan&&ownedJob&&hub.presentedPlanJob===ownedJob){
        updateAgentProgress({status:lastStatus==="cancelled"?"cancelled":"failed"});
        $("opticalSummary").textContent=lastStatus==="cancelled"?tr("workflow_stopped"):error.message;
      }
    }
  }
  finally{
    if(ownedJob&&state.activeOpticalJob===ownedJob){state.activeOpticalJob=null;updateScientificFitAvailability();}
    confirmingHubPlans.delete(message);
    if(generation===hub.generation){saveHubMessages();renderHubMessages();}
  }
}
function hubWorkspaceContext(){return {projectile:$("wsProjectile")?.value||null,target:$("wsTarget")?.value||null,energy_mev:Number($("wsEnergy")?.value)||null,energy_frame:$("wsEnergyFrame")?.value||null,dataset_id:$("wsDataset")?.value||null};}
function renderHubStatus(){
  const status=$("hubRouterStatus");
  if(status)status.textContent=state.hub.upload?tr("hub_loading"):state.hub.jobStatus||"";
}
function resetHubChat(){
  const hub=state.hub,input=$("hubInput");
  if((hub.messages.length||input.value||hub.upload)&&!window.confirm(tr("hub_reset_confirm")))return;
  hub.generation++;
  const previousId=hub.conversationId;
  hub.conversationId=crypto.randomUUID();
  try{sessionStorage.setItem("nrv_hub_conversation",hub.conversationId);}catch{}
  void api("/hub/plans/close",{method:"POST",body:JSON.stringify({conversation_id:previousId})}).catch(()=>{});
  hub.activeRequest?.controller.abort();
  hub.upload?.abort();
  hub.activeRequest=null;
  hub.upload=null;
  hub.jobStatus="";
  hub.lastRoute=null;
  hub.explicitContext=null;
  hub.messages=[];
  input.value="";
  $("hubAttachment").value="";
  $("hubFileUnit").value="";
  $("hubSend").disabled=false;
  $("hubAttach").disabled=false;
  saveHubMessages();
  renderHubStatus();
  renderHubMessages({scrollToEnd:true});
  input.focus({preventScroll:true});
}
async function sendHubMessage(override){
  if(state.hub.activeRequest)return;
  const input=$("hubInput"),query=typeof override==="string"?override:input?.value.trim();if(!query)return;
  const message={role:"assistant",pending:true};
  const request={id:crypto.randomUUID(),controller:new AbortController(),generation:state.hub.generation};
  const history=state.hub.messages.filter(m=>!m.pending&&!m.error&&!m.plan&&m.kind!=="greeting").slice(-8).map(({role,content})=>({role,content}));
  state.hub.activeRequest=request;
  input.value="";
  state.hub.messages.push({role:"user",content:query},message);
  $("hubSend").disabled=true;
  renderHubMessages({scrollToEnd:true});
  saveHubMessages();
  let progressTimer;
  try{
    const context={...state.hub.explicitContext};
    const current=[...state.hub.messages].reverse().find(item=>item.plan&&!item.planDismissed&&!item.planSuperseded);
    if(current?.plan.standard&&!current.plan.job_id)context.standard_draft=true;
    if(current?.plan.standard&&current.plan.job_id)context.standard_run={
      plan_id:current.plan.id,revision:current.plan.revision,job_id:current.plan.job_id,variant_id:current.standardSelection,
    };
    const memory=state.hub.messages.findLast(item=>item.researchMemory)?.researchMemory;
    if(memory)context.research_memory=memory;
    if(context.standard_run||context.standard_draft||memory){
      const progressUrl="/hub/research/progress/"+request.id+"?"+new URLSearchParams({conversation_id:state.hub.conversationId});
      const poll=async()=>{
        if(state.hub.activeRequest!==request||!message.pending)return;
        try{
          const progress=await api(progressUrl,{signal:request.controller.signal});
          if(state.hub.activeRequest!==request||!message.pending)return;
          if(progress.skills?.length&&String(progress.skills)!==String(message.researchProgress)){
            message.researchProgress=progress.skills;
            renderHubMessages();
          }
        }catch{}
        if(state.hub.activeRequest===request&&message.pending)progressTimer=setTimeout(poll,700);
      };
      progressTimer=setTimeout(poll,450);
    }
    const usePotential=/(?:текущ[\p{L}]*|выбранн[\p{L}]*)\s+(?:потенциал|омп)|(?:current|selected) (?:potential|omp)/iu.test(query);
    if(usePotential){
      const workspace=hubWorkspaceContext();
      Object.assign(context,workspace,{dataset_id:context.dataset_id||workspace.dataset_id});
    }
    if(state.hub.lastRoute?.id)context.last_section=state.hub.lastRoute.id;
    const data=await api("/hub/ask",{method:"POST",signal:request.controller.signal,body:JSON.stringify({
      query,history,context,use_llm:true,locale:state.lang,conversation_id:state.hub.conversationId,request_id:request.id,
      optical_fit_preferences:fittingPreferences(),
      ...(usePotential?{workspace_potential:hubPotentialSnapshot()}:{}),
    })});
    if(state.hub.activeRequest!==request)return;
    if(data.variant_reference?.variant_id&&current?.plan.job_id===data.variant_reference.job_id){
      selectHubResearchVariant(current,data.variant_reference.variant_id,true);
      requestAnimationFrame(()=>hubMessageNodes.get(current)?.node.querySelector(".hub-research")?.scrollIntoView({block:"nearest"}));
    }
    if(data.plan){
      const previous=[...state.hub.messages].reverse().find(item=>item.plan)?.plan;
      const next=data.plan;
      describeHubPlanRevision(message,previous,next);
      for(const earlier of state.hub.messages){
        if(earlier.plan&&(!earlier.plan.job_id||earlier.plan.standard))earlier.planSuperseded=true;
      }
    }
    const route=data.section||{};
    state.hub.lastRoute=route;
    delete message.researchProgress;
    Object.assign(message,{
      pending:false,content:data.answer||data.message||route.description||tr("hub_open_section"),
      route,reaction:data.reaction||null,confidence:data.confidence,reason:data.reason,
      notation:data.notation,data:data.data,
      plan:data.plan,planSnapshot:data.plan?.uses_workspace?JSON.stringify(hubPotentialSnapshot()):undefined,
      researchMemory:data.research_memory,researchTable:data.research_table,
      modelElapsedMs:data.model_answer===true?data.response_meta?.model_elapsed_ms:undefined,
    });
    const candidate=data.plan&&hubPlanDataset(data.plan);
    if(candidate&&!data.plan.standard)void getHubPlanFrame(message,candidate.dataset_key).catch(()=>{});
    saveHubMessages();renderHubMessages();
    if(data.job_id)await watchHubCalculation(data.job_id,message,request);
  }catch(e){
    if(state.hub.activeRequest!==request)return;
    delete message.researchProgress;
    const ru=state.lang==="ru";
    const detail=e.name==="AbortError"?(ru?"Запрос прерван или истекло время ожидания.":"Request cancelled or timed out."):e.message;
    if(message.pending)Object.assign(message,{pending:false,error:true,content:detail});
    else message.jobError=detail;
    saveHubMessages();renderHubMessages();
  }finally{
    clearTimeout(progressTimer);
    if(state.hub.activeRequest===request){
      state.hub.activeRequest=null;
      if($("hubSend"))$("hubSend").disabled=false;
      state.hub.jobStatus="";renderHubStatus();
    }
  }
}

async function watchHubCalculation(id,message,request){
  state.activeOpticalJob=id;const deadline=Date.now()+15*60*1000;
  try{
    while(Date.now()<deadline){
      await new Promise(resolve=>setTimeout(resolve,500));
      const job=await api(`/jobs/${encodeURIComponent(id)}?summary=true`);
      if(state.hub.generation===request.generation){
        state.hub.jobStatus=job.message||job.stage||"";
        renderHubStatus();
      }
      if(job.status==='completed'){
        const result=(await api(`/jobs/${encodeURIComponent(id)}`)).result;
        if(state.activeOpticalJob===id){state.opticalResult=result;renderOpticalResult(result);}
        if(state.hub.generation!==request.generation)return;
        const integral=result.integral_cross_sections||{};
        const m=message;m.content+='\n'+Object.entries(integral).filter(([k,v])=>typeof v==='number').map(([k,v])=>`${k}: ${v} mb`).join('\n');
        const series=result.series||{};m.content+='\n'+(series.angles_deg||[]).slice(0,5).map((angle,i)=>`θ=${angle}°: ${series.calculated_before?.[i]} ${String(series.observable||'').includes('ratio')?'1':'mb/sr'}`).join('\n');
        m.content+='\n'+(state.lang==='ru'?'Расчёт готов. Графики доступны в окне упругого рассеяния.':'Calculation complete. Plots are available in the optical model.');
        m.route={id:'elastic',title:state.lang==='ru'?'Упругое рассеяние':'Elastic scattering'};
        saveHubMessages();renderHubMessages();return;
      }
      if(job.status==='failed'||job.status==='cancelled')throw new Error(job.error||job.message||job.status);
    }
    if(state.activeOpticalJob===id&&state.hub.generation===request.generation)await cancelOpticalJob();
    throw new Error('Calculation timed out.');
  }finally{if(state.activeOpticalJob===id)state.activeOpticalJob=null;}
}

async function uploadHubAttachment(event){
 const input=event.target,file=input.files?.[0];
 input.value="";
 if(!file||state.hub.upload)return;
 if(file.size>10*1024*1024){toast(tr("hub_file_limit"));return;}
 const controller=new AbortController();
 const generation=state.hub.generation;
 state.hub.upload=controller;
 $("hubAttach").disabled=true;
 renderHubStatus();
 try{
  const form=new FormData(),context=state.hub.explicitContext||{};
  form.append('file',file);form.append('projectile',context.projectile||'');form.append('target',context.target||'');if(context.energy_mev)form.append('energy_mev',String(context.energy_mev));form.append('unit',$('hubFileUnit').value);
  const data=await api('/hub/upload',{method:'POST',body:form,signal:controller.signal});
  if(state.hub.generation!==generation)return;
  state.hub.messages.push({role:'user',content:file.name});
  state.hub.messages.push({role:'assistant',content:(state.lang==='ru'?'Загружено точек: ':'Imported points: ')+(data.frame.points||[]).length+' · '+data.frame.y_unit,data:{datasets:[data.frame]}});
  saveHubMessages();renderHubMessages();
 }catch(error){if(state.hub.generation===generation)toast(error.message)}
 finally{
  if(state.hub.upload===controller){
    state.hub.upload=null;
    $("hubAttach").disabled=false;
    renderHubStatus();
  }
 }
}

async function useHubDataset(index,datasetIndex){
 const frame=hubDatasets(state.hub.messages[index]||{})[datasetIndex];if(!frame)return;
 const generation=state.hub.generation;
 try{
  const saved=await api('/kb/datasets',{method:'POST',body:JSON.stringify({frame,source:frame.source||'user_file'})});
  const dataset=saved.record||frame;state.datasets=[dataset,...state.datasets.filter(item=>item.id!==dataset.id)];
  await refreshDatasetSelector();if(state.hub.generation!==generation)return;
  setCurrentDatasetLocal(dataset,{syncSystem:true,renderCharts:true});state.hub.explicitContext=hubWorkspaceContext();openHubSection('elastic');
 }catch(error){toast(error.message)}
}
function hubFirst(obj,paths){for(const path of paths){let cur=obj,ok=true;for(const key of path.split(".")){if(cur&&typeof cur==="object"&&key in cur)cur=cur[key];else{ok=false;break}}if(ok&&cur!==null&&cur!==undefined&&cur!=="")return cur;}return null;}
function applyHubReaction(index){const r=state.hub.messages[index]?.reaction;if(!r)return;const p=hubFirst(r,["projectile.normalized","projectile","reaction.projectile","entities.projectile.normalized"]),t=hubFirst(r,["target.normalized","target","reaction.target","entities.target.normalized"]),e=Number(hubFirst(r,["energy_mev","beam_energy_mev","reaction.energy_mev","energy.value"]));if(p&&$("wsProjectile"))$("wsProjectile").value=particleText(p);if(t&&$("wsTarget"))$("wsTarget").value=particleText(t);if(Number.isFinite(e)&&$("wsEnergy"))setOpticalField("wsEnergy",e);syncWorkspaceFields();scheduleInitialPotential();renderCurrentDatasetState();state.hub.explicitContext=hubWorkspaceContext();toast(tr("workspace_updated"));}

async function loadHubSections(){try{state.hub.sections=await api("/hub/sections");renderHubDrawer()}catch(e){$("hubDrawerScroll").innerHTML=`<div class="notice">${esc(e.message)}</div>`}}
function renderHubDrawer(){
  const root=$("hubDrawerScroll");
  if(!root)return;
  const groups=state.hub.sections?.groups||[];
  const allowedPlaceholders=["inelastic","transfer"];
  const reactionOrder=["elastic",...allowedPlaceholders,"experimental_data"];
  root.innerHTML=groups.map(group=>{
    const sections=group.sections.filter(section=>section.id!=="optical_model"&&
      (section.kind!=="placeholder"||allowedPlaceholders.includes(section.id)));
    if(!sections.length)return "";
    if(group.id==="nuclear_reactions")sections.sort((a,b)=>reactionOrder.indexOf(a.id)-reactionOrder.indexOf(b.id));
    return `<details class="hub-group" open><summary>${esc(state.lang==="ru"?group.title_ru:group.title_en)}</summary>
      <div class="hub-group-items">${sections.map(section=>{
        const title=section.id==="agent_trace"?tr("nav_trace"):state.lang==="ru"?section.title_ru:section.title_en;
        return `<button type="button" onclick="openHubSection('${esc(section.id)}')"><b>${esc(title)}</b></button>`;
      }).join("")}</div></details>`;
  }).join("");
}
function hubSection(id){for(const g of state.hub.sections?.groups||[])for(const s of g.sections||[])if(s.id===id)return s;return null;}
function openHubSection(id,options={}){
  closeHubNuclide(false);
  if(id!=='alpha_decay'){state.alphaDecay.controller?.abort();state.alphaDecay.sequence=(state.alphaDecay.sequence||0)+1;}if(id!=='beta_decay'){state.betaDecay.controller?.abort();state.betaDecay.sequence++;}
  closeHubDrawer();state.hub.activeSection=id;const directTargets={elastic:"optical",experimental_data:"experiments",optical_model:"optical",agent_trace:"trace",modules:"modules",knowledge:"knowledge"};const section=hubSection(id)||{id,title_ru:id,title_en:id,description_ru:"",description_en:"",kind:directTargets[id]?"existing":"placeholder",target_page:directTargets[id]||null};state.hub.lastRoute={id,title:state.lang==="ru"?section.title_ru:section.title_en};
  if(section.kind==="existing"&&section.target_page){showPage(section.target_page);return;}
  showPage("hub");$("hub").dataset.view=id;$("hubHomeView")?.classList.add("hidden");$("hubStage")?.classList.add("active");
  if(id==="nuclide_map")renderHubNuclideMapSection();else if(id==="alpha_decay")renderAlphaDecaySection(options.notation||"U-238");else if(id==="beta_decay")renderBetaDecaySection(options.notation||"Ti-51");else renderHubPlaceholder(section);
  const sectionNav={nuclide_map:"nrvMapNavButton",alpha_decay:"nrvAlphaNavButton",beta_decay:"nrvBetaNavButton"}[id];
  if(sectionNav){
    document.querySelector('#tabs button[data-page="hub"]')?.classList.remove("active");
    $(sectionNav).classList.add("active");
  }
}
function renderHubPlaceholder(section){const title=state.lang==="ru"?section.title_ru:section.title_en;$("hubStageActions").innerHTML="";$("hubStageBody").innerHTML=`<div class="hub-card" style="padding:24px"><h2>${esc(title)}</h2><p>${esc(alphaText("Раздел пока недоступен.","This section is not yet available."))}</p></div>`;}

async function renderHubNuclideMapSection(){
  $("hubStageActions").innerHTML="";$("hubStageBody").innerHTML=`<div class="hub-stage-head"><div><h2>${esc(tr("hub_map"))}</h2></div></div><div class="hub-map-card"><div class="hub-map-toolbar"><input id="hubNuclideSearch" placeholder="${esc(tr("hub_map_search_ph"))}"><button class="hub-soft-btn" type="button" onclick="hubSearchNuclide()">${esc(tr("hub_map_search"))}</button><button class="hub-soft-btn" type="button" onclick="hubResetMap()">${esc(tr("hub_map_reset"))}</button><button class="hub-soft-btn" type="button" onclick="hubToggleMapFullscreen()">⛶ ${esc(alphaText("На весь экран","Fullscreen"))}</button><button class="hub-soft-btn" type="button" onclick="hubZoomMap(1.2)">＋</button><button class="hub-soft-btn" type="button" onclick="hubZoomMap(.83)">−</button><span id="hubMapStatus" class="muted" style="font-size:11px"></span></div><div id="hubMapViewport" class="hub-map-viewport"><div id="hubMapSurface" class="hub-map-surface"></div><div id="hubMapPreview" class="hub-map-placeholder"></div></div><div class="hub-map-legend">${nuclideLegend()}</div></div>`;
  $("hubNuclideSearch")?.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();hubSearchNuclide()}});bindHubMapViewport();await loadHubMapData();
}
function hubNuclideItems(data){return nuclideItemsFromResponse(data).map(normalizedNuclide).filter(x=>Number.isFinite(x.z)&&Number.isFinite(x.n)&&x.label)}
function hubMapPreviewHtml(){
  // Schematic, explicitly not nuclear reference data. Actual isotope positions
  // are rendered only from measured/local chart records returned by NRV.
  const blocks=[];
  for(let z=4;z<112;z+=4){const n=z+Math.floor(z*z/180);for(let i=-4;i<=4;i++){
    const x=50+(n+i)*3.0,y=330-z*2.5;
    blocks.push(`<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="2.6" height="2.6" rx=".3" fill="${i===0?'#276152':'#B1B7AB'}" opacity=".55"/>`);
  }}
  return `<div><svg class="hub-map-preview" viewBox="0 0 680 370" role="img" aria-label="${esc(alphaText('Схематичный предварительный вид','Schematic preview'))}"><g>${blocks.join('')}</g></svg><div class="hub-map-hint">${esc(alphaText('Предпросмотр · загрузка данных…','Preview · loading data…'))}</div></div>`;
}
function hubToggleMapFullscreen(){const card=document.querySelector('.hub-map-card');if(!card)return;if(document.fullscreenElement){document.exitFullscreen?.();return;}card.requestFullscreen?.().then(()=>requestAnimationFrame(hubResetMap)).catch(e=>toast(e.message));}
const HUB_CHART_CACHE_KEY='nrv_hub_chart_decay_schema8_nrv1';
async function loadHubMapData(){
  const preview=$('hubMapPreview');
  if(preview)preview.innerHTML=hubMapPreviewHtml();
  if(state.hub.nuclides.length){renderHubMapCells();return;}
  try{
    const packed=JSON.parse(localStorage.getItem(HUB_CHART_CACHE_KEY)||'null');
    if(packed&&Array.isArray(packed.items)&&Date.now()-packed.timestamp<30*86400e3&&packed.items.length){
      state.hub.nuclides=packed.items;renderHubMapCells();
    }
  }catch{}
  // Don't block UI while NRV generates its first persistent chart snapshot.
  const started=Date.now();
  while($('hubMapViewport')&&Date.now()-started<120000){
    try{
      const data=await api('/hub/nuclides/chart-fast?z_min=0&z_max=118');
      const rows=hubNuclideItems(data);
      if(rows.length){
        state.hub.nuclides=rows;
        try{localStorage.setItem(HUB_CHART_CACHE_KEY,JSON.stringify({timestamp:Date.now(),items:rows}))}catch{}
        renderHubMapCells();
        if($('hubMapStatus'))$('hubMapStatus').textContent=data.decay_source?.available===false?alphaText('Источник распадов недоступен · показаны нейтральные категории','Decay source unavailable · neutral categories shown'):'';
        return;
      }
      if(data.error&&$('hubMapStatus'))$('hubMapStatus').textContent=String(data.error).slice(0,180);
      if(data.building===false)return;
      else if($('hubMapStatus'))$('hubMapStatus').textContent=alphaText('Загрузка данных…','Loading data…');
    }catch(e){
      if(state.hub.nuclides.length)return;
      if($('hubMapStatus'))$('hubMapStatus').textContent=e.message;
    }
    await new Promise(resolve=>setTimeout(resolve,Date.now()-started<2000?150:2200));
  }
  if(!state.hub.nuclides.length&&$('hubMapStatus'))$('hubMapStatus').textContent=alphaText('Первичная загрузка продолжается. Откройте карту повторно через минуту.','Initial build is still running. Reopen this map in a minute.');
}

function hubDecayClass(item){return decayClass(item)}
function hubNuclideInk(item){
  if(item.decay_segments?.length>1&&item.decay_segments.every(({category})=>!['stable','beta-minus','sf'].includes(category))){
    return 'ink-dark';
  }
  return nuclideInk(item);
}
function renderHubMapCells(){const root=$("hubMapSurface"),items=state.hub.nuclides;if(!root)return;const cell=24,maxN=Math.max(1,...items.map(x=>x.n)),maxZ=Math.max(1,...items.map(x=>x.z));root.style.width=`${(maxN+4)*cell}px`;root.style.height=`${(maxZ+4)*cell}px`;root.innerHTML=items.map(x=>`<button class="hub-nuclide ${hubDecayClass(x)} ${hubNuclideInk(x)}" style="left:${x.n*cell}px;bottom:${x.z*cell}px;background:${nuclideBaseColor(x)}" aria-label="${esc(x.label)}" data-nuclide="${esc(x.label)}" onmouseenter="hubHoverNuclide(event,'${esc(x.label)}')" onmouseleave="hubLeaveNuclide()" onclick="event.stopPropagation();openHubNuclide('${esc(x.label)}',{origin:this,fromMap:true})">${nuclidePaint(x)}<span>${esc(x.a||"")}</span><b>${esc(String(x.symbol||x.label).replace(/[-\d]/g,""))}</b></button>`).join("");if($('hubMapPreview'))$('hubMapPreview').style.display='none';hubResetMap();}
function hubApplyMapTransform(){
  const surface=$("hubMapSurface"),{scale,x,y}=state.hub.map;
  if(!surface)return;
  // Re-rasterize enlarged labels instead of magnifying a cached 1× layer.
  const zoom=Math.max(1,scale);
  if(Number(surface.style.zoom)!==zoom)surface.style.zoom=zoom;
  surface.style.transform=`translate(${x/zoom}px,${y/zoom}px) scale(${scale/zoom})`;
}
function hubResetMap(){
 const r=$('hubMapSurface'),v=$('hubMapViewport');if(!r||!v)return;
 const width=parseFloat(r.style.width)||4200,height=parseFloat(r.style.height)||2900;
 const zoom=Math.min(.9,Math.max(.08,Math.min((v.clientWidth-60)/width,(v.clientHeight-60)/height)));
 state.hub.map={scale:zoom,x:(v.clientWidth-width*zoom)/2,y:(v.clientHeight-height*zoom)/2,dragging:false,startX:0,startY:0};hubApplyMapTransform();
}
function hubZoomMap(f){const m=state.hub.map;const old=m.scale,next=Math.max(.08,Math.min(4,old*Number(f||1)));const v=$('hubMapViewport');if(!v)return;const px=v.clientWidth/2,py=v.clientHeight/2;m.x=px-(px-m.x)*next/old;m.y=py-(py-m.y)*next/old;m.scale=next;hubApplyMapTransform();}
function bindHubMapViewport(){const v=$('hubMapViewport');if(!v)return;
 state.hub.mapResizeObserver?.disconnect();state.hub.mapResizeObserver=new ResizeObserver(()=>hubResetMap());state.hub.mapResizeObserver.observe(v);
 v.addEventListener('wheel',e=>{e.preventDefault();hubLeaveNuclide();const m=state.hub.map,rect=v.getBoundingClientRect(),old=m.scale,next=Math.max(.08,Math.min(4,old*(e.deltaY<0?1.12:.89))),px=e.clientX-rect.left,py=e.clientY-rect.top;m.x=px-(px-m.x)*next/old;m.y=py-(py-m.y)*next/old;m.scale=next;hubApplyMapTransform()},{passive:false});
 let pointer, suppressClick=false;
 v.addEventListener('pointerdown',e=>{
   if(!e.isPrimary||e.button!==0)return;
   suppressClick=false;
   pointer={id:e.pointerId,x:e.clientX,y:e.clientY,mapX:state.hub.map.x,mapY:state.hub.map.y};
   hubLeaveNuclide();
 });
 v.addEventListener('pointermove',e=>{
   if(pointer?.id!==e.pointerId)return;
   const dx=e.clientX-pointer.x,dy=e.clientY-pointer.y,m=state.hub.map;
   if(!m.dragging){
     if(Math.hypot(dx,dy)<5)return;
     m.dragging=true;
     suppressClick=true;
     hubLeaveNuclide();
     v.classList.add('dragging');
     v.setPointerCapture(e.pointerId);
   }
   m.x=pointer.mapX+dx;
   m.y=pointer.mapY+dy;
   hubApplyMapTransform();
 });
 const stop=e=>{
   if(pointer?.id!==e.pointerId)return;
   pointer=null;
   state.hub.map.dragging=false;
   v.classList.remove('dragging');
 };
 for(const name of ['pointerup','pointercancel','lostpointercapture'])v.addEventListener(name,stop);
 v.addEventListener('pointerleave',e=>{if(!state.hub.map.dragging)stop(e);hubLeaveNuclide();});
 v.addEventListener('click',e=>{
   if(suppressClick&&e.detail){e.preventDefault();e.stopPropagation();suppressClick=false;}
 },true);
 v.addEventListener('dragstart',e=>e.preventDefault());
}

async function hubSearchNuclide(){const q=$("hubNuclideSearch")?.value.trim();if(!q)return;const direct=state.hub.nuclides.find(x=>x.label.toLowerCase()===q.toLowerCase()||`${x.symbol}${x.a}`.toLowerCase()===q.replace(/[-\s]/g,"").toLowerCase());if(direct){const cell=24,v=$("hubMapViewport");state.hub.map.scale=Math.max(1.35,state.hub.map.scale);state.hub.map.x=(v?.clientWidth||800)/2-(direct.n*cell+cell/2)*state.hub.map.scale;state.hub.map.y=(v?.clientHeight||560)/2-(parseFloat($("hubMapSurface").style.height)-direct.z*cell-cell/2)*state.hub.map.scale;hubApplyMapTransform();openHubNuclide(direct.label);return}try{const d=await api("/input/resolve",{method:"POST",body:JSON.stringify({value:q,role:"participant",use_llm:true})});const label=d?.nucleus?.normalized||d?.normalized||d?.candidates?.[0]?.normalized;if(label)openHubNuclide(label);else toast(tr("no_choices"))}catch(e){toast(e.message)}}

function hubHoverNuclide(event,label){
  hubLeaveNuclide();
  if(state.hub.map.dragging||event.buttons)return;
  const {clientX:x,clientY:y}=event,cell=event.currentTarget;
  state.hub.hoverTimer=setTimeout(()=>{
    const item=state.hub.nuclides.find(row=>row.label===label),tip=$("hubTooltip");
    if(!item||!tip||!cell.matches(":hover"))return;
    const {a,z,n,symbol,half_life:half,primary_decay:decay,abundance,mass_excess_kev:mass}=item;
    const number=new Intl.NumberFormat(state.lang,{maximumFractionDigits:2});
    const halfLife=String(half||"").replace(/^(\S+)\s+(\S+)\s+(\d+(?:\.\d+)?)$/, "$1 ± $3 $2");
    const mode={A:"α","B-":"β⁻","B+":"β⁺/EC",B:"β",SF:alphaText("Спонтанное деление","Spontaneous fission")}[decay]||decay;
    const branch=item.decay_modes?.find(row=>row.mode===decay&&!row.possible)?.branch_pct;
    const decayLabel=mode&&Number.isFinite(branch)?mode+" "+number.format(branch)+" %":mode;
    const rows=[
      [alphaText("Период полураспада","Half-life"),item.stable?alphaText("Стабильное","Stable"):halfLife],
      [alphaText("Канал распада","Decay mode"),decayLabel],
      [alphaText("Распространённость","Abundance"),abundance&&number.format(abundance.value)+" %"],
      [alphaText("Избыток массы","Mass excess"),Number.isFinite(mass)&&number.format(mass/1000)+" "+alphaText("МэВ","MeV")]
    ];
    (document.fullscreenElement||document.body).append(tip);
    tip.innerHTML=`<header><strong><sup>${esc(a)}</sup>${esc(symbol)}</strong><span>Z ${esc(z)} &nbsp; N ${esc(n)} &nbsp; A ${esc(a)}</span></header>
      <dl>${rows.filter(([,value])=>value).map(([name,value])=>`<div><dt>${esc(name)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>`;
    tip.classList.remove("hidden");
    const {width,height}=tip.getBoundingClientRect();
    tip.style.left=`${Math.max(8,Math.min(innerWidth-width-8,x+16))}px`;
    tip.style.top=`${Math.max(8,y+16+height>innerHeight?y-height-12:y+16)}px`;
  },240);
}
function hubLeaveNuclide(){
  clearTimeout(state.hub.hoverTimer);
  state.hub.hoverTimer=null;
  const tip=$("hubTooltip");
  if(tip){tip.classList.add("hidden");if(tip.parentElement!==document.body)document.body.append(tip);}
}
function openHubNuclide(label,options={}){
  hubLeaveNuclide();
  const panel=state.hub.cardPanel;
  const key=panel?.canonical(label);
  if(!key)return;
  const item=state.hub.nuclides.find(row=>row.label===label||row.label===key)
    ||state.hub.nuclides.find(row=>panel.canonical(row.label)===key);
  if(item&&options.fromMap&&typeof chartSelectNuclide==="function")chartSelectNuclide(item.label);
  const preview=panel.canonical(options.preview?.identity?.label)===key?options.preview:undefined;
  panel.open(key,{...options,item,preview});
}
function closeHubNuclide(restore=true){state.hub?.cardPanel?.close(restore)}


/* NRV 2.6.1 — alpha-decay module --------------------------------------- */
state.alphaDecay = state.alphaDecay || {last:null,running:false,manual:false};

function alphaDecayCss(){return `
.alpha-shell{display:grid;gap:14px}.alpha-toolbar,.alpha-panel{background:#fff;border:1px solid rgba(13,58,53,.12);border-radius:16px;box-shadow:0 10px 28px rgba(13,58,53,.05)}
.alpha-toolbar{padding:15px;display:grid;grid-template-columns:minmax(130px,1fr) repeat(5,minmax(90px,.65fr)) auto;gap:10px;align-items:end}.alpha-field{display:grid;gap:5px}.alpha-field label{font-size:11px;color:#64746f;font-weight:650}.alpha-field input{width:100%;box-sizing:border-box;border:1px solid rgba(13,58,53,.18);border-radius:10px;padding:9px 10px;background:#fff;color:#173c35}.alpha-field input:disabled{background:#f1f3ef;color:#586a64}.alpha-auto{display:flex!important;align-items:center;gap:7px;min-height:38px;padding:0 4px;color:#29473f!important}.alpha-auto input{width:auto!important}.alpha-actions{display:flex;gap:7px;flex-wrap:wrap}.alpha-process{padding:14px 16px;border-left:4px solid #276152;background:rgba(177,183,171,.18);border-radius:12px;color:#0D3A35;font-weight:750}.alpha-results{display:grid;gap:14px}.alpha-stat-grid{display:grid;grid-template-columns:repeat(6,minmax(120px,1fr));gap:10px}.alpha-stat{background:#fff;border:1px solid rgba(13,58,53,.11);border-radius:14px;padding:13px;min-width:0}.alpha-stat small{display:block;color:#71807b;margin-bottom:5px}.alpha-stat b{display:block;color:#0D3A35;font-size:16px;overflow-wrap:anywhere}.alpha-stat em{display:block;font-style:normal;font-size:10px;color:#7b8985;margin-top:4px}.alpha-two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:14px}.alpha-panel{padding:16px;min-width:0}.alpha-panel.wide{grid-column:1/-1}.alpha-panel h3{margin:0 0 11px;color:#0D3A35;font-size:16px}.alpha-kv{display:grid;grid-template-columns:minmax(130px,.85fr) minmax(0,1.15fr);gap:7px 12px;font-size:13px}.alpha-kv span:nth-child(odd){color:#6f7e79}.alpha-kv span:nth-child(even){font-weight:650;color:#29473f}.alpha-chain{display:flex;gap:8px;align-items:stretch;overflow:auto;padding:4px 2px 7px}.alpha-chain-node{min-width:150px;border:1px solid rgba(13,58,53,.13);border-radius:12px;padding:11px;background:#FBF6F0}.alpha-chain-node.stop{background:rgba(177,183,171,.22)}.alpha-chain-node b{color:#0D3A35}.alpha-chain-node small{display:block;margin-top:5px;color:#687873}.alpha-chain-arrow{align-self:center;color:#276152;font-size:21px}.alpha-canvas-wrap{position:relative;width:100%;height:390px}.alpha-canvas-wrap.short{height:340px}.alpha-canvas-wrap canvas{width:100%;height:100%;display:block}.alpha-table-wrap{overflow:auto}.alpha-table{width:100%;border-collapse:collapse;font-size:12px}.alpha-table th,.alpha-table td{padding:7px 8px;border-bottom:1px solid rgba(13,58,53,.09);text-align:right;white-space:nowrap}.alpha-table th:first-child,.alpha-table td:first-child{text-align:left}.alpha-table th{color:#536963;font-weight:700;background:rgba(177,183,171,.12)}.alpha-scheme{overflow:auto;border:1px solid rgba(13,58,53,.08);border-radius:12px;background:#fff}.alpha-scheme svg{display:block;width:100%;min-width:720px;height:310px}.alpha-note{font-size:12px;line-height:1.5;color:#667771}.alpha-warning{padding:10px 12px;border-radius:10px;background:rgba(177,183,171,.2);border:1px solid rgba(13,58,53,.1);margin:7px 0;font-size:12px;color:#425a53}.alpha-loading{padding:30px;text-align:center;color:#60726c}.alpha-source{display:inline-flex;align-items:center;gap:5px;border:1px solid rgba(13,58,53,.12);border-radius:999px;padding:4px 8px;font-size:10px;color:#5c6f68;background:#fff}.alpha-legend{display:flex;gap:14px;flex-wrap:wrap;font-size:11px;color:#61716c;margin-top:7px}.alpha-legend i{display:inline-block;width:20px;height:3px;vertical-align:middle;margin-right:5px;background:#0D3A35}.alpha-legend i.alt{background:#276152}.alpha-legend i.muted{background:#B1B7AB}
.alpha-toolbar{grid-template-columns:repeat(4,minmax(135px,1fr))}.alpha-field select{width:100%;box-sizing:border-box;border:1px solid rgba(13,58,53,.18);border-radius:10px;padding:9px 10px;background:#fff;color:#173c35}.alpha-unit-note{font-size:11px;color:#64746f}
@media(max-width:1200px){.alpha-toolbar{grid-template-columns:repeat(3,minmax(120px,1fr))}.alpha-stat-grid{grid-template-columns:repeat(3,minmax(120px,1fr))}}@media(max-width:780px){.alpha-toolbar{grid-template-columns:1fr 1fr}.alpha-two{grid-template-columns:1fr}.alpha-panel.wide{grid-column:auto}.alpha-stat-grid{grid-template-columns:1fr 1fr}.alpha-canvas-wrap{height:320px}}
`;}
function ensureAlphaStyles(){if(document.getElementById("nrvAlphaStyles"))return;const style=document.createElement("style");style.id="nrvAlphaStyles";style.textContent=alphaDecayCss();document.head.appendChild(style);}
function alphaText(ru,en){return state.lang==="ru"?ru:en;}
function renderAlphaDecaySection(initialNotation="U-238"){
  state.alphaDecay.controller?.abort();state.alphaDecay.sequence=(state.alphaDecay.sequence||0)+1;state.alphaDecay.running=false;state.alphaDecay.last=null;
  ensureAlphaStyles();$("hubStageActions").innerHTML="";
  $("hubStageBody").innerHTML=`<div class="alpha-shell">
    <div class="alpha-toolbar">
      <div class="alpha-field"><label data-i18n="decay_nuclide">${esc(tr("decay_nuclide"))}</label><input id="alphaNotation" value="${esc(initialNotation)}" placeholder="U-238"></div>
      <div class="alpha-field"><label>Qα, keV</label><input id="alphaQ" title="${esc(alphaText("Оставьте пустым для значения из базы","Leave blank to use the database value"))}" type="number" step="0.01" placeholder="auto"></div>
      <div class="alpha-field"><label data-i18n="decay_parameters">${esc(tr("decay_parameters"))}</label><label class="alpha-auto"><input id="alphaAuto" type="checkbox" checked> <span data-i18n="decay_automatic">${esc(tr("decay_automatic"))}</span></label></div>
      <div class="alpha-field"><label>V0, MeV</label><input id="alphaV0" type="number" step="0.01" placeholder="auto"></div>
      <div class="alpha-field"><label>r0, fm</label><input id="alphaR0" type="number" step="0.01" value="1.27"></div>
      <div class="alpha-field"><label>a, fm</label><input id="alphaA" type="number" step="0.01" value="0.65"></div>
      <div class="alpha-field"><label>I · <span data-i18n="decay_spin">${esc(tr("decay_spin"))}</span></label><input id="alphaI" type="number" step="0.5" min="0" placeholder="auto"></div>
      <div class="alpha-field"><label>P · <span data-i18n="decay_parity">${esc(tr("decay_parity"))}</span></label><select id="alphaP"><option value="">${esc(alphaText("Авто","Auto"))}</option><option value="1">+1</option><option value="-1">−1</option></select></div>
      <div class="alpha-field"><label>L</label><input id="alphaL" type="number" step="1" min="0" placeholder="auto"></div>
      <div class="alpha-field"><label data-i18n="decay_half_life_units">${esc(tr("decay_half_life_units"))}</label><select id="alphaUnits"><option value="auto">${esc(alphaText("Авто","Auto"))}</option><option value="s">s</option><option value="min" data-i18n="decay_minutes">${esc(tr("decay_minutes"))}</option><option value="h" data-i18n="decay_hours">${esc(tr("decay_hours"))}</option><option value="d" data-i18n="decay_days">${esc(tr("decay_days"))}</option><option value="y" data-i18n="decay_years">${esc(tr("decay_years"))}</option></select></div>
      <div class="alpha-actions"><button id="alphaRun" class="hub-primary-btn" type="button" data-i18n="decay_calculate">${esc(tr("decay_calculate"))}</button><button class="hub-soft-btn" type="button" onclick="alphaLoadU238()">²³⁸U</button></div>
    </div>
    <div id="alphaResult" class="alpha-results"><div class="alpha-loading" data-i18n="decay_default_prompt">${esc(tr("decay_default_prompt"))}</div></div>
  </div>`;
  $("alphaRun")?.addEventListener("click",runAlphaDecay);["alphaNotation","alphaQ","alphaV0","alphaR0","alphaA","alphaL","alphaI"].forEach(id=>$(id)?.addEventListener("keydown",e=>{if(e.key==="Enter")runAlphaDecay()}));
  $("alphaUnits")?.addEventListener("change",()=>{if(state.alphaDecay.last&&$('alphaResult'))renderAlphaDecayResult(state.alphaDecay.last)});
  $("alphaAuto")?.addEventListener("change",alphaSyncAutoMode);
  $("alphaNotation")?.addEventListener("input",()=>{if($('alphaQ'))$('alphaQ').value='';if($('alphaI'))$('alphaI').value='';if($('alphaP'))$('alphaP').value='';if($("alphaAuto")?.checked){$("alphaV0").value="";$("alphaL").value="";}});
  alphaSyncAutoMode();
}
function alphaSyncAutoMode(){const auto=$("alphaAuto")?.checked!==false;state.alphaDecay.manual=!auto;["alphaV0","alphaR0","alphaA","alphaL"].forEach(id=>{const el=$(id);if(el)el.disabled=auto;});}
function alphaLoadU238(){$("alphaNotation").value="U-238";$("alphaQ").value="";$("alphaI").value="";$("alphaP").value="";if($("alphaAuto"))$("alphaAuto").checked=true;$("alphaV0").value="";$("alphaR0").value="1.27";$("alphaA").value="0.65";$("alphaL").value="";alphaSyncAutoMode();$("alphaNotation").dispatchEvent(new Event("input"));}
function openAlphaFromNuclide(label){if(label)openHubSection("alpha_decay",{notation:label});}
function alphaNum(id){const raw=$(id)?.value?.trim();if(!raw)return null;const n=Number(raw);return Number.isFinite(n)?n:null;}
async function runAlphaDecay(){if(state.alphaDecay.running)return;
  const notation=$('alphaNotation')?.value?.trim()||'U-238',qkeV=alphaNum('alphaQ');
  const auto=$('alphaAuto')?.checked!==false;
  const v0=auto?null:alphaNum('alphaV0'),r0=auto?null:(alphaNum('alphaR0')??1.27),a=auto?null:(alphaNum('alphaA')??.65);
  const rawL=auto?null:alphaNum('alphaL');
  if(rawL!==null&&(!Number.isInteger(rawL)||rawL<0)){toast(alphaText('L должен быть целым неотрицательным','L must be a non-negative integer'));return;}
  const I=alphaNum('alphaI'),P=$('alphaP')?.value?Number($('alphaP').value):null;
  if(I!==null&&(!Number.isInteger(I*2)||I<0)){toast(alphaText('I должен быть целым или полуцелым спином','I must be an integer or half-integer nuclear spin'));return;}
  if(state.alphaDecay.controller)state.alphaDecay.controller.abort();
  const controller=new AbortController();state.alphaDecay.controller=controller;
  const token=state.alphaDecay.sequence=(state.alphaDecay.sequence||0)+1;
  const button=$('alphaRun');state.alphaDecay.running=true;if(button)button.disabled=true;
  $('alphaResult').innerHTML=`<div class="alpha-loading">${esc(alphaText('Вычисление для','Calculating for'))} ${esc(notation)}…</div>`;
  let timedOut=false;const timer=setTimeout(()=>{timedOut=true;controller.abort()},60000);
  try{
    const data=await api('/alpha-decay/calculate',{method:'POST',signal:controller.signal,body:JSON.stringify({notation,q_alpha_mev:qkeV===null?null:qkeV/1000,V0_mev:v0,r0_fm:r0,a_fm:a,L:rawL,I,P,include_curves:true})});
    if(token!==state.alphaDecay.sequence||!$('alphaResult'))return;
    state.alphaDecay.last=data;
    if(!data.allowed){$('alphaResult').innerHTML=`<div class="notice">${esc(data.message||'Qα ≤ 0')}</div>`;return;}
    // DO NOT write computed Q into the user input. Otherwise the next isotope
    // silently inherits this isotope's Q and all five half-life methods go wrong.
    if($('alphaQ'))$('alphaQ').placeholder=`${Number(data.Q_alpha_keV).toFixed(2)} (${alphaText('расчёт','computed')})`;
    if($('alphaV0'))$('alphaV0').value=Number(data.potential?.V0_MeV).toFixed(2);
    if($('alphaR0'))$('alphaR0').value=Number(data.potential?.r0_fm).toFixed(2);
    if($('alphaA'))$('alphaA').value=Number(data.potential?.a_fm).toFixed(2);
    if($('alphaL')&&auto)$('alphaL').value=String(data.potential?.L??'');
    if($('alphaI')&&I===null)$('alphaI').placeholder=String(data.potential?.I??'auto');
    renderAlphaDecayResult(data);
  }catch(e){if(token===state.alphaDecay.sequence&&$('alphaResult')&&(timedOut||e.name!=='AbortError'))$('alphaResult').innerHTML=`<div class="notice">${esc(timedOut?alphaText('Истекло время ожидания. Повторите расчёт.','Request timed out. Retry.'):e.message)}</div>`;}
  finally{clearTimeout(timer);if(token===state.alphaDecay.sequence){state.alphaDecay.running=false;if(button)button.disabled=false;}}
}

function alphaSci(value,digits=2){if(value===null||value===undefined||value==='')return '—';const n=Number(value);if(!Number.isFinite(n)||n===0)return Number.isFinite(n)?"0":"—";const e=Math.floor(Math.log10(Math.abs(n))),m=n/10**e;return `${m.toFixed(digits)}·10${alphaSup(e)}`;}
function alphaSup(n){const map={"-":"⁻","0":"⁰","1":"¹","2":"²","3":"³","4":"⁴","5":"⁵","6":"⁶","7":"⁷","8":"⁸","9":"⁹"};return String(n).split("").map(x=>map[x]||x).join("");}
function alphaHalf(v){
 if(!v||v.available===false)return '—';
 const log=Number(v.log10T),raw=Number(v.T_s),s=Number.isFinite(raw)&&raw>0?raw:(Number.isFinite(log)&&log<305?10**log:null);
 const units=$('alphaUnits')?.value||'auto';
 if(s===null||s===0||!Number.isFinite(s)||log<-300){const unit=units==='auto'?'s':units,exponent=log-Math.log10({s:1,min:60,h:3600,d:86400,y:31557000}[unit]);return Number.isFinite(log)?`10^${exponent.toFixed(2)} ${unit}`:'—';}
 const unit=units==='auto'?(s>=31557000?'y':s>=86400?'d':'s'):units;
 const factor={s:1,min:60,h:3600,d:86400,y:31557000}[unit],vNum=s/factor;
 const suffix={s:alphaText('с','s'),min:alphaText('мин','min'),h:alphaText('ч','h'),d:alphaText('сут.','days'),y:alphaText('лет','years')}[unit];
 if(vNum>=1e5||vNum<.001)return `${alphaSci(vNum)} ${suffix}`;
 return `${vNum.toLocaleString(state.lang==='ru'?'ru-RU':'en-US',{maximumFractionDigits:3})} ${suffix}`;
}

function alphaFmt(v,d=2){if(v===null||v===undefined||v==='')return '—';const n=Number(v);return Number.isFinite(n)?n.toLocaleString(state.lang==="ru"?"ru-RU":"en-US",{minimumFractionDigits:d,maximumFractionDigits:d}):"—";}
function renderAlphaDecayResult(d){
  const h=d.half_lives||{},p=d.potential||{},w=d.wkb||{},num=d.numerov||{};const warnings=(d.warnings||[]).map(x=>`<div class="alpha-warning">${esc(x)}</div>`).join("");
  const stats=[
    ["Qα",`${alphaFmt(d.Q_alpha_MeV,5)} MeV`,d.q_source],
    ["T½ exp.",alphaHalf(h.exp),h.exp?.source||"—"],
    ["T½ WKB",alphaHalf(h.wkb),`G=${alphaFmt(w.G,2)}`],
    ["T½ Numerov",alphaHalf(h.schrodinger_numerov),"Schrödinger / Numerov"],
    ["T½ [1,2]",alphaHalf(h.vs_2),"Viola–Seaborg"],
    ["T½ [1,3]",alphaHalf(h.vs_3),"Viola–Seaborg"],
    ["T½ [4]",alphaHalf(h.sob),"Sobiczewski"]
  ];
  $("alphaResult").innerHTML=`<div class="alpha-process">${esc(d.process)} · Qα = ${alphaFmt(d.Q_alpha_MeV,5)} MeV</div><div class="alpha-stat-grid">${stats.map(x=>`<div class="alpha-stat"><small>${esc(x[0])}</small><b>${esc(x[1])}</b><em>${esc(x[2]||"")}</em></div>`).join("")}</div>
    <div class="alpha-two"><section class="alpha-panel"><h3>${esc(alphaText("α-цепочка","α-decay chain"))}</h3>${alphaChainHtml(d.chain||[])}</section><section class="alpha-panel"><h3>${esc(alphaText("Параметры","Parameters"))}</h3><div class="alpha-kv"><span>V0</span><span>${alphaFmt(p.V0_MeV,2)} MeV </span><span>V0 formula</span><span>${alphaFmt(p.V0_initial_formula_MeV,2)} MeV</span><span>r0</span><span>${alphaFmt(p.r0_fm,2)} fm</span><span>R0</span><span>${alphaFmt(p.R0_fm,2)} fm</span><span>a</span><span>${alphaFmt(p.a_fm,2)} fm</span><span>I (${esc(alphaText("спин","spin"))})</span><span>${alphaFmt(p.I,1)}</span><span>P (${esc(alphaText("чётность","parity"))})</span><span>${p.P===1?'+1':p.P===-1?'−1':'—'}</span><span>δ=(N−Z)/A</span><span>${alphaFmt(p.isospin_asymmetry,5)}</span><span>Tz=(N−Z)/2</span><span>${alphaFmt(p.Tz,1)}</span><span>L</span><span>${esc(String(p.L))} </span><span>r2 / r3</span><span>${alphaFmt(p.r2_fm,2)} / ${alphaFmt(p.r3_fm,2)} fm</span><span>P (WKB)</span><span>${alphaSci(w.P,2)}</span><span>P (Numerov)</span><span>${alphaSci(num.P,2)}</span><span>WKB/Numerov</span><span>${alphaFmt(num.wkb_ratio,3)}×</span></div></section></div>
    <section class="alpha-panel"><h3>${esc(alphaText("Схема распада и интенсивности α-линий","Decay scheme and alpha-line intensities"))}</h3>${alphaSchemeHtml(d)}${alphaLinesTable(d)}</section>
    <section class="alpha-panel"><h3>${esc(alphaText("Эффективный потенциал и волновая функция","Effective potential and wave function"))}</h3><div class="alpha-canvas-wrap"><canvas id="alphaPotentialCanvas"></canvas></div><div class="alpha-legend"><span><i></i>Veff</span><span><i class="alt"></i>log10 |ψ|² (Numerov)</span><span><i class="muted"></i>Qα / r2 / r3</span></div></section>
    <section class="alpha-panel"><h3>${esc(alphaText("Зависимость T½ от Q","Half-life vs Q"))}</h3><div class="alpha-canvas-wrap short"><canvas id="alphaHalfCanvas"></canvas></div></section>
    ${warnings?`<section class="alpha-panel"><h3>${esc(alphaText("Предупреждения","Warnings"))}</h3>${warnings}</section>`:''}<details class="alpha-panel"><summary>${esc(alphaText("Источники данных","Data sources"))}</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(d.source_audit||{},null,2))}</pre></details>`;
  requestAnimationFrame(()=>{drawAlphaPotential(d);drawAlphaHalfLife(d);});
}
function alphaChainHtml(chain){
 if(!chain.length)return `<div class="muted">—</div>`;
 return `<div class="alpha-chain">${chain.map((x,i)=>{
  const known=x.alpha_branch_pct!==null&&x.alpha_branch_pct!==undefined;
  const stop=!!x.stop_reason||known&&Number(x.alpha_branch_pct)===0;
  const reason=x.stop_reason==='stable'?alphaText('Стабильное ядро.','Stable nuclide.'):stop?alphaText('Дальше нет подтверждённого α-канала (или ветвление равно нулю).','No further confirmed α branch (or branching equals zero).'):'';
  return `${i?`<div class="alpha-chain-arrow">→</div>`:''}<div class="alpha-chain-node ${stop?'stop':''}"><b>${esc(x.notation)}</b><small>T½: ${esc(alphaHalf({T_s:x.T_s,available:x.T_s!==null&&x.T_s!==undefined}))}</small><small>α: ${known?`${alphaFmt(x.alpha_branch_pct,2)} %`:alphaText('неизвестно','unknown')}</small>${reason?`<small>${esc(reason)}</small>`:''}</div>`;
 }).join('')}</div>`;
}
function alphaSchemeHtml(d){const lines=d.lines||[];if(!lines.length)return `<div class="muted">—</div>`;const maxE=Math.max(1,...lines.map(x=>Number(x.E_level_keV)||0)),groundY=250,parentY=55;const levelY=e=>groundY-(Number(e)||0)/maxE*150;const daughter=esc(`${d.daughter?.A||""}${d.daughter?.symbol||""}`),parent=esc(`${d.nucleus?.A||""}${d.nucleus?.symbol||""}`);const svgLines=lines.map((x,i)=>{const y=levelY(x.E_level_keV),I=Math.max(1e-12,Number(x.intensity_pct)||0),width=Math.max(1,Math.min(5,1+Math.log10(1+I)*1.7));return `<line x1="150" y1="${parentY+10}" x2="515" y2="${y}" stroke="#276152" stroke-width="${width}" opacity="${Math.max(.28,Math.min(1,.35+Math.log10(1+I)/2))}"/><line x1="500" y1="${y}" x2="650" y2="${y}" stroke="#0D3A35" stroke-width="2"/><text x="660" y="${y+4}" font-size="11" fill="#0D3A35">${alphaFmt(x.E_level_keV,2)} keV · L=${x.L} · ${Number(x.intensity_pct)<.01?"<0.01":alphaFmt(x.intensity_pct,2)}%</text>`}).join("");return `<div class="alpha-scheme"><svg viewBox="0 0 920 310" role="img"><rect x="35" y="25" width="170" height="70" rx="12" fill="#FBF6F0" stroke="#B1B7AB"/><text x="55" y="55" font-size="20" font-weight="700" fill="#0D3A35">${parent}</text><text x="55" y="78" font-size="12" fill="#64746f">${esc(d.spin_parity?.parent||"")}</text>${svgLines}<text x="500" y="290" font-size="18" font-weight="700" fill="#0D3A35">${daughter}</text></svg></div>`;}
function alphaLinesTable(d){const lines=d.lines||[],exp=d.exp_lines_keV||[];return `<div class="alpha-table-wrap"><table class="alpha-table"><thead><tr><th>${esc(alphaText("Уровень E*","Level E*"))}, keV</th><th>Ec.m., keV</th><th>Elab, keV</th><th>Δl</th><th>Int., %</th></tr></thead><tbody>${lines.map(x=>`<tr><td>${alphaFmt(x.E_level_keV,2)}</td><td>${alphaFmt(x.E_cm_keV,2)}</td><td>${alphaFmt(x.E_lab_keV,2)}</td><td>${esc(String(x.L))}</td><td>${Number(x.intensity_pct)<.01?"<0.01":alphaFmt(x.intensity_pct,2)}</td></tr>`).join("")}</tbody></table></div>${exp.length?`<div class="alpha-note" style="margin-top:10px"><b>${esc(alphaText("Экспериментальные линии","Experimental lines"))}:</b> ${exp.map(x=>`${alphaFmt(x,2)} keV`).join(" · ")}</div>`:""}`;}
function alphaCanvas(id){const c=$(id);if(!c)return null;const rect=c.getBoundingClientRect(),dpr=Math.min(2,window.devicePixelRatio||1);c.width=Math.max(600,Math.round(rect.width*dpr));c.height=Math.max(260,Math.round(rect.height*dpr));const ctx=c.getContext("2d");ctx.setTransform(dpr,0,0,dpr,0,0);return {c,ctx,w:c.width/dpr,h:c.height/dpr};}
function alphaAxis(ctx,w,h,m){ctx.strokeStyle="rgba(13,58,53,.22)";ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(m.l,m.t);ctx.lineTo(m.l,h-m.b);ctx.lineTo(w-m.r,h-m.b);ctx.stroke();ctx.font="11px system-ui";ctx.fillStyle="#64746f";}
function drawAlphaPotential(d){const out=alphaCanvas("alphaPotentialCanvas");if(!out)return;const {ctx,w,h}=out,m={l:58,r:58,t:18,b:42},p=d.potential_profile||{},xs=p.r_fm||[],vs=p.Veff_MeV||[],ws=p.wave_log10||[];if(!xs.length)return;ctx.clearRect(0,0,w,h);alphaAxis(ctx,w,h,m);const xmin=0,xmax=Math.max(...xs),ymin=Math.min(-5,...vs),ymax=Math.max(Number(p.Q_MeV)+5,...vs);const X=x=>m.l+(x-xmin)/(xmax-xmin)*(w-m.l-m.r),Y=y=>m.t+(ymax-y)/(ymax-ymin)*(h-m.t-m.b),YW=y=>m.t+(0-y)/(0-(-40))*(h-m.t-m.b);for(let i=0;i<=5;i++){const y=ymin+(ymax-ymin)*i/5,py=Y(y);ctx.strokeStyle="rgba(13,58,53,.06)";ctx.beginPath();ctx.moveTo(m.l,py);ctx.lineTo(w-m.r,py);ctx.stroke();ctx.fillStyle="#64746f";ctx.fillText(y.toFixed(0),8,py+4)}for(let i=0;i<=5;i++){const x=xmax*i/5,px=X(x);ctx.fillText(x.toFixed(0),px-8,h-18)}ctx.strokeStyle="#0D3A35";ctx.lineWidth=2;ctx.beginPath();vs.forEach((y,i)=>{const px=X(xs[i]),py=Y(y);if(i)ctx.lineTo(px,py);else ctx.moveTo(px,py)});ctx.stroke();ctx.strokeStyle="#276152";ctx.lineWidth=1.6;ctx.beginPath();ws.forEach((y,i)=>{const px=X(xs[i]),py=YW(Math.max(-40,Math.min(0,y)));if(i)ctx.lineTo(px,py);else ctx.moveTo(px,py)});ctx.stroke();ctx.setLineDash([6,5]);ctx.strokeStyle="#B1B7AB";ctx.lineWidth=1.5;const qy=Y(Number(p.Q_MeV));ctx.beginPath();ctx.moveTo(m.l,qy);ctx.lineTo(w-m.r,qy);ctx.stroke();[p.r2_fm,p.r3_fm].forEach(r=>{const x=X(Number(r));ctx.beginPath();ctx.moveTo(x,m.t);ctx.lineTo(x,h-m.b);ctx.stroke()});ctx.setLineDash([]);ctx.fillStyle="#0D3A35";ctx.font="12px system-ui";ctx.fillText("Veff, MeV",8,14);ctx.fillText("r, fm",w/2-15,h-5);ctx.textAlign="right";ctx.fillText("log10 |ψ|²",w-4,14);ctx.textAlign="left";ctx.fillText(`r2=${alphaFmt(p.r2_fm,2)} fm`,X(Number(p.r2_fm))+4,m.t+15);ctx.fillText(`r3=${alphaFmt(p.r3_fm,2)} fm`,Math.min(w-150,X(Number(p.r3_fm))+4),m.t+30);}
function drawAlphaHalfLife(d){const out=alphaCanvas("alphaHalfCanvas");if(!out)return;const {ctx,w,h}=out,m={l:60,r:20,t:20,b:42},curve=d.half_life_curve||{},xs=curve.q_mev||[],all=curve.log10_years||{};if(!xs.length)return;const series=[["WKB",all.wkb||[],"#0D3A35",[]],["[1,2]",all.vs_2||[],"#276152",[7,4]],["[1,3]",all.vs_3||[],"#B1B7AB",[3,3]],["[4]",all.sob||[],"#0D3A35",[10,3,2,3]]];const unit=$('alphaUnits')?.value||'auto',displayUnit=unit==='auto'?'y':unit,shift=Math.log10(31557000/({s:1,min:60,h:3600,d:86400,y:31557000}[displayUnit]));series.forEach(s=>{s[1]=s[1].map(v=>v===null?null:Number(v)+shift)});const vals=series.flatMap(s=>s[1].filter(v=>v!==null&&Number.isFinite(Number(v))).map(Number));if(!vals.length)return;let ymin=Math.floor(Math.min(...vals)-.4),ymax=Math.ceil(Math.max(...vals)+.4);if(ymax-ymin<2)ymax=ymin+2;const xmin=Math.min(...xs),xmax=Math.max(...xs),X=x=>m.l+(x-xmin)/(xmax-xmin)*(w-m.l-m.r),Y=y=>m.t+(ymax-y)/(ymax-ymin)*(h-m.t-m.b);ctx.clearRect(0,0,w,h);alphaAxis(ctx,w,h,m);for(let i=0;i<=5;i++){const y=ymin+(ymax-ymin)*i/5,py=Y(y);ctx.strokeStyle="rgba(13,58,53,.06)";ctx.beginPath();ctx.moveTo(m.l,py);ctx.lineTo(w-m.r,py);ctx.stroke();ctx.fillStyle="#64746f";ctx.fillText(`10^${y.toFixed(1)}`,6,py+4)}for(let i=0;i<=5;i++){const x=xmin+(xmax-xmin)*i/5;ctx.fillText(x.toFixed(2),X(x)-12,h-18)}series.forEach(([name,ys,color,dash])=>{ctx.strokeStyle=color;ctx.setLineDash(dash);ctx.lineWidth=2;ctx.beginPath();let started=false;ys.forEach((v,i)=>{if(v===null||!Number.isFinite(Number(v))){started=false;return}const px=X(xs[i]),py=Y(Number(v));if(started)ctx.lineTo(px,py);else{ctx.moveTo(px,py);started=true}});ctx.stroke()});ctx.setLineDash([5,4]);ctx.strokeStyle="#B1B7AB";const qx=X(Number(curve.current_q_mev));ctx.beginPath();ctx.moveTo(qx,m.t);ctx.lineTo(qx,h-m.b);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle="#0D3A35";ctx.font="12px system-ui";ctx.fillText(`T½, ${displayUnit} (log)`,8,14);ctx.fillText("Qα, MeV",w/2-24,h-5);let lx=w-250,ly=16;series.forEach(([name,ys,color,dash])=>{ctx.strokeStyle=color;ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(lx,ly);ctx.lineTo(lx+24,ly);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle="#536963";ctx.fillText(name,lx+30,ly+4);lx+=58});}

// NRV beta module: no network while editing log(ft); one request per nucleus.
state.betaDecay={last:null,edits:{},sequence:0,controller:null};
function betaTime(seconds){
 if(seconds===null||seconds===undefined||!Number.isFinite(seconds)||seconds<=0)return '—';
 const unit=$('betaUnits')?.value||'min',factor={s:1,min:60,y:31556925.216}[unit];
 const v=seconds/factor;return `${v>=1e5||v<.001?alphaSci(v,3):v.toLocaleString(state.lang==='ru'?'ru-RU':'en-US',{maximumFractionDigits:4})} ${unit==='min'?alphaText('мин','min'):unit==='y'?alphaText('лет','y'):'s'}`;
}
function betaChannel(c){return {beta_minus:'β⁻',beta_plus:'β⁺',ec:'EC'}[c]||c;}
function betaNumber(v){return v===null||v===undefined?'—':Number(v).toLocaleString(state.lang==='ru'?'ru-RU':'en-US',{maximumFractionDigits:5});}
function betaStatus(s){return {calculated:alphaText('Рассчитан','Calculated'),energy_forbidden:'Qf ≤ 0',missing_spin:alphaText('Нет Jπ','Missing Jπ'),alpha_required:alphaText('Задайте log(ft)','Set log(ft)'),unclassified:alphaText('Задайте log(ft)','Set log(ft)'),numerical_error:alphaText('Ошибка интеграла','Integral error')}[s]||s;}
function renderBetaDecaySection(initialNotation='Ti-51'){
 ensureAlphaStyles();state.betaDecay.controller?.abort();state.betaDecay.sequence++;state.betaDecay.last=null;state.betaDecay.edits={};
 if(!document.getElementById('betaStyles')){const el=document.createElement('style');el.id='betaStyles';el.textContent=`.beta-summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.beta-table-wrap{overflow:auto}.beta-table{width:100%;border-collapse:collapse;font-size:13px}.beta-table th,.beta-table td{padding:9px 8px;border-bottom:1px solid #e4e9e6;text-align:left;white-space:nowrap}.beta-table th{color:#536560;background:#f5f7f5}.beta-table input{width:85px;padding:6px;border:1px solid #276152;border-radius:6px;background:#f5fff5}.beta-table tr[data-status='energy_forbidden']{color:#85918c}.beta-schemes{display:grid;grid-template-columns:repeat(auto-fit,minmax(480px,1fr));gap:15px}.beta-scheme{overflow:auto}.beta-scheme svg{width:100%;min-width:460px;max-height:900px}.beta-links{font-size:12px;color:#62746c}.beta-table input:invalid{outline:2px solid #c85252}@media(max-width:600px){.beta-schemes{grid-template-columns:1fr}}`;document.head.appendChild(el);}
 $('hubStageActions').innerHTML='';
 $('hubStageBody').innerHTML=`<div class="alpha-shell"><div class="alpha-toolbar"><div class="alpha-field"><label data-i18n="decay_nuclide">${esc(tr("decay_nuclide"))}</label><input id="betaNotation" value="${esc(initialNotation)}" placeholder="Ti-51"></div><div class="alpha-field"><label data-i18n="decay_half_life_units">${esc(tr("decay_half_life_units"))}</label><select id="betaUnits"><option value="min" data-i18n="decay_minutes">${esc(tr("decay_minutes"))}</option><option value="s" data-i18n="decay_seconds">${esc(tr("decay_seconds"))}</option><option value="y" data-i18n="decay_years">${esc(tr("decay_years"))}</option></select></div><button id="betaRun" class="hub-primary-btn" data-i18n="decay_calculate">${esc(tr("decay_calculate"))}</button>${['Ti-51','Co-60','Cs-137','Na-22'].map(n=>`<button class="hub-soft-btn" data-beta-example="${n}">${n}</button>`).join('')}<button id="betaReset" class="hub-soft-btn" data-i18n="decay_reset_log_ft">${esc(tr("decay_reset_log_ft"))}</button></div><div id="betaResult"><div class="alpha-loading" data-i18n="decay_default_prompt">${esc(tr("decay_default_prompt"))}</div></div></div>`;
 $('betaRun').onclick=runBetaDecay;$('betaNotation').onkeydown=e=>{if(e.key==='Enter')runBetaDecay()};
 $('betaNotation').oninput=()=>{state.betaDecay.controller?.abort();state.betaDecay.sequence++;state.betaDecay.last=null;state.betaDecay.edits={};$('betaRun').disabled=false;$('betaResult').innerHTML='<div class="alpha-note">'+esc(alphaText('Нажмите «Рассчитать» для нового ядра.','Click Calculate for the new nuclide.'))+'</div>';};
 $('betaUnits').onchange=()=>{if(state.betaDecay.last)renderBetaResult(state.betaDecay.last)};
 $('betaReset').onclick=()=>{if(!state.betaDecay.last)return;state.betaDecay.edits={};for(const r of state.betaDecay.last.transitions){r.alpha=r.default_alpha;r.alpha_source='classification';}betaRecalculate();renderBetaResult(state.betaDecay.last);};
 document.querySelectorAll('[data-beta-example]').forEach(el=>el.onclick=()=>{$('betaNotation').value=el.dataset.betaExample;$('betaNotation').dispatchEvent(new Event('input'))});
}
async function runBetaDecay(){if($('betaRun')?.disabled)return;
 const notation=$('betaNotation')?.value.trim();if(!notation)return;
 const b=state.betaDecay;b.controller?.abort();const controller=new AbortController();b.controller=controller;const token=++b.sequence;
 const button=$('betaRun');button.disabled=true;b.last=null;b.edits={};$('betaResult').innerHTML='<div class="alpha-loading">'+esc(alphaText('Расчёт для','Calculating'))+' '+esc(notation)+'…</div>';
 let timedOut=false;const timer=setTimeout(()=>{timedOut=true;controller.abort()},60000);
 try{const result=await api('/beta-decay/calculate',{method:'POST',signal:controller.signal,body:JSON.stringify({notation})});
  if(token!==b.sequence||state.hub.activeSection!=='beta_decay'||!$('betaResult'))return;
  b.last=result;renderBetaResult(result);
 }catch(e){if(token===b.sequence&&$('betaResult')&&(timedOut||e.name!=='AbortError'))$('betaResult').innerHTML='<div class="notice">'+esc(timedOut?alphaText('Истекло время ожидания. Повторите расчёт.','Request timed out. Retry calculation.'):e.message)+'</div>';
 }finally{clearTimeout(timer);if(token===b.sequence&&button.isConnected)button.disabled=false;}
}
function betaRecalculate(){
 const d=state.betaDecay.last;if(!d)return;
 for(const r of d.transitions){r.T_s=null;r.rate=null;r.intensity_pct=null;
  if(['calculated','alpha_required','unclassified'].includes(r.status)){
   if(r.alpha===null)r.status='alpha_required';else if(r.f>0){r.T_s=10**r.alpha/r.f;r.rate=1/r.T_s;r.status='calculated';}
  }
 }
 const total=d.transitions.reduce((v,r)=>v+(r.rate||0),0);d.T_s=total>0?1/total:null;d.calculated=total>0;
 for(const r of d.transitions)if(r.rate!==null)r.intensity_pct=100*r.rate/total;
 for(const [name,c] of Object.entries(d.channels)){const rate=d.transitions.filter(r=>r.channel===name).reduce((v,r)=>v+(r.rate||0),0);c.T_s=rate>0?1/rate:null;c.branch_pct=total>0?100*rate/total:null;}
 d.theory_exp_ratio=d.T_s!==null&&d.exp_T_s>0?d.T_s/d.exp_T_s:null;
}
function betaEdit(index,el){
 const d=state.betaDecay.last,r=d?.transitions[index];if(!r)return;
 const raw=el.value.trim(),v=raw===''?null:Number(raw);
 if(v!==null&&(!Number.isFinite(v)||v<-20||v>100)){el.setCustomValidity(alphaText('Введите log(ft) от −20 до 100','Enter log(ft) from −20 to 100'));el.reportValidity();return;}
 el.setCustomValidity('');r.alpha=v;r.alpha_source='user';state.betaDecay.edits[r.id]=v;betaRecalculate();
 // Keep the focused input and selection alive during immediate recalculation.
 betaUpdateNumbers(d);$('betaSchemes').innerHTML=betaSchemesHtml(d);
}
function betaSummaryHtml(d){return `<div class="beta-summary">${Object.entries(d.channels).map(([name,c])=>`<div class="alpha-stat"><small>${betaChannel(name)} → ${esc(c.daughter)}</small><b>Q = ${betaNumber(c.Q_keV)} keV</b><em>T½ = ${betaTime(c.T_s)} · ${betaNumber(c.branch_pct)}%</em>${name==='ec'?`<em>${Object.entries(c.Q_shells_keV||{}).map(([k,v])=>k+': '+betaNumber(v)+' keV').join(' · ')}</em><em>${esc(alphaText('Q — разность атомных масс; B оболочки вычитается в переходах','Q is the atomic mass difference; shell B is subtracted per transition'))}</em>`:''}</div>`).join('')}<div class="alpha-stat"><small>${esc(alphaText('Общий T½','Total T½'))}</small><b>${betaTime(d.T_s)}</b><em>${esc(alphaText('Эксперимент','Experiment'))}: ${betaTime(d.exp_T_s)}</em><em>T / Texp = ${betaNumber(d.theory_exp_ratio)}</em></div></div>`;}
function betaUpdateNumbers(d){
 $('betaSummary').innerHTML=betaSummaryHtml(d);
 d.transitions.forEach((r,i)=>{document.getElementById(`betaT${i}`).textContent=betaTime(r.T_s);document.getElementById(`betaI${i}`).textContent=betaNumber(r.intensity_pct);document.getElementById(`betaS${i}`).textContent=betaStatus(r.status);});
 $('betaMessage').textContent=d.calculated?'':alphaText('Нет рассчитанных переходов. Проверьте массы, Jπ, доступность уровней и log(ft).','No calculated transitions. Check masses, Jπ, available levels and log(ft).');
}
function renderBetaResult(d){
 $('betaResult').innerHTML=`<div class="alpha-process">${esc(d.nucleus.notation)} · Jπ = ${esc(d.parent_jpi||'—')}</div><div id="betaSummary">${betaSummaryHtml(d)}</div><div id="betaMessage" class="alpha-note">${d.calculated?'':esc(d.message||'')}</div><section class="alpha-panel"><h3>${esc(alphaText('Уровни и переходы','Levels and transitions'))}</h3><details><summary>${esc(alphaText('Как задать log(ft)','Setting log(ft)'))}</summary><div class="alpha-note">${esc(alphaText('Для каждой ветви задайте log(ft). Пустое поле исключает ветвь из расчёта. Для superallowed используйте 3.5.','Set log(ft) per branch. A blank field excludes the branch. Use 3.5 for superallowed transitions.'))}</div></details><div class="beta-table-wrap"><table class="beta-table"><thead><tr><th>${esc(alphaText('Канал / ядро','Channel / nucleus'))}</th><th>Ef, keV</th><th>Jπ</th><th>Qf, keV</th><th>ΔI / ΔP</th><th>${esc(alphaText('Тип','Type'))}</th><th>log(ft)</th><th>f</th><th>Ti</th><th>I, %</th><th>Iexp, %</th><th>${esc(alphaText('Статус','Status'))}</th></tr></thead><tbody>${d.transitions.map((r,i)=>`<tr data-status="${r.status}"><td>${betaChannel(r.channel)} · ${esc(r.daughter)}</td><td>${betaNumber(r.energy_keV)}</td><td>${esc(r.jpi||'—')}</td><td>${r.channel==='ec'?Object.entries(r.shells||{}).map(([k,s])=>`${k}: ${betaNumber(s.Q_keV)}`).join('<br>'):betaNumber(r.Qf_keV)}</td><td>${betaNumber(r.delta_I)} / ${r.parity_change===null?'—':r.parity_change?alphaText('да','yes'):alphaText('нет','no')}</td><td>${esc(r.type)}${r.n?' · n='+r.n:''}</td><td><input aria-label="log(ft) ${esc(r.daughter)} ${r.energy_keV} ${r.channel}" type="number" step="0.01" min="-20" max="100" data-beta-row="${i}" value="${r.alpha??''}" ${r.status==='missing_spin'?'disabled':''}></td><td>${r.f===null?'—':alphaSci(r.f,3)}</td><td id="betaT${i}">${betaTime(r.T_s)}</td><td id="betaI${i}">${betaNumber(r.intensity_pct)}</td><td>${betaNumber(r.exp_intensity_pct)}</td><td id="betaS${i}">${esc(betaStatus(r.status))}</td></tr>`).join('')}</tbody></table></div></section><section class="alpha-panel"><h3>${esc(alphaText('Схемы уровней','Level schemes'))}</h3><div id="betaSchemes" class="beta-schemes">${betaSchemesHtml(d)}</div></section><section class="alpha-panel"><h3>${esc(alphaText('Ограничения расчёта','Model limitations'))}</h3>${(d.warnings||[]).map(w=>`<div class="alpha-note">${esc(w)}</div>`).join('')}<details><summary>${esc(alphaText('Источники данных','Data sources'))}</summary>${(d.sources||[]).map(s=>`<div class="beta-links"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a> · ${esc(s.version)}</div>`).join('')}</details></section>`;
 document.querySelectorAll('[data-beta-row]').forEach(el=>el.addEventListener('input',()=>betaEdit(Number(el.dataset.betaRow),el)));
}
function betaSchemesHtml(d){return Object.entries(d.channels).map(([channel,c])=>{
 const rows=d.transitions.filter(r=>r.channel===channel),h=Math.max(340,rows.length*48+140),w=540,pad=75;
 const max=Math.max(1,c.Q_keV||0,...rows.map(r=>r.energy_keV));const y=e=>h-45-(h-pad-60)*e/max;
 let lastY=85;const labels=new Map();[...rows].sort((a,b)=>b.energy_keV-a.energy_keV).forEach(r=>{const ly=Math.max(y(r.energy_keV),lastY);labels.set(r.id,ly);lastY=ly+40;});
 // Allocate enough room for all labels, without changing the energy scale.
 const yq=y(Math.max(0,c.Q_keV||0));
 const content=rows.map(r=>{const yy=y(r.energy_keV),ly=labels.get(r.id),color=r.n?'#9b559e':r.type.includes('forbidden')?'#b17826':'#276152',calc=r.status==='calculated';
 return `<line x1="205" y1="${yy}" x2="285" y2="${yy}" stroke="${color}" ${calc?'':'stroke-dasharray="4 4"'}/><path d="M285 ${yy} L300 ${ly}" fill="none" stroke="#a2ada6"/><text x="306" y="${ly}" font-size="12">${betaNumber(r.energy_keV)} keV · ${esc(r.jpi||'—')}</text><text x="306" y="${ly+15}" font-size="11" fill="${color}">${calc?`log(ft)=${r.alpha} · I=${betaNumber(r.intensity_pct)}%`:esc(betaStatus(r.status))}</text>${calc?`<path d="M100 ${yq} L${205+(r.energy_keV/max)*35} ${yy}" stroke="${color}" fill="none" marker-end="url(#betaArrow${channel})"/>`:''}`;
 }).join('');
 return `<div class="beta-scheme"><b>${betaChannel(channel)} · ${esc(d.nucleus.notation)} → ${esc(c.daughter)}</b><svg viewBox="0 0 ${w} ${Math.max(h,lastY+30)}" role="img" aria-label="${betaChannel(channel)} level scheme"><defs><marker id="betaArrow${channel}" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7" fill="#276152"/></marker></defs><text x="15" y="25" font-size="12">Q = ${betaNumber(c.Q_keV)} keV</text><text x="15" y="43" font-size="12">${esc(d.parent_jpi||'—')}</text><line x1="55" y1="${yq}" x2="125" y2="${yq}" stroke="#0d3a35"/><line x1="155" y1="${yq}" x2="155" y2="${y(0)}" stroke="#9ba9a1"/><text x="155" y="${y(0)+20}" font-size="11">0 keV</text>${content}</svg></div>`;
 }).join('');}
function openBetaFromNuclide(label){if(label)openHubSection("beta_decay",{notation:label});}

// NRV 2.6.8 — concise interface labels.
Object.assign(I18N.ru, {
  decay_nuclide:"Ядро",
  decay_parameters:"Параметры",
  decay_automatic:"Автоматически",
  decay_spin:"спин ядра",
  decay_parity:"чётность",
  decay_half_life_units:"Единицы T½",
  decay_calculate:"Рассчитать",
  decay_default_prompt:"Задайте параметры и нажмите «Рассчитать».",
  decay_minutes:"Минуты",
  decay_hours:"Часы",
  decay_days:"Сутки",
  decay_seconds:"Секунды",
  decay_years:"Годы",
  decay_reset_log_ft:"Сбросить log(ft)",
"nav_hub": "Главная", "hub_home": "Главная", "hub_back": "На главную", "hub_router": "Запрос", "hub_recent_context": "Текущая реакция", "hub_greeting": "Выберите раздел или введите запрос.", "hub_placeholder": "Например: свойства U-238", "hub_map_hint": "Колесо — масштаб · перетаскивание — перемещение", "hub_card_sources": "Источники", "hub_open_current": "Открыть", "nav_trace": "Ход расчёта", "agent_decisions": "Ход расчёта", "open_trace": "Подробнее", "solver_agent_compare": "Сравнить решатели", "agent_parameter_control": "Автоподбор форм и параметров потенциала", "agent_actions": "Изменения параметров", "no_agent_actions": "Параметры не изменялись", "agent_variant": "Вариант расчёта", "importing_csv": "Загрузка таблицы…", "saved_article_results": "сохранённых обзоров", "no_article_results": "Сохранённых обзоров нет.", "presentation_case": "Пример реакции", "load_case": "Загрузить", "run_status": "Состояние"});
Object.assign(I18N.en, {
  decay_nuclide:"Nuclide",
  decay_parameters:"Parameters",
  decay_automatic:"Automatic",
  decay_spin:"nuclear spin",
  decay_parity:"parity",
  decay_half_life_units:"T½ units",
  decay_calculate:"Calculate",
  decay_default_prompt:"Set parameters and click Calculate.",
  decay_minutes:"Minutes",
  decay_hours:"Hours",
  decay_days:"Days",
  decay_seconds:"Seconds",
  decay_years:"Years",
  decay_reset_log_ft:"Reset log(ft)",
"nav_hub": "Home", "hub_home": "Home", "hub_back": "Home", "hub_router": "Request", "hub_recent_context": "Current reaction", "hub_greeting": "Choose a section or enter a request.", "hub_placeholder": "For example: U-238 properties", "hub_map_hint": "Wheel to zoom · drag to pan", "hub_card_sources": "Sources", "hub_open_current": "Open", "nav_trace": "Calculation history", "agent_decisions": "Calculation history", "open_trace": "Details", "solver_agent_compare": "Compare solvers", "agent_parameter_control": "Select potential forms and parameters automatically", "agent_actions": "Parameter changes", "no_agent_actions": "Parameters unchanged", "agent_variant": "Calculation variant", "importing_csv": "Loading table…", "saved_article_results": "saved reviews", "no_article_results": "No saved reviews.", "presentation_case": "Example reaction", "load_case": "Load", "run_status": "Status"});

Object.assign(I18N.ru,{"select_workflow": "Выберите сохранённый расчёт", "checkpoint_experiment": "Пауза после выбора данных", "checkpoint_global_omp": "Пауза после поиска ОМП", "checkpoint_baseline": "Пауза после базового расчёта", "checkpoint_fit": "Пауза после фита", "interpret_only": "Только разобрать запрос", "plan_data_local": "Только локальный каталог", "plan_data_exfor": "Только EXFOR", "plan_omp_ripl": "ОМП только из RIPL‑4", "plan_omp_formula": "Расчётные систематики ОМП", "plan_observable_absolute": "Абсолютное dσ/dΩ", "plan_observable_rutherford": "Отношение к Резерфорду", "confirm_resume": "Продолжить выбранный расчёт?", "resume_confirmed_chat": "Продолжите сохранённый план из чата или списка пауз.", "workflow_timeout": "Истекло время ожидания расчёта.", "workflow_paused": "Расчёт на паузе"});
Object.assign(I18N.en,{"select_workflow": "Select a saved calculation", "checkpoint_experiment": "Pause after data selection", "checkpoint_global_omp": "Pause after OMP search", "checkpoint_baseline": "Pause after baseline", "checkpoint_fit": "Pause after fitting", "interpret_only": "Interpret only", "plan_data_local": "Local catalog only", "plan_data_exfor": "EXFOR only", "plan_omp_ripl": "OMP from RIPL-4 only", "plan_omp_formula": "Calculated OMP systematics", "plan_observable_absolute": "Absolute dσ/dΩ", "plan_observable_rutherford": "Rutherford ratio", "confirm_resume": "Resume the selected calculation?", "resume_confirmed_chat": "Resume the confirmed plan from the chat or the saved checkpoints.", "workflow_timeout": "Calculation timed out.", "workflow_paused": "Calculation paused"});
init();
