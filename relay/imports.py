"""Bounded CSV import, with the same preview and commit validation path."""
import csv
import io

from .engine import process


def preview_csv(content, store, policy=None):
    try:
        reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")), strict=True)
        if reader.fieldnames is None or "text" not in reader.fieldnames:
            raise ValueError("The CSV needs a 'text' column. Optional: 'source' (Website, Email, Manual).")
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("Duplicate column names are not supported.")
        rows, seen = [], set()
        for index, row in enumerate(reader, start=2):
            if len(rows) >= 100:
                raise ValueError("Import at most 100 rows at a time.")
            text = (row.get("text") or "").strip()
            source = (row.get("source") or "Manual").strip()
            errors = []
            if not 10 <= len(text) <= 12000:
                errors.append("Enquiry text must contain 10–12,000 characters.")
            if source not in {"Website", "Email", "Manual"}:
                errors.append("Source must be Website, Email, or Manual.")
            if None in row:
                errors.append("Extra CSV cells found; check quotation marks and delimiters.")
            fingerprint = store.fingerprint(text)
            duplicate = fingerprint in seen or store.find_duplicate(text) is not None
            seen.add(fingerprint)
            result = process(text, policy=policy) if not errors and not duplicate else None
            rows.append({"row": index, "text": text, "source": source, "errors": errors, "duplicate": duplicate,
                         "score": result["qualification"]["score"] if result else None,
                         "service": result["facts"]["service"]["value"] if result and result["facts"]["service"] else None})
    except csv.Error as exc:
        raise ValueError("CSV could not be read. Check quotation marks and line breaks.") from exc
    if not rows:
        raise ValueError("The CSV has no enquiry rows.")
    return {"rows": rows, "ready": sum(not r["errors"] and not r["duplicate"] for r in rows),
            "duplicates": sum(r["duplicate"] for r in rows), "invalid": sum(bool(r["errors"]) for r in rows)}
