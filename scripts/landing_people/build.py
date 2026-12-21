# Rocketbox (MIT) odamlarini va harakatlarini demo do'kon uchun ixcham fayllarga o'giradi
# (static/landing/people/: <id>.bin + WebP teksturalar, anims.bin). Tartib:
#   1) python fetch.py            — manba FBX / TGA fayllar ish papkasiga (PEOPLE_SRC, standart ./rb; ~0,9 GB)
#   2) ish papkasida `npm i fbx2gltf` (yoki FBX2GLTF=<yo'l>)
#   3) python -I build.py avatars|anims|all [faqat_id ...]   (numpy + Pillow kerak)
#   4) python -I uniform.py       — kassirlar ko'ylagi (c08 / c14 / c15)
# Yuklab olingan fayllar begona ma'lumot: skriptlar shu papkada qolsin, ish papkasiga ko'chirilmasin.
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import json, struct, subprocess
import numpy as np
from PIL import Image
from glb import Glb, mat

RB = os.environ.get("PEOPLE_SRC", os.path.join(os.getcwd(), "rb"))
OUT = os.environ.get("PEOPLE_OUT", os.path.join(HERE, "..", "..", "static", "landing", "people"))
FBX2GLTF = os.environ.get("FBX2GLTF", os.path.join(RB, "node_modules/fbx2gltf/bin/Darwin/FBX2glTF"))

AVATARS = {
    "m02": "Male_Adult_02", "m06": "Male_Adult_06", "m07": "Male_Adult_07", "m08": "Male_Adult_08", "m11": "Male_Adult_11",
    "m14": "Male_Adult_14", "m15": "Male_Adult_15", "m20": "Male_Adult_20",
    "f01": "Female_Adult_01", "f05": "Female_Adult_05", "f06": "Female_Adult_06", "f07": "Female_Adult_07", "f09": "Female_Adult_09",
    "f14": "Female_Adult_14", "f15": "Female_Adult_15", "sec": "Security_Male_01", "kid": "Male_Child_01",
}
# chiqish nomi: (manba, boshlanish s, uzunlik s, qadam (24 kadr/s dan), aylanma turi)
CLIPS = {
    "m_walk": ("m_walk_neutral", 0, 0, 1, "walk"), "f_walk": ("f_walk_neutral", 0, 0, 1, "walk"),
    "m_slow": ("m_walk_slow_01", 0, 0, 1, "walk"), "f_slow": ("f_walk_slow_01", 0, 0, 1, "walk"),
    "m_idle": ("m_idle_neutral_01", 1.0, 8.0, 2, "blend"), "f_idle": ("f_idle_neutral_01", 1.0, 8.0, 2, "blend"),
    "m_look": ("m_idle_look_around_01", 1.0, 9.0, 2, "blend"), "f_look": ("f_idle_look_around_01", 1.0, 9.0, 2, "blend"),
    "m_wait": ("m_idle_waiting_01", 1.0, 9.0, 2, "blend"), "f_wait": ("f_idle_waiting_01", 1.0, 9.0, 2, "blend"),
    "m_sit": ("m_sit_table_idle_neutral_01", 2.0, 10.0, 2, "blend"), "f_sit": ("f_sit_table_idle_neutral_01", 2.0, 10.0, 2, "blend"),
    "m_phone": ("m_cell_phone_textmessage", 1.0, 9.0, 2, "blend"), "f_phone": ("f_cell_phone_textmessage", 1.0, 9.0, 2, "blend"),
}
BODY = ["Pelvis", "Spine", "Spine1", "Spine2", "Neck", "Head"]
for s in "LR":
    BODY += ["%s Clavicle" % s, "%s UpperArm" % s, "%s Forearm" % s, "%s Hand" % s, "%s Thigh" % s, "%s Calf" % s, "%s Foot" % s, "%s Toe0" % s]
    BODY += ["%s Finger%s" % (s, f) for f in ("0", "01", "02", "1", "11", "12", "2", "21", "22", "3", "31", "32", "4", "41", "42")]
TRACK_BONES = ["Bip01"] + ["Bip01 " + b for b in BODY]


