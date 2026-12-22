import json
from datetime import datetime, timezone

from ..extensions import db


def _now():
    return datetime.now(timezone.utc)


class SurveyUpload(db.Model):
    __tablename__ = "survey_uploads"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    state = db.Column(db.String(50), default="Miranova")
    line_of_business = db.Column(db.String(100), default="Private Passenger Auto")
    survey_version = db.Column(db.String(100))
    effective_date = db.Column(db.String(20))
    status = db.Column(db.String(50), default="Uploaded")
    created_at = db.Column(db.DateTime, default=_now)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    documents = db.relationship("Document", back_populates="upload", cascade="all, delete-orphan")
    scenarios = db.relationship("Scenario", back_populates="upload", cascade="all, delete-orphan")
    templates = db.relationship("SubmissionTemplate", back_populates="upload")

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "state": self.state,
            "line_of_business": self.line_of_business,
            "survey_version": self.survey_version,
            "effective_date": self.effective_date,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "document_count": len(self.documents),
            "scenario_count": len(self.scenarios),
        }


class Document(db.Model):
    __tablename__ = "documents"
    id = db.Column(db.Integer, primary_key=True)
    upload_id = db.Column(db.Integer, db.ForeignKey("survey_uploads.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(10))
    storage_path = db.Column(db.String(500))
    page_count = db.Column(db.Integer)
    status = db.Column(db.String(50), default="Pending")
    extraction_method = db.Column(db.String(50))
    upload = db.relationship("SurveyUpload", back_populates="documents")
    instructions = db.relationship("SourceInstruction", back_populates="document", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id, "filename": self.filename, "file_type": self.file_type,
            "page_count": self.page_count, "status": self.status,
            "extraction_method": self.extraction_method,
        }


class SourceInstruction(db.Model):
    __tablename__ = "source_instructions"
    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"), nullable=False)
    source_text = db.Column(db.Text, nullable=False)
    page_number = db.Column(db.Integer)
    section_ref = db.Column(db.String(100))
    document = db.relationship("Document", back_populates="instructions")
    requirements = db.relationship("ExtractedRequirement", back_populates="source_instruction")

    def to_dict(self):
        return {
            "id": self.id, "source_text": self.source_text,
            "page_number": self.page_number, "section_ref": self.section_ref,
        }


class ExtractedRequirement(db.Model):
    __tablename__ = "extracted_requirements"
    id = db.Column(db.Integer, primary_key=True)
    source_instruction_id = db.Column(db.Integer, db.ForeignKey("source_instructions.id"))
    upload_id = db.Column(db.Integer, db.ForeignKey("survey_uploads.id"))
    requirement_type = db.Column(db.String(50))
    description = db.Column(db.Text)
    confidence = db.Column(db.Float, default=0.8)
    verification_status = db.Column(db.String(50), default="Needs Review")
    extraction_method = db.Column(db.String(50), default="deterministic")
    reviewer_comment = db.Column(db.Text)
    source_instruction = db.relationship("SourceInstruction", back_populates="requirements")

    def to_dict(self):
        return {
            "id": self.id, "requirement_type": self.requirement_type,
            "description": self.description, "confidence": self.confidence,
            "verification_status": self.verification_status,
            "extraction_method": self.extraction_method,
            "source_instruction_id": self.source_instruction_id,
        }


class Scenario(db.Model):
    __tablename__ = "scenarios"
    id = db.Column(db.Integer, primary_key=True)
    upload_id = db.Column(db.Integer, db.ForeignKey("survey_uploads.id"), nullable=False)
    scenario_code = db.Column(db.String(10), nullable=False)
    description = db.Column(db.Text)
    driver_profile = db.Column(db.String(200))
    vehicle_year = db.Column(db.Integer)
    vehicle_type = db.Column(db.String(100))
    limits = db.Column(db.String(200))
    deductible = db.Column(db.String(100))
    discounts = db.Column(db.String(200))
    tier = db.Column(db.String(50))
    edge_condition = db.Column(db.String(200))
    status = db.Column(db.String(50), default="Draft")
    upload = db.relationship("SurveyUpload", back_populates="scenarios")
    mappings = db.relationship("ScenarioMapping", back_populates="scenario", cascade="all, delete-orphan")
    rating_runs = db.relationship("RatingRun", back_populates="scenario")
    anomalies = db.relationship("AnomalyException", back_populates="scenario")

    def to_dict(self):
        return {
            "id": self.id, "scenario_code": self.scenario_code,
            "description": self.description, "driver_profile": self.driver_profile,
            "vehicle_year": self.vehicle_year, "vehicle_type": self.vehicle_type,
            "limits": self.limits, "deductible": self.deductible,
            "discounts": self.discounts, "tier": self.tier,
            "edge_condition": self.edge_condition, "status": self.status,
            "upload_id": self.upload_id,
        }


class ScenarioMapping(db.Model):
    __tablename__ = "scenario_mappings"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.Integer, db.ForeignKey("scenarios.id"), nullable=False)
    source_instruction_id = db.Column(db.Integer, db.ForeignKey("source_instructions.id"))
    field_name = db.Column(db.String(100), nullable=False)
    mapped_value = db.Column(db.String(500))
    source_text = db.Column(db.Text)
    confidence = db.Column(db.Float, default=0.8)
    verification_status = db.Column(db.String(50), default="Needs Review")
    reviewer_comment = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)
    scenario = db.relationship("Scenario", back_populates="mappings")

    def to_dict(self):
        return {
            "id": self.id, "scenario_id": self.scenario_id,
            "field_name": self.field_name, "mapped_value": self.mapped_value,
            "source_text": self.source_text, "confidence": self.confidence,
            "verification_status": self.verification_status,
            "reviewer_comment": self.reviewer_comment,
            "source_instruction_id": self.source_instruction_id,
        }


