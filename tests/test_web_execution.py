import re

import pytest

from codearena.reporting.web import create_app


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "history.db", trusted_uploads=True).test_client()


def test_only_experiment_can_run_code(client):
    page=client.get("/").text
    assert 'href="/new"' in page
    assert 'Быстрая проверка' not in page
    assert client.post("/execute").status_code == 404


def test_experiment_requires_local_opt_in(tmp_path, client):
    readonly = create_app(tmp_path / "readonly.db").test_client()
    assert b'href="/new"' not in readonly.get("/").data
    assert readonly.get("/new").status_code == 403
    assert readonly.post("/new").status_code == 403
    assert client.get("/new", environ_base={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    assert client.post("/new", data={"token": "bad"}).status_code == 403


@pytest.mark.parametrize("allowed,status", [(False, "INPUT_MUTATION"), (True, "SUCCESS")])
def test_web_contest_mutation_policy(client, allowed, status):
    policy = {"allow_mutation": "on"} if allowed else {}
    code = "def solve(data: list[int]): data.sort(); return data"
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
