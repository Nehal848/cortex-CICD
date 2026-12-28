# CortexCICD — Full Project Analysis & Hardcoded Parts Audit Report

**Project Path:** `d:\Desktop\PJ\Cortex CI\cortex-CICD`  
**Audit Scope:** Backend (`app/`), ML (`ml/`), Reports (`reports/`), Entrypoints (`run.py`, `worker.py`, `wsgi.py`, `entrypoint.py`), Frontend (`app/templates/`, `app/static/js/`), Infrastructure (`docker/`, `kubernetes/`, `jenkins/`, `monitoring/`, `scripts/`).

---

## 1. Project Architecture Summary

CortexCICD is an **AI-powered, self-healing CI/CD & DevSecOps platform** built on Flask with the following architecture:

| Layer | Key Files | Purpose |
| :--- | :--- | :--- |
| **Entrypoints** | `run.py`, `wsgi.py`, `entrypoint.py`, `worker.py` | Flask dev server, Gunicorn WSGI, ML pre-train + Gunicorn launcher, dedicated background worker with Redis leader election |
| **Core & Security** | `app/app.py`, `app/config.py`, `app/auth_guard.py`, `app/http_security.py`, `app/validation.py`, `app/observability.py`, `app/events.py` | App factory, RBAC (`viewer` < `operator` < `admin`), CSRF, brute-force rate limiting, input/SSRF validation, Prometheus `/metrics`, SSE event bus (local + Redis Pub/Sub) |
| **Data Models** | `app/models.py`, `app/db.py` | SQLAlchemy models (`PipelineRun`, `Deployment`, `HealingEvent`, `Alert`, `User`, `PlatformSetting`) with SQLite default / PostgreSQL support |
| **API Blueprints** | `app/routes/*.py` (10 modules) | Auth, dashboard views, pipelines, infrastructure (Docker/K8s/Jenkins/Prometheus), security/TEE, alerts, settings/users, SSE/reports, webhooks, health probes |
| **Self-Healing Engine** | `app/healing/engine.py`, `scheduler.py`, `strategies.py` | Detects failed runs, predicts failure type via ML, chooses strategy (`Auto Retry`, `Pod Restart`, `Rollback`, `Scale Up`, `Escalate`), executes & records outcomes |
| **Integrations** | `app/integrations/*.py` | Docker SDK, `python-jenkins`, `kubernetes` client, Prometheus HTTP API — all with graceful mock fallbacks |
| **Security & TEE** | `app/security/*.py`, `app/tee/*.py` | Trivy, Syft, Cosign CLI wrappers, regex secret scanner, simulated Intel SGX enclave (`AES-256-GCM` sealing + HMAC attestation) |
| **Notifications** | `app/notifications/*.py` | Slack Incoming Webhook + SMTP HTML email dispatcher |
| **ML & RCA** | `ml/predict_failure.py`, `ml/root_cause.py`, `ml/data_collector.py`, `ml/feature_extractor.py` | RandomForest risk regressor & failure-type classifier + regex-based root cause analysis |
| **Reports** | `reports/generator.py`, `app/services/report_service.py` | ReportLab PDF reports (with JSON fallback) |
| **Frontend** | `app/templates/*.html` (15 pages), `app/static/js/app.js`, `app/static/css/style.css` | Jinja2 templates + SSE-enabled vanilla JS |
| **Deployment** | `docker/*`, `kubernetes/*`, `jenkins/*`, `monitoring/*`, `scripts/*` | Docker Compose (dev + prod override), K8s manifests + RBAC + HPA + Ingress, Jenkins CasC/Groovy, Prometheus + Grafana provisioning |

---

## 2. Executive Summary of Hardcoded Parts

The codebase is **partially configurable** (many values already read from `.env` or `PlatformSetting`), **but significant hardcoded elements remain** across 7 categories:

