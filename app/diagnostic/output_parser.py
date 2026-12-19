"""Lightweight deterministic command output parser.

Parses pasted terminal outputs for selected common cross-OS networking
commands (Windows, Linux, macOS) using regular expressions to extract
structured evidence and suggest normalized diagnostic results without
relying on external AI APIs.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

IPV4_PATTERN = r"(?:\d{1,3}\.){3}\d{1,3}"


@dataclass(frozen=True)
class ParsedCommandResult:
    """Structured result returned by deterministic command output parsers."""

    parser_key: str
    target_os: str
    suggested_result_code: str
    suggested_outcome_id: str | None
    extracted_metrics: dict[str, Any] = field(default_factory=dict)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the parsed result into a plain dictionary."""
        return asdict(self)


def _is_valid_ipv4(ip: str) -> bool:
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    return all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)


def _is_apipa(ip: str) -> bool:
    return ip.startswith("169.254.")


def parse_ip_config(
    raw_output: str, target_os: str = "windows"
) -> ParsedCommandResult:
    """Parse IP configuration output from Windows ``ipconfig``, Linux ``ip a``/``ip r``, or macOS ``ifconfig``/``route``.

    Extracts non-loopback IPv4 addresses, APIPA flags, default gateway, and
    interface-down indicators to suggest a normalized test result.
    """
    os_key = target_os.lower()
    text = (raw_output or "").strip()
    if not text:
        return ParsedCommandResult(
            parser_key="ip_config",
            target_os=os_key,
            suggested_result_code="inconclusive",
            suggested_outcome_id=None,
            extracted_metrics={},
            summary="No terminal output provided to parse.",
        )

    ipv4_candidates: list[str] = []

    # Windows ipconfig format (English & Traditional Chinese):
    # "IPv4 Address. . . . . . . . . . . : 192.168.1.25(Preferred)"
    # "自動設定 IPv4 位址 . . . . . . . : 169.254.12.34(偏好選項)"
    for match in re.finditer(
        rf"(?:IPv4\s*(?:Address|位址))[^\n:：]*[:：]\s*({IPV4_PATTERN})",
        text,
        re.IGNORECASE,
    ):
        ipv4_candidates.append(match.group(1))

    # Linux/macOS format: "inet 192.168.1.25/24 ..." or "inet 192.168.1.25 netmask ..."
    for match in re.finditer(
        rf"(?<!\w)inet\s+({IPV4_PATTERN})(?:/\d+)?\b", text
    ):
        ipv4_candidates.append(match.group(1))

    # Deduplicate while preserving order and filtering loopback/invalid IPs
    ipv4_addresses: list[str] = []
    for ip in ipv4_candidates:
        if _is_valid_ipv4(ip) and not ip.startswith("127.") and ip not in ipv4_addresses:
            ipv4_addresses.append(ip)

    # Extract Default Gateway across Windows (EN/ZH-Hant), Linux (`ip r`), and macOS (`route -n get default`)
    gateway: str | None = None
    gateway_patterns = [
        rf"(?:Default Gateway|預設閘道)[^\n:：]*[:：]\s*({IPV4_PATTERN})",
        rf"default\s+via\s+({IPV4_PATTERN})",
        rf"gateway:\s*({IPV4_PATTERN})",
    ]
    for pattern in gateway_patterns:
        gw_match = re.search(pattern, text, re.IGNORECASE)
        if gw_match and _is_valid_ipv4(gw_match.group(1)):
            gateway = gw_match.group(1)
            break

    has_blank_gateway_label = (
        gateway is None
        and re.search(
            r"(?:Default Gateway|預設閘道)[^\n:：]*[:：]\s*(?:\r?\n|$)",
            text,
            re.IGNORECASE,
        )
        is not None
    )

    apipa_addresses = [ip for ip in ipv4_addresses if _is_apipa(ip)]
    non_apipa_addresses = [ip for ip in ipv4_addresses if not _is_apipa(ip)]

    interface_down = bool(
        re.search(
            r"Media disconnected|媒體已中斷連線|status:\s*inactive|NO-CARRIER|state\s+DOWN",
            text,
            re.IGNORECASE,
        )
    )

    metrics: dict[str, Any] = {
        "ipv4_addresses": ipv4_addresses,
        "has_apipa": bool(apipa_addresses),
        "default_gateway": gateway,
        "interface_down_detected": interface_down,
    }

    if apipa_addresses and not non_apipa_addresses:
        return ParsedCommandResult(
            parser_key="ip_config",
            target_os=os_key,
            suggested_result_code="abnormal",
            suggested_outcome_id="apipa_or_no_ip",
            extracted_metrics=metrics,
            summary=(
                f"APIPA link-local IP detected ({', '.join(apipa_addresses)}); "
                "device failed to obtain a valid DHCP lease."
            ),
        )

    if non_apipa_addresses:
        if has_blank_gateway_label:
            return ParsedCommandResult(
                parser_key="ip_config",
                target_os=os_key,
                suggested_result_code="abnormal",
                suggested_outcome_id="apipa_or_no_ip",
                extracted_metrics=metrics,
                summary=(
                    f"IPv4 address found ({non_apipa_addresses[0]}), "
                    "but Default Gateway is blank."
                ),
            )
        gw_note = (
            f"Default Gateway: {gateway}"
            if gateway
            else "Default Gateway not present in pasted snippet"
        )
        return ParsedCommandResult(
            parser_key="ip_config",
            target_os=os_key,
            suggested_result_code="normal",
            suggested_outcome_id="valid_ip_and_gateway",
            extracted_metrics=metrics,
            summary=f"Valid IPv4 detected ({non_apipa_addresses[0]}). {gw_note}.",
        )

    if interface_down:
        return ParsedCommandResult(
            parser_key="ip_config",
            target_os=os_key,
            suggested_result_code="abnormal",
            suggested_outcome_id="interface_down",
            extracted_metrics=metrics,
            summary="Network interface reports disconnected/inactive status with no IPv4 address.",
        )

    return ParsedCommandResult(
        parser_key="ip_config",
        target_os=os_key,
        suggested_result_code="inconclusive",
        suggested_outcome_id=None,
        extracted_metrics=metrics,
        summary="Could not reliably extract IPv4 or interface state from the pasted output.",
    )


