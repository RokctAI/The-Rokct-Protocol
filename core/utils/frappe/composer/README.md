# Composer Templates (Product Registry)

The `.json` files in this folder are **templates**, not active
configuration — the frappe analog of `core/utils/flutter/composer/*.json`.
This folder is the protocol's BACKEND product template registry: one
template per docker product, carrying only a `modules` array, read by the
frappe engine (`compose_backend.py`). The Next.js shells' SDK lists live in
their own registry, `core/utils/nextjs/composer/<app_type>.json` (`sdks[]`
only). Each side lists its own SDKs, so one backend can serve many app
shells: `rokctai_frontend` composes `nextjs/composer/rokctapp.json` without
hosting, while the control hub's backend carries the hosting modules and the
separate hosting shell (`nextjs/composer/hosting.json`) sells them from the
control site. A Next.js template needs no frappe template of the same name.

## Pulsar's images are built from two of these templates

`control.json` makes the app `control` (what only Sticks Platforms has) and `rokctapp.json` makes the app `rcore` (what a
business has). PlatformStack's `platform/scripts/build_ecosystem.sh` reads them (Ray, 2026-12-23): an app is the template's
`modules` plus its `pulsar.add` list, each named `<repo>/<sdk>`, and of each it takes the folder `<repo>/<sdk>/pulsar`. Both
apps go into every image, since one server serves the hub and all businesses.

- **A new SDK with a `pulsar/` folder** gets a line in `pulsar.add` of the app it belongs to. Without one the build takes it in
  all the same and warns.
- **To leave an SDK out** of the images, name it in `pulsar.leave_out`.
- **An SDK that is named and isn't there** stops the build.

The rest of this page, `modules`' `ref` and `path` included, describes the old Frappe composer.

## Thin shells: `.rokct/config/app_type`

A shell repo no longer needs a hand-copied `composer.json`: committing a
one-line `.rokct/config/app_type` file naming a template here (e.g. `rcore`,
`rokctapp`) makes the composer materialize `composer.json` from the registry
template before composing — the same model the flutter side uses
(`universal-flutter-build.yml` overwrites `composer.json` from
`core/utils/flutter/composer/<app_type>.json`). The template is looked up in,
in order: `ROKCT_COMPOSER_TEMPLATES_DIR`, `ROKCT_PROTOCOL_DIR`, the protocol
checkout the composer runs from, the sibling `../The-Rokct-Protocol/`
checkout, and (only when no local registry exists at all) a data-only fetch
from this repo's `main`. A resolved template **wins over** a committed
`composer.json` — except for the shell-owned top-level keys, which are
carried over from the committed file on every materialization:
`"data"` (base_sdk 1.35.0+'s site-data mode, `local` | `backend` | `hybrid`,
read straight from the shell's own `composer.json` by
`lib/site-data/generate.mjs` before each build — see core
`base/nextjs/docs/site-data.md`) and its `"_data_comment"`. The mode is the
shell's declaration, not the template's: the committed value wins even when
a template carries the key, an absent key stays absent, and a value outside
the three modes aborts the compose by name (the same rule base applies at
build time). The set is defined once, as `SHELL_OWNED_COMPOSER_KEYS` in
`compose_backend.py` (the Next.js composer's standalone fallback mirrors it;
a test pins the two equal). South River (`southriver-web`, `"data": "local"`)
is the first shell that relies on this; it has no template at all and
composes from its own committed `composer.json`.

The same one-line value doubles as the shell's role/persona marker (the
shared-namespace convention the flutter side established). A value that names
no template here is a plain role marker: the shell composes from its
committed `composer.json` exactly as before. A shell with no
`.rokct/config/app_type` file behaves byte-identically to the pre-registry
behavior.

**New product = one new template file here (backend) and/or in
`core/utils/nextjs/composer/` (shell) + a thin shell repo carrying just the
one-line `app_type` file.** A shell served by another product's backend
(hosting, telephony -> control) needs only the Next.js template. A CLIENT
site (a local-data site such as southriver-web) needs no template at all: the
registry holds products, not clients (Ray, 2026-10-31: thousands of client
sites cannot each have a template), so its `app_type` names no template and
the shell's own committed `composer.json` is the composition.

