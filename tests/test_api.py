import pytest
from app.app import create_app

@pytest.fixture
def client(app):
    with app.test_client() as client:
        # Mock logged-in session for API tests
        with client.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "admin"
            sess["role"] = "admin"
        yield client

def test_index_page(client):
    """Verify that the landing page renders correctly."""
    response = client.get("/")
    assert response.status_code == 200
    assert b"Cortex CI/CD" in response.data

def test_dashboard_page(client):
    """Verify that the dashboard page renders."""
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"Dashboard | Cortex CI/CD" in response.data

def test_api_stats(client):
    """Verify that the stats API returns JSON metrics."""
    response = client.get("/api/stats")
    assert response.status_code == 200
    data = response.get_json()
    assert "success_rate" in data
    assert "total_deps" in data

def test_api_predict(client, app):
    """Verify ML prediction API."""
    from app.db import db
    from app.models import PipelineRun
    with app.app_context():
        if not PipelineRun.query.filter_by(run_id="RUN-4816").first():
            db.session.add(PipelineRun(
                run_id="RUN-4816",
                repo="CortexCICD/Self-Healing-CI-CD",
                branch="main",
                status="Failed",
                triggered_by="GitPush",
                duration_secs=55,
                risk_score=91,
            ))
            db.session.commit()
    response = client.get("/api/predict/RUN-4816")
    assert response.status_code == 200
    data = response.get_json()
    assert "risk_score" in data
    assert "failure_type" in data
    assert "confidence" in data
    assert "recommended_action" in data

def test_api_analyze(client):
    """Verify RCA analysis API."""
    payload = {
        "failure_type": "OOM \u2014 Pod Evicted",
        "log_snippet": "OOMKilled: memory limit exceeded",
        "run_id": "RUN-4816"
    }
    response = client.post("/api/analyze", json=payload)
    assert response.status_code == 200
    data = response.get_json()
    assert "root_cause" in data
    assert "recommendations" in data
    assert "evidence" in data

def test_api_tee_status(client):
    """Verify TEE status API."""
    response = client.get("/api/tee/status")
    assert response.status_code == 200
    data = response.get_json()
    assert data["overall_status"] == "Secure"
    assert "enclave" in data

def test_api_security_sbom(client):
    """Verify Syft SBOM generation endpoint."""
    response = client.post("/api/security/sbom", json={"image": "cortex-api:v2.4.1"})
    assert response.status_code == 200
    data = response.get_json()
    assert "packages" in data
    assert data["image"] == "cortex-api:v2.4.1"

def test_api_security_cosign_verify(client, monkeypatch):
    """Verify Cosign verification endpoint fails closed without CLI and supports explicit mock opt-in."""
    from app.security import cosign
    monkeypatch.setattr(cosign, "_cosign_available", lambda: False)
    monkeypatch.delenv("COSIGN_ALLOW_MOCK", raising=False)
    closed = client.post("/api/security/cosign/verify", json={"image": "cortex-api:v2.4.1"})
    assert closed.status_code == 200
    assert closed.get_json()["verified"] is False
    assert closed.get_json()["status"] == "FAILED"

    monkeypatch.setenv("COSIGN_ALLOW_MOCK", "true")
    response = client.post("/api/security/cosign/verify", json={"image": "cortex-api:v2.4.1"})
    assert response.status_code == 200
    data = response.get_json()
    assert data["verified"] is True
    assert data["status"] == "VALID"


def test_api_list_users(client):
    """Verify listing users via API."""
    response = client.get("/api/users")
    assert response.status_code == 200
    data = response.get_json()
    assert "users" in data
    assert isinstance(data["users"], list)


def test_api_create_and_delete_user(client):
    """Verify creating and deleting a user via API."""
    # Create user
    payload = {"username": "testdev", "password": "password123", "role": "operator"}
    res = client.post("/api/users", json=payload)
    assert res.status_code == 201
    assert res.get_json()["username"] == "testdev"

    # Verify user exists in list
    list_res = client.get("/api/users")
    usernames = [u["username"] for u in list_res.get_json()["users"]]
    assert "testdev" in usernames

    # Delete user
    del_res = client.delete("/api/users/testdev")
    assert del_res.status_code == 200
    assert del_res.get_json()["status"] == "deleted"


def test_rbac_viewer_blocked_from_operator_and_admin_actions(app):
    """Verify that a user with 'viewer' role is forbidden (403) from mutating actions."""
    with app.test_client() as c:
        with c.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "reader_user"
            sess["role"] = "viewer"

        # Operator route blocked
        res_pipeline = c.post("/api/pipeline/run", json={"branch": "main"})
        assert res_pipeline.status_code == 403
        assert "Insufficient permissions" in res_pipeline.get_json()["error"]

        # Admin route blocked
        res_settings = c.post("/api/settings", json={"cpu_threshold": 90})
        assert res_settings.status_code == 403
        assert "Insufficient permissions" in res_settings.get_json()["error"]


def test_rbac_operator_allowed_operator_actions_but_blocked_from_admin(app):
    """Verify operator role can trigger pipeline/scans but cannot alter platform settings."""
    with app.test_client() as c:
        with c.session_transaction() as sess:
            sess["logged_in"] = True
            sess["username"] = "operator_user"
            sess["role"] = "operator"

        # Admin-only route blocked
        res_admin = c.post("/api/settings", json={"cpu_threshold": 90})
        assert res_admin.status_code == 403

        # Operator route allowed (doesn't return 403)
        res_scan = c.post("/api/security/sbom", json={"image": "test:latest"})
        assert res_scan.status_code == 200


