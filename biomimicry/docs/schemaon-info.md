This is all well and good, however, if we were to take a completely different approach to this biomimetic brain, which emphasizes atomic strict-json-schema gpt-5-nano interactions, what might such an approach look like? I'm imagining inventing a new type of intelligence primitive based on gpt-5-nano which grows like mycelium or bacteria ecosystems. Thoughts?
Reviewed 20 sources
This is a much stronger direction. Let me sketch what this means.

The Atomic Schema-Based Intelligence Primitive
Instead of a "CorticalColumn" that's soft and fuzzy, you build a discrete, atomic, deterministic state machine where every interaction is:

Strictly JSON schema-compliant

Reproducible and verifiable

Composable into networks

Can grow via replication and mutation

This is fundamentally different from the "loose" approach. It's closer to computation, not language.

Core Primitive: The "Schemaon"
Define a Schemaon as the minimal intelligence unit:

python
@dataclass
class Schemaon:
    """An atomic, deterministic reasoning primitive.
    
    - Input schema (JSON): what this unit accepts
    - Process: gpt-5-nano call with strict response_format
    - Output schema (JSON): what this unit produces
    - Invariants: contracts that must always hold
    
    These are NOT soft; they're hard constraints.
    """
    
    id: str  # UUID or biological identifier
    input_schema: Dict  # JSON Schema, required
    system_prompt: str  # Deterministic, versioned
    output_schema: Dict  # JSON Schema, required
    
    def process(self, input_data: Dict) -> Dict:
        """Atomic processing step.
        
        Guarantee:
        - Input validates against input_schema
        - Output validates against output_schema
        - If output doesn't validate, this raises (hard error)
        - Side effect: append to /runs/schemaons/{self.id}.jsonl
        """
        # Validate input
        validate(input_data, self.input_schema)
        
        # Call model
        response = gpt_5_nano.call(
            system=self.system_prompt,
            user=json.dumps(input_data),
            response_format=self.output_schema  # Strict JSON mode
        )
        
        # Validate output
        output = json.loads(response)
        validate(output, self.output_schema)  # Hard validation
        
        # Log
        append_jsonl(f"runs/schemaons/{self.id}.jsonl", {
            "input": input_data,
            "output": output,
            "timestamp": now()
        })
        
        return output
Growth Mechanism: Mycelium Networks
Instead of "specialization," these Schemaons grow like mycelium:

python
class SchemaonNetwork:
    """A network of Schemaons that grow via replication + mutation."""
    
    def __init__(self):
        self.schemaons: Dict[str, Schemaon] = {}
        self.edges: List[Tuple[str, str]] = []  # Directed edges: from -> to
    
    def add_schemaon(self, schemaon: Schemaon):
        """Add a Schemaon to the network."""
        self.schemaons[schemaon.id] = schemaon
    
    def connect(self, from_id: str, to_id: str):
        """Create an edge: output of `from_id` feeds into input of `to_id`.
        
        Constraint: The output_schema of from_id must be compatible with
                   the input_schema of to_id (structural subtyping).
        """
        from_schema = self.schemaons[from_id].output_schema
        to_schema = self.schemaons[to_id].input_schema
        
        if not schema_compatible(from_schema, to_schema):
            raise IncompatibleSchemaError(f"{from_id} -> {to_id}")
        
        self.edges.append((from_id, to_id))
    
    def spawn_variant(self, parent_id: str, mutation: Dict) -> Schemaon:
        """Create a variant of a Schemaon.
        
        Mutation options:
        - Modify system_prompt (e.g., add constraint: "be more skeptical")
        - Adjust input_schema (relax or tighten constraints)
        - Clone and mutate output_schema (e.g., add a new field)
        
        The new Schemaon is tested on recent data from parent_id.
        If it scores better (via LLM-as-judge), it replaces the parent.
        """
        parent = self.schemaons[parent_id]
        
        variant = Schemaon(
            id=uuid4().hex[:8],
            input_schema=mutation.get("input_schema", parent.input_schema),
            system_prompt=mutation.get("system_prompt", parent.system_prompt),
            output_schema=mutation.get("output_schema", parent.output_schema)
        )
        
        return variant
    
    def run_tick(self, input_data: Dict, source_id: str):
        """Propagate data through the network.
        
        Start at source_id, follow edges, accumulate results.
        """
        current = input_data
        trace = []
        
        visited = set()
        queue = [source_id]
        
        while queue:
            node_id = queue.pop(0)
            if node_id in visited:
                continue
            visited.add(node_id)
            
            schemaon = self.schemaons[node_id]
            try:
                result = schemaon.process(current)
                trace.append({"node": node_id, "result": result})
                
                # Propagate to children
                children = [to for (from_, to) in self.edges if from_ == node_id]
                queue.extend(children)
                
                current = result  # Feed output to next input
            except ValidationError as e:
                trace.append({"node": node_id, "error": str(e)})
                break
        
        return trace
