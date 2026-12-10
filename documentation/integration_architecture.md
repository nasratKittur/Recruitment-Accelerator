                 RECRUITMENT-ACCELERATOR
                           |
                           |
                 SHARED DATABASE LAYER
                           |
                 recruitment.db
                           |
          ┌────────────────┴────────────────┐
          |                                 |
       PROJECT 1                         PROJECT 2
          |                                 |
    Streamlit App                     FastAPI Application
          |                                 |
    Candidate Management              Candidate Retrieval
    Job Management                    JD Processing
    Resume Processing                 Keyword Extraction
    OCR Processing                    Semantic Matching
    Application Management            Candidate Ranking
    Communication                     Match Explanations
          |                                 |
          └────────────────┬────────────────┘
                           |
                  SHARED REPOSITORIES
                           |
              ┌────────────┼────────────┐
              |            |            |
          Candidate      Job        Matching
          Repository  Repository    Repository