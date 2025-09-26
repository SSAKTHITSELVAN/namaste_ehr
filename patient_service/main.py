
## medical_service/main.py
from fastapi import FastAPI, Depends, HTTPException, Header, Request, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, field_validator
from typing import List, Optional, Dict, Any
import httpx
import uuid
from datetime import datetime
import os
from dotenv import load_dotenv
import json

from models import get_db, MedicalRecord, NAMASTECode, AccessLog

load_dotenv()

app = FastAPI(
    title="NAMASTE EHR Medical Service", 
    version="1.0.0",
    description="Medical records service with NAMASTE and ICD-11 integration",
    openapi_tags=[
        {
            "name": "records",
            "description": "Medical records operations"
        },
        {
            "name": "codes",
            "description": "NAMASTE code operations"
        },
        {
            "name": "analytics",
            "description": "Analytics and reporting"
        }
    ]
)

# Add security scheme for Swagger UI
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security = HTTPBearer()

AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://localhost:8001")
PORT = int(os.getenv("MEDICAL_PORT", "8002"))

# Pydantic models
class VitalsData(BaseModel):
    blood_pressure_systolic: Optional[int] = None
    blood_pressure_diastolic: Optional[int] = None
    pulse_rate: Optional[int] = None
    temperature: Optional[float] = None
    respiratory_rate: Optional[int] = None
    oxygen_saturation: Optional[int] = None
    weight: Optional[float] = None
    height: Optional[float] = None

class MedicationData(BaseModel):
    name: str
    dosage: str
    frequency: str
    duration: str
    instructions: Optional[str] = None

class MedicalRecordCreate(BaseModel):
    abha_id: str
    patient_name: str
    patient_age: int
    patient_gender: str
    chief_complaint: str
    symptoms: str
    clinical_findings: Optional[str] = None
    diagnosis: str
    treatment_plan: str
    medications: List[MedicationData] = []
    namaste_codes: List[str] = []
    practitioner_name: str
    facility_name: Optional[str] = None
    vitals: Optional[VitalsData] = None
    record_type: str = "consultation"
    
    @field_validator('abha_id')
    @classmethod
    def validate_abha_id(cls, v):
        if not v or len(v) != 14 or not v.isdigit():
            raise ValueError('ABHA ID must be 14 digits')
        return v
    
    @field_validator('record_type')
    @classmethod
    def validate_record_type(cls, v):
        valid_types = ["consultation", "follow-up", "emergency", "screening"]
        if v not in valid_types:
            raise ValueError(f'Record type must be one of: {", ".join(valid_types)}')
        return v

class PatientDataRequest(BaseModel):
    abha_id: str
    
    @field_validator('abha_id')
    @classmethod
    def validate_abha_id(cls, v):
        if not v or len(v) != 14 or not v.isdigit():
            raise ValueError('ABHA ID must be 14 digits')
        return v