| Severity | Category | Impact |
| :--- | :--- | :--- |
| **Critical** | Credentials, Default Secrets & Signing Keys | Predictable secrets/passwords in dev, compose, Jenkins CasC, ML signing, and scripts |
| **High** | Hardcoded Repository, Job, Cluster & Pod Names | Platform cannot manage arbitrary repos/apps without editing source code |
| **High** | Static/Simulated Frontend UI Pages & JS | `kubernetes.html`, `monitoring.html`, `logs.html`, and large parts of `app.js` display fake data instead of calling existing backend APIs |
| **Medium** | Hardcoded URLs, Ports, Hosts & Email Defaults | Localhost URLs, fixed ports, placeholder domains, and GitHub raw asset URLs |
| **Medium** | Hardcoded Magic Numbers, Thresholds & Timeouts | Polling intervals, scaling caps, rate limits, retention limits, and DB seed IDs |
| **Medium** | Mock Data Fallbacks & Synthetic ML Training | Integrations return hardcoded mock inventories/CVEs when tools are unreachable; ML trains on synthetic data and ignores real DB samples in `_train()` |
| **Low** | Infrastructure, Scripts & Repo Hygiene | Fixed K8s namespaces/images, hardcoded relative paths, `scripts/generate_balance.py` dummy generator, unpinned/fixed tool versions |

---

## 3. Detailed Inventory & Replacement Solutions

### 3.1 Critical — Credentials, Secrets & Signing Keys

| File & Line(s) | Hardcoded Value | Why It's a Problem | How to Replace |
| :--- | :--- | :--- | :--- |
| `app/config.py:6-8` | `SECRET_KEY = "super-secret-default-key"`, `ADMIN_USERNAME = "admin"`, `ADMIN_PASSWORD = "admin"` | Predictable fallback secret/password if env vars are omitted (only blocked when `FLASK_ENV=production`). | In `development`, generate an ephemeral secret with `secrets.token_hex(32)` if unset (or warn loudly). Remove `"admin"` password fallback and require explicit bootstrap via env or a first-run CLI wizard. |
| `app/routes/auth.py:19-20, 31-36` | Default `"admin"` / `"admin"` fallback and `username == "admin"` checks (`app/auth_guard.py:29`) | Auth falls back to hardcoded env defaults even when a DB user exists if `expected_pass != "admin"`. | Remove the env fallback after initial DB seeding in `_seed_defaults()`. Always authenticate against `User` rows in DB and assign roles strictly from `User.role`. |
| `ml/predict_failure.py:30-34` | `"cortex-ml-dev-signing-key"` | Static HMAC key used to sign/verify pickled ML models (`pickle.loads` = RCE risk if tampered). | Require `ML_MODEL_SIGNING_KEY` (or `CORTEX_ENCLAVE_MASTER_KEY` / `SECRET_KEY`) without a hardcoded literal; better yet, replace `pickle` with `skops.io` or `onnx` for safe serialization. |
| `docker/docker-compose.yml:6-8, 25-27, 36, 56, 61` | `POSTGRES_USER/PASSWORD/DB=cortex`, `SECRET_KEY=dev-local-compose-secret-change-me`, `ADMIN_PASSWORD=admin`, `DATABASE_URL=postgresql://cortex:cortex@postgres:5432/cortex` | Compose hardcodes `cortex:cortex` directly inside `DATABASE_URL` instead of reusing `${POSTGRES_USER}` / `${POSTGRES_PASSWORD}`. | Construct URL via variables: `DATABASE_URL=postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/${POSTGRES_DB}` and remove weak defaults in `docker-compose.prod.yml` using `${VAR:?required}` syntax. |
| `jenkins/casc.yaml:10-11` | `JENKINS_ADMIN_USER:-admin`, `JENKINS_ADMIN_PASSWORD:-admin123` | Default weak password baked into Jenkins Configuration as Code. | Remove default password (`"${JENKINS_ADMIN_PASSWORD}"`) and inject via Docker/K8s Secret or `.env`. |
| `scripts/init_jenkins.py:8` | `TOKEN = os.getenv("JENKINS_TOKEN", "admin")` | Falls back to `"admin"` API token. | Fail fast if `JENKINS_TOKEN` is unset: `os.environ["JENKINS_TOKEN"]` or exit with a clear message. |
| `app/tee/enclave.py:20` & `app/tee/secure_storage.py:21` | `_KEY_FILE = Path(__file__).parent / ".enclave_key"`, default `"tee/secrets.enc"` | Key file is written inside the source package directory (`app/tee/.enclave_key`), and a live `.enclave_key` is present in the workspace. | Make key path configurable via `TEE_KEY_PATH` defaulting to an outside-source data dir (e.g., `/var/lib/cortex/tee/`), add `.enclave_key` to `.gitignore`, and prefer KMS / HashiCorp Vault / `CORTEX_ENCLAVE_MASTER_KEY` in production. |

