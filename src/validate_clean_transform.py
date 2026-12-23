
# =====================================================================
# Script Name  : validate_clean_transform.py
# Objective    : Validate, cleanse and transform pharmacy order files,
#                quarantine invalid records and load clean data.
# Created By   : Aakarshana R
# Created Date : 23/12/2026
# Modified By  : Aakarshana R
# Modified Date: 23/12/2026
# Comments     : Batch 16 Python Task 7 - Validation and Transformation
# =====================================================================


# =====================================================================
# PSEUDOCODE
# =====================================================================
# Step 1: Load configuration and initialize logging.
# Step 2: Establish database connection and initialize table.
# Step 3: Discover incoming CSV files.
# Step 4: Validate file size and required headers.
# Step 5: Read, normalize and deduplicate valid source records.
# Step 6: Quarantine invalid records and exclude cancelled orders.
# Step 7: Calculate gross and net revenue.
# Step 8: Export quarantine records and load clean records.
# Step 9: Validate database results and reconcile control totals.
# Step 10: Archive successfully processed files.
# =====================================================================


# =====================================================================
# IMPORT REQUIRED LIBRARIES
# =====================================================================

import sys
import math
import shutil
import logging
import configparser

import pandas as pd

from pathlib import Path
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.engine import URL


# =====================================================================
# PART A: CONFIGURATION, LOGGING AND TABLE INITIALIZATION
# =====================================================================

# User-defined variables for repository paths.

base_dir = Path(__file__).resolve().parent.parent

project_folder_name = base_dir.name

script_name = Path(__file__).name

config_path = base_dir / "config" / "settings.ini"


# Target database columns.

target_columns = [
    "order_id",
    "drug_code",
    "hcp_name",
    "territory",
    "vials_qty",
    "unit_price_usd",
    "rebate_pct",
    "gross_amount_usd",
    "net_amount_usd",
    "order_date",
    "order_status"
]


# ---------------------------------------------------------------------
# User-defined Function 1: load_configuration
# Objective: Read external configuration parameters.
# ---------------------------------------------------------------------

def load_configuration():

    # ConfigParser reads INI configuration files.

    config = configparser.ConfigParser(
        interpolation=None
    )

    loaded_files = config.read(
        config_path,
        encoding="utf-8"
    )

    if not loaded_files:

        raise FileNotFoundError(
            f"Configuration file not found: {config_path}"
        )

    for section in ["database", "paths", "validation"]:

        if section not in config:

            raise ValueError(
                f"Missing configuration section: {section}"
            )

    return config


# ---------------------------------------------------------------------
# User-defined Function 2: setup_logging
# Objective: Create directories and initialize unified logging.
# ---------------------------------------------------------------------

def setup_logging(config):

    incoming_dir = (
        base_dir / config["paths"]["incoming_dir"]
    )

    archive_dir = (
        base_dir / config["paths"]["archive_dir"]
    )

    rejected_dir = (
        base_dir / config["paths"]["rejected_dir"]
    )

    quarantine_csv = (
        base_dir / config["paths"]["quarantine_csv"]
    )

    log_file = (
        base_dir / config["paths"]["log_file"]
    )

    # mkdir creates missing directories.

    for directory in [

        incoming_dir,
        archive_dir,
        rejected_dir,
        quarantine_csv.parent,
        log_file.parent

    ]:

        directory.mkdir(
            parents=True,
            exist_ok=True
        )

    # FileHandler writes persistent logs.
    # StreamHandler displays logs in the terminal.
    # mode="a" appends logs across multiple executions.

    logging.basicConfig(

        level=logging.INFO,

        format="%(asctime)s | %(levelname)s | %(message)s",

        datefmt="%Y-%m-%d %H:%M:%S",

        handlers=[

            logging.FileHandler(
                log_file,
                mode="a",
                encoding="utf-8"
            ),

            logging.StreamHandler(sys.stdout)

        ],

        force=True

    )

    return log_file


# ---------------------------------------------------------------------
# User-defined Function 3: log_dataframe
# Objective: Display complete DataFrame tables in the logs.
# ---------------------------------------------------------------------

def log_dataframe(title, dataframe):

    logging.info(title)

    if dataframe.empty:

        logging.info("No records available.")

        return

    # to_string converts a DataFrame into readable text.
    # splitlines separates the table into individual lines.

    for line in dataframe.to_string(
        index=False
    ).splitlines():

        logging.info(line)


