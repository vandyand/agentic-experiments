from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


def main() -> None:
    bootstrap_default_personas()
    persona = get_persona("memory_demo")
    if persona is None:
        raise SystemExit("memory_demo persona not registered")

    # First, store a couple of memories.
    remember_events = [
        AgentMessage(
            kind="remember",
            payload={"text": "We like to work with SaaS billing startups.", "tag": "strategy"},
            source="demo_runner",
            target="memory_demo",
        ),
        AgentMessage(
            kind="remember",
            payload={"text": "Reminder emails improve cashflow for subscription businesses.", "tag": "insight"},
            source="demo_runner",
            target="memory_demo",
        ),
    ]

    for ev in remember_events:
        persona.tick(ev)

    # Then, issue a recall query.
    recall_msg = AgentMessage(
        kind="recall",
        payload={"query": "reminder emails for SaaS cashflow", "top_k": 3},
        source="demo_runner",
        target="memory_demo",
    )

    outgoing = persona.tick(recall_msg)
    for msg in outgoing:
        print({
            "kind": msg.kind,
            "payload": msg.payload,
            "source": msg.source,
            "target": msg.target,
        })


if __name__ == "__main__":
    main()
