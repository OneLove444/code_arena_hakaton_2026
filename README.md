# CodeArena

Мини-платформа для соревнования алгоритмов: регистрация задач и решений, проверка корректности, профилирование, оценка сложности и рейтинг.

Объединяет идеи LeetCode, pytest и инструментов профилирования. Код решений запускается **в отдельных процессах** с таймаутом - зависшее решение не блокирует остальные. Это не полноценная песочница: предполагается доверенный код участников хакатона.

## Аналитика

В активированном окружении выполните `python -m pip install -e ".[dev]"`, затем
`python -m codearena.reporting --trusted-uploads`. Откройте http://127.0.0.1:8000.

Без флага `--trusted-uploads` доступны история и отчёты. С флагом доступны два режима.
«Быстрая проверка» запускает одну функцию через `ProcessExecutor` без записи в рейтинг.
«Новый эксперимент» использует `Arena.run` для сравнения решений с эталоном и сохраняет результат.

В разделе «Новый эксперимент» введите эталон или выберите его файл .py.
Введите функции в редакторе и при желании добавьте файлы .py. Лимит на запуск составляет 12 решений из всех источников. Используйте разные имена функций и сигнатуру эталона.
Поддерживаются обычные функции и декораторы CodeArena. Приватные вспомогательные функции начинайте с подчёркивания.
Выберите размеры, число тестов на размер, таймаут, повторы, seed и вес времени.
К граничным тестам добавятся случайные. На весь запуск отведено 180 секунд.

Загрузка Python доступна на локальном адресе. Используйте только доверенные файлы.
Импорт и запуск проходят в отдельном процессе с правами текущего пользователя.
Исходные файлы временные, в истории сохраняется результат.

По умолчанию страница показывает историю из `.arena/history.db`. Для другой базы передайте реализацию
`codearena.storage.RunStorage` в `Arena(storage=store)` и `create_app(storage=store)` из
`codearena.reporting.web`. Адаптер `ExperimentStorage(store)` использует тот же объект.

Для первого запуска выполните
`python examples/sorting_contest.py` из корня проекта или загрузите JSON до 8 МБ.
Поддерживаются результаты `codearena.storage.export_json(run)` и
`codearena.reporting.dashboard.JsonReporter().render(experiment)`.

Ползунок задаёт вес времени на максимальном размере входа. Остаток приходится
на пиковую память. Нажмите «Применить», затем скачайте HTML с графиками или JSON.
Исходная запись останется в истории. Для проверки модуля аналитики используйте
`make lint`, для форматирования `make format`.

## Быстрый старт

```bash
python -m pip install -e ".[dev]"
python examples/sorting_contest.py
python -m pytest tests -v
```

На Windows, если команда `python` не находится: `py -3 -m pip install -e ".[dev]"` и `py -3 examples/sorting_contest.py`.

Пример из условия:

```python
from codearena import Arena

arena = Arena()

@arena.task
def sorting(data):
    return sorted(data)

@arena.solution(task="sorting")
def bubble_sort(data):
    ...

@arena.solution(task="sorting")
def quick_sort(data):
    ...

arena.run(task="sorting", sizes=[100, 1000, 10000],
          timeout=5, repeats=3)
arena.report()
```

`arena.report()` печатает таблицу в консоль и сохраняет HTML-отчёт в `reports/<task>.html` (графики времени и памяти, пересчёт рейтинга по весам).

## Что умеет фреймворк

| Модуль | Назначение |
|---|---|
| `arena.py` / `registry.py` | Задачи, решения, декораторы, проверка сигнатур, `discover()` |
| `generator.py` | Случайные и граничные тесты по аннотациям типов, `seed` |
| `shrinker.py` | Поиск минимального контрпримера |
| `execution/executor.py` | ProcessExecutor управляет процессами и таймаутами для Arena и загрузок через веб-интерфейс |
| `executor.py` | Параллельная проверка решений и адаптер для API Arena, профилировщика и минимизатора |
| `profiler.py` / `complexity.py` | Время, пиковая память Python-аллокаций, оценка O(…) |
| `ranking.py` / `storage.py` / `dashboard.py` | Веса метрик, SQLite-история, HTML-отчёт |

Некорректные решения (ошибка, таймаут, расхождение с эталоном) **не входят** в основной рейтинг.

Кастомный генератор тестов:

```python
@arena.generator(task="sorting")
def gen_sorting(size, rng):
    return [rng.randint(-50, 50) for _ in range(size)]
```

Автообнаружение решений в директории:

```python
from codearena import solution

@solution(task="sorting")
def insertion_sort(data: list[int]) -> list[int]:
    ...

# в основном скрипте
arena.discover("examples/extra_solutions")
```