# =====================================================================
# PART B: FILE-LEVEL VALIDATION GATE
# =====================================================================


# ---------------------------------------------------------------------
# User-defined Function 4: move_file_safely
# Objective: Move files without overwriting existing destination files.
# ---------------------------------------------------------------------

def move_file_safely(file_path, destination_dir):

    destination_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    destination = destination_dir / file_path.name

    counter = 1

    # exists checks whether a destination file already exists.

    while destination.exists():

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        destination = destination_dir / (

            f"{file_path.stem}_{timestamp}_"
            f"{counter}{file_path.suffix}"

        )

        counter += 1

    # shutil.move relocates a file to another directory.

    shutil.move(
        str(file_path),
        str(destination)
    )

    logging.info(
        "File moved: %s -> %s",
        file_path.name,
        destination
    )

    return destination


# ---------------------------------------------------------------------
# User-defined Function 5: validate_file
# Objective: Validate file size and required headers.
# ---------------------------------------------------------------------

def validate_file(

    file_path,

    min_file_size_bytes,

    required_columns

):

    # stat retrieves file information.
    # st_size returns file size in bytes.

    file_size = file_path.stat().st_size

    logging.info(

        "Validating file: %s | Size: %d bytes",

        file_path.name,

        file_size

    )

    # Business Rule 1: Minimum file size.

    if file_size < min_file_size_bytes:

        return False, (

            f"Undersized payload: {file_size} bytes "
            f"< {min_file_size_bytes} bytes"

        )

    # Business Rule 2: Required header validation.

    try:

        # nrows=0 reads only the column headers.

        actual_columns = pd.read_csv(

            file_path,

            nrows=0

        ).columns

    except (
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
        UnicodeError
    ) as error:

        return False, f"Invalid CSV header: {error}"

    # Set difference identifies missing columns.

    missing_columns = (

        set(required_columns) - set(actual_columns)

    )

    if missing_columns:

        return False, (

            "Missing required columns: "
            + ", ".join(sorted(missing_columns))

        )

    return True, "File validation passed"


# ---------------------------------------------------------------------
# User-defined Function 6: read_valid_files
# Objective: Validate, reject or read incoming CSV files.
# ---------------------------------------------------------------------

def read_valid_files(

    incoming_files,

    rejected_dir,

    min_file_size_bytes,

    required_columns

):

    valid_frames = []

    processed_files = []

    rejected_file_count = 0

    for file_path in incoming_files:

        is_valid, reason = validate_file(

            file_path,

            min_file_size_bytes,

            required_columns

        )

        if not is_valid:

            logging.warning(

                "FILE REJECTED | %s | %s",

                file_path.name,

                reason

            )

            move_file_safely(

                file_path,

                rejected_dir

            )

            rejected_file_count += 1

            # continue skips the remaining logic for this file.

            continue

        logging.info(

            "FILE GATE PASSED | %s",

            file_path.name

        )

        # Read full records only after file validation passes.

        try:

            dataframe = pd.read_csv(

                file_path,

                dtype="string"

            )

        except (
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
            UnicodeError
        ) as error:

            logging.warning(

                "FILE REJECTED | %s | Invalid payload: %s",

                file_path.name,

                error

            )

            move_file_safely(
                file_path,
                rejected_dir
            )

            rejected_file_count += 1

            continue

        # Select only the required source columns.

        dataframe = dataframe[
            required_columns
        ].copy()

        logging.info(

            "Source rows read from %s: %d",

            file_path.name,

            len(dataframe)

        )

        log_dataframe(

            f"RAW SOURCE DATA - {file_path.name}:",

            dataframe

        )

        valid_frames.append(dataframe)

        processed_files.append(file_path)

    # No valid files: return an empty DataFrame.

    if not valid_frames:

        return (

            pd.DataFrame(columns=required_columns),

            processed_files,

            rejected_file_count

        )

    # concat combines all valid source DataFrames.

    source_df = pd.concat(

        valid_frames,

        ignore_index=True

    )

    return (

        source_df,

        processed_files,

        rejected_file_count

    )


# =====================================================================
# PART C: DATA CLEANSING AND TRANSFORMATION
# =====================================================================


