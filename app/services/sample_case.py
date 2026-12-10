from __future__ import annotations

from typing import Any

from app.services.kb_store import append_dataset_frame, read_dataset_frames
from app.services.optical_model import DEFAULT_FIT_TOLERANCE

SAMPLE_ID = "LEGACY-NRV-SAMPLE-HE3-C14-72"

# The legacy NRV application exposes this case through the Sample button.
# The point set below is a bundled benchmark transcription of that screen,
# including representative point-wise uncertainties.  It is intentionally
# labelled as a legacy benchmark rather than as a substitute for a citable
# EXFOR subentry.
_SAMPLE_POINTS = [
    (6.0, 1.28, 0.18), (10.0, 0.72, 0.10), (13.0, 1.62, 0.20),
    (17.0, 0.55, 0.08), (21.0, 1.10, 0.13), (25.0, 1.55, 0.17),
    (29.0, 2.20, 0.22), (33.0, 2.75, 0.25), (37.0, 3.15, 0.27),
    (41.0, 3.55, 0.28), (45.0, 3.85, 0.30), (49.0, 4.20, 0.32),
    (53.0, 4.55, 0.34), (57.0, 4.05, 0.31), (61.0, 2.60, 0.22),
    (65.0, 1.52, 0.15), (69.0, 0.78, 0.09), (73.0, 0.36, 0.045),
    (77.0, 0.19, 0.025), (81.0, 0.105, 0.014), (85.0, 0.062, 0.009),
    (89.0, 0.041, 0.006), (93.0, 0.030, 0.005), (97.0, 0.022, 0.004),
    (101.0, 0.018, 0.0034), (105.0, 0.014, 0.0028), (109.0, 0.011, 0.0022),
    (113.0, 0.0085, 0.0018), (117.0, 0.0068, 0.0015), (121.0, 0.0052, 0.0012),
    (125.0, 0.0040, 0.0010), (129.0, 0.0052, 0.0012), (133.0, 0.0063, 0.0015),
    (137.0, 0.0043, 0.0011), (141.0, 0.0031, 0.0009), (145.0, 0.0040, 0.0010),
    (149.0, 0.0028, 0.0008), (153.0, 0.0042, 0.0011), (157.0, 0.0084, 0.0018),
    (161.0, 0.0048, 0.0012), (165.0, 0.0080, 0.0017), (169.0, 0.020, 0.004),
    (173.0, 0.041, 0.008), (177.0, 0.082, 0.015),
]


def sample_dataset() -> dict[str, Any]:
    return {
        "id": SAMPLE_ID,
        "title": "Legacy NRV Sample: 3He + 14C at 72 MeV",
        "reaction": "He-3 + C-14 elastic",
        "projectile": "He-3",
        "target": "C-14",
        "energy_mev": 72.0,
        "energy_frame": "lab",
        "reaction_type": "elastic",
        "observable": "differential_cross_section_ratio_to_rutherford",
        "x_unit": "deg",
        "y_unit": "ratio_to_Rutherford",
        "points": [
            {"angle_deg": angle, "value": value, "uncertainty": error}
            for angle, value, error in _SAMPLE_POINTS
        ],
        "metadata": {
            "authors": ["Legacy NRV benchmark"],
            "comment": (
                "Bundled regression case reconstructed from the legacy NRV Sample screen. "
                "Use a selected EXFOR subentry for a publication-grade result."
            ),
            "legacy_sample": True,
            "uncertainty_kind": "absolute",
            "angle_frame": "cm",
            "source_kind": "legacy_nrv_sample",
        },
        "provenance": {
            "source": "legacy_nrv_sample_screen",
            "citation_status": "benchmark_only",
            "transcription": "bundled",
        },
    }


def ensure_sample_dataset() -> dict[str, Any]:
    for item in read_dataset_frames(0, include_archived=True, include_deleted=True):
        if str(item.get("id")) == SAMPLE_ID:
            return {"saved": False, "duplicate": True, "record": item}
    return append_dataset_frame(sample_dataset(), source="legacy_nrv_sample")


def sample_profile() -> dict[str, Any]:
    return {
        "name": "Sample",
        "workspace": {
            "projectile": "He-3",
            "target": "C-14",
            "energy_mev": 72.0,
            "energy_frame": "lab",
            "channel": "elastic",
            "dataset_frame_id": SAMPLE_ID,
        },
        "optical_parameters": {
            "energy_frame": "lab",
            "real_form": "volume",
            "imaginary_form": "superposition",
            "potential_mode": "woods_saxon",
            "v0": 112.382,
            "r0": 0.435,
            "a": 0.86,
            "surface_v0": 0.0,
            "w0": 4.477,
            "imag_r0": 1.839,
            "imag_a": 0.469,
            "surface_w0": 6.8,
            "surface_imag_r0": 0.633,
            "surface_imag_a": 0.425,
            "projectile_radius_r0": 1.2,
            "target_radius_r0": 1.2,
            "coulomb_r0": 0.65,
            "projectile_coulomb_r0": 0.65,
            "target_coulomb_r0": 0.65,
            "projectile_spin": 0.5,
            "spin_orbit_mode": "j_split",
            "spin_orbit_v0": 0.9,
            "spin_orbit_w0": 0.0,
            "spin_orbit_real_r0": 0.96,
            "spin_orbit_real_a": 0.444,
            "rmax": 20.0,
            "radial_step": 0.11,
            "lmax": 56,
            "output_angle_min_deg": 1.0,
            "output_angle_max_deg": 179.0,
            "output_angle_step_deg": 1.0,
            "fit_max_nfev": 50,
            "fit_relative_tolerance": DEFAULT_FIT_TOLERANCE,
            "fit_max_relative_change": 0.10,
        },
        "notes": [
            "The profile reproduces the values shown by the legacy NRV Sample workflow.",
            "The bundled points are a regression benchmark; EXFOR selection remains the scientific data route.",
        ],
    }

