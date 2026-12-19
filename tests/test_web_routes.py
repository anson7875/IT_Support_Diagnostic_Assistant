"""Automated tests for the bilingual Flask web application routes and API."""

from __future__ import annotations

from pathlib import Path

from app import create_app


def _make_client(tmp_path: Path):
    app = create_app(db_path=tmp_path / "web_test.db", testing=True)
    return app.test_client()


def test_homepage_and_language_toggle(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Default Traditional Chinese UI
    res_zh = client.get("/")
    assert res_zh.status_code == 200
    assert "IT 支援診斷與案件管理系統" in res_zh.get_data(as_text=True)

    # Switch to English
    res_en = client.get("/set-lang/en", follow_redirects=True)
    assert res_en.status_code == 200
    assert "IT Support Diagnostic &amp; Case Management" in res_en.get_data(as_text=True)


def test_end_to_end_web_flow_and_report_exports(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # 1. Create incident -> redirects to active session
    res_create = client.post(
        "/incidents/create",
        data={
            "description": "My MacBook is connected to Wi-Fi but has no internet",
            "target_os": "macos",
        },
        follow_redirects=False,
    )
    assert res_create.status_code == 302
    session_url = res_create.headers["Location"]
    assert "/session/SES-" in session_url

    # 2. View Step 1 -> shows macOS command & Cross-OS Learning Panel
    res_step1 = client.get(session_url)
    html1 = res_step1.get_data(as_text=True)
    assert res_step1.status_code == 200
    assert "NET-001-S1" in html1
    assert "networksetup -listallhardwareports" in html1
    assert "WINDOWS" in html1 and "LINUX" in html1 and "MACOS" in html1

    # 3. Submit Step 1 -> advances to Step 2 (IP config with parser)
    res_sub1 = client.post(
        f"{session_url}/submit",
        data={"selection": "outcome:link_connected"},
        follow_redirects=True,
    )
    assert "NET-001-S2" in res_sub1.get_data(as_text=True)

    # 4. Call JSON parser API directly
    api_res = client.post(
        "/api/parse-output",
        json={
            "parser_key": "ip_config",
            "target_os": "macos",
            "raw_output": "inet 169.254.42.18 netmask 0xffff0000\nstatus: active",
        },
    )
    assert api_res.status_code == 200
    payload = api_res.get_json()
    assert payload["suggested_outcome_id"] == "apipa_or_no_ip"

    # 5. Submit Step 2 with raw command output -> Step 2B -> Escalate -> Report
    client.post(
        f"{session_url}/submit",
        data={"raw_command_output": "inet 169.254.42.18 netmask 0xffff0000\nstatus: active"},
        follow_redirects=True,
    )
    res_final = client.post(
        f"{session_url}/submit",
        data={"selection": "outcome:dhcp_renewal_failed"},
        follow_redirects=False,
    )
    assert res_final.status_code == 302
    report_url = res_final.headers["Location"]
    assert "/report" in report_url

    # 6. Verify Report page, Printable HTML, and Markdown download
    res_report = client.get(report_url)
    assert res_report.status_code == 200
    assert "169.254.42.18" in res_report.get_data(as_text=True)

    res_print = client.get(f"{report_url}/print")
    assert res_print.status_code == 200
    assert "<!DOCTYPE html>" in res_print.get_data(as_text=True)

    # Default session language is zh -> report markdown defaults to zh
    res_md_zh = client.get(f"{report_url}/markdown")
    assert res_md_zh.status_code == 200
    assert "IT 故障事件與升級交接報告" in res_md_zh.get_data(as_text=True)

    # Explicit report_lang=en toggle -> English handoff report
    res_md_en = client.get(f"{report_url}/markdown?report_lang=en")
    assert res_md_en.status_code == 200
    assert "# IT Incident" in res_md_en.get_data(as_text=True)


def test_ambiguous_incident_prompts_workflow_selection(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.post(
        "/incidents/create",
        data={"description": "wifi slow", "target_os": "windows"},
    )
    assert res.status_code == 200
    assert "NET-001" in res.get_data(as_text=True)
    assert "OS-001" in res.get_data(as_text=True)


def test_session_step_content_localized_in_zh_and_en(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res_create = client.post(
        "/incidents/create",
        data={
            "description": "我的 MacBook 連上 Wi-Fi 但無法上網",
            "target_os": "macos",
        },
        follow_redirects=False,
    )
    session_url = res_create.headers["Location"]

    # Default zh: step title, outcomes, and floating buttons are Traditional Chinese
    html_zh = client.get(session_url).get_data(as_text=True)
    assert "檢查實體網路線與 Wi-Fi 連線狀態" in html_zh
    assert "學習筆記" in html_zh
    assert "診斷進度" in html_zh
    assert "networksetup -listallhardwareports" in html_zh  # Command stays intact

    # Switch to English: step title and drawer switch to English
    client.get("/set-lang/en")
    html_en = client.get(session_url).get_data(as_text=True)
    assert "Verify Physical Link and Wi-Fi Association" in html_en
    assert "Learning Notes" in html_en


def test_friendly_flash_on_empty_step_submit(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res_create = client.post(
        "/incidents/create",
        data={"description": "PC won't power on", "target_os": "windows"},
        follow_redirects=False,
    )
    session_url = res_create.headers["Location"]

    res_empty = client.post(f"{session_url}/submit", data={}, follow_redirects=False)
    assert res_empty.status_code == 302
    assert res_empty.headers["Location"].endswith(session_url)

    html = client.get(session_url).get_data(as_text=True)
    assert "alert-warning" in html
    assert "請先選擇測試結果" in html


def test_resume_undo_filter_and_delete_routes(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res_create = client.post(
        "/incidents/create",
        data={"description": "MacBook Wi-Fi no internet", "target_os": "macos"},
        follow_redirects=False,
    )
    session_url = res_create.headers["Location"]
    session_id = session_url.rsplit("/", 1)[-1]

    # Submit step 1 then undo via route
    client.post(f"{session_url}/submit", data={"selection": "outcome:link_connected"})
    assert "NET-001-S2" in client.get(session_url).get_data(as_text=True)
    res_undo = client.post(f"{session_url}/undo", follow_redirects=True)
    assert "NET-001-S1" in res_undo.get_data(as_text=True)

    # Pause then resume via route
    client.post(f"{session_url}/submit", data={"selection": "fallback:not_performed"})
    home_paused = client.get("/?status=paused").get_data(as_text=True)
    assert "恢復診斷" in home_paused
    res_resume = client.post(f"/session/{session_id}/resume", follow_redirects=True)
    assert "NET-001-S1" in res_resume.get_data(as_text=True)

    # Delete incident via route
    app = client.application
    inc_id = app.config["INCIDENT_SERVICE"].load_session(session_id).incident_id
    res_del = client.post(f"/incidents/{inc_id}/delete", follow_redirects=True)
    assert res_del.status_code == 200
    assert app.config["INCIDENT_SERVICE"].get_incident(inc_id) is None


def test_csrf_protection_enforced_when_enabled(tmp_path: Path) -> None:
    import re

    app = create_app(
        db_path=tmp_path / "csrf_test.db",
        testing=True,
        csrf_enabled=True,
    )
    client = app.test_client()

    # Load homepage to establish session + CSRF token
    html = client.get("/").get_data(as_text=True)
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert match is not None
    token = match.group(1)

    # Form POST without token -> 403
    res_no_token = client.post(
        "/incidents/create",
        data={"description": "Test CSRF", "target_os": "windows"},
    )
    assert res_no_token.status_code == 403

    # Form POST with valid token -> 302 redirect
    res_with_token = client.post(
        "/incidents/create",
        data={
            "csrf_token": token,
            "description": "My PC won't power on",
            "target_os": "windows",
        },
        follow_redirects=False,
    )
    assert res_with_token.status_code == 302

    # JSON API POST without header -> 403
    res_api_no = client.post(
        "/api/parse-output",
        json={"parser_key": "ping", "raw_output": "Request timed out."},
    )
    assert res_api_no.status_code == 403

    # JSON API POST with X-CSRF-Token header -> 200
    res_api_ok = client.post(
        "/api/parse-output",
        headers={"X-CSRF-Token": token},
        json={"parser_key": "ping", "raw_output": "Request timed out."},
    )
    assert res_api_ok.status_code == 200


def test_learning_hub_and_localized_progress_drawer(tmp_path: Path) -> None:
    client = _make_client(tmp_path)

    # Default zh Learning Hub shows all 5 workflows
    res_learn = client.get("/learn")
    html_learn = res_learn.get_data(as_text=True)
    assert res_learn.status_code == 200
    assert "跨 OS 診斷與指令速查中心" in html_learn
    for wid in ("NET-001", "NET-002", "HW-001", "OS-001", "OS-002"):
        assert wid in html_learn

    # Category filter & search
    html_os = client.get("/learn?category=os&q=BSOD").get_data(as_text=True)
    assert "OS-002" in html_os
    assert "NET-001" not in html_os

    # English toggle on Learning Hub
    client.get("/set-lang/en")
    html_en = client.get("/learn").get_data(as_text=True)
    assert "Cross-OS Diagnostic &amp; Command Reference Hub" in html_en

    # Progress drawer localizes history & ruled-out causes in zh mode
    client.get("/set-lang/zh")
    res_create = client.post(
        "/incidents/create",
        data={"description": "My MacBook is connected to Wi-Fi but has no internet", "target_os": "macos"},
        follow_redirects=False,
    )
    session_url = res_create.headers["Location"]
    client.post(f"{session_url}/submit", data={"selection": "outcome:link_connected"})
    session_html = client.get(session_url).get_data(as_text=True)
    assert "檢查實體網路線與 Wi-Fi 連線狀態" in session_html
    assert "飛航模式已開啟" in session_html
