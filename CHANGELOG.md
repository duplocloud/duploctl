# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

**Be terse. One line per change, max.** Docs, CI and chores get one terse
line. Code changes get one line naming the behavior that changed. Breaking
changes get one terse line too, what broke and what to do instead. Rationale
and implementation detail belong in the PR, not here.

## [Unreleased]

## [0.5.0] - 2026-12-30

### Added

- `--ci`/`DUPLO_CI` and `--waf`/`DUPLO_WAF` send `X-Duplo-CI`/`X-Duplo-Waf` on every DuploCloud request, and requests now identify as `User-Agent: duploctl/<version>`
- `k8s_credentials update_kubeconfig` and `aws_credentials update_aws_config` wire AI HelpDesk JIT credentials into kubectl and the AWS CLI through the new `k8s_credentials exec_credential` and `aws_credentials credential_process` commands, which cache credentials until shortly before they expire
- AI HelpDesk integration suite covers the agent and ticket lifecycle and the admin records (quota, command policy, persona, command policy mapping)
- AI HelpDesk integration suite covers the ConfigMap and Secret lifecycle inside a long-lived namespace named by `DUPLO_HD_K8S_WORKSPACE` and `DUPLO_HD_K8S_NAMESPACE`; the tests skip when the two are unset
- `ticket update <name> -f ticket.yaml` — changes an AI HelpDesk ticket's title, priority, category, origin, human owner, agent, approval setting or agent context.
- `workspace add_persona`/`remove_persona`, `workspace get_secrets`/`set_secrets`/`delete_secret` and `workspace list_available` for AI HelpDesk workspaces
- `get_metadata`/`set_metadata`/`delete_metadata` on `workspace` and `agent`, and a read-only `ticket get_metadata`
- `hd_cronjob update_image <name> <image>` — updates the first container image of an AI HelpDesk CronJob's job template, mirroring the core platform's `cronjob update_image`. Implemented as a fetch-patch-update of the record (the backend has no dedicated cronjob update-image endpoint); honors `--wait`. Accepts `--id` to target one of several cronjobs sharing a name across namespaces.
- `hd_job create --wait` now waits for the Kubernetes Job to run to completion (gating on the Job's `Complete` condition and failing terminally on a `Failed` condition with its message), matching the core platform's `job create --wait` semantics.
- New `aws_credentials` resource — mints just-in-time AWS credentials from an AI HelpDesk (the helpdesk counterpart to `jit aws`). `list` shows the workspace's AWS cloud scopes; `find` mints STS credentials for a scope by name/id (defaulting to the workspace's only AWS scope) or, with `--rg`, for the IAM role attached to a resource group. Returns the access key, secret, session token, region, expiry, and a federated console URL.
- **AI HelpDesk Kubernetes resource family** — twelve workspace-scoped entities on the user data plane via a declarative `HelpdeskWorkspaceResource` base: `hd_configmap`, `hd_secret`, `hd_cronjob`, `hd_job`, `hd_ingress`, `hd_pvc`, `resource_quota`, `hd_storageclass`, `namespace`, `helm_release`, `helm_repository` (CRUD; `hd_` prefix only where the Core Platform owns the plain name), and read-only `k8s_credentials` (JIT cluster credentials via `jitAccess`). Backend-required constants (`spec.k8sResource.apiVersion`/`kind`, `spec.mode`) are injected into create/update bodies when absent; `hd_job` and `namespace` are immutable (update/apply-over-existing fail with guidance); `delete` deprovisions and waits for `DeProvisioned` before removing the record, with `--wait` confirming it is gone. `helm_release --wait` additionally gates on the Flux `Ready` condition and fails fast on `Stalled`. Semantics mirror the duploai terraform provider specs.
- Standalone AI HelpDesk support: point `DUPLO_HOST` at the helpdesk's own URL and `DUPLO_TOKEN` at a `dahp_` API token minted from the helpdesk — no new settings; a rejected `dahp_` token now gets re-mint guidance instead of a raw 401
- AI HelpDesk integration-test scaffolding: `helpdesk` marker, `helpdesk_ready` skip-gate fixture (no infra/tenant lifecycle; works against integrated or standalone targets), a `helpdesk` suite file, and an initial workspace lifecycle + read-only smoke suite
- CI wiring for the `helpdesk` integration suite: suites may declare `lifecycle: false` to skip the infra/tenant lifecycle and teardown jobs; the target GHA environment's `DUPLO_HOST`/`DUPLO_TOKEN` point at a helpdesk-enabled portal or a standalone helpdesk, and publish runs the suite against `e2e_helpdesk_environment` (default `qa-helpdesk`)
- **Headless login** (`--headless` / `--no-browser`, `DUPLO_HEADLESS`) for machines that cannot open a browser, such as a remote host over ssh or a container. duploctl prints the login url, the user opens it in a browser anywhere, and pastes back the `http://localhost:56789/?t=...` address the browser was redirected to. The token is parsed from the url and cached like any other interactive login.
  - `--headless-port` (`DUPLO_HEADLESS_PORT`) receives the callback on a fixed, forwarded port (`ssh -L 56789:localhost:56789`) instead of prompting for a paste, so it also works where there is no terminal, e.g. an AWS `credential_process` or a kubectl exec credential plugin.
  - The callback listens on loopback by default; `--headless-bind` (`DUPLO_HEADLESS_BIND`) widens it for a container whose port is published.
  - Paste mode leaves a long lived token in browser history, so the prompt and the docs say so and point at `--headless-port` instead.
  - `--headless` and `--headless-port` imply `--interactive`. All three flags are carried into the commands generated by `jit update_aws_config` and `jit update_kubeconfig`, and can be set in a config context.
  - The browser login now warns and prints the login url when no browser could be launched, instead of silently waiting for a callback that will never come, and fails fast with a pointer to `--headless` when `--browser` names a browser that is not installed.
  - Thanks to [@thegreatco](https://github.com/thegreatco) for the original contribution in [#278](https://github.com/duplocloud/duploctl/pull/278).
- **AI HelpDesk admin control-plane resources** — eleven new entities managed by a shared declarative base (`HelpdeskAdminResource`): `scope`, `provider`, `hd_user` (helpdesk user; `user` is the Core Platform resource), `persona`, `skill`, `mcp_server`, `permission_set`, `quota`, `quota_mapping`, `command_policy`, and `command_policy_mapping`, each with `list`/`find`/`create`/`update`/`apply`/`delete`. Updates are full replaces and always carry the record `id` in the body, avoiding the backend's self-collision on admin PUTs. The collection inventory mirrors the duploai terraform provider.
- `workspace add_scope`/`remove_scope` (`--scope`/`--scope_id`) attach or detach a scope, mirroring `add_agent`/`remove_agent`.
- **HelpDesk waiter** in the shared helpdesk base: resources that declare a `waiter` poll status to `Complete` under `--wait`, aborting on `Failed`/`Blocked`/`WaitingForApproval`/`DeprovisionFailed` with the `blockedReason` detail, with optional secondary ready gates — the same semantics as the terraform provider. The admin entities are synchronous and don't use it; it lands here for the workspace-scoped resource families that follow.
- AI HelpDesk CRUD and lifecycle commands against the existing backend endpoints (workspace/agent resolved by name or `--id` via their `find`):
  - `workspace create`/`update`/`apply` (body via `-f`; `apply` upserts by the body's `name`), `workspace delete`, and `workspace add_agent`/`remove_agent` (`--agent`/`--agent_id` selects the agent).
  - `agent create`/`update`/`apply` (body via `-f`), and `agent delete`.
  - `ticket list` (per workspace), `ticket assignee` (get the assigned agent), `ticket reassign` (`--agent`/`--agent_id`), `ticket set_status` (`--status`), `ticket close` (`--disposition`, default `resolved`), and `ticket delete`.
  - Inputs are validated before the request: `create`/`update`/`apply` require a mapping body (clear `DuploError` when `-f` is omitted rather than an `AttributeError`), and `ticket set_status --status closed` requires `--disposition`.
- AI HelpDesk V2 (HDV2) workload resources — the HelpDesk equivalent of the Core Platform `service`/`lambda` resources and their `update-image` action:
  - `appservice` for HDV2 Kubernetes (EKS) AppServices: `list`/`find`/`update_image` at the workspace scope, and `create`/`update`/`apply`/`delete` on the nested environment/resource-group scope (`--environment`/`--resource-group`, resolved by name or id). `delete` initiates deprovisioning.
  - `hd_lambda` for HDV2 AWS Lambdas: same command set; `update_image` reads the function's environment/resource-group off its record and passes the new `ImageUri` through to AWS `UpdateFunctionCode`.
  - `environment` and `resource_group` resolver resources (`list`/`find`) so workloads can be placed and looked up by human-readable names; `resource_group find` accepts `--environment` to disambiguate names shared across environments.
  - ECS is intentionally not included: the HelpDesk V2 backend has no ECS controller/update-image endpoint yet (tracked in DUPLO-43548).
  - Requests match the backend contracts: `resource_group update` carries the immutable spec placement (including `cloud`) forward from the existing record, create bodies strip the backend-derived `spec.scopeIds` (so `find` output round-trips into `create`/`apply`), and workload `update` requires a `name` in the body.
- **Workspace resource scope** — `@Resource(name, scope="workspace")` mirrors the tenant scope: workspace-scoped resources get lazy `workspace`/`workspace_id` properties resolved through the `workspace` resource. The `ticket` and HDV2 (`environment`/`resource_group`/`appservice`/`hd_lambda`) resources use it; `workspace` and `agent` are portal-scoped.
- **Global `--workspace`/`-W` and `--workspace-id` flags** with `DUPLO_WORKSPACE`/`DUPLO_WORKSPACE_ID` environment variables select the AI HelpDesk workspace for a whole invocation (like `-T`/`DUPLO_TENANT` for tenants); the `ticket` and HDV2 commands no longer take per-command workspace flags.
- **Dedicated AI HelpDesk client** (`clients.duplocloud.net` entry point `helpdesk`, following the argo client pattern) owns the `v1/aiservicedesk` URL prefix, auth headers, GET caching, and error mapping for the `workspace`, `agent`, `ticket`, and HDV2 resources. Admin list routes are paginated (`get_items` walks the server's 100-item pages), so `list` commands and name lookups see every record instead of the first page.
- **`config` resource** — manage the local duploctl config file from the CLI: `config view` (tokens redacted), `config get`/`set`/`unset <key>` on the current context (or `--ctx <name>`, which also creates/scaffolds missing contexts and files), and `config use <name>` to switch `current-context`. Keys are validated against a strict allowlist that already includes the upcoming AI HelpDesk keys (`environment`, `resource_group`, `helpdesk_host`, `helpdesk_token`). Config-file loading moved out of `DuploCtl` into a shared `duplocloud.config.DuploConfig` store; writes are atomic and chmod the file to `0600`, but rewriting does strip YAML comments.
- `workspace use <name>` — kubectl-style sticky selection: validates the workspace against the portal, then persists its canonical name to the current config context (equivalent to `duploctl config set workspace <name>`).

### Changed

- Python 3.14 and 3.15 are supported and tested, and 3.15 is the default for the image and CI; every dependency is updated to latest, dropping the `pytest`, `mkdocstrings`, `mkdocstrings-python` and `pymdown-extensions` caps (docs templates ported to mkdocstrings-python 2).
- CI: third-party actions on release tags, jobs on `ubuntu-26.04`, least-privilege token permissions per job and for the GitHub App token (now minted from its client ID), and in-repo actions referenced with `$/`; workflow conventions documented in `.github/instructions/github-workflows.instructions.md`.
- Renovate replaces Dependabot version updates: new versions of Python dependencies, actions, runner images, base images, the devcontainer and tool versions are listed on a Dependency Dashboard issue, with a PR on request (vulnerability fixes open one directly).
- CI runs on pull requests from a fork: the setup action falls back to the job token when the GitHub App secrets are unavailable, instead of every job failing before checkout.
- Pinned ruff's lint `select` to the historical `E`/`F` default so ruff version bumps no longer silently change enforced rules; unpinned the ruff version.
- `tenant stop`/`start` now scale ASGs to zero and back (prior sizing snapshotted in the ASG's custom data), and skip ASG-managed hosts in the host sweep so the group handles them. Exclude with `--exclude asg/<name>`.
- `tenant stop`/`start` now also stop/start ReplicationController services (k8s and native Docker, not ECS); the platform preserves replica counts. Exclude with `--exclude service/<name>`.
- `tenant stop` treats an already-stopped Aurora cluster as benign instead of a failure.

### Removed

- Python 3.10 support (end-of-life October 2026); duploctl and the aws plugin now require Python 3.11+.
- The per-command `--api-version` flag on the AI HelpDesk commands (introduced within this unreleased cycle): the backend only serves `v1` routes, which the helpdesk client now owns.

### Fixed

- `service update_pod_label` no longer fails with a TypeError on a service that has no pod labels yet
- `service update_image --wait` finishes when the new tag points at the same image bytes as the old one, instead of timing out with exit 152
- `service` waits on image, config, env and label updates finish only after the previous ReplicaSet's pods are gone, so a rollout whose pods never become Ready times out instead of reporting success
- `service restart --wait` waits for the restarted pods instead of returning before the restart starts
- `service` waits date the change from when the portal received the request, not when it answered, so a slow `bulk_update_image` over a long `-S` list cannot leave its first services' new pods looking old
- `jit update_kubeconfig` and `jit update_aws_config` no longer write the portal token into `~/.kube/config` and `~/.aws/config`; the generated commands read `DUPLO_TOKEN` from the environment instead, so export it where the token used to come from the file; contexts and profiles written by an earlier version keep their token until the command is re-run for them
- `jit update_kubeconfig` writes to the first path in a multi-path `KUBECONFIG` instead of creating a file named after the whole value
- `k8s_credentials update_kubeconfig` names its kubeconfig entries `<workspace>-<cluster>`, so same-named clusters in two workspaces no longer overwrite each other; entries written under the bare cluster name stay until removed
- `service update_otherdockerconfig` copies `AgentPlatform` and `AllocationTags` to the top level, so Kubernetes services no longer fail with "Requested replicas more than the total hosts available"
- `workspace delete`, `namespace delete` (and the other helpdesk K8s deletes), and `resource_group delete`/`deprovision` take `--force` to clear the backend's default delete protection; without it a protected record gets `--force` guidance instead of a raw backend error. `resource_group delete` on a live group now points at `deprovision` instead of clearing its protection
- `service update_image` updates the image again on non-Kubernetes services (e.g. native Docker), fails when the backend accepts an update but returns a different image, and rejects sidecar/init updates off Kubernetes
- `ecs update_service --wait` and `ecs apply --wait` now wait on the body's `TaskDefinition` revision under its AWS service name, so rollbacks and not-yet-started rollouts no longer report success; `apply` also honors the global `--wait`
- `workspace update` no longer fails with a name-collision validation error against itself — the record id is now carried in the PUT body (same backend quirk as the admin resources)
- Fixed broken links on the docs site
- `job create --wait` no longer times out on jobs that completed after their pods left the pod listing — terminal `Complete`/`Failed` conditions are now checked before pod-count consistency
- `pod logs` no longer crashes with `KeyError: 'Data'` when the backend returns no log data for a running pod

### Security

- Raised dependency floors past known CVEs: `requests>=2.33.0`, `urllib3>=2.8.0`, `certifi>=2026.10.18`, `pyjwt>=2.15.0`, and in the extras `GitPython>=3.2.1`, `mkdocs-material>=9.7.7`, `pymdown-extensions>=12.2`.
- `-f`/`--cli-input` body files are parsed with `yaml.safe_load`, so YAML Python object tags are rejected instead of constructed.
- Security scanning: the Quality workflow reports without failing, on pull requests, main and weekly (CodeQL for Python and GitHub Actions with `security-extended` queries, zizmor, a Grype image scan, pip-audit, dependency review, TruffleHog, and OpenSSF Scorecard on main); a new Lint workflow fails on ruff, now with the bandit (`S`) rules, and hadolint.
- Workflow inputs are no longer interpolated into shell scripts, release notes reach the release by file instead of `GITHUB_ENV`, and checkout no longer persists credentials into `.git`.

## [0.4.5] - 2026-07-20

### Fixed

- `duploctl cache clear` actually clears the cache now — `DuploCache` did not extend `DuploResource`, so the CLI could not dispatch the `clear` command and printed the resource docstring instead of removing cached credentials and cooldown files
- Auth cooldown (`DUPLO_AUTH_COOLDOWN`) no longer opens duplicate browser tabs when many non-TTY processes authenticate at once: the cooldown file is now published atomically (readers could previously observe it empty and steal the cooldown), the credential cache is written atomically and before the cooldown is released, blocked processes retry instead of failing when the cooldown vanishes mid-check, and only the process that owns the cooldown may clear it.

### Changed

- Integration tests generate tenant names as `dctl{n}` instead of `duploctl{n}` to avoid the portal's shared-prefix conflict with the existing `duploctl` tenant on QA portals
- Integration test workflow accepts a `region` input (and `publish.yml` an `e2e_region` input) to create test infrastructure in an alternate AWS region, e.g. to avoid per-region VPC quota exhaustion
- Publish workflow runs integration tests by default (`run_e2e` now defaults to true; uncheck to skip for e.g. hotfixes)

### Fixed

- `rds engine_versions` works against newer portals that removed the combined `engineVersions` endpoint — uses the per-engine `rds/catalog` endpoints and falls back to the old endpoint on older portals

- added ability to pass in kwargs when calling the client as function
- **Authentication cooldown** via `DUPLO_AUTH_COOLDOWN` — prevents duplicate browser login prompts when multiple processes request tokens concurrently. Thanks to [@scholzie](https://github.com/scholzie) for the original contribution in [duplocloud/duplo-jit#52](https://github.com/duplocloud/duplo-jit/pull/52).
- **Cache resource** with `duploctl cache clear` command to remove cached credentials and cooldown files
- **SDK model validation** via `--validate` / `DUPLO_VALIDATE`
  - `DuploClient.load_model(name)` lazily loads a Pydantic model class from `duplocloud-sdk` by name
  - `DuploClient.validate_model(model, data)` validates and serializes a body dict, raising `DuploInvalidError` (422) on failure
  - `DuploResource.command()` gates model loading and validation behind the `validate` flag — no overhead when disabled
  - `@Command(model="...")` decorator parameter stores the associated model name in the command schema
  - `duplocloud-sdk` added as a core dependency
- Split the AI HelpDesk `ai` resource into dedicated `workspace`, `agent`, and `ticket` resources so each endpoint is exposed as a first-class command rather than hidden behind a single resource. The `ai` resource (`ai create_ticket`, `ai send_message`) is removed.
  - `workspace find` resolves an AI HelpDesk workspace by name (case-insensitive) or `--id`; `workspace list` lists workspaces.
  - `agent find` resolves an agent by name or `--id`; `agent supports_streaming` reports the agent's `metaData.STREAMING_ENABLED` flag.
  - `ticket create_ticket` takes `--workspace`/`--workspace-id` plus `--agent_id` (preferred) or `--agent_name`, delegating workspace/agent resolution to the new resources. `ticket send_message` identifies the ticket by name or `--id` and accepts `--streaming` to force the SSE send endpoint. `ticket find` looks a ticket up within a workspace.
  - The message for `ticket create_ticket` and `ticket send_message` is passed via `--content` (inline) or read from stdin with `-f -` (e.g. `echo "msg" | duploctl ticket send_message … -f -`, or `-f - < message.txt`). Message text is taken verbatim — it is not YAML/JSON parsed — so messages containing characters like `:` are preserved.
  - Ticket message dispatch checks the assigned agent's `metaData.STREAMING_ENABLED` and uses `POST /sendMessageStreaming` (SSE, concatenating `text_delta` events) when streaming, falling back to `POST /sendMessage` otherwise — avoiding the backend's non-streaming deserializer choking on NDJSON from streaming agents. Workspace names are resolved to the workspace ID used in the ticket URL, payload, and chat URL.
- `DuploClient.post()` now accepts an optional `headers` argument (merged over the default auth headers) and forwards `**kwargs` (e.g. `stream=True`) to the underlying request, replacing the dedicated `stream_post()` method. Streaming calls now go through the same request/exception-handling path as every other verb.
- `service update_image` now uses the V3 containerimage endpoint and supports updating main, sidecar, and init container images in a single call
- `rds` exposes a `modify` command wrapping the `ModifyRDSDBInstance` endpoint; `set_monitor_interval`, `iam_auth`, `final_snapshot`, and `retention_period` now delegate to it

### Fixed

- Fixed occasional keyErrors when replicasActive doesn't exist during --wait operations.
- Fixed `jit` commands (`aws`, `gcp`, `argo_wf`, `k8s`, `token`) leaking credentials in GitHub Actions logs when output was piped to `$GITHUB_OUTPUT`. When `GITHUB_ACTIONS=true`, secret fields are now registered with `::add-mask::` so the runner redacts them in subsequent step logs.
- Removed unused `pytest-black` and `pytest-isort` dev dependencies that broke unit-test CI at pytest startup on current pytest; linting is handled by `ruff`
- Fixed `tenant stop`/`tenant start` (and `rds stop`/`rds start`) failing on Aurora. Aurora and other cluster engines can only be stopped/started at the cluster level, not on member instances — the previous code always called the instance endpoint and the API rejected it (`aurora-postgresql DB instances are not eligible for stopping and starting`). `rds` now classifies each resource by engine and routes Aurora/cluster engines to the cluster stop/start endpoint, regular RDS to the instance endpoint, and skips Aurora Serverless v1 (auto-pauses) and DocumentDB. Multi-node clusters are deduped so the cluster is actioned once. The tenant sweep is best-effort — only "already in target state" errors (e.g. re-running stop on an already-stopped cluster) are treated as benign and skipped; transient errors (gateway 502/503/504 and connection errors) are retried with backoff; and any remaining genuine failures are collected across the whole sweep and raised together at the end so the command exits non-zero rather than falsely reporting success
- Fixed `ssm_param find`/`update`/`delete` returning "Resource not found" for hierarchical parameter names (e.g. `/customer/web/demo`) by double URL-encoding the name in the path segment to match what the portal UI sends (`/` → `%252F`)
- Fixed `ssm_param apply` crashing with `TypeError: update() got an unexpected keyword argument 'body'` by extending `ssm_param update` to accept `body` and `patches`, aligning it with the V3 base `apply` flow
- Fixed `ssm_param update` with `patches` (or no value) overwriting a SecureString's real value with the obfuscated `****` placeholder by fetching the current body with `show_sensitive=True`
- Fixed `ecs update_image --container-image` silently registering an unchanged task-definition revision (and triggering a service rollout) when the supplied container name did not exist; it now raises with the list of valid container names
- Fixed auto-generated CLI usage examples in the docs rendering the wrong command name for resources whose class name differs from the entry-point name. The base `DuploResourceV2`/`DuploResourceV3` docstrings now use `{{command}}` (the entry-point name) instead of `{{kind | lower}}` (derived from the class name). Affects `aws_secret` (was `awssecret`), `ssm_param` (was `param`), `pvc` (was `persistentvolumeclaim`), and `ecs` (was `ecsservice`).
- Fixed `asg create` docstring showing `duploctl hosts create` instead of `duploctl asg create`
- Fixed `asg scale` docstring advertising a non-existent `-n <name>` flag; `name` is a positional argument
- Fixed `ecs list_task_def_family` docstring referencing a non-existent `list_definitions` command
- Added missing `Usage: CLI Usage` blocks to all remaining `ecs` commands without one (`create_service`, `update_service`, `update_taskdef`, `delete_service`, `find_def`, `find_def_by_arn`, `find_service_family`, `find_task_def_family`) so the generated docs show how to invoke them
- Fixed `user apply` failing with `KeyError: 'Name'` by overriding `name_from_body` and `apply` to use `Username` and set the correct `State` for create vs update
- Updated broken links in batch documentation
- Fixed `batch_scheduling_policy update` returning 405 by PUTting to the collection endpoint instead of a named resource path
- Fixed `batch_scheduling_policy` resource decorator name colliding with `batch_job`
- Fixed `rds delete` showing internal AWS path (`aws/rds/instance/<name>`) instead of only the database name
- Fixed `cloudfront apply` crashing with `KeyError: 'metadata'` by overriding `apply` to resolve the distribution by its `Comment` (CloudFront's logical name) via a find-then-update-or-create flow; `find` now takes separate `name` (Comment) and `id` parameters, mirroring `tenant.find()`
- Fixed `user apply` failing with `KeyError: 'Name'` by overriding `name_from_body` to return `Username` and adding an `update` method; the inherited V2 `apply` now drives the find → update/create flow
- Fixed `apply` failing for resources whose API returns HTTP 400 (not 404) for not-found lookups (e.g. RDS) by promoting 400 responses containing "not found" to `DuploNotFound`
- Fixed `rds retention_period`, `rds iam_auth`, and `rds final_snapshot` failing with JSON decode error by using the correct `ModifyRDSDBInstance` endpoint
- Fixed `s3 update` and `s3 find` failing when using short bucket names by trying the name as-is against the single-bucket GET endpoint and falling back to the constructed full name (`duploservices-<tenant>-<name>-<account_id>`) when not found
- Fixed `lambda apply` failing with "No lambda functions found" when creating the first lambda in a tenant
- Fixed `service apply` creating instead of updating when V3 find endpoint returns 200 with null body for non-existent services
- Fixed `service update` crashing with `KeyError: 'Template'` when given a flat YAML body without the Template wrapper
- Fixed `service update_env` and `update_labels` crashing when `OtherDockerConfig` is empty
- Fixed `tenant config` crashing with help text when `--deletevar` is not provided
- Fixed `apply` misrouting the body into the `name` parameter for subclasses whose `create` signature starts with `name` (e.g. `ssm_param`, `secret`, `aws_secret`, `configmap`); the V2 and V3 base `apply` now call `self.create(body=body)` by keyword
- Fixed `service update_image` failing with `'' not found` (exit 148) on older Duplo backends that lack the V3 containerimage endpoint by falling back to the V2 ReplicationControllerChange endpoint

## [0.4.3] - 2026-03-18

### Added

- `infrastructure update` — no-op that validates field immutability; raises if any body field differs from existing state
- `DuploNotFound` error subclass (code 404) with optional `kind` label for clearer not-found messages
- `apply()` now catches `DuploNotFound` instead of the broad `DuploError`, avoiding over-catching unrelated errors
- `tenant get_metadata` and `tenant set_metadata` commands for typed key-value metadata entries (`aws_console`, `url`, `text`)
- Add `ecr` resource for managing AWS ECR repositories (list, find, create, update, delete, apply)
- Add `cloud_resource` resource exposing the unified `GetCloudResources` endpoint with optional `--type` filter
- Bind OpenAPI models to resource commands to enable body validation and schema explanation
- more details to readme
- publish plugins to pypi

### Fixed

- Restored Argo Workflows enablement check — argo commands now raise a clear error when Argo is not configured on the infrastructure instead of a cryptic server 500
- Fixed `aws_secret apply` failing when the secret already exists — the base V3 `apply` passed `patches=` which `aws_secret.update` does not accept
- Fixed `service update_otherdockerconfig --add` to auto-create missing parent arrays (e.g. `EnvFrom/-`) when the key does not yet exist in `OtherDockerConfig`
- Fixed ECS `_wait_on_service` not detecting stalled deployments without circuit breaker. When tasks repeatedly fail but ECS keeps the deployment `IN_PROGRESS`, the wait loop now checks `RunningCount`, `PendingCount`, and `FailedTasks` to detect the stall. Also detects rollbacks by deployment status demotion, not just `RolloutState`.
- `brew install duploctl --with-pip` fails due to `pydantic_core` sdist requiring Rust toolchain in Homebrew sandbox; made `duplocloud-sdk` an optional dependency
- `brew install duploctl` binary crashes with `No module named 'duplocloud.client'`; added missing hidden imports and package metadata to PyInstaller spec
- Fixed `storageclass` commands (`find`, `update`, `create --wait`, `apply`) failing because names were not tenant-prefixed. Enabled `prefixed=True` on the resource.
- Fixed `hosts find` and `hosts apply` — `name_from_body` crashed with `KeyError` on list response items missing `FriendlyName`. Added custom `find` and `apply` overrides for hosts resource.
- should not use GET cache when waiting

## [0.4.2] - 2026-03-11

### Added

- **ECS `apply` and `list`/`find` support** — added `apply` command for create-or-update of ECS services, and `paths` definition enabling inherited `list` and `find` commands
- **Argo Workflow support** via new `argo_wf` and `argo_wf_template` resources
  - `argo_wf`: `list`, `find` (aliases: `get`, `get_workflow`), `create` (alias: `submit`), `delete` (alias: `delete_workflow`), `apply`, `logs` commands
  - `argo_wf_template`: `list`, `find`, `create`, `update`, `delete`, `apply` commands
  - `DuploArgoClient` client extension handles Argo JWT auth headers and proxied HTTP requests
  - `jit argo_wf` command for standalone Argo JWT token acquisition with caching
  - Dynamic tenant `prefix` property now reads `ResourceNamePrefix` from `system.info()` with fallback to `duploservices`
- added ability to pass in kwargs when calling the client as function
- better docs for args and commands
- **SDK model validation** via `--validate` / `DUPLO_VALIDATE`
  - `DuploCtl.load_model(name)` lazily loads a Pydantic model class from `duplocloud-sdk` by name
  - `DuploCtl.validate_model(model, data)` validates and serializes a body dict, raising `DuploInvalidError` (422) on failure
  - `DuploResource.command()` gates model loading and validation behind the `validate` flag — no overhead when disabled
  - `@Command(model="...")` decorator parameter stores the associated model name in the command schema
  - `duplocloud-sdk` added as a core dependency
- greatly updated the integration tests and how they run in the pipelines

#### New Client Extension Points

This release introduces a brand new entry point called @Clients for the project. @Clients are like @Resources in how they are registered in the pyproject.toml. This enables the project to isolate the client and authentication functionality and opens the door to using new clients like argo and openapi.

Biggest change here is now instead of `self.duplo.get` you do `self.client.get` for making an http call.

### Fixed

- Fixed ECS `_wait_on_service` not detecting deployment rollbacks. When ECS rolls back a failed deployment, the PRIMARY deployment becomes the rollback (old task definition), causing the wait loop to poll until timeout instead of failing immediately. Now scans all deployments for the target ARN's rollout state and checks `FAILED` before `IN_PROGRESS`.
- Fixed "updates" parameter on call to wait in bulk image updates.
- Updated GitHub workflow action versions (artifact actions, Docker Hub description, auto-assign) and migrated Slack notify step to `slack-github-action@v2`.
- Fixed `--wait` failing permanently when a transient network error (DNS failure, TCP timeout) occurs during polling. Introduced `DuploConnectionError` as a dedicated subclass of `DuploError` for network-level failures; the `wait` loop now retries on `DuploConnectionError` instead of propagating it. Server-side HTTP errors still surface immediately.
- Fixed `batch_definition update_image` docstring showing incorrect `--image <image>` flag syntax — the `image` argument is positional, so the correct usage is `duploctl batch_definition update_image <name> <image>`
- fixed waiting for the ecs and ec2 host services 
- Fixed ECS `_wait_on_service` raising `DuploFailedResource` when no PRIMARY deployment exists yet — changed to `DuploStillWaiting` so the poller keeps retrying until AWS registers the deployment on a freshly created service.
- Fixed integration test `infra_type` always resolving to `duplo` when the lifecycle CI job runs with `-m "integration and lifecycle"` — suite YAMLs now declare `infra_type` and pass it explicitly via `--infra-type`.
- Added detailed logging to infra and tenant creation tests showing host, type, data file, ECS/K8s flags, CIDR, and provisioning result.

## [0.4.1] - 2026-02-19

### Fixed

- Fixed `aws_secret find` returning "Resource not found" when the secret exists under the full prefixed name. The find method now retries with the `duploservices-<tenant>-<name>` prefix on both 400 and 404 responses, matching the behavior of delete.
- Fixed `batch_compute apply --wait` failing immediately with "not found" instead of polling until the environment is available. The default wait lambda in `DuploResourceV3.create()` now converts transient `DuploError` (404) into `DuploStillWaiting`, and `batch_compute` adds a status-aware wait that polls until `Status` is `VALID`.
- Fixed `aws_secret find` returning "Resource not found" when the secret exists under the full prefixed name. The find method now retries with the `duploservices-<tenant>-<name>` prefix on both 400 and 404 responses, matching the behavior of delete.
- Fixed ECS `update_image` returning a stale message when `--wait` is used — success message is now set after the wait completes

### Added

- Added 25 unit tests for the `aws_secret` resource achieving 100% code coverage.
- Fixed `DuploResourceV3.apply()` passing a boolean `wait` to `create()` which expects a `wait_check` callable — `create()` already reads `self.duplo.wait` directly from the client
- Removed `wait` parameter from `DuploResourceV3.apply()` — `create()` reads `self.duplo.wait` from the client directly, making it redundant
- Fixed RDS `create()` passing an extra `wait` arg to `super().create()` and not returning the result
- Fixed `ssm_param` passing `wait=self.duplo.wait` to `super().create()` for the same reason
- **Fixed Secret Apply Command** for the Secret resource
  - Made new apply method in secret.py

## [0.4.0] - 2026-02-09

### Added

- **Decorator-based scope system** for resources using `@Resource(name, scope="portal"|"tenant")`
  - Eliminates deep inheritance hierarchies (removed `DuploTenantResourceV2` and `DuploTenantResourceV3` classes)
  - Dynamic tenant functionality injection via mixin pattern
  - Automatic tenant properties: `tenant`, `tenant_id`, `prefix`, `prefixed_name()`, `endpoint()`
  - 23 resources updated to use new scoping pattern
- **Version-aware endpoint method** that checks `api_version` at runtime
  - Single `endpoint()` method works for V2 and V3 APIs with portal/tenant scopes
  - Reduces code duplication and simplifies resource implementation
- **Base class guidelines** clarifying when to extend `DuploResourceV2`/`DuploResourceV3`
  - Only extend base classes for CRUD resources (find, create, update, delete, apply)
  - Non-CRUD resources (version, jit, system, plan) use bare `@Resource` decorator
- **Comprehensive GitHub Copilot documentation**
  - `.github/copilot-instructions.md` with complete architecture overview
  - `.github/instructions/py.instructions.md` and `.github/instructions/yaml.instructions.md` for coding conventions
  - `.github/agents/` for custom workspace and coder agents
  - Documents decorator patterns, scope system, API versioning, and common pitfalls
  - ECS Service wait function based on deployment status instead of task state

### Changed

- Resource scope is now defined via decorator parameter instead of class inheritance
  - Example: `@Resource("service", scope="tenant")` replaces extending `DuploTenantResourceV2`
- Endpoint generation simplified to single method supporting V2/V3 and portal/tenant combinations
- Import discipline enforced: all imports must be at top of file, never inside functions

- Argo Workflow resource
- ECS Service wait function based on deployment status instead of task state
- doc build check to pull request pipeline
- added a wait timeout for the global wait operation.
- updated wait logic to validate new image instead of not old image
- added additional debug logging around wait functionality
- added a wait timeout for the global wait operation.
- Argo workflow related imporvements

### Fixed

- Fix typo in ecsService _wait_on_task
- Fix wait option for ecs resources finishing immediately
- Handle pods without a clear duplo service controlling them gracefully\
- Fixed missing replicas arg in service update_replicas doc
- Handle pods without a clear duplo service controlling them gracefully
- Fix invalid SharedMemorySize when we defined LinuxParameters dict inside containerDefinitions of an ECS task def

## [0.3.8] - 2025-11-07

### Fixed

- updating image for an ecs task definition ignored existing defined volumes when mapping to new payload
- updating image for an ECS service failed to comprehensively map existing payload properties to new task definition version
- reverts DUPLO-35823 and adds clarifications to duploctl ecs commands making intended usage clearer

### Added

- Added support for duplo hosts with or without scheme (http/https)
- Added --origin support for AI helpdesk ticket creation
- Added update_otherdockerconfig command in service

### Fixed

- Fixed ecs update_image command to handle RepositoryCredentials values
- Fixed ecs update_image command to handle RequiresCompatibilities value

## [0.3.7] - 2025-09-17

### Added

- Added command to update allocation tags for an ASG resource.

### Fixed

- Fixed ASG scale command to properly handle zero values for min and max parameters. Previously, setting min=0 or max=0 would incorrectly raise a "Must provide either min or max" error.
- Removed agentHostTenantId from ticket creation payload.
- Update ECS find_def to use the TaskDefFamily from the service endpoint, fixing update_image when the service name and task definition family are different.
- Added debug logging to wait functions
- Added additional normalization to image names.

### Updates

- Incosistent documentation in the services and jobs. Included examples and info about the --wait arg.
- Updated some spelling errors in error messages and doc strings
- Fixed all the documentation issues in the ECS resource
- darwin arm builds are now stable with the new large runners
- bump to python 3.13

## [0.3.6] - 2025-08-19

### Fixed

- Create ticket command supports message processing as optional.
- redirect based interactive login flow. Now safari and other browsers are supported with interactive login because the UI can give the token to the callback with a get request.

### Added

- Added duploctl command to create AI Helpdesk Ticket & Send AI Message.

## [0.3.5] - 2025-07-29

### Fixed

- Now waiting for a service to update works with HPA enabled
- running just `duploctl` gave an error, now it outputs like any other command
- better debuggin logs when `--loglevel DEBUG` is set

## [0.3.4] - 2025-07-25

### Fixed

- makedir fails on single-file paths

## [0.3.1] - 2025-07-25

### Added

- Modified jit update_kubeconfig and update_aws_config methods to ensure parent directories are created recursively before writing configuration files.
- Updated jit update_aws_config to always overwrite existing profile entries with new values instead of skipping them.

### Fixed

- batch job definition fails with deprecated vcpu/memory assignment
- batch job adds zero-value schedulingpriority value which breaks submission to non-prioritized job queues

## [0.3.0] - 2025-07-15

### Added

- batch_scheduling_policy resource
- batch_compute resource
- batch_queue resource
- batch_definition resource with update_image command
- batch_job resource

## [0.2.52] - 2025-07-03

### Added

- Added enhancement to ecs update_image to also update the specific container image.

### Fixed

- The aws_secrets resource was inconsistent with how other similar resources work. This is a breaking change that changes how you interact with aws secrets. [Please read more about how to properly use this resource in the wiki](https://cli.duplocloud.com/AwsSecret/). The create and update methods both changed and follow the same style of usage.
- ECS tasks failed when cpu/memory are not present in the task definition, which is allowed for EC2-hosted services.

## [0.2.51] - 2025-05-29

### Fixed

- Issue with wait breaking when job create.

## [0.2.50] - 2025-05-08

### Added

- Added DuploStillWaiting class to reflect scenarios where a command waits too long for a resource operation to complete.
- Added integration tests for k8 Secret resource.
- Added wait flag as an argument to DuploCtl.

### Fixed

- Docs enhancements were added for the Host resource with integration tests.
- Added fields to the ecs service update task def to replace a bug
- Patching support and docs enhancements were added for an ASG resource.
- Patching support and docs enhancements were added for an Ingress resource.

## [0.2.49] - 2025-04-21

## [0.2.48] - 2025-04-21

### Fixed

- Patching support and docs enhancements were added for the ConfigMap resource.
- Patching support and docs enhancements were added for the K8S Secret resource.
- bulk_update_image to handle serviceimage input as a list of [name, image] pairs instead of a dict.
- Patching support and docs enhancements were added for the K8S Secret resource.

## [0.2.47] - 2025-04-07

### Fixed

- Patch config file into test_at_least_host so it doesn't depend on a specific local setup.
- Added a generic exception block to handle any unexpected errors that are not instances of DuploError.
- Existing ingress commands (create, update) with missing integration tests.

### Added

- Support init containers in the update_image subcommand for services.
- Added integration tests for missing tenant methods: list_users, billing, region, and dns_config.
- Added unit tests for missing service methods: create, delete, start, restart and stop.
- ECS run task for a task definition. `duploctl ecs run_task myapp`
- ECS update image will now update just a task definition and a corresponding service if there is one.
- A generic method for making sure a name is prefixed. This means you can give a short or long name and the cli will use either.
- Added integration tests for missing ASG methods: list, find, create, update, delete and scale.
- Added integration tests for AWS Secret methods: find, create, update and delete.
- Added configmap commands (find, delete, update) with integration tests.
- Added cloudfront commands (find, enable, update, get_status) and fixed existing commands (create, list, disable, delete) with integration tests.

## [0.2.46] - 2025-03-03

### Fixed

- Fixed issue where AgentPlatform key needed to be copied up to the top level of the service object

## [0.2.45] - 2025-02-25

- Added enhancements to the start/stop service to select all services or specific ones.
- Added enhancement to update_image service to also update the sidecar container image.
- Added support for service rollback with a specific revision.

## [0.2.44] - 2025-01-22

### Added

- Added support for updating the environment variables of a lambda.
- Added support for SSM Parameter CRUD operations.
- Added support for AWS Secrets Manager
- Added support for configuring a load balancer for a service.
- start, stop, restart for service with `--wait`

### Fixed

- Fixed duploctl ecs update_image service bug

## [0.2.41] - 2024-12-06

### Added

- gcp jit command with example cli usage

## [0.2.40] - 2024-11-21

### Fixed

- Removed potential cyclic dependencies in `docker-compose.yaml` by explicitly defining inherited sections

## [0.2.39] - 2024-11-12

### Fixed

- Issue with wait breaking when a pod didn't have the `Name` key
- Jobs were not failing gracefully when waiting for completion but faults were present for pods on the job

## [0.2.38] - 2024-10-28

### Added

- much better local installer for gha actions
- Update Kubeconfig now has a name argument to name the user/context anything you want.
- Update Kubeconfig will always name the server after the Plan. This will share the same server for all tenants in the same plan. Also prevents unnecessary duplicates of the same server.
- Update kubeconfig will update the sections instead of skipping if they already exist. For example you can switch to interactive mode.
- Added more duplo component versions to the version command.

### Fixed

- fixed the duplicating user section in the update kubeconfig command.
- fixed the wait on bulk update image.

## [0.2.37] - 2024-10-18

### Fixed

- Fixed handling of case in name/value keys in environment variables as backend permits both.
- Fixes issue in service update argument where strategy required three dashes.
- Gracefully handles situations where user attempts to merge with a service that has no existing env vars.
- Fixed issue where the wait flag would cause an error when updating an image and the images were the same.
- Fixed issue when updating an image and the image was the same, it would not report the last deployed by when and who

## [0.2.36] - 2024-09-25

### Fixed

- Fixed CronJob Update by adding missing logic to set `isAnyHostAllowed`. This is due to a the object returned from the `GET` request being slightly different to the object expected in the `PUT/POST` request.

## [0.2.35] - 2024-09-20

### Added

- Include generated Github release notes in the release description
- Install instructions in the docs
- Cleaned up pipeline and added test reporting into the PRs
- Configmaps and secrets can be created with data values `--from-file` and `--from-literal`. The result can be displayed with `--dry-run`. Both are a key=value pair but files can simply default the key to the filename.

### Fixed

- Fixed update_pod_label subcommand functionality for service.
- fixed many little issues with the docs like misspelled args, unneeded extra ones, and even missing types
- discovered why Args were not renaming based on the function arg.
- Case insensitive tenant name comparison.
- Fixed issue where a services otherDockerConfig was cleared on updates.
- Fixed issue where ecs update image was removing secrets,commands and env variables

## [0.2.33] - 2024-08-12

### Added

- Added an apply method on base classes. Now most resources can simply `apply` files.
- added tenant DNS config command to retrieve configuration
- added functionality to search for users by tenant
- moved command to add/remove users from tenant from user to tenant
- Added new function in service for updating pod label config.

### Updates

- performance improvements to load cli args only when needed
- The `command` method on all `DuploResources` returns a factory function with a parser already scoped into the functions argument annotations.
- Custom display in the docs for CLI Arguments
- Added docs for internals of the CLI for anyone wanting to contribute or extend.
- Comply with Github best practices, ie added Security, Code of conduct, License, issue/pr templates, etc. [Community Standards](https://github.com/duplocloud/duploctl/community)

## [0.2.32] - 2024-08-05

### Added

- remove_user_from_tenant command
- Added support for tenant start/stop

### Updates

- changed handling of tenant arg in user resource
- add reference yaml for users
- changed client error handling to display docstrings on bad input

## [0.2.31] - 2024-07-29

### Added

- cloudfront resource with crud operations
- a new plan resource to view
- print token command when you just want the token

### Updates

- updated all of the resources to show up in the docs
- arm64 linux binary is now available in the homebrew formula
- auto generate markdown templates for resources when building the docs
- updated docs for services.update_env to include usage

## [0.2.30] - 2024-07-11

### Added

- New aws plugin which can
   - generate boto3 clients using JIT
   - `update_website` command to push new code to an S3 bucket and invalidate the cloudfront cache

- Tenant resource has a new `region` command to get just the current region for the tenant.
- generating an aws profile without a name will default to "duplo"
- publish linux/arm64 standalone binary

## [0.2.29] - 2024-06-07

### Added

- publish docs on main branch push

### Fixed

- Better error handling for the version command. It failed when the server didn't have the version endpoint.

## [0.2.28] - 2024-06-04

### Added

- Support for Storage Class
- Support for PVC
- Added support for create and delete user
- start, stop, restart for hosts with `--wait`
- Allow code to programmatically return the config from `update_kubeconfig` when save is false.
- more docs for the wiki
- A new check to make sure CHANGELOG.md is updated before merging a PR.
- version command now shows server version

### Fixed

- Kubernetes commands with JIT were not getting the CA when using GCP.

## [0.2.27] - 2024-04-22

### Fixed

- homebrew deployment uses pip freeze for it's dependencies so all subpackages exist as well

## [0.2.26] - 2024-04-17

### Added

- Support for `DUPLO_TENANT_ID` or `--tenant-id` as a global argument alternative to using the tenant name
- `WARN` is default log level and `--wait` will show more logs when set to `DEBUG`
- Support for AWS S3
- Github Pages Site for documentation using mkdocs

### Fixed

- `--wait` flag for azures updates

## [0.2.25] - 2024-04-15

### Added

- all actions use the duploctl[bot] app for commits

## [0.2.23] - 2024-04-14

### Fixed

- jit timout is now 1 hr vs 6
- pipeline commits using duploctl[bot] app instead of default token
- full changelog bump and push working now with the duploctl[bot]

## [0.2.18] - 2024-04-11

### Added

- A version bump script which includes changelog notes in GHA releases
- shared setup action in piplines

### Fixed

- azure services had an issue with the `--wait`
- homebrew installation needs the `jsonpointer` library explicit in pyproject
- broken pipeline for docker from updated action
- simplifed the cleanup script for integration tests

## [0.2.16] - 2024-04-10

### Added

- Actual JIT expiration dates sent to kubectl and aws cli
- CRUD for services and rds
- jsonpatch args for updating services
- `--wait` enabled on all updates to a service including `update_image`
- better logging for wait operations
- introduced v2 and v3 base resource classes
- pod resource with get, list, and show logs
- ingress resource with all crud operations
- create and watch jobs with logs returned
- rds resource with all crud operations and individual actions present in the ui
- fully working integration tests with proper waiting
- creating a host without an image will pick a sane default
- display available host AMIs for a tenant

## [v0.2.15] - 2024-03-22

### Added

- `--admin` flag for jit commands
- tenant level jit commands

### Changed

- jit commands are no longer admin by default, tenant level is now default
