#!/usr/bin/env python3
"""Add fourth-player (orange) art to the client's SWF files.

    python3 web-revival/add_player4.py

Reads the SWFs under port64/app/client (and, for triviador.swf, the already
patched one in web-revival/overrides) and writes the results to
web-revival/overrides. Nothing is drawn by hand:

* every graphic whose first three frames are the red/green/blue player
  variants gets one more frame at the end, a recoloured copy of the blue one;
* the area disc, area value, archery centre and answer buttons get the extra
  frames their own numbering needs;
* the per-player slots (score box, soldier, question boxes, arrow...) get a
  fourth instance next to the third one.

Run the script patch (patch-src/four_players.py) afterwards: it imports the
changed ActionScript into the triviador.swf this produces.
"""
from __future__ import annotations

import colorsys
import copy
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CLIENT = os.path.join(ROOT, 'port64', 'app', 'client')
OUT = os.path.join(HERE, 'overrides')
FFDEC = os.path.join(ROOT, 'tools', 'ffdec', 'ffdec.jar')

ID_KEYS = ('spriteId', 'shapeId', 'characterID', 'buttonId')


def hue_of(rgb: tuple[int, int, int]) -> str:
    h, l, s = colorsys.rgb_to_hls(*[v / 255 for v in rgb])
    if s < 0.25 or l > 0.93 or l < 0.05:
        return 'gray'
    h *= 360
    if h < 20 or h > 330: return 'red'
    if h < 45: return 'orange'
    if h < 70: return 'yellow'
    if h < 165: return 'green'
    if h < 185: return 'cyan'
    if h < 260: return 'blue'
    return 'purple'


