from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from pydantic import EmailStr, validator
from datetime import datetime, timedelta
from sqlalchemy import and_
import logging
import os

from database import get_db
from models import Event, News, TeamMember, Project, GalleryImage, Contact, Volunteer, Donation
from services.email_service import email_service
from utils.auth_guard import admin_required
from utils.security import consume_rate_limit
from html import escape

logger = logging.getLogger(__name__)
router = APIRouter()

# Get absolute path to templates directory
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES_DIR = os.path.join(BACKEND_DIR, "templates")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

@router.get("/receipts/{token}")
def download_donation_receipt(token: str, db: Session = Depends(get_db)):
    """Serve a donation receipt only through its unguessable access token."""
    if not token or len(token) > 64:
        raise HTTPException(status_code=404, detail="Receipt not found")
    donation = db.query(Donation).filter(Donation.receipt_token == token).first()
    if not donation:
        raise HTTPException(status_code=404, detail="Receipt not found")
    file_path = os.path.join(BACKEND_DIR, "receipts", f"receipt_{donation.id}_{token}.pdf")
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="Receipt not found")
    return FileResponse(
        file_path,
        media_type="application/pdf",
        filename=f"donation_receipt_{donation.id}.pdf",
        headers={"Cache-Control": "private, no-store"},
    )



# ✅ HOME
@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    events = db.query(Event).limit(3).all()
    news = db.query(News).filter(News.published == True).limit(2).all()
    team = db.query(TeamMember).limit(5).all()

    return templates.TemplateResponse(request, "index.html", {
        "request": request,
        "events": events,
        "news": news,
        "team": team
    })

# ✅ STATIC PAGES
@router.get("/about", response_class=HTMLResponse)
def about(request: Request):
    return templates.TemplateResponse(request, "about.html", {"request": request})

@router.get("/mission", response_class=HTMLResponse)
def mission(request: Request):
    return templates.TemplateResponse(request, "mission.html", {"request": request})

@router.get("/objectives", response_class=HTMLResponse)
def objectives(request: Request):
    return templates.TemplateResponse(request, "objective.html", {"request": request})

@router.get("/donate", response_class=HTMLResponse)
def donate(request: Request):
    return templates.TemplateResponse(request, "donate.html", {"request": request})

@router.get("/contact", response_class=HTMLResponse)
def contact(request: Request):
    return templates.TemplateResponse(request, "contact.html", {"request": request})

@router.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request):
    return templates.TemplateResponse(request, "privacy.html", {"request": request})

@router.get("/terms", response_class=HTMLResponse)
def terms(request: Request):
    return templates.TemplateResponse(request, "terms.html", {"request": request})

@router.get("/refund", response_class=HTMLResponse)
def refund(request: Request):
    return templates.TemplateResponse(request, "refund.html", {"request": request})

@router.get("/disclaimer", response_class=HTMLResponse)
def disclaimer(request: Request):
    return templates.TemplateResponse(request, "disclaimer.html", {"request": request})

@router.get("/child-protection", response_class=HTMLResponse)
def child_protection(request: Request):
    return templates.TemplateResponse(request, "child_protection.html", {"request": request})

@router.get("/financial-transparency", response_class=HTMLResponse)
def financial_transparency(request: Request):
    return templates.TemplateResponse(request, "financial_transparency.html", {"request": request})

# ✅ DYNAMIC PAGES
@router.get("/events", response_class=HTMLResponse)
def events_page(request: Request, db: Session = Depends(get_db)):
    events = db.query(Event).all()
    return templates.TemplateResponse(request, "events.html", {
        "request": request,
        "events": events
    })

@router.get("/team", response_class=HTMLResponse)
def team_page(request: Request, db: Session = Depends(get_db)):
    team = db.query(TeamMember).all()
    return templates.TemplateResponse(request, "team.html", {
        "request": request,
        "team": team
    })

@router.get("/gallery", response_class=HTMLResponse)
def gallery_page(request: Request, db: Session = Depends(get_db)):
    images = db.query(GalleryImage).all()
    return templates.TemplateResponse(request, "gallery.html", {
        "request": request,
        "images": images
    })

