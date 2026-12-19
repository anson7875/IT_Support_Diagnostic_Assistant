"""Incident and L1-to-L2 Escalation Handoff Report generator.

Builds structured report payloads from persisted incident/session records and
renders clean, handoff-ready Markdown and printable HTML reports in either
English (``en``) or Traditional Chinese (``zh``), strictly distinguishing
evidence-supported findings from confirmed root causes.
"""

from __future__ import annotations

import html
from typing import Any

from app.services.incident_service import IncidentService

REPORT_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "title": "IT Incident & Escalation Handoff Report",
        "sec_1": "1. Incident Summary",
        "sec_2": "2. Reported Symptoms",
        "sec_3": "3. Diagnostic Steps Performed",
        "sec_4": "4. Collected Evidence",
        "sec_5": "5. Ruled-Out Causes",
        "sec_6": "6. Findings & Root Cause Status",
        "sec_7": "7. Resolution & Recommendations",
        "lbl_id": "Incident ID",
        "lbl_status": "Status",
        "lbl_os": "Target OS",
        "lbl_device": "Device Type",
        "lbl_category": "Category",
        "lbl_workflow": "Workflow",
        "lbl_created": "Created At (UTC)",
        "lbl_not_started": "Not started",
        "lbl_safety_title": "SAFETY STOP ALERT",
        "lbl_trigger": "Trigger",
        "lbl_warning": "Warning",
        "lbl_required_action": "Required Action",
        "lbl_notes": "Notes",
        "lbl_source": "source",
        "lbl_root_cause_status": "Root Cause Status",
        "lbl_resolution": "Resolution Recorded",
        "lbl_recommendation": "Recommendation",
        "empty_steps": "No diagnostic steps recorded yet.",
        "empty_evidence": "No diagnostic evidence collected yet.",
        "empty_ruled_out": "None explicitly ruled out.",
        "empty_findings": "No diagnostic findings recorded.",
        "rc_confirmed": "Confirmed (verified by technician)",
        "rc_unconfirmed": "Unconfirmed (evidence-supported findings only; further L2 verification recommended)",
        "rc_undetermined": "Undetermined (insufficient diagnostic evidence)",
        "rec_resolved": "Verify stability with the end user and document any configuration changes.",
        "rec_continue": "Continue structured diagnostic workflow or escalate with attached evidence.",
        "rec_safety_prefix": "SAFETY PRIORITY",
        "html_lang": "en",
        "finding_confirmed": "CONFIRMED",
        "finding_evidence_supported": "EVIDENCE_SUPPORTED",
    },
    "zh": {
        "title": "IT 故障事件與升級交接報告",
        "sec_1": "1. 案件摘要",
        "sec_2": "2. 回報症狀",
        "sec_3": "3. 已執行診斷步驟",
        "sec_4": "4. 收集到的證據（Evidence）",
        "sec_5": "5. 已排除原因（Ruled-Out Causes）",
        "sec_6": "6. 診斷發現與根因狀態（Findings）",
        "sec_7": "7. 解決方案與建議事項",
        "lbl_id": "案件編號",
        "lbl_status": "狀態",
        "lbl_os": "目標作業系統",
        "lbl_device": "裝置類型",
        "lbl_category": "問題分類",
        "lbl_workflow": "診斷流程",
        "lbl_created": "建立時間（UTC）",
        "lbl_not_started": "尚未開始",
        "lbl_safety_title": "緊急安全停止警報（SAFETY STOP）",
        "lbl_trigger": "觸發紅旗",
        "lbl_warning": "安全警告",
        "lbl_required_action": "必要處置",
        "lbl_notes": "備註",
        "lbl_source": "來源",
        "lbl_root_cause_status": "根因確認狀態",
        "lbl_resolution": "已記錄解決方案",
        "lbl_recommendation": "後續建議",
        "empty_steps": "尚未記錄任何診斷步驟。",
        "empty_evidence": "尚未收集任何診斷證據。",
        "empty_ruled_out": "目前無明確排除項目。",
        "empty_findings": "目前無診斷發現紀錄。",
        "rc_confirmed": "已確認根因（經技術人員覆核）",
        "rc_unconfirmed": "未確認（僅有證據支持的發現；建議交由 L2 進一步驗證）",
        "rc_undetermined": "尚未判定（診斷證據不足）",
        "rec_resolved": "請與終端使用者確認系統穩定度，並記錄相關設定變更。",
        "rec_continue": "請接續結構化診斷流程，或連同已收集證據升級轉單處理。",
        "rec_safety_prefix": "安全優先處置",
        "html_lang": "zh-Hant",
        "finding_confirmed": "已確認 (CONFIRMED)",
        "finding_evidence_supported": "證據支持 (EVIDENCE_SUPPORTED)",
    },
}


