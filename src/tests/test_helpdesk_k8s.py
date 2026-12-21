import os
import pytest
import yaml
from duplocloud.errors import (
    DuploError, DuploExpiredCache, DuploFailedResource, DuploNotFound,
    DuploStillWaiting)
from duplo_resource.helpdesk import HelpdeskWorkspaceResource
from duplo_resource.helpdesk_k8s import (
    DuploHelpdeskConfigMap, DuploHelpdeskSecret, DuploHelpdeskCronJob,
    DuploHelpdeskJob, DuploHelpdeskIngress, DuploHelpdeskPvc,
    DuploHelpdeskResourceQuota, DuploHelpdeskStorageClass,
    DuploHelpdeskNamespace, DuploHelmRelease, DuploHelmRepository,
    DuploK8sCredentials)

_WID = "ws-1"
_RID = "cm-abc-123"
_NAME = "app-config"

# (class, CLI name, backend collection, immutable) — collections and
# request constants copied verbatim from the duploai terraform
# provider specs.
_K8S_RESOURCES = [
    (DuploHelpdeskConfigMap, "hd_configmap", "K8sConfigMaps", False),
    (DuploHelpdeskSecret, "hd_secret", "K8sSecrets", False),
    (DuploHelpdeskCronJob, "hd_cronjob", "K8sCronJobs", False),
    (DuploHelpdeskJob, "hd_job", "K8sJobs", True),
    (DuploHelpdeskIngress, "hd_ingress", "K8sIngresses", False),
    (DuploHelpdeskPvc, "hd_pvc", "K8sPersistentVolumeClaims", False),
    (DuploHelpdeskResourceQuota, "resource_quota",
     "K8sResourceQuotas", False),
    (DuploHelpdeskStorageClass, "hd_storageclass",
     "K8sStorageClasses", False),
    (DuploHelpdeskNamespace, "namespace", "Namespaces", True),
    (DuploHelmRelease, "helm_release", "K8sHelmReleases", False),
    (DuploHelmRepository, "helm_repository", "K8sHelmRepositories", False),
]


def _make_resource(mocker, cls=DuploHelpdeskConfigMap):
    """Create a K8s resource with a mocked duplo client and workspace."""
    mock_duplo = mocker.MagicMock()
    mock_duplo.wait = False
    mock_duplo.wait_timeout = None
    mock_duplo.host = "https://example.duplocloud.net"
    mock_duplo.timeout = 30
    resource = cls(mock_duplo)
    mocker.patch.object(type(resource), "workspace_id",
                        mocker.PropertyMock(return_value=_WID),
                        create=True)
    return resource


def _make_client(mocker, resource, get_responses=(), items_responses=None,
                 post_response=None, put_response=None):
    """Wire a mock client returning the supplied JSON payloads in order."""
    mock_client = mocker.MagicMock()
    get_mocks = [mocker.MagicMock() for _ in get_responses]
    for m, payload in zip(get_mocks, get_responses):
        m.json.return_value = payload
    mock_client.get.side_effect = get_mocks
    if items_responses is not None:
        mock_client.get_items.side_effect = items_responses
    if post_response is not None:
        mock_client.post.return_value.json.return_value = post_response
    if put_response is not None:
        mock_client.put.return_value.json.return_value = put_response
    mocker.patch.object(resource, "client", mock_client, create=True)
    return mock_client


_FULL = {"id": _RID, "name": _NAME, "status": "Complete"}
_DETAIL = {"success": True, "data": _FULL}


@pytest.mark.unit
class TestK8sResourceRegistration:
    @pytest.mark.parametrize("cls,kind,collection,immutable", _K8S_RESOURCES)
    def test_kind_collection_and_base(self, mocker, cls, kind, collection,
                                      immutable):
        """Each entity declares its CLI name, collection, and flags."""
        assert cls.kind == kind
        assert cls.scope == "workspace"
        assert cls._client_name == "helpdesk"
        assert cls.immutable is immutable
        assert cls.deprovision is True
        assert cls.waiter is not None
        resource = _make_resource(mocker, cls)
        assert resource._base() == (
            f"user/data/workspaces/{_WID}/environment/{collection}")

    def test_request_constants_match_specs(self):
        """Spot-check the provider spec constants survived transcription."""
        assert DuploHelpdeskConfigMap.request_constants == {
            "spec.k8sResource.apiVersion": "v1",
            "spec.k8sResource.kind": "ConfigMap"}
        assert DuploHelpdeskJob.request_constants == {"spec.mode": "Create"}
        assert DuploHelpdeskIngress.request_constants[
            "spec.k8sResource.apiVersion"] == "networking.k8s.io/v1"
        assert DuploHelpdeskStorageClass.request_constants[
            "spec.k8sResource.apiVersion"] == "storage.k8s.io/v1"
        assert DuploHelmRelease.request_constants == {
            "spec.k8sResource.kind": "HelmRelease"}
        assert DuploHelpdeskNamespace.request_constants == {}


