# Document exports in three layouts

This is an executable spec. It is the authoritative record of the decisions for
the ODT, RTF, TXT and PDF exports of a transcript and the layouts they share. An
implementing session works from this document and resolves ambiguity by reading
it. The export conventions of
[`2026-07-30-transcript-export.md`](2026-07-30-transcript-export.md) apply where
this spec does not say otherwise.

## Motivation

Some users work with the document formats of another transcription tool: a text
document that follows the recording segment by segment with exact times, and a
reading version grouped by speaker. The "Correct and edit" page offers no format
yet, and the PDF on "Read and share" has only the turn layout. One set of layouts,
written by one writer per format, gives every format the same content.

## Non-goals

- **No AI notice** in the documents.
- **No sample** of the selected layout on the pages.
- **No layout in the file name.** Every layout downloads as `<label>.<ext>`.
- **No "text only" PDF.**

## Feature reference

### Layouts

The form field is `layout`. Its values and the content of each layout:

| Value | Content |
| --- | --- |
| `segments` | Before the first segment and at every speaker change, a speaker line `Alice:`. Then per segment a time line `[00:00:01.000 --> 00:00:04.200]` (`hhmmssmmm`) and the text. A gap follows each segment. |
| `turns` | Per speaker turn (`speaker_turns`), a speaker line `Alice: [00:01:23]` (`hhmmss`, the start of the turn) and the turn's text as one paragraph. A gap follows each turn. |
| `text` | One paragraph per segment with only its text, without gaps. |

- A segment or turn without a speaker has the speaker line `[no speaker]:`. In
  `segments`, "no speaker" counts as a speaker for detecting a change.
- `[no speaker]` is written in English in every interface language, like
  `[redacted]`.
- Text is `segment_text(segment, merge_redactions=True)`.
- Every document starts with the transcript's label as its title.
- The speaker name is bold and the time is italic, in every layout and format
  that has styles.
- A gap is a paragraph margin, in TXT an empty line.

### Formats and routes

| Route | Format | Content type | Default layout | Allowed layouts |
| --- | --- | --- | --- | --- |
| `<pk>/export/odt/` | ODT | `application/vnd.oasis.opendocument.text` | `segments` | all three |
| `<pk>/export/rtf/` | RTF | `application/rtf` | `segments` | all three |
| `<pk>/export/txt/` | TXT | `text/plain; charset=utf-8` | `segments` | all three |
| `<pk>/export/pdf/` | PDF | `application/pdf` (unchanged) | `turns` | `segments`, `turns` |

- A missing `layout` parameter selects the format's default.
- A value the format does not allow returns 400.
- The file name is `<label>.<ext>`.

### Format details

- **TXT:** UTF-8 without a byte order mark, `\n` line endings. The title is
  followed by an empty line.
- **ODT:** ODF 1.3, written with `text_document` in `opendocument.py`.
  - `meta.xml` holds `dc:title` and `dc:language`.
  - The language is also set on the default paragraph style.
- **RTF:**
  - One font, with `\b` and `\i` for the styles.
  - Characters above U+007F are written as `\uN?`, with `N` a signed 16-bit
    value and characters above U+FFFF as two surrogates.
  - `\`, `{` and `}` are escaped.
- **PDF:**
  - Written as PDF/A-2a: `write_pdf(pdf_variant='pdf/a-2a', pdf_tags=True)`.
    WeasyPrint adds the sRGB output intent for PDF/A variants itself.
  - `<html lang>` is the transcript's language. The metadata list carries the
    interface language in its own `lang` attribute.
  - Fonts are Noto Sans (regular, bold, italic) and Noto Serif (regular). The
    four files are bundled in `app/mmt/transcripts/exporters/fonts/`.
  - The page number reads `3 / 12`.
  - The title block, the metadata list and the running header stay as they are.

### Pages

- **"Correct and edit" (`word_processor.html`):**
  - A GET form with the radio field `layout`, with three options and
    `segments` checked.
  - Below it, the buttons "Download ODT", "Download RTF" and "Download TXT",
    each sending the form with `formaction`.
- **"Read and share" (`reading.html`):**
  - The same form with two options and `turns` checked.
  - One button, "Download PDF".

Radio labels: "Segment by segment, with exact start and end times", "One
paragraph per speaker turn", "Text only".

## File layout

```python
# exporters/document.py
class Layout(StrEnum):
    SEGMENTS = 'segments'
    TURNS = 'turns'
    TEXT = 'text'

@dataclass(frozen=True)
class Span:
    text: str
    style: Literal['plain', 'bold', 'italic']

Paragraph = list[Span]
Block = list[Paragraph]  # a gap follows each block

@dataclass(frozen=True)
class Document:
    title: str
    language: str | None
    blocks: list[Block]

def build_document(transcript: Transcript, *, title: str, layout: Layout) -> Document

# exporters/txt.py, exporters/rtf.py
def export_to_txt(document: Document) -> bytes
def export_to_rtf(document: Document) -> bytes

# exporters/opendocument.py, next to spreadsheet(); the ODT writer
def text_document(document: Document) -> bytes

# forms.py
class DocumentExportForm(forms.Form):
    layout = forms.ChoiceField(choices=...)  # choices and default per format
```

`text` is one block that holds all paragraphs, so it has no gaps.
`export_to_pdf` gains a `layout` parameter and renders the blocks of
`build_document`.

## Slices and tasks

- [x] **1 Document and TXT.** (2026-12-01) Add `document.py`, `txt.py`, the TXT route and the
  form on "Correct and edit" with the TXT button. Done when tests assert the
  blocks of each layout for the `export_content` fixture, including
  `[no speaker]:` for sg3. A TXT test asserts the full file of each layout. A
  view test asserts the default layout and 400 for an unknown layout.
- [x] **2 ODT.** (2026-12-01) Add `text_document` and the ODT route and button. Done when a
  test reads the paragraphs and spans back from `content.xml`, and another test
  asserts `dc:title` and `dc:language`.
- [x] **3 RTF.** (2026-12-01) Add `rtf.py` and the RTF route and button. Done when a test
  asserts the encoding of `ü`, `中` (positive value), `한` (negative value) and `😀` (surrogate pair),
  and the escaping of `\`, `{` and `}`.
- [x] **4 PDF layouts.** (2026-12-01) The PDF renders from `build_document`. The form on
  "Read and share" is added. `lang` is the transcript's language, and the page
  number reads `3 / 12`. Done when view tests assert that `turns` is the default
  and that `text` returns 400, and an HTML test asserts `lang` for an English
  transcript rendered in the German interface.
- [x] **5 PDF/A-2a and fonts.** (2026-12-01) Bundle the Noto fonts and render as PDF/A-2a.
  Done when a test finds the PDF/A-2a identification (`pdfaid:part` 2,
  `pdfaid:conformance` A) in the XMP metadata of the exported PDF.
