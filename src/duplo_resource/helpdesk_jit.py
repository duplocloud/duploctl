"""Shared helpers for AI HelpDesk just-in-time credential commands.

The helpdesk serializes .NET ``DateTime`` values, which carry seven
fractional digits and a trailing ``Z``. Python 3.10's
``datetime.fromisoformat`` rejects both, so every expiry is normalized
here into the one format ``DuploCache.expired`` can parse.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Callable, List, Optional

from duplocloud.errors import DuploExpiredCache

EXPIRY_FORMAT = "%Y-%m-%dT%H:%M:%S+00:00"
DEFAULT_LIFETIME_MINUTES = 5
# Refresh this long before the expiry, so clock skew between this host
# and the server never leaves a caller holding a rejected credential.
REFRESH_MARGIN_SECONDS = 60

_FRACTION = re.compile(r"\.(\d+)")


def without_token(cmd: List[str]) -> List[str]:
  """Drop the ``--token`` flag and its value from a built command.

  Generated kubeconfig and AWS config entries are written to disk, so
  the portal token must not appear in them. The command reads
  ``DUPLO_TOKEN`` from its environment when it runs instead.

  Args:
    cmd: The command from ``DuploCtl.build_command``.

  Returns:
    The same command without the token pair.
  """
  out = []
  skip = False
  for part in cmd:
    if skip:
      skip = False
    elif part == "--token":
      skip = True
    else:
      out.append(part)
  return out


def utc_expiry(value: Optional[str],
               default_minutes: int = DEFAULT_LIFETIME_MINUTES,
               now: Optional[datetime] = None) -> str:
  """Normalize an expiry timestamp to UTC in the cache's format.

  Args:
    value: The expiry from the backend. A value with no offset is
      read as UTC. An empty value means the backend sent none.
    default_minutes: The lifetime used when no expiry was sent.
    now: The current time. Defaults to the real clock.

  Returns:
    The expiry as ``YYYY-MM-DDTHH:MM:SS+00:00``.
  """
  if not value:
    now = now or datetime.now(timezone.utc)
    return (now + timedelta(minutes=default_minutes)).strftime(EXPIRY_FORMAT)
  text = value.strip()
  if text.endswith(("Z", "z")):
    text = text[:-1] + "+00:00"
  text = _FRACTION.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), text,
                       count=1)
  parsed = datetime.fromisoformat(text)
  if parsed.tzinfo is None:
    parsed = parsed.replace(tzinfo=timezone.utc)
  return parsed.astimezone(timezone.utc).strftime(EXPIRY_FORMAT)


def cached_credential(duplo,
                      key: str,
                      mint: Callable[[], dict],
                      expiry_of: Callable[[dict], str]) -> dict:
  """Return a cached credential, minting a new one once it expires.

  Args:
    duplo: The DuploCtl instance, which owns the cache and the
      ``nocache`` setting.
    key: The cache key for this credential.
    mint: Fetches a fresh credential.
    expiry_of: Reads the normalized expiry from a credential. A
      credential within ``REFRESH_MARGIN_SECONDS`` of it is replaced.

  Returns:
    The credential.
  """
  if duplo.nocache:
    return mint()
  cache = duplo.load("cache")
  try:
    creds = cache.get(key)
    if _expiring(expiry_of(creds)):
      raise DuploExpiredCache(key)
  except DuploExpiredCache:
    creds = mint()
    cache.set(key, creds)
  return creds


def _expiring(exp: Optional[str]) -> bool:
  """Whether a normalized expiry is missing, unreadable or near."""
  try:
    expires = datetime.fromisoformat(exp)
  except (TypeError, ValueError):
    return True
  margin = timedelta(seconds=REFRESH_MARGIN_SECONDS)
  return datetime.now(timezone.utc) + margin >= expires
