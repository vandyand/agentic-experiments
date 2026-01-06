from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


def main() -> None:
    bootstrap_default_personas()
    overseer = get_persona("overseer")
    if overseer is None:
        raise SystemExit("overseer persona not registered")

    incoming = AgentMessage(
        kind="start_research_session",
        payload={
            "focus": "capabilities",
        },
        source="demo_runner",
        target="overseer",
    )

    outgoing = overseer.tick(incoming)
    print("=== Overseer research tick outgoing messages ===")
    for msg in outgoing:
        print("kind:", msg.kind, "source:", msg.source, "target:", msg.target)
        if msg.kind == "rnd_opportunity":
            payload = msg.payload or {}
            print("  rnd_opportunity keys:", list(payload.keys()))
        if msg.kind == "web_research_results":
            payload = msg.payload or {}
            print("  web_research success:", payload.get("success"))
            top = payload.get("top_page") or {}
            if top:
                print("  top url:", top.get("url"))
                snippet = (top.get("content") or "")[:300]
                print("  top page snippet:\n   ", snippet)


if __name__ == "__main__":
    main()
