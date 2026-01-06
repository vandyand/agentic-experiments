<img src="https://r2cdn.perplexity.ai/pplx-full-logo-primary-dark%402x.png" style="height:64px;margin-right:32px"/>

# What's that type of system called that's like neuro-symbolic? and how does it complement llms in multi-agent systems?

You’re thinking of neuro‑symbolic systems (often framed as “System 1 + System 2” hybrids, or more broadly as hybrid neuro‑symbolic / symbolic‑neural architectures).[^1_1][^1_2]

## What “neuro‑symbolic” means

- Neuro‑symbolic AI explicitly combines neural models (deep learning, LLMs) with symbolic structures such as logic rules, ontologies, and knowledge graphs in a single architecture.[^1_3][^1_2]
- Neural parts handle fast pattern recognition and fuzzy generalization (System 1), while symbolic parts do slow, stepwise reasoning, planning, and constraint checking (System 2).[^1_2][^1_1]


## How this complements LLMs

- LLMs are strong at language modeling and approximate reasoning but weak at enforcing hard constraints, long chains of logic, or global consistency; a symbolic layer adds explicit rules, schemas, and search over structured state to compensate.[^1_4][^1_5]
- In a neuro‑symbolic setup, LLMs can populate or query knowledge graphs, propose plans, or translate text into logical predicates, while the symbolic engine validates, refines, and sometimes overrules those proposals to keep them logically and domain‑correct.[^1_6][^1_7]


## Role inside multi‑agent systems

- Each agent can have a neural “front end” (LLM for perception, language, and heuristic proposals) and a symbolic “control core” for task decomposition, workflow execution, and constraint‑based planning, giving you agents that are both flexible and reliable.[^1_5][^1_4]
- At the team level, shared symbolic structures (global knowledge graph, ontology, rule base) provide a stable world model and coordination substrate, while individual LLMs handle local interpretation, negotiation, and creative suggestion on top of that shared structure.[^1_7][^1_6]


## Useful design patterns

- LLM‑driven symbolic updates: LLMs suggest new facts/rules, which are only committed if they pass symbolic consistency checks on the graph or rule engine.[^1_8][^1_7]
- Symbolic‑guided tool use: symbolic policies encode when to invoke tools or other agents; the LLM fills in arguments and natural‑language glue, effectively operating under “soft symbolic control” rather than free‑form autonomy.[^1_9][^1_5]

If you tell more about your current agent stack (e.g., LangGraph‑style, ReAct‑ish, custom), it’s possible to sketch a concrete neuro‑symbolic layer for it.
<span style="display:none">[^1_10][^1_11][^1_12][^1_13][^1_14][^1_15][^1_16][^1_17][^1_18][^1_19][^1_20]</span>

<div align="center">⁂</div>

[^1_1]: https://en.wikipedia.org/wiki/Neuro-symbolic_AI

[^1_2]: https://www.techtarget.com/searchenterpriseai/definition/neuro-symbolic-AI

[^1_3]: https://www.umnai.com/framework/tech-blog/umnai-neuro-symbolic-ai

[^1_4]: https://arxiv.org/html/2407.08516v1

[^1_5]: https://www.cutter.com/article/building-better-agentic-systems-neuro-symbolic-ai

[^1_6]: https://smythos.com/developers/agent-development/symbolic-ai-in-knowledge-graphs/

[^1_7]: https://www.techrxiv.org/doi/full/10.36227/techrxiv.175303720.01590298/v1

[^1_8]: https://www.sciencedirect.com/science/article/pii/S2666651021000061

[^1_9]: https://arxiv.org/abs/2511.17673

[^1_10]: https://transmitter.ieee.org/what-is-neuro-symbolic-ai/

[^1_11]: https://www.linkedin.com/posts/davidsauerwein_llm-ai-deeplearning-activity-7287180082798882816-ej7o

[^1_12]: https://arxiv.org/html/2502.11269v1

[^1_13]: https://arxiv.org/html/2508.14923v1

[^1_14]: https://www.sciencedirect.com/science/article/pii/S2667305325000675

