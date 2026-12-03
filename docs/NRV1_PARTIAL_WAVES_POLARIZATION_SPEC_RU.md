# Графики парциальных волн и поляризации в NRV

Добавить в оптический калькулятор упругого рассеяния два графика по образцу NRV1 ОИЯИ. Названия кнопок на русском и английском: **Парциальные волны / Partial Waves** и **Поляризация / Polarization**. Источник чисел — результаты оригинального OpticMod. Приложенное пользовательское ТЗ выделяет парциальные волновые функции и Partial S-matrix в § 2.8. Кнопка **Partial Waves** из проверенной веб-версии открывает именно радиальные волновые функции. [Приложенное ТЗ](<C:/Users/karez/Downloads/Telegram Desktop/ТЗ_перенос_оптического_калькулятора_NRV.docx>) · [Кнопки старого NRV1](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:924>)

## Partial Waves

### Где искать в оригинале

| Этап | Файл и строка |
| --- | --- |
| Запуск OpticMod и открытие окна с передачей $L_{\max}$ и двойного спина | [dialog.php, запуск](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:479>) · [dialog.php, кнопка](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:927>) |
| Выбор $L$, переключатель Add curve и кнопка Show w.f. | [show_partial.html, обработчик](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:141>) · [show_partial.html, элементы формы](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:169>) |
| Оси, чтение файлов, построение серий | [show_partial.html, чтение](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:221>) · [ShowPartialWaves](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:249>) |
| Меню графика, общий отрисовщик и экспорт | [popup_partial.htm](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/popup_partial.htm:43>) · [chart.js](<C:/NOTSystem/AI/NRV/NRV 1/2026-10-16/webnrv/common/chart.js:638>) · [экспорт в show_partial.html](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:46>) |

Каждому $L$ соответствует файл «partial<L>.dat». Первая строка содержит число радиальных точек, затем идут три колонки «r_fm Re Im». По X откладывается радиус $r$ в фм, по Y — исходные действительная и мнимая части $\psi_{JL}(k,r)$ в нативной нормировке. Для одного $L$ обе кривые одного цвета, Re сплошная, Im штриховая. При открытии показаны обе части для $L=0$, если файл доступен. Выбор другого $L$ позволяет заменить показанные кривые или добавить новые к сравнению. В легенде указывать $L$ и компоненту. [Исходная отрисовка](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:249>)

