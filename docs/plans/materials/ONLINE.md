# Optional hosted material libraries

## Compatibility review

The native asset system in `AS_remote_library.hh` supports version limits, a main blend file, additional files, previews, byte sizes and hashed URLs. It requests remote libraries registered in Preferences. The Python downloader reads `_asset-library-meta.json`, chooses `api_versions.v1`, then manages listing files, HTTP metadata, backups and asset caches. The remote schema supports author, license, tags and custom properties. Existing native catalogs and downloaded assets should continue to use this system.

Material packs also need a complete dependency graph, immutable IDs, revision pinning across files, license provenance, resolution variants and atomic installation or repair. A normal listing does not declare this transaction or the checksums of the associated Material Paint manifests. Downloading arbitrary asset files as material packs would bypass these checks. Registering a remote library would also opt the user into the native refresh schedule. The material browser needs explicit, per-request network use.

The chosen extension is an optional `gu_materials` field in Blender's **existing** top-level JSON, alongside `api_versions`, `name` and `contact`. It uses the native URLWithHash shape with a relative JSON URL and `SHA256:` followed by lowercase hex. The standard parser still sees the same v1 listing. Ordinary remote libraries without this extension stay in the native Asset Browser. A separate URL-specific companion cache avoids writing into locked native index or HTTP cache directories. Validated downloads go through Gu's existing pack installer and asset registration. No second installed-asset database is needed.

Access is opt-in. The user selects a trusted HTTPS library and requests a refresh. Plain HTTP is permitted only for tests on 127.0.0.1. Credentials, redirects and cross-host file references are outside the format. Gu uses Blender's effective online setting including command-line overrides. Offline startup, local packs and opened projects do not depend on a server. No library is hosted or published by these changes.
