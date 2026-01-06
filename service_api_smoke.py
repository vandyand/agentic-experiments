from fastapi.testclient import TestClient

from service_api import app


def main() -> None:
    client = TestClient(app)

    # Health check
    resp = client.get("/health")
    print("GET /health ->", resp.status_code, resp.json())

    # Improvement suggestions
    resp = client.get("/improvement-suggestions")
    print("GET /improvement-suggestions ->", resp.status_code, resp.json())

    # Revenue metrics
    resp = client.get("/revenue-metrics")
    print("GET /revenue-metrics ->", resp.status_code, resp.json())

    # Simple agent echo tick
    resp = client.post(
        "/agents/echo/message",
        json={"kind": "test", "payload": {"hello": "world"}, "source": "smoke"},
    )
    print("POST /agents/echo/message ->", resp.status_code, resp.json())

    # Overseer-initiated R&D session
    resp = client.post(
        "/agents/overseer/message",
        json={
            "kind": "start_research_session",
            "payload": {"focus": "capabilities"},
            "source": "smoke",
        },
    )
    print("POST /agents/overseer/message ->", resp.status_code, resp.json())

    # Web search agent (will return empty results if SEARXNG_URL is not set).
    resp = client.post(
        "/agents/web_search/message",
        json={
            "kind": "web_search",
            "payload": {"query": "LLM agents for autonomous businesses", "max_results": 3},
            "source": "smoke",
        },
    )
    print("POST /agents/web_search/message ->", resp.status_code, resp.json())


if __name__ == "__main__":
    main()

