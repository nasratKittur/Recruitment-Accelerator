from src.database import get_all_jobs, get_job_by_id


def select_job():

    """
    Display available jobs and allow the recruiter
    to select one.

    Returns:
        dict: Selected job record.
    """

    jobs = get_all_jobs()

    if not jobs:

        raise RuntimeError(
            "No jobs are currently available in the database."
        )

    print("\n====================================")
    print("       AVAILABLE RECRUITMENT JOBS")
    print("====================================\n")

    for index, job in enumerate(jobs, start=1):

        print(
            f"{index}. {job['Job_Title']}"
        )

    print("\n====================================")

    while True:

        selection = input(
            "\nSelect job number: "
        ).strip()

        try:

            selection_number = int(selection)

        except ValueError:

            print("Please enter a valid job number.")
            continue

        if not 1 <= selection_number <= len(jobs):

            print("Invalid selection. Try again.")
            continue

        selected_job_id = jobs[
            selection_number - 1
        ]["Job_ID"]

        selected_job = get_job_by_id(
            selected_job_id
        )

        if selected_job is None:

            raise RuntimeError(
                "The selected job could not be retrieved."
            )

        print(
            f"\nSelected job: {selected_job['Job_Title']}"
        )

        print(
            f"Job ID: {selected_job['Job_ID']}"
        )

        return selected_job