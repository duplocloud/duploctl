import pytest
from duplocloud.errors import DuploError, DuploNotFound
from duplo_resource.workspace import DuploWorkspace


_WORKSPACE_ID = "6a0db3da984d2b398701bca7"
_WORKSPACE_NAME = "platform"
_AGENT_ID = "agent-abc-123"


def _make_workspace(mocker):
    """Create a DuploWorkspace instance with a mocked duplo client."""
    mock_duplo = mocker.MagicMock()
    mock_duplo.wait = False
    mock_duplo.host = "https://example.duplocloud.net"
    mock_duplo.timeout = 30
    return DuploWorkspace(mock_duplo)


def _make_client(mocker, wksp, get_responses, items_responses=None):
    """Wire a mock client returning the supplied GET JSON payloads in order.

    List routes go through ``get_items`` (which paginates internally), so
    those are wired as ready-made item lists via ``items_responses``.
    """
    mock_client = mocker.MagicMock()
    get_mocks = [mocker.MagicMock() for _ in get_responses]
    for m, payload in zip(get_mocks, get_responses):
        m.json.return_value = payload
    mock_client.get.side_effect = get_mocks
    if items_responses is not None:
        mock_client.get_items.side_effect = items_responses
    mocker.patch.object(wksp, "client", mock_client)
    return mock_client


_LIST_RESPONSE = {
    "success": True,
    "data": {
        "items": [
            {"id": _WORKSPACE_ID, "name": _WORKSPACE_NAME},
            {"id": "other-id", "name": "other"},
        ],
    },
}

_DETAIL_RESPONSE = {
    "success": True,
    "data": {"id": _WORKSPACE_ID, "name": _WORKSPACE_NAME},
}


@pytest.mark.unit
def test_list_uses_paged_items(mocker):
    wksp = _make_workspace(mocker)
    items = _LIST_RESPONSE["data"]["items"]
    client = _make_client(mocker, wksp, get_responses=[],
                          items_responses=[items])

    result = wksp.list()

    assert result == items
    assert "workspaces" in client.get_items.call_args[0][0]


@pytest.mark.unit
def test_find_by_name_case_insensitive(mocker):
    wksp = _make_workspace(mocker)
    items = _LIST_RESPONSE["data"]["items"]
    client = _make_client(mocker, wksp, get_responses=[],
                          items_responses=[items])

    result = wksp.find(name="PLATFORM")

    assert result["id"] == _WORKSPACE_ID
    # name lookup uses the filtered list endpoint
    assert "filters[name]=PLATFORM" in client.get_items.call_args[0][0]