class RatingConfigurationVersion(db.Model):
    __tablename__ = "rating_config_versions"
    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.String(50), nullable=False)
    engine_name = db.Column(db.String(200), default="Miranova Deterministic Survey Simulator")
    effective_date = db.Column(db.String(20))
    base_premium = db.Column(db.Float, default=1000.0)
    age_factor_young = db.Column(db.Float, default=1.45)
    age_factor_experienced = db.Column(db.Float, default=0.90)
    suv_factor = db.Column(db.Float, default=1.15)
    higher_limits_factor = db.Column(db.Float, default=1.20)
    home_discount = db.Column(db.Float, default=0.95)
    created_at = db.Column(db.DateTime, default=_now)
    runs = db.relationship("RatingRun", back_populates="config_version")

    def to_dict(self):
        return {
            "id": self.id, "version": self.version, "engine_name": self.engine_name,
            "effective_date": self.effective_date, "base_premium": self.base_premium,
        }


class RatingInput(db.Model):
    __tablename__ = "rating_inputs"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.Integer, db.ForeignKey("scenarios.id"))
    field_name = db.Column(db.String(100))
    field_value = db.Column(db.String(500))
    is_missing = db.Column(db.Boolean, default=False)


class RatingRun(db.Model):
    __tablename__ = "rating_runs"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.Integer, db.ForeignKey("scenarios.id"), nullable=False)
    config_version_id = db.Column(db.Integer, db.ForeignKey("rating_config_versions.id"))
    engine_mode = db.Column(db.String(50), default="SIMULATED_RATING_ENGINE")
    engine_version = db.Column(db.String(50))
    output_premium = db.Column(db.Float)
    status = db.Column(db.String(50), default="Completed")
    run_at = db.Column(db.DateTime, default=_now)
    scenario = db.relationship("Scenario", back_populates="rating_runs")
    config_version = db.relationship("RatingConfigurationVersion", back_populates="runs")
    input_values = db.relationship("RatingInputValue", back_populates="run", cascade="all, delete-orphan")
    output_values = db.relationship("RatingOutputValue", back_populates="run", cascade="all, delete-orphan")
    traces = db.relationship("CalculationTrace", back_populates="run", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id, "scenario_id": self.scenario_id,
            "engine_mode": self.engine_mode,
            "engine_name": self.config_version.engine_name if self.config_version else None,
            "engine_version": self.engine_version,
            "configuration_version": self.config_version.version if self.config_version else None,
            "output_premium": self.output_premium,
            "status": self.status,
            "run_at": self.run_at.isoformat() if self.run_at else None,
            "config_version_id": self.config_version_id,
        }


