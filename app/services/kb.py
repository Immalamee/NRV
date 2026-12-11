from __future__ import annotations

import re
from typing import Any

import yaml

from app.config import KB_ROOT
from app.services.dataset_frame import best_match
from app.services.kb_store import (
    overview as storage_overview,
    read_dataset_frames,
    read_generated_frames,
    read_rules,
)
from app.services.nuclear_utils import extract_entities


class KnowledgeBase:
    def __init__(self):
        self.reload()

    def _yaml(self, name: str) -> dict[str, Any]:
        path = KB_ROOT / name
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as stream:
            return yaml.safe_load(stream) or {}

    def reload(self) -> None:
        self.ontology = self._yaml("ontology.yaml")
        self.frames = self._yaml("frames.yaml")
        self.graphs = self._yaml("decision_graph.yaml")
        self.semantics = self._yaml("semantics.yaml")

    def summary(self) -> dict[str, Any]:
        return {
            **storage_overview(),
            "ontology_classes": list((self.ontology.get("classes") or {}).keys()),
            "relations": list((self.ontology.get("relations") or {}).keys()),
            "task_frames": list((self.frames.get("frames") or {}).keys()),
            "decision_graphs": list((self.graphs.get("graphs") or {}).keys()),
            "semantic_tasks": list((self.semantics.get("tasks") or {}).keys()),
        }

    def route_query(self, query: str) -> dict[str, Any]:
        entities = extract_entities(query)
        scores = self._score(query, entities)
        task = max(scores, key=scores.get) if scores else "OUT_OF_SCOPE"
        if scores.get(task, 0) < 1.0:
            task = "OUT_OF_SCOPE"
        frame = (self.frames.get("frames") or {}).get(task, {})
        graph = (self.graphs.get("graphs") or {}).get(task, {})
        rules = self._match_rules(query, task, entities)
        datasets = self._match_datasets(entities)
        missing = self._missing(frame, entities, datasets)
        confidence = (
            0.15
            if task == "OUT_OF_SCOPE"
            else min(
                0.96,
                0.42
                + 0.18 * bool(entities["reactions"])
                + 0.08 * bool(entities["energies"])
                + 0.12 * bool(rules)
                + 0.12 * bool(datasets)
                - 0.025 * len(missing),
            )
        )
        return {
            "query": query,
            "task_type": task,
            "task_scores": scores,
            "entities": entities,
            "frame": frame,
            "recommended_modules": frame.get("recommended_modules", []),
            "required_inputs": frame.get("required_inputs", []),
            "missing_inputs": missing,
            "outputs": frame.get("outputs", []),
            "decision_steps": self._decision_steps(graph.get("steps", []), entities, datasets, missing),
            "matched_rules": rules[:10],
            "matched_dataset_frames": datasets[:5],
            "generated_knowledge_frames": read_generated_frames(5),
            "confidence": round(max(0.05, confidence), 3),
            "explanation": frame.get(
                "explanation", "Запрос маршрутизирован по семантике, фреймам и графу решений NRV."
            ),
            "next_actions": self._next_actions(task, entities, datasets, missing),
        }

    def _score(self, query: str, entities: dict[str, Any]) -> dict[str, float]:
        low = query.lower()
        scores: dict[str, float] = {}
        for task, spec in (self.semantics.get("tasks") or {}).items():
            score = 0.0
            for keyword in spec.get("keywords", []):
                if str(keyword).lower() in low:
                    score += 1.4
            for phrase in spec.get("phrases", []):
                if str(phrase).lower() in low:
                    score += 2.6
            scores[task] = score
        reactions = entities.get("reactions") or []
        if reactions:
            reaction = reactions[0]
            p = reaction.get("projectile") or {}
            t = reaction.get("target") or {}
            p_a, t_a = int(p.get("a") or 0), int(t.get("a") or 0)
            if reaction.get("channel") == "elastic":
                scores["ELASTIC_SCATTERING_TASK"] = scores.get("ELASTIC_SCATTERING_TASK", 0) + 4.0
            if p_a >= 6 and t_a >= 40:
                scores["FUSION_TASK"] = scores.get("FUSION_TASK", 0) + 2.0
            if p_a <= 4 and t_a >= 6:
                scores["ELASTIC_SCATTERING_TASK"] = scores.get("ELASTIC_SCATTERING_TASK", 0) + 0.8
            for task in ("ELASTIC_SCATTERING_TASK", "FUSION_TASK", "Q_VALUE_TASK", "TRANSFER_TASK"):
                scores[task] = scores.get(task, 0) + 0.5
        if entities.get("energies"):
            for task in ("ELASTIC_SCATTERING_TASK", "FUSION_TASK", "TRANSFER_TASK"):
                scores[task] = scores.get(task, 0) + 0.25
        if any(
            term in low for term in ("база знаний", "datasetframe", "dataset frame", "правила", "ontology")
        ):
            scores["DATABASE_ANALYTICS_TASK"] = scores.get("DATABASE_ANALYTICS_TASK", 0) + 4.0
        if any(term in low for term in ("статья", "publication", "article", "doi")):
            scores["PUBLICATION_TASK"] = scores.get("PUBLICATION_TASK", 0) + 2.0
        scores.setdefault("OUT_OF_SCOPE", 0.0)
        return {
            key: round(value, 3)
            for key, value in sorted(scores.items(), key=lambda item: item[1], reverse=True)
        }

    def _match_rules(self, query: str, task: str, entities: dict[str, Any]) -> list[dict[str, Any]]:
        tokens = set(re.findall(r"[A-Za-zА-Яа-я0-9]{3,}", query.lower()))
        ranked = []
        for rule in read_rules(1000):
            blob = " ".join(
                str(rule.get(key, "")) for key in ("task_type", "if", "then", "evidence", "reaction")
            ).lower()
            score = 2.0 if task.lower().replace("_task", "") in blob else 0.0
            for nucleus in entities.get("nuclei") or []:
                if (
                    str(nucleus.get("compact", "")).lower() in blob
                    or str(nucleus.get("normalized", "")).lower() in blob
                ):
                    score += 1.5
            score += sum(0.08 for token in tokens if token in blob)
            if score > 0:
                ranked.append({"match_score": round(score, 3), **rule})
        return sorted(ranked, key=lambda item: item["match_score"], reverse=True)

    def _match_datasets(self, entities: dict[str, Any]) -> list[dict[str, Any]]:
        reactions = entities.get("reactions") or []
        if not reactions:
            return []
        reaction = reactions[0]
        p = reaction.get("projectile", {}).get("normalized")
        t = reaction.get("target", {}).get("normalized")
        if not p or not t:
            return []
        energy = (entities.get("energies") or [{}])[0].get("mev")
        frames = read_dataset_frames(2000)
        best = best_match(
            frames,
            projectile=p,
            target=t,
            reaction_type=reaction.get("channel") or "elastic",
            energy_mev=energy,
        )
        if not best:
            return []
        ranked = []
        for frame in frames:
            candidate = best_match(
                [frame],
                projectile=p,
                target=t,
                reaction_type=reaction.get("channel") or "elastic",
                energy_mev=energy,
            )
            if candidate:
                ranked.append(candidate)
        return sorted(ranked, key=lambda item: item["match_score"], reverse=True)

    def _missing(
        self, frame: dict[str, Any], entities: dict[str, Any], datasets: list[dict[str, Any]]
    ) -> list[str]:
        missing = []
        has_reaction = bool(entities.get("reactions"))
        has_energy = bool(entities.get("energies"))
        for required in frame.get("required_inputs", []):
            key = str(required).lower()
            satisfied = (
                (key in {"projectile", "target", "reaction"} and has_reaction)
                or ("energy" in key and has_energy)
                or (
                    any(term in key for term in ("dataset", "distribution", "experimental"))
                    and bool(datasets)
                )
            )
            if not satisfied:
                missing.append(required)
        return missing

    def _decision_steps(
        self, steps: list[str], entities: dict[str, Any], datasets: list[dict[str, Any]], missing: list[str]
    ) -> list[str]:
        out = list(steps)
        reactions = entities.get("reactions") or []
        if reactions:
            out.insert(0, f"Распознана система: {reactions[0].get('normalized')}.")
        if datasets:
            out.append(
                f"В KB найден DatasetFrame {datasets[0].get('id')} с match_score={datasets[0].get('match_score')}."
            )
        if missing:
            out.append("Нужно уточнить: " + ", ".join(missing) + ".")
        return out

    def _next_actions(
        self, task: str, entities: dict[str, Any], datasets: list[dict[str, Any]], missing: list[str]
    ) -> list[str]:
        if task == "OUT_OF_SCOPE":
            return ["Уточнить запрос в терминах NRV: нуклид, реакция, энергия, observable или модель."]
        actions = []
        if missing:
            actions.append("Заполнить недостающие входы: " + ", ".join(missing) + ".")
        if task == "ELASTIC_SCATTERING_TASK":
            if not datasets:
                actions.append("Запустить официальный EXFOR Web API и импортировать найденный DatasetFrame.")
            actions.append("Выбрать OMP preset, выполнить Optical Model и fitting.")
        elif task == "FUSION_TASK":
            actions.extend(
                [
                    "Оценить составное ядро, Q-value и кулоновский барьер.",
                    "Добавить публикации и экспериментальные данные по близким системам.",
                ]
            )
        elif task == "Q_VALUE_TASK":
            actions.append(
                "Указать продукты реакции и подключить evaluated mass table для точного результата."
            )
        elif task == "PUBLICATION_TASK":
            actions.append("Загрузить PDF или текст в Article Agent и проверить извлечённые правила.")
        actions.append("Сохранить результат как AgentRun в SQL-free KB.")
        return actions
