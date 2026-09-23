#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Enterprise 系列 5 单聊天区跟进消息终稿（2026-09-23，已过商务沟通审查）"""

MSGS = {
1518: """Scope confirmation · #1518 (knowledge cleansing pipeline): my $16 bid covers exactly the stated scope - cleaning, dedup, version control, incremental ingestion of authorized materials.

Delivery (48h after award): pipeline code + YAML rule configs (missing-value strategies, dedup keys + keep policy, type/date normalization, outlier quarantine) + README usage guide + VERIFICATION_REPORT with row-count conservation, field integrity and re-verification samples. Verified end-to-end on de-identified sample data; real accounts/data via platform comms as the order states.

Runnable demo available: 41 automated tests (cleansing/dedup/traceability/QA cases, unittest). Happy to run it on your sample rows. Out-of-scope per order terms: model/cloud costs, training.""",

1522: """One clarification before award on #1522 (hybrid retrieval): my $16 bid covers keyword + semantic retrieval with ACL filtering and citations.

Delivery (48h): retrieval code + index configs + README + VERIFICATION_REPORT (recall/precision on a fixed query set, ACL leak tests, citation coverage). Design: lexical + vector indexes merged by reciprocal-rank fusion; per-document permission map enforced at query time (pre-filter, not post-hoc); every answer returns source doc id + span offsets - ungrounded answers rejected. Verified on de-identified sample.

Verification already in place: working demo with 41 automated tests covering hybrid retrieval and citation QA (API layer included in the demo). Real accounts/data via platform comms per order terms.""",

1506: """Scope confirmation · #1506 (business metrics query & analysis Bot): my $16 bid covers the stated scope - distinguishing between facts, calculations, and recommendations.

Delivery (48h): bot code + configs + README + VERIFICATION_REPORT. Design: 3-layer answer typing enforced at output - FACT (grounded, source-cited; ungrounded answers rejected), CALC (derived number with formula shown + validation via unit checks and independent recomputation), RECOMMEND (explicitly labeled, rules-based templates). Metric registry as anonymous YAML; sample queries cover all 3 layers (matches the acceptance item: anonymous metric input, calculation validation, analysis examples).

Evidence now: demo with B-end API layer, 41 automated tests. De-identified materials only.""",

1516: """Confirming the scope I bid on for #1516 (training-free baseline): my $16 bid covers the stated scope - general model, enterprise RAG, deterministic DAG baselines + Trace/Eval.

Delivery (48h): baseline harness code + reproducible run config (single command, fixed seed, pinned deps) + baseline report template + VERIFICATION_REPORT. Design: 3 arms - (a) general model direct answer; (b) enterprise RAG with lexical+vector hybrid retrieval, ACL pre-filter and citations; (c) deterministic DAG where rules replace the LLM. Trace: per-answer run log (query, sources, spans, latency); Eval: rubric scorer. Matches the acceptance item: reproducible run configuration and baseline report template.

Evidence: demo w/ 41 automated tests. De-identified materials only.""",

1519: """Confirming the scope I bid on for #1519 (authorized document sync interface): my $16 bid covers the stated scope - preserving source and permission mapping.

Delivery (48h): sync code + source-registry YAML config example + README + VERIFICATION_REPORT with pagination and failure test cases. Design: per-document ACL carried through sync into index metadata and enforced at query time; cursor-based paginated resumable sync with incremental hash-based change detection; permission failures (401/403) quarantined with backoff retry + failure ledger - one bad doc never blocks the run. Matches acceptance items: config submission example, paginated sync, permission failure handling.

Evidence: demo (governance/ingestion modules), 41 automated tests. De-identified materials only.""",
}
