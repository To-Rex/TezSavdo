# Rocketbox (MIT) odamlari va harakatlarini ish papkasiga yuklaydi (PEOPLE_SRC, standart ./rb): python fetch.py
import os, re, subprocess, sys
RB = os.environ.get("PEOPLE_SRC", os.path.join(os.getcwd(), "rb"))
os.makedirs(RB, exist_ok=True)
os.chdir(RB)
B = "https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/"
AVATARS = {
    "Adults": ["Male_Adult_02", "Male_Adult_06", "Male_Adult_07", "Male_Adult_08", "Male_Adult_11", "Male_Adult_14", "Male_Adult_15", "Male_Adult_20",
               "Female_Adult_01", "Female_Adult_05", "Female_Adult_06", "Female_Adult_07", "Female_Adult_09", "Female_Adult_14", "Female_Adult_15"],
    "Professions": ["Security_Male_01"],
    "Children": ["Male_Child_01"],
}
ANIMS = {
    "all_animations_max_motextr_xy": ["m_walk_neutral", "f_walk_neutral", "m_walk_slow_01", "f_walk_slow_01"],
    "all_animations_max_motextr_static": [
        "m_idle_neutral_01", "f_idle_neutral_01", "m_idle_look_around_01", "f_idle_look_around_01", "m_idle_waiting_01", "f_idle_waiting_01",
        "m_sit_table_idle_neutral_01", "f_sit_table_idle_neutral_01", "m_cell_phone_textmessage", "f_cell_phone_textmessage"],
}
def get(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 1000: return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    subprocess.run(["curl", "-s", "-f", "-m", "300", "-o", dst, url.replace(" ", "%20")], check=False)
    print(("ok  " if os.path.exists(dst) else "FAIL"), dst, os.path.getsize(dst) if os.path.exists(dst) else 0, flush=True)
jobs = []
for folder, names in AVATARS.items():
    for n in names:
        fbx = "src/%s/%s.fbx" % (n, n)
        get(B + "Avatars/%s/%s/Export/%s.fbx" % (folder, n, n), fbx)
        raw = open(fbx, "rb").read()
        m = re.search(rb"([A-Za-z0-9_]+)_body_color\.tga", raw)
        pre = m.group(1).decode()
        open("src/%s/prefix.txt" % n, "w").write(pre)
        for t in ("body_color", "head_color", "opacity_color", "equipment_color"):  # oxirgi ikkitasi hamma modelda emas
            jobs.append((B + "Avatars/%s/%s/Textures/%s_%s.tga" % (folder, n, pre, t), "src/%s/%s_%s.tga" % (n, pre, t)))
for folder, names in ANIMS.items():
    for n in names:
        jobs.append((B + "Animations/%s/%s.max.fbx" % (folder, n), "anim/%s.fbx" % n))
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(8) as ex: list(ex.map(lambda j: get(*j), jobs))
