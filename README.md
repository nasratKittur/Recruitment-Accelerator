<<<<<<< HEAD
# Recruitment Accelerator

## Project Overview

Recruitment Accelerator is an integrated recruitment automation system that combines Job Description (JD) Processing and Candidate Matching.

The system processes job descriptions, extracts relevant skills and requirements, retrieves candidate profiles from a shared database, and evaluates candidates based on job requirements.

## Core Modules

### 1. Job Description Processing
- Job description preprocessing
- Job domain classification
- Keyword and skill extraction
- Job requirement identification
- Job embedding generation

### 2. Candidate Matching
- Candidate profile retrieval
- Candidate skill matching
- Experience matching
- Qualification matching
- Semantic similarity matching
- Candidate scoring and ranking

### 3. Shared Database Integration
- SQLite database connectivity
- Candidate record retrieval
- Job record retrieval where required
- JSON field processing
- Shared database configuration

### 4. API Integration
- FastAPI-based application
- JD processing endpoints
- Candidate matching endpoints

## Technology Stack

- Python
- SQLite
- Pandas
- NumPy
- FastAPI
- Uvicorn
- NLP and semantic matching libraries

## Project Setup

### 1. Clone the repository

```bash
git clone https://github.com/YOUR-USERNAME/recruitment-accelerator.git
```

### 2. Navigate to the project

```bash
cd recruitment-accelerator
```

### 3. Create a virtual environment

```bash
python -m venv venv
```

### 4. Activate the environment

Windows:

```bash
venv\Scripts\activate
```

Linux/macOS:

```bash
source venv/bin/activate
```

### 5. Install dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure environment variables

Create a local `.env` file using `.env.example` as a reference.

Configure the appropriate shared database path.

### 7. Run the application

The application startup command will be documented here after the FastAPI integration is finalized.

## Database Configuration

The application uses a shared SQLite database.

The database file is not included in this repository.

Authorized developers must configure access to the appropriate database environment.

## Security

- Do not commit `.env` files.
- Do not upload API keys or passwords.
- Do not upload confidential candidate records.
- Use authorized database access.

## Project Status

Development and integration of JD Processing and Candidate Matching are in progress.

API deployment, integration testing, and production readiness remain subject to validation.
=======
# Recruitment-Accelerator
>>>>>>> c16a6de1f40e6c4c137b7c3a429bee701b8ca123
