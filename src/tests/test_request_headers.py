import threading
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from duplocloud.client import strip_waf_on_redirect
from duplocloud.controller import DuploCtl
from duplocloud.errors import DuploError
from duplo_resource.argo_client import DuploArgoClient
from duplo_resource.helpdesk_client import DuploHelpdeskClient

host = "https://example.duplocloud.net"


@pytest.mark.unit
def test_user_agent_always_present(mocker):
  mocker.patch("duplocloud.controller.VERSION", "9.9.9")
  assert DuploCtl(host=host).request_headers() == {"User-Agent": "duploctl/9.9.9"}


@pytest.mark.unit
def test_ci_and_waf_headers():
  h = DuploCtl(host=host, ci="GitHub", waf="s3cr3t").request_headers()
  assert h["X-Duplo-CI"] == "github"
  assert h["X-Duplo-Waf"] == "s3cr3t"


@pytest.mark.unit
def test_blank_values_send_no_header():
  h = DuploCtl(host=host, ci="", waf="   ").request_headers()
  assert "X-Duplo-CI" not in h
  assert "X-Duplo-Waf" not in h


@pytest.mark.unit
def test_values_are_stripped():
  h = DuploCtl(host=host, ci=" bitbucket\n", waf="abc\n").request_headers()
  assert h["X-Duplo-CI"] == "bitbucket"
  assert h["X-Duplo-Waf"] == "abc"


@pytest.mark.unit
def test_control_char_in_waf_raises_without_echo():
  d = DuploCtl(host=host, waf="zzsecret\nzz")
  with pytest.raises(DuploError) as e:
    d.request_headers()
  assert "DUPLO_WAF" in str(e.value)
  assert "zzsecret" not in str(e.value)


@pytest.mark.unit
def test_control_char_in_ci_raises():
  d = DuploCtl(host=host, ci="git\x00hub")
  with pytest.raises(DuploError) as e:
    d.request_headers()
  assert "DUPLO_CI" in str(e.value)


@pytest.mark.unit
def test_waf_not_in_repr_or_vars():
  d = DuploCtl(host=host, waf="zzsecretzz")
  assert "zzsecretzz" not in repr(d)
  assert "zzsecretzz" not in str(d)
  assert all(v != "zzsecretzz" for k, v in vars(d).items() if k != "_waf")


@pytest.mark.unit
def test_env_vars_reach_controller_via_cli(monkeypatch):
  monkeypatch.setenv("DUPLO_CI", "circleci")
  monkeypatch.setenv("DUPLO_WAF", "x")
  d = DuploCtl.from_args("--host", host)
  h = d.request_headers()
  assert h["X-Duplo-CI"] == "circleci"
  assert h["X-Duplo-Waf"] == "x"


@pytest.mark.unit
def test_flags_override_env(monkeypatch):
  monkeypatch.setenv("DUPLO_CI", "circleci")
  d = DuploCtl.from_args("--host", host, "--ci", "gitlab", "--waf", "y")
  h = d.request_headers()
  assert h["X-Duplo-CI"] == "gitlab"
  assert h["X-Duplo-Waf"] == "y"


def _ok_response(mocker):
  response = mocker.MagicMock()
  response.status_code = 200
  response.text = "{}"
  return response


def _assert_duplo_headers(headers: dict):
  assert headers["User-Agent"].startswith("duploctl/")
  assert headers["X-Duplo-CI"] == "github"
  assert headers["X-Duplo-Waf"] == "w"


@pytest.mark.unit
def test_portal_client_sends_duplo_headers(mocker):
  request = mocker.patch(
    "duplocloud.client.requests.request",
    return_value=_ok_response(mocker))
  duplo = DuploCtl(host=host, token="t", ci="github", waf="w")
  duplo.load_client("duplo").get("x")
  headers = request.call_args.kwargs["headers"]
  _assert_duplo_headers(headers)
  assert headers["Authorization"] == "Bearer t"


@pytest.mark.unit
def test_argo_request_sends_duplo_headers(mocker):
  request = mocker.patch(
    "duplo_resource.argo_client.requests.request",
    return_value=_ok_response(mocker))
  duplo = DuploCtl(host=host, token="t", ci="github", waf="w")
  argo = DuploArgoClient(duplo)
  mocker.patch.object(
    argo, "_get_auth", return_value={"Token": "a", "TenantId": "tid"})
  argo._request("GET", "workflows/ns", "tenant-1")
  headers = request.call_args.kwargs["headers"]
  _assert_duplo_headers(headers)
  assert headers["Authorization"] == "Bearer a"


@pytest.mark.unit
def test_helpdesk_post_keeps_caller_headers_and_adds_duplo_headers(mocker):
  request = mocker.patch(
    "duplo_resource.helpdesk_client.requests.request",
    return_value=_ok_response(mocker))
  duplo = DuploCtl(host=host, token="t", ci="github", waf="w")
  hd = DuploHelpdeskClient(duplo)
  hd.post("tickets/x", {"a": 1}, headers={"Accept": "text/event-stream"})
  headers = request.call_args.kwargs["headers"]
  _assert_duplo_headers(headers)
  assert headers["Accept"] == "text/event-stream"
  assert headers["Authorization"] == "Bearer t"