class RatingInputValue(db.Model):
    __tablename__ = "rating_input_values"
    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("rating_runs.id"), nullable=False)
    field_name = db.Column(db.String(100))
    field_value = db.Column(db.String(500))
    run = db.relationship("RatingRun", back_populates="input_values")


class RatingOutputValue(db.Model):
    __tablename__ = "rating_output_values"
    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("rating_runs.id"), nullable=False)
    field_name = db.Column(db.String(100))
    field_value = db.Column(db.String(500))
    run = db.relationship("RatingRun", back_populates="output_values")


class CalculationTrace(db.Model):
    __tablename__ = "calculation_traces"
    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("rating_runs.id"), nullable=False)
    step_order = db.Column(db.Integer)
    step_name = db.Column(db.String(100))
    factor_name = db.Column(db.String(100))
    factor_value = db.Column(db.Float)
    running_premium = db.Column(db.Float)
    note = db.Column(db.Text)
    run = db.relationship("RatingRun", back_populates="traces")

    def to_dict(self):
        return {
            "step_order": self.step_order, "step_name": self.step_name,
            "factor_name": self.factor_name, "factor_value": self.factor_value,
            "running_premium": round(self.running_premium, 2) if self.running_premium else None,
            "note": self.note,
        }


class HistoricalSurvey(db.Model):
    __tablename__ = "historical_surveys"
    id = db.Column(db.Integer, primary_key=True)
    survey_version = db.Column(db.String(100))
    effective_date = db.Column(db.String(20))
    template_version = db.Column(db.String(50))
    premiums = db.relationship("HistoricalPremium", back_populates="survey", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id, "survey_version": self.survey_version,
            "effective_date": self.effective_date, "template_version": self.template_version,
        }


class HistoricalPremium(db.Model):
    __tablename__ = "historical_premiums"
    id = db.Column(db.Integer, primary_key=True)
    historical_survey_id = db.Column(db.Integer, db.ForeignKey("historical_surveys.id"), nullable=False)
    scenario_code = db.Column(db.String(10))
    prior_premium = db.Column(db.Float)
    factor_version = db.Column(db.String(50))
    change_note = db.Column(db.Text)
    input_snapshot = db.Column(db.Text)
    survey = db.relationship("HistoricalSurvey", back_populates="premiums")

    def to_dict(self):
        return {
            "id": self.id, "scenario_code": self.scenario_code,
            "prior_premium": self.prior_premium,
            "factor_version": self.factor_version,
            "change_note": self.change_note,
            "input_snapshot": json.loads(self.input_snapshot) if self.input_snapshot else None,
            "survey_version": self.survey.survey_version if self.survey else None,
            "effective_date": self.survey.effective_date if self.survey else None,
        }


