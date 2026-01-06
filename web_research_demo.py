from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


def main() -> None:
    bootstrap_default_personas()
    persona = get_persona("web_research")
    if persona is None:
        raise SystemExit("web_research persona not registered")

    incoming = AgentMessage(
        kind="web_research",
        payload={
            "query": "latest arxiv cs.AI therapeutic agentic reasoning",
            "max_results": 3,
        },
        source="demo_runner",
        target="web_research",
    )

    outgoing = persona.tick(incoming)
    for msg in outgoing:
        print("=== Web research result message ===")
        print("kind:", msg.kind)
        print("success:", msg.payload.get("success"))
        print("query:", msg.payload.get("query"))
        top_page = msg.payload.get("top_page") or {}
        if top_page:
            print("top url:", top_page.get("url"))
            content = (top_page.get("content") or "")[:500]
            print("top page content snippet:\n", content)


if __name__ == "__main__":
    main()
