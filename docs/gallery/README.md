# Gallery

A static page that shows the example parts in 3D. GitHub Pages serves it from the `docs` folder.
It loads nothing from other sites.

- `index.html`, `mark.svg`, `licenses.txt` and `assets/` are built from `web/gallery/`. Do not edit
  them. Run `npm run build` in `web/`.
- `parts.json` and the STL files in `parts/` are written by `uv run python scripts/write_gallery.py`.
  Run it after every change of an example part, of the shapes or of the checks. Only the links in
  `parts.json` are edited by hand.

Fields of one entry in `parts`:

| Field | Needed | Meaning |
| --- | --- | --- |
| `id` | yes | Short name for the address, such as `flange`. The page then opens with `#flange`. |
| `name` | yes | Name of the part |
| `description` | yes | The sentence the part was made from |
| `stl` | yes | Path of the STL file, relative to this folder |
| `material` | no | Such as `PLA` |
| `weight_g` | no | Weight in grams |
| `facts` | no | List of results that were met, such as `"Two M4 holes: 2 holes of 4.5 mm measured"` |

Next to `parts`, the links `repository`, `feedback` and `anonymous_feedback` can be set. Leave
`anonymous_feedback` out until the anonymous form is live. Entries with a wrong form are left out.