---

### 3.2 High — Hardcoded Repository, Job, Cluster, Namespace & Service Names

These are scattered across backend, healing, webhooks, scripts, and UI templates — tying the entire app to `"CortexCICD/Self-Healing-CI-CD"` and `"cortex-api"`.

| File & Line(s) | Hardcoded Value | How to Replace |
| :--- | :--- | :--- |
| `app/healing/engine.py:39-42` | `namespace="default"`, `deployment_name="cortex-api"`, `pod_name="cortex-api-pod"`, `job_name="CortexCICD/Self-Healing-CI-CD"` | Store target metadata (`namespace`, `deployment_name`, `jenkins_job_name`) in `PipelineRun` / `PlatformSetting` or a `Project`/`Target` DB table. Read defaults from `Config` (`DEFAULT_K8S_NAMESPACE`, `DEFAULT_DEPLOYMENT_NAME`, `DEFAULT_JENKINS_JOB`). |
| `app/healing/strategies.py:57, 81-82, 118-119, 150-151` | `"CortexCICD/Self-Healing-CI-CD"`, `"cortex-api-unknown"`, `"cortex-api"`, `"default"` | Require `context` to supply them from the `HealingEngine` (resolved from DB/env) rather than repeating literals in every strategy. |
| `app/services/status_poller.py:86` | `run.jenkins_job_name or "CortexCICD/Self-Healing-CI-CD"` | Read `os.getenv("DEFAULT_JENKINS_JOB")` / `PlatformSetting.get_value("default_jenkins_job")`. If empty, log a warning and skip polling that run. |
| `app/routes/webhooks.py:201, 345-347, 376` | `"CortexCICD/Self-Healing-CI-CD"`, `"cortex-api-pod"`, `"cortex-api"`, `"default"`, branch `"main"` | Extract `repo`/`branch`/`job_name` dynamically from webhook payload or look up from a `Project` mapping table; fall back to `PlatformSetting` defaults. |
| `scripts/init_jenkins.py:67` | `job_name = "CortexCICD_Self-Healing-CI-CD"` | Read from `os.getenv("JENKINS_JOB_NAME")` or CLI argument (`argparse`). |
| `app/templates/prediction.html:433` | `body: JSON.stringify({ job_name: 'CortexCICD/Self-Healing-CI-CD' })` | Pass the active project/repo from the backend (`run.repo` or `PlatformSetting`) or add a repo selector dropdown populated from `/api/jenkins/jobs`. |
| `app/static/js/app.js:1165, 1265` | `job_name: "CortexCICD/Self-Healing-CI-CD", branch: "main"`, fallback `runId = "RUN-4816"` | Read `job_name` and `branch` from form inputs / dropdowns in `pipeline.html`; disable the Retry button if no real `runId` is selected instead of falling back to `"RUN-4816"`. |
| `app/security/scanner.py` / `sbom.py:32` / `cosign.py:32` / `validation.py:131, 138` | Default image `"cortex-api:latest"` | Use `os.getenv("DEFAULT_SCAN_IMAGE")` or require `image` explicitly in the API request body. |
| `app/notifications/slack.py:48` | `"https://raw.githubusercontent.com/CortexCICD/Self-Healing-CI-CD/main/app/static/images/logo.png"` | Make configurable via `SLACK_FOOTER_ICON_URL` (or build from `APP_BASE_URL` + `/static/img/logo.png`). Note: the actual file in this repo is `app/static/img/logo.png`, not `images/logo.png`. |
| `app/routes/dashboard.py`, `app/templates/base.html:106-110` | Fallback user `"Admin"`, role `"admin"`, `"Workspace: Production"` (`app.js:1456`) | Pass `app_env` / `workspace_name` from `Config.ENV` via context processor; never default display role to `"admin"` if session is missing. |

---

### 3.3 High — Hardcoded Static Frontend Pages & Simulated JS

Even though backend APIs already exist (`/api/k8s/*`, `/api/prometheus/*`, `/api/docker/*`, `/api/alerts/*`, `/api/pipeline/*`), several pages render **100% static HTML or fake JS simulations**:

