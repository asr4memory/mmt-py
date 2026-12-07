# Deployment scripts

Production runs the application as individual [podman](https://podman.io/)
containers, each created by a script in this directory. This is the current
production deployment method.

`docker/docker-compose.yml` is **dev only** — for spinning up the stack
locally to test the container images. Keep resource settings there in sync
with the production scripts so dev mirrors prod.

## Scripts

Each `create-*` script runs one container. Usage:

```
./create-mmt-app-celery TAG    # e.g. ./create-mmt-app-celery 1.4.2
```

`TAG` is the image tag to pull from `ghcr.io/asr4memory/mmt-app`. Three kinds
of tag exist, for that image and for the other three as well: a version such as
`2026.9.18`, which is published once and from then on always refers to the same
image; a commit hash, which is published for every build and is likewise fixed;
and `latest`, which follows the newest build of master and therefore moves.
Production uses a version.

The version tag of `mmt-app` is built from the git tag that `release.sh`
creates, so it holds exactly the released code. The ASR, NER and nginx images
have no release tag in git; their version tag is published by the first build
that carries a new version in `asr/VERSION`, `ner/pyproject.toml` or
`nginx/VERSION`, and later builds of the same version leave it as it is.

| Script | Container | Notes |
| --- | --- | --- |
| `create-mmt-app-web` | `mmt-app-web` | Django web app under gunicorn with 4 processes and 8 threads each. Capped at 1.5 GB RAM, published on the host port given by `$MMT_WEB_PORT`. |
| `create-mmt-app-celery` | `mmt-app-celery` | Celery worker with embedded beat (`--beat`) for the default queue. `--concurrency=2`, CPU weight 512, capped at 768 MB RAM + 512 MB swap. |
| `create-mmt-app-media` | `mmt-app-media` | Celery worker for the `media` queue: the web video and the waveform, which run ffmpeg over a whole file. `--concurrency=1`, so one of these tasks runs at a time. CPU weight 256, capped at 1 GB RAM + 512 MB swap. |
| `create-mmt-ner` | `mmt-ner` | NER service as a Celery worker that takes jobs from the `ner` queue one at a time. CPU weight 256, capped at 3 GB RAM. Publishes no port. |
| `create-mmt-asr` | `mmt-asr` | FastAPI ASR (whisperX) service. Needs the GPU (CDI), a `mmt-asr-spool` volume for its job queue, a `mmt-asr-models` volume for the model cache, and the media storage, the model registry file and the local model directory mounted read-only. Copied to the server and edited there: the host-specific values are shell variables at the top of the script, not environment variables. |
| `create-mmt-nginx` | `mmt-nginx` | Reverse proxy in front of the web app. Terminates TLS, serves the media files (see below) and has a maintenance mode. The image is `ghcr.io/asr4memory/mmt-nginx`, its tag is the version in `nginx/VERSION`. Published on `$MMT_HTTPS_PORT`, and on `$MMT_HTTP_PORT`, where it only redirects to HTTPS. |

The directory `podman/` holds Quadlet units for the same containers, plus the
database and Redis, as an alternative to the scripts (see "Quadlet units"
below).

No container has a CPU limit. The containers have CPU weights instead: a
container uses CPUs that are idle, and when containers compete for CPU, each
receives CPU time in proportion to its weight. The web app and nginx keep the
default weight of 1024, the default Celery worker has 512, and the media worker
and the NER service have 256 each.

The web app handles at most 32 requests at once, one per gunicorn thread.
Without the nginx container, every media transfer, download and upload chunk
holds one of the 32 threads while it is in progress.

To change an already-running container, stop and remove it, then re-run its
script:

```
podman stop mmt-app-celery && podman rm mmt-app-celery
./create-mmt-app-celery TAG
```

## Environment

Host-specific values are passed as environment variables so they stay out of
version control. Set them in the shell on the server before running a script
(the script aborts if a required variable is unset):

| Variable | Used by | Meaning |
| --- | --- | --- |
| `MMT_DATA_DIR` | `create-mmt-app-web`, `create-mmt-app-celery`, `create-mmt-app-media`, `create-mmt-nginx` | Host directory bind-mounted as the app's user files. |
| `MMT_WEB_PORT` | `create-mmt-app-web` | Host port the web app is published on. |
| `MMT_HTTP_PORT` | `create-mmt-nginx` | Host port for plain HTTP, which the proxy redirects to HTTPS on port 443. |
| `MMT_HTTPS_PORT` | `create-mmt-nginx` | Host port for HTTPS. |
| `MMT_TLS_DIR` | `create-mmt-nginx` | Host directory that holds the certificate chain as `fullchain.pem` and the private key as `privkey.pem`. |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | `create-mmt-ner` | The Redis URLs from the app's `env.list`, as seen from inside the NER container. |

## Periodic tasks

`CELERY_BEAT_SCHEDULE` in `app/mmt/settings/base.py` holds the periodic tasks, at
present the sweep that polls running transcription jobs every 60 seconds. Beat
runs embedded in the worker (`celery worker --beat`) rather than as a separate
process. Only `mmt-app-celery` is started with `--beat`, so there is exactly one
beat regardless of `--concurrency`, which adds pool processes only. The media
worker runs without `--beat`. The Celery manual does not recommend `--beat` for
production; the tradeoff is accepted while one worker node runs beat. A second
worker node started with `--beat` would start a second beat, and every periodic
task would then be sent twice.

## Media queue

`CELERY_TASK_ROUTES` in `app/mmt/settings/base.py` sends the web video and the
waveform tasks to the `media` queue, which only `mmt-app-media` consumes. The
other tasks, among them the duration, which reads only the file header, stay in
the default queue of `mmt-app-celery`. Start `mmt-app-media` before deploying
an app version with these routes; until it runs, the media tasks wait in the
queue.

The app reaches the ASR service at `ASR_API_URL` (see `env.list`). It reaches
the NER service through Redis: it sends the task `ner.extract` to the `ner`
queue, and the NER worker sends the result back to the app's worker as the task
`store_entities`. `CELERY_RESULT_BACKEND` holds the states of the NER tasks;
the app reads it for the exception of a failed task.
`ASR_API_URL` also switches the
transcription feature on: a deployment that runs no ASR service leaves the
variable unset, and the app then shows no transcription section on a file's page
and refuses a transcription request.

## ASR model cache

The ASR image contains no model weights (the diarization models are gated on
Hugging Face and must not be redistributed). Weights live in the
`mmt-asr-models` volume and are downloaded on first use. To download them
before the first job, run the prefetch command documented in
[`asr/README.md`](../asr/README.md) against the same volume.

## Media files

`mmt-nginx` sits in front of the web app and serves the media files from disk
instead of letting them pass through Django. The view still runs the same
permission check and then answers with an empty body and an `X-Accel-Redirect`
header naming a location that is `internal`, which nginx cannot be asked for
from outside. nginx serves the file, handling `Range` requests itself.

This is switched on by `X_ACCEL_LOCATION=/internal-media/` in `env.list`.
Without the variable the app serves the files itself, which is what
development and the test suite do.

Set the variable only once nginx is actually in front of the web app,
otherwise clients receive an empty `200` and no media. The order is:

1. Run `create-mmt-nginx TAG` and direct the HTTPS traffic to
   `$MMT_HTTPS_PORT` instead of `$MMT_WEB_PORT`.
2. Add `X_ACCEL_LOCATION=/internal-media/` to `env.list` and recreate the web
   container so it reads the variable.

The proxy configuration is `nginx/default.conf` in this repository.
It is copied into the `mmt-nginx` image; a change to the configuration is a new
image version. The user files directory is mounted read-only at
`/srv/user_files`, so it must be the same
host directory that `$MMT_DATA_DIR` names.

The nginx worker processes in the image run as uid 999, the uid of the app
user in the app image. The user files are readable by their owner and group
only (the production storage is a CIFS mount with `file_mode=0640` and
`dir_mode=0750`), and the official nginx image runs its workers as uid 101,
which cannot open them. Under rootless podman, both containers translate uid
999 to the same host uid, so the proxy reads the files as their owner.
The Quadlet units use a group-owned mount instead (see "User files on trove").

## TLS

`mmt-nginx` terminates TLS and forwards the requests to the web app over
plain HTTP, with the header `X-Forwarded-Proto: https`, from which Django
recognises the request as secure. Plain HTTP requests are answered with a
redirect to `https://` on port 443, so the proxy has to be reachable from
outside on the standard ports 80 and 443.

The certificate and the key are read from `$MMT_TLS_DIR`, mounted read-only at
`/etc/nginx/tls`. The nginx master process reads them as root inside the
container, which under rootless podman is the host user that runs podman, so
the files must be readable by that user. The Quadlet unit runs nginx as uid 999
instead (see "User files on trove"), so there the files must belong to uid 999
in the container:

```
podman unshare chown 999:999 ~/mmt/tls/fullchain.pem ~/mmt/tls/privkey.pem
```

A renewed certificate that the host user copies into the directory belongs to
the host user again and needs the same command. nginx reads the files only at
startup and on a reload; after a renewal of the certificate, reload it with:

```
podman exec mmt-nginx nginx -s reload
```

## Maintenance mode

While maintenance mode is on, the proxy answers every request with status
`503` and the maintenance page (`nginx/maintenance.html`), and forwards no
request to the web app. The web app and the workers keep running.

```
./mmt-maintenance on
./mmt-maintenance off
```

The script creates or removes the flag file `/srv/maintenance/enabled` in the
`mmt-nginx` container. nginx checks for the file on every request, so no reload
is needed. The file survives a restart of the container, but not its removal:
a recreated proxy container starts with maintenance mode off.

## Network

`mmt-nginx` and `mmt-app-web` are connected to the podman network `mmt`, and
the proxy reaches the web app as `mmt-app-web:8000`. The network has to exist
before either script runs; it is created once with `podman network create mmt`,
or by the Quadlet unit `podman/mmt.network`.

## Quadlet units

The files in `podman/` are [Quadlet](https://docs.podman.io/en/latest/markdown/podman-systemd.unit.5.html)
units. At `systemctl --user daemon-reload`, podman generates a systemd service
from each of them, so systemd starts, restarts and orders the containers.
podman 5.0 or later is required.

| Unit | Container | Notes |
| --- | --- | --- |
| `mmt.network` | | The network `mmt`, on which all containers reach each other by container name. |
| `mmt-mariadb.container`, `mmt-mariadb.volume` | `mmt-mariadb` | MariaDB 11 with its data in the volume `mmt-mariadb`. |
| `mmt-redis.container`, `mmt-redis.volume` | `mmt-redis` | Redis 8 with its data in the volume `mmt-redis`. |
| `mmt-app-web.container` | `mmt-app-web` | As `create-mmt-app-web`, but publishes no port. |
| `mmt-app-celery.container` | `mmt-app-celery` | As `create-mmt-app-celery`. |
| `mmt-app-media.container` | `mmt-app-media` | As `create-mmt-app-media`. |
| `mmt-ner.container` | `mmt-ner` | As `create-mmt-ner`. |
| `mmt-nginx.container` | `mmt-nginx` | As `create-mmt-nginx`, but published only on a loopback port for the front proxy (see "Several instances on one host"). |
| `mmt-asr.container`, `mmt-asr-spool.volume`, `mmt-asr-models.volume` | `mmt-asr` | As `create-mmt-asr`. Runs on the GPU host, not on the app host, and is not on the network `mmt`. |

A unit that references the network or a volume starts after it. The app units
start after the database and Redis, which report themselves as started only
once their health check passes (`Notify=healthy`), and the proxy starts after
the web app.

Quadlet does not read environment variables, so the host-specific values are
written into the units: the image tags, the host ports of the proxy, the user
files directory `~/mmt/user_files`, the TLS directory `~/mmt/tls`, and for the
ASR service its host port, the media storage, the model registry and the local
model directory.
Adjust them on the host. The Celery workers have fixed host names, because
systemd would replace the `%h` in their worker names with the home directory.

Installation, as the user that runs the containers:

1. Create `~/mmt/app.env` with the content of `env.list` (see "Secrets") and
   `DATABASE_HOST=mmt-mariadb`, `DATABASE_USER=mmt`, `redis://mmt-redis/0`
   as `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND`, and
   `CACHE_URL=redis://mmt-redis/1`. If an ASR service is deployed, set
   `ASR_API_URL=http://<asr-host>:8001`, where `<asr-host>` is the name or
   address of the GPU host.
2. Create `~/mmt/mariadb.env` with `MARIADB_ROOT_PASSWORD` and
   `MARIADB_PASSWORD`; the latter is the same as `DATABASE_PASSWORD` in
   `app.env`. MariaDB reads both only when it initialises an empty volume.
3. Create `~/mmt/user_files` and `~/mmt/tls`, the latter with the certificate
   chain as `fullchain.pem` and the private key as `privkey.pem`. Give both
   to uid 999 in the container with
   `podman unshare chown -R 999:999 ~/mmt/user_files ~/mmt/tls`. If the user
   files are on trove, `~/mmt/user_files` is a symlink instead (see "User
   files on trove").
4. Copy the files in `podman/` to `~/.config/containers/systemd/` and run
   `systemctl --user daemon-reload`.
5. Run `loginctl enable-linger` once, so that the services start at boot
   without a login session.
6. Set up the front proxy, if it does not run yet (see "Several instances on
   one host").
7. Start the containers with
   `systemctl --user start mmt-nginx mmt-app-celery mmt-app-media mmt-ner`;
   the units they depend on start first.

Installation of the ASR service, as the user that runs it on the GPU host:

1. Install the NVIDIA Container Toolkit and generate the CDI specification, so
   that `AddDevice=nvidia.com/gpu=all` finds the GPU.
2. Create `~/mmt/asr.env` with `HF_TOKEN`, the token for the gated diarization
   models. An empty value disables diarization.
3. Place the model registry and the local model directories at the paths in
   `mmt-asr.container`, and mount the media storage of the app host at the
   media path in the unit.
4. Copy `mmt-asr.container`, `mmt-asr-spool.volume` and
   `mmt-asr-models.volume` to `~/.config/containers/systemd/`, run
   `systemctl --user daemon-reload` and `loginctl enable-linger`, and start the
   container with `systemctl --user start mmt-asr`.

To deploy a new image version, change the tag in the unit, run
`systemctl --user daemon-reload` and restart the service.

## User files on trove

On the server, the user files are on the CIFS share `ohd-av` on
`trove.storage.fu-berlin.de`, which the host mounts at boot. The package
`cifs-utils` must be installed. `/etc/fstab`:

```
//trove.storage.fu-berlin.de/ohd-av/ohd_mmt /mnt/trove.storage.fu-berlin.de/ohd-av/ohd_mmt cifs credentials=/etc/cifs-trove.credentials,uid=root,gid=trove,file_mode=0660,dir_mode=0770,vers=3.0,noserverino,x-systemd.mount-timeout=30 0 0
```

`/etc/cifs-trove.credentials` belongs to root, has mode `0600` and contains
`username=`, `password=` and `domain=`. The server rejects SMB versions above
3.0. The entry has no `nofail`, so the share is mounted before
`remote-fs.target`, and the lingering user managers, which start the
containers, start only after it.

All files on the mount belong to host root and the group `trove`. Each user
that runs an instance is a member of `trove` (`usermod -aG trove <user>`,
followed by `systemctl restart user@<uid>`). `~/mmt/user_files` is a symlink to
the instance's directory on the share: `ohd_mmt/data` for production,
`ohd_mmt/data-staging` for staging.

Inside a container, the files appear as `nobody:nogroup`, because the host ids
are not mapped into the user namespace; the kernel still checks access against
the host group. `GroupAdd=keep-groups` passes the host user's supplementary
groups, including `trove`, to the container process. The app containers start
directly as uid 999 and keep them. The official nginx image starts as root and
calls `initgroups()` when it starts the worker processes as uid 999, which
removes `trove`; `mmt-nginx.container` therefore starts nginx as uid 999
(`User=999:999`), with a writable tmpfs on `/run` for the pid file. The ports
8080, 8443 and 8444 need no root privileges.

## Several instances on one host

Production and staging run on the same host, each under its own user (for
example `mmt` and `mmt-staging`), and each with the complete set of Quadlet
units from `podman/`. Container names, networks, volumes and `~/mmt` belong to
the user, so the units are the same for both instances, except for the host port
in `mmt-nginx.container`. Each instance has its own `app.env`, with its own
domain in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`, its own certificate in
`~/mmt/tls`, and its own database, Redis and user files.

Only one process can listen on the ports 80 and 443. A front proxy, which runs
as a third user (`front-proxy`), listens on both and forwards each connection to
the instance its domain belongs to. It does not decrypt HTTPS: it reads the
domain from the server name (SNI) in the TLS handshake and forwards the
encrypted connection to the loopback port of that instance, so the certificates
and all HTTP settings stay in the `mmt-nginx` of each instance. Plain HTTP is
answered with a redirect to HTTPS.

Since the connections reach `mmt-nginx` from the front proxy, the front proxy
sends the client address first, in a
[PROXY protocol](https://www.haproxy.org/download/1.8/doc/proxy-protocol.txt)
header. `mmt-nginx` reads that header on port 8444 and uses the client address
for its log and the `X-Forwarded-For` header. It trusts the header from any
sender, so port 8444 must be published only on a loopback address. Port 8443
accepts TLS without the header, for a deployment without the front proxy.

| Instance | User | Host port in `mmt-nginx.container` |
| --- | --- | --- |
| Production | `mmt` | `PublishPort=127.0.0.1:10443:8444` |
| Staging | `mmt-staging` | `PublishPort=127.0.0.1:10444:8444` |

The domains and ports are listed in `front-proxy/nginx.conf`. The files in
`front-proxy/` are not in `podman/`, so that they are not installed for the
instance users.

Installation of the front proxy, as the user `front-proxy`:

1. Copy `front-proxy/nginx.conf` to `~/front-proxy/nginx.conf` and enter the
   domains and loopback ports of the instances.
2. Copy `front-proxy/front-proxy.container` to `~/.config/containers/systemd/`
   and run `systemctl --user daemon-reload`.
3. Run `loginctl enable-linger` once.
4. Allow rootless containers to listen on the ports 80 and 443 by setting the
   sysctl `net.ipv4.ip_unprivileged_port_start` to 80 or lower.
5. Start the proxy with `systemctl --user start front-proxy`.

After a change to `nginx.conf`, run `podman exec front-proxy nginx -s reload`.

## Secrets

The scripts expect an `env.list` file in the working directory on the server
(passed via `--env-file`). It holds secrets and is **not** committed.
