Identify database schema gaps		
        
After completing the mappings, identify information that Project 2 needs but Project 1 does not currently store.		
        
For example:		
        
| Project 2 information | Existing Project 1 destination | Possible action |
|---|---|---|
| Candidate domain | No direct column | Consider adding metadata |
| Client industry | No direct column | Consider adding metadata |
| Experience level | No direct column | Derive or store separately |
| Profile completeness | No direct column | Consider metadata |
| Full CV text | No direct equivalent confirmed | Decide storage strategy |
| Job domain | No direct column | Consider metadata |
| Number of openings | No direct column | Consider adding a job field |
| Matching run ID | No confirmed destination | Consider matching-history table |
------------------------------------------------------------------------------------
How to decide whether to modify the database

Ask these questions:

1. Is the field important for AI matching?
2. Can it be calculated from existing information?
3. Is the information already stored elsewhere?
4. Does it need to be permanently retained?
5. Will Project 1 also benefit from this information?

For example:

Experience_Level

If Project 2 calculates experience level from total experience, it may not need a separate column.

However:

Profile_Completeness_Score

If recruiters need to see this score consistently, it may be useful to store it.
--------------------------------------------------------------------------------------------
List every missing field and your recommendation.

Do not execute ALTER TABLE or CREATE TABLE statements in Phase 1. First document and approve the changes.
-----------------------------------------------------------------------------------------------