@pytest.mark.unit
class TestK8sCrud:
    def test_create_injects_constants(self, mocker):
        resource = _make_resource(mocker)
        client = _make_client(mocker, resource, post_response=_DETAIL)
        body = {"name": _NAME, "spec": {"environmentId": "env-1"}}
        resource.create(body)
        _, payload = client.post.call_args[0]
        assert payload["spec"]["k8sResource"]["apiVersion"] == "v1"
        assert payload["spec"]["k8sResource"]["kind"] == "ConfigMap"
        assert payload["spec"]["environmentId"] == "env-1"
        # the caller's body is never mutated
        assert "k8sResource" not in body["spec"]

    def test_create_constants_never_clobber(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskCronJob)
        client = _make_client(mocker, resource, post_response=_DETAIL)
        resource.create({"name": _NAME, "spec": {"mode": "Adopt"}})
        _, payload = client.post.call_args[0]
        assert payload["spec"]["mode"] == "Adopt"

    def test_update_injects_id_and_constants(self, mocker):
        resource = _make_resource(mocker)
        client = _make_client(mocker, resource,
                              items_responses=[[_FULL]],
                              put_response=_DETAIL)
        body = {"name": _NAME}
        resource.update(body=body)
        path, payload = client.put.call_args[0]
        assert path.endswith(f"/K8sConfigMaps/{_RID}")
        assert payload["id"] == _RID
        assert payload["spec"]["k8sResource"]["kind"] == "ConfigMap"
        assert "id" not in body

    @pytest.mark.parametrize("cls", [DuploHelpdeskJob,
                                     DuploHelpdeskNamespace])
    def test_immutable_update_rejected(self, mocker, cls):
        resource = _make_resource(mocker, cls)
        client = _make_client(mocker, resource)
        with pytest.raises(DuploError, match="immutable"):
            resource.update(body={"name": _NAME})
        client.put.assert_not_called()

    def test_immutable_apply_over_existing_rejected(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskNamespace)
        client = _make_client(mocker, resource, items_responses=[[_FULL]])
        with pytest.raises(DuploError, match="immutable"):
            resource.apply({"name": _NAME})
        client.post.assert_not_called()

    def test_immutable_apply_creates_when_missing(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskNamespace)
        client = _make_client(mocker, resource, items_responses=[[]],
                              post_response=_DETAIL)
        result = resource.apply({"name": _NAME})
        assert result["id"] == _RID
        client.post.assert_called_once()

    def test_find_by_name_and_id(self, mocker):
        resource = _make_resource(mocker)
        client = _make_client(mocker, resource, items_responses=[[_FULL]])
        assert resource.find(name=_NAME.upper())["id"] == _RID
        assert "filters[name]=" in client.get_items.call_args[0][0]

    def test_create_waits_when_global_wait_set(self, mocker):
        resource = _make_resource(mocker)
        resource.duplo.wait = True
        fresh = {"success": True,
                 "data": {"id": _RID, "name": _NAME, "status": "Complete"}}
        client = _make_client(mocker, resource, get_responses=[fresh],
                              post_response={"success": True,
                                             "data": {"id": _RID,
                                                      "status": "New"}})
        waited = mocker.patch.object(resource, "_wait_for_ready")
        result = resource.create({"name": _NAME})
        waited.assert_called_once_with(_RID)
        # the stale create response is replaced by a post-wait re-read
        assert result["status"] == "Complete"
        assert client.get.call_args[0][0].endswith(f"/{_RID}")