def parse_ping(raw_output: str, target_os: str = "windows") -> ParsedCommandResult:
    """Parse ``ping`` output from Windows, Linux, or macOS.

    Extracts packets transmitted/received, packet loss percentage, and average
    round-trip latency to suggest whether connectivity succeeded or failed.
    """
    os_key = target_os.lower()
    text = (raw_output or "").strip()
    if not text:
        return ParsedCommandResult(
            parser_key="ping",
            target_os=os_key,
            suggested_result_code="inconclusive",
            suggested_outcome_id=None,
            extracted_metrics={},
            summary="No ping output provided to parse.",
        )

    transmitted: int | None = None
    received: int | None = None
    packet_loss_pct: float | None = None
    avg_latency_ms: float | None = None

    # Windows: "Packets: Sent = 4, Received = 4, Lost = 0 (0% loss)"
    win_pkt = re.search(
        r"Sent\s*=\s*(\d+),\s*Received\s*=\s*(\d+),\s*Lost\s*=\s*\d+\s*\((\d+(?:\.\d+)?)%\s*loss\)",
        text,
        re.IGNORECASE,
    )
    if win_pkt:
        transmitted = int(win_pkt.group(1))
        received = int(win_pkt.group(2))
        packet_loss_pct = float(win_pkt.group(3))

    # Windows (Traditional Chinese): "封包: 已傳送 = 4，已收到 = 4，已遺失 = 0 (0% 遺失)"
    zh_win_pkt = re.search(
        r"已傳送\s*=\s*(\d+)[,，]\s*已收到\s*=\s*(\d+)[,，]\s*已遺失\s*=\s*\d+\s*\((\d+(?:\.\d+)?)%\s*遺失\)",
        text,
    )
    if zh_win_pkt and packet_loss_pct is None:
        transmitted = int(zh_win_pkt.group(1))
        received = int(zh_win_pkt.group(2))
        packet_loss_pct = float(zh_win_pkt.group(3))

    # Linux / macOS:
    # "4 packets transmitted, 4 received, 0% packet loss"
    # "4 packets transmitted, 4 packets received, 0.0% packet loss"
    unix_pkt = re.search(
        r"(\d+)\s+packets\s+transmitted,\s*(\d+)\s+(?:packets\s+)?received,\s*(\d+(?:\.\d+)?)%\s+packet\s+loss",
        text,
        re.IGNORECASE,
    )
    if unix_pkt and packet_loss_pct is None:
        transmitted = int(unix_pkt.group(1))
        received = int(unix_pkt.group(2))
        packet_loss_pct = float(unix_pkt.group(3))

    # Windows latency (EN & ZH-Hant): "Average = 12ms" / "平均 = 12ms"
    win_avg = re.search(r"(?:Average|平均)\s*=\s*(\d+(?:\.\d+)?)\s*ms", text, re.IGNORECASE)
    if win_avg:
        avg_latency_ms = float(win_avg.group(1))

    # Linux / macOS latency:
    # "rtt min/avg/max/mdev = 1.123/2.456/3.789/0.500 ms"
    # "round-trip min/avg/max/stddev = 1.234/2.345/3.456/0.400 ms"
    unix_avg = re.search(
        r"min/avg/max/(?:mdev|stddev)\s*=\s*\d+(?:\.\d+)?/(\d+(?:\.\d+)?)/",
        text,
        re.IGNORECASE,
    )
    if unix_avg and avg_latency_ms is None:
        avg_latency_ms = float(unix_avg.group(1))

    failure_indicator = bool(
        re.search(
            r"Request timed out|Destination host unreachable|100(?:\.0)?%\s*(?:packet\s+)?loss|"
            r"could not find host|Name or service not known|cannot resolve|General failure|"
            r"要求等候逾時|無法連線到目的地主機|找不到主機|一般失敗|100(?:\.0)?%\s*遺失",
            text,
            re.IGNORECASE,
        )
    )

    metrics: dict[str, Any] = {
        "transmitted": transmitted,
        "received": received,
        "packet_loss_pct": packet_loss_pct,
        "avg_latency_ms": avg_latency_ms,
    }

    if packet_loss_pct is not None:
        if packet_loss_pct == 0.0:
            latency_str = (
                f", avg latency {avg_latency_ms} ms"
                if avg_latency_ms is not None
                else ""
            )
            return ParsedCommandResult(
                parser_key="ping",
                target_os=os_key,
                suggested_result_code="normal",
                suggested_outcome_id=None,
                extracted_metrics=metrics,
                summary=f"Ping succeeded: {received}/{transmitted} received (0% loss{latency_str}).",
            )
        if packet_loss_pct >= 100.0 or received == 0:
            return ParsedCommandResult(
                parser_key="ping",
                target_os=os_key,
                suggested_result_code="abnormal",
                suggested_outcome_id=None,
                extracted_metrics=metrics,
                summary=f"Ping failed: 100% packet loss ({received}/{transmitted} received).",
            )
        return ParsedCommandResult(
            parser_key="ping",
            target_os=os_key,
            suggested_result_code="abnormal",
            suggested_outcome_id=None,
            extracted_metrics=metrics,
            summary=(
                f"Partial packet loss detected: {packet_loss_pct}% loss "
                f"({received}/{transmitted} received)."
            ),
        )

    if failure_indicator:
        return ParsedCommandResult(
            parser_key="ping",
            target_os=os_key,
            suggested_result_code="abnormal",
            suggested_outcome_id=None,
            extracted_metrics=metrics,
            summary="Ping failure indicator detected (timeout, unreachable host, or resolution error).",
        )

    return ParsedCommandResult(
        parser_key="ping",
        target_os=os_key,
        suggested_result_code="inconclusive",
        suggested_outcome_id=None,
        extracted_metrics=metrics,
        summary="Could not extract ping packet statistics from the pasted output.",
    )


