"""모집단: keps/sig-network에서 status가 implemented인 KEP 47개 (기준 2절)."""
from __future__ import annotations

import re

from src.ingestion import parsers

from .config import ENH_PIN, Stop

DIRECTORY = "keps/sig-network"
EXPECTED_ALL = 62

# 기준 문서 2절의 표를 그대로 옮긴 것. 로컬 git에서 뽑은 목록이 이것과 다르면 멈춘다
_GATED = """
563 IPv6DualStack
614 SCTPSupport
752 EndpointSlice EndpointSliceProxying WindowsEndpointSliceProxying
1435 MixedProtocolLBSVC
1507 ServiceAppProtocol
1669 ProxyTerminatingEndpoints
1672 EndpointSliceTerminatingCondition
1860 LoadBalancerIPMode
1864 ServiceLBNodePortControl
1880 MultiCIDRServiceAllocator DisableAllocatorDualWrite
2079 NetworkPolicyEndPort
2086 ServiceInternalTrafficPolicy
2365 IngressClassNamespacedParams
2595 ExpandedDNSConfig
2681 PodHostIPs
3015 PreferSameTrafficDistribution
3070 ServiceIPStaticSubrange
3178 IPTablesOwnershipCleanup
3453 MinimizeIPTablesRestore
3458 StableLoadBalancerNodeSet
3668 ServiceNodePortStaticSubrange
3705 CloudDualStackNodeIPs
3836 KubeProxyDrainingTerminatingNodes
3866 NFTablesProxyMode
4004 DisableNodeKubeProxyVersion
4427 RelaxedDNSSearchValidation
4444 ServiceTrafficDistribution
4858 StrictIPCIDRValidation
5311 RelaxedServiceNameValidation
"""
_UNGATED = (265, 427, 504, 566, 580, 758, 980, 1024, 1138, 1453, 1611, 2200, 2447, 2448, 2449, 2450, 3685, 3726)

EXPECTED = {int(row.split()[0]): tuple(sorted(row.split()[1:])) for row in _GATED.strip().splitlines()}
EXPECTED.update({n: () for n in _UNGATED})


def _summary(readme: str) -> str:
    """README의 '## Summary' 아래 첫 문단. 목차 주석은 건너뛴다."""
    m = re.search(r"^## Summary[ \t]*$(.*?)(?=^## |\Z)", readme, re.M | re.S)
    if not m:
        return ""
    body = re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip()
    return body.split("\n\n")[0].strip()


def load(repo, expected_all: int = EXPECTED_ALL):
    """(전체 KEP 번호, {implemented KEP: {gates, title, summary}})."""
    folders: dict[int, str] = {}
    for kind, _, path in repo.list_tree(ENH_PIN, DIRECTORY):
        prefix = path.rsplit("/", 1)[1].split("-")[0]
        if kind != "tree" or not prefix.isdigit():
            continue
        if int(prefix) in folders:
            # 같은 번호를 두 번 세면 분모가 틀어진다
            raise Stop(f"KEP 번호가 겹침: {folders[int(prefix)]}, {path}")
        folders[int(prefix)] = path
    if len(folders) != expected_all:
        raise Stop(f"KEP 폴더가 {expected_all}개가 아님: {len(folders)}개")

    implemented = {}
    for number, folder in sorted(folders.items()):
        if repo.blob_sha(ENH_PIN, f"{folder}/kep.yaml") is None:
            continue
        meta = repo.read_blob(ENH_PIN, f"{folder}/kep.yaml").decode("utf-8", "replace")
        if parsers.yaml_scalar(meta, "status") != "implemented":
            continue
        readme = ""
        if repo.blob_sha(ENH_PIN, f"{folder}/README.md") is not None:
            readme = repo.read_blob(ENH_PIN, f"{folder}/README.md").decode("utf-8", "replace")
        implemented[number] = {"gates": tuple(sorted(set(parsers.kep_gates(meta)))),
                               "title": parsers.yaml_scalar(meta, "title") or "",
                               "summary": _summary(readme)}
    return sorted(folders), implemented


def verify(implemented: dict, expected: dict | None = None) -> None:
    expected = EXPECTED if expected is None else expected
    got = {n: k["gates"] for n, k in implemented.items()}
    if got != expected:
        diff = sorted(n for n in set(got) | set(expected) if got.get(n) != expected.get(n))
        raise Stop(f"모집단이 기준 문서 2절과 다름: KEP {diff}")
