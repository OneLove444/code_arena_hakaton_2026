import base64
import json
import math
import secrets
from copy import deepcopy
from io import BytesIO
from pathlib import Path

from flask import Flask, Response, abort, redirect, request
from jinja2 import Environment, FileSystemLoader
from matplotlib.figure import Figure

from ..common.models import RunConfig, TestCase
from ..execution.upload import execute_file
from ..ranking import TimeMetric, apply_ranking
from ..registry import RunResult
from ..storage import RunStorage, Storage, export_json, import_json
from .runner import execution_options, run_files

templates = Environment(
    loader=FileSystemLoader(Path(__file__).with_name("templates")), autoescape=True
)
colors = ["#067762", "#c63b4d", "#e0742d", "#3676c8", "#cb4872", "#73459e"]


def chart(run, metric):
    figure = Figure(figsize=(5, 2.45), dpi=150, layout="constrained")
    ax = figure.subplots()
    for i, solution in enumerate(run.solutions):
        points = sorted(solution.profile, key=lambda p: p.size)
        if points:
            ax.plot(
                [p.size for p in points],
                [getattr(p, metric) for p in points],
                color=colors[i % len(colors)],
                marker="o",
                markersize=4,
                linewidth=2,
            )
    ax.set_xlabel("Размер входа", color="#64718a", fontsize=9)
    ax.tick_params(colors="#64718a", labelsize=8, length=0, pad=6)
    ax.grid(axis="y", color="#e5e9f2")
    ax.spines[:].set_visible(False)
    ax.set_ylim(bottom=0)
    buffer = BytesIO()
    figure.savefig(buffer, format="png")
    return base64.b64encode(buffer.getvalue()).decode()


def number(value):
    return f"{value:.4g}" if value is not None and math.isfinite(value) else "н/д"


def render_report(run: RunResult | None, **context) -> str:
    ranked = [s for s in run.solutions if s.rank] if run else []
    return templates.get_template("report.html").render(
        run=run,
        ranked=ranked,
        chart=chart,
        colors=colors,
        time=TimeMetric().compute,
        number=number,
        **context,
    )


def create_app(
    path=".arena/history.db",
    initial=None,
    *,
    storage: RunStorage | None = None,
    trusted_uploads=False,
):
    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=8 * 1024 * 1024, TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"]
    )
    if storage is None:
        storage = Storage(path)
    upload_token = secrets.token_urlsafe(32)

    def can_execute():
        return trusted_uploads and request.remote_addr in ("127.0.0.1", "::1")

    @app.before_request
    def check_upload():
        if request.endpoint not in ("experiment", "execute_upload"):
            return
        if not can_execute():
            abort(403)
        if request.method == "POST" and not secrets.compare_digest(
            request.form.get("token", "").encode(), upload_token.encode()
        ):
            abort(403)

    @app.after_request
    def protect(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/new", methods=["GET", "POST"])
    def experiment():
        error = None
        if request.method == "POST":
            try:
                result = run_files(request.form, request.files)
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(f"/?run={storage.save(result)}", code=303)
        return templates.get_template("new.html").render(
            token=upload_token, error=error, form=request.form, online=True
        ), 400 if error else 200

    def page(error=None, execution=None):
        history = storage.list_runs(limit=-1)
        current = 0 if initial or not history else history[0]["id"]
        try:
            run_id = int(request.args.get("run", current))
            run = deepcopy(storage.load(run_id) if run_id else initial)
            speed = request.args.get("speed")
            if run and speed is not None:
                weight = int(speed) / 100
                if not 0 <= weight <= 1:
                    abort(400)
                apply_ranking(run, {"time": weight, "memory": 1 - weight})
        except (ValueError, KeyError, OverflowError):
            abort(400)
        fmt = request.args.get("download")
        if run and fmt:
            if fmt not in ("html", "json"):
                abort(400)
            body = render_report(run) if fmt == "html" else export_json(run)
            return Response(
                body,
                mimetype="text/html" if fmt == "html" else "application/json",
                headers={"Content-Disposition": f"attachment; filename=run-{run_id}.{fmt}"},
            )
        return render_report(
            run,
            online=True,
            history=history,
            initial=initial,
            run_id=run_id,
            speed=speed,
            error=error,
            upload_token=upload_token if can_execute() else None,
            execution=execution,
            manual=request.endpoint == "execute_upload",
            fields=request.form,
        )

    @app.get("/")
    def index():
        return page()

    @app.post("/import")
    def upload():
        try:
            run = import_json(request.files["report"].read())
            run_id = storage.save(run)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            return page(
                "Проверьте файл. Нужен JSON одного запуска CodeArena с задачей и решениями."
            ), 400
        return redirect(f"/?run={run_id}", code=303)

    @app.post("/execute")
    def execute_upload():
        file = request.files.get("solution")
        source = request.form.get("code", "").encode()
        if file and file.filename:
            if not file.filename.lower().endswith(".py"):
                return page("Выберите файл .py."), 400
            source = file.read()
        if not source.strip():
            return page("Введите функцию или выберите файл."), 400
        try:
            timeout = float(request.form.get("timeout", "3"))
            if not 0.1 <= timeout <= 30:
                raise ValueError
        except ValueError:
            return page("Укажите лимит от 0,1 до 30 секунд."), 400
        try:
            args = json.loads(request.form.get("args", "[]"))
            kwargs = json.loads(request.form.get("kwargs", "{}"))
            if not isinstance(args, list) or not isinstance(kwargs, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return page(
                "Введите аргументы по порядку в массиве JSON. Параметры по имени укажите в объекте JSON."
            ), 400
        entrypoint = request.form.get("entrypoint", "").strip()
        if not entrypoint.isidentifier():
            return page("Проверьте имя функции."), 400
        case = TestCase("web", tuple(args), kwargs, "manual", len(args), 0)
        try:
            config = RunConfig(timeout=timeout, **execution_options(request.form))
        except ValueError as exc:
            return page(str(exc)), 400
        result = execute_file(source, entrypoint, case, config)
        return page(execution=result)

    @app.errorhandler(413)
    def too_large(error):
        return page("Файл слишком большой. Лимит загрузки 8 МБ."), 413

    return app
