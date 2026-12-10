import sqlite3
from pathlib import Path

DB_PATH = Path(
    "Project_1_Bulk_Application_Processing/"
    "Recruitment_Accelerator/data/recruitment.db"
)

connection = sqlite3.connect(
    f"{DB_PATH.resolve().as_uri()}?mode=ro",
    uri=True
)

connection.row_factory = sqlite3.Row

cursor = connection.cursor()

cursor.execute("""
    SELECT *
    FROM candidates
    LIMIT 10
""")

candidates = cursor.fetchall()

for candidate in candidates:

    print("\n" + "=" * 60)

    for key in candidate.keys():

        print(
            f"{key}: {candidate[key]}"
        )

connection.close()