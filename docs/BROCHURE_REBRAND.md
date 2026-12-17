# Rebrand a partner brochure

Partners who make products for MADIO send finished brochures with their own
name, logo and contact details on them. For MAP, Heuristic Formulations print
their brochures as **Aarka Paints** (for example *Silcol*, 20 pages, 30 MB).
MADIO shares the same pages with customers and architects, but as MAP's own:

- the partner's name is reworded ("Aarka Primer" → "MAP Primer");
- their addresses, phone numbers, e-mails, websites, social handles and
  "Write to us at:" style labels come out;
- their logos and the social icons beside their contacts come out, and the
  division's logo goes where their logo was;
- the division's own contact details go where theirs were;
- "subject to Mumbai Jurisdiction" becomes the company's own city.

**Catalogues → Rebrand a partner brochure** (`/catalogues/rebrand`,
`pages/BrochureRebrand.jsx`). Rides the documents grant, like every
catalogue.

## The steps

1. **Upload** the PDF, pick the division and type the partner's names
   ("Aarka Paints, Aarka, Heuristic Formulations") and what their name becomes
   ("MAP"). The names are remembered per division, so the next brochure from
   the same partner starts with them.
2. **Review** page by page. The page is shown with what will change:
   red comes out, amber is reworded, green gets the logo, blue is a cover you
   drew. Beside it:
   - every changed line, with Keep / Reword / Take out and the new wording;
   - *Show all text* to take out or reword anything else;
   - the page's small pictures (logos, icons) to tick out or keep;
   - "Our logo where theirs was" (dark or white) and "Our contact details
     where theirs were" (editable lines; from the division's quotation
     preset: name, address, phone, e-mail, website);
   - *Leave this page out*;
   - links to websites and e-mail (taken out by default).
3. **Cover something in a photo.** Words printed inside a photo (Aarka's logo
   on the bucket, "AARKA PAINTS" engraved on the trowel) are part of the
   picture and can't be read. Press *Cover something in a photo* and drag a
   box over it. The cover is made in the browser from the page itself:
   *Fill from around it* (default: blends the colours at the box's edges,
   so a mark on a plain label disappears), *Blur*, or a *Flat colour*. A cover
   can carry the logo too (the bucket's label gets the MAP logo).
   Their logo printed inside a photo gets ours: a cover can carry the logo,
   turned to follow the surface (*Turn*, e.g. −15° along a trowel) and
   printed lighter (*Strength*, for an engraving). Covers are remembered by
   the photo they sit on: when the same photo comes in the partner's next
   brochure, the same cover is there already ("Seen before"; its fill is
   made again from that page).
   **Found for you:** when the server has `ANTHROPIC_API_KEY` (as for reading
   vendor documents, `docs/PO_READER.md`), the brochure's photos (up to 20,
   ≥ 2 % of a page, those without a remembered cover) are shown to Claude at
   upload, which marks their logo, their name (in any script, printed,
   embossed or faint), QR codes and contacts inside them. Each becomes a cover
   ("Found in the photo", healed, our logo on a logo or name, dark or white
   by the photo under it) to check like any other. Without the key, nothing
   leaves the server and covers are drawn by hand. A failing search never
   stops the upload (`finder.error` is shown). `backend/brochure_finder.py`.
