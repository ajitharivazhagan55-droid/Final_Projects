from datetime import date
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from flask import Blueprint, current_app, jsonify, request, send_from_directory
from flask_login import current_user
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from ..audit import record_event
from ..auth.access import can_access_survey, survey_access_error
from ..auth.decorators import require_role
from ..extensions import db
from ..extraction.service import extract_from_document
from ..models.survey import Document, ExtractedRequirement, SurveyUpload

bp = Blueprint("uploads", __name__)

_OPENXML_MIME_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
_SAMPLE_FILES = {
    "miranova_synthetic_survey_2027_formatted.pdf",
    "miranova_synthetic_survey_2027_scenarios.docx",
    "miranova_synthetic_survey_2027_scenarios.xlsx",
}


def _validate_file(
    filename: str,
    data: bytes,
    mimetype: str,
    allowed_extensions: set[str],
) -> str | None:
    extension = Path(filename).suffix.lower()
    if extension not in {f".{item.lower().lstrip('.')}" for item in allowed_extensions}:
        return "Unsupported file extension"

    expected_mimetype = "application/pdf" if extension == ".pdf" else _OPENXML_MIME_TYPES.get(extension)
    if mimetype not in {expected_mimetype, "application/octet-stream", "application/zip"}:
        return "File MIME type does not match its extension"
    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            return "File content does not match PDF format"
        return None

    if extension not in _OPENXML_MIME_TYPES or not data.startswith(b"PK"):
        return "File content does not match a supported Office document"

    try:
        with ZipFile(BytesIO(data)) as archive:
            required_member = "word/document.xml" if extension == ".docx" else "xl/workbook.xml"
            if required_member not in archive.namelist():
                return "Office document is missing its required content"
    except BadZipFile:
        return "Office document is not a valid ZIP package"
    return None


@bp.get("")
@require_role("Analyst", "Reviewer", "Administrator")
def list_uploads():
    uploads = SurveyUpload.query.order_by(SurveyUpload.created_at.desc()).all()
    return jsonify({
        "uploads": [upload.to_dict() for upload in uploads if can_access_survey(upload)]
    })


@bp.get("/samples/<path:filename>")
@require_role("Analyst")
def download_sample(filename: str):
    if filename not in _SAMPLE_FILES:
        return jsonify({"error": "Sample file not found"}), 404
    return send_from_directory(
        Path(current_app.config["UPLOAD_FOLDER"]).resolve(),
        filename,
        as_attachment=True,
    )


@bp.post("")
@require_role("Analyst")
def create_upload():
    uploaded_file = request.files.get("file")
    if uploaded_file is None or not uploaded_file.filename:
        return jsonify({"error": "A survey document is required"}), 400

    safe_name = secure_filename(uploaded_file.filename)
    if not safe_name:
        return jsonify({"error": "The uploaded filename is invalid"}), 400

    data = uploaded_file.read()
    error = _validate_file(
        safe_name, data, uploaded_file.mimetype.lower(),
        current_app.config["ALLOWED_EXTENSIONS"],
    )
    if error:
        return jsonify({"error": error}), 400
    effective_date = request.form.get("effective_date", "2027-01-01")
    try:
        parsed_effective_date = date.fromisoformat(effective_date)
    except ValueError:
        return jsonify({"error": "effective_date must use YYYY-MM-DD format"}), 400
    if parsed_effective_date.isoformat() != effective_date:
        return jsonify({"error": "effective_date must use YYYY-MM-DD format"}), 400

    storage_dir = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    storage_dir.mkdir(parents=True, exist_ok=True)
    storage_path = storage_dir / f"{uuid4().hex}{Path(safe_name).suffix.lower()}"
    storage_path.write_bytes(data)

    survey_upload = SurveyUpload(
        name=safe_name,
        state=request.form.get("state", "Miranova").strip() or "Miranova",
        line_of_business=request.form.get(
            "line_of_business", "Private Passenger Auto"
        ).strip() or "Private Passenger Auto",
        survey_version=request.form.get("survey_version", "MIR-DOI-Survey-2027.01"),
        effective_date=effective_date,
        created_by_id=current_user.id,
    )
    document = Document(
        filename=safe_name,
        file_type=Path(safe_name).suffix.lower().lstrip("."),
        storage_path=str(storage_path),
        status="Uploaded",
    )
    survey_upload.documents.append(document)
    db.session.add(survey_upload)
    db.session.flush()
    record_event(
        "SurveyUpload", survey_upload.id, "upload_created",
        current_user.id, f"filename={safe_name}",
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        storage_path.unlink(missing_ok=True)
        current_app.logger.exception("Unable to persist uploaded survey metadata")
        return jsonify({"error": "Unable to save the uploaded survey"}), 500

    return jsonify({
        "upload": survey_upload.to_dict(),
        "document": document.to_dict(),
        "synthetic_data": True,
    }), 201


@bp.get("/<int:upload_id>")
@require_role("Analyst", "Reviewer", "Administrator")
def get_upload(upload_id: int):
    upload = db.session.get(SurveyUpload, upload_id)
    if upload is None:
        return jsonify({"error": "Survey upload not found"}), 404
    access_error = survey_access_error(upload)
    if access_error:
        return access_error
    return jsonify({
        "upload": upload.to_dict(),
        "documents": [document.to_dict() for document in upload.documents],
        "scenarios": [scenario.to_dict() for scenario in upload.scenarios],
        "templates": [template.to_dict() for template in upload.templates],
    })


@bp.post("/<int:upload_id>/extract")
@require_role("Analyst")
def extract_upload(upload_id: int):
    upload = db.session.get(SurveyUpload, upload_id)
    if upload is None:
        return jsonify({"error": "Survey upload not found"}), 404
    access_error = survey_access_error(upload)
    if access_error:
        return access_error
    if not upload.documents:
        return jsonify({"error": "Survey upload has no document to extract"}), 422
    pending_documents = [
        document for document in upload.documents if document.status != "Extracted"
    ]
    if not pending_documents:
        return jsonify({"error": "Survey upload has already been extracted"}), 409

    results = []
    for document in pending_documents:
        result = extract_from_document(document, current_user.id)
        if result.get("error"):
            db.session.commit()
            return jsonify({
                "error": result["error"],
                "document_id": document.id,
                "status": document.status,
            }), 422
        results.append({"document_id": document.id, **result})
    upload.status = "Extracted"
    db.session.commit()
    return jsonify({"upload": upload.to_dict(), "extraction": results})


@bp.get("/<int:upload_id>/requirements")
@require_role("Analyst", "Reviewer", "Administrator")
def get_requirements(upload_id: int):
    upload = db.session.get(SurveyUpload, upload_id)
    if upload is None:
        return jsonify({"error": "Survey upload not found"}), 404
    access_error = survey_access_error(upload)
    if access_error:
        return access_error
    requirements = (
        ExtractedRequirement.query
        .filter_by(upload_id=upload_id)
        .order_by(ExtractedRequirement.id)
        .all()
    )
    result = []
    for requirement in requirements:
        item = requirement.to_dict()
        instruction = requirement.source_instruction
        if instruction:
            item["source"] = {
                "page_number": instruction.page_number,
                "section_ref": instruction.section_ref,
                "document_name": instruction.document.filename,
                "source_text": instruction.source_text,
            }
        result.append(item)
    return jsonify({"requirements": result})