| File | What Is Hardcoded | Backend API Already Available | How to Replace |
| :--- | :--- | :--- | :--- |
| `app/templates/kubernetes.html` (318 lines) | Pod counts (`8`, `8`, `3`, `0`), CPU `62%`, Memory `55%`, cluster name `cortex-ci-cluster`, entire pods/nodes tables | `GET /api/k8s/pods`, `/api/k8s/nodes`, `/api/k8s/deployments`, `/api/k8s/services` | Fetch these endpoints on `DOMContentLoaded` and on Refresh click (instead of `Math.random()` in `app.js:818-827`), rendering DOM rows dynamically. |
| `app/templates/monitoring.html` (257 lines) | Telemetry cards (`65%`, `58%`, `72 Mbps`, `240 /sec`), static SVG bezier paths, hardcoded times (`14:15`–`14:30`) | `GET /api/prometheus/metrics`, `GET /api/prometheus/http_rate`, SSE `metrics.tick` | Subscribe to SSE `metrics.tick` + poll `/api/prometheus/metrics` and `/api/prometheus/http_rate`; render live charts using Chart.js or dynamic SVG updates. |
| `app/templates/logs.html` (105 lines) | 5 hardcoded log rows (`12:30:20.123`, `frontend-service`, `payment-service`), fake `"Showing 1 to 5 of 125 logs"` | `app/routes/dashboard.py:67` already passes `runs`, or add `GET /api/logs` | Add a real `GET /api/logs?level=&q=&page=&per_page=` endpoint reading Jenkins console logs / structured app logs / K8s pod logs, and hydrate `logs-table-body` via `fetch()`. |
| `app/templates/self_healing.html:176-177` | Dropdown options hardcoded to `RUN-4816` and `RUN-4812` | `PipelineRun` DB query in `dashboard.py:45-48` | Pass recent failed/all `PipelineRun` records to the template and render `<option>` elements with Jinja `{% for run in runs %}`. |
| `app/templates/settings.html:111, 121` | `value="http://localhost:8080"` and `value="http://localhost:9090"` | `GET /api/settings` (already fetched by `app.js:1330`) | Leave `value=""` or populate via Jinja from `PlatformSetting` so localhost doesn't flash before the fetch completes. |
| `app/static/js/app.js:235-236` | `let currentCpu = 65; let currentMemory = 58;` | SSE `metrics.tick` | Initialize to `"—"` or fetch `/api/prometheus/metrics` immediately on load. |
| `app/static/js/app.js:322-323` | `simulatedCpuVals = [35, 42, 60, ...]`, `simulatedMemVals = [48, 50, 55, ...]` | `GET /api/prometheus/metrics` (add `/range` query) | Back the historical chart with a Prometheus `query_range` API endpoint. |
| `app/static/js/app.js:1399-1429` | Top-navbar Bell modal shows 3 hardcoded fake alerts (`frontend-service`, `k8s-worker-03`, `cortex-bot-v4`) | `GET /api/alerts/active` | Fetch real active alerts from `/api/alerts/active` when opening the modal (reuse `fetchDashboardAlerts()` logic). |
| `app/static/js/app.js:1475-1505` | Global Search modal shows 3 static fake results (`RUN-4820`, `frontend-service`, `routes.py Line 27`) | Add `GET /api/search?q=` | Create a lightweight backend search endpoint querying `PipelineRun`, `Deployment`, and `Alert` with SQL `ILIKE`. |
| `app/static/js/app.js:1540-1556` | Resource Inspector modal hardcodes UUID `8fbc923...`, IP `10.244.1.104`, Memory `2048 MiB` | `GET /api/docker/stats/<id>`, `/api/k8s/pods` | Store `data-resource-id` and `data-resource-type` on rows and fetch real metadata on click. |
| `app/static/js/app.js:1671` | Hardcoded PagerDuty ticket ID `INC-9481` toast | Not yet implemented | Wire to a real PagerDuty Events API v2 integration or clearly label as simulated. |
| `app/templates/base.html:9`, `index.html:277`, `login.html:8`, `docs.html:9` | External CDN links (`cdnjs.cloudflare.com` Font Awesome 6.4.0, Vanilla Tilt 1.8.1) | Local static assets | Vendor CSS/JS under `app/static/vendor/` if deploying in air-gapped or strict-CSP environments, and update `Content-Security-Policy` in `app/app.py:165-172` accordingly. |

---

### 3.4 Medium — Hardcoded URLs, Hosts, Ports & Domains

