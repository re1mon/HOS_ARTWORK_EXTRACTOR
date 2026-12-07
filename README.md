# HOS_ARTWORK_EXTRACTOR

Portable HOS PDF artwork extractor for Windows. The repository name is
`HOS_ARTWORK_EXTRACTOR`; the existing launcher and Python package retain the
`HOS_PDFArtworkExtractor` name so current shortcuts and workflows continue to
work.

Double-click `HOS_PDFArtworkExtractor.bat` to open a CMD console, scan `input`, and write selected artwork pages to `output`. The root batch file is the portable launcher.

You can also drag one or more PDF files or folders onto `HOS_PDFArtworkExtractor.bat`.
Dropped sources override the configured input folder for that run.

## Preset launchers

Use a dedicated launcher when you want an immediate preset without a menu:

```text
presets/HOS_Photos.bat
presets/HOS_Paintings.bat
presets/HOS_PencilCharcoal.bat
presets/HOS_Sketches.bat
presets/HOS_AllPages.bat
```

You can also drag PDFs or folders directly onto any preset launcher.

Parallel rendering is controlled by `workers` in `script/config.txt`. Each
worker launches one Ghostscript page render, so increase it gradually while
watching CPU and memory usage.

## Folder layout

```text
HOS_PDFArtworkExtractor/
├── HOS_PDFArtworkExtractor.bat
├── presets/
│   ├── HOS_Photos.bat
│   ├── HOS_Paintings.bat
│   ├── HOS_PencilCharcoal.bat
│   ├── HOS_Sketches.bat
│   └── HOS_AllPages.bat
├── input/
├── output/
├── README.md
├── LICENSE.txt
├── NOTICE.txt
├── licenses/
│   ├── ghostscript/
│   │   ├── COPYING
│   │   └── SOURCE.txt
│   └── python/
│       ├── pypdf-BSD-3-Clause.txt
│       └── typing_extensions-License.txt
└── script/
    ├── hos_pdf_artwork_extractor.py
    ├── run_hos_pdf_artwork_extractor.bat
    ├── config.txt
    ├── header.txt
    ├── re1mon.ico
    ├── vendor/
    │   ├── pypdf/
    │   └── typing_extensions/
    └── ghostscript/
        ├── bin/
        ├── lib/
        └── ...
```

Put one or more PDFs in `input`. Each PDF gets its own output folder and JSON manifest:

```text
output/
└── DocumentName/
    ├── page_0001.png
    ├── page_0002.png
    └── manifest.json
```

Short output names are enabled by default to avoid Windows path-length
problems. The manifest retains the original PDF name and source-page mapping.

Edit `script/config.txt` to change the input folder, output folder, Ghostscript path, DPI, worker count, scanning rules, preset, thresholds, and rerun behavior. The default Ghostscript path is bundled relative to `script/`. Edit `script/header.txt` to change the CMD header.

This test version supports three page-selection modes in `config.txt`:

- `all` keeps every page.
- `embedded` keeps pages containing embedded raster-image objects.
- `visual` creates temporary low-resolution previews and keeps pages that pass
  the artwork heuristic.

Output page numbers are re-enumerated sequentially, while each manifest
preserves the original source-page number. The visual mode is heuristic and
should be tuned against representative pages.

`-dNOSAFER` is used because Ghostscript must read local PDFs and write local PNGs. Use this tool with trusted PDF files.

## Sharing the repository

Generated files in `input/` and `output/` are ignored by Git. Keep the
repository contents limited to the utility, its launchers, configuration,
licenses, and documentation. Before publishing a bundled build, complete
`RELEASE_CHECKLIST.md`, especially the corresponding-source requirement for
Ghostscript.

## Licensing

HOS_PDFArtworkExtractor's own code is licensed under the GNU Affero General Public License,
version 3 or any later version. Ghostscript is a separate third-party
component under the GNU AGPL; see `NOTICE.txt` and
`licenses/ghostscript/`. If you redistribute the bundle, keep the exact
corresponding Ghostscript source information available as required by the
AGPL.
