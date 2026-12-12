import base64
import math
import secrets
from copy import deepcopy
from io import BytesIO
from pathlib import Path

from flask import Flask, Response, abort, redirect, request
from jinja2 import Environment, FileSystemLoader
from matplotlib.figure import Figure

from ..ranking import TimeMetric, apply_ranking
from ..registry import RunResult
from ..storage import RunStorage, Storage, export_json, import_json
from .runner import run_files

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


def create_app(path=".arena/history.db", initial=None, *, storage: RunStorage | None = None):
    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=8 * 1024 * 1024, TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"]
    )
    if storage is None:
        storage = Storage(path)
    token = secrets.token_urlsafe(32)

    @app.after_request
    def protect(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/new", methods=["GET", "POST"])
    def experiment():
        if request.remote_addr not in ("127.0.0.1", "::1"):
            abort(403)
        error = None
        if request.method == "POST":
            if request.form.get("token") != token:
                abort(403)
            try:
                result = run_files(request.form, request.files)
            except ValueError as exc:
                error = str(exc)
            else:
                return redirect(f"/?run={storage.save(result)}", code=303)
        return templates.get_template("new.html").render(
            token=token, error=error, form=request.form, online=True
        ), 400 if error else 200

    def page(error=None):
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

    @app.errorhandler(413)
    def too_large(error):
        return page("Файл слишком большой. Лимит загрузки 8 МБ."), 413

    return app
