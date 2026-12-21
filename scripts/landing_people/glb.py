# GLB o'qish yordamchilari (numpy)
import json, struct
import numpy as np
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
class Glb:
    def __init__(self, path):
        b = open(path, "rb").read()
        assert b[:4] == b"glTF", path
        jl = struct.unpack("<I", b[12:16])[0]
        self.j = json.loads(b[20:20 + jl])
        bo = 20 + jl
        bl = struct.unpack("<I", b[bo:bo + 4])[0]
        self.bin = b[bo + 8:bo + 8 + bl]
        self.nodes = self.j["nodes"]
        self.parent = {}
        for i, n in enumerate(self.nodes):
            for c in n.get("children", []): self.parent[c] = i
    def acc(self, idx):
        a = self.j["accessors"][idx]; bv = self.j["bufferViews"][a["bufferView"]]
        dt = np.dtype(CT[a["componentType"]]); nc = NC[a["type"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = bv.get("byteStride", 0)
        if stride and stride != dt.itemsize * nc:
            raw = np.frombuffer(self.bin, np.uint8, stride * a["count"], off).reshape(a["count"], stride)[:, :dt.itemsize * nc]
            arr = np.frombuffer(raw.tobytes(), dt)
        else:
            arr = np.frombuffer(self.bin, dt, a["count"] * nc, off)
        return arr.reshape(a["count"], nc) if nc > 1 else arr
    def trs(self, i):
        n = self.nodes[i]
        return (np.array(n.get("translation", [0, 0, 0]), float), np.array(n.get("rotation", [0, 0, 0, 1]), float), np.array(n.get("scale", [1, 1, 1]), float))
def qmat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
def mat(t, q, s):
    m = np.eye(4); m[:3, :3] = qmat(q) * s; m[:3, 3] = t; return m
