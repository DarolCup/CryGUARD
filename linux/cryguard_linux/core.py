"""Validated configuration and pure nftables ruleset generation."""

import ipaddress
import json
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

TABLE = "cryguard"


def system_binary(name):
    # Trusted system directories only; never resolve root commands from $PATH.
    for directory in ("/usr/bin", "/usr/sbin", "/bin", "/sbin"):
        candidate = Path(directory) / name
        if candidate.is_file():
            return str(candidate)
    return f"/usr/bin/{name}"


NFT = system_binary("nft")
IP = system_binary("ip")
CONFIG = Path("/etc/cryguard/config.toml")
STATE_DIR = Path("/var/lib/cryguard")
RUN_DIR = Path("/run/cryguard")

# Address/domain seeds adapted from CryAdmin/CryGUARD (MIT, CryVPN 2026).
NETWORKS = (
    "160.79.104.0/21", "153.61.208.0/20", "153.61.224.0/22",
    "209.249.57.0/24", "38.46.212.0/24", "38.84.152.0/24", "2607:6bc0::/32",
)
DOMAINS = (
    "claude.ai", "claude.com", "api.anthropic.com", "anthropic.com",
    "console.anthropic.com", "platform.claude.com", "statsig.anthropic.com",
    "mcp-proxy.anthropic.com", "api.openai.com", "openai.com", "chatgpt.com",
    "chat.openai.com", "auth.openai.com", "auth0.openai.com", "ab.chatgpt.com",
    "ws.chatgpt.com", "cdn.oaistatic.com", "files.oaiusercontent.com",
    "api.githubcopilot.com", "api.individual.githubcopilot.com",
    "copilot-proxy.githubusercontent.com",
)


@dataclass(frozen=True)
class Endpoint:
    address: str
    port: int
    protocol: str


@dataclass(frozen=True)
class Config:
    wireguard: bool = True
    endpoints: tuple[Endpoint, ...] = ()
    extra_networks: tuple[str, ...] = ()
    protected_uids: tuple[int, ...] = ()


def load_config(path=None):
    path = CONFIG if path is None else path
    data = tomllib.loads(path.read_text())
    unknown = data.keys() - {"wireguard", "endpoints", "extra_networks", "protected_uids"}
    if unknown:
        raise ValueError(f"Неизвестные параметры: {', '.join(sorted(unknown))}")
    wg = data.get("wireguard", True)
    if type(wg) is not bool:
        raise ValueError("wireguard должен быть boolean")
    endpoints = []
    for item in data.get("endpoints", []):
        if set(item) != {"address", "port", "protocol"}:
            raise ValueError("endpoint: нужны только address, port, protocol")
        address = str(ipaddress.ip_address(item["address"]))
        if type(item["port"]) is not int or not 1 <= item["port"] <= 65535:
            raise ValueError("Порт endpoint должен быть в диапазоне 1..65535")
        if item["protocol"] not in ("tcp", "udp"):
            raise ValueError("Протокол endpoint: tcp или udp")
        endpoints.append(Endpoint(address, item["port"], item["protocol"]))
    networks = tuple(str(ipaddress.ip_network(n)) for n in data.get("extra_networks", []))
    uids = data.get("protected_uids", [])
    if not isinstance(uids, list) or any(type(u) is not int or not 0 <= u < 2**32 for u in uids):
        raise ValueError("protected_uids: список числовых UID")
    return Config(wg, tuple(endpoints), networks, tuple(uids))


def validate_mode(mode, config):
    if mode not in ("ai", "all"):
        raise ValueError("Режим должен быть ai или all")
    if mode == "all" and not config.endpoints:
        raise ValueError("Для all укажи IP, порт и протокол VPN-сервера в /etc/cryguard/config.toml")


def render(config, mode="ai", addresses=(), replace=False):
    """One atomic batch; never flush other tables, never trust established flows."""
    validate_mode(mode, config)
    networks = [ipaddress.ip_network(n) for n in (*NETWORKS, *config.extra_networks)]
    networks.extend(ipaddress.ip_network(str(ipaddress.ip_address(a))) for a in addresses)
    lines = [f"delete table inet {TABLE}"] if replace else []
    lines.append(f"table inet {TABLE} {{")
    if mode == "ai":
        for version in (4, 6):
            nets = list(ipaddress.collapse_addresses(n for n in networks if n.version == version))
            lines += [f"  set ai{version} {{", f"    type ipv{version}_addr; flags interval;",
                      "    elements = { " + ", ".join(map(str, nets)) + " };", "  }"]
    # Postrouting sees the final output device, including rerouting/DNAT. It also
    # covers forwarded/container traffic traversing the host network namespace.
    lines += ["  chain egress {", "    type filter hook postrouting priority 110; policy accept;",
              '    oifname "lo" accept',
              '    meta oifkind "tun" meta oiftype 65534 accept']
    if config.wireguard:
        lines.append('    meta oifkind "wireguard" accept')
    if mode == "ai":
        if config.protected_uids:
            lines.append("    meta skuid { " + ", ".join(map(str, config.protected_uids)) + " } counter drop")
        lines += ["    ip daddr @ai4 counter drop", "    ip6 daddr @ai6 counter drop"]
    else:
        # Exceptions are explicit VPN transport tuples, not all root processes.
        for ep in config.endpoints:
            family = "ip6" if ipaddress.ip_address(ep.address).version == 6 else "ip"
            lines.append(f"    {family} daddr {ep.address} {ep.protocol} dport {ep.port} accept")
        lines += [
            "    udp sport 68 udp dport 67 accept",
            "    ip6 daddr ff02::1:2 udp sport 546 udp dport 547 accept",
            "    ip6 hoplimit 255 ip6 daddr { fe80::/10, ff02::/16 } icmpv6 type { nd-router-solicit, nd-neighbor-solicit, nd-neighbor-advert } accept",
            "    counter drop",
        ]
    return "\n".join([*lines, "  }", "}", ""])


def nft(args, *, script=None):
    result = subprocess.run([NFT, *args], input=script, text=True, capture_output=True, timeout=15)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Ошибка nftables")
    return result.stdout


def current_table():
    # Listing all tables distinguishes absent table from permission/kernel errors.
    tables = json.loads(nft(["-j", "list", "tables"]))["nftables"]
    if any(t.get("table", {}).get("family") == "inet" and
           t.get("table", {}).get("name") == TABLE for t in tables):
        return nft(["-s", "list", "table", "inet", TABLE])
    return None


def tunnel_links():
    """UP means a TUN exists, not that remote VPN connectivity was verified."""
    result = subprocess.run([IP, "-d", "-j", "link", "show"],
                            capture_output=True, text=True, timeout=5, check=True)
    links = []
    for link in json.loads(result.stdout):
        info = link.get("linkinfo", {})
        kind = info.get("info_kind")
        is_tun = kind == "tun" and info.get("info_data", {}).get("type") == "tun"
        if is_tun or kind == "wireguard":
            links.append({"name": link["ifname"], "kind": kind, "up": "UP" in link.get("flags", [])})
    return links