@pytest.mark.unit
def test_no_ci_no_waf_only_user_agent_added(mocker):
  request = mocker.patch(
    "duplocloud.client.requests.request",
    return_value=_ok_response(mocker))
  DuploCtl(host=host, token="t").load_client("duplo").get("x")
  headers = request.call_args.kwargs["headers"]
  assert headers["User-Agent"].startswith("duploctl/")
  assert "X-Duplo-CI" not in headers
  assert "X-Duplo-Waf" not in headers


class _Recorder(BaseHTTPRequestHandler):
  """Redirects /go to the target in the server's `redirect_to`, records headers."""
  def do_GET(self):
    self.server.seen.append(dict(self.headers))
    if self.path == "/go":
      self.send_response(302)
      self.send_header("Location", self.server.redirect_to)
      self.end_headers()
    else:
      self.send_response(200)
      self.end_headers()
      self.wfile.write(b"{}")

  def log_message(self, *args):
    pass


@pytest.fixture
def http_pair():
  servers = []
  for _ in range(2):
    s = HTTPServer(("127.0.0.1", 0), _Recorder)
    s.seen = []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    servers.append(s)
  yield servers
  for s in servers:
    s.shutdown()


def _get_with_guard(url):
  return requests.get(
    url, timeout=5, hooks={"response": strip_waf_on_redirect},
    headers={"X-Duplo-Waf": "w", "X-Duplo-CI": "github"})


@pytest.mark.unit
def test_waf_header_dropped_on_cross_host_redirect(http_pair):
  a, b = http_pair
  # 127.0.0.1 -> localhost is a different host, like a portal 302 to S3
  a.redirect_to = f"http://localhost:{b.server_port}/done"
  _get_with_guard(f"http://127.0.0.1:{a.server_port}/go")
  assert a.seen[0]["X-Duplo-Waf"] == "w"
  assert "X-Duplo-Waf" not in b.seen[0]
  assert b.seen[0]["X-Duplo-CI"] == "github"


@pytest.mark.unit
def test_waf_header_kept_on_same_host_redirect(http_pair):
  a, _ = http_pair
  a.redirect_to = f"http://127.0.0.1:{a.server_port}/done"
  _get_with_guard(f"http://127.0.0.1:{a.server_port}/go")
  assert a.seen[1]["X-Duplo-Waf"] == "w"


@pytest.mark.unit
def test_all_clients_install_redirect_guard(mocker):
  duplo = DuploCtl(host=host, token="t", waf="w")
  calls = []
  for path, call in (
    ("duplocloud.client.requests.request",
     lambda: duplo.load_client("duplo").get("x")),
    ("duplo_resource.helpdesk_client.requests.request",
     lambda: DuploHelpdeskClient(duplo).get("x")),
  ):
    request = mocker.patch(path, return_value=_ok_response(mocker))
    call()
    calls.append(request.call_args.kwargs)
  argo_request = mocker.patch(
    "duplo_resource.argo_client.requests.request",
    return_value=_ok_response(mocker))
  argo = DuploArgoClient(duplo)
  mocker.patch.object(
    argo, "_get_auth", return_value={"Token": "a", "TenantId": "tid"})
  argo._request("GET", "workflows/ns", "tenant-1")
  calls.append(argo_request.call_args.kwargs)
  for kwargs in calls:
    assert kwargs["hooks"] == {"response": strip_waf_on_redirect}


@pytest.mark.unit
def test_non_latin1_waf_raises_without_echo():
  d = DuploCtl(host=host, waf="zzsec\u2713ret")
  with pytest.raises(DuploError) as e:
    d.request_headers()
  assert "DUPLO_WAF" in str(e.value)
  assert "zzsec" not in str(e.value)


@pytest.mark.unit
def test_waf_header_dropped_on_same_host_other_port_redirect(http_pair):
  a, b = http_pair
  a.redirect_to = f"http://127.0.0.1:{b.server_port}/done"
  _get_with_guard(f"http://127.0.0.1:{a.server_port}/go")
  assert "X-Duplo-Waf" not in b.seen[0]
  assert b.seen[0]["X-Duplo-CI"] == "github"


class _FakeRedirect:
  """Just enough of a requests.Response for strip_waf_on_redirect."""
  is_redirect = True

  def __init__(self, url, location):
    self.url = url
    self.headers = {"location": location}
    self.request = SimpleNamespace(headers={"X-Duplo-Waf": "w"})


@pytest.mark.unit
@pytest.mark.parametrize("url,location", [
  ("https://portal.example.com/a", "https://portal.example.com:443/b"),
  ("https://portal.example.com:443/a", "/b"),
  ("http://portal.example.com/a", "http://portal.example.com:80/b"),
])
def test_waf_header_kept_when_port_is_only_the_scheme_default(url, location):
  r = _FakeRedirect(url, location)
  strip_waf_on_redirect(r)
  assert r.request.headers["X-Duplo-Waf"] == "w"


@pytest.mark.unit
def test_unknown_ci_value_logs_debug(mocker):
  debug = mocker.patch("logging.Logger.debug")
  DuploCtl(host=host, token="t", ci="GitHub-Actions")
  msgs = [c.args[0] for c in debug.call_args_list]
  assert any("github-actions" in m and "github" in m for m in msgs)


@pytest.mark.unit
def test_known_ci_value_logs_nothing(mocker):
  debug = mocker.patch("logging.Logger.debug")
  DuploCtl(host=host, token="t", ci="CircleCI")
  assert not any("DUPLO_CI" in str(c.args[0]) for c in debug.call_args_list)
