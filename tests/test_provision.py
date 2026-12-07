import json
import stat
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from santa_line.config import _storage_uri
from santa_line_infra import ephemeral as provision

CREATED = {"clusterId": "test-id", "connectionString": "mongodb+srv://test:password@example.invalid/",
           "claimUrl": "https://example.invalid/claim-secret",
           "expiresAt": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(), "status": "PROVISIONING"}


def test_provision_preserves_create_credentials_and_resume(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        assert request.headers["Accept"] == "application/vnd.atlas.preview+json"
        if request.method == "POST":
            assert json.loads(request.content) == {"clusterName": "workshop"}
            return httpx.Response(201, json=CREATED)
        return httpx.Response(200, json={**CREATED, "status": "ACTIVE", "connectionString": "redacted"})
    output = tmp_path / "private.json"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provision.provision(client, output, "workshop", sleep=lambda _: None)
        assert json.loads(output.read_text())["connectionString"] == CREATED["connectionString"]
        assert stat.S_IMODE(output.stat().st_mode) == 0o600
        with pytest.raises(FileExistsError):
            provision.provision(client, output, "workshop")
        provision.provision(client, output, "workshop", resume=True, sleep=lambda _: None)
    assert [r.method for r in requests] == ["POST", "GET", "GET"]


def test_429_retry_after_and_bounded_exhaustion(tmp_path):
    responses = iter([httpx.Response(429, headers={"Retry-After": "3"}), httpx.Response(201, json={**CREATED, "status": "ACTIVE"})])
    waits = []
    with httpx.Client(transport=httpx.MockTransport(lambda _: next(responses))) as client:
        provision.provision(client, tmp_path / "retry.json", "workshop", sleep=waits.append)
    assert 3 <= waits[0] < 4
    output = tmp_path / "limited.json"
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(429, headers={"Retry-After": "600"}))) as client:
        with pytest.raises(provision.ProvisionError, match="429"):
            provision.provision(client, output, "workshop", timeout=1)
    assert not output.exists()


def test_ambiguous_post_is_not_retried_or_printed(tmp_path):
    calls = []
    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("claim-secret mongodb+srv://secret", request=request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(provision.ProvisionError) as error:
            provision.provision(client, tmp_path / "unknown.json", "workshop")
    assert len(calls) == 1 and "secret" not in str(error.value)


def test_explicit_404_does_not_leave_a_broken_credential_file(tmp_path):
    output = tmp_path / "unavailable.json"
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404))) as client:
        with pytest.raises(provision.ProvisionError, match="404"):
            provision.provision(client, output, "workshop")
    assert not output.exists()


def test_config_reads_private_file_without_overriding_uri(tmp_path, monkeypatch):
    path = tmp_path / "private.json"
    path.write_text(json.dumps(CREATED))
    monkeypatch.delenv("MONGODB_URI", raising=False)
    monkeypatch.setenv("MONGODB_EPHEMERAL_FILE", str(path))
    assert _storage_uri() == CREATED["connectionString"]
    monkeypatch.setenv("MONGODB_URI", "mongodb://localhost:27017")
    assert _storage_uri() == "mongodb://localhost:27017"


def test_startup_and_live_tests_provision_once_and_reuse_without_uri(tmp_path, monkeypatch):
    from conftest import FakeBrain
    from test_app import make_settings
    import santa_line.main as main
    from santa_line.storage import MemoryRepository
    path = tmp_path / "automatic.json"
    monkeypatch.setenv("MONGODB_EPHEMERAL_FILE", str(path))
    monkeypatch.delenv("MONGODB_URI", raising=False)
    monkeypatch.delenv("MONGODB_TEST_URI", raising=False)
    methods = []
    def handler(request):
        methods.append(request.method)
        if request.method == "POST":
            return httpx.Response(201, json={**CREATED, "status": "ACTIVE"})
        raise AssertionError("Ready credentials should be reused without another API call")
    client_class = httpx.Client
    monkeypatch.setattr(provision.httpx, "Client", lambda **kwargs: client_class(transport=httpx.MockTransport(handler), **kwargs))
    resolved = []
    def repository(settings):
        resolved.append(settings.mongodb_uri)
        return MemoryRepository()
    monkeypatch.setattr(main, "create_repository", repository)
    app = main.create_app(make_settings(), brain=FakeBrain())
    assert app.state.settings.mongodb_uri == CREATED["connectionString"]
    main.create_app(make_settings(), brain=FakeBrain())
    assert provision.resolve_test_uri(auto_provision=True) == CREATED["connectionString"]
    assert provision.resolve_test_uri() == CREATED["connectionString"]
    assert methods == ["POST"] and resolved == [CREATED["connectionString"]] * 2
    assert json.loads(path.read_text())["status"] == "ACTIVE"


def test_live_test_creates_cluster_without_env_uri(tmp_path, monkeypatch):
    monkeypatch.setenv("MONGODB_EPHEMERAL_FILE", str(tmp_path / "test-cluster.json"))
    monkeypatch.delenv("MONGODB_TEST_URI", raising=False)
    calls = []
    def handler(request):
        calls.append(request.method)
        return httpx.Response(201, json={**CREATED, "status": "ACTIVE"})
    client_class = httpx.Client
    monkeypatch.setattr(provision.httpx, "Client", lambda **kwargs: client_class(transport=httpx.MockTransport(handler), **kwargs))
    assert provision.resolve_test_uri() is None  # ordinary tests do not allocate resources
    assert provision.resolve_test_uri(auto_provision=True) == CREATED["connectionString"]
    assert calls == ["POST"]


def test_saved_provisioning_resumes_without_losing_password(tmp_path):
    path = tmp_path / "pending.json"
    path.write_text(json.dumps(CREATED))
    calls = []
    def handler(request):
        calls.append(request.method)
        return httpx.Response(200, json={**CREATED, "status": "ACTIVE", "connectionString": "redacted"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        data = provision.ensure_cluster(output=path, client=client)
    assert calls == ["GET"]
    assert data["connectionString"] == CREATED["connectionString"]
    assert json.loads(path.read_text())["status"] == "ACTIVE"


def test_paused_cluster_is_not_silently_replaced(tmp_path):
    path = tmp_path / "expired.json"
    path.write_text(json.dumps({**CREATED, "status": "ACTIVE",
                               "expiresAt": "2020-01-01T00:00:00Z"}))
    calls = []
    def handler(request):
        calls.append(request.method)
        return httpx.Response(200, json={"status": "PAUSED"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(provision.ProvisionError, match="claim link"):
            provision.ensure_cluster(output=path, client=client)
    assert calls == ["GET"]
    assert json.loads(path.read_text())["connectionString"] == CREATED["connectionString"]


def test_invalid_llm_config_does_not_create_cluster(tmp_path, monkeypatch):
    from test_app import make_settings
    from santa_line.main import create_app
    path = tmp_path / "unused.json"
    monkeypatch.setenv("MONGODB_EPHEMERAL_FILE", str(path))
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        create_app(make_settings(openai_api_key=None))
    assert not path.exists()