def short(name):
    return "Root" if name == "Bip01" else name.replace("Bip01 ", "").replace(" ", "_")


def to_glb(fbx, out):
    if not os.path.exists(out):
        subprocess.run([FBX2GLTF, "--binary", "--input", fbx, "--output", out], check=True, stdout=subprocess.DEVNULL)
    return Glb(out)


def pack(path, meta, parts):
    blob = b""
    for key, arr in parts:
        meta["o"][key] = [len(blob), arr.size]
        blob += arr.tobytes()
    js = json.dumps(meta, separators=(",", ":")).encode()
    with open(path, "wb") as f:
        f.write(struct.pack("<I", len(js)) + js + blob)
    return os.path.getsize(path)


def webp(src, dst, size, quality, alpha=False):
    im = Image.open(src)
    im = im.convert("RGBA" if alpha else "RGB").resize((size, size), Image.LANCZOS)
    im.save(dst, "WEBP", quality=quality, method=6)
    return os.path.getsize(dst)


def avatar(aid, name):
    src = os.path.join(RB, "src", name)
    g = to_glb(os.path.join(src, name + ".fbx"), os.path.join(RB, "conv", name + ".glb"))
    j = g.j
    for n in g.nodes:  # bola modelida skelet «Bip02» deb nomlangan — nomlar bir xil bo'lsin
        n["name"] = n.get("name", "").replace("Bip02", "Bip01")
    skin = j["skins"][0]
    joints = skin["joints"]
    mesh_node = [i for i, n in enumerate(g.nodes) if "mesh" in n][0]
    M = mat(*g.trs(mesh_node))  # model Z yuqoriga chizilgan — sahna o'qlariga o'tkazamiz
    pos, nrm, uv, ji, jw, idx, groups = [], [], [], [], [], [], []
    base = 0
    order = {"body": 0, "head": 1, "opacity": 2, "equipment": 3}
    prims = sorted(j["meshes"][g.nodes[mesh_node]["mesh"]]["primitives"], key=lambda p: order[j["materials"][p["material"]]["name"].rsplit("_", 1)[1]])
    for p in prims:
        kind = order[j["materials"][p["material"]]["name"].rsplit("_", 1)[1]]
        a = p["attributes"]
        P = g.acc(a["POSITION"]).astype(float)
        I = g.acc(p["indices"]).astype(np.int64).reshape(-1)
        pos.append(P @ M[:3, :3].T + M[:3, 3])
        nrm.append(g.acc(a["NORMAL"]).astype(float) @ M[:3, :3].T)
        uv.append(g.acc(a["TEXCOORD_0"]).astype(float))
        ji.append(g.acc(a["JOINTS_0"]).astype(np.int64))
        jw.append(g.acc(a["WEIGHTS_0"]).astype(float))
        groups.append([sum(len(x) for x in idx), len(I), kind])
        idx.append(I + base)
        base += len(P)
    pos, nrm, uv, ji, jw, idx = [np.concatenate(x) for x in (pos, nrm, uv, ji, jw, idx)]
    assert base < 65536 and ji.max() < 256 and uv.min() > -0.02 and uv.max() < 1.02, (base, ji.max(), uv.min(), uv.max())
    uv = np.clip(uv, 0, 1)
    # vaznlar: yig'indisi aynan 255 (shader qayta me'yorlamaydi)
    jw = jw / jw.sum(1, keepdims=True)
    w8 = np.floor(jw * 255 + 0.5).astype(np.int64)
    big = w8.argmax(1)
    w8[np.arange(len(w8)), big] += 255 - w8.sum(1)
    assert w8.min() >= 0 and (w8.sum(1) == 255).all()
    n8 = np.clip(np.round(nrm / np.linalg.norm(nrm, axis=1, keepdims=True) * 127), -127, 127)
    # suyaklar: teri bo'g'imlari + ularning bo'g'im bo'lmagan ota-onasi (Bip01)
    nodes = list(joints)
    for jn in joints:
        p = g.parent.get(jn)
        if p is not None and p not in nodes and g.nodes[p]["name"] != "RootNode":
            nodes.append(p)
    bones = []
    for n in nodes:
        t, q, s = g.trs(n)
        assert abs(s - 1).max() < 1e-3, (name, g.nodes[n]["name"], s)
        p = g.parent.get(n)
        bones.append([short(g.nodes[n]["name"]), nodes.index(p) if p in nodes else -1] + [round(float(x), 5) for x in t] + [round(float(x), 6) for x in q])
    world = {}

    def W(i):
        if i not in world:
            m = mat(*g.trs(i)); p = g.parent.get(i)
            world[i] = (W(p) @ m) if p is not None else m
        return world[i]
    ibm = g.acc(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    err = max(np.abs(W(jn) @ ibm[k] @ np.linalg.inv(M) - np.eye(4)).max() for k, jn in enumerate(joints))
    assert err < 1e-3, (name, err)  # tinch holat = bog'lash holati: teskari matritsalar faylga yozilmaydi
    nm = {g.nodes[i]["name"]: i for i in range(len(g.nodes))}
    leg = float(np.linalg.norm(g.trs(nm["Bip01 L Calf"])[0]) + np.linalg.norm(g.trs(nm["Bip01 L Foot"])[0]))
    meta = {"v": int(base), "nj": len(joints), "bones": bones, "groups": groups, "leg": round(leg, 4),
            "hip": round(float(W(nm["Bip01"])[1, 3]), 4), "top": round(float(pos[:, 1].max()), 3), "o": {}}
    os.makedirs(OUT, exist_ok=True)
    size = pack(os.path.join(OUT, aid + ".bin"), meta, [
        ("pos", pos.astype("<f4")), ("uv", np.round(uv * 65535).astype("<u2")), ("idx", idx.astype("<u2")),
        ("nrm", n8.astype("i1")), ("ji", ji.astype("u1")), ("jw", w8.astype("u1"))])
    pre = open(os.path.join(src, "prefix.txt")).read().strip()
    tex = webp(os.path.join(src, pre + "_body_color.tga"), os.path.join(OUT, aid + "_b.webp"), 1024, 80)
    tex += webp(os.path.join(src, pre + "_head_color.tga"), os.path.join(OUT, aid + "_h.webp"), 1024, 80)
    if any(gr[2] == 2 for gr in groups):  # ba'zi modellarda soch kartalari yo'q (soch bosh teksturasida)
        tex += webp(os.path.join(src, pre + "_opacity_color.tga"), os.path.join(OUT, aid + "_o.webp"), 512, 82, alpha=True)
    if any(gr[2] == 3 for gr in groups):  # qo'riqchining kamar jihozlari
        tex += webp(os.path.join(src, pre + "_equipment_color.tga"), os.path.join(OUT, aid + "_e.webp"), 512, 80)
    if os.environ.get("NORMALS"):
        tex += webp(os.path.join(src, pre + "_body_normal.tga"), os.path.join(OUT, aid + "_n.webp"), 1024, 88)
    print("%s %-18s verts %5d tris %5d bones %d hip %.3f top %.3f leg %.3f  bin %d KB  tex %d KB" % (
        aid, name, base, len(idx) // 3, len(bones), meta["hip"], meta["top"], leg, size // 1024, tex // 1024), flush=True)


def clip(out, spec):
    srcname, start, length, step, mode = spec
    g = to_glb(os.path.join(RB, "anim", srcname + ".fbx"), os.path.join(RB, "conv", "a_" + srcname + ".glb"))
    an = g.j["animations"][0]
    nm = {g.nodes[i]["name"]: i for i in range(len(g.nodes))}
    rot, root, times = {}, None, None
    for ch in an["channels"]:
        s = an["samplers"][ch["sampler"]]
        n = g.nodes[ch["target"]["node"]]["name"]
        if ch["target"]["path"] == "rotation" and n in TRACK_BONES:
            rot[n] = g.acc(s["output"]).astype(float)
            times = g.acc(s["input"]) if times is None else times
        if ch["target"]["path"] == "translation" and n == "Bip01":
            root = g.acc(s["output"]).astype(float)
    nf = len(times)
    assert abs((times[-1] - times[0]) * 24 - (nf - 1)) < 0.01, (srcname, times[-1], nf)  # manba 24 kadr/s
    Q = np.zeros((nf, len(TRACK_BONES), 4))
    for b, n in enumerate(TRACK_BONES):
        Q[:, b] = rot[n] if n in rot else g.trs(nm[n])[1]
    if root is None:
        root = np.tile(g.trs(nm["Bip01"])[0], (nf, 1))
    for f in range(1, nf):  # ishora uzluksiz bo'lsin (aralashtirish uchun)
        flip = (Q[f] * Q[f - 1]).sum(1) < 0
        Q[f, flip] *= -1
    speed = 0.0
    if mode == "walk":
        drift = root[-1] - root[0]
        dur = (nf - 1) / 24.0
        speed = float(np.hypot(drift[0], drift[2]) / dur)
        k = np.linspace(0, 1, nf)[:, None]
        root = root - k * np.array([drift[0], 0, drift[2]])
        root[:, [0, 2]] -= root[:, [0, 2]].mean(0)
        loop_err = float(np.abs(np.abs((Q[0] * Q[-1]).sum(1)) - 1).max())
        sel = np.arange(0, nf - 1, step)  # oxirgi kadr = birinchisi: aylanma kalitni brauzer o'zi qo'shadi
    else:
        a = int(round(start * 24)); n = int(round(length * 24))
        n = min(n, nf - a - 1)
        k = 14  # oxirgi ~0,6 s boshlanishdan oldingi kadrlarga aralashadi — aylanma uzluksiz
        assert a >= k, srcname
        Qw = Q[a:a + n].copy(); Rw = root[a:a + n].copy()
        for i in range(k):
            w = (i + 1) / float(k + 1)
            src_f = a - k + i
            q2 = Q[src_f].copy()
            flip = (q2 * Qw[n - k + i]).sum(1) < 0
            q2[flip] *= -1
            Qw[n - k + i] = (1 - w) * Qw[n - k + i] + w * q2
            Rw[n - k + i] = (1 - w) * Rw[n - k + i] + w * root[src_f]
        Q, root = Qw, Rw
        root[:, [0, 2]] -= root[:, [0, 2]].mean(0)
        loop_err = 0.0
        sel = np.arange(0, n, step)
    Q = Q[sel]; root = root[sel]
    Q /= np.linalg.norm(Q, axis=2, keepdims=True)
    leg = float(np.linalg.norm(g.trs(nm["Bip01 L Calf"])[0]) + np.linalg.norm(g.trs(nm["Bip01 L Foot"])[0]))
    info = {"n": int(len(sel)), "fps": 24.0 / step, "leg": round(leg, 4), "speed": round(speed, 3), "loop": 1 if mode != "walk" else 0}
    print("%-9s %-30s frames %4d -> %3d  %.2fs  speed %.2f  hipY %.3f..%.3f loopErr %.4f" % (
        out, srcname, nf, len(sel), len(sel) * step / 24.0, speed, root[:, 1].min(), root[:, 1].max(), loop_err), flush=True)
    return info, np.round(Q * 32767).astype("<i2"), root.astype("<f4")


def anims(only):
    meta = {"bones": [short(b) for b in TRACK_BONES], "clips": {}, "o": {}}
    parts = []
    for out, spec in CLIPS.items():
        if only and out not in only:
            continue
        info, q, p = clip(out, spec)
        meta["clips"][out] = info
        parts += [(out + ".q", q), (out + ".p", p)]
    os.makedirs(OUT, exist_ok=True)
    print("anims.bin %d KB" % (pack(os.path.join(OUT, "anims.bin"), meta, parts) // 1024))


if __name__ == "__main__":
    what = sys.argv[1]
    only = sys.argv[2:]
    if what in ("avatars", "all"):
        for aid, name in AVATARS.items():
            if not only or aid in only:
                avatar(aid, name)
    if what in ("anims", "all"):
        anims([o for o in only if o in CLIPS])