def _normalize_lang(lang: str | None) -> str:
    return "zh" if lang == "zh" else "en"


def build_report_data(
    service: IncidentService, incident_id: str, lang: str = "en"
) -> dict[str, Any]:
    """Assemble traceable incident, session, evidence, and finding data for reporting."""
    report_lang = _normalize_lang(lang)
    labels = REPORT_LABELS[report_lang]

    incident = service.get_incident(incident_id)
    if incident is None:
        raise KeyError(f"Incident '{incident_id}' not found.")

    session_data: dict[str, Any] | None = None
    workflow_name: str | None = None
    workflow_id: str | None = incident.get("workflow_id")

    if incident.get("latest_session_id"):
        session = service.load_session(incident["latest_session_id"])
        session_data = session.to_dict()
        workflow_id = session.workflow_id
        try:
            workflow_name = service.kb.get_workflow(
                session.workflow_id, lang=report_lang
            )["workflow_name"]
        except KeyError:
            workflow_name = session.workflow_id

        if report_lang == "zh":
            for step in session_data.get("history", []):
                step["step_title"] = service.kb.get_localized_step_title(
                    workflow_id, step["step_id"], lang="zh"
                )
            session_data["ruled_out_causes"] = [
                service.kb.localize_ruled_out_cause(workflow_id, item, lang="zh")
                for item in session_data.get("ruled_out_causes", [])
            ]
            if session_data.get("safety_alert"):
                session_data["safety_alert"] = service.kb.localize_safety_alert(
                    workflow_id, session_data["safety_alert"], lang="zh"
                )

    raw_findings = service.get_findings(incident_id)
    findings: list[dict[str, Any]] = []
    for f in raw_findings:
        item = dict(f)
        if report_lang == "zh" and workflow_id:
            item["description"] = service.kb.localize_finding(
                workflow_id, item["step_id"], item["description"], lang="zh"
            )
        findings.append(item)

    confirmed_findings = [f for f in findings if f["status"] == "confirmed"]
    unconfirmed_findings = [f for f in findings if f["status"] != "confirmed"]

    root_cause_status = (
        labels["rc_confirmed"]
        if confirmed_findings
        else labels["rc_unconfirmed"]
        if unconfirmed_findings
        else labels["rc_undetermined"]
    )

    recommendations: list[str] = []
    if session_data:
        if session_data.get("safety_alert"):
            recommendations.append(
                f"{labels['rec_safety_prefix']}: {session_data['safety_alert']['escalation_instruction']}"
            )
        if session_data.get("escalation_reason"):
            recommendations.append(session_data["escalation_reason"])
    if not recommendations:
        if incident["status"] == "resolved":
            recommendations.append(labels["rec_resolved"])
        else:
            recommendations.append(labels["rec_continue"])

    return {
        "report_lang": report_lang,
        "incident": incident,
        "workflow_name": workflow_name,
        "session": session_data,
        "findings": findings,
        "root_cause_status": root_cause_status,
        "recommendations": recommendations,
    }


