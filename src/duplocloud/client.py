import sys
import requests
from urllib.parse import urljoin, urlparse
from cachetools import cachedmethod, TTLCache
from duplocloud.commander import Client
from duplocloud.errors import DuploError, DuploExpiredCache, DuploNotFound, DuploConnectionError
from duplocloud.server import (
    TokenServer, parse_token, HEADLESS_CALLBACK_PORT, HEADLESS_CALLBACK_BIND
)
from duplocloud.authcooldown import (
    is_auth_cooldown_enabled, is_tty, check_cooldown_before_listen,
    recover_relay_bind_failure, acquire_or_update_cooldown, clear_auth_cooldown,
    get_host_cache_key, CooldownResult
)


HEADLESS_TIMEOUT = 300
"""How long to wait for a headless callback. Longer than the browser flow
because the user has to carry the url over to another machine first."""


def strip_waf_on_redirect(r: requests.Response, *args, **kwargs) -> requests.Response:
  """Keep the WAF secret on the DuploCloud host.

  A requests response hook. requests drops Authorization when a redirect
  leaves the host but keeps custom headers, so X-Duplo-Waf would follow a
  302 to S3 or an SSO page. requests copies the next hop's headers from
  r.request, so removing the header here keeps it off every later hop.
  A redirect to another host or port, or from https to http, drops it.

  Args:
    r: The response, possibly a redirect.

  Returns:
    The same response.
  """
  if r.is_redirect:
    old = urlparse(r.url)
    new = urlparse(urljoin(r.url, r.headers["location"]))
    downgraded = old.scheme == "https" and new.scheme != "https"
    if _origin(new) != _origin(old) or downgraded:
      r.request.headers.pop("X-Duplo-Waf", None)
  return r


def _origin(url) -> tuple:
  """The host and port a parsed URL points at, with the scheme's default
  port filled in so https://portal and https://portal:443 compare equal."""
  default = {"https": 443, "http": 80}.get(url.scheme)
  return (url.hostname, url.port or default)


class _NullCache(dict):
    """A cache that never stores anything, effectively disabling caching."""
    def __setitem__(self, key, value):
        pass  # never store

