"""Pre-built memory/gift tools. Scope and consent are enforced outside the prompt."""

from .memory_service import memory_service
from .storage.models import normalize_key

MEMORY_TOOLS = {"set_memory_consent", "remember_fact", "recall_facts", "forget_fact", "record_gift", "read_gift_history"}


def definitions():
    name = {"type": "string", "description": "The name of the speaker introduced on this call."}
    year = {"type": ["integer", "null"], "minimum": 1900, "maximum": 2200,
            "description": "Year explicitly supplied by the caller, or null if unknown."}
    specs = [
        ("set_memory_consent", "Record the speaker's explicit permission or refusal to save and recall interests and gift history. Ask first.",
         {"allowed": {"type": "boolean"}}, ["allowed"]),
        ("remember_fact", "Save a non-sensitive interest or preference the caller shared after granting permission. Reuse a subject for the same topic; changed statements retain dated history.",
         {"fact": {"type": "string", "maxLength": 300}, "subject": {"type": "string", "maxLength": 60},
          "period": {"type": "string", "enum": ["current", "past"]}, "year": year}, ["fact", "subject", "period", "year"]),
        ("recall_facts", "Retrieve this speaker's relevant interests before personalizing recommendations. Compare old hits with latest_subject_facts.",
         {"query": {"type": "string", "maxLength": 300}}, ["query"]),
        ("forget_fact", "Delete exact saved fact text, or all versions of an exact subject when asked to forget that topic. Clarify ambiguity first. This does not delete gifts or transcripts.",
         {"fact": {"type": "string", "maxLength": 300}}, ["fact"]),
        ("record_gift", "Record or correct a caller-reported gift, year and status. Never treat a wish as an order or receipt. No shopping integration exists.",
         {"item": {"type": "string", "maxLength": 120}, "year": year,
          "status": {"type": "string", "enum": ["wished_for", "ordered", "received"]}}, ["item", "year", "status"]),
        ("read_gift_history", "Read the speaker's reported gift history. Use before saying they already wished for, ordered, or received something.", {}, []),
    ]
    return [{"type": "function", "name": tool, "description": description,
             "parameters": {"type": "object", "properties": {"name": name, **properties},
                            "required": ["name", *required], "additionalProperties": False}}
            for tool, description, properties, required in specs]


async def dispatch(ctx, tool, args):
    if not ctx.enable_memory:
        raise ValueError("Memory is disabled.")
    who = str(args.get("name") or "").strip()
    if not who or normalize_key(who) not in {normalize_key(n) for n in ctx.people_on_call}:
        raise ValueError("Ask the speaker for their name and use save_person first.")
    repo, phone = ctx.repo, ctx.caller_phone
    service = memory_service(repo)
    person = await repo.get_person(phone, who)
    if person is None:
        raise ValueError("Use save_person first.")
    if tool == "set_memory_consent":
        allowed = args.get("allowed")
        if not isinstance(allowed, bool):
            raise ValueError("allowed must be true or false")
        await repo.set_memory_consent(phone, who, allowed)
        if not allowed:
            service.clear_activity(phone, who)
        return {"memory_consent": allowed, "note": "Refusal stops memory use; existing records are not deleted."}
    if tool == "forget_fact":
        text = _string(args, "fact", 300)
        removed = await repo.forget_fact(phone, who, text)
        service.clear_activity(phone, who)
        return {"forgotten": removed, "scope": "memory facts only"}
    if not person.memory_consent:
        raise ValueError("Ask permission to remember interests and gift history, then use set_memory_consent.")
    source = "workshop_fiction" if ctx.workshop_demo else "caller_reported"
    if tool == "remember_fact":
        fact = await repo.remember_fact(phone, who, _string(args, "fact", 300),
                                        subject=_string(args, "subject", 60),
                                        period=args.get("period", "current"), year=_year(args), source=source)
        return {"remembered": fact.model_dump(mode="json")}
    if tool == "recall_facts":
        return await service.search(phone, who, _string(args, "query", 300), origin="phone")
    if tool == "record_gift":
        gift = await repo.record_gift(phone, who, _string(args, "item", 120), _year(args),
                                      args.get("status"), source)
        return {"recorded": gift.model_dump(mode="json")}
    if tool == "read_gift_history":
        return {"gifts": [g.model_dump(mode="json") for g in await repo.gift_history(phone, who)]}
    raise ValueError("Unknown memory tool")


def _string(args, key, limit):
    value = args.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"{key} must contain text and be at most {limit} characters")
    return value.strip()


def _year(args):
    year = args.get("year")
    if year is not None and (type(year) is not int or not 1900 <= year <= 2200):
        raise ValueError("year must be an integer between 1900 and 2200, or null")
    return year
