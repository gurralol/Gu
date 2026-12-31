# Material Library

## Browse and try a material

Select a mesh and open **Material Properties → Material Library**. In Texture Paint, the browser icon next to **Material Assets** opens the same controls. Use the Asset Browser for native catalogs and drag-and-drop.

1. Choose the folder button to register a local pack where it lives. Select the directory containing `pack.json`. To keep a separate installed copy, open the settings button and choose **Install Material Pack**.
2. Search by name, tag, synonym or ID. The filter button narrows results by type, family, style, mapping, resolution, source, license and availability. Choose a result to inspect it. The star saves a favorite across title and version changes.
3. **Details** shows surface dimensions, required maps, editable parameters, source, sizes and a detail view where the pack provides one. The resolution describes embedded imagery. The target paint stack determines the working resolution.
4. Choose **Preview on Object** to try a compatible material, pattern, mask or filter. The mesh needs UVs. Select a paint layer before trying masks. The confirmation shows the destination. **Cancel** or Escape restores the prior material. **Apply** keeps the preview, and Undo returns to the previous stack. To choose between inserting and replacing a base material, use **Use Paint Asset** in Texture Paint.
5. Brush tips act on a Draw brush. For lighting, use the temporary preview from the 3D Viewport. Escape returns to the previous lighting.

**Local** lists linked folders and **Installed** lists managed copies. **Recent** follows successful uses. **Updates** compares locally available versions with installed versions using the same pack and item IDs. These local views do not contact an online provider.

## Manage local files

The settings button opens **Library Storage**. Choose an install folder and then either install one pack or use **Queue Offline Packs** to stage several downloaded ZIPs. The queue remembers each destination for the session. Install or remove each entry independently. Choose a ZIP with `pack.json` at its root, or choose that file inside an unpacked directory. Installation checks the complete pack and opens payloads for isolated verification, so a large pack can take several seconds.

**Active Libraries** counts the current local pack files, including previews and catalogs. Shared dependencies are counted once within their library. The storage total excludes old retained revisions and any archive kept outside the library. **Clear Preview Cache** removes reusable local thumbnail copies. Favorites, original files, installed copies and project images stay in place.

After moving a library or disconnecting a drive, choose **Refresh**. Missing items remain searchable from saved metadata. Use **Relink** to choose `pack.json` in the matching folder. For a damaged managed copy, **Repair** takes the original pack at the same version and checksum. Restoring a pack creates a fresh revision and preserves the previous files.

## Optional online packs

The globe opens **Online Libraries**. Paste a trusted [Gu-compatible hosted library URL](ONLINE.md) and choose Refresh. There is no default host. Search and resolution filtering use the saved listing for that URL. Enter the same URL after a restart to see its cache. A listing shows the cache age and the installed revision at your chosen install folder. An online listing never counts as a local asset or a clearance for redistribution.

Choose Preview to request the thumbnail or Install to review source, version, destination and size before downloading. If the host is unavailable, continue with installed materials or use **Install Local Pack** for an offline ZIP. In offline mode no new previews, transfers or metadata are requested. Existing previews remain visible. Set **Allow Online Access** in Preferences only if you intend to access a host. Command-line offline mode takes precedence.
