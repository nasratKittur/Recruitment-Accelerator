# python scripts/inspect_project2_candidates.py

========== PROJECT 2 DATASET ==========

TOTAL CANDIDATES:
500

COLUMNS:
['Candidate_ID', 'Candidate_Name', 'Source_Title', 'Employee_Type', 'Client_Industry', 'CV_Text_Available', 'CV_Text_Length', 'Extracted_Job_Title', 'CV_Keyword_Matched_Title', 'Final_Job_Title', 'Job_Title_Source', 'Extracted_Keywords', 'Extracted_Skills', 'Extracted_Domain', 'Extracted_Qualifications', 'Years_of_Experience', 'Experience_Level', 'Experience_Source', 'Experience_Review_Status', 'Manual_Experience_Review', 'Keywords_Available', 'Skills_Available', 'Job_Title_Available', 'Domain_Available', 'Experience_Available', 'Qualifications_Available', 'Profile_Completeness_Score', 'Completeness_Category', 'CV_Text']

DATA TYPES:
Candidate_ID                      str
Candidate_Name                    str
Source_Title                      str
Employee_Type                     str
Client_Industry                   str
CV_Text_Available               int64
CV_Text_Length                  int64
Extracted_Job_Title               str
CV_Keyword_Matched_Title          str
Final_Job_Title                   str
Job_Title_Source                  str
Extracted_Keywords                str
Extracted_Skills                  str
Extracted_Domain                  str
Extracted_Qualifications          str
Years_of_Experience           float64
Experience_Level                  str
Experience_Source                 str
Experience_Review_Status          str
Manual_Experience_Review          str
Keywords_Available              int64
Skills_Available                int64
Job_Title_Available             int64
Domain_Available                int64
Experience_Available            int64
Qualifications_Available        int64
Profile_Completeness_Score    float64
Completeness_Category             str
CV_Text                           str
dtype: object

MISSING VALUES:
Candidate_ID                   0
Candidate_Name                 0
Source_Title                  90
Employee_Type                  0
Client_Industry                1
CV_Text_Available              0
CV_Text_Length                 0
Extracted_Job_Title            0
CV_Keyword_Matched_Title       0
Final_Job_Title                0
Job_Title_Source               0
Extracted_Keywords            17
Extracted_Skills               8
Extracted_Domain               0
Extracted_Qualifications       0
Years_of_Experience           38
Experience_Level               0
Experience_Source              0
Experience_Review_Status       0
Manual_Experience_Review       0
Keywords_Available             0
Skills_Available               0
Job_Title_Available            0
Domain_Available               0
Experience_Available           0
Qualifications_Available       0
Profile_Completeness_Score     0
Completeness_Category          0
CV_Text                        1
dtype: int64

DUPLICATE CANDIDATE IDs:
0

DUPLICATE CANDIDATE NAMES:
108

SAMPLE RECORDS:
         Candidate_ID      Candidate_Name Source_Title              Employee_Type Client_Industry  CV_Text_Available  CV_Text_Length Extracted_Job_Title CV_Keyword_Matched_Title   Final_Job_Title                 Job_Title_Source                                                                               Extracted_Keywords                                                                           Extracted_Skills Extracted_Domain                       Extracted_Qualifications  Years_of_Experience Experience_Level                  Experience_Source Experience_Review_Status                                                               Manual_Experience_Review  Keywords_Available  Skills_Available  Job_Title_Available  Domain_Available  Experience_Available  Qualifications_Available  Profile_Completeness_Score Completeness_Category                                                                                                                                                                                                                                    CV_Text