| File & Line(s) | Hardcoded Value | How to Replace |
| :--- | :--- | :--- |
| `app/config.py:16, 19` | `http://localhost:8080`, `http://localhost:9090` | Keep as dev-only defaults or read strictly from `.env` (already supported via `os.getenv`). |
| `app/app.py:390-391` | `_DEFAULT_SETTINGS["jenkins_url"] = os.getenv(..., "http://localhost:8080")`, `prometheus_url = "http://localhost:9090"` | Note: `_DEFAULT_SETTINGS` is evaluated at **module import time** (before `load_dotenv()` runs inside `create_app()`!). Move `_DEFAULT_SETTINGS` construction inside `_seed_defaults(app)` so it reads `app.config` / `.env` accurately. |
| `app/integrations/jenkins_client.py:153, 156, 169` | Mock URLs hardcoded to `http://localhost:8080/job/...` | Derive base URL from `_get_base_url()` (`JENKINS_URL` / `PlatformSetting`). |
| `app/notifications/email.py:24-25` | `SMTP_HOST` default `"smtp.gmail.com"`, `SMTP_PORT` default `"587"`, `From: CortexCICD <{cfg['user']}>` | Support `SMTP_FROM` (already listed in `.env.example` but **unused** in `email.py`!) and don't silently assume `smtp.gmail.com` when `SMTP_HOST` is blank. |
| `run.py:12-15`, `wsgi.py:9`, `entrypoint.py:47` | `host="0.0.0.0"`, `port=5000`, log prints `http://localhost:{port}` | Already env-driven in `run.py` & `entrypoint.py`; update `wsgi.py` to also read `HOST`/`PORT`/`FLASK_ENV` instead of `debug=True`. |
| `worker.py:34` | `WORKER_METRICS_PORT` default `9101` | Fine as a documented default; keep synced with `docker-compose.yml` & `monitoring/prometheus.yml`. |
| `kubernetes/ingress.yaml:17, 20` | `cortex.example.com` | Replace using Helm values, Kustomize overlays, or `envsubst` template (`${INGRESS_HOST}`). |
| `jenkins/cortex-plugin.groovy:12` & `jenkins/Jenkinsfile.example:59` | `http://cortex-api.cortex-system.svc.cluster.local:5000/webhooks/jenkins` | Note port mismatch (`:5000` in Groovy vs port `80` in `Jenkinsfile.example` & `service.yaml`!). Standardize on `env.CORTEX_URL` credential/param without hardcoding service DNS. |
| `app/security/sbom.py:167` | `"https://cortex.local/spdxdocs/..."` | Derive domain from `os.getenv("SPDX_NAMESPACE_BASE", "https://cortex.local/spdxdocs")`. |
| `app/security/cosign.py:140-141` | Mock issuer/subject referencing `CortexCICD/cortex-CICD` | Derive from `APP_REPO_URL` / `GITHUB_REPOSITORY` env var. |

---

### 3.5 Medium — Hardcoded Magic Numbers, Thresholds & Timeouts

