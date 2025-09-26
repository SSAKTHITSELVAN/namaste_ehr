## medical_service/models.py
from sqlalchemy import Column, Integer, String, DateTime, Text, JSON, Float, create_engine, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.sql import func
import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./medical.db")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class MedicalRecord(Base):
    __tablename__ = "medical_records"
    
    id = Column(Integer, primary_key=True, index=True)
    abha_id = Column(String(20), index=True, nullable=False)
    encounter_id = Column(String(50), unique=True, index=True, nullable=False)
    
    # Patient basic info (fetched during record creation)
    patient_name = Column(String(255))
    patient_age = Column(Integer)
    patient_gender = Column(String(10))
    
    # Clinical data
    chief_complaint = Column(Text)
    symptoms = Column(Text)
    clinical_findings = Column(Text)
    diagnosis = Column(Text)
    treatment_plan = Column(Text)
    medications = Column(JSON)  # List of medications
    
    # NAMASTE and ICD codes
    namaste_codes = Column(JSON)  # List of NAMASTE codes
    icd11_tm2_codes = Column(JSON)  # Mapped traditional medicine codes
    icd11_bio_codes = Column(JSON)  # Mapped biomedical codes
    
    # Practitioner details
    practitioner_id = Column(String(50))
    practitioner_name = Column(String(255))
    facility_name = Column(String(255))
    
    # Vitals and measurements
    vitals = Column(JSON)  # BP, pulse, temperature, etc.
    
    # FHIR Bundle (for interoperability)
    fhir_bundle = Column(JSON)
    
    # Metadata
    encounter_date = Column(DateTime, nullable=False)
    record_type = Column(String(20), default="consultation")  # consultation, follow-up, emergency
    created_by = Column(String(20))  # ABHA ID of creator
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

class NAMASTECode(Base):
    __tablename__ = "namaste_codes"
    
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(20), unique=True, index=True, nullable=False)
    term = Column(String(500), nullable=False)
    system_type = Column(String(20))  # ayurveda, siddha, unani, homeopathy
    category = Column(String(100))  # symptom, diagnosis, treatment
    description = Column(Text)
    
    # ICD-11 mappings
    icd11_tm2_code = Column(String(20))
    icd11_tm2_term = Column(String(500))
    icd11_bio_code = Column(String(20))
    icd11_bio_term = Column(String(500))
    
    # Metadata
    created_at = Column(DateTime, server_default=func.now())
    is_active = Column(Boolean, default=True)

class AccessLog(Base):
    __tablename__ = "access_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    abha_id = Column(String(20), index=True, nullable=False)  # Who accessed
    target_abha_id = Column(String(20), index=True)  # Whose data was accessed
    encounter_id = Column(String(50))  # Which record was accessed
    access_type = Column(String(20))  # create, read, update
    accessor_type = Column(String(20))  # patient, doctor, insurance
    ip_address = Column(String(45))
    user_agent = Column(String(500))
    accessed_at = Column(DateTime, server_default=func.now())

# Create tables
Base.metadata.create_all(bind=engine)