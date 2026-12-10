import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
ACCELERATOR_DIR = PROJECT_ROOT / "Recruitment_Accelerator"

# Make config.settings and Recruitment_Accelerator importable
sys.path.insert(0, str(ACCELERATOR_DIR))
sys.path.insert(0, str(PROJECT_ROOT))

print("Project root:", PROJECT_ROOT)
print("Accelerator directory:", ACCELERATOR_DIR)

from Recruitment_Accelerator.modules.database import DatabaseManager


def main():
    print("Creating DatabaseManager...")

    db = DatabaseManager()

    print("Enabling SQLite WAL mode...")
    db.configure_database()

    print("Initializing database tables and migrations...")
    db.init_db()

    print("Database initialization completed successfully!")


if __name__ == "__main__":
    main()