class AnomalyException(db.Model):
    __tablename__ = "anomaly_exceptions"
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.Integer, db.ForeignKey("scenarios.id"))
    upload_id = db.Column(db.Integer, db.ForeignKey("survey_uploads.id"))
    rule_id = db.Column(db.String(20))
    exception_type = db.Column(db.String(100))
    severity = db.Column(db.String(20), default="High")
    affected_field = db.Column(db.String(100))
    observed_value = db.Column(db.String(500))
    expected_behavior = db.Column(db.Text)
    is_blocking = db.Column(db.Boolean, default=True)
    status = db.Column(db.String(50), default="Open")
    created_at = db.Column(db.DateTime, default=_now)
    scenario = db.relationship("Scenario", back_populates="anomalies")
    resolution = db.relationship("ReviewerResolution", back_populates="exception", uselist=False)

    def to_dict(self):
        return {
            "id": self.id, "scenario_id": self.scenario_id,
            "rule_id": self.rule_id, "exception_type": self.exception_type,
            "severity": self.severity, "affected_field": self.affected_field,
            "observed_value": self.observed_value,
            "expected_behavior": self.expected_behavior,
            "is_blocking": self.is_blocking, "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ReviewerResolution(db.Model):
    __tablename__ = "reviewer_resolutions"
    id = db.Column(db.Integer, primary_key=True)
    exception_id = db.Column(db.Integer, db.ForeignKey("anomaly_exceptions.id"), unique=True)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    resolution_comment = db.Column(db.Text, nullable=False)
    resolved_at = db.Column(db.DateTime, default=_now)
    exception = db.relationship("AnomalyException", back_populates="resolution")

    def to_dict(self):
        return {
            "id": self.id, "exception_id": self.exception_id,
            "resolution_comment": self.resolution_comment,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }


class SubmissionTemplate(db.Model):
    __tablename__ = "submission_templates"
    id = db.Column(db.Integer, primary_key=True)
    upload_id = db.Column(db.Integer, db.ForeignKey("survey_uploads.id"), nullable=False)
    version = db.Column(db.String(50), default="1.0")
    status = db.Column(db.String(50), default="Draft")
    generated_at = db.Column(db.DateTime, default=_now)
    upload = db.relationship("SurveyUpload", back_populates="templates")
    columns = db.relationship("TemplateColumn", back_populates="template", cascade="all, delete-orphan")
    values = db.relationship("TemplateValue", back_populates="template", cascade="all, delete-orphan")
    approval = db.relationship("Approval", back_populates="template", uselist=False)

    def to_dict(self):
        return {
            "id": self.id, "upload_id": self.upload_id,
            "version": self.version, "status": self.status,
            "generated_at": self.generated_at.isoformat() if self.generated_at else None,
        }


class TemplateColumn(db.Model):
    __tablename__ = "template_columns"
    id = db.Column(db.Integer, primary_key=True)
    template_id = db.Column(db.Integer, db.ForeignKey("submission_templates.id"), nullable=False)
    column_name = db.Column(db.String(100))
    column_order = db.Column(db.Integer)
    template = db.relationship("SubmissionTemplate", back_populates="columns")


class TemplateValue(db.Model):
    __tablename__ = "template_values"
    id = db.Column(db.Integer, primary_key=True)
    template_id = db.Column(db.Integer, db.ForeignKey("submission_templates.id"), nullable=False)
    scenario_code = db.Column(db.String(10))
    column_name = db.Column(db.String(100))
    value = db.Column(db.String(500))
    source_instruction_id = db.Column(db.Integer, db.ForeignKey("source_instructions.id"))
    is_mapped = db.Column(db.Boolean, default=True)
    template = db.relationship("SubmissionTemplate", back_populates="values")

    def to_dict(self):
        return {
            "id": self.id, "scenario_code": self.scenario_code,
            "column_name": self.column_name, "value": self.value,
            "is_mapped": self.is_mapped,
            "source_instruction_id": self.source_instruction_id,
        }


class Approval(db.Model):
    __tablename__ = "approvals"
    id = db.Column(db.Integer, primary_key=True)
    template_id = db.Column(db.Integer, db.ForeignKey("submission_templates.id"), unique=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    decision = db.Column(db.String(20), nullable=False)
    comment = db.Column(db.Text, nullable=False)
    decided_at = db.Column(db.DateTime, default=_now)
    template_version_snapshot = db.Column(db.String(50))
    template = db.relationship("SubmissionTemplate", back_populates="approval")

    def to_dict(self):
        return {
            "id": self.id, "template_id": self.template_id,
            "decision": self.decision, "comment": self.comment,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "template_version_snapshot": self.template_version_snapshot,
        }


class AuditEvent(db.Model):
    __tablename__ = "audit_events"
    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(100))
    entity_id = db.Column(db.Integer)
    action = db.Column(db.String(100))
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    actor = db.relationship("User")
    detail = db.Column(db.Text)
    occurred_at = db.Column(db.DateTime, default=_now)

    def to_dict(self):
        return {
            "id": self.id, "entity_type": self.entity_type,
            "entity_id": self.entity_id, "action": self.action,
            "actor_id": self.actor_id,
            "actor": self.actor.username if self.actor else "System",
            "detail": self.detail,
            "occurred_at": self.occurred_at.isoformat() if self.occurred_at else None,
        }
