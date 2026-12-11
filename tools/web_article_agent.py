from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.web_article_agent import (  # noqa: E402
    create_web_job,
    list_web_jobs,
    run_web_job,
    web_manifest_summary,
    web_source_status,
)


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def print_readable_job(job: dict[str, Any]) -> None:
    print()
    print("NRV Autonomous Web Article Agent")
    print("=" * 78)
    print(f"Задание:                  {job.get('id')}")
    print(f"Статус:                   {job.get('status')}")
    print(f"Цель:                     {job.get('objective')}")
    print(f"Модель:                   {job.get('model')}")
    print(f"Профиль:                  {job.get('performance_mode', 'fast')}")
    if job.get("llm_budget") is not None:
        print(f"Лимит LLM-анализов:       {job.get('llm_budget')}")
        print(f"Выбрано для qwen3.5:      {len(job.get('llm_selected_articles') or [])}")
    planner = job.get("planner") or {}
    print(f"Планировщик:              {planner.get('planner', '-')}")
    print(f"Протокол планировщика:    {planner.get('protocol', '-')}")
    if planner.get("error"):
        print(f"Замечание планировщика:   {planner.get('error')}")
    print()
    print(f"Найдено записей:          {job.get('found', 0)}")
    print(f"Прошли предметный фильтр: {job.get('eligible', 0)}")
    print(f"Выбрано для обработки:    {job.get('selected', 0)}")
    print(f"Обогащено аннотациями:    {job.get('abstracts_enriched', 0)}")
    print(f"Реально проанализировано: {job.get('analyzed', 0)}")
    print(f"  локальной моделью:      {job.get('analyzed_by_llm', 0)}")
    print(f"  deterministic:          {job.get('analyzed_deterministic', 0)}")
    print(f"  попыток qwen3.5:        {job.get('llm_attempted', 0)}")
    print(f"  ошибок qwen3.5:         {job.get('llm_failed', 0)}")
    print(f"По аннотациям:            {job.get('abstract_analyzed', 0)}")
    print(f"Только по названию:       {job.get('title_only', 0)}")
    print(f"Только библиография:      {job.get('metadata_only', 0)}")
    print(f"Карточек моделей:         {job.get('model_cards_extracted', 0)}")
    print(f"Извлечённых фактов:       {job.get('facts_extracted', 0)}")
    print(f"Правил добавлено в KB:    {job.get('rules_added_to_kb', job.get('rules_extracted', 0))}")
    print(f"Отклонено вне предмета:   {job.get('rejected_domain', 0)}")
    print(f"Ошибок:                   {job.get('failed', 0)}")

    results = job.get("results") or []
    if results:
        print("\nРезультаты")
        print("-" * 78)
    for index, item in enumerate(results, start=1):
        print(f"\n{index}. {item.get('title', 'Без названия')}")
        print(
            f"   Статус: {item.get('status')} · источник: {item.get('source')} · режим: {item.get('source_mode')}"
        )
        print(f"   DOI: {_fmt(item.get('doi'))}")
        print(f"   Ссылка: {_fmt(item.get('landing_url'))}")
        print(f"   Тип задачи: {_fmt(item.get('task_type'))} · confidence: {_fmt(item.get('confidence'))}")
        if item.get("llm_requested"):
            print(f"   qwen3.5: {'использована' if item.get('llm_used') else 'fallback'}")
            if item.get("llm_error"):
                print(f"   Ошибка qwen3.5: {item.get('llm_error')}")
        enrichment = item.get("enrichment") or {}
        if enrichment.get("abstract_added"):
            print(
                f"   Аннотация обогащена: {enrichment.get('abstract_before_chars', 0)} / {enrichment.get('abstract_after_chars', 0)} символов"
            )
        model_cards = item.get("model_cards") or []
        if model_cards:
            print(f"   Карточки моделей: {len(model_cards)}")
            for midx, card in enumerate(model_cards, start=1):
                energy = card.get("energy_range_mev") or {}
                print(f"     M{midx}) {card.get('name') or card.get('model_family') or '-'}")
                print(f"         family: {card.get('model_family') or '-'}")
                print(f"         projectile: {', '.join(card.get('projectiles') or []) or 'не указан'}")
                print(f"         target scope: {card.get('target_scope') or 'не указан'}")
                print(f"         energy: {energy.get('min')} .. {energy.get('max')} MeV")
        facts = item.get("facts") or []
        if facts:
            print(f"   Проверяемые факты: {len(facts)}")
            for fact in facts[:4]:
                print(f"     - {fact.get('statement') or '-'}")
        rules = item.get("rule_candidates") or []
        if not rules:
            print("   Правила: не извлечены")
            continue
        print(f"   Извлечённые правила: {len(rules)}")
        for ridx, rule in enumerate(rules, start=1):
            print(
                f"     R{ridx}) [{rule.get('rule_type') or 'candidate'}] {rule.get('human_readable') or '-'}"
            )
            print(f"         confidence: {_fmt(rule.get('confidence'))}")
            if rule.get("evidence_fragment"):
                print(f"         основание: {rule['evidence_fragment']}")
            if rule.get("limitations"):
                print(f"         ограничения: {'; '.join(str(v) for v in rule['limitations'])}")

    rejected = job.get("rejected_items") or []
    if rejected:
        print("\nОтклонено как нерелевантное текущей цели")
        print("-" * 78)
        for item in rejected[:25]:
            print(f"- {item.get('title')} - {(item.get('domain_assessment') or {}).get('reason')}")

    errors = job.get("errors") or []
    if errors:
        print("\nОшибки")
        print("-" * 78)
        for item in errors:
            print(f"- {item.get('title', 'job')}: {item.get('error')}")

    print("\nИзвлечённые правила сразу добавлены в рабочую KB с источником, уверенностью и ограничениями.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Autonomous NRV web article agent: searches scholarly APIs and extracts rules "
            "and writes them directly to the knowledge base with local Ollama."
        )
    )
    parser.add_argument(
        "objective", nargs="?", help="Research objective, e.g. global optical model potential systematics"
    )
    parser.add_argument("--sources", default="openalex,crossref,arxiv", help="Comma-separated sources")
    parser.add_argument("--from-year", type=int)
    parser.add_argument("--to-year", type=int)
    parser.add_argument("--max-articles", type=int, default=12)
    parser.add_argument("--limit-per-query", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=1, choices=[1, 2])
    parser.add_argument(
        "--mode",
        choices=["fast", "balanced", "deep"],
        default="fast",
        help="Performance profile; fast is recommended for a laptop",
    )
    parser.add_argument(
        "--max-llm-articles", type=int, help="Maximum number of selected articles sent to Ollama"
    )
    parser.add_argument("--oa-only", action="store_true")
    parser.add_argument(
        "--full-text",
        action="store_true",
        help="Analyze an open full text ephemerally; the file is not stored",
    )
    parser.add_argument("--abstract-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--no-domain-filter", action="store_true")
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--json", action="store_true", help="Print complete technical JSON instead of a readable report"
    )
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--manifest", action="store_true")
    args = parser.parse_args()

    if args.status:
        payload = {"sources": web_source_status(), "jobs": list_web_jobs(20)}
        print(
            json.dumps(payload, ensure_ascii=False, indent=2)
            if args.json
            else json.dumps(payload, ensure_ascii=False, indent=2)
        )
        return 0
    if args.manifest:
        print(json.dumps(web_manifest_summary(100), ensure_ascii=False, indent=2))
        return 0
    if not args.objective:
        parser.error("objective is required unless --status or --manifest is used")

    job = create_web_job(
        args.objective,
        sources=[item.strip() for item in args.sources.split(",") if item.strip()],
        from_year=args.from_year,
        to_year=args.to_year,
        open_access_only=args.oa_only,
        analyze_full_text=bool(args.full_text and not args.abstract_only),
        use_llm=not args.no_llm,
        search_rounds=args.rounds,
        limit_per_query=args.limit_per_query,
        max_articles=args.max_articles,
        force=args.force,
        domain_filter=not args.no_domain_filter,
        performance_mode=args.mode,
        max_llm_articles=args.max_llm_articles,
        console_progress=True,
    )
    result = run_web_job(job["id"])
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_readable_job(result)
    return 0 if result.get("status") in {"completed", "completed_with_errors"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
