"""Create the browser fixture in a new, empty DEV test storage before starting uvicorn."""

import json
import os
from pathlib import Path


def seed():
    root = Path(os.environ["NRV_STORAGE_ROOT"]).resolve()
    if not root.is_relative_to(Path(__file__).resolve().parents[1] / "test-results"):
        raise ValueError("Set NRV_STORAGE_ROOT under DEV/test-results")
    path = root / "kb/datasets/dataset_frames.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as output:
        for name, pairs in {
            "A": [(10, 5), (20, 2)],
            "Ap": [(20.00001, 2.00001), (10, 5)],
            "C": [(10, 5), (20, 2)],
            "B": [(20, 8), (30, 3)],
            "X": [(2, 5)],
            "Y": [(10, 2)],
            **{f"X{i}": [(v, 5)] for i, v in enumerate([2.000049, 2.000050, 2.000051])},
            **{f"Y{i}": [(10, v)] for i, v in enumerate([2.000049, 2.000050, 2.000051])},
        }.items():
            source = name[0]
            frame = dict(
                id=name,
                title=name,
                source="manual",
                source_id="Exp-" + source,
                authors=["Dr. " + source],
                reference="Journal " + source,
                projectile="p",
                target="V-51",
                reaction_type="elastic",
                energy_mev=7.25,
                energy_frame="lab",
                angle_frame="cm",
                value_frame="cm",
                x_unit="deg",
                y_unit="mb/sr",
                observable="differential_cross_section",
                points_count=len(pairs),
                points=[dict(angle_deg=x, value=y, uncertainty=0.3) for x, y in pairs],
            )
            print(json.dumps(frame), file=output)


if __name__ == "__main__":
    seed()
