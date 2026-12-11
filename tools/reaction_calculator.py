from __future__ import annotations
import argparse, json
from app.services.q_value import reaction_calculation, fusion_analysis

p = argparse.ArgumentParser(description="Калькулятор ядерных реакций NRV")
sub = p.add_subparsers(dest="command", required=True)
q = sub.add_parser("q")
q.add_argument("--reactants", required=True, help="Через запятую")
q.add_argument("--products", required=True, help="Через запятую")
q.add_argument("--beam-energy", type=float)
f = sub.add_parser("fusion")
f.add_argument("--projectile", required=True)
f.add_argument("--target", required=True)
f.add_argument("--energy", type=float)
f.add_argument("--points", type=int, default=60)
a = p.parse_args()
if a.command == "q":
    out = reaction_calculation(a.reactants.split(","), a.products.split(","), beam_energy_mev=a.beam_energy)
else:
    out = fusion_analysis(a.projectile, a.target, energy_lab_mev=a.energy, energy_points=a.points)
print(json.dumps(out, ensure_ascii=False, indent=2))
