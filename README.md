# Dehleez

[![CI](https://github.com/aary-g/DEHLEEZ/actions/workflows/ci.yml/badge.svg)](https://github.com/aary-g/DEHLEEZ/actions/workflows/ci.yml)

**A shared, signed record of a rented home's condition, from move-in to deposit refund.**

*Dehleez* (दहलीज़) means "threshold". Tenants and landlords argue over deposits because neither side has a record the other agreed to. Dehleez gives them one. Both sides record each room with notes and photos, settle disagreements and sign the same version. At move-out they compare, agree on deductions one by one, and print a report.

<p>
  <img src="docs/screenshots/comparison.png" width="260" alt="A sink at move-in and move-out side by side, with a proposed deduction to accept or dispute">
  <img src="docs/screenshots/tenancy.png" width="260" alt="A tenancy page linking to both inspections, the comparison, the report and the history">
  <img src="docs/screenshots/history.png" width="260" alt="The history page after a check that found no changes">
</p>

## Features

- **Two-party tenancies.** One tenant and one landlord, joined through a single-use link that expires after 72 hours.
- **Room-by-room checklist.** Changes save as you go, and the forms still work without JavaScript.
- **Clean photos.** Uploads are checked by decoding them, stripped of all metadata (including GPS) and hashed with SHA-256 as stored.
- **Review and signing.** Either side can dispute an item. A record is final only when both have signed the same version.
- **Move-out comparison.** The move-out starts as a copy of the signed move-in checklist and is shown next to it.
- **Deductions.** The landlord proposes amounts, and the tenant accepts or disputes each one. The refund updates as they do.
- **Tamper-evident history.** Every change is a link in a hash chain. "Verify record" checks the chain, photos, contents, signatures and deductions.
- **Printable report.** It carries the history hash, so a saved copy can be checked against the app later.
- **Private by default.** Every page needs sign-in unless marked public. Someone outside the tenancy gets a 404, for photos too.

## Quick start

You need [Docker](https://docs.docker.com/get-docker/).

```sh
git clone https://github.com/aary-g/DEHLEEZ.git
cd DEHLEEZ
docker compose up --build -d --wait
```

Open <http://localhost:8000> and choose **Try the demo**. You get a finished tenancy with fake data and can switch between tenant and landlord.

To go through the whole process with two accounts, add the sample users:

```sh
docker compose exec web python manage.py seed_demo
```

Sign in as `tenant@example.com` and, in a private window, as `landlord@example.com`. The password is `threshold-demo`. They share a finished tenancy and one still in draft. `outsider@example.com` belongs to neither and sees nothing.

## How a record becomes final

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Submitted: either side submits
    Submitted --> Draft: either side reopens
    Submitted --> Signed: both sign the same hash
    Signed --> [*]
```

- Items and photos can change only in a draft.
- Reopening a record or disputing an item removes any signatures.
- An open dispute blocks signing until the person who raised it resolves it.
- A signed record never changes. Later remarks are added as linked corrections.
- Deductions open once the move-out is signed. Together they cannot exceed the deposit.

## Architecture

```mermaid
flowchart LR
    B["Browser<br>HTML + HTMX"] --> V["Views<br>membership check"]
    V --> S["Services<br>transactions, row locks"]
    S --> A["Audit log<br>hash chain"]
    S --> I["Image cleaning<br>Pillow, SHA-256"]
    A --> D[("PostgreSQL")]
    S --> D
    I --> F[("Photo storage<br>disk or S3")]
    V -- "members only" --> F
```

| Path | Responsibility |
| --- | --- |
| `accounts/` | Email-based users, sign-up, sign-in and its rate limit |
| `tenancies/` | Tenancies, members and invitations |
| `inspections/` | Items, photos, review, signing and verification |
| `settlement/` | Comparison, deductions and the report |
| `audit/` | Hash-chained event log and history page |
| `demo/` | Fake data for visitors and local development |
| `tests/` | Unit, concurrency and browser tests |

Views decide who may see something. Services are the only code that changes data, and each writes its audit event in the same transaction. The reasoning is in [DECISIONS.md](DECISIONS.md).

Built with Python, Django, HTMX and PostgreSQL.

## Development

To run Python on your machine, use 3.12 or newer, with PostgreSQL in Docker:

```sh
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
playwright install chromium
cp .env.example .env
docker compose up -d --wait db
python manage.py migrate
python manage.py runserver
```

Run the checks:

```sh
pytest -n 4                      # everything
pytest -n 4 -m "not e2e"         # without the browser
ruff check .
ruff format --check .
```

The access-control tests read the URL configuration, so a new route fails the suite until it refuses outsiders or is listed as an exception.

## Deployment

The default `Dockerfile` target is a production image. It applies migrations, then serves the app and its static files with Gunicorn. It needs PostgreSQL, HTTPS in front, and S3-compatible storage unless its disk is permanent.

| Variable | Required | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | Yes | Django signing key |
| `DATABASE_URL` | Yes | PostgreSQL connection |
| `ALLOWED_HOSTS` | Yes, except on Render | Comma-separated host names |
| `TRUSTED_PROXY_COUNT` | Behind a proxy | How many proxies add forwarding headers. Set it only if the app cannot be reached directly |
| `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | For S3 storage | A private bucket and its credentials |
| `S3_ENDPOINT_URL`, `S3_REGION` | Depends on the provider | Needed by most S3-compatible services |
| `DEMO_ENABLED` | No | Shows "Try the demo". Follows `DEBUG` by default |
| `CSRF_TRUSTED_ORIGINS` | No | Extra origins allowed to submit forms |
| `SECURE_SSL_REDIRECT` | No | `true` by default |
| `SECURE_HSTS_SECONDS` | No | `0` by default. Raise it once HTTPS is known to work |
| `WEB_CONCURRENCY` | No | Gunicorn workers, one by default |
| `DEBUG` | No | `false` by default. Never enable it in production |

### Render

[`render.yaml`](render.yaml) describes the app and database using free plans. Create a private bucket with any S3-compatible provider, then in Render choose **New > Blueprint**, select this repository and enter the bucket's details.

Free plans suit a demo, not real records: the app sleeps after 15 idle minutes, and the database expires 30 days after it is created.

## Limits

- The upload time is when the server received a photo, not when it was taken.
- Photos are re-encoded to remove metadata, so the stored file is not byte-for-byte the original.
- The hash chain is stored with the data it protects. Someone who controls the server could rewrite all of it consistently, and only a hash kept elsewhere would reveal that. The report prints one for this reason.
- A signature here is a recorded action by a signed-in account, not a certified digital signature.
- Email addresses are not verified, and there is no password reset, because the app sends no email.
- Dehleez produces supporting evidence, not legal proof or legal advice.