# ---------------------------------------------------------------------
# User-defined Function 7: clean_and_transform
# Objective: Normalize text, impute rebates, parse dates and deduplicate.
# ---------------------------------------------------------------------

def clean_and_transform(source_df):

    # copy prevents modification of the original source DataFrame.

    dataframe = source_df.copy()

    text_columns = [

        "order_id",

        "drug_code",

        "hcp_name",

        "territory",

        "order_status"

    ]

    # Business Logic 1: Text normalization.

    for column in text_columns:

        dataframe[column] = (

            dataframe[column]

            .str.strip()

            .str.upper()

        )

        if (

            dataframe[column].isna().any()

            or dataframe[column].eq("").any()

        ):

            raise ValueError(
                f"Missing required text value in {column}"
            )

    logging.info(
        "Text normalization completed."
    )

    # Business Logic 2: Default rebate handling.

    rebate_values = dataframe[
        "rebate_pct"
    ].str.strip()

    missing_rebate_mask = (

        rebate_values.isna()

        | rebate_values.eq("")

    )

    missing_rebate_count = int(
        missing_rebate_mask.sum()
    )

    dataframe["rebate_pct"] = (

        rebate_values

        .replace("", pd.NA)

        .fillna("0")

    )

    logging.info(

        "Missing rebates replaced with 0.00: %d",

        missing_rebate_count

    )

    # Business Logic 3: Mixed date normalization.

    # format="mixed" supports multiple date formats.
    # dayfirst=True interprets DD/MM/YYYY correctly.

    dataframe["order_date"] = pd.to_datetime(

        dataframe["order_date"].str.strip(),

        format="mixed",

        dayfirst=True,

        errors="coerce"

    ).dt.date

    if dataframe["order_date"].isna().any():

        raise ValueError(
            "Invalid order date detected."
        )

    logging.info(
        "Mixed date normalization completed."
    )

    # Business Logic 4: Deduplication.

    before_deduplication = len(dataframe)

    duplicate_df = dataframe[

        dataframe.duplicated(

            subset=["order_id"],

            keep="last"

        )

    ].copy()

    dataframe = dataframe.drop_duplicates(

        subset=["order_id"],

        keep="last"

    ).reset_index(drop=True)

    duplicate_count = (

        before_deduplication - len(dataframe)

    )

    logging.info(

        "Duplicate records dropped: %d",

        duplicate_count

    )

    log_dataframe(

        "DUPLICATE RECORDS REMOVED:",

        duplicate_df

    )

    # Business Logic 5: Numeric type casting.

    numeric_columns = [

        "vials_qty",

        "unit_price_usd",

        "rebate_pct"

    ]

    for column in numeric_columns:

        dataframe[column] = pd.to_numeric(

            dataframe[column],

            errors="coerce"

        )

        if dataframe[column].isna().any():

            raise ValueError(
                f"Invalid numeric value in {column}"
            )

        if not dataframe[column].map(
            math.isfinite
        ).all():

            raise ValueError(
                f"Non-finite numeric value in {column}"
            )

    # Prevent fractional quantities from being silently truncated.

    if not dataframe["vials_qty"].mod(1).eq(0).all():

        raise ValueError(
            "Vial quantities must be whole numbers."
        )

    dataframe["vials_qty"] = (

        dataframe["vials_qty"].astype("int64")

    )

    dataframe["unit_price_usd"] = (

        dataframe["unit_price_usd"].astype("float64")

    )

    dataframe["rebate_pct"] = (

        dataframe["rebate_pct"].astype("float64")

    )

    logging.info(
        "Numeric type casting completed."
    )

    log_dataframe(

        "CLEANSED AND DEDUPLICATED DATA:",

        dataframe

    )

    return dataframe, duplicate_count


# =====================================================================
# PART D: ROW-LEVEL QUARANTINE RULES
# =====================================================================


# ---------------------------------------------------------------------
# User-defined Function 8: quarantine_invalid_orders
# Objective: Separate invalid quantity and rebate records.
# ---------------------------------------------------------------------

