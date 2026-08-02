# Mauqa.ai brand kit

Drop this into the app so Claude Code can wire the branding in.

## What to do

1. Copy the `assets/` folder into `C:\Projects\mauqa-ai\assets\`
   (overwrite the placeholder icon and splash that Expo created)
2. Copy `BRAND.md` into `C:\Projects\mauqa-ai\docs\`
3. Keep `app.json.example` next to it as a reference — do not rename it to
   `app.json` blindly, because Expo already generated one. Let Claude Code
   merge the values in.

Then in Claude Code:

> Read docs/BRAND.md and brand/app.json.example. Update app.json so the app
> uses our icon, adaptive icon and splash, and set the Android package to
> com.mauqaai.app. Show me the diff before writing. Then tell me how to check
> the new icon on my phone.

## Files

| File | Size | Purpose |
|---|---|---|
| `assets/icon.png` | 1024×1024 | App icon, Play Store listing |
| `assets/adaptive-icon.png` | 1024×1024 | Android adaptive foreground, transparent, safe-zone padded |
| `assets/splash-icon.png` | 1200×900 | Splash logo, transparent |
| `assets/splash-icon-white.png` | 1200×900 | Splash logo for a teal background |
| `assets/favicon.png` | 96×96 | Web build |
| `assets/mark.png` | 192×194 | Small in-app mark |
| `BRAND.md` | — | Colour tokens, logo rules, Urdu type rules, why we ship no font files |
| `app.json.example` | — | Expo config with icon, splash, adaptive icon, package name |

## One warning about the icon

Expo Go always shows the Expo logo, not yours. To see your real icon you have
to build the app:

```powershell
npx expo prebuild
npx expo run:android
```

Do not panic when the icon does not change in Expo Go. That is expected.
