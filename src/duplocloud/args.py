import argparse
import logging
from .argtype import (
    Arg,
    YamlAction,
    JsonPatchAction,
    DataMapAction,
    MetadataAction,
    StdinTextAction,
    ALLOWED_METADATA_TYPES,
)
from .commander import available_resources, available_formats, VERSION

# the global args for the CLI

HOME_DIR = Arg('homedir', '--home-dir',
            help='The home directory for duplo configurations',
            env='DUPLO_HOME')
"""Home Directory

Defaults to users home directory at `$HOME/.duplo`
This is where the cli will look by default for the config and cache as well.
"""

CACHE_DIR = Arg('cachedir', '--cache-dir',
            help='The cache directory for saved credentials.',
            env='DUPLO_CACHE')
"""Cache Directory

Defaults to `$HOME/.duplo/cache`. This is where the cli will store the cached credentials. Sometimes you may need to delete this directory to clear out old credentials. Simply type `duploctl` and this will print where the cache is currently stored.
"""

LOGLEVEL = Arg('log-level', '--loglevel', '-L',
            help='The log level to use.',
            default='INFO',
            env='DUPLO_LOG_LEVEL',
            choices=list(logging._nameToLevel.keys()))

CONFIG = Arg('configfile', '--config-file',
            help='The path to the duploctl configuration file.',
            env='DUPLO_CONFIG')

CONTEXT = Arg("context", "--ctx",
              help='Use the specified context from the config file.',
              env='DUPLO_CONTEXT')

HOST = Arg('host', '-H',
            help='The URL to specified Duplo portal.',
            env='DUPLO_HOST')

TOKEN = Arg('token', '-t',
            help='The token to authenticate with DuploCloud Portal API.',
            env='DUPLO_TOKEN')

TENANT = Arg("tenant", "-T",
             help='The tenant name',
             env='DUPLO_TENANT')
"""Tenant Name

Scopes the command into the specified tenant. In the background the TENANT_ID is discovered using this name. So if TENANT_ID is set, this is ignored. Often times this is set as an environment variable so you don't have to choose the tenant each and every command. This can also be set in the config file within a context.
"""

TENANT_ID = Arg("tenantid", "--tenant-id", "--tid",
             help='The tenant id',
             env='DUPLO_TENANT_ID')
"""Tenant ID

Scopes the command into the specified tenant. This is the internal id of the tenant. If this is set, TENANT name argument is ignored.
"""

PLAN = Arg("plan", "-P",
            help='The plan name.',
            env='DUPLO_PLAN')
"""Plan Name

Scopes the command to a specific infrastructure plan.
"""

BODY = Arg("file", "-f", "--cli-input",
            help='A file to read the input from',
            type=argparse.FileType('r'),
            action=YamlAction)
"""File Body

This is the file path to a file with the specified resource's body within. Each Resource will have its own schema for the body. This is a YAML/JSON file that will be parsed and used as the body of the request. View the docs for each individual resource to see the schema for the body.
"""

DATAMAP = Arg("fromfile","--from-file", "--from-literal",
            help='A file or literal value to add to the data map',
            action=DataMapAction)

DRYRUN = Arg("dryrun", "--dry-run",
            help='Do not submit any changes to the server, just print the data to the console.',
            type=bool,
            action='store_true')

ARN = Arg("aws-arn", "--arn",
           help='The aws arn',
           default=None)

INTERACTIVE = Arg("interactive","-I",
              help='Use interactive Login mode for temporary tokens. Do not use with --token.',
              type=bool,
              action='store_true')

HEADLESS = Arg("headless","--no-browser",
              help='Log in without a browser by pasting back the redirect url. Implies interactive login.',
              type=bool,
              action='store_true',
              env='DUPLO_HEADLESS')
"""Headless Login

For machines with no browser, like a remote host over ssh or a container. The
login url is printed to stderr, the user opens it in a browser anywhere, and
pastes the url the browser was redirected to back into the terminal. The token
is parsed out of that url and cached like any other interactive login. This
implies `--interactive` so `--headless` alone is enough.
"""