@pytest.mark.unit
class TestK8sDelete:
    def _responses(self, statuses):
        return [{"success": True,
                 "data": {"id": _RID, "status": s}} for s in statuses]

    def test_delete_deprovisions_then_deletes(self, mocker):
        resource = _make_resource(mocker)
        resource.waiter = {"poll": 0.01, "timeout": 1}
        client = _make_client(
            mocker, resource,
            get_responses=self._responses(["DeProvisioning",
                                           "DeProvisioned"]),
            items_responses=[[_FULL]])
        result = resource.delete(name=_NAME)
        client.post.assert_called_once()
        assert client.post.call_args[0][0].endswith(
            f"/K8sConfigMaps/{_RID}/deprovision")
        client.delete.assert_called_once()
        assert client.delete.call_args[0][0].endswith(
            f"/K8sConfigMaps/{_RID}")
        assert _NAME in result["message"]

    def test_delete_tolerates_deprovision_404(self, mocker):
        """A record with no cloud infra left 404s the deprovision —
        the delete still proceeds."""
        resource = _make_resource(mocker)
        resource.waiter = {"poll": 0.01, "timeout": 1}
        client = _make_client(
            mocker, resource,
            get_responses=self._responses(["DeProvisioned"]),
            items_responses=[[_FULL]])
        client.post.side_effect = DuploNotFound(_RID, "hd_configmap")
        resource.delete(name=_NAME)
        client.delete.assert_called_once()

    def test_deprovision_wait_aborts_on_failure(self, mocker):
        resource = _make_resource(mocker)
        resource.waiter = {"poll": 0.01, "timeout": 1}
        responses = [{"success": True,
                      "data": {"id": _RID, "status": "DeprovisionFailed",
                               "blockedReason": "volume in use"}}]
        client = _make_client(mocker, resource, get_responses=responses,
                              items_responses=[[_FULL]])
        with pytest.raises(DuploFailedResource, match="volume in use"):
            resource.delete(name=_NAME)
        client.delete.assert_not_called()

    def test_deprovision_wait_treats_gone_as_done(self, mocker):
        resource = _make_resource(mocker)
        resource.waiter = {"poll": 0.01, "timeout": 1}
        client = _make_client(mocker, resource, items_responses=[[_FULL]])
        client.get.side_effect = DuploNotFound(_RID, "hd_configmap")
        client.delete.side_effect = DuploNotFound(_RID, "hd_configmap")
        result = resource.delete(name=_NAME)
        assert "deleted" in result["message"]

    def test_delete_with_wait_confirms_gone(self, mocker):
        """With --wait, delete polls after the DELETE until 404."""
        resource = _make_resource(mocker)
        resource.duplo.wait = True
        resource.waiter = {"poll": 0.01, "timeout": 1}
        client = _make_client(mocker, resource, items_responses=[[_FULL]])
        deprovisioned = mocker.MagicMock()
        deprovisioned.json.return_value = self._responses(
            ["DeProvisioned"])[0]
        # deprovision-wait sees DeProvisioned, gone-wait sees 404
        client.get.side_effect = [deprovisioned,
                                  DuploNotFound(_RID, "hd_configmap")]
        resource.delete(name=_NAME)
        client.delete.assert_called_once()
        assert client.get.call_count == 2


@pytest.mark.unit
class TestK8sDeleteProtection:
    _PROTECTED = DuploError(
        '{"success":false,"message":"Invalid state","errors":"Cannot '
        "deprovision Namespace 'ns': delete protection is enabled. Set "
        "metadata 'delete_protection' to 'false' or remove it before "
        "deprovisioning.\"}", 400)

    def test_protected_deprovision_suggests_force(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskNamespace)
        client = _make_client(mocker, resource, items_responses=[[_FULL]])
        client.post.side_effect = self._PROTECTED
        with pytest.raises(DuploError, match="pass --force"):
            resource.delete(name=_NAME)
        client.delete.assert_not_called()

    def test_force_clears_protection_before_deprovision(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskNamespace)
        resource.waiter = {"poll": 0.01, "timeout": 1}
        client = _make_client(
            mocker, resource,
            get_responses=[{"success": True,
                            "data": {"id": _RID,
                                     "status": "DeProvisioned"}}],
            items_responses=[[_FULL]])
        resource.delete(name=_NAME, force=True)
        posts = client.post.call_args_list
        assert posts[0][0][0].endswith(f"/Namespaces/{_RID}/metadata")
        assert posts[0][0][1] == {"Key": "delete_protection",
                                  "Value": "false"}
        assert posts[1][0][0].endswith(f"/Namespaces/{_RID}/deprovision")
        client.delete.assert_called_once()


