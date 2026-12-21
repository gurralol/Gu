# Gu artwork

Open [index.html](index.html) locally to browse the collection. After cloning, use `git lfs pull --include="Artwork/**"` from the repository root to download the actual files.

Each theme has a splash scene and PNG. Its Icon folder contains the square G scene and ten transparent PNG sizes from 16 to 1024 pixels. The scenes use relative render paths pointing at the saved images. Make a working copy before rendering.

| Theme | Splash | Icon |
| --- | --- | --- |
| Jelly | [Scene](Jelly/Gu-Jelly.blend) · [PNG](Jelly/Gu-Jelly.png) | [Scene](Jelly/Icon/Gu-Jelly-G.blend) · [PNG](Jelly/Icon/Gu-Jelly-G-1024.png) |
| Midnight | [Scene](Midnight/Gu-Midnight.blend) · [PNG](Midnight/Gu-Midnight.png) | [Scene](Midnight/Icon/Gu-Midnight-G.blend) · [PNG](Midnight/Icon/Gu-Midnight-G-1024.png) |
| Sorbet | [Scene](Sorbet/Gu-Sorbet.blend) · [PNG](Sorbet/Gu-Sorbet.png) | [Scene](Sorbet/Icon/Gu-Sorbet-G.blend) · [PNG](Sorbet/Icon/Gu-Sorbet-G-1024.png) |
| OLED | [Scene](OLED/Gu-OLED.blend) · [PNG](OLED/Gu-OLED.png) | [Scene](OLED/Icon/Gu-OLED-G.blend) · [PNG](OLED/Icon/Gu-OLED-G-1024.png) |
| Darker | [Scene](Darker/Gu-Darker.blend) · [PNG](Darker/Gu-Darker.png) | [Scene](Darker/Icon/Gu-Darker-G.blend) · [PNG](Darker/Icon/Gu-Darker-G-1024.png) |
| Dark | [Scene](Dark/Gu-Dark.blend) · [PNG](Dark/Gu-Dark.png) | [Scene](Dark/Icon/Gu-Dark-G.blend) · [PNG](Dark/Icon/Gu-Dark-G-1024.png) |
| Gray | [Scene](Gray/Gu-Gray.blend) · [PNG](Gray/Gu-Gray.png) | [Scene](Gray/Icon/Gu-Gray-G.blend) · [PNG](Gray/Icon/Gu-Gray-G-1024.png) |
| Light Gray | [Scene](Light-Gray/Gu-Light-Gray.blend) · [PNG](Light-Gray/Gu-Light-Gray.png) | [Scene](Light-Gray/Icon/Gu-Light-Gray-G.blend) · [PNG](Light-Gray/Icon/Gu-Light-Gray-G-1024.png) |
| Bright | [Scene](Bright/Gu-Bright.blend) · [PNG](Bright/Gu-Bright.png) | [Scene](Bright/Icon/Gu-Bright-G.blend) · [PNG](Bright/Icon/Gu-Bright-G-1024.png) |

[Archive](Archive/) preserves six earlier scenes, alternative renders, concept art and historical scripts. Those scripts assume the original development layout. The scenes open independently. [Platform](Platform/) holds a snapshot of the packaged desktop and menu icons.

The build still uses [release/branding](../release/branding/README.md). Editing a master here does not replace the artwork in the application.

To verify a restored copy, run `sha256sum -c SHA256SUMS` inside this folder.
