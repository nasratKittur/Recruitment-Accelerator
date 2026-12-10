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
    FROM jobs
""")

jobs = cursor.fetchall()

for job in jobs:

    print("\n" + "=" * 60)

    for key in job.keys():

        print(f"{key}: {job[key]}")

connection.close()