@pytest.mark.unit
class TestHelmReleaseWaiter:
    def _release(self, mocker, records):
        resource = _make_resource(mocker, DuploHelmRelease)
        resource.waiter = {**DuploHelmRelease.waiter,
                           "poll": 0.01, "timeout": 1}
        responses = [{"success": True, "data": r} for r in records]
        _make_client(mocker, resource, get_responses=responses)
        return resource

    def _record(self, ready=None, stalled=None, message=None):
        conditions = []
        if ready is not None:
            c = {"type": "Ready", "status": ready}
            if message:
                c["message"] = message
            conditions.append(c)
        if stalled is not None:
            conditions.append({"type": "Stalled", "status": stalled})
        return {"id": "hr-1", "status": "Complete",
                "result": {"k8sResource": {"status":
                                           {"conditions": conditions}}}}

    def test_ready_condition_gates_success(self, mocker):
        resource = self._release(mocker, [
            self._record(ready="False"),
            self._record(ready="True"),
        ])
        resource._wait_for_ready("hr-1")
        assert resource.client.get.call_count == 2

    def test_stalled_condition_is_terminal(self, mocker):
        resource = self._release(mocker, [
            self._record(ready="False", stalled="True",
                         message="chart not found"),
        ])
        with pytest.raises(DuploFailedResource,
                           match="not retrying further: chart not found"):
            resource._wait_for_ready("hr-1")

    def test_condition_selector_parsing(self, mocker):
        resource = _make_resource(mocker, DuploHelmRelease)
        record = self._record(ready="True")
        path = "result.k8sResource.status.conditions[type=Ready].status"
        assert resource._extract_path(record, path) == "True"
        assert resource._extract_path(
            record, "result.k8sResource.status.conditions[type=Nope].status"
        ) is None


@pytest.mark.unit
class TestCronJobUpdateImage:
    def _detail(self, image="old:1"):
        pod_spec = {"containers": [{"name": "main", "image": image}]}
        manifest = {"apiVersion": "batch/v1", "kind": "CronJob",
                    "metadata": {"name": "nightly",
                                 "managedFields": [{"manager": "x"}],
                                 "resourceVersion": "123", "uid": "u-1",
                                 "creationTimestamp": "2026-01-01",
                                 "generation": 2,
                                 "labels": {"keep": "me"}},
                    "spec": {"schedule": "@daily", "jobTemplate":
                             {"spec": {"template": {"spec": pod_spec}}}},
                    "status": {"lastScheduleTime": "2026-01-02"}}
        return {"id": "cj-1", "name": "nightly", "status": "Complete",
                "description": "nightly build",
                "spec": {"mode": "Create", "namespaceName": "ns-1"},
                "result": {"k8sResource": manifest}}

    def test_patches_manifest_from_result_and_puts(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskCronJob)
        detail = self._detail()
        client = _make_client(
            mocker, resource,
            get_responses=[{"success": True, "data": detail}],
            items_responses=[[{"id": "cj-1", "name": "nightly"}]],
            put_response={"success": True, "data": detail})
        result = resource.update_image("nightly", "new:2")
        path, body = client.put.call_args[0]
        assert path.endswith("/K8sCronJobs/cj-1")
        manifest = body["spec"]["k8sResource"]
        containers = (manifest["spec"]["jobTemplate"]["spec"]["template"]
                      ["spec"]["containers"])
        assert containers[0]["image"] == "new:2"
        # spec fields from the stored record survive; server-managed
        # metadata and status are stripped, user labels survive
        assert body["spec"]["namespaceName"] == "ns-1"
        assert body["description"] == "nightly build"
        assert "status" not in manifest
        for key in ("managedFields", "resourceVersion", "uid",
                    "creationTimestamp", "generation"):
            assert key not in manifest["metadata"]
        assert manifest["metadata"]["labels"] == {"keep": "me"}
        assert body["id"] == "cj-1"
        assert "Successfully updated image" in result["message"]

    def test_id_skips_name_lookup(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskCronJob)
        detail = self._detail()
        client = _make_client(
            mocker, resource,
            get_responses=[{"success": True, "data": detail}],
            put_response={"success": True, "data": detail})
        resource.update_image("nightly", "new:2", id="cj-1")
        client.get_items.assert_not_called()
        path, body = client.put.call_args[0]
        assert path.endswith("/K8sCronJobs/cj-1")
        assert body["id"] == "cj-1"

    def test_requires_image(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskCronJob)
        with pytest.raises(DuploError, match="image is required"):
            resource.update_image("nightly", "  ")

    def test_record_without_containers_errors(self, mocker):
        resource = _make_resource(mocker, DuploHelpdeskCronJob)
        detail = {"id": "cj-1", "name": "nightly",
                  "result": {"k8sResource": {"spec": {}}}}
        client = _make_client(
            mocker, resource,
            get_responses=[{"success": True, "data": detail}],
            items_responses=[[{"id": "cj-1", "name": "nightly"}]])
        with pytest.raises(DuploError, match="no container to update"):
            resource.update_image("nightly", "new:2")
        client.put.assert_not_called()


