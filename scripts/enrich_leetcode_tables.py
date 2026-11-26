"""
Enrich SQLBank questions with LeetCode-style ASCII tables and populate sample_data.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sqlite3
import sys
from collections import OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLATFORM_ROOT = HERE.parent
EXTRACTION_ROOT = PLATFORM_ROOT.parent / "sql_extraction"
QUESTIONS_DIR = EXTRACTION_ROOT / "data" / "questions"
DATASETS_DIR = EXTRACTION_ROOT / "data" / "datasets"

sys.path.insert(0, str(PLATFORM_ROOT))
from sqlbank.execution import _repair_corpus_setup_sql, _split_setup_script

INSERT_HEAD = re.compile(r"INSERT\s+INTO\s+[`\"]?([A-Za-z_]\w*)[`\"]?\s*(\(([^)]*)\))?\s*VALUES", re.I | re.S)


def split_tuples(vals_blob: str) -> list[str]:
    tuples, depth, buf, inq, q = [], 0, "", False, ""
    for ch in vals_blob:
        if inq:
            buf += ch
            if ch == q:
                inq = False
            continue
        if ch in "'\"":
            inq = True
            q = ch
            buf += ch
            continue
        if ch == "(":
            depth += 1
            if depth == 1:
                buf = ""
                continue
        if ch == ")":
            depth -= 1
            if depth == 0:
                tuples.append(buf)
                buf = ""
                continue
        if depth >= 1:
            buf += ch
    return tuples


def split_fields(t: str) -> list[any]:
    fields, buf, inq, q = [], "", False, ""
    for ch in t:
        if inq:
            if ch == q:
                inq = False
            else:
                buf += ch
            continue
        if ch in "'\"":
            inq = True
            q = ch
            continue
        if ch == ",":
            fields.append(buf.strip())
            buf = ""
            continue
        buf += ch
    fields.append(buf.strip())
    out = []
    for f in fields:
        s = f.strip()
        if s.upper() == "NULL":
            out.append(None)
        elif re.fullmatch(r"-?\d+", s):
            out.append(int(s))
        elif re.fullmatch(r"-?\d+\.\d+", s):
            out.append(float(s))
        else:
            out.append(s)
    return out


def parse_sample_data(inserts: list[str], tables_meta: list[dict] | None = None) -> OrderedDict:
    data = OrderedDict()
    col_lookup = {}
    if tables_meta:
        for t in tables_meta:
            tname = t.get("table_name", "")
            col_lookup[tname.lower()] = [c.get("name") for c in t.get("columns", [])]

    for ins in inserts:
        mh = INSERT_HEAD.search(ins)
        if not mh:
            continue
        tname = mh.group(1)
        cols = [c.strip().strip('`"') for c in mh.group(3).split(",")] if mh.group(3) else col_lookup.get(tname.lower())
        vals_blob = ins[mh.end():]
        rows = []
        for t in split_tuples(vals_blob):
            fields = split_fields(t)
            if cols and len(cols) == len(fields):
                rows.append(OrderedDict(zip(cols, fields)))
            elif cols and len(cols) > len(fields):
                # partial columns provided
                row_dict = OrderedDict(zip(cols[:len(fields)], fields))
                rows.append(row_dict)
            else:
                rows.append(fields)
        if rows:
            data.setdefault(tname, []).extend(rows)
    return data


def format_ascii_table(headers: list[str], rows: list[list[any]]) -> str:
    """Formats headers and rows into LeetCode-style ASCII box grid."""
    if not headers:
        return ""
    widths = [len(str(h)) for h in headers]
    for r in rows:
        for i, val in enumerate(r):
            val_str = "NULL" if val is None else str(val).replace("\n", " ").replace("\r", "")
            if i < len(widths):
                widths[i] = max(widths[i], len(val_str))
            else:
                widths.append(len(val_str))

    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    lines = [sep]
    header_line = "|" + "|".join(f" {str(h):<{widths[i]}} " for i, h in enumerate(headers)) + "|"
    lines.append(header_line)
    lines.append(sep)

    for r in rows:
        row_cells = []
        for i in range(len(headers)):
            val = r[i] if i < len(r) else None
            val_str = "NULL" if val is None else str(val).replace("\n", " ").replace("\r", "")
            row_cells.append(f" {val_str:<{widths[i]}} ")
        lines.append("|" + "|".join(row_cells) + "|")
    lines.append(sep)
    return "\n".join(lines)


def relax_schema_sql(sql: str) -> str:
    """Relaxes primary key, unique, check, and foreign key constraints for safe in-memory load."""
    sql = _repair_corpus_setup_sql(sql)
    sql = re.sub(r"\bPRIMARY\s+KEY\b", "", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bUNIQUE\b", "", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bCHECK\s*\([^)]*\)", "", sql, flags=re.IGNORECASE)
    sql = re.sub(r"\bFOREIGN\s+KEY\s*\([^)]*\)\s*REFERENCES\s*\w+\s*\([^)]*\)", "", sql, flags=re.IGNORECASE)
    return sql


def extract_sample_data(rec: dict, dataset_files: dict) -> dict:
    """Extract or return structured sample_data dict {table_name: [{col: val}, ...]}."""
    did = rec.get("dataset_id")
    if did and did in dataset_files:
        f_data = dataset_files[did].get("sample_data")
        if f_data and any(f_data.values()):
            return f_data

    existing = rec.get("sample_data")
    if existing and any(existing.values()):
        return existing

    schema = rec.get("normalized_schema_sql") or rec.get("schema_sql")
    data = rec.get("normalized_sample_data_sql") or rec.get("sample_data_sql")
    if not schema or not data:
        return {}

    sample_data = {}
    tables_meta = rec.get("tables") or []
    # Method 1: In-memory SQLite with relaxed schema
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(relax_schema_sql(schema))
        conn.executescript(_repair_corpus_setup_sql(data))
        for t in tables_meta:
            tname = t.get("table_name")
            if not tname:
                continue
            try:
                cur = conn.execute(f'SELECT * FROM "{tname}"')
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                if rows:
                    sample_data[tname] = [dict(zip(cols, r)) for r in rows]
            except Exception:
                pass
    except Exception:
        pass

    # Method 2: Fallback to SQL INSERT statement parser with table column mapping
    if not sample_data:
        statements = _split_setup_script(data)
        parsed = parse_sample_data(statements, tables_meta)
        for tname, rows in parsed.items():
            if rows:
                dict_rows = []
                for r in rows:
                    if isinstance(r, dict):
                        dict_rows.append(dict(r))
                    elif isinstance(r, (list, tuple)):
                        dict_rows.append({f"col_{i}": v for i, v in enumerate(r)})
                sample_data[tname] = dict_rows

    return sample_data


def generate_leetcode_table_block(tables: list[dict], sample_data: dict) -> str:
    """Generates LeetCode-style schema and sample data ASCII tables."""
    if not tables:
        return ""

    # Deduplicate tables by lowercase name
    seen_tables = set()
    unique_tables = []
    for t in tables:
        tname = t.get("table_name")
        if not tname:
            continue
        low = tname.lower()
        if low not in seen_tables:
            seen_tables.add(low)
            unique_tables.append(t)

    schema_blocks = []
    input_blocks = []

    for t in unique_tables:
        tname = t.get("table_name")
        cols = t.get("columns") or []
        if not tname or not cols:
            continue

        # Schema table
        schema_headers = ["Column Name", "Type"]
        schema_rows = []
        pk_cols = []
        for c in cols:
            col_name = c.get("name", "")
            col_type = (c.get("type") or "varchar").lower()
            schema_rows.append([col_name, col_type])
            if c.get("primary_key"):
                pk_cols.append(col_name)

        schema_ascii = format_ascii_table(schema_headers, schema_rows)
        desc_line = f"Table: {tname}\n\n{schema_ascii}"
        if pk_cols:
            if len(pk_cols) == 1:
                desc_line += f"\n{pk_cols[0]} is the primary key (column with unique values) for this table."
            else:
                desc_line += f"\n({', '.join(pk_cols)}) is the primary key (combination of columns with unique values) for this table."
        schema_blocks.append(desc_line)

        # Input sample data table
        rows_data = sample_data.get(tname) or []
        # Case-insensitive lookup fallback for table name
        if not rows_data:
            for k, v in sample_data.items():
                if k.lower() == tname.lower():
                    rows_data = v
                    break

        if rows_data:
            col_names = [c.get("name") for c in cols]
            # Convert dict rows to ordered list matching column order
            data_rows = []
            for r in rows_data[:20]: # show up to 20 representative rows
                if isinstance(r, dict):
                    row_vals = [r.get(c_name) for c_name in col_names]
                elif isinstance(r, (list, tuple)):
                    row_vals = list(r)
                else:
                    row_vals = [r]
                data_rows.append(row_vals)

            data_ascii = format_ascii_table(col_names, data_rows)
            input_blocks.append(f"{tname} table:\n{data_ascii}")

    out_parts = []
    if schema_blocks:
        out_parts.append("\n\n".join(schema_blocks))

    if input_blocks:
        out_parts.append("Example 1:\n\nInput:\n" + "\n\n".join(input_blocks))

    return "\n\n".join(out_parts)


def enrich_question(rec: dict, dataset_files: dict) -> tuple[dict, bool]:
    """Enriches a single question with sample_data and LeetCode-style problem statement."""
    modified = False
    sample_data = extract_sample_data(rec, dataset_files)

    # 1. Update sample_data in record if we extracted rows and it was previously empty
    if sample_data and not rec.get("sample_data"):
        rec["sample_data"] = sample_data
        modified = True

    # 2. Get tables
    tables = rec.get("tables") or []
    did = rec.get("dataset_id")
    if not tables and did and did in dataset_files:
        tables = dataset_files[did].get("tables") or []

    # If no tables exist, nothing to format for LeetCode tables (e.g. conceptual/table-less)
    if not tables:
        return rec, modified

    # 3. Check if LeetCode table already exists in question text
    q_text = rec.get("question") or ""
    # Strip any previously appended LeetCode table block if re-running
    if "\n\nTable: " in q_text:
        q_text = q_text.split("\n\nTable: ")[0].strip()

    leetcode_block = generate_leetcode_table_block(tables, sample_data)
    if leetcode_block:
        new_q_text = f"{q_text}\n\n{leetcode_block}"
        if new_q_text != rec.get("question"):
            rec["question"] = new_q_text
            modified = True
    return rec, modified


def main():
    dataset_files = {}
    for p in DATASETS_DIR.glob("*.json"):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
            dataset_files[d.get("dataset_id") or p.stem] = d

    total_questions = 0
    total_modified = 0
    total_sample_data_added = 0
    total_leetcode_tables_added = 0

    question_files = sorted(QUESTIONS_DIR.glob("questions-*.json"))
    for qf in question_files:
        with open(qf, "r", encoding="utf-8") as f:
            records = json.load(f)

        file_modified = False
        for rec in records:
            total_questions += 1
            had_sample_data = bool(rec.get("sample_data"))
            had_table = "Table: " in (rec.get("question") or "")

            enriched, mod = enrich_question(rec, dataset_files)
            if mod:
                file_modified = True
                total_modified += 1
                if not had_sample_data and rec.get("sample_data"):
                    total_sample_data_added += 1
                if not had_table and "Table: " in (rec.get("question") or ""):
                    total_leetcode_tables_added += 1

        if file_modified:
            with open(qf, "w", encoding="utf-8") as f:
                json.dump(records, f, indent=2, ensure_ascii=False)
            print(f"Updated {qf.name}")

    print("\n=== Enrichment Summary ===")
    print(f"Total questions processed: {total_questions}")
    print(f"Total records updated: {total_modified}")
    print(f"Sample data populated: {total_sample_data_added}")
    print(f"LeetCode table blocks added: {total_leetcode_tables_added}")


if __name__ == "__main__":
    main()
