# The font for Hebrew letters

`NotoSansHebrew-Letters.ttf` is Noto Sans Hebrew Regular, version 3.001, by the Noto Project Authors.

- Source: <https://github.com/notofonts/notofonts.github.io>, commit `40ae54ff25c9e0ad997f62fde48297dd9dfe51c8`,
  file `fonts/NotoSansHebrew/unhinted/ttf/NotoSansHebrew-Regular.ttf`
  (SHA-256 `04272f5600d0ec816d31d0df73b23aa8d3501ea359ebe820da31c11ffcf00853`).
- License: SIL Open Font License 1.1, in [OFL.txt](OFL.txt). It has no reserved font name. The text is the file
  `fonts/LICENSE` of the same commit, which names the year 2022. The font file itself names 2024, so its own
  line about the copyright stands above.
- Change: everything but the 27 letters, the three Yiddish pairs, maqaf, geresh, gershayim and the shekel
  sign was left out. This makes it 4 kB instead of 17 kB. The shapes are the same.

It was made with fontTools 4.69.1:

```bash
python -m fontTools.subset NotoSansHebrew-Regular.ttf --unicodes=20AA,05BE,05D0-05EA,05F0-05F4 \
  --layout-features= --drop-tables+=GDEF,GPOS,GSUB --no-hinting --name-IDs=0,1,2,3,4,5,6,13,14 \
  --notdef-outline --no-recalc-timestamp --output-file=NotoSansHebrew-Letters.ttf
```

The PDF drawing puts this file into a PDF only when a name has Hebrew letters. The order and the widths of the
letters stand in `../pdf.py`, and a test compares them with the font.
