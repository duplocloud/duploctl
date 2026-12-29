"""AI HelpDesk Kubernetes resource family.

Workspace-scoped entities on the user data plane
(``user/data/workspaces/{workspace_id}/environment/<Collection>``),
one thin subclass of ``HelpdeskWorkspaceResource`` per backend
collection. Collection names, request constants, immutability, and
waiter overrides are copied verbatim from the duploai terraform
provider specs. CLI names take an ``hd_`` prefix only where the Core
Platform already owns the plain name (configmap, secret, cronjob, job,
ingress, pvc, storageclass), matching the ``hd_lambda``/``hd_user``
precedent.
"""
import os
from pathlib import Path
from urllib.parse import quote_plus

import yaml

from duplocloud.commander import Command, Resource
from duplocloud.errors import DuploError
from duplo_resource.helpdesk import (
    HelpdeskResource, HelpdeskWorkspaceResource)
from duplo_resource.helpdesk_client import unwrap_data
from duplo_resource.helpdesk_jit import (
    cached_credential, utc_expiry)
from duplo_resource.jit import INSTALL_HINT, _mask_in_ci, without_token
import duplocloud.args as args


@Resource("hd_configmap", scope="workspace", client="helpdesk")
class DuploHelpdeskConfigMap(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes ConfigMaps."""
  collection = "K8sConfigMaps"
  request_constants = {
    "spec.k8sResource.apiVersion": "v1",
    "spec.k8sResource.kind": "ConfigMap",
  }


@Resource("hd_secret", scope="workspace", client="helpdesk")
class DuploHelpdeskSecret(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes Secrets."""
  collection = "K8sSecrets"
  request_constants = {
    "spec.k8sResource.apiVersion": "v1",
    "spec.k8sResource.kind": "Secret",
  }


@Resource("hd_cronjob", scope="workspace", client="helpdesk")
class DuploHelpdeskCronJob(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes CronJobs."""
  collection = "K8sCronJobs"
  request_constants = {"spec.mode": "Create"}

  @Command()
  def update_image(self,
                   name: args.NAME,
                   image: args.IMAGE,
                   id: args.ID = None) -> dict:
    """Update the container image of an AI HelpDesk CronJob.

    Updates the image on the first container of the cronjob's job
    template, mirroring the core platform's ``cronjob update_image``.
    The backend clears ``spec.k8sResource`` after provisioning and
    keeps the manifest on ``result.k8sResource`` (refreshed live from
    the cluster on by-id reads), so the manifest is fetched from
    there, patched, and sent back as the desired spec through the
    regular update path (``--wait`` is honored). Server-managed
    metadata and status are stripped; the backend re-reads the live
    ``resourceVersion`` itself.

    Usage: CLI Usage
      ```sh
      duploctl hd_cronjob update_image <name> <image> -W <workspace>
      duploctl hd_cronjob update_image <name> <image> --id <id>
      ```

    Args:
      name: The name of the cronjob to update.
      image: The new container image (e.g. ``nginx:1.27``).
      id: The cronjob id. Skips the name lookup when provided, which
        disambiguates cronjobs sharing a name across namespaces.

    Returns:
      message: A success message.

    Raises:
      DuploError: If no image is given or the record carries no
        container to update.
      DuploNotFound: If the cronjob cannot be found.
    """
    if not image or not image.strip():
      raise DuploError("An image is required")
    rid = id or self._id_of(self._find_in_workspace(name, None))
    record = self._find_in_workspace(None, rid)
    manifest = (record.get("result") or {}).get("k8sResource") or {}
    try:
      containers = (manifest["spec"]["jobTemplate"]["spec"]["template"]
                    ["spec"]["containers"])
      containers[0]["image"] = image
    except (KeyError, IndexError, TypeError):
      raise DuploError(
          f"hd_cronjob '{name}' has no container to update at "
          "result.k8sResource.spec.jobTemplate.spec.template.spec"
          ".containers")
    manifest.pop("status", None)
    metadata = manifest.get("metadata") or {}
    for key in ("managedFields", "resourceVersion", "uid",
                "creationTimestamp", "generation"):
      metadata.pop(key, None)
    body = {
      "name": record.get("name") or name,
      "spec": {**(record.get("spec") or {}), "k8sResource": manifest},
    }
    if record.get("description"):
      body["description"] = record["description"]
    self.update(body=body, id=rid)
    return {"message": f"Successfully updated image for hd_cronjob "
                       f"'{name}'"}


@Resource("hd_job", scope="workspace", client="helpdesk")
class DuploHelpdeskJob(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes Jobs.

  Jobs are immutable: to change one, delete and recreate it.

  With ``--wait`` a create waits for the Job to actually run to
  completion, not just for the manifest to apply: the backend refreshes
  ``result.k8sResource`` from the cluster on every read, so the waiter
  gates on the Job's ``Complete`` condition and treats a ``Failed``
  condition (backoff limit exhausted, deadline exceeded) as terminal —
  matching the core platform's ``job create --wait`` semantics.
  """
  collection = "K8sJobs"
  request_constants = {"spec.mode": "Create"}
  immutable = True
  waiter = {
    "poll": 15,
    "timeout": 1800,
    "ready_path": "result.k8sResource.status.conditions[type=Complete].status",
    "ready_state": "True",
    "ready_failure_path":
        "result.k8sResource.status.conditions[type=Failed].status",
    "ready_failure_states": {
      "True": "Job failed and will not be retried further",
    },
    "failure_detail_path":
        "result.k8sResource.status.conditions[type=Failed].message",
  }


@Resource("hd_ingress", scope="workspace", client="helpdesk")
class DuploHelpdeskIngress(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes Ingresses."""
  collection = "K8sIngresses"
  request_constants = {
    "spec.mode": "Create",
    "spec.k8sResource.apiVersion": "networking.k8s.io/v1",
    "spec.k8sResource.kind": "Ingress",
  }


@Resource("hd_pvc", scope="workspace", client="helpdesk")
class DuploHelpdeskPvc(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes PersistentVolumeClaims."""
  collection = "K8sPersistentVolumeClaims"
  request_constants = {
    "spec.k8sResource.apiVersion": "v1",
    "spec.k8sResource.kind": "PersistentVolumeClaim",
  }


@Resource("resource_quota", scope="workspace", client="helpdesk")
class DuploHelpdeskResourceQuota(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes ResourceQuotas."""
  collection = "K8sResourceQuotas"
  request_constants = {
    "spec.k8sResource.apiVersion": "v1",
    "spec.k8sResource.kind": "ResourceQuota",
  }


@Resource("hd_storageclass", scope="workspace", client="helpdesk")
class DuploHelpdeskStorageClass(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes StorageClasses."""
  collection = "K8sStorageClasses"
  request_constants = {
    "spec.k8sResource.apiVersion": "storage.k8s.io/v1",
    "spec.k8sResource.kind": "StorageClass",
  }


@Resource("namespace", scope="workspace", client="helpdesk")
class DuploHelpdeskNamespace(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Kubernetes Namespaces.

  Namespaces are immutable: to change one, delete and recreate it.
  """
  collection = "Namespaces"
  immutable = True


@Resource("helm_release", scope="workspace", client="helpdesk")
class DuploHelmRelease(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Helm releases.

  A release's ``--wait`` readiness goes beyond the provisioning
  status: Flux must also report the release's ``Ready`` condition as
  ``True``, and a ``Stalled`` condition is a terminal failure.
  """
  collection = "K8sHelmReleases"
  request_constants = {"spec.k8sResource.kind": "HelmRelease"}
  waiter = {
    "poll": 15,
    "timeout": 1200,
    "ready_path": "result.k8sResource.status.conditions[type=Ready].status",
    "ready_state": "True",
    "ready_failure_path":
        "result.k8sResource.status.conditions[type=Stalled].status",
    "ready_failure_states": {
      "True": ("Helm release failed to reconcile and Flux is not "
               "retrying further"),
    },
    "failure_detail_path":
        "result.k8sResource.status.conditions[type=Ready].message",
  }


@Resource("helm_repository", scope="workspace", client="helpdesk")
class DuploHelmRepository(HelpdeskWorkspaceResource):
  """Manage AI HelpDesk Helm repositories."""
  collection = "K8sHelmRepositories"
  request_constants = {"spec.k8sResource.kind": "HelmRepository"}


@Resource("k8s_credentials", scope="workspace", client="helpdesk")
class DuploK8sCredentials(HelpdeskResource):
  """Fetch just-in-time Kubernetes credentials for a helpdesk cluster.

  Read-only: returns the API server endpoint, a short-lived bearer
  token, and the cluster certificate authority for any cluster the
  platform provisions (EKS, AKS, or registered K8S_ONLY clusters).
  """

  def _base(self) -> str:
    """Build the workspace-scoped Clusters endpoint."""
    return (f"user/data/workspaces/{quote_plus(self.workspace_id)}/"
            "environment/Clusters")

  @Command("ls")
  def list(self) -> list:
    """List the clusters in the workspace.

    Usage: CLI Usage
      ```sh
      duploctl k8s_credentials list
      ```

    Returns:
      resources: The workspace's clusters.
    """
    return self.client.get_items(self._base())

  @Command()
  def find(self,
           name: args.NAME = None,
           id: args.ID = None) -> dict:
    """Fetch JIT credentials for a cluster by name or id.

    Mints a short-lived bearer token per call.

    Usage: CLI Usage
      ```sh
      duploctl k8s_credentials find <cluster name>
      duploctl k8s_credentials find --id <cluster id>
      ```

    Args:
      name: The cluster name.
      id: The cluster id. Skips the name lookup when provided.

    Returns:
      credentials: The API server endpoint, bearer token, certificate
        authority data, and default namespace.

    Raises:
      DuploError: If neither name nor id is given.
      DuploNotFound: If no cluster matches.
    """
    cid = id or self._id_of(self._find_in_workspace(name, None))
    response = self.client.get(
        f"{self._base()}/{quote_plus(cid)}/jitAccess").json()
    creds = unwrap_data(response)
    if not creds or not isinstance(creds, dict):
      raise DuploError(
          f"The AI HelpDesk returned no credentials for cluster "
          f"'{name or cid}'")
    return creds

  @Command()
  def exec_credential(self,
                      name: args.NAME = None,
                      id: args.ID = None) -> dict:
    """Kubernetes exec credential for a helpdesk cluster.

    Returns the credential in the form kubectl's exec plugin reads.
    It is cached until it expires, so kubectl does not mint a new
    token on every command. The expiry comes from the helpdesk when
    it sends one, and is five minutes otherwise.

    Usage: CLI Usage
      ```sh
      duploctl k8s_credentials exec_credential <cluster name>
      duploctl k8s_credentials exec_credential --id <cluster id>
      ```

    Args:
      name: The cluster name.
      id: The cluster id. Skips the name lookup when provided.

    Returns:
      credentials: A client.authentication.k8s.io/v1beta1
        ExecCredential.

    Raises:
      DuploError: If neither name nor id is given.
      DuploNotFound: If no cluster matches.
    """
    key = self.duplo.load("cache").key_for(
        f"helpdesk,{self.workspace_id},cluster,{id or name},k8s-creds")
    creds = cached_credential(
        self.duplo, key,
        lambda: self._exec_credential(self.find(name=name, id=id)),
        lambda c: c.get("status", {}).get("expirationTimestamp"))
    _mask_in_ci([creds.get("status", {}).get("token")])
    return creds

  def _exec_credential(self, creds: dict) -> dict:
    """Reshape a helpdesk jitAccess response into an ExecCredential."""
    cluster = {"server": creds.get("apiServer"), "config": None}
    if (ca := creds.get("certificateAuthorityDataBase64")):
      cluster["certificate-authority-data"] = ca
    return {
      "kind": "ExecCredential",
      "apiVersion": "client.authentication.k8s.io/v1beta1",
      "spec": {"cluster": cluster, "interactive": False},
      "status": {
        "token": creds.get("token"),
        "expirationTimestamp": utc_expiry(creds.get("tokenExpiresAtUtc")),
      },
    }

  @Command()
  def update_kubeconfig(self,
                        name: args.NAME = None,
                        id: args.ID = None,
                        save: bool = True) -> dict:
    """Add a helpdesk cluster to the kubeconfig.

    Writes a cluster, a user and a context named
    ``<workspace>-<cluster>``, and makes the context current. The user
    runs ``duploctl k8s_credentials exec_credential``
    as a kubectl exec plugin, so kubectl refreshes the token itself
    and no token is written to the file. The command inherits the
    ``--host``, workspace, ``--admin`` and ``--interactive`` flags
    from this one. Honors the ``KUBECONFIG`` environment variable.

    Usage: CLI Usage
      ```sh
      duploctl k8s_credentials update_kubeconfig <cluster name> -W <workspace>
      ```

    Args:
      name: The cluster name.
      id: The cluster id. Skips the name lookup when provided.
      save: Write the file. This is a code only option.

    Returns:
      message: Where the kubeconfig was written, or the kubeconfig
        itself when save is False.

    Raises:
      DuploError: If neither name nor id is given.
      DuploNotFound: If no cluster matches.
    """
    cid = id or self._id_of(self._find_in_workspace(name, None))
    creds = self.find(id=cid)
    workspace = self.workspace.get("name") or self.workspace_id
    label = f"{workspace}-{creds.get('name') or name or cid}"
    path = os.environ.get(
        "KUBECONFIG", f"{Path.home()}/.kube/config").split(os.pathsep)[0]
    kubeconfig = self._read_kubeconfig(path)
    cluster = {"server": creds.get("apiServer")}
    if (ca := creds.get("certificateAuthorityDataBase64")):
      cluster["certificate-authority-data"] = ca
    else:
      cluster["insecure-skip-tls-verify"] = True
    context = {"cluster": label, "user": label}
    if (ns := creds.get("defaultNamespace")):
      context["namespace"] = ns
    cmd = without_token(self.duplo.build_command(
        "k8s_credentials", "exec_credential", "--id", cid))
    self._upsert(kubeconfig, "clusters", {"name": label, "cluster": cluster})
    self._upsert(kubeconfig, "users", {"name": label, "user": {"exec": {
      "apiVersion": "client.authentication.k8s.io/v1beta1",
      "installHint": INSTALL_HINT,
      "command": "duploctl",
      "args": cmd,
    }}})
    self._upsert(kubeconfig, "contexts", {"name": label, "context": context})
    kubeconfig["current-context"] = label
    if not save:
      return kubeconfig
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
      yaml.safe_dump(kubeconfig, f)
    return {"message": f"kubeconfig updated successfully to {path}"}

  @staticmethod
  def _read_kubeconfig(path: str) -> dict:
    """Load the kubeconfig, or an empty one when the file is missing."""
    config = None
    if os.path.exists(path):
      with open(path) as f:
        config = yaml.safe_load(f)
    config = config or {"apiVersion": "v1", "kind": "Config",
                        "preferences": {}}
    for section in ("clusters", "users", "contexts"):
      config[section] = config.get(section) or []
    return config

  @staticmethod
  def _upsert(kubeconfig: dict, section: str, item: dict) -> None:
    """Replace the same-named entry in a section, or append the item."""
    entries = kubeconfig[section]
    for i, entry in enumerate(entries):
      if entry.get("name") == item["name"]:
        entries[i] = item
        return
    entries.append(item)
