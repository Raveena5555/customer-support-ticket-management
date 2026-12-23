from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, rate_limit
from app.models import Attachment, User
from app.routers.tickets import get_ticket_or_404
from app.schemas import AttachmentOut

router = APIRouter(prefix="/tickets/{ticket_id}/attachments", tags=["attachments"])

MAX_BYTES = 5 * 1024 * 1024
MAX_PER_TICKET = 10
# extension -> (content type, allowed leading bytes)
ALLOWED = {
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    "pdf": ("application/pdf", (b"%PDF-",)),
    "txt": ("text/plain", (b"",)),
}


@router.post("", response_model=AttachmentOut, status_code=201)
def upload(ticket_id: int, file: UploadFile, db: Session = Depends(get_db), user: User = Depends(rate_limit)):
    ticket = get_ticket_or_404(db, ticket_id, user)
    name = (file.filename or "").replace("\\", "/").split("/")[-1]
    ext = name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED:
        raise HTTPException(400, "Allowed file types: PNG, JPG, GIF, PDF, TXT")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 5 MB")
    content_type, signatures = ALLOWED[ext]
    if not data or not data.startswith(signatures):
        raise HTTPException(400, "File is empty or does not match its type")
    if len(ticket.attachments) >= MAX_PER_TICKET:
        raise HTTPException(400, f"A ticket can have at most {MAX_PER_TICKET} files")
    attachment = Attachment(uploader_id=user.id, filename=name[-200:], content_type=content_type, size=len(data), data=data)
    ticket.attachments.append(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment


@router.get("", response_model=list[AttachmentOut])
def list_attachments(ticket_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return get_ticket_or_404(db, ticket_id, user).attachments


@router.get("/{attachment_id}")
def download(ticket_id: int, attachment_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    get_ticket_or_404(db, ticket_id, user)
    a = db.get(Attachment, attachment_id)
    if not a or a.ticket_id != ticket_id:
        raise HTTPException(404, "Attachment not found")
    # Always download, never render in the page.
    return Response(a.data, media_type=a.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(a.filename)}",
        "X-Content-Type-Options": "nosniff",
    })
