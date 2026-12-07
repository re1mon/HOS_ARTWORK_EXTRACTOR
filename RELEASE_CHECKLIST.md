# HOS_ARTWORK_EXTRACTOR release checklist

Use this checklist before sharing a public bundle or GitHub release.

## Functional check

- Run `HOS_PDFArtworkExtractor.bat` with a representative trusted PDF.
- Run each launcher in `presets/` with the same test PDF.
- Confirm the output PNGs and `manifest.json` are created correctly.
- Confirm the `input/` and `output/` folders contain no personal or test files.

## Distribution check

- Keep `LICENSE.txt`, `NOTICE.txt`, and the third-party license files.
- If distributing the bundled Ghostscript executable, keep the exact
  corresponding Ghostscript 10.08.0 source available as described in
  `licenses/ghostscript/SOURCE.txt`.
- Do not describe Ghostscript as HOS code or relicense it under the project
  license.
- Review the repository contents for machine-specific paths before publishing.

## Safety note

The default workflow uses Ghostscript with `-dNOSAFER` so it can read and
write local files. Use the tool with trusted PDF files only.
