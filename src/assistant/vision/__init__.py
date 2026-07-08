"""Screen understanding: OCR, region selection, PDF text, and screen description.

Scoped to text extraction and a vision-model "describe my screen" flow.
Icon/button detection and chart understanding are a deliberate later
follow-up - not started here. OCR and PDF backends are lazy-imported so the
package loads without them; a missing backend surfaces as a clean
``AutomationError(kind="backend_missing")`` at call time.
"""
