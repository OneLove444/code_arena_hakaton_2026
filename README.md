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
