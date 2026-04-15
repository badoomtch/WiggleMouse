"""Generate an .ico file for the mouse wiggler app."""
from PIL import Image, ImageDraw

def make_icon():
    sizes = [16, 32, 48, 64, 128, 256]
    images = []
    for sz in sizes:
        img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        pad = max(1, sz // 10)
        # Outer circle - Catppuccin blue
        d.ellipse([pad, pad, sz - pad, sz - pad], fill="#89b4fa", outline="#1e1e2e", width=max(1, sz // 20))
        # Inner mouse cursor
        cx, cy = sz // 2, sz // 2
        s = sz / 64  # scale factor
        pts = [
            (cx - 8*s, cy - 12*s), (cx - 8*s, cy + 6*s),
            (cx - 3*s, cy + 2*s), (cx + 1*s, cy + 10*s),
            (cx + 5*s, cy + 8*s), (cx + 1*s, cy + 0*s),
            (cx + 7*s, cy - 2*s), (cx - 8*s, cy - 12*s),
        ]
        d.polygon(pts, fill="white", outline="#1e1e2e", width=max(1, int(s)))
        images.append(img)

    images[0].save("icon.ico", format="ICO", sizes=[(s, s) for s in sizes],
                    append_images=images[1:])
    print("icon.ico created")

if __name__ == "__main__":
    make_icon()
