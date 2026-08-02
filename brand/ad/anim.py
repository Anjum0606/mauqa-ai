"""Renders the Mauqa.ai logo animation frame by frame.

Timeline (seconds):
  0.00 - 0.55  the arch draws itself
  0.35 - 0.75  the threshold draws left to right
  0.60 - 1.30  the door swings open
  1.10 - 1.85  the sun rises from behind the threshold
  1.70 - 2.15  the rays and the three nodes appear
  2.15 - 2.35  the wordmark fades in (wordmark version only)
  then hold
"""

import math
import os
import cairosvg

FPS = 25
DURATION = 3.0
FRAMES = int(FPS * DURATION)


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def phase(t, start, end):
    """Progress through one segment of the timeline, 0 to 1."""
    if end <= start:
        return 1.0
    return clamp((t - start) / (end - start))


def ease_out(x):          # cubic
    return 1 - (1 - x) ** 3


def ease_out_back(x):     # slight overshoot, for the nodes popping in
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def frame_svg(t: float, wordmark: bool) -> str:
    arch = ease_out(phase(t, 0.00, 0.55))
    sill = ease_out(phase(t, 0.35, 0.75))
    door = ease_out(phase(t, 0.60, 1.30))
    sun = ease_out(phase(t, 1.10, 1.85))
    spark = phase(t, 1.70, 2.15)
    word = phase(t, 2.15, 2.45)

    arch_len = 190.0                      # a little longer than the real path
    arch_offset = arch_len * (1 - arch)
    sill_len = 68.0
    sill_offset = sill_len * (1 - sill)

    door_scale = 3.6 - 2.6 * door         # 3.6 = closed across the opening, 1 = open
    sun_shift = 26 * (1 - sun)            # starts below the threshold, rises into view

    spark_opacity = clamp(spark * 1.4)
    spark_scale = 0.55 + 0.45 * ease_out_back(spark) if spark > 0 else 0.55

    view_h = 108 if wordmark else 85
    view = f"18 21 84 {view_h}"

    wordmark_svg = ""
    if wordmark:
        wordmark_svg = f'''
  <text x="60" y="127" text-anchor="middle" font-family="Poppins" font-size="17"
        font-weight="700" fill="#0D9488" letter-spacing="-0.4"
        opacity="{word:.3f}">Mauqa<tspan fill="#F59E0B" font-weight="400">.ai</tspan></text>'''

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}" width="84" height="{view_h}">
  <defs>
    <linearGradient id="s" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#FBBF24"/><stop offset="1" stop-color="#F59E0B"/>
    </linearGradient>
    <clipPath id="sill"><rect x="26" y="21" width="68" height="72"/></clipPath>
  </defs>

  <!-- arch -->
  <path d="M26 98V58a34 34 0 0 1 68 0v40" fill="none" stroke="#0D9488" stroke-width="10"
        stroke-linecap="round" stroke-dasharray="{arch_len}" stroke-dashoffset="{arch_offset:.2f}"/>

  <!-- threshold -->
  <path d="M26 98H94" stroke="#0D9488" stroke-width="10" stroke-linecap="round"
        stroke-dasharray="{sill_len}" stroke-dashoffset="{sill_offset:.2f}"/>

  <!-- sun, clipped so it appears to rise from behind the threshold -->
  <g clip-path="url(#sill)">
    <g transform="translate(0 {sun_shift:.2f})">
      <path d="M54 93a16 16 0 0 1 32 0Z" fill="url(#s)"/>
    </g>
  </g>

  <!-- rays and nodes -->
  <g opacity="{spark_opacity:.3f}" transform="translate(70 93) scale({spark_scale:.3f}) translate(-70 -93)">
    <g stroke="#F59E0B" stroke-width="4.6" stroke-linecap="round" fill="none">
      <path d="M70 74V70.5"/><path d="M81.2 77.6 83.2 74.8"/><path d="M58.8 77.6 56.8 74.8"/>
    </g>
    <path d="M55 72.4 70 67.5l15 4.9" fill="none" stroke="#F59E0B" stroke-width="1.5" opacity=".45"/>
    <g fill="#F59E0B">
      <circle cx="70" cy="67.5" r="3"/><circle cx="85" cy="72.4" r="3"/><circle cx="55" cy="72.4" r="3"/>
    </g>
  </g>

  <!-- door leaf: hinged at x=37, scaled horizontally so it reads as swinging open -->
  <g transform="translate(37 0)">
    <g transform="scale({door_scale:.3f} 1)">
      <g transform="translate(-37 0)">
        <path d="M37 93V44L50 36V93Z" fill="#0D9488"/>
        <circle cx="46.6" cy="68" r="2.9" fill="#F59E0B"/>
      </g>
    </g>
  </g>
{wordmark_svg}
</svg>'''


def render(outdir: str, wordmark: bool, width: int):
    os.makedirs(outdir, exist_ok=True)
    for i in range(FRAMES):
        t = i / FPS
        cairosvg.svg2png(
            bytestring=frame_svg(t, wordmark).encode("utf-8"),
            write_to=f"{outdir}/f{i:03d}.png",
            output_width=width,
            background_color="white",
        )
    return FRAMES


if __name__ == "__main__":
    n1 = render("frames_mark", wordmark=False, width=512)
    n2 = render("frames_word", wordmark=True, width=512)
    print("rendered", n1, "mark frames and", n2, "wordmark frames")