class Swf:
    def __init__(self, path: str):
        self.tree = ET.parse(path)
        self.tags = self.tree.getroot().find('tags')
        self.by: dict[str, ET.Element] = {}
        for it in self.tags:
            for k in ID_KEYS:
                if it.get(k):
                    self.by[it.get(k)] = it
        self.next_id = max((int(i) for i in self.by), default=0) + 1
        self.cache: dict[tuple, str] = {}
        self.changed = False

    # -- reading ---------------------------------------------------------
    def frames(self, sprite: ET.Element) -> list[dict[int, ET.Element]]:
        """Accumulated display list (depth -> merged placement) of each frame."""
        result, display = [], {}
        for tag in sprite.find('subTags'):
            kind = tag.get('type')
            if kind == 'ShowFrameTag':
                result.append({d: copy.deepcopy(e) for d, e in display.items()})
            elif kind.startswith('PlaceObject'):
                depth = int(tag.get('depth'))
                has_char = tag.get('placeFlagHasCharacter') == 'true'
                if has_char or depth not in display:
                    display[depth] = copy.deepcopy(tag)
                    continue
                old = display[depth]
                for child in tag:
                    found = old.find(child.tag)
                    if found is not None:
                        old.remove(found)
                    old.append(copy.deepcopy(child))
                for key, value in tag.attrib.items():
                    if key.startswith('placeFlagHas') and value == 'true':
                        old.set(key, value)
            elif kind.startswith('Remove'):
                display.pop(int(tag.get('depth')), None)
        return result

    def hues(self, cid: str, seen: set, out: dict) -> dict:
        if cid in seen or cid not in self.by:
            return out
        seen.add(cid)
        item = self.by[cid]
        for el in item.iter():
            if el.get('red') is not None and el.get('blue') is not None:
                name = hue_of((int(el.get('red')), int(el.get('green')), int(el.get('blue'))))
                out[name] = out.get(name, 0) + 1
            if el is not item and el.get('characterId'):
                self.hues(el.get('characterId'), seen, out)
        return out

    # -- recolouring -----------------------------------------------------
    def _recolour_elements(self, root: ET.Element, hues: frozenset) -> bool:
        changed = False
        for el in root.iter():
            if el.get('red') is None or el.get('blue') is None:
                continue
            rgb = (int(el.get('red')), int(el.get('green')), int(el.get('blue')))
            name = hue_of(rgb)
            if name not in hues:
                continue
            a, b = ('green', 'blue') if name == 'green' else ('red', 'blue')
            va, vb = el.get(a), el.get(b)
            el.set(a, vb); el.set(b, va)
            changed = True
        return changed

    def recolour(self, cid: str, hues: frozenset) -> str:
        """Id of a recoloured copy of a character (the same id if unaffected)."""
        key = (cid, hues)
        if key in self.cache:
            return self.cache[key]
        self.cache[key] = cid
        item = self.by.get(cid)
        if item is None:
            return cid
        clone = copy.deepcopy(item)
        changed = self._recolour_elements(clone, hues)
        for el in clone.iter():
            child = el.get('characterId')
            if el is not clone and child:
                new = self.recolour(child, hues)
                if new != child:
                    el.set('characterId', new); changed = True
        if not changed:
            return cid
        new_id = str(self.next_id)
        self.next_id += 1
        for k in ID_KEYS:
            if clone.get(k):
                clone.set(k, new_id)
        # Definitions must precede their users: right after the original.
        self.tags.insert(list(self.tags).index(item) + 1, clone)
        self.by[new_id] = clone
        self.cache[key] = new_id
        return new_id

    # -- editing ---------------------------------------------------------
    def append_frame(self, sprite: ET.Element, source: dict[int, ET.Element],
                     hues: frozenset, depths: set | None = None,
                     text: tuple[str, str] | None = None) -> None:
        """Add a frame showing `source` with the given hues recoloured."""
        current = self.frames(sprite)[-1]
        sub = sprite.find('subTags')
        new_tags = []
        for depth in sorted(current):
            new_tags.append(ET.Element('item', type='RemoveObject2Tag', depth=str(depth),
                                       forceWriteAsLong='false'))
        for depth in sorted(source):
            tag = copy.deepcopy(source[depth])
            tag.set('placeFlagMove', 'false')
            tag.set('placeFlagHasCharacter', 'true')
            cid = tag.get('characterId')
            if depths is None or depth in depths:
                tag.set('characterId', self.recolour(cid, hues) if hues else cid)
                if text:
                    tag.set('characterId', self.retext(tag.get('characterId'), *text))
                # Player colour also lives in tints and glows on the placement.
                for extra in ('colorTransform', 'surfaceFilterList'):
                    part = tag.find(extra)
                    if part is not None and hues:
                        self._recolour_elements(part, hues)
            new_tags.append(tag)
        new_tags.append(ET.Element('item', type='ShowFrameTag', forceWriteAsLong='false'))
        # Recoloured clones were inserted into self.tags; the sprite stays after them.
        end = len(sub)
        if end and sub[end - 1].get('type') == 'EndTag':
            end -= 1
        for offset, tag in enumerate(new_tags):
            sub.insert(end + offset, tag)
        sprite.set('frameCount', str(int(sprite.get('frameCount')) + 1))
        self._move_after_dependencies(sprite)
        self.changed = True

    def retext(self, cid: str, old: str, new: str) -> str:
        item = self.by.get(cid)
        if item is None:
            return cid
        clone = copy.deepcopy(item)
        changed = False
        value = clone.get('initialText')
        if value and 'III' in value:      # the ranks are written in Roman numerals
            clone.set('initialText', value.replace('III', 'IV')); changed = True
        elif value and old in value:
            clone.set('initialText', value.replace(old, new)); changed = True
        for el in clone.iter():
            child = el.get('characterId')
            if el is not clone and child:
                fresh = self.retext(child, old, new)
                if fresh != child:
                    el.set('characterId', fresh); changed = True
        if not changed:
            return cid
        new_id = str(self.next_id)
        self.next_id += 1
        for k in ID_KEYS:
            if clone.get(k):
                clone.set(k, new_id)
        self.tags.insert(list(self.tags).index(item) + 1, clone)
        self.by[new_id] = clone
        return new_id

    def _move_after_dependencies(self, sprite: ET.Element) -> None:
        children = list(self.tags)
        position = children.index(sprite)
        last = position
        for el in sprite.iter():
            cid = el.get('characterId')
            if cid and el is not sprite and cid in self.by:
                last = max(last, children.index(self.by[cid]))
        if last > position:
            self.tags.remove(sprite)
            self.tags.insert(last, sprite)

    def sprites(self) -> list[ET.Element]:
        return [it for it in list(self.tags) if it.get('type') == 'DefineSpriteTag']

    def named(self, name: str) -> list[str]:
        """Ids of the sprites placed somewhere under this instance name."""
        ids = []
        for sprite in self.sprites():
            for tag in sprite.find('subTags'):
                cid = tag.get('characterId')
                if tag.get('name') == name and cid in self.by and cid not in ids \
                        and self.by[cid].get('type') == 'DefineSpriteTag':
                    ids.append(cid)
        return ids

    def clone_instance(self, source: str, name: str, move) -> None:
        """Place a second instance of `source` as `name` wherever it appears."""
        for sprite in self.sprites():
            sub = sprite.find('subTags')
            tags = list(sub)
            used = [int(t.get('depth')) for t in tags if t.get('depth')]
            if any(t.get('name') == name for t in tags):
                continue
            originals = [t for t in tags if t.get('name') == source
                         and t.get('type', '').startswith('PlaceObject')]
            if not originals:
                continue
            depth = max(used) + 2
            for tag in originals:
                twin = copy.deepcopy(tag)
                twin.set('name', name)
                twin.set('depth', str(depth))
                matrix = twin.find('matrix')
                if matrix is not None:
                    move(matrix, sprite)
                sub.insert(list(sub).index(tag) + 1, twin)
            self.changed = True


