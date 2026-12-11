"""Model roles and saved overrides for individual workflow stages."""

STAGE_MODEL_ROLES = {
    "pdf": ("table_reader",),
    "actions": ("agent1", "table_reader"),
    "targets": ("agent2", "table_reader"),
    "evidence": ("agent5",),
    "mapping": ("agent3", "agent4", "agent5"),
    "closure": ("agent5", "agent1", "agent2", "agent3", "agent4", "table_reader"),
}


def model_roles(settings, stage):
    if stage == "closure":
        # Agent 5 discovers omissions. Agents 3 and 4 match the additions.
        # The full role list above still accepts older saved configurations.
        return ("agent3", "agent4", "agent5")
    roles = STAGE_MODEL_ROLES.get(stage, ())
    if "table_reader" not in roles or not settings.get("table_reader", {}).get("enabled"):
        return tuple(role for role in roles if role != "table_reader")
    if stage == "pdf":
        docling = settings.get("pdf_extraction", {}).get("docling", {})
        repair = docling.get("text_repair", {})
        if not (docling.get("ocr") and repair.get("enabled") and repair.get("vision_fallback")
                and not docling.get("offline")):
            return ()
    return roles


def effective_settings(settings, stage):
    overrides = settings.get("stage_models", {}).get(stage)
    if not overrides:
        return settings
    return {
        **settings,
        "agents": {**settings["agents"], **{role: model for role, model in overrides.items()
                                            if role != "table_reader"}},
        "table_reader": {**settings["table_reader"], **overrides.get("table_reader", {})},
    }
