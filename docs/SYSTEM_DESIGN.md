# System design and explanation

Status: review copy. Stack and boundaries retain Revision 5; detailed mechanisms are proposals. [Requirements](REQUIREMENTS.md) · [Decision status](README.md#status-and-authority).

## Context: who talks to Argus

```mermaid
flowchart LR
    Owner[Local operator] --> Product[Argus application]
    Owner --> Headless[Argus CLI / future MCP]
    Source[Approved repository source] --> Product
    Source --> Headless
    Product --> Models[Configured local or remote model]
    Headless --> Models
    Scorer[Official SastBench scorer] --> Adapter[Argus evaluator adapter]
    Adapter --> Models
    Product --> Reports[Validated reports and imported evaluation summaries]
    Headless --> Reports
    Scorer --> Research[Private research artifacts and labels]
    Research --> Import[Trusted summary import]
    Import --> Product
```

In ordinary language, the web app is the control panel, the worker is the operator doing the work, and the engine is the analysis toolkit. The scorer is an independent examiner. It knows the answers for evaluation; the toolkit must not see them. Models can request allowed code reads but cannot grant themselves more permissions.

## Components and reasons

| Component | Beginner explanation | Technical responsibility / reason | Alternative / scaling trigger |
|---|---|---|---|
| FastAPI + Jinja2/HTMX | Control panel | Validate commands, call shared services, render committed data; no long scans in HTTP handlers | A CLI alone suffices for research but cannot demonstrate product lifecycle. A richer frontend waits for measured interaction needs. |
| PostgreSQL | Durable notebook and queue | Transactional job admission, fences, accounting and relational result queries | In-memory queues lose accepted work. SQLite does not qualify required PostgreSQL locking tests. Broker deferred. |
| Independent worker | Runs accepted jobs | One slot, claims/leases, bounded supervision and ingestion | Background API tasks couple work to web restarts. More workers require proven resource and fencing capacity. |
| Runtime supervisor | Safety enclosure operator | Trusted process/container creation, limits, late-start prevention and verified cleanup | A bare subprocess/PID cannot guarantee descendant cleanup. Exact Linux mechanism remains open. |
| Snapshot manager | Frozen photocopy | Safe export and immutable content manifest shared by scanner/citations | Reading a changing working tree breaks reproducibility. Committed-only input is the accepted initial scope. |
| Scanner/normalizer | Rule checker and filing clerk | Pinned offline detection, safe normalization, stable deduplication and coverage | More scanners add output semantics and qualification work; defer. |
| Index/tools | Restricted reference desk | Bounded file/symbol reads from one snapshot, no network or arbitrary commands | Whole-repository prompts cost more and increase disclosure; dynamic execution is out of scope. |
| Engine coordinator | Investigation procedure | Context selection, loop/state/budgets and validated report assembly | No workflow framework needed for this finite bounded loop. |
| Provider process | Model telephone | Credential isolation, allowlisted endpoints, sanitized messages, typed replies | Calling models in parser processes exposes credentials if a parser is compromised. |
| Artifact store | Private evidence folder | Checkpoints, snapshots, journals and frozen final bytes on local disk | Object storage only after multiple hosts/sharing or measured local storage limits. |
| Official evaluator adapter | Exam answer sheet adapter | Exact admissible inputs and independent headless reuse | A custom evaluator would undermine protocol comparability. |
| Future MCP adapter | Another local doorway | M7 stdio transport into the same core policies | No web-server or DB dependency; packaging chosen only at M7. |

## Application and engine boundary

```mermaid
flowchart TB
    subgraph TrustedApplication[Trusted local application]
        HTTP[HTTP routes / templates] --> Services[Transaction services]
        Worker[Independent worker] --> Services
        Services --> DB[(PostgreSQL)]
        Worker --> Supervisor[Runtime supervisor]
    end
    subgraph Engine[Independent engine environment]
        Coordinator[Coordinator and evidence policy]
        Checkpoints[Journal / checkpoints / report writer]
        Coordinator --> Checkpoints
    end
    Supervisor -->|versioned request and control pipes| Coordinator
    Coordinator -->|typed sanitized messages| Provider[Separate provider process]
    Coordinator -->|allowlisted tool requests| Restricted[Restricted scanner / parser / tools]
    Restricted --> Tree[Read-only snapshot]
    Worker -->|read bounded final bytes| Checkpoints
    Provider --> Endpoint[Configured provider endpoint]
```

The coordinator does not inherit DB credentials or daemon access. Untrusted parser/scanner code is never imported into the credentialed provider process. Trusted orchestration can create a sandbox; analyzed processes cannot operate Docker. The local CLI replaces DB accounting with an exclusive-run journal, not with weaker budget rules. The evaluator supplies allowed input but no labels; its adapter does not import `argus_app`.

Communication is local HTTP for UI/API, PostgreSQL protocol for trusted application processes, bounded NDJSON/control pipes for engine supervision, typed local messages for provider/tools, and HTTPS or explicit local Ollama transport for model requests. A diagram arrow does not authorize a shared mount. Exact frames are in [API_PROTOCOL](API_PROTOCOL.md); ownership is in [LOW_LEVEL_DESIGN](LOW_LEVEL_DESIGN.md).

## Deployment views

```mermaid
flowchart LR
    subgraph Host[CachyOS trusted development]
        Browser[Browser on loopback] --> API[API environment]
        API --> PG[(Compose PostgreSQL)]
        Worker[Worker process] --> PG
        Worker --> ProductSandbox[Product runtime: separately qualify]
        Provider[Qualified local / remote provider client]
    end
    subgraph Guest[Disposable Ubuntu benchmark VM]
        Eval[Official evaluator: private daemon and scorer data]
        Eval --> Agent[Networked evaluator adapter / coordinator]
        Agent --> ToolJail[Separate no-network tools]
        ToolJail --> Copy[History-free read-only tree]
    end
    Host -->|verified media / bounded pinned staging only| Guest
```

Normal development remains on CachyOS with separate locked environments. PostgreSQL Compose is product infrastructure; it is not the benchmark daemon. Benchmark acquisition/staging and offline analysis are separate phases. Offline VM boots have no external NIC or host filesystem/socket mounts. A real remote model needs a separately qualified constrained-connectivity phase; an offline fixture gate does not prove that topology. A no-network tool worker remains mandatory even when its adapter needs evaluator/provider connectivity. The current guest is not modified by this design task.

The VM's private Docker daemon is trusted orchestration inside the disposable boundary. Its presence does not make it safe to mount the socket into an analyzer. If the upstream topology cannot support an equivalent tool boundary, report M0 blocked rather than introducing unrestricted nested Docker. Product and evaluator can share engine code while having different, independently tested runtime adapters.

## Data ownership and lifecycle

```mermaid
stateDiagram-v2
    [*] --> Sealed: export immutable commit to private per-scan directory
    Sealed --> Protected: active or recoverable scan
    Protected --> Retained: execution and reconciliation finished
    Retained --> Deleted: controlled manual deletion after reference check
    Deleted --> [*]
```

Controlled manual retention is accepted; automated registry and garbage collection are deferred. Reports, manifests and accounting records survive temporary workspace cleanup. Raw labels and evaluator outputs belong to research storage, not UI tables. Excerpts may expire, but historical report bytes never change to hide that fact. A new live retention-status response explains that an excerpt is unavailable.

Artifacts are not executable plugins. A report is validated JSON, not a pickle. Exported Markdown/HTML escapes hostile content. Backup must include the DB plus an inventory of referenced immutable artifacts; restoring only the DB cannot restore deleted evidence bytes.

## How to explain the design in an interview

- **Why separate a scan, job and attempt?** A scan is the user's request, a job is the queue item, and an attempt is one execution. This lets retries preserve their costs and failures while producing one final result.
- **Why a lease and a fence?** A lease detects an owner that stopped responding. A fence makes the old owner unable to write after replacement. A timer alone does not stop a late process.
- **Why reserve cost before calling a model?** A request can be charged even if its response is lost. Reserve its worst defensible bound first, so a retry cannot pretend the first call was free.
- **Why not exactly-once execution?** A process can die between a provider receiving a request and us recording its answer. We can publish a report once transactionally, but an external call may repeat.
- **Why validate citations independently?** A model can invent a path or line. Finding a real line proves the location exists; it does not prove that the line establishes exploitability.
- **Why not Redis/Celery now?** PostgreSQL already holds the transactional queue. Another durable system introduces reconciliation work before throughput requires it.

Scale only after measuring the bottleneck and preserving the same invariants. [CAPACITY_OPERATIONS](CAPACITY_OPERATIONS.md) defines the triggers; none authorizes an infrastructure change now.