@Client("duplo")
class DuploAPI():
  """Duplo API Client

  HTTP client for the Duplo API. Handles authentication, request caching,
  and response validation.
  """
  def __init__(self, duplo):
    self.duplo = duplo
    self._ttl_cache = TTLCache(maxsize=128, ttl=10)
    self.cache = duplo.load("cache")

  @property
  def token(self) -> str:
    if not self.duplo.host:
      raise DuploError("Host for Duplo portal is required", 500)
    if not self.duplo.token and self.duplo.interactive:
      self.duplo.token = self.interactive_token()
    if not self.duplo.token:
      raise DuploError("Token for Duplo portal is required", 500)
    return self.duplo.token

  def interactive_token(self) -> str:
    t = None
    k = self.cache.key_for("duplo-creds")
    try:
      if self.duplo.nocache:
        t = self.request_token()
      else:
        t = self.cached_token(k)
    except DuploExpiredCache:
      t = self.request_token()
      c = self._token_cache(t)
      self.cache.set(k, c)
    return t

  def cached_token(self, key: str) -> str:
    c = self.cache.get(key)
    if (exp := c.get("Expiration", None)) and (t := c.get("DuploToken", None)):
      if not self.cache.expired(exp):
        return t
    raise DuploExpiredCache(key)

  def request_token(self) -> str:
    """Request Token from Browser

    Perform an interactive login to the specified host. Opens a temporary web
    browser to the login page and starts a local server to receive the token.
    When the user authorizes the request in the browser, the token is received
    and the server is shutdown.

    If auth cooldown is enabled (via --auth-cooldown flag or DUPLO_AUTH_COOLDOWN
    env var) and the caller is not in a TTY, the cooldown mechanism prevents
    duplicate browser tabs within a configurable window. TTY callers always
    bypass the cooldown.

    Returns:
      The token as a string.
    """
    # a headless login never opens a browser here, so the cooldown that exists
    # to suppress duplicate browser tabs does not apply
    if self.duplo.headless:
      return self.headless_token()

    cooldown_duration, cooldown_enabled = is_auth_cooldown_enabled(self.duplo.auth_cooldown)
    use_cooldown = cooldown_enabled and not is_tty()

    open_browser = True
    listen_port = 0
    timeout = 180  # default 3 minute timeout

    if use_cooldown:
      listen_port, open_browser, timeout, early = check_cooldown_before_listen(
          self.duplo.cache_dir, self.duplo.host, self.duplo.isadmin, 0, cooldown_duration,
          get_cached_token=self._try_cached_token)
      if early is not None:
        return self._handle_cooldown_result(early)
    elif cooldown_enabled:
      self.duplo.logger.info("auth cooldown: TTY detected, bypassing cooldown for %s",
                             get_host_cache_key(self.duplo.host))

    isadmin = "true" if self.duplo.isadmin else "false"
    path = "app/user/verify-token"
    try:
      server = TokenServer(self.duplo.host, timeout=timeout, port=listen_port)
    except OSError:
      if listen_port != 0 and use_cooldown:
        return self._handle_cooldown_result(recover_relay_bind_failure(
            self.duplo.cache_dir, self.duplo.host, self.duplo.isadmin, 0, listen_port, cooldown_duration,
            get_cached_token=self._try_cached_token))
      raise

    owns_cooldown = False
    with server:
      try:
        if use_cooldown:
          cd_result = acquire_or_update_cooldown(
              self.duplo.cache_dir, self.duplo.host, self.duplo.isadmin, 0, server.server_port,
              open_browser, cooldown_duration,
              get_cached_token=self._try_cached_token)
          if cd_result is not None:
            return self._handle_cooldown_result(cd_result)
          owns_cooldown = True

        if open_browser:
          page = f"{path}?localAppName=duploctl&localPort={server.server_port}&isAdmin={isadmin}&redirect=true"
          if server.open_callback(page, self.duplo.browser) is False:
            # no browser on this machine, the wait below will just time out
            self.duplo.logger.warning(
              "no web browser could be launched, use --headless to log in without one")
            print(f"Open this url to log in:\n\n  {self.duplo.host}/{page}\n",
                  file=sys.stderr)
        else:
          self.duplo.logger.info("auth cooldown: relay — listening on port %d for existing browser tab",
                                 server.server_port)

        token = server.serve_token()

        if owns_cooldown:
          # Cache the token before releasing the cooldown so a process that
          # sees no cooldown file always finds the cached credentials. A
          # failed cache write must not fail the auth or orphan the cooldown.
          if not self.duplo.nocache:
            try:
              self.cache.set(self.cache.key_for("duplo-creds"), self._token_cache(token))
            except OSError as e:
              self.duplo.logger.warning("auth cooldown: failed to cache token: %s", e)
          clear_auth_cooldown(self.duplo.cache_dir, self.duplo.host, self.duplo.isadmin)

        return token
      except DuploError:
        if owns_cooldown:
          clear_auth_cooldown(self.duplo.cache_dir, self.duplo.host, self.duplo.isadmin)
        raise
      except KeyboardInterrupt:
        server.shutdown()

  def headless_token(self) -> str:
    """Request Token Without a Browser

    Perform an interactive login from a machine that has no browser, such as a
    remote host over ssh or a container. The login url is printed and the user
    opens it in a browser wherever they have one.

    How the token comes back depends on `--headless-port`. Without it, the
    portal redirects the browser to a `http://localhost` url that fails to
    load and the user pastes that url back in. With it, duploctl listens on
    that port so a forwarded port (`ssh -L`) delivers the token directly.

    Returns:
      The token as a string.

    Raises:
      DuploError: If no token is received.
    """
    isadmin = "true" if self.duplo.isadmin else "false"
    port = HEADLESS_CALLBACK_PORT
    if self.duplo.headless_port is not None:
      port = self.duplo.headless_port
    page = (f"app/user/verify-token?localAppName=duploctl&localPort={port}"
            f"&isAdmin={isadmin}&redirect=true")
    url = f"{self.duplo.host}/{page}"
    if self.duplo.headless_port is not None:
      return self._relayed_token(url, port)
    return self._pasted_token(url, port)

  def _relayed_token(self, url: str, port: int) -> str:
    """Receive a headless token on a forwarded port.

    Args:
      url: The login url for the user to open in a browser.
      port: The port to listen on for the callback.

    Returns:
      The token as a string.

    Raises:
      DuploError: If the port is unavailable or no token arrives in time.
    """
    bind = self.duplo.headless_bind or HEADLESS_CALLBACK_BIND
    try:
      # loopback by default: the port is fixed and documented, so binding it
      # everywhere lets anything that can reach this machine deliver a token
      server = TokenServer(self.duplo.host, timeout=HEADLESS_TIMEOUT,
                           port=port, bind=bind)
    except OSError as e:
      raise DuploError(
        f"Could not listen on port {port} for the headless login callback: {e}",
        500) from e
    with server:
      print(
        f"\nOpen this url in a browser to log in to {self.duplo.host}, then "
        f"approve the 'Local Access Requested' prompt:\n\n"
        f"  {url}\n\n"
        f"Waiting for the callback on {bind}:{port}. Forward it first if "
        f"the browser is on another machine, e.g.\n"
        f"  ssh -L {port}:localhost:{port} <thishost>\n",
        file=sys.stderr)
      try:
        return server.serve_token()
      except KeyboardInterrupt as e:
        server.timeout = 0  # wait_for_token is non-daemon and holds the exit until the timeout
        server.shutdown()
        raise DuploError("Headless login cancelled", 403) from e

  def _pasted_token(self, url: str, port: int) -> str:
    """Read a headless token from a pasted redirect url.

    Args:
      url: The login url for the user to open in a browser.
      port: The port in the redirect the browser is expected to fail on.

    Returns:
      The token as a string.

    Raises:
      DuploError: If there is no terminal to read from or nothing is pasted.
    """
    if not sys.stdin.isatty():
      raise DuploError(
        "Headless login needs a terminal to paste the redirect url into. "
        "Run an interactive duploctl command first to cache a token, or use "
        "--headless-port with a forwarded port", 403)
    # the prompt goes to stderr so it never mixes into piped command output
    print(
      f"\nOpen this url in a browser to log in to {self.duplo.host}:\n\n"
      f"  {url}\n\n"
      f"Sign in, then approve the 'Local Access Requested' prompt. The "
      f"browser is redirected to a http://localhost:{port} page that fails "
      f"to load, which is expected. Copy the whole address from the address "
      f"bar and paste it here.\n\n"
      f"That address carries a long lived token, so clear it from the "
      f"browser history afterwards.\n",
      file=sys.stderr)
    print("Redirect url: ", end="", file=sys.stderr, flush=True)
    try:
      pasted = input()
    except (EOFError, KeyboardInterrupt) as e:
      raise DuploError("Headless login cancelled", 403) from e
    return parse_token(pasted)

  def _token_cache(self, token, otp=False) -> dict:
    return {
      "Version": "v1",
      "DuploToken": token,
      "Expiration": self.cache.expiration(),
      "NeedOTP": otp
    }

  def _handle_cooldown_result(self, result: CooldownResult):
    """Handle a CooldownResult by raising, returning, or retrying."""
    if result.error:
      raise DuploError(result.error, 403)
    if result.token:
      return result.token
    if result.retry:
      return self.request_token()
    raise DuploError(f"unexpected cooldown result: {result}", 500)

  def _try_cached_token(self) -> str | None:
    """Try Cached Token

    Attempt to read a cached token without raising on expiration.

    Returns:
      The token string, or None if unavailable or expired.
    """
    k = self.cache.key_for("duplo-creds")
    try:
      return self.cached_token(k)
    except (DuploExpiredCache, DuploError, OSError, KeyError):
      return None

  def _request(self, method: str, path: str, extra_headers: dict = None, **kwargs):
    headers = self._headers()
    if extra_headers:
      headers.update(extra_headers)
    try:
      response = requests.request(
        method,
        url=f"{self.duplo.host}/{path}",
        headers=headers,
        timeout=self.duplo.timeout,
        hooks={"response": strip_waf_on_redirect},
        **kwargs,
      )
    except requests.exceptions.Timeout as e:
      raise DuploConnectionError("Request timed out while connecting to Duplo") from e
    except requests.exceptions.ConnectionError as e:
      raise DuploConnectionError("Failed to establish connection with Duplo") from e
    except requests.exceptions.RequestException as e:
      raise DuploConnectionError("Failed to send request to Duplo") from e
    return self._validate_response(response)

  @cachedmethod(lambda self: self._ttl_cache)
  def get(self, path: str):
    """Get a Duplo resource.

    This request is cached for 60 seconds.

    Args:
      path: The path to the resource.
    Returns:
      The resource as a JSON object.
    """
    return self._request("GET", path)

  def post(self, path: str, data: dict={}, headers: dict=None, **kwargs):
    """Post data to a Duplo resource.

    Args:
      path: The path to the resource.
      data: The data to post.
      headers: Optional headers merged over the default auth headers
        (e.g. ``{"Accept": "text/event-stream"}``).
      kwargs: Extra arguments forwarded to the underlying request, such as
        ``stream=True`` for SSE / chunked responses. When streaming, the
        response is returned unbuffered so callers can iterate
        ``iter_lines()`` / ``iter_content()``; use a ``with`` block so the
        connection closes cleanly.
    Returns:
      The response as a JSON object, or a streaming response when
      ``stream=True`` is passed.
    """
    return self._request("POST", path, json=data, extra_headers=headers, **kwargs)

  def put(self, path: str, data: dict={}):
    """Put data to a Duplo resource.

    Args:
      path: The path to the resource.
      data: The data to post.
    Returns:
      The response as a JSON object.
    """
    return self._request("PUT", path, json=data)

  def delete(self, path: str):
    """Delete a Duplo resource.

    Args:
      path: The path to the resource.
    Returns:
      The response as a JSON object.
    """
    return self._request("DELETE", path)

  def disable_get_cache(self) -> None:
    """Disable the get cache for this client."""
    self._ttl_cache = _NullCache()

  def _headers(self) -> dict:
    t = self.token
    return {
      **self.duplo.request_headers(),
      'Content-Type': 'application/json',
      'Authorization': f"Bearer {t}"
    }

  def _validate_response(self, response: requests.Response) -> requests.Response:
    if 200 <= response.status_code < 300:
      return response

    if response.status_code == 404:
      raise DuploNotFound(response.text)

    if response.status_code == 401:
      raise DuploError(response.text, response.status_code)

    if response.status_code == 403:
      raise DuploError(f"Unauthorized: {response.text}", response.status_code)

    if response.status_code == 400:
      if "not found" in response.text.lower():
        raise DuploNotFound(response.text)
      raise DuploError(response.text, response.status_code)

    raise DuploError(f"Duplo responded with ({response.status_code}): {response.text}", response.status_code)
