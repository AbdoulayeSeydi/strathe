# Data registry records

One YAML file per record, anywhere under `data_registry/` except `schema/`, `listings/` and `deletions/`. The file is named after
the record's ID. `kind` says which schema applies:

| `kind` | One record per | Schema |
|---|---|---|
| `source` | data source that isn't a partner's, external or already held | `source.schema.json` |
| `partner_source` | partner dataset: the public half only | `partner_source.schema.json` |
| `vehicle` | physical vehicle | `vehicle.schema.json` |

Check them with `python scripts/registry_check.py`. The schemas say what each field means. The rules that span fields or records are
listed at the top of the script.

- **Never put a partner's name, session list, file names, counts or hashes here** (A-082). They belong in the private record on the
  restricted volume. The partner schema has no field for them, but the check can't recognise a name typed into another record.
- **Don't guess.** `rights_status: UNRESOLVED`, permissions `unknown`, dates `unknown` and `use_history_complete: false` are all valid
  answers. A blank isn't.
