import pandas as pd
from pathlib import Path

CSV_PATH = Path(
    "Project_2_Talent_Pool_Rediscovery/"
    "data/"
    "talent_pool_500_candidate_test_dataset.csv"
)

if not CSV_PATH.exists():
    raise FileNotFoundError(CSV_PATH)

df = pd.read_csv(CSV_PATH)

print("\n========== PROJECT 2 DATASET ==========")

print("\nTOTAL CANDIDATES:")
print(len(df))

print("\nCOLUMNS:")
print(df.columns.tolist())

print("\nDATA TYPES:")
print(df.dtypes)

print("\nMISSING VALUES:")
print(df.isnull().sum())

print("\nDUPLICATE CANDIDATE IDs:")
print(df["Candidate_ID"].duplicated().sum())

print("\nDUPLICATE CANDIDATE NAMES:")
print(df["Candidate_Name"].duplicated().sum())

print("\nSAMPLE RECORDS:")
print(df.head(5).to_string())

print("\n========== COMPLETED ==========")