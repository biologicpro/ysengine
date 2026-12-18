#!/usr/bin/env python3
"""Convert a Quake/Hammer/Worldcraft .map (text brush format) into a
YS Engine scene YAML that the Scene Editor can open and edit.

Format (Quake .map, as written by Hammer/Worldcraft/GtkRadiant):
  entity  := { "key" "value" ... brush* }
  brush   := { plane+ }            a convex solid
  plane   := ( x y z ) ( x y z ) ( x y z ) TEXTURE u v rot sx sy ...
  patch   := { patchDef2 { TEXTURE ( w h ... ) ( ( x y z u v ) ... ) } }
The three points define the plane; the solid is the intersection of
the half-spaces behind each plane. worldspawn holds the structural
brushes; other entities are point entities (classname + origin) or
brush entities (func_*, trigger_*).

Conversion: Quake units / 32 = metres, (x, y, z-up) -> (x, z, -y).
Each brush becomes one editable scene entity: an AABB-scaled cube
look (exact for axis-aligned brushes, an approximation for angled
ones) with an exact convex-hull physics collider from the brush
vertices, coloured by texture name. Point entities become scripted
markers (lights, spawns, pickups); trigger brushes become trigger
entities. Patches (curved surfaces) become AABB approximations.

Usage: map2scene.py MAP OUT.yaml [--variant day|night]
"""
import itertools, math, re, sys

SCALE = 1.0 / 32.0

def conv(p):
    """Quake (x east, y north, z up) -> YS (x east, y up, z south)."""
    return [p[0] * SCALE, p[2] * SCALE, -p[1] * SCALE]

def sub(a, b): return [a[i] - b[i] for i in range(3)]
def cross(a, b): return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
def dot(a, b): return sum(a[i]*b[i] for i in range(3))

def plane_of(pts):
    n = cross(sub(pts[0], pts[1]), sub(pts[2], pts[1]))
    ln = math.sqrt(dot(n, n)) or 1.0
    n = [c / ln for c in n]
    return n, dot(n, pts[0])   # solid: dot(n, x) <= d

def brush_vertices(planes):
    """Vertices of the convex solid: triple-plane intersections that
    satisfy every half-space."""
    verts = []
    for combo in itertools.combinations(range(len(planes)), 3):
        (n1, d1), (n2, d2), (n3, d3) = (planes[i] for i in combo)
        # Solve [n1;n2;n3] x = [d1;d2;d3] via Cramer's rule.
        c23, c31, c12 = cross(n2, n3), cross(n3, n1), cross(n1, n2)
        det = dot(n1, c23)
        if abs(det) < 1e-9:
            continue
        x = [(d1*c23[i] + d2*c31[i] + d3*c12[i]) / det for i in range(3)]
        if all(dot(n, x) <= d + 0.05 for n, d in planes):
            if not any(math.dist(x, v) < 0.05 for v in verts):
                verts.append(x)
    return verts

TOKEN = re.compile(r'"([^"]*)"|([{}()])|([^\s{}()"]+)')

def tokenize(text):
    text = re.sub(r'//[^\n]*', '', text)
    return [m.group(1) if m.group(1) is not None else (m.group(2) or m.group(3))
            for m in TOKEN.finditer(text)]

class Parser:
    def __init__(self, toks): self.toks, self.i = toks, 0
    def peek(self): return self.toks[self.i] if self.i < len(self.toks) else None
    def next(self):
        t = self.peek(); self.i += 1; return t
    def expect(self, t):
        got = self.next()
        if got != t: raise ValueError(f'expected {t!r}, got {got!r}')

def parse_map(text):
    """-> [{keys: {...}, brushes: [{planes, textures}], patches: [...]}]"""
    p = Parser(tokenize(text))
    entities = []
    while p.peek() is not None:
        p.expect('{')
        ent = {'keys': {}, 'brushes': [], 'patches': []}
        while p.peek() != '}':
            if p.peek() == '{':
                p.next()
                if p.peek() in ('patchDef2', 'patchDef3'):
                    ent['patches'].append(parse_patch(p))
                else:
                    ent['brushes'].append(parse_brush(p))
                p.expect('}')
            else:
                k, v = p.next(), p.next()
                ent['keys'][k] = v
        p.expect('}')
        entities.append(ent)
    return entities

def parse_brush(p):
    planes, textures = [], []
    while p.peek() != '}':
        pts = []
        for _ in range(3):
            p.expect('(')
            pts.append([float(p.next()) for _ in range(3)])
            p.expect(')')
        textures.append(p.next())
        # Texture alignment: either Quake (u v rot sx sy [flags]) or
        # Valve 220 ([ ux uy uz uoff ] [ vx vy vz voff ] rot sx sy).
        if p.peek() == '[':
            for _ in range(2):
                while p.next() != ']':
                    pass
            for _ in range(3): p.next()
        else:
            while p.peek() not in ('(', '}', None):
                p.next()
        planes.append(plane_of(pts))
    return {'planes': planes, 'textures': textures}

