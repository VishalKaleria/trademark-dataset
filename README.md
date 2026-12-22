# Indian trademark dataset

Every weekly issue of the Indian [Trade Marks Journal](https://search.ipindia.gov.in/IPOJournal/Journal/Trademark)
as clean CSV and JSON. A GitHub workflow checks for new issues every Tuesday and Thursday and publishes each one
under [Releases](../../releases), tagged `journal-<number>`.

This is an unofficial project, not connected with the Trade Marks Registry. The journal PDF is the authority;
check it before relying on a record.

## Files in each release

| File | One row per |
|---|---|
| `journal-N-advertised.csv.gz` | newly advertised application |
| `journal-N-registered.csv.gz` | application listed as registered |
| `journal-N-renewed.csv.gz` | renewed mark |
| `journal-N-removed.csv.gz` | mark removed because it was not renewed |
| `journal-N-rg3_due.csv.gz` | mark sent an RG-3 renewal notice |
| `journal-N.ndjson.gz` | event, all of the above in one file |
| `manifest.json` | (counts, checksums, source PDFs) |

## Fields of `advertised`

| Field | Meaning |
|---|---|
| `application_no` | trademark application number |
| `journal_no`, `journal_date` | issue it was advertised in |
| `filing_date` | date of filing |
| `mark_text` | the mark as text; empty when it is only a logo |
| `class`, `class_text` | Nice class; 99 means multi-class (the classes are in `goods`) |
| `goods` | goods and services |
| `proprietor`, `address`, `applicant_type` | applicant as printed in the journal |
| `used_since` | first use claimed, or "Proposed to be Used" |
| `jurisdiction_office` | trademark office |
| `condition` | conditions and restrictions |
| `international_registration_no`, `priority` | when given |
| `source_file` | part of the issue it came from |

## Limits

- It covers what each issue prints. It does not track the current status of older marks.
- Logos are not included.
- Text is read from PDFs, so a few entries can be missing or wrong. `unparsed_adverts` in the manifest counts
  the entries that could not be read.
- The journal site stamps the download time into each PDF, so the checksums under `source_files` differ on every
  download of the same issue. The checksums under `files` are the ones to verify a release with.

## Run it yourself

Needs Python 3.11+ and `pdftotext` (`apt install poppler-utils`).

```bash
python -m trademark_dataset list
python -m trademark_dataset build 2291 --out out/2291
```

## Licence

Free for non-commercial use, with credit. **Business use needs permission first.**

- **Dataset** (the files in Releases): [CC BY-NC 4.0](LICENSE-DATA.txt)
- **Code**: [PolyForm Noncommercial 1.0.0](LICENSE-CODE.md)

Credit it like this:

> Indian trademark dataset by Vishal Kaleria, https://github.com/VishalKaleria/trademark-dataset

For business use, ask by opening an [issue](../../issues).

The journal itself is published by the Trade Marks Registry, Government of India. This licence covers this
project's code and its compiled dataset, and claims no rights over the journal.
