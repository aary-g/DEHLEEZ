# Dehleez

**A shared record of a rented home's condition, kept by tenant and landlord together.**

*Dehleez* (दहलीज़) means "threshold". Tenants and landlords argue over deposits because neither side has a record the other agreed to. Dehleez gives them one: both sides record each room at move-in with notes and photos, settle any disagreement, and sign the same version. If the record is altered afterwards, a check shows it.

<p>
  <img src="docs/screenshots/inspection.png" width="260" alt="Move-in inspection on a phone, listing the condition of items in each room">
  <img src="docs/screenshots/tenancy.png" width="260" alt="Tenancy page showing the deposit, the inspection and both people">
  <img src="docs/screenshots/history.png" width="260" alt="History page after a successful check, listing signatures and changes">
</p>

## Status

| Stage | Scope | State |
| --- | --- | --- |
| 1. Foundation | Accounts, tenancies, invitations, items, photos, access control | Done |
| 2. Trust | Review, dispute and sign; hash-chained audit log | Done |
| 3. Payoff | Move-out comparison, proposed deductions, printable report, live demo | Planned |

## What works today

- **Two-party tenancies.** One tenant and one landlord share a tenancy, joined through a single-use link that expires after 72 hours.
- **Room-by-room checklist.** Each item has a condition and a note. Changes save as you go, and forms still work without JavaScript.
- **Clean photos.** Uploads are checked by decoding them, rotated upright, stripped of all metadata (including GPS) and hashed with SHA-256 as stored.
- **Review and signing.** Submitting freezes the record. Either side can dispute an item, and a record is final only when both have signed the same version.
- **Tamper-evident history.** Every change is a link in a hash chain. "Verify record" checks the chain, the photos, the contents and the signatures.
- **Safe simultaneous use.** An edit or signature made from an outdated page is refused and explained, never silently applied.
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

## Architecture

```mermaid
flowchart LR
    B["Browser<br>HTML + HTMX"] --> V["Views<br>membership check"]
    V --> S["Services<br>transactions, row locks"]
    S --> A["Audit log<br>hash chain"]
    A --> D
    S --> I["Image cleaning<br>Pillow, SHA-256"]
    S --> D[("PostgreSQL")]
    S --> F[("Photo storage")]
    V -- "members only" --> F
```

| Path | Responsibility |
| --- | --- |
| `accounts/` | Email-based user, sign-up and sign-in |
| `tenancies/` | Tenancies, members and invitations |
| `inspections/` | Items, photos, review, signing and verification |
| `audit/` | Hash-chained event log and history page |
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
- The hash chain is stored with the data it protects. Someone who controls the server could rewrite all of it consistently, and only a hash saved somewhere else would reveal that. The history page shows the latest hash so that either side can keep a copy.
- A signature here is a recorded action by a signed-in account, not a certified digital signature.
- Sign-in attempts are not rate limited yet.
- Dehleez produces supporting evidence, not legal proof or legal advice.
