from src.database import (
    get_all_candidates,
    load_candidates_from_database
)


def test_candidate_retrieval():

    print("\nTesting SQLite candidate retrieval...")

    candidates = get_all_candidates()

    print("Total candidates retrieved:", len(candidates))

    if not candidates:

        print("No candidate records found.")

        return

    print("\nFirst candidate:")

    print(candidates[0])

    print("\nCandidate fields:")

    print(candidates[0].keys())


def test_candidate_dataframe():

    print("\nTesting Pandas DataFrame conversion...")

    candidates_df = load_candidates_from_database()

    print("\nDataFrame shape:")

    print(candidates_df.shape)

    print("\nDataFrame columns:")

    print(candidates_df.columns.tolist())

    print("\nFirst five candidates:")

    print(candidates_df.head())


if __name__ == "__main__":

    test_candidate_retrieval()

    test_candidate_dataframe()