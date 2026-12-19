# Stock pictures: clean-up, several per item, bulk upload, reload sharper

**Code:**
- `backend/pictures.py` (clean-up, item pictures, file-name matching);
- the "Stock pictures" routes and `_normalize_inventory_picture` in `server.py`;
- `_go_live_pictures` (Go-live Data);
- `frontend/src/components/stock/StockPictures.jsx` (the item's gallery);
- `frontend/src/components/stock/BulkPicturesDialog.jsx` (Stock → Upload pictures);
- `frontend/src/pages/GoLiveData.jsx` ("Reload sharper pictures").

**Tests:** `backend/tests/test_stock_pictures.py`, `backend/tests/test_product_search.py`.

## Clean-up

Every picture that reaches a stock item goes through `pictures.prepare`: the Stock form, the gallery, the bulk upload
and the go-live Stock list.

1. The picture is turned the right way up (the camera's rotation).
2. A transparent background is flattened on white.
3. **Auto clean-up** (on by default; can be turned off per upload):
   - a plain border (the white of a catalogue page or sheet cell) is trimmed to a small margin;
   - a washed-out photo gets its contrast back: the black and white points move by at most 24 levels (of 255),
     with one curve for all colours, so a product's own colour (a beige sofa, a walnut veneer) is kept;
   - the picture is sharpened slightly.
4. It is saved as a JPEG of at most 1000 px on its longest side (it was 320 px before). A picture is never enlarged.
   One under 400 px is reported as **small**.

The original file is not kept. Nothing outside the picture (camera, place, author) survives the re-encoding.

The limits: 15 MB per file, 50 megapixels, and JPG / PNG / WebP only. Anything else is refused with a message.

## Several pictures per item

- An item keeps up to **8** pictures in `images`. The first is the main picture and is mirrored in `image_url`, which
  quotations, PDFs and the pickers read.
- In the Stock form (existing items) the gallery can:
  - add pictures;
  - move a picture left or right;
  - make a picture the main one (star);
  - delete a picture;
  - zoom.
- A new item takes one picture in the form. More can be added once it is saved.
- The Stock list carries thumbnails (`thumb`) and `picture_count` / `has_picture`, never the pictures themselves.
  For that reason, an edit that sends an empty or unchanged `image_url` keeps the pictures: only the gallery removes
  them.

API (Stock edit rights for writes; tenant-scoped like every inventory route):

| Route | Does |
|---|---|
| `GET /api/inventory/{id}/pictures` | `images`, `image_url`, `max`, each picture's `sizes` |
| `POST /api/inventory/{id}/pictures` | multipart `files` (several), `clean` (default true), `main` (put the first new one in front). Returns `added`, `small`, `skipped` (over the 8) |
| `PUT /api/inventory/{id}/pictures` | `{order: [current positions in the new order]}`; 409 if the order doesn't match the pictures |
| `DELETE /api/inventory/{id}/pictures/{index}` | removes one; the next becomes main |
| `POST /api/inventory-pictures/match` | `{names: [file names]}` → the item each names (this company's stock only) |

## Taking pictures with the phone camera
On a phone, the item's pictures show a **Take photo** tile beside **Add pictures**, and the new-item form shows
**Take photo** beside **Upload**. Take photo opens the back camera (`capture="environment"`); one picture per tap, so
a few taps fill the gallery. Every picture, taken or picked, is made small on the phone before it is sent
(`lib/image.js` `shrinkForUpload`: JPEG, at most 1600 px on the long side, quality 0.85; a JPG / PNG / WebP under
600 KB, or one the browser can't read within 20 seconds, goes as it is). Any other type (an iPhone HEIC) is always
turned into a JPEG on the phone; if the browser can't read it, that photo is left out with the message "... set the
camera to Most Compatible (JPEG) or pick another photo" and the others still upload, because the server reads only
JPG, PNG and WebP. A 3–8 MB camera shot becomes a few hundred KB, so it uploads
quickly on mobile data and the 512 MB server decodes a small picture. The server then cleans it up and stores it at
most 1000 px, exactly as before; nothing on the server changed.

## Bulk upload (Stock → Upload pictures)

Name each photo after the item's SKU, for example `SOFA-12.jpg`.

- Several photos of one item can be added together: `SOFA-12_2.jpg`, `SOFA-12 (3).jpg`, `SOFA-12-b.jpg`.
- Matching ignores case and punctuation, so `sofa 12.jpg` also works.
- An SKU wins over a model number. A model number shared by several items matches none of them.
- The dialog shows the matches first, then uploads each item's photos in one call, with the clean-up and
  "make main" options.

## Reload sharper (Admin → Go-live Data)

"Reload sharper pictures" reads the pictures in the Stock list workbook again at the new size.

- It replaces an item's main picture only when the stored one is small (under 400 px) and the sheet's picture is
  larger.
- The item's other pictures are kept, and so is every picture that was added by hand.
- The result reports: added, sharpened, kept, unmatched.

## Adding a new item (Dec 2026 sweep)

- The Stock form and phone Quick add take **several pictures before the item is saved**: take photos one after
  another, or pick several from the gallery. The first is the main picture (it goes with the item as `image_url`);
  the rest are added to its gallery right after it is saved (`POST /inventory/{id}/pictures`). If those fail, the item
  is still saved and the person is told to add them from the item.
- Photos are read on the phone with `createImageBitmap` (no 10 MB data copy in memory), falling back to an image
  element; a photo the first try can't read is tried again smaller (`shrinkPhoto`). A file the phone sends with no
  type (some Android galleries) is known as a picture by its name (`looksLikeImage`).
- Phone text boxes are 16 px, so an iPhone doesn't zoom the form when a box is tapped.

## Pictures from the stock list

A stock card with no picture shows **Add photo** to anyone who may edit stock: tap, take the photo, and it becomes
the main picture without opening the item (`components/stock/QuickPhoto.jsx`). Walk the showroom and fill the
gaps.