@pytest.mark.unit
def test_find_by_id_hits_endpoint_directly(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.find(id=_WORKSPACE_ID)

    assert result["id"] == _WORKSPACE_ID
    assert client.get.call_args[0][0].endswith(f"/workspaces/{_WORKSPACE_ID}")


@pytest.mark.unit
def test_find_requires_name_or_id(mocker):
    wksp = _make_workspace(mocker)
    _make_client(mocker, wksp, get_responses=[])

    with pytest.raises(DuploError, match="workspace is required"):
        wksp.find()


@pytest.mark.unit
def test_find_by_name_not_found(mocker):
    wksp = _make_workspace(mocker)
    _make_client(mocker, wksp, get_responses=[], items_responses=[[]])

    with pytest.raises(DuploNotFound):
        wksp.find(name="nope")


@pytest.mark.unit
def test_delete(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.delete(id=_WORKSPACE_ID)

    client.delete.assert_called_once()
    assert client.delete.call_args[0][0].endswith(
        f"/workspaces/{_WORKSPACE_ID}")
    assert "deleted" in result["message"]


_PROTECTED = DuploError(
    '{"success":false,"message":"Cannot delete entity","errors":"Cannot '
    "delete Workspace 'platform': delete protection is enabled. Set "
    "metadata 'delete_protection' to 'false' before deleting.\"}", 400)


@pytest.mark.unit
def test_delete_protected_suggests_force(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])
    client.delete.side_effect = _PROTECTED

    with pytest.raises(DuploError, match="pass --force") as exc:
        wksp.delete(id=_WORKSPACE_ID)

    assert exc.value.code == 400
    client.post.assert_not_called()


@pytest.mark.unit
def test_delete_force_clears_protection_first(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    wksp.delete(id=_WORKSPACE_ID, force=True)

    calls = [c[0] for c in client.method_calls if c[0] in ("post", "delete")]
    assert calls == ["post", "delete"]
    url, body = client.post.call_args[0]
    assert url.endswith(f"/workspaces/{_WORKSPACE_ID}/metadata")
    assert body == {"Key": "delete_protection", "Value": "false"}


@pytest.mark.unit
def test_add_agent(mocker):
    wksp = _make_workspace(mocker)
    agent_svc = wksp.duplo.load("agent")  # same mock used internally
    agent_svc.find.return_value = {"id": _AGENT_ID, "name": "cicd"}
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.add_agent(id=_WORKSPACE_ID, agent_name="cicd")

    client.post.assert_called_once()
    assert client.post.call_args[0][0].endswith(
        f"/workspaces/{_WORKSPACE_ID}/agents/{_AGENT_ID}")
    assert "added" in result["message"]


@pytest.mark.unit
def test_remove_agent(mocker):
    wksp = _make_workspace(mocker)
    agent_svc = wksp.duplo.load("agent")
    agent_svc.find.return_value = {"id": _AGENT_ID, "name": "cicd"}
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.remove_agent(id=_WORKSPACE_ID, agent_id=_AGENT_ID)

    client.delete.assert_called_once()
    assert client.delete.call_args[0][0].endswith(
        f"/workspaces/{_WORKSPACE_ID}/agents/{_AGENT_ID}")
    assert "removed" in result["message"]


@pytest.mark.unit
def test_create(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[])
    client.post.return_value.json.return_value = _DETAIL_RESPONSE

    result = wksp.create(body={"name": _WORKSPACE_NAME})

    client.post.assert_called_once()
    assert client.post.call_args[0][0].endswith("/workspaces")
    assert client.post.call_args[0][1] == {"name": _WORKSPACE_NAME}
    assert result["id"] == _WORKSPACE_ID


@pytest.mark.unit
def test_update_resolves_id_from_body_name(mocker):
    wksp = _make_workspace(mocker)
    items = _LIST_RESPONSE["data"]["items"]
    client = _make_client(mocker, wksp, get_responses=[],
                          items_responses=[items])
    client.put.return_value.json.return_value = _DETAIL_RESPONSE

    body = {"name": _WORKSPACE_NAME, "description": "x"}
    result = wksp.update(body=body)

    client.put.assert_called_once()
    url, sent = client.put.call_args[0]
    assert url.endswith(f"/workspaces/{_WORKSPACE_ID}")
    # The body must carry the record id or the backend's uniqueness
    # check collides with the record itself (verified live)
    assert sent == {**body, "id": _WORKSPACE_ID}
    # the caller's body is not mutated
    assert "id" not in body
    assert result["id"] == _WORKSPACE_ID


@pytest.mark.unit
def test_update_requires_body(mocker):
    wksp = _make_workspace(mocker)
    _make_client(mocker, wksp, get_responses=[])

    with pytest.raises(DuploError, match="body"):
        wksp.update(name=_WORKSPACE_NAME)


@pytest.mark.unit
def test_apply_updates_when_found(mocker):
    wksp = _make_workspace(mocker)
    items = _LIST_RESPONSE["data"]["items"]
    client = _make_client(mocker, wksp, get_responses=[],
                          items_responses=[items, items])
    client.put.return_value.json.return_value = _DETAIL_RESPONSE

    result = wksp.apply(body={"name": _WORKSPACE_NAME})

    client.put.assert_called_once()
    client.post.assert_not_called()
    assert result["id"] == _WORKSPACE_ID


@pytest.mark.unit
def test_apply_creates_when_not_found(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[],
                          items_responses=[[]])
    client.post.return_value.json.return_value = _DETAIL_RESPONSE

    result = wksp.apply(body={"name": "brand-new"})

    client.post.assert_called_once()
    client.put.assert_not_called()
    assert result["id"] == _WORKSPACE_ID


@pytest.mark.unit
def test_apply_requires_body(mocker):
    # Omitting -f yields body=None; apply() should raise a clear DuploError
    # instead of an AttributeError from body.get(...).
    wksp = _make_workspace(mocker)
    _make_client(mocker, wksp, get_responses=[])

    with pytest.raises(DuploError, match="body"):
        wksp.apply(body=None)


def _make_persona_svc(mocker, wksp):
    """Wire the persona resource the workspace loads for name lookups."""
    persona_svc = mocker.MagicMock()
    persona_svc.find.return_value = {"id": "persona-1", "name": "sre"}
    persona_svc._id_of.return_value = "persona-1"
    wksp.duplo.load.return_value = persona_svc
    return persona_svc


@pytest.mark.unit
def test_add_persona(mocker):
    wksp = _make_workspace(mocker)
    persona_svc = _make_persona_svc(mocker, wksp)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.add_persona(id=_WORKSPACE_ID, persona_name="sre")

    persona_svc.find.assert_called_once_with(name="sre", id=None)
    client.post.assert_called_once_with(
        f"admin/data/workspaces/{_WORKSPACE_ID}/personas/persona-1")
    assert result["message"] == (
        f"persona 'sre' added to workspace '{_WORKSPACE_ID}'")


@pytest.mark.unit
def test_remove_persona(mocker):
    wksp = _make_workspace(mocker)
    _make_persona_svc(mocker, wksp)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.remove_persona(id=_WORKSPACE_ID, persona_id="persona-1")

    client.delete.assert_called_once_with(
        f"admin/data/workspaces/{_WORKSPACE_ID}/personas/persona-1")
    assert result["message"] == (
        f"persona 'persona-1' removed from workspace '{_WORKSPACE_ID}'")


@pytest.mark.unit
def test_list_available_returns_bare_list(mocker):
    wksp = _make_workspace(mocker)
    items = [{"id": _WORKSPACE_ID, "name": _WORKSPACE_NAME}]
    client = _make_client(mocker, wksp, get_responses=[
        {"success": True, "data": items}])

    assert wksp.list_available() == items
    client.get.assert_called_once_with("admin/data/workspaces/available")


@pytest.mark.unit
def test_get_secrets(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[
        _DETAIL_RESPONSE,
        {"success": True, "data": {"API_KEY": "********cdef"}}])

    assert wksp.get_secrets(id=_WORKSPACE_ID) == {"API_KEY": "********cdef"}
    assert client.get.call_args[0][0] == (
        f"admin/data/workspaces/{_WORKSPACE_ID}/secrets")


@pytest.mark.unit
def test_get_secrets_empty(mocker):
    wksp = _make_workspace(mocker)
    _make_client(mocker, wksp, get_responses=[
        _DETAIL_RESPONSE, {"success": True, "data": {}}])

    assert wksp.get_secrets(id=_WORKSPACE_ID) == {}


@pytest.mark.unit
def test_set_secrets(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])
    client.post.return_value.json.return_value = {
        "success": True, "data": {"API_KEY": "********cdef"}}

    result = wksp.set_secrets(id=_WORKSPACE_ID, data={"API_KEY": "0123abcdef"})

    client.post.assert_called_once_with(
        f"admin/data/workspaces/{_WORKSPACE_ID}/secrets",
        {"API_KEY": "0123abcdef"})
    assert result == {"API_KEY": "********cdef"}


@pytest.mark.unit
def test_set_secrets_requires_data(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[])

    with pytest.raises(DuploError, match="--from-literal"):
        wksp.set_secrets(id=_WORKSPACE_ID)
    client.post.assert_not_called()


@pytest.mark.unit
def test_delete_secret_encodes_key_as_path_segment(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    result = wksp.delete_secret(id=_WORKSPACE_ID, key="my key?1")

    client.delete.assert_called_once_with(
        f"admin/data/workspaces/{_WORKSPACE_ID}/secrets/my%20key%3F1")
    assert result["message"] == (
        f"secret 'my key?1' deleted from workspace '{_WORKSPACE_ID}'")


@pytest.mark.unit
def test_delete_secret_requires_key(mocker):
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[])

    with pytest.raises(DuploError, match="--key"):
        wksp.delete_secret(id=_WORKSPACE_ID)
    client.delete.assert_not_called()


@pytest.mark.unit
@pytest.mark.parametrize("key", [".", ".."])
def test_delete_secret_rejects_dot_segments(mocker, key):
    """requests collapses these, which would target the workspace itself."""
    wksp = _make_workspace(mocker)
    client = _make_client(mocker, wksp, get_responses=[_DETAIL_RESPONSE])

    with pytest.raises(DuploError, match="Invalid key"):
        wksp.delete_secret(id=_WORKSPACE_ID, key=key)
    client.delete.assert_not_called()
