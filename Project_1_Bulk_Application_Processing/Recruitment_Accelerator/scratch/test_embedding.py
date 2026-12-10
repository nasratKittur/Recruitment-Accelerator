import sys, os
sys.path.append(r'C:/Users/ksyas/OneDrive/Desktop/bulk application process/Recruitment_Accelerator')
from modules.job_matcher import JobMatcher
from modules.candidate_schema import CandidateProfile

jm = JobMatcher()
# minimal candidate with necessary fields (some may be required for schema). Let's construct with minimal fields.
cand = CandidateProfile(candidate_id='C1', candidate_name='Test', professional_summary='', skills_explicit=[], skills_derived=[], keywords=[], employment_history=[])
job = {'title':'Software Engineer', 'description':'Develop software'}
print('Candidate embedding is None?' , jm.get_candidate_embedding(cand) is None)
print('Job embedding is None?', jm.get_job_embedding(job) is None)
