import pytest
from duplocloud.commander import commands_for, extract_args, get_parser
from duplocloud.errors import DuploError
from duplo_resource.agent import DuploAgent
from duplo_resource.workspace import DuploWorkspace

_ID = "6a0db3da984d2b398701bca7"

_RESOURCES = [
    pytest.param(DuploWorkspace, "workspace", "workspaces", id="workspace"),
    pytest.param(DuploAgent, "agent", "aiagents", id="agent"),
]


def _make(mocker, cls):
    """Create a resource whose record lookup and client are mocked."""
    resource = cls(mocker.MagicMock())
    mocker.patch.object(resource, "find", return_value={"id": _ID})
    mocker.patch.object(resource, "client", mocker.MagicMock())
    return resource


@pytest.mark.unit
@pytest.mark.parametrize("cls,kind,collection", _RESOURCES)
class TestHelpdeskMetadata:

    def test_commands_are_listed(self, cls, kind, collection):
        listed = commands_for(kind)
        assert {"get_metadata", "set_metadata", "delete_metadata",
                "find", "list", "create"} <= set(listed)

    def test_get(self, mocker, cls, kind, collection):
        resource = _make(mocker, cls)
        resource.client.get.return_value.json.return_value = {
            "success": True, "data": {"team": "platform"}}
        assert resource.get_metadata(name="x") == {"team": "platform"}
        resource.find.assert_called_once_with(name="x", id=None)
        resource.client.get.assert_called_once_with(
            f"admin/data/{collection}/{_ID}/metadata")

    def test_set(self, mocker, cls, kind, collection):
        resource = _make(mocker, cls)
        resource.client.post.return_value.json.return_value = {
            "success": True, "data": {"key": "team", "value": "platform"}}
        result = resource.set_metadata(name="x", key="team", value="platform")
        resource.client.post.assert_called_once_with(
            f"admin/data/{collection}/{_ID}/metadata",
            {"Key": "team", "Value": "platform"})
        assert result == {"key": "team", "value": "platform"}

    def test_set_allows_empty_value(self, mocker, cls, kind, collection):
        resource = _make(mocker, cls)
        resource.set_metadata(name="x", key="team", value="")
        assert resource.client.post.call_args[0][1] == {
            "Key": "team", "Value": ""}

    @pytest.mark.parametrize("kwargs,flag", [
        ({"value": "v"}, "--key"), ({"key": "k"}, "--value")])
    def test_set_requires_key_and_value(
            self, mocker, cls, kind, collection, kwargs, flag):
        resource = _make(mocker, cls)
        with pytest.raises(DuploError, match=flag):
            resource.set_metadata(name="x", **kwargs)
        resource.client.post.assert_not_called()

    def test_delete_encodes_key(self, mocker, cls, kind, collection):
        resource = _make(mocker, cls)
        resource.client.delete.return_value.json.return_value = {
            "success": True, "data": True}
        result = resource.delete_metadata(name="x", key="cost center/a")
        resource.client.delete.assert_called_once_with(
            f"admin/data/{collection}/{_ID}/metadata/cost%20center%2Fa")
        assert result["message"] == (
            f"metadata 'cost center/a' deleted from {kind} 'x'")

    def test_delete_reports_missing_key(self, mocker, cls, kind, collection):
        """The backend answers 200 with data=false for an unknown key."""
        resource = _make(mocker, cls)
        resource.client.delete.return_value.json.return_value = {
            "success": True, "data": False}
        result = resource.delete_metadata(name="x", key="nope")
        assert result["message"] == f"metadata 'nope' not found on {kind} 'x'"

    def test_delete_requires_key(self, mocker, cls, kind, collection):
        resource = _make(mocker, cls)
        with pytest.raises(DuploError, match="--key"):
            resource.delete_metadata(name="x")
        resource.client.delete.assert_not_called()

    @pytest.mark.parametrize("key", [".", ".."])
    def test_delete_rejects_dot_segments(
            self, mocker, cls, kind, collection, key):
        """requests collapses these, which would target the record itself."""
        resource = _make(mocker, cls)
        with pytest.raises(DuploError, match="Invalid key"):
            resource.delete_metadata(name="x", key=key)
        resource.client.delete.assert_not_called()

    def test_cli_flags_parse(self, cls, kind, collection):
        parser = get_parser(extract_args(cls.set_metadata))
        parsed = vars(parser.parse_args(
            ["x", "--key", "team", "--value", "platform"]))
        assert parsed == {"name": "x", "id": None,
                          "key": "team", "value": "platform"}
