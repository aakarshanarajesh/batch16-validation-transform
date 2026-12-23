# Batch 16 – Source File Validation, Cleansing & Transformation

## Project Overview

A configuration-driven Python pipeline that validates, cleanses and transforms pharmaceutical order CSV files before loading clean records into PostgreSQL.

## Business Objective

Regional pharmaceutical distributors provide daily order files that may contain corrupted payloads, missing headers, inconsistent text, duplicate orders, invalid quantities and incorrect rebate percentages.

This application improves data quality through file-level validation, row-level quarantine, commercial revenue calculations and mathematical control-total reconciliation.

## Technologies Used

- Python 3.10+
- Pandas
- PostgreSQL
- SQLAlchemy
- ConfigParser
- Pathlib
- Shutil
- Python Logging
- Git and GitHub

## Functional Implementation

### Part A – Configuration and Logging

- External database credentials and business parameters.
- Directory initialization.
- Unified terminal and persistent file logging.
- SQL schema initialization.

### Part B – File-Level Validation

- Incoming CSV discovery.
- Minimum file size validation.
- Header-only schema inspection.
- Corrupted file rejection and safe file movement.

### Part C – Data Cleansing

- Uppercase text normalization.
- Whitespace trimming.
- Missing rebate imputation.
- Mixed date parsing.
- Deduplication with keep="last".
- Strict numeric type casting.

### Part D – Row-Level Quarantine

- Invalid quantity detection.
- Rebate range validation.
- Descriptive rejection reasons.
- Cancellation filtering.

### Part E – Persistence and Reconciliation

- Gross and net revenue calculation.
- Quarantine CSV export.
- Idempotent PostgreSQL loading.
- Atomic database transactions.
- Field-level validation.
- Control-total reconciliation.
- Safe archiving of processed files.

## Setup Instructions

1. Install dependencies using `python -m pip install -r requirements.txt`.
2. Copy `config/settings.example.ini` to `config/settings.ini`.
3. Update PostgreSQL credentials.
4. Ensure the configured database exists.
5. Place the sample CSV files inside `data/incoming/`.
6. Execute `python src/validate_clean_transform.py`.

## Expected Results

| Metric | Value |
|---|---:|
| Incoming files | 2 |
| Rejected files | 1 |
| Archived files | 1 |
| Source rows | 7 |
| Clean database rows | 3 |
| Quarantined rows | 2 |
| Duplicate rows | 1 |
| Cancelled rows | 1 |
| Total gross revenue | USD 19,600.00 |
| Total net revenue | USD 18,460.00 |

## Control Reconciliation

Source rows = Loaded rows + Quarantined rows + Duplicate rows + Cancelled rows

7 = 3 + 2 + 1 + 1

Reconciliation status: BALANCED

## Output Locations

- Database table: `stg_clean_pharmacy_orders`
- Quarantine CSV: `output/quarantined_orders.csv`
- Log file: `logs/validation_transform.log`
- Archived files: `data/archive/`
- Rejected files: `data/rejected/`

## Rerunning the Pipeline

Successfully processed source files are moved out of the incoming folder. Restore the original sample files before testing idempotent reloading.

An execution with no incoming records preserves the existing database and quarantine output.

## Engineering Standards

- External configuration management.
- Modular user-defined functions.
- Defensive file validation.
- Descriptive quarantine reasons.
- Atomic database loading.
- Persistent timestamped logging.
- No console print statements.
- Database credentials excluded from version control.

## Git Branch

`feature/file-validation-transform`

## Author

Aakarshana R

Batch 16 – Python Pre-Engagement Training

Task 7 – Source File Validation, Cleansing & Transformation