def quarantine_invalid_orders(

    dataframe,

    max_rebate_pct

):

    # Boolean masks identify rows satisfying a condition.

    mask_qty = (

        dataframe["vials_qty"] <= 0

    )

    mask_rebate = (

        (dataframe["rebate_pct"] < 0)

        | (dataframe["rebate_pct"] > max_rebate_pct)

    )

    # OR combines both business-rule failures.

    invalid_mask = mask_qty | mask_rebate

    quarantine_df = dataframe[

        invalid_mask

    ].copy()

    quarantine_df["rejection_reason"] = ""

    # loc assigns rejection reasons to matching rows.

    quarantine_df.loc[

        mask_qty.loc[quarantine_df.index],

        "rejection_reason"

    ] = "INVALID_QTY"

    quarantine_df.loc[

        mask_rebate.loc[quarantine_df.index],

        "rejection_reason"

    ] = "REBATE_OUT_OF_RANGE"

    # Preserve both reasons if a row violates both rules.

    quarantine_df.loc[

        (mask_qty & mask_rebate).loc[
            quarantine_df.index
        ],

        "rejection_reason"

    ] = "INVALID_QTY;REBATE_OUT_OF_RANGE"

    # ~ reverses a Boolean mask.

    valid_df = dataframe[

        ~invalid_mask

    ].copy()

    logging.info(

        "Invalid quantity records: %d",

        int(mask_qty.sum())

    )

    logging.info(

        "Invalid rebate records: %d",

        int(mask_rebate.sum())

    )

    logging.info(

        "Total quarantined records: %d",

        len(quarantine_df)

    )

    log_dataframe(

        "QUARANTINED ORDER RECORDS:",

        quarantine_df

    )

    return valid_df, quarantine_df


# ---------------------------------------------------------------------
# User-defined Function 9: filter_cancelled_orders
# Objective: Exclude cancelled orders from database persistence.
# ---------------------------------------------------------------------

def filter_cancelled_orders(valid_df):

    cancelled_mask = (

        valid_df["order_status"] == "CANCELLED"

    )

    cancelled_df = valid_df[

        cancelled_mask

    ].copy()

    clean_df = valid_df[

        ~cancelled_mask

    ].copy()

    cancelled_count = len(cancelled_df)

    logging.info(

        "Cancelled orders excluded: %d",

        cancelled_count

    )

    log_dataframe(

        "CANCELLED ORDER RECORDS:",

        cancelled_df

    )

    return clean_df, cancelled_count


# =====================================================================
# PART E: DERIVED METRICS, DB LOAD, ARCHIVING AND RECONCILIATION
# =====================================================================


# ---------------------------------------------------------------------
# User-defined Function 10: calculate_revenue
# Objective: Calculate commercial gross and net revenue.
# ---------------------------------------------------------------------

def calculate_revenue(clean_df):

    dataframe = clean_df.copy()

    # Gross amount = Quantity * Unit price.

    dataframe["gross_amount_usd"] = (

        dataframe["vials_qty"]

        * dataframe["unit_price_usd"]

    ).round(2)

    # Net amount = Gross amount after rebate deduction.

    dataframe["net_amount_usd"] = (

        dataframe["gross_amount_usd"]

        * (1 - dataframe["rebate_pct"] / 100)

    ).round(2)

    # Arrange columns according to the database schema.

    dataframe = dataframe[
        target_columns
    ].copy()

    log_dataframe(

        "FINAL CLEAN PHARMACY ORDERS:",

        dataframe

    )

    logging.info(

        "Total gross revenue: %.2f USD",

        dataframe["gross_amount_usd"].sum()

    )

    logging.info(

        "Total net revenue: %.2f USD",

        dataframe["net_amount_usd"].sum()

    )

    return dataframe


# ---------------------------------------------------------------------
# User-defined Function 11: export_quarantine
# Objective: Save invalid records with descriptive rejection reasons.
# ---------------------------------------------------------------------

def export_quarantine(

    quarantine_df,

    quarantine_csv

):

    quarantine_csv.parent.mkdir(

        parents=True,

        exist_ok=True

    )

    # to_csv exports DataFrame records into a CSV file.

    quarantine_df.to_csv(

        quarantine_csv,

        index=False,

        encoding="utf-8",

        float_format="%.2f"

    )

    # Verify the number of exported records.

    exported_df = pd.read_csv(quarantine_csv)

    if len(exported_df) != len(quarantine_df):

        raise RuntimeError(
            "Quarantine CSV record count mismatch."
        )

    logging.info(

        "Quarantine CSV exported: %s",

        quarantine_csv

    )

    logging.info(

        "Quarantine records exported: %d",

        len(quarantine_df)

    )


