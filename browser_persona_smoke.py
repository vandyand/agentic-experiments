from agent_persona import AgentMessage, bootstrap_default_personas, get_persona


def main() -> None:
    bootstrap_default_personas()
    persona = get_persona("browser")
    if persona is None:
        raise SystemExit("browser persona not registered")

    incoming = AgentMessage(
        kind="browser_steps",
        payload={
            "steps": [
                {
                    "tool": "navigate",
                    "input": {
                        "url": "https://arxiv.org/list/cs.AI/recent",
                        "wait_for": "networkidle",
                    },
                },
                {
                    "tool": "get_page_content",
                    "input": {
                        "selector": "h1",
                        "max_length": 200,
                    },
                },
            ]
        },
        source="smoke_test",
        target="browser",
    )

    outgoing = persona.tick(incoming)
    for msg in outgoing:
        print({
            "kind": msg.kind,
            "payload_keys": list(msg.payload.keys()),
            "success": msg.payload.get("success"),
        })
        if msg.payload.get("success"):
            steps = msg.payload.get("steps", [])
            if steps:
                print("First step result:", steps[0])


if __name__ == "__main__":
    main()
