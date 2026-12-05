# Контракты данных старого NRV: elastic scattering и интеграция с CURRENT

Дата: 29.10.2026. Анализ исходного текста, без изменения приложения и без запуска расчётных EXE.

## 1. Предмет и предел доказанности

Разобраны обе веб-ветки `webnrv/elastic_scattering` и `webnrv/elastic_scattering_JS`, включая PHP внутри расширений `.htm` и `.html`, общие классы в `Scripts/webnrv_api.php`, подготовка эксперимента, систематики, folding, чтение результатов и дополнительные представления оптической модели. Классическая модель отмечена только как соседняя ветка того же обработчика. Неупругие и transfer-расчёты не анализируются; экспорт elastic-потенциала в них отмечен как граница.

Это полный статический реестр найденных точек обмена в указанном корпусе, а не доказательство всех внутренних файловых обращений закрытых бинарников. Исходников OpticMod/OpticMod2 нет; договор чтения внутри EXE, смысл второго аргумента `0`, точные ограничения размеров, система фаз S-матрицы, нормировка волновых функций и единицы интегральных величин требуют контрольного запуска/документации. Нельзя считать их установленными по одному имени переменной. Ниже «подтверждено» означает непосредственно видно в писателе/читателе веб-части; «предлагается» — будущий контракт нашей оболочки.

В приложениях перечислены файлы, хеши, точки I/O, HTTP-поля, команды и исходные фрагменты с номерами строк. Они позволяют проверять каждое сопоставление и не смешивать версии dialog.php/dialog_1.php.

## 2. Сущности и границы

|Сущность|Представление|Владелец/назначение|
|---|---|---|
|CollisionSystem|Z,A каждого участника; энергия и frame|Физическая постановка|
|PotentialSpecification|формы real/imag, глубины, r0,a; SO; Coulomb|ОМП|
|FoldingSpecification|четыре плотности n/p, взаимодействие, NR/NI|Расширенный elastic|
|NumericalSettings|RMAX,STEP,LMAX,LCUT; угловая сетка|Настройки калькулятора|
|FitSpecification|до пяти кодов FIT_P, число шагов, точность|Встроенный старый фит|
|ExperimentalDataset|expdata.els|Эксперимент, отдельно от задания|
|SavedVariant|var.var, пары KEY VALUE|Состояние веб-интерфейса; НЕ равнозначно входу EXE|
|SolverInvocation|путь EXE, каталог пользователя, аргумент 0|Процессный интерфейс|
|AngularDistribution|crsect.dat / crsc_fit.dat|Исходная/подогнанная кривые|
|PartialWaveSMatrix|smatrix.dat / smtr_fit.dat|Комплексные S-матрицы|
|FitSummary|fitpar0.txt / fitpar1.txt|Параметры и скалярные показатели|
|PartialWaveFunction|partial{l}.dat|Радиальные функции|
|WaveFunction3D|3d_wf.dat + progress.dat|Дополнительный процесс 3dwf|
|Presentation/Export|HTML+JS, applet params, изображения и текст|Не первичный результат решателя|

```mermaid
flowchart LR
 UI[els2.htm / формы] -->|GET COMMAND| D[dialog.php]
 DB[БД / загрузка эксперимента] --> X[expdata.els]
 UI --> V[var.var]
 V --> D
 D --> A[elastic.txt]
 D --> B[elastic2.txt]
 A --> E[OpticMod.exe]
 B --> F[OpticMod2.exe]
 X -. доступен в каталоге задания .-> E
 E --> R[crsect / smatrix / fitpar / partial]
 F --> R
 R --> P[PHP reader]
 P --> J[Java applet или JavaScript charts]
```

## 3. HTTP и сохранение состояния

`els2.htm` собирает GET-строку: система, потенциалы, сетки, спин, FIT_P1..5, FOLD_NR/NI, ED_FNAME, MODEL. Заряд берётся из selectedIndex списка элементов. SPIN2 — удвоенный спин, в основной форме радиокнопки дают 0 или 1. Не считать наличие произвольного числа в файле подтверждением поддержки этим EXE.

`dialog.php` обрабатывает COMMAND, в том числе CALCULATE, DIALOG_SAVE, EXPNODATA, EXPSAMPLE и ветку скачивания параметров. Полный набор команд автоматически извлечён в приложении. CALCULATE сохраняет поля в ELASTIC_VARIANT, вычисляет производные величины, пишет вход, запускает выбранную модель и формирует ответ. DIALOG_SAVE сохраняет вариант, но не является расчётом. EXPNODATA удаляет эксперимент; EXPSAMPLE восстанавливает образец. Нельзя воспроизводить весь этот обработчик как публичный API для агентов: в нём смешаны изменения состояния, расчёт и выдача HTML.

`ELASTIC_VARIANT` читает `var.var` строками `%s %s`. Сохраняет KEY VALUE, ED_FNAME дополнительно очищается/заключается в кавычки. Конструктор вызывает load; отсутствие файла может создать пользовательское пространство и скопировать defaults. Сохранённый вариант нельзя принимать как полный самодостаточный эксперимент или точный снимок входа EXE.

`omp.php` вычисляет опубликованные/исторические систематики в браузерном коде, `omp_set.php`/`omp_fit.php` переносят выбранные параметры в вариант. `folding.php`, `folding_pot.php`, `folding_set.php` управляют плотностями и переносом folding-параметров. `getDensity.php?Z=&A=` выдаёт строки type,c_a,z_alpha,w,ref из charge_density (2pF/3pF/3pG). Это источник входов, а не результат OpticMod.

## 4. Процессный контракт

|Ветка|Условие|Команда, наблюдаемая в веб-части|
|---|---|---|
|Обычная оптическая модель|PF_TYPE != 4 в оптической ветке|`OpticMod.exe <user_dir> 0`|
|Folding|PF_TYPE == 4|`OpticMod2.exe <user_dir> 0`|
|Классика, соседняя ветка|отдельный MODEL|`scelclas.exe <user_dir>`; clsect.txt, вне целевой интеграции|
|Повторный расчёт по энергии|run_OM.html, code > 0|OpticMod2; иначе OpticMod|
|3D функция|show_3d_wf.html|HTTP в `../save/interface.php`, program=scattering/3dwf.exe|

Каталог старой схемы: CGIDIR/users/COOKIE[ID]. Функции getUserFileName/fopenUserFile добавляют этот префикс. Смысл ID — сессия, не независимое задание. Имена фиксированы: два одновременных расчёта в одном каталоге конфликтуют. Удаление старых elastic.txt/elastic2.txt не гарантирует отсутствия старых выходов. Наличие fitpar1 не доказывает успешный новый фит.

`run_OM.html` — отдельный действующий путь запуска, не просто график. Читает elastic.txt по строкам и заменяет индексы 10,11,78 (Elab,Ecm,Lmax), затем перезаписывает файл; удаляет fitpar0, запускает процесс, читает SIG_0/SIG_TOT0. В folding-ветке в данном обработчике аналогичной перезаписи elastic2 не видно: изменение энергии нельзя считать доказанным. В новой системе формировать целый вход заново, не патчить номера строк.

## 5. elastic.txt: позиционный формат

ASCII-совместимый текст, числа с десятичной точкой; комментарии и строковые заголовки являются частью старого шаблона. Первая строка `0` — сохранять, семантика внутри EXE не установлена. Затем:

1. `*** nuc[14] ***`, 14 отдельных строк.
2. `*** pot[18] ***`, 18 строк.
3. `*** impot[17] ***`, 17 строк.
4. `*** fitda[8] ***`, 8 строк.
5. `*** fold[6] ***`, шесть нулей в обычной ветке.
6. `*** integration parameters ***`, десять строк.

### nuc, индексы с нуля

|Индекс|Значение|
|---|---|
|0,1,2,3|Z_PROJ,A_PROJ,R_PROJ,INERT_PROJ|
|4,5,6,7|Z_TARG,A_TARG,R_TARG,INERT_TARG|
|8,9|E_LAB,E_CM, МэВ|
|10,11|R_PROJ*A_PROJ^(1/3), R_TARG*A_TARG^(1/3), фм|
|12,13|DEF_PROJ,DEF_TARG|

R_PROJ/R_TARG — коэффициенты радиусов участников, не радиусы геометрии каждого WS-компонента. INERT/DEF передаются, но их фактическое использование конкретной оптической программой не доказано.

### pot

PF_TYPE: 0 volume, 1 surface, 2 superposition, 3 proximity, 4 folding (другой файл/EXE).

|Индекс|volume/surface|superposition|
|---|---|---|
|0|PF_COUL_R0|то же|
|1|1|2|
|2|код формы: 1 volume, 2 surface|1|
|3,4,5|V,r0,a активного компонента|PF_VOL_V0,PF_VOL_R0,PF_VOL_A|
|6|1 (заполнитель)|2|
|7,8,9|1,1,1|PF_SURF_V0,PF_SURF_R0,PF_SURF_A|
|10..13|единицы-заполнители|единицы-заполнители|
|14|физический Coulomb R|то же|
|15|физический R активного компонента|физический volume R|
|16|1|физический surface R|
|17|1|1|

Proximity: pot[1]=1,pot[2]=3,pot[3]=PF_PROX_B; pot[4..13]=1; pot[14]=Rc; pot[15..17]=1. Не удалять заполнители: это позиционный контракт.

### impot

IMPOT_TYPE: 0 volume, 1 surface, 2 superposition; 3 в folding означает мнимую часть, связанную с folding.

|Индекс|Смысл|
|---|---|
|0|число мнимых компонентов: 1 или 2|
|1|форма первого: 1 volume, 2 surface|
|2,3,4|W,r0,a первого|
|5|форма второго: 2 для superposition, иначе заполнитель 1|
|6,7,8|W,r0,a второго, иначе единицы|
|9,10|физические радиусы первого/второго; отсутствующий второй — 1|
|11|SPIN2|
|12,13|SO_V0,SO_W0|
|14,15,16|SO_R0,SO_A,физический SO_R|

### fitda и численные параметры

fitda = FIT_NPAR,FIT_P1,FIT_P2,FIT_P3,FIT_P4,FIT_P5,FIT_STEPS,FIT_ACCUR. При отсутствии подбираемых параметров веб-часть обнуляет шаги/точность; отрицательные FIT_P перед записью превращает в нули. Коды 1..17 выбираются checkbox FIT1..17; точные подписи каждого checkbox приведены в исходных выдержках приложения. Это не индексы массива pot: нужно отдельное соответствие, не смещение наугад.

Численный хвост строго: RMAX, STEP, B1, BMAX, NB, T1, TMAX, DTHETA, LMAX, LCUT. B-поля оставлены даже в оптическом входе. RMAX/STEP — фм, углы — градусы; LMAX/LCUT — целые. Веб-наличие параметра не доказывает допустимость любого диапазона.

## 6. Преобразования до EXE

E_lab = E_input для VIEWPOINT=1; для VIEWPOINT=2 E_lab=E_cm*(Ap+At)/At; для VIEWPOINT=3 E_lab=E_per_A*Ap. E_cm=E_lab*At/(Ap+At). В dialog значения энергий округляются до 0.001 МэВ.

Множитель alpha для геометрии: Ap^(1/3)+At^(1/3), если оба A>1; At^(1/3), если Ap=1; Ap^(1/3), если At=1; 1, если оба A=1. Физические радиусы компонентов округляются до 0.001 фм. Не смешивать r0, физический R и радиусы участников.

Глубины в старых систематиках часто отрицательные: например PF_VOL_V0=−100. Наш woods_saxon использует −abs(depth), surface_form — −4*abs(depth). Поэтому прямой перенос положительных magnitude в старые поля не доказан корректным. Для каждого компонента фиксировать знаковое соглашение и проверять на эталоне; особенно SO и surface. Нельзя распространять преобразования DWUCK на OpticMod.

## 7. elastic2.txt: folding

Писатель находится в ветке PF_TYPE=4 dialog. Формат последовательно:

- Z1 A1 Z2 A2; Elab.
- Четыре строки плотностей: projectile neutron, projectile proton, target neutron, target proton. Каждая: тип, `-R`, a, w. Минус перед R — буквальная часть сериализации; не заменять произвольно.
- Реальное взаимодействие: `8 NR V1 R1 V2 R2 G_EN JEX C ALPHA BETA GAMMA`.
- Мнимое: либо `8 NI 0 0 0 0 0`, либо код и параметры WS; затем дописываются `0 0`. Код суперпозиции здесь преобразуется в 3, тогда как в интерфейсе IMPOT_TYPE=2.
- Отдельные real/imag SO: `0 depth Rso aso`.
- Rc.
- Lmax, SPIN2, Rmax, dr.
- theta_min,theta_max,dtheta, `mb`, `cm`.
- b0,bmax,Nb для соседней классической ветки.

Радиусы WS/SO/Coulomb в этом файле уже физические. Весь шаблон с точным порядком и нулями приведён в приложении. Плотности имеют дополнительные поля w; четыре независимых набора. NR/NI не эквивалентны параметрам нормировки экспериментальной кривой. CURRENT сейчас разрешает только potential_mode=woods_saxon: folding требует расширения входной схемы, а не имитации через v0.

## 8. Эксперимент expdata.els

Писатель/читатель ELASTIC_EXPDATA в общем API; также reactions_analysis.php пишет файл из SQL.

```text
Zp Ap Zt At       /comment/
energy lab|cm    /comment; БД может передать E/A/
lab|cm           /angles/
mb|ratio         /observable/
N                /count/
*angle (deg)* *cross-section* *error (%)*
theta value error_percent
... N rows
```

ratio — отношение к Rutherford по подписи старого формата. Нельзя записать Mott или произвольную безразмерную величину как ratio. mb здесь дифференциальное сечение (mb/sr). Читатель старого API обрезает первые 3 символа для системы углов/числа точек и первые 5 для единиц: потенциальная проблема N>=1000, а не доказанный лимит EXE. Строки ограничены fgets(...,100). Ошибки в процентах, не абсолютные: p=100*sigma_abs/abs(value) при ненулевом value. Нулевые значения, неизвестные ошибки, корреляции и асимметрия требуют явной политики; не подменять отсутствующее измерение автоматически.

SQL: elastic_scattering_reactions содержит систему, энергию, e_sys, sigma_units,theta_sys,relcode. Таблица points — theta,sigma,error,d_sigma_plus,d_sigma_minus. reactions_analysis при отсутствии error складывает доступные d_sigma и делит пополам, затем на sigma. Даже при наличии только одной стороны применяется 0.5: это историческая потеря информации, не рекомендация новой системе.

Загрузка/редактирование: expdata.php LOAD переносит .els, IMPORT читает expdata.imp, SUBMIT сохраняет, CLEAR очищает, CANCEL восстанавливает expdata.bak; при ручном вводе может подставляться 10% отсутствующей ошибки. Это поведение должно остаться помеченным как источник предположения. Sample копирует шаблоны. ED_FNAME — метка UI/флаг данных, не путь вместо expdata.els.

## 9. Выходные контракты

|Файл|Структура по читателю|Интерпретация и проверки|
|---|---|---|
|crsect.dat|N; N строк из пяти чисел|theta,cs,cs_near,cs_far,polariz — явно видно в JS reader|
|crsc_fit.dat|заголовок; строки той же формы|JS проверяет FIT_NPAR>0, но цикл использует N исходной кривой; наш reader обязан проверить собственный count|
|smatrix.dat|Lmax; Lmax+1 строк по пять чисел|l,Re S+,Im S+,Re S−,Im S−; размерность безразмерная, фазовое соглашение требует проверки|
|smtr_fit.dat|аналогично|подогнанная S-матрица|
|fitpar0.txt/fitpar1.txt|число параметров; целое служебное значение; пары code value; CHI,CHIN,SIG,SIG_TOT отдельными строками|до/после; второе целое читается, но смысл не установлен; единицы/формулу метрик проверить|
|error.txt|произвольный текст|PHP выводит его; отсутствие файла не равно успешному завершению|
|partial{l}.dat|N; N строк r,Re psi,Im psi|show_partial.html читает l=0..LMAX; j-каналы по этому имени не восстановить автоматически|
|progress.dat|одно целое|>=100 считается завершением 3D в UI, отсутствует — −1; требуется проверка процесса и результата|
|3d_wf.dat|описание; Nz; Nx; Nz*Nx строк z,x,value|порядок: внешний цикл z, внутренний x; физическую нормировку value не домысливать|

Важно: cs_near/cs_far — НЕ nuclear/Rutherford и не гарантированно аддитивны как сечения (есть интерференция амплитуд). cs — полная кривая по назначению UI; перед принятием нативных единиц/CM сверить на эталоне. Для folding writer явно задаёт mb и cm. Для обычного EXE контракт вывода проверять, не выводить из единиц приложенного эксперимента.

Java dialog.php читает первую точку crsect отдельно, затем цикл ещё N раз; JS dialog.php читает ровно N строк. В Java-ветке первая строка S-матрицы дублируется для спиновых ветвей. Это различия старых читателей, не спецификация правильного EXE-выхода. Канонический reader должен валидировать размеры и не повторять эти особенности вслепую.

3D reader изменяет одну точку центральной строки усреднением и ограничивает отображаемые значения сверху 2.5. Хранить исходную матрицу отдельно от обработанного изображения! График потенциала также может строиться клиентскими формулами; не объявлять его подтверждённым радиальным выходом EXE. Pot.txt/PCA.ELS из наших legacy_samples не доказаны обязательными файлами этого веб-контракта.


### 9.1. Выявленные несовпадения кодов FIT и метаданные вывода

В `elastic_scattering_JS/els2.htm:1342–1395` подписи checkbox задают коды: 1–3 real volume V/r/a; 4–6 real surface V/r/a; 7–9 imaginary volume W/r/a; 10–12 imaginary surface W/r/a; 13 SO real; 14 SO imaginary; 15 SO radius; 16 SO diffuseness; 17 Coulomb radius; 18 NR; 19 NI.

Но result-reader `elastic_scattering_JS/dialog.php:662–777` использует другой порядок центральных групп: 1–3 real volume; 4–6 imaginary volume; 7–9 real surface; 10–12 imaginary surface. Для SO он использует 13 real,16 imaginary,14 radius,15 diffuseness. Это реальная несогласованность UI ↔ interpretation; без контрольного запуска нельзя определить, какую таблицу фактически реализует бинарник. Для нового современного фита FIT_NPAR=0 позволяет не зависеть от кодирования встроенного фита. Для legacy_fit необходим отдельный тест каждого кода. Возвращать значения fitpar с исходными code и value, не назначая автоматически семантические имена по неподтверждённой таблице.

Кроме того, в форме присутствуют FIT18/FIT19 (NR/NI), но сборка массива в исследованном els2.htm перечисляет только FIT1..FIT17. Наличие checkbox не доказывает отправку NR/NI в фит.

`elastic_scattering_JS/dialog.php:1223–1229` явно маркирует возвращённые точки как cs_units='mb', th_sys='cm', энергию как lab перед передачей в AngularCrossSection. Поэтому это подтверждённая интерпретация веб-читателя для обычного результата; совпадение с реальным бинарником всё равно проверяется эталоном. Вызовы setReaction/getData и клиентские FRESCO_Potential/DDM3YFoldingPotential — ещё один слой преобразования, а не численные результаты OpticMod. Рекомендуется сравнивать сырые файлы и канонические массивы, не картинки.

`omp_set.php` меняет не только ОМП, но и численные параметры: RMAX,LMAX (ограничение 499),STEP,LCUT и угловую сетку. `reactions_analysis.php` использует отличающийся расчёт defaults; в частности ветка RMAX/STEP>500 записывает STEP/500 вместо RMAX/500. Это подозрительная формула, фиксируемая как несовпадение, не как доказанная особенность решателя. В новой системе выбор систематики и изменение сетки должны отражаться отдельными событиями и effective input.

## 10. Все периферийные границы elastic

- `run_OM.html` + `cs_total_Edependance.html`: серия по энергии, отдельное изменение входа и получение SIG/SIG_TOT.
- `show_partial.html`: дополнительные радиальные функции.
- `show_3d_wf.html`, `get3DProgress.html`, `read3DWF.html`: отдельный запуск, polling и чтение поля.
- `useomp.php`: строка `name=value;name=value;...`, параметр what=1..4; передаёт elastic OMP в каналы других модулей, пересчитывает радиусы и местами усекает до 0.001. В пределах этого документа это экспорт, а не разбор inelastic/transfer.
- `menu_result.js`, `menu_expdata.js`, страницы частичных/3D функций: POST body,filename,code=base64 в ../save/save.php и последующий ../save/load.php. PNG/SVG/TXT — производные экспорты, не исходные файлы калькулятора.
- `expdata_download.php`, `reactions_download.php`: выдача экспериментальных данных; `expdata_show.php`, reactions_compare — представление/сравнение.
- Исторические `.htm` содержат CGI-ссылки dialog.exe/expdata.els и save.exe. Их наличие не доказывает работоспособность/наличие этих CGI в поставке. Не удалять из реестра как «не PHP».
- `dialog_1.php` — альтернативная старая версия, не считать идентичной основной: например в fitpar-reader различается чтение SIG_TOT. Полный реестр сохраняет обе.

## 11. Сопоставление с CURRENT

|Современное поле/сервис|Старый контракт|Решение для интеграции|
|---|---|---|
|projectile,target|Z/A в nuc|parse_nucleus, явная изотопная идентификация|
|energy_mev,energy_frame|VIEWPOINT; nuc[8..9]|одна согласованная конверсия, фиксировать округлённый effective input|
|real_form/imaginary_form|PF_TYPE/IMPOT_TYPE|таблица кодов; никаких fallback на неизвестную форму|
|v0,r0,a|PF_VOL_*|знак depth; не смешивать r0 и R|
|surface_v0 и surface_real_*|PF_SURF_*|независимая геометрия|
|w0,imag_r0,imag_a|IM_VOL_*|разрешить наши None/fallback перед сериализацией|
|surface_w0 и surface_imag_*|IM_SURF_*|то же|
|coulomb_r0|pot[0],pot[14]|alpha старого NRV; проверить отличие нашего Coulomb radius для A=1|
|projectile/target_radius_r0|R_PROJ/R_TARG,nuc|не подменять радиусами потенциала|
|spin_orbit_v0/w0/r0/a|SO_*,impot[12..16]|согласовать sign/normalization; наш валидатор допускает spin 0,1/2|
|solver_mode fast/numerov|нет прямого равенства|явный backend nrv_original, не выдавать наш surrogate за NRV|
|coulomb_matching,spin_orbit_mode|не экспортированы этими полями веба|не обещать настройку оригинального EXE|
|angles_deg|T1,TMAX,DTHETA|регулярная сетка и проверенная интерполяция либо допустимые отдельные вызовы|
|experimental_points|expdata.els|сохранить оригинальные absolute/asymmetric/covariance вне legacy-файла|
|fit_bounds,fit_protocol|нет прямого эквивалента fitda|остаются в нашем оптимизаторе|
|cross_section_scale|не считать FOLD_NR/NI|явная операция сравнения, сохранять native curve|
|potential_mode|CURRENT принимает только woods_saxon|folding/proximity пока capability unsupported, не эмулировать|
|series.total_mb_sr|cs после проверки native units|конверсия с provenance|
|series.nuclear_mb_sr/rutherford_mb_sr|не cs_near/cs_far|отдельный физический расчёт/отсутствие, без подмены|

Наш `calculate_elastic_scattering` объединяет численный расчёт, подготовку эксперимента, оптимизацию и оформление. Внутри fit `predicted_for` вызывает `calculate_once`; якобиан параллельный. Замена только API-кнопки оставит подбор на нашем решателе и нарушит требование. Через единый backend обязаны пройти baseline, sensitivity, fit residual/Jacobian, seed screening, systematic benchmarking, validation, queue/research reruns. В приложении приведены все найденные места этих вызовов в CURRENT.

## 12. Предлагаемый контракт: сохранить агентов и оригинальную физику

```mermaid
flowchart TD
 A[Наш оркестратор: задача и эксперимент] --> B[Выбор опубликованных систематик / правил]
 B --> C[Наши этапы фитирования и физические ограничения]
 C --> D[Каноническое полное задание]
 D --> E[Адаптер: validate / serialize]
 E --> F[Изолированный рабочий каталог на каждый вызов]
 F --> G[Оригинальный OpticMod / OpticMod2]
 G --> H[Reader: native arrays + diagnostics + artifacts]
 H --> I[Нормализация единиц и системы отсчёта]
 I --> J[Наши residual / quality / sensitivity]
 J --> C
 I --> K[История, графики и объяснение агента]
```

Предлагаемые сущности запроса: schema_version, request_id,parent_workflow_id, backend_id,binary_sha256, system, potential, numerical_settings, requested_observables, dataset_ref. Результат: status,requested_input,effective_input,backend_version,raw_artifacts,angles_frame,native_units,angular_distribution,s_matrices,integrals,diagnostics,warnings,timing. Эти названия — проект, не существующий API.

Два явных режима:

1. `modern_fit + original_forward`: наш оптимизатор и этапы сохраняются, оригинальный решатель выполняет только прямой расчёт; FIT_NPAR=0, встроенный фит выключен. Для modern-fit эксперимент вообще может оставаться у нас; проверить, требует ли EXE заглушку expdata.els. Сравнение и метрики рассчитываются нами по согласованной наблюдаемой.
2. `legacy_fit`: оригинальный встроенный подбор использует fitda и expdata.els; результат отдельно маркируется. Нельзя объявлять его эквивалентным нашему robust loss, bounds, stages и covariance.

Систематики/правила/LLM остаются за пределами бинарного контракта. Выбор формулы даёт набор физических параметров и source_id; адаптер не выбирает «лучшую» систематику. Все допустимые кандидаты считают одним backend. Не допускать автоматической подмены на Python при отказе EXE. Не приравнивать ранг доступности адаптера к физическому качеству систематики.

План этапов нашего fit_strategy (geometry → depths → diffuseness → SO), ограничения fit_protocol и принятие/отклонение quality сохраняются. Транспорт меняется; численные шаги производной должны учитывать фактическую точность формата. Наш finite-difference step может быть порядка 1e−4, а записанный R округляется до 0.001: пара заданий станет одинаковой. Различать requested/effective vectors, проверять изменение сериализованного входа, не объявлять нулевой физическую чувствительность. Не переносить rounding из отображения обратно в оптимизацию. Для поля с жёсткой квантовкой увеличение точности возможно только после проверки reader EXE.

Кэш ключуется хешем effective input + binary + dataset/normalization при необходимости. Каждый parallel Jacobian/seed — собственный cwd и набор файлов. Ограничивать конкуренцию ресурсов; отмена должна завершать дочерний процесс. Проверять exit code, timeout, error.txt, наличие и завершённость обязательных файлов, конечность значений и соответствие сеток. Частичный fit-result не считать успехом. Старый прогресс — дополнительный сигнал, не критерий корректности.

## 13. Проверки до внедрения

1. Эталон обычного volume WS; volume+surface с независимыми геометриями; SO off/on; нейтральная и заряженная частица; A=1 и оба A>1.
2. Равные физические энергии при lab/cm/per_nucleon; округление сохранить в протоколе.
3. Один и тот же native output через JS и новый reader; проверить N против N+1, EOF, два S-канала и столбцы near/far.
4. Эксперимент absolute/Rutherford; lab/cm углы, нулевые/отсутствующие ошибки; асимметрию не терять в каноническом наборе.
5. Нативная кривая до/после внешнего фита; каждый шаг доказуемо вызвал original EXE.
6. Параллельные вызовы, stale files, timeout, nonzero exit, отсутствующий/обрезанный output, error.txt при формально завершённом процессе.
7. Folding: эталонные плотности и NR/NI; независимая маркировка поддержки. 3D/partial — опциональные результаты, не блокируют обычный elastic при отсутствии.
8. Проверить единицы SIG/SIG_TOT и формулу CHI/CHIN; не копировать их в наши поля chi2 без доказательства.

## 14. Открытые вопросы, которые статический разбор не закрывает

- Внутренние форматы и ограничения EXE; дополнительные не показанные вебом файлы.
- Смысл аргумента 0 и первого 0 в elastic.txt; второе целое fitpar.
- Полная нормировка SO, знаки всех компонент, Coulomb phase и j-ветвей; физические единицы и определения интегралов.
- Какие partial-файлы реально создаёт каждая версия/спиновая ветка; зависимости 3dwf от результатов основного запуска.
- Работоспособность недостающего save/interface.php: в загруженной NRVJINR этот файл не найден. Это явная внешняя зависимость 3D-пути.
- Валидность/поддержка исторических CGI. Нельзя считать весь набор исторических страниц одной работающей версией.

## Приложение A. Проверяемая опись исходников и точек обмена

Следующий реестр автоматически собран из обеих elastic-веток. Он включает закомментированные строки как исторические свидетельства; активность конкретной ветки устанавливается по контексту в приложении B. Хеши фиксируют исследованную версию.

