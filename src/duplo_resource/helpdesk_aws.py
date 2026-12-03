"""AI HelpDesk AWS just-in-time credentials.

Read-only workspace-scoped resource that mints temporary AWS
credentials from the AI HelpDesk — the helpdesk counterpart to the
core platform's ``jit aws``. Two backend routes serve it: a cloud
scope (``user/data/workspaces/{wid}/scopes/{sid}/aws/jitAccess``) or a
resource group (``.../environments/{eid}/resource-groups/{rgid}/aws/
jitAccess``); both return the same credential contract.
"""
import configparser
import os
import shlex
from pathlib import Path
from urllib.parse import quote_plus

from duplocloud.commander import Command, Resource
from duplocloud.errors import DuploError
from duplo_resource.helpdesk import HelpdeskResource
from duplo_resource.helpdesk_client import unwrap_data
from duplo_resource.helpdesk_jit import (
    cached_credential, utc_expiry, without_token)
from duplo_resource.jit import _mask_in_ci
from duplocloud.argtype import Arg
import duplocloud.args as args

AWS_PROFILE = Arg("profile", "--profile",
                  help="The AWS CLI profile to write. "
                       "Defaults to duplo-helpdesk.")

# The CLI flag that carries each target argument back into the
# credential_process command, in find's argument order.
_TARGET_FLAGS = (
  ("id", "--id"),
  ("resource_group", "--resource-group"),
  ("resource_group_id", "--resource-group-id"),
  ("environment", "--environment"),
  ("environment_id", "--environment-id"),
)