HEADLESS_PORT = Arg("headless-port","--headless-port",
              help='Listen on this port for the headless login callback instead of prompting for a pasted url. Requires the port to be forwarded, e.g. ssh -L. Implies --headless.',
              type=int,
              env='DUPLO_HEADLESS_PORT')
"""Headless Callback Port

Turns the headless login into a relay instead of a copy/paste. The callback
server listens on this fixed port on the remote machine and the login url
points the browser at `http://localhost:<port>`, so with the port forwarded
(`ssh -L 56789:localhost:56789 remotehost`) the redirect reaches duploctl and
the login completes without pasting anything.
"""

HEADLESS_BIND = Arg("headless-bind","--headless-bind",
              help='Interface the headless callback listens on. Defaults to loopback, which is all an ssh forwarded port needs. Use 0.0.0.0 inside a container whose port is published.',
              env='DUPLO_HEADLESS_BIND')
"""Headless Callback Interface

Which interface `--headless-port` binds. It defaults to loopback because the
callback port is fixed and publicly documented: bound to every interface,
anything that can reach the machine on that port during the login window can
hand duploctl a token of its choosing, and the CORS header on the response
does not prevent that. An `ssh -L` tunnel delivers to loopback, so the default
covers the common case. A container needs `0.0.0.0`, because a published port
(`docker -p`) is delivered to the container ip rather than to loopback.
"""

ISADMIN = Arg("admin","--isadmin",
              help='Request admin access when using interactive login.',
              type=bool,
              action='store_true')

NOCACHE = Arg("no-cache","--nocache",
              help='Do not use cache credentials.',
              type=bool,
              action='store_true')

AUTH_COOLDOWN = Arg("auth-cooldown", "--auth-cooldown",
              help='Enable auth cooldown to prevent duplicate browser login prompts (e.g. "true" for 60m default, or "30m", "2h" for custom).',
              env='DUPLO_AUTH_COOLDOWN',
              default=None)

BROWSER = Arg("web-browser","--browser",
              help='The desired web browser to use for interactive login',
              env='DUPLO_BROWSER',
              choices=[
                'chrome', 'chromium', 'firefox', 'safari', 'epiphany',
                'edge', 'opera', 'konqueror', "kfm", 'w3m', 'lynx'
              ])
"""Web Browser

This is the browser of choice to use for interactive login. This is simply using the python [webbrowser](https://docs.python.org/3/library/webbrowser.html) module to open the browser. If you don't have a browser installed, you can use `w3m` or `lynx` for a text based browser.
"""

CI = Arg("ci", "--ci",
          help='The CI provider running duploctl, sent as the X-Duplo-CI header.',
          env='DUPLO_CI')
"""CI Provider

Names the CI provider running duploctl. When set, every request to DuploCloud carries an `X-Duplo-CI` header with this value, lowercased. The official DuploCloud CI integrations set this for you: `github` (GitHub Actions), `bitbucket` (Bitbucket pipe), `circleci` (CircleCI orb) and `gitlab` (GitLab CI templates). When unset, no header is sent.
"""

WAF = Arg("waf", "--waf",
          help='A secret sent as the X-Duplo-Waf header for the DuploCloud WAF.',
          env='DUPLO_WAF')
"""WAF Secret

An optional per-customer secret sent as the `X-Duplo-Waf` header on every request to DuploCloud, so the portal's WAF can allow your pipelines through. Keep it in your pipeline's secret store (GitHub secrets, Bitbucket secured variables, CircleCI contexts, GitLab masked variables) and set up the WAF value with DuploCloud. The value is never logged. When unset, no header is sent.
"""

OUTPUT = Arg("output", "-o",
              help='The output format',
              default='json',
              env='DUPLO_OUTPUT',
              choices=available_formats())

QUERY = Arg("query", "-q",
            help='The jmespath query to run on a result')

PATCHES = Arg("patches", "--add", "--remove", "--copy", "--replace", "--test", "--move",
              help='The json patch to apply',
              action=JsonPatchAction)

