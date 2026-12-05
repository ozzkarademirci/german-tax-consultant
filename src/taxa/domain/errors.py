"""Domain errors. Adapters translate foreign failures into these; use cases only catch these."""


class TaxaError(Exception):
    """Base class for all expected, user-reportable errors."""


class InvalidAmount(TaxaError):
    """A monetary amount could not be parsed."""


class InvalidDate(TaxaError):
    """A date could not be parsed."""


class UnsupportedFormat(TaxaError):
    """No parser supports the given document."""


class DocumentNotFound(TaxaError):
    """The file to import does not exist or is not readable."""


class NoTextLayer(TaxaError):
    """A PDF has no extractable text (probably scanned); not supported in v1."""


class InvalidCatalog(TaxaError):
    """The catalog is malformed (duplicate ids, missing fields, bad direction)."""


class UnknownCategory(TaxaError):
    """A category id is not part of the catalog."""


class StorageCorrupt(TaxaError):
    """A persisted data file is unreadable or malformed."""


class InvalidLLMOutput(TaxaError):
    """The LLM answer is not usable (not JSON, wrong shape)."""


class LLMUnavailable(TaxaError):
    """The LLM backend cannot be reached or refused the request."""


class RemoteLLMNotAllowed(TaxaError):
    """A non-loopback LLM endpoint was configured without explicit opt-in."""