def shift(dx: float = 0, dy: float = 0):
    def move(matrix, _sprite):
        matrix.set('translateX', str(int(float(matrix.get('translateX', '0')) + dx * 20)))
        matrix.set('translateY', str(int(float(matrix.get('translateY', '0')) + dy * 20)))
    return move


def mirror_arrow(matrix, _sprite):
    """The fourth arrow comes in mirrored vertically from the first."""
    for key in ('rotateSkew0', 'rotateSkew1'):
        matrix.set(key, str(-float(matrix.get(key, '0'))))
    matrix.set('translateY', str(int(float(matrix.get('translateY', '0')) + 40 * 20)))


INSTANCES = (
    ('BOX3', 'BOX4', shift(dy=99)),
    ('FASOLDIER3', 'FASOLDIER4', shift(dx=94)),
    ('SMALL_PBOX_2', 'SMALL_PBOX_3', shift(dy=111)),
    ('SMALL_FLAG_2', 'SMALL_FLAG_3', shift(dy=107)),
    ('S_ANIM3', 'S_ANIM4', shift(dy=109)),
    ('WAIT_SMALL_2', 'WAIT_SMALL_3', shift(dy=108)),
    ('SHOOT_SMALL_2', 'SHOOT_SMALL_3', shift(dy=108)),
    ('BOX_3', 'BOX_4', shift(dy=100)),
    ('ARROW_1', 'ARROW_4', mirror_arrow),
    ('CASTLE3', 'CASTLE4', shift(dx=62)),
    ('P3', 'P4', shift(dx=18)),
)

# Answer buttons show which players picked: new frames after the 8 originals,
# as (source frame, hues to recolour). Order: 4, 14, 24, 34, 124, 134, 234.
ANSWER_FRAMES = (
    (4, ('blue',)), (6, ('blue',)), (7, ('blue',)), (6, ('red', 'blue')),
    (8, ('blue',)), (8, ('green', 'blue')), (8, ('red', 'blue')),
)


def player_variants(swf: Swf, sprite: ET.Element) -> bool:
    """True if frames 1..3 are the red, green and blue versions of one graphic."""
    frames = swf.frames(sprite)
    if len(frames) not in (3, 4):
        return False
    def look(element):
        glow = element.find('surfaceFilterList')
        return b'' if glow is None else ET.tostring(glow)

    keys = [{(d, e.get('characterId'), look(e)) for d, e in f.items()} for f in frames[:3]]
    common = keys[0] & keys[1] & keys[2]
    for index, wanted in enumerate(('red', 'green', 'blue')):
        counts: dict[str, int] = {}
        for depth, cid, glow in keys[index] - common:
            found = swf.hues(cid, set(), {})
            if glow:
                for el in ET.fromstring(glow).iter():
                    if el.get('red') is not None and el.get('blue') is not None:
                        name = hue_of((int(el.get('red')), int(el.get('green')), int(el.get('blue'))))
                        found[name] = found.get(name, 0) + 1
            for name, n in found.items():
                counts[name] = counts.get(name, 0) + n
        others = {k: v for k, v in counts.items() if k in ('red', 'green', 'blue')}
        if not others or max(others, key=others.get) != wanted:
            return False
    return True


GAMEOVER_INSTANCES = (
    ('P3', 'P4', shift(dx=-117, dy=92)),
    ('XP3', 'XP4', shift(dx=-117, dy=92)),
    ('C_XP3', 'C_XP4', shift(dx=-117, dy=92)),
    ('XP_BG3', 'XP_BG4', shift(dx=-117, dy=92)),
    ('U3', 'U4', shift(dy=99)),
)


