"""
Media Catalog — scaffolding for the upcoming movie & series Discover feature.

This package deliberately contains **no** site scrapers and **no** stream
harvesters.  It defines the data model, local storage and provider interfaces
so that authorised sources (licensed metadata, public-domain archives, the
user's own files and their paid IPTV provider) can be plugged in later.
"""
from .models import MediaItem, MediaKind, MediaSource, SourceType
from .service import MediaCatalogService, FEATURE_STATUS

__all__ = [
    "MediaItem",
    "MediaKind",
    "MediaSource",
    "SourceType",
    "MediaCatalogService",
    "FEATURE_STATUS",
]