|Файл|Строк|SHA256|
|---|---:|---|
|webnrv/elastic_scattering/1.php|5|a79b2d21e06a37262fc871189205ff93664d403f938c39e58287f552ffc0ae16|
|webnrv/elastic_scattering/2.php|5|57ab7b9274b04bd98c8dccecc0664531ad1164f23f12e647c45533bffb7b024a|
|webnrv/elastic_scattering/add_reaction_to_my_list.php|26|af4b7f758f57f7814217ffe0c6f828bbe035c46e4fcc99f9bd682af665d56543|
|webnrv/elastic_scattering/chart.js|1902|1a71e45a7d3577a11b797a72f6c9140792392859d1fae52c267acacc33c5016e|
|webnrv/elastic_scattering/Constants.js|71|09ffe2ffbfc95362a5865cd8140197308e6c8bd93342672005ba976104ce3f23|
|webnrv/elastic_scattering/dialog.php|1107|4bf682007980845b1d9087871b730a594e0148928824f9f86858ed45f63e4a7a|
|webnrv/elastic_scattering/dialog_1.php|1011|4830676f8cec186d8cbfc018f793cdb1073915c4d9d891a551515862cbc79145|
|webnrv/elastic_scattering/el_sc.htm|22|0ed3d630e145d6edee72aa7bd4b70d67a0dedd4c3b1d1f002473ef6636936956|
|webnrv/elastic_scattering/elastic.htm|24|e72ad92209efc53ae724bd2661d31e33760d7fb2c5419782bc1758e365298e82|
|webnrv/elastic_scattering/elastic_cont.htm|21|c2f48a712daf8e7feed47501ee2c75c4c693eb518d9312ac7015224628f6f08f|
|webnrv/elastic_scattering/elastic_data.htm|39|630f2083b44b98c8b1dd02e1e206daa471db80b83c2d02228c084545c190527e|
|webnrv/elastic_scattering/elastic_hd.htm|16|31ac4c39fdc14a6776ec950e0edf78f0b9c20a3b2d6b0f9e3696f165bc6a9402|
|webnrv/elastic_scattering/elastic_main.htm|32|1c3a42153e562e3622786af86d6c45ea5d94e0030d1c378c6e21ecabb0a44e03|
|webnrv/elastic_scattering/els-exp1.htm|21|4444a1a447a408ed618593a0ea0e6157735a9d241bcd6be76156237f5fcb67e1|
|webnrv/elastic_scattering/els-exp2.htm|163|6a01bf9db689c416f3c49574ff429e1946ec93b1005686df025deaf8fe80b98a|
|webnrv/elastic_scattering/els-exp3.htm|15|d63b30710622e275138b201f7a78a5af47085292446adbe3e9b0dc8d40321259|
|webnrv/elastic_scattering/els-help.htm|90|bd2ac159be11d45df8a7839b84950509d80fcbbc87d95b670be5a9d4e557f0ea|
|webnrv/elastic_scattering/els1.htm|38|f1abd0d20e1599efb3c049550f2706929d0157b693f3db8a4bf84e1aa35f8fdc|
|webnrv/elastic_scattering/els2.htm|1348|2df6bc756294faa0f43fb92a8ebd419b138390f254f57510ce9f3ff83626bb8b|
|webnrv/elastic_scattering/els3.htm|14|ee40c98e6d63d4d3a6af5c6de11147ff29c9520261a5ad81170074fd9c6b4a99|
|webnrv/elastic_scattering/els4.htm|14|c92c90a4ea2134c5c4b9adffaf58b55e68042060631053355af6dd269ea1bf17|
|webnrv/elastic_scattering/els5.htm|15|430d16984241b7e5332a501a081e78b9164fd5a334ab6a86e45229e2b4b34658|
|webnrv/elastic_scattering/els6.htm|14|2cc19556d4c66e70fa55a562d3a15eeaf4b47834263f5d6a80dbbcb9441f51a3|
|webnrv/elastic_scattering/ElScattExpDataPlot.html|32|59e39a584233187482fe8828882a2ef6c9385df0b6686376c84a1b60b4cd9eab|
|webnrv/elastic_scattering/expdata.js|29|ba011eedef948b2b7830da2e06a73217627d727905bb2c4b47c8c9caa3d03645|
|webnrv/elastic_scattering/expdata.php|476|b55e60d3ec3d9ca8c9f0f122adca0c674c76614a70a50aa94c10462b194a1cd2|
|webnrv/elastic_scattering/expdata_download.php|11|4343ca09ddecc7c0816b55c229c9b4fbd1537cb5f49c593350ddf9389bea4e34|
|webnrv/elastic_scattering/expdata_show.php|25|e16f56aa7476bdfd634e9d3e68a7c00ee029ffea4cd9de5c364329e011a1ef71|
|webnrv/elastic_scattering/folding.htm|380|05cc0be5e2edec8cba833844fd84fa86852a27c6fbcb5c897fcfb2174a3e2518|
|webnrv/elastic_scattering/folding.php|176|6a00f5319c2dc3fbd84c5768582a9fb10e0d1decd0d21ff428e586bf8dcc4c52|
|webnrv/elastic_scattering/folding_pot.php|654|9faaf7285cbc884c9ff8c89a169552d2c1c0fc01c7937820f07191cd37d3d07f|
|webnrv/elastic_scattering/folding_set.php|111|acbf75331abfcfb079af35b678cfbd3dc25f6fb6143417117430b6ed6809e56b|
|webnrv/elastic_scattering/getDensity.php|15|817f1a1fba189e9d55729d7f9ffad5d13eb072821aceb9d733bb4b3d6b39e192|
|webnrv/elastic_scattering/index.html|38|f1abd0d20e1599efb3c049550f2706929d0157b693f3db8a4bf84e1aa35f8fdc|
|webnrv/elastic_scattering/menu_expdata.js|91|177263b9cead94d717c6a4fc7b3345dbd86291d6335c9fbc4e5194efc3290851|
|webnrv/elastic_scattering/OMP-Systematics/cook.php|8|2ec81269557bdb5bdec2f497617018f042fa551c2b3208dc260708306e875a85|
|webnrv/elastic_scattering/OMP-Systematics/cook81-Abstract.html|128|57631208eff9977e951e774f87d438f399471538e64b805737981261f3368852|
|webnrv/elastic_scattering/OMP-Systematics/cook81-Contents.html|84|0f32424b95d942f6cced42237c5bfb0b7774f7d5fbbda537c89c08e3815eb579|
|webnrv/elastic_scattering/OMP-Systematics/cook81-IntroRef.html|188|e87f59958050289a7090cf6e5e8a7fe8137ec0745988bd1a1aed6d73fab56541|
|webnrv/elastic_scattering/OMP-Systematics/cook81-OMPDef.html|269|fa02dc3c5a17e33ecdd06c3dda665d261624da3bb3b901f9933a9f534f6d4f97|
|webnrv/elastic_scattering/OMP-Systematics/cook81-TableExpl.html|301|15637c313efc0700214d98ea3b1abd52474df615d1aa5cdec525748b8d00550a|
|webnrv/elastic_scattering/OMP-Systematics/cook81-TableRef.html|618|6c430a2cc5bf79a9b8bb916b4f1e2883b3ca53608fb1cc08cafa54b4dbbb2b48|
|webnrv/elastic_scattering/OMP-Systematics/cook81-title.html|31|381df2bec22070de10665b6ebfa616fc38be9d065dfb92abd26dbb5a196b449d|
|webnrv/elastic_scattering/OMP-Systematics/cook81.html|29|682e1c66ae08012c71692afabbff159dea73dde280dbd739c8a8090d696c7d2c|
|webnrv/elastic_scattering/OMP-Systematics/cook82.html|521|6cffb42c056301b51d3e1f1d3e5c26c44be08a96a19bb8de33422797dcbdae26|
|webnrv/elastic_scattering/OMP-Systematics/index.html|83|7ac63806ad1337483c2ac8ed564d21e63eb06f23860b7bd8517eeaa00a07071e|
|webnrv/elastic_scattering/OMP-Systematics/perey-Abstract.html|128|7d5206693982ccf10863974337551d317ad143abafc18f69367969740c7e67e4|
|webnrv/elastic_scattering/OMP-Systematics/perey-Contents.html|211|872b3d84ef85509fd4c05b4af97a1ed1c24d9dd1dadd8ea82d2d9241149c953e|
|webnrv/elastic_scattering/OMP-Systematics/perey-DeutronSyst.html|198|b7da237d15580510bfe6a244106cecfe82c285199f2992131ca6f54192021b3e|
|webnrv/elastic_scattering/OMP-Systematics/perey-Helium3Syst.html|210|1f5ec367e02b2468a5167bcd9ae373adfba14ad2d5ca175f0f89d42e5d5827f5|
|webnrv/elastic_scattering/OMP-Systematics/perey-IntroRef.html|277|46e3c750ffb179bce963a6cc0c3bf801b7507f7a5b714d60664eb3f615fad416|
|webnrv/elastic_scattering/OMP-Systematics/perey-NeutronSyst.html|316|d1c8615cf3ed731c90e69e839300143581fcbe1819030f181a8b93342efcb305|
|webnrv/elastic_scattering/OMP-Systematics/perey-PotDef.html|283|205aca87a01fede024cea182f624fced2d1fc265213d63d0e770fd1661c1dd46|
|webnrv/elastic_scattering/OMP-Systematics/perey-ProtonSyst.html|555|b195bcf5614f9d02fcd9f5e71fd9552d51826383021e150f01667c3252bacb15|
|webnrv/elastic_scattering/OMP-Systematics/perey-TableExplan.html|543|e5053addfb23041bb96c5336365cfec594b6e6b5e26e7f92d779d8476e23ce57|
|webnrv/elastic_scattering/OMP-Systematics/perey-title.html|31|4b9193d1735124e2d62c56e257a80d7edef5516d9c34c715b6ba70006151a766|
|webnrv/elastic_scattering/OMP-Systematics/perey.php|8|62dd682ac0491f74a354bf32f2f41d3c557552c579e98744fb19058e2cde92bf|
|webnrv/elastic_scattering/OMP-Systematics/perey74.html|26|296937480aa6d4f87364b6f3904dececd0d66920063f87f876a8b71f74cad88a|
|webnrv/elastic_scattering/omp.php|1048|f9e3326b11de6e853d40443dd2df720cad8ff3d5cdf449443a1d165606b68992|
|webnrv/elastic_scattering/omp_fit.php|28|0f9117709fbde5fd6aec253da9180bc803ba47474557a1cb23722c1ccae5f314|
|webnrv/elastic_scattering/omp_set.php|117|becc0a6710892e86754177a4b2f23d8d2c4472a2bfffc351ca2b421191c0a82d|
|webnrv/elastic_scattering/popup_expdata.htm|172|aa85e1535353500c29fd5465a295fa2b9f4b07d23f9f3246706cb29273130b00|
|webnrv/elastic_scattering/Potential.js|588|565d651d622a4b10f8969f394724ec7c7dc7a0a45a3e0a823c0b083246402b6e|
|webnrv/elastic_scattering/reactions.php|431|616ea449fe6a2f6d938662dffc9e8dc5fe99dd5b0854c898bfddbadffd4540c2|
|webnrv/elastic_scattering/reactions_analysis.php|190|6a49eba25422d20b6aa9d3d559e452af01a05742062738d19368eec93f1b15e2|
|webnrv/elastic_scattering/reactions_compare.php|214|5115495b5e18bdb049125c8ab345c7f66308010f09f34e3e703d4807cb11c59a|
|webnrv/elastic_scattering/reactions_download.php|66|ff799c80479ce222fb64dc7362bcf3da61ec2b4a4d10c28adf0cb361da52347d|
|webnrv/elastic_scattering/useomp.php|215|285e51529abd07b8d8ed5b380a9daca1ec028d57826d4294745a4de07774df95|
|webnrv/elastic_scattering_JS/1.php|5|a79b2d21e06a37262fc871189205ff93664d403f938c39e58287f552ffc0ae16|
|webnrv/elastic_scattering_JS/2.php|5|57ab7b9274b04bd98c8dccecc0664531ad1164f23f12e647c45533bffb7b024a|
|webnrv/elastic_scattering_JS/add_reaction_to_my_list.php|26|af4b7f758f57f7814217ffe0c6f828bbe035c46e4fcc99f9bd682af665d56543|
|webnrv/elastic_scattering_JS/cs_total_Edependance.html|296|09fc9c6745bf12a8c49d692d34a2668bdb4fee1007289609cce737626401f987|
|webnrv/elastic_scattering_JS/dialog.php|1490|054f114ad12fac877185f56cfbc7b1a817a10170a22a1451d70458866e64b976|
|webnrv/elastic_scattering_JS/dialog_1.php|1011|4830676f8cec186d8cbfc018f793cdb1073915c4d9d891a551515862cbc79145|
|webnrv/elastic_scattering_JS/el_sc.htm|22|0ed3d630e145d6edee72aa7bd4b70d67a0dedd4c3b1d1f002473ef6636936956|
|webnrv/elastic_scattering_JS/elastic.htm|24|e72ad92209efc53ae724bd2661d31e33760d7fb2c5419782bc1758e365298e82|
|webnrv/elastic_scattering_JS/elastic_cont.htm|21|c2f48a712daf8e7feed47501ee2c75c4c693eb518d9312ac7015224628f6f08f|
|webnrv/elastic_scattering_JS/elastic_data.htm|39|630f2083b44b98c8b1dd02e1e206daa471db80b83c2d02228c084545c190527e|
|webnrv/elastic_scattering_JS/elastic_hd.htm|16|31ac4c39fdc14a6776ec950e0edf78f0b9c20a3b2d6b0f9e3696f165bc6a9402|
|webnrv/elastic_scattering_JS/elastic_main.htm|32|1c3a42153e562e3622786af86d6c45ea5d94e0030d1c378c6e21ecabb0a44e03|
|webnrv/elastic_scattering_JS/els-exp1.htm|21|4444a1a447a408ed618593a0ea0e6157735a9d241bcd6be76156237f5fcb67e1|
|webnrv/elastic_scattering_JS/els-exp2.htm|158|0cf5c6b6582683053b55e2a93dfa8bf55b1195a9cae2528be488d38eedf082a2|
|webnrv/elastic_scattering_JS/els-exp3.htm|15|d63b30710622e275138b201f7a78a5af47085292446adbe3e9b0dc8d40321259|
|webnrv/elastic_scattering_JS/els-help.htm|90|bd2ac159be11d45df8a7839b84950509d80fcbbc87d95b670be5a9d4e557f0ea|
|webnrv/elastic_scattering_JS/els2.htm|1438|1b0d0cd15c55309942a5750df74dc2545a0054d50ccadc39bbef59a269a68e6a|
|webnrv/elastic_scattering_JS/els3.htm|14|ee40c98e6d63d4d3a6af5c6de11147ff29c9520261a5ad81170074fd9c6b4a99|
|webnrv/elastic_scattering_JS/els4.htm|14|c92c90a4ea2134c5c4b9adffaf58b55e68042060631053355af6dd269ea1bf17|
|webnrv/elastic_scattering_JS/els5.htm|15|430d16984241b7e5332a501a081e78b9164fd5a334ab6a86e45229e2b4b34658|
|webnrv/elastic_scattering_JS/els6.htm|14|2cc19556d4c66e70fa55a562d3a15eeaf4b47834263f5d6a80dbbcb9441f51a3|
|webnrv/elastic_scattering_JS/ElScattExpDataPlot.html|32|59e39a584233187482fe8828882a2ef6c9385df0b6686376c84a1b60b4cd9eab|
|webnrv/elastic_scattering_JS/expdata.js|29|ba011eedef948b2b7830da2e06a73217627d727905bb2c4b47c8c9caa3d03645|
|webnrv/elastic_scattering_JS/expdata.php|537|e7c4370f887fc5ea84b8ca772477519576286b49934384730922dcb0b36c7a00|
|webnrv/elastic_scattering_JS/expdata_download.php|11|4343ca09ddecc7c0816b55c229c9b4fbd1537cb5f49c593350ddf9389bea4e34|
|webnrv/elastic_scattering_JS/expdata_show.php|97|7b809d73fcae6dff531174a649035721e7569a2f2cec7e219be66eb8d5958420|
|webnrv/elastic_scattering_JS/folding.htm|380|05cc0be5e2edec8cba833844fd84fa86852a27c6fbcb5c897fcfb2174a3e2518|
|webnrv/elastic_scattering_JS/folding.php|176|6a00f5319c2dc3fbd84c5768582a9fb10e0d1decd0d21ff428e586bf8dcc4c52|
|webnrv/elastic_scattering_JS/folding_pot.php|700|046fcf2f7b47e78802036dbe8765a8729a242de7d1fc945ee528fbfebecbe670|
|webnrv/elastic_scattering_JS/folding_set.php|111|419bd3bf4e9a8ae1354af07c38bb6c32601d920d971c3864a63f5032f198d234|
|webnrv/elastic_scattering_JS/get3DProgress.html|18|fd9e02bc435373a69e87261a104ce086f83c35f361fd7a96b3c039e14fec64f6|
|webnrv/elastic_scattering_JS/getDensity.php|18|71441598571a1f909642bf98fb71458cf1d7e2e86d208bf9fcbe9a349d642f2f|
|webnrv/elastic_scattering_JS/index.html|36|d3531565f87553236017554715d7c18976d2d7a63cf91c07742600ab2f4cf6df|
|webnrv/elastic_scattering_JS/js/tooltip.js|33|83118560700006a8895fcc618659df42cd1c6c2832e18ac7fe2be72588298237|
|webnrv/elastic_scattering_JS/menu_result.js|703|ca486d47ed419b56cc3772e39081097fccfdcdd63542553b262ba46f561859a3|
|webnrv/elastic_scattering_JS/nucname.js|95|5994188b499f38075dffb43778c3c98596682c43716573bb4a3cc3fac388ad38|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook.php|8|4354a885472ccd18d490da0f9674d48076a74def03d220b9c6f0d533bc9861a4|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-Abstract.html|128|d248242197ca826c89cae786c7ed8f0b0562a8c014e26ddd1cb41e97f6ff9c29|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-Contents.html|84|0f32424b95d942f6cced42237c5bfb0b7774f7d5fbbda537c89c08e3815eb579|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-IntroRef.html|188|b95d6d23a304fb9020b0b524d05f0c89bce0b3adaa1eeab5d96d9eae0bbabed0|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-OMPDef.html|275|fd091e5153e6371129f9ba5474bd3abc4a5564def193c32f7c1ca50e3037a411|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-TableExpl.html|301|df34a87fa04e9d07b0915c4e0c4b1ba79c4dd9bbc934a8038a0ecd213e2d5355|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-TableRef.html|618|bb8b662730e02379808348df4ef33a8539685c86dbd9a33ba32e2570e7345387|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81-title.html|31|381df2bec22070de10665b6ebfa616fc38be9d065dfb92abd26dbb5a196b449d|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook81.html|29|682e1c66ae08012c71692afabbff159dea73dde280dbd739c8a8090d696c7d2c|
|webnrv/elastic_scattering_JS/OMP-Systematics/cook82.html|521|6cffb42c056301b51d3e1f1d3e5c26c44be08a96a19bb8de33422797dcbdae26|
|webnrv/elastic_scattering_JS/OMP-Systematics/index.html|83|7ac63806ad1337483c2ac8ed564d21e63eb06f23860b7bd8517eeaa00a07071e|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-Abstract.html|128|7d5206693982ccf10863974337551d317ad143abafc18f69367969740c7e67e4|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-Contents.html|211|872b3d84ef85509fd4c05b4af97a1ed1c24d9dd1dadd8ea82d2d9241149c953e|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-DeutronSyst.html|198|b7da237d15580510bfe6a244106cecfe82c285199f2992131ca6f54192021b3e|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-Helium3Syst.html|210|1f5ec367e02b2468a5167bcd9ae373adfba14ad2d5ca175f0f89d42e5d5827f5|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-IntroRef.html|277|46e3c750ffb179bce963a6cc0c3bf801b7507f7a5b714d60664eb3f615fad416|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-NeutronSyst.html|316|d1c8615cf3ed731c90e69e839300143581fcbe1819030f181a8b93342efcb305|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-PotDef.html|283|205aca87a01fede024cea182f624fced2d1fc265213d63d0e770fd1661c1dd46|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-ProtonSyst.html|555|b195bcf5614f9d02fcd9f5e71fd9552d51826383021e150f01667c3252bacb15|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-TableExplan.html|543|e5053addfb23041bb96c5336365cfec594b6e6b5e26e7f92d779d8476e23ce57|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey-title.html|31|4b9193d1735124e2d62c56e257a80d7edef5516d9c34c715b6ba70006151a766|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey.php|8|62dd682ac0491f74a354bf32f2f41d3c557552c579e98744fb19058e2cde92bf|
|webnrv/elastic_scattering_JS/OMP-Systematics/perey74.html|26|296937480aa6d4f87364b6f3904dececd0d66920063f87f876a8b71f74cad88a|
|webnrv/elastic_scattering_JS/omp.php|1049|4fdb1b589ba5d75a4a7a209112f4d48d7a81e75b56616a3c7bce9089812ce15d|
|webnrv/elastic_scattering_JS/omp_fit.php|28|0f9117709fbde5fd6aec253da9180bc803ba47474557a1cb23722c1ccae5f314|
|webnrv/elastic_scattering_JS/omp_set.php|117|2e973ed7762410e7dda2461059f94a9607bca710eccb57bcae2873c578f5954c|
|webnrv/elastic_scattering_JS/popup_partial.htm|98|98243e94f310fcf4dfa04f0b3226df732cd4f730736ae1474983c2e8baccaf15|
|webnrv/elastic_scattering_JS/popup_result.htm|754|f874f142b71175c2d9f5ee688a449427aace14136c03c3945579291702ab153b|
|webnrv/elastic_scattering_JS/popup_stotal.htm|114|cf05dc200aeee67c56a2e09fcc138275e7b25c94e3dddbc25e25a2de0c0c8161|
|webnrv/elastic_scattering_JS/reactions.php|344|b492000d94d5f021246c8df78fcf86351bb4225e20d8cf74756388a5933b6dcb|
|webnrv/elastic_scattering_JS/reactions_analysis.php|181|827a84a79946dc9a14dc62728b0040cbe7cc08841810c8f450d11d5911c65b97|
|webnrv/elastic_scattering_JS/reactions_compare.php|214|8553b401e1ae5bffa1bc220ba6378f49871e8777e7b4fd1e38ffa7d0e0044fc0|
|webnrv/elastic_scattering_JS/reactions_download.php|63|e6d7ccf524385abfb20e2601e855cdb1ec0f5116c664fea40afb52a62f3e5b6a|
|webnrv/elastic_scattering_JS/read3DWF.html|191|dc04e2fca68323191d5503b47e59bd0ce886e0f49a3c2001c54196244cf13afe|
|webnrv/elastic_scattering_JS/run_OM.html|78|360a73ab1b1fd731a02aca98606e946766856592028dd74f96372453d247600f|
|webnrv/elastic_scattering_JS/show_3d_wf.html|183|974a55f4391a1143bb88e5c1800c825408fd22a2ad418e9604dac42b2968b432|
|webnrv/elastic_scattering_JS/show_partial.html|293|b8a1be1a6843cd2e656ad5db943f79cf2994429e3c76c6e03335fba81e686069|
|webnrv/elastic_scattering_JS/useomp.php|215|4976fa0988662eb23bc34cdc7a1038eb1cbe5dad74903ab168a7456884fa2ecc|

### webnrv/elastic_scattering/chart.js

```text
125: ctx.save();
885: context.save();
902: context.save();
1523: context.save();
```

### webnrv/elastic_scattering/dialog.php

```text
2: include_once("webnrv_api.php");
12: if (isset($_GET["COMMAND"])) {
13: if ($_GET["COMMAND"]=="SAMPLE") {
33: if ($_GET["COMMAND"]=="INIT") {
57: if ($_GET["COMMAND"]=="SAVE") {
62: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
75: if ($_GET["COMMAND"]=="EXPNODATA") {
76: unlinkUserFile($expdata->EXPDATA_NAME);
89: if ($_GET["COMMAND"]=="EXPSAMPLE") {
98: if ($_GET["COMMAND"]=="DIALOG_SAVE") {
101: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
114: if ($_GET["COMMAND"]=="CALCULATE") {
117: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND"));
227: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
228: @unlink($w);
229: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
230: @unlink($w);
234: // Generate elastic2.txt
235: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
242: $fd=fopen($w,"w");
262: fwrite($fd,"//---------------Reaction-----------------\n"
288: ."cm # angle defining system (cm, lab)\n");
289: fwrite($fd,"//------- for Classical model ----------\n"
296: // Generate elastic.txt
297: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
298: $fd=fopen($w,"w");
300: fwrite($fd,"0\n*** nuc[14] ***\n");
301: for($i=0;$i<14;$i++) fwrite($fd,$nuc[$i]."\n");
303: fwrite($fd,"*** pot[18] ***\n");
304: for($i=0;$i<18;$i++) fwrite($fd,$pot[$i]."\n");
306: fwrite($fd,"*** impot[17] ***\n");
307: for($i=0;$i<17;$i++) fwrite($fd,$impot[$i]."\n");
309: fwrite($fd,"*** fitda[8] ***\n"
313: fwrite($fd,"*** fold[6] ***\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n");
315: fwrite($fd,"*** integration parameters ***\n"
355: $command=$CGIDIR."scattering".$SLASH."scelclas.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"];
356: echo "\n<!--"; system($command); echo $command."-->\n";
364: echo "<param name=CS_FILE value=\"clsect.txt\"> \n";
470: if ($_GET["PF_TYPE"]==4) $command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
471: else $command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
472: echo "\n<!--"; system($command); echo $command; echo "-->\n";
479: if ($fparam=fopenUserFile("fitpar0.txt","r")) {
480: $w=fgets($fparam,100); sscanf($w,"%d",$i);
481: $w=fgets($fparam,100); sscanf($w,"%d",$j);
484: $w=fgets($fparam,100);
485: sscanf($w,"%d %f",$k,$fit_par0[$j]);
488: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);
489: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
490: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
491: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT0);
494: if ($fparam=fopenUserFile("fitpar1.txt","r")) {
495: $w=fgets($fparam,100); sscanf($w,"%d",$i);
496: $w=fgets($fparam,100); sscanf($w,"%d",$j);
499: $w=fgets($fparam,100);
500: sscanf($w,"%d %f",$k,$fit_par1[$j]);
504: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_1);
505: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_1);
506: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_1);
507: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT1);
541: echo "function doCommand(s) {\n"
545: ."	window.opener.parent.footer.location.href=\"dialog.php?COMMAND=INIT\";\n"
565: //  PROVERKA NA SUSHESTVOVANIE FILE ERROR.TXT
566: if ($fparam=fopenUserFile("error.txt","r"))
583: while(!feof($fparam)) echo fgets($fparam,200);
889: ."<input type=\"button\" value=\"Update OMP parameters\" name=\"SAVE_FIT\" onclick=\"doCommand('savefit');\" class=\"buttons\">"
909: // expdata.els
920: // elastic.txt
921: //$fd=fopenUserFile("elastic.txt","rb");
922: //$s=fgets($fd,1000); //read variant
923: //$s=fgets($fd,1000); //read text ***nuc***
925: for ($i=0;$i<14;$i++) echo $nuc[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
927: //$s=fgets($fd,1000); //read text ***pot***
929: for ($i=0;$i<18;$i++) echo $pot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
931: //$s=fgets($fd,1000); //read text ***impot***
933: for ($i=0;$i<17;$i++) echo $impot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
963: $fd=fopenUserFile("crsect.dat","r");
964: if($fd == null) mylog("elastic-JAVA: no crsect.dat file;");
965: $s=fgets($fd,1000);	sscanf($s,"%d",$itmp);
967: $s=fgets($fd,1000);	sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
973: $s=fgets($fd,1000);
974: sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
982: $s=fgets($fd,1000);
983: sscanf($s,"%d",$itmp); printf("<param name=POLARIZ value=\"");
985: $s=fgets($fd,1000);
986: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
993: $fd=fopenUserFile("crsc_fit.dat","r");
995: $s=fgets($fd,1000);
998: $s=fgets($fd,1000);
999: sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
1006: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1010: $s=fgets($fd,1000);
1011: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
1018: // smatrix.dat, smtr_fit.dat
1020: $fd=fopenUserFile("smtr_fit.dat","r");
1025: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1028: $s=fgets($fd,1000);
1029: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1036: $fd=fopenUserFile("smatrix.dat","r");
1038: $s=fgets($fd,1000); sscanf($s,"%d",$itmp); printf("%d\">\n",$itmp);
1039: $s=fgets($fd,1000); sscanf($s,"%f %f %f",$tmp1,$tmp2,$tmp3);
1043: $s=fgets($fd,1000); sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1059: //metka_error: ;// suda prihodit esli est' file error.txt
1072: move_uploaded_file($_FILES['VARNAME']['tmp_name'],$path);
1096: move_uploaded_file($_FILES['NRVFILE']['tmp_name'],$path);
```

### webnrv/elastic_scattering/dialog_1.php