[^1_15]: https://garymarcus.substack.com/p/how-o3-and-grok-4-accidentally-vindicated

[^1_16]: https://ict.usc.edu/news/essays/adaptive-agents-reliable-learning-toward-neurosymbolic-solutions-in-education-ai/

[^1_17]: https://harshakokel.com/posts/neurosymbolic-systems/

[^1_18]: https://gsconlinepress.com/journals/gscarr/sites/default/files/GSCARR-2025-0288.pdf

[^1_19]: https://neurosymbolic-ai-journal.com/system/files/nai-paper-845.pdf

[^1_20]: https://www.ultralytics.com/blog/an-introduction-to-the-emerging-field-of-neuro-symbolic-ai


---

# What are the different types of symbolic systems implementations? I'm considering adding a general wikidata knowledge graph to my multi-agentic system for the agents to reference when helpful. Would this be considered a symbolic system? Would a different symbolic system be more appropriate/synergistic with our system? The multi-agent framework is hand-made (not using a package) in python.

Yes, plugging in Wikidata as a shared knowledge graph is a valid (and often very good) choice of symbolic subsystem for an LLM‑driven multi‑agent framework.[^2_1][^2_2]

## Main symbolic system types

At a high level, symbolic systems differ mainly by (1) how they represent knowledge and (2) how they perform inference:

- Rule/production systems and expert systems: IF–THEN rules over facts; inference via forward/backward chaining (classic expert systems, business rules engines).[^2_3][^2_4]
- Logic programming: Prolog‑style Horn clauses and unification with goal‑directed search (good for constraint solving, planning, and “ask the world model” style reasoning).[^2_5][^2_6]
- Knowledge graphs and ontologies: Nodes and edges with an ontology/schema plus reasoning (RDFS/OWL, DL reasoners) to derive new facts and check consistency.[^2_2][^2_1]
- Planners and constraint solvers: Symbolic state/action models (PDDL, CSP/SAT) used to compute action sequences satisfying goals and constraints.[^2_4][^2_7]

All of these are “symbolic AI” in the sense of operating over explicit symbols, rules, and structured relations rather than just vectors.[^2_8][^2_4]

## Is Wikidata a symbolic system?

- Wikidata is a large, curated knowledge graph with a well‑defined ontology (properties, item types, constraints) and is routinely used as a symbolic knowledge base.[^2_9][^2_2]
- When you query or reason over it (e.g., via SPARQL or an RDF/OWL layer), you are using a symbolic representation: entities, relations, and logical constraints, enabling explicit, explainable inferences.[^2_10][^2_1]

So yes: “LLM agents + Wikidata KG + reasoning/query layer” is absolutely a neuro‑symbolic setup, and Wikidata functions as your symbolic subsystem.[^2_11][^2_12]

## How well does it fit your agents?

For a hand‑rolled Python multi‑agent framework, a Wikidata‑backed KG is especially synergistic when:

- You want a shared, global world model that all agents can read and write to, with strong typing and relations (e.g., locations, organizations, people, scientific concepts).[^2_13][^2_14]
- Agents need factual grounding or schema‑constrained reasoning (“what relationships are valid here?”), which pure LLMs tend to hallucinate.[^2_12][^2_11]

However, Wikidata is general‑purpose and noisy; for fine‑grained control tasks (e.g., internal workflows, domain‑specific rules, trading logic, or robotics), you usually want a *separate* symbolic layer specialized to your domain.

## Other symbolic options that may be better in parts

For your use case (Python, custom multi‑agent, likely domain‑heavy), think in terms of *layers* of symbolic machinery:

- Global factual KG:
    - Wikidata (read‑mostly): excellent for common‑sense and world facts; use SPARQL or an intermediate service and have LLM agents formulate queries.[^2_15][^2_9]
    - A local derived KG: periodically extract and compress only the slices of Wikidata relevant to your domain and mirror them in a smaller local graph (e.g., Neo4j, RDF store).[^2_13][^2_10]