# ---------------------------------------------------------------------
# User-defined Function 12: persist_clean_orders
# Objective: Perform idempotent database loading.
# ---------------------------------------------------------------------

def persist_clean_orders(conn, clean_df):

    # TRUNCATE removes previous staging records.

    conn.exec_driver_sql(

        "TRUNCATE TABLE stg_clean_pharmacy_orders"

    )

    logging.info(
        "Previous staging records cleared."
    )

    # to_sql inserts clean DataFrame records into PostgreSQL.

    if not clean_df.empty:

        clean_df.to_sql(

            name="stg_clean_pharmacy_orders",

            con=conn,

            if_exists="append",

            index=False,

            method="multi"

        )

    logging.info(

        "Clean records inserted: %d",

        len(clean_df)

    )


# ---------------------------------------------------------------------
# User-defined Function 13: reconcile_and_validate
# Objective: Verify database results and exact control totals.
# ---------------------------------------------------------------------

def reconcile_and_validate(

    conn,

    source_rows,

    clean_df,

    quarantine_df,

    duplicate_count,

    cancelled_count

):

    loaded_rows = len(clean_df)

    quarantined_rows = len(quarantine_df)

    # Exact mathematical reconciliation.

    accounted_rows = (

        loaded_rows

        + quarantined_rows

        + duplicate_count

        + cancelled_count

    )

    if source_rows != accounted_rows:

        raise RuntimeError(

            f"Reconciliation failed: "
            f"{source_rows} != {accounted_rows}"

        )

    logging.info(

        "RECONCILIATION: %d = %d + %d + %d + %d | BALANCED",

        source_rows,

        loaded_rows,

        quarantined_rows,

        duplicate_count,

        cancelled_count

    )

    # Retrieve actual database records.

    database_df = pd.read_sql_query(

        """
        SELECT *
        FROM stg_clean_pharmacy_orders
        ORDER BY order_id
        """,

        con=conn

    )

    if len(database_df) != loaded_rows:

        raise RuntimeError(
            "Database record count mismatch."
        )

    # Arrange both DataFrames in identical order.

    expected_df = clean_df.sort_values(

        "order_id"

    ).reset_index(drop=True)

    actual_df = database_df[

        target_columns

    ].reset_index(drop=True)

    # Standardize date representation before comparison.

    expected_df["order_date"] = pd.to_datetime(

        expected_df["order_date"]

    ).dt.date

    actual_df["order_date"] = pd.to_datetime(

        actual_df["order_date"]

    ).dt.date

    # Verify every loaded field against the original clean data.

    pd.testing.assert_frame_equal(

        expected_df,

        actual_df,

        check_dtype=False,

        check_exact=False,

        rtol=0,

        atol=0.000001

    )

    log_dataframe(

        "FINAL DATABASE RECORDS:",

        database_df

    )

    # Retrieve database revenue totals.

    revenue_summary = pd.read_sql_query(

        """
        SELECT
            COUNT(*) AS loaded_rows,
            COALESCE(SUM(vials_qty), 0) AS total_vials,
            COALESCE(SUM(gross_amount_usd), 0)
                AS total_gross_revenue,
            COALESCE(SUM(net_amount_usd), 0)
                AS total_net_revenue
        FROM stg_clean_pharmacy_orders
        """,

        con=conn

    )

    log_dataframe(

        "DATABASE REVENUE SUMMARY:",

        revenue_summary

    )

    # Generate control-total summary.

    reconciliation_summary = pd.DataFrame({

        "metric": [

            "Total incoming rows processed",

            "Clean rows loaded",

            "Quarantined rows",

            "Duplicate rows dropped",

            "Cancelled rows excluded",

            "Total accounted rows"

        ],

        "count": [

            source_rows,

            loaded_rows,

            quarantined_rows,

            duplicate_count,

            cancelled_count,

            accounted_rows

        ]

    })

    log_dataframe(

        "CONTROL TOTAL RECONCILIATION SUMMARY:",

        reconciliation_summary

    )

    logging.info(
        "Database validation and reconciliation successful."
    )


# =====================================================================
# MAIN EXECUTION FUNCTION
# =====================================================================


# ---------------------------------------------------------------------
# User-defined Function 14: main
# Objective: Control the complete validation and transformation pipeline.
# ---------------------------------------------------------------------