```text
2: include_once("webnrv_api.php");
12: if (isset($_GET["COMMAND"])) {
13: if ($_GET["COMMAND"]=="SAMPLE") {
33: if ($_GET["COMMAND"]=="INIT") {
57: if ($_GET["COMMAND"]=="SAVE") {
59: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
72: if ($_GET["COMMAND"]=="EXPNODATA") {
73: unlinkUserFile($expdata->EXPDATA_NAME);
86: if ($_GET["COMMAND"]=="EXPSAMPLE") {
95: if ($_GET["COMMAND"]=="DIALOG_SAVE") {
97: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
110: if ($_GET["COMMAND"]=="CALCULATE") {
113: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND"));
223: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
224: @unlink($w);
225: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
226: @unlink($w);
230: // Generate elastic2.txt
231: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
238: $fd=fopen($w,"w");
252: fwrite($fd,"//---------------Reaction-----------------\n"
278: ."cm # angle defining system (cm, lab)\n");
279: fwrite($fd,"//------- for Classical model ----------\n"
286: // Generate elastic.txt
287: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
288: $fd=fopen($w,"w");
290: fwrite($fd,"0\n*** nuc[14] ***\n");
291: for($i=0;$i<14;$i++) fwrite($fd,$nuc[$i]."\n");
293: fwrite($fd,"*** pot[18] ***\n");
294: for($i=0;$i<18;$i++) fwrite($fd,$pot[$i]."\n");
296: fwrite($fd,"*** impot[17] ***\n");
297: for($i=0;$i<17;$i++) fwrite($fd,$impot[$i]."\n");
299: fwrite($fd,"*** fitda[8] ***\n"
303: fwrite($fd,"*** fold[6] ***\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n");
305: fwrite($fd,"*** integration parameters ***\n"
345: $command=$CGIDIR."scattering".$SLASH."scelclas.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"];
346: echo "\n<!--"; system($command); echo $command."-->\n";
354: echo "<param name=CS_FILE value=\"clsect.txt\"> \n";
450: if ($_GET["PF_TYPE"]==4) $command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
451: else $command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
452: echo "\n<!--"; system($command); echo $command; echo "-->\n";
458: if ($fparam=fopenUserFile("fitpar0.txt","r")) {
459: $w=fgets($fparam,100); sscanf($w,"%d",$i);
460: $w=fgets($fparam,100); sscanf($w,"%d",$j);
463: $w=fgets($fparam,100);
464: sscanf($w,"%d %f",$k,$fit_par0[$j]);
467: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);
468: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
469: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
472: if ($fparam=fopenUserFile("fitpar1.txt","r")) {
473: $w=fgets($fparam,100); sscanf($w,"%d",$i);
474: $w=fgets($fparam,100); sscanf($w,"%d",$j);
477: $w=fgets($fparam,100);
478: sscanf($w,"%d %f",$k,$fit_par1[$j]);
482: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_1);
483: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_1);
484: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_1);
518: echo "function doCommand(s) {\n"
522: ."	window.opener.parent.footer.location.href=\"dialog.php?COMMAND=INIT\";\n"
542: //  PROVERKA NA SUSHESTVOVANIE FILE ERROR.TXT
543: if ($fparam=fopenUserFile("error.txt","r")) {
556: while(!feof($fparam)) echo fgets($fparam,200);
816: ."<input type=\"button\" value=\"Update OMP parameters\" name=\"SAVE_FIT\" onclick=\"doCommand('savefit');\" class=\"buttons\">"
826: // expdata.els
837: // elastic.txt
838: //$fd=fopenUserFile("elastic.txt","rb");
839: //$s=fgets($fd,1000); //read variant
840: //$s=fgets($fd,1000); //read text ***nuc***
842: for ($i=0;$i<14;$i++) echo $nuc[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
844: //$s=fgets($fd,1000); //read text ***pot***
846: for ($i=0;$i<18;$i++) echo $pot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
848: //$s=fgets($fd,1000); //read text ***impot***
850: for ($i=0;$i<17;$i++) echo $impot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
875: $fd=fopenUserFile("crsect.dat","r");
876: $s=fgets($fd,1000);	sscanf($s,"%d",$itmp);
878: $s=fgets($fd,1000);	sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
884: $s=fgets($fd,1000);
885: sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
893: $s=fgets($fd,1000);
894: sscanf($s,"%d",$itmp); printf("<param name=POLARIZ value=\"");
896: $s=fgets($fd,1000);
897: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
904: $fd=fopenUserFile("crsc_fit.dat","r");
906: $s=fgets($fd,1000);
909: $s=fgets($fd,1000);
910: sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
917: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
921: $s=fgets($fd,1000);
922: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
929: // smatrix.dat, smtr_fit.dat
931: $fd=fopenUserFile("smtr_fit.dat","r");
936: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
938: $s=fgets($fd,1000); sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
945: $fd=fopenUserFile("smatrix.dat","r");
947: $s=fgets($fd,1000); sscanf($s,"%d",$itmp); printf("%d\">\n",$itmp);
948: $s=fgets($fd,1000); sscanf($s,"%f %f %f",$tmp1,$tmp2,$tmp3);
952: $s=fgets($fd,1000); sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
963: //metka_error: ;// suda prihodit esli est' file error.txt
976: move_uploaded_file($_FILES['VARNAME']['tmp_name'],$path);
1000: move_uploaded_file($_FILES['NRVFILE']['tmp_name'],$path);
```

### webnrv/elastic_scattering/els-exp2.htm

```text
5: include_once("webnrv_api.php");
18: document.f2.DATA.value=
52: F2=document.f2.DATA.value;
93: <form method="GET" action="/cgi-bin/nrv/scattering/dialog.exe/expdata.els" name="f2"
97: <input type="HIDDEN" name="COMMAND" value="EXPSAVE">
```

### webnrv/elastic_scattering/els1.htm

