"""Measure what a reachability-based demotion would actually hide.

Run this before shipping any default filter keyed on `details.reachability`.
It produced the table in RESULTS.md, and the reason that filter is not in the
product: it hides 0% of the noisiest repository and 100% of the most
imprecise one, including that one's only true positive.

No reconstruction of the security graph is needed, because the findings carry
the evidence themselves:

  - a `reachability` block is attached only when `ctx.get(resource_id)` HITS,
    so its presence proves the resource is a node in the graph;
  - `blast_radius` is `len(_bfs(node)) - 1`, so a 0 proves the node's connected
    component is the node alone -- it has no edges;
  - `priority` falls through to "internal" for EVERY node when `entry_points`
    is empty, because `reachable_from_entry` is then `set()`. So an all-internal
    scan is a scan with no front door, not a scan full of internal resources.

Usage:  python benchmarks/precision/reachability.py a.json microservices-demo
"""
from __future__ import annotations

import json
import sys
from collections import Counter

NOT_A_FINDING = ("PASS", "SKIP", "NOT_APPLICABLE")


def main(path: str, label: str) -> None:
    with open(path, encoding="utf-8") as fh:
        results = json.load(fh)["results"]
    findings = [r for r in results if r["outcome"] not in NOT_A_FINDING]
    with_reach = [r for r in findings
                  if (r.get("details") or {}).get("reachability")]
    blocks = [r["details"]["reachability"] for r in with_reach]

    print("=" * 70)
    print(f"{label} - {len(findings)} findings, {len(with_reach)} carry reachability")
    if not blocks:
        print("  no reachability at all: nothing to measure")
        return

    print(f"  priority:     {dict(Counter(c['priority'] for c in blocks))}")
    print(f"  blast_radius: {dict(sorted(Counter(c['blast_radius'] for c in blocks).items()))}")

    exposed = any(c["internet_exposed"] for c in blocks)
    print(f"  graph entry points: {'present' if exposed else 'NONE'}"
          f"{'' if exposed else '  -> every node is labelled internal by construction'}")

    nodes = {r["resource_id"] for r in with_reach}
    edgeless = {r["resource_id"] for r in with_reach
                if r["details"]["reachability"]["blast_radius"] == 0}
    print(f"  resources that are graph nodes: {len(nodes)}, "
          f"of which edgeless: {len(edgeless)}")

    hidden = [r for r in with_reach
              if r["details"]["reachability"]["priority"] == "internal"
              and r["details"]["reachability"]["blast_radius"] == 0]
    pct = len(hidden) / len(findings) * 100 if findings else 0.0
    print(f"\n  A DEMOTION ON internal + blast_radius==0 WOULD HIDE: "
          f"{len(hidden)} of {len(findings)} ({pct:.1f}%)")
    if hidden:
        sev = Counter(r["severity"] for r in hidden)
        print(f"    by severity: {dict(sev)}")
        if sev.get("CRITICAL") or sev.get("HIGH"):
            print(f"    ^ hiding {sev.get('CRITICAL', 0)} CRITICAL and "
                  f"{sev.get('HIGH', 0)} HIGH findings")
        print(f"    rules affected: {len(set(r['rule_id'] for r in hidden))}")
    if pct == 100.0:
        print("    EVERY finding in this scan would disappear. Check whether any "
              "of them is true before calling that an improvement.")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
