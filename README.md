# CodeArena

Каркас для параллельной разработки на Python 3.10+. Работает только демо на фиксированных данных.
Из корня репозитория выполните `python3 -m codearena.demo` и откройте `demo.html`.
Проверка контрактов и демо — `python3 -m unittest discover -s tests`.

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
