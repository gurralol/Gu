# Gu artwork

Choose a preset in Preferences → Themes. Gu uses the saved preset filename to
select embedded artwork at startup and when switching themes.

| Theme | Splash | Window and About icon |
| --- | --- | --- |
| Gu Jelly and other presets | `splash.png` | `gu_icon.png` (rendered pink G by default) |
| Gu Midnight | `gu_midnight_splash.png` | `gu_midnight_icon.png` |
| Gu Sorbet | `gu_sorbet_splash.png` | `gu_sorbet_icon.png` |
| Gu Chroma OLED (Ultraviolet) | `gu_chroma_oled_splash.png` | `gu_chroma_oled_icon.png` |
| Gu Chroma Darker (Black Cherry) | `gu_chroma_darker_splash.png` | `gu_chroma_darker_icon.png` |
| Gu Chroma Dark (Arctic Blue) | `gu_chroma_dark_splash.png` | `gu_chroma_dark_icon.png` |
| Gu Chroma Gray (Tangerine) | `gu_chroma_gray_splash.png` | `gu_chroma_gray_icon.png` |
| Gu Chroma Light Gray (Aqua) | `gu_chroma_light_gray_splash.png` | `gu_chroma_light_gray_icon.png` |
| Gu Chroma Bright (Bubblegum) | `gu_chroma_bright_splash.png` | `gu_chroma_bright_icon.png` |
| Gu Monochrome OLED | `gu_oled_splash.png` | `gu_oled_icon.png` |
| Gu Monochrome Darker | `gu_darker_splash.png` | `gu_darker_icon.png` |
| Gu Monochrome Dark | `gu_dark_splash.png` | `gu_dark_icon.png` |
| Gu Monochrome Gray | `gu_gray_splash.png` | `gu_gray_icon.png` |
| Gu Monochrome Light Gray | `gu_light_gray_splash.png` | `gu_light_gray_icon.png` |
| Gu Monochrome Bright | `gu_bright_splash.png` | `gu_bright_icon.png` |

Project, application template and custom splash overrides retain priority.
The Chroma presets also show their rendered G in the top menu. Other presets keep
the dedicated Gu menu SVG. Linux window icons update on X11 and
on Wayland compositors with the toplevel icon protocol. On KDE Plasma, the running window selects a matching hidden desktop entry.
The main launcher keeps the packaged default. Portable installations need the
`gu-*.desktop` entries registered alongside `gu.desktop`. The themed icon PNGs are transparent 256 × 256
images, and all splash PNGs have a 2:1 aspect ratio.

For a portable KDE install, set each hidden entry’s `Exec` to the absolute
path of the application followed by `%f`, and `Icon` to the absolute path of
the matching PNG in the same install directory.

## Changing the packaged default

To switch the default icon, run one of these commands from the source root with Pillow installed,
then rebuild and install the application.

| Icon | Command |
| --- | --- |
| Jelly G (default) | `python3 release/branding/generate.py` |
| 1 · Smiling flower | `python3 release/branding/generate.py --icon flower` |
| 2 · Pink G and star | `python3 release/branding/generate.py --icon initial` |
| 3 · Winking flower | `python3 release/branding/generate.py --icon wink` |

The generator packages the selected transparent PNG for the default About dialog,
window icons, and desktop launchers. Theme-colored controls use a simplified SVG.
Keep the generated files together when changing the default. The splash is a separate
2:1 image in `splash.png` and stays the same when switching icons.
