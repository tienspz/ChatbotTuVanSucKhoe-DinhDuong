from app.services.document.manifest import ManifestDocument
from app.services.structured.models import StructuredSourceMetadata


def source_metadata_from_manifest(
    entry: ManifestDocument,
) -> StructuredSourceMetadata:
    """Map only source fields actually present in the dataset manifest."""
    return StructuredSourceMetadata(
        document_id=entry.document_id,
        title=entry.title,
        source_url=entry.provenance.source_url,
        publisher=entry.applicability.publisher,
        audience=entry.applicability.audience,
        region=entry.applicability.region,
        version=entry.version,
        effective_date=entry.effective_date,
        provenance_type=entry.provenance.provenance_type,
    )
