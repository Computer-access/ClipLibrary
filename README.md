# Clip Library for NVDA

An NVDA add-on that keeps the text you copy, lets you save it in named groups, find it by typing a few
words, and paste it back into the window where you were working.

- Press NVDA+Alt+V to open the library.
- Paste as one line or in another case; collect several pieces with NVDA+Alt+C.
- Use {date}, {time} and {cursor} in saved text.
- Password managers are never recorded.

The full help is in [addon/doc/en/readme.md](addon/doc/en/readme.md). Kannada translation included.

## Download

Get the `.nvda-addon` file from the [Releases](../../releases) page and open it to install.

## Building

Only Python 3 is needed:

    python build.py

This makes `dist/clipLibrary-<version>.nvda-addon`. `python build.py --strings` lists the strings a
translation does not have yet.

Making a release: raise `version` in `addon/manifest.ini`, then send a tag, for example
`git tag v1.1.0` and `git push origin v1.1.0`. GitHub builds the add-on and attaches it to the release.

## Licence

GNU General Public License version 2, see [LICENSE](LICENSE). Author: Dr. Narayan B Raikar.
