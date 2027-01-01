import logging
from flask import Blueprint, jsonify, request

from app.auth_guard import _auth, check_role

infra_api_bp = Blueprint('infra_api', __name__, url_prefix="/api")
logger = logging.getLogger(__name__)


# --- PROMETHEUS ---
@infra_api_bp.route("/prometheus/metrics")
def prometheus_metrics():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.services.monitoring_service import get_all_metrics
        return jsonify(get_all_metrics())
    except Exception as exc:
        logger.exception("[InfraAPI] prometheus_metrics error: %s", exc)
        return jsonify({"error": "Failed to retrieve Prometheus metrics."}), 500


@infra_api_bp.route("/prometheus/http_rate")
def prometheus_http_rate():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.services.monitoring_service import get_http_rate
        return jsonify(get_http_rate())
    except Exception as exc:
        logger.exception("[InfraAPI] prometheus_http_rate error: %s", exc)
        return jsonify({"error": "Failed to retrieve HTTP rate metrics."}), 500


# --- DOCKER ---
@infra_api_bp.route("/docker/containers")
def docker_containers():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import docker_client as dc
        return jsonify({"containers": dc.list_containers(all_containers=True), "summary": dc.get_summary()})
    except Exception as exc:
        logger.exception("[InfraAPI] docker_containers error: %s", exc)
        return jsonify({"error": "Failed to list Docker containers."}), 500


@infra_api_bp.route("/docker/restart/<container_id>", methods=["POST"])
def docker_restart(container_id):
    auth = _auth()
    if auth:
        return auth
    role_err = check_role("operator")
    if role_err:
        return role_err
    try:
        from app.integrations import docker_client as dc
        return jsonify(dc.restart_container(container_id))
    except Exception as exc:
        logger.exception("[InfraAPI] docker_restart error: %s", exc)
        return jsonify({"error": "Failed to restart container."}), 500


@infra_api_bp.route("/docker/remove/<container_id>", methods=["DELETE"])
def docker_remove(container_id):
    auth = _auth()
    if auth:
        return auth
    role_err = check_role("operator")
    if role_err:
        return role_err
    try:
        from app.integrations import docker_client as dc
        return jsonify(dc.remove_container(container_id, force=True))
    except Exception as exc:
        logger.exception("[InfraAPI] docker_remove error: %s", exc)
        return jsonify({"error": "Failed to remove container."}), 500


@infra_api_bp.route("/docker/stats/<container_id>")
def docker_stats(container_id):
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import docker_client as dc
        return jsonify(dc.get_container_stats(container_id))
    except Exception as exc:
        logger.exception("[InfraAPI] docker_stats error: %s", exc)
        return jsonify({"error": "Failed to retrieve container stats."}), 500


# --- KUBERNETES ---
@infra_api_bp.route("/k8s/pods")
def k8s_pods():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import k8s_client as k8s
        from app.validation import sanitize_k8s_identifier
        raw_ns = request.args.get("namespace", None)
        ns = None
        if raw_ns is not None and raw_ns != "":
            ns = sanitize_k8s_identifier(raw_ns, "")
            if not ns:
                return jsonify({"error": "Invalid namespace."}), 400
        return jsonify({"pods": k8s.list_pods(ns), "summary": k8s.get_cluster_summary()})
    except Exception as exc:
        logger.exception("[InfraAPI] k8s_pods error: %s", exc)
        return jsonify({"error": "Failed to list Kubernetes pods."}), 500


@infra_api_bp.route("/k8s/nodes")
def k8s_nodes():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import k8s_client as k8s
        return jsonify({"nodes": k8s.list_nodes()})
    except Exception as exc:
        logger.exception("[InfraAPI] k8s_nodes error: %s", exc)
        return jsonify({"error": "Failed to list Kubernetes nodes."}), 500


