# Precision run — three real repositories

The benchmark next door measures **coverage**: how many domains Valqore can see
at all, against a five-file corpus written to be broken. It answers *"what can
you find"*.

It does not answer the question a staff engineer actually asks, which is
**"how much of what you find is wrong"**. This page answers that one, on code
nobody wrote for us, and it is not flattering.

## What was scanned

| Repository | What it is | Commit | Scanned |
|---|---|---|---|
| [`GoogleCloudPlatform/microservices-demo`](https://github.com/GoogleCloudPlatform/microservices-demo) | Google's reference microservices app | `c7cb6d5` (2026-10-27) | `kubernetes-manifests/` |
| [`argoproj/argo-cd`](https://github.com/argoproj/argo-cd) | CNCF graduated; this one file installs Argo CD into thousands of clusters | `a74a3f8` (2026-11-22) | `manifests/install.yaml` |
| [`terraform-aws-modules/terraform-aws-vpc`](https://github.com/terraform-aws-modules/terraform-aws-vpc) | the most-downloaded AWS Terraform module | `577ad62` (2026-11-17) | module root, `--iac terraform` |

Engine v1.19.0, plain `valqore evaluate` — no `--compliance-pack`, no
`--categories`. That is deliberate: the default is what a first-time user runs.

## Before a single finding could be counted, the run hit two defects

**The Terraform scan produced no output at all.** Not a bad verdict — nothing,
for two separate reasons:

1. The Terraform parser opened `.tf` files with the platform's default
   encoding. `outputs.tf` in terraform-aws-vpc is valid UTF-8 and contains a
   Cyrillic *es* where upstream meant to type a `c` — "Publiс Subnets". On
   Windows, cp1252 has no byte `0x81`, so two of the module's files were
   skipped with a warning.
2. `tags = merge(var.tags, ...)` parses to a **string** — the HCL library
   returns the unevaluated expression, because resolving it needs a plan — and
   the parser passed that string through as the resource's label map. Region
   auto-detection then called a dict method on it and raised, *after every rule
   had already been evaluated*. The scan died on the way to printing its
   results.

Both are fixed, with tests that fail against the unfixed parser, and both shipped
in **engine v1.20.1**, released the same day. This run was made on v1.19.0, which
was the newest public image at the time: on v1.19.0 and earlier the Terraform
command below reproduces the crash rather than the table. Use 1.20.1 rather than
1.20.0: tagging 1.20.0 surfaced an unrelated defect in the API server's startup,
and 1.20.1 is that fix. It does not affect `valqore evaluate`, and no published
image before 1.20.0 carried it.

What this cost is the point. The most downloaded AWS module there is could not
be scanned at all, and we did not know, because no test and no benchmark had
ever pointed the engine at a repository it did not own.

## What the scan found

| | resources | rule evaluations | findings | findings per resource |
|---|---:|---:|---:|---:|
| microservices-demo | 12 | 11,582 | **1,936** | 161 |
| argo-cd | 29 | 22,333 | **3,172** | 109 |
| terraform-aws-vpc | 123 | 175 | **17** | 0.14 |

The asymmetry is itself a result. On Kubernetes the engine says about a hundred
things per resource; on Terraform it says almost nothing. One of those numbers
is wrong, and probably both.

## Noise, counted mechanically

These buckets are decided by each finding's own message, so anyone with the
JSON can re-derive them. They are a **lower bound** — they catch only what is
detectable from the text.

| | microservices-demo | argo-cd | terraform |
|---|---:|---:|---:|
| **Engine errors shown as findings** — a rule raised an exception and the exception was reported as a MEDIUM finding, with a severity and a resource | 22 | 12 | 0 |
| **"No data available"** — needs live telemetry a static scan never had | 189 | 378 | 1 |
| **"Not declared"** — demands a governance annotation: CRA security contact, DORA criticality tier, FOCUS dataset version | 445 | 725 | 0 |
| **Duplicates** — a second or third rule restating a fact already reported | 190 | 310 | 0 |
| **Subtotal: not a finding** | **846 (44%)** | **1,425 (45%)** | 1 (6%) |

Worst single repetition: *"No CRA security-contact declared"* fires **51 times**
on argo-cd — once per resource, for one fact about the publisher.

Worst duplication: seven cost-allocation rules report the same missing label
set, 252 findings on argo-cd where 42 would say it. Four separate rules report
that an image is not pinned to a digest.

## Hand triage: terraform-aws-vpc, all 17

Small enough to do properly, so every finding was checked against the file.

| Rule | Finding | Verdict |
|---|---|---|
| `TF-001` ×3 | local state, configure a remote backend | **False.** A child module must not declare a backend; Terraform forbids it |
| `TF-013` ×3 | OpenTofu state encryption not configured | **False.** Same reason |
| `TF-011` ×2 | no `.terraform.lock.hcl` | **False.** The lock file belongs to the root module; a published module should not ship one |
| `TF-007` ×2 | no `required_version` constraint | **False.** `versions.tf` line 2: `required_version = ">= 1.0"` |
| `TF-017` ×2 | no `required_version` pin | **False.** Same line |
| `AWS-020` | IAM password policy does not enforce 90-day expiration | **False.** Fired on an IAM *role*. There is no password policy in a VPC module |
| `AWS-175` | role has never been used, or `last_used_date` unavailable | **False by construction.** `last_used_date` is a runtime fact — unavailable in every static scan that will ever run |
| `AWS-167` | policy document Version is `''`, expected `2012-10-17` | **False.** It is a `data.aws_iam_policy_document`, which renders the version; `actual: ""` means not found, not wrong |
| `AWS-168` | IAM role has no tags | **False.** `vpc-flow-logs.tf:89` — `tags = merge(var.tags, var.vpc_flow_log_tags)` |
| `AWS-163` | `max_session_duration` not set | **True**, and advisory. A service role assumed by `vpc-flow-logs.amazonaws.com` does not need one |

**1 of 17 true. Sixteen false positives, from four causes:** a reusable module
judged as if it were a root configuration (10), a runtime fact asserted about
static code (1), a rule applied to the wrong resource type (1), and a value the
parser could not resolve reported as a value that is absent (4).

Note how little the mechanical bucketing caught here — 1 of 17, against 16 by
hand. Applicability is invisible in the message text. **The real false-positive
rate is higher than the measured one in every table on this page.**

## One finding whose evidence is wrong

`NET-011` on microservices-demo: *"Pod 'adservice' has no labels and no
NetworkPolicy — fully open to cluster traffic."*

`adservice.yaml` carries `labels: {app: adservice}` on both the Deployment and
the pod template. The conclusion is right — there is no NetworkPolicy — and the
stated reason is false. That is the most expensive kind of wrong: a reader
checks the first clause, finds it untrue, and discounts the other 1,935.

## What we think this says

The engine is not imprecise in the ordinary sense. Most of the rules that fired
report something true about the file in front of them. The problem is that the
default **answers every question at once, for every resource, under every
regulation**, and no one can find the four findings that matter inside a
hundred per resource.

Four changes would move the number more than any rule edit:

1. **An error is not a finding.** 34 rule exceptions were rendered as MEDIUM
   findings, indistinguishable from a verdict.
2. **"No data available" is not a finding.** A `NOT_ASSESSED` outcome already
   exists; 567 of these arrived as FAIL or WARN instead.
3. **A fact about the publisher belongs to the scan, not to every resource.**
4. **Deduplicate before display.** Four rules, one digest.

## Re-run two weeks later: not one number moved

The run above was engine v1.19.0 on 22 November. This is **v1.20.1** on
6 December, the same three commits, the same default `valqore evaluate`.

| | 22 Nov | 6 Dec | engine errors | no-data | not-declared |
|---|---:|---:|---:|---:|---:|
| microservices-demo | 1,936 | **1,936** | 22 → 22 | 189 → 189 | 445 → 445 |
| argo-cd | 3,172 | **3,172** | 12 → 12 | 378 → 378 | 725 → 725 |
| terraform-aws-vpc | 17 | **17** | 0 → 0 | 1 → 1 | 0 → 0 |

Identical, and that cuts both ways.

The measurement is **reproducible**: pinned commits, a pinned engine and
mechanical bucketing give the same numbers a fortnight later, so when these
figures move it will be the engine that moved. The Terraform scan also still
runs, which two weeks ago it could not do at all.

And **none of the four changes this page asked for has shipped.** Errors are
still rendered as findings. "No data available" still arrives as FAIL when a
`NOT_ASSESSED` outcome already exists. One fact about the publisher is still
reported fifty-one times. Four rules still report one unpinned digest. We wrote
the list and then did not act on it; 1,425 of argo-cd's 3,172 findings are
still not findings. Publishing the same numbers again is the part of this we
can at least do honestly.

## We measured a fix for the noise, and it was a bad fix

Every finding already carries a `details.reachability` block —
`internet_exposed`, `reachable_from_entry`, `high_value_target`,
`blast_radius`, `priority`. The plan was to use it: demote
`priority: internal` with `blast_radius: 0` out of the default view, and let a
large share of the noise fall away without editing a single rule.

Measured first. That is the only reason it is not in the product:

| | findings | the filter would hide | |
|---|---:|---:|---|
| microservices-demo | 1,936 | **0** (0.0%) | the repository where the noise is worst |
| argo-cd | 3,172 | **518** (16.3%) | including 9 CRITICAL and 127 HIGH |
| terraform-aws-vpc | 17 | **17** (100%) | including `AWS-163`, the only true positive on this page |

It does nothing where the noise is and hides everything where the precision is.
Two lines explain it, and the findings prove it themselves — a reachability
block is attached only to a resource that is a node in the graph, and
`blast_radius` is the size of that node's connected component minus itself, so
a zero means the node has no edges at all.

**`priority: internal` describes the scan, not the resource.** Reachability is
computed from an entry point, and with no entry point in the graph nothing is
reachable from one, so every node falls through to `internal`. Neither
`argo-cd/manifests/install.yaml` nor a Terraform module declares an internet
entry point, so **every finding in both is labelled `internal`** — 29 of 29
nodes and 3 of 3. Only microservices-demo has an entry point, and there the
labels are `exposed` and `reachable`, which is why the filter matches nothing.
The field records whether we found a front door; it does not rank findings
inside a scan.

**`blast_radius: 0` means "no edges touch this node", not "harmless".** An
isolated resource and a resource whose relationships were never modelled give
the same zero. All three Terraform nodes are edgeless. On microservices-demo
every node reports `11` — twelve resources and no NetworkPolicies, so each
reaches the other eleven. That is correct, and it is also constant, and a field
that is constant across a scan cannot order anything within it.

The failure mode is the one worth naming: **a missing signal read as a safe
value.** The filter would have hidden the single correct Terraform finding while
reporting a 16.3% reduction on argo-cd, and the reduction would have looked
like progress. The 2,057 "real" findings on argo-cd would all still be there.

What the block is genuinely good for has not changed: on a repository that does
have an entry point, `exposed` and `reachable` are real triage signal, and
microservices-demo's 21 `exposed` findings are a defensible first page. What it
cannot carry is a default filter — because two of these three repositories
yield no entry point at all, and `reachability` has no field that says whether
the signal was measured.

## Reproducing this

```bash
git clone --depth 1 https://github.com/GoogleCloudPlatform/microservices-demo
git clone --depth 1 https://github.com/argoproj/argo-cd
git clone --depth 1 https://github.com/terraform-aws-modules/terraform-aws-vpc

valqore evaluate microservices-demo/kubernetes-manifests -o json > a.json
valqore evaluate argo-cd/manifests/install.yaml           -o json > b.json
valqore evaluate terraform-aws-vpc --iac terraform        -o json > c.json

python benchmarks/precision/triage.py       a.json microservices-demo
python benchmarks/precision/summarise.py   a.json microservices-demo
python benchmarks/precision/reachability.py a.json microservices-demo
```

`reachability.py` prints the demotion table above. All three read only the
saved JSON, so none of them needs the network again.

`git fetch` wants full SHAs, so resolve each short one with
`gh api repos/OWNER/REPO/commits/<short> --jq .sha`. On Windows, checking
out argo-cd fails on unrelated test fixtures longer than MAX_PATH;
`manifests/install.yaml` still lands, and comparing `git rev-parse
FETCH_HEAD:manifests/install.yaml` with `git hash-object` on the working
file confirms the bytes are the pinned ones.

Commits are pinned in the table above, so the corpus is fixed even though the
repositories move. Counts will drift as rules change; the method will not.

If your own numbers differ from ours, we would rather hear it than not —
[open an issue](https://github.com/valqore/valqore/issues).

---

First run 2026-11-22 · engine v1.19.0. Re-run 2026-12-06 ·
engine v1.20.1 · same pinned commits, identical counts ·
Windows 11, Python 3.13.
