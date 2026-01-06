from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


def main() -> None:
    bootstrap_default_personas()
    persona = get_persona("arxiv_browser")
    if persona is None:
        raise SystemExit("arxiv_browser persona not registered")

    incoming = AgentMessage(
        kind="fetch_arxiv_cs_ai_top_abstract",
        payload={},
        source="smoke_test",
        target="arxiv_browser",
    )

    outgoing = persona.tick(incoming)
    for msg in outgoing:
        print({
            "kind": msg.kind,
            "payload": msg.payload,
            "source": msg.source,
            "target": msg.target,
        })


if __name__ == "__main__":
    main()