Старый селектор $J$ всегда отключён из-за условия «$Spin*0 == 0», а «ShowPartialWaves(l, j, clear)» использует только $L$. Цикл вывода также пропускает верхний $L$, хотя чтение и список его допускают. В новом интерфейсе список брать из фактически доступных и валидированных волн. Параметр $J$ показывать как выбираемое значение только после подтверждения отдельных нативных данных для ветвей. Текущий контракт адаптера допускает запрос радиальных волн при «spin2=0». Для ненулевого спина показать причину недоступности, пока соответствующий формат не подтверждён на бинарнике. [Старый селектор](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/show_partial.html:187>) · [Ограничения текущего контракта](../nrv_opticmod/contracts.py#L141)

### Как подключить в CURRENT

Переиспользовать «read_partial» и результат «wavefunctions.partial[str(L)]» с массивами «radius_fm», «real», «imaginary». Привязать получение волн к сохранённому результату OpticMod и его эффективным входным параметрам. Можно читать валидные артефакты соответствующего прямого запуска или по запросу выполнять один прямой расчёт с «wavefunctions.partial_l» через существующий адаптер. Пользователь выбирает «До фита» или «После фита» только при наличии подтверждённого источника для выбранного состояния. Для волн после Legacy-фита использовать отдельный прямой расчёт на итоговом потенциале, поскольку штатный контракт запрещает совместный запрос Legacy-фита и волн. Происхождение волн из папки Legacy-фита без сверки остаётся неопределённым. [Парсер](../nrv_opticmod/extensions.py#L21) · [Чтение и контракт результата](../nrv_opticmod/runner.py#L213) · [Входной API OpticMod](../nrv_opticmod/api.py#L12)

## Polarization

| Этап | Файл и строка |
| --- | --- |
| Кнопка при «SPIN2 != 0» и открытие панели | [dialog.php, условие](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:932>) · [dialog.php, обработчик](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:1173>) |
| Чтение «crsect.dat» и «crsc_fit.dat» | [dialog.php, чтение файлов](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:1011>) |
| Подготовка «pol_array» и «pol_array_fit» | [dialog.php, подготовка серий](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/dialog.php:1266>) |
| Построение и переключение «до» и «после» | [menu_result.js, showPolarization](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/menu_result.js:679>) · [popup_result.htm, меню](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/popup_result.htm:657>) |

X — первая колонка, угол $\theta_{\mathrm{CM}}$ в градусах. Y — пятая колонка, нативная безразмерная поляризация со знаком. Масштаб линейный, правая граница оси X в старом графике — 180°. Рисовать только точки фактической сетки. Серию до подгонки показывать сразу, серию после подгонки включать отдельно при наличии результата. Сохранить нативный знак и масштаб, включая переходы через ноль. [Старый график](<C:/NOTSystem/AI/NRV/NRV 1/NRVJINR/webnrv/elastic_scattering_JS/menu_result.js:679>)

В CURRENT «read_angular», «forward» и «legacy_curve» уже читают пятую колонку. Начальный расчёт отдаёт «series.polarization». Добавить необязательное поле «series.polarization_after» на соответствующей угловой сетке для доступных итоговых кривых NRV1, включая ручной Legacy и NRV-AI, где OpticMod считает принятую или показанную итоговую кривую. Учесть сборку проверенного результата адаптивного фита. График не запускает ядро повторно. При нулевом спине, отсутствии нативных рядов или старом результате без поля вывести короткое пояснение. Результаты других решателей показывать только при появлении проверенного эквивалентного выхода. [Формат файла](../nrv_opticmod/native_io.py#L84) · [Адаптер](../app/services/nrv1_elastic.py#L107) · [Текущая выдача начального ряда](../app/services/optical_model.py#L1633) · [Сборка итогового адаптивного результата](../app/services/physical_fit_decision.py#L354)

## Размещение кнопок

Поставить обе кнопки в **свободной области рядом с графиком потенциала**. На широком экране использовать правую часть заголовка карточки **«График потенциала» / Potential graph**, рядом с заголовком и вне полотна «opticalPotentialChart». На узком экране переносить группу под заголовок, над полотном. Сохранить существующий индикатор фита, легенду и размер области построения. Использовать существующие стили компактных кнопок. Каждая кнопка открывает отдельный график в интерфейсе калькулятора с закрытием по Esc и возвратом фокуса. При отсутствии данных оставить понятное состояние недоступности. Точки входа для вёрстки — заголовок карточки, её адаптивные стили и отрисовка результата. [Разметка](../frontend/index.html#L175) · [Адаптивные стили карточек](../frontend/elastic-template.css#L107) · [Отрисовка результата](../frontend/app.js#L1611)

## Приёмка

1. Сравнить точки и знаки с нативными файлами. В архиве «Scripts/users/1018» оба файла волн содержат по 127 точек. Для $L=0$ при $r=0{,}320$ фм значения Re = −0,04813354 и Im = 0,07780687. В файлах поляризации по 179 точек от 1° до 179° CM. При 1° до фита значение 2,061108 × 10⁻⁶, после фита 4,314842 × 10⁻⁶. Эти цифры проверены текущими парсерами и служат эталоном чтения файлов. [partial0.dat](<C:/NOTSystem/AI/NRV/NRV 1/2026-10-16/Scripts/users/1018/partial0.dat>) · [partial1.dat](<C:/NOTSystem/AI/NRV/NRV 1/2026-10-16/Scripts/users/1018/partial1.dat>) · [crsect.dat](<C:/NOTSystem/AI/NRV/NRV 1/2026-10-16/Scripts/users/1018/crsect.dat>) · [crsc_fit.dat](<C:/NOTSystem/AI/NRV/NRV 1/2026-10-16/Scripts/users/1018/crsc_fit.dat>)
2. Проверить действительную и мнимую части для спин-ноль, выбор верхнего доступного $L$, добавление и замену серии. Для поляризации проверить случай ненулевого спина с подгонкой и без неё, раздельное включение серий и отсутствие графика там, где нативный ряд недоступен.
3. Проверить повторное открытие сохранённого результата, смену реакции и недоступность устаревших данных до следующего расчёта. На широком и узком экране проверить обе локализации, видимость кнопок около графика потенциала, читаемость легенды и управление с клавиатуры.