@Resource("aws_credentials", scope="workspace", client="helpdesk")
class DuploAwsCredentials(HelpdeskResource):
  """Mint just-in-time AWS credentials from an AI HelpDesk.

  Read-only: returns temporary STS credentials (access key, secret,
  session token), the region, expiry, and a federated AWS Console
  sign-in URL. Credentials are minted per call and expire; nothing is
  created or stored.
  """

  def _workspace_base(self) -> str:
    """Build the workspace-scoped user data-plane prefix."""
    return f"user/data/workspaces/{quote_plus(self.workspace_id)}"

  @Command("ls")
  def list(self) -> list:
    """List the AWS cloud scopes available in the workspace.

    These are the scope targets ``find`` can mint credentials for.

    Usage: CLI Usage
      ```sh
      duploctl aws_credentials list -W <workspace>
      ```

    Returns:
      resources: The workspace's AWS cloud scopes.
    """
    response = self.client.get(
        f"{self._workspace_base()}/scopes?providerTypes=AWS").json()
    data = response.get("data")
    return data if isinstance(data, list) else []

  @Command()
  def find(self,
           name: args.NAME = None,
           id: args.ID = None,
           resource_group: args.RESOURCEGROUP = None,
           resource_group_id: args.RESOURCEGROUPID = None,
           environment: args.ENVIRONMENT = None,
           environment_id: args.ENVIRONMENTID = None) -> dict:
    """Mint JIT AWS credentials for a cloud scope or resource group.

    Without a resource group the credentials come from a cloud scope:
    pass the scope ``name`` (or ``--id``), or omit both when the
    workspace has exactly one AWS scope. With ``--resource-group`` (or
    ``--resource-group-id``) the credentials come from the IAM role
    attached to that resource group instead; the environment is
    resolved from the resource group record.

    Usage: CLI Usage
      ```sh
      duploctl aws_credentials find <scope name> -W <workspace>
      duploctl aws_credentials find --rg <resource group> -W <workspace>
      duploctl aws_credentials find -W <workspace> -q '{
        AWS_ACCESS_KEY_ID: accessKeyId,
        AWS_SECRET_ACCESS_KEY: secretAccessKey,
        AWS_SESSION_TOKEN: sessionToken,
        AWS_REGION: region}' -o env
      ```

    Args:
      name: The cloud scope name. Optional when the workspace has
        exactly one AWS scope.
      id: The cloud scope id. Skips the scope name lookup.
      resource_group: Mint for this resource group (by name) instead
        of a scope.
      resource_group_id: The resource group id. Skips the name lookup.
      environment: Disambiguate the resource group name lookup by
        environment name.
      environment_id: Disambiguate the resource group name lookup by
        environment id.

    Returns:
      credentials: The temporary access key id, secret access key,
        session token, region, validity, expiration, and federated
        console URL.

    Raises:
      DuploError: If no scope matches, the selection is ambiguous, or
        the AI HelpDesk returns no credentials.
      DuploNotFound: If the resource group cannot be found.
    """
    if resource_group or resource_group_id:
      path = self._resource_group_path(
          resource_group, resource_group_id, environment, environment_id)
    else:
      sid = id or self._scope_id(name)
      path = f"{self._workspace_base()}/scopes/{quote_plus(sid)}/aws/jitAccess"
    creds = unwrap_data(self.client.post(path).json())
    if not isinstance(creds, dict) or not creds.get("accessKeyId"):
      raise DuploError(
          "The AI HelpDesk returned no AWS credentials for the "
          "selected target")
    return creds

  @Command()
  def credential_process(self,
                         name: args.NAME = None,
                         id: args.ID = None,
                         resource_group: args.RESOURCEGROUP = None,
                         resource_group_id: args.RESOURCEGROUPID = None,
                         environment: args.ENVIRONMENT = None,
                         environment_id: args.ENVIRONMENTID = None) -> dict:
    """AWS credentials in the AWS CLI credential_process format.

    Takes the same target as ``find`` and returns the credentials the
    way the AWS CLI reads them from a ``credential_process`` command.
    They are cached until they expire.

    Usage: CLI Usage
      ```sh
      duploctl aws_credentials credential_process <scope name> -W <workspace>
      duploctl aws_credentials credential_process \
        --rg <resource group> -W <workspace>
      ```

    Args:
      name: The cloud scope name. Optional when the workspace has
        exactly one AWS scope.
      id: The cloud scope id. Skips the scope name lookup.
      resource_group: Mint for this resource group (by name) instead
        of a scope.
      resource_group_id: The resource group id. Skips the name lookup.
      environment: Disambiguate the resource group name lookup by
        environment name.
      environment_id: Disambiguate the resource group name lookup by
        environment id.

    Returns:
      credentials: Version, AccessKeyId, SecretAccessKey, SessionToken
        and Expiration.

    Raises:
      DuploError: If no scope matches, the selection is ambiguous, or
        the AI HelpDesk returns no credentials.
      DuploNotFound: If the resource group cannot be found.
    """
    if resource_group or resource_group_id:
      target = (f"rg,{resource_group_id or resource_group},"
                f"{environment_id or environment or ''}")
    else:
      target = f"scope,{id or name or ''}"
    key = self.duplo.load("cache").key_for(
        f"helpdesk,{self.workspace_id},aws,{target},aws-creds")

    def mint() -> dict:
      creds = self.find(
          name=name, id=id, resource_group=resource_group,
          resource_group_id=resource_group_id, environment=environment,
          environment_id=environment_id)
      return {
        "Version": 1,
        "AccessKeyId": creds.get("accessKeyId"),
        "SecretAccessKey": creds.get("secretAccessKey"),
        "SessionToken": creds.get("sessionToken"),
        "Expiration": utc_expiry(creds.get("expiration")),
      }

    creds = cached_credential(self.duplo, key, mint,
                              lambda c: c.get("Expiration"))
    _mask_in_ci([creds.get("AccessKeyId"), creds.get("SecretAccessKey"),
                 creds.get("SessionToken")])
    return creds

  @Command()
  def update_aws_config(self,
                        profile: AWS_PROFILE = None,
                        name: args.NAME = None,
                        id: args.ID = None,
                        resource_group: args.RESOURCEGROUP = None,
                        resource_group_id: args.RESOURCEGROUPID = None,
                        environment: args.ENVIRONMENT = None,
                        environment_id: args.ENVIRONMENTID = None) -> dict:
    """Add a helpdesk AWS target as an AWS CLI profile.

    Writes a profile whose ``credential_process`` runs
    ``duploctl aws_credentials credential_process`` for the same
    target, so the AWS CLI refreshes the credentials itself and no key
    is written to the file. The region comes from the helpdesk. The
    command inherits the ``--host``, workspace, ``--admin`` and
    ``--interactive`` flags from this one. Honors the
    ``AWS_CONFIG_FILE`` environment variable.

    Usage: CLI Usage
      ```sh
      duploctl aws_credentials update_aws_config <scope name> \
        --profile myhd -W <workspace>
      duploctl aws_credentials update_aws_config \
        --rg <resource group> --profile myhd -W <workspace>
      ```

    Args:
      profile: The AWS CLI profile to write.
      name: The cloud scope name. Optional when the workspace has
        exactly one AWS scope.
      id: The cloud scope id. Skips the scope name lookup.
      resource_group: Use this resource group (by name) instead of a
        scope.
      resource_group_id: The resource group id. Skips the name lookup.
      environment: Disambiguate the resource group name lookup by
        environment name.
      environment_id: Disambiguate the resource group name lookup by
        environment id.

    Returns:
      message: The profile that was added or updated, and the file.
    """
    target = {"id": id, "resource_group": resource_group,
              "resource_group_id": resource_group_id,
              "environment": environment, "environment_id": environment_id}
    creds = self.find(name=name, **target)
    cmd_args = ["duploctl", "aws_credentials", "credential_process"]
    if name:
      cmd_args.append(name)
    for arg, flag in _TARGET_FLAGS:
      if target[arg]:
        cmd_args.extend([flag, target[arg]])
    cmd = without_token(self.duplo.build_command(*cmd_args))
    profile = profile or "duplo-helpdesk"
    path = os.environ.get("AWS_CONFIG_FILE", f"{Path.home()}/.aws/config")
    cp = configparser.RawConfigParser()
    cp.read(path)
    section = f"profile {profile}"
    is_new = not cp.has_section(section)
    if is_new:
      cp.add_section(section)
    cp.set(section, "region", creds.get("region")
           or os.getenv("AWS_DEFAULT_REGION", "us-west-2"))
    cp.set(section, "credential_process", shlex.join(cmd))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
      cp.write(f)
    return {"message": f"aws profile named {profile} was successfully "
                       f"{'added' if is_new else 'updated'} in {path}"}

  def _resource_group_path(self,
                           resource_group: str,
                           resource_group_id: str,
                           environment: str,
                           environment_id: str) -> str:
    """Build the resource-group jitAccess route.

    The route needs the environment id as well; it is read off the
    resolved resource group record rather than asked of the caller.
    """
    rg = self.duplo.load("resource_group").find(
        name=resource_group, id=resource_group_id,
        environment=environment, environment_id=environment_id)
    rgid = self._id_of(rg)
    env_id = ((rg.get("spec") or {}).get("environmentId")
              or rg.get("environmentId"))
    if not env_id:
      raise DuploError(
          f"Resource group '{resource_group or resource_group_id}' "
          "carries no environmentId to build the jitAccess route with")
    return (f"{self._workspace_base()}/environments/{quote_plus(env_id)}"
            f"/resource-groups/{quote_plus(rgid)}/aws/jitAccess")

  def _scope_id(self, name: str) -> str:
    """Resolve a scope name to its id within the workspace.

    Without a name the workspace's only AWS scope is used; anything
    else is ambiguous and the error lists the available scope names.
    """
    scopes = self.list()
    if name:
      wanted = name.strip().lower()
      for scope in scopes:
        if str(scope.get("name", "")).strip().lower() == wanted:
          return self._id_of(scope)
      available = ", ".join(s.get("name", "?") for s in scopes) or "none"
      raise DuploError(
          f"AWS scope '{name}' not found in the workspace. "
          f"Available: {available}", 404)
    if len(scopes) == 1:
      return self._id_of(scopes[0])
    available = ", ".join(s.get("name", "?") for s in scopes) or "none"
    raise DuploError(
        f"A scope name is required when the workspace has "
        f"{len(scopes)} AWS scopes. Available: {available}", 400)
