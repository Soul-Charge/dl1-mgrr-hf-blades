"""Read back the staged pack against the standing-grip baseline."""
import argparse
from pathlib import Path
import re

import numpy as np

import build_murasama_draw as draw

poses = draw.poses
key = poses._bone_hash41


def matrix(values):
    # ANM2 uses modified Rodrigues parameters for rotation.
    a = np.array(values[:3])
    d = 1 + a @ a
    x, y, z = 2 * a / d
    w = 2 / d - 1
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    t = np.eye(4)
    t[:3, :3] += 2 * (w * k + k @ k)
    t[:3, 3] = values[3:6]
    return t


def arm(pose, side):
    m = np.eye(4)
    for joint in ("clavicle", "upperarm", "forearm", "hand", "handholder"):
        m = m @ matrix(pose[key(side + "_" + joint)])
        yield m


def verify(old, new):
    stand, ready, hold = [
        poses._parse_stand_reference(draw.parts(new, name)[0])
        for name in (draw.STAND, draw.READY, draw.HOLD)
    ]
    assert draw.parts(old, draw.STAND) == draw.parts(new, draw.STAND)
    original = poses.build_low_iaido_idle_anm2(draw.parts(new, draw.STAND)[0])
    assert draw.parts(new, draw.HOLD)[0] == original
    assert {h for h in ready if ready[h] != stand[h]} <= {key(n) for n in draw.LEFT_ANCHOR}
    assert all(ready[key(n)] == hold[key(n)] for n in draw.LEFT_ANCHOR)
    np.testing.assert_array_equal(list(arm(ready, "r")), list(arm(stand, "r")))
    wrist, holder = list(arm(hold, "l"))[-2:]
    blade = list(arm(hold, "r"))[-1]
    np.testing.assert_allclose(holder, blade, atol=1e-5)

    source = (Path(__file__).parents[1] / "native/mura_scabbard.cpp").read_text(encoding="utf-8")
    grip = source.split("float grip[12] = {", 1)[1].split("};", 1)[0]
    local = np.eye(4)
    local[:3] = np.array([float(v) for v in re.findall(r"-?\.\d+", grip)]).reshape(3, 4)
    # Invert the imported holder's X rotation (sin = -0.18766).
    np.testing.assert_allclose(wrist @ local, blade @ matrix(
        [np.tan(np.arcsin(.18766) / 4), 0, 0, 0, 0, 0]), atol=1e-5)
    print("Reference pose, fixed left grip and seated alignment passed")

    for table in ("anims_player", "anims_player_man_all"):
        before, after = [draw.anim.parse_animscript(*draw.parts(pack, table))
                         for pack in (old, new)]
        assert len(before.tracks) == len(after.tracks)
        assert before.actions_blob == after.actions_blob
        changed = set()
        for a, b in zip(before.tracks, after.tracks):
            assert a.name == b.name and a.events == b.events
            if a.name in {"fpp_mgrmura_melee_attack_ch_" + d + "_begin" for d in ("lr", "rl")}:
                assert b.anm_name == draw.HOLD and abs(b.fields[5] - .40) < 1e-6
                assert a.fields[:5] == b.fields[:5] and a.fields[9:] == b.fields[9:]
                assert b.fields[6:9] == (30., 0., 12.) and not b.events
                changed.add(a.name)
            elif a.name in {"fpp_mgrmura_melee_attack_ch_" + d + "_loop" for d in ("lr", "rl")}:
                assert b.anm_name == draw.HOLD and abs(b.fields[5] - .20) < 1e-6
                assert a.fields == b.fields and a.anm_name == b.anm_name
                assert len(b.events) == 24
            else:
                assert (a.fields, a.anm_name) == (b.fields, b.anm_name)
        assert len(changed) == 2
        print(table, len(after.tracks), "tracks, only 2 windups allowed, loop FX preserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("staged")
    args = parser.parse_args()
    with draw.rpack.Rpack(args.baseline) as old, draw.rpack.Rpack(args.staged) as new:
        verify(old, new)
