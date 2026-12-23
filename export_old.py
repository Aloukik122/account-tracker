"""Run on your own computer:  python3 export_old.py ~/InstituteAccounts/accounts.db
Creates old-entries.json. Load it in the online app under 'Restore / import'."""
import sys, json, sqlite3, pathlib
if len(sys.argv) != 2:
    raise SystemExit(__doc__)
con = sqlite3.connect(pathlib.Path(sys.argv[1]).resolve().as_uri() + "?mode=ro", uri=True)
con.row_factory = sqlite3.Row
rows = con.execute("""SELECT 'local-'||e.id AS id,e.type,e.date,e.paise/100.0 AS amount,e.category,e.party,e.mode,e.ref,
  e.note,u.username AS by FROM entries e LEFT JOIN users u ON u.id=e.user_id WHERE e.deleted=0""").fetchall()
with open("old-entries.json", "w", encoding="utf-8") as f:
    json.dump({"entries": [dict(r) for r in rows]}, f)
print(len(rows), "entries saved to old-entries.json")
