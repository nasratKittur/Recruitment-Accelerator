import sys, os
sys.path.append(r'C:/Users/ksyas/OneDrive/Desktop/bulk application process/Recruitment_Accelerator')
from modules.job_matcher import JobMatcher
from modules.candidate_schema import CandidateProfile

jm = JobMatcher()
# candidate with data
cand = CandidateProfile(
    candidate_id='C2',
    candidate_name='Alice',
    professional_summary='Experienced software engineer with a focus on AI.',
    skills_explicit=['Python', 'Machine Learning'],
    skills_derived=[],
    keywords=['AI', 'Deep Learning'],
    employment_history=[
        type('Job', (), {'job_title':'Data Scientist','company_name':'TechCo','description':'Worked on ML models.'})()
    ]
)
job = {'title':'Machine Learning Engineer', 'description':'Develop ML pipelines'}
emb_c = jm.get_candidate_embedding(cand)
emb_j = jm.get_job_embedding(job)
print('Candidate embedding type:', type(emb_c), 'shape', getattr(emb_c, 'shape', None))
print('Job embedding type:', type(emb_j), 'shape', getattr(emb_j, 'shape', None))
