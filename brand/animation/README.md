# Logo animation

One second of story: the arch draws itself, the door swings open, the sun rises
through the opening, and the three nodes appear last. Three seconds end to end,
then it holds. It does not loop by default — a logo that loops forever is a
distraction, not an identity.

## Which file to use where

| File | Use it for |
|---|---|
| `mauqa-logo-anim.svg` | **Website.** Self-contained, no JavaScript, scales to any size, a few KB. Inline it or use it in an `<img>`. |
| `mauqa-logo-anim.mp4` | **Instagram, TikTok, LinkedIn, the deck.** 1080×1080, white background, 3s. |
| `mauqa-logo-anim.gif` | **WhatsApp, email signatures, Slack.** 512px. |
| `mauqa-logo-anim-320.gif` | WhatsApp on slow connections. 235 KB. |
| `mauqa-logo-wordmark.gif` | Same animation with "Mauqa.ai" fading in at the end. |
| `render-frames.py` | Regenerates every frame. Change the timeline at the top and re-run. |

## Accessibility

The SVG honours `prefers-reduced-motion`: if a visitor has asked their system
to reduce animation, they get the finished mark with no movement. Keep that
block if you edit the file — some people get motion sickness, and it costs
nothing to respect.

## Putting it in the app

The splash animation is **not** part of the MVP. Reasons:

- Playing it needs `lottie-react-native`, which adds to an APK budgeted at 30 MB
- A splash animation delays first paint, and your users are on 2G
- No user has ever downloaded a jobs app because the logo moved

Ship the static splash. Once the app is live and the pilot is running, if you
still want it: export this animation to Lottie JSON (Figma with the LottieFiles
plugin, or After Effects with Bodymovin), add `lottie-react-native`, and cap it
at one second.

## Regenerating

```bash
pip install cairosvg pillow
python render-frames.py          # writes frames_mark/ and frames_word/
```

Then rebuild the GIF or MP4 from the frames with Pillow or ffmpeg. The timeline
lives in the docstring at the top of the script — change the numbers there and
everything downstream follows.
