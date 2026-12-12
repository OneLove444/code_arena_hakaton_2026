import io
import re

import pytest

from codearena.reporting.web import create_app


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "history.db", trusted_uploads=True).test_client()


def upload(client, source, **fields):
    token = re.search(rb'name="token" value="([^"]+)"', client.get("/").data)[1].decode()
    data = {
        "token": token,
        "solution": (io.BytesIO(source.encode()), "solution.py"),
        "entrypoint": "solve",
        "args": "[[3,1,2]]",
        "kwargs": "{}",
    }
    return client.post("/execute", data={**data, **fields})


def test_upload_runs_and_captures_output(client):
    response = upload(
        client,
        "def solve(data, *, reverse):\n print('hello')\n return sorted(data, reverse=reverse)",
        kwargs='{"reverse":true}',
    )
    assert response.status_code == 200
    assert (
        b"SUCCESS" in response.data and b"[3, 2, 1]" in response.data and b"hello" in response.data
    )


@pytest.mark.parametrize(
    "source, expected",
    [
        ("while True: pass", b"TIME_LIMIT_EXCEEDED"),
        ("def solve(data):\n while True: pass", b"TIME_LIMIT_EXCEEDED"),
        ("def solve(:", b"SyntaxError"),
        ("x = 1", b"RUNTIME_ERROR"),
        ("def solve(x): return x.sort()", b"INPUT_MUTATION"),
    ],
)
def test_failure_does_not_stop_dashboard(client, source, expected):
    response = upload(client, source)
    assert response.status_code == 200 and expected in response.data
    assert client.get("/").status_code == 200


def test_bad_request(client):
    assert upload(client, "", args="{}").status_code == 400
    assert upload(client, "", entrypoint="").status_code == 400
    assert upload(client, "", solution=(io.BytesIO(b""), "x.json")).status_code == 400
    assert upload(client, "", token="incorrect").status_code == 403


def test_local_opt_in(tmp_path, client):
    default = create_app(tmp_path / "default.db").test_client()
    assert b'action="/execute' not in default.get("/").data
    assert default.post("/execute").status_code == 403
    assert client.post("/execute", environ_base={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403


def test_same_policy_for_both_upload_modes(tmp_path, client):
    readonly = create_app(tmp_path / "readonly.db").test_client()
    assert b'href="/new"' not in readonly.get("/").data
    assert readonly.get("/new").status_code == 403
    assert readonly.post("/new").status_code == 403
    assert client.get("/new", environ_base={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    assert client.post("/new", data={"token": "bad"}).status_code == 403


def test_inline_call(client):
    token = re.search(rb'name="token" value="([^"]+)"', client.get("/").data)[1].decode()
    data = dict(
        token=token,
        code="def solve(a, b=1): return a + b",
        entrypoint="solve",
        args="[40]",
        kwargs='{"b":2}',
        timeout="5",
    )
    response = client.post("/execute", data=data)
    assert "SUCCESS" in response.text and "<pre>42</pre>" in response.text
    assert client.post("/execute", data={**data, "timeout": "nan"}).status_code == 400


def test_quick_check_honors_task_mutation_option(client):
    response = upload(client, "def solve(x): x.sort(); return x", allow_mutation="on")
    assert b"SUCCESS" in response.data


@pytest.mark.parametrize("allowed,status", [(False, "INPUT_MUTATION"), (True, "SUCCESS")])
def test_web_contest_and_manual_agree(client, allowed, status):
    policy = {"allow_mutation": "on"} if allowed else {}
    code = "def solve(data: list[int]): data.sort(); return data"
    manual = upload(client, code, **policy)
    assert status.encode() in manual.data
    token = re.search(rb'name="token" value="([^"]+)"', client.get("/new").data)[1].decode()
    response = client.post(
        "/new",
        data=dict(
            task="sort",
            source="def ref(data: list[int]): return sorted(data)",
            candidate=code,
            sizes="8",
            timeout="3",
            repeats="2",
            cases="1",
            seed="42",
            speed="50",
            token=token,
            **policy,
        ),
    )
    assert response.status_code == 303, response.text
    report = client.get(response.location + "&download=json").get_json()
    assert report["solutions"][0]["status"] == status
    assert report["solutions"][0]["eligible"] is allowed
