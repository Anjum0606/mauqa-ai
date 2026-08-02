# Door v2 — what changed and what to use

See `door-v2-before-after.png` and `door-v2-options.png`.

## What was wrong

In v1 the door leaf sat 2 units away from the frame in a 120-unit drawing.
At app-icon size that gap is a third of a pixel, so the leaf merged into the
frame and read as a thick line rather than a door. The idea was right; the
spacing was not.

## What changed

- The panel is pulled **6 units off the frame**, which survives down to 24 px
  (tested: the frame, the leaf and the sun stay as separate shapes)
- The top edge is **angled**, so the panel reads as swung back rather than flat
  against the wall
- A small **amber handle** was added. A handle is what makes a rectangle read
  as a door — it is the cheapest legibility win available.

## The three options

| File | Use it for |
|---|---|
| `mark-a-flat.svg` | **Everything by default** — app icon, header, deck, print |
| `mark-b-depth.svg` | Splash screen, website hero, merch, roll-up banners |
| `mark-c-mono.svg` | One-colour situations: rubber stamp, embroidery, fax, engraving |

Ready-made PNGs from option A are in `assets-v2/`.

## About 3D

Option B is as far into depth as this mark should go — gradients and a soft
glow, still one flat silhouette underneath.

Full 3D was considered and rejected, for four reasons:

1. **It dies at small sizes.** Bevels, reflections and shadows turn to mud
   below about 64 px, and the app icon has to work at 24.
2. **Both stores prefer flat.** Google's adaptive icons mask your artwork into
   a circle, squircle or rounded square at runtime; a 3D icon with baked-in
   lighting looks broken when the system re-crops it.
3. **It cannot go one colour.** Stamps, embroidery on a rider's shirt, a
   newspaper ad — all need the mono version, and a 3D mark has no mono version.
4. **It reads as dated.** Glossy 3D logos say 2010. Every platform your users
   already trust — JazzCash, Easypaisa, WhatsApp — is flat.

There is no "4D" in logo design. Anyone offering it is selling a 3D render with
an animation on top. If you want motion, the right move is a **short animated
version for the splash screen**: the door opens and the sun rises, about one
second. That is worth doing later, from the flat mark, once the app is live.

## To apply option A in the app

In Claude Code:

> Replace the files in assets/ with the ones in brand/assets-v2/, keeping the
> same filenames. Then show me how to rebuild so I can see the new icon.

Remember Expo Go always shows the Expo logo — you need `npx expo prebuild`
then `npx expo run:android` to see your real icon.
