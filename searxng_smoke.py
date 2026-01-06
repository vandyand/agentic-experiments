from web_tools import searxng_search


def main() -> None:
    results = searxng_search("test searxng connectivity", max_results=2)
    print({"count": len(results), "results": results[:2]})


if __name__ == "__main__":
    main()