def parse_dns_lookup(
    raw_output: str, target_os: str = "windows"
) -> ParsedCommandResult:
    """Parse ``nslookup`` (EN / Traditional Chinese Windows) or ``dig`` output.

    Extracts DNS server address, resolved IP addresses (excluding the resolver
    header address), and normalized error types (NXDOMAIN, SERVFAIL, REFUSED,
    or timeout).
    """
    os_key = target_os.lower()
    text = (raw_output or "").strip()
    if not text:
        return ParsedCommandResult(
            parser_key="dns_lookup",
            target_os=os_key,
            suggested_result_code="inconclusive",
            suggested_outcome_id=None,
            extracted_metrics={},
            summary="No DNS lookup output provided to parse.",
        )

    # Extract DNS server IP from nslookup header ("Server: ...\nAddress: 192.168.1.1[#53]")
    # or dig SERVER line (";; SERVER: 192.168.1.1#53(...)").
    dns_server: str | None = None
    ns_srv_match = re.search(
        rf"(?:Server|伺服器)\s*[:：][^\n]*\r?\n\s*(?:Address|位址)\s*[:：]\s*({IPV4_PATTERN})(?:#\d+)?",
        text,
        re.IGNORECASE,
    )
    if ns_srv_match and _is_valid_ipv4(ns_srv_match.group(1)):
        dns_server = ns_srv_match.group(1)
    else:
        dig_srv_match = re.search(
            rf";;\s*SERVER:\s*({IPV4_PATTERN})(?:#\d+)?",
            text,
            re.IGNORECASE,
        )
        if dig_srv_match and _is_valid_ipv4(dig_srv_match.group(1)):
            dns_server = dig_srv_match.group(1)

    # Detect explicit DNS failure types deterministically
    error_type: str | None = None
    if re.search(
        r"NXDOMAIN|Non-existent domain|can't find|找不到|不存在的網域",
        text,
        re.IGNORECASE,
    ):
        error_type = "nxdomain"
    elif re.search(r"SERVFAIL|server failed|伺服器失敗", text, re.IGNORECASE):
        error_type = "servfail"
    elif re.search(r"status:\s*REFUSED|\bREFUSED\b|Query refused", text, re.IGNORECASE):
        error_type = "refused"
    elif re.search(
        r"timed out|要求逾時|no servers could be reached|No response from server|connection timed out",
        text,
        re.IGNORECASE,
    ):
        error_type = "timeout"

    resolved_ips: list[str] = []

    def _add_ip(candidate: str) -> None:
        ip = candidate.strip()
        if not ip or ip in resolved_ips:
            return
        if _is_valid_ipv4(ip):
            resolved_ips.append(ip)
        elif ":" in ip and re.fullmatch(r"[0-9a-fA-F:]+", ip):
            resolved_ips.append(ip)

    # 1. Full `dig` ANSWER SECTION
    answer_match = re.search(
        r";;\s*ANSWER SECTION:\s*\r?\n(.*?)(?:\r?\n\s*\r?\n|;;|$)",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if answer_match:
        for line in answer_match.group(1).splitlines():
            rec_match = re.search(r"\bIN\s+(?:A|AAAA)\s+([^\s;]+)", line, re.IGNORECASE)
            if rec_match:
                _add_ip(rec_match.group(1))
    else:
        # 2. `nslookup` (EN & ZH-Hant): slice strictly AFTER "Name:" / "名稱:" or answer header
        ns_body_match = re.search(
            r"(?:^|\r?\n)\s*(?:Name|名稱)\s*[:：].*",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if not ns_body_match:
            ns_body_match = re.search(
                r"(?:Non-authoritative answer|未經授權的回答)\s*[:：].*",
                text,
                re.IGNORECASE | re.DOTALL,
            )
        if ns_body_match:
            answer_text = ns_body_match.group(0)
            for addr_match in re.finditer(
                r"(?:Addresses|Address|位址)\s*[:：]\s*([^\r\n]+)",
                answer_text,
                re.IGNORECASE,
            ):
                _add_ip(addr_match.group(1))
            # Handle indented continuation IPs under "Addresses:"
            for line in answer_text.splitlines():
                stripped = line.strip()
                if _is_valid_ipv4(stripped) or (
                    ":" in stripped
                    and not stripped.lower().startswith(("name:", "address:", "addresses:", "名稱:", "位址:"))
                    and re.fullmatch(r"[0-9a-fA-F:]+", stripped)
                ):
                    _add_ip(stripped)
        elif not re.search(
            r"(?:Server|伺服器)\s*[:：]|;;\s*(?:Got answer|QUESTION SECTION|HEADER)",
            text,
            re.IGNORECASE,
        ):
            # 3. `dig +short` style bare IP lines
            for line in text.splitlines():
                stripped = line.strip()
                if _is_valid_ipv4(stripped) or (
                    ":" in stripped and re.fullmatch(r"[0-9a-fA-F:]+", stripped)
                ):
                    _add_ip(stripped)

    metrics: dict[str, Any] = {
        "dns_server": dns_server,
        "resolved_ips": resolved_ips,
        "error_type": error_type,
    }

    if error_type and not resolved_ips:
        srv_note = f" (server: {dns_server})" if dns_server else ""
        return ParsedCommandResult(
            parser_key="dns_lookup",
            target_os=os_key,
            suggested_result_code="abnormal",
            suggested_outcome_id=None,
            extracted_metrics=metrics,
            summary=f"DNS lookup failed ({error_type.upper()}){srv_note}; no IP address resolved.",
        )

    if resolved_ips:
        srv_note = f" via {dns_server}" if dns_server else ""
        return ParsedCommandResult(
            parser_key="dns_lookup",
            target_os=os_key,
            suggested_result_code="normal",
            suggested_outcome_id=None,
            extracted_metrics=metrics,
            summary=f"DNS resolved successfully{srv_note}: {', '.join(resolved_ips)}.",
        )

    return ParsedCommandResult(
        parser_key="dns_lookup",
        target_os=os_key,
        suggested_result_code="inconclusive",
        suggested_outcome_id=None,
        extracted_metrics=metrics,
        summary="Could not reliably determine DNS resolution result from the pasted output.",
    )


def parse_command_output(
    parser_key: str, raw_output: str, target_os: str = "windows"
) -> ParsedCommandResult:
    """Dispatch raw terminal output to the appropriate deterministic parser."""
    if parser_key == "ip_config":
        return parse_ip_config(raw_output, target_os=target_os)
    if parser_key == "ping":
        return parse_ping(raw_output, target_os=target_os)
    if parser_key == "dns_lookup":
        return parse_dns_lookup(raw_output, target_os=target_os)
    raise ValueError(f"Unsupported parser_key '{parser_key}'.")