def process(swf: Swf, instances) -> list[str]:
    log = []
    # 1. "Rank 3" text gets a "Rank 4" frame (before colours are copied).
    for cid in swf.named('RANK'):
        sprite = swf.by[cid]
        frames = swf.frames(sprite)
        if len(frames) == 3:
            swf.append_frame(sprite, frames[2], frozenset(), text=('3', '4'))
            log.append(f'rank {cid}')
    ranks = set(swf.named('RANK'))
    # 2. Fixed layouts with their own numbering.
    for cid in swf.named('DISC'):
        sprite = swf.by[cid]
        frames = swf.frames(sprite)
        if len(frames) == 10:
            for source in (frames[4], frames[5]):
                swf.append_frame(sprite, source, frozenset({'blue'}))
            log.append(f'disc {cid}')
    for cid in swf.named('CVALUE'):
        sprite = swf.by[cid]
        frames = swf.frames(sprite)
        if len(frames) == 12:
            for source in frames[8:12]:
                swf.append_frame(sprite, source, frozenset({'blue'}))
            log.append(f'value {cid}')
    for cid in swf.named('CENTER'):
        sprite = swf.by[cid]
        frames = swf.frames(sprite)
        if len(frames) == 6:
            swf.append_frame(sprite, frames[2], frozenset({'blue'}))
            log.append(f'centre {cid}')
    for cid in swf.named('BTN'):
        sprite = swf.by[cid]
        frames = swf.frames(sprite)
        if len(frames) == 8 and {3, 7} <= set(frames[1]):
            for number, hues in ANSWER_FRAMES:
                swf.append_frame(sprite, frames[number - 1], frozenset(hues), depths={3, 7})
            log.append(f'answer button {cid}')
    # Soldier skins: the COLOR child is always red/green/blue, even where skin
    # tones outnumber the player colour.
    soldiers = set()
    for cid in swf.named('COLOR'):
        sprite = swf.by[cid]
        frames = swf.frames(sprite)
        if len(frames) == 3:
            swf.append_frame(sprite, frames[2], frozenset({'blue', 'cyan', 'purple'}))
            soldiers.add(cid)
    if soldiers:
        log.append(f'{len(soldiers)} soldier skins')
    # 3. Everything else that switches red/green/blue by frame.
    targets = [s for s in swf.sprites()
               if s.get('spriteId') not in ranks | soldiers and player_variants(swf, s)]
    for sprite in targets:
        swf.append_frame(sprite, swf.frames(sprite)[2], frozenset({'blue'}))
    log.append('colour sprites: ' + ' '.join(s.get('spriteId') for s in targets))
    # 4. A fourth instance of the per-player slots.
    for source, name, move in instances:
        swf.clone_instance(source, name, move)
    return log


def ffdec(*args: str) -> None:
    subprocess.run(['java', '-jar', FFDEC, *args], check=True,
                   stdout=subprocess.DEVNULL)


def main() -> None:
    files = ['assets/modules/triviador.swf', 'assets/modules/gameover.swf', 'assets/gfx/skin_triviador_default.swf',
             'assets/gfx/soldiers.swf', 'assets/gfx/castles.swf']
    maps = os.path.join(CLIENT, 'assets', 'gfx', 'maps')
    files += ['assets/gfx/maps/' + n for n in sorted(os.listdir(maps)) if n.endswith('.swf')]
    only = sys.argv[1:]
    with tempfile.TemporaryDirectory() as work:
        for rel in files:
            if only and not any(o in rel for o in only):
                continue
            source = os.path.join(CLIENT, rel)
            if rel.endswith('triviador.swf'):
                # The base carries the earlier script patches.
                source = os.path.join(HERE, 'build', 'triviador.base.swf')
            if not os.path.exists(source):
                continue
            xml = os.path.join(work, 'in.xml')
            ffdec('-swf2xml', source, xml)
            swf = Swf(xml)
            log = process(swf, GAMEOVER_INSTANCES if 'gameover' in rel else INSTANCES)
            if not swf.changed:
                print(f'{rel}: unchanged')
                continue
            patched = os.path.join(work, 'out.xml')
            swf.tree.write(patched, encoding='UTF-8', xml_declaration=True)
            target = os.path.join(OUT, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            ffdec('-xml2swf', patched, target)
            print(f'{rel}: ' + '; '.join(log))


if __name__ == '__main__':
    main()