@pytest.mark.unit
class TestJobCompletionWaiter:
    def _job(self, mocker, records):
        resource = _make_resource(mocker, DuploHelpdeskJob)
        resource.waiter = {**DuploHelpdeskJob.waiter,
                           "poll": 0.01, "timeout": 1}
        responses = [{"success": True, "data": r} for r in records]
        _make_client(mocker, resource, get_responses=responses)
        return resource

    def _record(self, complete=None, failed=None, message=None):
        conditions = []
        if complete is not None:
            conditions.append({"type": "Complete", "status": complete})
        if failed is not None:
            c = {"type": "Failed", "status": failed}
            if message:
                c["message"] = message
            conditions.append(c)
        return {"id": "job-1", "status": "Complete",
                "result": {"k8sResource": {"status":
                                           {"conditions": conditions}}}}

    def test_complete_condition_gates_success(self, mocker):
        # A provisioned Job that is still running has no Complete
        # condition yet; the waiter must keep polling until it appears.
        resource = self._job(mocker, [
            self._record(),
            self._record(complete="True"),
        ])
        resource._wait_for_ready("job-1")
        assert resource.client.get.call_count == 2

    def test_failed_condition_is_terminal(self, mocker):
        resource = self._job(mocker, [
            self._record(failed="True",
                         message="BackoffLimitExceeded"),
        ])
        with pytest.raises(DuploFailedResource,
                           match="not be retried further: "
                               "BackoffLimitExceeded"):
            resource._wait_for_ready("job-1")


@pytest.mark.unit
class TestK8sCredentials:
    def test_find_by_id_hits_jit_access(self, mocker):
        resource = _make_resource(mocker, DuploK8sCredentials)
        creds = {"success": True,
                 "data": {"apiServer": "https://eks.example",
                          "token": "k8s-jit-token",
                          "certificateAuthorityDataBase64": "Y2E=",
                          "defaultNamespace": "duplo-ai"}}
        client = _make_client(mocker, resource, get_responses=[creds])
        result = resource.find(id="cluster-1")
        assert result["token"] == "k8s-jit-token"
        assert client.get.call_args[0][0].endswith(
            "/environment/Clusters/cluster-1/jitAccess")

    def test_find_by_name_resolves_cluster_first(self, mocker):
        resource = _make_resource(mocker, DuploK8sCredentials)
        creds = {"success": True, "data": {"apiServer": "x", "token": "t"}}
        client = _make_client(
            mocker, resource,
            get_responses=[creds],
            items_responses=[[{"id": "cluster-1", "name": "prod-eks"}]])
        result = resource.find(name="PROD-EKS")
        assert result["token"] == "t"
        assert client.get.call_args[0][0].endswith(
            "/Clusters/cluster-1/jitAccess")

    def test_no_mutating_commands(self):
        from duplocloud.commander import commands_for
        cmds = commands_for("k8s_credentials")
        for verb in ("create", "update", "delete", "apply"):
            assert verb not in cmds


_CLUSTER_CREDS = {"apiServer": "https://eks.example",
                  "token": "k8s-jit-token",
                  "certificateAuthorityDataBase64": "Y2E=",
                  "defaultNamespace": "duplo-ai",
                  "name": "prod-eks"}


