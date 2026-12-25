"""Every main menu entry, in sidebar order.

To add one: create a folder here with a Feature subclass (see base.py)
and add it to FEATURES.
"""

from app.features.document_finder import DocumentFinderFeature
from app.features.design_document import DesignDocumentFeature
from app.features.release_notes import ReleaseNotesFeature
from app.features.impact_analysis import ImpactAnalysisFeature
from app.features.deployment_plan import DeploymentPlanFeature
from app.features.deployment_dashboard import DeploymentDashboardFeature


FEATURES = [
    DocumentFinderFeature,
    DesignDocumentFeature,
    ReleaseNotesFeature,
    ImpactAnalysisFeature,
    DeploymentPlanFeature,
    DeploymentDashboardFeature
]
