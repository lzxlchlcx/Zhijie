"""Check encoded frames, timeline and actual source files, produce an on-disk proof sheet."""

import hashlib
import json
from fractions import Fraction

import av
import movie
import numpy as np
from extract import build
from PIL import Image

root = movie.ROOT
assert build() == movie.D
movie.check_data()
v = movie.OUT
raw = v.read_bytes()
assert raw.index(b"moov") < raw.index(b"mdat")
points = [5.9, 13.9, 21.9, 29.55, 35.5, 47.8, 53.9, 59.6, 63.8, 67.6, 71.8, 74.5]
samples = [round(t * 60) for t in points]
canvas = Image.new("RGB", (1492, 6 * 421 + 10), "#CDDCF0")
metrics = []
with av.open(str(v)) as c:
    s = c.streams.video[0]
    s.thread_type = "AUTO"
    assert len(c.streams) == 1 and (
        s.width,
        s.height,
        s.codec_context.name,
        s.pix_fmt,
        s.duration * s.time_base,
        s.average_rate,
    ) == (1920, 1080, "h264", "yuv420p", 75, 60)
    for n, f in enumerate(c.decode(video=0)):
        assert f.pts * f.time_base == Fraction(n, 60)
        if n not in samples:
            continue
        arr = f.to_ndarray(format="rgb24")
        expected = movie.frame(n / 60)[:, :, [2, 1, 0]]
        err = float(np.abs(arr.astype("int16") - expected).mean())
        assert err < 3
        im = Image.fromarray(arr).resize((732, 412), Image.Resampling.LANCZOS)
        j = samples.index(n)
        canvas.paste(im, (10 + j % 2 * 741, 10 + j // 2 * 421))
        metrics.append(round(err, 3))
    assert n == 4499 and len(metrics) == 12
canvas.save(root / "预览/视频分镜.jpg", quality=94, subsampling=0)
info = {
    "filename": v.name,
    "sha256": hashlib.sha256(raw).hexdigest(),
    "decoded_frames": n + 1,
    "fps": 60,
    "codec": "H.264 yuv420p",
    "seconds": 75,
    "audio": False,
    "keyframe_comparisons": 12,
    "mean_abs_rgb_error": metrics,
    "source_files_checked": len(movie.D["sources"]),
}
(root / "核查/视频验证.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n")
print(info)
