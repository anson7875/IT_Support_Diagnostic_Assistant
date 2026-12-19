"""Optional idempotent demo seed data for public preview deployments.

Triggered only when ``DEMO_SEED=1`` (or ``seed_demo=True`` in ``create_app``)
and the database contains no existing incidents. Creates three realistic
bilingual cases (English & Traditional Chinese HK) using the real diagnostic
service so all evidence records and findings are genuine and traceable.
"""

from __future__ import annotations

from app.services.incident_service import IncidentService


def seed_demo_incidents(service: IncidentService) -> int:
    """Seed three sample incidents if the database is empty. Returns count created."""
    if service.list_incidents(limit=1):
        return 0

    created_count = 0

    # 1. Resolved macOS Networking case (English) — full OSI diagnostic trail
    net_case = service.create_incident(
        description=(
            "My MacBook is connected to Wi-Fi but has no internet and shows 169.254.42.18"
        ),
        target_os="macos",
        workflow_id="NET-001",
    )
    net_inc_id = net_case["incident"]["incident_id"]
    net_ses_id = net_case["session"]["session_id"]
    service.submit_step(net_ses_id, outcome_id="link_connected")
    service.submit_step(
        net_ses_id,
        raw_command_output=(
            "en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500\n"
            "    inet 169.254.42.18 netmask 0xffff0000 broadcast 169.254.255.255\n"
            "    status: active"
        ),
    )
    service.submit_step(
        net_ses_id,
        outcome_id="dhcp_renewed_valid_ip",
        user_notes="Renewed DHCP lease; received 192.168.1.48 with gateway 192.168.1.1.",
    )
    service.submit_step(net_ses_id, outcome_id="gateway_ping_success")
    service.submit_step(net_ses_id, outcome_id="external_ip_reachable")
    service.submit_step(net_ses_id, outcome_id="dns_succeeded")
    net_findings = service.get_findings(net_inc_id)
    service.record_resolution(
        net_inc_id,
        resolution_notes=(
            "Renewed DHCP lease and verified router DHCP pool availability. "
            "Confirmed full internet connectivity and DNS resolution."
        ),
        confirm_finding_id=net_findings[0]["id"] if net_findings else None,
    )
    created_count += 1

    # 2. In-progress Linux OS Performance case (English) — ready to continue
    os_case = service.create_incident(
        description="Ubuntu Linux server is extremely slow with high CPU usage",
        target_os="linux",
        workflow_id="OS-001",
    )
    os_ses_id = os_case["session"]["session_id"]
    service.submit_step(
        os_ses_id,
        outcome_id="cpu_saturated",
        user_notes="Observed load average 9.4 on a 4-vCPU host during peak hours.",
    )
    created_count += 1

    # 3. Safety-Stop Hardware case (Traditional Chinese HK) — demonstrates priority override
    hw_case = service.create_incident(
        description="公司部手提電腦開唔到機，電池發脹而且有燶味",
        target_os="windows",
        workflow_id="HW-001",
    )
    hw_ses_id = hw_case["session"]["session_id"]
    service.submit_step(
        hw_ses_id,
        safety_flag_id="HW-RF-02",
        user_notes="現場觀察到電池鼓脹並伴隨焦味，已立即停止通電並隔離設備。",
    )
    created_count += 1

    return created_count
