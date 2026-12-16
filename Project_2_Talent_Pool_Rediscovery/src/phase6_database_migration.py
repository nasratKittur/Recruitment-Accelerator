from src.database import get_connection


def migrate_database():

    conn = get_connection()

    try:
        cursor = conn.cursor()

        # ------------------------------------------------
        # 1. Add record_type
        # ------------------------------------------------

        columns = {
            row["name"]
            for row in cursor.execute(
                "PRAGMA table_info(applications)"
            ).fetchall()
        }

        if "record_type" not in columns:
            cursor.execute("""
                ALTER TABLE applications
                ADD COLUMN record_type TEXT
                NOT NULL DEFAULT 'FORMAL_APPLICATION'
            """)

            print("Added record_type column.")

        else:
            print("record_type already exists.")

        # ------------------------------------------------
        # 2. Create unique index for talent pool matches
        # ------------------------------------------------

        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            uq_talent_pool_candidate_job
            ON applications(candidate_id, job_id)
            WHERE record_type = 'TALENT_POOL_MATCH'
        """)

        print("Talent pool duplicate prevention enabled.")

        # ------------------------------------------------
        # 3. Commit
        # ------------------------------------------------

        conn.commit()

        print("\nPhase 6 database migration completed.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    migrate_database()