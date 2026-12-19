"""Flask routes for the IT Support Diagnostic & Case Management web interface."""

from __future__ import annotations

import hmac
import secrets
from urllib.parse import urlparse

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session as flask_session,
    url_for,
)

from app.diagnostic.diagnostic_engine import DiagnosticEngineError
from app.diagnostic.output_parser import parse_command_output
from app.i18n import get_translations
from app.services.incident_service import IncidentService
from app.services.report_service import (
    build_report_data,
    render_markdown_report,
    render_printable_html_report,
)

bp = Blueprint("main", __name__)


def _service() -> IncidentService:
    return current_app.config["INCIDENT_SERVICE"]


def _lang() -> str:
    return flask_session.get("lang", "zh")


def _get_csrf_token() -> str:
    token = flask_session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        flask_session["_csrf_token"] = token
    return token


def _safe_redirect_target(referrer: str | None) -> str:
    if not referrer:
        return url_for("main.index")
    parsed_ref = urlparse(referrer)
    parsed_host = urlparse(request.host_url)
    if parsed_ref.netloc and parsed_ref.netloc != parsed_host.netloc:
        return url_for("main.index")
    if parsed_ref.scheme and parsed_ref.scheme not in {"http", "https"}:
        return url_for("main.index")
    return referrer


@bp.before_app_request
def verify_csrf_token() -> None:
    if request.method != "POST":
        return
    if not current_app.config.get("CSRF_ENABLED", True):
        return

    session_token = flask_session.get("_csrf_token")
    submitted_token = request.form.get("csrf_token") or request.headers.get(
        "X-CSRF-Token"
    )
    if not session_token or not submitted_token:
        abort(403, "Invalid or missing CSRF token.")
    if not hmac.compare_digest(str(session_token), str(submitted_token)):
        abort(403, "Invalid or missing CSRF token.")


@bp.app_context_processor
def inject_i18n() -> dict[str, object]:
    lang = _lang()
    return {
        "lang": lang,
        "t": get_translations(lang),
        "csrf_token": _get_csrf_token(),
    }


@bp.route("/set-lang/<lang_code>")
def set_language(lang_code: str):
    if lang_code in ("zh", "en"):
        flask_session["lang"] = lang_code
    return redirect(_safe_redirect_target(request.referrer))


@bp.route("/")
def index():
    service = _service()
    query = (request.args.get("q") or "").strip()
    filter_os = (request.args.get("os") or "").strip().lower()
    filter_status = (request.args.get("status") or "").strip().lower()

    incidents = service.list_incidents(
        limit=50,
        query=query or None,
        target_os=filter_os or None,
        status=filter_status or None,
    )
    workflows = service.kb.list_workflows(lang=_lang())
    filters = {"q": query, "os": filter_os, "status": filter_status}
    return render_template(
        "index.html",
        incidents=incidents,
        workflows=workflows,
        filters=filters,
    )


@bp.route("/incidents/create", methods=["POST"])
def create_incident():
    service = _service()
    t = get_translations(_lang())
    description = (request.form.get("description") or "").strip()
    target_os = (request.form.get("target_os") or "").strip() or None
    workflow_id = (request.form.get("workflow_id") or "").strip() or None

    if not description:
        flash(t["err_empty_description"], "warning")
        return redirect(url_for("main.index"))

    try:
        result = service.create_incident(
            description=description,
            target_os=target_os,
            workflow_id=workflow_id,
        )
    except (KeyError, ValueError) as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.index"))

    incident = result["incident"]
    diag_session = result["session"]

    if diag_session:
        return redirect(
            url_for("main.view_session", session_id=diag_session["session_id"])
        )

    return render_template(
        "select_workflow.html",
        incident=incident,
        classification=result["classification"],
        workflows=service.kb.list_workflows(lang=_lang()),
    )


@bp.route("/incidents/<incident_id>/start", methods=["POST"])
def start_workflow_for_incident(incident_id: str):
    service = _service()
    t = get_translations(_lang())
    workflow_id = (request.form.get("workflow_id") or "").strip()
    target_os = (request.form.get("target_os") or "windows").strip()
    if not workflow_id:
        flash(t["err_select_workflow"], "warning")
        return redirect(url_for("main.index"))

    try:
        diag_session = service.start_session_for_incident(
            incident_id=incident_id,
            workflow_id=workflow_id,
            target_os=target_os,
        )
    except (KeyError, DiagnosticEngineError) as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.index"))

    return redirect(url_for("main.view_session", session_id=diag_session.session_id))


@bp.route("/incidents/<incident_id>/delete", methods=["POST"])
def delete_incident(incident_id: str):
    service = _service()
    t = get_translations(_lang())
    deleted = service.delete_incident(incident_id)
    if not deleted:
        abort(404)
    flash(t["msg_incident_deleted"].format(incident_id=incident_id), "success")
    return redirect(url_for("main.index"))


@bp.route("/learn")
def learning_hub():
    service = _service()
    lang = _lang()
    category = (request.args.get("category") or "").strip().lower() or None
    query = (request.args.get("q") or "").strip()
    entries = service.kb.get_learning_catalog(
        category=category,
        query=query or None,
        lang=lang,
    )
    return render_template(
        "learn.html",
        entries=entries,
        active_category=category or "",
        search_query=query,
    )


