"""Integration tests for SQLite incident persistence and handoff report generation."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.database.db import Database
from app.diagnostic.diagnostic_engine import DiagnosticEngineError
from app.knowledge.knowledge_base import KnowledgeBase
from app.services.incident_service import IncidentService
from app.services.report_service import (
    build_report_data,
    render_markdown_report,
    render_printable_html_report,
)
from app.services.seed_service import seed_demo_incidents


def _build_service(tmp_path: Path) -> IncidentService:
    db = Database(tmp_path / "test_incidents.db")
    db.init_db()
    kb = KnowledgeBase()
    kb.load_all()
    return IncidentService(db, kb)


def test_full_persisted_network_escalation_and_reports(tmp_path: Path) -> None:
    service = _build_service(tmp_path)

    created = service.create_incident(
        description="My MacBook is connected to Wi-Fi but has no internet",
        target_os="macos",
    )
    incident_id = created["incident"]["incident_id"]
    session_id = created["session"]["session_id"]

    assert created["incident"]["workflow_id"] == "NET-001"
    assert created["incident"]["target_os"] == "macos"

    # Step 1: Link connected
    service.submit_step(session_id, outcome_id="link_connected")

    # Step 2: Paste macOS APIPA output -> auto-routes to S2B
    apipa_snippet = """
    en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
        inet 169.254.42.18 netmask 0xffff0000 broadcast 169.254.255.255
        status: active
    """
    res2 = service.submit_step(session_id, raw_command_output=apipa_snippet)
    assert res2["next_step_id"] == "NET-001-S2B"

    # Step 2B: DHCP renewal failed -> escalated
    res3 = service.submit_step(
        session_id,
        outcome_id="dhcp_renewal_failed",
        user_notes="Still 169.254.42.18 after Renew DHCP Lease",
    )
    assert res3["status"] == "escalated"

    # Re-instantiate a fresh service pointing at the same SQLite DB to verify persistence
    fresh_service = _build_service(tmp_path)
    reloaded_incident = fresh_service.get_incident(incident_id)
    assert reloaded_incident is not None
    assert reloaded_incident["status"] == "escalated"

    report_data = build_report_data(fresh_service, incident_id)
    assert "Unconfirmed" in report_data["root_cause_status"]

    md = render_markdown_report(report_data)
    assert incident_id in md
    assert "Airplane Mode enabled" in md  # Ruled-out cause
    assert "169.254.42.18" in md  # Parsed APIPA evidence
    assert "EVIDENCE_SUPPORTED" in md

    html_doc = render_printable_html_report(report_data)
    assert "<html" in html_doc
    assert incident_id in html_doc
    assert "Ruled-Out Causes" in html_doc


def test_safety_stop_persisted_and_highlighted_in_report(tmp_path: Path) -> None:
    service = _build_service(tmp_path)
    created = service.create_incident(
        description="Desktop PC won't power on",
        target_os="windows",
    )
    incident_id = created["incident"]["incident_id"]
    session_id = created["session"]["session_id"]

    res = service.submit_step(
        session_id,
        safety_flag_id="HW-RF-01",
        user_notes="Faint burning smell near rear PSU",
    )
    assert res["status"] == "safety_stop"

    inc = service.get_incident(incident_id)
    assert inc is not None
    assert inc["status"] == "safety_stop"

    report_data = build_report_data(service, incident_id)
    md = render_markdown_report(report_data)
    html_doc = render_printable_html_report(report_data)
    assert "SAFETY STOP ALERT" in md
    assert "HW-RF-01" in html_doc


def test_technician_resolution_and_explicit_root_cause_confirmation(tmp_path: Path) -> None:
    service = _build_service(tmp_path)
    created = service.create_incident(
        description="Ubuntu Linux machine is very slow with high CPU usage",
        target_os="linux",
    )
    incident_id = created["incident"]["incident_id"]
    session_id = created["session"]["session_id"]

    service.submit_step(session_id, outcome_id="cpu_saturated")
    service.submit_step(session_id, outcome_id="runaway_user_app")

    findings = service.get_findings(incident_id)
    assert len(findings) >= 1
    assert all(f["status"] == "evidence_supported" for f in findings)

    # Explicitly confirm the last finding and record resolution notes
    service.record_resolution(
        incident_id,
        resolution_notes="Restarted runaway browser process; CPU dropped to 8%.",
        confirm_finding_id=findings[-1]["id"],
    )

    report_data = build_report_data(service, incident_id)
    assert report_data["root_cause_status"].startswith("Confirmed")
    md = render_markdown_report(report_data)
    assert "CONFIRMED" in md
    assert "Restarted runaway browser process" in md


def test_resume_undo_and_audit_lock(tmp_path: Path) -> None:
    service = _build_service(tmp_path)
    created = service.create_incident(
        description="My MacBook is connected to Wi-Fi but has no internet",
        target_os="macos",
    )
    incident_id = created["incident"]["incident_id"]
    session_id = created["session"]["session_id"]

    # Step 1 Visit 1: inconclusive (stays on S1 with visit_count=1 and 1 test_result)
    service.submit_step(session_id, result_code="inconclusive", user_notes="First check")
    s_after_inc = service.load_session(session_id)
    assert s_after_inc.current_step_id == "NET-001-S1"
    assert s_after_inc.visit_counts["NET-001-S1"] == 1
    ev_after_visit1 = len(s_after_inc.evidence)

    # Step 1 Visit 2: link_connected -> advances to S2 with ruled_out causes
    service.submit_step(session_id, outcome_id="link_connected", user_notes="Second check")
    s_after_v2 = service.load_session(session_id)
    assert s_after_v2.current_step_id == "NET-001-S2"
    assert len(s_after_v2.ruled_out_causes) > 0

    # Undo Visit 2 -> back to S1, preserves Visit 1 evidence, clears Visit 2 ruled_out causes
    undone = service.undo_last_step(session_id)
    assert undone.status == "active"
    assert undone.current_step_id == "NET-001-S1"
    assert undone.visit_counts == {"NET-001-S1": 1}
    assert len(undone.evidence) == ev_after_visit1
    assert undone.ruled_out_causes == []

    # Pause via not_performed -> resume_session restores active status
    service.submit_step(session_id, result_code="not_performed")
    assert service.load_session(session_id).status == "paused"
    assert service.get_incident(incident_id)["status"] == "paused"

    resumed = service.resume_session(session_id)
    assert resumed.status == "active"
    assert service.get_incident(incident_id)["status"] == "in_progress"

    # Undo also removes findings added by the undone step
    service.submit_step(session_id, outcome_id="link_connected")
    service.submit_step(session_id, outcome_id="apipa_or_no_ip")
    assert len(service.get_findings(incident_id)) == 1
    undone_s2 = service.undo_last_step(session_id)
    assert undone_s2.current_step_id == "NET-001-S2"
    assert len(service.get_findings(incident_id)) == 0

    # Safety-stop locks session against undo and resume
    service.submit_step(session_id, safety_flag_id="NET-RF-01")
    with pytest.raises(DiagnosticEngineError):
        service.undo_last_step(session_id)
    with pytest.raises(DiagnosticEngineError):
        service.resume_session(session_id)


def test_list_incidents_filters_and_delete_cascade(tmp_path: Path) -> None:
    service = _build_service(tmp_path)
    c1 = service.create_incident("Mac Wi-Fi broken", target_os="macos", workflow_id="NET-001")
    c2 = service.create_incident("Linux CPU spike", target_os="linux", workflow_id="OS-001")
    service.submit_step(c2["session"]["session_id"], result_code="not_performed")

    assert len(service.list_incidents(target_os="macos")) == 1
    assert len(service.list_incidents(status="paused")) == 1
    assert len(service.list_incidents(query="CPU")) == 1
    assert len(service.list_incidents(query=c1["incident"]["incident_id"])) == 1
    assert service.list_incidents(query="nonexistent-xyz") == []

    # Delete cascades cleanly
    inc1_id = c1["incident"]["incident_id"]
    ses1_id = c1["session"]["session_id"]
    assert service.delete_incident(inc1_id) is True
    assert service.delete_incident(inc1_id) is False
    assert service.get_incident(inc1_id) is None
    with pytest.raises(KeyError):
        service.load_session(ses1_id)


def test_seed_demo_incidents_is_idempotent(tmp_path: Path) -> None:
    service = _build_service(tmp_path)
    assert seed_demo_incidents(service) == 3
    # Second call does not duplicate rows
    assert seed_demo_incidents(service) == 0

    all_inc = service.list_incidents(limit=10)
    assert len(all_inc) == 3
    statuses = {inc["status"] for inc in all_inc}
    assert statuses == {"resolved", "in_progress", "safety_stop"}


def test_bilingual_chinese_and_english_reports(tmp_path: Path) -> None:
    service = _build_service(tmp_path)
    created = service.create_incident(
        description="MacBook Wi-Fi connected but no internet",
        target_os="macos",
        workflow_id="NET-001",
    )
    inc_id = created["incident"]["incident_id"]
    ses_id = created["session"]["session_id"]

    service.submit_step(ses_id, outcome_id="link_connected")
    service.submit_step(ses_id, outcome_id="apipa_or_no_ip")

    report_zh = build_report_data(service, inc_id, lang="zh")
    md_zh = render_markdown_report(report_zh)
    html_zh = render_printable_html_report(report_zh)
    assert "IT 故障事件與升級交接報告" in md_zh
    assert "檢查實體網路線與 Wi-Fi 連線狀態" in md_zh
    assert "飛航模式已開啟" in md_zh
    assert 'lang="zh-Hant"' in html_zh

    report_en = build_report_data(service, inc_id, lang="en")
    md_en = render_markdown_report(report_en)
    assert "# IT Incident & Escalation Handoff Report" in md_en
    assert "Airplane Mode enabled" in md_en