| File & Line(s) | Hardcoded Value | Purpose | How to Replace |
| :--- | :--- | :--- | :--- |
| `app/app.py:43, 333`, `app/config.py:33` | `timedelta(hours=8)` | Session lifetime | Expose `SESSION_LIFETIME_HOURS` env var in `Config`. |
| `app/http_security.py:21-23, 98` | Window `300s`, max pair failures `5`, max IP failures `15`, max keys `5000` | Login brute-force limiter | Move to `Config` (`LOGIN_RATE_LIMIT_WINDOW`, `LOGIN_MAX_FAILURES_PER_USER`, `LOGIN_MAX_FAILURES_PER_IP`). |
| `app/events.py:38-40, 42` | `_MAX_CLIENTS = 50`, `_MAX_PER_IP = 5`, `_QUEUE_SIZE = 100`, `_REDIS_CHANNEL = "cortex:events"` | SSE concurrency & pub/sub channel | Expose via env vars (`SSE_MAX_CLIENTS`, `SSE_MAX_PER_IP`, `SSE_QUEUE_SIZE`, `SSE_REDIS_CHANNEL`). |
| `app/healing/scheduler.py:55, 64` | `30s` (APScheduler) / `60s` (fallback thread) | Auto-healing poll interval | Expose `HEALING_POLL_INTERVAL_SECS` (and align fallback with primary). |
| `app/healing/strategies.py:159` | `new_replicas = min(current + 1, 5)` | Max replicas for `ScaleUpStrategy` | Make configurable via `PlatformSetting` (`max_scale_replicas`) or env var `HEALING_MAX_REPLICAS`. |
| `app/services/status_poller.py:23` | `POLL_INTERVAL = 15` | Jenkins build polling interval | Expose `STATUS_POLLER_INTERVAL_SECS`. |
| `app/services/pipeline_service.py:106-107` | `new_num = 4820` | Starting numeric suffix for `RUN-<N>` | Use `db.func.max()` or a proper DB sequence/UUID-based ID format (avoids full-table scan `PipelineRun.query.filter(...).all()`). |
| `app/app.py:424-500` | Hardcoded sample runs (`RUN-4812`–`RUN-4819`), deployments, healing events, alerts | Seed data on empty DB | Guard behind `SEED_DEMO_DATA=false` env var (default `true` only in `development`) so production starts with a clean database. |
| `worker.py:53, 57, 94, 145` | CPU threshold `"85"`, Memory `"80"`, leader lock TTL `45s`, loop timeout `30s` | Worker thresholds & leader election | CPU/Memory already read `PlatformSetting`; move `ttl_secs`, `lock_key`, and loop interval to env vars (`WORKER_LOCK_TTL_SECS`, `WORKER_TICK_SECS`). |
| `app/validation.py:120, 147, 173, 194` | Silence `1..10080` min, replicas `1..10`, log snippet `5000` chars | API input bounds | Keep as safe defaults or centralize in a `ValidationLimits` dataclass / config class. |
| `app/tee/attestation.py:24, 147` | `_CACHE_TTL_SECS = 300`, `max_age_secs = 3600` | Attestation cache & freshness | Expose `TEE_ATTESTATION_CACHE_TTL`, `TEE_ATTESTATION_MAX_AGE`. |
| `ml/predict_failure.py:148-174, 241, 376-408` | `random_state=42`, `n=2000`, risk thresholds (`>=60`, `<40`, `<50`), `min_samples=5` | ML synthetic training & heuristic | Move hyperparameters to `ml/config.yaml` or env vars; fix `_train()` to actually merge `real_samples` (currently line 183 creates `df` and never uses it!). |
| `app/security/secret_scanner.py:18-32, 61` | Regex rules & `500_000` byte file size limit | Secret scanning | Load custom patterns/ignores from a `.cortexscan.yml` config file with built-in defaults. |

---

### 3.6 Medium — Mock Data Fallbacks & Simulated Subsystems

| File | Current Hardcoded Behavior | How to Replace / Harden |
| :--- | :--- | :--- |
| `app/integrations/docker_client.py:146-157` | `_MOCK_CONTAINERS` (with static timestamps `2026-07-25`) | Gate mocks behind `ALLOW_MOCK_INTEGRATIONS` env var (default `true` in dev, `false` in production). Return `{"connected": False, "containers": []}` instead of fake containers in prod. |
| `app/integrations/jenkins_client.py:142-193` | `_mock_jobs()`, `_mock_build_status()`, `_mock_console_log()` | Same `ALLOW_MOCK_INTEGRATIONS` gate; ensure `source: "mock"` is always flagged clearly in UI. |
| `app/integrations/k8s_client.py:267-313` | `_mock_pods()`, `_mock_deployments()`, `_mock_services()`, `_mock_nodes()` | Same `ALLOW_MOCK_INTEGRATIONS` gate. |
| `app/integrations/prometheus_client.py:151-181` | `_simulated_cpu()`, `_simulated_memory()`, `_simulated_disk()`, `_simulated_network()` | Same gate; avoid generating fake High CPU alerts in `worker.py` when Prometheus is unreachable (currently `worker.py:160-169` checks thresholds against simulated random values!). |
| `app/security/scanner.py:158-180` | `_mock_scan()` returns random fake CVEs | Follow the same fail-closed pattern already implemented in `cosign.py:114-126` (`TRIVY_ALLOW_MOCK=false` by default in prod). |
| `app/security/sbom.py:106-168` | `_mock_sbom()` returns hardcoded package versions (`flask 3.1.2`, `alpine-baselayout 3.4.3-r3`) | Gate with `SYFT_ALLOW_MOCK=false` in production, or generate real Python package inventory via `importlib.metadata.distributions()`. |
| `ml/predict_failure.py:180-189` | `_train()` calls `get_all_training_samples()` and creates a DataFrame `df`, **but never uses `df`** — trains 100% on synthetic data | Wire `real_samples` into `X, y_risk, y_type` inside `_train()` (or concatenate real + synthetic with higher sample weights for real rows). |

