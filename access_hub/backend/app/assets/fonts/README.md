# Event pass fonts

Embedded in event pass PDFs (`app/services/event_pass/theme.py`). Static
instances downloaded from Google Fonts (github.com/google/fonts).

| File | Family | Used for | Licence |
| --- | --- | --- | --- |
| `Poppins-*.ttf` | Poppins (Indian Type Foundry) | all pass text | SIL Open Font License 1.1 |
| `JetBrainsMono-*.ttf` | JetBrains Mono | registration number | SIL Open Font License 1.1 |
| `Inter-*.ttf` | Inter (rsms) | not used now (the pass's previous body font) | SIL Open Font License 1.1 |
| `PlusJakartaSans-*.ttf` | Plus Jakarta Sans (Tokotype) | not used now (the pass's previous heading font) | SIL Open Font License 1.1 |

The OFL allows bundling and embedding these fonts in documents. If a file is
missing, passes fall back to the PDF built-in Helvetica / Courier.

Poppins covers Latin and Devanagari but not Cyrillic or Greek; names in those
scripts would need a different font.
