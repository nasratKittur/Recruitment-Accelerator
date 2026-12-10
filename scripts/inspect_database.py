import sqlite3
from pathlib import Path

# Database location
DB_PATH = Path(
    "Project_1_Bulk_Application_Processing/"
    "Recruitment_Accelerator/data/recruitment.db"
)

if not DB_PATH.exists():
    raise FileNotFoundError(
        f"Database not found: {DB_PATH.resolve()}"
    )

# Open database in read-only mode
connection = sqlite3.connect(
    f"{DB_PATH.resolve().as_uri()}?mode=ro",
    uri=True
)

cursor = connection.cursor()

print("\n========== DATABASE ANALYSIS ==========")

# 1. Get all tables
cursor.execute("""
    SELECT name
    FROM sqlite_master
    WHERE type = 'table'
    ORDER BY name
""")

tables = [
    row[0] for row in cursor.fetchall()
]

print("\nDATABASE TABLES:")

for table in tables:

    print("\n" + "=" * 60)
    print(f"TABLE: {table}")

    # 2. Get table structure
    cursor.execute(
        f'PRAGMA table_info("{table}")'
    )

    columns = cursor.fetchall()

    print("\nCOLUMNS:")

    for column in columns:

        print({
            "name": column[1],
            "type": column[2],
            "not_null": column[3],
            "default": column[4],
            "primary_key": column[5]
        })

    # 3. Get record count
    cursor.execute(
        f'SELECT COUNT(*) FROM "{table}"'
    )

    count = cursor.fetchone()[0]

    print("\nTOTAL RECORDS:", count)

    # 4. Get foreign keys
    cursor.execute(
        f'PRAGMA foreign_key_list("{table}")'
    )

    foreign_keys = cursor.fetchall()

    print("\nFOREIGN KEYS:")

    for fk in foreign_keys:
        print(fk)

    # 5. Get indexes
    cursor.execute(
        f'PRAGMA index_list("{table}")'
    )

    indexes = cursor.fetchall()

    print("\nINDEXES:")

    for index in indexes:
        print(index)

print("\n========== ANALYSIS COMPLETED ==========")

connection.close()