@router.get("/projects", response_class=HTMLResponse)
def projects_page(request: Request, db: Session = Depends(get_db)):
    projects = db.query(Project).all()
    return templates.TemplateResponse(request, "project.html", {
        "request": request,
        "projects": projects
    })


@router.post("/contact")
def submit_contact(
    request: Request,
    name: str = Form(..., min_length=2, max_length=255),
    email: EmailStr = Form(...),
    phone: str = Form(""),
    subject: str = Form(..., min_length=3, max_length=255),
    message: str = Form(..., min_length=2, max_length=5000),
    db: Session = Depends(get_db)
):
    """Handle contact form submission with email notification"""
    try:
        client_ip = request.client.host if request.client else "unknown"
        allowed, _ = consume_rate_limit(f"contact:{client_ip}", max_attempts=5, window=600)
        if not allowed:
            raise HTTPException(status_code=429, detail="Too many submissions. Please try again later.")
        # Check for spam/rate limiting (3 submissions per 5 minutes from same email)
        recent_contacts = db.query(Contact).filter(
            and_(
                Contact.email == email,
                Contact.submitted_at > datetime.utcnow() - timedelta(minutes=5)
            )
        ).count()
        
        if recent_contacts >= 3:
            logger.warning("Contact form rate limit exceeded")
            raise HTTPException(status_code=429, detail="Too many submissions. Please try again later.")
        
        # Create contact record
        contact = Contact(
            name=name.strip(),
            email=email,
            phone=phone.strip() if phone else None,
            subject=subject.strip(),
            message=message.strip(),
            read=False
        )

        db.add(contact)
        db.commit()
        
        # Send acknowledgment email to user
        subject_text = "We Received Your Message"
        safe_name = escape(name)
        safe_message = escape(message)
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
            <div style="max-width: 600px; margin: 0 auto;">
                <h2>Thank You for Contacting Us!</h2>
                <p>Dear {safe_name},</p>
                <p>We have received your message and will get back to you as soon as possible.</p>
                <div style="background-color: #f5f5f5; padding: 15px; border-radius: 5px; margin: 20px 0;">
                    <p><strong>Your Message:</strong></p>
                    <p>{safe_message}</p>
                </div>
                <p style="margin-top: 30px; color: #666;">
                    Best regards,<br>
                    <strong>Shri Krishna Udhav Memorial Trust Team</strong>
                </p>
            </div>
        </body>
        </html>
        """
        
        success = email_service.send_email(email, subject_text, html_content)
        
        if not success:
            logger.error("Failed to send acknowledgment email")
        
        logger.info("Contact form submitted")
        return RedirectResponse("/contact?success=1", status_code=303)

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Contact form error: {str(e)}", exc_info=True)
        return RedirectResponse("/contact?error=1", status_code=303)

@router.get("/volunteer", response_class=HTMLResponse)
def join_us_page(request: Request):
    return templates.TemplateResponse(request, "volunteer_registration.html", {"request": request})

@router.post("/submit-volunteer")
def submit_volunteer(
    request: Request,
    first_name: str = Form(..., min_length=1, max_length=255),
    last_name: str = Form(..., min_length=1, max_length=255),
    email: EmailStr = Form(...),
    phone: str = Form(..., min_length=7, max_length=20),
    date_of_birth: str = Form("", max_length=20),
    address: str = Form("", max_length=2000),
    education: str = Form("", max_length=255),
    skills: str = Form("", max_length=2000),
    preferred_area: str = Form(..., min_length=2, max_length=255),
    availability: str = Form("4-8", max_length=100),
    motivation: str = Form("", max_length=5000),
    db: Session = Depends(get_db)
):
    """Submit volunteer application"""
    try:
        client_ip = request.client.host if request.client else "unknown"
        allowed, _ = consume_rate_limit(f"volunteer:{client_ip}", max_attempts=5, window=600)
        if not allowed:
            raise HTTPException(status_code=429, detail="Too many applications. Please try again later.")

        name = f"{first_name.strip()} {last_name.strip()}"
        recent_applications = db.query(Volunteer).filter(
            and_(
                Volunteer.email == email,
                Volunteer.created_at > datetime.utcnow() - timedelta(minutes=10)
            )
        ).count()
        if recent_applications >= 3:
            raise HTTPException(status_code=429, detail="Too many applications. Please try again later.")

        # Create volunteer record
        new_volunteer = Volunteer(
            name=name,
            email=email.strip(),
            phone=phone.strip(),
            date_of_birth=date_of_birth.strip() if date_of_birth else None,
            address=address.strip() if address else None,
            education=education.strip() if education else None,
            skills=skills.strip() if skills else None,
            preferred_area=preferred_area.strip() if preferred_area else None,
            availability=availability.strip() if availability else None,
            motivation=motivation.strip() if motivation else None,
            status="pending"
        )

        db.add(new_volunteer)
        db.commit()
        db.refresh(new_volunteer)
        
        # Send acknowledgment email
        subject_text = "Volunteer Application Received 🙏"
        safe_name = escape(name)
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
            <div style="max-width: 600px; margin: 0 auto;">
                <h2>Thank You for Your Interest!</h2>
                <p>Dear {safe_name},</p>
                <p>We have received your volunteer application. Our team will review it and get back to you soon.</p>
                <div style="background-color: #e8f5e9; padding: 15px; border-radius: 5px; margin: 20px 0; border-left: 4px solid #28a745;">
                    <p><strong>Application Status:</strong> <span style="color: #28a745;">PENDING REVIEW</span></p>
                </div>
                <p>If you have any questions, feel free to reach out to us.</p>
                <p style="margin-top: 30px; color: #666;">
                    Best regards,<br>
                    <strong>Shri Krishna Udhav Memorial Trust</strong>
                </p>
            </div>
        </body>
        </html>
        """
        
        success = email_service.send_email(email, subject_text, html_content)
        if not success:
            logger.error("Failed to send volunteer acknowledgment email")
        
        logger.info("Volunteer application submitted")
        return RedirectResponse(url="/volunteer?success=1", status_code=303)

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Volunteer submission error: {str(e)}", exc_info=True)
        return RedirectResponse(url="/volunteer?error=1", status_code=303)


