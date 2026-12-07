"""Run the v9 engine (engine_v8 with the canvas fix, see cm_render.py epoch_at and render_frame): python render_v2.py <storyboard.json> <audio.wav> <out.mp4> <W> <H> <ss> <procs>"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    import cm_render  # the patched copy in this folder

    sb_path, audio, out = sys.argv[1], sys.argv[2], sys.argv[3]
    W, H, ss, procs = int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]), int(sys.argv[7])
    sb = json.load(open(sb_path, encoding="utf-8"))
    base = os.path.dirname(os.path.abspath(sb_path))
    cm_render.render_video(sb, base, audio, out, size=(W, H), fps=30, ss=ss, procs=procs,
                           log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    main()
