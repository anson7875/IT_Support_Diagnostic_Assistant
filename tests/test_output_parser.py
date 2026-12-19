"""Unit tests for the deterministic cross-OS command output parser."""

from __future__ import annotations

import pytest

from app.diagnostic.output_parser import (
    parse_command_output,
    parse_dns_lookup,
    parse_ip_config,
    parse_ping,
)


def test_parse_windows_ipconfig_valid() -> None:
    sample = """
    Wireless LAN adapter Wi-Fi:
       IPv4 Address. . . . . . . . . . . : 192.168.1.42(Preferred)
       Subnet Mask . . . . . . . . . . . : 255.255.255.0
       Default Gateway . . . . . . . . . : 192.168.1.1
    """
    result = parse_ip_config(sample, target_os="windows")
    assert result.suggested_result_code == "normal"
    assert result.suggested_outcome_id == "valid_ip_and_gateway"
    assert result.extracted_metrics["ipv4_addresses"] == ["192.168.1.42"]
    assert result.extracted_metrics["default_gateway"] == "192.168.1.1"
    assert result.extracted_metrics["has_apipa"] is False


def test_parse_windows_ipconfig_apipa() -> None:
    sample = """
    Ethernet adapter Ethernet:
       Autoconfiguration IPv4 Address. . : 169.254.88.12(Preferred)
       Subnet Mask . . . . . . . . . . . : 255.255.0.0
       Default Gateway . . . . . . . . . :
    """
    result = parse_ip_config(sample, target_os="windows")
    assert result.suggested_result_code == "abnormal"
    assert result.suggested_outcome_id == "apipa_or_no_ip"
    assert result.extracted_metrics["has_apipa"] is True


def test_parse_windows_ipconfig_media_disconnected() -> None:
    sample = """
    Ethernet adapter Ethernet:
       Media State . . . . . . . . . . . : Media disconnected
    """
    result = parse_ip_config(sample, target_os="windows")
    assert result.suggested_result_code == "abnormal"
    assert result.suggested_outcome_id == "interface_down"
    assert result.extracted_metrics["interface_down_detected"] is True


def test_parse_linux_ip_a_and_route_valid() -> None:
    sample = """
    1: lo: <LOOPBACK,UP,LOWER_UP>
        inet 127.0.0.1/8 scope host lo
    2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP>
        inet 10.0.0.15/24 brd 10.0.0.255 scope global dynamic eth0
    default via 10.0.0.1 dev eth0 proto dhcp
    """
    result = parse_ip_config(sample, target_os="linux")
    assert result.suggested_result_code == "normal"
    assert result.suggested_outcome_id == "valid_ip_and_gateway"
    assert result.extracted_metrics["ipv4_addresses"] == ["10.0.0.15"]
    assert result.extracted_metrics["default_gateway"] == "10.0.0.1"


def test_parse_macos_ifconfig_apipa() -> None:
    sample = """
    en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
        inet 169.254.42.18 netmask 0xffff0000 broadcast 169.254.255.255
        status: active
    """
    result = parse_ip_config(sample, target_os="macos")
    assert result.suggested_result_code == "abnormal"
    assert result.suggested_outcome_id == "apipa_or_no_ip"
    assert result.extracted_metrics["has_apipa"] is True


def test_parse_macos_ifconfig_inactive() -> None:
    sample = """
    en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
        status: inactive
    """
    result = parse_ip_config(sample, target_os="macos")
    assert result.suggested_result_code == "abnormal"
    assert result.suggested_outcome_id == "interface_down"


def test_parse_windows_ping_success() -> None:
    sample = """
    Pinging 8.8.8.8 with 32 bytes of data:
    Reply from 8.8.8.8: bytes=32 time=11ms TTL=118
    Ping statistics for 8.8.8.8:
        Packets: Sent = 4, Received = 4, Lost = 0 (0% loss),
    Approximate round trip times in milli-seconds:
        Minimum = 10ms, Maximum = 14ms, Average = 12ms
    """
    result = parse_ping(sample, target_os="windows")
    assert result.suggested_result_code == "normal"
    assert result.extracted_metrics["transmitted"] == 4
    assert result.extracted_metrics["received"] == 4
    assert result.extracted_metrics["packet_loss_pct"] == 0.0
    assert result.extracted_metrics["avg_latency_ms"] == 12.0