def _jit_resource(mocker, creds=_CLUSTER_CREDS):
    """A k8s_credentials resource with a cold cache and a stubbed find."""
    resource = _make_resource(mocker, DuploK8sCredentials)
    resource.duplo.nocache = False
    cache = resource.duplo.load.return_value
    cache.key_for.side_effect = lambda name: name
    cache.get.side_effect = DuploExpiredCache("k")
    mocker.patch.object(resource, "find", return_value=dict(creds))
    return resource, cache


@pytest.mark.unit
class TestK8sExecCredential:
    def test_exec_credential_shape(self, mocker):
        resource, _ = _jit_resource(
            mocker, {**_CLUSTER_CREDS,
                     "tokenExpiresAtUtc": "2026-12-02T10:00:00Z"})
        assert resource.exec_credential(id="cluster-1") == {
            "kind": "ExecCredential",
            "apiVersion": "client.authentication.k8s.io/v1beta1",
            "spec": {"cluster": {"server": "https://eks.example",
                                 "config": None,
                                 "certificate-authority-data": "Y2E="},
                     "interactive": False},
            "status": {"token": "k8s-jit-token",
                       "expirationTimestamp": "2026-12-02T10:00:00+00:00"}}

    def test_exec_credential_without_ca_omits_it(self, mocker):
        creds = {k: v for k, v in _CLUSTER_CREDS.items()
                 if k != "certificateAuthorityDataBase64"}
        resource, _ = _jit_resource(mocker, creds)
        cluster = resource.exec_credential(id="cluster-1")["spec"]["cluster"]
        assert "certificate-authority-data" not in cluster

    def test_exec_credential_uses_backend_expiry(self, mocker):
        resource, _ = _jit_resource(
            mocker, {**_CLUSTER_CREDS,
                     "tokenExpiresAtUtc": "2026-12-02T10:00:00.1234567Z"})
        status = resource.exec_credential(id="cluster-1")["status"]
        assert status["expirationTimestamp"] == "2026-12-02T10:00:00+00:00"

    def test_exec_credential_defaults_expiry(self, mocker):
        resource, _ = _jit_resource(mocker)
        status = resource.exec_credential(id="cluster-1")["status"]
        assert status["expirationTimestamp"].endswith("+00:00")

    def test_exec_credential_cache_key_per_cluster(self, mocker):
        resource, cache = _jit_resource(mocker)
        resource.exec_credential(id="cluster-1")
        resource.exec_credential(id="cluster-2")
        keys = [c.args[0] for c in cache.set.call_args_list]
        assert len(keys) == 2 and keys[0] != keys[1]
        assert all(_WID in k for k in keys)

    def test_exec_credential_serves_fresh_cache(self, mocker):
        resource, cache = _jit_resource(mocker)
        cached = {"status": {"expirationTimestamp":
                             "2999-01-01T00:00:00+00:00"}}
        cache.get.side_effect = None
        cache.get.return_value = cached
        assert resource.exec_credential(id="cluster-1") is cached
        resource.find.assert_not_called()


def _kube_resource(mocker, monkeypatch, tmp_path, creds=_CLUSTER_CREDS,
                   workspace="ai-dev"):
    """A k8s_credentials resource writing to a temporary kubeconfig."""
    path = tmp_path / "config"
    monkeypatch.setenv("KUBECONFIG", str(path))
    resource = _make_resource(mocker, DuploK8sCredentials)
    mocker.patch.object(type(resource), "workspace",
                        mocker.PropertyMock(return_value={
                            "id": _WID, "name": workspace}),
                        create=True)
    resource.duplo.build_command.side_effect = (
        lambda *a: list(a) + ["--host", "https://hd.example",
                              "--workspace-id", _WID])
    mocker.patch.object(resource, "find", return_value=dict(creds))
    return resource, path