- Domain ontology + rules:
    - Define your own ontology and rule set for your specific problem space (e.g., trading, automation, project management) and host it in a local KG or rule engine; this gives you strong, fast, explainable constraints that Wikidata doesn’t encode.[^2_14][^2_1]
    - You can use OWL/RDFS with a reasoner, or a more lightweight property‑graph + custom rule engine, depending on how heavy you want the logic.[^2_2][^2_10]
- Local rule / planning engine:
    - For internal agent behavior, Prolog‑like logic or a Python rules engine (Durable Rules, Experta, custom forward‑chainer) can encode “how agents should behave” or “how to plan tasks,” with the LLM only filling in details.[^2_3][^2_5]
    - If you need explicit multi‑step task plans, a planning representation (PDDL or a custom symbolic planner) can be more appropriate than just querying a KG.[^2_7][^2_4]


## A practical hybrid for your setup

A very synergy‑friendly architecture for your Python multi‑agent system would look like:

- LLM agents: propose tasks, interpret user intent, generate candidate facts or edges.
- Local symbolic layer:
    - A domain KG + ontology for your specific system, including per‑agent and shared memory, plus rules for what is allowed or consistent.[^2_1][^2_13]
    - A rule/planning component for workflows (task decomposition, eligibility checks, constraint satisfaction).[^2_4][^2_3]
- External symbolic reference:
    - Wikidata as a background world KG, accessed sparingly for grounding and enrichment, not as the primary decision substrate.[^2_9][^2_2]

In that picture, Wikidata is one symbolic subsystem among several, and the really high‑leverage piece for you is likely a *custom, tight ontology + rules* tailored to the domains your agents actually operate in.
<span style="display:none">[^2_16][^2_17][^2_18][^2_19][^2_20]</span>

<div align="center">⁂</div>

[^2_1]: https://smythos.com/developers/agent-development/symbolic-ai-in-knowledge-graphs/

[^2_2]: https://www.turing.ac.uk/research/interest-groups/knowledge-graphs

[^2_3]: https://www.lenovo.com/us/en/knowledgebase/symbolic-artificial-intelligence-a-comprehensive-guide/

[^2_4]: http://www.eitc.org/research-opportunities/new-media-and-new-digital-economy/ai-machine-learning-deep-learning-and-neural-networks/ai-research-and-applications/expert-systems-and-applied-ai/symbolic-ai-systems

[^2_5]: https://www.netguru.com/blog/neurosymbolic-ai

[^2_6]: https://mgubaidullin.github.io/deeplearning4j-docs/symbolicreasoning.html

[^2_7]: https://www.ultralytics.com/blog/an-introduction-to-the-emerging-field-of-neuro-symbolic-ai

[^2_8]: https://en.wikipedia.org/wiki/Symbolic_artificial_intelligence

[^2_9]: https://www.promptlayer.com/research-papers/llms-build-knowledge-graphs-with-wikidata

[^2_10]: https://www.sciencedirect.com/science/article/pii/S1570826824000428

[^2_11]: https://arxiv.org/html/2506.09566v1

[^2_12]: https://blog.metaphacts.com/neuro-symbolic-ai-the-key-to-truly-intelligent-systems

[^2_13]: https://zbrain.ai/knowledge-graphs-for-agentic-ai/

[^2_14]: https://www.linkedin.com/pulse/connecting-dots-how-knowledge-graphs-ontologies-smarter-tripathi-ywezf

[^2_15]: https://eugeneasahara.com/2025/07/04/thinking-deterministically-or-creatively-prolog-in-the-llm-era-summer-vacation-special/

[^2_16]: https://www.aoralaw.com/uploads/files/AORA_and_Symbolic_AI.pdf

[^2_17]: https://www.cloudthat.com/resources/blog/the-rise-of-neuro-symbolic-ai-for-smarter-systems/

[^2_18]: https://www.facebook.com/groups/DeepNetGroup/posts/2147520675640803/

[^2_19]: https://www.linkedin.com/pulse/inside-architecture-how-neuro-symbolic-ai-systems-work-daisy-thomas-5nqve

[^2_20]: https://smythos.com/developers/agent-development/symbolic-ai-tools/

