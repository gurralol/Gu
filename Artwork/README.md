# Gu artwork

Open [index.html](index.html) locally to browse the collection. After cloning, use `git lfs pull --include="Artwork/**"` from the repository root to download the actual files.

The [color themes](Themes/) and [monochrome collection](Themes/Monochrome/) contain the original masters. Each theme has a splash scene and PNG. Its Icon folder contains the square G scene and ten transparent PNG sizes from 16 to 1024 pixels. The scenes use relative render paths pointing at the saved images. Make a working copy before rendering.

| Theme | Splash | Icon |
| --- | --- | --- |
| Jelly | [Scene](Themes/Jelly/Gu-Jelly.blend) · [PNG](Themes/Jelly/Gu-Jelly.png) | [Scene](Themes/Jelly/Icon/Gu-Jelly-G.blend) · [PNG](Themes/Jelly/Icon/Gu-Jelly-G-1024.png) |
| Midnight | [Scene](Themes/Midnight/Gu-Midnight.blend) · [PNG](Themes/Midnight/Gu-Midnight.png) | [Scene](Themes/Midnight/Icon/Gu-Midnight-G.blend) · [PNG](Themes/Midnight/Icon/Gu-Midnight-G-1024.png) |
| Sorbet | [Scene](Themes/Sorbet/Gu-Sorbet.blend) · [PNG](Themes/Sorbet/Gu-Sorbet.png) | [Scene](Themes/Sorbet/Icon/Gu-Sorbet-G.blend) · [PNG](Themes/Sorbet/Icon/Gu-Sorbet-G-1024.png) |
| OLED | [Scene](Themes/Monochrome/OLED/Gu-OLED.blend) · [PNG](Themes/Monochrome/OLED/Gu-OLED.png) | [Scene](Themes/Monochrome/OLED/Icon/Gu-OLED-G.blend) · [PNG](Themes/Monochrome/OLED/Icon/Gu-OLED-G-1024.png) |
| Darker | [Scene](Themes/Monochrome/Darker/Gu-Darker.blend) · [PNG](Themes/Monochrome/Darker/Gu-Darker.png) | [Scene](Themes/Monochrome/Darker/Icon/Gu-Darker-G.blend) · [PNG](Themes/Monochrome/Darker/Icon/Gu-Darker-G-1024.png) |
| Dark | [Scene](Themes/Monochrome/Dark/Gu-Dark.blend) · [PNG](Themes/Monochrome/Dark/Gu-Dark.png) | [Scene](Themes/Monochrome/Dark/Icon/Gu-Dark-G.blend) · [PNG](Themes/Monochrome/Dark/Icon/Gu-Dark-G-1024.png) |
| Gray | [Scene](Themes/Monochrome/Gray/Gu-Gray.blend) · [PNG](Themes/Monochrome/Gray/Gu-Gray.png) | [Scene](Themes/Monochrome/Gray/Icon/Gu-Gray-G.blend) · [PNG](Themes/Monochrome/Gray/Icon/Gu-Gray-G-1024.png) |
| Light Gray | [Scene](Themes/Monochrome/Light-Gray/Gu-Light-Gray.blend) · [PNG](Themes/Monochrome/Light-Gray/Gu-Light-Gray.png) | [Scene](Themes/Monochrome/Light-Gray/Icon/Gu-Light-Gray-G.blend) · [PNG](Themes/Monochrome/Light-Gray/Icon/Gu-Light-Gray-G-1024.png) |
| Bright | [Scene](Themes/Monochrome/Bright/Gu-Bright.blend) · [PNG](Themes/Monochrome/Bright/Gu-Bright.png) | [Scene](Themes/Monochrome/Bright/Icon/Gu-Bright-G.blend) · [PNG](Themes/Monochrome/Bright/Icon/Gu-Bright-G-1024.png) |

[Archive](Archive/) preserves six earlier scenes, alternative renders, concept art and historical scripts. Those scripts assume the original development layout. The scenes open independently. [Platform](Platform/) holds a snapshot of the packaged desktop and menu icons.

The build still uses [release/branding](../release/branding/README.md). Editing a master here does not replace the artwork in the application.

To verify a restored copy, run `sha256sum -c SHA256SUMS` inside this folder.
