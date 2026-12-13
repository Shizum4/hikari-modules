# Hikari Modules

The module store for [Hikari Music](https://github.com/Shizum4/hikari-music). Hikari reads `index.json` from this repo,
shows each module with its pictures, and installs the zip next to it. No account, no sign-in, nothing to pay.

These modules were made by the Mochy Music community and shared in Mochy's forum. They are collected here with their
original makers' names so Hikari can offer them in its own store. They belong to the people who made them.

## Credits

- Every module keeps the author it was published with (see `author` in `index.json` and the module's own `manifest.json`).
  Some makers never filled that in, those show as "Community".
- `origin` in `index.json` names the original forum post, and `modules/<name>/` holds the exact module that was posted.
- Mochy Music is free software by realidkroo, GPL-3.0: https://github.com/realidkroo/mochy-music
- If you made one of these and want it credited differently, changed, or removed, open an issue and it is done.

## Layout

```
index.json                    the store's list: every module, its pictures, charts and categories
modules/<name>/<name>-<version>.zip   the module, ready for Hikari to install
media/<name>/                 icon.webp, banner.webp and preview-N.webp for the store page
tools/build_repo.py           how the list and the folders were made from a folder of downloaded posts
```

## What is not here

The store only carries modules that are plain files: settings, pictures, fonts, shaders. A module that brings its own
program code (an `.apk`, `.dex`, `.so`, `.jar` or scripts) is left out, because that code would run inside the app.
That covers the streaming-service modules (Tidal, Qobuz, Deezer, Muzo) and DOOM.

## Adding a module

1. Put the module's zip in a folder with its screenshots, named like `<forum post id>_<file name>`.
2. Run `python3 -I tools/build_repo.py <that folder> .` and commit the result.
