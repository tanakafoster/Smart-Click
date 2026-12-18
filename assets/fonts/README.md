# Fonts

These are the variable versions of **Inter** and **Lexend**, as served by Google Fonts, split into a `latin` and a
`latin-ext` file each. They are loaded by the `@font-face` rules at the top of `assets/css/styles.css`, and the two
`latin` files are preloaded in every page's `<head>`, so text appears quickly without contacting another server.

The rules use `font-display: optional`. If a font hasn't arrived by the time the page first appears (on a slow
first visit), the browser keeps its own font for that page instead of swapping later, so the text doesn't jump
around. The font is still saved, so the next page uses Inter and Lexend.

`vercel.json` lets browsers keep these files for a month. If you ever replace a font file, give it a new name (for
example `inter-latin-v2.woff2`) and update both the `@font-face` rule in `styles.css` and the two preload links in
`page()` in `_build/build.py`, so every visitor gets the new file straight away.

Both fonts are licensed under the SIL Open Font License 1.1: see `OFL-Inter.txt` and `OFL-Lexend.txt`.

- Inter: https://github.com/rsms/inter
- Lexend: https://github.com/googlefonts/lexend