0  0035g00000DxFNJAA3       Darren Grixti          NaN  Australian Temp Employees           Other                  1            2948       Not Specified          Sales Assistant   Sales Assistant  CV Keyword Match - Needs Review   Customer Service, Food Preparation, Food Service, Guest Services, Hospitality, Sales Assistant                                          Communication, Customer Service, Food Preparation      Hospitality                                        Diploma                  NaN    Not Specified  Employment section not identified             Needs Review                  Review the CV manually. Do not infer experience from unrelated dates.                   1                 1                    1                 1                     0                         1                       85.71                  High                                                       Sales Assistant Hospitality Customer Service, Food Preparation, Food Service, Guest Services, Hospitality, Sales Assistant Communication, Customer Service, Food Preparation Diploma
1  0035g00000DxFNKAA3      Catherine Wong          NaN  Australian Temp Employees           Other                  1            5759       Not Specified         Project Engineer  Project Engineer  CV Keyword Match - Needs Review   Manufacturing, Process Improvement, Product Development, Project Management, Quality Assurance                                   Excel, Leadership, Project Management, Quality Assurance      Engineering                              Bachelor's Degree                 12.0           Senior             Employment date ranges             Review Dates  Check that dates belong to professional employment. Year-only ranges are approximate.                   1                 1                    1                 1                     1                         1                      100.00  All Fields Available                                     Project Engineer Engineering Manufacturing, Process Improvement, Product Development, Project Management, Quality Assurance Excel, Leadership, Project Management, Quality Assurance Bachelor's Degree
2  0035g00000DxFQqAAN        Ehab Ghabach          NaN  Australian Temp Employees           Other                  1            3578       Not Specified            Not Specified     Not Specified                    Not Specified  Criminal Law, Customer Service, Legal Documentation, Legal Services, Legal Support, Legislation      Communication, Customer Service, Drafting Legal Documentation, Excel, Team Management            Legal  Bachelor's Degree, Diploma, Law Qualification                 13.8           Senior             Employment date ranges             Review Dates  Check that dates belong to professional employment. Year-only ranges are approximate.                   1                 1                    1                 1                     1                         1                      100.00  All Fields Available  Legal Criminal Law, Customer Service, Legal Documentation, Legal Services, Legal Support, Legislation Communication, Customer Service, Drafting Legal Documentation, Excel, Team Management Bachelor's Degree, Diploma, Law Qualification
3  0035g00000DxFQrAAN  Manuel Mascarenhas          NaN  Australian Temp Employees           Other                  1            2120       Not Specified          Forklift Driver   Forklift Driver  CV Keyword Match - Needs Review                                                           Forklift Operation, Lean Manufacturing  Communication, Forklift Driver, Forklift Operation, Lean Manufacturing, Scissor Lift, Whs    Manufacturing                                  Not Specified                  NaN    Not Specified  Employment section not identified             Needs Review                  Review the CV manually. Do not infer experience from unrelated dates.                   1                 1                    1                 1                     0                         0                       71.43                  High                                                                             Forklift Driver Manufacturing Forklift Operation, Lean Manufacturing Communication, Forklift Driver, Forklift Operation, Lean Manufacturing, Scissor Lift, Whs
4  0035g00000DxFQsAAN     Bobby Roadhouse          NaN  Australian Temp Employees           Other                  1            2793       Not Specified          Delivery Driver   Delivery Driver  CV Keyword Match - Needs Review                                                    Accounting, Customer Service, Delivery Driver                                                               Accounting, Customer Service     Needs Review                                        Diploma                  2.4        Mid Level             Employment date ranges             Review Dates  Check that dates belong to professional employment. Year-only ranges are approximate.                   1                 1                    1                 0                     1                         1                       85.71                  High                                                                                                                            Delivery Driver Needs Review Accounting, Customer Service, Delivery Driver Accounting, Customer Service Diploma

========== COMPLETED ==========

# For uncertain records, do not automatically merge them.

Create a mapping table in your analysis document:
Project 2 Candidate ID	    Project 1 Candidate ID	Match Status
0035g00000DxFNJAA3	        To investigate	        No  
Candidate_ID_002	        To investigate	        No


Possible statuses:
- Exact match                                       No
- Probable match – manual verification required     No  
- No match                                          Yes
- Duplicate                                         No  
- Unresolved                                        Yes