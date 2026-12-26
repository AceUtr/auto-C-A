# -*- coding: utf-8 -*-
"""生成扩展图标：16 / 48 / 128 三个尺寸的 PNG（渐变圆角方块 + 白色取景框 + 中心圆点）。"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "extension" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

C1 = (99, 102, 241)   # #6366f1
C2 = (139, 92, 246)   # #8b5cf6


def lerp(a, b, t):
    return int(round(a + (b - a) * t))


def render(size: int, ss: int = 8) -> Image.Image:
    """超采样渲染后再缩小，得到平滑边缘。"""
    S = size * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    px = img.load()

    margin = 0.03 * S
    radius = 0.24 * S
    x0, y0, x1, y1 = margin, margin, S - margin, S - margin

    for y in range(S):
        for x in range(S):
            # 圆角矩形距离场
            cx = min(max(x + 0.5, x0 + radius), x1 - radius)
            cy = min(max(y + 0.5, y0 + radius), y1 - radius)
            dx = x + 0.5 - cx
            dy = y + 0.5 - cy
            inside = (dx * dx + dy * dy) <= radius * radius and x0 <= x + 0.5 <= x1 and y0 <= y + 0.5 <= y1
            if not inside:
                continue
            t = (x + y) / (2.0 * S)
            r = lerp(C1[0], C2[0], t)
            g = lerp(C1[1], C2[1], t)
            b = lerp(C1[2], C2[2], t)
            px[x, y] = (r, g, b, 255)

    draw = ImageDraw.Draw(img)

    # 白色取景框四角
    inset = 0.30 * S
    arm = 0.19 * S
    thick = 0.072 * S
    white = (255, 255, 255, 255)

    def bar(ax, ay, bx, by):
        draw.rectangle([ax, ay, bx, by], fill=white)

    # 左上
    bar(inset, inset, inset + arm, inset + thick)
    bar(inset, inset, inset + thick, inset + arm)
    # 右上
    bar(S - inset - arm, inset, S - inset, inset + thick)
    bar(S - inset - thick, inset, S - inset, inset + arm)
    # 左下
    bar(inset, S - inset - thick, inset + arm, S - inset)
    bar(inset, S - inset - arm, inset + thick, S - inset)
    # 右下
    bar(S - inset - arm, S - inset - thick, S - inset, S - inset)
    bar(S - inset - thick, S - inset - arm, S - inset, S - inset)

    # 中心圆点
    dot_r = 0.062 * S
    c = S / 2
    draw.ellipse([c - dot_r, c - dot_r, c + dot_r, c + dot_r], fill=white)

    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    for s in (16, 48, 128):
        icon = render(s)
        path = OUT / f"icon{s}.png"
        icon.save(path, "PNG")
        print("wrote", path)