def main():

    engine = None

    current_step = 1

    start_time = datetime.now().strftime(

        "%d/%m/%Y %H:%M:%S"

    )

    # Temporary logging for configuration startup errors.

    logging.basicConfig(

        level=logging.INFO,

        format="%(asctime)s | %(levelname)s | %(message)s",

        datefmt="%Y-%m-%d %H:%M:%S",

        stream=sys.stdout

    )

    try:

        # =============================================================
        # STEP 1: CONFIGURATION AND LOGGING
        # =============================================================

        config = load_configuration()

        log_file = setup_logging(config)

        logging.info("=" * 100)

        logging.info(

            "Project: %s",

            project_folder_name

        )

        logging.info(

            "%s started at %s",

            script_name,

            start_time

        )

        logging.info(
            "step_1: Configuration loading started."
        )

        db_host = config["database"]["host"]

        db_port = config.getint(
            "database",
            "port"
        )

        db_name = config["database"]["dbname"]

        db_user = config["database"]["user"]

        db_password = config["database"]["password"]

        incoming_dir = (

            base_dir / config["paths"]["incoming_dir"]

        )

        archive_dir = (

            base_dir / config["paths"]["archive_dir"]

        )

        rejected_dir = (

            base_dir / config["paths"]["rejected_dir"]

        )

        quarantine_csv = (

            base_dir / config["paths"]["quarantine_csv"]

        )

        sql_init_file = (

            base_dir / config["paths"]["sql_init_file"]

        )

        min_file_size_bytes = config.getint(

            "validation",

            "min_file_size_bytes"

        )

        max_rebate_pct = config.getfloat(

            "validation",

            "max_rebate_pct"

        )

        required_columns = [

            column.strip()

            for column in config["validation"][
                "required_columns"
            ].split(",")

            if column.strip()

        ]

        if min_file_size_bytes <= 0:

            raise ValueError(
                "Minimum file size must be positive."
            )

        if not (

            math.isfinite(max_rebate_pct)

            and 0 <= max_rebate_pct <= 100

        ):

            raise ValueError(
                "Invalid maximum rebate configuration."
            )

        if not required_columns:

            raise ValueError(
                "Required columns configuration is empty."
            )

        logging.info(

            "step_1 completed: Configuration loaded from %s",

            config_path

        )

        logging.info(

            "Minimum file size: %d bytes",

            min_file_size_bytes

        )

        logging.info(

            "Maximum rebate: %.2f percent",

            max_rebate_pct

        )

        logging.info(

            "Log file: %s",

            log_file

        )

        # =============================================================
        # STEP 2: DATABASE CONNECTION AND SCHEMA INITIALIZATION
        # =============================================================

        current_step = 2

        logging.info(
            "step_2: Database initialization started."
        )

        database_url = URL.create(

            drivername="postgresql+psycopg2",

            username=db_user,

            password=db_password,

            host=db_host,

            port=db_port,

            database=db_name

        )

        engine = create_engine(database_url)

        sql_script = sql_init_file.read_text(

            encoding="utf-8"

        )

        if not sql_script.strip():

            raise ValueError(
                "SQL initialization file is empty."
            )

        with engine.begin() as conn:

            conn.exec_driver_sql("SELECT 1")

            conn.exec_driver_sql(sql_script)

        logging.info(

            "step_2 completed: Connected to %s and initialized table.",

            db_name

        )

        # =============================================================
        # STEP 3: INCOMING FILE DISCOVERY
        # =============================================================

        current_step = 3

        logging.info(
            "step_3: Incoming file discovery started."
        )

        # glob finds all files matching the CSV pattern.

        incoming_files = sorted(

            path

            for path in incoming_dir.glob("*.csv")

            if path.is_file()

        )

        logging.info(

            "Incoming CSV files discovered: %d",

            len(incoming_files)

        )

        if not incoming_files:

            logging.info(

                "No incoming files available. "
                "Existing database and quarantine output preserved."

            )

            return 0

        logging.info(
            "step_3 completed: Incoming files discovered."
        )

        # =============================================================
        # STEP 4: FILE-LEVEL VALIDATION
        # =============================================================

        current_step = 4

        logging.info(
            "step_4: File-level validation started."
        )

        source_df, processed_files, rejected_file_count = (

            read_valid_files(

                incoming_files,

                rejected_dir,

                min_file_size_bytes,

                required_columns

            )

        )

        logging.info(

            "Files passed validation: %d",

            len(processed_files)

        )

        logging.info(

            "Files rejected: %d",

            rejected_file_count

        )

        logging.info(
            "step_4 completed: File-level validation finished."
        )

        if source_df.empty:

            logging.warning(

                "No source records available. "
                "Existing database and quarantine output preserved."

            )

            return 0

        source_rows = len(source_df)

        # =============================================================
        # STEP 5: DATA CLEANSING AND DEDUPLICATION
        # =============================================================

        current_step = 5

        logging.info(
            "step_5: Data cleansing started."
        )

        cleansed_df, duplicate_count = (

            clean_and_transform(source_df)

        )

        logging.info(
            "step_5 completed: Data cleansing finished."
        )

        # =============================================================
        # STEP 6: QUARANTINE AND CANCELLATION FILTERING
        # =============================================================

        current_step = 6

        logging.info(
            "step_6: Business-rule validation started."
        )

        valid_df, quarantine_df = (

            quarantine_invalid_orders(

                cleansed_df,

                max_rebate_pct

            )

        )

        clean_df, cancelled_count = (

            filter_cancelled_orders(valid_df)

        )

        logging.info(
            "step_6 completed: Business-rule validation finished."
        )

        # =============================================================
        # STEP 7: REVENUE CALCULATION
        # =============================================================

        current_step = 7

        logging.info(
            "step_7: Revenue calculation started."
        )

        clean_df = calculate_revenue(clean_df)

        logging.info(
            "step_7 completed: Revenue calculation finished."
        )

        # =============================================================
        # STEP 8: QUARANTINE EXPORT AND DATABASE LOADING
        # =============================================================

        current_step = 8

        logging.info(
            "step_8: CSV export and database loading started."
        )

        export_quarantine(

            quarantine_df,

            quarantine_csv

        )

        # Atomic database transaction.

        with engine.begin() as conn:

            persist_clean_orders(

                conn,

                clean_df

            )

            logging.info(

                "step_8 completed: Clean records inserted "
                "within transaction."

            )

            # =========================================================
            # STEP 9: RECONCILIATION AND VALIDATION
            # =========================================================

            current_step = 9

            logging.info(
                "step_9: Reconciliation started."
            )

            reconcile_and_validate(

                conn,

                source_rows,

                clean_df,

                quarantine_df,

                duplicate_count,

                cancelled_count

            )

        logging.info(

            "step_9 completed: Validation successful "
            "and database transaction committed."

        )

        # =============================================================
        # STEP 10: SAFE FILE ARCHIVING
        # =============================================================

        current_step = 10

        logging.info(
            "step_10: File archiving started."
        )

        archived_count = 0

        for file_path in processed_files:

            move_file_safely(

                file_path,

                archive_dir

            )

            archived_count += 1

        file_summary = pd.DataFrame({

            "metric": [

                "Incoming files discovered",

                "Files rejected",

                "Files archived"

            ],

            "count": [

                len(incoming_files),

                rejected_file_count,

                archived_count

            ]

        })

        log_dataframe(

            "FILE ROUTING SUMMARY:",

            file_summary

        )

        logging.info(

            "step_10 completed: %d files archived.",

            archived_count

        )

        return 0

    except Exception as error:

        logging.error(

            "step_%d failed: %s",

            current_step,

            error

        )

        if current_step in [8, 9]:

            logging.error(

                "Loading or validation failed. "
                "Check database transaction and quarantine CSV."

            )

        if current_step == 10:

            logging.error(

                "Database already committed, but archiving "
                "did not complete. Inspect file locations "
                "before retrying."

            )

        logging.error(

            "%s failed at %s",

            script_name,

            datetime.now().strftime(
                "%d/%m/%Y %H:%M:%S"
            )

        )

        return 1

    finally:

        if engine is not None:

            engine.dispose()


# =====================================================================
# SCRIPT ENTRY POINT
# =====================================================================

if __name__ == "__main__":

    exit_code = main()

    if exit_code == 0:

        logging.info(

            "%s completed successfully at %s",

            script_name,

            datetime.now().strftime(
                "%d/%m/%Y %H:%M:%S"
            )

        )

    logging.info("=" * 100)

    sys.exit(exit_code)