def render_markdown_report(
    report_data: dict[str, Any], lang: str | None = None
) -> str:
    """Render a handoff-ready Markdown report suitable for L1-to-L2 ticket escalation."""
    report_lang = _normalize_lang(lang or report_data.get("report_lang", "en"))
    L = REPORT_LABELS[report_lang]
    inc = report_data["incident"]
    session = report_data.get("session")
    findings = report_data.get("findings", [])

    lines: list[str] = [
        f"# {L['title']} (`{inc['incident_id']}`)",
        "",
        f"## {L['sec_1']}",
        f"- **{L['lbl_id']}:** `{inc['incident_id']}`",
        f"- **{L['lbl_status']}:** `{inc['status']}`",
        f"- **{L['lbl_os']}:** `{inc['target_os']}`",
        f"- **{L['lbl_device']}:** `{inc.get('device_type') or 'unknown'}`",
        f"- **{L['lbl_category']}:** `{inc.get('category') or 'unclassified'}`",
        f"- **{L['lbl_workflow']}:** `{inc.get('workflow_id') or 'N/A'}` ({report_data.get('workflow_name') or L['lbl_not_started']})",
        f"- **{L['lbl_created']}:** {inc['created_at']}",
        "",
        f"## {L['sec_2']}",
        inc["description"],
        "",
    ]

    if session and session.get("safety_alert"):
        alert = session["safety_alert"]
        lines.extend(
            [
                f"## {L['lbl_safety_title']}",
                f"- **{L['lbl_trigger']}:** {alert['label']} (`{alert['flag_id']}`)",
                f"- **{L['lbl_warning']}:** {alert['warning_message']}",
                f"- **{L['lbl_required_action']}:** {alert['escalation_instruction']}",
                "",
            ]
        )

    lines.append(f"## {L['sec_3']}")
    if session and session.get("history"):
        for idx, step in enumerate(session["history"], start=1):
            notes_part = (
                f" | {L['lbl_notes']}: {step['user_notes']}"
                if step.get("user_notes")
                else ""
            )
            lines.append(
                f"{idx}. **{step['step_id']} — {step['step_title']}** "
                f"(`{step['result_code']}` -> `{step['action_taken']}`): {step['summary']}{notes_part}"
            )
    else:
        lines.append(f"_{L['empty_steps']}_")
    lines.append("")

    lines.append(f"## {L['sec_4']}")
    if session and session.get("evidence"):
        for ev in session["evidence"]:
            lines.append(
                f"- **[{ev['step_id']} | {ev['evidence_type']} | {L['lbl_source']}: {ev['source']}]** "
                f"{ev['description']}"
            )
    else:
        lines.append(f"_{L['empty_evidence']}_")
    lines.append("")

    lines.append(f"## {L['sec_5']}")
    if session and session.get("ruled_out_causes"):
        for item in session["ruled_out_causes"]:
            lines.append(f"- {item}")
    else:
        lines.append(f"_{L['empty_ruled_out']}_")
    lines.append("")

    lines.extend(
        [
            f"## {L['sec_6']}",
            f"- **{L['lbl_root_cause_status']}:** {report_data['root_cause_status']}",
        ]
    )
    if findings:
        for finding in findings:
            st_label = (
                L["finding_confirmed"]
                if finding["status"] == "confirmed"
                else L["finding_evidence_supported"]
            )
            lines.append(
                f"- **[{st_label}]** ({finding['step_id']}): {finding['description']}"
            )
    else:
        lines.append(f"- _{L['empty_findings']}_")
    lines.append("")

    lines.append(f"## {L['sec_7']}")
    if inc.get("resolution_notes"):
        lines.append(f"- **{L['lbl_resolution']}:** {inc['resolution_notes']}")
    for rec in report_data.get("recommendations", []):
        lines.append(f"- **{L['lbl_recommendation']}:** {rec}")

    return "\n".join(lines).strip() + "\n"