def test_parse_linux_ping_success() -> None:
    sample = """
    --- 192.168.1.1 ping statistics ---
    4 packets transmitted, 4 received, 0% packet loss, time 3005ms
    rtt min/avg/max/mdev = 1.120/2.340/3.500/0.410 ms
    """
    result = parse_ping(sample, target_os="linux")
    assert result.suggested_result_code == "normal"
    assert result.extracted_metrics["packet_loss_pct"] == 0.0
    assert result.extracted_metrics["avg_latency_ms"] == 2.34


def test_parse_macos_ping_failure() -> None:
    sample = """
    Request timeout for icmp_seq 0
    --- 8.8.8.8 ping statistics ---
    4 packets transmitted, 0 packets received, 100.0% packet loss
    """
    result = parse_ping(sample, target_os="macos")
    assert result.suggested_result_code == "abnormal"
    assert result.extracted_metrics["packet_loss_pct"] == 100.0
    assert result.extracted_metrics["received"] == 0


def test_parse_inconclusive_on_empty_or_garbage_input() -> None:
    assert parse_ip_config("", target_os="windows").suggested_result_code == "inconclusive"
    assert parse_ping("random text without stats", target_os="linux").suggested_result_code == "inconclusive"


def test_dispatcher_routes_and_rejects_unknown_key() -> None:
    res = parse_command_output("ping", "Request timed out.", target_os="windows")
    assert res.suggested_result_code == "abnormal"
    with pytest.raises(ValueError, match="Unsupported parser_key"):
        parse_command_output("unknown_cmd", "hello")


def test_parse_windows_zh_hant_ipconfig_valid() -> None:
    sample = """
    無線區域網路介面卡 Wi-Fi:
       IPv4 位址 . . . . . . . . . . . . : 192.168.50.12(偏好選項)
       子網路遮罩 . . . . . . . . . . . : 255.255.255.0
       預設閘道 . . . . . . . . . . . . : 192.168.50.1
    """
    result = parse_ip_config(sample, target_os="windows")
    assert result.suggested_result_code == "normal"
    assert result.suggested_outcome_id == "valid_ip_and_gateway"
    assert result.extracted_metrics["ipv4_addresses"] == ["192.168.50.12"]
    assert result.extracted_metrics["default_gateway"] == "192.168.50.1"


def test_parse_windows_zh_hant_ipconfig_apipa_and_disconnected() -> None:
    apipa_sample = """
    乙太網路介面卡 乙太網路:
       自動設定 IPv4 位址 . . . . . . . : 169.254.99.21(偏好選項)
       預設閘道 . . . . . . . . . . . . :
    """
    apipa_res = parse_ip_config(apipa_sample, target_os="windows")
    assert apipa_res.suggested_result_code == "abnormal"
    assert apipa_res.suggested_outcome_id == "apipa_or_no_ip"
    assert apipa_res.extracted_metrics["has_apipa"] is True

    down_sample = """
    乙太網路介面卡 乙太網路:
       媒體狀態 . . . . . . . . . . . . : 媒體已中斷連線
    """
    down_res = parse_ip_config(down_sample, target_os="windows")
    assert down_res.suggested_result_code == "abnormal"
    assert down_res.suggested_outcome_id == "interface_down"
    assert down_res.extracted_metrics["interface_down_detected"] is True