@infra_api_bp.route("/k8s/deployments")
def k8s_deployments():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import k8s_client as k8s
        ns = request.args.get("namespace", None)
        return jsonify({"deployments": k8s.list_deployments(ns)})
    except Exception as exc:
        logger.exception("[InfraAPI] k8s_deployments error: %s", exc)
        return jsonify({"error": "Failed to list Kubernetes deployments."}), 500


@infra_api_bp.route("/k8s/services")
def k8s_services():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import k8s_client as k8s
        ns = request.args.get("namespace", None)
        return jsonify({"services": k8s.list_services(ns)})
    except Exception as exc:
        logger.exception("[InfraAPI] k8s_services error: %s", exc)
        return jsonify({"error": "Failed to list Kubernetes services."}), 500


@infra_api_bp.route("/k8s/restart/<pod_name>", methods=["POST"])
def k8s_restart_pod(pod_name):
    auth = _auth()
    if auth:
        return auth
    role_err = check_role("operator")
    if role_err:
        return role_err
    try:
        from app.integrations import k8s_client as k8s
        from app.validation import sanitize_k8s_identifier
        body = request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return jsonify({"error": "JSON object required."}), 400
        raw_ns = body.get("namespace", "default")
        safe_pod = sanitize_k8s_identifier(pod_name, "")
        if not safe_pod:
            return jsonify({"error": "Invalid pod name."}), 400
        ns = sanitize_k8s_identifier(raw_ns, "")
        if not ns:
            return jsonify({"error": "Invalid namespace."}), 400
        return jsonify(k8s.restart_pod(safe_pod, ns))
    except Exception:
        return jsonify({"error": "Failed to restart pod."}), 500


@infra_api_bp.route("/k8s/scale/<deployment_name>", methods=["POST"])
def k8s_scale(deployment_name):
    auth = _auth()
    if auth:
        return auth
    role_err = check_role("operator")
    if role_err:
        return role_err
    try:
        from app.integrations import k8s_client as k8s
        from app.validation import validate_k8s_scale
        body = request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return jsonify({"error": "JSON object required."}), 400
        cleaned, errors = validate_k8s_scale(body)
        if errors:
            return jsonify({"errors": errors}), 400
        return jsonify(k8s.scale_deployment(
            deployment_name, cleaned["replicas"], cleaned["namespace"]
        ))
    except Exception as exc:
        logger.exception("[InfraAPI] k8s_scale error: %s", exc)
        return jsonify({"error": "Failed to scale deployment."}), 500


# --- JENKINS ---
@infra_api_bp.route("/jenkins/jobs")
def jenkins_jobs():
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import jenkins_client as jc
        return jsonify({"jobs": jc.get_all_jobs()})
    except Exception as exc:
        logger.exception("[InfraAPI] jenkins_jobs error: %s", exc)
        return jsonify({"error": "Failed to list Jenkins jobs."}), 500


@infra_api_bp.route("/jenkins/trigger/<path:job_name>", methods=["POST"])
def jenkins_trigger(job_name):
    auth = _auth()
    if auth:
        return auth
    role_err = check_role("operator")
    if role_err:
        return role_err
    try:
        from app.integrations import jenkins_client as jc
        params = request.get_json(silent=True)
        if params is not None and not isinstance(params, dict):
            return jsonify({"error": "JSON object required."}), 400
        return jsonify(jc.trigger_build(job_name, params or None))
    except Exception as exc:
        logger.exception("[InfraAPI] jenkins_trigger error: %s", exc)
        return jsonify({"error": "Failed to trigger Jenkins build."}), 500


@infra_api_bp.route("/jenkins/log/<path:job_name>/<int:build_num>")
def jenkins_log(job_name, build_num):
    auth = _auth()
    if auth:
        return auth
    try:
        from app.integrations import jenkins_client as jc
        return jsonify({"log": jc.get_console_log(job_name, build_num)})
    except Exception as exc:
        logger.exception("[InfraAPI] jenkins_log error: %s", exc)
        return jsonify({"error": "Failed to retrieve Jenkins console log."}), 500