## Per-product templates

One template per docker product. **Every tenant product composes an app named
`rcore`** (the tenant templates share `"name": "rcore_app"`); products differ only
by module set. The exceptions are the hub and rPanel: `control.json` is named
`"control_app"` and composes an app named `control` (per the owner ruling of
2026-08-20 — matching the live hub's existing app name, so no rename migration),
and `rpanel.json` is named `"rpanel_app"` and composes an app named `rpanel`
for the same reason (the live app name on the hub).
`rcore.json` is deprecated in favour of `tenant_erp.json` (Ray 2026-10-24), which
keeps its full module list and adds `erp` + `hrms`. `rcore.json` is kept as a record.

Common to all products: `base`, `auth`, `users`, `subscriptions`, `gateways`,
`telemetry`, `comms`, `wallet` (`gateways` + `wallet` replaced the retired
`pay` module — `pay/payments/frappe` no longer exists). On top of that:

| Template | Extra modules |
| --- | --- |
| `supacharge.json` | `lms`, `replay`, `agent`, `productivity`, `erp`, `hrms`, `crm` (backend for productivity_sdk's goal cmds). `projects` is deliberately NOT composed: supacharge task sync waits on Ray's ERP decision, so its sync cmds stay unavailable on this backend until then |
| `startupos.json` | `studio`, `productivity`, `agent` |
| `telephony.json` | — (telephony module pending extraction from control; `hardware/telephony/frappe` carries a control-persona `manifest.json` and the four Telephony plan fixtures, not a tenant module) |
| `hosting.json` | — (kept as the hosting product's backend record; the hosting shell's live backend is the control site, where the hosting apps live. The hosting module itself is composed by `rpanel.json`, below) |
| `tenant_erp.json` | rcore.json's full module set plus `erp`, `hrms` — the ERP docker where tenants start (Ray 2026-10-24); composes an app named `rcore`; erp/hrms/gateways/wallet share rokctapp.json's pay pin. Supersedes `rcore.json` |
| `rcore.json` | **Deprecated** in favour of `tenant_erp.json` (kept as a record; nothing deleted) |
| `rokctapp.json` | `erp`, `hrms`, `crm` (erp+hrms pinned to the pay head carrying the fleet doctype-collision exclusion, pay#35; hrms composes only alongside erp) |
| `deliveryplatform.json` | `merchants`, `products`, `orders`, `promotions`, `loyalty`, `booking`, `kitchen`, `delivery`, `map`, `zones`, `weather`, `hardware`, `builder`, `erp`, `hrms`, `crm` (erp/hrms/crm serve the delivery tenant's own company, not its merchants; erp+hrms carry rokctapp.json's pay pin) |
| `polaris.json` | `polaris`, `crm`, `erp`, `hrms` (polaris `loan_application` reads CRM Lead.kyc_status; erp+hrms carry rokctapp.json's pay pin) |
| `rokcthub.json` | **Enabled** (`"enabled": true`, since control#179 dropped control's seven duplicate doctypes). rokctapp.json's module set plus `fleet` and `provisioning` (control persona), hub-only: `subscriptions` and `wallet` carry `"personas": ["tenant", "control"]` so the control-persona code composes only here and the tenant rokctapp docker never gets it. Covered by rCore's Compose Test, which composes every registry template. Its control modules and the cohosted control app are pinned to the control#199 merge 72473c5 (fleet 1.11.0, control 1.17.0). Not yet built into an image: the hub image switches from `rokctapp.json` to this template once PlatformStack builds with `PRODUCT=rokcthub` |
| `control.json` | The app `control` of Pulsar's images (see above). For the old Frappe composer it was never activated; the hub's rcore uses `rokctapp.json` (Ray 2026-10-24). Its modules there: `tender`, `weather` (hub/control docker; composes an app named `control`, not `rcore`; tender is control-only per owner ruling 2026-08-18; weather composes its hub-side `src/control/` persona tree here — zones#54/#55; the `control` module itself joins when the control repo's SDK-ification lands) |
| `rpanel.json` | NOT the common set: `hosting` only (the rPanel Frappe shell, RokctAI/rPanel; composes an app named `rpanel`, not `rcore`, keeping the live hub app name as `control.json` does; rpanel installs on the hub beside `control`, which already carries the common modules; the shell commits its composed output because it is open source, Ray 2026-09-26) |

To build a given backend shell:

1. Commit `.rokct/config/app_type` in the shell repo containing the template
   name (e.g. `rcore`) — or, legacy path, copy the template to the shell
   repo's root as `composer.json` by hand.
2. Run the compose script from that shell's root as normal
   (`python3 .rokct/skills/.rok/frappe/scripts/compose.py`, provisioned by
   `.rokct/initiate.py`).

**A shell with no `composer.json` at its root and no template-naming
`app_type` marker cannot compose.** `compose_backend.py` exits early ("No
composer.json found") — the shell keeps whatever composed output was last
committed, silently stale.

**These templates are the canonical module list.** A change to a shell's SDK set
(adding a module, disabling one, changing a source path) belongs HERE, mirrored to the
shell repo's committed `composer.json` — the same canonical-template model the flutter
side uses. Editing only the shell repo's copy leaves the protocol's record of the app
graph wrong.

**Sibling checkout layout.** The relative `path` entries inside each template (e.g.
`../core/base/frappe`) are written assuming the file sits at the shell repo root — one
level up from the shell reaches the other sibling repos under `RokctAI/`. When a
sibling checkout is absent, the composer clones the module's `git` repo instead (a full
40-char commit `ref` is then required unless `ROKCT_ALLOW_UNPINNED_SDKS=1`).

**Scaffolding a brand-new shell.** Copy a template (adjusting `"name"`) into an empty
repo as `composer.json` and run compose — when the target app package
(`<name-without-_app>/`) does not exist, `compose_backend.py` lays down the tokenized
shell skeleton from `core/utils/frappe/templates/shell/` before composing (also
available on demand via `--scaffold`; existing files are never overwritten). See
`core/utils/frappe/templates/shell/README.md`.

There is currently no automated script that performs the copy/rename step — it's
manual, matching the flutter composer templates.

`tenant_erp.json` is deliberately not named `tenant.json`: `tenant` is the
persona marker in the rCore shell's `.rokct/config/app_type`, and a registry
template with that name would overwrite the pinned composer.json that
compose_product.py commits (every composed image would become the ERP docker).

## Per-module persona override and disabled templates

A module entry may carry `"personas": ["tenant", "control"]`: the composer then
copies exactly those personas' `src/<persona>/` trees (and merges their
manifest `app_type` flavor blocks) for that module, regardless of the shell's
`.rokct/config/app_type` marker. Without the key, behaviour is unchanged.

A template may list `cohosted_apps` (module-schema entries pointing at another
app's checkout on the same site). After composing, the composer fails the build
if the composed app defines any DocType that a cohosted app also defines.

A template with top-level `"enabled": false` is refused by the composer unless
`ROKCT_COMPOSE_DISABLED_TEMPLATES=1` is set. `rokcthub.json` was disabled until
the control app dropped its seven duplicate doctypes (Company Subscription,
Subscription Settings, Subscription Plan Module, Subscription Voucher, Customer
Wallet, Wallet Ledger, Tenant Payout Request). control#179 removed them and
re-exports them from the subscriptions and wallet SDKs, so the template is now
enabled and its `cohosted_apps` check against `control` passes. Its
`cohosted_apps` entry pins control to the same SHA as `fleet`/`provisioning`,
because a build without `ROKCT_ALLOW_UNPINNED_SDKS=1` (PlatformStack's image
build) refuses a mutable ref such as `main`. Repin all three together.
