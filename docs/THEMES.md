# Looks (themes and font pairings)

Each person can pick how the CRM looks: a palette, a font pairing and a corner style. Nothing here changes what
anyone may open, and MADIO's logos are never recoloured.

## The six looks

| Look | Feel | Fonts (free, Google Fonts) | Corners |
|---|---|---|---|
| Pebble (default) | soft lilac and indigo | Nunito | round: cards 22 px, pill buttons |
| Pebble Night | Pebble, dark | Nunito | round |
| Classic | today's Salesforce Lightning look | Manrope + IBM Plex Sans | 4–8 px |
| Heritage | warm cream and burgundy, serif headings | Playfair Display + Source Sans 3 | crisp 6–10 px |
| Midnight | dark with gold | Poppins + Inter | 8–14 px |
| Sage | calm green | Plus Jakarta Sans + DM Sans | 8–16 px |

Contrast (WCAG AA 4.5:1 for body text): text on page 15–16:1, muted text on cards 6.4–7.7:1, brand colour on cards
5.3–10:1, text on brand-coloured buttons 5.3–10:1, on every look. Classic keeps today's values.

## Who decides

- **Company look**: an admin sets it in Business Settings → Company look (`PUT /api/settings/ui-skin`, saved as
  `business_profiles.ui_skin`; a company with none gets Pebble, `server.DEFAULT_UI_SKIN`).
- **Personal look**: anyone picks their own in the account menu → Look (`PUT /api/me/preferences {"skin": …}`,
  saved as `users.ui_prefs.skin`; `null` follows the company look again). It follows the person to every device.
- Shown: personal → company → Pebble (`lib/skin.js`). A copy is kept in the browser (`madio.skin`) and painted
  before the first render (`src/index.js`), so pages open in the right look.

Compared with Salesforce and Dynamics 365 (read 2026-12-15): Salesforce lets an admin set the org's theme in Setup →
Themes and Branding, and people may switch dark mode on for themselves (beta). Dynamics 365 has one
environment-wide theme set by a maker, with no personal choice. The CRM does both: an admin's company look and each
person's own pick.

## How it is built

- `src/skins.css`: one block of CSS variables per look on `html[data-skin="…"][data-ui-theme="light"]` (outranks the
  shell blocks in `index.css`), remapping the `--color-*` tokens, the older Aura tokens, the shadcn HSL tokens and
  the radii. Shared rules set the fonts, round the `.lx-*` / `.rec-*` / `.btn-*` corners that `index.css` fixes in
  px, and put the right text colour on brand-coloured buttons (`--color-on-primary`).
- Dark looks (`data-skin-mode="dark"`) also remap fixed Tailwind whites, greys and light tints (`bg-white`,
  `text-gray-700`, `bg-green-50` …) and the status pill colours. Inline `style={{ … "#fff" }}` colours in a few
  screens are not remapped; check a screen in Pebble Night or Midnight after adding fixed colours.
- Fonts load only for the look on screen (`lib/skin.js` adds the Google Fonts link). Classic uses the fonts
  `index.css` already loads.
- Builds on the older dark-header theme (`REACT_APP_UI_THEME=baseplate`) keep their one look.
- A new look: add its block to `skins.css`, its entry to `SKINS` in `lib/skin.js` and its id to `server.UI_SKINS`.

## A company brand colour

A colour saved in Business Settings (`primary_color`, `lib/theme.js` `applyTenantTheme`) is set on the page root and
replaces the light looks' button and link colour; the text on it is worked out from the colour (`onColor`: white
at 4.5:1 or better, else near-black). The dark looks (Pebble Night, Midnight) keep their own colours
(`!important` rules at the end of `skins.css`), so a company colour never ends up dark on dark.
