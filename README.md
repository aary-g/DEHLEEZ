# Dehleez

**A shared record of a rented home's condition, kept by tenant and landlord together.**

*Dehleez* (दहलीज़) means "threshold". Tenants and landlords argue over deposits because neither side has a record the other agreed to. Dehleez gives them one: both sides record each room at move-in, with notes and photos, in a private space only they can open.

<p>
  <img src="docs/screenshots/inspection.png" width="260" alt="Move-in inspection on a phone, listing the condition of items in each room">
  <img src="docs/screenshots/tenancy.png" width="260" alt="Tenancy page showing the deposit, the inspection and both people">
</p>

## Status

| Stage | Scope | State |
| --- | --- | --- |
| 1. Foundation | Accounts, tenancies, invitations, items, photos, access control | Done |
| 2. Trust | Review, dispute and sign; hash-chained audit log | Planned |
| 3. Payoff | Move-out comparison, proposed deductions, printable report, live demo | Planned |

## What works today

- **Two-party tenancies.** One tenant and one landlord share a tenancy, joined through a single-use link that expires after 72 hours.
- **Room-by-room checklist.** Each item has a condition and a note. Changes save as you go, and forms still work without JavaScript.
- **Clean photos.** Uploads are checked by decoding them, rotated upright, stripped of all metadata (including GPS) and hashed with SHA-256 as stored.
- **Private by default.** Every page needs sign-in unless marked public. Someone outside the tenancy gets a 404, for photos too.

## Quick start

You need [Docker](https://docs.docker.com/get-docker/).

```sh
git clone https://github.com/aary-g/DEHLEEZ.git
cd DEHLEEZ
docker compose up --build -d --wait
docker compose exec web python manage.py seed_demo
```

Open <http://localhost:8000> and sign in with the password `threshold-demo`:

| Email | What you see |
| --- | --- |
| `tenant@example.com` | The demo tenancy, as its tenant |
| `landlord@example.com` | The same tenancy, as its landlord |
| `outsider@example.com` | Nothing: this account is not a member |

The seed command refuses to run unless `DEBUG` is on.

## Architecture

```mermaid
flowchart LR
    B["Browser<br>HTML + HTMX"] --> V["Views<br>membership check"]
    V --> S["Services<br>transactions, row locks"]
    S --> I["Image cleaning<br>Pillow, SHA-256"]
    S --> D[("PostgreSQL")]
    S --> F[("Photo storage")]
    V -- "members only" --> F
```

| Path | Responsibility |
| --- | --- |
| `accounts/` | Email-based user, sign-up and sign-in |
| `tenancies/` | Tenancies, members and invitations |
| `inspections/` | Inspections, items and photos |
| `templates/`, `static/` | Server-rendered pages, CSS and HTMX |
| `tests/` | The pytest suite |

Views decide who may see something. Services are the only code that changes tenancies and inspections. The reasoning is in [DECISIONS.md](DECISIONS.md).

## Development

To run Python on your machine, use 3.12 or newer, with PostgreSQL in Docker:

```sh
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env
docker compose up -d --wait db
python manage.py migrate
python manage.py runserver
```

Run the checks:

```sh
pytest -n 4
ruff check .
ruff format --check .
```

The access-control tests read the URL configuration, so a new route fails the suite until it refuses outsiders or is listed as an exception.

### Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | Yes | Django signing key |
| `DATABASE_URL` | Yes | PostgreSQL connection |
| `DEBUG` | No | Defaults to `false` |
| `ALLOWED_HOSTS` | When `DEBUG` is off | Comma-separated host names |
| `CSRF_TRUSTED_ORIGINS` | Behind an HTTPS proxy | Comma-separated origins |
| `SECURE_SSL_REDIRECT` | No | Defaults to `true` when `DEBUG` is off |

## Limits

- The upload time is when the server received a photo, not when it was taken.
- Photos are re-encoded to remove metadata, so the stored file is not byte-for-byte the original.
- Hashes are stored in the same database as the records, so they do not yet protect against someone who controls the server. The audit log in stage 2 addresses this, and only if a copy of the hash is kept somewhere else.
- Sign-in attempts are not rate limited yet.
- Dehleez produces supporting evidence, not legal proof or legal advice.
