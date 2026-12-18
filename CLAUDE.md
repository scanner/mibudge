# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**mibudge** is a personal budgeting web service (inspired by Simple Bank's virtual envelope budgeting). It is a Django 5.2 backend with a Vue 3 TypeScript SPA frontend, deployed via Docker Compose.

---

## Commands

### Python / Django (backend)

All Python commands use `uv` for dependency management. The full dev stack runs in Docker; test/lint run locally.

```bash
make up             # Build and start all Docker services (Django, Postgres, Redis, Celery, Mailpit)
make down           # Stop all services
make purge          # Destroy all volumes (resets DB)
make logs           # Tail backend + celery logs
make migrate        # Run migrations inside the container
make makemigrations # Generate migrations locally via uv
make shell          # Bash into the backend container
make manage_shell   # Django shell_plus inside the container

make test           # Run pytest locally (not inside Docker)
make test-frontend  # Run the SPA unit tests (Vitest) locally
make lint           # Run ruff formatter + linter + mypy locally
```

Generating API docs (re-run whenever the REST API changes):

```bash
make api-schema   # Generate docs/openapi.yaml via manage.py spectacular
make api-docs     # Generate docs/api.md from the OpenAPI schema and examples/
```

The API reference's introduction (authentication, pagination, throttling,
errors) is `docs/api-introduction.md`, a `string.Template` that
`app/config/settings.py` fills with the page sizes and throttle rates (as
`API_DESCRIPTION`). Worked examples are
JSON files in `examples/`, one per endpoint named by its `operationId` (see
`examples/README.md`); `app/tests/test_api_examples.py` validates them against
the schema.

Interactive API docs (when the dev server is running):
- Swagger UI: `/api/v1/schema/swagger-ui/`
- ReDoc: `/api/v1/schema/redoc/`

Running a single test file or test case:

```bash
uv run pytest app/tests/moneypools/test_models.py -v
uv run pytest app/tests/moneypools/test_models.py::TestBudget::test_create_budget -v
```

Dependency management:

```bash
make uv-sync            # Sync .venv with uv.lock
make uv-add PACKAGE=x   # Add production dependency
make uv-add-dev PACKAGE=x  # Add dev dependency
```

### Frontend (Vue 3 / Vite)

Frontend dependencies use `pnpm`. Source is in `frontend/`.

```bash
cd frontend
pnpm install      # Install dependencies
pnpm dev          # Vite dev server on :5173 (HMR)
pnpm build        # Production build → frontend/dist/
pnpm type-check   # vue-tsc (src/ and tests/)
pnpm fmt          # Format with oxfmt
pnpm lint         # Lint with oxlint (correctness rules, Vue, TypeScript and Vitest plugins)
pnpm lint:styles  # Style lint: design tokens only (see docs/spa/styling.md)
pnpm test         # Run the Vitest suite once
pnpm test:watch   # Re-run affected tests on file changes
pnpm test:coverage  # Run with v8 coverage and per-directory thresholds
pnpm gen:api-types  # Regenerate src/api/schema.d.ts from docs/openapi.yaml (after make api-schema)
```

---

## Architecture

### Backend (`app/`)