def parse_patch(p):
    p.next()  # patchDef2
    p.expect('{')
    texture = p.next()
    p.expect('(')
    dims = []
    while p.peek() != ')':
        dims.append(p.next())
    p.expect(')')
    pts = []
    p.expect('(')
    while p.peek() != ')':
        p.expect('(')
        while p.peek() != ')':
            p.expect('(')
            row = [float(p.next()) for _ in range(5)]  # x y z u v
            pts.append(row[:3])
            p.expect(')')
        p.expect(')')
    p.expect(')')
    p.expect('}')
    return {'texture': texture, 'points': pts}

PALETTE = {
    'floor': '#7a828f', 'clangfloor': '#8b93a1', 'trimlight': '#ffd166',
    'base': '#5d6675', 'warning': '#e0a458', 'sky': '#87b5d9',
    'NULL': '#4a505c', 'common': '#6b7280', 'caulk': '#4a505c',
    'clip': '#4a505c', 'trigger': '#e5484d', 'water': '#3a7bd5',
    'lava': '#e5484d', 'slime': '#58b368',
}
def color_for(texture, night=False):
    name = texture.lower()
    for key, col in PALETTE.items():
        if key in name:
            return col
    h = sum(name.encode()) % 360
    # Deterministic muted colour per texture name.
    import colorsys
    r, g, b = colorsys.hls_to_rgb(h / 360.0, 0.32 if night else 0.45, 0.35)
    return '#%02x%02x%02x' % (int(r*255), int(g*255), int(b*255))

def fmt(v):
    if isinstance(v, list): return '[' + ', '.join(fmt(x) for x in v) + ']'
    if isinstance(v, dict): return '{' + ', '.join(f'{k}: {fmt(x)}' for k, x in v.items()) + '}'
    if isinstance(v, bool): return 'true' if v else 'false'
    if isinstance(v, str): return "'" + v + "'" if any(c in v for c in ':#') else v
    return '%g' % round(v, 4)

def entity_yaml(e):
    lines, first = [], True
    for k, v in e.items():
        lines.append(('- ' if first else '  ') + f'{k}: {fmt(v)}')
        first = False
    return lines

def aabb(verts):
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    center = [(lo[i] + hi[i]) / 2 for i in range(3)]
    size = [max(hi[i] - lo[i], 0.02) for i in range(3)]
    return center, size

def brush_entity(idx, brush, classname, night):
    verts = [conv(v) for v in brush_vertices(brush['planes'])]
    if len(verts) < 4:
        return None
    center, size = aabb(verts)
    texs = [t for t in brush['textures'] if t not in ('NULL', 'common/caulk')] or brush['textures']
    tex = max(set(texs), key=texs.count)
    rel = [[round(v[i] - center[i], 4) for i in range(3)] for v in verts]
    return {
        'id': f'brush{idx}', 'pos': [round(c, 4) for c in center],
        'scale': [round(s, 4) for s in size],
        'look': {'mesh': 'cube', 'color': color_for(tex, night)},
        'body': {'type': 'fixed', 'shape': 'hull', 'points': rel, 'friction': 0.8},
        # No script: static geometry must not cost a script-step
        # call every tick (402 scripted entities made the map slow).
        'props': {'texture': tex, 'classname': classname},
        'tags': ['brush', classname],
    }

def origin_of(keys):
    o = [float(x) for x in keys.get('origin', '0 0 0').split()]
    return [round(c, 4) for c in conv(o)]