@pytest.mark.unit
class TestK8sUpdateKubeconfig:
    def test_update_kubeconfig_writes_exec_entry(self, mocker, monkeypatch,
                                                 tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        resource.update_kubeconfig(id="cluster-1")
        text = path.read_text()
        config = yaml.safe_load(text)
        user = config["users"][0]
        assert user["name"] == "ai-dev-prod-eks"
        assert user["user"]["exec"]["command"] == "duploctl"
        assert user["user"]["exec"]["args"][:4] == [
            "k8s_credentials", "exec_credential", "--id", "cluster-1"]
        assert config["clusters"][0]["cluster"] == {
            "server": "https://eks.example",
            "certificate-authority-data": "Y2E="}
        assert config["contexts"][0]["context"] == {
            "cluster": "ai-dev-prod-eks", "user": "ai-dev-prod-eks",
            "namespace": "duplo-ai"}
        assert config["current-context"] == "ai-dev-prod-eks"
        assert "k8s-jit-token" not in text

    def test_update_kubeconfig_omits_portal_token(self, mocker, monkeypatch,
                                                  tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        resource.duplo.build_command.side_effect = (
            lambda *a: list(a) + ["--host", "https://hd.example",
                                  "--token", "portal-secret"])
        resource.update_kubeconfig(id="cluster-1")
        text = path.read_text()
        assert "portal-secret" not in text
        assert "--token" not in text

    def test_update_kubeconfig_writes_first_kubeconfig_entry(
            self, mocker, monkeypatch, tmp_path):
        resource, _ = _kube_resource(mocker, monkeypatch, tmp_path)
        first, second = tmp_path / "a.yaml", tmp_path / "b.yaml"
        monkeypatch.setenv("KUBECONFIG", os.pathsep.join(
            [str(first), str(second)]))
        resource.update_kubeconfig(id="cluster-1")
        assert yaml.safe_load(first.read_text())[
            "current-context"] == "ai-dev-prod-eks"
        assert not second.exists()

    def test_update_kubeconfig_resolves_name_to_id(self, mocker, monkeypatch,
                                                   tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        mocker.patch.object(resource, "_find_in_workspace",
                            return_value={"id": "cluster-9",
                                          "name": "prod-eks"})
        resource.update_kubeconfig(name="prod-eks")
        args = yaml.safe_load(path.read_text())["users"][0]["user"][
            "exec"]["args"]
        assert args[2:4] == ["--id", "cluster-9"]

    def test_update_kubeconfig_rerun_updates_in_place(self, mocker,
                                                      monkeypatch, tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        resource.update_kubeconfig(id="cluster-1")
        resource.update_kubeconfig(id="cluster-1")
        config = yaml.safe_load(path.read_text())
        assert [len(config[s]) for s in ("clusters", "users", "contexts")] \
            == [1, 1, 1]

    def test_update_kubeconfig_keeps_same_cluster_name_per_workspace(
            self, mocker, monkeypatch, tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        resource.update_kubeconfig(id="cluster-1")
        other, _ = _kube_resource(mocker, monkeypatch, tmp_path,
                                  workspace="ai-prod")
        other.update_kubeconfig(id="cluster-2")
        config = yaml.safe_load(path.read_text())
        for section in ("clusters", "users", "contexts"):
            assert [e["name"] for e in config[section]] == [
                "ai-dev-prod-eks", "ai-prod-prod-eks"]

    def test_update_kubeconfig_without_ca_skips_verify(self, mocker,
                                                       monkeypatch, tmp_path):
        creds = {k: v for k, v in _CLUSTER_CREDS.items()
                 if k != "certificateAuthorityDataBase64"}
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path, creds)
        resource.update_kubeconfig(id="cluster-1")
        cluster = yaml.safe_load(path.read_text())["clusters"][0]["cluster"]
        assert cluster == {"server": "https://eks.example",
                           "insecure-skip-tls-verify": True}

    def test_update_kubeconfig_keeps_existing_entries(self, mocker,
                                                      monkeypatch, tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        path.write_text(yaml.safe_dump({
            "apiVersion": "v1", "kind": "Config", "preferences": {},
            "clusters": [{"name": "other", "cluster": {"server": "s"}}],
            "users": [{"name": "other", "user": {}}],
            "contexts": [{"name": "other", "context": {}}]}))
        resource.update_kubeconfig(id="cluster-1")
        config = yaml.safe_load(path.read_text())
        assert [c["name"] for c in config["contexts"]] == [
            "other", "ai-dev-prod-eks"]

    def test_update_kubeconfig_no_save_returns_config(self, mocker,
                                                      monkeypatch, tmp_path):
        resource, path = _kube_resource(mocker, monkeypatch, tmp_path)
        config = resource.update_kubeconfig(id="cluster-1", save=False)
        assert config["current-context"] == "ai-dev-prod-eks"
        assert not path.exists()