Django project root is `app/`. Settings live in a single file `app/config/settings.py` (all env-var based, no separate prod/dev files). The DRF router is in `app/config/api_router.py`; all versioned REST endpoints are mounted at `/api/v1/`. The per-app module path mirrors the URL: each Django app owns an `api/v1/` subpackage for its v1 views/serializers/filters, and a future v2 would live alongside as `api/v2/`. In `moneypools/api/v1/`, `views/` and `serializers/` are packages of per-domain modules (`bank_accounts`, `budgets`, `transactions`, `imports`, `funding`, `invitations`, ...) that re-export every public name via `__all__`, and `BankAccountViewSet` (`views/bank_accounts.py`) holds only CRUD while its `@action`s live in the `BankAccountImportActions`, `BankAccountFundingActions` and `BankAccountInvitationActions` mixins in the matching domain modules; put a new viewset or serializer in its domain's module (views import serializers from that module, not the package) and list it in `__all__`, and put a new bank-account action on the mixin for its concern. Every routed viewset lists `common.views.AtomicWritesMixin` first among its bases: it keeps `ATOMIC_REQUESTS`'s per-request transaction for writes but runs GET/HEAD outside a transaction (on SQLite a transaction takes the database write lock), and a GET-only `@api_view` function takes `@transaction.non_atomic_requests` instead; `app/tests/common/test_views.py` fails if a project API view serving GET is left under `ATOMIC_REQUESTS`. Cross-version endpoints stay flat outside `/api/v1/`: JWT auth at `/api/token/...` and the server version at `/api/version/`.

**Django apps:**

- **`moneypools/`** -- core budgeting domain (see Models below)
- **`users/`** -- custom user model (`AbstractUser` + `name` field), JWT auth views, allauth integration
- **`credentials/`** -- machine credentials: API keys, their DRF authentication and the `RequiresInteractiveAuth` gate

**URL routing summary:**

| Path | Handler |
|------|---------|
| `/admin/` | Django admin (URL configurable via `DJANGO_ADMIN_URL` env var) |
| `/accounts/` | django-allauth (password reset only; SPA owns login at `/app/login/`; registration disabled by default) |
| `/api/v1/` | DRF REST API v1 (JWT-authenticated) |
| `/api/token/` | `TokenObtainPairView` -- JWT access+refresh pair (cross-version) |
| `/api/token/refresh/` | `CookieTokenRefreshView` -- silent JWT refresh from httpOnly cookie (cross-version) |
| `/api/token/logout/` | `CookieTokenLogoutView` -- sign-out: blacklists the cookie's refresh token and clears the cookie (cross-version) |
| `/api/version/` | `config.views.server_version` -- the running release (`MIBUDGE_VERSION`) and the API versions served; no sign-in (cross-version). Every `/api/` response also carries `X-Mibudge-Version` |
| `/api/v1/schema/` | drf-spectacular -- OpenAPI schema for v1 (YAML) |
| `/api/v1/schema/swagger-ui/` | drf-spectacular -- Swagger UI (interactive docs) |
| `/api/v1/schema/redoc/` | drf-spectacular -- ReDoc (interactive docs) |
| `/app/*` | `SpaShellView` -- serves `index.html`; Vue Router handles all sub-routes |

### Authentication

