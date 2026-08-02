# BRAND.md — Mauqa.ai in the app

Read this before touching anything visual. The design rules here are not
preferences; they come from who uses the app.

## Colours

Every colour lives in `src/theme.ts`. Never write a hex code anywhere else.

| Token | Hex | Used for |
|---|---|---|
| `teal` | `#0D9488` | Header, primary buttons, user chat bubbles, links |
| `tealDeep` | `#0F5F5A` | Body text, dark surfaces, splash background |
| `tealDark` | `#0A3F3B` | Gradient end only |
| `amber` | `#F59E0B` | The mic button, money, one accent per screen — no more |
| `amberLight` | `#FBBF24` | Amber on dark backgrounds |
| `card` | `#F1F8F7` | AI chat bubbles, tinted cards |
| `line` | `#DDECEA` | Borders, dividers |
| `muted` | `#5C8783` | Secondary text, captions |

Amber is the "something is happening here" colour: the mic, the salary, the
call to action. If two things on a screen are amber, one of them is wrong.

## Assets

| File | Where it goes | Notes |
|---|---|---|
| `assets/icon.png` | Play Store and home screen | 1024×1024, white tile |
| `assets/adaptive-icon.png` | Android adaptive foreground | Mark only, transparent, sits inside the safe zone so Android can mask it into any shape |
| `assets/splash-icon.png` | Splash screen | Logo with wordmark, transparent |
| `assets/splash-icon-white.png` | Splash on a teal background | Use this one if you switch to the dark splash |
| `assets/favicon.png` | Web build | |
| `assets/mark.png` | In-app header, small places | 192px, transparent |

## The logo

What each element means — the doorway, the open leaf, the rising sun, the three
nodes — is written up in `docs/LOGO-RATIONALE.md`, with an annotated diagram at
`brand/logo-anatomy.png`. Read it before altering the mark.

- Never stretch it. Scale both dimensions together.
- Never recolour the sun to teal. Amber sun, teal door — that pairing is the
  whole identity.
- Never put the light logo on a photo or a mid-tone colour. Use the white one.
- Clear space around the logo: at least the height of the sun disc.

## Typography — read this before adding a font package

The wordmark is Poppins, but **do not ship Poppins inside the app.** Reasons:

1. Every font file adds to the APK, and the budget is 30 MB total.
2. Poppins has no Urdu glyphs. Almost every string in this app is Urdu, so
   the phone would fall back to the system font for the text that matters
   and use Poppins only for numbers — which looks worse than being consistent.
3. Android's system font renders Urdu correctly on every device.

So: system font for all app text, and the logo is an image wherever the
wordmark needs to appear. Revisit this only if a designer proves it matters.

## Urdu text rules

- Urdu is the default. English is for developers, not users.
- Set `textAlign: 'right'` and `writingDirection: 'rtl'` on Urdu text.
- Line height at least 1.6× the font size — Urdu needs more vertical room
  than Latin text.
- Minimum body size 16. Many users are older and reading is already an effort.
- Never put important information in English only, and never in an image
  containing text — it cannot be resized or read aloud.

## Touch and accessibility

- Minimum touch target 48×48. Defined as `TOUCH` in `theme.ts`.
- `accessibilityLabel` in Urdu on every button.
- Do not rely on colour alone to signal state — add an icon or a word.
- Test at the largest system font size. If the layout breaks, the layout is
  wrong, not the user.

## Tone in the interface

The assistant is called Mauqa and speaks like a helpful older cousin: warm,
respectful, short sentences. Use "آپ", never "تم". Celebrate small wins —
a completed profile, a first application. Never use the word "unemployed" at
the user. They know.