@bp.route("/session/<session_id>")
def view_session(session_id: str):
    service = _service()
    try:
        diag_session = service.load_session(session_id)
    except KeyError:
        abort(404)

    incident = service.get_incident(diag_session.incident_id)
    if diag_session.status != "active" or diag_session.current_step_id is None:
        return redirect(
            url_for("main.view_report", incident_id=diag_session.incident_id)
        )

    lang = _lang()
    step = service.get_current_step(session_id, lang=lang)
    workflow = service.kb.get_workflow(diag_session.workflow_id, lang=lang)
    localized_history = [
        {
            "step_id": h.step_id,
            "result_code": h.result_code,
            "step_title": service.kb.get_localized_step_title(
                diag_session.workflow_id, h.step_id, lang=lang
            ),
        }
        for h in diag_session.history
    ]
    localized_ruled_out = [
        service.kb.localize_ruled_out_cause(
            diag_session.workflow_id, item, lang=lang
        )
        for item in diag_session.ruled_out_causes
    ]
    return render_template(
        "session.html",
        incident=incident,
        session=diag_session,
        workflow=workflow,
        step=step,
        localized_history=localized_history,
        localized_ruled_out=localized_ruled_out,
    )


@bp.route("/session/<session_id>/submit", methods=["POST"])
def submit_step(session_id: str):
    service = _service()
    t = get_translations(_lang())
    safety_flag_id = (request.form.get("safety_flag_id") or "").strip() or None
    selection = (request.form.get("selection") or "").strip()
    raw_command_output = (request.form.get("raw_command_output") or "").strip() or None
    user_notes = (request.form.get("user_notes") or "").strip()

    outcome_id: str | None = None
    result_code: str | None = None
    if selection.startswith("outcome:"):
        outcome_id = selection.split(":", 1)[1]
    elif selection.startswith("fallback:"):
        result_code = selection.split(":", 1)[1]

    try:
        diag_session = service.load_session(session_id)
    except KeyError:
        abort(404)

    if not safety_flag_id and not outcome_id and not result_code and not raw_command_output:
        flash(t["err_select_outcome"], "warning")
        return redirect(url_for("main.view_session", session_id=session_id))

    try:
        res = service.submit_step(
            session_id=session_id,
            outcome_id=outcome_id,
            result_code=result_code,
            raw_command_output=raw_command_output,
            user_notes=user_notes,
            safety_flag_id=safety_flag_id,
        )
    except (DiagnosticEngineError, ValueError) as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.view_session", session_id=session_id))

    if res["status"] == "active":
        return redirect(url_for("main.view_session", session_id=session_id))
    return redirect(url_for("main.view_report", incident_id=diag_session.incident_id))


@bp.route("/session/<session_id>/resume", methods=["POST"])
def resume_session(session_id: str):
    service = _service()
    t = get_translations(_lang())
    try:
        diag_session = service.resume_session(session_id)
    except KeyError:
        abort(404)
    except DiagnosticEngineError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.index"))

    flash(t["msg_session_resumed"], "success")
    return redirect(url_for("main.view_session", session_id=diag_session.session_id))


@bp.route("/session/<session_id>/undo", methods=["POST"])
def undo_last_step(session_id: str):
    service = _service()
    t = get_translations(_lang())
    try:
        diag_session = service.undo_last_step(session_id)
    except KeyError:
        abort(404)
    except DiagnosticEngineError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.view_session", session_id=session_id))

    flash(t["msg_step_undone"], "info")
    return redirect(url_for("main.view_session", session_id=diag_session.session_id))


@bp.route("/api/parse-output", methods=["POST"])
def api_parse_output():
    payload = request.get_json(silent=True) or {}
    parser_key = payload.get("parser_key")
    raw_output = payload.get("raw_output", "")
    target_os = payload.get("target_os", "windows")

    if not parser_key:
        return jsonify({"error": "parser_key is required"}), 400

    try:
        parsed = parse_command_output(parser_key, raw_output, target_os=target_os)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify(parsed.to_dict())


def _resolve_report_lang() -> str:
    requested = (request.args.get("report_lang") or "").strip().lower()
    if requested in ("zh", "en"):
        return requested
    return _lang()


@bp.route("/incidents/<incident_id>/report")
def view_report(incident_id: str):
    service = _service()
    report_lang = _resolve_report_lang()
    try:
        report_data = build_report_data(service, incident_id, lang=report_lang)
    except KeyError:
        abort(404)

    markdown_text = render_markdown_report(report_data, lang=report_lang)
    return render_template(
        "report.html",
        report=report_data,
        markdown_text=markdown_text,
        report_lang=report_lang,
    )


@bp.route("/incidents/<incident_id>/report/print")
def view_printable_report(incident_id: str):
    service = _service()
    report_lang = _resolve_report_lang()
    try:
        report_data = build_report_data(service, incident_id, lang=report_lang)
    except KeyError:
        abort(404)

    html_doc = render_printable_html_report(report_data, lang=report_lang)
    return Response(html_doc, mimetype="text/html; charset=utf-8")


@bp.route("/incidents/<incident_id>/report/markdown")
def download_markdown_report(incident_id: str):
    service = _service()
    report_lang = _resolve_report_lang()
    try:
        report_data = build_report_data(service, incident_id, lang=report_lang)
    except KeyError:
        abort(404)

    markdown_text = render_markdown_report(report_data, lang=report_lang)
    suffix = "zh" if report_lang == "zh" else "en"
    return Response(
        markdown_text,
        mimetype="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{incident_id}_report_{suffix}.md"'
        },
    )


@bp.route("/incidents/<incident_id>/resolution", methods=["POST"])
def record_resolution(incident_id: str):
    service = _service()
    resolution_notes = (request.form.get("resolution_notes") or "").strip()
    confirm_id_raw = (request.form.get("confirm_finding_id") or "").strip()
    confirm_finding_id = int(confirm_id_raw) if confirm_id_raw.isdigit() else None

    try:
        service.record_resolution(
            incident_id=incident_id,
            resolution_notes=resolution_notes,
            confirm_finding_id=confirm_finding_id,
        )
    except KeyError:
        abort(404)

    return redirect(url_for("main.view_report", incident_id=incident_id))
