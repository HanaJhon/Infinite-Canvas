# -*- coding: utf-8 -*-
"""GIF 帧数 / 每帧时长的重编码规则（2026-12-09 老板要求「第 2 步」）。

上游实测固定 9 帧 × 200ms（960×960），没有帧数/时长参数，只能在本地用 Pillow 重排：
  - 帧数只能往下取（2..9，超过 9 夹到 9）；
  - 时长 20..2000ms，超出夹回区间；
  - 非 GIF / 单帧 GIF / 文件不存在 → 原样返回，绝不让节奏参数把一张好图搞挂。
guarded by: main.py 的 gif_retime_needed / retime_gif_file。
"""
import io
import os
import sys
import tempfile
import unittest
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402


def load_functions():
    """只取 main.py 里那两段纯逻辑，不拉起整个 FastAPI 应用。"""
    src = io.open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
    start = src.index("# GIF 节奏重排")
    end = src.index("def grsai_gpt_aspect_ratio", start)
    block = src[start:end]
    mapping = {}

    def output_file_from_url(url):
        return mapping.get(str(url).split("?", 1)[0])

    ns = {
        "os": os,
        "urllib": urllib,
        "Image": Image,
        "output_file_from_url": output_file_from_url,
    }
    exec(compile(block, "main.py:gif", "exec"), ns)
    return ns, mapping


def make_gif(path, frames, duration=200, size=(60, 40)):
    seq = [Image.new("RGB", size, (i * 20 % 255, 40, 90)) for i in range(frames)]
    seq[0].save(path, save_all=True, append_images=seq[1:], duration=duration, loop=0)


class GifRetimeTest(unittest.TestCase):
    def setUp(self):
        self.ns, self.mapping = load_functions()
        self.dir = tempfile.mkdtemp(prefix="ic_gif_")

    def test_frames_and_delay_applied(self):
        src = os.path.join(self.dir, "src.gif")
        make_gif(src, 9)
        self.mapping["/out/src.gif"] = src
        url = self.ns["retime_gif_file"]("/out/src.gif", 4, 400)
        self.assertTrue(url.endswith("_f4d400.gif"), url)
        out = os.path.join(self.dir, os.path.basename(url))
        im = Image.open(out)
        self.assertEqual(im.n_frames, 4)
        durations = []
        for i in range(im.n_frames):
            im.seek(i)
            durations.append(im.info.get("duration"))
        self.assertEqual(set(durations), {400})

    def test_clamped_to_upstream_limits(self):
        src = os.path.join(self.dir, "src2.gif")
        make_gif(src, 9)
        self.mapping["/out/src2.gif"] = src
        url = self.ns["retime_gif_file"]("/out/src2.gif", 20, 5)
        self.assertTrue(url.endswith("_f9d20.gif"), url)

    def test_unchanged_when_no_params(self):
        src = os.path.join(self.dir, "src3.gif")
        make_gif(src, 9)
        self.mapping["/out/src3.gif"] = src
        self.assertEqual(self.ns["retime_gif_file"]("/out/src3.gif", 0, 0), "/out/src3.gif")
        self.assertFalse(self.ns["gif_retime_needed"](0, 0))
        self.assertTrue(self.ns["gif_retime_needed"](3, 0))
        self.assertTrue(self.ns["gif_retime_needed"](0, 150))

    def test_non_gif_and_static_gif_untouched(self):
        png = os.path.join(self.dir, "pic.png")
        Image.new("RGB", (10, 10)).save(png)
        self.mapping["/out/pic.png"] = png
        self.assertEqual(self.ns["retime_gif_file"]("/out/pic.png", 4, 300), "/out/pic.png")
        static = os.path.join(self.dir, "one.gif")
        Image.new("RGB", (10, 10)).save(static, format="GIF")
        self.mapping["/out/one.gif"] = static
        self.assertEqual(self.ns["retime_gif_file"]("/out/one.gif", 4, 300), "/out/one.gif")
        self.assertEqual(self.ns["retime_gif_file"]("/out/missing.gif", 4, 300), "/out/missing.gif")


if __name__ == "__main__":
    unittest.main(verbosity=2)