Two-token JWT pattern:
- **Access token**: short-lived (60 min), stored in JS memory only, sent as `Authorization: Bearer` header.
- **Refresh token**: long-lived (14 days sliding), httpOnly cookie, refreshed via `/api/token/refresh/` and revoked on sign-out via `/api/token/logout/`.
- **Ending sessions**: `users/sessions.py` holds `end_all_sessions`; `credentials/api_keys.py` holds `revoke_all_api_keys` and `api_key_summaries`. A password change ends every other session and sets a fresh refresh cookie for the caller; completing (not requesting) a password reset ends every session and emails the owner a list of their active API keys to review; revoking an email change ends every session, and once the change was confirmed also revokes every API key (an unconfirmed one's alert lists the active keys to review). API keys also have `POST /api/v1/users/me/api-keys/revoke-all/`. See `docs/authentication.md`.
- **Credential throttles**: `users/throttling.py` limits login per client address, per submitted email and per known browser (a `login_device` cookie set on successful login, bound to the password, so guessing cannot lock the owner out of a browser they use), password change per user, and token refresh per address; rates are `DJANGO_THROTTLE_<SCOPE>`-overridable. See `docs/authentication.md`.

The SPA's `session` Pinia store holds the access token; the HTTP client in `frontend/src/api/http.ts` (wired to the store by `createSessionHttpClient()`) attaches it, and when a request gets 401 it refreshes the access token once (single-flight, so concurrent 401s share one `POST /api/token/refresh/`) and retries the request with the new token. A failed refresh resets every store and redirects to `/app/login/?next=<path>`.

**API keys (machine credentials).** 3rd-party services and the importers authenticate with a long-lived API key (`Authorization: Api-Key <key>`) instead of a password/JWT. The `APIKey` model lives in the `credentials` app (`credentials/models.py`; SHA-256 hash stored, plaintext shown once at creation, soft-revoked for audit), which holds every machine credential; `credentials/authentication.py` provides the DRF authentication class; management endpoints are at `/api/v1/users/me/api-keys/`. Machine credentials get blanket access to the budgeting domain but are denied on user/security endpoints (password/email change, invitations, user management, API-key management) via `credentials.permissions.RequiresInteractiveAuth` -- a blocklist gate that will become a scope check when fine-grained scopes land. Exception: `GET /api/v1/users/me/` is allowed for machine credentials (importers read `timezone`); the `me` action uses the read-only variant `RequiresInteractiveAuthForWrites`, which gates only mutating methods. Deleting a bank account (`BankAccountViewSet.destroy`, which cascades through everything in it) is interactive-only too: `get_permissions` adds `RequiresInteractiveAuth` for that action. When adding a new sensitive user/security endpoint, remember to attach `RequiresInteractiveAuth` (or the ForWrites variant if machine consumers need the reads).

**No-usable-password state.** Accounts created via the invitation flows (bank-account co-ownership or admin user invitations) start with `User.has_usable_password()` returning `False`. Invitation acceptance activates the account and triggers allauth's password-reset flow at `/accounts/password/reset/`, which emails a one-time link so the user sets their first password -- acceptance never issues a session or credentials directly. While an account has no usable password, the change-password and change-email endpoints refuse to operate (400/403). The `has_usable_password` boolean is exposed on `GET /api/v1/users/me/` so the SPA can show appropriate guidance rather than silently disabling forms. See `docs/invitations.md` and `docs/email-change.md`.

**Self-service email change.** Users can change their login email via `POST /api/v1/users/me/change-email/`. Requires `has_usable_password == True`. The flow sends a verification link to the new address and a revocation link to the old address; the revocation link remains valid for 7 days after confirmation so the legitimate owner can cancel even if an attacker confirmed the change first. See `users/email_change.py` for the full security policy (dual-path design, session invalidation, lockout during revocation window).

### Core Models (`moneypools/`)

All models extend `MoneyPoolBaseClass` (abstract), which provides `pkid` (BigAutoField PK), `id` (UUID), and `created_at`/`modified_at` timestamps.

- **`Bank`** -- financial institution (name, routing number, default currency).
- **`BankAccount`** -- checking/savings/credit card account; has `posted_balance` and `available_balance` (both `MoneyField`); M2M to `User` for ownership (including joint accounts); a signal auto-creates an "Unallocated" budget on creation.
- **`Budget`** -- virtual envelope (Goal / Recurring / Recurring-with-fill-up-goal types); has target amount, target date, and a `recurrence` funding schedule; signals handle automatic funding.
- **`Transaction`** -- bank event (purchase or deposit); has `pending`/`posted` status. Has an optional `linked_transaction` OneToOneField for pairing counterpart transactions across accounts (e.g. credit card payment on checking linked to the corresponding credit on the card). Links are populated opportunistically by the import pipeline. Carries a nullable `category` FK (NULL = unassigned). Posted transactions can be enriched with merchant details (`service/transaction_details.py`, fed by the BofA live importer): scraper-owned `merchant_name`/`merchant_category`/`merchant_category_code`(MCC)/`virtual_card_number` plus the raw `details` JSON (NULL = never enriched), and six user-editable location fields (`merchant_address`, `merchant_city`, `merchant_region`, `merchant_country`, `merchant_latitude`, `merchant_longitude`) that enrichment fills only when empty. Enrichment seeds `category` (and NULL-category allocations) from the importer-supplied category full name, and recomposes `description` unless `description_user_edited`. `merchant_intermediary` (nullable token, e.g. `'square'`, `'doordash'`) records a payment platform the purchase was routed through; `service/merchant_enrichment.py` recovers the real store from a known prefix (`MerchantIntermediaryPattern`, admin-editable via django-ordered-model) or, for direct purchases, extends a truncated provider-resolved name. No Merchant model yet -- flat columns by design; see `docs/transaction-categories.md`.
- **`InternalTransaction`** -- budget-to-budget transfer within the same bank account (write-once). Records src/dst budget with balance snapshots. Users undo transfers by creating a reversing InternalTransaction, not by deleting. Hidden by default in the UI with a toggle to show.
- **`TransactionAllocation`** -- maps a portion of a Transaction's amount to a Budget. Every transaction has at least one allocation; split transactions have multiple allocations summing to the transaction total. Budget balance adjustments flow through allocations. Has its own nullable `category` FK, copied from the transaction's category at allocation-creation (edits never propagate afterward).
- **`TransactionCategory`** -- shared category model (flat `group` + `name`; `full_name` = "{group} : {name}"). Global rows (`owner` NULL) are the seeded canonical base set (155 rows, migration 0038); user-created rows are visible to bank-account co-owners. NULL FK = unassigned. Full names are the stable category identity across deployments; provider vocabularies are translated by the IMPORTERS (`importers/bofa_categories.py`: built-in `BOFA_CATEGORY_MAP` + `--category-map` overlay), never inside mibudge -- the transaction-details endpoint accepts a per-item category full name resolved via `service/categories.py::find_category_for_user` (unknown -> warning + unassigned, never auto-created). See [docs/transaction-categories.md](docs/transaction-categories.md).

Money values everywhere use `djmoney` `MoneyField` (14 digits, 2 decimal places, USD default). Every amount is in its bank account's currency: a serializer with a writable money field lists `moneypools.api.v1.serializers.money.BankAccountCurrencyMixin` first and implements `bank_account_currency()`, so an omitted `<field>_currency` becomes the bank account's and a different one is a 400 (`app/tests/moneypools/test_money_currency.py` fails if a money serializer omits it); `budget_pre_save` keeps every budget amount in the bank account's currency, and `bank_account_svc.create` defaults a new bank account's currency to its bank's. Sensitive fields (e.g., account numbers) use `django-fernet-encrypted-fields` with `SALT_KEY` rotation support.

### API Permissions

- **Banks**: read-only, any authenticated user.
- **Users**: list/retrieve/update restricted to staff; `/api/v1/users/me/` available to all authenticated users.
- **All other resources** (bank accounts, budgets, transactions, allocations, internal transactions): scoped to bank account ownership via `IsAccountOwner` permission and `AccountOwnerQuerySetMixin`. Only users in an account's `owners` M2M can access that account and its related objects. Object-level permissions never run on create, so a writable serializer field that names a bank account must be `OwnedBankAccountField` (`moneypools/api/v1/serializers/fields.py`), which resolves only accounts the requesting user owns; owned-resource viewsets that support create also include `AccountOwnerCreateMixin`, which re-checks every account-owned object in the validated data as a fallback (a test in `app/tests/moneypools/test_create_authz.py` fails if a create-capable moneypools viewset omits it). Staff and superuser status does **not** bypass ownership checks in the REST API (the django-admin is a separate access path).

### Async / Scheduled Work

Celery + Redis for async tasks; `django-celery-beat` for periodic scheduling (database-backed). Use cases: automatic budget funding resets, recurring budget allocation. Flower (port 5555) provides a Celery monitoring UI.

Periodic tasks that should be defined in code (not created ad-hoc via the admin) go in `MANAGED_PERIODIC_TASKS` in `app/config/celery_app.py`. On beat startup, `sync_periodic_tasks()` reconciles the registry against the database: it creates missing tasks, updates changed ones, and deletes any with the `[managed] ` prefix that are no longer in the registry. Admin-created tasks (without that prefix) are never touched. Each entry takes a `task` dotted path, a `schedule` dict (either `{"every": N, "period": "..."}` for an interval or `{"crontab": {...}}` for a crontab), and optional `args`, `kwargs`, and `enabled` keys.

### Frontend (`frontend/`)

- **Vue 3 + TypeScript (strict)**, Vite, Pinia, Vue Router
- **Layers** in `frontend/src/`: `domain/` → `api/` + `models/` → `stores/` + `composables/` → `features/` → `components/` + `views/`. Each layer imports only from the layers below it, and `tests/architecture.test.ts` enforces this. Views never import `@/api`, components are presentational (props in, events out), and `api/http.ts` holds the only `fetch`. Read [docs/spa/architecture.md](docs/spa/architecture.md) before changing the SPA's structure.
- API types are generated from `docs/openapi.yaml` (`pnpm gen:api-types`); CI fails when `frontend/src/api/schema.d.ts` is stale.
- Styling rules: see `frontend/CLAUDE.md` and `docs/spa/styling.md`.
- In development, Vite runs at `:5173` and `django-vite` proxies asset requests. In production, Vite outputs `frontend/dist/` with a `manifest.json`; `collectstatic` picks it up and `django-vite` injects hashed filenames into Django templates.

### Tests (`app/tests/`)

Tests are centralized in `app/tests/` (mirroring app structure). Uses `pytest-django`, `factory-boy` (with `pytest-factoryboy`), `faker`, `freezegun`, `fakeredis`, and `pytest-mock`. All test DB access requires `@pytest.mark.django_db`.

#### Factory pattern -- IMPORTANT

Factories live in `app/tests/<app>/factories.py`. Each factory is registered in
`app/tests/<app>/conftest.py` via `pytest_factoryboy.register()`, which exposes
a callable fixture named after the factory in snake_case:

```python
# conftest.py
from pytest_factoryboy import register
from .factories import BankFactory, BankAccountFactory

register(BankFactory)        # -> bank_factory fixture
register(BankAccountFactory) # -> bank_account_factory fixture
```

**Always use the `*_factory` fixtures in tests -- never call `BankFactory()`
directly.** Direct factory calls bypass pytest-factoryboy's fixture scoping and
produce mypy errors (`"BankFactory" has no attribute "id"`, etc.) because
factory-boy's type stubs don't reflect the generated model instances.

The fixture is a `Callable[..., <Model>]` that accepts the same keyword
arguments as the factory. The mypy annotation is:

```python
from collections.abc import Callable
from moneypools.models import Bank, BankAccount

def test_something(
    bank_factory: Callable[..., Bank],
    bank_account_factory: Callable[..., BankAccount],
) -> None:
    bank = bank_factory()                        # Bank instance, fully typed
    account = bank_account_factory(owners=[user]) # keyword args passed through
```

The one exception: `@pytest.mark.parametrize` class-level decorators run before
fixtures are resolved, so factory classes must be imported directly when used in
parametrize arguments. Add a comment explaining why:

```python
# Direct factory imports needed here because @pytest.mark.parametrize
# arguments are evaluated before pytest fixtures are resolved.
from tests.moneypools.factories import BankFactory, BankAccountFactory

@pytest.mark.parametrize("factory_cls", [BankFactory, BankAccountFactory])
def test_something(factory_cls) -> None: ...
```

#### Helpers vs fixtures vs fixture factories

- **Plain helper function**: pure -- builds a value from its arguments,
  requests no fixtures, writes nothing to the DB (payload/URL builders,
  header-to-client wrappers). Anything passed through
  `@pytest.mark.parametrize` must be a helper, since parametrize values
  are evaluated before fixtures exist.
- **Fixture**: one object a test needs, built from other fixtures or the
  DB (`user`, `auth_client`, `system_user`, an account owned by `user`).
- **Fixture factory**: a fixture returning a callable, named `make_*`,
  for when a test needs several instances or varies the inputs
  (`make_account`, `make_api_key_client`). Model factories keep the
  pytest-factoryboy `*_factory` names.
- **Placement**: define a fixture in the lowest `conftest.py` covering
  every module that uses it; a module-local fixture is fine while only
  that module needs it. Never copy a fixture into a second module --
  move it up. App-agnostic fixtures live in `app/tests/conftest.py`:
  `api_client`, `auth_client`, `make_auth_client` (a force-authenticated
  client for any user), `make_api_key_client`, and `any_auth_client`
  (parametrized: runs a test once with a JWT session and once with an
  API key; use it for endpoints machine credentials can reach). These
  clients are `tests.openapi_contract.SchemaCheckedAPIClient`, which
  validates every `/api/` response, errors included, against
  `docs/openapi.yaml`: a status the schema does not document fails the
  test. `common.schema.AutoSchema` declares each view's generic errors
  (400/401/403/404/429); declare a view's other errors with
  `common.schema.error_response` / `validation_error_response`, and run
  `make api-schema` after an API change. Never build an `APIClient()` in a test. A module whose tests all act as one
  particular user overrides `user`, so `auth_client` follows it. The
  root conftest also pins email and invitation settings
  (`site_email_settings`, `invitation_limits`) for both invitation
  flows; `app/tests/moneypools/conftest.py` provides `account`, a bank
  account owned by `user`, its `unallocated` budget, `goal` and
  `make_goal()` (zero-balance Goal budgets on `account`),
  `make_account(posted_through=, unallocated=)`, and
  `make_budget(account, stored=, fillup=, **create_kwargs)`, which
  creates a budget through the budget service and then writes the
  state a test starts from (pointers, balances, the fill-up goal).
  A module that needs a different `account` (the concurrency and
  locking tests start it with $100) overrides it, and `unallocated`,
  `goal` and `make_goal` follow.
- **Data**: values a test does not assert on come from the model
  factories or the `faker` fixture (`faker.unique.email()` for
  addresses: `UserFactory` gets-or-creates on email, so a repeat
  silently returns the existing user). Both generators are seeded from
  `MIBUDGE_TEST_SEED` (default in `app/tests/conftest.py`); set it to
  shake out a test that depends on a particular generated value.

#### pytest-check

When one test sets up once and then has several independent outcomes
worth knowing about, check them with
[pytest-check](https://github.com/okken/pytest-check) so a run reports
every failed outcome, not just the first:

```python
import pytest_check as check

check.equal(inv.status, UserInvitation.Status.CANCELLED, "cancelled")
check.is_not_none(inv.cancelled_at, "and records when")
```

- Use the helper-call form (`check.equal`, `check.is_true`, ...) with a
  message naming the THEN-clause outcome; not `with check:`.
- Keep plain `assert` for a test with a single outcome, and for
  preconditions a later line depends on (a status code before reading
  the body, `exists()` before `.get()`, a step in a multi-step flow).
- Mock assertion methods (`assert_called_once_with`, ...) raise at once,
  so compare call lists instead:
  `check.equal(m.delay.call_args_list, [call(str(n.id))], "sent now")`.

#### Test databases and concurrency tests

The suite runs against SQLite by default: `django_db_modify_db_settings`
in `app/tests/conftest.py` points the test database at a temporary
SQLite *file*, opened with `transaction_mode="IMMEDIATE"` like any
SQLite deployment (`common.db.apply_sqlite_locking`). The file is used
instead of `:memory:` so threads get real SQLite file locking (Django's
in-memory test database uses a shared cache, whose table locks fail at
once instead of waiting). Keep service code database-neutral: take
balance locks through `moneypools.service._locking.locked`, never with
backend-specific SQL, so the moneypools data can later move to other
databases (for example one SQLite database per set of shared bank
accounts).

When `MIBUDGE_TEST_DATABASE_URL` is set, the same fixture points the
test database at that Postgres server instead (pytest-django creates
and drops a `test_<name>` database, so the role needs `CREATEDB`).
Tests marked `@pytest.mark.postgres` need Postgres and are skipped
unless the mode is active. Drone's `python postgres tests` step waits
for its Postgres service with `wait-for-it`, then runs
`-m "postgres or concurrency"`. Locally, `--wait` makes
`docker compose up` return once the Postgres healthcheck passes.

```bash
docker compose up -d --wait postgres
MIBUDGE_TEST_DATABASE_URL=postgres://debug:debug@localhost:6432/mibudge \
    uv run pytest -m "postgres or concurrency" -v
```

The `concurrency` tests in `app/tests/moneypools/test_concurrency.py`
run on both databases. They race two writers the way `ATOMIC_REQUESTS`
does: each thread opens its own outer `atomic()` before calling the
service, the first holds its transaction open after the service
returns, and the second is released only once it is waiting for a lock
(on Postgres, seen in `pg_stat_activity`; on SQLite, still unfinished
after a bounded wait). Calling the service directly from each thread
makes the service's `atomic()` the outermost one, which hides the
window these tests exist to cover. Use
`@pytest.mark.django_db(transaction=True, serialized_rollback=True)`,
close each thread's connection at thread exit, and give every wait a
timeout.

#### Frontend tests

SPA tests live in `frontend/tests/` (mirroring `frontend/src/`) and run under Vitest with happy-dom, against an MSW mock REST API that fails any unmocked request. `tests/setup.ts` is the `conftest.py` analogue, `tests/mocks/factories.ts` holds the `make*` DTO factories, and `tests/helpers/` the fixtures (`withAuth`, `withAccounts`, `expire`, `respondOnce401`, `mountWithApp`, `withSetup`). Every test carries a Gherkin comment block describing what the production code guarantees; known bugs are recorded as `it.fails(...)`. See [docs/spa/testing.md](docs/spa/testing.md) for running, writing, and the "which tests do I add" checklist.

### Code Quality

- **Python**: ruff (formatter + linter, line-length 80) + mypy. `make lint` runs all three.
- **Frontend**: oxfmt (formatter, print width 80 via `frontend/.oxfmtrc.json`), oxlint (linter, `frontend/.oxlintrc.json`), vue-tsc (type checking).
- **Pre-commit hooks**: configured in `.pre-commit-config.yaml`.

The mypy config disables the `django-manager-missing` error due to a `django-money` compatibility issue.

### Environment

Local dev uses **one** env file, `.env` at the repo root (gitignored, one per host, never synced between machines). `make env` (also run by `make up`, `make test`, `make lint`) creates it from `deployment/dot-env.dev`, substituting this host's name for `@HOSTNAME@` (`DEV_HOSTNAME`, `SITE_URL`, `ALLOWED_HOSTS`). Its URLs use `localhost` with the published ports (postgres `localhost:6432`, redis `localhost:7379`, mailpit `localhost:1025`) for tools run on the host; `docker-compose.yml` loads it with `env_file: .env` and overrides the service URLs with docker-internal hostnames in its `x-dev-env` block. `make certs` creates `deployment/ssl/<DEV_HOSTNAME>-ssl_{crt,key}.pem` with mkcert; that directory is shared by every host using the checkout, and compose and Vite both pick the certificate by `DEV_HOSTNAME`. A container-only value goes in `x-dev-env`; a default every host's `.env` should start with goes in `deployment/dot-env.dev` (existing `.env` files are never rewritten, so say in the PR when a new key is required).

Production: `deployment/production/` (compose file, `dot-env.example`, `secrets/`, README). See `deployment/README.md`.
