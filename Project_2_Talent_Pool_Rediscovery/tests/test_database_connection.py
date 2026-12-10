from src.database import (
    DATABASE_PATH,
    get_db_connection
)


def test_database_connection():

    print("Database path:", DATABASE_PATH)

    with get_db_connection() as connection:

        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            ORDER BY name
        """).fetchall()

        print("\nDatabase tables:")

        for table in tables:
            print(table["name"])

        candidate_count = connection.execute(
            "SELECT COUNT(*) FROM candidates"
        ).fetchone()[0]

        job_count = connection.execute(
            "SELECT COUNT(*) FROM jobs"
        ).fetchone()[0]

        print("\nCandidate count:", candidate_count)
        print("Job count:", job_count)

    print("\nShared database connection successful!")


if __name__ == "__main__":
    test_database_connection()