> **Subtle Bug Found:** In `worker.py:160-169`, if Prometheus is offline, `pc.get_cpu_usage()` returns a simulated random number, and `_check_resource_thresholds()` creates **real `Active` alerts** in the database when the random walk crosses `85%` / `80%`. Skip threshold alerting whenever `source != "prometheus"`.

---

### 3.7 Low — Infrastructure, Config & Script Hardcoding

| File & Line(s) | Hardcoded Value | How to Replace |
| :--- | :--- | :--- |
| `docker/Dockerfile.api:17-24`, `Dockerfile.worker:15` | Tool versions (`trivy v0.77.0`, `cosign v2.4.1`, `syft v1.14.0`), UID/GID `10001` | Convert to Docker `ARG`s (`ARG TRIVY_VERSION=...`, `ARG COSIGN_VERSION=...`, `ARG SYFT_VERSION=...`) so CI can override without editing Dockerfiles. |
| `kubernetes/deployment.yaml:18, 22, 62, 69`, `hpa.yaml`, `service.yaml`, `healing-rbac.yaml` | Namespace `cortex-system`, image `cortex/api:latest`, `cortex/worker:latest`, fixed replicas `3` | Use **Kustomize** (`overlays/dev`, `overlays/prod`) or a **Helm chart** with pinned image tags (`:sha-...` / `:vX.Y.Z`) instead of `:latest`. |
| `scripts/apply_k8s.ps1:20-34` | Relative paths (`..\kubernetes\*.yaml`), hardcoded `-n cortex-system` | Resolve paths with `$PSScriptRoot` (`Join-Path $PSScriptRoot "..\kubernetes\..."`) and accept a `-Namespace` parameter. |
| `scripts/generate_balance.py` | Generates 300 KB of dummy code in Python/JS/CSS/HTML | Remove or document clearly as a non-runtime utility (do not run in CI/prod). |
| `docker/nginx.conf:10, 13, 16` | `client_max_body_size 25M`, rate limit `10r/m`, upstream `cortex-api:5000` | Use `nginx.conf.template` with `envsubst` (supported natively by `nginx:alpine` via `/etc/nginx/templates/`). |
| `reports/generator.py:72, 161, 208` | Hardcoded hex colors (`#58a6ff`, `#161b22`, `#0d1117`), `A4` page size, `runs[:20]`/`events[:30]` | Extract report styling & pagination limits to a shared theme/config dict. |

---

## 4. Recommended Pattern for Replacing Hardcoded Values

### Step 1: Centralize Config in `app/config.py`
Group all environment-backed settings into `Config` with typed helpers:

```python
import os
from datetime import timedelta

def _env_bool(key: str, default: bool = False) -> bool:
    return os.getenv(key, str(default)).strip().lower() in ("true", "1", "yes", "on")

def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default

class Config:
    # Security
    ENV = os.getenv("FLASK_ENV", "development")
    SECRET_KEY = os.getenv("SECRET_KEY", "")  # Require or generate ephemerally in dev
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    PERMANENT_SESSION_LIFETIME = timedelta(hours=_env_int("SESSION_LIFETIME_HOURS", 8))

    # Feature / Mock Gates
    ALLOW_MOCK_INTEGRATIONS = _env_bool("ALLOW_MOCK_INTEGRATIONS", ENV != "production")
    SEED_DEMO_DATA = _env_bool("SEED_DEMO_DATA", ENV != "production")

    # Project / Cluster Defaults (replaces scattered "CortexCICD/..." & "cortex-api")
    DEFAULT_JENKINS_JOB = os.getenv("DEFAULT_JENKINS_JOB", "")
    DEFAULT_K8S_NAMESPACE = os.getenv("K8S_NAMESPACE", "default")
    DEFAULT_DEPLOYMENT_NAME = os.getenv("DEFAULT_DEPLOYMENT_NAME", "")
    DEFAULT_SCAN_IMAGE = os.getenv("DEFAULT_SCAN_IMAGE", "")

    # Tuning & Thresholds
    HEALING_POLL_INTERVAL_SECS = _env_int("HEALING_POLL_INTERVAL_SECS", 30)
    HEALING_MAX_REPLICAS = _env_int("HEALING_MAX_REPLICAS", 5)
    STATUS_POLLER_INTERVAL_SECS = _env_int("STATUS_POLLER_INTERVAL_SECS", 15)
    SSE_MAX_CLIENTS = _env_int("SSE_MAX_CLIENTS", 50)
    SSE_MAX_PER_IP = _env_int("SSE_MAX_PER_IP", 5)
    SSE_QUEUE_SIZE = _env_int("SSE_QUEUE_SIZE", 100)
```