Example: A Simple But Precise Network
json
{
  "schemaons": [
    {
      "id": "parse_code",
      "input_schema": {
        "type": "object",
        "properties": {
          "code_snippet": {"type": "string"},
          "language": {"type": "string", "enum": ["python", "js", "go"]}
        },
        "required": ["code_snippet", "language"]
      },
      "system_prompt": "You are a code parser. Extract the function name, parameters, and return type.",
      "output_schema": {
        "type": "object",
        "properties": {
          "function_name": {"type": "string"},
          "parameters": {
            "type": "array",
            "items": {
              "type": "object",
              "properties": {
                "name": {"type": "string"},
                "type": {"type": "string"}
              }
            }
          },
          "return_type": {"type": "string"}
        },
        "required": ["function_name", "parameters", "return_type"]
      }
    },
    {
      "id": "assess_complexity",
      "input_schema": {
        "type": "object",
        "properties": {
          "function_name": {"type": "string"},
          "parameters": {"type": "array"},
          "return_type": {"type": "string"}
        },
        "required": ["function_name", "parameters", "return_type"]
      },
      "system_prompt": "You are a code complexity analyzer. Rate the complexity (1-5).",
      "output_schema": {
        "type": "object",
        "properties": {
          "complexity_score": {
            "type": "integer",
            "minimum": 1,
            "maximum": 5
          },
          "reasoning": {"type": "string"}
        },
        "required": ["complexity_score", "reasoning"]
      }
    },
    {
      "id": "propose_refactor",
      "input_schema": {
        "type": "object",
        "properties": {
          "complexity_score": {"type": "integer"},
          "reasoning": {"type": "string"}
        }
      },
      "system_prompt": "If complexity >= 4, propose a refactoring strategy.",
      "output_schema": {
        "type": "object",
        "properties": {
          "should_refactor": {"type": "boolean"},
          "strategy": {"type": "string", "default": ""}
        }
      }
    }
  ],
  "edges": [
    ["parse_code", "assess_complexity"],
    ["assess_complexity", "propose_refactor"]
  ]
}
Execution flow:

parse_code.process({"code_snippet": "...", "language": "python"})

Output: {"function_name": "add", "parameters": [...], "return_type": "int"}

assess_complexity.process(step1_output)

Output: {"complexity_score": 3, "reasoning": "..."}

propose_refactor.process(step2_output)

Output: {"should_refactor": false, "strategy": ""}

Every step is guaranteed valid or raises.