4. **Our look** (beside every page): the brochure is given the look of the
   division's own catalogues (for MAP: Cimento, Marmarino, Oyester):
   - *Our cover* in place of theirs: one of the brochure's own photos, full
     page, our logo in white at the top left, the product's name large in a
     handwritten script and a line under it in capitals (both guessed from
     their cover, both editable). Pick the photo from the brochure's photos.
   - *Our back cover* in place of their last page: a brand colour (slate,
     cocoa, umber, charcoal, olive, taupe), a photo framed on it, and along
     the bottom our logo | a QR code to the website | the phone numbers (in a
     light tint of the colour), address and website (editable lines).
   - *Our logo at the top of the pages*: grey on light pages, white on
     dark photos, only where nothing else is printed (per page on/off), and
     the *gold page tab* MAP's pages carry at the bottom outer edge (left on
     left-hand pages).
   - *Their codes become ours*: shade / product codes built on the partner's
     initials ("ASL 01 + APC": Aarka SiLcol, Aarka Protective Coat) found
     (2–4 capitals starting with a partner initial, before a number, "+" or
     ":", at least twice) and given our first letter ("MSL 01 + MPC"); each
     code can be turned off or renamed.
   Every logo of theirs gets ours, small ones too: a sideways icon on a spine
   gets a sideways logo, as long as room allows without touching text.
   *Black buckets* (MAP's rule: our paint is always shown in black buckets):
   a box with "Make the bucket black" (dashed black on the page) repaints the
   bucket inside it (`backend/brochure_bucket.py`). The bucket is cut out where
   the plain background around it stops, its white plastic turns black with
   its own light and shade, lettering darker than the plastic turns light
   (navy → pale blue), and colour (a texture swatch) stays. The photo itself
   is replaced, so every page showing it gets the black bucket, and a cover
   over the bucket's label is made from the black bucket with our logo in
   white. The photo search marks each bucket for you (kind `bucket`); without
   it, draw a box round the bucket with a little background all round. It is
   remembered by the photo like any cover, so the partner's next brochure
   with the same shot comes in with it.
5. **Make rebranded PDF**, then flip to *Rebranded* to check every page. The
   report lists anything that still reads like the partner (their names, an
   e-mail or a website left in the text) with a link to the page.
6. **Save catalogue**: title, type, who it's for. It becomes a normal
   catalogue (`origin: "rebranded"`), shared with the usual links. The
   partner's own PDF is deleted once its rebranded copy is saved, and the
   logos taken out are remembered (by their bytes) so their next brochure has
   them ticked already ("Seen before"), and so are the covers (by the photo).

## Printing it

After *Make rebranded PDF*, the report's *For printing* box:
- says whether the page count suits a stapled booklet (a multiple of 4) and
  names any photo printed below 150 dpi (it will look soft on paper; ask the
  partner for the full-size photo);
- *Download print copy (bleed + crop marks)*: `GET
  /catalogues/rebrand/{id}/file?which=print` makes it from the rebranded PDF
  (`backend/brochure_print.py`): every page enlarged about its centre just
  enough (about 2 % on A4) to run 3 mm past the cut, TrimBox / BleedBox set,
  crop marks in a 9 mm margin. Give the printer this file; share the normal
  one on screen.

Tips for 180+ gsm: ask for a matt or soft-touch laminate on the cover (photos
on a dark cover scuff), and creasing before folding (thick paper cracks at
the fold). The smallest type our look prints is 6.5 pt.

MAP's own contacts (division preset, `quotation_templates`): 040-3520 9199,
+91 99486 01899, +91 99486 01799, website www.madio.in/map (also the back
cover's QR code). Phone lists break between numbers, never inside one.

## How it works

`backend/brochure_rebrand.py` (pypdf, reportlab, Pillow; pure functions) and
the "Brochure rebrand" block in `server.py`:

| Route | |
|---|---|
| `GET /catalogues/rebrand/defaults?division=` | remembered names, the division's contact lines, whether it has a logo |
| `POST /catalogues/rebrand` (multipart) | reads the PDF: every text run, picture and suggested change; keeps the PDF privately (`brochure_rebrands`) |
| `GET /catalogues/rebrand/{id}/file?which=original\|result` | the PDF for the viewer |
| `POST /catalogues/rebrand/{id}/build` | makes the rebranded PDF from the reviewer's choices |
| `POST /catalogues/rebrand/{id}/save` | publishes it as a catalogue (or the next version of one) |

- **The PDF is edited, not redrawn.** Pictures, layout and fonts stay. Text
  is found in each page's drawing instructions (and the forms it places);
  each text-showing instruction is a *run*. A reworded run is written back in
  its own font when that font (usually a subset) holds the letters, else
  letter by letter from another subset of the same face in the PDF, else in
  the same face from `backend/assets/fonts/brochure/` (Poppins, SIL OFL, the
  face Aarka uses), else Helvetica. A run taken out leaves its width behind,
  so the rest of the line doesn't move. Colour and opacity follow the run.
- **Names in Hindi or Telugu** (`backend/brochure_scripts.py`): each word in
  Devanagari or Telugu is read into its sound (आरका → vowel r k) and compared
  with the partner's names read the same way (Aarka → vowel r k); a match is
  replaced by our name and a "Paints" / "Formulations" written after it goes
  with it. Text drawn without proper Unicode (some Indian-script fonts) can't
  be read this way; the photo search and *Show all text* cover it.
- **Logos** suggested: see-through pictures under 5 % of the page on the first
  and last page, small icons beside the partner's contacts, and anything
  remembered from their earlier brochures. Where a logo cluster is removed
  the division's logo (`quote_pdf.logo_path`, the division preset's `logo`;
  white version made by `recolor`) is drawn in its box, white when the logo
  it replaces was light, widened about its centre when the old mark was a
  square icon.
- **Our look** is `backend/brochure_look.py`: `suggest` (photos ≥ a quarter
  of a page as choices, title / subtitle from the cover's largest upright
  text, page-logo spots checked against text and small pictures, tone from
  the photo under them) and `apply` (new pages drawing the brochure's own
  photo by reference, not re-encoded, plus a reportlab layer: logo, script
  title, shade, QR code). Their cover / last page are dropped when ours
  replace them. Fonts: free look-alikes of MAP's own (Amsi Pro is paid):
  Barlow Semi Condensed and Sacramento (SIL OFL) in `backend/assets/fonts/map/`.
  Colours `PALETTE`, sampled from MAP's catalogues.
- **Logo spots**: `_logo_spot` widens our logo along their mark (up to 3.5
  times), centred or from either end, never over text that stays or a picture
  drawn over theirs, 12 pt from the page edge; `_beside_angle` turns it when
  the text beside runs up or down the page.
- **Remembered covers**: settings `brochure_rebrand.covers` [{hash of the
  photo, rel box on it, mode, logo, angle, opacity}] (last 300), stored from
  the build report on save; `remembered_covers` puts them back. A cover with
  no fill picture from the screen is healed / blurred on the server from the
  photo itself (`_photo_patch`, the photo decoded at a reduced scale); heal
  adds the border's own grain (also in `lib/patches.js`).
- **Hidden traces** removed: document info and XMP metadata, editors'
  private data (`/PieceInfo`), the tagged-text tree (which repeats the
  words), outlines, JavaScript / embedded files, and links to websites and
  e-mail (the link objects are emptied too).
- One brochure is read or made at a time (`_REBRAND_TURN`): a 30 MB PDF is
  heavy for the 512 MB server. Aarka's Silcol (20 pages, 30 MB) reads in
  under a second and is made in about half a second.
- Rebrands left for 14 days are deleted with their files the next time
  someone uploads a brochure.

Limits: PDFs up to 50 MB and 80 pages. Scanned brochures (one picture per
page) have no text to rework: use covers. Text drawn as outlines (shapes,
not text) can't be read either: cover it.

When a brochure can't be read, the screen says why, in words staff can act on:
too big (its size and the 50 MB limit, and how to make a smaller copy), too
many pages (its count and the 80-page limit: split it), locked with a password,
not a PDF, or damaged. The browser checks the size, the page count and the lock
before uploading (`brochureProblem` in `frontend/src/lib/rebrandPages.js`), so a
brochure that would be refused isn't sent first; the server checks the same
again (`check_upload` / `open_pdf` in `brochure_rebrand.py`) and logs each
refusal ("Brochure rebrand refused …") so it can be traced on Render. A PDF
locked only against editing (no password to open) is read like any other, and
a few stray bytes before `%PDF` are accepted, as PDF readers do.