VERSION = Arg("version", "--version",
              action='version',
              version=f"%(prog)s {VERSION}",
              type=bool)

EXCLUDE = Arg("exclude", '--exclude',
              action='append',
              help='Exclude from the command')

# The rest are resource level args for commands
SERVICE = Arg('service',
              help='The service to run',
              choices=available_resources())

COMMAND = Arg('command',
             help='The subcommand to run')

# generic first positional arg for resource name
NAME = Arg("name",
            nargs='?',
            help='The resource name')

DISTRIBUTION_ID = Arg("distribution_id",
            nargs='?',
            help='The distribution id')

IMAGE = Arg("image",
            nargs='?',
            help='The image to use')

S3BUCKET = Arg("bucket",
            help='The s3 bucket to use')

S3KEY = Arg("key",
            help='The s3 key to use')

CONFIG_KEY = Arg("key",
            help='The config context key to operate on')

CONFIG_VALUE = Arg("value",
            help='The value to set for the config key')

HEALTH_CHECK_URL = Arg("health-check-url", "--health-check-url",
            help='The health check URL')

TO_REVISION = Arg("revision", "--to-revision",
            help='The revision to rollback to',
            type=int)

CONTAINER_PORT = Arg("container-port", "--container-port",
            help='Container port')

CONTAINER = Arg("container", "--container", "-C",
            help='The container name')

CONTAINER_IMAGE = Arg("container-image", "--container-image",
            help='a key and value to set as a side-car container name and image',
            action='append',
            nargs=2,
            metavar=('key', 'value'))

INIT_CONTAINER_IMAGE = Arg("init-container-image", "--init-container-image",
            help='a key and value to set as an init container name and image',
            action='append',
            nargs=2,
            metavar=('key', 'value'))

EXTERNAL_PORT = Arg("external-port", "--external-port",
            help='The external port')

PROTOCOL = Arg("protocol", "--protocol",
            help='The protocol',
            choices=['http','https','tcp','udp','tls'])

LOAD_BALANCER_TYPE = Arg("lb-type", "--lb-type",
            help='The type of load balancer. Valid options are [applicationlb, k8clusterip, k8nodeport, networklb, targetgrouponly].',
            choices=['applicationlb', 'k8clusterip', 'k8nodeport', 'networklb', 'targetgrouponly'])

LOAD_BALANCER_VISIBILITY = Arg("visibility", "--visibility",
            help='The visibility of load balancer. Valid options are \"public\" or \"private\".  Default is public.',
            choices=['public', 'private'],
            default = 'public')

LOAD_BALANCER_MODE = Arg("mode", "--mode",
            help='The mode of load balancer. Valid options are \"docker-mode\" or \"native-app\".  Default is docker-mode.',
            choices=['docker-mode', 'native-app'],
            default = 'docker-mode')

SERVICEIMAGE = Arg("serviceimage", "-S",
            help='takes two arguments, a service name and an image:tag',
            action='append',
            nargs=2,
            metavar=('service', 'image'))

SETVAR = Arg("setvar", "-V",
            help='a key and value to set as an environment variable',
            action='append',
            nargs=2,
            metavar=('key', 'value'))

STRATEGY = Arg("strategy", "-strat",
            help='The merge strategy to use. Valid options are \"merge\" or \"replace\".  Default is merge.',
            choices=['merge', 'replace'],
            default = 'merge')

DELETEVAR = Arg("deletevar", "-D",
            action='append',
            help='a key to delete from the environment variables')

METADATA = Arg(
    "metadata", "--metadata",
    action=MetadataAction,
    help=(
        "A typed key-value metadata entry: --metadata <key> <type> <value> "
        f"(repeatable). Type must be one of: "
        f"{', '.join(sorted(ALLOWED_METADATA_TYPES))}."
    ),
)
"""Metadata Entry

Repeatable flag that appends a ``(key, type, value)`` tuple. Used by commands
such as ``tenant set_metadata`` to create typed metadata entries.

Example:
  ```sh
  duploctl tenant set_metadata -T myenv \\
    --metadata featureFlag text enabled \\
    --metadata dashboard url https://internal.example.com
  ```
"""

