# Templates of Pulsar's apps

PlatformStack's `platform/scripts/build_ecosystem.sh` puts the server's apps together from these files (Ray, 2026-12-23).

| Template | App | What it is |
| --- | --- | --- |
| `control.json` | `control` | What only Sticks Platforms has: the hub, sign-ups, servers |
| `rokctapp.json` | `rcore` | What a business has |

`sdks` names each SDK as `<repo>/<sdk>`; the build takes its folder `<repo>/<sdk>/pulsar`, at the repo's main. Both apps go into
every image, since one server and one database serve the hub and all businesses.

- **A new SDK with a `pulsar/` folder** gets a line in the app it belongs to. Without one the build takes it in all the same and warns.
- **To leave an SDK out** of the images, name it in `leave_out`.
- **An SDK that is named and isn't there** stops the build.

The templates with the same names in `core/utils/frappe/composer/` belong to the old build and are frozen. Pulsar reads nothing there.
