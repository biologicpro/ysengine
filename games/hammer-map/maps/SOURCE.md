# Map source and license

`dm17ish.map` is a real map from the OpenArena source repository
(revision 951), retrieved via the Q3Edit project's map-compatibility
fixtures, which record the same provenance:

- Fixture README: https://github.com/drdator/q3edit/blob/HEAD/tests/fixtures/compatibility/README.md
- OpenArena: https://openarena.ws/ — free/open-source, GPL-2.0-or-later
- License text: `LICENSE-openarena-maps.txt` in this folder (the
  OpenArena source repository's GNU GPL license)

The map is distributed under the GNU General Public License; see the
license file. No Valve/Half-Life maps or assets are used. Texture
names in the .map (e.g. `e8/e8clangfloor05`) are mapped to colours by
the converter; no OpenArena textures are bundled.

Sounds (`explosion`, `chime`) are synthesized in `main.ys` at init
(filtered noise / sine chime); no audio files are bundled.