DELETES = Arg("deletes", "--delete",
              action='append',
              help='A key to delete (repeatable).')
"""Delete Key

Repeatable flag that collects key names to delete. Used alongside
:data:`METADATA` by commands such as ``tenant set_metadata``.

Example:
  ```sh
  duploctl tenant set_metadata -T myenv --delete featureFlag
  ```
"""

SCHEDULE = Arg("schedule","-s",
               help='The schedule to use')

CRONSCHEDULE = Arg("cronschedule",
               help='The schedule to use')

ENABLE = Arg("enable","-y",
              help='Enable or disable the feature',
              type=bool,
              action=argparse.BooleanOptionalAction)

MIN = Arg("min", "-m",
          help='The minimum number of replicas',
          type=int)

MAX = Arg("max", "-M",
          help='The maximum number of replicas',
          type=int)

REPLICAS = Arg("replicas", "-r",
               help = 'Number of replicas for service',
               type = int)

WAIT = Arg("wait", "-w",
           help='Wait for the operation to complete',
           type=bool,
           action='store_true')

FORCE = Arg("force", "--force",
            help='Force the operation, bypassing safety guards such as delete protection',
            type=bool,
            action='store_true')

STREAM = Arg("stream", "--stream",
             help='Stream the response (follow live output until complete)',
             type=bool,
             action='store_true')

STREAMING = Arg("streaming", "--streaming",
                help='Force the streaming (SSE) send endpoint regardless of '
                     'the agent\'s advertised streaming support.',
                type=bool,
                action='store_true')

VALIDATE = Arg("validate", "--validate",
               help='Validate body inputs against the SDK model schema.',
               type=bool,
               action='store_true',
               env='DUPLO_VALIDATE')

WAIT_TIMEOUT = Arg("wait_timeout", "--wait-timeout", "--timeout",
               help = 'Wait timeout for the operation to complete',
               type = int)

ALL = Arg("all", "--all",
           help='Boolean flag to select all. Defaults to False.',
           type=bool,
           action='store_true')

SIZE = Arg("size",
           help='The instance size to use')

SAVE_SECRET = Arg("save-secret", "--save",
                 help='Save the secret to secrets manager.',
                 type=bool,
                 action='store_true')

PASSWORD = Arg("password",
                help='The password to use')

INTERVAL = Arg("interval",
                help='The monitoring interval to use',
                type=int,
                choices=[1, 5, 10, 15, 30, 60])

IMMEDIATE = Arg("immediate", "-i",
                help='Apply the change immediately',
                type=bool,
                action='store_true')

TARGET = Arg("target", "--target-name",
             help='The target name to use')

TARGETS = Arg("targets", "--targets",
             nargs='+',
             help='The list of targets')

TIME = Arg("time", "--time",
           help='The time to use')

TITLE = Arg("title", "--title",
            help= "The Title for ticket",
            required=True)

ID = Arg("id", "--id",
         help="The resource id. When provided, the resource is fetched "
              "directly by id and the name lookup is skipped.",
         required=False,
         default=None)

AGENTNAME = Arg("agent_name", "--agent_name", "--agent",
                help= "AI Agent name to be used to process the ticket. Either --agent_id or --agent_name is required; --agent_id is preferred.",
                required=False,
                default=None)

AGENTID = Arg("agent_id", "--agent_id", "--aid",
              help= "AI Agent ID to be used to process the ticket. Skips the agent name lookup when provided.",
              required=False,
              default=None)

SCOPENAME = Arg("scope_name", "--scope_name", "--scope",
                help="AI HelpDesk scope name.",
                required=False,
                default=None)

SCOPEID = Arg("scope_id", "--scope_id", "--sid",
              help="AI HelpDesk scope ID. Skips the scope name lookup when provided.",
              required=False,
              default=None)

