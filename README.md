# CodeArena

Мини-платформа для соревнования алгоритмов: регистрация задач и решений, проверка корректности, профилирование, оценка сложности и рейтинг.

Объединяет идеи LeetCode, pytest и инструментов профилирования. Код решений запускается **в отдельных процессах** с таймаутом — зависшее решение не блокирует остальные. Это не полноценная песочница: предполагается доверенный код участников хакатона.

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
| `executor.py` | Изолированные процессы, таймауты, параллельная проверка |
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

1. **merge_sort** — правильная и быстрая
2. **bubble_sort** — правильная, но медленная
3. **memory_hog_sort** — правильная, но прожорливая по памяти
4. **buggy_sort** — теряет дубликаты; shrinker сжимает контрпример
5. **infinite_sort** — бесконечный цикл; процесс убивается по таймауту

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

На Windows решения нужно объявлять на уровне модуля, а `arena.run()` вызывать внутри `if __name__ == "__main__":` — так требует `multiprocessing` со start method `spawn`.


## Контракты для пяти участников

Публичный `codearena.Arena` запускает соревнования. Шаблон `codearena.core.arena.Arena`
описывает будущий API. Параметры `input_schema` и `allow_mutation` пока есть только
в шаблоне. Модели из `common` используются в демо, рабочий движок возвращает `RunResult`.

Из корня репозитория выполните `python3 -m codearena.demo` и откройте `demo.html`.
Проверка контрактов и демо — `python3 -m unittest discover -s tests -p test_integration.py`.

| Участник | Модуль | Что реализовать |
| --- | --- | --- |
| 1 | core | Arena, Registry, схемы, регистрацию плагинов и сборку Experiment |
| 2 | testing | TestGenerator, стратегии, CorrectnessChecker, свойства и Shrinker |
| 3 | execution | ProcessExecutor, Worker, лимиты, таймауты и повторные проверки |
| 4 | analysis | Profiler, Benchmark, ComplexityAnalyzer и AdaptiveTesting |
| 5 | reporting | SQLiteStorage, рейтинг, Парето, регрессии, объяснения и отчёты |

Общие типы находятся в [common/models.py](codearena/common/models.py), статусы в [common/enums.py](codearena/common/enums.py).
Методы с `NotImplementedError` — точки реализации. Пример данных для работы без других модулей даёт `codearena.demo.mock_experiment()`.

1. Registry хранит Task и Solution. Arena преобразует параметры run в RunConfig и передаёт task.allow_mutation исполнителю.
2. TestGenerator(task, seed).generate(size) возвращает TestCase. Исполнитель вызывает function(*case.args, **case.kwargs). Эталон запускается отдельно как Solution.
3. SUCCESS исполнителя означает завершение без ошибки. Checker сохраняет исходный ExecutionResult и выставляет итоговый CheckResult.status. При отсутствии эталона используются свойства. Адаптер свойства для одного аргумента вызывает функцию с case.args[0] и output.
4. Shrinker получает предикат, повторяющий проверку той же ошибки. Для корректных решений время и память измеряются отдельно. Время в секундах, память в байтах. Сложность оценивается по одной паре решения и категории на разных размерах.
5. Arena собирает Experiment. Ключи counterexamples и worst_cases — идентификаторы решений. Reporter.render возвращает текст отчёта.