def render_printable_html_report(
    report_data: dict[str, Any], lang: str | None = None
) -> str:
    """Render a clean, self-contained printable HTML incident handoff report."""
    report_lang = _normalize_lang(lang or report_data.get("report_lang", "en"))
    L = REPORT_LABELS[report_lang]
    inc = report_data["incident"]
    session = report_data.get("session")
    findings = report_data.get("findings", [])

    def esc(value: Any) -> str:
        return html.escape(str(value if value is not None else ""))

    safety_html = ""
    if session and session.get("safety_alert"):
        alert = session["safety_alert"]
        safety_html = (
            "<section class='safety-box'>"
            f"<h2>{esc(L['lbl_safety_title'])} ({esc(alert['flag_id'])})</h2>"
            f"<p><strong>{esc(L['lbl_trigger'])}:</strong> {esc(alert['label'])}</p>"
            f"<p><strong>{esc(L['lbl_warning'])}:</strong> {esc(alert['warning_message'])}</p>"
            f"<p><strong>{esc(L['lbl_required_action'])}:</strong> {esc(alert['escalation_instruction'])}</p>"
            "</section>"
        )

    steps_items = "".join(
        f"<li><strong>{esc(s['step_id'])} — {esc(s['step_title'])}</strong> "
        f"[<code>{esc(s['result_code'])}</code> &rarr; <code>{esc(s['action_taken'])}</code>]: "
        f"{esc(s['summary'])}</li>"
        for s in (session.get("history", []) if session else [])
    ) or f"<li><em>{esc(L['empty_steps'])}</em></li>"

    evidence_items = "".join(
        f"<li><strong>[{esc(e['step_id'])} | {esc(e['evidence_type'])}]</strong> "
        f"{esc(e['description'])} <em>({esc(L['lbl_source'])}: {esc(e['source'])})</em></li>"
        for e in (session.get("evidence", []) if session else [])
    ) or f"<li><em>{esc(L['empty_evidence'])}</em></li>"

    ruled_out_items = "".join(
        f"<li>{esc(item)}</li>"
        for item in (session.get("ruled_out_causes", []) if session else [])
    ) or f"<li><em>{esc(L['empty_ruled_out'])}</em></li>"

    finding_items = "".join(
        f"<li><strong>[{esc(L['finding_confirmed'] if f['status'] == 'confirmed' else L['finding_evidence_supported'])}]</strong> "
        f"({esc(f['step_id'])}): {esc(f['description'])}</li>"
        for f in findings
    ) or f"<li><em>{esc(L['empty_findings'])}</em></li>"

    rec_items = "".join(
        f"<li>{esc(rec)}</li>" for rec in report_data.get("recommendations", [])
    )

    resolution_html = (
        f"<p><strong>{esc(L['lbl_resolution'])}:</strong> {esc(inc['resolution_notes'])}</p>"
        if inc.get("resolution_notes")
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{esc(L['html_lang'])}">
<head>
  <meta charset="utf-8">
  <title>{esc(L['title'])} {esc(inc['incident_id'])}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft JhengHei", sans-serif; color: #1e293b; max-width: 860px; margin: 24px auto; padding: 0 16px; line-height: 1.5; }}
    h1 {{ border-bottom: 2px solid #0f172a; padding-bottom: 8px; font-size: 1.5rem; }}
    h2 {{ color: #0f172a; margin-top: 20px; font-size: 1.15rem; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }}
    .meta {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 16px; background: #f8fafc; padding: 12px; border-radius: 6px; border: 1px solid #e2e8f0; }}
    .safety-box {{ background: #fef2f2; border: 2px solid #dc2626; padding: 12px 16px; border-radius: 6px; margin: 16px 0; }}
    .safety-box h2 {{ color: #b91c1c; border-bottom: none; margin-top: 0; }}
    code {{ background: #f1f5f9; padding: 1px 5px; border-radius: 4px; font-size: 0.9em; }}
    @media print {{ body {{ margin: 0; max-width: none; }} }}
  </style>
</head>
<body>
  <h1>{esc(L['title'])} ({esc(inc['incident_id'])})</h1>
  <div class="meta">
    <div><strong>{esc(L['lbl_status'])}:</strong> <code>{esc(inc['status'])}</code></div>
    <div><strong>{esc(L['lbl_os'])}:</strong> <code>{esc(inc['target_os'])}</code></div>
    <div><strong>{esc(L['lbl_device'])}:</strong> <code>{esc(inc.get('device_type') or 'unknown')}</code></div>
    <div><strong>{esc(L['lbl_category'])}:</strong> <code>{esc(inc.get('category') or 'unclassified')}</code></div>
    <div><strong>{esc(L['lbl_workflow'])}:</strong> <code>{esc(inc.get('workflow_id') or 'N/A')}</code> ({esc(report_data.get('workflow_name') or L['lbl_not_started'])})</div>
    <div><strong>{esc(L['lbl_created'])}:</strong> {esc(inc['created_at'])}</div>
  </div>
  {safety_html}
  <h2>{esc(L['sec_2'])}</h2>
  <p>{esc(inc['description'])}</p>
  <h2>{esc(L['sec_3'])}</h2>
  <ol>{steps_items}</ol>
  <h2>{esc(L['sec_4'])}</h2>
  <ul>{evidence_items}</ul>
  <h2>{esc(L['sec_5'])}</h2>
  <ul>{ruled_out_items}</ul>
  <h2>{esc(L['sec_6'])}</h2>
  <p><strong>{esc(L['lbl_root_cause_status'])}:</strong> {esc(report_data['root_cause_status'])}</p>
  <ul>{finding_items}</ul>
  <h2>{esc(L['sec_7'])}</h2>
  {resolution_html}
  <ul>{rec_items}</ul>
</body>
</html>
"""