## Демо на защите

`examples/sorting_contest.py` регистрирует пять реализаций сортировки:

1. **merge_sort** - правильная и быстрая
2. **bubble_sort** - правильная, но медленная
3. **memory_hog_sort** - правильная, но прожорливая по памяти
4. **buggy_sort** - теряет дубликаты; shrinker сжимает контрпример
5. **infinite_sort** - бесконечный цикл; процесс убивается по таймауту

## Структура

```
codearena/
├── arena.py
├── registry.py
├── generator.py
├── shrinker.py
├── executor.py
├── profiler.py
├── complexity.py
├── ranking.py
├── storage.py
└── dashboard.py
tests/
examples/
```

На Windows решения нужно объявлять на уровне модуля, а `arena.run()` вызывать внутри `if __name__ == "__main__":` - так требует `multiprocessing` со start method `spawn`.


## Контракты для пяти участников

Публичный `codearena.Arena` — это же класс, что и `codearena.core.arena.Arena`.
`Arena.run()` собирает канонический `Experiment` (`arena.last_experiment`) через модули
`testing`, `execution` и `analysis`, затем конвертирует его в `RunResult` для отчётов
и SQLite. У задачи есть `input_schema` и `allow_mutation`; независимость входов эталона
и решений гарантируется копией `TestCase` перед каждым запуском.

Из корня репозитория выполните `python examples/sorting_contest.py`.
Проверка контрактов и демо — `python -m unittest discover -s tests -p test_integration.py`.

| Участник | Модуль | Что реализовано |
| --- | --- | --- |
| 1 | core | Arena, Registry, схемы, регистрация плагинов, сборка Experiment |
| 2 | testing | TestGenerator, стратегии, CorrectnessChecker, свойства и Shrinker |
| 3 | execution | ProcessExecutor, Worker, лимиты, таймауты и повторные проверки |
| 4 | analysis | Profiler, Benchmark, ComplexityAnalyzer и AdaptiveTesting |
| 5 | reporting | SQLiteStorage, рейтинг, Парето, регрессии, объяснения и отчёты |

Общие типы находятся в [common/models.py](codearena/common/models.py), статусы в [common/enums.py](codearena/common/enums.py).

1. Registry хранит Task и Solution. Arena преобразует параметры run в RunConfig и передаёт `task.allow_mutation` исполнителю.
2. TestGenerator(task, seed).generate(size) возвращает TestCase с id, category, size и seed. Исполнитель вызывает function(*case.args, **case.kwargs) на копии входа. Эталон запускается отдельно как Solution.
3. SUCCESS исполнителя означает завершение без ошибки. Checker сохраняет исходный ExecutionResult и выставляет итоговый CheckResult.status. При отсутствии эталона используются свойства.
4. Shrinker получает предикат, повторяющий проверку той же ошибки; ожидаемый и фактический ответы пересчитываются на уменьшенном входе. Для корректных решений Benchmark/Profiler измеряют время и память отдельно. Сложность оценивается по одной паре решения и категории.
5. Arena собирает Experiment. Ключи counterexamples и worst_cases — идентификаторы решений. `RunResult` — представление того же эксперимента для HTML и истории.

### Запуск Python-файла через браузер

Запустите локальный сервер командой `python -m codearena.reporting --trusted-uploads`
и откройте http://127.0.0.1:8000. Введите код функции или выберите доверенный файл участника, затем укажите
имя функции и аргументы в JSON. Например, для файла с функцией
`def solve(data): return sorted(data)` передайте `[[3, 1, 2]]` и `{}`.
На странице появятся статус, возвращённое значение или ошибка, а также вывод
`print` завершившегося вызова. Лимит включает загрузку модуля. Его можно изменить от 0,1 до 30 секунд, по умолчанию 3 секунды. Дочерний процесс имеет права локального пользователя. Запускайте этот
режим только для доверенных файлов на своём компьютере.

В соревновании и быстрой проверке изменение аргументов по умолчанию запрещено
(`INPUT_MUTATION`). Для сортировки на месте включите «Разрешить изменение
аргументов» или зарегистрируйте задачу с `allow_mutation=True`. Та же настройка
применяется при профилировании. При `repeats >= 2` соревнование сравнивает
повторные выполнения решения на одном входе. Расхождение даёт
`NON_DETERMINISTIC` и исключает решение из рейтинга.

На Linux параметр `Arena.run(memory_limit=256 * 1024**2)` ограничивает адресное
пространство дочернего процесса в байтах. В веб-формах лимит задаётся в МиБ.
Пустое поле оставляет системный лимит. При превышении заданного лимита
и возникновении `MemoryError` отчёт показывает `MEMORY_LIMIT_EXCEEDED`.