```text
5: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/els2.htm

```text
3: include_once("webnrv_api.php");
204: "IMPOT_TYPE="+c.IMPOT_TYPE.selectedIndex+"&"+
234: function doCommand(s) {
238: if (s=="sample") parent.footer.location.href="dialog.php?COMMAND=SAMPLE";
241: parent.footer.location.href="dialog.php/variant.var?COMMAND=SAVE&"+pp; }
244: w="dialog.php?COMMAND=CALCULATE&"+pp+"&RANDOM_NUM="+Math.random();
261: parent.footer.location.href="dialog.php?COMMAND=DIALOG_SAVE&"+pp;
285: if (s=="expsample") parent.expdat.location.href="dialog.php?COMMAND=EXPSAMPLE";
287: parent.expdat.location.href="dialog.php?COMMAND=EXPNODATA";
358: c.IMPOT_TYPE.selectedIndex=d.IMPOT_TYPE;
458: i=c.IMPOT_TYPE.selectedIndex; check_imag_fit(i);
485: if  (c.PF_TYPE.selectedIndex!=4) { c.IMPOT_TYPE.selectedIndex=0; return; }
531: im=1*c.IMPOT_TYPE.selectedIndex;
699: p.writeln('<param name="IMPOT_TYPE" value="'+(c.IMPOT_TYPE.selectedIndex+1)+'">');
710: NIm = 0;     if(c.IMPOT_TYPE.selectedIndex == 3) NIm = doc.FOLD_NI;
785: if (res==false) { d.ED_FNAME="NODATA"; doCommand("expnodata"); clear_fit(); }
798: //an.writeln('<applet ALT="JAVA Applet" code="denikinpackage.ELS_MOD.class" id=ELS_MOD align="left" hspace="0" width="170" height="90" codebase="<?php getNRV("url"); ?>webnrv/elastic_scattering">');
811: //an.writeln('<applet ALT="JAVA Applet" code="denikinpackage.ELS_MOD.class" id=ELS_MOD align="left" hspace="0" width="170" height="90" codebase="<?php getNRV("url"); ?>webnrv/elastic_scattering">');
940: <input type="button" value="Sample" name="SAMPLE" onclick="doCommand('sample');" class="buttons">
941: <input type="button" value="Open" name="VAR_LOAD" onclick="doCommand('load');" class="buttons">
942: <input type="button" value="Save" name="SAVE" onclick="doCommand('save');" class="buttons">
1019: <input type="button" value="Prepare" name="PREPARE" onclick="doCommand('prepare')" class="buttons">
1020: <input type="button" value="No data" name="NODATA" onclick="doCommand('expnodata');clear_fit()" class="buttons"></td>
1026: <input type="button" value="Global OMP" name="SYSTEMATICS" onclick="doCommand('OMP');" class="buttons">
1105: <p align="right"><input type="button" value="Folding params" onclick="doCommand('FOLDING');" name="PF_FOLDING" class="buttons">
1253: onclick="doCommand('calculate');" class="bigbuttons">
1342: parent.footer.location.href="dialog.php?COMMAND=INIT";
```

### webnrv/elastic_scattering/ElScattExpDataPlot.html

```text
7: <APPLET CODE=OMclasses.ElScattExpDataPlot.class ARCHIVE=elcrexp.jar WIDTH=500 HEIGHT=400>
28: <param name=LOAD_CGI value="/cgi-bin/tools/denikin/save/save.exe">
```

### webnrv/elastic_scattering/expdata.php

```text
85: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
95: $q="Location: expdata_download.php/".$Z_PROJ.$A_PROJ."+".$Z_TARG.$A_TARG.".els";
115: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
168: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.els";
169: if (move_uploaded_file($_FILES['NRVFILE']['tmp_name'],$path)) {
195: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.imp";
196: if (move_uploaded_file($_FILES['IMPFILE']['tmp_name'],$path))
207: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
230: unlink($path);
251: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
280: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
```

### webnrv/elastic_scattering/folding.htm

```text
3: include_once("webnrv_api.php");
339: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/folding.php

```text
9: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/folding_pot.php

```text
3: include_once("webnrv_api.php");
598: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/folding_set.php

```text
2: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/getDensity.php

```text
2: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/index.html

```text
5: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/menu_expdata.js

```text
18: $.post("../save/save.php",{ body: str,filename:"cross_section.png",code:"base64"})
26: $.post("../save/save.php",{ body: str,filename:"cross_section.png",code:"base64"})
34: $.post("../save/save.php",{ body: str,filename:"cross_section.txt"})
35: .done(function(data){ window.open("../save/load.php/cross_section.txt?filename=cross_section.txt&extension=bbb","ourPicture"); });
```

### webnrv/elastic_scattering/OMP-Systematics/cook81-Contents.html

```text
3: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering/OMP-Systematics/cook81-OMPDef.html

```text
198: </i>included to facilitate the compari ­son of volume and surface absorption
241: 9.5pt;color:black;mso-ansi-language:EN-US'>All the analyses included in this
```

### webnrv/elastic_scattering/OMP-Systematics/cook81-TableExpl.html

```text
267: to be included in the main tables. </span></p>
```

### webnrv/elastic_scattering/OMP-Systematics/cook81-title.html

```text
3: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering/OMP-Systematics/cook82.html

```text
102: have been included in order to determine the extent of the validity of the
113: &lt; </i>60 and <i>E</i> &lt; 100 MeV. The data includes the fixed energy
234: extra parameter was only included if it produced a reduction in
324: Coulomb-correction terms were included. Similarly no improvement was found by
337: exist. When such a term was included in the real potential the depth became<br>
```

### webnrv/elastic_scattering/OMP-Systematics/perey-Abstract.html

```text
121: including heavy ions. Only parameters published in period 1969-1972 are included.</span><span lang=EN-US
```

### webnrv/elastic_scattering/OMP-Systematics/perey-Contents.html

```text
2: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering/OMP-Systematics/perey-title.html

```text
3: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering/omp.php

```text
13: include_once("webnrv_api.php");
187: c.IMPOT_TYPE.value=2;
225: c.IMPOT_TYPE.value = 2;
258: c.IMPOT_TYPE.value = 2;
297: c.IMPOT_TYPE.value = 2;
346: c.IMPOT_TYPE.value=2;
382: c.IMPOT_TYPE.value = 2;
415: c.IMPOT_TYPE.value = 2;
440: c.IMPOT_TYPE.value=2;
475: c.IMPOT_TYPE.value = 2;
507: c.IMPOT_TYPE.value = 2;
541: c.IMPOT_TYPE.value = 0;
571: c.IMPOT_TYPE.value = 0;
594: c.IMPOT_TYPE.value=2;
633: c.IMPOT_TYPE.value = 0;
664: c.IMPOT_TYPE.value = 0;
695: c.IMPOT_TYPE.value = 0;
737: c.IMPOT_TYPE.value = 2;
784: c.IMPOT_TYPE.value = 0;
816: c.IMPOT_TYPE.value = 2;
840: c.IMPOT_TYPE.value=0;
875: c.IMPOT_TYPE.value=2;
893: function pdfopen()
1015: <td colspan=12> <input type="button" value="  Open PDF file  " name="HELP" onclick="pdfopen();" class="buttons"></td></tr>
```

### webnrv/elastic_scattering/omp_fit.php

```text
4: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/omp_set.php

```text
2: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering/popup_expdata.htm

```text
159: if(!FirstCSMenuActivation) $.contextMenu.setInputValues(opt, this.data());
165: $.contextMenu.getInputValues(opt, this.data());
```

### webnrv/elastic_scattering/reactions.php

```text
31: include("popup_expdata.htm");
207: ."<APPLET CODE=OMclasses.ElScattExpDataPlot.class ARCHIVE=elcrexp.jar WIDTH=500 HEIGHT=400>\n"
270: ."_E".$E_SYS."=".$ENERGY.".els?RELCODE=".$RELCODE."\";location.href=q'>"
```

### webnrv/elastic_scattering/reactions_analysis.php

```text
46: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.els";
48: $fd=fopen($path,"w");
55: fwrite($fd,$buf);
73: fwrite($fd,$buf);
82: $fd=fopen($path,"r");
83: while (fscanf($fd,"%s %s",$p1,$p2)) $PARAM[$p1]=$p2;
173: $fd=fopen($path,"w");
177: fwrite($fd,$buf);
```

### webnrv/elastic_scattering/reactions_compare.php

```text
47: $RELCODE=$_GET["RELCODE"]; 	sscanf($RELCODE,"%i",$RELCODE1);
141: "<APPLET CODE=OMclasses.ElScattExpDataPlot.class ARCHIVE=elcrexp.jar WIDTH=600 HEIGHT=500>"
189: ."<param name=LOAD_CGI value='/cgi-bin/tools/denikin/save/save.exe'>\n"
```

### webnrv/elastic_scattering/reactions_download.php

```text
21: sscanf($_GET["RELCODE"],"%i",$RELCODE);
```

### webnrv/elastic_scattering/useomp.php

```text
4: include_once("webnrv_api.php");
92: include_once("..".$SLASH."transfer".$SLASH."transfer_class.php");
153: include_once("..".$SLASH."transfer".$SLASH."transfer_class.php");
```

### webnrv/elastic_scattering_JS/cs_total_Edependance.html

```text
5: include_once("webnrv_api.php");
77: $(function() {<?php include("popup_stotal.htm");?>});
103: $.post("../save/save.php",{ body: str,filename:"stotal.png",code:"base64"})
111: $.post("../save/save.php",{ body: str,filename:"stotal.png",code:"base64"})
128: $.post("../save/save.php",{ body: str,filename:"stotal.txt"})
129: .done(function(data){ window.open("../save/load.php/stotal.txt?filename=stotal.txt&extension=bbb","ourPicture"); });
256: // prepare running command
260: $(function(){ $('#calculation_area').load(html_call); });
```

### webnrv/elastic_scattering_JS/dialog.php

```text
2: include_once("webnrv_api.php");
16: if (isset($_GET["COMMAND"])) {
17: if ($_GET["COMMAND"]=="SAMPLE") {
37: if ($_GET["COMMAND"]=="INIT") {
61: if ($_GET["COMMAND"]=="SAVE") {
66: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
79: if ($_GET["COMMAND"]=="EXPNODATA") {
80: unlinkUserFile($expdata->EXPDATA_NAME);
93: if ($_GET["COMMAND"]=="EXPSAMPLE") {
102: if ($_GET["COMMAND"]=="DIALOG_SAVE") {
105: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
118: if ($_GET["COMMAND"]=="CALCULATE") {
121: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND"));
231: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
232: @unlink($w);
233: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
234: @unlink($w);
238: // Generate elastic2.txt
239: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
246: $fd=fopen($w,"w");
266: fwrite($fd,"//---------------Reaction-----------------\n"
292: ."cm # angle defining system (cm, lab)\n");
293: fwrite($fd,"//------- for Classical model ----------\n"
300: // Generate elastic.txt
301: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
302: $fd=fopen($w,"w");
304: fwrite($fd,"0\n***nuc[14]***\n");
305: for($i=0;$i<14;$i++) fwrite($fd,$nuc[$i]."\n");
307: fwrite($fd,"***pot[18]***\n");
308: for($i=0;$i<18;$i++) fwrite($fd,$pot[$i]."\n");
310: fwrite($fd,"***impot[17]***\n");
311: for($i=0;$i<17;$i++) fwrite($fd,$impot[$i]."\n");
313: fwrite($fd,"***fitda[8]***\n"
317: fwrite($fd,"***fold[6]***\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n");
319: fwrite($fd,"***integration-parameters***\n"
360: $command=$CGIDIR."scattering".$SLASH."scelclas.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"];
361: echo "\n<!--"; system($command); echo $command."-->\n";
369: echo "<param name=CS_FILE value=\"clsect.txt\"> \n";
472: include_once("webnrv_api.php");
479: if ($_GET["PF_TYPE"]==4) $command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
480: else $command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
481: system($command);
490: if ($fparam=fopenUserFile("fitpar0.txt","r")) {
491: $w=fgets($fparam,100); sscanf($w,"%d",$i);
492: $w=fgets($fparam,100); sscanf($w,"%d",$j);
495: $w=fgets($fparam,100);
496: sscanf($w,"%d %f",$k,$fit_par0[$j]);
499: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);
500: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
501: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
502: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT0);
505: if ($fparam=fopenUserFile("fitpar1.txt","r")) {
506: $w=fgets($fparam,100); sscanf($w,"%d",$i);
507: $w=fgets($fparam,100); sscanf($w,"%d",$j);
510: $w=fgets($fparam,100);
511: sscanf($w,"%d %f",$k,$fit_par1[$j]);
515: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_1);
516: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_1);
517: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_1);
518: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT1);
558: include("popup_result.htm");
597: echo "function doCommand(s) {\n"
601: ."	  window.opener.parent.footer.location.href=\"dialog.php?COMMAND=INIT\";\n"
615: //  PROVERKA NA SUSHESTVOVANIE FILE ERROR.TXT
616: if ($fparam=fopenUserFile("error.txt","r"))
633: while(!feof($fparam)) echo fgets($fparam,200);
970: ."<input type=\"button\" value=\"Update OMP parameters\" name=\"SAVE_FIT\" onclick=\"doCommand('savefit');\" class=\"button\">"
993: // expdata.els
1011: $fd = fopenUserFile("crsect.dat","r");
1014: mylog("elastic-JS: no crsect.dat file");
1018: $s=fgets($fd,1000);	sscanf($s,"%d",$itmp);
1024: $s=fgets($fd,1000);
1025: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1038: $fd=fopenUserFile("crsc_fit.dat","r");
1041: $s=fgets($fd,1000);
1044: $s=fgets($fd,1000);
1045: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1054: // smatrix.dat, smtr_fit.dat
1062: $fd=fopenUserFile("smtr_fit.dat","r");
1065: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1068: $s=fgets($fd,1000);
1069: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1082: $fd=fopenUserFile("smatrix.dat","r");
1083: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1088: $s = fgets($fd,1000);
1089: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1455: move_uploaded_file($_FILES['VARNAME']['tmp_name'],$path);
1479: move_uploaded_file($_FILES['NRVFILE']['tmp_name'],$path);
```

### webnrv/elastic_scattering_JS/dialog_1.php

```text
2: include_once("webnrv_api.php");
12: if (isset($_GET["COMMAND"])) {
13: if ($_GET["COMMAND"]=="SAMPLE") {
33: if ($_GET["COMMAND"]=="INIT") {
57: if ($_GET["COMMAND"]=="SAVE") {
59: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
72: if ($_GET["COMMAND"]=="EXPNODATA") {
73: unlinkUserFile($expdata->EXPDATA_NAME);
86: if ($_GET["COMMAND"]=="EXPSAMPLE") {
95: if ($_GET["COMMAND"]=="DIALOG_SAVE") {
97: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
110: if ($_GET["COMMAND"]=="CALCULATE") {
113: if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND"));
223: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
224: @unlink($w);
225: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
226: @unlink($w);
230: // Generate elastic2.txt
231: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
238: $fd=fopen($w,"w");
252: fwrite($fd,"//---------------Reaction-----------------\n"
278: ."cm # angle defining system (cm, lab)\n");
279: fwrite($fd,"//------- for Classical model ----------\n"
286: // Generate elastic.txt
287: $w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
288: $fd=fopen($w,"w");
290: fwrite($fd,"0\n*** nuc[14] ***\n");
291: for($i=0;$i<14;$i++) fwrite($fd,$nuc[$i]."\n");
293: fwrite($fd,"*** pot[18] ***\n");
294: for($i=0;$i<18;$i++) fwrite($fd,$pot[$i]."\n");
296: fwrite($fd,"*** impot[17] ***\n");
297: for($i=0;$i<17;$i++) fwrite($fd,$impot[$i]."\n");
299: fwrite($fd,"*** fitda[8] ***\n"
303: fwrite($fd,"*** fold[6] ***\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n");
305: fwrite($fd,"*** integration parameters ***\n"
345: $command=$CGIDIR."scattering".$SLASH."scelclas.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"];
346: echo "\n<!--"; system($command); echo $command."-->\n";
354: echo "<param name=CS_FILE value=\"clsect.txt\"> \n";
450: if ($_GET["PF_TYPE"]==4) $command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
451: else $command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
452: echo "\n<!--"; system($command); echo $command; echo "-->\n";
458: if ($fparam=fopenUserFile("fitpar0.txt","r")) {
459: $w=fgets($fparam,100); sscanf($w,"%d",$i);
460: $w=fgets($fparam,100); sscanf($w,"%d",$j);
463: $w=fgets($fparam,100);
464: sscanf($w,"%d %f",$k,$fit_par0[$j]);
467: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);
468: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
469: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
472: if ($fparam=fopenUserFile("fitpar1.txt","r")) {
473: $w=fgets($fparam,100); sscanf($w,"%d",$i);
474: $w=fgets($fparam,100); sscanf($w,"%d",$j);
477: $w=fgets($fparam,100);
478: sscanf($w,"%d %f",$k,$fit_par1[$j]);
482: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_1);
483: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_1);
484: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_1);
518: echo "function doCommand(s) {\n"
522: ."	window.opener.parent.footer.location.href=\"dialog.php?COMMAND=INIT\";\n"
542: //  PROVERKA NA SUSHESTVOVANIE FILE ERROR.TXT
543: if ($fparam=fopenUserFile("error.txt","r")) {
556: while(!feof($fparam)) echo fgets($fparam,200);
816: ."<input type=\"button\" value=\"Update OMP parameters\" name=\"SAVE_FIT\" onclick=\"doCommand('savefit');\" class=\"buttons\">"
826: // expdata.els
837: // elastic.txt
838: //$fd=fopenUserFile("elastic.txt","rb");
839: //$s=fgets($fd,1000); //read variant
840: //$s=fgets($fd,1000); //read text ***nuc***
842: for ($i=0;$i<14;$i++) echo $nuc[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
844: //$s=fgets($fd,1000); //read text ***pot***
846: for ($i=0;$i<18;$i++) echo $pot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
848: //$s=fgets($fd,1000); //read text ***impot***
850: for ($i=0;$i<17;$i++) echo $impot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
875: $fd=fopenUserFile("crsect.dat","r");
876: $s=fgets($fd,1000);	sscanf($s,"%d",$itmp);
878: $s=fgets($fd,1000);	sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
884: $s=fgets($fd,1000);
885: sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
893: $s=fgets($fd,1000);
894: sscanf($s,"%d",$itmp); printf("<param name=POLARIZ value=\"");
896: $s=fgets($fd,1000);
897: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
904: $fd=fopenUserFile("crsc_fit.dat","r");
906: $s=fgets($fd,1000);
909: $s=fgets($fd,1000);
910: sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
917: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
921: $s=fgets($fd,1000);
922: sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
929: // smatrix.dat, smtr_fit.dat
931: $fd=fopenUserFile("smtr_fit.dat","r");
936: $s=fgets($fd,1000); sscanf($s,"%d",$itmp);
938: $s=fgets($fd,1000); sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
945: $fd=fopenUserFile("smatrix.dat","r");
947: $s=fgets($fd,1000); sscanf($s,"%d",$itmp); printf("%d\">\n",$itmp);
948: $s=fgets($fd,1000); sscanf($s,"%f %f %f",$tmp1,$tmp2,$tmp3);
952: $s=fgets($fd,1000); sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
963: //metka_error: ;// suda prihodit esli est' file error.txt
976: move_uploaded_file($_FILES['VARNAME']['tmp_name'],$path);
1000: move_uploaded_file($_FILES['NRVFILE']['tmp_name'],$path);
```

### webnrv/elastic_scattering_JS/els-exp2.htm

```text
13: document.f2.DATA.value=
47: F2=document.f2.DATA.value;
88: <form method="GET" action="/cgi-bin/nrv/scattering/dialog.exe/expdata.els" name="f2"
92: <input type="HIDDEN" name="COMMAND" value="EXPSAVE">
```

### webnrv/elastic_scattering_JS/els2.htm

```text
3: include_once("webnrv_api.php");
153: "IMPOT_TYPE="+c.IMPOT_TYPE.selectedIndex+"&"+
183: function doCommand(s) {
187: if (s=="sample") parent.footer.location.href="dialog.php?COMMAND=SAMPLE";
190: parent.footer.location.href="dialog.php/variant.var?COMMAND=SAVE&"+pp; }
193: w="dialog.php?COMMAND=CALCULATE&"+pp+"&RANDOM_NUM="+Math.random();
210: parent.footer.location.href="dialog.php?COMMAND=DIALOG_SAVE&"+pp;
234: if (s=="expsample") parent.expdat.location.href="dialog.php?COMMAND=EXPSAMPLE";
236: parent.expdat.location.href="dialog.php?COMMAND=EXPNODATA";
308: c.IMPOT_TYPE.selectedIndex=d.IMPOT_TYPE;
420: i=c.IMPOT_TYPE.selectedIndex; check_imag_fit(i);
447: if  (c.PF_TYPE.selectedIndex!=4) { c.IMPOT_TYPE.selectedIndex=0; return; }
493: im=1*c.IMPOT_TYPE.selectedIndex;
620: type_im = c.IMPOT_TYPE.selectedIndex+1;
850: if (res==false) { d.ED_FNAME="NODATA"; doCommand("expnodata"); clear_fit(); }
1007: <input type="button" value="Sample" name="SAMPLE" onclick="doCommand('sample');" class="buttons">
1008: <input type="button" value="Open" name="VAR_LOAD" onclick="doCommand('load');" class="buttons">
1009: <input type="button" value="Save" name="SAVE" onclick="doCommand('save');" class="buttons">
1089: <input type="button" value="Prepare" name="PREPARE" onclick="doCommand('prepare')" class="buttons">
1090: <input type="button" value="No data" name="NODATA" onclick="doCommand('expnodata');clear_fit()" class="buttons"></td>
1096: <input type="button" value="Global OMP" name="SYSTEMATICS" onclick="doCommand('OMP');" class="buttons">
1175: <p align="right"><input type="button" value="Folding params" onclick="doCommand('FOLDING');" name="PF_FOLDING" class="buttons">
1323: onclick="doCommand('calculate');" class="bigbuttons">
1431: parent.footer.location.href="dialog.php?COMMAND=INIT";
```

### webnrv/elastic_scattering_JS/ElScattExpDataPlot.html

```text
7: <APPLET CODE=OMclasses.ElScattExpDataPlot.class ARCHIVE=elcrexp.jar WIDTH=500 HEIGHT=400>
28: <param name=LOAD_CGI value="/cgi-bin/tools/denikin/save/save.exe">
```

### webnrv/elastic_scattering_JS/expdata.php

```text
90: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
100: $q="Location: expdata_download.php/".$Z_PROJ.$A_PROJ."+".$Z_TARG.$A_TARG.".els";
120: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
174: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.els";
175: if (move_uploaded_file($_FILES['NRVFILE']['tmp_name'],$path)) {
201: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.imp";
202: if (move_uploaded_file($_FILES['IMPFILE']['tmp_name'],$path))
211: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
234: unlink($path);
249: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
278: sscanf($dd[$i],"%f %f %f",$a1,$a2,$a3);
```

### webnrv/elastic_scattering_JS/folding.htm

```text
3: include_once("webnrv_api.php");
339: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/folding.php

```text
9: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/folding_pot.php

```text
3: include_once("webnrv_api.php");
644: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/folding_set.php

```text
2: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/get3DProgress.html

```text
2: include_once("webnrv_api.php");
5: if ($fparam=fopenUserFile("progress.dat","r"))
7: $w = fgets($fparam,100);
8: sscanf($w,"%d",$progress);
```

### webnrv/elastic_scattering_JS/getDensity.php

```text
2: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/index.html

```text
5: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/menu_result.js

```text
26: $.post("../save/save.php",{ body: str,filename:"cross_section.png",code:"base64"})
34: $.post("../save/save.php",{ body: str,filename:"cross_section.png",code:"base64"})
73: $.post("../save/save.php",{ body: str,filename:"cross_section.txt"})
74: .done(function(data){ window.open("../save/load.php/cross_section.txt?filename=cross_section.txt&extension=bbb","ourPicture"); });
212: $.post("../save/save.php",{ body: str,filename:"s-matrix.png",code:"base64"})
220: $.post("../save/save.php",{ body: str,filename:"s-matrix.png",code:"base64"})
255: $.post("../save/save.php",{ body: str,filename:"s-matrix.txt"})
256: .done(function(data){ window.open("../save/load.php/s-matrix.txt?filename=s-matrix.txt&extension=bbb","ourPicture"); });
474: $.post("../save/save.php",{ body: str,filename:"optic-pot.png",code:"base64"})
482: $.post("../save/save.php",{ body: str,filename:"optic-pot.png",code:"base64"})
488: $.post("../save/save.php",{ body: str,filename:"optic-pot.txt"})
489: .done(function(data){ window.open("../save/load.php/optic-pot.txt?filename=optic-pot.txt&extension=bbb","ourPicture"); });
651: $.post("../save/save.php",{ body: str,filename:"polarization.png",code:"base64"})
659: $.post("../save/save.php",{ body: str,filename:"polarization.png",code:"base64"})
675: $.post("../save/save.php",{ body: str,filename:"polarization.txt"})
676: .done(function(data){ window.open("../save/load.php/polarization.txt?filename=polarization.txt&extension=bbb","ourPicture"); });
```

### webnrv/elastic_scattering_JS/nucname.js

```text
6: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/OMP-Systematics/cook81-Contents.html

```text
3: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering_JS/OMP-Systematics/cook81-OMPDef.html

```text
204: </i>included to facilitate the compari­son of volume and surface absorption
247: 9.5pt;color:black;mso-ansi-language:EN-US'>All the analyses included in this
```

### webnrv/elastic_scattering_JS/OMP-Systematics/cook81-TableExpl.html

```text
267: to be included in the main tables. </span></p>
```

### webnrv/elastic_scattering_JS/OMP-Systematics/cook81-title.html

```text
3: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering_JS/OMP-Systematics/cook82.html

```text
102: have been included in order to determine the extent of the validity of the
113: &lt; </i>60 and <i>E</i> &lt; 100 MeV. The data includes the fixed energy
234: extra parameter was only included if it produced a reduction in
324: Coulomb-correction terms were included. Similarly no improvement was found by
337: exist. When such a term was included in the real potential the depth became<br>
```

### webnrv/elastic_scattering_JS/OMP-Systematics/perey-Abstract.html

```text
121: including heavy ions. Only parameters published in period 1969-1972 are included.</span><span lang=EN-US
```

### webnrv/elastic_scattering_JS/OMP-Systematics/perey-Contents.html

```text
2: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering_JS/OMP-Systematics/perey-title.html

```text
3: <?php include_once("webnrv_api.php");  init(); ?>
```

### webnrv/elastic_scattering_JS/omp.php

```text
14: include_once("webnrv_api.php");
188: c.IMPOT_TYPE.value=2;
226: c.IMPOT_TYPE.value = 2;
259: c.IMPOT_TYPE.value = 2;
298: c.IMPOT_TYPE.value = 2;
347: c.IMPOT_TYPE.value=2;
383: c.IMPOT_TYPE.value = 2;
416: c.IMPOT_TYPE.value = 2;
441: c.IMPOT_TYPE.value=2;
476: c.IMPOT_TYPE.value = 2;
508: c.IMPOT_TYPE.value = 2;
542: c.IMPOT_TYPE.value = 0;
572: c.IMPOT_TYPE.value = 0;
595: c.IMPOT_TYPE.value=2;
634: c.IMPOT_TYPE.value = 0;
665: c.IMPOT_TYPE.value = 0;
696: c.IMPOT_TYPE.value = 0;
738: c.IMPOT_TYPE.value = 2;
785: c.IMPOT_TYPE.value = 0;
817: c.IMPOT_TYPE.value = 2;
841: c.IMPOT_TYPE.value=0;
876: c.IMPOT_TYPE.value=2;
894: function pdfopen()
1016: <td colspan=12> <input type="button" value="  Open PDF file  " name="HELP" onclick="pdfopen();" class="buttons"></td></tr>
```

### webnrv/elastic_scattering_JS/omp_fit.php

```text
4: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/omp_set.php

```text
2: include_once("webnrv_api.php");
```

### webnrv/elastic_scattering_JS/popup_partial.htm

```text
89: if(!FirstPartialMenuActivation) $.contextMenu.setInputValues(opt, this.data());
94: $.contextMenu.getInputValues(opt, this.data());
```

### webnrv/elastic_scattering_JS/popup_result.htm

```text
224: if(!FirstCSMenuActivation) $.contextMenu.setInputValues(opt, this.data());
230: $.contextMenu.getInputValues(opt, this.data());
476: if(!FirstSMMenuActivation) $.contextMenu.setInputValues(opt, this.data());
482: $.contextMenu.getInputValues(opt, this.data());
506: $('.context-menu-smatrix').data("sm_log_scale", Menu_SM.logScale);
646: if(!FirstOMPMenuActivation) $.contextMenu.setInputValues(opt, this.data());
651: $.contextMenu.getInputValues(opt, this.data());
745: if(!FirstPolarizMenuActivation) $.contextMenu.setInputValues(opt, this.data());
750: $.contextMenu.getInputValues(opt, this.data());
```

### webnrv/elastic_scattering_JS/popup_stotal.htm

```text
104: if(!FirstTotMenuActivation) $.contextMenu.setInputValues(opt, this.data());
110: $.contextMenu.getInputValues(opt, this.data());
```

### webnrv/elastic_scattering_JS/reactions.php

```text
169: echo "<APPLET CODE=OMclasses.ElScattExpDataPlot.class ARCHIVE=elcrexp.jar WIDTH=500 HEIGHT=400>"
223: ."_E".$E_SYS."=".$ENERGY.".els?RELCODE="
```

### webnrv/elastic_scattering_JS/reactions_analysis.php

```text
45: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.els";
47: $fd=fopen($path,"w");
54: fwrite($fd,$buf);
72: fwrite($fd,$buf);
81: $fd=fopen($path,"r");
82: while (fscanf($fd,"%s %s",$p1,$p2)) $PARAM[$p1]=$p2;
168: $fd=fopen($path,"w");
172: fwrite($fd,$buf);
```

### webnrv/elastic_scattering_JS/reactions_compare.php

```text
47: $RELCODE=$_GET["RELCODE"]; 	sscanf($RELCODE,"%i",$RELCODE1);
141: "<APPLET CODE=OMclasses.ElScattExpDataPlot.class ARCHIVE=elcrexp.jar WIDTH=600 HEIGHT=500>"
189: ."<param name=LOAD_CGI value='/cgi-bin/tools/denikin/save/save.exe'>\n"
```

### webnrv/elastic_scattering_JS/reactions_download.php

```text
21: sscanf($_GET["RELCODE"],"%i",$RELCODE);
```

### webnrv/elastic_scattering_JS/read3DWF.html

```text
2: include_once("webnrv_api.php");
9: $fd=fopenUserFile("3d_wf.dat","r");
12: $s=fgets($fd,1000); $description = substr($s,0,-2);
13: $s=fgets($fd,1000); sscanf($s,"%d",$Nz);
14: $s=fgets($fd,1000); sscanf($s,"%d",$Nx);
21: $s=fgets($fd,1000);
22: sscanf($s,"%f %f %e",$z_val, $x_val, $wf_val);
```

### webnrv/elastic_scattering_JS/run_OM.html

```text
1: <?php include_once("webnrv_api.php"); init(); ?>
13: unlinkUserFile("fitpar0.txt");
17: $command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
21: $command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
22: // Read elastic.txt
23: $path = $CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
24: $file = @fopen($path,"r");
27: while (($buf = fgets($file,200)) != false)
29: sscanf($buf,"%s",$params[$il++]); //echo "console.log(\"".$params[$il-1]."\");\n";
33: $file=@fopen($path,"w");
36: if($il == 10) fwrite($file,$_GET["elab"]."\n");
37: else if($il == 11) fwrite($file,$_GET["ecm"]."\n");
38: else if($il == 78) fwrite($file,$_GET["lmax"]."\n");
39: else fwrite($file,$params[$il]."\n");
46: exec($command, $output); //system($command);
49: if ($fparam=fopenUserFile("fitpar0.txt","r"))
51: $w=fgets($fparam,100); sscanf($w,"%d",$i);
52: $w=fgets($fparam,100); sscanf($w,"%d",$j);
55: $w=fgets($fparam,100);
56: sscanf($w,"%d %f",$k,$fit_par0[$j]);
59: $w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);
60: $w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
61: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
62: $w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT0);
```

### webnrv/elastic_scattering_JS/show_3d_wf.html

```text
5: include_once("webnrv_api.php"); init();
57: if ($fparam=fopenUserFile("progress.dat","r"))
59: $w = fgets($fparam,100);
60: sscanf($w,"%d",$progress);
79: "ID="+<?php echo $_COOKIE["ID"] ?>+"&program=scattering/3dwf.exe";
81: $(function(){ $('#calculation_area').load(html_call); });
89: $(function(){ $('#calculation_result').load(html_call); });
104: $(function(){ $('#calculation_result').load(html_call); });
173: $.post("../save/save.php",{ body: str,filename:"3d_wf.txt"})
174: .done(function(data){ window.open("../save/load.php/3d_wf.txt?filename=3d_wf.txt&extension=bbb","ourPicture"); });
```

### webnrv/elastic_scattering_JS/show_partial.html

```text
5: include_once("webnrv_api.php");
44: $(function() {<?php include("popup_partial.htm");?>});
54: $.post("../save/save.php",{ body: str,filename:"partial.png",code:"base64"})
62: $.post("../save/save.php",{ body: str,filename:"partial.png",code:"base64"})
90: $.post("../save/save.php",{ body: str,filename:"partial.txt"})
91: .done(function(data){ window.open("../save/load.php/partial.txt?filename=partial.txt&extension=bbb","ourPicture"); });
229: $fname = "partial".$il.".dat";
230: $fd=fopenUserFile($fname,"r");
233: $s = fgets($fd,1000); sscanf($s, "%d", $n);
237: $s = fgets($fd,1000); sscanf($s, "%f %e %e", $r, $re, $im);
```

### webnrv/elastic_scattering_JS/useomp.php

```text
4: include_once("webnrv_api.php");
92: include_once("..".$SLASH."transfer".$SLASH."transfer_class.php");
153: include_once("..".$SLASH."transfer".$SLASH."transfer_class.php");
```

## Приложение B. Исходные фрагменты контрактов с номерами строк

Это цитаты локальных файлов, не предлагаемый новый код.

### webnrv/elastic_scattering/dialog.php

Строки 1–325:

```text
1: <?php
2: include_once("webnrv_api.php");
3: init();
4: 
5: $separator="----------";
6: $CGI_PATH="d:\\inetpub\\scripts\\nrv\\scattering\\";
7: $USR_PATH="d:\\inetpub\\scripts\\nrv\\users\\";
8: 
9: $elastic=new ELASTIC_VARIANT();
10: $expdata=new ELASTIC_EXPDATA();
11: 
12: if (isset($_GET["COMMAND"])) {
13: 		if ($_GET["COMMAND"]=="SAMPLE") {
14: 			checkWorkDir();
15: 			$elastic->sample();
16: 			$expdata->sample();
17: 			header("Content-type: text/html");
18: 			header("Pragma: no-cache");
19: 			header("Expires: Thu Jan  1 00:00:00 1970");
20: 			$elastic->load();
21: 			echo "<html><head>\n"
22: 				."<meta http-equiv=\"Pragma\" content=\"no-cache\">\n"
23: 				."</head><body><script language=\"JavaScript\">\n"
24: 				."cc=parent.main.document;\n";
25: 			foreach ($elastic->DATA as $a => $b) {
26: 				if ($b=="NODATA") $b="'NODATA'";
27: 				echo "cc.".$a."=".$b."\n";
28: 			}
29: 			echo "parent.main.setValues(0);\n"
30: 				."parent.expdat.location.href='expdata_show.php';\n"
31: 				."</script></body></html>";
32: 		}
33: 		if ($_GET["COMMAND"]=="INIT") {			
34: 			$res=checkUserFile($elastic->VARIANT_NAME);
35: 			if ($res==-2) createWorkDir(); 
36: 			if ($res<0) 
37: 			{
38: 				$elastic->sample();
39: 				$expdata->sample();
40: 			}
41: 			$elastic->load();
42: 			header("Content-type: text/html");
43: 			header("Pragma: no-cache");
44: 			header("Expires: Thu Jan  1 00:00:00 1970");
45: 			echo "<html><head>\n"
46: 				."<meta http-equiv=\"Pragma\" content=\"no-cache\">\n"
47: 				."</head><body><script language=\"JavaScript\">\n"
48: 				."cc=parent.main.document;\n";			
49: 			foreach ($elastic->DATA as $a => $b) {
50: 				if ($b=="NODATA") $b="'NODATA'";
51: 				echo "cc.".$a."=".$b."\n";
52: 			}
53: 			echo "parent.main.setValues(0);\n"
54: 				."parent.expdat.location.href='expdata_show.php';\n"
55: 				."</script></body></html>";
56: 		}
57: 		if ($_GET["COMMAND"]=="SAVE") {
58: 			// load parameters from var file in user directory (Denikin, 12/08/2016)
59: 			$elastic->load();
60: 			// update parameters in elastic by the params from dialog (Denikin, 12/08/2016)
61: 			foreach ($_GET as $a => $b) {
62: 				if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
63: 			}
64: 			// v sohranennom faile s parametrami uberem imya faila s exp. dannymi (Denikin, Oct.2008)			
65: 			$a = "ED_FNAME";
66: 			$elastic->DATA[$a] = "NODATA";
67: 			
68: 			$elastic->save();
69: 			// Send file to client
70: 			header("Content-type: image/els");
71: 			header("Pragma: no-cache");
72: 			header("Expires: Thu Jan  1 00:00:00 1970");
73: 			foreach ($elastic->DATA as $a => $b) echo $a." ".$b."\n";
74: 		}
75: 	if ($_GET["COMMAND"]=="EXPNODATA") {
76: 			unlinkUserFile($expdata->EXPDATA_NAME);
77: 			header("Content-type: text/html");
78: 			header("Pragma: no-cache");
79: 			header("Expires: Thu Jan  1 00:00:00 1970");
80: 			echo "<html><head>"
81: 				."<meta http-equiv=\"Pragma\" content=\"no-cache\">\n"
82: 				."</head><body>\n"
83: 				."<script language=\"JavaScript\">\n"
84: 				."cc=parent.main.document;\n"
85: 				."cc.ED_FNAME='NODATA';\n"
86: 				."parent.expdat.location.href='/nrv/webnrv/elastic_scattering/expdata_show.php';\n"
87: 				."</script></body></html>";
88: 	}
89: 	if ($_GET["COMMAND"]=="EXPSAMPLE") {
90: 		$res=checkUserFile($elastic->VARIANT_NAME);
91: 		if ($res==-2) createWorkDir();
92: 		if ($res<0) $elastic->sample();//copySampleFile($elastic->VARIANT_NAME);
93: 		$expdata->sample();//copySampleFile($expdata->EXPDATA_NAME);
94: 		header("Location: /nrv/webnrv/elastic_scattering/expdata_show.php");
95: 		header("Pragma: no-cache");
96: 		header("Expires: Thu Jan  1 00:00:00 1970");
97: 	}
98: 	if ($_GET["COMMAND"]=="DIALOG_SAVE") {
99: 			$elastic->load();
100: 			foreach ($_GET as $a => $b) {
101: 				if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); else $elastic->DATA[$a]=$b;
102: 			}
103: 			$elastic->save();
104: 			// Send file to client
105: 			header("Content-type: image/els");
106: 			header("Pragma: no-cache");
107: 			header("Expires: Thu Jan  1 00:00:00 1970");
108: 			foreach ($elastic->DATA as $a => $b) echo $a." ".$b."\n";
109: 			header("Content-type: text/plain");
110: 			header("Pragma: no-cache");
111: 			header("Expires: Thu Jan  1 00:00:00 1970");
112: 			echo " ";
113: 	}
114: 	if ($_GET["COMMAND"]=="CALCULATE") {
115: 			$elastic->load();
116: 			foreach ($_GET as $a => $b) {
117: 				if (($a=="CALCULATE")||($a=="MODEL")||($a=="COMMAND")); 
118: 				else  $elastic->DATA[$a]=$b;//echo "<!--".$a." = ".$b." -->\n";
119: 			}
120: 			$elastic->save();
121: 			switch ($_GET["VIEWPOINT"]) {
122: 				case 1:	$EA=1.*$_GET["ENERGY"]/$_GET["A_PROJ"];
123: 							$E_LAB=1.*$_GET["ENERGY"];
124: 							$E_CM=1.*$_GET["ENERGY"]*$_GET["A_TARG"]/($_GET["A_TARG"]+$_GET["A_PROJ"]);break;
125: 				case 2:	$E_LAB=1.*$_GET["ENERGY"]*($_GET["A_TARG"]+$_GET["A_PROJ"])/$_GET["A_TARG"];
126: 							$E_CM=1.*$_GET["ENERGY"];
127: 							$EA=$E_LAB/$_GET["A_PROJ"]; break;
128: 				case 3:	$EA=1.*$_GET["ENERGY"];
129: 							$E_LAB=$EA*$_GET["A_PROJ"];
130: 							$E_CM=$E_LAB*$_GET["A_TARG"]/($_GET["A_TARG"]+$_GET["A_PROJ"]); break;}
131: 			$EA=round($EA,3);
132: 			$E_LAB=round($E_LAB,3);
133: 			$E_CM=round($E_CM,3);
134: 			if (($_GET["A_PROJ"]>1)&&($_GET["A_TARG"]>1)) $alpha=pow($_GET["A_PROJ"],1./3.)+pow($_GET["A_TARG"],1./3.);
135: 			if (($_GET["A_PROJ"]==1)&&($_GET["A_TARG"]>1)) $alpha=pow($_GET["A_TARG"],1./3.);
136: 			if (($_GET["A_PROJ"]>1)&&($_GET["A_TARG"]==1)) $alpha=pow($_GET["A_PROJ"],1./3.);
137: 			if (($_GET["A_PROJ"]==1)&&($_GET["A_TARG"]==1)) $alpha=1.;
138: 			$mu=1.*$_GET["A_PROJ"]*$_GET["A_TARG"]/($_GET["A_PROJ"]+$_GET["A_TARG"]);
139: 			$K=sqrt($E_CM*$mu*0.04783258);
140: 			$ETA=0.157454*$_GET["Z_PROJ"]*$_GET["Z_TARG"]*sqrt($mu/$E_CM);
141: 			if ($_GET["FIT_P1"]<0.) $_GET["FIT_P1"]=0.;
142: 			if ($_GET["FIT_P2"]<0.) $_GET["FIT_P2"]=0.;
143: 			if ($_GET["FIT_P3"]<0.) $_GET["FIT_P3"]=0.;
144: 			if ($_GET["FIT_P4"]<0.) $_GET["FIT_P4"]=0.;
145: 			if ($_GET["FIT_P5"]<0.) $_GET["FIT_P5"]=0.;
146: 			if ($_GET["FIT_NPAR"]<0.5) $_GET["FIT_STEPS"]=0.;
147: 			if ($_GET["FIT_NPAR"]<0.5) $_GET["FIT_ACCUR"]=0.;
148: 			$_GET["RR_PROJ"]=round(floatval($_GET["R_PROJ"])*pow($_GET["A_PROJ"],1./3.),3);
149: 			$_GET["RR_TARG"]=round(floatval($_GET["R_TARG"])*pow($_GET["A_TARG"],1./3.),3);
150: 			$_GET["PF_COUL_R"]=round($alpha*floatval($_GET["PF_COUL_R0"]),3);
151: 			$_GET["PF_VOL_R"]=round($alpha*floatval($_GET["PF_VOL_R0"]),3);
152: 			$_GET["PF_SURF_R"]=round($alpha*floatval($_GET["PF_SURF_R0"]),3);
153: 			$_GET["SO_R"]=round($alpha*floatval($_GET["SO_R0"]),3);
154: 			$_GET["IM_VOL_R"]=round($alpha*floatval($_GET["IM_VOL_R0"]),3);
155: 			$_GET["IM_SURF_R"]=round($alpha*floatval($_GET["IM_SURF_R0"]),3);		
156: 		// Zapolnenie massivov nuc, pot,impot
157: 		$nuc[0]=$_GET["Z_PROJ"];	$nuc[1]=$_GET["A_PROJ"];	$nuc[2]=$_GET["R_PROJ"];
158: 		$nuc[3]=$_GET["INERT_PROJ"]; $nuc[4]=$_GET["Z_TARG"];$nuc[5]=$_GET["A_TARG"];
159: 		$nuc[6]=$_GET["R_TARG"];$nuc[7]=$_GET["INERT_TARG"];$nuc[8]=$E_LAB;
160: 		$nuc[9]=$E_CM;$nuc[10]=$_GET["RR_PROJ"];$nuc[11]=$_GET["RR_TARG"];$nuc[12]=$_GET["DEF_PROJ"];
161: 		$nuc[13]=$_GET["DEF_TARG"];
162: 		$pot[0]=$_GET["PF_COUL_R0"];
163: 		switch ($_GET["PF_TYPE"]) {
164: 					case 4:// v sluchae foldinga zapolnim massiv impot takzhe kak i dlya WS,
165: 					       // eto ni na chto ne povliyaet
166: 					case 0: 	$pot[1]=1.;$pot[2]=1.;$pot[3]=$_GET["PF_VOL_V0"];
167: 								$pot[4]=$_GET["PF_VOL_R0"];$pot[5]=$_GET["PF_VOL_A"];$pot[6]=1.;
168: 								$pot[7]=1.;$pot[8]=1.;$pot[9]=1.;
169: 								$pot[10]=1.;$pot[11]=1.;$pot[12]=1.;
170: 								$pot[13]=1.;$pot[14]=$_GET["PF_COUL_R"];$pot[15]=$_GET["PF_VOL_R"];
171: 								$pot[16]=1.;$pot[17]=1.;	break;
172: 					case 1:  $pot[1]=1.;$pot[2]=2.;$pot[3]=$_GET["PF_SURF_V0"];
173: 								$pot[4]=$_GET["PF_SURF_R0"];$pot[5]=$_GET["PF_SURF_A"];$pot[6]=1.;
174: 								$pot[7]=1.;$pot[8]=1.;$pot[9]=1.;
175: 								$pot[10]=1.;$pot[11]=1.;$pot[12]=1.;
176: 								$pot[13]=1.;$pot[14]=$_GET["PF_COUL_R"];$pot[15]=$_GET["PF_SURF_R"];
177: 								$pot[16]=1.;$pot[17]=1.; break;
178: 					case 2:	$pot[1]=2.;$pot[2]=1.;$pot[3]=$_GET["PF_VOL_V0"];
179: 								$pot[4]=$_GET["PF_VOL_R0"];$pot[5]=$_GET["PF_VOL_A"];$pot[6]=2.;
180: 								$pot[7]=$_GET["PF_SURF_V0"];$pot[8]=$_GET["PF_SURF_R0"];$pot[9]=$_GET["PF_SURF_A"];
181: 								$pot[10]=1.;$pot[11]=1.;$pot[12]=1.;
182: 								$pot[13]=1.;$pot[14]=$_GET["PF_COUL_R"];$pot[15]=$_GET["PF_VOL_R"];
183: 								$pot[16]=$_GET["PF_SURF_R"];$pot[17]=1.; break;
184: 					case 3:	$pot[1]=1.;$pot[2]=3.;$pot[3]=$_GET["PF_PROX_B"];
185: 								$pot[4]=1.;$pot[5]=1.;$pot[6]=1.;$pot[7]=1.;
186: 								$pot[8]=1.;$pot[9]=1.;$pot[10]=1.;$pot[11]=1.;
187: 								$pot[12]=1.;$pot[13]=1.;$pot[14]=$_GET["PF_COUL_R"];$pot[15]=1.;
188: 								$pot[16]=1.;$pot[17]=1.;	break;
189: 					default: for($i=0;$i<18;$i++) $pot[$i] = 1; break;
190: 		}
191: 		switch ($_GET["IMPOT_TYPE"]) {
192: 					case 3:// v sluchae foldinga zapolnim massiv impot takzhe kak i dlya WS,
193: 					       // eto ni na chto ne povliyaet, a krome togo v nem soderzhitsya 
194: 					       // informaciya o SO vzaimodeistvii, kotoraya nuzhna dlya generatcii 
195: 					       // stranicy-rezultata
196: 					case 0: $impot[0]=1.;$impot[1]=1.;
197: 						$impot[2]=$_GET["IM_VOL_W0"];$impot[3]=$_GET["IM_VOL_R0"];
198: 						$impot[4]=$_GET["IM_VOL_A"];$impot[5]=1.;
199: 						$impot[6]=1.;$impot[7]=1.;
200: 						$impot[8]=1.;$impot[9]=$_GET["IM_VOL_R"];
201: 						$impot[10]=1.;$impot[11]=1.*$_GET["SPIN2"];
202: 						$impot[12]=$_GET["SO_V0"];$impot[13]=$_GET["SO_W0"];
203: 						$impot[14]=$_GET["SO_R0"];$impot[15]=$_GET["SO_A"];
204: 						$impot[16]=$_GET["SO_R"];break;
205: 					case 1: $impot[0]=1.;$impot[1]=2.;
206: 						$impot[2]=$_GET["IM_SURF_W0"];$impot[3]=$_GET["IM_SURF_R0"];
207: 						$impot[4]=$_GET["IM_SURF_A"];$impot[5]=1.;
208: 						$impot[6]=1.;$impot[7]=1.;
209: 						$impot[8]=1.;$impot[9]=$_GET["IM_SURF_R"];
210: 						$impot[10]=1.;$impot[11]=1.*$_GET["SPIN2"];
211: 						$impot[12]=$_GET["SO_V0"];$impot[13]=$_GET["SO_W0"];
212: 						$impot[14]=$_GET["SO_R0"];$impot[15]=$_GET["SO_A"];
213: 						$impot[16]=$_GET["SO_R"];break;
214: 					case 2: $impot[0]=2.;$impot[1]=1.;
215: 						$impot[2]=$_GET["IM_VOL_W0"];$impot[3]=$_GET["IM_VOL_R0"];
216: 						$impot[4]=$_GET["IM_VOL_A"];$impot[5]=2.;
217: 						$impot[6]=$_GET["IM_SURF_W0"];$impot[7]=$_GET["IM_SURF_R0"];
218: 						$impot[8]=$_GET["IM_SURF_A"];$impot[9]=$_GET["IM_VOL_R"];
219: 						$impot[10]=$_GET["IM_SURF_R"];$impot[11]=1.*$_GET["SPIN2"];
220: 						$impot[12]=$_GET["SO_V0"];$impot[13]=$_GET["SO_W0"];
221: 						$impot[14]=$_GET["SO_R0"];$impot[15]=$_GET["SO_A"];
222: 						$impot[16]=$_GET["SO_R"];break;
223: 					default: for($i=0;$i<17;$i++) $impot[$i] = 1; break;
224: 		}			
225: 		//----------------------------------------------------------------------------------------
226: 		// udalim predydushie faily ... (Denikin, 07.01.09)
227: 		$w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt"; 
228: 		@unlink($w);
229: 		$w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt"; 
230: 		@unlink($w);
231: 		//----------------------------------------------------------------------------------------
232: 		// Folding
233: 		if ($_GET["PF_TYPE"]==4) {
234: 			// Generate elastic2.txt
235: 			$w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic2.txt";
236: 			
237: 			$a13 = 0; 
238: 			if($nuc[1]>1) $a13 += pow($nuc[1],0.333333); 
239: 			if($nuc[5]>1) $a13 += pow($nuc[5],0.333333); 
240: 			if($a13<1.e-5) $a13 = 1.0;
241: 			
242: 			$fd=fopen($w,"w");
243: 			if ($_GET["IMPOT_TYPE"]==3) $m="8 ".$elastic->DATA["FOLD_NI"]." 0 0 0 0 0";
244: 			else {
245: 				if ($_GET["IMPOT_TYPE"]==2) $m="3"; else $m=$_GET["IMPOT_TYPE"];
246: 				//-------------------------------------------------------------------
247: 				//  pereschet radiusov								
248: 				$rw  = $a13*$_GET["IM_VOL_R0"];  $rw  = round($rw,3);
249: 				$rws = $a13*$_GET["IM_SURF_R0"]; $rws = round($rws,3);
250: 				//-------------------------------------------------------------------				
251: 				$m=$m." ".$_GET["IM_VOL_W0"]." ".$rw." ".$_GET["IM_VOL_A"]." ".
252: 					$_GET["IM_SURF_W0"]." ".$rws." ".$_GET["IM_SURF_A"];
253: 			}
254: 			$rso = $a13*$_GET["SO_R0"]; $rso = round($rso,3);
255: 			$rc = $a13*$_GET["PF_COUL_R0"]; $rc = round($rc,3);
256: 
257: 			if (isset($elastic->DATA["FOLD_PROJ_WN"])) $w1 = $elastic->DATA["FOLD_PROJ_WN"]; else $w1=0.0;
258: 			if (isset($elastic->DATA["FOLD_PROJ_WP"])) $w2 = $elastic->DATA["FOLD_PROJ_WP"]; else $w2=0.0;
259: 			if (isset($elastic->DATA["FOLD_TARG_WN"])) $w3 = $elastic->DATA["FOLD_TARG_WN"]; else $w3=0.0;
260: 			if (isset($elastic->DATA["FOLD_TARG_WP"])) $w4 = $elastic->DATA["FOLD_TARG_WP"]; else $w4=0.0;
261: 			
262: 			fwrite($fd,"//---------------Reaction-----------------\n"
263: 				.$_GET["Z_PROJ"]." ".$_GET["A_PROJ"]." ".$_GET["Z_TARG"]." ".$_GET["A_TARG"]." "." # Z1 A1 Z2 A2\n"
264: 				.$E_LAB." #Elab (MeV)\n"
265: 				."//--------------Densities-----------------\n"
266: 				.$elastic->DATA["FOLD_PROJ_DENTYPE_N"]." -".$elastic->DATA["FOLD_PROJ_RN"]." ".$elastic->DATA["FOLD_PROJ_AN"]." ".$w1." # type R a w: projectile neutron density\n"
267: 				.$elastic->DATA["FOLD_PROJ_DENTYPE_P"]." -".$elastic->DATA["FOLD_PROJ_RP"]." ".$elastic->DATA["FOLD_PROJ_AP"]." ".$w2." # type R a w: projectile proton density\n"
268: 				.$elastic->DATA["FOLD_TARG_DENTYPE_N"]." -".$elastic->DATA["FOLD_TARG_RN"]." ".$elastic->DATA["FOLD_TARG_AN"]." ".$w3." # type R a w: target neutron density\n"
269: 				.$elastic->DATA["FOLD_TARG_DENTYPE_P"]." -".$elastic->DATA["FOLD_TARG_RP"]." ".$elastic->DATA["FOLD_TARG_AP"]." ".$w4." # type R a w: target proton density\n"
270: 				."//--------------Interaction---------------\n"
271: 				."8 ".$elastic->DATA["FOLD_NR"]." ".$elastic->DATA["FOLD_V1"]." ".$elastic->DATA["FOLD_R1"]." ".$elastic->DATA["FOLD_V2"]." "
272: 				.$elastic->DATA["FOLD_R2"]." ".$elastic->DATA["FOLD_G_EN"]." ".$elastic->DATA["FOLD_JEX"]." ".$elastic->DATA["FOLD_C"]." "
273: 				.$elastic->DATA["FOLD_ALPHA"]." ".$elastic->DATA["FOLD_BETA"]." ".$elastic->DATA["FOLD_GAMMA"]." # real OM potential\n"
274: 				.$m." 0 0 # imag OM potential\n"
275: 				."0 ".$_GET["SO_V0"]." ".$rso." ".$_GET["SO_A"]." # real S-O: type V0_SO Rv_SO av_SO\n"
276: 				."0 ".$_GET["SO_W0"]." ".$rso." ".$_GET["SO_A"]." # imag S-O: type W0_SO Rw_SO aw_SO\n"
277: 				.$rc." # rc\n"
278: 				."//-------Integration parameters-----------\n"
279: 				.$_GET["LMAX"]." # Lmax\n"
280: 				.$_GET["SPIN2"]." # Double Total Spin (0,1,2)= (0h,h/2,h)\n"
281: 				.$_GET["RMAX"]." # Rmax\n"
282: 				.$_GET["STEP"]." # dr - shag integrirovaniya (0.05 - 0.1)\n"
283: 				."//-------Cross section parameters---------\n"
284: 				.$_GET["T1"]." # theta min\n"
285: 				.$_GET["TMAX"]." # theta max\n"
286: 				.$_GET["DTHETA"]." # dtheta\n"
287: 				."mb # cross-section units (ratio, mb)\n"
288: 				."cm # angle defining system (cm, lab)\n");
289: 			fwrite($fd,"//------- for Classical model ----------\n"
290: 				.$_GET["B1"]." # b0\n"
291: 				.$_GET["BMAX"]." # bmax\n"
292: 				.$_GET["NB"]." # Nb\n");				
293: 			fclose($fd);		
294: 		}
295: 		else {
296: 			// Generate elastic.txt
297: 			$w=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
298: 			$fd=fopen($w,"w");
299: 			// Nuc
300: 			fwrite($fd,"0\n*** nuc[14] ***\n");
301: 			for($i=0;$i<14;$i++) fwrite($fd,$nuc[$i]."\n");
302: 			// Pot
303: 			fwrite($fd,"*** pot[18] ***\n");
304: 			for($i=0;$i<18;$i++) fwrite($fd,$pot[$i]."\n");
305: 			// Impot
306: 			fwrite($fd,"*** impot[17] ***\n");
307: 			for($i=0;$i<17;$i++) fwrite($fd,$impot[$i]."\n");
308: 			// Fitda
309: 			fwrite($fd,"*** fitda[8] ***\n"
310: 				.$_GET["FIT_NPAR"]."\n".$_GET["FIT_P1"]."\n".$_GET["FIT_P2"]."\n".$_GET["FIT_P3"]."\n".
311: 				$_GET["FIT_P4"]."\n".$_GET["FIT_P5"]."\n".$_GET["FIT_STEPS"]."\n".$_GET["FIT_ACCUR"]."\n");
312: 			// Folding
313: 			fwrite($fd,"*** fold[6] ***\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n0.000000\n");
314: 			// Integration parameters
315: 			fwrite($fd,"*** integration parameters ***\n"
316: 				.$_GET["RMAX"]."	Rmax\n".$_GET["STEP"]."  R-step\n"
317: 				.$_GET["B1"]."  b1\n".$_GET["BMAX"]."  bmax\n".$_GET["NB"]."  nb\n"
318: 				.$_GET["T1"]."  t1\n".$_GET["TMAX"]."  tmax\n".$_GET["DTHETA"]."  dtheta\n"
319: 				.$_GET["LMAX"]."  L_max\n".$_GET["LCUT"]."  l_cut\n");
320: 			fclose($fd);		
321: 		}
322: 		//++++++++++++++++++++++++++++++++++++++++++++++++++++++++
323: 		//			Classical model
324: 		//++++++++++++++++++++++++++++++++++++++++++++++++++++++++
325: 		if ($_GET["MODEL"]=="1") {
```

Строки 470–510:

```text
470: 			if ($_GET["PF_TYPE"]==4) $command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
471: 			else $command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
472: 			echo "\n<!--"; system($command); echo $command; echo "-->\n";
473: 			//----------------------------------------------------------------------------
474: 			$ind=array(); $init_val=array(); $fit_val=array();
475: 			for($i=0;$i<17;$i++) {$ind[$i]=-1; $init_val[$i]=0; $fit_val[$i]=0;}
476: 			for ($i=0;$i<5;$i++) { $fit_par0[$i]=$fit_par1[$i]=0; }
477: 			$CHI_0=$CHI_1=$CHIN_0=$CHIN_1=$SIG_0=$SIG_1=0;
478: 			$SIG_TOT0=0; $SIG_TOT1=0;
479: 			if ($fparam=fopenUserFile("fitpar0.txt","r")) {
480: 				$w=fgets($fparam,100); sscanf($w,"%d",$i);
481: 				$w=fgets($fparam,100); sscanf($w,"%d",$j);
482: 				for ($j=0;$j<$i;$j++) 
483: 				{ 
484: 					$w=fgets($fparam,100); 
485: 					sscanf($w,"%d %f",$k,$fit_par0[$j]); 
486: 					$init_val[$k-1] = round($fit_par0[$j],3);
487: 				}
488: 				$w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);	
489: 				$w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
490: 				$w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
491: 				$w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT0);
492: 				fclose($fparam);
493: 			}
494: 			if ($fparam=fopenUserFile("fitpar1.txt","r")) {
495: 				$w=fgets($fparam,100); sscanf($w,"%d",$i);
496: 				$w=fgets($fparam,100); sscanf($w,"%d",$j);
497: 				for ($j=0;$j<$i;$j++) 
498: 				{ 
499: 					$w=fgets($fparam,100); 
500: 					sscanf($w,"%d %f",$k,$fit_par1[$j]); 
501: 					$ind[$k-1] = 1; 
502: 					$fit_val[$k-1] = round($fit_par1[$j],3);
503: 				}
504: 				$w=fgets($fparam,100); sscanf($w,"%f",$CHI_1);
505: 				$w=fgets($fparam,100); sscanf($w,"%f",$CHIN_1);
506: 				$w=fgets($fparam,100); sscanf($w,"%f",$SIG_1);
507: 				$w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT1);
508: 				fclose($fparam);
509: 			}
510: 			//----------------------------------------------------------------------------
```

Строки 900–1056:

```text
900: 				."<option value='4'>DWBA: Nucleon transfer (entrance channel)</option></select>"
901: 				."<input type='submit' name='set' value='Submit' class='buttons'></form>";
902: 			printf("</td> </tr> </table>\n");
903: 			//----------------------------------------------------------------------------------------------------
904: 			// Draw Optical model applet
905: 			printf("<tabel border=\"1\" width=\"500\"  cellpadding=\"2\" cellspacing=\"0\"><tr><td align=\"center\">\n"
906: 			."<APPLET CODE=OMclasses.OMmain.class ARCHIVE=omodel.jar WIDTH=640 HEIGHT=220>\n");
907: 			echo "<param name=ID value=\"".$_COOKIE["ID"]."\">\n";			
908: 			echo "<param name=DEBUGGING value=\"ON\">\n";
909: 			// expdata.els
910: 			if ($expdata->load()==-1)printf("<param name=NEXP value=\"0\">\n");
911: 			else {
912: 				echo "<param name=CMLAB value=\"".$expdata->SYSTEM."\">\n"
913: 				."<param name=UNITS value=\"".$expdata->VALUES."\">\n"
914: 				."<param name=NEXP value=\"".$expdata->POINTS."\">\n"
915: 				."<param name=EXP value=\"";
916: 				for ($i=0;$i<$expdata->POINTS;$i++) 
917: 					echo $expdata->ANGLE[$i]." ".$expdata->CRSECT[$i]." ".$expdata->ERROR[$i]." ";
918: 				echo "_\">";
919: 			}			
920: 			// elastic.txt
921: 			//$fd=fopenUserFile("elastic.txt","rb");
922: 			//$s=fgets($fd,1000); //read variant
923: 			//$s=fgets($fd,1000); //read text ***nuc***
924: 			printf("\n<param name=NUC value=\"");
925: 			for ($i=0;$i<14;$i++) echo $nuc[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
926: 			echo "_\">\n";
927: 			//$s=fgets($fd,1000); //read text ***pot***
928: 			printf("<param name=POT value=\"");
929: 			for ($i=0;$i<18;$i++) echo $pot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
930: 			echo "_\">\n";
931: 			//$s=fgets($fd,1000); //read text ***impot***
932: 			printf("<param name=IMPOT value=\"");
933: 			for ($i=0;$i<17;$i++) echo $impot[$i]." ";//substr(fgets($fd,1000),0,-1)." ";
934: 			echo "_\">\n";
935: 			//fclose($fd);
936: 			//----------------------- FOLDING INTERACTION ------------------------------------
937: 			if ($_GET["PF_TYPE"]!=4) echo "<param name=FOLDING value=0>\n";
938: 			else {				
939: 				if ($elastic->DATA["FOLD_PROJ_WN"] != null) $w1 = $elastic->DATA["FOLD_PROJ_WN"]; else $w1=0.0;
940: 				if ($elastic->DATA["FOLD_PROJ_WP"] != null) $w2 = $elastic->DATA["FOLD_PROJ_WP"]; else $w2=0.0;
941: 				if ($elastic->DATA["FOLD_TARG_WN"] != null) $w3 = $elastic->DATA["FOLD_TARG_WN"]; else $w3=0.0;
942: 				if ($elastic->DATA["FOLD_TARG_WP"] != null) $w4 = $elastic->DATA["FOLD_TARG_WP"]; else $w4=0.0;
943: 			
944: 				if($_GET["IMPOT_TYPE"]==3) $FOLD_NI = $elastic->DATA["FOLD_NI"]; else $FOLD_NI=0;				
945: 				echo "<param name=FOLDING value=1>\n"
946: 					."<param name=FOLD_TYPE value=".$elastic->DATA["FOLD_TYPE"].">\n"
947: 					."<param name=FOLD_DEN_DEP value=".$elastic->DATA["FOLD_DENS_DEP"].">\n"
948: 					."<param name=FOLD_DENSITY value='"
949: 					.$elastic->DATA["FOLD_PROJ_DENTYPE_N"]." -".$elastic->DATA["FOLD_PROJ_RN"]." ".$elastic->DATA["FOLD_PROJ_AN"]." ".$w1." "
950: 					.$elastic->DATA["FOLD_PROJ_DENTYPE_P"]." -".$elastic->DATA["FOLD_PROJ_RP"]." ".$elastic->DATA["FOLD_PROJ_AP"]." ".$w2." "
951: 					.$elastic->DATA["FOLD_TARG_DENTYPE_N"]." -".$elastic->DATA["FOLD_TARG_RN"]." ".$elastic->DATA["FOLD_TARG_AN"]." ".$w3." "
952: 					.$elastic->DATA["FOLD_TARG_DENTYPE_P"]." -".$elastic->DATA["FOLD_TARG_RP"]." ".$elastic->DATA["FOLD_TARG_AP"]." ".$w4." "
953: 					."_'>\n"
954: 					."<param name=FOLD_PARAMS value='"
955: 					.$elastic->DATA["FOLD_V1"]." ".$elastic->DATA["FOLD_R1"]." "
956: 					.$elastic->DATA["FOLD_V2"]." ".$elastic->DATA["FOLD_R2"]." "
957: 					.$elastic->DATA["FOLD_G_EN"]." ".$elastic->DATA["FOLD_JEX"]." "
958: 					.$elastic->DATA["FOLD_C"]." ".$elastic->DATA["FOLD_ALPHA"]." "
959: 					.$elastic->DATA["FOLD_BETA"]." ".$elastic->DATA["FOLD_GAMMA"]." "
960: 					.$elastic->DATA["FOLD_NR"]." ".$FOLD_NI." _'>\n";
961: 			}			
962: 			//--------------------------------------------------------------------------------			
963: 			$fd=fopenUserFile("crsect.dat","r");
964: 			if($fd == null) mylog("elastic-JAVA: no crsect.dat file;");
965: 			$s=fgets($fd,1000);	sscanf($s,"%d",$itmp);
966: 			printf("<param name=NTH value=\"%d\">\n",$itmp);
967: 			$s=fgets($fd,1000);	sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
968: 			printf("<param name=AMIN value=".$tmp1.">\n");
969: 			//---------------------------------------------------------------------------
970: 			//  Cross section before fit
971: 			printf("<param name=CRSC value=\"%.4e %.4e %.4e ",$tmp2,$tmp3,$tmp4);
972: 			for($i=0;$i<$itmp;$i++)	{
973: 				$s=fgets($fd,1000);	
974: 	  		sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
975: 	  		printf("%.4e %.4e %.4e ",$tmp2,$tmp3,$tmp4);
976: 			}
977: 			printf("_\">\n");
978: 			printf("<param name=AMAX value=\"%f\">\n",$tmp1);
979: 			//---------------------------------------------------------------------------
980: 			// Polarization before fit
981: 			fseek($fd,0,SEEK_SET);
982: 			$s=fgets($fd,1000);
983: 			sscanf($s,"%d",$itmp); printf("<param name=POLARIZ value=\"");
984: 			for($i=0;$i<$itmp;$i++)	{
985: 				$s=fgets($fd,1000);
986: 				sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
987: 				printf("%.4e ",$tmp4);
988: 			}
989: 			printf("_\">\n");
990: 			fclose($fd);
991: 			//---------------------------------------------------------------------------
992: 			// Cross section after fit
993: 			$fd=fopenUserFile("crsc_fit.dat","r");
994: 			if($fd){				
995: 				$s=fgets($fd,1000);	
996: 				printf("<param name=CRSCFIT value=\"");
997: 				for($i=0;$i<$itmp;$i++) {
998: 					$s=fgets($fd,1000);	
999: 		 			sscanf($s,"%f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4);
1000: 		 			printf("%.4e %.4e %.4e ",$tmp2,$tmp3,$tmp4);
1001: 	  			}
1002: 	  			printf("_\">\n");
1003: 	  			//---------------------------------------------------------------------------
1004: 	  			// Polarization after fit
1005: 	  			fseek($fd,0,SEEK_SET);
1006: 	  			$s=fgets($fd,1000); sscanf($s,"%d",$itmp); 
1007: 	  			printf("<param name=POLARIZ_FIT value=\"");
1008: 	  			for($i=0;$i<$itmp;$i++) {
1009: 	  			//fseek($fd,0,SEEK_SET);
1010: 		 			$s=fgets($fd,1000);
1011: 		 			sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp4);
1012: 		 			printf("%.4e ",$tmp4);
1013: 	  			}
1014: 	  			printf("_\">\n");
1015: 	  			fclose($fd);
1016: 			}			
1017: 			//---------------------------------------------------------------------------
1018: 			// smatrix.dat, smtr_fit.dat
1019: 			printf("<param name=SPIN value=\"%d\">\n",$_GET["SPIN2"]);
1020: 			$fd=fopenUserFile("smtr_fit.dat","r");
1021: 			if(!$fd) printf("<param name=SFIT value=\"0\">\n");
1022: 			else {
1023: 				printf("<param name=SFIT value=\"1\">\n");
1024: 				printf("<param name=MATRIX_FIT value=\"");
1025: 				$s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1026: 				for($i=0;$i<=$itmp;$i++)
1027: 				{
1028: 					$s=fgets($fd,1000); 
1029: 					sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1030: 					printf("%.4e %.4e %.4e %.4e ",$tmp2,$tmp3,$tmp4,$tmp5);
1031: 				}
1032: 				printf("_\">\n");
1033: 				fclose($fd);
1034: 			}		
1035: 			// S-matrix before fit
1036: 			$fd=fopenUserFile("smatrix.dat","r");
1037: 			printf("<param name=LMAX value=\"");
1038: 			$s=fgets($fd,1000); sscanf($s,"%d",$itmp); printf("%d\">\n",$itmp);
1039: 			$s=fgets($fd,1000); sscanf($s,"%f %f %f",$tmp1,$tmp2,$tmp3);
1040: 			printf("<param name=LMIN value=\"%d\">\n",(int)($tmp1));
1041: 			printf("<param name=MATRIX value=\"%.4e %.4e %.4e %.4e ",$tmp2,$tmp3,$tmp2,$tmp3);
1042: 			for($i=1;$i<=$itmp;$i++)	{
1043: 				$s=fgets($fd,1000); sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1044: 				printf("%.4e %.4e %.4e %.4e ",$tmp2,$tmp3,$tmp4,$tmp5);
1045: 			}
1046: 			printf("_\">\n");
1047: 			echo "</applet>\n"
1048: 				."<div class=\"litle\">Click on a plot to process it</div>\n"
1049: 				."</td></tr></table>\n</td></tr></table>\n"
1050: 				
1051: 				."<table border=0 width=650>\n"
1052: 				."<tr><td align=center><a target=_blank href=\"http://nrv.jinr.ru/nrv/GettingStarted.pdf\"><font size=1>Java blocked?</font></a>\n"
1053: 				."</td></tr></table>\n"
1054: 				
1055: 				."</body> </html>\n";
1056: 			} 
```

### webnrv/elastic_scattering_JS/dialog.php

Строки 980–1145:

```text
980: 				."either in entrance or exit channel.\">&nbsp;</span>\n"
981: 				."<br><form action='useomp.php' target='_blank'>"
982: 				."<input type='hidden' name='omp' value='".$USE_OMP."'>"
983: 				."<select name='what' class='button'>"
984: 				."<option value='2'>DWBA: Inelastic scattering (entrance channel)</option>"
985: 				."<option value='1'>DWBA: Inelastic scattering (exit channel)</option>"
986: 				."<option value='4'>DWBA: Nucleon transfer (entrance channel)</option>"
987: 				."<option value='3'>DWBA: Nucleon transfer (exit channel)</option></select>"
988: 				."&nbsp; <input type='submit' name='set' value='Submit' class='button'></form>";
989: 			echo "</td> </tr> </table>\n";
990: 			//----------------------------------------------------------------------------------------------------
991: 			// Draw Optical model applet
992: 			echo "<tabel border=\"1\" cellpadding=\"2\" cellspacing=\"0\">";
993: 			// expdata.els
994: 			$expdata->load();
995: 			$No_ExpData = true; if($expdata->POINTS > 0) $No_ExpData = false;
996: 			//----------------------- FOLDING INTERACTION ------------------------------------
997: 			if ($_GET["PF_TYPE"]!=4) ;//echo "<param name=FOLDING value=0>\n";
998: 			else {				
999: 				if ($elastic->DATA["FOLD_PROJ_WN"] != null) $w1 = $elastic->DATA["FOLD_PROJ_WN"]; else $w1=0.0;
1000: 				if ($elastic->DATA["FOLD_PROJ_WP"] != null) $w2 = $elastic->DATA["FOLD_PROJ_WP"]; else $w2=0.0;
1001: 				if ($elastic->DATA["FOLD_TARG_WN"] != null) $w3 = $elastic->DATA["FOLD_TARG_WN"]; else $w3=0.0;
1002: 				if ($elastic->DATA["FOLD_TARG_WP"] != null) $w4 = $elastic->DATA["FOLD_TARG_WP"]; else $w4=0.0;
1003: 			
1004: 				if($_GET["IMPOT_TYPE"]==3) $FOLD_NI = $elastic->DATA["FOLD_NI"]; else $FOLD_NI=0;				
1005: 			}			
1006: 			//--------------------------------------------------------------------------------			
1007: 			$theta = array(); 
1008: 			$cs = array(); $cs_near = array(); $cs_far = array(); 
1009: 			$polariz = array();
1010: 			
1011: 			$fd = fopenUserFile("crsect.dat","r");
1012: 			if($fd == null) 
1013: 			{
1014: 				mylog("elastic-JS: no crsect.dat file");
1015: 				echo "<tr><td>Calculation was aborted! No resulting files available. Check input parameters.</td></tr></table>";
1016: 				exit(1);
1017: 			}
1018: 			$s=fgets($fd,1000);	sscanf($s,"%d",$itmp);
1019: 			$Ntheta = $itmp;
1020: 			//---------------------------------------------------------------------------
1021: 			//  Cross section before fit
1022: 			for($i=0;$i<$itmp;$i++)	
1023: 			{
1024: 				$s=fgets($fd,1000);	
1025: 				sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1026: 				
1027: 				$theta[$i] = $tmp1; 
1028: 				$cs[$i] = $tmp2; $cs_near[$i] = $tmp3; $cs_far[$i] = $tmp4;
1029: 				$polariz[$i] = $tmp5;
1030: 			}
1031: 			fclose($fd);
1032: 			//---------------------------------------------------------------------------
1033: 			// Cross section after fit
1034: 			$theta_fit = array(); 
1035: 			$cs_fit = array(); $cs_near_fit = array(); $cs_far_fit = array();
1036: 			$polariz_fit = array();
1037: 			$No_fit = true;
1038: 			$fd=fopenUserFile("crsc_fit.dat","r");
1039: 			if($fd && $_GET["FIT_NPAR"]>0)
1040: 			{				
1041: 				$s=fgets($fd,1000);	
1042: 				$No_fit = false;
1043: 				for($i=0;$i<$itmp;$i++) {
1044: 					$s=fgets($fd,1000);	
1045: 		 			sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1046: 					
1047: 					$theta_fit[$i] = $tmp1; 
1048: 					$cs_fit[$i] = $tmp2; $cs_near_fit[$i] = $tmp3; $cs_far_fit[$i] = $tmp4;
1049: 					$polariz_fit[$i] = $tmp5;
1050: 	  			}
1051: 	  			fclose($fd);
1052: 			}			
1053: 			//---------------------------------------------------------------------------
1054: 			// smatrix.dat, smtr_fit.dat
1055: 			$Spin = $_GET["SPIN2"];
1056: 			$Lorb = array();
1057: 			
1058: 			// S-matrix after fit
1059: 			$Sp_re_fit = array(); $Sp_im_fit = array(); $Sp_abs_fit = array(); 
1060: 			$Sm_re_fit = array(); $Sm_im_fit = array(); $Sm_abs_fit = array();
1061: 			
1062: 			$fd=fopenUserFile("smtr_fit.dat","r");
1063: 			if($fd && $_GET["FIT_NPAR"]>0) 
1064: 			{
1065: 				$s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1066: 				for($i=0;$i<=$itmp;$i++)
1067: 				{
1068: 					$s=fgets($fd,1000); 
1069: 					sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1070: 					$Sp_re_fit[$i] = $tmp2; $Sp_im_fit[$i] = $tmp3;
1071: 					$Sm_re_fit[$i] = $tmp4; $Sm_im_fit[$i] = $tmp5;
1072: 					
1073: 					$Sp_abs_fit[$i] = sqrt($Sp_re_fit[$i]*$Sp_re_fit[$i] + $Sp_im_fit[$i]*$Sp_im_fit[$i]);
1074: 					$Sm_abs_fit[$i] = sqrt($Sm_re_fit[$i]*$Sm_re_fit[$i] + $Sm_im_fit[$i]*$Sm_im_fit[$i]);
1075: 				}
1076: 				fclose($fd);
1077: 			}		
1078: 			// S-matrix before fit
1079: 			$Sp_re = array(); $Sp_im = array(); $Sp_abs = array(); 
1080: 			$Sm_re = array(); $Sm_im = array(); $Sm_abs = array();
1081: 			
1082: 			$fd=fopenUserFile("smatrix.dat","r");
1083: 			$s=fgets($fd,1000); sscanf($s,"%d",$itmp);
1084: 			$lmax = $itmp; 
1085: 
1086: 			for($i=0;$i<=$itmp;$i++)	
1087: 			{
1088: 				$s = fgets($fd,1000); 
1089: 				sscanf($s,"%f %f %f %f %f",$tmp1,$tmp2,$tmp3,$tmp4,$tmp5);
1090: 				$Lorb[$i] = $tmp1;
1091: 				
1092: 				$Sp_re[$i] = $tmp2; $Sp_im[$i] = $tmp3; 
1093: 				$Sm_re[$i] = $tmp4; $Sm_im[$i] = $tmp5; 
1094: 				
1095: 				$Sp_abs[$i] = sqrt($Sp_re[$i]*$Sp_re[$i] + $Sp_im[$i]*$Sp_im[$i]);
1096: 				$Sm_abs[$i] = sqrt($Sm_re[$i]*$Sm_re[$i] + $Sm_im[$i]*$Sm_im[$i]);
1097: 			}
1098: 			if($fd) fclose($fd);
1099: 			$lmin = $Lorb[0];
1100: 			//---------------------------------------------------------------------------			
1101: 			echo "<tr><td><table width=100%><tr>" 			// OMP_Chart, SMatrics_Chart, CrSect_Chart
1102: 				."		<td width=33%><div> <canvas id='ID_CANVAS_OMP' width=290 height=290 class='context-menu-omp'></canvas> </div>"
1103: 				."		<div class=\"maximize\">"
1104: 				."		<a href=\"javascript:void(0)\" id='OMP_MAXIMIZE_BUTT'><img src=\"maximizar.png\" width=16px></a>"
1105: 				."		</div></td>"
1106: 				
1107: 				."		<td width=33%><div> <canvas id='ID_CANVAS_SMATR' width=290 height=290 class='context-menu-smatrix'></canvas> </div>"
1108: 				."		<div class=\"maximize\">"
1109: 				."		<a href=\"javascript:void(0)\" id='SMATRIX_MAXIMIZE_BUTT'><img src=\"maximizar.png\" width=16px></a>"
1110: 				."		</div></td>"
1111: 				
1112: 				."		<td width=34%><div> <canvas id='ID_CANVAS_CRSECT' width=290 height=290 class='context-menu-cs'></canvas> </div>"
1113: 				."		<div class=\"maximize\" >"
1114: 				."		<a href=\"javascript:void(0)\" id='CRSECT_MAXIMIZE_BUTT'><img src=\"maximizar.png\" width=16px></a>"
1115: 				."		</div></td>"
1116: 				."</tr></table></td></tr>"
1117: 				."</table>\n"
1118: 				."</td></tr>"
1119: 				."</table>\n";
1120: 			//---------------------------------------------------------------------------
1121: 			// div component for additional plot "Polarization", activating by button click
1122: 			echo "<div id=\"POLARIZATION_PLOT\" class=\"popupDiv\" style=\"top: 90px; left:280px; z-index:".($Zindex++)."\" >\n"
1123: 				."<div align='center'>" 
1124: 				."<table width=100%><tr><td>&nbsp;</td>"
1125: 				."<td align=center><font size=3 color=black><b>Polarization:&nbsp;"
1126: 				."<sup>".$_GET["A_PROJ"]."</sup>".get_elem_by_z($_GET["Z_PROJ"])
1127: 				." + <sup>".$_GET["A_TARG"]."</sup>".get_elem_by_z($_GET["Z_TARG"])
1128: 				." at E/A = ".$EA." MeV</font></b>\n"
1129: 				."</td>"
1130: 				."<td align=right><a href=\"javascript:void(0)\" onclick=\"javascript:document.getElementById('POLARIZATION_PLOT').style.visibility='hidden';\"><img src=\"rollover-close-btn.png\"></a></td></tr></table></div>"
1131: 				."<div> &nbsp; <canvas id='ID_CANVAS_POLARIZATION' width=500 height=500 class='context-menu-polariz'></canvas> </div></div>\n\n";
1132: 			//---------------------------------------------------------------------------
1133: 			echo "<div id=\"MAXIMZED_CS_PLOT\" class=\"popupDiv\" style=\"top: 225px; left:580px; z-index:".($Zindex++)."\">\n"
1134: 				."<div align='center'>" 
1135: 				."<table width=100%><tr><td>&nbsp;</td>"
1136: 				."<td align=center><font size=3 color=black><b>Differential cross section:&nbsp;"
1137: 				."<sup>".$_GET["A_PROJ"]."</sup>".get_elem_by_z($_GET["Z_PROJ"])
1138: 				." + <sup>".$_GET["A_TARG"]."</sup>".get_elem_by_z($_GET["Z_TARG"])
1139: 				." at E/A = ".$EA." MeV</font></b>\n"
1140: 				."</td>"
1141: 				."<td align=right><a href=\"javascript:void(0)\" onclick=\"javascript:document.getElementById('MAXIMZED_CS_PLOT').style.visibility='hidden';\"><img src=\"rollover-close-btn.png\"></a></td></tr></table></div>"
1142: 				."<div> &nbsp; <canvas id='ID_CANVAS_CRSECT_MAX' width=500 height=500 class='context-menu-cs-max'></canvas> </div></div>\n\n";			
1143: 			//---------------------------------------------------------------------------
1144: 			echo "<div id=\"MAXIMZED_SMATRIX_PLOT\" class=\"popupDiv\" style=\"top: 195px; left:500px; z-index:".($Zindex++)."\">\n"
1145: 				."<div align='center'>" 
```

### webnrv/elastic_scattering_JS/els2.htm

Строки 75–245:

```text
75: 	if( (!isset($row[$iLine]["z"])? $row[$iLine-2]["z"]: $row[$iLine]["z"]) == $row[$iLine-1]["z"])
76: 	{
77: 		if($row[$iLine]["a"] > $row[$iLine-1]["a"] + 1) // there is a gap
78: 			for($iA = $row[$iLine-1]["a"] + 1; $iA < $row[$iLine]["a"]; $iA++) $modeLine .= "_";
79: 			
80: 		if($row[$iLine]["a"] == $row[$iLine-1]["a"]) continue;
81: 		$modeLine .= $mode;
82: 	}
83: 	else
84: 	{
85: 		echo "dmode1[".$row[$iLine-1]["z"]."] = ".$Afirst."; dmode[".$row[$iLine-1]["z"]."] = '".$modeLine."';\n";
86: 		$modeLine = "".$mode;
87: 		$Afirst = (!isset($row[$iLine]["a"]) ? $Afirst : $row[$iLine]["a"]);
88: 	}
89: }
90: // empty part of the table
91: for($iLine = (int)$row[$nLine-1]["z"] + 1; $iLine < $k; $iLine++)
92: 	echo "dmode1[".$iLine."] = ".(int)$row[$nLine-1]["a"]."; dmode[".$iLine."] = '_';\n";
93: 	
94: mysqli_free_result($res);
95: mysqli_close($link);
96: ?>
97: 
98: function prepareParams() {
99: 	var w=0,vp,sp;
100: 	c=document.form1;
101: 	if (c.VIEWPOINT[0].checked) vp=1; else
102: 	if (c.VIEWPOINT[1].checked) vp=2; else vp=3;
103: 	if (c.SPIN2[0].checked) sp=0; else sp=1;
104: 	fit[0]=fit[1]=fit[2]=fit[3]=fit[4]=-1;
105: 	if (c.FIT1.checked) { fit[w]=1; w++; }
106: 	if (c.FIT2.checked) { fit[w]=2; w++; }
107: 	if (c.FIT3.checked) { fit[w]=3; w++; }
108: 	if (c.FIT4.checked) { fit[w]=4; w++; }
109: 	if (c.FIT5.checked) { fit[w]=5; w++; }
110: 	if (c.FIT6.checked) { fit[w]=6; w++; }
111: 	if (c.FIT7.checked) { fit[w]=7; w++; }
112: 	if (c.FIT8.checked) { fit[w]=8; w++; }
113: 	if (c.FIT9.checked) { fit[w]=9; w++; }
114: 	if (c.FIT10.checked) { fit[w]=10; w++; }
115: 	if (c.FIT11.checked) { fit[w]=11; w++; }
116: 	if (c.FIT12.checked) { fit[w]=12; w++; }
117: 	if (c.FIT13.checked) { fit[w]=13; w++; }
118: 	if (c.FIT14.checked) { fit[w]=14; w++; }
119: 	if (c.FIT15.checked) { fit[w]=15; w++; }
120: 	if (c.FIT16.checked) { fit[w]=16; w++; }
121: 	if (c.FIT17.checked) { fit[w]=17; w++; }
122: 	pp="Z_PROJ="+c.Z_PROJ.selectedIndex+"&"+
123: 	"A_PROJ="+c.A_PROJ.value+"&"+
124: 	"R_PROJ="+c.R_PROJ.value+"&"+
125: 	"DEF_PROJ="+c.DEF_PROJ.value+"&"+
126: 	"INERT_PROJ="+c.INERT_PROJ.value+"&"+
127: 	"Z_TARG="+c.Z_TARG.selectedIndex+"&"+
128: 	"A_TARG="+c.A_TARG.value+"&"+
129: 	"R_TARG="+c.R_TARG.value+"&"+
130: 	"DEF_TARG="+c.DEF_TARG.value+"&"+
131: 	"INERT_TARG="+c.INERT_TARG.value+"&"+
132: 	"VIEWPOINT="+vp+"&"+
133: 	"ENERGY="+c.ENERGY.value+"&"+
134: 	"PF_TYPE="+c.PF_TYPE.selectedIndex+"&"+
135: 	"PF_COUL_R0="+c.PF_COUL_R0.value+"&"+
136: 	"PF_VOL_V0="+d.PF_VOL_V0+"&"+
137: 	"PF_VOL_R0="+d.PF_VOL_R0+"&"+
138: 	"PF_VOL_A="+d.PF_VOL_A+"&"+
139: 	"PF_SURF_V0="+d.PF_SURF_V0+"&"+
140: 	"PF_SURF_R0="+d.PF_SURF_R0+"&"+
141: 	"PF_SURF_A="+d.PF_SURF_A+"&"+
142: 	"PF_PROX_B="+d.PF_PROX_B+"&"+
143: 	"B1="+c.B1.value+"&"+
144: 	"BMAX="+c.BMAX.value+"&"+
145: 	"NB="+c.NB.value+"&"+
146: 	"RMAX="+c.RMAX.value+"&"+
147: 	"STEP="+c.STEP.value+"&"+
148: 	"T1="+c.T1.value+"&"+
149: 	"TMAX="+c.TMAX.value+"&"+
150: 	"DTHETA="+c.DTHETA.value+"&"+
151: 	"LMAX="+c.LMAX.value+"&"+
152: 	"LCUT="+c.LCUT.value+"&"+
153: 	"IMPOT_TYPE="+c.IMPOT_TYPE.selectedIndex+"&"+
154: 	"IM_VOL_W0="+d.IM_VOL_W0+"&"+
155: 	"IM_VOL_R0="+d.IM_VOL_R0+"&"+
156: 	"IM_VOL_A="+d.IM_VOL_A+"&"+
157: 	"IM_SURF_W0="+d.IM_SURF_W0+"&"+
158: 	"IM_SURF_R0="+d.IM_SURF_R0+"&"+
159: 	"IM_SURF_A="+d.IM_SURF_A+"&"+
160: 	"SPIN2="+sp+"&"+
161: 	"SO_V0="+c.SO_V0.value+"&"+
162: 	"SO_W0="+c.SO_W0.value+"&"+
163: 	"SO_R0="+c.SO_R0.value+"&"+
164: 	"SO_A="+c.SO_A.value+"&"+
165: 	"FIT_STEPS="+c.FIT_STEPS.value+"&"+
166: 	"FIT_ACCUR="+c.FIT_ACCUR.value+"&"+
167: 	"FIT_NPAR="+w+"&"+
168: 	"FIT_P1="+fit[0]+"&"+
169: 	"FIT_P2="+fit[1]+"&"+
170: 	"FIT_P3="+fit[2]+"&"+
171: 	"FIT_P4="+fit[3]+"&"+
172: 	"FIT_P5="+fit[4]+"&"+
173: 	"FOLD_NR="+d.FOLD_NR+"&"+
174: 	"FOLD_NI="+d.FOLD_NI+"&"+
175: 	"ED_FNAME="+c.ED_FNAME;
176: 	if (c.MODEL[0].checked==true) w=1;
177: 	else if(c.MODEL[1].checked==true) w=3;//2
178: 	else w=3;
179: 	pp=pp+"&MODEL="+w;
180: 	//alert(pp);
181: 	}
182: 
183: function doCommand(s) {
184: var w,c,m;
185: var win1,win2;
186: c=document.form1;
187: if (s=="sample") parent.footer.location.href="dialog.php?COMMAND=SAMPLE"; 
188: if (s=="save") {
189: 	prepareParams();
190: 	parent.footer.location.href="dialog.php/variant.var?COMMAND=SAVE&"+pp; }
191: if (s=="calculate") {
192: 	prepareParams();
193: 	w="dialog.php?COMMAND=CALCULATE&"+pp+"&RANDOM_NUM="+Math.random();
194: 	if (c.MODEL[0].checked==true) win1=open(w,'calc11','status=yes,toolbar=yes,menubar=yes,resizable=yes,scrollbars=yes,location=no'); 
195: 	else win2=open(w,'calc12','status=yes,toolbar=yes,menubar=yes,resizable=yes,scrollbars=yes,location=no'); }
196: if (s=="load") {
197: 	pp=open('','','width=400,height=100,status=no,toolbar=no,menubar=no,resizable=no,scrollbars=no');
198: 	p=pp.document;
199: 	p.writeln('<html><head><title>NRV: Load variant</title><link rel="stylesheet" type="text/css" href="<?php getNRV("url"); ?>webnrv/elastic_scattering_JS/menus.css"></head><body topmargin="0" leftmargin="0" bgcolor="#C0C0C0">');
200: 	p.writeln('<form method="POST" action="dialog.php/load"');
201: 	p.writeln(' enctype="multipart/form-data">');
202: 	p.writeln('<div align="center"><center>');
203: 	p.writeln('<table border="0"><tr><td width="100%" align="center"><p class="title">Open saved variant</p></td></tr>');
204: 	p.writeln('<tr><td width="100%" align="center"><input type="file" name="VARNAME" class="buttons"></td></tr>');
205: 	p.writeln('<tr><td width="100%" align="center"><input type="submit" value="LOAD" name="LOAD" class="buttons"></td></tr>');
206: 	p.writeln('</table></center></div></form></body></html>');
207: 	p.close(); }
208: if (s=="prepare") {
209: 	prepareParams();
210: 	parent.footer.location.href="dialog.php?COMMAND=DIALOG_SAVE&"+pp;
211: 	q="expdata.php?INIT=0&Z_PROJ="+CE[d.Z_PROJ]+"&A_PROJ="+d.A_PROJ+"&Z_TARG="+CE[d.Z_TARG]+"&A_TARG="+d.A_TARG;
212: 	parent.location.href=q;
213: 	}
214: if (s=="OMP") {
215: 	prepareParams();
216: 	parent.location.href="omp.php?"+pp;
217: 	}
218: if (s=="FOLDING") {
219: 	prepareParams();
220: 	parent.location.href="folding_pot.php?"+pp;
221: 	}
222: if (s=="expload") { 
223: 	pp=open('','','width=400,height=100,status=no,toolbar=no,menubar=no,resizable=no,scrollbars=no');
224: 	p=pp.document;
225: 	p.writeln('<html><head><title>NRV: Load experimental data</title><link rel="stylesheet" type="text/css" href="<?php getNRV("url"); ?>webnrv/elastic_scattering_JS/menus.css"></head><body topmargin="0" leftmargin="0" bgcolor="#C0C0C0">');
226: 	p.writeln('<form method="POST" action="dialog.php/expload"');
227: 	p.writeln(' enctype="multipart/form-data">');
228: 	p.writeln('<div align="center"><center>');
229: 	p.writeln('<table border="0"><tr><td width="100%" align="center"><p class="title">Open file with exp. data</p></td></tr>');
230: 	p.writeln('<tr><td width="100%" align="center"><input type="file" name="VARNAME" class="buttons"></td></tr>');
231: 	p.writeln('<tr><td width="100%" align="center"><input type="submit" value="LOAD" name="LOAD" class="buttons"></td></tr>');
232: 	p.writeln('</table></center></div></form></body></html>');
233: 	p.close(); }
234: if (s=="expsample") parent.expdat.location.href="dialog.php?COMMAND=EXPSAMPLE";
235: if (s=="expnodata") {
236: 	parent.expdat.location.href="dialog.php?COMMAND=EXPNODATA";
237: 	// dobavil Denikin (26.04.2004)
238: 	d.ED_FNAME = 'NODATA'; c.ED_FNAME='NODATA';
239: 	}
240: }
241: 
242: function selectZ(name,n) {
243: 	var i;
244: 	document.writeln("<select class='buttons' name='"+name+"' onchange='ch_nuclear(2,"+n+");'>");
245: 	for (i = 0; i < CE.length;i++)
```

Строки 310–345:

```text
310: c.SPIN2[d.SPIN2].checked="ON";
311: c.SO_V0.value=d.SO_V0;
312: c.SO_W0.value=d.SO_W0;
313: c.SO_R0.value=d.SO_R0;
314: c.SO_A.value=d.SO_A;
315: //-------------------------------------------------------------------------------------
316: //					izmenil Denikin (26.04.04)
317: c.ED_FNAME=d.ED_FNAME;
318: //c.ED_FNAME.value=d.ED_FNAME;
319: 
320: c.FIT_STEPS.value=d.FIT_STEPS;
321: c.FIT_ACCUR.value=d.FIT_ACCUR;
322: CFIT_NPAR=d.FIT_NPAR;
323: if (5>CFIT_NPAR) fit[4]=-1; else fit[4]=d.FIT_P5;
324: if (4>CFIT_NPAR) fit[3]=-1; else fit[3]=d.FIT_P4;
325: if (3>CFIT_NPAR) fit[2]=-1; else fit[2]=d.FIT_P3;
326: if (2>CFIT_NPAR) fit[1]=-1; else fit[1]=d.FIT_P2;
327: if (1>CFIT_NPAR) fit[0]=-1; else fit[0]=d.FIT_P1;
328: c.FIT1.checked=fitFunc(1);
329: c.FIT2.checked=fitFunc(2);
330: c.FIT3.checked=fitFunc(3);
331: c.FIT4.checked=fitFunc(4);
332: c.FIT5.checked=fitFunc(5);
333: c.FIT6.checked=fitFunc(6);
334: c.FIT7.checked=fitFunc(7);
335: c.FIT8.checked=fitFunc(8);
336: c.FIT9.checked=fitFunc(9);
337: c.FIT10.checked=fitFunc(10);
338: c.FIT11.checked=fitFunc(11);
339: c.FIT12.checked=fitFunc(12);
340: c.FIT13.checked=fitFunc(13);
341: c.FIT14.checked=fitFunc(14);
342: c.FIT15.checked=fitFunc(15);
343: c.FIT16.checked=fitFunc(16);
344: c.FIT17.checked=fitFunc(17);
345: RR(0);
```

### Scripts/webnrv_api.php

Строки 690–725:

```text
690: 	if (!is_dir($CGIDIR."users".$SLASH.$_COOKIE["ID"])){
691: 		mkdir($CGIDIR."users".$SLASH.$_COOKIE["ID"]);//mkdir($CGIDIR.$SLASH."users".$SLASH.$_COOKIE["ID"]);
692: 		return(false);
693: 	}
694: 	return(true);
695: }
696: 
697: function getUserFileName($filename) {
698: 	GLOBAL $CGIDIR,$SLASH,$_COOKIE;
699: 	return($CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$filename);
700: }
701: 
702: function checkUserFile($filename) {
703: 	GLOBAL $CGIDIR,$SLASH,$_COOKIE;
704: 	$path=$CGIDIR."users".$SLASH.$_COOKIE["ID"];
705: 	if (!is_dir($path)) return(-2);
706: 	$path.=$SLASH.$filename;
707: 	if (!is_file($path)) return(-1);
708: 	return(filesize($path));
709: }
710: 
711: function unlinkUserFile($filename) {
712: 	GLOBAL $CGIDIR,$SLASH,$_COOKIE;
713: 	return(@unlink($CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$filename));
714: }
715: 
716: function fopenUserFile($filename,$mode) {
717: 	GLOBAL $CGIDIR,$SLASH,$_COOKIE;
718: 	return(@fopen($CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$filename,$mode));
719: }
720: 
721: function copySampleFile($filename, $subfolder = null) 
722: {
723: 	GLOBAL $CGIDIR,$SLASH,$_COOKIE;
724: 	if($subfolder === null)
725: 	{
```

Строки 998–1119:

```text
998: class ELASTIC_EXPDATA {
999: //********************************************************************************
1000: 
1001: 	var $ZP,$ZT,$AP,$AT,$POINTS,$SYSTEM,$VALUES,$ANGLE,
1002: 	$ENERGY,$SYSTEM_ENERGY,$CRSECT,$ERROR,$EXPDATA_BAK,$EXPDATA_NAME;
1003: 
1004: 	function __construct() {
1005: 		$this->EXPDATA_BAK="expdata.bak";
1006: 		$this->EXPDATA_NAME="expdata.els";
1007: 	}
1008: 	
1009: 	function copy($n) {
1010: 		global $CGIDIR,$SLASH,$_COOKIE;
1011: 		if ($n=="in") {
1012: 			$out=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_BAK;
1013: 			$in=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_NAME;
1014: 			if (file_exists($in)) copy($in,$out);
1015: 		}
1016: 		if ($n=="cancel") {
1017: 			$out=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_NAME;
1018: 			$in=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_BAK;
1019: 			if (file_exists($in)) rename($in,$out);
1020: 			else if (file_exists($out)) unlink($out);
1021: 		}
1022: 		if ($n=="submit") {
1023: 			$out=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_BAK;
1024: 			@unlink($out);
1025: 		}
1026: 	}
1027: 
1028: 	function load() {
1029: 		global $CGIDIR,$SLASH,$_COOKIE;
1030: 		$path = $CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_NAME;
1031: 		$file = @fopen($path,"r");
1032: 		if (!$file) 
1033: 		{
1034: 			$this->ZP=1; $this->AP=1; 
1035: 			$this->ZT=1; $this->AT=1;
1036: 			$this->ENERGY=1; 
1037: 			$this->SYSTEM_ENERGY="cm";
1038: 			$this->SYSTEM="cm";
1039: 			$this->VALUES="ratio";
1040: 			$this->POINTS=0;
1041: 			return(-1);
1042: 		}
1043: 		$buf=fgets($file,100);
1044: 		sscanf($buf,"%i%i%i%i",$this->ZP,$this->AP,$this->ZT,$this->AT);
1045: 		$buf=fgets($file,100);
1046: 		sscanf($buf,"%f %s",$this->ENERGY,$this->SYSTEM_ENERGY);
1047: 		$this->SYSTEM=chop(substr(fgets($file,100),0,3)); 
1048: 		$this->VALUES=chop(substr(fgets($file,100),0,5));
1049: 		$this->POINTS=chop(substr(fgets($file,100),0,3));
1050: 		$buf=fgets($file,100);
1051: 		for ($j=0;$j<$this->POINTS;$j++) {
1052: 			$buf=fgets($file,100);
1053: 			sscanf($buf,"%f %f %f",$this->ANGLE[$j],$this->CRSECT[$j],$this->ERROR[$j]);
1054: 		}
1055: 		fclose($file);
1056: 		return(0);
1057: 	}
1058: 	
1059: 	function sort() {
1060: 		$n=$this->POINTS;
1061: 		for ($i=0;$i<($n-1);$i++) {
1062: 			for ($j=($i+1);$j<$n;$j++)
1063: 			if ($this->ANGLE[$i]>$this->ANGLE[$j]) {
1064: 				$w=$this->ANGLE[$i]; $this->ANGLE[$i]=$this->ANGLE[$j]; $this->ANGLE[$j]=$w;				
1065: 				$w=$this->CRSECT[$i]; $this->CRSECT[$i]=$this->CRSECT[$j]; $this->CRSECT[$j]=$w;				
1066: 				$w=$this->ERROR[$i]; $this->ERROR[$i]=$this->ERROR[$j]; $this->ERROR[$j]=$w;				
1067: 			}
1068: 		}
1069: 	}
1070: 
1071: 	function save() {
1072: 		global $CGIDIR,$SLASH,$_COOKIE;
1073: 		$path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_NAME;
1074: 		$file=@fopen($path,"w");
1075: 		fwrite($file,$this->ZP." ".$this->AP." ".$this->ZT." ".$this->AT."          /Z1 A1 Z2 A2/\n");
1076: 		fwrite($file,$this->ENERGY." ".$this->SYSTEM_ENERGY."                            /Energy  lab or cm/\n");
1077: 		fwrite($file,$this->SYSTEM."                     /lab or cm  for angles/\n");
1078: 		fwrite($file,$this->VALUES."                        /mbarn or ratio (to the Rutherford cross-section)/\n");
1079: 		fwrite($file,$this->POINTS."                             /Number of points/\n");
1080: 		fwrite($file,"*angle (deg)* *cross-section*  *error (%)*\n");
1081: 		$this->sort();
1082: 		for ($j=0;$j<$this->POINTS;$j++)
1083: 			fwrite($file,
1084: 				 $this->ANGLE[$j]."\t"
1085: 				.$this->CRSECT[$j]."\t"
1086: 				.$this->ERROR[$j]."\n");
1087: 		fclose($file);
1088: 	}
1089: 
1090: 	function delete() {
1091: 		global $CGIDIR,$SLASH,$_COOKIE;
1092: 		$path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_NAME;
1093: 		unlink($path);
1094: 	}
1095: 
1096: 	function sample() {
1097: 		global $CGIDIR,$SLASH,$_COOKIE;
1098: 		$src=$CGIDIR."var-files".$SLASH.$this->EXPDATA_NAME;
1099: 		$dest=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->EXPDATA_NAME;
1100: 		copy($src,$dest);
1101: 	}
1102: 
1103: 	function applet($width,$height) {
1104: 		echo "<APPLET CODE=denikinpackage.ExperCrossSection.class ARCHIVE=expersect.jar "
1105: 		."WIDTH=".$width." HEIGHT=".$height.">\n"
1106: 		."<param name=AP value='".$this->AP."'>\n"
1107: 		."<param name=ZP value='".get_elem_by_z($this->ZP)."'>\n"
1108: 		."<param name=AT value='".$this->AT."'>\n"
1109: 		."<param name=ZT value='".get_elem_by_z($this->ZT)."'>\n"
1110: 		."<param name=ENERGY value='".$this->ENERGY."'>\n"
1111: 		."<param name=SYSTEM_ENERGY value='".$this->SYSTEM_ENERGY."'>\n"
1112: 		."<param name=UNITS value='".$this->VALUES."'>\n"
1113: 		."<param name=CM_LAB value='".$this->SYSTEM."'>\n"
1114: 		."<param name=N_POINT value='".$this->POINTS."'>\n";
1115: 		for ($i=0;$i<$this->POINTS;$i++) 
1116: 			echo "<param name=A".($i+1)." value='".$this->ANGLE[$i]."'>\n"
1117: 			."<param name=S".($i+1)." value='".$this->CRSECT[$i]."'>\n"
1118: 			."<param name=E".($i+1)." value='".$this->ERROR[$i]."'>\n";
1119: 		echo "</APPLET>";
```

Строки 1271–1368:

```text
1271: class ELASTIC_VARIANT {
1272: //*************************************************************
1273: 	var $DATA,$VARIANT_NAME;
1274: 
1275: 	function __construct() {
1276: 		$this->VARIANT_NAME="var.var";
1277: 		$this->load();
1278: 	}
1279: 
1280: 	function load() {
1281: 		global $CGIDIR,$SLASH,$_COOKIE;
1282: 		$path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->VARIANT_NAME;
1283: 		if (!file_exists($path)) createUserSpace();
1284: 		if (!file_exists($path)) 
1285: 		{
1286: 		    $src=$CGIDIR."var-files".$SLASH."var.var";
1287: 			$var=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."var.var";
1288: 			copy($src,$var);
1289: 			$src=$CGIDIR."var-files".$SLASH."expdata.els";
1290: 			$var=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.els";
1291: 			copy($src,$var);
1292: 		}
1293: 		$file = @fopen($path,"r");
1294: 		if($file)
1295: 		{
1296: 			while (($buf=fgets($file,100))!=FALSE) 
1297: 			{
1298: 				sscanf($buf,"%s %s",$a1,$a2);
1299: 				$this->DATA[$a1]=$a2;
1300: 			}
1301: 			// dobavil Denikin (28.07.2013), dlya novyh topov charge plotnostei
1302: 			if(!isset($this->DATA["FOLD_PROJ_WN"])) $this->DATA["FOLD_PROJ_WN"] = 0.0;
1303: 			if(!isset($this->DATA["FOLD_PROJ_WP"])) $this->DATA["FOLD_PROJ_WP"] = 0.0;
1304: 			if(!isset($this->DATA["FOLD_TARG_WN"])) $this->DATA["FOLD_TARG_WN"] = 0.0;
1305: 			if(!isset($this->DATA["FOLD_TARG_WP"])) $this->DATA["FOLD_TARG_WP"] = 0.0;
1306: 			fclose($file);
1307: 		}
1308: 	}
1309: 
1310: 	function save() {
1311: 		global $CGIDIR,$SLASH,$_COOKIE;
1312: 		$path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->VARIANT_NAME;
1313: 		if (!file_exists($path)) createUserSpace();
1314: 		$file=@fopen($path,"w");
1315: 		foreach ($this->DATA as $a1 => $a2) {
1316: 			if($a1=='ED_FNAME') 
1317: 			{
1318: 				$fname = str_replace("'","",$a2);
1319: 				$fname = str_replace(",","",$fname);
1320: 				$fname = str_replace(".","",$fname);
1321: 				
1322: 				fwrite($file,$a1." '".$fname."'\n"); 
1323: 			}
1324: 			else 	fwrite($file,$a1." ".$a2."\n");
1325: 		}
1326: 		fclose($file);
1327: 	}
1328: 
1329: 	function sample() {
1330: 		global $CGIDIR,$SLASH,$_COOKIE;
1331: 		$src=$CGIDIR."var-files".$SLASH.$this->VARIANT_NAME;
1332: 		$dest=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->VARIANT_NAME;
1333: 		copy($src,$dest);
1334: 	}
1335: 	
1336: 	function default_params() {
1337: 		$ap=intval($this->DATA["A_PROJ"]);
1338: 		$at=intval($this->DATA["A_TARG"]);
1339: 		$rp=floatval($this->DATA["R_PROJ"]);
1340: 		$rt=floatval($this->DATA["R_TARG"]);
1341: 		$this->DATA["B1"]=0;
1342: 		$this->DATA["BMAX"]=round(3+$rp*pow($ap,1/3)+$rt*pow($at,1/3),2);
1343: 		$this->DATA["NB"]=50;
1344: 		$this->DATA["T1"]=1;
1345: 		$this->DATA["TMAX"]=179;
1346: 		$this->DATA["DTHETA"]=1;
1347: 	}
1348: }
1349: 
1350: //*************************************************************
1351: class INELASTIC_VARIANT {
1352: //*************************************************************
1353: 	var $DATA,$VARIANT_NAME;
1354: 
1355: 	function __construct() {
1356: 		$this->VARIANT_NAME="inelastic.var";
1357: 		$this->load();
1358: 	} 
1359: 
1360: 	function load() {
1361: 		global $CGIDIR,$SLASH,$_COOKIE;
1362: 		$path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH.$this->VARIANT_NAME;
1363: 		if (!file_exists($path)) createUserSpace();
1364: 		
1365: 		// 2025-06-20 Алексеев, 2025-10-19 Деникин (источник вариантов теперь в директории var-files)
1366: 		if (!file_exists($path)) {
1367: 		    $src=$CGIDIR."var-files".$SLASH."inelastic.var";
1368: 			$var=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."inelastic.var";
```

### webnrv/elastic_scattering_JS/run_OM.html

Строки 1–78:

```text
1: <?php include_once("webnrv_api.php"); init(); ?>
2: 
3: <script language="JavaScript">
4: 	var 
5: 		elab = +<?php echo $_GET["elab"]?>,
6: 		ecm = +<?php echo $_GET["ecm"]?>,
7: 		lmax = +<?php echo $_GET["lmax"]?>,
8: 		step = +<?php echo $_GET["step"]?>;
9: 
10: <?php
11: 	$SIG_0 = "no data";
12: 	$SIG_TOT0 = "no data";
13: 	unlinkUserFile("fitpar0.txt");
14: 	
15: 	if ($_GET["code"]>0) 
16: 	{
17: 		$command=$CGIDIR."scattering".$SLASH."OpticMod2.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
18: 	}
19: 	else 
20: 	{
21: 		$command=$CGIDIR."scattering".$SLASH."OpticMod.exe ".$CGIDIR."users".$SLASH.$_COOKIE["ID"]." 0";
22: 		// Read elastic.txt
23: 		$path = $CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."elastic.txt";
24: 		$file = @fopen($path,"r");
25: 		$il = 0;
26: 		$params = array();
27: 		while (($buf = fgets($file,200)) != false) 
28: 		{
29: 			sscanf($buf,"%s",$params[$il++]); //echo "console.log(\"".$params[$il-1]."\");\n";
30: 		}
31: 		fclose($file);
32: 		
33: 		$file=@fopen($path,"w");
34: 		for($il=0; $il < count($params); $il++)
35: 		{
36: 			if($il == 10) fwrite($file,$_GET["elab"]."\n"); 
37: 			else if($il == 11) fwrite($file,$_GET["ecm"]."\n");
38: 			else if($il == 78) fwrite($file,$_GET["lmax"]."\n");
39: 			else fwrite($file,$params[$il]."\n");
40: 		}
41: 		fclose($file);
42: 	}
43: 	//---------------------------------------------------------
44: 	// run calculation
45: 	$output = null;
46: 	exec($command, $output); //system($command); 
47: 	//---------------------------------------------------------
48: 	// read results
49: 	if ($fparam=fopenUserFile("fitpar0.txt","r")) 
50: 	{
51: 		$w=fgets($fparam,100); sscanf($w,"%d",$i);
52: 		$w=fgets($fparam,100); sscanf($w,"%d",$j);
53: 		for ($j=0;$j<$i;$j++) 
54: 		{ 
55: 			$w=fgets($fparam,100); 
56: 			sscanf($w,"%d %f",$k,$fit_par0[$j]); 
57: 			$init_val[$k-1] = round($fit_par0[$j],3);
58: 		}
59: 		$w=fgets($fparam,100); sscanf($w,"%f",$CHI_0);	
60: 		$w=fgets($fparam,100); sscanf($w,"%f",$CHIN_0);
61: 		$w=fgets($fparam,100); sscanf($w,"%f",$SIG_0);
62: 		$w=fgets($fparam,100); sscanf($w,"%f",$SIG_TOT0);
63: 		fclose($fparam);
64: 	}
65: ?>	
66: 	cs_reaction[step][1] = parseFloat('<?php echo $SIG_0; ?>');
67: 	cs_total[step][1] = parseFloat('<?php echo $SIG_TOT0; ?>');
68: 	
69: 	if(step>1)
70: 	{
71: 		Total_Chart.deleteAllData();
72: 		Total_Chart.addData(new ChartData(step+1,2,cs_reaction,getColor(11),1,3,1,1,"σ(reaction)",Menu_Stotal.logScale));
73: 		Total_Chart.addData(new ChartData(step+1,2,cs_total,getColor(2),1,3,1,1,"σ(total)",Menu_Stotal.logScale));
74: 	}
75: 	Total_Chart.draw();
76: 	
77: 	calculation_stop = true;
78: </script> 
```

### webnrv/elastic_scattering_JS/show_partial.html

Строки 220–258:

```text
220: <script language="JavaScript">
221: Partial_Chart = new Chart('ID_CANVAS_PARTIAL','12px Arial','black','14px Arial','black',
222: 	'r, fm','ψ\\_{J L}(k,r)',1,true,'gray','rgb(255, 255, 224)',5,false,false,true);
223: 
224: var r = [], re = [], im = [], nn,
225: 	partial = [];
226: <?php // reading all partial files
227: 	for($il=0;$il <= $lmax; $il++)
228: 	{
229: 		$fname = "partial".$il.".dat";
230: 		$fd=fopenUserFile($fname,"r");
231: 		if($fd)
232: 		{
233: 			$s = fgets($fd,1000); sscanf($s, "%d", $n);
234: 			
235: 			for($ir=0; $ir<$n; $ir++)
236: 			{
237: 				$s = fgets($fd,1000); sscanf($s, "%f %e %e", $r, $re, $im);
238: 				echo "r[".$ir."] = ".$r."; re[".$ir."] = ".$re."; im[".$ir."] = ".$im.";";
239: 			}
240: 			echo "\n"
241: 				."partial[".$il."] = new PartialWave(".$il.",".$il.");\n"
242: 				."partial[".$il."].setData(".$n.",r,re,im);\n";
243: 			
244: 			fclose($fd);
245: 		}
246: 	}
247: ?>
248: 
249: function ShowPartialWaves(l, j, clear)
250: {
251: 	if(l === undefined) l = -1;
252: 	if(j === undefined) j = -1;
253: 	if(clear === undefined) clear = false;
254: 	
255: 	var partial_array_re, partial_array_im;
256: 	Partial_Chart.deleteAllData();
257: 	
258: 	for(il = 0; il < Lmax; il++)
```

### webnrv/elastic_scattering_JS/read3DWF.html

Строки 1–72:

```text
1: <?php 
2: 	include_once("webnrv_api.php"); 
3: 	init();
4: 
5: 	// read 3D WF if spin == 0
6: 	$Nz = 0; $Nx = 0; $wf_3d = []; $xx = []; $zz = []; 
7: 	$ReadingDone = false;
8: 	$description = 'Data were not read!';
9: 	$fd=fopenUserFile("3d_wf.dat","r");
10: 	if($fd != null)
11: 	{
12: 		$s=fgets($fd,1000); $description = substr($s,0,-2);
13: 		$s=fgets($fd,1000); sscanf($s,"%d",$Nz);
14: 		$s=fgets($fd,1000); sscanf($s,"%d",$Nx);
15: 		
16: 		for($iz = 0;$iz < $Nz; $iz++)
17: 		{
18: 			$wf_3d[$iz] = [];
19: 			for($ix = 0;$ix < $Nx; $ix++)
20: 			{
21: 				$s=fgets($fd,1000); 
22: 				sscanf($s,"%f %f %e",$z_val, $x_val, $wf_val);
23: 				if($ix == 0) $zz[$iz] = $z_val;
24: 				if($iz == 0) $xx[$ix] = $x_val;
25: 				$wf_3d[$iz][$ix] = $wf_val;
26: 			}
27: 		}
28: 		$iz = intval($Nz/2);
29: 		$wf_3d[$iz][0] = 0.25*($wf_3d[$iz-1][0] + 2.0*$wf_3d[$iz][1] + $wf_3d[$iz+1][0]);
30: 		fclose($fd);
31: 		
32: 		$ReadingDone = true;
33: 	}
34: ?>
35: <script language=\"JavaScript\">
36: 	//-------------------------------------------------------------------------------------
37: 	// 3D Wave function plotting
38: 	if(<?php echo ($ReadingDone)?'true':'false';?>)
39: 	{
40: 		<?php
41: 			echo "var reaction_title = '".$description."';\n";
42: 			echo "var z_array = ["; for($iz = 0; $iz < $Nz; $iz++) echo $zz[$iz].(($iz<$Nz-1)?", ":""); echo "];\n";
43: 			echo "var x_array = ["; for($ix = 0; $ix < $Nx; $ix++) echo $xx[$ix].(($ix<$Nx-1)?", ":""); echo "];\n";
44: 			echo "var wf_array = [";
45: 			$wf_min = 1.e100; $wf_max = -1.e100;
46: 			for($iz = 0; $iz < $Nz; $iz++)
47: 			{				
48: 				echo "[";
49: 				for($ix = 0; $ix < $Nx; $ix++) 
50: 				{
51: 					$wf = $wf_3d[$iz][$ix]; 
52: 					if($wf > 2.5) $wf = 2.5;
53: 					if($wf < $wf_min) $wf_min = $wf;
54: 					if($wf > $wf_max) $wf_max = $wf;
55: 					echo $wf.(($ix<$Nx-1)?", ":"");
56: 				}
57: 				echo "]".(($iz<$Nz-1)?", \n":"");
58: 			}
59: 			echo "];\n";
60: 			if($wf_max>0) $wf_min = 0;	
61: 			if($wf_max>2.5) $wf_max = 2.5;	
62: 			echo "var wf_min = ".$wf_min.", wf_max = ".$wf_max.";";			
63: 		?>
64: 		
65: 		var _x_array = []; 
66: 		for(ix = 0; ix < x_array.length; ix++) _x_array[ix] = -x_array[ix];
67: 		var data_3d = 
68: 		{
69: 			x: x_array, 
70: 			y: z_array, 
71: 			z: wf_array, 
72: 			type: 'surface',
```

### webnrv/elastic_scattering_JS/get3DProgress.html

Строки 1–18:

```text
1: <?php 
2: 	include_once("webnrv_api.php"); 
3: 	init();
4: 
5: 	if ($fparam=fopenUserFile("progress.dat","r")) 
6: 	{
7: 		$w = fgets($fparam,100); 
8: 		sscanf($w,"%d",$progress);
9: 		fclose($fparam);
10: 	}
11: 	else $progress = -1;
12: ?>	
13: 
14: <script language="JavaScript">
15: 	progress = parseInt('<?php echo $progress; ?>');
16: 	//<?php if($progress >= 100) echo 'calculation_done = true;\n';?>
17: 	if(progress >= 100) calculation_done = true;
18: </script> 
```

### webnrv/elastic_scattering_JS/show_3d_wf.html

Строки 45–112:

```text
45: <script language="JavaScript">
46: 	window.addEventListener('load', function() 
47: 	{
48: 		const preloader = document.querySelector('.preloader');
49: 		preloader.style.opacity = '0';
50: 		setTimeout(function() {
51: 			preloader.style.display = 'none';
52: 		}, 500);
53: 	});
54: 	
55: 	var progress = 0;
56: 	<?php 
57: 		if ($fparam=fopenUserFile("progress.dat","r")) 
58: 		{
59: 			$w = fgets($fparam,100); 
60: 			sscanf($w,"%d",$progress);
61: 			fclose($fparam);
62: 			
63: 			if($progress >= 100) echo "var calculation_done = true; progress = 100;\n";
64: 			else echo "var calculation_done = false;";
65: 		}
66: 		else echo "var calculation_done = false;";
67: 	?>
68: 
69: 	function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)) };	
70: 	async function startProgress() 
71: 	{
72: 		// Получаем элемент заполнения прогресс-бара
73: 		const progressFill = document.getElementById('progressFill');
74: 		var iteration = 0;
75: 		if(!calculation_done)
76: 		{
77: 			// start calculation
78: 			html_call = "<?php GLOBAL $BASEURL; echo $BASEURL; ?>" + "webnrv/save/interface.php?"+
79: 						"ID="+<?php echo $_COOKIE["ID"] ?>+"&program=scattering/3dwf.exe";
80: 			//console.log(html_call);
81: 			$(function(){ $('#calculation_area').load(html_call); });
82: 			
83: 			// wait for the end of calcultation
84: 			while(progress < 100)
85: 			{
86: 				await sleep(75);
87: 				
88: 				html_call = "get3DProgress.html?ID=" + <?php echo $_COOKIE["ID"] ?>;
89: 				$(function(){ $('#calculation_result').load(html_call); });
90: 				
91: 				progressFill.style.width = Math.floor(progress) + '%';
92: 				if(progress >= 100 || calculation_done) break;
93: 				// console.log("progress: "+progress+"|"+calculation_done);
94: 				// if calculation was not started then stop reading after 5 sec	
95: 				// if(progress == 0) iteration++;
96: 				// if(iteration > 100) break;
97: 			}
98: 		}
99: 		// read result
100: 		if(progress >= 100)
101: 		{
102: 			progressFill.style.width = '100%';
103: 			html_call = "read3DWF.html?ID=" + <?php echo $_COOKIE["ID"] ?>;
104: 			$(function(){ $('#calculation_result').load(html_call); });
105: 		}
106: 	};
107: </script>
108: 
109: <div class="container">
110: 	<table width = 100% border = 0>
111: 		<tr > 
112: 			<td colspan=6 align="center">
```

### webnrv/elastic_scattering/reactions_analysis.php

Строки 1–185:

```text
1: <?php
2: require_once('webnrv_api.php');
3: init();
4: //------------------------------------------------------------------------------------
5: //          If user start the work with fusion dialog through exp-data base
6: //		we must check, does user directory exist or not!!!
7: createUserSpace();
8: //------------------------------------------------------------------------------------
9: 
10: $flag = 0;
11: $RELCODE = $_GET["RELCODE"];
12: $ELASTIC_CODE = $_GET["CODE"];
13: 
14: $query="select a_proj,elem_proj,a_targ,elem_targ,year,e,e_sys,"
15: ."sigma_units,theta_sys,relcode from elastic_scattering_reactions where "
16: ."relcode=".$RELCODE.";";
17: $result=mysqli_query($link, $query);
18: if ($result==FALSE) return;
19: $row=mysqli_fetch_array($result);
20: $E=$row["e"];
21: $E_SYS=$row["e_sys"];
22: $THETA_SYS=$row["theta_sys"];
23: $SIGMA_UNITS=$row["sigma_units"]; if ($SIGMA_UNITS!="ratio") $SIGMA_UNITS="mb";
24: $Z_PROJ=$row["elem_proj"];
25: $Z_TARG=$row["elem_targ"];
26: $A_PROJ=$row["a_proj"];
27: $A_TARG=$row["a_targ"];
28: $RELCODE=$row["relcode"];
29: 
30: // Save experimental data to user's directory
31: $query="select theta,sigma,error,d_sigma_plus,d_sigma_minus "
32: ."from elastic_scattering_reactions_points where relcode=".$RELCODE." order by theta;";
33: $result=mysqli_query($link, $query);
34: if ($result==FALSE) { echo "Query error!".$query; return; }
35: $n=0;
36: while ($row=mysqli_fetch_array($result)) {
37: 	$THETA[$n]=$row["theta"];
38: 	$SIGMA[$n]=$row["sigma"];
39: 	$ERROR[$n]=$row["error"];
40: 	$D_SIGMA_PLUS[$n]=$row["d_sigma_plus"];
41: 	$D_SIGMA_MINUS[$n]=$row["d_sigma_minus"];
42: 	$n++;
43: }
44: //---------------------------------------------------------------------
45: // Denikin dobavil
46: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."expdata.els";
47: //---------------------------------------------------------------------
48: $fd=fopen($path,"w");
49: $buf=get_z_by_elem($Z_PROJ)." ".$A_PROJ." ".get_z_by_elem($Z_TARG)." ".$A_TARG."\t\t/Z1 A1 Z2 A2/\n"
50: .$E." ".$E_SYS."\t\t/Energy  lab or cm/\n"
51: .$THETA_SYS."\t\t\t/lab or cm  for angles/\n"
52: .$SIGMA_UNITS."\t\t\t/mbarn or ratio (to the Rutherford cross-section)/\n"
53: .$n."\t\t\t/Number of the points/\n"
54: ."*angle (deg)* *cross-section*  *error (%)*\n";
55: fwrite($fd,$buf);
56: for ($i=0;$i<$n;$i++)
57: {
58: 	//---------------------------------------------------------------------------
59:    //  Denikin izmenil, 18.09.06
60:    //  ERROR[i] byvaet pustym! Nodo proverit.
61: 	$err = $ERROR[$i];
62: 	if($ERROR[$i] == "")
63: 	{
64: 		$err = 0.0;
65: 		if($D_SIGMA_PLUS[$i] != "")  $err += 1.*$D_SIGMA_PLUS[$i];
66: 		if($D_SIGMA_MINUS[$i] != "")  $err += 1.*$D_SIGMA_MINUS[$i];
67: 
68: 		if($err > 0) $err = 100.0*0.5*$err/$SIGMA[$i];
69: 		//else $err = 10.000;
70: 	}
71:    //---------------------------------------------------------------------------
72: 	$buf=$THETA[$i]."\t".$SIGMA[$i]."\t".$err."\n";
73: 	fwrite($fd,$buf);
74: }
75: fclose($fd);
76: 
77: // Change reaction parameters
78: //-------------------------------------------------------------------------------
79: // Denikin izmenil
80: $path=$CGIDIR."users".$SLASH.$_COOKIE["ID"].$SLASH."var.var";//$path=$CGIDIR."users".$SLASH.$_SERVER["REMOTE_ADDR"].$SLASH."var.var";
81: //-------------------------------------------------------------------------------
82: $fd=fopen($path,"r");
83: while (fscanf($fd,"%s %s",$p1,$p2)) $PARAM[$p1]=$p2;
84: fclose($fd);
85: // - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
86: // в случае если до этого у пользователя был вариант без экспериментальных данных
87: // нужно изменить параметр ED_FNAME, иначе не будет хапускаться фитинг
88: $PARAM["ED_FNAME"]="'exp_".$A_PROJ.$Z_PROJ."_".$A_TARG.$Z_TARG.".nrv'";
89: // - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
90: //                                    massy i zarydy
91: $Z_PROJ=get_z_by_elem($Z_PROJ);
92: $Z_TARG=get_z_by_elem($Z_TARG);
93: $PARAM["Z_PROJ"]=$Z_PROJ;
94: $PARAM["Z_TARG"]=$Z_TARG;
95: $PARAM["A_PROJ"]=$A_PROJ;
96: $PARAM["A_TARG"]=$A_TARG;
97: if ($A_PROJ<=16) $PARAM["R_PROJ"]=1.25;
98: else if ($A_PROJ>=40) $PARAM["R_PROJ"]=1.16;
99: else $PARAM["R_PROJ"]=1.25-($A_PROJ-16)*0.00375;
100: if ($A_TARG<=16) $PARAM["R_TARG"]=1.25;
101: else if ($A_TARG>=40) $PARAM["R_TARG"]=1.16;
102: else $PARAM["R_TARG"]=1.25-($A_TARG-16)*0.00375;
103: $PARAM["DEF_PROJ"]=0;
104: $PARAM["INERT_PROJ"]=1;
105: $PARAM["DEF_TARG"]=0;
106: $PARAM["INERT_TARG"]=1;
107: $PARAM["ENERGY"]=$E;
108: if ($E_SYS=="cm") $PARAM["VIEWPOINT"]=2;
109: else if ($E_SYS=="E/A") $PARAM["VIEWPOINT"]=3;
110: else $PARAM["VIEWPOINT"]=1;
111: // - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
112: //                 potentcyal po umolchaniuy - proximity for Heavy-Ions
113: //                                             WS-volume for Light Heavy-Ions 
114: if (($A_PROJ>18)&&($A_TARG>18)) $PARAM["PF_TYPE"]=3;
115: else $PARAM["PF_TYPE"]=0;
116: $PARAM["PF_PROX_B"]=1;
117: if (($A_PROJ==1)||($A_TARG==1)) $R0=1.25; else $R0=1.0;
118: $PARAM["PF_VOL_R0"]=$R0;
119: $PARAM["PF_SURF_R0"]=$R0;
120: $PARAM["PF_COUL_R0"]=$R0;
121: $PARAM["IM_VOL_R0"]=$R0;
122: $PARAM["IM_SURF_R0"]=$R0;
123: $PARAM["SO_R0"]=$R0;
124: if (($A_PROJ<=3)||($A_TARG<=3)) $A=0.8; else $A=0.6;
125: $PARAM["PF_VOL_A"]=$A;
126: $PARAM["PF_SURF_A"]=$A;
127: $PARAM["IM_VOL_A"]=$A;
128: $PARAM["IM_SURF_A"]=$A;
129: $PARAM["SO_A"]=$A;
130: $PARAM["PF_VOL_V0"]=-100;
131: $PARAM["IM_VOL_W0"]=-10;
132: $PARAM["PF_SURF_V0"]=0;
133: $PARAM["IM_SURF_W0"]=0;
134: $PARAM["SO_V0"]=0;
135: $PARAM["SO_W0"]=0;
136: $PARAM["SPIN2"]=0;
137: $PARAM["T1"]=1;
138: $PARAM["TMAX"]=179;
139: $PARAM["DTHETA"]=1;
140: $PARAM["B1"]=0;
141: $PARAM["NB"]=100;
142: $PARAM["LCUT"]=0;
143: $PARAM["ACCURACY"]=1;
144: $PARAM["FIT_STEPS"]=50;
145: $PARAM["FIT_ACCUR"]=0.001;
146: $PARAM["FIT_NPAR"]=0;
147: $PARAM["FIT_P1"]=-1;
148: $PARAM["FIT_P2"]=-1;
149: $PARAM["FIT_P3"]=-1;
150: $PARAM["FIT_P4"]=-1;
151: $PARAM["FIT_P5"]=-1;
152: 
153: $mu=$A_PROJ*$A_TARG/($A_PROJ+$A_TARG);
154: $E_CM=$E;
155: if ($E_SYS=="E/A") $E_CM=$E*$mu;
156: else if ($E_SYS=="lab") $E_CM=$E*$A_TARG/($A_TARG+$A_PROJ);
157: 
158: $rm=$R0*(pow($A_PROJ,1./3.)+pow($A_TARG,1./3.));
159: $rmax=max(round($rm+15*$A,2),1.439*$Z_PROJ*$Z_TARG/$E_CM+5);
160: $PARAM["RMAX"]=$rmax;
161: 
162: $k=sqrt($mu*$E_CM/21);
163: $PARAM["LMAX"]=min(floor(1.3*$k*$rm+20),500);
164: 
165: $step=floor(30/$k)/100;
166: if ($step>0.2) $step=0.2;
167: if ($step<0.01) $step=0.01;
168: if ($rmax/$step>500) $step=$step/500;
169: $PARAM["STEP"]=$step;
170: 
171: $PARAM["BMAX"]=round($rm+3,2);
172: // = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = = =
173: $fd=fopen($path,"w");
174: foreach ($PARAM as $p1 => $p2) {
175: //	echo $p1." ".$p2."\n";
176: 	$buf=$p1." ".$p2."\n";
177: 	fwrite($fd,$buf);
178: }
179: fclose($fd);
180: 
181: mysqli_close($link);
182: 
183: if($ELASTIC_CODE == "JAVA") $els_link = $BASEURL."webnrv/elastic_scattering/els1.htm";
184: else $els_link = $BASEURL."webnrv/elastic_scattering_JS/";
185: 
```

### webnrv/elastic_scattering/omp_set.php

Строки 1–117:

```text
1: <?php
2: include_once("webnrv_api.php");
3: init();
4: $elastic=new ELASTIC_VARIANT();
5: $elastic->load();
6: if (isset($_GET["SUBMIT"])) {
7: 	//--------------------------------------------------------------
8: 	// zamena dannyh v elastic_varian
9: 	foreach ($elastic->DATA as $a => $b) if (isset($_GET[$a])) {
10: 		if ($_GET[$a]=="")$_GET[$a]=0;
11: 		$elastic->DATA[$a]=$_GET[$a];
12: 	}	
13: 	//--------------------------------------------------------------
14: 	// no fit
15: 	$elastic->DATA["FIT_NPAR"]=0;
16: 	$elastic->DATA["FIT_P1"]=-1;
17: 	$elastic->DATA["FIT_P2"]=-1;
18: 	$elastic->DATA["FIT_P3"]=-1;
19: 	$elastic->DATA["FIT_P4"]=-1;
20: 	$elastic->DATA["FIT_P5"]=-1; 
21: 	//--------------------------------------------------------------
22: 	$A_PROJ=$_GET["A_PROJ"];
23: 	$Z_PROJ=$_GET["Z_PROJ"];
24: 	$A_TARG=$_GET["A_TARG"];
25: 	$Z_TARG=$_GET["Z_TARG"];
26: 	//--------------------------------------------------------------
27: 	// pereschtaem radiusy dlya NRV
28: 	if($A_PROJ < 2 && $A_TARG < 2) $RCoeff = 1;
29: 	else if($A_PROJ < 2) $RCoeff = pow($A_TARG,1./3.);
30: 	else if($A_TARG < 2) $RCoeff = pow($A_PROJ,1./3.);
31: 	else $RCoeff = pow($A_PROJ,1./3.) + pow($A_TARG,1./3.);	
32: 
33: 	$PF_VOL_R0=$_GET["PF_VOL_R0"]/$RCoeff;
34: 	$PF_SURF_R0=$_GET["PF_SURF_R0"]/$RCoeff;
35: 	$IM_VOL_R0=$_GET["IM_VOL_R0"]/$RCoeff;
36: 	$IM_SURF_R0=$_GET["IM_SURF_R0"]/$RCoeff;
37: 	$PF_COUL_R0=$_GET["PF_COUL_R0"]/$RCoeff;	
38: 	$SO_R0=$_GET["SO_R0"]/$RCoeff;
39: 	
40: 	$elastic->DATA["PF_VOL_R0"]  = floor(1000*$PF_VOL_R0)/1000.;
41: 	$elastic->DATA["PF_SURF_R0"] = floor(1000*$PF_SURF_R0)/1000.;
42: 	$elastic->DATA["IM_VOL_R0"]  = floor(1000*$IM_VOL_R0)/1000.;
43: 	$elastic->DATA["IM_SURF_R0"] = floor(1000*$IM_SURF_R0)/1000.;
44: 	$elastic->DATA["PF_COUL_R0"] = floor(1000*$PF_COUL_R0)/1000.;
45: 	$elastic->DATA["SO_R0"] = floor(1000*$SO_R0)/1000.;
46: 	//--------------------------------------------------------------
47: 	// Def int params
48: 	$A_PROJ=$_GET["A_PROJ"];
49: 	$Z_PROJ=$_GET["Z_PROJ"];
50: 	$A_TARG=$_GET["A_TARG"];
51: 	$Z_TARG=$_GET["Z_TARG"];
52: 	$E=$_GET["ENERGY"];
53: 	$VIEWPOINT=$_GET["VIEWPOINT"];
54: 	$LMAX=isset($_GET["LMAX"])? $_GET["LMAX"] : 0;
55: 	$PF_VOL_A=$_GET["PF_VOL_A"];
56: 	$IM_VOL_A=$_GET["IM_VOL_A"];
57: 	$PF_SURF_A=$_GET["PF_SURF_A"];
58: 	$IM_SURF_A=$_GET["IM_SURF_A"];
59: 	$mu=$A_PROJ*$A_TARG/($A_PROJ+$A_TARG);
60: 	$w1=max($PF_VOL_A,$PF_SURF_A);
61: 	$w2=max($IM_VOL_A,$IM_SURF_A);
62: 	$am=max($w1,$w2);
63: 	$w1=max($PF_VOL_R0,$PF_SURF_R0);
64: 	$w2=max($IM_VOL_R0,$IM_SURF_R0);
65: 	$rm=max($w1,$w2)*(pow($A_PROJ,1./3.)+pow($A_TARG,1./3.));
66: 	$RMAX=round(max($rm,$PF_COUL_R0)+15*$am,2);
67: 	if ($RMAX<15) $RMAX=15;
68: 	$E_CM=$E*$A_TARG/($A_PROJ+$A_TARG);
69: 	$k=sqrt($mu*$E_CM/21);
70: 	$LMAX=floor(1.3*$k*$rm+20);
71: 	if ($LMAX>499) $LMAX=499;
72: 	$STEP=floor(30/$k)/100;
73: 	if ($STEP>0.2) $STEP=0.2;
74: 	$w1=1.439*$Z_PROJ*$Z_TARG/$E_CM+5;
75: 	if ($w1>$RMAX) $RMAX=$w1;
76: 	if ($RMAX/$STEP>500) $STEP=$RMAX/500;
77: 	$elastic->DATA["RMAX"]=$RMAX;
78: 	$elastic->DATA["LCUT"]=0;
79: 	$elastic->DATA["LMAX"]=$LMAX;
80: 	$elastic->DATA["STEP"]=$STEP;
81: 	$elastic->DATA["B1"]=0;
82: 	$BMAX=round($LMAX/$k); if($BMAX>$RMAX-2) $BMAX=$RMAX-2;
83: 	$elastic->DATA["BMAX"]=$BMAX;
84: 	$elastic->DATA["NB"]=100;
85: 	$elastic->DATA["T1"]=1;
86: 	$elastic->DATA["TMAX"]=179;
87: 	$elastic->DATA["DTHETA"]=1;
88: 
89: 	$elastic->save();
90: }
91: if (isset($_POST["SUBMIT"])) {
92: 	$elastic->load();
93: 	//--------------------------------------------------------------
94: 	// zamena dannyh v elastic_varian
95: 	foreach ($elastic->DATA as $a => $b) 
96: 		if (isset($_POST[$a])) 
97: 		{
98: 			if ($_POST[$a]=="")$_POST[$a]=0;
99: 			if ($_POST[$a]=="ON") $_POST[$a]=1;
100: 			if ($_POST[$a]=="OFF") $_POST[$a]=0;
101: 			
102: 			$elastic->DATA[$a]=$_POST[$a];
103: 		}	
104: 	//$TEMP = $_POST["FOLD_PROJ_DENTYPE_N"];	
105: 	$elastic->save();
106: }
107: header("Content-type: text/html");
108: header("Pragma: no-cache");
109: header("Expires: Thu Jan  1 00:00:00 1970");
110: echo "<html><head>"
111: ."<meta http-equiv=\"Pragma\" content=\"no-cache\">\n"
112: ."</head><body>\n"
113: ."<script language=\"JavaScript\">\n"
114: //."alert(\"".$TEMP."\");\n"
115: ."location.href='els1.htm';\n"
116: ."</script></body></html>";
117: ?>
```

### webnrv/elastic_scattering/folding_set.php

Строки 1–111:

```text
1: <?php
2: include_once("webnrv_api.php");
3: init();
4: $elastic=new ELASTIC_VARIANT();
5: if (isset($_GET["SUBMIT"])) {
6: 	$elastic->load();
7: 	//--------------------------------------------------------------
8: 	// zamena dannyh v elastic_varian
9: 	foreach ($elastic->DATA as $a => $b) if (isset($_GET[$a])) {
10: 		if ($_GET[$a]=="")$_GET[$a]=0;
11: 		$elastic->DATA[$a]=$_GET[$a];
12: 	}	
13: 	//--------------------------------------------------------------
14: 	// no fit
15: 	$elastic->DATA["FIT_NPAR"]=0;
16: 	$elastic->DATA["FIT_P1"]=-1;
17: 	$elastic->DATA["FIT_P2"]=-1;
18: 	$elastic->DATA["FIT_P3"]=-1;
19: 	$elastic->DATA["FIT_P4"]=-1;
20: 	$elastic->DATA["FIT_P5"]=-1; 
21: 	//--------------------------------------------------------------
22: 	$A_PROJ=$_GET["A_PROJ"];
23: 	$Z_PROJ=$_GET["Z_PROJ"];
24: 	$A_TARG=$_GET["A_TARG"];
25: 	$Z_TARG=$_GET["Z_TARG"];
26: 	//--------------------------------------------------------------
27: 	// pereschtaem radiusy dlya NRV
28: 	if($A_PROJ < 2 && $A_TARG < 2) $RCoeff = 1;
29: 	else if($A_PROJ < 2) $RCoeff = pow($A_TARG,1./3.);
30: 	else if($A_TARG < 2) $RCoeff = pow($A_PROJ,1./3.);
31: 	else $RCoeff = pow($A_PROJ,1./3.) + pow($A_TARG,1./3.);	
32: 	//-------------------------------------------------
33: 	$elastic->DATA["PF_TYPE"]=2;
34: 	$elastic->DATA["PF_VOL_V0"]=$_GET["PF_VOL_R0"]*$_GET["NR"];
35: 	$elastic->DATA["PF_VOL_A"]=$_GET["PF_VOL_A"];
36: 	$elastic->DATA["PF_SURF_V0"]=$_GET["PF_SURF_R0"]*$_GET["NR"];
37: 	$elastic->DATA["PF_SURF_A"]=$_GET["PF_VOL_A"];
38: 	$elastic->DATA["IMPOT_TYPE"]=2;
39: 	$elastic->DATA["IM_VOL_V0"]=$_GET["PF_VOL_R0"]*$_GET["NI"];
40: 	$elastic->DATA["IM_VOL_A"]=$_GET["PF_VOL_A"];
41: 	$elastic->DATA["IM_SURF_V0"]=$_GET["PF_VOL_R0"]*$_GET["NI"];
42: 	$elastic->DATA["IM_SURF_A"]=$_GET["PF_VOL_A"];
43: 
44: 	$PF_VOL_R0=$_GET["PF_VOL_R0"]/$RCoeff;
45: 	$PF_SURF_R0=$_GET["PF_SURF_R0"]/$RCoeff;
46: 	$IM_VOL_R0=$_GET["IM_VOL_R0"]/$RCoeff;
47: 	$IM_SURF_R0=$_GET["IM_SURF_R0"]/$RCoeff;
48: 	$PF_COUL_R0=$_GET["PF_COUL_R0"]/$RCoeff;	
49: 	$SO_R0=$_GET["SO_R0"]/$RCoeff;
50: 	
51: 	$elastic->DATA["PF_VOL_R0"]  = floor(1000*$PF_VOL_R0)/1000.;
52: 	$elastic->DATA["PF_SURF_R0"] = floor(1000*$PF_SURF_R0)/1000.;
53: 	$elastic->DATA["IM_VOL_R0"]  = floor(1000*$IM_VOL_R0)/1000.;
54: 	$elastic->DATA["IM_SURF_R0"] = floor(1000*$IM_SURF_R0)/1000.;
55: 	$elastic->DATA["PF_COUL_R0"] = floor(1000*$PF_COUL_R0)/1000.;
56: 	$elastic->DATA["SO_R0"] = floor(1000*$SO_R0)/1000.;
57: 	//--------------------------------------------------------------
58: 	// Def int params
59: 	$A_PROJ=$_GET["A_PROJ"];
60: 	$Z_PROJ=$_GET["Z_PROJ"];
61: 	$A_TARG=$_GET["A_TARG"];
62: 	$Z_TARG=$_GET["Z_TARG"];
63: 	$E=$_GET["ENERGY"];
64: 	$VIEWPOINT=$_GET["VIEWPOINT"];
65: 	$LMAX=$_GET["LMAX"];
66: 	$PF_VOL_A=$_GET["PF_VOL_A"];
67: 	$IM_VOL_A=$_GET["IM_VOL_A"];
68: 	$PF_SURF_A=$_GET["PF_SURF_A"];
69: 	$IM_SURF_A=$_GET["IM_SURF_A"];
70: 	$mu=$A_PROJ*$A_TARG/($A_PROJ+$A_TARG);
71: 	$w1=max($PF_VOL_A,$PF_SURF_A);
72: 	$w2=max($IM_VOL_A,$IM_SURF_A);
73: 	$am=max($w1,$w2);
74: 	$w1=max($PF_VOL_R0,$PF_SURF_R0);
75: 	$w2=max($IM_VOL_R0,$IM_SURF_R0);
76: 	$rm=max($w1,$w2)*(pow($A_PROJ,1./3.)+pow($A_TARG,1./3.));
77: 	$RMAX=round(max($rm,$PF_COUL_R0)+15*$am,2);
78: 	if ($RMAX<15) $RMAX=15;
79: 	$E_CM=$E*$A_TARG/($A_PROJ+$A_TARG);
80: 	$k=sqrt($mu*$E_CM/21);
81: 	$LMAX=floor(1.3*$k*$rm+20);
82: 	if ($LMAX>499) $LMAX=499;
83: 	$STEP=floor(30/$k)/100;
84: 	if ($STEP>0.2) $STEP=0.2;
85: 	$w1=1.439*$Z_PROJ*$Z_TARG/$E_CM+5;
86: 	if ($w1>$RMAX) $RMAX=$w1;
87: 	if ($RMAX/$STEP>500) $STEP=$RMAX/500;
88: 	$elastic->DATA["RMAX"]=$RMAX;
89: 	$elastic->DATA["LCUT"]=0;
90: 	$elastic->DATA["LMAX"]=$LMAX;
91: 	$elastic->DATA["STEP"]=$STEP;
92: 	$elastic->DATA["B1"]=0;
93: 	$BMAX=round($LMAX/$k); if($BMAX>$RMAX-2) $BMAX=$RMAX-2;
94: 	$elastic->DATA["BMAX"]=$BMAX;
95: 	$elastic->DATA["NB"]=100;
96: 	$elastic->DATA["T1"]=1;
97: 	$elastic->DATA["TMAX"]=179;
98: 	$elastic->DATA["DTHETA"]=1;
99: 
100: 	$elastic->save();
101: }
102: header("Content-type: text/html");
103: header("Pragma: no-cache");
104: header("Expires: Thu Jan  1 00:00:00 1970");
105: echo "<html><head>"
106: ."<meta http-equiv=\"Pragma\" content=\"no-cache\">\n"
107: ."</head><body>\n"
108: ."<script language=\"JavaScript\">\n"
109: ."location.href='els1.htm';\n"
110: ."</script></body></html>";
111: ?>
```

## Приложение C. Словарь полей и fit-checkbox

### webnrv/elastic_scattering HTTP keys

`A`, `A_PROJ`, `A_TARG`, `B1`, `BMAX`, `CANCEL`, `CLEAR`, `CODE`, `COMMAND`, `DATA`, `DEF_PROJ`, `DEF_TARG`, `DRAW`, `DTHETA`, `E1`, `E2`, `ENERGY`, `EXPLOAD`, `FIT_ACCUR`, `FIT_NPAR`, `FIT_P1`, `FIT_P2`, `FIT_P3`, `FIT_P4`, `FIT_P5`, `FIT_STEPS`, `FOLD_NI`, `FOLD_NR`, `FOLD_PROJ_DENTYPE_N`, `FOLD_V1`, `IMPORT`, `IMPOT_TYPE`, `IM_SURF_A`, `IM_SURF_R`, `IM_SURF_R0`, `IM_SURF_W0`, `IM_VOL_A`, `IM_VOL_R`, `IM_VOL_R0`, `IM_VOL_W0`, `INERT_PROJ`, `INERT_TARG`, `INIT`, `LCUT`, `LMAX`, `LOAD`, `MODEL`, `NB`, `NI`, `NR`, `ORDER`, `PF_COUL_R`, `PF_COUL_R0`, `PF_PROX_B`, `PF_SURF_A`, `PF_SURF_R`, `PF_SURF_R0`, `PF_SURF_V0`, `PF_TYPE`, `PF_VOL_A`, `PF_VOL_R`, `PF_VOL_R0`, `PF_VOL_V0`, `REACTION`, `RELCODE`, `RMAX`, `RR_PROJ`, `RR_TARG`, `R_PROJ`, `R_TARG`, `SAVE`, `SO_A`, `SO_R`, `SO_R0`, `SO_V0`, `SO_W0`, `SPIN`, `SPIN2`, `STEP`, `SUBMIT`, `SYSTEM`, `SYSTEM_ENERGY`, `T1`, `TMAX`, `VALUES`, `VIEWPOINT`, `Z`, `Z_PROJ`, `Z_TARG`, `id`, `omp`, `what`

Подписи FIT1..17 (контекст исходной формы):

```text
1270:         </tr>
1271:         <tr>
1272:           <td nowrap><input type="checkbox" name="FIT1" value="ON" onclick="check_possible_using(1);" class="buttons"> 
1273:             Depth of Real Vol.</td>
1274:           <td nowrap><input type="checkbox" name="FIT4" value="ON" onclick="check_possible_using(4);" class="buttons"> 
1275:             Depth of Real Surf.</td>
1276:           <td nowrap><input type="checkbox" name="FIT7" value="ON" onclick="check_possible_using(7);" class="buttons"> 
1277:             Depth of Imag. Vol.&nbsp;</td>
1278:           <td nowrap><input type="checkbox" name="FIT10" value="ON" onclick="check_possible_using(10);" class="buttons"> 
1279:             Depth of Imag. Surf.&nbsp;</td>
1280:         </tr>
1281:         <tr>
1282:           <td nowrap><input type="checkbox" name="FIT2" value="ON" onclick="check_possible_using(2);" class="buttons"> 
1283:             Radius of Real Vol.</td>
1284:           <td nowrap><input type="checkbox" name="FIT5" value="ON" onclick="check_possible_using(5);" class="buttons"> 
1285:             Radius of Real Surf.&nbsp;</td>
1286:           <td nowrap><input type="checkbox" name="FIT8" value="ON" onclick="check_possible_using(8);" class="buttons"> 
1287:             Radius of Imag. Vol.</td>
1288:           <td nowrap><input type="checkbox" name="FIT11" value="ON" onclick="check_possible_using(11);" class="buttons"> 
1289:             Radius of Imag. Surf.</td>
1290:         </tr>
1291:         <tr>
1292:           <td nowrap><input type="checkbox" name="FIT3" value="ON" onclick="check_possible_using(3);" class="buttons"> 
1293:             Diffuseness of Re.Vol.</td>
1294:           <td nowrap><input type="checkbox" name="FIT6" value="ON" onclick="check_possible_using(6);" class="buttons"> 
1295:             Diffus. of Re.Surf.</td>
1296:           <td nowrap><input type="checkbox" name="FIT9" value="ON" onclick="check_possible_using(9);" class="buttons"> 
1297:             Diffuseness of Im.Vol.</td>
1298:           <td nowrap><input type="checkbox" name="FIT12" value="ON" onclick="check_possible_using(12);" class="buttons"> 
1299:             Diffus. of Im.Surf.</td>
1300:         </tr>
1304:         </tr>
1305:         <tr>
1306:           <td nowrap><input type="checkbox" name="FIT13" value="ON" onclick="check_possible_using(13);" class="buttons"> 
1307:             Real part</td>
1308:           <td nowrap><input type="checkbox" name="FIT15" value="ON" onclick="check_possible_using(15);" class="buttons"> 
1309:             Radius</td>
1310:           <td nowrap colspan="2"><input type="checkbox" name="FIT17" value="ON" onclick="check_possible_using(17);" class="buttons"> 
1311:             Radius of the Coulomb Potential</td>
1312:         </tr>
1313:         <tr>
1314:           <td><input type="checkbox" name="FIT14" value="ON" onclick="check_possible_using(14);" class="buttons"> 
1315:             Imaginary part</td>
1316:           <td nowrap><input type="checkbox" name="FIT16" value="ON" onclick="check_possible_using(16);" class="buttons"> 
1317:             Diffuseness</td>
1318:           <td colspan=2><i>Folding potential</i></td>
1320:         <tr>
1321:           <td colspan=2>&nbsp;</td>
1322:           <td><input type="checkbox" name="FIT18" value="ON" onclick="check_possible_using(18);" class="buttons"> 
1323:             N<sub>Re</sub></td>
1324:           <td nowrap><input type="checkbox" name="FIT19" value="ON" onclick="check_possible_using(19);" class="buttons"> 
1325:             N<sub>Im</sub></td>
1326:         </tr>
```

### webnrv/elastic_scattering_JS HTTP keys

`A`, `A_PROJ`, `A_TARG`, `B1`, `BMAX`, `CANCEL`, `CLEAR`, `COMMAND`, `DATA`, `DEF_PROJ`, `DEF_TARG`, `DRAW`, `DTHETA`, `E1`, `E2`, `ED_FNAME`, `ENERGY`, `EXPLOAD`, `FIT_ACCUR`, `FIT_NPAR`, `FIT_P1`, `FIT_P2`, `FIT_P3`, `FIT_P4`, `FIT_P5`, `FIT_STEPS`, `FOLD_NI`, `FOLD_NR`, `FOLD_PROJ_DENTYPE_N`, `FOLD_V1`, `IMPORT`, `IMPOT_TYPE`, `IM_SURF_A`, `IM_SURF_R`, `IM_SURF_R0`, `IM_SURF_W0`, `IM_VOL_A`, `IM_VOL_R`, `IM_VOL_R0`, `IM_VOL_W0`, `INERT_PROJ`, `INERT_TARG`, `INIT`, `LCUT`, `LMAX`, `LOAD`, `MODEL`, `NB`, `NI`, `NR`, `ORDER`, `PF_COUL_R`, `PF_COUL_R0`, `PF_PROX_B`, `PF_SURF_A`, `PF_SURF_R`, `PF_SURF_R0`, `PF_SURF_V0`, `PF_TYPE`, `PF_VOL_A`, `PF_VOL_R`, `PF_VOL_R0`, `PF_VOL_V0`, `REACTION`, `RELCODE`, `RMAX`, `RR_PROJ`, `RR_TARG`, `R_PROJ`, `R_TARG`, `SAVE`, `SO_A`, `SO_R`, `SO_R0`, `SO_V0`, `SO_W0`, `SPIN`, `SPIN2`, `STEP`, `SUBMIT`, `SYSTEM`, `SYSTEM_ENERGY`, `T1`, `TMAX`, `VALUES`, `VIEWPOINT`, `Z`, `Z_PROJ`, `Z_TARG`, `code`, `ecm`, `elab`, `id`, `lmax`, `omp`, `step`, `what`

Подписи FIT1..17 (контекст исходной формы):

```text
1340:         </tr>
1341:         <tr>
1342:           <td nowrap><input type="checkbox" name="FIT1" value="ON" onclick="check_possible_using(1);" class="buttons"> 
1343:             Depth of Real Vol.</td>
1344:           <td nowrap><input type="checkbox" name="FIT4" value="ON" onclick="check_possible_using(4);" class="buttons"> 
1345:             Depth of Real Surf.</td>
1346:           <td nowrap><input type="checkbox" name="FIT7" value="ON" onclick="check_possible_using(7);" class="buttons"> 
1347:             Depth of Imag. Vol.&nbsp;</td>
1348:           <td nowrap><input type="checkbox" name="FIT10" value="ON" onclick="check_possible_using(10);" class="buttons"> 
1349:             Depth of Imag. Surf.&nbsp;</td>
1350:         </tr>
1351:         <tr>
1352:           <td nowrap><input type="checkbox" name="FIT2" value="ON" onclick="check_possible_using(2);" class="buttons"> 
1353:             Radius of Real Vol.</td>
1354:           <td nowrap><input type="checkbox" name="FIT5" value="ON" onclick="check_possible_using(5);" class="buttons"> 
1355:             Radius of Real Surf.&nbsp;</td>
1356:           <td nowrap><input type="checkbox" name="FIT8" value="ON" onclick="check_possible_using(8);" class="buttons"> 
1357:             Radius of Imag. Vol.</td>
1358:           <td nowrap><input type="checkbox" name="FIT11" value="ON" onclick="check_possible_using(11);" class="buttons"> 
1359:             Radius of Imag. Surf.</td>
1360:         </tr>
1361:         <tr>
1362:           <td nowrap><input type="checkbox" name="FIT3" value="ON" onclick="check_possible_using(3);" class="buttons"> 
1363:             Diffuseness of Re.Vol.</td>
1364:           <td nowrap><input type="checkbox" name="FIT6" value="ON" onclick="check_possible_using(6);" class="buttons"> 
1365:             Diffus. of Re.Surf.</td>
1366:           <td nowrap><input type="checkbox" name="FIT9" value="ON" onclick="check_possible_using(9);" class="buttons"> 
1367:             Diffuseness of Im.Vol.</td>
1368:           <td nowrap><input type="checkbox" name="FIT12" value="ON" onclick="check_possible_using(12);" class="buttons"> 
1369:             Diffus. of Im.Surf.</td>
1370:         </tr>
1374:         </tr>
1375:         <tr>
1376:           <td nowrap><input type="checkbox" name="FIT13" value="ON" onclick="check_possible_using(13);" class="buttons"> 
1377:             Real part</td>
1378:           <td nowrap><input type="checkbox" name="FIT15" value="ON" onclick="check_possible_using(15);" class="buttons"> 
1379:             Radius</td>
1380:           <td nowrap colspan="2"><input type="checkbox" name="FIT17" value="ON" onclick="check_possible_using(17);" class="buttons"> 
1381:             Radius of the Coulomb Potential</td>
1382:         </tr>
1383:         <tr>
1384:           <td><input type="checkbox" name="FIT14" value="ON" onclick="check_possible_using(14);" class="buttons"> 
1385:             Imaginary part</td>
1386:           <td nowrap><input type="checkbox" name="FIT16" value="ON" onclick="check_possible_using(16);" class="buttons"> 
1387:             Diffuseness</td>
1388:           <td colspan=2><i>Folding potential</i></td>
1390:         <tr>
1391:           <td colspan=2>&nbsp;</td>
1392:           <td><input type="checkbox" name="FIT18" value="ON" onclick="check_possible_using(18);" class="buttons"> 
1393:             N<sub>Re</sub></td>
1394:           <td nowrap><input type="checkbox" name="FIT19" value="ON" onclick="check_possible_using(19);" class="buttons"> 
1395:             N<sub>Im</sub></td>
1396:         </tr>
```

## Приложение D. Точки расчётного вызова CURRENT

### app/api/routes.py

```text
15: from app.services.adaptive_optical_workflow import run_adaptive_optical_workflow, get_optical_workflow
69: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering, calculate_potential_preview
991: result = run_adaptive_optical_workflow(**payload)
1016: result = run_adaptive_optical_workflow(**payload)
1091: result=calculate_elastic_scattering(safe_req)
1144: calculation = calculate_elastic_scattering(payload)
```

### app/services/adaptive_optical_workflow.py

```text
9: from app.services.fit_strategy import analyse_parameter_sensitivity, build_fit_stages
21: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
297: result = calculate_elastic_scattering(candidate)
338: refined = calculate_elastic_scattering(refined_input)
465: def run_adaptive_optical_workflow(
832: sensitivity = analyse_parameter_sensitivity(
```

### app/services/fit_strategy.py

```text
8: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
46: def analyse_parameter_sensitivity(
72: baseline = calculate_elastic_scattering(base_input)
96: trial = calculate_elastic_scattering(base_input.model_copy(update=changed))
```

### app/services/job_queue.py

```text
294: from app.services.adaptive_optical_workflow import run_adaptive_optical_workflow
303: return run_adaptive_optical_workflow(
311: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
313: result=calculate_elastic_scattering(OpticalModelInput(**payload)); ctx.update(95,'saving','Preparing the result'); return result
319: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
328: calc=calculate_elastic_scattering(inp); results.append({'dataset_id':frame.get('id'),'system':f'{projectile} + {target}','result':calc})
```

### app/services/optical_model.py

```text
950: def calculate_once(inp: OpticalModelInput, overrides: dict[str, float] | None = None, angles: np.ndarray | None = None) -> dict[str, Any]:
1261: def calculate_elastic_scattering(inp: OpticalModelInput) -> dict[str, Any]:
1284: initial = calculate_once(inp, angles=calculation_angles)
1647: trial = calculate_once(inp, overrides=values, angles=angles)
1665: def parallel_jacobian(x: np.ndarray) -> np.ndarray:
1734: fit = least_squares(
1736: jac=parallel_jacobian,
1764: after = calculate_once(inp, overrides=fitted_potential, angles=calculation_angles)
```

### app/services/orchestrator.py

```text
6: from app.services.adaptive_optical_workflow import run_adaptive_optical_workflow
118: workflow = run_adaptive_optical_workflow(
396: workflow = run_adaptive_optical_workflow(
```

### app/services/run_manager.py

```text
134: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
135: result = calculate_elastic_scattering(OpticalModelInput(**inputs))
```

### app/services/systematics.py

```text
314: calculation = calculate_once(model_input, angles=series.angles)
```

### app/services/validation.py

```text
8: from app.services.optical_model import OpticalModelInput, calculate_elastic_scattering
40: result = calculate_elastic_scattering(payload)
65: result = calculate_elastic_scattering(model_input.model_copy(update={"fit": False}))
```

## Приложение E. Примеры фактических файлов (существующие, не новые расчёты)

Примеры не объявляются согласованным эталонным запуском: в старой пользовательской папке могли смешиваться задания.

### Scripts/users/0/elastic.txt

```text
0
*** nuc[14] ***
2
3
1.2
1
6
14
1.2
1
72
59.294
```

### Scripts/users/191/elastic2.txt

```text
//---------------Reaction-----------------
6 12 4 9  # Z1 A1 Z2 A2
108 #Elab (MeV)
//--------------Densities-----------------
0 -0.55 0.534 0 # type R a w: projectile neutron density
0 -0.55 0.534 0 # type R a w: projectile proton density
0 -1.012 0.464 0 # type R a w: target neutron density
0 -1.012 0.464 0 # type R a w: target proton density
//--------------Interaction---------------
8 1 11061.625 0.25 -2537.5 0.40 0.003 -592.0 0.2963 3.2998 2.3180 2.0 # real OM potential
8 0.5 0 0 0 0 0 0 0 # imag OM potential
0 2.403 1.971 0.59 # real S-O: type V0_SO Rv_SO av_SO
```

### Scripts/users/0/expdata.els

```text
2 3 6 14                 /Z1 A1 Z2 A2/
72 lab                   /Energy  lab or cm/
cm                       /lab or cm  for angles/
ratio                    /mbarn or ratio (to the Rutherford cross-section)/
53                       /Number of the points/
*angle (deg)* *cross-section*  *error (%)*
  9.00         1.52       5.0
 11.00         1.50       5.0
 12.80         0.78       5.0
 14.60         0.19      10.0
 16.40         0.34      10.0
 18.20         0.63      10.0
```

### Scripts/users/0/crsect.dat

```text
179
1.000000  8.521695e+06  1.058121e+07  1.159323e+05  0.000000e+00
2.000000  4.383322e+05  6.306562e+05  1.752487e+04  0.000000e+00
3.000000  7.213655e+04  1.196970e+05  6.655922e+03  0.000000e+00
4.000000  2.290283e+04  3.655588e+04  3.327067e+03  0.000000e+00
5.000000  1.186075e+04  1.446614e+04  1.902802e+03  0.000000e+00
6.000000  7.922341e+03  6.727385e+03  1.181260e+03  0.000000e+00
7.000000  5.712504e+03  3.488333e+03  7.754867e+02  0.000000e+00
8.000000  4.097811e+03  1.954511e+03  5.303096e+02  0.000000e+00
9.000000  2.826548e+03  1.159861e+03  3.741424e+02  0.000000e+00
10.000000  1.840550e+03  7.193271e+02  2.705421e+02  0.000000e+00
11.000000  1.112951e+03  4.619928e+02  1.995400e+02  0.000000e+00
```

### Scripts/users/0/smatrix.dat

```text
40
  0.00 -0.23364791 0.08837739 -0.23364791 0.08837739
  1.00 -0.05505944 0.23724270 -0.05505944 0.23724270
  2.00 0.13466889 0.19417657 0.13466889 0.19417657
  3.00 0.22103631 0.02003217 0.22103631 0.02003217
  4.00 0.12710340 -0.16060328 0.12710340 -0.16060328
  5.00 -0.06503023 -0.16783080 -0.06503023 -0.16783080
  6.00 -0.14579423 -0.01687422 -0.14579423 -0.01687422
  7.00 -0.08725425 0.14275675 -0.08725425 0.14275675
  8.00 0.04877990 0.23727940 0.04877990 0.23727940
  9.00 0.19668357 0.24845859 0.19668357 0.24845859
 10.00 0.31345963 0.21115255 0.31345963 0.21115255
```

### Scripts/users/0/fitpar0.txt

```text
0  number of fitted params
0  number of fitting step
0.0   chi^2
0.0   chi^2/Npoints
1062.589224   (mb) Reactin Cross Section
1696.951764   (mb) Total reaction cross section
634.680885   (mb) Elastic scattering cross section
```

### Scripts/users/1005/fitpar1.txt

```text
2  number of fitted params
50  number of fitting step
1 -197.100006  V   o (vol)
2 0.778329  r V o (vol)
11005.816512   chi^2
207.656915   chi^2/Npoints
1904.861425   (mb) Reactin Cross Section
3385.228933   (mb) Total reaction cross section
1459.074630   (mb) Elastic scattering cross section
```

### Scripts/users/0/partial0.dat

```text
196
0.000 0.000000e+00 0.000000e+00
 0.200 -5.348428e-02 -2.957742e-01
 0.300 -6.867871e-02 -3.721758e-01
 0.400 -7.290948e-02 -3.796553e-01
 0.500 -6.573502e-02 -3.182816e-01
 0.600 -4.845535e-02 -2.004428e-01
 0.700 -2.378490e-02 -4.782064e-02
 0.800  4.656852e-03  1.130417e-01
 0.900  3.293310e-02  2.556067e-01
 1.000  5.735384e-02  3.577221e-01
 1.100  7.493338e-02  4.048073e-01
```

## Проверка документа

Проверено наличие основных разделов, 142 файлов в описи, всех четырёх dialog-версий, дополнительного run_OM и 3D/partial-пути. Исходники не изменялись; создан только этот Markdown-документ. Исполняемые файлы не запускались. Статическая полнота относится к исследованному корпусу, не к внутренним обращениям EXE.