PERSONANAME = Arg("persona_name", "--persona_name", "--persona",
                  help="AI HelpDesk persona name.",
                  required=False,
                  default=None)

PERSONAID = Arg("persona_id", "--persona_id",
                help="AI HelpDesk persona ID. Skips the persona name lookup when provided.",
                required=False,
                default=None)

KEY = Arg("key", "--key",
          help="The key of a single metadata entry or secret.",
          required=False,
          default=None)

WORKSPACE = Arg("workspace", "--workspace", "--wksp", "-W",
                help="AI HelpDesk workspace name. Resolved to a workspace id "
                     "via the workspaces lookup.",
                env='DUPLO_WORKSPACE')

WORKSPACEID = Arg("workspace_id", "--workspace-id", "--wksp-id",
                  help="AI HelpDesk workspace id. Skips the workspace name "
                       "lookup when provided.",
                  env='DUPLO_WORKSPACE_ID')

ENVIRONMENT = Arg("environment", "--environment", "--env", "-E",
                  help="AI HelpDesk environment name. Resolved to an "
                       "environment id via the environments lookup.")

ENVIRONMENTID = Arg("environment_id", "--environment-id", "--env-id",
                    help="AI HelpDesk environment id. Skips the environment "
                         "name lookup when provided.")

RESOURCEGROUP = Arg("resource_group", "--resource-group", "--rg", "-G",
                    help="AI HelpDesk resource group name. Resolved to a "
                         "resource group id via the resource groups lookup.")

RESOURCEGROUPID = Arg("resource_group_id", "--resource-group-id", "--rg-id",
                      help="AI HelpDesk resource group id. Skips the resource "
                           "group name lookup when provided.")

TICKET_STATUS = Arg("status", "--status",
                    help="The ticket status to set.",
                    choices=["open", "inProgress", "waitingForUserInput",
                             "waitingForUserAgent", "closed"],
                    required=False,
                    default=None)

TICKET_DISPOSITION = Arg("disposition", "--disposition",
                         help="The ticket disposition. Required when closing "
                              "a ticket.",
                         choices=["resolved", "unResolved"],
                         required=False,
                         default=None)

MESSAGE = Arg("message", "--content", "--msg", "--message", "-f",
              action=StdinTextAction,
              required=False,
              default=None,
              help="The message to send to the AI agent. Pass text inline "
                   "(--content 'hello') or read from stdin with '-f -' "
                   "(e.g. 'echo hello | duploctl ticket send_message -f -'). "
                   "Read from a file with '-f - < message.txt'.")

HELPDESK_ORIGIN = Arg("helpdesk_origin", "--helpdesk-origin", "--origin",
                      help="The helpdesk origin to use for the ticket",
                      required=False,
                      default=None)

DAYS = Arg("days",
            help='The days to use',
            type=int)

CONTENT_DIR = Arg('content', '--content-dir',
            help='The content directory for a website.',
            default='dist',
            env='DUPLO_CONTENT')

SSM_PARAM_TYPE = Arg("parametertype", "-ptype",
            help='The type of parameter to create',
            choices=['String', 'StringList', 'SecureString'],
            default='String')

CONTENT = Arg('parametervalue', '-pval', '-val', '--value',
            help='Arbitrary text to add as the content of some secret or configuration paramater.')

SHOW_SENSITIVE = Arg('showsensitive', '-show',
            help='Return sensitive values to output. WARNING - ENABLING THIS SETTING MAY DISPLAY SENSITIVE DATA TO STDOUT/LOG FILES',
            type=bool,
            action='store_true')

BATCH_QUEUE = Arg("queue", "-BQ", "-bq", "--batch-queue",
             help='The name of a Batch Queue',
             env='DUPLO_BATCH_QUEUE')

ALLOCATION_TAGS = Arg("allocationtags",
             help='Allocation tag used to specify custom allocation rules')

RESOURCE_TYPE = Arg("resource_type", "--type",
            help='Filter by cloud resource type number (e.g. 17 for ECR)',
            type=int,
            default=None)
