from src.database import (
    get_all_jobs,
    get_job_by_id
)


def test_job_retrieval():

    print("\nTesting SQLite job retrieval...")

    jobs = get_all_jobs()

    print("Total jobs retrieved:", len(jobs))

    if not jobs:

        print("No jobs found.")

        return

    print("\nAvailable jobs:")

    for job in jobs:

        print(
            job["Job_ID"],
            "-",
            job["Job_Title"]
        )

    selected_job = get_job_by_id(
        jobs[0]["Job_ID"]
    )

    print("\nTesting individual job retrieval:")

    print(selected_job)


if __name__ == "__main__":

    test_job_retrieval()