# Optional hosted material libraries

## Compatibility review

The native asset system in `AS_remote_library.hh` supports version limits, a main blend file, additional files, previews, byte sizes and hashed URLs. It requests remote libraries registered in Preferences. The Python downloader reads `_asset-library-meta.json`, chooses `api_versions.v1`, then manages listing files, HTTP metadata, backups and asset caches. The remote schema supports author, license, tags and custom properties. Existing native catalogs and downloaded assets should continue to use this system.

Material packs also need a complete dependency graph, immutable IDs, revision pinning across files, license provenance, resolution variants and atomic installation or repair. A normal listing does not declare this transaction or the checksums of the associated Material Paint manifests. Downloading arbitrary asset files as material packs would bypass these checks. Registering a remote library would also opt the user into the native refresh schedule. The material browser needs explicit, per-request network use.

The chosen extension is an optional `gu_materials` field in Blender's **existing** top-level JSON, alongside `api_versions`, `name` and `contact`. It uses the native URLWithHash shape with a relative JSON URL and `SHA256:` followed by lowercase hex. The standard parser still sees the same v1 listing. Ordinary remote libraries without this extension stay in the native Asset Browser. A separate URL-specific companion cache avoids writing into locked native index or HTTP cache directories. Validated downloads go through Gu's existing pack installer and asset registration. No second installed-asset database is needed.

Access is opt-in. The user selects a trusted HTTPS library and requests a refresh. Plain HTTP is permitted only for tests on 127.0.0.1. Credentials, redirects and cross-host file references are outside the format. Gu uses Blender's effective online setting including command-line overrides. Offline startup, local packs and opened projects do not depend on a server. No library is hosted or published by these changes.

## Provider review, 2026-12-31 UTC

These checks distinguish permission to use a released asset from access to the host, metadata, examples and branding. Neither third-party service is connected. No provider data, thumbnails, credentials or assets were downloaded for the fixtures. Before enabling a provider, repeat these checks and record a policy for caching and distribution with each release.

### Poly Haven

- The [API terms §§2–4](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md) and [API overview](https://polyhaven.com/our-api) allow commercial access, require identification by an application-specific User-Agent or Referer and require visible source credit for live results without implying endorsement. Avoid disruptive traffic. Service availability is not guaranteed.
- The [asset license and site terms §§3–5](https://polyhaven.com/license) allow reuse and redistribution of downloaded CC0 assets without mandatory credit. The website places separate restrictions on scraping, branding and example renders. API data retain underlying rights. The reviewed provisions do not set a specific cache lifetime or grant general redistribution rights for website previews.
- Decision for Gu: allow local use of acquired CC0 assets with source records, independently render thumbnails and keep API integration disabled pending review of the proposed metadata cache and preview rights. No public catalog mirroring.

### ambientCG

- The [API overview](https://docs.ambientcg.com/api/) describes programmatic search and download and cautions about availability. The [v3 API](https://docs.ambientcg.com/api/v3/) uses GET and supports optional authenticated benefits. The [asset endpoint](https://docs.ambientcg.com/api/v3/assets/) lists preview, thumbnail and download fields and allows at most 500 results per page. This is a page limit, not a rate allowance.
- The [asset license](https://docs.ambientcg.com/license/) permits commercial reuse, modification and redistribution of assets under CC0 without required attribution. The reviewed pages do not establish an API cache lifetime, a request-rate budget or blanket redistribution rights for preview images, metadata or restricted benefits.
- Decision for Gu: allow local use of released CC0 assets with source records and original renders. Keep automated access, gated files and provider previews disabled until the integration terms and rate policy have been confirmed. Use neither API tokens nor subscriber-only content in fixtures or packs.

## Gu listing format, revision 1

The companion JSON has integer `schema` equal to 1, a positive monotonically increasing `version` and an array `packs`. Every entry declares `id`, `version`, `title`, `tags`, `resolution` in pixels, `preview`, `archive` and `manifest_sha256` for the enclosed pack.json. Preview and archive each have a same-library relative `path`, positive `bytes` and SHA-256 hex `sha256`. Provide PNG thumbnails up to 1024 px and ZIP archives in the existing install format. Use a distinct pack ID for each available resolution. This listing is for discovery and cannot certify distribution rights. See the generated fixture in `tests/python/sculpt_paint/materials/remote_fixture.py`.

Search operates on cached names, tags and IDs. Refresh requests two JSON files. A separate preview request caches one thumbnail by digest. A transfer requests the selected resolution only. Requests are spaced by at least 250 ms per host in this session. A busy host's Retry-After delays further attempts. Socket timeout is eight seconds, with a 30-second budget per metadata response and a 30-minute transfer limit. There is no background prefetch or automatic retry.

## Transfer and trust

In **Material Library**, choose the globe. Supply a trusted hosted library URL and press Refresh. Filter by text and optional exact pixel resolution. Preview requests one PNG. Install shows the version, origin, compressed size and local destination for the selected pack. Only confirm for a host you trust. Digests detect corruption and revision changes. A publisher controls its own metadata and cannot establish its trustworthiness by supplying checksums.

An interrupted download can resume on the next explicit install of the same version if the host offers a strong ETag and accepts byte ranges. Gu discards a mismatched range. Without resume support a new full response starts at zero. The transfer checks space, MIME type and sizes, then verifies archive and manifest digests, membership, item dependencies and IDs. It rechecks the listing before handing the result to the local installer for isolated Blender inspection. Esc stops transfer as soon as the active read returns. Final local installation runs synchronously.

## Updates, retirement and repair

1. Refresh the hosted listing. When a newer version is offered, confirm **Update**. The installer verifies the complete package before switching the managed library. Existing material copies remain local and editable. A stale selection or changed pack detected during a download requires a fresh selection.
2. A host retires a listing by removing it in a higher index revision. The next successful refresh removes it from discovery. Installed material packs and open or saved projects are left alone. While offline, consult the age of the listing. Contact the publisher for a replacement pack if needed.
3. For an exact repair, use **Material Library → Library Storage → Repair** with a local copy of the same pack and version. If that package is unavailable, install the publisher's new revision instead. To replace a material in a project, keep the current file, apply the replacement to a copy and compare the results. Only remove older managed libraries after checking dependent work.
4. These steps install local copies. Neither the browser nor the tests publish anything externally. Public distribution requires separate approval and a completed release review.

## Combined installation check

Run `tests/python/sculpt_paint/materials/remote_install.py` in factory Blender with `--disable-autoexec --offline-mode --python-exit-code 1`. Its automated test creates a temporary studio pack. For the launch gate append `-- Stage5/Packs/stylized.zip Stage5/Install/Hosted.json` using absolute paths. The controlled child process enables online access only for the loopback fixture, without changing global preferences. A second process checks the local installation offline after the host stops.

For the matching offline check use `tools/painting/library/launch_migrate.py`. Compare the project digest in `Install/Migration.json` with `Migration.blend`, the download digest in `Install/Hosted.json` with `Packs/stylized.zip`, and the hosted ID count with the Stylized install report. Each run should indicate a fresh offline reopen. Combine the five per-pack ID lists from the migration order. Check that the six pilot IDs remain present and that the list and its distinct IDs both total 970.
