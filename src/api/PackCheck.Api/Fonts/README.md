# Fonts

Liberation Sans, regular and bold, embedded in the API for the PDF export (#24, PDF-1 in src/api/DECISIONS.md).

- Source: Liberation Fonts 2.1.5, https://github.com/liberationfonts/liberation-fonts (the `liberation-fonts-ttf-2.1.5.tar.gz` linked from the 2.1.5 release notes; SHA-256 7191c669bf38899f73a2094ed00f7b800553364f90e2637010a69c0e268f25d0).
- Licence: SIL Open Font License 1.1, in `OFL.txt` next to the fonts. The fonts are used unmodified.
- Why these: PDFsharp needs the font files themselves to draw and embed text on every platform, and Liberation Sans is openly licensed and metric-compatible with Arial.
