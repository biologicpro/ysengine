# Hammer Map

A Quake/Hammer/Worldcraft `.map` loaded into YS Engine, with event
triggers. `maps/dm17ish.map` is a real OpenArena map (GPL — see
`maps/SOURCE.md`): 162 map entities, 258 brushes, 47 patches.

## Convert

```bash
python3 tools/map2scene.py maps/dm17ish.map scenes/dm17ish.yaml
python3 tools/map2scene.py maps/dm17ish.map scenes/dm17ish-night.yaml --variant=night
```

The converter parses the text brush format (entities, keyvalues,
brush planes, patches — Quake and Valve 220 texture alignment),
solves each convex brush from its planes, and writes an editable
scene: every brush is an entity with an exact hull collider and a
texture-coloured cube look, point entities (lights, spawns, items)
become scripted markers, and trigger brushes become trigger
entities. Quake units / 32 = metres; `(x, y, z-up)` becomes
`(x, z, -y)`.

## Play

- Drag the mouse (either button): look around, left/right and
  up/down. A click also asks the browser to lock the mouse; while
  locked, plain mouse motion looks (Esc releases in a browser)
- WASD + space: move/jump; arrows also turn
- Walk to the red triggers near spawn:
  - **door trigger** — the door explodes: blast sphere, crates are
    thrown by physics impulse, explosion sound, door is blown away
    (signal `fired` connected to the door in the scene file)
  - **chime trigger** — plays a sound
  - **scene trigger** — changes scene (day <-> night variant)
- T: day/night scene; R: reset. Pickups (items/weapons) collect.

Triggers are ordinary scene entities with a `trigger` script: select
one in the Scene Editor and edit `action` (explode/sound/scene/push/
teleport/hurt), `radius`, `force`, `sound` and `target` in the
inspector. The converted map's own `trigger_push`/`trigger_teleport`/
`trigger_hurt` brushes convert to the same script.

## Limits

- Compiled BSP is not supported; the editable `.map` text source is
  the input (that is the Hammer/Worldcraft working format).
- Brush visuals are AABB-scaled cubes coloured by texture name
  (exact for axis-aligned brushes, approximate for angled ones);
  colliders are exact convex hulls. No textures are bundled.
- Patches (curved surfaces) become AABB approximations.
- Runtime `.map` parsing in YS (`parse-map` in `main.ys`) reads
  entities/keyvalues/planes; full geometry conversion is the
  converter tool, whose output scene is what the game loads.