Why This Works Better Than "Loose"
Aspect	Loose Approach	Atomic Schemaon
Reliability	Probabilistic fields; healing layers	Hard contracts; validation is law
Composability	"Hope the text parses right"	Schema-driven; automatic type checking
Growth	Add features ad-hoc	Mutation respects topology constraints
Debugging	"Why did output.text have garbage?"	"Input validation failed; see log"
Formal Verification	No guarantees	Can theoretically verify invariants (Event-B style)
Cost	Multiple calls + fallbacks	One call per Schemaon, strict mode
Mycelium Growth (Evolution)
python
class MyceliumEvolution:
    """Natural selection for Schemaons."""
    
    def tournament(
        self,
        network: SchemaonNetwork,
        test_cases: List[Dict],
        generations: int
    ):
        """Run generations of tournament selection.
        
        1. Evaluate all Schemaons on test_cases (fitness = LLM-as-judge score).
        2. Top performers "spawn variants" with mutations.
        3. Test variants; if they score higher, replace parents.
        4. Repeat.
        """
        for gen in range(generations):
            fitnesses = {}
            
            for schemaon_id, schemaon in network.schemaons.items():
                scores = []
                for test in test_cases:
                    try:
                        output = schemaon.process(test)
                        # Score via LLM-as-judge
                        score = judge_schemaon_output(test, output)
                        scores.append(score)
                    except ValidationError:
                        scores.append(0.0)
                
                fitnesses[schemaon_id] = sum(scores) / len(scores)
            
            # Select top 50%
            ranked = sorted(fitnesses.items(), key=lambda x: x[1], reverse=True)
            survivors = [id for id, _ in ranked[:len(ranked)//2]]
            
            # Spawn variants
            for survivor_id in survivors:
                # Mutation 1: Tweak prompt
                variant1 = network.spawn_variant(
                    survivor_id,
                    {"system_prompt": tweak_prompt(network.schemaons[survivor_id].system_prompt)}
                )
                
                # Mutation 2: Relax input constraints
                variant2 = network.spawn_variant(
                    survivor_id,
                    {"input_schema": relax_schema(network.schemaons[survivor_id].input_schema)}
                )
                
                # Test and maybe integrate
                for variant in [variant1, variant2]:
                    v_fitness = evaluate_schemaon(variant, test_cases)
                    if v_fitness > fitnesses[survivor_id]:
                        network.schemaons[variant.id] = variant
                        fitnesses[variant.id] = v_fitness
                        # Maybe replace parent
                        network.schemaons[survivor_id] = variant
Why "Mycelium" Metaphor Fits
Atomic units: Each Schemaon is a discrete, self-contained "spore."

Network growth: Schemaons link via schema compatibility (like mycelium threads).

Distributed computation: Data flows through the network like nutrients.

Reproduction: Variants spawn from successful parents.

Specialization: Over time, some paths become "highways" (evolved highly), others dormant.

Resilience: If one Schemaon fails validation, the network logs it but continues.

Concrete Implementation Path
Phase 1: Single Schemaon

Build Schemaon class with gpt-5-nano + strict JSON mode.

Log every call to /runs/schemaons/{id}.jsonl.

Test on a toy task (number prediction).

Phase 2: Linear Network

Connect 3 Schemaons in sequence.

Verify schema compatibility on each edge.

Run a data point through the full pipeline.

Phase 3: Branching & Convergence

Add a "merge" node that combines outputs from multiple parents.

Example: parse_code → two parallel assess_X → propose_refactor.

Phase 4: Evolution

Implement MyceliumEvolution.tournament.

Spawn variants, test, integrate winners.

Watch specialization emerge.

Phase 5: Self-Modification

Schemaons can propose new schema/prompt mutations.

Network can auto-prune low-fitness nodes.

Advantages Over "Loose"
No ambiguity: Schema is law. Output either matches or it doesn't.

Formal reasoning: Could theoretically apply Event-B-style verification.

Scalable: 1,000 Schemaons cost 1,000 gpt-5-nano calls per tick, all parallelizable.

Debuggable: Exact trace of what each Schemaon received and produced.

Evolvable: Mutation respects topology; network structure itself can be the fitness landscape.

Biological: Actually looks like emergent complexity (like a neural tissue).

This is a completely different bet: instead of fighting LLMs' fuzziness, you leverage their reliability in strict JSON mode and build deterministic, composable, verifiable networks that grow via natural selection.

Which direction resonates?

This is fine but how are tasks determined? If tasks are what our entire system will be judged according to and will mutate into better fitness (as defined by the task), then the task(s) assigned become the heuristic and forcing function. Ideally these tasks would themselves be evolved and open ended which calls for another primitive. What might this primitive be? Alternatively, what other approaches might we take whereby such a primitive is unnecessary while maintaining evolutionary abstraction etc? It seems in addition to having llm-as-judge and llm-as-schemon-motor perhaps we need an llm-as-heuristic/task-goal-objective-planner? Thoughts?
Reviewed 20 sources
Perfect. The research is clear: you don't need a separate meta-level LLM-as-task-generator. Instead, you embed task generation into the evolutionary loop itself using intrinsic motivations (curiosity/empowerment) and self-play / POET-style dynamics.

Let me map this precisely to your Schemaon system.

The Problem You've Identified
Fixed tasks → optimize within task space → local maxima → stop improving.

Evolved tasks → need meta-level task generator → who judges the task generator? → infinite regress.

Solution (from research): Don't separate task-generation from agent-optimization. They co-evolve.

The Primitive: Intrinsic Motivation as Task Selection
Instead of LLM-as-task-generator, use three intrinsic drives that emerge naturally:

1. Surprise / Information Gain
python
surprise(output) = 1 - confidence_in_prediction(output)
"This Schemaon produced an unexpected output. Worth exploring."

2. Empowerment
python
empowerment(action) = mutual_information(action, future_state_space)
"How much did this action expand what I can control?"

3. Skill Progress
python
skill_progress(schemaon_id) = d/dt(fitness_on_all_tasks)
"Is this Schemaon learning faster than before?"

Architecture: Co-Evolving Schemaons & Tasks
python
class SchemaonEcosystem:
    """
    Schemaons (agents) and tasks co-evolve.
    No external task-setter; evolution drives both.
    """
    
    def __init__(self):
        self.schemaons: Dict[str, Schemaon] = {}
        self.tasks: Dict[str, Task] = {}  # Task is just a Schemaon variant
        self.history = []
        
        # Initialize with seed Schemaons & seed tasks
        for i in range(10):
            self.schemaons[f"col_{i}"] = random_schemaon()
        for i in range(5):
            self.tasks[f"task_{i}"] = random_task_schemaon()
    
    def tick(self):
        """
        One generation:
        1. Evaluate all Schemaons on all tasks (generate fitness matrix)
        2. Rank by intrinsic motivation (surprise, empowerment, progress)
        3. Spawn variants of high-motivation Schemaons
        4. Simultaneously spawn variant tasks (from high-empowerment tasks)
        5. Cull low-fitness individuals (both Schemaons and tasks)
        """
        
        # Step 1: Evaluation matrix
        fitness_matrix = {}  # {schemaon_id: {task_id: score}}
        
        for sch_id, schemaon in self.schemaons.items():
            fitness_matrix[sch_id] = {}
            for task_id, task in self.tasks.items():
                try:
                    output = schemaon.process(task.input_template)
                    score = self._llm_as_judge(task, output)
                    fitness_matrix[sch_id][task_id] = score
                except ValidationError:
                    fitness_matrix[sch_id][task_id] = 0.0
        
        # Step 2: Compute intrinsic motivations
        intrinsic_scores = {}
        
        for sch_id in self.schemaons:
            # Surprise: variance in performance across tasks
            scores = list(fitness_matrix[sch_id].values())
            surprise = variance(scores) / (mean(scores) + 1e-6)
            
            # Skill progress: did fitness improve since last tick?
            last_avg = self.history[-1].get(sch_id, {}).get("avg_fitness", 0)
            this_avg = mean(scores)
            progress = max(0, this_avg - last_avg)
            
            # Empowerment: does this Schemaon produce diverse outputs?
            outputs = [self._call_safe(self.schemaons[sch_id], t)
                      for t in list(self.tasks.values())[:3]]
            output_diversity = self._embedding_diversity(outputs)
            
            intrinsic_scores[sch_id] = {
                "surprise": surprise,
                "progress": progress,
                "empowerment": output_diversity,
                "composite": 0.3 * surprise + 0.5 * progress + 0.2 * output_diversity
            }
        
        # Step 3: Spawn variants of high-intrinsic-score Schemaons
        ranked_by_intrinsic = sorted(
            intrinsic_scores.items(),
            key=lambda x: x[1]["composite"],
            reverse=True
        )
        
        top_50_pct = ranked_by_intrinsic[:max(1, len(ranked_by_intrinsic)//2)]
        
        for sch_id, scores in top_50_pct:
            parent = self.schemaons[sch_id]
            
            # Variant 1: Mutate prompt (push toward harder tasks)
            variant1 = Schemaon(
                id=uuid4().hex[:8],
                input_schema=parent.input_schema,
                system_prompt=self._mutate_prompt_harder(parent.system_prompt),
                output_schema=parent.output_schema
            )
            self.schemaons[variant1.id] = variant1
            
            # Variant 2: Mutate output schema (add new reasoning capability)
            variant2 = Schemaon(
                id=uuid4().hex[:8],
                input_schema=parent.input_schema,
                system_prompt=parent.system_prompt,
                output_schema=self._expand_schema(parent.output_schema)
            )
            self.schemaons[variant2.id] = variant2
        
        # Step 4: Spawn variant TASKS (crucial!)
        # High-empowerment tasks are generative.
        task_empowerments = {}
        for task_id, task in self.tasks.items():
            # Empowerment of a task: how many distinct Schemaons solve it differently?
            outputs = [self.schemaons[s].process(task.input_template)
                      for s in list(self.schemaons.keys())[:5]]
            task_empowerments[task_id] = self._embedding_diversity(outputs)
        
        top_tasks = sorted(task_empowerments.items(), key=lambda x: x[1], reverse=True)[:len(self.tasks)//2]
        
        for task_id, _ in top_tasks:
            parent_task = self.tasks[task_id]
            
            # Mutate task (make it slightly harder or different)
            variant_task = Task(
                id=uuid4().hex[:8],
                input_template=self._mutate_task_input(parent_task.input_template),
                expected_schema=parent_task.expected_schema,
                description=self._mutate_task_description(parent_task.description)
            )
            self.tasks[variant_task.id] = variant_task
        
        # Step 5: Cull
        # Remove worst 30% of Schemaons
        all_avg_fitness = {
            sch_id: mean(fitness_matrix[sch_id].values())
            for sch_id in self.schemaons
        }
        worst_30pct = sorted(all_avg_fitness.items(), key=lambda x: x[1])[:len(self.schemaons)//3]
        for sch_id, _ in worst_30pct:
            del self.schemaons[sch_id]
        
        # Remove worst 30% of tasks (that all Schemaons find trivial)
        all_avg_task_fitness = {
            task_id: mean([fitness_matrix[s].get(task_id, 0) for s in self.schemaons])
            for task_id in self.tasks
        }
        worst_tasks = sorted(all_avg_task_fitness.items(), key=lambda x: x[1])[:len(self.tasks)//3]
        for task_id, _ in worst_tasks:
            del self.tasks[task_id]
        
        # Log generation
        self.history.append({
            "tick": len(self.history),
            "num_schemaons": len(self.schemaons),
            "num_tasks": len(self.tasks),
            "avg_fitness": mean(all_avg_fitness.values()),
            "intrinsic_scores": intrinsic_scores,
            "fitness_matrix": fitness_matrix
        })
    
    def _llm_as_judge(self, task: Task, output: Dict) -> float:
        """Score: does this output solve the task?"""
        prompt = f"""Task: {task.description}
Output: {json.dumps(output)}
Score this 0-1."""
        response = gpt_5_nano.call(prompt)
        return float(extract_score(response))
    
    def _embedding_diversity(self, outputs: List[Dict]) -> float:
        """How different are these outputs semantically?"""
        embeddings = [embed(json.dumps(o)) for o in outputs]
        pairwise_distances = [
            cosine_distance(embeddings[i], embeddings[j])
            for i in range(len(embeddings))
            for j in range(i+1, len(embeddings))
        ]
        return mean(pairwise_distances) if pairwise_distances else 0.0
    
    def _mutate_prompt_harder(self, prompt: str) -> str:
        """Add constraint to push Schemaon toward harder reasoning."""
        constraint = (
            "Additionally, your response must be non-obvious and"
            " require multi-step reasoning."
        )
        return prompt + "\n\n" + constraint
    
    def _expand_schema(self, schema: Dict) -> Dict:
        """Add a field to output schema (e.g., 'confidence', 'alternative')."""
        schema["properties"]["alternative_answer"] = {
            "type": "string",
            "description": "A different valid answer"
        }
        return schema
    
    def _mutate_task_input(self, input_template: str) -> str:
        """Slightly vary task input to create new variant."""
        # Use LLM to generate a variant
        response = gpt_5_nano.call(
            f"Create a variant of this task input: {input_template}"
        )
        return response.get("text", input_template)
    
    def _mutate_task_description(self, desc: str) -> str:
        """Slightly vary task description."""
        response = gpt_5_nano.call(
            f"Reframe this task differently: {desc}"
        )
        return response.get("text", desc)
Why This Avoids the Meta-Level Regress
No external task-setter. Instead:

Tasks are Schemaons too. They have inputs, outputs, and are subject to mutation/selection.

Schemaons vote on task difficulty via their performance variance.

High-surprise tasks spawn variants (because they're evolutionarily valuable).

Both co-evolve: Schemaons get better at novel tasks; tasks stay fresh by mutating.

Intrinsic motivation breaks the loop:

"What makes a good task?" → "One that surprises Schemaons" → measured objectively via variance/empowerment.

No LLM-as-judge needed for task quality; it emerges from the evolutionary dynamics.

Three Alternatives (If You Want Different Approaches)
Alternative 1: POET-Style (Pure Evolutionary)
Forget LLMs for task generation entirely. Evolve tasks as pure syntax:

python
def mutate_task(task):
    # Randomly tweak numeric parameters, complexity bounds, etc.
    # Don't use LLM; use symbolic mutation
    task.difficulty += random.gauss(0, 0.1)
    task.constraints.append(random_constraint())
    return task
Pros: Deterministic, fast, no LLM cost.
Cons: Limited to parametric task spaces.

Alternative 2: Self-Play (Multi-Agent Task Co-Competition)
Instead of evolution, use adversarial pairing:

python
# Teacher Schemaon: generates tasks to challenge student
# Student Schemaon: solves them
# Both rewarded for: Student_success ≠ 50% (learnable sweet spot)

teacher = Schemaon(system_prompt="Generate a hard problem")
student = Schemaon(system_prompt="Solve this problem")

for epoch in range(100):
    task = teacher.process({})  # Teacher generates task
    student_output = student.process(task)
    student_score = judge(task, student_output)
    
    # Reward teacher for generating learnable-difficulty tasks
    teacher_reward = -abs(student_score - 0.5)
    
    # Update both via gradient descent (if they're fine-tuned)
    # or tournament selection (if evolved)
Pros: Automatically maintains difficulty at "learnable frontier."
Cons: Can collapse to trivial teacher/student behaviors (mitigated by careful reward design).

Alternative 3: Curriculum Self-Play (CuSP)
Hybrid: tasks and Schemaons both optimize for minimal learning progress required:

python
# Reward task generator for: "tasks that require exactly K new skills to solve"
# This prevents teacher from going too hard or too easy

def task_quality(task, agent_skill_set):
    # How many NEW skills needed?
    new_skills = task.required_skills - agent_skill_set
    # Reward is inverse distance to target (e.g., 3 new skills)
    return -abs(len(new_skills) - 3)
Recommendation
Use the SchemaonEcosystem approach (co-evolution with intrinsic motivations) because:

No meta-regress. Tasks are Schemaons; no separate judging apparatus.

Grounded in neuroscience & RL research. Intrinsic motivation is empirically validated.

Pragmatic. Uses only gpt-5-nano and embedding similarity (cheap, deterministic).

Emergent complexity. You don't hand-code "what makes a good task"; it emerges.

Debuggable. Every Schemaon + task has a clear fitness history.

Implementation Path
Phase 1: Single tick of SchemaonEcosystem (run all Schemaons on all tasks, compute fitness matrix).

Phase 2: Add intrinsic motivation scoring (surprise, empowerment, progress).

Phase 3: Implement spawning + culling.

Phase 4: Run for 10+ generations; observe specialization emerge.

Does this direction feel right?

What is POET-style dynamics?
1 step completed
POET-style dynamics refers to a specific kind of open‑ended evolutionary learning loop where tasks and agents co‑evolve instead of optimizing a fixed benchmark.
​

Core idea
You maintain a population of environments/tasks and a population of agents/policies.
​

Each agent is trained (e.g., via RL) to solve its paired environment.

Periodically you:

Mutate environments to generate new, harder or just different tasks.

Transfer agents between environments (try a strong agent from env A on env B).

Keep combinations where the agent shows learning potential (not trivial, not impossible).
​

This creates an “autocurriculum”: as agents get better, the environment generator produces new challenges, and as challenges get more diverse, agents develop new competencies.
​

Key properties
No fixed objective set: The task set is not predefined; it grows and diversifies over time.
​

Co-evolution: Agent fitness depends on tasks; task “fitness” depends on how they shape agent learning (e.g., tasks that are neither too easy nor too hard are favored).
​

Transfer & reuse: Successful solutions in one environment are reused as seeds for others, enabling “stepping stone” progress to problems that would be unreachable by direct optimization.
​

Why it matters for your brain project
POET-style dynamics gives you a principled way to:

Evolve tasks and primitives together, instead of hand-picking benchmark tasks.

Maintain an open-ended curriculum where your Schemaons / Reason Units keep encountering novel but learnable challenges.

Use fitness based on learning progress / non-triviality of tasks, rather than a static reward function.
​

So when you think “mycelium-like Schemaon ecosystem with evolving tasks,” POET is the closest well-studied analogue in the RL/evolution literature.

Please explain what a schemaon is to my 13yo daughter now.
Reviewed 10 sources
A schemaon is just a made‑up word for a very small thinking gadget built out of an AI model.

Here is the idea in plain terms:

Imagine a tiny robot brain cell in a computer.

That cell has:

A very strict idea of what it’s allowed to see as input (like “I only accept a math problem written this way”).

A very strict idea of what it must produce as output (like “I must answer with a number and an explanation”).

Inside that cell, a small AI model (like a tiny version of ChatGPT) reads the input and fills out that output template exactly, like filling in a very strict form.

So a schemaon is:

A little AI-driven form‑filler that:

Takes information in a fixed structure (a “schema”).

Thinks about it using an AI model.

Returns an answer in a fixed structure again.

If you connect lots of these schemaons together—so the output of one becomes the input of another—you get a network of tiny thinking units, a bit like how lots of neurons together make a brain.