def test_parse_windows_zh_hant_ping_variants() -> None:
    ok_sample = """
    正在 Ping 8.8.8.8 (使用 32 位元組的資料):
    8.8.8.8 的 Ping 統計資料:
        封包: 已傳送 = 4，已收到 = 4，已遺失 = 0 (0% 遺失)，
    大約的來回時間 (毫秒):
        最小值 = 10ms，最大值 = 15ms，平均 = 12ms
    """
    ok_res = parse_ping(ok_sample, target_os="windows")
    assert ok_res.suggested_result_code == "normal"
    assert ok_res.extracted_metrics["transmitted"] == 4
    assert ok_res.extracted_metrics["received"] == 4
    assert ok_res.extracted_metrics["packet_loss_pct"] == 0.0
    assert ok_res.extracted_metrics["avg_latency_ms"] == 12.0

    loss_sample = """
    要求等候逾時。
    封包: 已傳送 = 4，已收到 = 0，已遺失 = 4 (100% 遺失)，
    """
    loss_res = parse_ping(loss_sample, target_os="windows")
    assert loss_res.suggested_result_code == "abnormal"
    assert loss_res.extracted_metrics["packet_loss_pct"] == 100.0

    timeout_res = parse_ping("要求等候逾時。", target_os="windows")
    assert timeout_res.suggested_result_code == "abnormal"


def test_parse_dns_lookup_nslookup_en_and_excludes_resolver_ip() -> None:
    sample = """
    Server:  router.local
    Address:  192.168.1.1

    Non-authoritative answer:
    Name:    example.com
    Address:  93.184.216.34
    """
    res = parse_dns_lookup(sample, target_os="windows")
    assert res.suggested_result_code == "normal"
    assert res.extracted_metrics["dns_server"] == "192.168.1.1"
    assert res.extracted_metrics["resolved_ips"] == ["93.184.216.34"]
    assert res.extracted_metrics["error_type"] is None


def test_parse_dns_lookup_nslookup_zh_hant_and_failures() -> None:
    ok_zh = """
    伺服器:  UnKnown
    Address:  192.168.50.1

    未經授權的回答:
    名稱:    example.com
    Address:  93.184.216.34
    """
    res_ok = parse_dns_lookup(ok_zh, target_os="windows")
    assert res_ok.suggested_result_code == "normal"
    assert res_ok.extracted_metrics["dns_server"] == "192.168.50.1"
    assert res_ok.extracted_metrics["resolved_ips"] == ["93.184.216.34"]

    nx_sample = """
    Server:  dns.google
    Address:  8.8.8.8

    *** dns.google can't find nonexistent.invalid: Non-existent domain
    """
    res_nx = parse_command_output("dns_lookup", nx_sample, target_os="windows")
    assert res_nx.suggested_result_code == "abnormal"
    assert res_nx.extracted_metrics["error_type"] == "nxdomain"
    assert res_nx.extracted_metrics["resolved_ips"] == []


def test_parse_dns_lookup_dig_full_short_and_servfail() -> None:
    dig_full = """
    ;; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 12345
    ;; ANSWER SECTION:
    example.com.        300    IN    A    93.184.216.34
    ;; SERVER: 1.1.1.1#53(1.1.1.1)
    """
    res_full = parse_dns_lookup(dig_full, target_os="linux")
    assert res_full.suggested_result_code == "normal"
    assert res_full.extracted_metrics["dns_server"] == "1.1.1.1"
    assert res_full.extracted_metrics["resolved_ips"] == ["93.184.216.34"]

    res_short = parse_dns_lookup("93.184.216.34\n", target_os="linux")
    assert res_short.suggested_result_code == "normal"
    assert res_short.extracted_metrics["resolved_ips"] == ["93.184.216.34"]

    dig_servfail = """
    ;; ->>HEADER<<- opcode: QUERY, status: SERVFAIL, id: 999
    ;; SERVER: 192.168.1.1#53(192.168.1.1)
    """
    res_fail = parse_dns_lookup(dig_servfail, target_os="linux")
    assert res_fail.suggested_result_code == "abnormal"
    assert res_fail.extracted_metrics["error_type"] == "servfail"

    assert parse_dns_lookup("", target_os="linux").suggested_result_code == "inconclusive"
