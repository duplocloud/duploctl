import pytest

from duplocloud.controller import DuploCtl
from duplocloud.errors import DuploError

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