def convert(entities, variant='day'):
    night = variant == 'night'
    out, stats = [], {'brushes': 0, 'patches': 0, 'points': 0, 'skipped': 0}
    brush_idx = 0
    spawn = None
    for ent in entities:
        keys = ent['keys']
        classname = keys.get('classname', 'unknown')
        if classname in ('worldspawn', 'func_group'):
            for brush in ent['brushes']:
                e = brush_entity(brush_idx, brush, classname, night)
                brush_idx += 1
                if e: out.append(e); stats['brushes'] += 1
                else: stats['skipped'] += 1
            for patch in ent['patches']:
                verts = [conv(p) for p in patch['points']]
                if not verts: continue
                center, size = aabb(verts)
                out.append({
                    'id': f'patch{stats["patches"]}', 'pos': [round(c,4) for c in center],
                    'scale': [round(s,4) for s in size],
                    'look': {'mesh': 'cube', 'color': color_for(patch['texture'], night)},
                    'body': {'type': 'fixed', 'shape': 'box',
                             'size': [round(s,4) for s in size], 'friction': 0.8},
                    'props': {'texture': patch['texture'], 'classname': 'patch'},
                    'tags': ['brush', 'patch']})
                stats['patches'] += 1
        elif ent['brushes']:
            # Brush entities: triggers and movers keep their volume.
            for brush in ent['brushes']:
                e = brush_entity(brush_idx, brush, classname, night)
                brush_idx += 1
                if not e: continue
                stats['brushes'] += 1
                if classname.startswith('trigger_'):
                    action = {'trigger_push': 'push', 'trigger_teleport': 'teleport',
                              'trigger_hurt': 'hurt'}.get(classname, 'sound')
                    e['script'] = 'trigger'
                    e['props'] = {'action': action, 'radius': 2.2, 'force': 14,
                                  'sound': 'chime', 'target': 'dm17ish',
                                  'classname': classname,
                                  'targetname': keys.get('targetname', ''),
                                  'target': keys.get('target', '')}
                    e['body'] = {'type': 'fixed', 'shape': 'box',
                                 'size': e['scale'], 'sensor': True}
                    e['look'] = {'mesh': 'cube', 'color': '#e5484d88'}
                    e['tags'] = ['trigger', classname]
                out.append(e)
        else:
            pos = origin_of(keys)
            stats['points'] += 1
            if classname == 'info_player_deathmatch' and spawn is None:
                spawn = (pos, float(keys.get('angle', 0)))
                continue
            kind = ('lamp' if classname == 'light' else
                    'spawn' if classname.startswith('info_player') else
                    'pickup' if classname.startswith(('item_', 'weapon_')) else
                    'marker')
            color = {'lamp': '#ffe9a8', 'spawn': '#37e08b',
                     'pickup': '#ffd166', 'marker': '#b48ce0'}[kind]
            out.append({
                'id': f'{classname}-{stats["points"]}', 'pos': pos,
                'scale': [0.45, 0.45, 0.45],
                'look': {'mesh': 'sphere', 'color': color},
                # Only pickups have per-tick logic; lamps/spawns/
                # markers are data (props/tags), no script.
                **({'script': kind} if kind == 'pickup' else {}),
                'props': {'classname': classname,
                          'targetname': keys.get('targetname', ''),
                          'target': keys.get('target', '')},
                'tags': [kind, classname]})
    # The player, at the first deathmatch spawn.
    if spawn:
        pos, angle = spawn
        out.append({'id': 'player', 'prefab': 'player',
                    'pos': [pos[0], pos[1] + 0.95, pos[2]],
                    'props': {'yaw': round(math.radians(angle - 90), 4)}})
    # Demo event triggers near spawn (editable in the inspector):
    # a door that explodes, a chime, and a scene change. Placed
    # relative to spawn so they work on any converted map.
    if spawn:
        sx, sy, sz = spawn[0]
        base_y = sy + 0.4
        out.append({'id': 'door-explode', 'prefab': 'door',
                    'pos': [round(sx + 3.2, 3), round(base_y + 0.85, 3), round(sz, 3)]})
        for i in range(3):
            out.append({'id': f'crate{i+1}', 'prefab': 'crate',
                        'pos': [round(sx + 3.2, 3), round(base_y + 0.45 + i * 0.95, 3),
                                round(sz + 1.2, 3)]})
        trig = [
            ('trigger-door', sx + 1.6, sz, 'explode'),
            ('trigger-chime', sx - 2.2, sz, 'sound'),
            ('trigger-scene', sx, sz - 3.0, 'scene'),
        ]
        for tid, tx, tz, action in trig:
            out.append({
                'id': tid, 'pos': [round(tx, 3), round(base_y + 0.8, 3), round(tz, 3)],
                'scale': [1.6, 2.2, 1.6],
                'look': {'mesh': 'cube', 'color': '#e5484d66'},
                'body': {'type': 'fixed', 'shape': 'box',
                         'size': [1.6, 2.2, 1.6], 'sensor': True},
                'script': 'trigger',
                'props': {'action': action, 'radius': 1.5, 'force': 16,
                          'sound': 'chime',
                          'target': 'dm17ish-night' if variant == 'day' else 'dm17ish',
                          'classname': 'trigger_demo', 'targetname': tid},
                'signals': {'fired': ['door-explode']} if action == 'explode' else {},
                'tags': ['trigger', 'demo']})
    return out, stats

def main(argv):
    variant = 'day'
    args = [a for a in argv[1:] if not a.startswith('--')]
    for a in argv[1:]:
        if a.startswith('--variant='):
            variant = a.split('=', 1)[1]
    src, dst = args[0], args[1]
    entities = parse_map(open(src).read())
    scene, stats = convert(entities, variant)
    lines = [f'# Converted from {src.split("/")[-1]} by tools/map2scene.py'
             f' (variant: {variant}).',
             '# Every brush is an editable entity with a hull collider;',
             '# Only triggers/pickups carry scripts; static brushes and markers',
             '# are script-free data so script-step stays cheap.',
             'physics: {dim: 3, gravity: [0, -9.8, 0]}', 'entities:']
    for e in scene:
        lines += entity_yaml(e)
    open(dst, 'w').write('\n'.join(lines) + '\n')
    print(f'{src}: {len(entities)} map entities -> {len(scene)} scene entities '
          f'({stats["brushes"]} brushes, {stats["patches"]} patches, '
          f'{stats["points"]} point entities, {stats["skipped"]} skipped) -> {dst}')

if __name__ == '__main__':
    main(sys.argv)
