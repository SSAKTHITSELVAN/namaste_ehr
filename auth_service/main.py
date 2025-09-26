
## auth_service/main.py
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, validator
from datetime import datetime, timedelta
from jose import jwt, JWTError
import random
import os
from dotenv import load_dotenv
import re

from models import get_db, User, OTPSession

load_dotenv()

app = FastAPI(
    title="NAMASTE EHR Auth Service", 
    version="1.0.0",
    description="Authentication service for NAMASTE EHR system"
)

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_HOURS = int(os.getenv("ACCESS_TOKEN_EXPIRE_HOURS", "24"))
PORT = int(os.getenv("AUTH_PORT", "8001"))

class ABHARequest(BaseModel):
    abha_id: str
    
    @validator('abha_id')
    def validate_abha_id(cls, v):
        if not v or len(v) != 14 or not v.isdigit():
            raise ValueError('ABHA ID must be 14 digits')
        return v

class OTPRequest(BaseModel):
    abha_id: str
    otp_code: str
    
    @validator('abha_id')
    def validate_abha_id(cls, v):
        if not v or len(v) != 14 or not v.isdigit():
            raise ValueError('ABHA ID must be 14 digits')
        return v
    
    @validator('otp_code')
    def validate_otp(cls, v):
        if not v or len(v) != 6 or not v.isdigit():
            raise ValueError('OTP must be 6 digits')
        return v

class TokenValidationRequest(BaseModel):
    token: str

def generate_otp() -> str:
    """Generate 6-digit OTP"""
    return ''.join([str(random.randint(0, 9)) for _ in range(6)])

def create_access_token(data: dict) -> str:
    """Create JWT access token"""
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def verify_abha_with_registry(abha_id: str) -> dict:
    """
    Simulate ABHA registry verification
    In real implementation, this would call ABHA registry APIs
    """
    if len(abha_id) == 14 and abha_id.isdigit():
        # Simulate different user data based on ABHA ID
        last_four = abha_id[-4:]
        return {
            "valid": True,
            "name": f"Patient {last_four}",
            "phone": f"91{abha_id[-10:]}",
            "dob": "1990-01-01",
            "gender": "M" if int(last_four) % 2 == 0 else "F"
        }
    return {"valid": False, "error": "Invalid ABHA ID format"}

@app.get("/health")
def health_check():
    """Health check endpoint"""
    return {
        "service": "NAMASTE EHR Auth Service",
        "status": "healthy",
        "timestamp": datetime.utcnow(),
        "port": PORT
    }

@app.post("/verify-abha")
def verify_abha_and_send_otp(request: ABHARequest, db: Session = Depends(get_db)):
    """
    Step 1: Verify ABHA ID with registry and send OTP
    """
    try:
        # Verify with ABHA registry
        registry_response = verify_abha_with_registry(request.abha_id)
        
        if not registry_response["valid"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid ABHA ID or not found in registry"
            )
        
        # Create or update user record
        user = db.query(User).filter(User.abha_id == request.abha_id).first()
        if not user:
            user = User(
                abha_id=request.abha_id,
                full_name=registry_response["name"],
                phone_number=registry_response["phone"]
            )
            db.add(user)
        else:
            # Update user info from registry
            user.full_name = registry_response["name"]
            user.phone_number = registry_response["phone"]
            user.updated_at = datetime.utcnow()
        
        db.commit()
        
        # Generate and store OTP
        otp_code = generate_otp()
        expires_at = datetime.utcnow() + timedelta(minutes=5)
        
        # Invalidate previous OTPs
        db.query(OTPSession).filter(
            OTPSession.abha_id == request.abha_id,
            OTPSession.is_used == False
        ).update({OTPSession.is_used: True})
        
        otp_session = OTPSession(
            abha_id=request.abha_id,
            otp_code=otp_code,
            expires_at=expires_at
        )
        db.add(otp_session)
        db.commit()
        
        # In real implementation, send OTP via SMS
        # For demo, print to console
        print(f"\n🔐 OTP for ABHA {request.abha_id}: {otp_code}")
        print(f"📱 Sending to: {registry_response['phone']}")
        print(f"⏰ Expires at: {expires_at}")
        print("-" * 50)
        
        return {
            "success": True,
            "message": "OTP sent successfully",
            "abha_id": request.abha_id,
            "masked_phone": f"*****{registry_response['phone'][-4:]}",
            "otp_expires_in": "5 minutes"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in verify_abha: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )

@app.post("/verify-otp")
def verify_otp_and_get_token(request: OTPRequest, db: Session = Depends(get_db)):
    """
    Step 2: Verify OTP and return JWT access token
    """
    try:
        # Find valid OTP session
        otp_session = db.query(OTPSession).filter(
            OTPSession.abha_id == request.abha_id,
            OTPSession.otp_code == request.otp_code,
            OTPSession.is_used == False,
            OTPSession.expires_at > datetime.utcnow()
        ).first()
        
        if not otp_session:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired OTP"
            )
        
        # Mark OTP as used
        otp_session.is_used = True
        db.commit()
        
        # Get user details
        user = db.query(User).filter(User.abha_id == request.abha_id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )
        
        # Create access token
        token_data = {
            "sub": user.abha_id,
            "name": user.full_name,
            "phone": user.phone_number,
            "iat": datetime.utcnow()
        }
        access_token = create_access_token(token_data)
        
        print(f"✅ Login successful for ABHA: {request.abha_id}")
        print(f"👤 User: {user.full_name}")
        print("-" * 50)
        
        return {
            "success": True,
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": ACCESS_TOKEN_EXPIRE_HOURS * 3600,
            "user": {
                "abha_id": user.abha_id,
                "name": user.full_name,
                "phone": user.phone_number
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in verify_otp: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )

@app.post("/validate-token")
def validate_jwt_token(request: TokenValidationRequest):
    """
    Validate JWT token (used by other services)
    """
    try:
        payload = jwt.decode(request.token, SECRET_KEY, algorithms=[ALGORITHM])
        
        # Check if token is expired
        exp = payload.get("exp")
        if exp and datetime.utcfromtimestamp(exp) < datetime.utcnow():
            return {
                "valid": False,
                "error": "Token expired"
            }
        
        return {
            "valid": True,
            "user": {
                "abha_id": payload.get("sub"),
                "name": payload.get("name"),
                "phone": payload.get("phone")
            }
        }
        
    except JWTError as e:
        return {
            "valid": False,
            "error": f"Invalid token: {str(e)}"
        }
    except Exception as e:
        return {
            "valid": False,
            "error": "Token validation failed"
        }

@app.get("/")
def root():
    return {
        "service": "NAMASTE EHR Auth Service",
        "version": "1.0.0",
        "status": "running",
        "endpoints": {
            "health": "/health",
            "verify_abha": "/verify-abha",
            "verify_otp": "/verify-otp", 
            "validate_token": "/validate-token"
        }
    }

if __name__ == "__main__":
    import uvicorn
    print(f"🚀 Starting NAMASTE EHR Auth Service on port {PORT}")
    print(f"🔑 Secret key configured: {'Yes' if SECRET_KEY else 'No'}")
    print(f"⏰ Token expiry: {ACCESS_TOKEN_EXPIRE_HOURS} hours")
    print("=" * 60)
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")