@router.post("/admin/volunteers/api/update-status")
def update_status_api(
    request: Request,
    volunteer_id: int = Form(...),
    action: str = Form(...),
    db: Session = Depends(get_db)
):
    """Update volunteer status and send notification email."""
    admin_required(request)
    try:
        vol = db.query(Volunteer).get(volunteer_id)
        
        if not vol:
            return {"success": False, "message": "Volunteer not found"}
        
        # Prevent re-update
        if vol.status != "pending":
            return {"success": False, "message": "Action already taken"}

        if action == "approve":
            vol.status = "approved"
            status_text = "APPROVED"
            status_color = "#28a745"
            message_html = "<p>We are excited to welcome you to our volunteer team!</p>"
        elif action == "reject":
            vol.status = "rejected"
            status_text = "REJECTED"
            status_color = "#dc3545"
            message_html = "<p>Thank you for your interest. Unfortunately, we cannot move forward at this time.</p>"
        else:
            return {"success": False, "message": "Invalid action"}

        db.commit()
        
        # Send status update email
        subject_text = f"Volunteer Application Update - {status_text}"
        safe_vol_name = escape(vol.name or "Volunteer")
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
            <div style="max-width: 600px; margin: 0 auto;">
                <h2>Application Status Update</h2>
                <p>Dear {safe_vol_name},</p>
                <div style="background-color: {status_color}; color: white; padding: 15px; border-radius: 5px; margin: 20px 0;">
                    <p style="margin: 0; font-size: 18px; font-weight: bold;">Your Application Status: {status_text}</p>
                </div>
                {message_html}
                <p style="margin-top: 30px; color: #666;">
                    Best regards,<br>
                    <strong>Shri Krishna Udhav Memorial Trust</strong>
                </p>
            </div>
        </body>
        </html>
        """
        
        success = email_service.send_email(vol.email, subject_text, html_content)
        if not success:
            logger.error("Failed to send volunteer status email")
        
        logger.info(f"Volunteer {volunteer_id} status updated to {vol.status}")

        return {"success": True, "status": vol.status}
    
    except Exception as e:
        db.rollback()
        logger.error(f"Volunteer status update error: {str(e)}", exc_info=True)
        return {"success": False, "message": "An error occurred"}
