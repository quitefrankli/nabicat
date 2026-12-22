# NabiCat

![cat ico](web_app/static/nabicat.png)

A cozy collection of misc web apps [visit](https://nabicat.site)

## Setup

### Env

create a `.env` file in the root of the project with the following content:

* `FLASK_SECRET_KEY` - can be any random 24 char str
* `LLM_PROVIDER` (optional) - which backend serves LLM features: `meridian` (default), `codex` or `bedrock`. App code only talks to `web_app.llm`, so providers are interchangeable.

### Python and system dependencies

* install [uv](https://docs.astral.sh/uv/getting-started/installation/); it manages the pinned Python version and project environment
* install Redis and Deno (server setup provisions these)
* install `ffmpeg`
* install `terraform`

## Running

```bash
uv sync --locked
uv run --locked server --debug

# Use the shared environment for API client commands as well
uv run --locked api-helper --help
uv run --locked api-helper login
uv run --locked api-helper ls
```

`uv run server` and `uv run api-helper` are project console scripts, installed by
`uv sync`. The existing `python -m web_app` and `python scripts/api_helper.py`
forms still work. Run these commands from the repository root.

Production installs use `uv sync --locked --no-dev`; development and production
checkouts each have their own `.venv`. Do not synchronize a running production
environment manually: `update_server.sh` stops services before replacing dependencies
and restores the previous locked environment if deployment fails.

## Testing

Run unit tests from the development checkout:

```bash
uv run --locked pytest tests/unit -q -m "not ffmpeg"
```

Tests supply their own secret key; no `FLASK_SECRET_KEY` environment variable is
needed. CI also runs the integration tests. Keep tests narrowly scoped on the
production host.

### Playwright UI Tests

```bash
uv sync --locked
uv run --locked playwright install
sudo .venv/bin/playwright install-deps
uv run --locked pytest tests/ui/ # run ui tests in headless mode

# to see whats actually being tested
# uv run --locked pytest tests/ui/ --headed --slowmo 500
```


## Cloud Setup

run client side setup

`source setup_server.sh && run_client_side`

The server runs on Oracle Cloud (OCI); the infrastructure lives in `terraform/oci`.

The setup ends by printing the server's own public key. Add it to the repository as a
[deploy key](https://github.com/quitefrankli/nabicat/settings/keys) without write access,
so the server can download the code but not change it. Your own key never goes on the
server; you still log in with it over SSH.

register the generated ip address with your domain name
`export SERVER_IP_ADDR=$(terraform -chdir=terraform/oci output server_ip_addr | sed 's/\"//g')`

it may take a while for the ip to be associated with the domain, but once it's done run the final step.
Make sure to replace the email with your own for certbot

`ssh nabicat.site -t "ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null && sudo install -d -o \$USER -g \$USER /srv/nabicat && git clone git@github.com:quitefrankli/nabicat.git /srv/nabicat && ln -s /srv/nabicat ~/nabicat && cd /srv/nabicat && source setup_server.sh && CERTBOT_EMAIL=your@email.com run_server_side"`


### Systemd Services

`update_server.sh` generates and manages the long-running services plus a
templated oneshot service for scheduled jobs:

* `nabicat.service` — the gunicorn web app
* `nabicat-keyholder.service` — holds the data key for encrypted data
* `meridian.service` — the Meridian LLM proxy (one of the interchangeable LLM providers)
* `nabicat-scheduled-job@.service` — runs one host-local job under the app user
* `nabicat-deploy@.service` / `nabicat-deploy-patch@.service` — one deployment, started by the update API

The web app, key-holder and scheduled jobs run as the unprivileged `nabi` user:
it can read the checkout (`/srv/nabicat`) and `.env` but not change them, has no
sudo, and keeps its data in `/home/nabi/.nabicat`. A polkit rule lets it start
only the deployment units, which run `update_server.sh` as the deploy account
that owns the checkout. Meridian also runs as the deploy account, because it
uses that account's `claude` login.

The `nabicat-backup`, `nabicat-cookie-keepalive` and
`nabicat-download-health-check` timers invoke that template; their schedules and
locking are specified in `openspec/specs/scheduled-jobs/spec.md`.

```bash
sudo systemctl status nabicat meridian
systemctl list-timers 'nabicat-*'

# Run a job immediately when needed
sudo systemctl start nabicat-scheduled-job@backup.service
```

### One-off maintenance jobs

Data backfills and similar one-off fixes run through the admin API rather than
over SSH (see `openspec/specs/maintenance-jobs/spec.md`).

```bash
uv run --locked api-helper maintenance                  # list jobs
uv run --locked api-helper maintenance <job>            # dry run
uv run --locked api-helper maintenance <job> --apply    # make changes
```

### Logs

stdout is captured by journald

```bash
journalctl -u nabicat -f      # for stdout/stderr from update_server.sh bash script
journalctl -u meridian -f     # live meridian logs
journalctl -u 'nabicat-scheduled-job@*' --since today
sudo tail -f /home/nabi/.nabicat/data/logs/web_app.log  # structured web and scheduled-job events
```

### Claude Login (first-time Meridian setup)

Meridian proxies requests to the `claude` CLI, which needs to be authenticated once on the server as the deploy account that ran `setup_server.sh` (the service runs as that account):

```bash
claude login
sudo systemctl restart meridian
```


### Misc

to bring down the server

`terraform -chdir=terraform/oci destroy`

## Updating Server

Push changes to `main`; CI deploys after tests pass. To deploy the tip of `main`
without waiting for tests, push a `deploy-now/<name>` tag on it. Alternatively:

* Run `uv run --locked api-helper update` from the development checkout. This only
  asks the server to pull `main`: patch deployments of local commits are disabled
  (`deployment_patches_enabled` in `web_app/config.py`) because they would let the
  web app deploy unreviewed code as the deploy account.
* Run `bash update_server.sh` from the production checkout on the server.

Deployment rules, verification, rollback, version display and the daily
`Update yt-dlp` workflow are specified in `openspec/specs/deployment/spec.md`.

## Renewing Cert

Renewal is automatic. `setup_server.sh` installs certbot via apt, which ships a `certbot.timer` systemd unit that runs `certbot renew` twice daily. Pre/post hooks (stop/start nginx) are stored in `/etc/letsencrypt/renewal/nabicat.site.conf` and run on each renewal.

To verify:

```bash
systemctl list-timers certbot.timer
sudo certbot renew --dry-run
```

To force a manual renewal:

```bash
sudo certbot renew --force-renewal
```