### Step 2: Move Runtime-Editable Values to `PlatformSetting`
Keep infrastructure secrets in `.env` / K8s Secrets / Vault, and keep operator-editable settings in `PlatformSetting`:
- `default_jenkins_job`, `default_k8s_namespace`, `default_deployment_name`
- `cpu_threshold`, `memory_threshold`, `max_scale_replicas`
- `slack_notifications`, `pagerduty_escalation`, `auto_rollback`, `auto_restart_pods`
- `jenkins_url`, `prometheus_url`

### Step 3: Introduce a Single Source of Truth for Mock Gating
Replace ad-hoc fallbacks in `docker_client.py`, `jenkins_client.py`, `k8s_client.py`, `prometheus_client.py`, `scanner.py`, and `sbom.py` with a shared check:
- When `ALLOW_MOCK_INTEGRATIONS=false` (production): return `{"available": False, "source": "unavailable", "error": "..."}` instead of fabricated data.
- In `worker.py`: only fire resource threshold alerts when `source == "prometheus"`.

### Step 4: Replace Static Templates With API Hydration
1. **`kubernetes.html`**: Fetch `/api/k8s/pods`, `/api/k8s/nodes`, `/api/k8s/deployments` on load & refresh.
2. **`monitoring.html`**: Bind cards to SSE `metrics.tick` + `/api/prometheus/metrics`; add `/api/prometheus/range` for historical charts.
3. **`logs.html`**: Add `GET /api/logs` and wire search/level/pagination controls to real queries.
4. **`self_healing.html` & `pipeline.html`**: Populate run dropdowns and job/branch inputs from the database/API.
5. **`app.js`**: Replace hardcoded Alert Bell modal, Global Search modal, and Resource Inspector modal with real `fetch()` calls.

### Step 5: Sync `.env.example` & Add Secret/Config Validation
- Add all newly introduced env vars to `.env.example`.
- Move `_DEFAULT_SETTINGS` in `app/app.py` inside `_seed_defaults(app)` so `load_dotenv()` runs first.
- Fix `jenkins/Jenkinsfile.example` vs `jenkins/cortex-plugin.groovy` port mismatch and parameterize `kubernetes/` with Kustomize or Helm.

---

## 5. Prioritized Action Roadmap

| Phase | Effort | Tasks |
| :--- | :--- | :--- |
| **Phase 1 — Security & Correctness** | 1–2 hrs | Remove hardcoded fallback credentials/signing keys (`config.py`, `auth.py`, `ml/predict_failure.py`, `init_jenkins.py`, `casc.yaml`), fix `docker-compose.yml` `DATABASE_URL` interpolation, fix `_DEFAULT_SETTINGS` import-order bug, stop `worker.py` alerting on simulated metrics, add `.enclave_key` to `.gitignore`. |
| **Phase 2 — Config Centralization** | 2–3 hrs | Expand `Config` + `.env.example` for defaults, timeouts, limits, `ALLOW_MOCK_INTEGRATIONS`, and `SEED_DEMO_DATA`. Replace scattered `"CortexCICD/Self-Healing-CI-CD"` and `"cortex-api"` literals. Fix `SMTP_FROM` usage in `email.py`. |
| **Phase 3 — Real Data in UI** | 1–2 days | Wire `kubernetes.html`, `monitoring.html`, `self_healing.html`, `prediction.html`, `settings.html`, and the `app.js` modals (Bell alerts, Search, Resource Inspector) to existing APIs. Add `GET /api/logs` and `GET /api/search`. |
| **Phase 4 — ML & Infra Polish** | 1 day | Wire real DB samples into `ml/predict_failure.py:_train()`, migrate from `pickle` to `skops`, add Docker `ARG`s for CLI versions, parameterize K8s manifests with Kustomize/Helm, fix `scripts/apply_k8s.ps1` relative paths. |