# Authentication dependency
async def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Verify JWT token with auth service"""
    print(f"🔐 Verifying token...")
    print(f"📡 Auth Service URL: {AUTH_SERVICE_URL}")
    
    if not credentials:
        print("❌ No credentials provided")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization credentials"
        )
    
    if credentials.scheme.lower() != "bearer":
        print("❌ Invalid authentication scheme")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication scheme"
        )
    
    token = credentials.credentials
    print(f"🎫 Extracted token: {token[:20]}...")
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            print(f"📞 Calling {AUTH_SERVICE_URL}/validate-token")
            
            response = await client.post(
                f"{AUTH_SERVICE_URL}/validate-token",
                json={"token": token},
                headers={"Content-Type": "application/json"}
            )
            
            print(f"📟 Auth service response status: {response.status_code}")
            
            if response.status_code != 200:
                print(f"❌ Auth service returned error: {response.status_code}")
                print(f"Response: {response.text}")
                
                # --- START OF IMPROVED ERROR HANDLING ---
                error_detail = "Token validation failed on Auth Service."
                try:
                    # Attempt to get specific error detail from the Auth service response (which should be JSON)
                    auth_response_data = response.json()
                    
                    if "error" in auth_response_data:
                        # Auth service success response for invalid token (e.g., {"valid": false, "error": "Token expired"})
                        error_detail = auth_response_data["error"]
                    elif "detail" in auth_response_data and isinstance(auth_response_data["detail"], str):
                        # Auth service failed with a non-200 and standard FastAPI error
                        error_detail = auth_response_data["detail"]
                except Exception:
                    # response.json() failed, use generic error.
                    pass
                
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=error_detail # Use the specific detail if available
                )
                # --- END OF IMPROVED ERROR HANDLING ---
            
            result = response.json()
            print(f"📋 Auth service response: {result}")
            
            if not result.get("valid"):
                print(f"❌ Token validation failed: {result.get('error')}")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=result.get("error", "Invalid token")
                )
            
            user_data = result["user"]
            print(f"✅ Token valid for user: {user_data}")
            return user_data
            
    except httpx.RequestError as e:
        print(f"🚫 Request error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service unavailable (Could not connect)"
        )
    except httpx.TimeoutException:
        print(f"⏰ Request timeout to auth service")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service timeout"
        )
    except Exception as e:
        print(f"💥 Unexpected error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token validation failed due to unexpected error"
        )

# Code translation service (mock implementation)
def translate_namaste_codes(codes: List[str]) -> Dict[str, Any]:
    """
    Translate NAMASTE codes to ICD-11 TM2 and Bio codes
    In production, this would call actual mapping services
    """
    # Mock mapping data
    code_mappings = {
        "NAM001": {
            "term": "Vata Dosha Imbalance",
            "system": "ayurveda",
            "icd11_tm2": {"code": "TM2.Y01", "term": "Constitutional imbalance - Vata predominance"},
            "icd11_bio": {"code": "Z73.3", "term": "Stress, not elsewhere classified"}
        },
        "NAM002": {
            "term": "Pitta Dosha Imbalance", 
            "system": "ayurveda",
            "icd11_tm2": {"code": "TM2.Y02", "term": "Constitutional imbalance - Pitta predominance"},
            "icd11_bio": {"code": "K59.1", "term": "Functional diarrhea"}
        },
        "NAM003": {
            "term": "Kapha Dosha Imbalance",
            "system": "ayurveda", 
            "icd11_tm2": {"code": "TM2.Y03", "term": "Constitutional imbalance - Kapha predominance"},
            "icd11_bio": {"code": "E66.9", "term": "Obesity, unspecified"}
        },
        "NAM101": {
            "term": "Sannipata Jwara",
            "system": "ayurveda",
            "icd11_tm2": {"code": "TM2.F01", "term": "Fever due to tridosha imbalance"},
            "icd11_bio": {"code": "R50.9", "term": "Fever, unspecified"}
        },
        "NAM201": {
            "term": "Tamaka Shwasa",
            "system": "ayurveda",
            "icd11_tm2": {"code": "TM2.R01", "term": "Respiratory disorder - Kapha predominance"},
            "icd11_bio": {"code": "J45.9", "term": "Asthma, unspecified"}
        }
    }
    
    translated = {
        "namaste_codes": [],
        "icd11_tm2_codes": [],
        "icd11_bio_codes": []
    }
    
    for code in codes:
        if code in code_mappings:
            mapping = code_mappings[code]
            translated["namaste_codes"].append({
                "code": code,
                "term": mapping["term"],
                "system": mapping["system"]
            })
            translated["icd11_tm2_codes"].append(mapping["icd11_tm2"])
            translated["icd11_bio_codes"].append(mapping["icd11_bio"])
        else:
            # Handle unknown codes
            translated["namaste_codes"].append({
                "code": code,
                "term": f"Unknown NAMASTE code {code}",
                "system": "unknown"
            })
    
    return translated

# FHIR Bundle generator
def generate_fhir_bundle(record_data: dict, encounter_id: str) -> dict:
    """Generate simplified FHIR Bundle for interoperability"""
    
    bundle = {
        "resourceType": "Bundle",
        "id": encounter_id,
        "type": "collection",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "entry": []
    }
    
    # Patient resource
    patient_resource = {
        "resource": {
            "resourceType": "Patient",
            "id": record_data["abha_id"],
            "identifier": [
                {
                    "system": "https://abha.abdm.gov.in",
                    "value": record_data["abha_id"]
                }
            ],
            "name": [{"text": record_data["patient_name"]}],
            "gender": record_data["patient_gender"].lower(),
            "birthDate": str(datetime.now().year - record_data["patient_age"]) + "-01-01"
        }
    }
    bundle["entry"].append(patient_resource)
    
    # Encounter resource
    encounter_resource = {
        "resource": {
            "resourceType": "Encounter",
            "id": encounter_id,
            "status": "finished",
            "class": {"code": record_data["record_type"]},
            "subject": {"reference": f"Patient/{record_data['abha_id']}"},
            "period": {
                "start": datetime.utcnow().isoformat() + "Z",
                "end": datetime.utcnow().isoformat() + "Z"
            }
        }
    }
    bundle["entry"].append(encounter_resource)
    
    # Condition resources for each NAMASTE code
    for namaste_code in record_data.get("translated_codes", {}).get("namaste_codes", []):
        condition_resource = {
            "resource": {
                "resourceType": "Condition",
                "id": f"condition-{namaste_code['code']}",
                "subject": {"reference": f"Patient/{record_data['abha_id']}"},
                "encounter": {"reference": f"Encounter/{encounter_id}"},
                "code": {
                    "coding": [
                        {
                            "system": "http://namaste.gov.in/terminology",
                            "code": namaste_code["code"],
                            "display": namaste_code["term"]
                        }
                    ]
                },
                "recordedDate": datetime.utcnow().isoformat() + "Z"
            }
        }
        bundle["entry"].append(condition_resource)
    
    return bundle

# API Endpoints
@app.get("/health")
def health_check():
    return {
        "service": "NAMASTE EHR Medical Service",
        "status": "healthy",
        "timestamp": datetime.utcnow(),
        "port": PORT,
        "auth_service": AUTH_SERVICE_URL
    }

@app.post("/records", tags=["records"])
async def create_medical_record(
    record_data: MedicalRecordCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(verify_token)
):
    """Create new medical record with NAMASTE codes"""
    
    try:
        # Generate unique encounter ID
        encounter_id = f"ENC_{uuid.uuid4().hex[:12].upper()}"
        
        # Translate NAMASTE codes
        translated_codes = translate_namaste_codes(record_data.namaste_codes)
        
        # Prepare record data for FHIR bundle
        record_dict = record_data.dict()
        record_dict["translated_codes"] = translated_codes
        
        # Generate FHIR Bundle
        fhir_bundle = generate_fhir_bundle(record_dict, encounter_id)
        
        # Create medical record
        medical_record = MedicalRecord(
            abha_id=record_data.abha_id,
            encounter_id=encounter_id,
            patient_name=record_data.patient_name,
            patient_age=record_data.patient_age,
            patient_gender=record_data.patient_gender,
            chief_complaint=record_data.chief_complaint,
            symptoms=record_data.symptoms,
            clinical_findings=record_data.clinical_findings,
            diagnosis=record_data.diagnosis,
            treatment_plan=record_data.treatment_plan,
            medications=[med.dict() for med in record_data.medications],
            namaste_codes=translated_codes["namaste_codes"],
            icd11_tm2_codes=translated_codes["icd11_tm2_codes"],
            icd11_bio_codes=translated_codes["icd11_bio_codes"],
            practitioner_id=current_user["abha_id"],
            practitioner_name=record_data.practitioner_name,
            facility_name=record_data.facility_name,
            vitals=record_data.vitals.dict() if record_data.vitals else None,
            fhir_bundle=fhir_bundle,
            encounter_date=datetime.utcnow(),
            record_type=record_data.record_type,
            created_by=current_user["abha_id"]
        )
        
        db.add(medical_record)
        db.commit()
        db.refresh(medical_record)
        
        # Log the access
        access_log = AccessLog(
            abha_id=current_user["abha_id"],
            target_abha_id=record_data.abha_id,
            encounter_id=encounter_id,
            access_type="create",
            accessor_type="doctor",
            ip_address=request.client.host,
            user_agent=request.headers.get("user-agent", "")
        )
        db.add(access_log)
        db.commit()
        
        print(f"📝 New medical record created")
        print(f"🏥 Encounter ID: {encounter_id}")
        print(f"👤 Patient: {record_data.patient_name} ({record_data.abha_id})")
        print(f"👨‍⚕️ Doctor: {record_data.practitioner_name}")
        print(f"📖 NAMASTE Codes: {', '.join(record_data.namaste_codes)}")
        print("-" * 60)
        
        return {
            "success": True,
            "message": "Medical record created successfully",
            "encounter_id": encounter_id,
            "patient_abha_id": record_data.abha_id,
            "patient_name": record_data.patient_name,
            "namaste_codes": translated_codes["namaste_codes"],
            "icd11_mappings": {
                "tm2_codes": translated_codes["icd11_tm2_codes"],
                "bio_codes": translated_codes["icd11_bio_codes"]
            },
            "fhir_bundle_id": fhir_bundle["id"],
            "created_at": medical_record.created_at
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error creating medical record: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create medical record"
        )

@app.get("/records/{abha_id}", tags=["records"])
async def get_patient_records(
    abha_id: str,
    request: Request,
    limit: int = 10,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: dict = Depends(verify_token)
):
    """Get medical records for a patient by ABHA ID"""
    
    # Validate ABHA ID format
    if len(abha_id) != 14 or not abha_id.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid ABHA ID format"
        )
    
    try:
        # Query medical records
        query = db.query(MedicalRecord).filter(MedicalRecord.abha_id == abha_id)
        total_records = query.count()
        
        records = query.order_by(MedicalRecord.encounter_date.desc())\
                      .offset(offset)\
                      .limit(limit)\
                      .all()
        
        # Log the access
        access_log = AccessLog(
            abha_id=current_user["abha_id"],
            target_abha_id=abha_id,
            encounter_id=None,
            access_type="read",
            accessor_type="doctor",  # Could be "insurance", "patient" based on context
            ip_address=request.client.host,
            user_agent=request.headers.get("user-agent", "")
        )
        db.add(access_log)
        db.commit()
        
        # Format response
        formatted_records = []
        for record in records:
            formatted_record = {
                "encounter_id": record.encounter_id,
                "encounter_date": record.encounter_date,
                "patient_info": {
                    "abha_id": record.abha_id,
                    "name": record.patient_name,
                    "age": record.patient_age,
                    "gender": record.patient_gender
                },
                "clinical_data": {
                    "chief_complaint": record.chief_complaint,
                    "symptoms": record.symptoms,
                    "clinical_findings": record.clinical_findings,
                    "diagnosis": record.diagnosis,
                    "treatment_plan": record.treatment_plan,
                    "medications": record.medications,
                    "vitals": record.vitals
                },
                "coding": {
                    "namaste_codes": record.namaste_codes,
                    "icd11_tm2_codes": record.icd11_tm2_codes,
                    "icd11_bio_codes": record.icd11_bio_codes
                },
                "practitioner": {
                    "name": record.practitioner_name,
                    "id": record.practitioner_id,
                    "facility": record.facility_name
                },
                "metadata": {
                    "record_type": record.record_type,
                    "created_at": record.created_at,
                    "created_by": record.created_by
                }
            }
            formatted_records.append(formatted_record)
        
        print(f"📋 Records accessed for ABHA: {abha_id}")
        print(f"👤 Requested by: {current_user['name']} ({current_user['abha_id']})")
        print(f"📊 Records found: {total_records}")
        print("-" * 60)
        
        return {
            "success": True,
            "abha_id": abha_id,
            "total_records": total_records,
            "returned_records": len(formatted_records),
            "pagination": {
                "limit": limit,
                "offset": offset,
                "has_more": total_records > offset + limit
            },
            "records": formatted_records
        }
        
    except Exception as e:
        print(f"Error fetching records: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch medical records"
        )

@app.get("/records/encounter/{encounter_id}", tags=["records"])
async def get_record_by_encounter(
    encounter_id: str,
    request: Request,
    include_fhir: bool = False,
    db: Session = Depends(get_db),
    current_user: dict = Depends(verify_token)
):
    """Get specific medical record by encounter ID"""
    
    try:
        record = db.query(MedicalRecord).filter(
            MedicalRecord.encounter_id == encounter_id
        ).first()
        
        if not record:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Medical record not found"
            )
        
        # Log the access
        access_log = AccessLog(
            abha_id=current_user["abha_id"],
            target_abha_id=record.abha_id,
            encounter_id=encounter_id,
            access_type="read",
            accessor_type="doctor",
            ip_address=request.client.host,
            user_agent=request.headers.get("user-agent", "")
        )
        db.add(access_log)
        db.commit()
        
        response_data = {
            "success": True,
            "encounter_id": record.encounter_id,
            "encounter_date": record.encounter_date,
            "patient_info": {
                "abha_id": record.abha_id,
                "name": record.patient_name,
                "age": record.patient_age,
                "gender": record.patient_gender
            },
            "clinical_data": {
                "chief_complaint": record.chief_complaint,
                "symptoms": record.symptoms,
                "clinical_findings": record.clinical_findings,
                "diagnosis": record.diagnosis,
                "treatment_plan": record.treatment_plan,
                "medications": record.medications,
                "vitals": record.vitals
            },
            "coding": {
                "namaste_codes": record.namaste_codes,
                "icd11_tm2_codes": record.icd11_tm2_codes,
                "icd11_bio_codes": record.icd11_bio_codes
            },
            "practitioner": {
                "name": record.practitioner_name,
                "id": record.practitioner_id,
                "facility": record.facility_name
            },
            "metadata": {
                "record_type": record.record_type,
                "created_at": record.created_at,
                "created_by": record.created_by
            }
        }
        
        if include_fhir:
            response_data["fhir_bundle"] = record.fhir_bundle
        
        return response_data
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error fetching record: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch medical record"
        )

@app.get("/codes/search")
async def search_namaste_codes(
    query: str,
    system: Optional[str] = None,
    limit: int = 20,
    current_user: dict = Depends(verify_token)
):
    """Search NAMASTE codes by term"""
    
    # Mock search results (in production, this would query actual NAMASTE terminology service)
    all_codes = [
        {"code": "NAM001", "term": "Vata Dosha Imbalance", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM002", "term": "Pitta Dosha Imbalance", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM003", "term": "Kapha Dosha Imbalance", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM101", "term": "Sannipata Jwara", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM102", "term": "Vataja Jwara", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM103", "term": "Pittaja Jwara", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM104", "term": "Kaphaja Jwara", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM201", "term": "Tamaka Shwasa", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM202", "term": "Kshudra Shwasa", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM301", "term": "Amlapitta", "system": "ayurveda", "category": "diagnosis"},
        {"code": "NAM401", "term": "Pandu Roga", "system": "ayurveda", "category": "diagnosis"},
        {"code": "SID001", "term": "Kabha Noigal", "system": "siddha", "category": "diagnosis"},
        {"code": "SID002", "term": "Vali Noigal", "system": "siddha", "category": "diagnosis"},
        {"code": "UNA001", "term": "Humma Balghami", "system": "unani", "category": "diagnosis"},
        {"code": "UNA002", "term": "Humma Safravi", "system": "unani", "category": "diagnosis"},
    ]
    
    # Filter by query
    query_lower = query.lower()
    filtered_codes = [
        code for code in all_codes 
        if query_lower in code["term"].lower() or query_lower in code["code"].lower()
    ]
    
    # Filter by system if specified
    if system:
        filtered_codes = [code for code in filtered_codes if code["system"] == system]
    
    # Apply limit
    filtered_codes = filtered_codes[:limit]
    
    return {
        "success": True,
        "query": query,
        "system_filter": system,
        "total_found": len(filtered_codes),
        "codes": filtered_codes
    }

@app.post("/codes/translate")
async def translate_codes(
    namaste_codes: List[str],
    current_user: dict = Depends(verify_token)
):
    """Translate NAMASTE codes to ICD-11 equivalents"""
    
    translated = translate_namaste_codes(namaste_codes)
    
    return {
        "success": True,
        "input_codes": namaste_codes,
        "translations": translated
    }

@app.get("/analytics/summary")
async def get_analytics_summary(
    abha_id: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(verify_token)
):
    """Get analytics summary for records"""
    
    try:
        query = db.query(MedicalRecord)
        
        # Filter by ABHA ID if provided
        if abha_id:
            if len(abha_id) != 14 or not abha_id.isdigit():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid ABHA ID format"
                )
            query = query.filter(MedicalRecord.abha_id == abha_id)
        
        # Date filtering would go here (simplified for demo)
        
        records = query.all()
        
        # Calculate statistics
        total_records = len(records)
        unique_patients = len(set(record.abha_id for record in records))
        
        # Count by record type
        record_types = {}
        for record in records:
            record_type = record.record_type
            record_types[record_type] = record_types.get(record_type, 0) + 1
        
        # Count NAMASTE codes usage
        code_usage = {}
        for record in records:
            for code_data in record.namaste_codes or []:
                code = code_data.get("code") if isinstance(code_data, dict) else code_data
                code_usage[code] = code_usage.get(code, 0) + 1
        
        # Top 10 most used codes
        top_codes = sorted(code_usage.items(), key=lambda x: x[1], reverse=True)[:10]
        
        return {
            "success": True,
            "summary": {
                "total_records": total_records,
                "unique_patients": unique_patients,
                "record_types": record_types,
                "top_namaste_codes": [
                    {"code": code, "usage_count": count} 
                    for code, count in top_codes
                ],
                "generated_at": datetime.utcnow()
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error generating analytics: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate analytics"
        )

@app.get("/")
def root():
    return {
        "service": "NAMASTE EHR Medical Service",
        "version": "1.0.0",
        "status": "running",
        "description": "Medical records service with NAMASTE and ICD-11 integration",
        "endpoints": {
            "health": "/health",
            "create_record": "POST /records",
            "get_patient_records": "GET /records/{abha_id}",
            "get_encounter": "GET /records/encounter/{encounter_id}",
            "search_codes": "GET /codes/search",
            "translate_codes": "POST /codes/translate",
            "analytics": "GET /analytics/summary"
        },
        "auth_service": AUTH_SERVICE_URL
    }

if __name__ == "__main__":
    import uvicorn
    print(f"🏥 Starting NAMASTE EHR Medical Service on port {PORT}")
    print(f"🔗 Auth Service URL: {AUTH_SERVICE_URL}")
    print(f"📊 Database: {os.getenv('DATABASE_URL', 'sqlite:///./medical.db')}")
    print("=" * 70)
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")