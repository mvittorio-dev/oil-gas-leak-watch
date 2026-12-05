"""Satellite monitoring of oil and gas leaks: methane plumes and oil slicks."""
from .attribution import attribute, persistent_sources
from .detections import combine, normalize
from .methane_s2 import column_enhancement, ime_source_rate, mbmp, mbsp, plume_mask
from .sar_slicks import dark_spots, score_spots, spot_features, train_classifier
from .tropomi import hotspots, xch4_anomaly

__all__ = ["mbsp", "mbmp", "column_enhancement", "plume_mask", "ime_source_rate", "hotspots",
           "xch4_anomaly", "dark_spots", "spot_features", "score_spots", "train_classifier",
           "normalize", "combine", "attribute", "persistent_sources"]
__version__ = "0.1.0"
